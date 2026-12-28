from __future__ import annotations

import errno
import http.client
import json
import os
import shutil
import signal
import socket
import subprocess
import threading
import time
import traceback
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

from agent_registry import archive, doctor, lifecycle, ops, store, summarize, transport, usage
from agent_registry.constants import (
    DAEMON_SERVICE,
    EVICT_SECONDS,
    EXIT_IO,
    EXIT_NOT_FOUND,
    EXIT_OK,
    EXIT_USAGE,
)
from agent_registry.dashboard import DashboardHandler, _request_hostname
from agent_registry.store import CorruptRegistryError, registry_path

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def _reg_dir() -> Path:
    return registry_path().parent


def _write_identity(port: int) -> None:
    directory = _reg_dir()
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "daemon.pid").write_text(str(os.getpid()), encoding="utf-8")
    (directory / "daemon.port").write_text(str(port), encoding="utf-8")


def _clear_identity() -> None:
    for name in ("daemon.pid", "daemon.port"):
        path = _reg_dir() / name
        try:
            path.unlink()
        except FileNotFoundError:
            pass


def _is_json_content_type(value: str | None) -> bool:
    if not value:
        return False
    media_type = value.split(";", 1)[0].strip().lower()
    return media_type == "application/json"



def _require_str(params: dict, name: str) -> str:
    value = params[name]
    if not isinstance(value, str):
        raise TypeError(f"{name} must be a string")
    return value


def _older_than_days(value: str) -> int:
    from agent_registry.cli import _parse_older_than

    return _parse_older_than(value)


def _session_by_id(session_id: str):
    """Live row for a public session id. A registry_id in the request is ignored."""
    for session in store.load().sessions:
        if session.session_id == session_id:
            return session
    return None


def _apply_harness_models(models: dict[str, str]) -> bool:
    changed = False
    for session_id, model in models.items():
        session = _session_by_id(session_id)
        if session is None:
            continue
        current = (session.model or "").strip() or None
        if current == model:
            continue
        try:
            ops.update(session.registry_id, model=model, touch_ping=False)
            changed = True
        except Exception:
            continue
    return changed


def _sync_claude_models_for_rows(rows: list[dict]) -> bool:
    """Fill or refresh Claude models from the newest jsonl assistant turn.

    Claude hooks often omit model in the payload. Both /api/live and the ``list``
    op (used by ``poll``) call this helper so models stay fresh without a live
    board. Cap scans per poll; prefer sessions with a pid.
    """
    seen: set[str] = set()
    candidates: list[dict] = []
    for view in rows:
        if view.get("agent_type") != "claude":
            continue
        session_id = view.get("session_id")
        if not session_id or session_id in seen:
            continue
        seen.add(session_id)
        candidates.append(view)
    if not candidates:
        return False
    candidates.sort(key=lambda v: (0 if v.get("pid") else 1))
    models: dict[str, str] = {}
    for view in candidates[:40]:
        session_id = view["session_id"]
        try:
            model = usage.claude_session_model(session_id)
        except Exception:
            continue
        if model:
            models[session_id] = model
    if not models:
        return False
    return _apply_harness_models(models)


def _intent_title(view: dict) -> str:
    intent = view.get("intent")
    if not isinstance(intent, dict):
        return ""
    title = intent.get("title")
    return title.strip() if isinstance(title, str) else ""


def _title_is_fallback(view: dict) -> bool:
    """True when the row has no title, or only an intent/first-prompt stand-in.

    A harness title (Claude jsonl custom/ai title, Cursor composer name) should
    replace either stand-in. First-prompt equality is checked only for short
    Claude titles (at most the first-prompt cap) so long harness titles skip
    the extra jsonl read.
    """
    title = (view.get("title") or "").strip()
    if not title:
        return True
    if title == _intent_title(view):
        return True
    if (
        view.get("agent_type") == "claude"
        and view.get("session_id")
        and len(title) <= usage.FIRST_PROMPT_TITLE_MAX
    ):
        try:
            prompt = usage.claude_session_first_prompt(view["session_id"])
        except Exception:
            return False
        return bool(prompt) and title == prompt
    return False


