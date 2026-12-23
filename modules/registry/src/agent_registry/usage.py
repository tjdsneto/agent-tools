from __future__ import annotations

import ctypes
import json
import os
import re
import sqlite3
import subprocess
import threading
import time
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

_CACHE_TTL_SECONDS = 5.0
_CLAUDE_PATH_TTL_SECONDS = 30.0
_CODEX_READ_CHUNK = 65536
# Board title from the first user/slash turn when harness and intent left it empty.
FIRST_PROMPT_TITLE_MAX = 80
_COMMAND_NAME_RE = re.compile(r"<command-name>\s*([^<]+?)\s*</command-name>")
_CLAUDE_TOKEN_KEYS = (
    "input_tokens",
    "output_tokens",
    "cache_read_input_tokens",
    "cache_creation_input_tokens",
)
_CODEX_TOKEN_KEYS = (
    "input_tokens",
    "output_tokens",
    "cached_input_tokens",
    "cache_write_input_tokens",
    "reasoning_output_tokens",
    "total_tokens",
)

_cache: dict[tuple[str, str], tuple[float, dict[str, Any] | None]] = {}
_cache_lock = threading.Lock()
_claude_path_cache: dict[tuple[Path, str], tuple[float, tuple[Path, ...]]] = {}
_claude_path_lock = threading.Lock()
_claude_model_cache: dict[
    tuple[Path, str], tuple[tuple[tuple[str, int, int], ...], str | None]
] = {}


