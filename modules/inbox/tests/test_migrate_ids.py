import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from psycopg.types.json import Jsonb

from agent_inbox import cli, migrate_ids, store
from agent_inbox.validate import validate_request
from limits import PATIENCE

CHOICE = {"type": "choice", "options": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}]}


def _insert_old(conn, eid, *, kind="ask", title="Q", project=None, created=None, superseded_by=None):
    created = created or datetime.now(timezone.utc)
    conn.execute(
        """
        INSERT INTO entries (id, kind, created_at, updated_at, engine, session_id, project, priority, mode,
                             title, control, state, superseded_by)
        VALUES (%s, %s, %s, %s, 'claude', 's-1', %s, 'normal',
                CASE WHEN %s = 'ask' THEN 'resume' ELSE NULL END,
                %s, %s, %s, %s)
        """,
        (
            eid, kind, created, created, project, kind, title,
            Jsonb(CHOICE) if kind == "ask" else None,
            "open" if kind == "ask" else "unread",
            superseded_by,
        ),
    )


def _seed_linked(conn, tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_INBOX_ID_MIGRATE_SKIP_BACKUP", "1")
    registry = tmp_path / "registry.json"
    root = tmp_path / "agent-tools"
    root.mkdir()
    registry.write_text(json.dumps({
        "version": 1,
        "projects": [{"name": "agent-tools", "code": "at", "roots": [str(root)]}],
    }))
    monkeypatch.setenv("AGT_PROJECTS_STORE", str(registry))
    topics = tmp_path / "topics"
    log = topics / "claude" / "s-1.jsonl"
    log.parent.mkdir(parents=True)
    monkeypatch.setenv("AGENT_REGISTRY_PATH", str(tmp_path / "registry-sessions.json"))

    t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
    _insert_old(conn, "ib-aaaa", title="oldest", project=str(root), created=t0)
    _insert_old(conn, "ib-bbbb", title="newer", project=str(root), created=t0 + timedelta(hours=1))
    _insert_old(conn, "ib-cccc", kind="post", title="note", project=str(root / "sub"), created=t0 + timedelta(hours=2))
    _insert_old(conn, "ib-dddd", title="scratch", project="/tmp/scratch", created=t0 + timedelta(hours=3))
    conn.execute("UPDATE entries SET superseded_by = %s WHERE id = %s", ("ib-bbbb", "ib-aaaa"))
    conn.execute(
        "INSERT INTO events (entry_id, type, body) VALUES (%s, 'followup', %s)",
        ("ib-bbbb", Jsonb({"text": "see ib-aaaa"})),
    )
    conn.execute(
        """
        INSERT INTO artifacts (entry_id, name, kind, mime, size, sha256, data)
        VALUES (%s, 'n.txt', 'text', 'text/plain', 1, 'x', %s)
        """,
        ("ib-bbbb", b"x"),
    )
    conn.execute(
        "INSERT INTO reviews (entry_id, verdict, note, tags) VALUES (%s, 'worked', '', '[]'::jsonb)",
        ("ib-bbbb",),
    )
    conn.execute("INSERT INTO summary_ratings (entry_id, rating, summary) VALUES (%s, 'up', 'S')", ("ib-bbbb",))
    conn.execute(
        "INSERT INTO ops (key, value) VALUES ('notified', %s)",
        (Jsonb({"ids": ["ib-bbbb"]}),),
    )
    conn.execute(
        "UPDATE entries SET telegram_card = %s WHERE id = %s",
        (Jsonb({"callback": "ib:ib-bbbb:a"}), "ib-bbbb"),
    )
    log.write_text(json.dumps({"event": "asked", "entry": "ib-bbbb", "title": "newer"}) + "\n")
    return root


def test_preview_changes_nothing(conn, tmp_path, monkeypatch, capsys):
    _seed_linked(conn, tmp_path, monkeypatch)
    text = migrate_ids.run_preview(conn)
    assert "at:" in text and "ib-aaaa -> at-q1" in text
    assert conn.execute("SELECT id FROM entries WHERE id = 'ib-aaaa'").fetchone()
    assert cli.main(["migrate-entry-ids"]) == 0
    out = capsys.readouterr().out
    assert "ib-aaaa -> at-q1" in out
    assert conn.execute("SELECT count(*) AS n FROM entry_aliases").fetchone()["n"] == 0


def test_apply_rewrites_every_stored_reference(conn, tmp_path, monkeypatch):
    _seed_linked(conn, tmp_path, monkeypatch)
    result = migrate_ids.run_apply(conn, take_backup=False)
    assert result["renumbered"] == 4
    ids = {row["id"] for row in conn.execute("SELECT id FROM entries").fetchall()}
    assert ids == {"at-q1", "at-q2", "at-i3", "x-q1"}
    assert conn.execute("SELECT superseded_by FROM entries WHERE id = 'at-q1'").fetchone()["superseded_by"] == "at-q2"
    assert conn.execute("SELECT entry_id FROM events").fetchone()["entry_id"] == "at-q2"
    assert "ib-aaaa" not in json.dumps(conn.execute("SELECT body FROM events").fetchone()["body"])
    assert conn.execute("SELECT entry_id FROM artifacts").fetchone()["entry_id"] == "at-q2"
    assert conn.execute("SELECT entry_id FROM reviews").fetchone()["entry_id"] == "at-q2"
    assert conn.execute("SELECT entry_id FROM summary_ratings").fetchone()["entry_id"] == "at-q2"
    notified = conn.execute("SELECT value FROM ops WHERE key = 'notified'").fetchone()["value"]
    assert notified["ids"] == ["at-q2"]
    card = conn.execute("SELECT telegram_card FROM entries WHERE id = 'at-q2'").fetchone()["telegram_card"]
    assert card["callback"] == "ib:at-q2:a"
    leftover = conn.execute(
        """
        SELECT
          (SELECT count(*) FROM artifacts WHERE entry_id LIKE 'ib-%') AS artifacts,
          (SELECT count(*) FROM events WHERE entry_id LIKE 'ib-%') AS events,
          (SELECT count(*) FROM reviews WHERE entry_id LIKE 'ib-%') AS reviews,
          (SELECT count(*) FROM entries WHERE id LIKE 'ib-%' OR superseded_by LIKE 'ib-%') AS entries
        """
    ).fetchone()
    assert leftover == {"artifacts": 0, "events": 0, "reviews": 0, "entries": 0}
    log = (tmp_path / "topics" / "claude" / "s-1.jsonl").read_text()
    assert "at-q2" in log and "ib-bbbb" not in log
    aliases = {
        row["old_id"]: row["entry_id"]
        for row in conn.execute("SELECT old_id, entry_id FROM entry_aliases").fetchall()
    }
    assert aliases["ib-bbbb"] == "at-q2"
    got = store.get_entry(conn, "ib-bbbb")
    assert got["id"] == "at-q2"
    got = store.get_entry(conn, "IB-BBBB")
    assert got["id"] == "at-q2"


def test_create_before_migration_keeps_old_id_and_oldest_gets_one(conn, tmp_path, monkeypatch):
    root = _seed_linked(conn, tmp_path, monkeypatch)
    created = store.create_entry(
        conn, "ask", validate_request({"title": "during cutover", "control": CHOICE}, "ask"),
        engine="claude", session_id="s-cut", cwd=str(root),
    )
    assert created["id"].startswith("ib-")
    migrate_ids.apply_on_start(conn)
    oldest = store.get_entry(conn, "ib-aaaa")
    assert oldest["id"] == "at-q1"
    moved = store.get_entry(conn, created["id"])
    assert moved["id"] == "at-q4"
    nxt = store.create_entry(
        conn, "ask", validate_request({"title": "after", "control": CHOICE}, "ask"),
        engine="claude", session_id="s-after", cwd=str(root),
    )
    assert nxt["id"] == "at-q5"


def test_registry_rewrite_retries_on_later_start(conn, tmp_path, monkeypatch):
    _seed_linked(conn, tmp_path, monkeypatch)
    calls = {"n": 0}
    real = migrate_ids._rewrite_registry

    def boom(mapping):
        calls["n"] += 1
        if calls["n"] == 1:
            raise OSError("topic log write failed")
        return real(mapping)

    monkeypatch.setattr(migrate_ids, "_rewrite_registry", boom)
    try:
        migrate_ids.run_apply(conn, take_backup=False)
        raise AssertionError("apply should fail when the topic log rewrite fails")
    except OSError:
        pass
    assert conn.execute("SELECT id FROM entries WHERE id = 'at-q1'").fetchone()
    log = (tmp_path / "topics" / "claude" / "s-1.jsonl").read_text()
    assert "ib-bbbb" in log
    pending = conn.execute(
        "SELECT value FROM ops WHERE key = %s", (migrate_ids.REGISTRY_OPS_KEY,),
    ).fetchone()["value"]
    assert pending["pending"] is True
    again = migrate_ids.apply_on_start(conn)
    assert again["registry_files"] == 1
    log = (tmp_path / "topics" / "claude" / "s-1.jsonl").read_text()
    assert "at-q2" in log and "ib-bbbb" not in log
    assert migrate_ids.apply_on_start(conn) is None


def test_http_root_answers_while_ids_migrate(conn, tmp_path, monkeypatch):
    import threading
    from http.client import HTTPConnection
    from agent_inbox.boot import ready
    from agent_inbox.web import make_server

    _seed_linked(conn, tmp_path, monkeypatch)
    ready.clear()
    server = make_server("127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        host, port = server.server_address
        client = HTTPConnection(host, port, timeout=PATIENCE)
        client.request("GET", "/")
        resp = client.getresponse()
        body = resp.read()
        assert resp.status == 200
        assert b"Updating inbox entry ids." in body
        client.close()
        client = HTTPConnection(host, port, timeout=PATIENCE)
        client.request("GET", "/e/ib-aaaa")
        resp = client.getresponse()
        resp.read()
        assert resp.status == 503
        client.close()
    finally:
        ready.set()
        server.shutdown()
        server.server_close()


def test_create_during_apply_waits_then_gets_new_id(conn, tmp_path, monkeypatch):
    import threading
    import time

    from agent_inbox import db

    root = _seed_linked(conn, tmp_path, monkeypatch)
    entered = threading.Event()
    release = threading.Event()

    def slow_backup(c):
        entered.set()
        assert release.wait(PATIENCE)
        return Path("/tmp/agent-inbox-0167-fake-backup.sql")

    monkeypatch.setattr(migrate_ids, "backup", slow_backup)
    applied = {}

    def run():
        other = db.connect()
        try:
            applied["result"] = migrate_ids.run_apply(other, take_backup=True)
        finally:
            other.close()

    worker = threading.Thread(target=run)
    worker.start()
    assert entered.wait(PATIENCE)
    created = {}

    def create():
        other = db.connect()
        try:
            created["entry"] = store.create_entry(
                other, "ask", validate_request({"title": "during apply", "control": CHOICE}, "ask"),
                engine="claude", session_id="s-during", cwd=str(root),
            )
        finally:
            other.close()

    creator = threading.Thread(target=create)
    creator.start()
    time.sleep(0.3)
    assert creator.is_alive()
    assert "entry" not in created
    release.set()
    worker.join(PATIENCE)
    creator.join(PATIENCE)
    assert not worker.is_alive() and not creator.is_alive()
    assert applied["result"]["renumbered"] == 4
    assert created["entry"]["id"] == "at-q4"
    leftover = conn.execute("SELECT count(*) AS n FROM entries WHERE id LIKE 'ib-%'").fetchone()["n"]
    assert leftover == 0
    assert migrate_ids.needs_migration(conn) is False
    nxt = store.create_entry(
        conn, "ask", validate_request({"title": "after apply", "control": CHOICE}, "ask"),
        engine="claude", session_id="s-after", cwd=str(root),
    )
    assert nxt["id"] == "at-q5"
    assert migrate_ids.apply_on_start(conn) is None


def test_second_start_changes_nothing(conn, tmp_path, monkeypatch):
    _seed_linked(conn, tmp_path, monkeypatch)
    migrate_ids.apply_on_start(conn)
    before = [row["id"] for row in conn.execute("SELECT id FROM entries ORDER BY id").fetchall()]
    again = migrate_ids.apply_on_start(conn)
    after = [row["id"] for row in conn.execute("SELECT id FROM entries ORDER BY id").fetchall()]
    assert again is None
    assert before == after
    nxt = store.create_entry(
        conn, "ask", validate_request({"title": "next", "control": CHOICE}, "ask"),
        engine="claude", session_id="s-2", cwd=str(tmp_path / "agent-tools"),
    )
    assert nxt["id"] == "at-q4"


def test_old_id_answers_and_web_redirects(conn, tmp_path, monkeypatch):
    import os
    import threading
    from http.client import HTTPConnection
    from agent_inbox.web import make_server

    os.environ["INBOX_ALLOW_INSECURE"] = "1"

    _seed_linked(conn, tmp_path, monkeypatch)
    migrate_ids.run_apply(conn, take_backup=False)
    answered = store.answer(conn, "ib-bbbb", "a", via="cli")
    assert answered["entry"] == "at-q2"

    server = make_server("127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        host, port = server.server_address
        client = HTTPConnection(host, port, timeout=PATIENCE)
        client.request("GET", "/e/ib-aaaa")
        resp = client.getresponse()
        body = resp.read()
        assert resp.status == 303
        assert resp.getheader("Location") == "/e/at-q1"
        client.close()
        client = HTTPConnection(host, port, timeout=PATIENCE)
        client.request("GET", "/e/AT-Q1")
        resp = client.getresponse()
        resp.read()
        assert resp.status == 303
        assert resp.getheader("Location") == "/e/at-q1"
        client.close()
    finally:
        server.shutdown()
        server.server_close()