def _prepare_command(op: str, params: Any):
    """Read op params. KeyError and TypeError here are client usage errors.

    The returned callable performs the operation, so a later bug inside
    lifecycle is not reported as a bad param.
    """
    if not isinstance(params, dict):
        raise TypeError("params must be an object")
    if op == "ensure":
        agent_type = params["agent_type"]
        session_id = params["session_id"]
        directory = params["directory"]
        for name, value in (
            ("agent_type", agent_type),
            ("session_id", session_id),
            ("directory", directory),
        ):
            if not isinstance(value, str):
                raise TypeError(f"{name} must be a string")
        kwargs = {
            "parent_session": params.get("parent_session"),
            "model": params.get("model"),
            "title": params.get("title"),
            "replace": not params.get("no_replace", False),
            "peer_name": params.get("peer_name"),
            "socket": params.get("socket"),
            "pid": params.get("pid"),
            "peer_status": params.get("peer_status"),
            "provider": params.get("provider"),
            "conversation_id": params.get("conversation_id"),
            "cursor_chat_kind": params.get("cursor_chat_kind"),
            "cursor_version": params.get("cursor_version"),
            "transcript_path": params.get("transcript_path"),
            "record_launch": bool(params.get("record_launch")),
            "launch_pid": params.get("launch_pid"),
        }

        def run() -> tuple[int, Any, str | None]:
            result = lifecycle.ensure(agent_type, session_id, directory, **kwargs)
            session = result["session"]
            if not isinstance(session, dict):
                session = session.to_dict()
            return EXIT_OK, {"created": result["created"], "session": session}, None

        return run
    if op == "list":

        def run() -> tuple[int, Any, str | None]:
            active, stale = ops.list_split()
            if _sync_claude_models_for_rows(active + stale):
                active, stale = ops.list_split()
            return EXIT_OK, {"active": active, "stale": stale}, None

        return run
    if op == "end":
        agent_type = params["agent_type"]
        session_id = params["session_id"]

        def run() -> tuple[int, Any, str | None]:
            return EXIT_OK, lifecycle.end(
                agent_type,
                session_id,
                directory=params.get("directory"),
                model=params.get("model"),
                cursor_version=params.get("cursor_version"),
                transcript_path=params.get("transcript_path"),
            ), None

        return run
    if op == "register":
        agent_type = _require_str(params, "agent_type")
        session_id = _require_str(params, "session_id")
        directory = _require_str(params, "directory")

        def run() -> tuple[int, Any, str | None]:
            session = ops.register(
                agent_type=agent_type,
                session_id=session_id,
                directory=directory,
                parent_session_id=params.get("parent_session"),
                model=params.get("model"),
                title=params.get("title"),
                peer_name=params.get("peer_name"),
                socket=params.get("socket"),
                pid=params.get("pid"),
                peer_status=params.get("peer_status"),
                provider=params.get("provider"),
                conversation_id=params.get("conversation_id"),
                cursor_chat_kind=params.get("cursor_chat_kind"),
                replace=params.get("replace", False),
            )
            return EXIT_OK, session.to_dict(), None

        return run
    if op == "update":
        registry_id = _require_str(params, "registry_id")
        patches = {
            key: params.get(key)
            for key in (
                "status",
                "summary",
                "title",
                "issue",
                "pr_title",
                "pr_url",
                "branch",
                "directory",
                "model",
                "provider",
                "conversation_id",
                "cursor_chat_kind",
                "goflow_timer_id",
                "parent_session_id",
            )
        }
        for key in (
            "clear_issue",
            "clear_pr",
            "clear_branch",
            "clear_goflow_timer",
            "clear_summary",
            "clear_parent_session",
            "clear_model",
            "clear_title",
            "clear_provider",
            "clear_conversation_id",
        ):
            patches[key] = params.get(key, False)

        def run() -> tuple[int, Any, str | None]:
            return EXIT_OK, ops.update(registry_id, **patches).to_dict(), None

        return run
    if op == "ping":
        registry_id = _require_str(params, "registry_id")

        def run() -> tuple[int, Any, str | None]:
            session = ops.ping(
                registry_id,
                model=params.get("model"),
                title=params.get("title"),
                provider=params.get("provider"),
                conversation_id=params.get("conversation_id"),
                cursor_chat_kind=params.get("cursor_chat_kind"),
            )
            return EXIT_OK, session.to_dict(), None

        return run
    if op == "unregister":
        registry_id = _require_str(params, "registry_id")

        def run() -> tuple[int, Any, str | None]:
            ops.unregister(registry_id)
            return EXIT_OK, {"ok": True}, None

        return run
    if op == "prune":
        dry_run = params.get("dry_run", False)
        yes = params.get("yes", False)

        def run() -> tuple[int, Any, str | None]:
            return EXIT_OK, ops.prune(dry_run=dry_run, yes=yes), None

        return run
    if op == "heartbeat":
        agent_type = _require_str(params, "agent_type")
        session_id = _require_str(params, "session_id")

        def run() -> tuple[int, Any, str | None]:
            return EXIT_OK, lifecycle.heartbeat(
                agent_type,
                session_id,
                model=params.get("model"),
                title=params.get("title"),
                peer_name=params.get("peer_name"),
                socket=params.get("socket"),
                pid=params.get("pid"),
                peer_status=params.get("peer_status"),
                status=params.get("status"),
                provider=params.get("provider"),
                conversation_id=params.get("conversation_id"),
                cursor_chat_kind=params.get("cursor_chat_kind"),
                cursor_version=params.get("cursor_version"),
                transcript_path=params.get("transcript_path"),
            ), None

        return run
    if op == "self":
        agent_type = _require_str(params, "agent_type")
        session_id = _require_str(params, "session_id")

        def run() -> tuple[int, Any, str | None]:
            view = lifecycle.self_view(agent_type, session_id)
            if view is None:
                return EXIT_NOT_FOUND, None, "session not found"
            return EXIT_OK, view, None

        return run
    if op == "summarize":
        agent_type = _require_str(params, "agent_type")
        session_id = _require_str(params, "session_id")

        def run() -> tuple[int, Any, str | None]:
            result = summarize.summarize_sidecar(
                agent_type,
                session_id,
                transcript_path=params.get("transcript"),
                force=params.get("force", False),
            )
            return EXIT_OK, result, None

        return run
    if op == "archive_list":
        reason = params.get("reason")
        limit = params.get("limit", 100)
        if limit is not None and not isinstance(limit, int):
            raise TypeError("limit must be an int")

        def run() -> tuple[int, Any, str | None]:
            events = [
                archive.public_event(event)
                for event in archive.list_events(reason=reason, limit=limit)
            ]
            return EXIT_OK, events, None

        return run
    if op == "archive_show":
        session_id = _require_str(params, "session_id")
        full = params.get("full", False)

        def run() -> tuple[int, Any, str | None]:
            match = None
            for event in reversed(archive.read_events()):
                sess = event.get("session") or {}
                if sess.get("session_id") == session_id:
                    match = event
                    break
            if match is None:
                return EXIT_NOT_FOUND, None, "session not found"
            shown = match if full else archive.public_event(match)
            return EXIT_OK, shown, None

        return run
    if op == "archive_purge":
        older_than = _require_str(params, "older_than")
        yes = params.get("yes", False)

        def run() -> tuple[int, Any, str | None]:
            days = _older_than_days(older_than)
            return EXIT_OK, archive.purge_older_than(days=days, yes=yes), None

        return run
    if op == "resolve":
        session_id = _require_str(params, "session_id")

        def run() -> tuple[int, Any, str | None]:
            return EXIT_OK, transport.resolve_session(session_id), None

        return run
    if op == "wake":
        session_id = _require_str(params, "session_id")
        message = _require_str(params, "message")

        def run() -> tuple[int, Any, str | None]:
            result = transport.wake(session_id, message)
            code = EXIT_OK if result.get("result") in {"landed", "already_awake"} else EXIT_USAGE
            return code, result, None

        return run
    if op == "status":

        def run() -> tuple[int, Any, str | None]:
            return EXIT_OK, doctor.status_payload(), None

        return run
    if op == "doctor":

        def run() -> tuple[int, Any, str | None]:
            result = doctor.collect()
            code = EXIT_OK if result["ok"] else EXIT_IO
            return code, result, None

        return run
    if op == "archive_session":
        session_id = _require_str(params, "session_id")

        def run() -> tuple[int, Any, str | None]:
            session = _session_by_id(session_id)
            if session is None:
                return EXIT_NOT_FOUND, None, "session not found"
            try:
                ops.unregister(session.registry_id)
            except ops.UnknownRegistryIdError:
                return EXIT_NOT_FOUND, None, "session not found"
            return EXIT_OK, {"ok": True, "session_id": session_id}, None

        return run
    if op == "delete_session":
        session_id = _require_str(params, "session_id")

        def run() -> tuple[int, Any, str | None]:
            session = _session_by_id(session_id)
            if session is None:
                return EXIT_NOT_FOUND, None, "session not found"
            try:
                ops.delete(session.registry_id)
            except ops.UnknownRegistryIdError:
                return EXIT_NOT_FOUND, None, "session not found"
            return EXIT_OK, {"ok": True, "session_id": session_id}, None

        return run
    if op == "kill_session":
        session_id = _require_str(params, "session_id")

        def run() -> tuple[int, Any, str | None]:
            session = _session_by_id(session_id)
            if session is None:
                return EXIT_NOT_FOUND, None, "session not found"
            pid = session.pid
            if pid is None or usage.sample_process(pid) is None:
                return EXIT_USAGE, None, "no live pid"
            try:
                os.kill(pid, signal.SIGTERM)
            except ProcessLookupError:
                return EXIT_USAGE, None, "no live pid"
            try:
                ops.unregister(session.registry_id)
            except ops.UnknownRegistryIdError:
                pass
            return EXIT_OK, {"ok": True, "session_id": session_id}, None

        return run
    if op == "send_session":
        session_id = _require_str(params, "session_id")
        message = _require_str(params, "message")
        if not message.strip():
            raise TypeError("message must be non-empty")

        def run() -> tuple[int, Any, str | None]:
            result = transport.wake(session_id, message)
            code = EXIT_OK if result.get("result") in {"landed", "already_awake"} else EXIT_USAGE
            return code, result, None

        return run
    if op == "open_workspace":
        session_id = _require_str(params, "session_id")

        def run() -> tuple[int, Any, str | None]:
            session = _session_by_id(session_id)
            if session is None:
                return EXIT_NOT_FOUND, None, "session not found"
            directory = (session.directory or "").strip()
            if not directory:
                return EXIT_USAGE, None, "directory missing"
            path = Path(directory).expanduser()
            try:
                path = path.resolve()
            except OSError:
                return EXIT_USAGE, None, "directory missing"
            if not path.exists():
                return EXIT_USAGE, None, "directory missing"
            try:
                opened = _open_path_in_cursor(path)
            except OSError as e:
                return EXIT_IO, None, str(e)
            if not opened:
                return EXIT_USAGE, None, "could not open workspace"
            return EXIT_OK, {"ok": True, "session_id": session_id, "directory": str(path)}, None

        return run
    return None