def _ps(pid: int) -> str | None:
    try:
        proc = subprocess.run(
            ["ps", "-o", "pcpu=,rss=", "-p", str(pid)],
            capture_output=True,
            text=True,
            check=False,
            timeout=2,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    stdout = proc.stdout
    if not stdout or not stdout.strip():
        return None
    return stdout


def sample_process(pid: int) -> dict[str, float | int] | None:
    raw = _ps(pid)
    if not raw:
        return None
    parts = raw.split()
    if len(parts) != 2:
        return None
    try:
        cpu = float(parts[0])
        rss_kib = int(parts[1])
    except ValueError:
        return None
    return {"cpu_percent": cpu, "memory_bytes": rss_kib * 1024}


_PROCESS_SLASH_RE = re.compile(
    r"""-p\s+(?P<q>['"])?(?P<cmd>/[A-Za-z0-9_-]+)(?P=q)?"""
)


def process_slash_title(pid: int) -> str | None:
    """Title from a headless ``claude -p /slash`` cmdline when jsonl is not ready yet.

    Budget / check-usage spawn ``claude -p /usage`` with no harness title and often
    no jsonl until later, so the board would show untitled. Returns the slash
    command (e.g. ``/usage``) or None.
    """
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return None
    try:
        proc = subprocess.run(
            ["ps", "-o", "command=", "-p", str(pid)],
            capture_output=True,
            text=True,
            check=False,
            timeout=2,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    cmd = (proc.stdout or "").strip()
    if not cmd:
        return None
    match = _PROCESS_SLASH_RE.search(cmd)
    if not match:
        return None
    return match.group("cmd")[:FIRST_PROMPT_TITLE_MAX]


_ANA_ROLE_RE = re.compile(
    r"as the agent\s+`(?P<role>[A-Za-z0-9_-]+)`",
    re.IGNORECASE,
)
_ANA_ITEMS_RE = re.compile(
    r"You were started for items?\s+(?P<items>[0-9]{3,}(?:\s*,\s*[0-9]{3,})*)",
    re.IGNORECASE,
)


def parse_ana_board_title(text: str) -> str | None:
    """Short board title from an ana autopilot preamble (role · items).

    Codex stores the full preamble as ``threads.title``; that is not a board
    label. Returns e.g. ``worker · 0254, 0255`` or ``reviewer``, or None when
    the text is not an ana preamble.
    """
    if not isinstance(text, str) or not text.strip():
        return None
    role_m = _ANA_ROLE_RE.search(text)
    if not role_m:
        return None
    role = role_m.group("role")
    items_m = _ANA_ITEMS_RE.search(text)
    if items_m:
        items = ", ".join(
            part.strip() for part in items_m.group("items").split(",") if part.strip()
        )
        title = f"{role} · {items}" if items else role
    else:
        title = role
    return title[:FIRST_PROMPT_TITLE_MAX]


def codex_ana_board_title(
    session_id: str, db_path: Path | None = None
) -> str | None:
    """Board title for a Codex ana run from ``~/.codex/state_5.sqlite``.

    Reads ``threads.title`` (and ``first_user_message`` as fallback) and
    compresses an ana preamble into ``role · items``. Non-ana threads return
    None so the board stays untitled rather than showing the full preamble.
    """
    if not isinstance(session_id, str) or not session_id.strip():
        return None
    path = db_path or (Path.home() / ".codex" / "state_5.sqlite")
    if not path.is_file():
        return None
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=1)
    except sqlite3.Error:
        return None
    try:
        row = con.execute(
            "SELECT title, first_user_message FROM threads WHERE id = ?",
            (session_id,),
        ).fetchone()
    except sqlite3.Error:
        return None
    finally:
        con.close()
    if not row:
        return None
    for raw in row:
        title = parse_ana_board_title(raw or "")
        if title:
            return title
    return None


def claude_tokens(
    session_id: str, projects_root: Path | None = None
) -> dict[str, int] | None:
    if projects_root is not None:
        return _sum_claude(session_id, Path(projects_root))
    root = Path.home() / ".claude" / "projects"
    return _cached("claude", session_id, lambda: _sum_claude(session_id, root))


_TOKEN_LIMIT_MARKERS = (
    "prompt_too_long",
    "prompt is too long",
    "context_length",
    "maximum context",
    "token limit",
    "too many tokens",
)
_RATE_LIMIT_ERRORS = frozenset({"rate_limit", "rate_limit_error"})


def claude_interrupt_reason(
    session_id: str, projects_root: Path | None = None
) -> str | None:
    """Current Claude interrupt class from the session jsonl, if any.

    Returns ``rate_limit`` or ``token_limit`` only when the newest turn-ending
    event is still an interrupt (no later user/assistant progress). Used by the
    board to offer Resume.
    """
    if projects_root is not None:
        return _claude_interrupt_from_root(session_id, Path(projects_root))
    root = Path.home() / ".claude" / "projects"

    def load() -> dict[str, Any] | None:
        reason = _claude_interrupt_from_root(session_id, root)
        return {"reason": reason} if reason else None

    wrapped = _cached("claude-interrupt", session_id, load)
    if not isinstance(wrapped, dict):
        return None
    reason = wrapped.get("reason")
    return reason if isinstance(reason, str) and reason else None


def _claude_interrupt_from_root(session_id: str, root: Path) -> str | None:
    paths = _claude_files(root, session_id)
    if not paths:
        return None
    paths.sort(key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True)
    for path in paths:
        reason = _interrupt_from_claude_jsonl(path)
        if reason:
            return reason
    return None


def _interrupt_from_claude_jsonl(path: Path) -> str | None:
    """Current interrupt only: walk jsonl from the end; stop at first turn event.

    An older rate/token limit must not keep Resume lit after the user or
    assistant has continued past it.
    """
    try:
        for raw in _reversed_lines(path):
            obj = _parse_json_object(raw)
            if obj is None:
                continue
            reason = _interrupt_reason_from_event(obj)
            if reason:
                return reason
            if _clears_interrupt(obj):
                return None
    except OSError:
        return None
    return None


def _clears_interrupt(obj: dict[str, Any]) -> bool:
    """True when this event means the session moved on past any older interrupt."""
    kind = obj.get("type")
    if kind == "user":
        return True
    if kind == "assistant" and not obj.get("isApiErrorMessage"):
        return True
    return False


def _interrupt_reason_from_event(obj: dict[str, Any]) -> str | None:
    err = obj.get("error")
    if isinstance(err, str) and err.lower() in _RATE_LIMIT_ERRORS:
        return "rate_limit"
    if obj.get("isApiErrorMessage") and isinstance(err, str):
        low = err.lower()
        if "rate" in low and "limit" in low:
            return "rate_limit"
    blob_parts: list[str] = []
    if isinstance(err, str):
        blob_parts.append(err)
    details = obj.get("errorDetails")
    if isinstance(details, str):
        blob_parts.append(details)
    message = obj.get("message")
    if isinstance(message, dict):
        content = message.get("content")
        if isinstance(content, str):
            blob_parts.append(content)
        elif isinstance(content, list):
            for part in content:
                if isinstance(part, dict) and isinstance(part.get("text"), str):
                    blob_parts.append(part["text"])
    if isinstance(obj.get("content"), str):
        blob_parts.append(obj["content"])
    blob = " ".join(blob_parts).lower()
    if not blob:
        return None
    if any(marker in blob for marker in _TOKEN_LIMIT_MARKERS):
        return "token_limit"
    if "hit your" in blob and "limit" in blob:
        return "rate_limit"
    if "rate limit" in blob or "usage limit" in blob:
        return "rate_limit"
    return None


def claude_session_title(
    session_id: str, projects_root: Path | None = None
) -> str | None:
    """Latest Claude Code display title from the session jsonl, if any.

    Prefers ``custom-title`` / ``customTitle`` (user or harness rename) over
    ``ai-title`` / ``aiTitle``. Subagent-ness is not inferred here — callers
    decide which sessions to query.
    """
    if projects_root is not None:
        return _claude_title_from_root(session_id, Path(projects_root))
    root = Path.home() / ".claude" / "projects"

    def load() -> dict[str, Any] | None:
        title = _claude_title_from_root(session_id, root)
        return {"title": title} if title else None

    wrapped = _cached("claude-title", session_id, load)
    if not isinstance(wrapped, dict):
        return None
    title = wrapped.get("title")
    return title if isinstance(title, str) and title else None


def claude_session_model(
    session_id: str, projects_root: Path | None = None
) -> str | None:
    """Latest Claude Code model slug from the session jsonl, if any.

    Reads ``message.model`` on the newest assistant turn. Claude hooks often
    omit model in the payload, so the daemon and lifecycle backfill from
    transcript. Default-home reads cache by the transcript file signature
    ``(path, mtime_ns, size)`` so unchanged files are not re-read while a new
    turn or model switch is visible immediately.
    """
    if projects_root is not None:
        return _claude_model_from_root(session_id, Path(projects_root))
    root = Path.home() / ".claude" / "projects"
    paths = _claude_files(root, session_id)
    if not paths:
        return None
    paths = _sort_paths_newest_first(paths)
    sig = _paths_signature(paths)
    key = (root.absolute(), session_id)
    if sig is not None:
        with _cache_lock:
            hit = _claude_model_cache.get(key)
            if hit is not None and hit[0] == sig:
                return hit[1]
    model = _claude_model_from_paths(paths)
    if sig is not None:
        with _cache_lock:
            _claude_model_cache[key] = (sig, model)
    return model


def _sort_paths_newest_first(paths: list[Path]) -> list[Path]:
    def mtime(p: Path) -> float:
        try:
            return p.stat().st_mtime
        except OSError:
            return 0.0

    return sorted(paths, key=mtime, reverse=True)


def _paths_signature(paths: list[Path]) -> tuple[tuple[str, int, int], ...] | None:
    sig: list[tuple[str, int, int]] = []
    for p in paths:
        try:
            st = p.stat()
        except OSError:
            return None
        sig.append((str(p), st.st_mtime_ns, st.st_size))
    return tuple(sig)


def _claude_model_from_paths(paths: list[Path]) -> str | None:
    for path in paths:
        model = _model_from_claude_jsonl(path)
        if model:
            return model
    return None


def _claude_model_from_root(session_id: str, root: Path) -> str | None:
    paths = _claude_files(root, session_id)
    if not paths:
        return None
    return _claude_model_from_paths(_sort_paths_newest_first(paths))


def _model_from_claude_jsonl(path: Path) -> str | None:
    """Newest assistant ``message.model`` walking the jsonl from the end."""
    try:
        for raw in _reversed_lines(path):
            obj = _parse_json_object(raw)
            if obj is None:
                continue
            if obj.get("type") != "assistant":
                continue
            message = obj.get("message")
            if not isinstance(message, dict):
                continue
            model = message.get("model")
            if isinstance(model, str):
                cleaned = model.strip()
                if cleaned and cleaned != "<synthetic>":
                    return cleaned
    except OSError:
        return None
    return None


def _claude_title_from_root(session_id: str, root: Path) -> str | None:
    paths = _claude_files(root, session_id)
    if not paths:
        return None
    # Same session id can appear under more than one project dir; newest wins.
    paths.sort(key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True)
    for path in paths:
        title = _title_from_claude_jsonl(path)
        if title:
            return title
    return None


def _title_from_claude_jsonl(path: Path) -> str | None:
    """Scan jsonl from the end for the latest customTitle, else aiTitle."""
    custom: str | None = None
    ai: str | None = None
    try:
        for raw in _reversed_lines(path):
            obj = _parse_json_object(raw)
            if obj is None:
                continue
            kind = obj.get("type")
            if kind == "custom-title" and custom is None:
                name = obj.get("customTitle")
                if isinstance(name, str) and name.strip():
                    custom = name.strip()
                    return custom
            elif kind == "ai-title" and ai is None:
                name = obj.get("aiTitle")
                if isinstance(name, str) and name.strip():
                    ai = name.strip()
    except OSError:
        return None
    return custom or ai


def claude_session_first_prompt(
    session_id: str, projects_root: Path | None = None
) -> str | None:
    """First non-meta user or slash-command text from the session jsonl.

    Used as a board title when harness and intent syncs left the row empty.
    Slash turns are stored as ``<command-name>/usage</command-name>…``; that
    name (including the leading slash) is the title. Meta caveat lines are
    skipped. Trimmed and capped at ``FIRST_PROMPT_TITLE_MAX``. Never calls a
    model.
    """
    if projects_root is not None:
        return _claude_first_prompt_from_root(session_id, Path(projects_root))
    root = Path.home() / ".claude" / "projects"

    def load() -> dict[str, Any] | None:
        prompt = _claude_first_prompt_from_root(session_id, root)
        return {"prompt": prompt} if prompt else None

    wrapped = _cached("claude-first-prompt", session_id, load)
    if not isinstance(wrapped, dict):
        return None
    prompt = wrapped.get("prompt")
    return prompt if isinstance(prompt, str) and prompt else None


def _claude_first_prompt_from_root(session_id: str, root: Path) -> str | None:
    paths = _claude_files(root, session_id)
    if not paths:
        return None
    # Oldest file first so the chronologically first user turn wins across
    # project dirs that share a session id.
    paths.sort(key=lambda p: p.stat().st_mtime if p.exists() else 0)
    for path in paths:
        prompt = _first_prompt_from_claude_jsonl(path)
        if prompt:
            return prompt
    return None


def _first_prompt_from_claude_jsonl(path: Path) -> str | None:
    """Forward scan for the first non-meta user/slash text."""
    try:
        for obj in _iter_json_objects(path):
            if obj.get("type") != "user":
                continue
            if obj.get("isMeta") is True:
                continue
            message = obj.get("message")
            content = message.get("content") if isinstance(message, dict) else None
            text = _user_content_as_prompt(content)
            if text:
                return text
    except OSError:
        return None
    return None


def _user_content_as_prompt(content: Any) -> str | None:
    """Turn a Claude user ``message.content`` into a capped board title."""
    if isinstance(content, str):
        match = _COMMAND_NAME_RE.search(content)
        if match:
            name = match.group(1).strip()
            return _cap_prompt(name) if name else None
        text = re.sub(r"<[^>]+>", "", content).strip()
        return _cap_prompt(text) if text else None
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if not isinstance(block, dict) or block.get("type") != "text":
                continue
            raw = block.get("text")
            if not isinstance(raw, str) or not raw.strip():
                continue
            match = _COMMAND_NAME_RE.search(raw)
            if match:
                name = match.group(1).strip()
                if name:
                    return _cap_prompt(name)
            text = re.sub(r"<[^>]+>", "", raw).strip()
            if text:
                parts.append(text)
        joined = " ".join(parts).strip()
        return _cap_prompt(joined) if joined else None
    return None


def _cap_prompt(text: str) -> str:
    text = text.strip()
    if len(text) <= FIRST_PROMPT_TITLE_MAX:
        return text
    return text[:FIRST_PROMPT_TITLE_MAX].rstrip()


def codex_tokens(
    session_id: str, sessions_root: Path | None = None
) -> dict[str, Any] | None:
    if sessions_root is not None:
        return _latest_codex(session_id, Path(sessions_root))
    root = Path.home() / ".codex" / "sessions"
    return _cached("codex", session_id, lambda: _latest_codex(session_id, root))


_CODEX_LIMIT_ERRORS = frozenset({"usage_limit_exceeded"})
_CODEX_TURN_END = frozenset({"task_complete", "turn_complete"})


def codex_rate_limit(
    session_id: str, sessions_root: Path | None = None, now: Any = time.time
) -> dict[str, Any] | None:
    """``{"reason": "rate_limit", "reset": <epoch>}`` while a Codex session is out of usage.

    Evidence is the session's own: its newest finished turn failed with
    ``usage_limit_exceeded``. The reset is the latest ``resets_at`` among the
    account windows at 100 percent in the token count logged before that
    failure. The windows are account-wide, but only this session is known to
    run on that account, so nothing here speaks for other sessions. Expired,
    missing or malformed evidence returns None, so it never holds an answer.
    """
    root = Path(sessions_root) if sessions_root is not None else Path.home() / ".codex" / "sessions"
    files = _codex_files(root, session_id)
    if not files:
        return None
    reset = _codex_limit_reset(files[-1])
    if reset is None or reset <= now():
        return None
    return {"reason": "rate_limit", "reset": reset}


def _codex_limit_reset(path: Path) -> int | None:
    limited = False
    try:
        for raw in _reversed_lines(path):
            obj = _parse_json_object(raw)
            payload = obj.get("payload") if obj else None
            if not isinstance(payload, dict):
                continue
            kind = payload.get("type")
            if kind == "task_started":
                return None
            if limited:
                if kind == "token_count":
                    reset = _full_window_reset(payload.get("rate_limits"))
                    if reset is not None:
                        return reset
                continue
            if kind in _CODEX_TURN_END:
                error = payload.get("error")
                if not isinstance(error, dict) or error.get("codex_error_info") not in _CODEX_LIMIT_ERRORS:
                    return None
                limited = True
    except OSError:
        return None
    return None


def _full_window_reset(limits: Any) -> int | None:
    if not isinstance(limits, dict):
        return None
    resets = []
    for name in ("primary", "secondary"):
        window = limits.get(name)
        if not isinstance(window, dict):
            continue
        used, reset = window.get("used_percent"), window.get("resets_at")
        if isinstance(used, bool) or not isinstance(used, (int, float)) or used < 100:
            continue
        if isinstance(reset, bool) or not isinstance(reset, int) or reset <= 0:
            continue
        resets.append(reset)
    return max(resets) if resets else None


def tokens_for(session: dict[str, Any]) -> dict[str, Any] | None:
    agent_type = session.get("agent_type")
    session_id = session.get("session_id")
    if agent_type == "cursor":
        return None
    if not isinstance(session_id, str) or not session_id:
        return None
    if agent_type == "claude":
        return claude_tokens(session_id)
    if agent_type == "codex":
        return codex_tokens(session_id)
    return None


def attach_usage(view: dict[str, Any]) -> dict[str, Any]:
    """Add a read-time cpu, memory, and token snapshot. Does not write the registry."""
    pid = view.get("pid")
    if isinstance(pid, int) and not isinstance(pid, bool) and pid > 0:
        sample = sample_process(pid)
        if sample is not None:
            view["cpu_percent"] = float(sample["cpu_percent"])
            view["memory_bytes"] = int(sample["memory_bytes"])
    try:
        tokens = tokens_for(view)
    except Exception:
        tokens = None
    if isinstance(tokens, dict):
        view["tokens"] = tokens
    return view


def cursor_window_projects() -> set[str]:
    """Folder names of the Cursor windows that are open. Empty when Cursor is closed."""
    names: set[str] = set()
    for title in _cursor_window_titles():
        project = _window_project_name(title)
        if project:
            names.add(project)
    return names


def _window_project_name(title: str) -> str:
    """Leaf shown after the em dash in a Cursor window title.

    Multi-root windows are titled ``… — <name> (Workspace)``. Strip that
    suffix so it matches the workspace folder / .code-workspace parent name.
    """
    project = title.split(" — ")[-1].strip()
    if not project or project in {"Item-0", "Focus Proxy"}:
        return ""
    if project.endswith(" (Workspace)"):
        project = project[: -len(" (Workspace)")].strip()
    return project


def _cursor_window_titles() -> list[str]:
    """On-screen and other-desktop Cursor window titles. System Events sees none."""
    try:
        import ctypes
        from ctypes import c_void_p
    except Exception:
        return []
    try:
        cg = ctypes.CDLL(
            "/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics"
        )
        cf = ctypes.CDLL(
            "/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation"
        )
    except OSError:
        return []
    cg.CGWindowListCopyWindowInfo.restype = c_void_p
    cg.CGWindowListCopyWindowInfo.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
    cf.CFArrayGetCount.restype = ctypes.c_long
    cf.CFArrayGetCount.argtypes = [c_void_p]
    cf.CFArrayGetValueAtIndex.restype = c_void_p
    cf.CFArrayGetValueAtIndex.argtypes = [c_void_p, ctypes.c_long]
    cf.CFDictionaryGetValue.restype = c_void_p
    cf.CFDictionaryGetValue.argtypes = [c_void_p, c_void_p]
    cf.CFStringGetLength.restype = ctypes.c_long
    cf.CFStringGetLength.argtypes = [c_void_p]
    cf.CFStringGetCharacters.restype = None
    cf.CFStringGetCharacters.argtypes = [c_void_p, _CFRange, ctypes.POINTER(ctypes.c_uint16)]
    cf.CFRelease.argtypes = [c_void_p]
    try:
        owner_key = c_void_p.in_dll(cg, "kCGWindowOwnerName")
        name_key = c_void_p.in_dll(cg, "kCGWindowName")
    except ValueError:
        return []
    # Exclude desktop elements. Include windows on other desktops.
    array = cg.CGWindowListCopyWindowInfo(16, 0)
    if not array:
        return []
    titles: list[str] = []
    try:
        count = cf.CFArrayGetCount(array)
        for index in range(count):
            item = cf.CFArrayGetValueAtIndex(array, index)
            owner = _cfstring(cf, cf.CFDictionaryGetValue(item, owner_key))
            if owner != "Cursor":
                continue
            title = _cfstring(cf, cf.CFDictionaryGetValue(item, name_key))
            if title:
                titles.append(title)
    finally:
        cf.CFRelease(array)
    return titles


def _cfstring(cf: Any, value: Any) -> str:
    if not value:
        return ""
    import ctypes
    length = cf.CFStringGetLength(value)
    if length <= 0:
        return ""
    buf = (ctypes.c_uint16 * length)()
    cf.CFStringGetCharacters(value, _CFRange(0, length), buf)
    return bytes(buf).decode("utf-16-le", "replace")


class _CFRange(ctypes.Structure):
    _fields_ = [("location", ctypes.c_long), ("length", ctypes.c_long)]


def open_cursor_session_ids(storage_root: Path | None = None) -> set[str]:
    """Composer ids selected in a Cursor window that is open."""
    return set(open_cursor_chats(storage_root))


def open_cursor_chats(storage_root: Path | None = None) -> dict[str, str]:
    """Selected composer id to its workspace directory, for open Cursor windows.

    A Cursor chat has no process of its own. The open window's selected
    composers are the live chats.
    """
    projects = cursor_window_projects()
    if not projects:
        return {}
    root = storage_root or (
        Path.home() / "Library/Application Support/Cursor/User/workspaceStorage"
    )
    if not root.is_dir():
        return {}
    found: dict[str, str] = {}
    try:
        folders = list(root.iterdir())
    except OSError:
        return {}
    for folder in folders:
        directory = _workspace_directory(folder / "workspace.json")
        if not directory or Path(directory).name not in projects:
            continue
        for session_id in _selected_composer_ids(folder / "state.vscdb"):
            found.setdefault(session_id, directory)
    return found


def cursor_composer_names(
    session_ids: set[str], db_path: Path | None = None
) -> dict[str, str]:
    """Composer display names, looked up by id. Missing names are omitted.

    Prefer ``composerHeaders``. When a chat has no header row (common for older
    or migrated composers), fall back to ``cursorDiskKV`` key
    ``composerData:<id>`` which still carries ``name``.
    """
    if not session_ids:
        return {}
    path = db_path or (
        Path.home()
        / "Library/Application Support/Cursor/User/globalStorage/state.vscdb"
    )
    if not path.is_file():
        return {}
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=1)
    except sqlite3.Error:
        return {}
    names: dict[str, str] = {}
    try:
        try:
            rows = con.execute(
                "SELECT composerId, value FROM composerHeaders WHERE composerId IN ({})".format(
                    ",".join("?" for _ in session_ids)
                ),
                tuple(session_ids),
            ).fetchall()
        except sqlite3.Error:
            rows = []
        for composer_id, raw in rows:
            name = _composer_name_from_json(raw)
            if isinstance(composer_id, str) and name:
                names[composer_id] = name
        missing = [sid for sid in session_ids if sid not in names]
        if not missing:
            return names
        try:
            kv_rows = con.execute(
                "SELECT key, value FROM cursorDiskKV WHERE key IN ({})".format(
                    ",".join("?" for _ in missing)
                ),
                tuple(f"composerData:{sid}" for sid in missing),
            ).fetchall()
        except sqlite3.Error:
            return names
        for key, raw in kv_rows:
            if not isinstance(key, str) or not key.startswith("composerData:"):
                continue
            composer_id = key[len("composerData:") :]
            name = _composer_name_from_json(raw)
            if composer_id and name:
                names[composer_id] = name
        return names
    finally:
        con.close()


