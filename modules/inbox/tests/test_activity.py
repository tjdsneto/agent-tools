import json

import pytest

from agent_inbox import cli, db, store
from agent_inbox.errors import ValidationError
from agent_inbox.validate import validate_request


def test_post_class_validation():
    assert validate_request({"title": "Run"}, "post")["class"] == "report"
    for value in ("report", "activity"):
        assert validate_request({"title": "Run", "class": value}, "post")["class"] == value
    with pytest.raises(ValidationError, match="post class"):
        validate_request({"title": "Run", "class": "unexpected"}, "post")


def test_existing_database_gains_post_class(conn):
    conn.execute("ALTER TABLE entries DROP COLUMN post_class")
    conn.execute("INSERT INTO entries (id, kind, priority, title, state) VALUES ('ib-old', 'post', 'low', 'Old report', 'unread')")
    db.ensure_schema(conn)
    old = store.get_entry(conn, "ib-old")
    assert (old["class"], old["state"]) == ("report", "unread")


def test_backfill_cli_counts_first_and_preserves_other_reports(conn, capsys):
    def post(title, script="autopilot"):
        return store.create_entry(conn, "post", validate_request({"title": title}, "post"), script=script)

    legacy = post("ana/worker finished (schedule)")
    recent = post("ana/worker failed: no report")
    store.archive(conn, recent["id"])
    report = post("ana/0115 worker finished (abc1234)")
    escalation = post("ana/20261213-worker: main checkout changed")
    other_script = post("ana/worker finished (schedule)", script="other")

    assert cli.main(["backfill-activity"]) == 0
    assert json.loads(capsys.readouterr().out) == {"matched": 2, "applied": False}
    assert store.get_entry(conn, legacy["id"])["state"] == "unread"
    assert cli.main(["backfill-activity", "--apply"]) == 0
    assert json.loads(capsys.readouterr().out) == {"matched": 2, "applied": True}
    for entry, state in ((legacy, "read"), (recent, "archived")):
        updated = store.get_entry(conn, entry["id"])
        assert (updated["class"], updated["state"]) == ("activity", state)
    for entry in (report, escalation, other_script):
        updated = store.get_entry(conn, entry["id"])
        assert (updated["class"], updated["state"]) == ("report", "unread")
    assert cli.main(["backfill-activity"]) == 0
    assert json.loads(capsys.readouterr().out) == {"matched": 0, "applied": False}
