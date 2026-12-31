from __future__ import annotations

import os
import re
from datetime import datetime, timezone

import uuid

from agent_registry import archive, cursor_chats, cursor_transcripts, launch, ops, session_state, store, usage
from agent_registry.constants import END_TOMBSTONE_SECONDS, HEARTBEAT_SECONDS
from agent_registry.models import Session, normalize_text, now_iso, resolve_provider

_CURSOR_SUFFIX_RE = re.compile(r"^(.+):(\d+)$")


def split_cursor_session_id(agent_type: str, session_id: str) -> tuple[str, str | None]:
    """Strip Cursor background-agent ``:<N>`` turn suffixes to get the chat's base id."""
    if agent_type != "cursor":
        return session_id, None
    match = _CURSOR_SUFFIX_RE.match(session_id)
    if not match:
        return session_id, None
    return match.group(1), match.group(2)


def _heartbeat_seconds() -> int:
    raw = os.environ.get("AGENT_REGISTRY_HEARTBEAT_SECONDS")
    if raw:
        try:
            return max(60, int(raw))
        except ValueError:
            pass
    return HEARTBEAT_SECONDS


def _tombstone_seconds() -> float:
    raw = os.environ.get("AGENT_REGISTRY_END_TOMBSTONE_SECONDS")
    if raw:
        try:
            return max(0.0, float(raw))
        except ValueError:
            pass
    return float(END_TOMBSTONE_SECONDS)


def _recently_ended(agent_type: str, session_id: str) -> bool:
    if agent_type != "cursor":
        return False
    stone = session_state.read_tombstone(agent_type, session_id)
    if not stone:
        return False
    ended = stone.get("ended_at")
    if not isinstance(ended, str) or not ended:
        return False
    try:
        ended_dt = datetime.fromisoformat(ended)
    except ValueError:
        return False
    if ended_dt.tzinfo is None:
        ended_dt = ended_dt.replace(tzinfo=timezone.utc)
    age = (datetime.now(timezone.utc) - ended_dt).total_seconds()
    return age < _tombstone_seconds()


def _session_is_live(session_id: str) -> bool:
    try:
        sessions = store.load().sessions
    except Exception:
        return False
    return any(s.session_id == session_id for s in sessions)


def _cursor_session_ended(session_id: str) -> bool:
    """True when this Cursor id already ended and has not been registered again."""
    if session_state.read_tombstone("cursor", session_id):
        return True
    try:
        from agent_registry import archive

        for event in reversed(archive.read_events()):
            sess = event.get("session") or {}
            if sess.get("agent_type") == "cursor" and sess.get("session_id") == session_id:
                return True
    except Exception:
        return False
    return False


def _cursor_parent(session_id: str, parent_session: str | None) -> str | None:
    parent = normalize_text(parent_session)
    if parent and parent != session_id:
        return parent
    found = cursor_chats.parent_agent_id(session_id)
    if found and found != session_id:
        return found
    return None


def _attach_cursor_parent(agent_type: str, session_id: str, registry_id: str) -> bool:
    """Link a Cursor child to its parent. End the child when that parent is already gone.

    Returns True when the child row was ended and the caller should stop.
    """
    if agent_type != "cursor":
        return False
    parent = cursor_chats.parent_agent_id(session_id)
    if not parent or parent == session_id:
        return False
    if not _session_is_live(parent) and _cursor_session_ended(parent):
        end(agent_type, session_id, cascade=True)
        return True
    current = None
    try:
        for s in store.load().sessions:
            if s.registry_id == registry_id:
                current = s.parent_session_id
                break
    except Exception:
        return False
    if current == parent:
        return False
    try:
        ops.update(registry_id, parent_session_id=parent)
    except Exception:
        pass
    return False


def _session_meta(registry_id: str) -> dict | None:
    """Current recorded fields, without refreshing last_ping. None if missing."""
    for s in store.load().sessions:
        if s.registry_id == registry_id:
            return {
                "model": normalize_text(s.model),
                "title": normalize_text(s.title),
                "peer_name": normalize_text(s.peer_name),
                "socket": normalize_text(s.socket),
                "pid": s.pid,
                "peer_status": normalize_text(s.peer_status),
                "status": normalize_text(s.status),
                "provider": normalize_text(s.provider),
                "conversation_id": normalize_text(s.conversation_id),
                "cursor_chat_kind": cursor_transcripts.normalize_kind(s.cursor_chat_kind),
            }
    return None


