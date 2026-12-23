"""Classify a Cursor chat and open the transcript store that surface wrote.

Agents, classic, and CLI chats can share a conversation id. A later file in
another store is not the original history. Unknown stays unknown.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
from pathlib import Path
from typing import Any

KINDS = ("agents", "classic", "cli")
_IDE_VERSION = re.compile(r"^\d+(?:\.\d+)+$")
_CLI_VERSION = re.compile(r"^\d{4}\.\d{2}\.\d{2}-[0-9A-Za-z]+$")


def normalize_kind(value: str | None) -> str | None:
    if value is None:
        return None
    kind = str(value).strip().lower()
    return kind if kind in KINDS else None


def classify_kind(
    *,
    cursor_version: str | None = None,
    transcript_path: str | None = None,
    session_id: str | None = None,
    cli_process: bool = False,
) -> str | None:
    """Return agents, classic, or cli from signals the hook or process can see.

    ``cursor_version: headless`` or a Grok agent-host transcript path is Agents.
    A dotted IDE version is classic. A CLI version is CLI only when that id
    already has a ``~/.cursor/chats`` folder and no IDE composer key. A
    ``cursor-agent`` process alone is not enough: this Mac's agent worker is
    also that binary. Anything else stays unknown.
    """
    del cli_process  # kept so older callers do not break; not a kind signal
    version = (cursor_version or "").strip()
    path = (transcript_path or "").strip().replace("\\", "/")
    if version.lower() == "headless":
        return "agents"
    if "/.grok/agent-host-daemon/" in path or _under(path, agents_projects_dir()):
        return "agents"
    if _IDE_VERSION.fullmatch(version):
        return "classic"
    if _CLI_VERSION.fullmatch(version):
        sid = (session_id or "").strip()
        if not sid:
            return None
        if composer_present(sid) is not False:
            return None
        if _cli_chat_dir(sid) is None:
            return None
        if _project_jsonl(agents_projects_dir(), sid, None) is not None:
            return None
        return "cli"
    return None


def keep_kind(existing: str | None, incoming: str | None) -> str | None:
    """First known kind wins. A later same-id CLI resume must not rewrite it."""
    current = normalize_kind(existing)
    if current is not None:
        return current
    return normalize_kind(incoming)


def cursor_projects_dir() -> Path:
    override = (os.environ.get("CURSOR_PROJECTS_DIR") or "").strip()
    if override:
        return Path(override)
    return Path.home() / ".cursor" / "projects"


def agents_projects_dir() -> Path:
    override = (os.environ.get("CURSOR_AGENTS_PROJECTS_DIR") or "").strip()
    if override:
        return Path(override)
    return Path.home() / ".grok" / "agent-host-daemon" / "projects"


def chats_root() -> Path:
    override = (os.environ.get("CURSOR_CHATS_DIR") or "").strip()
    if override:
        return Path(override)
    return Path.home() / ".cursor" / "chats"


def state_vscdb() -> Path:
    override = (os.environ.get("CURSOR_STATE_VSCDB") or "").strip()
    if override:
        return Path(override)
    return (
        Path.home()
        / "Library/Application Support/Cursor/User/globalStorage/state.vscdb"
    )


def encode_workspace(directory: str | None) -> str | None:
    raw = (directory or "").strip()
    if not raw:
        return None
    return raw.lstrip("/").replace("/", "-")


def _under(path: Path | str, root: Path) -> bool:
    text = str(path or "").strip()
    if not text:
        return False
    try:
        Path(text).expanduser().resolve().relative_to(root.expanduser().resolve())
        return True
    except (OSError, ValueError):
        return False


def grok_sessions_dir() -> Path:
    override = (os.environ.get("CURSOR_GROK_SESSIONS_DIR") or "").strip()
    if override:
        return Path(override)
    return Path.home() / ".grok" / "agent-host-daemon" / "sessions"


def grok_session_dir(session_id: str) -> Path | None:
    sid = (session_id or "").strip()
    if not sid:
        return None
    path = grok_sessions_dir() / sid
    return path if path.is_dir() else None


def store_map() -> list[dict[str, Any]]:
    """Every store a Cursor window or CLI chat can write on this machine."""
    return [
        {
            "id": "classic-jsonl",
            "kind": "classic",
            "path": str(cursor_projects_dir()),
            "shape": "<workspace>/agent-transcripts/<id>/<id>.jsonl",
            "opened_by_jsonl_tools": True,
        },
        {
            "id": "agents-jsonl",
            "kind": "agents",
            "path": str(agents_projects_dir()),
            "shape": "<workspace>/agent-transcripts/<id>/<id>.jsonl",
            "opened_by_jsonl_tools": True,
        },
        {
            "id": "cli-jsonl",
            "kind": "cli",
            "path": str(cursor_projects_dir()),
            "shape": "<workspace>/agent-transcripts/<id>/<id>.jsonl",
            "opened_by_jsonl_tools": True,
        },
        {
            "id": "cli-chats",
            "kind": "cli",
            "path": str(chats_root()),
            "shape": "<workspace-hash>/<id>/store.db",
            "opened_by_jsonl_tools": False,
        },
        {
            "id": "grok-sessions",
            "kind": None,
            "path": str(grok_sessions_dir()),
            "shape": "<id>/session.sqlite",
            "opened_by_jsonl_tools": False,
        },
        {
            "id": "composer",
            "kind": "classic",
            "path": str(state_vscdb()),
            "shape": "composerData:<id> (lookup by key, never scan values)",
            "opened_by_jsonl_tools": False,
        },
    ]


def unread_store_note() -> str:
    return (
        "Cursor jsonl tools open classic and CLI history under ~/.cursor/projects "
        "and Agents history under ~/.grok/agent-host-daemon/projects. They do not "
        "open Grok session sqlite, CLI chats sqlite, or the composer database."
    )


def store_of_path(path: Path | str) -> str | None:
    text = str(path).replace("\\", "/")
    if "/.grok/agent-host-daemon/sessions/" in text or _under(path, grok_sessions_dir()):
        return "grok-sessions"
    if "/.grok/agent-host-daemon/projects/" in text or _under(path, agents_projects_dir()):
        return "agents"
    if "/.cursor/chats/" in text or _under(path, chats_root()):
        return "cli"
    if ("/.cursor/projects/" in text and "/agent-transcripts/" in text) or (
        _under(path, cursor_projects_dir()) and "/agent-transcripts/" in text
    ):
        return "classic"
    return None


def path_matches_kind(path: Path | str, kind: str | None) -> bool:
    """True when this file belongs to the store that kind wrote.

    CLI and classic both write a project jsonl. Kind ``cli`` may use that jsonl.
    Kind ``classic`` must not open an Agents grok transcript. Kind ``agents``
    must not open a later classic-style jsonl.
    """
    wanted = normalize_kind(kind)
    if wanted is None:
        return True
    store = store_of_path(path)
    if wanted == "agents":
        return store == "agents"
    if wanted == "classic":
        return store == "classic"
    if wanted == "cli":
        return store in {"cli", "classic"}
    return True


def composer_present(session_id: str) -> bool | None:
    """Whether state.vscdb has a composer key for this id.

    Lookup is by key only. None means the database could not be read, so CLI
    must not be inferred.
    """
    sid = (session_id or "").strip()
    if not sid:
        return False
    path = state_vscdb()
    if not path.is_file():
        return False
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=1)
    except sqlite3.Error:
        return None
    try:
        try:
            row = con.execute(
                "SELECT 1 FROM composerHeaders WHERE composerId=? LIMIT 1",
                (sid,),
            ).fetchone()
            if row:
                return True
        except sqlite3.Error:
            pass
        try:
            row = con.execute(
                "SELECT 1 FROM cursorDiskKV WHERE key=? LIMIT 1",
                (f"composerData:{sid}",),
            ).fetchone()
            if row:
                return True
        except sqlite3.Error:
            return None
        return False
    finally:
        con.close()


def _first_jsonl(candidates: list[Path]) -> Path | None:
    for path in candidates:
        if path.is_file():
            return path
    return None


def _project_jsonl(root: Path, session_id: str, directory: str | None) -> Path | None:
    encoded = encode_workspace(directory)
    ordered: list[Path] = []
    if encoded:
        ordered.append(root / encoded / "agent-transcripts" / session_id / f"{session_id}.jsonl")
    if root.is_dir():
        try:
            matches = sorted(root.glob(f"*/agent-transcripts/{session_id}/{session_id}.jsonl"))
        except OSError:
            matches = []
        for match in matches:
            if match not in ordered:
                ordered.append(match)
    return _first_jsonl(ordered)


def _cli_chat_dir(session_id: str) -> Path | None:
    root = chats_root()
    if not root.is_dir():
        return None
    try:
        matches = sorted(root.glob(f"*/{session_id}"))
    except OSError:
        return None
    for match in matches:
        if match.is_dir():
            return match
    return None


def resolve_transcript(
    session_id: str,
    *,
    kind: str | None = None,
    directory: str | None = None,
) -> dict[str, Any]:
    """Open the store this kind wrote. Report the path used.

    Unknown kind does not guess among same-id files in different stores.
    """
    sid = (session_id or "").strip()
    wanted = normalize_kind(kind)
    result: dict[str, Any] = {
        "session_id": sid,
        "kind": wanted,
        "path": None,
        "store": None,
        "found": False,
    }
    if not sid:
        return result
    result["unread"] = unread_store_note()
    grok = grok_session_dir(sid)
    if grok is not None:
        result["grok_session_dir"] = str(grok)
    if wanted is None:
        result["reason"] = "unknown_kind"
        return result
    if wanted == "agents":
        path = _project_jsonl(agents_projects_dir(), sid, directory)
        if path is not None:
            result.update(path=str(path), store="agents", found=True)
        return result
    if wanted == "classic":
        path = _project_jsonl(cursor_projects_dir(), sid, directory)
        if path is not None:
            result.update(path=str(path), store="classic", found=True)
        return result
    chat_dir = _cli_chat_dir(sid)
    jsonl = _project_jsonl(cursor_projects_dir(), sid, directory)
    if jsonl is not None:
        result.update(path=str(jsonl), store="cli", found=True)
        if chat_dir is not None:
            result["chat_dir"] = str(chat_dir)
        return result
    if chat_dir is not None:
        result.update(path=str(chat_dir), store="cli", found=True)
        return result
    return result


def _registry_path(registry_path: Path | None = None) -> Path:
    if registry_path is not None:
        return registry_path
    override = (os.environ.get("AGENT_REGISTRY_PATH") or "").strip()
    return Path(override) if override else Path.home() / ".local/share/agent-registry/registry.json"


def _live_rows(registry_path: Path | None = None) -> list[dict[str, Any]]:
    path = _registry_path(registry_path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    rows = data.get("sessions") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return []
    return [row for row in rows if isinstance(row, dict)]


def _archive_rows() -> list[dict[str, Any]]:
    from agent_registry import archive

    rows: list[dict[str, Any]] = []
    try:
        events = archive.read_events()
    except Exception:
        return []
    for event in reversed(events):
        session = event.get("session") if isinstance(event, dict) else None
        if isinstance(session, dict):
            rows.append(session)
    return rows


def recorded_session(session_id: str) -> dict[str, Any] | None:
    """Live Cursor row for this id, else the newest archived Cursor row."""
    sid = (session_id or "").strip()
    if not sid:
        return None
    for row in _live_rows():
        if str(row.get("session_id") or "").strip() == sid and row.get("agent_type") == "cursor":
            return row
    for row in _archive_rows():
        if str(row.get("session_id") or "").strip() == sid and row.get("agent_type") == "cursor":
            return row
    return None


def registry_kinds(registry_path: Path | None = None) -> dict[str, str]:
    out: dict[str, str] = {}
    live_ids: set[str] = set()
    for row in _live_rows(registry_path):
        sid = str(row.get("session_id") or "").strip()
        if not sid or row.get("agent_type") not in (None, "cursor"):
            continue
        live_ids.add(sid)
        kind = normalize_kind(row.get("cursor_chat_kind"))
        if kind:
            out[sid] = kind
    for row in _archive_rows():
        sid = str(row.get("session_id") or "").strip()
        if not sid or sid in live_ids or sid in out:
            continue
        if row.get("agent_type") not in (None, "cursor"):
            continue
        kind = normalize_kind(row.get("cursor_chat_kind"))
        if kind:
            out[sid] = kind
    return out