def _open_path_in_cursor(path: Path) -> bool:
    """Open a folder/file in Cursor (workspace-only; does not select a chat)."""
    target = str(path)
    cursor = shutil.which("cursor")
    if cursor:
        proc = subprocess.run(
            [cursor, "-r", target],
            capture_output=True,
            text=True,
            check=False,
            timeout=20,
        )
        if proc.returncode == 0:
            return True
    app = Path("/Applications/Cursor.app")
    if app.is_dir():
        proc = subprocess.run(
            ["open", "-a", "Cursor", target],
            capture_output=True,
            text=True,
            check=False,
            timeout=20,
        )
        return proc.returncode == 0
    return False


def dispatch(op: str, params: dict) -> tuple[int, Any, str | None]:
    try:
        command = _prepare_command(op, params)
    except (KeyError, TypeError) as e:
        return EXIT_USAGE, None, str(e)
    if command is None:
        return EXIT_USAGE, None, f"unknown op {op}"
    return command()


_INTERRUPT_SCAN_CAP = 40


def attach_interrupt_reasons(views: dict[str, list]) -> None:
    """Mark Claude rows whose newest turn is still an interrupt.

    Every row with a pid is checked. Rows without a pid are checked until
    ``_INTERRUPT_SCAN_CAP`` of them have been read, so a live out-of-tokens
    session is not hidden behind older closed rows.
    """
    grouped: dict[str, list[dict]] = {}
    ordered: list[dict] = []
    live_ids: set[str] = set()
    for name in ("active", "stale", "attention"):
        for view in views.get(name) or []:
            if view.get("agent_type") != "claude":
                continue
            session_id = view.get("session_id")
            if not session_id:
                continue
            if view.get("pid"):
                live_ids.add(session_id)
            bucket = grouped.get(session_id)
            if bucket is None:
                grouped[session_id] = [view]
                ordered.append(view)
            else:
                bucket.append(view)
    ordered.sort(key=lambda view: 0 if view.get("session_id") in live_ids else 1)
    quiet_budget = _INTERRUPT_SCAN_CAP
    for view in ordered:
        session_id = view["session_id"]
        if session_id not in live_ids:
            if quiet_budget <= 0:
                break
            quiet_budget -= 1
        try:
            reason = usage.claude_interrupt_reason(session_id)
        except Exception:
            reason = None
        if not reason:
            continue
        for sibling in grouped[session_id]:
            sibling["interrupt_reason"] = reason



