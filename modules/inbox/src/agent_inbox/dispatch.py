from __future__ import annotations

import json
import os
import subprocess
import uuid
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb

from agent_inbox import store
from agent_inbox.reach import Reach, for_entry

MAX_ATTEMPTS = 3

# Wake processes this serve started. A finished child stays a zombie until polled,
# and os.kill(zombie, 0) succeeds, so children are checked through their Popen.
_children: dict[int, subprocess.Popen] = {}


def pid_alive(pid: int) -> bool:
    child = _children.get(pid)
    if child is not None:
        if child.poll() is None:
            return True
        _children.pop(pid, None)
        return False
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def reach_for(entry: dict) -> Reach:
    return for_entry(entry)


def render_message(entry: dict, event: dict) -> str:
    label = "answer" if event["event"] == "answer" else "follow-up"
    value = event.get("value", event.get("text", ""))
    lines = [f'Inbox {label} for {entry["id"]} ("{entry["title"]}"): {value}']
    if event.get("comment"):
        lines.append(f"Comment: {event['comment']}")
    for c in event.get("comments") or []:
        # A line comment on a change under review: where it is, then what Tiago wrote.
        at = f"{c['start']}" if c["start"] == c["end"] else f"{c['start']}-{c['end']}"
        lines.append(f"Line comment {c['path']}:{at} ({c['side']}, {c['commit'][:7]}): {c['text']}")
    lines.append(json.dumps({"entry": entry["id"], **event}, default=str))
    lines.append(f"Full entry: agt inbox get {entry['id']}")
    return "\n".join(lines) + "\n"


def _work_dir() -> Path:
    path = Path(os.environ.get("TMPDIR", "/tmp")) / "agent-inbox"
    path.mkdir(parents=True, exist_ok=True)
    return path


def start_wake(entry_id: str, session_id: str, message: str) -> dict:
    """Start `agt registry wake` detached and return at once.

    Resuming an exited session runs the agent's whole turn inside that command, which
    can take many minutes. Serve must not block on it, and must not start it twice.
    """
    stem = _work_dir() / f"{entry_id}-{uuid.uuid4().hex[:8]}"
    msg, out, err = (stem.with_suffix(s) for s in (".msg", ".out", ".err"))
    msg.write_text(message)
    with out.open("w") as fh, err.open("w") as eh:
        proc = subprocess.Popen(
            ["agt", "registry", "wake", session_id, "--message", str(msg)],
            stdout=fh, stderr=eh, stdin=subprocess.DEVNULL,
            start_new_session=True,
        )
    _children[proc.pid] = proc
    return {"pid": proc.pid, "msg": str(msg), "out": str(out), "err": str(err), "started_at": store._now_iso()}


def _read(path: str | None) -> str:
    if not path:
        return ""
    try:
        return Path(path).read_text()
    except OSError:
        return ""


def wake_result(inflight: dict) -> dict:
    """Read a finished wake's JSON result and remove its files.

    No JSON means the wake never reported; its stderr says why.
    """
    text, err = _read(inflight["out"]), _read(inflight.get("err"))
    for key in ("msg", "out", "err"):
        if inflight.get(key):
            Path(inflight[key]).unlink(missing_ok=True)
    try:
        if text.strip():
            return json.loads(text)
    except json.JSONDecodeError:
        pass
    failed = {"result": "undelivered", "mode": None}
    if err.strip():
        failed["error"] = err.strip()[-500:]
    return failed


def _save(conn, entry_id: str, delivery: dict, *, state: str | None = None) -> None:
    if state:
        conn.execute(
            "UPDATE entries SET delivery = %s, state = %s, waiter_pid = NULL, updated_at = now() WHERE id = %s",
            (Jsonb(delivery), state, entry_id),
        )
    else:
        conn.execute(
            "UPDATE entries SET delivery = %s, updated_at = now() WHERE id = %s",
            (Jsonb(delivery), entry_id),
        )


