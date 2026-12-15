import threading

import pytest

from agent_inbox import db, store
from agent_inbox.errors import ConflictError, ValidationError
from agent_inbox.validate import validate_request

CHOICE = {"type": "choice", "options": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}]}


def make_ask(conn, control=CHOICE):
    req = validate_request({"title": "Which split?", "control": control}, "ask")
    return store.create_entry(conn, "ask", req, engine="claude", session_id="s-1")


def test_answer_records_value_comment_via(conn):
    e = make_ask(conn)
    out = store.answer(conn, e["id"], "b", comment="keep it thin", via="web")
    assert out["state"] == "answered" and out["value"] == "b"
    got = store.get_entry(conn, e["id"])
    assert got["state"] == "answered"
    assert got["answer"]["value"] == "b"
    assert got["answer"]["comment"] == "keep it thin"
    assert got["answer"]["via"] == "web"
    assert got["answer"]["at"]


def test_second_answer_conflicts_and_names_the_first(conn):
    e = make_ask(conn)
    store.answer(conn, e["id"], "a", via="telegram")
    with pytest.raises(ConflictError, match="already answered via telegram: a"):
        store.answer(conn, e["id"], "b", via="web")


def test_invalid_answer_leaves_entry_open(conn):
    e = make_ask(conn)
    with pytest.raises(ValidationError):
        store.answer(conn, e["id"], "zzz", via="web")
    assert store.get_entry(conn, e["id"])["state"] == "open"


def test_bad_via_rejected(conn):
    e = make_ask(conn)
    with pytest.raises(ValidationError, match="via"):
        store.answer(conn, e["id"], "a", via="slack")


def test_post_takes_no_answer(conn):
    p = store.create_entry(conn, "post", validate_request({"title": "info"}, "post"), script="x")
    with pytest.raises(ValidationError, match="not a question"):
        store.answer(conn, p["id"], "a", via="web")


def test_concurrent_answers_exactly_one_wins(inbox_db, conn):
    e = make_ask(conn)
    results: list[str] = []
    barrier = threading.Barrier(2)

    def attempt(value):
        c = db.connect()
        barrier.wait()
        try:
            store.answer(c, e["id"], value, via="web")
            results.append("won")
        except ConflictError:
            results.append("lost")
        finally:
            c.close()

    threads = [threading.Thread(target=attempt, args=(v,)) for v in ("a", "b")]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == ["lost", "won"]


def test_answer_refuses_when_the_session_cannot_hear(conn, monkeypatch):
    e = make_ask(conn)
    monkeypatch.setattr(
        "agent_inbox.reach.for_entry",
        lambda entry: type("R", (), {"status": "held", "reachable_at": "19:00"})(),
    )
    with pytest.raises(ConflictError, match="held"):
        store.answer(conn, e["id"], "a", via="web")
    assert store.get_entry(conn, e["id"])["state"] == "open"


def test_a_chat_answer_is_delivered_at_once_and_skips_reachability(conn, monkeypatch):
    """The asker records the answer Tiago gave it in chat: it has the answer, so nothing is sent back."""
    e = make_ask(conn)

    def no_lookup(entry):
        raise AssertionError("a chat answer must not look up reachability")

    monkeypatch.setattr("agent_inbox.reach.for_entry", no_lookup)
    out = store.answer(conn, e["id"], "b", comment="said in chat", via="chat")
    assert out["state"] == "delivered"
    got = store.get_entry(conn, e["id"])
    assert got["state"] == "delivered" and got["answer"]["via"] == "chat"
    # The inbox and Telegram then refuse a second answer, naming the chat one.
    with pytest.raises(ConflictError, match="already answered via chat: b"):
        store.answer(conn, e["id"], "a", via="telegram")


def test_a_script_ask_is_answerable_and_never_dispatched(conn, monkeypatch):
    """No session: nothing to wake, so no reachability gate; the script reads the answer itself."""
    from agent_inbox import dispatch
    req = validate_request({"title": "Ship it?", "control": CHOICE}, "ask")
    e = store.create_entry(conn, "ask", {**req, "topic": "tp-fixture"}, script="autopilot")
    assert e["state"] == "open" and e["asker"]["session_id"] is None

    def no_lookup(entry):
        raise AssertionError("a script ask must not look up reachability")

    monkeypatch.setattr("agent_inbox.reach.for_entry", no_lookup)
    store.answer(conn, e["id"], "a", via="telegram")
    assert dispatch.dispatch_entry(conn, e["id"]) is None
    got = store.get_entry(conn, e["id"])
    assert got["state"] == "answered" and got["answer"]["value"] == "a"


def test_an_ask_needs_a_session_or_a_script(conn):
    req = validate_request({"title": "Q", "control": CHOICE}, "ask")
    with pytest.raises(ValidationError, match="--script"):
        store.create_entry(conn, "ask", req, engine="claude")


def test_other_answer_stores_the_stripped_comment_and_a_blank_one_stays_open(conn):
    e = make_ask(conn)
    out = store.answer(conn, e["id"], "other", comment="  because this  ", via="web")
    assert out["value"] == "other"
    got = store.get_entry(conn, e["id"])
    assert got["state"] == "answered"
    assert got["answer"]["value"] == "other"
    assert got["answer"]["comment"] == "because this"
    still = make_ask(conn)
    with pytest.raises(ValidationError, match="other needs a comment"):
        store.answer(conn, still["id"], "other", comment="  ", via="web")
    assert store.get_entry(conn, still["id"])["state"] == "open"
