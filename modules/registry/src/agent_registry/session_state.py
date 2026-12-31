from __future__ import annotations

from contextlib import contextmanager
import fcntl
import json
import os
import tempfile
from pathlib import Path

from agent_registry.store import registry_path


def data_dir() -> Path:
    return registry_path().parent


def sidecar_path(agent_type: str, session_id: str) -> Path:
    safe_type = agent_type.strip().replace("/", "_")
    safe_sid = session_id.strip().replace("/", "_")
    return data_dir() / "by-session" / safe_type / f"{safe_sid}.json"


def tombstone_path(agent_type: str, session_id: str) -> Path:
    safe_type = agent_type.strip().replace("/", "_")
    safe_sid = session_id.strip().replace("/", "_")
    return data_dir() / "by-session" / safe_type / f"{safe_sid}.ended.json"


def suffixes_path(agent_type: str, session_id: str) -> Path:
    safe_type = agent_type.strip().replace("/", "_")
    safe_sid = session_id.strip().replace("/", "_")
    return data_dir() / "by-session" / safe_type / f"{safe_sid}.suffixes.json"


@contextmanager
def _suffix_lock(agent_type: str, session_id: str):
    path = suffixes_path(agent_type, session_id)
    lock_path = path.with_name(f"{path.name}.lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with open(lock_path, "a+", encoding="utf-8") as fh:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def _read_suffixes_unlocked(path: Path) -> set[str]:
    if not path.exists():
        return set()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return set()
    items = data.get("suffixes") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return set()
    return {str(x) for x in items if isinstance(x, str) and x}


def _write_json_atomic(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f)
            f.write("\n")
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def add_cursor_suffix(session_id: str, suffix: str) -> list[str]:
    path = suffixes_path("cursor", session_id)
    with _suffix_lock("cursor", session_id):
        current = _read_suffixes_unlocked(path)
        current.add(suffix)
        ordered = sorted(current)
        _write_json_atomic(path, {"suffixes": ordered})
        return ordered


def remove_cursor_suffix(session_id: str, suffix: str) -> list[str]:
    path = suffixes_path("cursor", session_id)
    with _suffix_lock("cursor", session_id):
        current = _read_suffixes_unlocked(path)
        current.discard(suffix)
        if not current:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
            return []
        ordered = sorted(current)
        _write_json_atomic(path, {"suffixes": ordered})
        return ordered


def clear_cursor_suffixes(session_id: str) -> None:
    path = suffixes_path("cursor", session_id)
    with _suffix_lock("cursor", session_id):
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass


def read_state(agent_type: str, session_id: str) -> dict | None:
    path = sidecar_path(agent_type, session_id)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def write_state(
    agent_type: str,
    session_id: str,
    *,
    registry_id: str,
    last_heartbeat_at: str,
) -> None:
    path = sidecar_path(agent_type, session_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"registry_id": registry_id, "last_heartbeat_at": last_heartbeat_at}
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f)
            f.write("\n")
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def delete_state(agent_type: str, session_id: str) -> None:
    path = sidecar_path(agent_type, session_id)
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass
    if agent_type == "cursor":
        clear_cursor_suffixes(session_id)


def write_tombstone(agent_type: str, session_id: str, *, ended_at: str) -> None:
    path = tombstone_path(agent_type, session_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"ended_at": ended_at}
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f)
            f.write("\n")
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def read_tombstone(agent_type: str, session_id: str) -> dict | None:
    path = tombstone_path(agent_type, session_id)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None
    return data if isinstance(data, dict) else None


def clear_tombstone(agent_type: str, session_id: str) -> None:
    path = tombstone_path(agent_type, session_id)
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass
