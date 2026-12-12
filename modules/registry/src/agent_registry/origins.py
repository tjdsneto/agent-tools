from agent_registry import archive, store, topics
from agent_registry.models import is_stale
from agent_registry.project import project_key


def _session_origin(session: dict, state: str) -> dict:
    engine = session["agent_type"]
    sid = session["session_id"]
    title = session.get("title")
    if not title:
        intent = topics.current(engine, sid).get("intent") or {}
        title = intent.get("title")
    return {
        "session_id": sid,
        "agent_type": engine,
        "project": project_key(session["directory"]) if session.get("directory") else None,
        "title": title,
        "last_ping": session.get("last_ping"),
        "state": state,
    }


def lookup(wanted: set[str]) -> dict:
    if not wanted:
        return {}
    found = {}
    for session in store.load().sessions:
        if session.session_id not in wanted:
            continue
        state = "idle" if is_stale(session) or session.status == "idle" else "live"
        found[session.session_id] = _session_origin(session.to_dict(), state)
    missing = wanted - found.keys()
    if missing:
        for event in archive.list_events(limit=None):
            session = event.get("session")
            if not isinstance(session, dict) or not session.get("agent_type"):
                continue
            sid = session.get("session_id")
            if sid in missing:
                found[sid] = _session_origin(session, "ended")
                missing.remove(sid)
                if not missing:
                    break
    return found
