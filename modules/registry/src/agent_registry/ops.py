from __future__ import annotations

import os
import uuid
from datetime import datetime
from typing import Any

from agent_registry import archive, store, topics
from agent_registry.constants import ACTIVE_GAP_SECONDS, STATUSES
from agent_registry.models import (
    RegistryFile,
    Session,
    accumulate_active_seconds,
    is_expired,
    is_stale,
    normalize_text,
    now_iso,
    parse_pid,
    public_view,
)
from agent_registry.project import project_key


def _active_gap_seconds() -> int:
    raw = os.environ.get("AGENT_REGISTRY_ACTIVE_GAP_SECONDS")
    if raw:
        try:
            return max(1, int(raw))
        except ValueError:
            pass
    return ACTIVE_GAP_SECONDS


def _advance_active(sess: Session, ts: str) -> None:
    """Fold the gap since the last ping into active_seconds, then stamp last_ping."""
    sess.active_seconds = accumulate_active_seconds(
        sess.last_ping, ts, sess.active_seconds, gap_limit=_active_gap_seconds()
    )
    sess.last_ping = ts
    sess.updated_at = ts


class DuplicateSessionError(Exception):
    pass


class UnknownRegistryIdError(Exception):
    pass


class ValidationError(Exception):
    pass


def require_pid(pid: Any) -> int | None:
    """None stays None. Anything else must be a positive int."""
    if pid is None:
        return None
    parsed = parse_pid(pid)
    if parsed is None:
        raise ValidationError(f"invalid pid: {pid}")
    return parsed


def _find_by_session_id(reg: RegistryFile, session_id: str) -> Session | None:
    for s in reg.sessions:
        if s.session_id == session_id:
            return s
    return None


def _find_by_registry_id(reg: RegistryFile, registry_id: str) -> Session | None:
    for s in reg.sessions:
        if s.registry_id == registry_id:
            return s
    return None


def register(
    *,
    agent_type: str,
    session_id: str,
    directory: str,
    parent_session_id: str | None = None,
    model: str | None = None,
    title: str | None = None,
    peer_name: str | None = None,
    socket: str | None = None,
    pid: int | None = None,
    peer_status: str | None = None,
    provider: str | None = None,
    conversation_id: str | None = None,
    cursor_chat_kind: str | None = None,
    replace: bool = False,
) -> Session:
    if not agent_type.strip() or not session_id.strip() or not directory.strip():
        raise ValidationError("agent_type, session_id, and directory are required")
    model = normalize_text(model)
    title = normalize_text(title)
    peer_name = normalize_text(peer_name)
    socket = normalize_text(socket)
    peer_status = normalize_text(peer_status)
    provider = normalize_text(provider)
    conversation_id = normalize_text(conversation_id)
    from agent_registry.cursor_transcripts import normalize_kind

    cursor_chat_kind = normalize_kind(cursor_chat_kind)
    pid = require_pid(pid)

    replace_summary: str | None = None
    replace_models: dict[str, str] = {}
    existing_snapshot = None
    if replace:
        try:
            for s in store.load().sessions:
                if s.session_id == session_id:
                    existing_snapshot = s
                    break
        except Exception:
            existing_snapshot = None
        if existing_snapshot is not None:
            replace_models = _claude_models_for_sessions([existing_snapshot])
            try:
                from agent_registry.summarize import ARCHIVE_TIMEOUT, prepare_for_archive

                replace_summary = prepare_for_archive(existing_snapshot, timeout=ARCHIVE_TIMEOUT)
            except Exception:
                replace_summary = None

    def _do_register(reg: RegistryFile) -> Session:
        existing = _find_by_session_id(reg, session_id)
        if existing and not replace:
            raise DuplicateSessionError(f"session_id already registered: {session_id}")
        if existing and replace:
            if replace_summary and not (existing.summary or "").strip():
                existing.summary = replace_summary
            _apply_claude_model_before_archive(existing, replace_models)
            archive.append_session(existing, reason="replace")
            reg.sessions = [s for s in reg.sessions if s.session_id != session_id]
        ts = now_iso()
        sess = Session(
            registry_id=str(uuid.uuid4()),
            session_id=session_id,
            agent_type=agent_type,
            directory=directory,
            parent_session_id=parent_session_id,
            status="idle",
            summary="",
            issue=None,
            pr=None,
            branch=None,
            goflow_timer_id=None,
            registered_at=ts,
            last_ping=ts,
            updated_at=ts,
            model=model,
            title=title,
            peer_name=peer_name,
            socket=socket,
            pid=pid,
            peer_status=peer_status,
            provider=provider,
            conversation_id=conversation_id,
            cursor_chat_kind=cursor_chat_kind,
        )
        if existing_snapshot is not None:
            from agent_registry.cursor_transcripts import keep_kind

            sess.cursor_chat_kind = keep_kind(existing_snapshot.cursor_chat_kind, cursor_chat_kind)
        reg.sessions.append(sess)
        return sess

    return store.transact(_do_register)