# Board pollers that ask for the same registry state this close together share
# one /api/live build instead of each rescanning transcripts, sqlite and ps.
_LIVE_SHARE_SECONDS = 1.0


class _LiveBuild:
    """One /api/live body, built for the registry state named by `key`."""

    def __init__(self, key: tuple[str, tuple[int, int] | None]) -> None:
        self.key = key
        self.done = threading.Event()
        self.body: bytes | None = None
        self.error: BaseException | None = None
        self.finished_at = 0.0
        self.shared = 0  # requests served by this build besides the one that ran it

    def serves(self, key: tuple[str, tuple[int, int] | None], now: float) -> bool:
        if key != self.key:
            return False
        if not self.done.is_set():
            return True
        return self.error is None and now - self.finished_at < _LIVE_SHARE_SECONDS


_live_lock = threading.Lock()
_live_build: _LiveBuild | None = None


def _live_key() -> tuple[str, tuple[int, int] | None]:
    return (str(registry_path()), _registry_signature())


def shared_live_body(build: Callable[[], bytes]) -> bytes:
    """The /api/live body, shared by pollers that see the same registry.

    A request joins the build in flight, or reuses one that finished less than
    _LIVE_SHARE_SECONDS ago, only when registry.json has not changed since that
    build started. A registry write therefore always gets a fresh build.
    """
    global _live_build
    key = _live_key()
    with _live_lock:
        entry = _live_build
        if entry is not None and entry.serves(key, time.monotonic()):
            entry.shared += 1
            owner = False
        else:
            entry = _LiveBuild(key)
            _live_build = entry
            owner = True
    if not owner:
        entry.done.wait()
        if entry.error is not None:
            raise entry.error
        return entry.body  # type: ignore[return-value]
    try:
        entry.body = build()
    except BaseException as e:
        entry.error = e
        raise
    finally:
        entry.finished_at = time.monotonic()
        entry.done.set()
    return entry.body  # type: ignore[return-value]


