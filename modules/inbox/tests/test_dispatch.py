import json
import os
import time

from agent_inbox import dispatch, store
from agent_inbox.dispatch import dispatch_entry, render_message
from agent_inbox.validate import validate_request
from limits import PATIENCE

CHOICE = {"type": "choice", "options": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}]}


def _ask(conn):
    req = validate_request({"title": "Which split?", "control": CHOICE}, "ask")
    return store.create_entry(conn, "ask", req, engine="claude", session_id="s-1")


def _fake_wake(monkeypatch, result):
    """Wake starts instantly and has finished by the next sweep."""
    started = []
    monkeypatch.setattr(
        "agent_inbox.dispatch.start_wake",
        lambda entry_id, sid, message: started.append(message) or {"pid": 424242, "msg": "m", "out": "o"},
    )
    monkeypatch.setattr("agent_inbox.dispatch.wake_result", lambda inflight: result)
    return started


def _deliver(conn, entry_id):
    out = dispatch_entry(conn, entry_id)
    return dispatch_entry(conn, entry_id) if out == "started" else out


class _Reach:
    def __init__(self, status, reachable_at=None, headless=False):
        self.status = status
        self.reachable_at = reachable_at
        self.headless = headless


def test_message_shape():
    text = render_message(
        {"id": "ib-7k3q", "title": "Which split?", "answer": {"value": "b", "comment": "thin", "via": "web", "at": "t"}},
        {"event": "answer", "value": "b", "comment": "thin", "via": "web", "at": "t"},
    )
    assert 'Inbox answer for ib-7k3q ("Which split?")' in text
    assert "Comment: thin" in text
    payload = json.loads(text.strip().splitlines()[-2])
    assert payload["entry"] == "ib-7k3q" and payload["value"] == "b"
    assert text.strip().endswith("Full entry: agt inbox get ib-7k3q")


def test_skips_a_live_waiter(conn, monkeypatch):
    e = _ask(conn)
    store.answer(conn, e["id"], "b", via="web")
    store.set_waiter(conn, e["id"], 1)
    monkeypatch.setattr("agent_inbox.dispatch.pid_alive", lambda pid: True)
    called = {}
    monkeypatch.setattr("agent_inbox.dispatch.start_wake", lambda *a, **k: called.setdefault("n", 1))
    assert dispatch_entry(conn, e["id"]) is None
    assert called == {}


def test_dead_waiter_falls_through_to_wake(conn, monkeypatch):
    e = _ask(conn)
    store.answer(conn, e["id"], "a", via="cli")
    store.set_waiter(conn, e["id"], 999999)
    monkeypatch.setattr("agent_inbox.dispatch.pid_alive", lambda pid: False)
    monkeypatch.setattr("agent_inbox.dispatch.reach_for", lambda entry: _Reach("resumable"))
    _fake_wake(monkeypatch, {"result": "landed", "mode": "resume"})
    out = _deliver(conn, e["id"])
    assert out == "delivered"
    got = store.get_entry(conn, e["id"])
    assert got["state"] == "delivered"
    assert got["waiter_pid"] is None
    assert got["delivery"]["attempts"] == 1


def test_third_failure_marks_undelivered(conn, monkeypatch):
    e = _ask(conn)
    store.answer(conn, e["id"], "a", via="cli")
    monkeypatch.setattr("agent_inbox.dispatch.reach_for", lambda entry: _Reach("resumable"))
    _fake_wake(monkeypatch, {"result": "undelivered", "mode": "resume"})
    monkeypatch.setattr("agent_inbox.dispatch.pid_alive", lambda pid: False)
    for _ in range(3):
        _deliver(conn, e["id"])
    assert store.get_entry(conn, e["id"])["state"] == "undelivered"


def test_held_does_not_burn_an_attempt(conn, monkeypatch):
    e = _ask(conn)
    store.answer(conn, e["id"], "a", via="cli")
    monkeypatch.setattr(
        "agent_inbox.dispatch.reach_for",
        lambda entry: _Reach("held", "2026-11-23T19:00:00"),
    )
    assert dispatch_entry(conn, e["id"]) == "held"
    got = store.get_entry(conn, e["id"])
    assert got["state"] == "answered"
    assert got["delivery"]["attempts"] == 0
    assert got["delivery"]["reachability"] == "held"


def test_a_codex_limit_holds_without_a_wake_then_retries_at_reset(conn, monkeypatch):
    from agent_inbox.reach import classify

    e = store.create_entry(
        conn, "ask", validate_request({"title": "Which split?", "control": CHOICE}, "ask"),
        engine="codex", session_id="thread-1",
    )
    store.answer(conn, e["id"], "a", via="cli")
    reset = 1795874271
    clock = [reset - 3600]
    view = {"alive": False, "agent_type": "codex", "limit": {"reason": "rate_limit", "reset": reset}}
    monkeypatch.setattr(
        "agent_inbox.dispatch.reach_for",
        lambda entry: classify(view, budget=None, last=None, now=lambda: clock[0]),
    )
    monkeypatch.setattr("agent_inbox.dispatch.pid_alive", lambda pid: False)
    started = _fake_wake(monkeypatch, {"result": "landed", "mode": "resume"})
    for _ in range(5):
        assert dispatch_entry(conn, e["id"]) == "held"
        clock[0] += 600
    got = store.get_entry(conn, e["id"])
    assert started == []
    assert got["state"] == "answered"
    assert got["delivery"]["attempts"] == 0 and got["delivery"]["results"] == []
    assert got["delivery"]["reachability"] == "held" and got["delivery"]["reachable_at"]
    clock[0] = reset
    assert _deliver(conn, e["id"]) == "delivered"
    got = store.get_entry(conn, e["id"])
    assert len(started) == 1
    assert got["state"] == "delivered" and got["delivery"]["attempts"] == 1
    assert got["delivery"]["reachability"] == "resumable"


def test_a_running_wake_is_never_started_twice(conn, monkeypatch):
    e = _ask(conn)
    store.answer(conn, e["id"], "a", via="cli")
    monkeypatch.setattr("agent_inbox.dispatch.reach_for", lambda entry: _Reach("resumable"))
    started = _fake_wake(monkeypatch, {"result": "landed", "mode": "resume"})
    monkeypatch.setattr("agent_inbox.dispatch.pid_alive", lambda pid: True)
    assert dispatch_entry(conn, e["id"]) == "started"
    for _ in range(5):
        assert dispatch_entry(conn, e["id"]) == "inflight"
    assert len(started) == 1
    assert store.get_entry(conn, e["id"])["state"] == "answered"
    monkeypatch.setattr("agent_inbox.dispatch.pid_alive", lambda pid: False)
    assert dispatch_entry(conn, e["id"]) == "delivered"
    got = store.get_entry(conn, e["id"])
    assert got["state"] == "delivered" and "inflight" not in got["delivery"]


def test_nothing_pending_skips_reachability(conn, monkeypatch):
    e = _ask(conn)
    called = []
    monkeypatch.setattr("agent_inbox.dispatch.reach_for", lambda entry: called.append(1) or _Reach("live"))
    assert dispatch_entry(conn, e["id"]) is None
    assert called == []


def test_start_wake_returns_before_a_slow_wake_finishes(tmp_path, monkeypatch):
    go = tmp_path / "go"
    fake = tmp_path / "agt"
    fake.write_text(
        "#!/bin/sh\n"
        f'i=0; while [ ! -f "{go}" ] && [ "$i" -lt {PATIENCE * 10} ]; do sleep 0.1; i=$((i + 1)); done\n'
        'echo \'{"result": "landed", "mode": "resume"}\'\n'
    )
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    began = time.monotonic()
    inflight = dispatch.start_wake("ib-test", "s-1", "hello")
    assert time.monotonic() - began < PATIENCE / 2
    assert dispatch.pid_alive(inflight["pid"])
    go.write_text("1")
    deadline = time.monotonic() + PATIENCE
    while dispatch.pid_alive(inflight["pid"]) and time.monotonic() < deadline:
        time.sleep(0.1)
    assert not dispatch.pid_alive(inflight["pid"])
    assert dispatch.wake_result(inflight) == {"result": "landed", "mode": "resume"}
    assert not any(os.path.exists(inflight[key]) for key in ("msg", "out", "err"))


def test_retries_count_from_the_last_success(conn, monkeypatch):
    e = _ask(conn)
    monkeypatch.setattr("agent_inbox.dispatch.reach_for", lambda entry: _Reach("live"))
    monkeypatch.setattr("agent_inbox.dispatch.pid_alive", lambda pid: False)
    outcome = {"result": "undelivered", "mode": "nudge"}
    monkeypatch.setattr(
        "agent_inbox.dispatch.start_wake", lambda entry_id, sid, message: {"pid": 424242, "msg": "m", "out": "o"}
    )
    monkeypatch.setattr("agent_inbox.dispatch.wake_result", lambda inflight: dict(outcome))
    store.add_followup(conn, e["id"], "first?", via="web")
    for _ in range(2):
        _deliver(conn, e["id"])
    outcome["result"] = "landed"
    assert _deliver(conn, e["id"]) == "delivered"
    store.add_followup(conn, e["id"], "second?", via="web")
    outcome["result"] = "undelivered"
    assert _deliver(conn, e["id"]) == "retry"
    assert store.get_entry(conn, e["id"])["state"] == "open"


def test_a_failed_follow_up_leaves_the_ask_answerable(conn, monkeypatch, capsys):
    from agent_inbox.cli import main

    e = _ask(conn)
    monkeypatch.setattr("agent_inbox.dispatch.reach_for", lambda entry: _Reach("live"))
    monkeypatch.setattr("agent_inbox.dispatch.pid_alive", lambda pid: False)
    started = _fake_wake(monkeypatch, {"result": "undelivered", "mode": "nudge"})
    seq = store.add_followup(conn, e["id"], "why b?", via="web")["seq"]
    outcomes = [_deliver(conn, e["id"]) for _ in range(3)]
    assert outcomes == ["retry", "retry", "undelivered"]
    got = store.get_entry(conn, e["id"])
    assert got["state"] == "open"
    assert got["delivery"]["failed_seqs"] == [seq] and got["delivery"]["failures"] == 0
    assert dispatch_entry(conn, e["id"]) is None
    assert len(started) == 3
    assert main(["answer", e["id"], "--value", "b", "--via", "chat"]) == 0
    assert store.get_entry(conn, e["id"])["state"] == "delivered"


def test_an_undelivered_answer_takes_a_later_answer(conn, monkeypatch):
    e = _ask(conn)
    store.answer(conn, e["id"], "a", via="web")
    monkeypatch.setattr("agent_inbox.dispatch.reach_for", lambda entry: _Reach("live"))
    monkeypatch.setattr("agent_inbox.dispatch.pid_alive", lambda pid: False)
    _fake_wake(monkeypatch, {"result": "undelivered", "mode": "nudge"})
    for _ in range(3):
        _deliver(conn, e["id"])
    assert store.get_entry(conn, e["id"])["state"] == "undelivered"
    store.answer(conn, e["id"], "b", via="cli")
    got = store.get_entry(conn, e["id"])
    assert got["state"] == "answered" and got["answer"]["value"] == "b"
    assert got["delivery"]["failures"] == 0
    assert _deliver(conn, e["id"]) == "retry"


def test_a_wake_with_no_result_keeps_its_stderr(tmp_path):
    out, err = tmp_path / "w.out", tmp_path / "w.err"
    out.write_text("")
    err.write_text("agent-registry: timed out\n")
    got = dispatch.wake_result({"msg": str(tmp_path / "w.msg"), "out": str(out), "err": str(err)})
    assert got == {"result": "undelivered", "mode": None, "error": "agent-registry: timed out"}
    assert not out.exists() and not err.exists()


def test_a_follow_up_on_an_agent_post_is_delivered(conn, monkeypatch):
    post = store.create_entry(conn, "post", validate_request({"title": "run done"}, "post"), engine="codex", session_id="s-2")
    store.add_followup(conn, post["id"], "why did X fail?", via="web")
    monkeypatch.setattr("agent_inbox.dispatch.reach_for", lambda entry: _Reach("resumable"))
    monkeypatch.setattr("agent_inbox.dispatch.pid_alive", lambda pid: False)
    started = _fake_wake(monkeypatch, {"result": "landed", "mode": "resume"})
    assert _deliver(conn, post["id"]) == "delivered"
    assert "why did X fail?" in started[0]
    got = store.get_entry(conn, post["id"])
    assert got["state"] == "read" and got["delivery"]["delivered_seq"] > 0


def test_held_wake_result_marks_undelivered_and_never_retries(conn, monkeypatch):
    from agent_inbox import serve

    e = _ask(conn)
    store.answer(conn, e["id"], "a", via="web")
    monkeypatch.setattr("agent_inbox.dispatch.reach_for", lambda entry: _Reach("live"))
    monkeypatch.setattr("agent_inbox.dispatch.pid_alive", lambda pid: False)
    started = _fake_wake(monkeypatch, {"result": "held", "mode": "nudge"})
    assert _deliver(conn, e["id"]) == "held"
    got = store.get_entry(conn, e["id"])
    assert got["state"] == "undelivered"
    assert got["delivery"]["attempts"] == 1
    assert got["delivery"]["results"][-1]["result"] == "held"
    assert len(started) == 1
    # Subsequent dispatches and sweeps do not send another nudge.
    assert dispatch_entry(conn, e["id"]) is None
    monkeypatch.setattr("agent_inbox.serve.refresh_reach", lambda c: [])
    monkeypatch.setattr("agent_inbox.notify.push_pending", lambda c: None)
    serve.sweep(conn)
    assert len(started) == 1


def test_held_follow_up_never_retries_and_leaves_ask_open(conn, monkeypatch):
    e = _ask(conn)
    monkeypatch.setattr("agent_inbox.dispatch.reach_for", lambda entry: _Reach("live"))
    monkeypatch.setattr("agent_inbox.dispatch.pid_alive", lambda pid: False)
    started = _fake_wake(monkeypatch, {"result": "held", "mode": "nudge"})
    seq = store.add_followup(conn, e["id"], "why b?", via="web")["seq"]
    assert _deliver(conn, e["id"]) == "held"
    got = store.get_entry(conn, e["id"])
    assert got["state"] == "open"
    assert got["delivery"]["attempts"] == 1
    assert got["delivery"]["failed_seqs"] == [seq]
    assert got["delivery"]["failures"] == 0
    assert dispatch_entry(conn, e["id"]) is None
    assert len(started) == 1
