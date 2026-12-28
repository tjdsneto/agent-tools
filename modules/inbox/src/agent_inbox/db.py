from __future__ import annotations

import os
from importlib import resources

import psycopg
from psycopg.rows import dict_row

from agent_inbox.artifacts import TABLE as ARTIFACTS_TABLE
from agent_inbox.constants import DEFAULT_DSN
from agent_inbox.errors import StoreError

SCHEMA_LOCK = 7_204_811  # arbitrary advisory-lock key for schema setup
# (sql, catalog check that is true once it has been applied). ALTER TABLE and CREATE INDEX take
# table locks even when IF NOT EXISTS makes them a no-op, so they only run when the catalog says
# they are needed; otherwise every connect would queue behind any open read on entries.
MIGRATIONS = (
    (
        "ALTER TABLE entries ADD COLUMN IF NOT EXISTS context text",
        "SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() "
        "AND table_name = 'entries' AND column_name = 'context'",
    ),
    (
        """
        ALTER TABLE entries ADD COLUMN IF NOT EXISTS post_class text NOT NULL DEFAULT 'report'
            CHECK (post_class = 'report' OR (post_class = 'activity' AND kind = 'post' AND state <> 'unread'))
        """,
        "SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() "
        "AND table_name = 'entries' AND column_name = 'post_class'",
    ),
    (
        "ALTER TABLE entries ADD COLUMN IF NOT EXISTS asker_identity jsonb",
        "SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() "
        "AND table_name = 'entries' AND column_name = 'asker_identity'",
    ),
    (
        "ALTER TABLE entries ADD COLUMN IF NOT EXISTS telegram_card jsonb",
        "SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() "
        "AND table_name = 'entries' AND column_name = 'telegram_card'",
    ),
    (
        "ALTER TABLE entries ADD COLUMN IF NOT EXISTS delivery jsonb NOT NULL DEFAULT '{}'::jsonb",
        "SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() "
        "AND table_name = 'entries' AND column_name = 'delivery'",
    ),
    (
        "ALTER TABLE entries ADD COLUMN IF NOT EXISTS improve jsonb NOT NULL DEFAULT '{}'::jsonb",
        "SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() "
        "AND table_name = 'entries' AND column_name = 'improve'",
    ),
    # The asking session's topic path, root intent first, as it was when the entry was created.
    (
        "ALTER TABLE entries ADD COLUMN IF NOT EXISTS topic_path jsonb",
        "SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() "
        "AND table_name = 'entries' AND column_name = 'topic_path'",
    ),
    (
        "CREATE INDEX IF NOT EXISTS entries_topic ON entries ((topic_path->-1->>'id'))",
        "SELECT 1 FROM pg_indexes WHERE schemaname = current_schema() AND indexname = 'entries_topic'",
    ),
    # An update of the question text is its own event. The check was created with the table,
    # so an existing store still has the old list until this widens it.
    (
        """
        DO $$
        BEGIN
          IF NOT EXISTS (
            SELECT 1 FROM pg_constraint
            WHERE conrelid = 'events'::regclass AND contype = 'c'
              AND pg_get_constraintdef(oid) LIKE '%update%'
          ) THEN
            ALTER TABLE events DROP CONSTRAINT IF EXISTS events_type_check;
            ALTER TABLE events ADD CONSTRAINT events_type_check
              CHECK (type IN ('answer', 'followup', 'reply', 'revise', 'state', 'update'));
          END IF;
        END $$;
        """,
        "SELECT 1 FROM pg_constraint WHERE conrelid = 'events'::regclass AND contype = 'c' "
        "AND pg_get_constraintdef(oid) LIKE '%update%'",
    ),
    # A shared blocker (a dirty main checkout, a failing baseline) that several questions wait on.
    # The feed shows open questions with the same key as one row.
    (
        "ALTER TABLE entries ADD COLUMN IF NOT EXISTS blocker text",
        "SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() "
        "AND table_name = 'entries' AND column_name = 'blocker'",
    ),
    (
        "CREATE INDEX IF NOT EXISTS entries_blocker ON entries (blocker) WHERE blocker IS NOT NULL",
        "SELECT 1 FROM pg_indexes WHERE schemaname = current_schema() AND indexname = 'entries_blocker'",
    ),
    (ARTIFACTS_TABLE, "SELECT 1 WHERE to_regclass('artifacts') IS NOT NULL"),
    (
        """
        DO $$
        BEGIN
          IF NOT EXISTS (
            SELECT 1 FROM pg_constraint
            WHERE conrelid = 'artifacts'::regclass AND contype = 'c'
              AND pg_get_constraintdef(oid) LIKE '%text%'
          ) THEN
            ALTER TABLE artifacts DROP CONSTRAINT IF EXISTS artifacts_kind_check;
            ALTER TABLE artifacts ADD CONSTRAINT artifacts_kind_check
              CHECK (kind IN ('image', 'video', 'audio', 'text', 'embed'));
          END IF;
        END $$;
        """,
        "SELECT 1 FROM pg_constraint WHERE conrelid = 'artifacts'::regclass AND contype = 'c' "
        "AND pg_get_constraintdef(oid) LIKE '%text%'",
    ),
    # A review is for later skill work. It is not an event, so it does not wake the asking session.
    (
        """
        CREATE TABLE IF NOT EXISTS reviews (
            entry_id   text PRIMARY KEY REFERENCES entries (id) ON DELETE CASCADE,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            verdict    text NOT NULL CHECK (verdict IN ('worked', 'mixed', 'failed')),
            note       text NOT NULL DEFAULT '',
            tags       jsonb NOT NULL DEFAULT '[]'::jsonb
        )
        """,
        "SELECT 1 WHERE to_regclass('reviews') IS NOT NULL",
    ),
    # Thumbs up or down on a summary, with the text as it was rated: a rewritten summary starts unrated and
    # the old text keeps its rating. Not an event, so it does not wake the asking session.
    (
        """
        CREATE TABLE IF NOT EXISTS summary_ratings (
            id         bigserial PRIMARY KEY,
            entry_id   text NOT NULL REFERENCES entries (id) ON DELETE CASCADE,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            rating     text NOT NULL CHECK (rating IN ('up', 'down')),
            summary    text NOT NULL
        )
        """,
        "SELECT 1 WHERE to_regclass('summary_ratings') IS NOT NULL",
    ),
    (
        "CREATE UNIQUE INDEX IF NOT EXISTS summary_ratings_text ON summary_ratings (entry_id, md5(summary))",
        "SELECT 1 FROM pg_indexes WHERE schemaname = current_schema() AND indexname = 'summary_ratings_text'",
    ),
    (
        """
        CREATE TABLE IF NOT EXISTS id_counters (
            code    text PRIMARY KEY,
            next_n  integer NOT NULL CHECK (next_n >= 1)
        )
        """,
        "SELECT 1 WHERE to_regclass('id_counters') IS NOT NULL",
    ),
    (
        """
        CREATE TABLE IF NOT EXISTS entry_aliases (
            old_id    text PRIMARY KEY,
            entry_id  text NOT NULL REFERENCES entries (id) ON DELETE CASCADE
        )
        """,
        "SELECT 1 WHERE to_regclass('entry_aliases') IS NOT NULL",
    ),
    (
        "CREATE INDEX IF NOT EXISTS entry_aliases_entry ON entry_aliases (entry_id)",
        "SELECT 1 FROM pg_indexes WHERE schemaname = current_schema() AND indexname = 'entry_aliases_entry'",
    ),
    # A change under review (changes.py): the repository, branch, target and tested commit.
    (
        "ALTER TABLE entries ADD COLUMN IF NOT EXISTS change jsonb",
        "SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() "
        "AND table_name = 'entries' AND column_name = 'change'",
    ),
    (
        """
        CREATE TABLE IF NOT EXISTS change_comments (
            id         bigserial PRIMARY KEY,
            entry_id   text NOT NULL REFERENCES entries (id) ON DELETE CASCADE,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            path       text NOT NULL,
            side       text NOT NULL CHECK (side IN ('old', 'new')),
            start_line integer NOT NULL CHECK (start_line >= 1),
            end_line   integer NOT NULL CHECK (end_line >= start_line),
            commit_sha text NOT NULL,
            whole      boolean NOT NULL,
            body       text NOT NULL
        )
        """,
        "SELECT 1 WHERE to_regclass('change_comments') IS NOT NULL",
    ),
    (
        "CREATE INDEX IF NOT EXISTS change_comments_entry ON change_comments (entry_id, id)",
        "SELECT 1 FROM pg_indexes WHERE schemaname = current_schema() AND indexname = 'change_comments_entry'",
    ),
    # Above the answer (0181): the pages to open, the digested material, and whether the picture is asked about.
    (
        "ALTER TABLE entries ADD COLUMN IF NOT EXISTS links jsonb",
        "SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() "
        "AND table_name = 'entries' AND column_name = 'links'",
    ),
    (
        "ALTER TABLE entries ADD COLUMN IF NOT EXISTS digest text",
        "SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() "
        "AND table_name = 'entries' AND column_name = 'digest'",
    ),
    (
        "ALTER TABLE entries ADD COLUMN IF NOT EXISTS picture text CHECK (picture IN ('asked'))",
        "SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() "
        "AND table_name = 'entries' AND column_name = 'picture'",
    ),
)
OPS = """
CREATE TABLE IF NOT EXISTS ops (
    key   text PRIMARY KEY,
    value jsonb NOT NULL
)
"""


def dsn() -> str:
    return os.environ.get("AGENT_INBOX_DSN") or DEFAULT_DSN


def schema_sql() -> str:
    return resources.files("agent_inbox").joinpath("schema.sql").read_text()


def connect() -> psycopg.Connection:
    """Autocommit connection with dict rows. Multi-statement writes use conn.transaction()."""
    try:
        conn = psycopg.connect(dsn(), row_factory=dict_row, autocommit=True)
    except psycopg.OperationalError as e:
        raise StoreError(f"cannot reach the inbox store ({dsn()}): {e}") from e
    ensure_schema(conn)
    return conn


def ensure_schema(conn: psycopg.Connection) -> None:
    # Always under the lock: two first connects after a deploy would otherwise race on CREATE INDEX.
    conn.execute("SELECT pg_advisory_lock(%s)", (SCHEMA_LOCK,))
    try:
        if conn.execute("SELECT to_regclass('events') AS t").fetchone()["t"] is None:
            conn.execute(schema_sql())
        for sql, applied in MIGRATIONS:
            if conn.execute(applied).fetchone() is None:
                conn.execute(sql)
        conn.execute(OPS)
    finally:
        conn.execute("SELECT pg_advisory_unlock(%s)", (SCHEMA_LOCK,))