def _reset_live_share() -> None:
    global _live_build
    with _live_lock:
        _live_build = None


class DaemonHandler(DashboardHandler):
    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/health":
            self._json({"ok": True, "service": DAEMON_SERVICE})
            return
        if path == "/api/events":
            self._serve_events()
            return
        super().do_GET()

    def _serve_events(self) -> None:
        """Tell the board when registry.json changes. Same rev again is a heartbeat."""
        self.close_connection = False
        try:
            self.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError:
            pass
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        with _feed_condition:
            rev = _feed_revision
        try:
            self._write_event(rev)
            while not _stop_background.is_set():
                nxt = wait_revision(rev, 15)
                if _stop_background.is_set():
                    return
                if nxt is None:
                    self._write_event(rev)
                    continue
                rev = nxt
                self._write_event(rev)
        except (BrokenPipeError, ConnectionResetError, TimeoutError, OSError):
            return

    def _write_event(self, rev: int) -> None:
        self.wfile.write(b"data: " + json.dumps({"rev": rev}).encode("utf-8") + b"\n\n")
        self.wfile.flush()

    def _serve_live(self) -> None:
        self._json_bytes(shared_live_body(self._build_live_body))

    def _build_session_payload(self, sid: str) -> dict[str, Any]:
        payload = super()._build_session_payload(sid)
        if not payload.get("found"):
            return payload
        sess = payload.get("session")
        if not isinstance(sess, dict) or sess.get("state") == "ended":
            return payload
        agent_type = str(sess.get("agent_type") or "").lower()
        if agent_type == "cursor":
            try:
                if sid in usage.open_cursor_chats():
                    sess["cursor_open"] = True
            except Exception:
                pass
            if not sess.get("title"):
                try:
                    title = usage.cursor_composer_names({sid}).get(sid)
                    if title:
                        sess["title"] = title
                except Exception:
                    pass
        elif agent_type == "claude":
            attach_interrupt_reasons({"active": [sess], "stale": [], "attention": []})
            if not sess.get("model"):
                try:
                    model = usage.claude_session_model(sid)
                    if model:
                        sess["model"] = model
                except Exception:
                    pass
        return payload

    def _build_live_body(self) -> bytes:
        return json.dumps(self._live_payload()).encode("utf-8")

    def _live_payload(self) -> dict[str, Any]:
        try:
            ops.evict_dead_pids()
        except Exception:
            traceback.print_exc()
        try:
            views = ops.live_views()
        except CorruptRegistryError:
            return {"active": [], "stale": [], "attention": [], "corrupt": True}
        try:
            open_chats = usage.open_cursor_chats()
        except Exception:
            open_chats = {}
        views = self._include_open_cursor_chats(views, open_chats)
        views = self._sync_cursor_titles(views)
        views = self._sync_claude_titles(views)
        views = self._sync_intent_titles(views)
        views = self._sync_first_prompt_titles(views)
        views = self._sync_process_slash_titles(views)
        views = self._sync_codex_ana_titles(views)
        views = self._sync_claude_models(views)
        open_ids = set(open_chats)
        # A stale or blocked row sits in two lists as one object: sample it once.
        sampled: set[int] = set()
        for name in ("active", "stale", "attention"):
            for view in views[name]:
                if id(view) in sampled:
                    continue
                sampled.add(id(view))
                usage.attach_usage(view)
                if (
                    view.get("agent_type") == "cursor"
                    and view.get("session_id") in open_ids
                ):
                    view["cursor_open"] = True
        attach_interrupt_reasons(views)
        return views

    def _cursor_views(self, views: dict[str, list]) -> list[dict]:
        return [
            view
            for name in ("active", "stale", "attention")
            for view in views[name]
            if view.get("agent_type") == "cursor" and view.get("session_id")
        ]

    def _sync_cursor_titles(self, views: dict[str, list]) -> dict[str, list]:
        """Persist Cursor composer `name` onto title when missing or renamed.

        Hook payloads omit the chat title. The composer name in state.vscdb is
        the harness display name — distinct from `summary` (agent/auto focus).
        """
        cursor_views = self._cursor_views(views)
        if not cursor_views:
            return views
        try:
            names = usage.cursor_composer_names(
                {view["session_id"] for view in cursor_views}
            )
        except Exception:
            return views
        if not names:
            return views
        return self._apply_harness_titles(views, names)

    def _sync_claude_titles(self, views: dict[str, list]) -> dict[str, list]:
        """Fill empty Claude titles from jsonl customTitle / aiTitle.

        Only backfills missing titles (does not chase every rename) and caps
        how many jsonl scans run per live poll. Prefer sessions with a pid.
        A title that is still the intent or first-prompt fallback counts as
        missing, so a harness title replaces it once the jsonl has one.
        """
        candidates = [
            view
            for name in ("active", "stale", "attention")
            for view in views[name]
            if view.get("agent_type") == "claude"
            and view.get("session_id")
            and _title_is_fallback(view)
        ]
        if not candidates:
            return views
        candidates.sort(key=lambda v: (0 if v.get("pid") else 1))
        names: dict[str, str] = {}
        for view in candidates[:40]:
            session_id = view["session_id"]
            try:
                title = usage.claude_session_title(session_id)
            except Exception:
                continue
            if title:
                names[session_id] = title
        if not names:
            return views
        return self._apply_harness_titles(views, names)

    def _sync_intent_titles(self, views: dict[str, list]) -> dict[str, list]:
        """Store the intent title on rows the harness syncs left untitled.

        Runs after the harness syncs, which overwrite it once a harness title
        exists. A row with no intent stays untitled here; first-prompt sync
        may still fill it. The daemon never asks a model for a title.
        """
        names: dict[str, str] = {}
        for name in ("active", "stale", "attention"):
            for view in views[name]:
                session_id = view.get("session_id")
                if not session_id or (view.get("title") or "").strip():
                    continue
                intent = _intent_title(view)
                if intent:
                    names[session_id] = intent
        if not names:
            return views
        return self._apply_harness_titles(views, names)

    def _sync_first_prompt_titles(self, views: dict[str, list]) -> dict[str, list]:
        """Fill still-empty Claude titles from the first user/slash jsonl turn.

        Runs after harness and intent syncs. Does not overwrite a harness or
        intent title. Cap scans per live poll; prefer rows with a pid. Never
        asks a model for a title.
        """
        candidates = [
            view
            for name in ("active", "stale", "attention")
            for view in views[name]
            if view.get("agent_type") == "claude"
            and view.get("session_id")
            and not (view.get("title") or "").strip()
        ]
        if not candidates:
            return views
        candidates.sort(key=lambda v: (0 if v.get("pid") else 1))
        names: dict[str, str] = {}
        for view in candidates[:40]:
            session_id = view["session_id"]
            try:
                prompt = usage.claude_session_first_prompt(session_id)
            except Exception:
                continue
            if prompt:
                names[session_id] = prompt
        if not names:
            return views
        return self._apply_harness_titles(views, names)

    def _sync_process_slash_titles(self, views: dict[str, list]) -> dict[str, list]:
        """Fill still-empty Claude titles from ``claude -p /slash`` process argv.

        Headless `/usage` often has no jsonl yet, so first-prompt sync cannot
        title them. Cap how many ps reads run per live poll.
        """
        candidates = [
            view
            for name in ("active", "stale", "attention")
            for view in views[name]
            if view.get("agent_type") == "claude"
            and view.get("pid")
            and not (view.get("title") or "").strip()
        ]
        if not candidates:
            return views
        names: dict[str, str] = {}
        for view in candidates[:40]:
            session_id = view.get("session_id")
            if not session_id:
                continue
            try:
                slash = usage.process_slash_title(int(view["pid"]))
            except Exception:
                continue
            if slash:
                names[session_id] = slash
        if not names:
            return views
        return self._apply_harness_titles(views, names)

    def _sync_codex_ana_titles(self, views: dict[str, list]) -> dict[str, list]:
        """Fill still-empty Codex titles from an ana preamble in state_5.sqlite.

        Autopilot sets AGENT_REGISTRY_TITLE for new ensures; this backfills
        rows that registered without it. Cap scans per live poll.
        """
        candidates = [
            view
            for name in ("active", "stale", "attention")
            for view in views[name]
            if view.get("agent_type") == "codex"
            and view.get("session_id")
            and not (view.get("title") or "").strip()
        ]
        if not candidates:
            return views
        names: dict[str, str] = {}
        for view in candidates[:40]:
            session_id = view["session_id"]
            try:
                title = usage.codex_ana_board_title(session_id)
            except Exception:
                continue
            if title:
                names[session_id] = title
        if not names:
            return views
        return self._apply_harness_titles(views, names)

    def _sync_claude_models(self, views: dict[str, list]) -> dict[str, list]:
        """Fill or refresh Claude models from the newest jsonl assistant turn.

        Claude hooks often omit model in the payload. Cap scans per live poll;
        prefer sessions with a pid.
        """
        rows = [view for name in ("active", "stale", "attention") for view in views[name]]
        if not _sync_claude_models_for_rows(rows):
            return views
        try:
            return ops.live_views()
        except CorruptRegistryError:
            return views

    def _apply_harness_titles(
        self, views: dict[str, list], names: dict[str, str]
    ) -> dict[str, list]:
        changed = False
        for session_id, name in names.items():
            session = _session_by_id(session_id)
            if session is None:
                continue
            current = (session.title or "").strip() or None
            if current == name:
                continue
            try:
                ops.update(session.registry_id, title=name, touch_ping=False)
                changed = True
            except Exception:
                continue
        if not changed:
            return views
        try:
            return ops.live_views()
        except CorruptRegistryError:
            return views

    def _apply_harness_models(
        self, views: dict[str, list], models: dict[str, str]
    ) -> dict[str, list]:
        if not _apply_harness_models(models):
            return views
        try:
            return ops.live_views()
        except CorruptRegistryError:
            return views

    def _include_open_cursor_chats(
        self, views: dict[str, list], open_chats: dict[str, str]
    ) -> dict[str, list]:
        """Register an open Cursor chat the hooks never recorded, then re-read."""
        if not open_chats:
            return views
        known = {
            view.get("session_id")
            for name in ("active", "stale", "attention")
            for view in views[name]
        }
        missing = [
            session_id
            for session_id, directory in open_chats.items()
            if session_id and session_id not in known and directory
        ]
        if not missing:
            return views
        try:
            titles = usage.cursor_composer_names(set(missing))
        except Exception:
            titles = {}
        created = False
        for session_id in missing:
            try:
                lifecycle.ensure(
                    "cursor",
                    session_id,
                    open_chats[session_id],
                    title=titles.get(session_id),
                    replace=False,
                )
                created = True
            except Exception:
                continue
        if not created:
            return views
        try:
            return ops.live_views()
        except CorruptRegistryError:
            return views

    def do_POST(self) -> None:
        if urlparse(self.path).path != "/api/command":
            self.send_error(404)
            return
        if not _is_json_content_type(self.headers.get("Content-Type")):
            self._command_result(EXIT_USAGE, None, "content-type must be application/json")
            return
        if _request_hostname(self.headers.get("Host")) not in _LOOPBACK_HOSTS:
            self._command_result(EXIT_USAGE, None, "host must be loopback")
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length > 0 else b""
            body = json.loads(raw.decode("utf-8"))
            if not isinstance(body, dict) or "op" not in body or "params" not in body:
                raise ValueError("missing op or params")
            op = body["op"]
            params = body["params"]
            if not isinstance(op, str):
                raise ValueError("op must be a string")
        except (ValueError, UnicodeDecodeError) as e:
            self._command_result(EXIT_USAGE, None, str(e))
            return
        try:
            exit_code, data, error = dispatch(op, params)
        except (
            ops.ValidationError,
            archive.ValidationError,
            ops.DuplicateSessionError,
            transport.UnsupportedTransportError,
        ) as e:
            exit_code, data, error = EXIT_USAGE, None, str(e)
        except ops.UnknownRegistryIdError as e:
            exit_code, data, error = EXIT_NOT_FOUND, None, f"unknown registry_id: {e}"
        except transport.SessionNotFoundError as e:
            exit_code, data, error = EXIT_NOT_FOUND, None, f"session not found: {e}"
        except (CorruptRegistryError, archive.ArchiveIOError, OSError) as e:
            exit_code, data, error = EXIT_IO, None, str(e)
        except Exception as e:
            traceback.print_exc()
            exit_code, data, error = EXIT_IO, None, str(e)
        self._command_result(exit_code, data, error)

    def _command_result(self, exit_code: int, data: Any, error: str | None) -> None:
        self._json({"exit_code": exit_code, "data": data, "error": error})