def _record(conn, entry_id: str, delivery: dict, inflight: dict, result: dict) -> str:
    event = inflight["event"]
    outcome = result.get("result")
    ok = outcome in {"landed", "already_awake"}
    delivery["attempts"] = delivery["attempts"] + 1
    # Failures since the last success: an entry's answer and each follow-up get their own retries.
    delivery["failures"] = 0 if ok else delivery.get("failures", 0) + 1
    row = {"at": store._now_iso(), "result": outcome, "mode": result.get("mode")}
    if result.get("error"):
        row["error"] = result["error"]
    if result.get("reason"):
        row["reason"] = result["reason"]
    delivery["results"] = [*delivery["results"], row]
    if ok:
        if event["event"] == "followup":
            delivery["delivered_seq"] = event["seq"]
        delivery["headless"] = bool(inflight.get("headless"))
        _save(conn, entry_id, delivery, state="delivered" if event["event"] == "answer" else None)
        return "delivered"
    # A held cross-session delivery means the live session rejected/held the wake (e.g. mode mismatch);
    # do not burn retries or send duplicate nudges.
    if outcome == "held":
        if event["event"] == "followup":
            delivery["failed_seqs"] = [*delivery.get("failed_seqs", []), event["seq"]]
            delivery["failures"] = 0
            _save(conn, entry_id, delivery)
            return "held"
        _save(conn, entry_id, delivery, state="undelivered")
        return "held"
    if delivery["failures"] < MAX_ATTEMPTS:
        _save(conn, entry_id, delivery)
        return "retry"
    if event["event"] == "followup":
        # Only this follow-up is given up; the entry stays as it was, and the next event starts fresh.
        delivery["failed_seqs"] = [*delivery.get("failed_seqs", []), event["seq"]]
        delivery["failures"] = 0
        _save(conn, entry_id, delivery)
        return "undelivered"
    _save(conn, entry_id, delivery, state="undelivered")
    return "undelivered"


def dispatch_entry(conn: psycopg.Connection, entry_id: str) -> str | None:
    """Advance delivery of the pending answer or follow-up by one step.

    Returns "started" when a wake was launched, "inflight" while it runs, the outcome
    once it finishes, the reachability when it cannot be sent, or None when nothing
    is pending or a live waiter owns it.
    """
    entry = store.get_entry(conn, entry_id)
    if not entry["asker"].get("session_id"):
        return None
    pid = entry.get("waiter_pid")
    if pid and pid_alive(pid):
        return None
    if pid:
        store.clear_waiter(conn, entry_id, pid)
        entry = store.get_entry(conn, entry_id)
    delivery = dict(entry.get("delivery") or {})
    delivery.setdefault("attempts", 0)
    delivery.setdefault("results", [])
    delivery.setdefault("delivered_seq", 0)
    inflight = delivery.get("inflight")
    if inflight:
        if pid_alive(inflight["pid"]):
            return "inflight"
        result = wake_result(inflight)
        delivery.pop("inflight")
        return _record(conn, entry_id, delivery, inflight, result)
    event = _pending(entry, delivery)
    if event is None:
        return None
    reach = reach_for(entry)
    delivery["reachability"] = reach.status
    delivery["reachable_at"] = reach.reachable_at
    if reach.status in ("held", "unreachable"):
        _save(conn, entry_id, delivery)
        return reach.status
    inflight = start_wake(entry_id, entry["asker"]["session_id"], render_message(entry, event))
    delivery["inflight"] = {**inflight, "event": event, "headless": bool(reach.headless)}
    _save(conn, entry_id, delivery)
    return "started"


def _pending(entry: dict, delivery: dict) -> dict | None:
    if entry["state"] == "answered" and entry.get("answer"):
        return {"event": "answer", **entry["answer"]}
    after = max([delivery.get("delivered_seq") or 0, *delivery.get("failed_seqs", [])])
    for item in entry.get("thread") or []:
        if item["type"] == "followup" and item["seq"] > after:
            return {"event": "followup", "seq": item["seq"], "text": item.get("text"), "via": item.get("via")}
    return None