def _ping_kwargs(
    *,
    model: str | None,
    title: str | None,
    peer_name: str | None = None,
    socket: str | None = None,
    pid: int | None = None,
    peer_status: str | None = None,
    status: str | None = None,
    provider: str | None = None,
    conversation_id: str | None = None,
    cursor_chat_kind: str | None = None,
) -> dict:
    kw: dict = {}
    if model is not None:
        kw["model"] = model
    if title is not None:
        kw["title"] = title
    if peer_name is not None:
        kw["peer_name"] = peer_name
    if socket is not None:
        kw["socket"] = socket
    if pid is not None:
        kw["pid"] = pid
    if peer_status is not None:
        kw["peer_status"] = peer_status
    if status is not None:
        kw["status"] = status
    if provider is not None:
        kw["provider"] = provider
    if conversation_id is not None:
        kw["conversation_id"] = conversation_id
    if cursor_chat_kind is not None:
        kw["cursor_chat_kind"] = cursor_chat_kind
    return kw


def _cursor_harness_title(session_id: str) -> str | None:
    """Composer display name from Cursor state.vscdb, or None if missing."""
    try:
        return usage.cursor_composer_names({session_id}).get(session_id)
    except Exception:
        return None


def _claude_harness_title(session_id: str) -> str | None:
    """Latest customTitle/aiTitle from the Claude session jsonl, or None."""
    try:
        return usage.claude_session_title(session_id)
    except Exception:
        return None


def _claude_harness_model(session_id: str) -> str | None:
    """Newest assistant message.model from the Claude session jsonl, or None."""
    try:
        return usage.claude_session_model(session_id)
    except Exception:
        return None


def _resolve_model(agent_type: str, session_id: str, model: str | None) -> str | None:
    """Prefer an explicit model; else newest jsonl assistant model for Claude."""
    model = normalize_text(model)
    if model is not None:
        return model
    if agent_type == "claude":
        return _claude_harness_model(session_id)
    return None


def _resolve_title(agent_type: str, session_id: str, title: str | None) -> str | None:
    """Prefer an explicit title; else harness display name for Cursor/Claude.

    Cursor hooks omit the chat title — composer name in state.vscdb.
    Claude often omits session_title in hooks even when the jsonl has
    customTitle/aiTitle — read those when the payload title is empty.
    Distinct from summary; re-read on ensure/heartbeat so renames stick.
    """
    title = normalize_text(title)
    if title is not None:
        return title
    if agent_type == "cursor":
        return _cursor_harness_title(session_id)
    if agent_type == "claude":
        return _claude_harness_title(session_id)
    return None