_stop_background = threading.Event()
_background_threads: list[threading.Thread] = []
_background_started = False
_feed_condition = threading.Condition()
_feed_revision = 0
_feed_signature: tuple[int, int] | None = None
_WATCH_SECONDS = 0.2


def _evict_seconds() -> float:
    raw = os.environ.get("AGENT_REGISTRY_EVICT_SECONDS")
    if raw:
        try:
            return max(0.05, float(raw))
        except ValueError:
            pass
    return float(EVICT_SECONDS)


def _registry_signature() -> tuple[int, int] | None:
    try:
        stat = registry_path().stat()
    except OSError:
        return None
    return (stat.st_mtime_ns, stat.st_size)


def wait_revision(since: int, timeout: float) -> int | None:
    """The revision after `since`, or None when it did not change before timeout."""
    with _feed_condition:
        if _feed_revision != since:
            return _feed_revision
        _feed_condition.wait(timeout)
        if _feed_revision != since:
            return _feed_revision
        return None


def _bump_revision(signature: tuple[int, int] | None) -> None:
    global _feed_revision, _feed_signature
    with _feed_condition:
        if signature == _feed_signature:
            return
        _feed_signature = signature
        _feed_revision += 1
        _feed_condition.notify_all()


def _watch_registry() -> None:
    while not _stop_background.is_set():
        signature = _registry_signature()
        if signature != _feed_signature:
            _bump_revision(signature)
        if _stop_background.wait(_WATCH_SECONDS):
            return


