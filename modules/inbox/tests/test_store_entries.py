import subprocess

import pytest

from agent_inbox import store
from agent_inbox.errors import NotFoundError, ValidationError
from agent_inbox.validate import validate_request

CHOICE = {"type": "choice", "options": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}]}


def make_ask(conn, cwd=None, **over):
    req = validate_request({"title": "Which split?", "control": CHOICE, **over}, "ask")
    return store.create_entry(conn, "ask", req, engine="claude", model="opus", session_id="s-1", cwd=cwd)


def test_create_ask_records_asker_and_opens(conn, tmp_path):
    e = make_ask(conn, cwd=str(tmp_path))
    from agent_inbox.ids import NEW_ID_RE
    assert NEW_ID_RE.fullmatch(e["id"])
    assert e["state"] == "open"
    assert e["mode"] == "resume"
    assert e["asker"] == {"engine": "claude", "model": "opus", "session_id": "s-1",
                          "cwd": str(tmp_path), "project": str(tmp_path), "script": None,
                          "attended": None, "agent": None, "agent_project": None, "item": None,
                          "run": None, "ana_session_id": None, "origin_session_id": None}
    assert e["thread"] == [] and e["revisions"] == []


def test_project_is_git_root(conn, tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    sub = tmp_path / "deep" / "dir"
    sub.mkdir(parents=True)
    e = make_ask(conn, cwd=str(sub))
    assert e["asker"]["project"] == str(tmp_path.resolve())


def test_ask_needs_engine_and_session(conn):
    req = validate_request({"title": "t", "control": CHOICE}, "ask")
    with pytest.raises(ValidationError, match="--engine and --session-id"):
        store.create_entry(conn, "ask", req, engine="claude", session_id=None)
    with pytest.raises(ValidationError, match="--engine and --session-id"):
        store.create_entry(conn, "ask", req, engine=None, session_id="s")


def test_post_from_script_or_session(conn):
    req = validate_request({"title": "Nightly run done"}, "post")
    e = store.create_entry(conn, "post", req, script="nightly-backup")
    assert e["state"] == "unread" and e["mode"] is None and e["asker"]["script"] == "nightly-backup"
    with pytest.raises(ValidationError, match="--session-id or --script"):
        store.create_entry(conn, "post", req)
    with pytest.raises(ValidationError, match="needs --engine"):
        store.create_entry(conn, "post", req, session_id="s")


def test_get_unknown_raises(conn):
    with pytest.raises(NotFoundError):
        store.get_entry(conn, "ib-zzzz")


def test_list_orders_urgent_first_then_oldest_and_filters(conn):
    first = make_ask(conn)
    second = make_ask(conn, priority="urgent")
    third = make_ask(conn)
    post = store.create_entry(conn, "post", validate_request({"title": "info"}, "post"), script="x")
    ids = [e["id"] for e in store.list_entries(conn)]
    assert ids == [second["id"], first["id"], third["id"], post["id"]]
    assert [e["id"] for e in store.list_entries(conn, kind="post")] == [post["id"]]
    assert [e["id"] for e in store.list_entries(conn, states=["unread"])] == [post["id"]]
    assert len(store.list_entries(conn, limit=2)) == 2
    assert "html" not in store.list_entries(conn)[0]


def test_list_needs_order_intent_filter_and_dismissed_in_sql(conn):
    from psycopg.types.json import Jsonb

    root = {"id": "tp-root", "title": "Root", "kind": "intent"}
    plan = {"id": "tp-plan", "title": "Plan", "kind": "topic"}
    fork = {"id": "tp-fork", "title": "Fork", "kind": "intent"}
    topic_only = {"id": "tp-only", "title": "Topic only", "kind": "topic"}

    expired_q = make_ask(conn, priority="urgent")
    conn.execute("UPDATE entries SET state = 'expired', created_at = now() - interval '5 hours' WHERE id = %s", (expired_q["id"],))
    dismissed_q = make_ask(conn, priority="urgent")
    conn.execute(
        "UPDATE entries SET state = 'undelivered', delivery = '{\"dismissed\": true}'::jsonb WHERE id = %s",
        (dismissed_q["id"],),
    )
    unread_urgent = store.create_entry(conn, "post", validate_request({"title": "Urgent info", "priority": "urgent"}, "post"), script="x")
    unread_normal = store.create_entry(conn, "post", validate_request({"title": "Normal info"}, "post"), script="x")
    open_normal = make_ask(conn)
    open_urgent = make_ask(conn, priority="urgent")

    conn.execute("UPDATE entries SET topic_path = %s WHERE id = %s", (Jsonb([root, plan]), open_normal["id"]))
    conn.execute("UPDATE entries SET topic_path = %s WHERE id = %s", (Jsonb([root, plan, fork]), open_urgent["id"]))
    conn.execute("UPDATE entries SET topic_path = %s WHERE id = %s", (Jsonb([topic_only, plan]), unread_normal["id"]))

    ids = [e["id"] for e in store.list_entries(conn, order="needs", exclude_dismissed=True)]
    assert ids == [open_urgent["id"], open_normal["id"], unread_urgent["id"], unread_normal["id"], expired_q["id"]]
    assert dismissed_q["id"] not in ids

    assert [e["id"] for e in store.list_entries(conn, intent="tp-root")] == [open_normal["id"]]
    assert [e["id"] for e in store.list_entries(conn, intent="tp-fork")] == [open_urgent["id"]]
    assert [e["id"] for e in store.list_entries(conn, intent="tp-only")] == [unread_normal["id"]]
    assert store.list_entries(conn, states=[]) == []
    assert store.list_intents(conn, exclude_dismissed=True, order="needs") == [
        ("tp-fork", "Fork"),
        ("tp-root", "Root"),
        ("tp-only", "Topic only"),
    ]


@pytest.mark.parametrize("order", ["needs", "oldest", "newest", "urgent", "updated", None])
def test_list_entries_cursor_pagination_walks_all_orders_without_gaps(conn, order):
    entries = []
    for i in range(6):
        prio = ("urgent", "normal", "low")[i % 3]
        if i % 2 == 0:
            e = make_ask(conn, priority=prio)
            if i == 4:
                conn.execute("UPDATE entries SET state = 'expired' WHERE id = %s", (e["id"],))
        else:
            e = store.create_entry(conn, "post", validate_request({"title": f"P{i}", "priority": prio}, "post"), script="x")
        conn.execute(
            "UPDATE entries SET created_at = now() - make_interval(hours => %s), updated_at = now() - make_interval(hours => %s) WHERE id = %s",
            (10 - i, (i * 3) % 7, e["id"]),
        )
        entries.append(e)

    expected = [e["id"] for e in store.list_entries(conn, order=order, limit=None)]
    assert len(expected) == 6

    collected = []
    cursor = None
    for _ in range(3):
        page = store.list_entries(conn, order=order, limit=2, after=cursor)
        collected.extend(e["id"] for e in page)
        cursor = store.encode_cursor(page[-1], order)
    assert collected == expected
    assert store.list_entries(conn, order=order, limit=2, after=cursor) == []
    # Invalid or mismatched cursors fall back cleanly to the first page.
    assert [e["id"] for e in store.list_entries(conn, order=order, limit=2, after="not-a-cursor")] == expected[:2]
    other = "oldest" if order != "oldest" else "newest"
    wrong_cursor = store.encode_cursor(store.list_entries(conn, order=other, limit=1)[0], other)
    assert [e["id"] for e in store.list_entries(conn, order=order, limit=2, after=wrong_cursor)] == expected[:2]