def update(registry_id: str, **patches: Any) -> Session:
    """Apply field patches. ``touch_ping`` (default True) refreshes last_ping.

    Title/model backfill from the live board passes ``touch_ping=False`` so a
    dead process is not kept looking fresh past prune / dead-pid eviction.
    """
    touch_ping = bool(patches.pop("touch_ping", True))
    clear_keys = {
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
    }
    set_keys = {
        "status",
        "summary",
        "issue",
        "branch",
        "directory",
        "goflow_timer_id",
        "pr_title",
        "pr_url",
        "parent_session_id",
        "model",
        "title",
        "provider",
        "conversation_id",
        "cursor_chat_kind",
    }
    meaningful = False
    for k, v in patches.items():
        if k in clear_keys and v:
            meaningful = True
        elif k in set_keys and v is not None:
            meaningful = True
    if not meaningful:
        raise ValidationError("update requires at least one field flag")

    def _do_update(reg: RegistryFile) -> Session:
        sess = _find_by_registry_id(reg, registry_id)
        if not sess:
            raise UnknownRegistryIdError(registry_id)

        if patches.get("status") is not None:
            if patches["status"] not in STATUSES:
                raise ValidationError(f"invalid status: {patches['status']}")
            sess.status = patches["status"]
        if patches.get("summary") is not None:
            sess.summary = patches["summary"]
        if patches.get("directory") is not None:
            sess.directory = patches["directory"]
        if patches.get("issue") is not None:
            sess.issue = patches["issue"]
        if patches.get("branch") is not None:
            sess.branch = patches["branch"]
        if patches.get("goflow_timer_id") is not None:
            sess.goflow_timer_id = patches["goflow_timer_id"]
        if patches.get("parent_session_id") is not None:
            sess.parent_session_id = patches["parent_session_id"]
        if patches.get("model") is not None:
            sess.model = normalize_text(patches["model"])
        if patches.get("title") is not None:
            sess.title = normalize_text(patches["title"])
        if patches.get("provider") is not None:
            sess.provider = normalize_text(patches["provider"])
        if patches.get("conversation_id") is not None:
            sess.conversation_id = normalize_text(patches["conversation_id"])
        if patches.get("cursor_chat_kind") is not None:
            from agent_registry.cursor_transcripts import keep_kind

            sess.cursor_chat_kind = keep_kind(sess.cursor_chat_kind, patches["cursor_chat_kind"])

        if patches.get("pr_title") is not None or patches.get("pr_url") is not None:
            pr = dict(sess.pr) if sess.pr else {"title": "", "url": ""}
            if patches.get("pr_title") is not None:
                pr["title"] = patches["pr_title"]
            if patches.get("pr_url") is not None:
                pr["url"] = patches["pr_url"]
            sess.pr = pr

        if patches.get("clear_issue"):
            sess.issue = None
        if patches.get("clear_pr"):
            sess.pr = None
        if patches.get("clear_branch"):
            sess.branch = None
        if patches.get("clear_goflow_timer"):
            sess.goflow_timer_id = None
        if patches.get("clear_summary"):
            sess.summary = ""
        if patches.get("clear_parent_session"):
            sess.parent_session_id = None
        if patches.get("clear_model"):
            sess.model = None
        if patches.get("clear_title"):
            sess.title = None
        if patches.get("clear_provider"):
            sess.provider = None
        if patches.get("clear_conversation_id"):
            sess.conversation_id = None

        if touch_ping:
            _advance_active(sess, now_iso())
        else:
            sess.updated_at = now_iso()
        return sess

    return store.transact(_do_update)


