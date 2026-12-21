"""Shared transcript adapters and helpers for Claude Code, Cursor, and Codex.

Used by both glue-miner (pattern aggregation) and session-search (cross-session
lookup). Each source has its own adapter into a normalized per-file shape;
format-level differences stay inside the adapters.
"""

from __future__ import annotations

import json
import os
import pathlib
import re
from typing import Iterator

CLAUDE_PROJECTS_DIR = pathlib.Path.home() / ".claude" / "projects"
CURSOR_PROJECTS_DIR = pathlib.Path.home() / ".cursor" / "projects"
CURSOR_AGENTS_PROJECTS_DIR = pathlib.Path.home() / ".grok" / "agent-host-daemon" / "projects"
CURSOR_CHATS_DIR = pathlib.Path.home() / ".cursor" / "chats"
CURSOR_GROK_SESSIONS_DIR = pathlib.Path.home() / ".grok" / "agent-host-daemon" / "sessions"
CODEX_SESSIONS_DIR = pathlib.Path.home() / ".codex" / "sessions"
ALL_SOURCES = ("claude", "cursor", "codex")


def cursor_classic_root() -> pathlib.Path:
    override = (os.environ.get("CURSOR_PROJECTS_DIR") or "").strip()
    return pathlib.Path(override).expanduser() if override else CURSOR_PROJECTS_DIR


def cursor_agents_root() -> pathlib.Path:
    override = (os.environ.get("CURSOR_AGENTS_PROJECTS_DIR") or "").strip()
    return pathlib.Path(override).expanduser() if override else CURSOR_AGENTS_PROJECTS_DIR


def cursor_jsonl_roots() -> list[tuple[str, pathlib.Path]]:
    """Jsonl stores session tools can search. CLI jsonl lives under the classic root."""
    return [("classic", cursor_classic_root()), ("agents", cursor_agents_root())]


def iter_cursor_jsonl(roots: list[tuple[str, pathlib.Path]] | None = None):
    """Yield (store, path) for Cursor jsonl files in every searchable store."""
    for store, root in roots or cursor_jsonl_roots():
        if not root.exists():
            continue
        for path in root.glob("**/agent-transcripts/**/*.jsonl"):
            yield store, path


def cursor_unread_store_note() -> str:
    return (
        "Cursor jsonl tools open classic and CLI history under ~/.cursor/projects "
        "and Agents history under ~/.grok/agent-host-daemon/projects. They do not "
        "open Grok session sqlite, CLI chats sqlite, or the composer database."
    )


def cursor_claude_only_note(tool: str) -> str:
    return (
        f"{tool} reads Claude Code transcripts only. It cannot see Cursor stores: "
        "~/.cursor/projects, ~/.grok/agent-host-daemon/projects, "
        "~/.grok/agent-host-daemon/sessions, ~/.cursor/chats, or the composer database. "
        "Use `agt sessions search --source cursor` or `agt sessions transcript <id>`."
    )

HOME_PROJECTS = pathlib.Path.home() / "projects"
_PROJECT_NAMES: list[str] | None = None

CURSOR_TOOL_MAP = {"Shell": "Bash"}

# (pattern, keep group 1 as a visible prefix)
SECRET_PATTERNS = [
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}"), False),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"), False),
    (re.compile(r"\bxox[abpr]-[A-Za-z0-9-]{10,}"), False),
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]{16,}"), True),
    (re.compile(r"(?i)((?:password|passwd|token|secret|api[_-]?key)\s*[=:]\s*)['\"]?[^\s'\"$]{8,}"), True),
    (re.compile(r"\b[A-Fa-f0-9]{40,}\b"), False),
]

CMD_IN_OBJ_RE = re.compile(r"""cmd\s*:\s*("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|`(?:[^`\\]|\\.)*`)""")
CMD_STR_RE = re.compile(r"""exec_command\(\s*("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')""")


