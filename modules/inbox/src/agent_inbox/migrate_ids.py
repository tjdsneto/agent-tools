"""Renumber inbox entry ids to `<code>-<kind><n>` and keep the old ids as aliases."""
from __future__ import annotations

import json
import os
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import psycopg
from psycopg.types.json import Jsonb

from agent_inbox.errors import StoreError
from agent_inbox.ids import NO_PROJECT_CODE, code_for_project, format_id, is_old_id

OPS_KEY = "entry_ids_v1"
REGISTRY_OPS_KEY = "entry_ids_v1_registry"
PG_DUMP = "/opt/homebrew/opt/postgresql@17/bin/pg_dump"
BACKUP_DIR = Path.home() / ".local/share/agent-inbox/backups"
# Held for the whole apply, and by each create while it chooses an id.
# A create during backup or rewrite then waits, and cannot leave a leftover `ib-` row.
ID_LOCK = 7_204_167


def needs_migration(conn: psycopg.Connection) -> bool:
    row = conn.execute(
        "SELECT 1 FROM entries WHERE id ~ '^ib-' LIMIT 1"
    ).fetchone()
    return row is not None


def already_applied(conn: psycopg.Connection) -> bool:
    row = conn.execute("SELECT value FROM ops WHERE key = %s", (OPS_KEY,)).fetchone()
    return bool(row and (row["value"] or {}).get("applied"))


def lock_ids(conn: psycopg.Connection) -> None:
    conn.execute("SELECT pg_advisory_lock(%s)", (ID_LOCK,))


def unlock_ids(conn: psycopg.Connection) -> None:
    conn.execute("SELECT pg_advisory_unlock(%s)", (ID_LOCK,))


def lock_ids_xact(conn: psycopg.Connection) -> None:
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (ID_LOCK,))


def _parse_new(entry_id: str) -> tuple[str, int] | None:
    from agent_inbox.ids import NEW_ID_RE
    text = entry_id.casefold()
    if not NEW_ID_RE.fullmatch(text):
        return None
    code, rest = text.split("-", 1)
    return code, int(rest[1:])


def plan(conn: psycopg.Connection) -> list[dict[str, Any]]:
    """New id for every old-format entry, oldest first within each project code.

    Entries that already have a new id keep it. Their numbers still occupy the counter.
    """
    rows = conn.execute(
        "SELECT id, kind, project, cwd, created_at FROM entries ORDER BY created_at, id"
    ).fetchall()
    counters: dict[str, int] = {}
    for row in rows:
        parsed = _parse_new(row["id"])
        if parsed:
            code, n = parsed
            counters[code] = max(counters.get(code, 0), n)
    mapping = []
    for row in rows:
        if not is_old_id(row["id"]):
            parsed = _parse_new(row["id"])
            if parsed:
                code, n = parsed
                mapping.append({
                    "old": row["id"], "new": row["id"], "code": code,
                    "kind": row["kind"], "n": n, "created_at": row["created_at"],
                })
            continue
        code = code_for_project(row["project"], row["cwd"])
        counters[code] = counters.get(code, 0) + 1
        mapping.append({
            "old": row["id"],
            "new": format_id(code, row["kind"], counters[code]),
            "code": code,
            "kind": row["kind"],
            "n": counters[code],
            "created_at": row["created_at"],
        })
    return mapping


def preview_text(mapping: list[dict[str, Any]]) -> str:
    by_code: dict[str, list[dict[str, Any]]] = {}
    for item in mapping:
        by_code.setdefault(item["code"], []).append(item)
    lines = [f"entries: {len(mapping)}", ""]
    for code in sorted(by_code):
        items = by_code[code]
        lines.append(
            f"{code}: {len(items)}  first {items[0]['new']}  last {items[-1]['new']}"
        )
        sample = items[:3]
        if len(items) > 3:
            sample = sample + items[-1:]
        seen = []
        for item in sample:
            if item not in seen:
                seen.append(item)
        for item in seen:
            lines.append(f"  {item['old']} -> {item['new']}")
        lines.append("")
    counters = {code: items[-1]["n"] for code, items in by_code.items()}
    lines.append("counters after migration:")
    for code in sorted(counters):
        lines.append(f"  {code}: next {counters[code] + 1}")
    return "\n".join(lines).rstrip() + "\n"