def ping(
    registry_id: str,
    *,
    model: str | None = None,
    title: str | None = None,
    peer_name: str | None = None,
    socket: str | None = None,
    pid: int | None = None,
    peer_status: str | None = None,
    status: str | None = None,
    provider: str | None = None,
    conversation_id: str | None = None,
    cursor_chat_kind: str | None = None,
) -> Session:
    """Refresh last_ping. Optional fields update only when explicitly passed."""
    model_provided = model is not None
    title_provided = title is not None
    peer_name_provided = peer_name is not None
    socket_provided = socket is not None
    pid_provided = pid is not None
    peer_status_provided = peer_status is not None
    status_provided = status is not None
    provider_provided = provider is not None
    conversation_id_provided = conversation_id is not None
    cursor_chat_kind_provided = cursor_chat_kind is not None
    model_norm = normalize_text(model) if model_provided else None
    title_norm = normalize_text(title) if title_provided else None
    peer_name_norm = normalize_text(peer_name) if peer_name_provided else None
    socket_norm = normalize_text(socket) if socket_provided else None
    peer_status_norm = normalize_text(peer_status) if peer_status_provided else None
    pid_norm = require_pid(pid) if pid_provided else None
    status_norm = normalize_text(status) if status_provided else None
    provider_norm = normalize_text(provider) if provider_provided else None
    conversation_id_norm = normalize_text(conversation_id) if conversation_id_provided else None
    from agent_registry.cursor_transcripts import normalize_kind

    cursor_chat_kind_norm = normalize_kind(cursor_chat_kind) if cursor_chat_kind_provided else None
    if status_provided and status_norm not in STATUSES:
        raise ValidationError(f"invalid status: {status}")

    def _do_ping(reg: RegistryFile) -> Session:
        sess = _find_by_registry_id(reg, registry_id)
        if not sess:
            raise UnknownRegistryIdError(registry_id)
        _advance_active(sess, now_iso())
        if model_provided:
            sess.model = model_norm
        if title_provided:
            sess.title = title_norm
        if peer_name_provided:
            sess.peer_name = peer_name_norm
        if socket_provided:
            sess.socket = socket_norm
        if pid_provided:
            sess.pid = pid_norm
        if peer_status_provided:
            sess.peer_status = peer_status_norm
        if status_provided:
            sess.status = status_norm
        if provider_provided:
            sess.provider = provider_norm
        if conversation_id_provided:
            sess.conversation_id = conversation_id_norm
        if cursor_chat_kind_provided:
            from agent_registry.cursor_transcripts import keep_kind

            sess.cursor_chat_kind = keep_kind(sess.cursor_chat_kind, cursor_chat_kind_norm)
        return sess

    return store.transact(_do_ping)


def unregister(registry_id: str) -> None:
    suggested = _suggest_summary_outside(registry_id)
    claude_models = _claude_model_for_registry_id_outside(registry_id)

    def _do_unregister(reg: RegistryFile) -> None:
        sess = _find_by_registry_id(reg, registry_id)
        if not sess:
            raise UnknownRegistryIdError(registry_id)
        if suggested and not (sess.summary or "").strip():
            sess.summary = suggested
        _apply_claude_model_before_archive(sess, claude_models)
        archive.append_session(sess, reason="unregister")
        reg.sessions = [s for s in reg.sessions if s.registry_id != registry_id]

    store.transact(_do_unregister)


def delete(registry_id: str) -> None:
    """Remove a session from the live board with no archive record."""
    from agent_registry import session_state

    def _do_delete(reg: RegistryFile) -> Session:
        sess = _find_by_registry_id(reg, registry_id)
        if not sess:
            raise UnknownRegistryIdError(registry_id)
        reg.sessions = [s for s in reg.sessions if s.registry_id != registry_id]
        return sess

    removed = store.transact(_do_delete)
    try:
        session_state.delete_state(removed.agent_type, removed.session_id)
    except Exception:
        pass


def list_split(*, now: datetime | None = None) -> tuple[list[dict], list[dict]]:
    reg = store.load()
    active, stale = [], []
    for s in reg.sessions:
        view = public_view(s)
        view.update(topics.current(s.agent_type, s.session_id))
        (stale if is_stale(s, now=now) else active).append(view)
    return active, stale


def live_views(*, now: datetime | None = None) -> dict[str, list[dict]]:
    reg = store.load()
    active, stale, attention = [], [], []
    seen_attention: set[str] = set()
    for s in reg.sessions:
        view = public_view(s)
        view["project"] = project_key(s.directory)
        view.update(topics.current(s.agent_type, s.session_id))
        stale_flag = is_stale(s, now=now)
        blocked = s.status == "blocked"
        # A quiet idle row is a session waiting for its user, listed through the day: not attention.
        # One that went quiet while working, reviewing or blocked is.
        if blocked or (stale_flag and s.status != "idle"):
            if s.session_id not in seen_attention:
                attention.append(view)
                seen_attention.add(s.session_id)
        if stale_flag:
            stale.append(view)
        elif not blocked:
            active.append(view)
    return {"active": active, "stale": stale, "attention": attention}