def _composer_name_from_json(raw: Any) -> str:
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", "replace")
    if not isinstance(raw, str):
        return ""
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return ""
    if not isinstance(data, dict):
        return ""
    name = data.get("name")
    if isinstance(name, str) and name.strip():
        return name.strip()
    return ""


def _workspace_directory(path: Path) -> str:
    try:
        meta = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeError):
        return ""
    if not isinstance(meta, dict):
        return ""
    raw = meta.get("folder") or meta.get("workspace") or ""
    if not isinstance(raw, str) or not raw:
        return ""
    location = unquote(urlparse(raw).path)
    if not location:
        return ""
    # Multi-root: workspace.json points at a .code-workspace file. Use its
    # parent directory as the window's project root (matches the title leaf).
    if location.endswith(".code-workspace"):
        parent = Path(location).parent
        return str(parent) if str(parent) not in {"", "."} else ""
    return location


def _workspace_folder_name(path: Path) -> str:
    location = _workspace_directory(path)
    return Path(location).name if location else ""


def _selected_composer_ids(db_path: Path) -> set[str]:
    if not db_path.is_file():
        return set()
    try:
        con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    except sqlite3.Error:
        return set()
    try:
        try:
            row = con.execute(
                "SELECT value FROM ItemTable WHERE key = ?",
                ("composer.composerData",),
            ).fetchone()
        except sqlite3.Error:
            return set()
        if not row:
            return set()
        raw = row[0]
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8", "replace")
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            return set()
        if not isinstance(data, dict):
            return set()
        ids = data.get("selectedComposerIds") or []
        if not isinstance(ids, list):
            return set()
        return {item for item in ids if isinstance(item, str) and item}
    finally:
        con.close()


