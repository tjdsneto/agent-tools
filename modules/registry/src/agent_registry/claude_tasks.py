"""Detect whether a Claude Code session still has background tasks in flight.

Claude Code's Stop hook stdin payload only includes ``session_id``,
``transcript_path``, ``cwd``, ``permission_mode``, ``hook_event_name``,
``stop_hook_active``, and ``last_assistant_message`` — it does not list
active background tasks.

Primary detection reads the session transcript JSONL for launched
``run_in_background`` Bash commands, async subagents, and ``Monitor`` watches
that have not yet closed via ``<task-notification>`` (terminal ``<status>``
or ``[Monitor expired``), ``TaskStop``, or Monitor timeout.

When the transcript is unavailable (or to prune OS-backed Bash/Monitor tasks
killed silently via the UI), we inspect child processes of the ``claude``
process, excluding MCP servers, LSP servers, Claude's internal git watcher,
and the hook's own process chain.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from agent_registry import launch, process_parent, usage

_TERMINAL_STATUSES = frozenset({"completed", "failed", "killed", "stopped"})
_TASK_ID_RE = re.compile(r"<task-id>([^<]+)</task-id>")
_TASK_STATUS_RE = re.compile(r"<status>([^<]+)</status>")
_TASK_EVENT_RE = re.compile(r"<event>(.*?)</event>", re.DOTALL)
_START_MARGIN_SECONDS = 5.0
_MONITOR_EXPIRY_GRACE_SECONDS = 5.0

_MCP_TOKEN_RE = re.compile(r"(?:^|[\s/_.-])mcp(?:[\s/_.-]|$)")
_LSP_TOKEN_RE = re.compile(
    r"(?:langserver|language-server|rust-analyzer|gopls|intelephense)"
)
_HOOK_HELPER_RE = re.compile(
    r"(?:registry-hook|hook-log|rename-claude-sessions|play-stop-sound)"
)


def _parse_iso_ts(value: Any) -> float | None:
    if not isinstance(value, str) or not value.strip():
        return None
    s = value.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


def session_process_info(
    session_id: str,
    *,
    sessions_dir: Path | None = None,
) -> tuple[int | None, float | None]:
    """Return ``(pid, started_at_s)`` from ``~/.claude/sessions/*.json`` if present."""
    if not session_id:
        return None, None
    root = sessions_dir if sessions_dir is not None else Path.home() / ".claude" / "sessions"
    if not root.is_dir():
        return None, None
    try:
        paths = sorted(root.glob("*.json"))
    except OSError:
        return None, None
    for path in paths:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict) or data.get("sessionId") != session_id:
            continue
        raw_pid = data.get("pid")
        pid = raw_pid if isinstance(raw_pid, int) and not isinstance(raw_pid, bool) and raw_pid > 0 else None
        raw_started = data.get("startedAt")
        started_s = (
            float(raw_started) / 1000.0
            if isinstance(raw_started, (int, float)) and not isinstance(raw_started, bool) and raw_started > 0
            else None
        )
        return pid, started_s
    return None, None


def _closed_task_id(text: str) -> str | None:
    """Return the task id if this ``<task-notification>`` marks a terminal state."""
    if "<task-notification>" not in text:
        return None
    tid_match = _TASK_ID_RE.search(text)
    if not tid_match:
        return None
    tid = tid_match.group(1).strip()
    if not tid:
        return None
    st_match = _TASK_STATUS_RE.search(text)
    if st_match and st_match.group(1).strip().lower() in _TERMINAL_STATUSES:
        return tid
    ev_match = _TASK_EVENT_RE.search(text)
    if ev_match and "[Monitor expired" in ev_match.group(1):
        return tid
    return None


def _errored_tool_use_ids(content: Any) -> set[str]:
    if not isinstance(content, list):
        return set()
    errored: set[str] = set()
    for block in content:
        if isinstance(block, dict) and block.get("is_error") is True:
            tuid = block.get("tool_use_id")
            if isinstance(tuid, str) and tuid:
                errored.add(tuid)
    return errored


def _first_tool_use_id(content: Any) -> str | None:
    if not isinstance(content, list):
        return None
    for block in content:
        if isinstance(block, dict) and block.get("type") == "tool_result":
            tuid = block.get("tool_use_id")
            if isinstance(tuid, str) and tuid:
                return tuid
    return None


def open_tasks_in_transcript(
    path: Path,
    *,
    min_timestamp: float | None = None,
    now: float | None = None,
) -> list[dict[str, str]] | None:
    """Return open background tasks in ``path``, or ``None`` if unreadable."""
    try:
        fh = path.open(encoding="utf-8", errors="replace")
    except OSError:
        return None

    tool_names: dict[str, str] = {}
    launched: dict[str, dict[str, Any]] = {}
    finished: set[str] = set()
    now_ts = time.time() if now is None else now

    with fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            if not isinstance(obj, dict):
                continue

            kind = obj.get("type")
            ts = _parse_iso_ts(obj.get("timestamp"))
            pre_start = min_timestamp is not None and ts is not None and ts < min_timestamp

            if kind == "assistant":
                msg = obj.get("message")
                content = msg.get("content") if isinstance(msg, dict) else None
                if isinstance(content, list):
                    for block in content:
                        if (
                            isinstance(block, dict)
                            and block.get("type") == "tool_use"
                            and isinstance(block.get("id"), str)
                            and isinstance(block.get("name"), str)
                        ):
                            tool_names[block["id"]] = block["name"]
                continue

            if kind == "queue-operation" and obj.get("operation") == "enqueue":
                content = obj.get("content")
                if isinstance(content, str):
                    closed = _closed_task_id(content)
                    if closed:
                        finished.add(closed)
                continue

            if kind == "attachment":
                att = obj.get("attachment")
                if isinstance(att, dict) and att.get("type") == "queued_command":
                    prompt = att.get("prompt")
                    if isinstance(prompt, str):
                        closed = _closed_task_id(prompt)
                        if closed:
                            finished.add(closed)
                continue

            if kind != "user":
                continue

            msg = obj.get("message")
            content = msg.get("content") if isinstance(msg, dict) else None
            if isinstance(content, str):
                closed = _closed_task_id(content)
                if closed:
                    finished.add(closed)

            res = obj.get("toolUseResult")
            if not isinstance(res, dict):
                continue
            errored = _errored_tool_use_ids(content)
            tuid = _first_tool_use_id(content)
            if tuid and tuid in errored:
                continue
            tool_name = tool_names.get(tuid or "", "")

            if isinstance(res.get("task_id"), str) and res["task_id"].strip():
                if not tool_name or tool_name == "TaskStop":
                    finished.add(res["task_id"].strip())
                continue

            if pre_start:
                continue

            bg_id = res.get("backgroundTaskId")
            if isinstance(bg_id, str) and bg_id.strip():
                launched[bg_id.strip()] = {"kind": "bash", "launched_at": ts}
                continue

            agent_id = res.get("agentId")
            if res.get("isAsync") is True and isinstance(agent_id, str) and agent_id.strip():
                launched[agent_id.strip()] = {"kind": "agent", "launched_at": ts}
                continue

            mon_id = res.get("taskId")
            if isinstance(mon_id, str) and mon_id.strip() and (
                tool_name == "Monitor" or "timeoutMs" in res
            ):
                launched[mon_id.strip()] = {
                    "kind": "monitor",
                    "launched_at": ts,
                    "timeout_ms": res.get("timeoutMs"),
                    "persistent": bool(res.get("persistent")),
                }

    open_tasks: list[dict[str, str]] = []
    for tid, meta in launched.items():
        if tid in finished:
            continue
        if (
            meta["kind"] == "monitor"
            and not meta.get("persistent")
            and isinstance(meta.get("launched_at"), float)
            and isinstance(meta.get("timeout_ms"), (int, float))
            and not isinstance(meta.get("timeout_ms"), bool)
            and now_ts - meta["launched_at"] > (float(meta["timeout_ms"]) / 1000.0) + _MONITOR_EXPIRY_GRACE_SECONDS
        ):
            continue
        open_tasks.append({"id": tid, "kind": meta["kind"]})
    return open_tasks


def _is_ignored_helper(cmd: str) -> bool:
    low = cmd.lower()
    if low.strip().startswith("<defunct>"):
        return True
    if _HOOK_HELPER_RE.search(low):
        return True
    # Claude Code spawns an internal stdin-guarded git helper for status polling.
    if "exec 3<&0;" in low and "/usr/bin/git" in low:
        return True
    # Background Bash commands run inside a shell snapshot; never mask them as MCP/LSP.
    if "shell-snapshots" in low:
        return False
    if _MCP_TOKEN_RE.search(low) or _LSP_TOKEN_RE.search(low):
        return True
    return False


def _read_ps_lines() -> list[str] | None:
    try:
        proc = subprocess.run(
            ["ps", "-eo", "pid=,ppid=,args="],
            capture_output=True,
            text=True,
            check=False,
            timeout=2,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.splitlines()


def has_background_children(
    claude_pid: int,
    *,
    ps_lines: list[str] | None = None,
    exclude_pids: set[int] | None = None,
) -> bool | None:
    """True when ``claude_pid`` has non-MCP/LSP/hook descendants; None if ``ps`` fails or pid missing."""
    if not isinstance(claude_pid, int) or isinstance(claude_pid, bool) or claude_pid <= 0:
        return None
    lines = _read_ps_lines() if ps_lines is None else ps_lines
    if lines is None:
        return None

    seen_pids: set[int] = set()
    children: dict[int, list[tuple[int, str]]] = {}
    for line in lines:
        parts = line.strip().split(None, 2)
        if len(parts) < 2:
            continue
        try:
            pid = int(parts[0])
            ppid = int(parts[1])
        except ValueError:
            continue
        args = parts[2] if len(parts) > 2 else ""
        seen_pids.add(pid)
        children.setdefault(ppid, []).append((pid, args))

    if claude_pid not in seen_pids:
        return None

    skip = set(exclude_pids or ())
    queue = deque(children.get(claude_pid, ()))
    visited = {claude_pid}
    while queue:
        pid, args = queue.popleft()
        if pid in visited or pid in skip:
            continue
        visited.add(pid)
        if _is_ignored_helper(args):
            # Also ignore helper's own children (e.g. `uv tool uvx mcp-grafana` -> `mcp-grafana`).
            continue
        return True
    return False


def _resolve_transcript(
    session_id: str,
    transcript_path: str | Path | None,
    projects_root: Path | None,
) -> Path | None:
    if transcript_path:
        candidate = Path(transcript_path)
        if candidate.is_file():
            return candidate
    if not session_id:
        return None
    root = projects_root if projects_root is not None else Path.home() / ".claude" / "projects"
    matches = usage._claude_files(root, session_id)
    if not matches:
        return None
    matches.sort(key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True)
    return matches[0]


def _default_exclude_pids() -> set[int]:
    own = os.getpid()
    return {own, *process_parent.ancestor_pids(own)}


def has_background_tasks(
    session_id: str,
    *,
    transcript_path: str | Path | None = None,
    pid: int | None = None,
    started_at_ms: int | float | None = None,
    projects_root: Path | None = None,
    sessions_dir: Path | None = None,
    ps_lines: list[str] | None = None,
    exclude_pids: set[int] | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """Return ``{"waiting": bool, "source": str, "tasks": list[dict]}`` for a Claude session."""
    sess_pid, sess_started_s = session_process_info(session_id, sessions_dir=sessions_dir)
    if pid is None:
        pid = sess_pid
    if started_at_ms is not None and not isinstance(started_at_ms, bool):
        started_s: float | None = float(started_at_ms) / 1000.0
    else:
        started_s = sess_started_s

    min_ts = (started_s - _START_MARGIN_SECONDS) if started_s is not None else None
    path = _resolve_transcript(session_id, transcript_path, projects_root)
    exclusions = _default_exclude_pids() if exclude_pids is None else exclude_pids

    if path is not None:
        open_tasks = open_tasks_in_transcript(path, min_timestamp=min_ts, now=now)
        if open_tasks is not None:
            if not open_tasks:
                return {"waiting": False, "source": "transcript", "tasks": []}
            # Subagents run in-process without child OS processes. OS-backed bash/monitor
            # tasks killed silently via the UI leave no transcript marker, so prune them
            # when the live claude pid has zero non-helper descendants.
            if any(t["kind"] == "agent" for t in open_tasks):
                return {"waiting": True, "source": "transcript", "tasks": open_tasks}
            if pid is not None:
                children_alive = has_background_children(
                    pid, ps_lines=ps_lines, exclude_pids=exclusions
                )
                if children_alive is False:
                    return {"waiting": False, "source": "transcript+process", "tasks": []}
            return {"waiting": True, "source": "transcript", "tasks": open_tasks}

    if pid is not None:
        children_alive = has_background_children(
            pid, ps_lines=ps_lines, exclude_pids=exclusions
        )
        if children_alive is True:
            return {"waiting": True, "source": "process", "tasks": []}
        if children_alive is False:
            return {"waiting": False, "source": "process", "tasks": []}

    return {"waiting": False, "source": "none", "tasks": []}


def has_agy_background_tasks(
    session_id: str,
    *,
    pid: int | None = None,
    fully_idle: bool | None = None,
    ps_lines: list[str] | None = None,
    exclude_pids: set[int] | None = None,
) -> dict[str, Any]:
    """Return ``{"waiting": bool, "source": str, "tasks": list[dict]}`` for an agy session.

    When Antigravity's Stop payload carries ``fullyIdle``, it is authoritative:
    ``False`` means background commands or tasks are still in flight (including
    in-process tasks or shared-server commands with no direct OS child), and
    ``True`` means all background work is done. When ``fullyIdle`` is absent,
    fall back to non-helper child processes of the nearest ``agy`` ancestor pid.
    """
    if fully_idle is False:
        return {"waiting": True, "source": "payload", "tasks": []}
    if fully_idle is True:
        return {"waiting": False, "source": "payload", "tasks": []}

    if pid is None:
        try:
            pid = launch.find_agy_pid(os.getpid())
        except Exception:
            pid = None
    exclusions = _default_exclude_pids() if exclude_pids is None else exclude_pids
    if pid is not None:
        children_alive = has_background_children(
            pid, ps_lines=ps_lines, exclude_pids=exclusions
        )
        if children_alive is True:
            return {"waiting": True, "source": "process", "tasks": []}
        if children_alive is False:
            return {"waiting": False, "source": "process", "tasks": []}

    return {"waiting": False, "source": "none", "tasks": []}