def ensure(
    agent_type: str,
    session_id: str,
    directory: str,
    *,
    parent_session: str | None = None,
    model: str | None = None,
    title: str | None = None,
    peer_name: str | None = None,
    socket: str | None = None,
    pid: int | None = None,
    peer_status: str | None = None,
    provider: str | None = None,
    conversation_id: str | None = None,
    cursor_chat_kind: str | None = None,
    cursor_version: str | None = None,
    transcript_path: str | None = None,
    replace: bool = True,
    record_launch: bool = False,
    launch_pid: int | None = None,
) -> dict:
    """Register if needed; always refresh sidecar. Default replace=True for resume/crash.

    When replace=False, an existing sidecar must reference a live registry row; stale or
    missing registry_id raises UnknownRegistryIdError instead of re-registering.
    Optional model/title are recorded on register and refreshed when provided.
    record_launch saves the process's permission flags for a later resume: pid for
    Claude, launch_pid (the codex or cursor process the hook found above itself)
    for Codex and Cursor.
    """
    raw_session_id = session_id
    session_id, cursor_suffix = split_cursor_session_id(agent_type, session_id)
    source = {"claude": pid, "codex": launch_pid, "cursor": launch_pid}.get(agent_type)
    if record_launch and source:
        try:
            launch.record(session_id, ops.require_pid(source), agent_type=agent_type)
        except Exception:
            pass
    model = _resolve_model(agent_type, session_id, model)
    title = _resolve_title(agent_type, session_id, title)
    peer_name = normalize_text(peer_name)
    socket = normalize_text(socket)
    peer_status = normalize_text(peer_status)
    provider = normalize_text(provider)
    conversation_id = normalize_text(conversation_id)
    pid = ops.require_pid(pid)
    if agent_type == "cursor":
        classified = cursor_transcripts.classify_kind(
            cursor_version=cursor_version,
            transcript_path=transcript_path,
            session_id=session_id,
        )
        cursor_chat_kind = cursor_transcripts.keep_kind(cursor_chat_kind, classified)
    else:
        cursor_chat_kind = None
    address = dict(
        peer_name=peer_name, socket=socket, pid=pid, peer_status=peer_status,
    )
    if agent_type == "cursor":
        discovered_parent = cursor_chats.parent_agent_id(session_id)
        parent_session = _cursor_parent(session_id, parent_session)
        tombstone_target = raw_session_id if cursor_suffix is not None else session_id
        if _recently_ended(agent_type, tombstone_target):
            return {
                "created": False,
                "skipped": True,
                "reason": "recently_ended",
                "session": {"session_id": session_id, "agent_type": agent_type},
            }
        # Skip only a store-linked child whose parent already ended. A caller
        # that names a parent which was never registered still gets a row.
        if (
            discovered_parent
            and not _session_is_live(session_id)
            and not _session_is_live(discovered_parent)
            and _cursor_session_ended(discovered_parent)
        ):
            return {
                "created": False,
                "skipped": True,
                "reason": "parent_ended",
                "session": {"session_id": session_id, "agent_type": agent_type},
            }
        session_state.clear_tombstone(agent_type, session_id)
        if cursor_suffix is not None:
            session_state.clear_tombstone(agent_type, raw_session_id)
    existing = session_state.read_state(agent_type, session_id)
    if agent_type == "cursor" and cursor_suffix is not None:
        if existing is not None and not _session_is_live(session_id):
            session_state.clear_cursor_suffixes(session_id)
        session_state.add_cursor_suffix(session_id, cursor_suffix)

    if existing:
        registry_id = existing.get("registry_id")
        if registry_id:
            try:
                sess = ops.ping(
                    registry_id,
                    **_ping_kwargs(
                        model=model,
                        title=title,
                        provider=provider,
                        conversation_id=conversation_id,
                        cursor_chat_kind=cursor_chat_kind,
                        **address,
                    ),
                )
                if replace and sess.directory != directory:
                    sess = ops.update(registry_id, directory=directory)
                if (
                    replace
                    and parent_session is not None
                    and sess.parent_session_id != parent_session
                ):
                    sess = ops.update(registry_id, parent_session_id=parent_session)
                ts = now_iso()
                session_state.write_state(
                    agent_type,
                    session_id,
                    registry_id=sess.registry_id,
                    last_heartbeat_at=ts,
                )
                return {"created": False, "session": sess.to_dict()}
            except ops.UnknownRegistryIdError:
                if not replace:
                    raise
        elif not replace:
            raise ops.UnknownRegistryIdError("missing sidecar registry_id")

    sess = ops.register(
        agent_type=agent_type,
        session_id=session_id,
        directory=directory,
        parent_session_id=parent_session,
        model=model,
        title=title,
        provider=provider,
        conversation_id=conversation_id,
        cursor_chat_kind=cursor_chat_kind,
        replace=True,
        **address,
    )
    ts = now_iso()
    session_state.write_state(
        agent_type, session_id, registry_id=sess.registry_id, last_heartbeat_at=ts
    )
    return {"created": True, "session": sess.to_dict()}