def _cached(
    agent_type: str, session_id: str, load: Any
) -> dict[str, Any] | None:
    # Explicit roots never reach here. Default-home reads are the poll path,
    # and tests reuse session ids under different temp roots.
    key = (agent_type, session_id)
    now = time.monotonic()
    with _cache_lock:
        hit = _cache.get(key)
        if hit is not None and now - hit[0] < _CACHE_TTL_SECONDS:
            return _copy_tokens(hit[1])
    value = load()
    stored = _copy_tokens(value)
    with _cache_lock:
        _cache[key] = (time.monotonic(), stored)
    return _copy_tokens(stored)


def _copy_tokens(value: dict[str, Any] | None) -> dict[str, Any] | None:
    if value is None:
        return None
    return dict(value)


def _safe_session_id(session_id: str) -> bool:
    return bool(session_id) and "/" not in session_id and "\\" not in session_id


def _claude_files(root: Path, session_id: str) -> list[Path]:
    if not _safe_session_id(session_id):
        return []
    # Cache successful discovery separately from the short-lived usage values.
    # Keep every match: callers choose the newest file or sum across projects.
    # Refresh on the first lookup after 30 seconds so resumed sessions in another
    # project become visible even while the previously discovered files remain.
    root = root.absolute()
    key = (root, session_id)
    with _claude_path_lock:
        cached = _claude_path_cache.get(key)
        if cached:
            discovered_at, paths = cached
            try:
                if (time.monotonic() - discovered_at < _CLAUDE_PATH_TTL_SECONDS
                        and all(path.is_file() for path in paths)):
                    return list(paths)
            except OSError:
                pass
            del _claude_path_cache[key]
        filename = f"{session_id}.jsonl"
        try:
            children = list(root.iterdir())
        except OSError:
            return []
        found: list[Path] = []
        for child in children:
            candidate = child / filename
            try:
                if child.is_dir() and candidate.is_file():
                    found.append(candidate)
            except OSError:
                continue
        if found:
            _claude_path_cache[key] = (time.monotonic(), tuple(found))
        return found