def _dbname(conn: psycopg.Connection) -> str:
    row = conn.execute("SELECT current_database() AS d").fetchone()
    return row["d"]


def backup(conn: psycopg.Connection) -> Path:
    dest_dir = Path(os.environ.get("AGENT_INBOX_BACKUP_DIR") or BACKUP_DIR)
    dest_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    dest = dest_dir / f"agent_inbox-ids-{stamp}.sql"
    dump = os.environ.get("AGENT_INBOX_PG_DUMP") or PG_DUMP
    dsn = conn.info.dsn
    cmd = [dump, "-f", str(dest)]
    # libpq accepts a conninfo string after -d.
    cmd.extend(["-d", dsn])
    try:
        subprocess.run(cmd, check=True, capture_output=True, text=True)
    except (OSError, subprocess.CalledProcessError) as exc:
        detail = getattr(exc, "stderr", None) or str(exc)
        raise StoreError(f"id migration backup failed: {detail}") from exc
    if not dest.is_file() or dest.stat().st_size == 0:
        raise StoreError(f"id migration backup is empty: {dest}")
    return dest


def _fk_defs(conn: psycopg.Connection) -> list[tuple[str, str, str]]:
    rows = conn.execute(
        """
        SELECT conrelid::regclass::text AS tbl, conname, pg_get_constraintdef(oid) AS def
        FROM pg_constraint
        WHERE contype = 'f' AND confrelid = 'entries'::regclass
        """
    ).fetchall()
    return [(row["tbl"], row["conname"], row["def"]) for row in rows]


def _rewrite_text(value: str, mapping: dict[str, str]) -> str:
    if value in mapping:
        return mapping[value]
    out = value
    # Longest old id first so a short id cannot eat a longer one. Old ids are fixed length.
    for old, new in mapping.items():
        if old in out:
            out = out.replace(old, new)
    return out


def _rewrite_json(value: Any, mapping: dict[str, str]) -> Any:
    if isinstance(value, str):
        return _rewrite_text(value, mapping)
    if isinstance(value, list):
        return [_rewrite_json(item, mapping) for item in value]
    if isinstance(value, dict):
        return {key: _rewrite_json(item, mapping) for key, item in value.items()}
    return value


def _rewrite_registry(mapping: dict[str, str]) -> int:
    """Rewrite inbox entry ids the registry stored on topic logs. Missing logs are fine."""
    try:
        from agent_registry.store import registry_path
        topics = registry_path().parent / "topics"
    except Exception:
        override = os.environ.get("AGENT_REGISTRY_PATH")
        root = Path(override).parent if override else Path.home() / ".local/share/agent-registry"
        topics = root / "topics"
    if not topics.is_dir():
        return 0
    changed = 0
    for path in topics.rglob("*.jsonl"):
        text = path.read_text(encoding="utf-8")
        new = text
        for old, fresh in mapping.items():
            if old in new:
                new = new.replace(old, fresh)
        if new != text:
            path.write_text(new, encoding="utf-8")
            changed += 1
    cache = topics / ".parsed.json"
    if cache.is_file():
        cache.unlink()
    return changed