def _evict_loop() -> None:
    while not _stop_background.is_set():
        try:
            ops.evict_dead_pids()
        except Exception:
            traceback.print_exc()
        try:
            ops.evict_stale()
        except Exception:
            traceback.print_exc()
        if _stop_background.wait(_evict_seconds()):
            return


def start_background() -> None:
    """Watch the registry file, and archive dead-pid rows and quiet rows whose day is over. One pair per process."""
    global _background_started, _feed_signature
    with _feed_condition:
        if _background_started:
            return
        _stop_background.clear()
        _feed_signature = _registry_signature()
        _background_started = True
    for target in (_watch_registry, _evict_loop):
        thread = threading.Thread(target=target, name=target.__name__, daemon=True)
        thread.start()
        _background_threads.append(thread)


def stop_background() -> None:
    """Stop the watch and evict threads. Raises if one is still running."""
    global _background_started, _feed_revision, _feed_signature
    _stop_background.set()
    with _feed_condition:
        _feed_condition.notify_all()
    alive = []
    for thread in list(_background_threads):
        thread.join(timeout=5)
        if thread.is_alive():
            alive.append(thread.name)
    _background_threads.clear()
    with _feed_condition:
        _background_started = False
        _feed_revision = 0
        _feed_signature = None
    if alive:
        raise RuntimeError("registry background still running: " + ", ".join(alive))