def _sum_claude(session_id: str, root: Path) -> dict[str, int] | None:
    totals = {key: 0 for key in _CLAUDE_TOKEN_KEYS}
    found_usage = False
    # Claude Code writes one line per content block of a message and repeats the
    # message's usage on each. Keep the last usage per message id, across files,
    # so one API call counts once. Lines without an id are counted as they come.
    by_message: dict[str, dict[str, Any]] = {}
    for path in _claude_files(root, session_id):
        for obj in _iter_json_objects(path):
            usage = _message_usage(obj)
            if usage is None:
                continue
            found_usage = True
            message_id = obj["message"].get("id")
            if isinstance(message_id, str) and message_id:
                by_message[message_id] = usage
                continue
            for key in _CLAUDE_TOKEN_KEYS:
                totals[key] += _as_int(usage.get(key))
    if not found_usage:
        return None
    for usage in by_message.values():
        for key in _CLAUDE_TOKEN_KEYS:
            totals[key] += _as_int(usage.get(key))
    return totals


def _codex_name_matches(name: str, session_id: str) -> bool:
    escaped = re.escape(session_id)
    stamped = (
        rf"rollout-\d{{4}}-\d{{2}}-\d{{2}}T\d{{2}}-\d{{2}}-\d{{2}}-{escaped}\.jsonl"
    )
    return (
        re.fullmatch(stamped, name) is not None
        or re.fullmatch(rf"rollout-x-{escaped}\.jsonl", name) is not None
    )