def heartbeat(
    agent_type: str,
    session_id: str,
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
    cursor_version: str | None = None,
    transcript_path: str | None = None,
) -> dict:
    """Throttled ping. Changed model, title, status, provider, conversation_id, or harness address bypasses the throttle."""
    session_id, _ = split_cursor_session_id(agent_type, session_id)
    model = _resolve_model(agent_type, session_id, model)
    title = _resolve_title(agent_type, session_id, title)
    peer_name = normalize_text(peer_name)
    socket = normalize_text(socket)
    peer_status = normalize_text(peer_status)
    status = normalize_text(status)
    provider = normalize_text(provider)
    conversation_id = normalize_text(conversation_id)
    pid = ops.require_pid(pid)
    if agent_type == "cursor":
        classified = cursor_transcripts.classify_kind(
            cursor_version=cursor_version,
            transcript_path=transcript_path,
            session_id=session_id,
        )
        cursor_chat_kind = cursor_transcripts.keep_kind(cursor_chat_kind, classified)
    else:
        cursor_chat_kind = None
    st = session_state.read_state(agent_type, session_id)
    if not st:
        return {"skipped": True, "reason": "no_sidecar"}
    registry_id = st.get("registry_id")
    if not registry_id:
        return {"skipped": True, "reason": "no_registry_id"}
    if _attach_cursor_parent(agent_type, session_id, registry_id):
        return {"skipped": True, "reason": "parent_ended"}

    incoming = {
        "model": model,
        "title": title,
        "peer_name": peer_name,
        "socket": socket,
        "pid": pid,
        "peer_status": peer_status,
        "status": status,
        "provider": provider,
        "conversation_id": conversation_id,
        "cursor_chat_kind": cursor_chat_kind,
    }
    meta_changed = False
    if any(v is not None for v in incoming.values()):
        current = _session_meta(registry_id)
        if current is None:
            return {"skipped": True, "reason": "no_registry_id"}
        for key, value in incoming.items():
            if value is not None and current[key] != value:
                meta_changed = True

    last = st.get("last_heartbeat_at")
    if last and not meta_changed:
        try:
            last_dt = datetime.fromisoformat(last)
            if last_dt.tzinfo is None:
                last_dt = last_dt.replace(tzinfo=timezone.utc)
            age = (datetime.now(timezone.utc) - last_dt).total_seconds()
            if age < _heartbeat_seconds():
                return {"skipped": True, "reason": "throttled", "age_seconds": age}
        except ValueError:
            pass

    sess = ops.ping(registry_id, **_ping_kwargs(
        model=model, title=title, peer_name=peer_name, socket=socket,
        pid=pid, peer_status=peer_status, status=status, provider=provider,
        conversation_id=conversation_id,
        cursor_chat_kind=cursor_chat_kind,
    ))
    ts = now_iso()
    session_state.write_state(
        agent_type, session_id, registry_id=sess.registry_id, last_heartbeat_at=ts
    )
    return {"skipped": False, "session": sess.to_dict(), "meta_changed": meta_changed}


def _child_session_ids(parent_session_id: str) -> list[tuple[str, str]]:
    try:
        sessions = store.load().sessions
    except Exception:
        return []
    return [
        (s.agent_type, s.session_id)
        for s in sessions
        if s.parent_session_id == parent_session_id and s.session_id != parent_session_id
    ]


def _cursor_archive_has(session_id: str) -> bool:
    try:
        for event in archive.read_events():
            sess = event.get("session") or {}
            if sess.get("agent_type") == "cursor" and sess.get("session_id") == session_id:
                return True
    except Exception:
        return False
    return False


def _live_registry_id(agent_type: str, session_id: str) -> str | None:
    try:
        for sess in store.load().sessions:
            if sess.agent_type == agent_type and sess.session_id == session_id:
                return sess.registry_id
    except Exception:
        return None
    return None


def _classify_cursor_kind(
    session_id: str,
    *,
    cursor_version: str | None = None,
    transcript_path: str | None = None,
) -> str | None:
    return cursor_transcripts.classify_kind(
        cursor_version=cursor_version,
        transcript_path=transcript_path,
        session_id=session_id,
    )


def _fill_live_cursor_kind(
    session_id: str,
    *,
    cursor_version: str | None = None,
    transcript_path: str | None = None,
) -> None:
    live_id = _live_registry_id("cursor", session_id)
    if not live_id:
        return
    try:
        current = next(
            (s for s in store.load().sessions if s.registry_id == live_id),
            None,
        )
    except Exception:
        return
    if current is None or current.cursor_chat_kind:
        return
    classified = _classify_cursor_kind(
        session_id,
        cursor_version=cursor_version,
        transcript_path=transcript_path,
    )
    if classified:
        ops.update(live_id, cursor_chat_kind=classified)


