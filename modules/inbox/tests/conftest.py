from __future__ import annotations

import os
import secrets

import psycopg
from psycopg import sql
import pytest

from agent_inbox import db, store as inbox_store, topics, webapp
from agent_inbox.reach import Reach


@pytest.fixture(autouse=True)
def isolated_project_registry(monkeypatch, tmp_path_factory):
    """Tests do not read the machine's live project registry."""
    store = tmp_path_factory.mktemp("projects") / "registry.json"
    store.write_text('{"version": 1, "projects": []}\n')
    monkeypatch.setenv("AGT_PROJECTS_STORE", str(store))
    inbox_store.clear_mapping_caches()


@pytest.fixture(autouse=True)
def reachable(monkeypatch):
    """Answers in tests must not shell out to registry or claude-budget."""
    monkeypatch.setattr("agent_inbox.reach.for_entry", lambda entry: Reach("resumable"))


@pytest.fixture(autouse=True)
def no_telegram(monkeypatch):
    """The default target is the real Hermes home channel; tests opt in with their own."""
    monkeypatch.setenv("AGENT_INBOX_TELEGRAM_TO", "")
    monkeypatch.setattr("agent_inbox.notify.hermes_card", lambda to, text, pairs: False)
    # Urgent pushes also notify the Mac; a test run must not pop real notifications.
    monkeypatch.setattr("agent_inbox.notify.notify_mac", lambda title, body: None)


@pytest.fixture(autouse=True)
def no_build(monkeypatch, tmp_path_factory):
    """The entry pages are the ones web.py writes, whether or not this machine has built the React app.
    A test of the React page brings the build back (`app` in react_page.py)."""
    monkeypatch.setattr(webapp, "DIST", tmp_path_factory.getbasetemp() / "not-built")


class FakeRegistry:
    """Stands in for agent_inbox.topics.registry. replies maps a registry command to its
    result, or to a callable that gets the args. Unset commands return None, like a
    registry that is down."""

    def __init__(self):
        self.calls: list[list[str]] = []
        self.replies: dict = {}

    def __call__(self, *args):
        self.calls.append(list(args))
        reply = self.replies.get(args[0])
        return reply(*args) if callable(reply) else reply

    def notes(self) -> list[list[str]]:
        return [call[1:] for call in self.calls if call[0] == "topic-note"]


@pytest.fixture(autouse=True)
def fake_registry(monkeypatch):
    """Tests never shell out to the agent registry."""
    fake = FakeRegistry()
    monkeypatch.setattr("agent_inbox.topics.registry", fake)
    monkeypatch.setattr("agent_inbox.reach.REGISTRY_BOARD", "http://127.0.0.1:0")
    yield fake
    topics.drain()  # before monkeypatch restores the real registry for a queued note

ADMIN_DSN = "host=localhost port=5433 dbname=postgres"
RUN_DB_PREFIX = "agent_inbox_test_run_"
SWEEP_LOCK = 7_204_812  # serializes stale-db sweep + create + keepalive connect across runs


def _drop_stale_run_dbs(admin: psycopg.Connection) -> None:
    stale = admin.execute(
        """
        SELECT d.datname
        FROM pg_database d
        WHERE starts_with(d.datname, %s)
          AND NOT EXISTS (
              SELECT 1 FROM pg_stat_activity a
              WHERE a.datname = d.datname
          )
        """,
        (RUN_DB_PREFIX,),
    ).fetchall()
    for (name,) in stale:
        try:
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(name)))
        except psycopg.errors.ObjectInUse:
            pass


def _create_run_db(db_name: str, run_dsn: str) -> psycopg.Connection:
    try:
        admin = psycopg.connect(ADMIN_DSN, autocommit=True)
    except psycopg.OperationalError as e:
        pytest.fail(f"test store unreachable ({ADMIN_DSN}): {e}.")
    try:
        admin.execute("SELECT pg_advisory_lock(%s)", (SWEEP_LOCK,))
        try:
            _drop_stale_run_dbs(admin)
            admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(db_name)))
            try:
                # Held open for the session so concurrent runs see an active backend and skip it.
                return psycopg.connect(run_dsn, autocommit=True)
            except BaseException:
                admin.execute(
                    sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(db_name))
                )
                raise
        finally:
            admin.execute("SELECT pg_advisory_unlock(%s)", (SWEEP_LOCK,))
    finally:
        admin.close()


def _drop_run_db(db_name: str) -> None:
    with psycopg.connect(ADMIN_DSN, autocommit=True) as admin:
        admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(db_name)))


@pytest.fixture(scope="session")
def test_dsn():
    """Return AGENT_INBOX_TEST_DSN when set, or a fresh per-run database dropped on teardown."""
    fixed = os.environ.get("AGENT_INBOX_TEST_DSN")
    if fixed:
        yield fixed
        return

    db_name = f"{RUN_DB_PREFIX}{os.getpid()}_{secrets.token_hex(4)}"
    run_dsn = f"host=localhost port=5433 dbname={db_name}"
    keepalive = _create_run_db(db_name, run_dsn)
    try:
        yield run_dsn
    finally:
        keepalive.close()
        _drop_run_db(db_name)


@pytest.fixture
def inbox_db(monkeypatch, test_dsn):
    """Point the module at the test database and start from an empty schema."""
    monkeypatch.setenv("AGENT_INBOX_DSN", test_dsn)
    try:
        conn = psycopg.connect(test_dsn, autocommit=True)
    except psycopg.OperationalError as e:
        pytest.fail(f"test store unreachable ({test_dsn}): {e}.")
    conn.execute(
        "DROP TABLE IF EXISTS change_comments, summary_ratings, reviews, artifacts, events, entry_aliases, id_counters, entries, ops CASCADE"
    )
    conn.close()
    return test_dsn


@pytest.fixture
def conn(inbox_db):
    c = db.connect()
    yield c
    c.close()


def pytest_ignore_collect(collection_path, config):
    """Collect tests/blackbox only when that path was requested."""
    parts = getattr(collection_path, "parts", ())
    if "blackbox" not in parts:
        return False
    return not any("blackbox" in str(arg) for arg in config.args)