def _codex_files(root: Path, session_id: str) -> list[Path]:
    if not _safe_session_id(session_id):
        return []
    try:
        matches = list(root.glob("*/*/*/rollout-*.jsonl"))
    except OSError:
        return []
    found = [path for path in matches if _codex_name_matches(path.name, session_id)]
    found.sort()
    return found


def _latest_codex(session_id: str, root: Path) -> dict[str, Any] | None:
    for path in reversed(_codex_files(root, session_id)):
        total = _last_total_token_usage(path)
        if total is not None:
            return total
    return None


def _last_total_token_usage(path: Path) -> dict[str, int] | None:
    try:
        for raw in _reversed_lines(path):
            obj = _parse_json_object(raw)
            if obj is None:
                continue
            total = _total_token_usage(obj)
            if total is None:
                continue
            cleaned = _codex_ints(total)
            if cleaned is not None:
                return cleaned
    except OSError:
        return None
    return None


def _reversed_lines(path: Path):
    """Yield JSONL lines from the end, one chunk at a time."""
    try:
        fh = path.open("rb")
    except OSError:
        return
    with fh:
        fh.seek(0, os.SEEK_END)
        position = fh.tell()
        pending = b""
        while position > 0:
            size = min(_CODEX_READ_CHUNK, position)
            position -= size
            fh.seek(position)
            pending = fh.read(size) + pending
            parts = pending.split(b"\n")
            if position > 0:
                pending = parts[0]
                parts = parts[1:]
            else:
                pending = b""
            for part in reversed(parts):
                if part.strip():
                    yield part