def redact(text: str) -> str:
    """Mask common tokens and secrets in text."""
    for pat, keep_prefix in SECRET_PATTERNS:
        text = pat.sub((lambda m: m.group(1) + "[REDACTED]") if keep_prefix else "[REDACTED]", text)
    return text


def result_text(content) -> str:
    """Extract plain text from a Claude/Anthropic tool_result content field."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(c.get("text", "") for c in content if isinstance(c, dict))
    return ""


def session_key(path: pathlib.Path) -> str:
    """Subagent transcripts count toward their parent session."""
    if path.parent.name == "subagents":
        return path.parent.parent.name
    return path.stem


def _project_names() -> list[str]:
    global _PROJECT_NAMES
    if _PROJECT_NAMES is None:
        try:
            _PROJECT_NAMES = sorted((p.name for p in HOME_PROJECTS.iterdir() if p.is_dir()), key=len, reverse=True)
        except OSError:
            _PROJECT_NAMES = []
    return _PROJECT_NAMES


def strip_worktree(name: str) -> str:
    """lindris-monorepo-wt-eval643-575a48ea9 -> lindris-monorepo."""
    return re.split(r"-wt-|-worktree", name, maxsplit=1)[0]


def project_from_cwd(cwd: str) -> str:
    """The ~/projects/<name> a cwd sits in, worktrees folded into their repo, else ''."""
    parts = pathlib.Path(cwd or "").parts
    if cwd and cwd.startswith(str(HOME_PROJECTS) + "/") and len(parts) > len(HOME_PROJECTS.parts):
        return strip_worktree(parts[len(HOME_PROJECTS.parts)])
    return ""


def project_from_marker(folder: str, marker: str = "-projects-") -> str:
    """Resolve a flattened launch-cwd folder ('...-projects-lindris-monorepo-local-...') to a repo."""
    if marker not in folder:
        return folder.lstrip("-") or "?"
    rest = folder.split(marker, 1)[1]
    for name in _project_names():
        if rest == name or rest.startswith(name + "-"):
            return strip_worktree(name)
    return strip_worktree(rest.split("-", 1)[0])


def project_of(entry: dict, path: pathlib.Path) -> str:
    """Project = the ~/projects/<name> the session ran in, worktrees folded into their repo."""
    from_cwd = project_from_cwd(entry.get("cwd") or "")
    if from_cwd:
        return from_cwd
    folder = path.parent.parent.name if path.parent.name == "subagents" else path.parent.name
    return project_from_marker(folder)


def cursor_project(path: pathlib.Path) -> str:
    """Resolve project name from a Cursor agent-transcripts path."""
    parts = path.parts
    if "agent-transcripts" in parts:
        i = parts.index("agent-transcripts")
        if i >= 1:
            return project_from_marker(parts[i - 1], marker="projects-")
    if "projects" in parts:
        i = parts.index("projects")
        if i + 1 < len(parts):
            return project_from_marker(parts[i + 1], marker="projects-")
    return "?"


def iter_jsonl(path: pathlib.Path) -> Iterator[dict]:
    """Yield parsed JSON dict entries from a JSONL file, skipping malformed lines."""
    with path.open(encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(entry, dict):
                yield entry


def iter_claude_events(path: pathlib.Path) -> Iterator[dict]:
    """Fast-prefiltered iterator for Claude tool_use / tool_result / hook error lines."""
    with path.open(encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if '"tool_use"' not in line and '"tool_result"' not in line and "hook_non_blocking_error" not in line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(entry, dict):
                yield entry


def scan_claude_file(path: pathlib.Path):
    """Return (calls, results, hook_errors, project) for one Claude transcript."""
    calls = []
    results = {}
    hook_errors = []
    project = None
    for entry in iter_claude_events(path):
        if project is None and entry.get("cwd"):
            project = project_of(entry, path)
        msg = entry.get("message") or {}
        content = msg.get("content")
        if isinstance(content, list):
            for c in content:
                if not isinstance(c, dict):
                    continue
                if c.get("type") == "tool_use":
                    calls.append({"id": c.get("id"), "name": c.get("name"), "input": c.get("input") or {}})
                elif c.get("type") == "tool_result":
                    results[c.get("tool_use_id")] = {"is_error": bool(c.get("is_error")), "text": result_text(c.get("content"))[:2000]}
        att = entry.get("attachment") or {}
        if att.get("type") == "hook_non_blocking_error":
            stderr = (att.get("stderr") or "").replace("Failed with non-blocking status code: ", "")
            hook_errors.append((att.get("hookName") or att.get("hookEvent") or "?", stderr.strip()[:160]))
    return calls, results, hook_errors, project or project_of({}, path)


def _cursor_call(block: dict, idx: int) -> dict:
    name = block.get("name", "")
    raw = block.get("input")
    inp = dict(raw) if isinstance(raw, dict) else {}
    if name == "Write":
        if "contents" in inp and "content" not in inp:
            inp["content"] = inp.pop("contents")
        if "path" in inp and "file_path" not in inp:
            inp["file_path"] = inp.get("path")
    return {"id": f"c{idx}", "name": CURSOR_TOOL_MAP.get(name, name), "raw_name": name, "input": inp}


def scan_cursor_file(path: pathlib.Path):
    """Return (calls, results, hook_errors, project) for one Cursor transcript."""
    calls, idx = [], 0
    with path.open(encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if '"tool_use"' not in line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            content = (entry.get("message") or {}).get("content")
            if not isinstance(content, list):
                continue
            for b in content:
                if isinstance(b, dict) and b.get("type") == "tool_use":
                    c = _cursor_call(b, idx)
                    calls.append({"id": c["id"], "name": c["name"], "input": c["input"]})
                    idx += 1
    return calls, {}, [], cursor_project(path)


def _js_unescape(s: str) -> str:
    return (
        s.replace("\\n", "\n")
        .replace("\\t", "\t")
        .replace("\\r", "")
        .replace('\\"', '"')
        .replace("\\'", "'")
        .replace("\\/", "/")
        .replace("\\\\", "\\")
    )


def extract_codex_cmds(js: str) -> list[str]:
    """Shell commands lifted from a Codex `exec` JS body, in order, de-duplicated."""
    raw = [m.group(1)[1:-1] for m in CMD_IN_OBJ_RE.finditer(js or "")]
    raw += [m.group(1)[1:-1] for m in CMD_STR_RE.finditer(js or "")]
    seen, out = set(), []
    for c in map(_js_unescape, raw):
        if c and c not in seen:
            seen.add(c)
            out.append(c)
    return out


def codex_output_text(output) -> str:
    """Extract plain text from a Codex tool output payload."""
    if isinstance(output, str):
        return output
    if isinstance(output, list):
        return "\n".join(c.get("text", "") for c in output if isinstance(c, dict))
    return ""


def scan_codex_file(path: pathlib.Path):
    """Return (calls, results, hook_errors, project, session_id) for one Codex rollout."""
    calls, results, project, sid = [], {}, "", path.stem
    with path.open(encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if '"type"' not in line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            t, p = entry.get("type"), entry.get("payload") or {}
            if t == "session_meta":
                project = project or project_from_cwd(p.get("cwd") or "")
                sid = p.get("session_id") or sid
            elif t == "turn_context" and not project:
                project = project_from_cwd(p.get("cwd") or "")
            elif t == "response_item":
                pt = p.get("type")
                if pt in ("custom_tool_call", "function_call"):
                    body = p.get("input") if isinstance(p.get("input"), str) else (p.get("arguments") or "")
                    cid = p.get("call_id") or p.get("id") or f"x{len(calls)}"
                    for j, cmd in enumerate(extract_codex_cmds(body)):
                        calls.append({"id": f"{cid}#{j}", "name": "Bash", "input": {"command": cmd, "description": ""}})
                elif pt in ("custom_tool_call_output", "function_call_output"):
                    cid = p.get("call_id")
                    if cid:
                        results[f"{cid}#0"] = {"is_error": False, "text": codex_output_text(p.get("output"))[:2000]}
    return calls, results, [], project or "?", sid


# ── search-oriented transcript normalization ──────────────────────────────────


def _format_tool_input(inp) -> str:
    if isinstance(inp, str):
        return inp
    if isinstance(inp, dict):
        parts = []
        for key in ("command", "description", "file_path", "path", "pattern", "query", "url", "skill"):
            val = inp.get(key)
            if isinstance(val, str) and val:
                parts.append(val)
        if parts:
            return " ".join(parts)
        return json.dumps(inp, ensure_ascii=False)
    return ""


def _extract_content_chunks(content, tools: list[str], tool_aliases: set[str], chunks: list[tuple[str, str]], default_kind: str):
    if isinstance(content, str):
        if content.strip():
            chunks.append((default_kind, content))
        return
    if not isinstance(content, list):
        return
    for block in content:
        if isinstance(block, str):
            if block.strip():
                chunks.append((default_kind, block))
            continue
        if not isinstance(block, dict):
            continue
        btype = block.get("type")
        if btype in ("text", "input_text", "output_text"):
            txt = block.get("text")
            if isinstance(txt, str) and txt.strip():
                chunks.append((default_kind, txt))
        elif btype == "tool_use":
            raw_name = block.get("name") or ""
            norm_name = CURSOR_TOOL_MAP.get(raw_name, raw_name)
            for tname in (norm_name, raw_name):
                if tname and tname not in tool_aliases:
                    tool_aliases.add(tname)
            if norm_name and norm_name not in tools:
                tools.append(norm_name)
            inp_text = _format_tool_input(block.get("input"))
            combined = f"{raw_name} {inp_text}".strip() if raw_name else inp_text
            if combined:
                chunks.append(("tool", combined))
        elif btype == "tool_result":
            txt = result_text(block.get("content"))
            if txt.strip():
                chunks.append(("result", txt))


def _record_host(entry: dict, hosts: list[str]):
    h = entry.get("host")
    if isinstance(h, str) and h.strip() and h.strip() not in hosts:
        hosts.append(h.strip())


def _record_entry_tools(entry: dict, tools: list[str], tool_aliases: set[str]):
    t = entry.get("tool")
    if isinstance(t, str) and t.strip():
        name = t.strip()
        norm = CURSOR_TOOL_MAP.get(name, name)
        if norm not in tools:
            tools.append(norm)
        tool_aliases.update((norm, name))
    ts = entry.get("tools")
    if isinstance(ts, list):
        for item in ts:
            name = item.get("name") if isinstance(item, dict) else item
            if isinstance(name, str) and name.strip():
                norm = CURSOR_TOOL_MAP.get(name.strip(), name.strip())
                if norm not in tools:
                    tools.append(norm)
                tool_aliases.update((norm, name.strip()))


def detect_source(path: pathlib.Path) -> str:
    """Infer transcript source ('claude', 'cursor', 'codex') from path or first entries."""
    parts = set(path.parts)
    if "agent-transcripts" in parts or ".cursor" in parts:
        return "cursor"
    if path.name.startswith("rollout-") or ".codex" in parts:
        return "codex"
    for entry in iter_jsonl(path):
        if entry.get("type") in ("session_meta", "turn_context", "response_item", "event_msg") and "payload" in entry:
            return "codex"
        if "role" in entry and "type" not in entry:
            return "cursor"
        return "claude"
    return "claude"


def read_transcript(path: pathlib.Path, source: str | None = None) -> dict:
    """Parse one transcript file into a normalized dict for cross-session search.

    Missing metadata fields (`host`, `title`, `cwd`, `tools`, `last_active`) are
    represented cleanly as `None` or `[]` so callers never fail on sparse transcripts.
    """
    src = source or detect_source(path)
    sid = session_key(path) if src == "claude" else path.stem
    project = cursor_project(path) if src == "cursor" else ""
    cwd: str | None = None
    title: str | None = None
    last_active: str | None = None
    hosts: list[str] = []
    tools: list[str] = []
    tool_aliases: set[str] = set()
    chunks: list[tuple[str, str]] = []

    for entry in iter_jsonl(path):
        _record_host(entry, hosts)
        _record_entry_tools(entry, tools, tool_aliases)
        ts = entry.get("timestamp")
        if isinstance(ts, str) and ts:
            last_active = ts

        if src == "codex":
            t, p = entry.get("type"), entry.get("payload") or {}
            if isinstance(p, dict):
                _record_host(p, hosts)
                _record_entry_tools(p, tools, tool_aliases)
            if t == "session_meta" and isinstance(p, dict):
                sid = p.get("session_id") or sid
                if not cwd and p.get("cwd"):
                    cwd = p["cwd"]
                if not project:
                    project = project_from_cwd(p.get("cwd") or "")
                if not title and isinstance(p.get("title"), str) and p["title"].strip():
                    title = p["title"].strip()
            elif t == "turn_context" and isinstance(p, dict):
                if not cwd and p.get("cwd"):
                    cwd = p["cwd"]
                if not project:
                    project = project_from_cwd(p.get("cwd") or "")
            elif t == "response_item" and isinstance(p, dict):
                pt = p.get("type")
                if pt == "message":
                    role = p.get("role") or "assistant"
                    _extract_content_chunks(p.get("content"), tools, tool_aliases, chunks, role)
                elif pt in ("custom_tool_call", "function_call"):
                    raw_name = p.get("name") or ""
                    body = p.get("input") if isinstance(p.get("input"), str) else (p.get("arguments") or "")
                    cmds = extract_codex_cmds(body)
                    if cmds:
                        if "Bash" not in tools:
                            tools.append("Bash")
                        tool_aliases.add("Bash")
                    if raw_name:
                        if raw_name not in tools and not cmds:
                            tools.append(raw_name)
                        tool_aliases.add(raw_name)
                    tool_text = " ".join(cmds) if cmds else str(body)
                    combined = f"{raw_name} {tool_text}".strip()
                    if combined:
                        chunks.append(("tool", combined))
                elif pt in ("custom_tool_call_output", "function_call_output"):
                    txt = codex_output_text(p.get("output"))
                    if txt.strip():
                        chunks.append(("result", txt))
            elif t == "event_msg" and isinstance(p, dict):
                for key in ("last_agent_message", "message", "text"):
                    val = p.get(key)
                    if isinstance(val, str) and val.strip():
                        chunks.append(("assistant", val))
                        break
            continue

        if not cwd and isinstance(entry.get("cwd"), str) and entry["cwd"]:
            cwd = entry["cwd"]
        if src == "claude" and not project and entry.get("cwd"):
            project = project_of(entry, path)

        if entry.get("type") == "custom-title":
            tval = entry.get("customTitle") or entry.get("title")
            if isinstance(tval, str) and tval.strip():
                title = tval.strip()
                chunks.append(("title", title))
            continue

        if not title and isinstance(entry.get("title"), str) and entry["title"].strip():
            title = entry["title"].strip()
            chunks.append(("title", title))

        msg = entry.get("message")
        role = entry.get("role") or entry.get("type") or "message"
        if isinstance(msg, dict) and "content" in msg:
            _extract_content_chunks(msg.get("content"), tools, tool_aliases, chunks, str(role))
        elif "content" in entry:
            _extract_content_chunks(entry.get("content"), tools, tool_aliases, chunks, str(role))
        elif isinstance(entry.get("text"), str) and entry["text"].strip():
            chunks.append((str(role), entry["text"]))

    if src == "claude" and not project:
        project = project_of({}, path)
    elif not project:
        project = "?"

    return {
        "session_id": sid,
        "source": src,
        "project": project,
        "host": hosts[0] if hosts else None,
        "hosts": hosts,
        "title": title,
        "cwd": cwd,
        "last_active": last_active,
        "tools": tools,
        "tool_aliases": sorted(tool_aliases),
        "chunks": chunks,
        "path": str(path),
    }