def apply(conn: psycopg.Connection, mapping: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    mapping = mapping if mapping is not None else plan(conn)
    pairs = {item["old"]: item["new"] for item in mapping if item["old"] != item["new"]}
    # Entries already in the new format (a mixed store) keep their ids.
    keep = {item["old"] for item in mapping if item["old"] == item["new"]}
    old_only = {old: new for old, new in pairs.items() if is_old_id(old) or old not in keep}

    fks = _fk_defs(conn)
    with conn.transaction():
        for tbl, name, _def in fks:
            conn.execute(f'ALTER TABLE {tbl} DROP CONSTRAINT {name}')

        conn.execute("CREATE TEMP TABLE id_map (old_id text PRIMARY KEY, new_id text NOT NULL UNIQUE) ON COMMIT DROP")
        if old_only:
            with conn.cursor() as cur:
                cur.executemany(
                    "INSERT INTO id_map (old_id, new_id) VALUES (%s, %s)",
                    list(old_only.items()),
                )
            conn.execute("UPDATE artifacts SET entry_id = m.new_id FROM id_map m WHERE artifacts.entry_id = m.old_id")
            conn.execute("UPDATE events SET entry_id = m.new_id FROM id_map m WHERE events.entry_id = m.old_id")
            conn.execute("UPDATE reviews SET entry_id = m.new_id FROM id_map m WHERE reviews.entry_id = m.old_id")
            conn.execute(
                "UPDATE summary_ratings SET entry_id = m.new_id FROM id_map m WHERE summary_ratings.entry_id = m.old_id"
            )
            conn.execute(
                "UPDATE entries SET superseded_by = m.new_id FROM id_map m WHERE entries.superseded_by = m.old_id"
            )
            # Two-step rename so a new id cannot collide with a not-yet-renamed old id.
            conn.execute("UPDATE entries SET id = 'migrating:' || id WHERE id IN (SELECT old_id FROM id_map)")
            conn.execute(
                "UPDATE entries SET id = m.new_id FROM id_map m WHERE entries.id = 'migrating:' || m.old_id"
            )

            for table, column in (
                ("entries", "title"), ("entries", "summary"), ("entries", "detail"), ("entries", "html"),
            ):
                rows = conn.execute(f"SELECT id, {column} AS v FROM {table} WHERE {column} IS NOT NULL").fetchall()
                for row in rows:
                    rewritten = _rewrite_text(row["v"], old_only)
                    if rewritten != row["v"]:
                        conn.execute(f"UPDATE {table} SET {column} = %s WHERE id = %s", (rewritten, row["id"]))

            for column in ("control", "source", "answer", "delivery", "telegram_card", "topic_path",
                           "asker_identity", "improve"):
                rows = conn.execute(f"SELECT id, {column} AS v FROM entries WHERE {column} IS NOT NULL").fetchall()
                for row in rows:
                    rewritten = _rewrite_json(row["v"], old_only)
                    if rewritten != row["v"]:
                        conn.execute(f"UPDATE entries SET {column} = %s WHERE id = %s", (Jsonb(rewritten), row["id"]))

            events = conn.execute("SELECT seq, body FROM events").fetchall()
            for row in events:
                rewritten = _rewrite_json(row["body"], old_only)
                if rewritten != row["body"]:
                    conn.execute("UPDATE events SET body = %s WHERE seq = %s", (Jsonb(rewritten), row["seq"]))

            ops_rows = conn.execute("SELECT key, value FROM ops").fetchall()
            for row in ops_rows:
                rewritten = _rewrite_json(row["value"], old_only)
                if rewritten != row["value"]:
                    conn.execute("UPDATE ops SET value = %s WHERE key = %s", (Jsonb(rewritten), row["key"]))

            conn.execute(
                """
                INSERT INTO entry_aliases (old_id, entry_id)
                SELECT old_id, new_id FROM id_map
                ON CONFLICT (old_id) DO UPDATE SET entry_id = EXCLUDED.entry_id
                """
            )

        counters: dict[str, int] = {}
        for item in mapping:
            counters[item["code"]] = max(counters.get(item["code"], 0), item["n"])
        for code, last in counters.items():
            conn.execute(
                """
                INSERT INTO id_counters (code, next_n) VALUES (%s, %s)
                ON CONFLICT (code) DO UPDATE SET next_n = GREATEST(id_counters.next_n, EXCLUDED.next_n)
                """,
                (code, last + 1),
            )

        for tbl, name, definition in fks:
            conn.execute(f"ALTER TABLE {tbl} ADD CONSTRAINT {name} {definition}")

        leftover = conn.execute(
            """
            SELECT
              (SELECT count(*) FROM artifacts a WHERE NOT EXISTS (SELECT 1 FROM entries e WHERE e.id = a.entry_id)) AS artifacts,
              (SELECT count(*) FROM events ev WHERE NOT EXISTS (SELECT 1 FROM entries e WHERE e.id = ev.entry_id)) AS events,
              (SELECT count(*) FROM reviews r WHERE NOT EXISTS (SELECT 1 FROM entries e WHERE e.id = r.entry_id)) AS reviews,
              (SELECT count(*) FROM summary_ratings r WHERE NOT EXISTS (SELECT 1 FROM entries e WHERE e.id = r.entry_id)) AS ratings,
              (SELECT count(*) FROM entries WHERE superseded_by IS NOT NULL
                 AND NOT EXISTS (SELECT 1 FROM entries e WHERE e.id = entries.superseded_by)) AS superseded
            """
        ).fetchone()
        if any(leftover[k] for k in leftover):
            raise StoreError(f"id migration left dangling references: {leftover}")

        conn.execute(
            """
            INSERT INTO ops (key, value) VALUES (%s, %s)
            ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value
            """,
            (OPS_KEY, Jsonb({"applied": True, "count": len(mapping)})),
        )
        # Same transaction as the id rewrite: a later start can retry the files.
        if old_only:
            conn.execute(
                """
                INSERT INTO ops (key, value) VALUES (%s, %s)
                ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value
                """,
                (REGISTRY_OPS_KEY, Jsonb({"pending": True, "map": old_only})),
            )

    registry_files = finish_registry(conn)
    return {"renumbered": len(old_only), "registry_files": registry_files}


def finish_registry(conn: psycopg.Connection) -> int:
    """Rewrite registry topic logs from the mapping stored with the migration.

    Safe to call again: a finished rewrite is a no-op, and a leftover old id is replaced.
    """
    row = conn.execute("SELECT value FROM ops WHERE key = %s", (REGISTRY_OPS_KEY,)).fetchone()
    value = (row["value"] if row else None) or {}
    if not value.get("pending"):
        return 0
    mapping = value.get("map") or {}
    changed = _rewrite_registry(mapping) if mapping else 0
    conn.execute(
        """
        INSERT INTO ops (key, value) VALUES (%s, %s)
        ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value
        """,
        (REGISTRY_OPS_KEY, Jsonb({"pending": False, "files": changed, "map": mapping})),
    )
    return changed


def run_preview(conn: psycopg.Connection) -> str:
    return preview_text(plan(conn))


def run_apply(conn: psycopg.Connection, *, take_backup: bool = True) -> dict[str, Any]:
    lock_ids(conn)
    try:
        if already_applied(conn) and not needs_migration(conn):
            files = finish_registry(conn)
            return {"renumbered": 0, "already": True, "registry_files": files}
        backup_path = None
        if take_backup and needs_migration(conn):
            # Backup first, then plan: a create that waited on the lock is not in the dump,
            # and is not missed by a plan taken before the dump.
            backup_path = backup(conn)
        renumbered = 0
        registry_files = 0
        # A create that did not take the lock can still insert `ib-` during apply.
        # Keep planning until none remain, so start-up does not mark the store ready
        # with old ids and a second start is not required.
        for _ in range(8):
            if not needs_migration(conn):
                break
            result = apply(conn, plan(conn))
            renumbered += result["renumbered"]
            registry_files += result["registry_files"]
        else:
            if needs_migration(conn):
                raise StoreError("id migration left old ids after repeated apply")
        if needs_migration(conn):
            raise StoreError("id migration left old ids")
        result = {"renumbered": renumbered, "registry_files": registry_files}
        if backup_path is not None:
            result["backup"] = str(backup_path)
        return result
    finally:
        unlock_ids(conn)


def apply_on_start(conn: psycopg.Connection) -> dict[str, Any] | None:
    """Live inbox: backup, then migrate once. A later start retries leftover topic logs."""
    if not needs_migration(conn):
        files = finish_registry(conn)
        if not already_applied(conn):
            conn.execute(
                """
                INSERT INTO ops (key, value) VALUES (%s, %s)
                ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value
                """,
                (OPS_KEY, Jsonb({"applied": True, "count": 0})),
            )
        if files:
            return {"renumbered": 0, "already": True, "registry_files": files}
        return None
    skip = os.environ.get("AGENT_INBOX_ID_MIGRATE_SKIP_BACKUP") == "1"
    return run_apply(conn, take_backup=not skip)