def _iter_json_objects(path: Path):
    try:
        fh = path.open("rb")
    except OSError:
        return
    with fh:
        for raw in fh:
            obj = _parse_json_object(raw)
            if obj is not None:
                yield obj


def _parse_json_object(raw: bytes) -> dict[str, Any] | None:
    try:
        line = raw.decode("utf-8").strip()
        if not line:
            return None
        obj = json.loads(line)
    except Exception:
        return None
    if not isinstance(obj, dict):
        return None
    return obj


def _message_usage(obj: dict[str, Any]) -> dict[str, Any] | None:
    message = obj.get("message")
    if not isinstance(message, dict):
        return None
    usage = message.get("usage")
    if not isinstance(usage, dict):
        return None
    return usage


def _total_token_usage(obj: dict[str, Any]) -> dict[str, Any] | None:
    payload = obj.get("payload")
    if not isinstance(payload, dict):
        return None
    info = payload.get("info")
    if not isinstance(info, dict):
        return None
    total = info.get("total_token_usage")
    if not isinstance(total, dict):
        return None
    return total


def _codex_ints(total: dict[str, Any]) -> dict[str, int] | None:
    cleaned: dict[str, int] = {}
    for key in _CODEX_TOKEN_KEYS:
        if key not in total:
            continue
        value = total[key]
        if isinstance(value, bool) or not isinstance(value, int):
            continue
        cleaned[key] = value
    return cleaned or None


def _as_int(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0
    try:
        return int(value)
    except (OverflowError, ValueError):
        return 0