def _archive_unregistered_cursor(
    session_id: str,
    *,
    directory: str | None = None,
    model: str | None = None,
    cursor_version: str | None = None,
    transcript_path: str | None = None,
) -> dict:
    """Record a Cursor chat that ended before any hook registered it.

    Print-mode `--resume` can deliver `sessionEnd` with no earlier `sessionStart`.
    The live board stays empty; the archive still gets the chat.
    """
    live_id = _live_registry_id("cursor", session_id)
    if live_id:
        _fill_live_cursor_kind(
            session_id,
            cursor_version=cursor_version,
            transcript_path=transcript_path,
        )
        try:
            ops.unregister(live_id)
        except ops.UnknownRegistryIdError:
            pass
        except Exception:
            return {"ok": False, "reason": "unregister_failed"}
        return {"ok": True, "reason": "archived_live"}
    folder = (
        normalize_text(directory)
        or cursor_chats.chat_directory(session_id)
        or "unknown"
    )
    title = _resolve_title("cursor", session_id, None)
    ts = now_iso()
    sess = Session(
        registry_id=str(uuid.uuid4()),
        session_id=session_id,
        agent_type="cursor",
        directory=folder,
        parent_session_id=cursor_chats.parent_agent_id(session_id),
        status="idle",
        summary="",
        issue=None,
        pr=None,
        branch=None,
        goflow_timer_id=None,
        registered_at=ts,
        last_ping=ts,
        updated_at=ts,
        model=normalize_text(model),
        title=title,
        provider=resolve_provider("cursor", None),
        cursor_chat_kind=_classify_cursor_kind(
            session_id,
            cursor_version=cursor_version,
            transcript_path=transcript_path,
        ),
    )
    with store.hold_lock():
        if _cursor_archive_has(session_id):
            return {"ok": True, "reason": "already_archived"}
        archive.append_session(sess, reason="unregister")
    return {"ok": True, "reason": "archived_unregistered"}


def end(
    agent_type: str,
    session_id: str,
    *,
    cascade: bool = True,
    directory: str | None = None,
    model: str | None = None,
    cursor_version: str | None = None,
    transcript_path: str | None = None,
) -> dict:
    raw_session_id = session_id
    session_id, cursor_suffix = split_cursor_session_id(agent_type, session_id)
    if agent_type == "cursor" and cursor_suffix is not None:
        session_state.write_tombstone(agent_type, raw_session_id, ended_at=now_iso())
        remaining = session_state.remove_cursor_suffix(session_id, cursor_suffix)
        if remaining:
            if _session_is_live(session_id):
                return {
                    "ok": True,
                    "reason": "suffix_ended",
                    "remaining_suffixes": remaining,
                }
            session_state.clear_cursor_suffixes(session_id)
    elif agent_type == "cursor":
        session_state.clear_cursor_suffixes(session_id)
    if cascade:
        for child_type, child_id in _child_session_ids(session_id):
            end(child_type, child_id, cascade=True)
    if agent_type == "cursor":
        session_state.write_tombstone(agent_type, session_id, ended_at=now_iso())
        _fill_live_cursor_kind(
            session_id,
            cursor_version=cursor_version,
            transcript_path=transcript_path,
        )
    st = session_state.read_state(agent_type, session_id)
    if not st:
        if agent_type == "cursor":
            return _archive_unregistered_cursor(
                session_id,
                directory=directory,
                model=model,
                cursor_version=cursor_version,
                transcript_path=transcript_path,
            )
        return {"ok": True, "reason": "no_sidecar"}
    registry_id = st.get("registry_id")
    if registry_id:
        try:
            ops.unregister(registry_id)
        except ops.UnknownRegistryIdError:
            pass
        except Exception:
            return {"ok": False, "reason": "unregister_failed"}
    session_state.delete_state(agent_type, session_id)
    return {"ok": True}


def self_view(agent_type: str, session_id: str) -> dict | None:
    """Owner lookup: sidecar registry_id → full session dict, or None.

    Returns None when there is no sidecar, no registry_id in the sidecar, or the
    registry entry is gone (UnknownRegistryIdError). Used by agents that need
    registry_id for update after hooks owned ensure.
    """
    st = session_state.read_state(agent_type, session_id)
    if not st:
        return None
    registry_id = st.get("registry_id")
    if not registry_id:
        return None
    try:
        return ops.ping(registry_id).to_dict()
    except ops.UnknownRegistryIdError:
        return None
