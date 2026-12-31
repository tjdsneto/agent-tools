"""One made-up entry for each state the inbox can show, for the tests that compare two views of them."""
from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone

from psycopg.types.json import Jsonb

from agent_inbox import artifacts, store
from agent_inbox.validate import validate_request

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64
SCRIPT = "<script>alert(1)</script>"
CHOICE = {"type": "choice", "options": [
    {"id": "wait", "label": "Wait for Friday", "description": "Costs two days."},
    {"id": "now", "label": "Ship now & tell them", "recommended": True, "description": "One restart."},
]}
MULTI = {"type": "multi", "options": [
    {"id": "a", "label": "Alpha", "default": True}, {"id": "b", "label": "Beta"}, {"id": "c", "label": "Gamma"},
]}
OWN_OTHER = {"type": "choice", "options": [{"id": "yes", "label": "Yes"}, {"id": "other", "label": "Something else"}]}
SOURCE = {"kind": "ana-issue", "project": "demo", "id": "0042", "title": "The nightly report"}
INTENT = {"id": "tp-aaaa", "title": "Ship the report", "kind": "intent"}
TOPIC = {"id": "tp-bbbb", "title": "Pick a day", "kind": "topic"}
HELD = {"results": [{"at": "2026-12-09T12:00:00+00:00", "result": "held", "mode": "nudge"}]}
BLOCKER = "demo:main-checkout-dirty"


def _file(name: str, kind: str, mime: str, data: bytes) -> dict:
    return {"name": name, "kind": kind, "mime": mime, "size": len(data), "sha256": hashlib.sha256(data).hexdigest(), "data": data, "embed": None}