def evict_dead_pids() -> list[dict]:
    """Archive rows whose recorded pid is gone. Rows with no pid are left alone."""
    from agent_registry import session_state
    from agent_registry.transport import pid_alive

    reg = store.load()
    doomed = [
        s
        for s in reg.sessions
        if s.pid is not None and not pid_alive(s.pid)
    ]
    if not doomed:
        return []
    claude_models = _claude_models_for_sessions(doomed)

    def _do(reg: RegistryFile) -> list[dict]:
        remove_ids = {
            s.registry_id
            for s in reg.sessions
            if s.pid is not None and not pid_alive(s.pid)
        }
        removed_sessions = [s for s in reg.sessions if s.registry_id in remove_ids]
        for s in removed_sessions:
            _apply_claude_model_before_archive(s, claude_models)
            archive.append_session(s, reason="dead_pid")
            try:
                session_state.delete_state(s.agent_type, s.session_id)
            except Exception:
                pass
        reg.sessions = [s for s in reg.sessions if s.registry_id not in remove_ids]
        return [public_view(s) for s in removed_sessions]

    return store.transact(_do)


def evict_stale(*, now: datetime | None = None) -> list[dict]:
    """The daemon's sweep: archive quiet rows whose day is over (`is_expired`). A file with none is left untouched."""
    now = now or datetime.now().astimezone()
    reg = store.load()
    if not any(is_expired(s, now=now) for s in reg.sessions):
        return []
    return prune(yes=True, now=now, expired_only=True)


def prune(*, dry_run: bool = False, yes: bool = False, now: datetime | None = None,
          expired_only: bool = False) -> list[dict]:
    """Archive stale rows (reason `prune`): every one by hand, or with `expired_only` only those whose day is over,
    as the daemon's sweep does."""
    if not dry_run and not yes:
        raise ValidationError("prune requires --yes or --dry-run")

    def doomed(s: Session) -> bool:
        return is_expired(s, now=now) if expired_only else is_stale(s, now=now)

    if dry_run:
        reg = store.load()
        return [public_view(s) for s in reg.sessions if doomed(s)]

    # Suggest summaries outside the flock (LLM must not hold the lock).
    from agent_registry.summarize import (
        PRUNE_MAX_SUMMARIES,
        PRUNE_PER_SESSION_TIMEOUT,
        prepare_for_archive,
    )

    reg_peek = store.load()
    stale_sessions = [s for s in reg_peek.sessions if doomed(s)]
    claude_models = _claude_models_for_sessions(stale_sessions)
    suggestions: dict[str, str] = {}
    budget = PRUNE_MAX_SUMMARIES
    for s in stale_sessions:
        if budget <= 0:
            break
        if (s.summary or "").strip():
            continue
        try:
            line = prepare_for_archive(s, timeout=PRUNE_PER_SESSION_TIMEOUT)
        except Exception:
            line = None
        if line:
            suggestions[s.registry_id] = line
            budget -= 1

    from agent_registry import session_state

    def _do_prune(reg: RegistryFile) -> list[dict]:
        removed_sessions = [s for s in reg.sessions if doomed(s)]
        remove_ids = {s.registry_id for s in removed_sessions}
        for s in removed_sessions:
            line = suggestions.get(s.registry_id)
            if line and not (s.summary or "").strip():
                s.summary = line
            _apply_claude_model_before_archive(s, claude_models)
            archive.append_session(s, reason="prune")
            try:
                session_state.delete_state(s.agent_type, s.session_id)
            except Exception:
                pass
        removed = [public_view(s) for s in removed_sessions]
        reg.sessions = [s for s in reg.sessions if s.registry_id not in remove_ids]
        return removed

    return store.transact(_do_prune)


def _suggest_summary_outside(registry_id: str) -> str | None:
    """Generate a summary suggestion without holding the registry lock."""
    try:
        from agent_registry.summarize import ARCHIVE_TIMEOUT, prepare_for_archive

        for s in store.load().sessions:
            if s.registry_id == registry_id:
                return prepare_for_archive(s, timeout=ARCHIVE_TIMEOUT)
    except Exception:
        return None
    return None


def _claude_models_for_sessions(sessions: list[Session]) -> dict[str, str]:
    """Read newest transcript models for Claude sessions outside the registry lock."""
    from agent_registry import usage

    models: dict[str, str] = {}
    for s in sessions:
        if s.agent_type != "claude" or not s.session_id or s.session_id in models:
            continue
        try:
            model = normalize_text(usage.claude_session_model(s.session_id))
        except Exception:
            continue
        if model:
            models[s.session_id] = model
    return models


def _claude_model_for_registry_id_outside(registry_id: str) -> dict[str, str]:
    try:
        for s in store.load().sessions:
            if s.registry_id == registry_id:
                return _claude_models_for_sessions([s])
    except Exception:
        return {}
    return {}


def _apply_claude_model_before_archive(sess: Session, claude_models: dict[str, str]) -> None:
    model = claude_models.get(sess.session_id)
    if model and normalize_text(sess.model) != model:
        sess.model = model