class QueuedServer(ThreadingHTTPServer):
    """Several boards and panels poll at once. Python's default listen backlog of 5 drops part of a
    larger burst, which the poller sees as a reset connection. The kernel caps this at
    kern.ipc.somaxconn (128 on macOS)."""

    request_queue_size = 128


def make_daemon(host: str, port: int) -> ThreadingHTTPServer:
    if host not in _LOOPBACK_HOSTS:
        raise OSError(f"daemon refuses non-loopback host {host}")
    return QueuedServer((host, port), DaemonHandler)


def serve_in_thread(host: str, port: int) -> ThreadingHTTPServer:
    httpd = make_daemon(host, port)
    _write_identity(httpd.server_address[1])
    start_background()
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def stop_server(httpd: ThreadingHTTPServer) -> None:
    stop_background()
    _reset_live_share()
    httpd.shutdown()
    httpd.server_close()
    _clear_identity()


def _health_is_ours(host: str, port: int) -> bool:
    from agent_registry.client import _OPENER

    url = f"http://{host}:{port}/api/health"
    try:
        with _OPENER.open(url, timeout=1) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except (
        OSError,
        urllib.error.URLError,
        http.client.HTTPException,
        json.JSONDecodeError,
        UnicodeDecodeError,
        ValueError,
    ):
        return False
    return body == {"ok": True, "service": DAEMON_SERVICE}


def run_foreground(host: str = "127.0.0.1", port: int = 8765) -> int:
    try:
        httpd = make_daemon(host, port)
    except OSError as e:
        if e.errno != errno.EADDRINUSE:
            raise
        if _health_is_ours(host, port):
            return EXIT_OK
        return EXIT_IO
    _write_identity(httpd.server_address[1])
    start_background()
    try:
        httpd.serve_forever()
    finally:
        stop_background()
        httpd.server_close()
        _clear_identity()
    return EXIT_OK