def make_states(conn, change: dict | None = None) -> dict[str, str]:
    """Store them all and return {name: id}. change is a stored change (change_fixture), for the one under review."""
    made: dict[str, str] = {}

    def add(name: str, kind: str, request: dict, *, asker: dict | None = None, files=(), path=None, **columns) -> str:
        asker = asker or {"engine": "claude", "session_id": f"session-{name}", "cwd": "/x/demo"}
        entry = store.create_entry(conn, kind, validate_request(request, kind, script=asker.get("script")), **asker)
        if files:
            artifacts.save(conn, entry["id"], list(files))
        if path:
            columns["topic_path"] = Jsonb(path)
        for column, value in columns.items():
            conn.execute(f"UPDATE entries SET {column} = %s WHERE id = %s", (value, entry["id"]))
        made[name] = entry["id"]
        return entry["id"]

    def ask(name: str, control: dict = CHOICE, *, title: str | None = None, delivery: dict | None = None, state: str | None = None, **rest) -> str:
        more = {k: rest.pop(k) for k in ("asker", "files", "path") if k in rest}
        columns = {"delivery": Jsonb(delivery)} if delivery is not None else {}
        entry_id = add(name, "ask", {"title": title or f"Which day for {name}?", "control": control, **rest}, **more, **columns)
        if state:
            conn.execute("UPDATE entries SET state = %s WHERE id = %s", (state, entry_id))
        return entry_id

    def answered(name: str, value, *, state: str = "answered", delivery: dict | None = None, comment: str = "", via: str = "web", **rest) -> str:
        entry_id = ask(name, **rest)
        store.answer(conn, entry_id, value, comment=comment, via=via)
        conn.execute(
            "UPDATE entries SET state = %s, delivery = delivery || %s WHERE id = %s", (state, Jsonb(delivery or {}), entry_id),
        )
        return entry_id

    image, log = _file("shot.png", "image", "image/png", PNG), _file("run.log", "text", "text/plain", b"line one\n")

    # Open questions.
    full = ask(
        "open", title="Which day <b>ships</b> the report?", summary=f"The report is **ready**. {SCRIPT}",
        digest=f"| Day | Cost |\n|---|---|\n| Friday | two days |\n\n![The page](artifact:shot.png)\n\n{SCRIPT}",
        context="It runs *every night*.", detail=f"See [the log](artifact:run.log). {SCRIPT}", source=SOURCE,
        links=[{"label": "Read the draft", "url": "https://example.com/draft", "note": "two pages"}],
        files=[image, log], path=[INTENT, TOPIC], delivery={"reachability": "live"},
    )
    seq = store.add_followup(conn, full, f"Is Friday safe? {SCRIPT}", via="web")["seq"]
    store.add_reply(conn, full, f"Yes, see artifact:run.log {SCRIPT}")
    store.add_followup(conn, full, "And Monday?", via="web")
    conn.execute("UPDATE entries SET delivery = delivery || %s WHERE id = %s", (Jsonb({"delivered_seq": seq}), full))
    store.rate_summary(conn, full, "up", store.summary_mark(store.get_entry(conn, full)["summary"]))
    ask("multi", MULTI, priority="urgent")
    ask("short text", {"type": "text", "size": "short"})
    ask("long text", {"type": "text", "size": "long"})
    ask("approve", {"type": "approve"})
    # Asked before "other" was reserved for the option the page adds.
    conn.execute("UPDATE entries SET control = %s WHERE id = %s", (Jsonb(OWN_OTHER), ask("own other")))
    ask("held", delivery={"reachability": "held", "reachable_at": "2026-11-24T02:10:00"})
    ask("held for now", delivery={"reachability": "held"})
    ask("unreachable", delivery={"reachability": "unreachable"})
    ask("from an agent", asker={"script": "autopilot", "asker_identity": {
        "attended": False, "agent": "worker", "item": "0042", "agent_project": "demo", "run": "20261124-worker", "ana_session_id": "session-run"}}, source=SOURCE)
    ask("from a chat, by an ana command", asker={"script": "autopilot", "cwd": "/x/demo", "asker_identity": {"attended": True}}, source=SOURCE)
    ask("from a script", asker={"script": "nightly", "asker_identity": {"attended": False}}, source={"kind": "file", "ref": "notes/plan.md"})
    for n in ("0080", "0081", "0083"):
        ask(f"blocked {n}", blocker=BLOCKER, source={**SOURCE, "id": n})
    ask("followup held", delivery={**HELD, "reachability": "live", "failed_seqs": [1]})
    ask("framed", {**CHOICE, "bridge": True}, html='<img src="artifact:shot.png"><p data-choice="now">x</p>', files=[image, log])
    ask("player", files=[artifacts.read_embed("walk=https://youtu.be/dQw4w9WgXcQ")])
    improving = ask("improving")
    store.save_improve(conn, improving, {"status": "running", "current_round": 2, "rounds": [{}, {}]})
    if change:
        review = ask("change", {"type": "approve"}, change=change)
        store.save_comment(conn, review, path="a.py", side="new", start="5", end="6", commit=change["head"], text="Why 500?")
        done = ask("change answered", {"type": "approve"}, change=change)
        store.save_comment(conn, done, path="b.md", side="new", start="1", end="1", commit=change["head"], text="Say it shorter.")
        store.answer(conn, done, "revise", comment="", via="web")

    # Answered ones.
    answered("sent", "now")
    answered("sending", "wait", delivery={"inflight": True}, comment="Not before noon.")
    answered("saved", "now", asker={"script": "nightly", "asker_identity": {}}, source=SOURCE, via="telegram")
    answered("delivered", ["a", "c"], control=MULTI, state="delivered", via="chat")
    answered("resumed", "other", state="delivered", delivery={"headless": True}, comment="Ask me on Monday.")
    answered("written", "Two lines\nof text", control={"type": "text", "size": "long"}, state="delivered")
    answered("approved", "approve", control={"type": "approve"}, state="delivered", via="cli")
    answered("not delivered", "now", state="undelivered")
    answered("held back", "now", state="undelivered", delivery=HELD)
    answered("dismissed", "now", state="undelivered", delivery={"dismissed": True})

    # Closed without one.
    for state in ("expired", "withdrawn", "superseded"):
        ask(state, state=state)

    # Reports.
    add("unread", "post", {
        "title": "The report ran", "summary": f"Three parts, one failed. {SCRIPT}", "detail": "All of it.", "context": "Every night.",
    }, files=[image, log], path=[INTENT, TOPIC])
    add("read", "post", {"title": "An older report", "summary": "Fine."}, state="read", created_at=datetime.now(timezone.utc) - timedelta(days=3))
    add("archived", "post", {"title": "Put away"}, state="archived")
    add("run", "post", {"title": "demo/worker failed: no disk", "class": "activity"}, asker={"script": "autopilot", "cwd": "/x/demo"})
    failed = add("rewrite failed", "post", {"title": "A long report", "summary": "Long."})
    store.save_improve(conn, failed, {"status": "failed", "rounds": [{"error": f"no answer {SCRIPT}"}]})
    store.save_review(conn, failed, verdict="mixed", note="Too long", tags=["digest"])
    return made
