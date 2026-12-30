from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from agent_inbox import artifacts, grouping, topics
from agent_inbox.constants import ASK_LIVE_STATES, CLOSED_STATES, HTML_MAX_BYTES, VIAS
from agent_inbox.errors import ConflictError, NotFoundError, StoreError, ValidationError
from agent_inbox.ids import code_for_project, format_id, new_id
from agent_inbox.validate import normalize_source, validate_answer, validate_control, validate_update

ID_ATTEMPTS = 10
# links stay in lists: the Telegram card is built from a listed row and names them.
LIST_HIDDEN = ("html", "summary", "detail", "context", "improve", "digest")
NEEDS_BUCKET = (
    "CASE WHEN kind = 'ask' AND state = 'open' THEN 0 "
    "WHEN kind = 'post' AND state = 'unread' THEN 1 ELSE 2 END"
)
PRIORITY_ORDER = "CASE priority WHEN 'urgent' THEN 0 WHEN 'normal' THEN 1 ELSE 2 END"
# list_entries orders by name. The default (None) is urgent first, then oldest first.
ORDERS = {
    "needs": f"{NEEDS_BUCKET}, {PRIORITY_ORDER}, created_at, id",
    "newest": "created_at DESC, id DESC",
    "oldest": "created_at, id",
    "urgent": f"{PRIORITY_ORDER}, created_at DESC, id DESC",
    "updated": "updated_at DESC, id DESC",
}
INTENT_ID_EXPR = (
    "(SELECT elem->>'id' "
    "FROM jsonb_array_elements("
    "CASE WHEN jsonb_typeof(topic_path) = 'array' THEN topic_path ELSE '[]'::jsonb END"
    ") WITH ORDINALITY AS t(elem, ord) "
    "WHERE jsonb_typeof(elem) = 'object' AND coalesce(elem->>'id', '') <> '' "
    "ORDER BY (elem->>'kind' = 'intent') DESC, "
    "CASE WHEN elem->>'kind' = 'intent' THEN -ord ELSE ord END ASC "
    "LIMIT 1)"
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _iso(value: Any) -> Any:
    return value.isoformat() if isinstance(value, datetime) else value


def _jsonb(value: Any) -> Jsonb | None:
    return None if value is None else Jsonb(value)


@lru_cache(maxsize=1024)
def _git_project_roots(cwd: str) -> tuple[str, str] | None:
    """Return the checkout root and the repository root used for display."""
    try:
        out = subprocess.run(
            ["git", "-C", cwd, "rev-parse", "--path-format=absolute",
             "--show-toplevel", "--git-dir", "--git-common-dir"],
            capture_output=True, text=True, timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    paths = out.stdout.splitlines()
    if out.returncode != 0 or len(paths) != 3:
        return None
    root, git_dir, common_dir = paths
    return root, os.path.dirname(common_dir) if git_dir != common_dir else root


OTHER_PROJECT = "other"


def _projects_cache_token() -> tuple[str, int, int]:
    """Registry identity for mapping caches: path plus mtime and size."""
    try:
        from agent_projects.home import store_path
        path = store_path()
    except Exception:
        return os.environ.get("AGT_PROJECTS_STORE", ""), 0, 0
    try:
        st = path.stat()
        return str(path), st.st_mtime_ns, st.st_size
    except OSError:
        return str(path), 0, 0


def clear_mapping_caches() -> None:
    """Drop cached git and registry lookups. Tests call this when a path's git root can change."""
    _git_project_roots.cache_clear()
    _registry_match_cached.cache_clear()
    _picker_key_cached.cache_clear()
    _ana_ancestor.cache_clear()


@lru_cache(maxsize=1024)
def _registry_match_cached(path: str, _token: tuple[str, int, int]) -> dict | None:
    """The registered project for this path, or None when the registry is missing or unmatched."""
    try:
        from agent_projects import project_for_path
    except ImportError:
        return None
    try:
        return project_for_path(path)
    except Exception:
        return None


def _registry_match(path: str) -> dict | None:
    """The registered project for this path, or None when the registry is missing or unmatched."""
    return _registry_match_cached(path, _projects_cache_token())


def _registered_root(project: dict) -> str | None:
    roots = project.get("roots") or []
    if not roots:
        return None
    try:
        from agent_projects.store import normalize_root
        return normalize_root(roots[0])
    except Exception:
        return str(roots[0])


@lru_cache(maxsize=1024)
def _ana_ancestor(cwd: str) -> str | None:
    """Nearest folder at or above cwd that holds `.ana/`, for a checkout outside git."""
    try:
        path = Path(cwd).expanduser()
    except (OSError, RuntimeError):
        return None
    for candidate in (path, *path.parents):
        try:
            if (candidate / ".ana").is_dir():
                return str(candidate)
        except OSError:
            continue
    return None


def _canonical_path(path: str) -> str:
    expanded = os.path.expanduser(path)
    try:
        return str(Path(expanded).resolve())
    except OSError:
        return os.path.abspath(expanded)


def _home_projects_path() -> str:
    return str(Path.home() / "projects")


def _is_named_no_project(path: str) -> bool:
    """Folders the picker rule names as no project at all, even when they hold `.ana/`."""
    if not path:
        return False
    canonical = _canonical_path(path)
    home_projects = _canonical_path(_home_projects_path())
    if canonical in {"/", home_projects, "/tmp", "/private/tmp"}:
        return True
    if canonical.startswith("/tmp/") or canonical.startswith("/private/tmp/"):
        return True
    return "/scratchpad" in canonical


def project_root(cwd: str | None) -> str | None:
    """The project stored on a new entry.

    A registered project wins, including nested repos under an umbrella and folders
    under `.ana/`. Otherwise a git checkout stores its main repository, a named
    no-project folder keeps its cwd, a folder under `.ana/` stores that ancestor,
    and anything else keeps the cwd.
    """
    if not cwd:
        return None
    registered = _registry_match(cwd)
    if registered:
        root = _registered_root(registered)
        if root:
            return root
    roots = _git_project_roots(cwd)
    if roots:
        return roots[1]
    if _is_named_no_project(cwd):
        return cwd
    ana = _ana_ancestor(cwd)
    if ana:
        return ana
    return cwd


def picker_key(stored: str | None) -> str | None:
    """The picker option a stored project path belongs to."""
    if not stored:
        return None
    if stored == OTHER_PROJECT:
        return OTHER_PROJECT
    return _picker_key_cached(stored, _projects_cache_token(), _home_projects_path())


@lru_cache(maxsize=1024)
def _picker_key_cached(stored: str, token: tuple[str, int, int], home_projects: str) -> str | None:
    """Cached picker_key body. token and home_projects belong in the key so a rewritten registry remaps."""
    registered = _registry_match(stored)
    if registered:
        return _registered_root(registered) or stored
    roots = _git_project_roots(stored) if os.path.isabs(stored) else None
    if roots:
        return roots[1]
    # Named no-project folders win over `.ana/`. `~/projects` holds `.ana/` and
    # would otherwise list as its own Unregistered option.
    if (os.path.isabs(stored) or stored.startswith("~")) and _is_named_no_project(stored):
        return OTHER_PROJECT
    ana = _ana_ancestor(stored) if os.path.isabs(stored) else None
    if ana:
        if _is_named_no_project(ana):
            return OTHER_PROJECT
        return ana
    # A deleted scratch folder still collapses to Other. A missing fixture path
    # such as /x/agent-tools stays its own option so existing tests keep listing it.
    try:
        exists = Path(stored).exists()
    except OSError:
        exists = False
    if not exists:
        if _is_named_no_project(stored):
            return OTHER_PROJECT
        return stored
    return OTHER_PROJECT


def picker_label(key: str, labels: dict[str, str] | None = None) -> str:
    if key == OTHER_PROJECT:
        return "Other"
    registered = _registry_match(key)
    if registered and registered.get("name"):
        return str(registered["name"])
    if labels and key in labels:
        return labels[key]
    return Path(key).name or key


def picker_group(key: str) -> str:
    """registered or unregistered, for the picker's two groups."""
    if key != OTHER_PROJECT and _registry_match(key):
        return "registered"
    return "unregistered"


def stored_projects_for(conn: psycopg.Connection, key: str) -> list[str]:
    """Stored project values that the picker key covers."""
    wanted = picker_key(key) or key
    rows = conn.execute(
        "SELECT DISTINCT project FROM entries WHERE project IS NOT NULL"
    ).fetchall()
    return [row["project"] for row in rows if picker_key(row["project"]) == wanted or row["project"] == key]


def backfill_registry_projects(conn: psycopg.Connection, *, apply: bool = False) -> list[dict]:
    """Preview or rewrite stored project paths onto the registered (or git/.ana) root."""
    changes = []
    with conn.transaction():
        for row in conn.execute(
            "SELECT project, count(*) AS entries FROM entries "
            "WHERE project IS NOT NULL GROUP BY project ORDER BY project"
        ).fetchall():
            old = row["project"]
            new = project_root(old) if os.path.isabs(old) else old
            if not new or new == old:
                continue
            count = row["entries"]
            if apply:
                count = conn.execute(
                    "UPDATE entries SET project = %s WHERE project = %s", (new, old),
                ).rowcount
            if count:
                changes.append({"from": old, "to": new, "entries": count})
    return changes


def backfill_worktree_projects(
    conn: psycopg.Connection, removed: dict[str, str], *, apply: bool = False,
) -> list[dict]:
    """Preview or replace historical project paths, leaving the sender's cwd intact."""
    changes = []
    with conn.transaction():
        for row in conn.execute(
            "SELECT project, count(*) AS entries FROM entries "
            "WHERE project IS NOT NULL GROUP BY project ORDER BY project"
        ).fetchall():
            old = row["project"]
            new = removed.get(old)
            if new is None and os.path.isabs(old):
                roots = _git_project_roots(old)
                if roots and roots[0] == old:
                    new = roots[1]
            if not new or new == old:
                continue
            count = row["entries"]
            if apply:
                count = conn.execute(
                    "UPDATE entries SET project = %s WHERE project = %s", (new, old),
                ).rowcount
            if count:
                changes.append({"from": old, "to": new, "entries": count})
    return changes


def canonical_id(conn: psycopg.Connection, entry_id: str) -> str:
    """The stored id for a current id or an old alias. Lookup ignores case."""
    if not entry_id or not str(entry_id).strip():
        raise NotFoundError(f"no entry {entry_id}")
    key = str(entry_id).strip()
    row = conn.execute("SELECT id FROM entries WHERE lower(id) = lower(%s)", (key,)).fetchone()
    if row:
        return row["id"]
    alias = conn.execute(
        "SELECT entry_id FROM entry_aliases WHERE lower(old_id) = lower(%s)",
        (key,),
    ).fetchone()
    if alias:
        return alias["entry_id"]
    raise NotFoundError(f"no entry {entry_id}")


def allocate_id(conn: psycopg.Connection, code: str, kind: str) -> str:
    """Take the next number for this project. Call inside the insert transaction."""
    row = conn.execute(
        """
        INSERT INTO id_counters (code, next_n) VALUES (%s, 2)
        ON CONFLICT (code) DO UPDATE SET next_n = id_counters.next_n + 1
        RETURNING next_n - 1 AS n
        """,
        (code,),
    ).fetchone()
    return format_id(code, kind, int(row["n"]))


def _row(conn: psycopg.Connection, entry_id: str, *, lock: bool = False) -> dict:
    canonical = canonical_id(conn, entry_id)
    sql = "SELECT * FROM entries WHERE id = %s" + (" FOR UPDATE" if lock else "")
    row = conn.execute(sql, (canonical,)).fetchone()
    if row is None:
        raise NotFoundError(f"no entry {entry_id}")
    return row


def _event(conn: psycopg.Connection, entry_id: str, etype: str, via: str | None, body: dict) -> int:
    row = conn.execute(
        "INSERT INTO events (entry_id, type, via, body) VALUES (%s, %s, %s, %s) RETURNING seq",
        (entry_id, etype, via, Jsonb(body)),
    ).fetchone()
    conn.execute("UPDATE entries SET updated_at = now() WHERE id = %s", (entry_id,))
    return row["seq"]


def _shape_event(ev: dict) -> dict:
    out = {"seq": ev["seq"], "at": _iso(ev["at"]), "type": ev["type"], "via": ev["via"]}
    out.update(ev["body"])
    return out


def _shape_asker(row: dict) -> dict:
    identity = row.get("asker_identity") or {}
    return {
        **{k: row[k] for k in ("engine", "model", "session_id", "cwd", "project", "script")},
        **{k: identity.get(k) for k in ("attended", "agent", "agent_project", "item", "run", "ana_session_id", "origin_session_id")},
    }


def _row_source(row: dict) -> dict | None:
    identity = row.get("asker_identity") or {}
    project = identity.get("agent_project") or Path(row.get("project") or "").name
    try:
        return normalize_source(row["source"], project=project, stored=True)
    except ValidationError:
        return None


def _shape(row: dict, events: list[dict] | None = None, files: list[dict] | None = None) -> dict:
    entry = {
        "id": row["id"],
        "kind": row["kind"],
        "created_at": _iso(row["created_at"]),
        "updated_at": _iso(row["updated_at"]),
        "asker": _shape_asker(row),
        "priority": row["priority"],
        "mode": row["mode"],
        "title": row["title"],
        "summary": row["summary"],
        "context": row["context"],
        "detail": row["detail"],
        "html": row["html"],
        "control": row["control"],
        "source": _row_source(row),
        "expires_at": _iso(row["expires_at"]),
        "state": row["state"],
        "answer": row["answer"],
        "superseded_by": row["superseded_by"],
        "waiter_pid": row["waiter_pid"],
        "delivery": row.get("delivery") or {},
        "improve": row.get("improve") or {},
        "topic_path": row.get("topic_path"),
        "blocker": row.get("blocker"),
        "change": row.get("change"),
        "links": row.get("links"),
        "digest": row.get("digest"),
        "picture": row.get("picture"),
    }
    if row["kind"] == "post":
        entry["class"] = row.get("post_class", "report")
    if events is not None:
        entry["thread"] = [_shape_event(e) for e in events if e["type"] in ("followup", "reply")]
        entry["revisions"] = [_shape_event(e) for e in events if e["type"] == "revise"]
        entry["updates"] = [_shape_event(e) for e in events if e["type"] == "update"]
        entry["html_version"] = max((e["seq"] for e in events if _sets_html(e)), default=0)
        entry["page_version"] = max((e["seq"] for e in events if _carries_page(e)), default=0)
    if files is not None:
        entry["artifacts"] = files
    return entry


def _carries_page(event: dict) -> bool:
    """A reply that carries a new page, or an update that replaced the entry's own."""
    body = event["body"] or {}
    if event["type"] == "reply":
        return body.get("html") is not None
    return event["type"] == "update" and "html" in (body.get("fields") or [])


def _sets_html(event: dict) -> bool:
    """Anything that changes what the frame shows: a new page, or new artifacts."""
    return bool((event["body"] or {}).get("artifacts")) or _carries_page(event)


def current_html(entry: dict) -> str | None:
    """The newest page: the reply that last carried one, else the entry's own html (which an update replaces).
    New artifacts bump html_version so an open page reloads, but they do not change which page that is."""
    version = entry.get("page_version") or 0
    for event in entry.get("thread") or []:
        if event["seq"] == version and event.get("html") is not None:
            return event["html"]
    return entry.get("html")


def create_entry(
    conn: psycopg.Connection,
    kind: str,
    req: dict,
    *,
    engine: str | None = None,
    model: str | None = None,
    session_id: str | None = None,
    cwd: str | None = None,
    script: str | None = None,
    mode: str | None = None,
    files: list[dict] | None = None,
    asker_identity: dict | None = None,
) -> dict:
    """Insert a validated request (see validate.validate_request) and return the full entry.
    files are artifacts already read (artifacts.to_items), stored with the entry or not at all."""
    post_class = req.get("class", "report")
    if kind == "ask":
        # A script asker has no session: it is never woken and reads its answer with `get`.
        if not script and (not engine or not session_id):
            raise ValidationError("ask needs --engine and --session-id, or --script for an asker that reads its own answer")
        if script and not (req.get("source") or req.get("topic")):
            raise ValidationError("a script ask needs a source or topic")
        mode, state = mode or "resume", "open"
    else:
        if not session_id and not script:
            raise ValidationError("post needs --session-id or --script")
        if session_id and not engine:
            raise ValidationError("--session-id needs --engine")
        mode, state = None, "read" if post_class == "activity" else "unread"
    # The origin is for provenance. Only the delivery session is stored in session_id.
    origin_session = session_id
    if kind == "ask" and req.get("source") and not origin_session:
        origin_session = (asker_identity or {}).get("origin_session_id")
    # Resolved before the insert: an unknown named topic must not leave an entry behind.
    named_topic = req.get("topic")
    path = topics.path_for(engine=engine, session_id=origin_session, topic=named_topic)
    if path and kind == "ask" and (named_topic or script):
        path[-1]["explicit"] = bool(named_topic)
        if named_topic and req.get("source") and engine and origin_session:
            origin = grouping.intent_of(topics.path_for(engine=engine, session_id=origin_session, topic=None) or [])
            if origin:
                path[-1]["asked_from"] = origin
    params = {
        "kind": kind, "post_class": post_class, "engine": engine, "model": model, "session_id": session_id,
        "cwd": cwd, "project": project_root(cwd), "script": script,
        "asker_identity": _jsonb(asker_identity),
        "priority": req["priority"], "mode": mode, "title": req["title"],
        "summary": req.get("summary"), "context": req.get("context"), "detail": req.get("detail"), "html": req.get("html"),
        "control": _jsonb(req.get("control")), "source": _jsonb(req.get("source")),
        "expires_at": req.get("expires_at"), "state": state, "topic_path": _jsonb(path),
        "blocker": req.get("blocker"), "change": _jsonb(req.get("change")),
        "links": _jsonb(req.get("links")), "digest": req.get("digest"), "picture": req.get("picture"),
    }
    # Until the one-time renumber, keep old ids. After merge the CLI already loads this
    # code, while live rows are still `ib-…` and the old service is still running.
    # Taking a project number here would steal `1` from the oldest historical entry.
    # The lock is shared with apply: a create during start-up waits, then sees a
    # migrated store and takes a new id, so apply cannot leave that row as `ib-`.
    from agent_inbox.migrate_ids import lock_ids_xact, needs_migration
    for _ in range(ID_ATTEMPTS):
        with conn.transaction():
            lock_ids_xact(conn)
            if needs_migration(conn):
                params["id"] = new_id()
            else:
                params["id"] = allocate_id(conn, code_for_project(params["project"], cwd), kind)
            row = _insert_entry(conn, params)
            if row:
                artifacts.save(conn, row["id"], files or [])
        if row:
            entry = get_entry(conn, row["id"])
            topics.note(
                "asked" if kind == "ask" else "posted", entry["id"], path,
                engine=engine, session_id=session_id, title=entry["title"],
            )
            return entry
    raise StoreError("could not allocate an entry id")


def _insert_entry(conn: psycopg.Connection, params: dict) -> dict | None:
    return conn.execute(
        """
        INSERT INTO entries (id, kind, post_class, engine, model, session_id, cwd, project, script, priority, mode,
                             title, summary, context, detail, html, control, source, expires_at, state, topic_path,
                             asker_identity, blocker, change, links, digest, picture)
        VALUES (%(id)s, %(kind)s, %(post_class)s, %(engine)s, %(model)s, %(session_id)s, %(cwd)s, %(project)s, %(script)s,
                %(priority)s, %(mode)s, %(title)s, %(summary)s, %(context)s, %(detail)s, %(html)s, %(control)s,
                %(source)s, %(expires_at)s, %(state)s, %(topic_path)s, %(asker_identity)s, %(blocker)s, %(change)s,
                %(links)s, %(digest)s, %(picture)s)
        ON CONFLICT (id) DO NOTHING
        RETURNING id
        """,
        params,
    ).fetchone()


REVIEW_VERDICTS = ("worked", "mixed", "failed")
REVIEW_TAGS = ("context", "digest", "visual-missing", "visual-noise", "channel")
REVIEW_NOTE_MAX = 4000


def get_entry(conn: psycopg.Connection, entry_id: str) -> dict:
    row = _row(conn, entry_id)
    entry_id = row["id"]
    events = conn.execute("SELECT * FROM events WHERE entry_id = %s ORDER BY seq", (entry_id,)).fetchall()
    entry = _shape(row, events, artifacts.listing(conn, entry_id))
    entry["review"] = _load_review(conn, entry_id)
    rating = _summary_rating(conn, entry_id, row["summary"])
    if rating:
        entry["summary_rating"] = rating
    return entry


def _load_review(conn: psycopg.Connection, entry_id: str) -> dict | None:
    row = conn.execute(
        "SELECT verdict, note, tags, updated_at FROM reviews WHERE entry_id = %s",
        (entry_id,),
    ).fetchone()
    if row is None:
        return None
    return {
        "verdict": row["verdict"],
        "note": row["note"] or "",
        "tags": list(row["tags"] or []),
        "updated_at": _iso(row["updated_at"]),
    }


def save_review(
    conn: psycopg.Connection, entry_id: str, verdict: str, note: str, tags: list[str],
) -> dict:
    """Record how the entry read, for later skill work. Does not write an event or wake the asker."""
    if verdict not in REVIEW_VERDICTS:
        raise ValidationError("escolha se a entrada funcionou")
    text = (note or "").strip()
    if len(text) > REVIEW_NOTE_MAX:
        raise ValidationError("a nota passou de 4000 caracteres")
    if verdict != "worked" and not text:
        raise ValidationError("diga o que não funcionou, para as skills")
    kept = [tag for tag in tags if tag in REVIEW_TAGS]
    with conn.transaction():
        row = _row(conn, entry_id, lock=True)
        entry_id = row["id"]
        conn.execute(
            """
            INSERT INTO reviews (entry_id, verdict, note, tags)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (entry_id) DO UPDATE
            SET verdict = EXCLUDED.verdict, note = EXCLUDED.note, tags = EXCLUDED.tags, updated_at = now()
            """,
            (entry_id, verdict, text, Jsonb(kept)),
        )
    review = _load_review(conn, entry_id)
    return {"entry": entry_id, "event": "review", "review": review}


def summary_mark(summary: str) -> str:
    """Which text a rating is about. The page sends it back, so a rating never lands on a text he did not see."""
    return hashlib.md5(summary.encode(), usedforsecurity=False).hexdigest()


def _summary_rating(conn: psycopg.Connection, entry_id: str, summary: str | None) -> str | None:
    row = conn.execute(
        "SELECT rating FROM summary_ratings WHERE entry_id = %s AND md5(summary) = md5(%s)", (entry_id, summary or ""),
    ).fetchone()
    return row["rating"] if row else None


def rate_summary(conn: psycopg.Connection, entry_id: str, rating: str, mark: str) -> str | None:
    """Thumbs up or down on the summary as it reads now; an empty rating clears it. Returns the saved rating.

    Like a review: no event, so the asker is not woken."""
    if rating not in ("up", "down", ""):
        raise ValidationError("rating must be up, down or empty")
    with conn.transaction():
        row = _row(conn, entry_id, lock=True)
        entry_id, summary = row["id"], row["summary"]
        if not summary:
            raise ValidationError(f"{entry_id} has no summary to rate")
        if mark != summary_mark(summary):
            raise ConflictError("The summary changed. Reload the page to rate the new one.")
        if not rating:
            conn.execute("DELETE FROM summary_ratings WHERE entry_id = %s AND md5(summary) = md5(%s)", (entry_id, summary))
            return None
        conn.execute(
            """
            INSERT INTO summary_ratings (entry_id, rating, summary) VALUES (%s, %s, %s)
            ON CONFLICT (entry_id, md5(summary)) DO UPDATE SET rating = EXCLUDED.rating, updated_at = now()
            """,
            (entry_id, rating, summary),
        )
    return rating


def list_reviews(
    conn: psycopg.Connection,
    *,
    verdicts: list[str] | None = None,
    tags: list[str] | None = None,
    limit: int = 50,
) -> list[dict]:
    """Reviews with enough entry context for triage. Newest first."""
    where = ["1=1"]
    params: list = []
    if verdicts:
        where.append("r.verdict = ANY(%s)")
        params.append(verdicts)
    if tags:
        where.append("r.tags ?| %s")
        params.append(tags)
    params.append(max(1, min(limit, 200)))
    rows = conn.execute(
        f"""
        SELECT r.entry_id, r.verdict, r.note, r.tags, r.updated_at,
               e.kind, e.state, e.title, e.summary, e.priority,
               e.engine, e.script, e.cwd
        FROM reviews r
        JOIN entries e ON e.id = r.entry_id
        WHERE {" AND ".join(where)}
        ORDER BY r.updated_at DESC
        LIMIT %s
        """,
        params,
    ).fetchall()
    from agent_inbox.links import entry_url

    out = []
    for row in rows:
        out.append(
            {
                "entry": row["entry_id"],
                "url": entry_url(row["entry_id"]),
                "verdict": row["verdict"],
                "note": row["note"] or "",
                "tags": list(row["tags"] or []),
                "updated_at": _iso(row["updated_at"]),
                "kind": row["kind"],
                "state": row["state"],
                "title": row["title"],
                "summary": row["summary"] or "",
                "priority": row["priority"],
                "engine": row["engine"],
                "script": row["script"],
                "project": os.path.basename(row["cwd"] or "") or None,
            }
        )
    return out


def _priority_rank(priority: str | None) -> int:
    return 0 if priority == "urgent" else (1 if priority == "normal" else 2)


def _needs_bucket(row: dict) -> int:
    if row.get("kind") == "ask" and row.get("state") == "open":
        return 0
    if row.get("kind") == "post" and row.get("state") == "unread":
        return 1
    return 2


def _sort_key(row: dict, order: str | None) -> list[Any]:
    if order == "needs":
        return [_needs_bucket(row), _priority_rank(row.get("priority")), _iso(row["created_at"]), row["id"]]
    if order in ("oldest", "newest"):
        return [_iso(row["created_at"]), row["id"]]
    if order == "updated":
        return [_iso(row["updated_at"]), row["id"]]
    return [_priority_rank(row.get("priority")), _iso(row["created_at"]), row["id"]]


def encode_cursor(row: dict, order: str | None) -> str:
    """Encode the row's sort key for keyset pagination under `order`."""
    payload = json.dumps({"o": order or "", "k": _sort_key(row, order)}, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")


def _parse_cursor_key(raw: list[Any], order: str | None) -> list[Any] | None:
    def is_rank(val: Any) -> bool:
        return isinstance(val, int) and not isinstance(val, bool) and val in (0, 1, 2)

    def parse_ts(val: Any) -> datetime | None:
        if isinstance(val, datetime):
            return val
        if not isinstance(val, str):
            return None
        try:
            return datetime.fromisoformat(val)
        except ValueError:
            return None

    def is_id(val: Any) -> bool:
        return isinstance(val, str) and bool(val)

    if order == "needs":
        if len(raw) != 4 or not is_rank(raw[0]) or not is_rank(raw[1]) or not is_id(raw[3]):
            return None
        ts = parse_ts(raw[2])
        return [raw[0], raw[1], ts, raw[3]] if ts is not None else None
    if order in ("oldest", "newest", "updated"):
        if len(raw) != 2 or not is_id(raw[1]):
            return None
        ts = parse_ts(raw[0])
        return [ts, raw[1]] if ts is not None else None
    if len(raw) != 3 or not is_rank(raw[0]) or not is_id(raw[2]):
        return None
    ts = parse_ts(raw[1])
    return [raw[0], ts, raw[2]] if ts is not None else None


def decode_cursor(token: str, order: str | None) -> list[Any] | None:
    """Decode a cursor token if it matches `order`; returns None on invalid or mismatched tokens."""
    if not token:
        return None
    try:
        padded = token + "=" * (-len(token) % 4)
        data = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
    except (ValueError, binascii.Error, UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict) or data.get("o") != (order or ""):
        return None
    raw = data.get("k")
    if not isinstance(raw, list):
        return None
    return _parse_cursor_key(raw, order)


def _after_clause(order: str | None, after: str | dict | None) -> tuple[str, list[Any]] | None:
    if after is None:
        return None
    if isinstance(after, dict):
        key = _parse_cursor_key(_sort_key(after, order), order)
    elif isinstance(after, str):
        key = decode_cursor(after, order)
    else:
        return None
    if key is None:
        return None
    if order == "needs":
        return f"({NEEDS_BUCKET}, {PRIORITY_ORDER}, created_at, id) > (%s, %s, %s, %s)", key
    if order == "oldest":
        return "(created_at, id) > (%s, %s)", key
    if order in ("newest",):
        return "(created_at, id) < (%s, %s)", key
    if order == "updated":
        return "(updated_at, id) < (%s, %s)", key
    if order == "urgent":
        prio, ts, eid = key
        return (
            f"({PRIORITY_ORDER} > %s OR ({PRIORITY_ORDER} = %s AND (created_at, id) < (%s, %s)))",
            [prio, prio, ts, eid],
        )
    return f"({PRIORITY_ORDER}, created_at, id) > (%s, %s, %s)", key


def _entries_where(
    *,
    kind: str | None = None,
    states: list[str] | tuple[str, ...] | None = None,
    project: str | None = None,
    projects: list[str] | None = None,
    engine: str | None = None,
    session_id: str | None = None,
    intent: str | None = None,
    exclude_dismissed: bool = False,
    exclude_activity: bool = False,
    blocker: str | None = None,
    item: str | None = None,
    agent: str | None = None,
) -> tuple[list[str], list[Any]] | None:
    where: list[str] = []
    params: list[Any] = []
    for col, val in (
        ("kind", kind), ("engine", engine), ("session_id", session_id), ("blocker", blocker),
    ):
        if val is not None:
            where.append(f"{col} = %s")
            params.append(val)
    if item is not None:
        where.append("(asker_identity->>'item' = %s OR (jsonb_typeof(source) = 'object' AND source->>'id' = %s))")
        params.extend([item, item])
    if agent is not None:
        where.append("asker_identity->>'agent' = %s")
        params.append(agent)
    if projects is not None:
        if not projects:
            return None
        where.append("project = ANY(%s)")
        params.append(list(projects))
    elif project is not None:
        where.append("project = %s")
        params.append(project)
    if states is not None:
        if not states:
            return None
        where.append("state = ANY(%s)")
        params.append(list(states))
    if exclude_activity:
        where.append("post_class = 'report'")
    if exclude_dismissed:
        where.append("delivery->>'dismissed' IS DISTINCT FROM 'true'")
    if intent is not None:
        where.append(f"{INTENT_ID_EXPR} = %s")
        params.append(intent)
    return where, params


def list_entries(
    conn: psycopg.Connection,
    *,
    kind: str | None = None,
    states: list[str] | tuple[str, ...] | None = None,
    project: str | None = None,
    engine: str | None = None,
    session_id: str | None = None,
    intent: str | None = None,
    exclude_dismissed: bool = False,
    exclude_activity: bool = False,
    blocker: str | None = None,
    item: str | None = None,
    agent: str | None = None,
    limit: int | None = 50,
    newest: bool = False,
    order: str | None = None,
    after: str | dict | None = None,
    include_context: bool = False,
) -> list[dict]:
    """Urgent first, then oldest first; newest=True is plain newest first, for history.

    order names one of ORDERS and wins over newest."""
    if order is not None and order not in ORDERS:
        raise ValidationError(f"order must be one of {', '.join(ORDERS)}")
    order_name = order if order is not None else ("newest" if newest else None)
    scoped = stored_projects_for(conn, project) if project is not None else None
    built = _entries_where(
        kind=kind, states=states, projects=scoped, engine=engine,
        session_id=session_id, intent=intent, exclude_dismissed=exclude_dismissed,
        exclude_activity=exclude_activity, blocker=blocker, item=item, agent=agent,
    )
    if built is None:
        return []
    where, params = built
    after_cond = _after_clause(order_name, after)
    if after_cond is not None:
        cond, after_params = after_cond
        where.append(cond)
        params.extend(after_params)
    sql = "SELECT * FROM entries"
    if where:
        sql += " WHERE " + " AND ".join(where)
    order_sql = ORDERS[order_name] if order_name else f"{PRIORITY_ORDER}, created_at, id"
    sql += f" ORDER BY {order_sql}"
    if limit is not None:
        sql += " LIMIT %s"
        params.append(limit)
    hidden = set(LIST_HIDDEN) - {"context"} if include_context else LIST_HIDDEN
    return [
        {k: v for k, v in _shape(r).items() if k not in hidden}
        for r in conn.execute(sql, params).fetchall()
    ]


# Legacy titles ended in a parenthesized run outcome. Newer ones use a colon.
RUN_NOTICE = r"^[^[:space:]/]+/[^[:space:]/]+ (finished|failed)( [(]|: |$)"
FAILED_RUN = r"^[^[:space:]/]+/[^[:space:]/]+ failed( [(]|: |$)"


def backfill_activity(conn: psycopg.Connection, *, apply: bool = False) -> int:
    """Count or reclassify historical routine notices, preserving existing archives."""
    where = "kind = 'post' AND script = 'autopilot' AND post_class = 'report' AND title ~ %s"
    if apply:
        return conn.execute(
            f"""UPDATE entries SET post_class = 'activity',
                state = CASE WHEN state = 'unread' THEN 'read' ELSE state END
                WHERE {where}""",
            (RUN_NOTICE,),
        ).rowcount
    return conn.execute(f"SELECT count(*) AS n FROM entries WHERE {where}", (RUN_NOTICE,)).fetchone()["n"]


def activity_runs(conn: psycopg.Connection, project: str | None = None) -> list[dict]:
    """Run titles and timestamps for the Activity view."""
    scoped = stored_projects_for(conn, project) if project is not None else None
    if project is not None and not scoped:
        return []
    scope = " AND project = ANY(%s)" if scoped is not None else ""
    params: tuple = (FAILED_RUN, scoped) if scoped is not None else (FAILED_RUN,)
    return conn.execute(
        f"""SELECT id, project, title, created_at, title ~ %s AS failed
            FROM entries WHERE post_class = 'activity'{scope}
            ORDER BY created_at DESC, id DESC""",
        params,
    ).fetchall()


def list_intents(
    conn: psycopg.Connection,
    *,
    kind: str | None = None,
    states: list[str] | tuple[str, ...] | None = None,
    project: str | None = None,
    engine: str | None = None,
    session_id: str | None = None,
    exclude_dismissed: bool = False,
    exclude_activity: bool = False,
    newest: bool = False,
    order: str | None = None,
) -> list[tuple[str, str]]:
    """(id, title) of every intent in the matching rows, in view order."""
    if order is not None and order not in ORDERS:
        raise ValidationError(f"order must be one of {', '.join(ORDERS)}")
    order_name = order if order is not None else ("newest" if newest else None)
    scoped = stored_projects_for(conn, project) if project is not None else None
    built = _entries_where(
        kind=kind, states=states, projects=scoped, engine=engine,
        session_id=session_id, exclude_dismissed=exclude_dismissed, exclude_activity=exclude_activity,
    )
    if built is None:
        return []
    where, params = built
    where.append("topic_path IS NOT NULL")
    order_sql = ORDERS[order_name] if order_name else f"{PRIORITY_ORDER}, created_at, id"
    sql = f"SELECT topic_path FROM entries WHERE {' AND '.join(where)} ORDER BY {order_sql}"
    rows = conn.execute(sql, params).fetchall()
    return grouping.intents_in([{"topic_path": r["topic_path"]} for r in rows])


def entry_in_feed(
    conn: psycopg.Connection,
    entry_id: str,
    *,
    kind: str | None = None,
    states: list[str] | tuple[str, ...] | None = None,
    project: str | None = None,
    engine: str | None = None,
    session_id: str | None = None,
    intent: str | None = None,
    exclude_dismissed: bool = False,
    exclude_activity: bool = False,
) -> bool:
    """Whether `entry_id` matches the given feed filters."""
    try:
        entry_id = canonical_id(conn, entry_id)
    except NotFoundError:
        return False
    scoped = stored_projects_for(conn, project) if project is not None else None
    built = _entries_where(
        kind=kind, states=states, projects=scoped, engine=engine,
        session_id=session_id, intent=intent, exclude_dismissed=exclude_dismissed,
        exclude_activity=exclude_activity,
    )
    if built is None:
        return False
    where, params = built
    where.append("id = %s")
    params.append(entry_id)
    row = conn.execute(f"SELECT 1 FROM entries WHERE {' AND '.join(where)}", params).fetchone()
    return row is not None


def list_projects(conn: psycopg.Connection) -> list[str]:
    """Every stored project path that has an entry, most recently active first."""
    rows = conn.execute(
        "SELECT project FROM entries WHERE project IS NOT NULL GROUP BY project ORDER BY max(created_at) DESC"
    ).fetchall()
    return [row["project"] for row in rows]


def list_picker_projects(conn: psycopg.Connection) -> list[str]:
    """Picker keys that have an entry, registered first, then unregistered, each by recency."""
    rows = conn.execute(
        "SELECT project, max(created_at) AS latest FROM entries "
        "WHERE project IS NOT NULL GROUP BY project"
    ).fetchall()
    latest: dict[str, object] = {}
    for row in rows:
        key = picker_key(row["project"])
        if not key:
            continue
        prev = latest.get(key)
        if prev is None or row["latest"] > prev:
            latest[key] = row["latest"]
    registered = sorted(
        (key for key in latest if picker_group(key) == "registered"),
        key=lambda key: latest[key], reverse=True,
    )
    unregistered = sorted(
        (key for key in latest if picker_group(key) != "registered"),
        key=lambda key: latest[key], reverse=True,
    )
    return registered + unregistered


def same_topic(conn: psycopg.Connection, entry: dict, limit: int = 10) -> list[dict]:
    """Other entries whose path ends in the same topic as this one, newest first."""
    path = entry.get("topic_path") or []
    if not path:
        return []
    rows = conn.execute(
        """
        SELECT * FROM entries WHERE topic_path->-1->>'id' = %s AND id <> %s
        ORDER BY created_at DESC, id DESC LIMIT %s
        """,
        (path[-1]["id"], entry["id"], limit),
    ).fetchall()
    return [{k: v for k, v in _shape(r).items() if k not in LIST_HIDDEN} for r in rows]


def related_entries(conn: psycopg.Connection, entry: dict, limit: int = 10) -> list[dict]:
    source = entry.get("source")
    if not source or entry["kind"] != "ask":
        return same_topic(conn, entry, limit)
    key = {field: source[field] for field in ("kind", "project", "id")}
    if not key["project"] or key["kind"] == "legacy":
        return []
    # Legacy references need their stored project as a fallback before they can be compared.
    rows = conn.execute(
        """SELECT * FROM entries WHERE id <> %s AND
        (source @> %s OR source ? 'ref' OR jsonb_typeof(source) = 'string')
        ORDER BY created_at DESC, id DESC""",
        (entry["id"], Jsonb(key)),
    )
    related = []
    for row in rows:
        candidate = _row_source(row)
        if candidate and all(candidate[field] == value for field, value in key.items()):
            related.append({k: v for k, v in _shape(row).items() if k not in LIST_HIDDEN})
            if len(related) == limit:
                break
    return related


def entry_states(conn: psycopg.Connection, ids: list[str]) -> dict[str, str]:
    """The current state of each entry the inbox still has, by id. Unknown ids are left out.
    The returned keys are the ids the caller asked for, so an old alias still matches its topic note."""
    if not ids:
        return {}
    wanted: dict[str, str] = {}
    for given in ids:
        try:
            wanted[given] = canonical_id(conn, given)
        except NotFoundError:
            continue
    if not wanted:
        return {}
    rows = conn.execute(
        "SELECT id, state FROM entries WHERE id = ANY(%s)",
        (list(set(wanted.values())),),
    ).fetchall()
    by_id = {row["id"]: row["state"] for row in rows}
    return {given: by_id[canonical] for given, canonical in wanted.items() if canonical in by_id}


def _check_via(via: str) -> None:
    if via not in VIAS:
        raise ValidationError(f"via must be one of {', '.join(VIAS)}")


def _closed_message(row: dict) -> str:
    if row["answer"]:
        return f"{row['id']} already answered via {row['answer']['via']}: {row['answer']['value']}"
    return f"{row['id']} is {row['state']}"


def answer(
    conn: psycopg.Connection,
    entry_id: str,
    value: Any,
    *,
    comment: str | None = None,
    via: str = "cli",
) -> dict:
    """First answer wins: the row lock makes a concurrent second answer see the first and conflict.

    An undelivered question is still answerable: the asker never got the first answer.
    """
    _check_via(via)
    with conn.transaction():
        row = _row(conn, entry_id, lock=True)
        entry_id = row["id"]
        if row["kind"] != "ask":
            raise ValidationError(f"{entry_id} is not a question")
        if row["state"] not in ("open", "undelivered"):
            raise ConflictError(_closed_message(row))
        # A chat answer is recorded by the asker itself: it is running and already
        # has the answer, so there is no reachability to check and nothing to deliver.
        if via != "chat" and row["session_id"]:
            from agent_inbox.reach import for_entry
            asker = {k: row[k] for k in ("engine", "model", "session_id", "cwd", "project", "script")}
            reach = for_entry({"asker": asker, "delivery": row.get("delivery") or {}})
            if reach.status in ("held", "unreachable"):
                when = f" until {reach.reachable_at}" if reach.reachable_at else ""
                raise ConflictError(f"{entry_id} is {reach.status}{when}")
        # A change under review answers with its line comments: they are the reason for a revise.
        comments = [_answer_comment(c) for c in _comment_rows(conn, entry_id)] if row.get("change") else None
        clean = validate_answer(row["control"], value, comment, comments=bool(comments))
        payload = {"value": clean, "comment": (comment or "").strip() or None, "via": via, "at": _now_iso()}
        if comments is not None:
            payload["comments"] = comments
        state = "delivered" if via == "chat" else "answered"
        conn.execute(
            "UPDATE entries SET state = %s, answer = %s, updated_at = now(),"
            " delivery = CASE WHEN delivery IS NULL THEN NULL ELSE delivery || '{\"failures\": 0}' END"
            " WHERE id = %s",
            (state, Jsonb(payload), entry_id),
        )
        _event(conn, entry_id, "answer", via, payload)
    topics.note(
        "answered", entry_id, row["topic_path"], engine=row["engine"], session_id=row["session_id"],
        value=clean, via=via,
    )
    if via != "telegram" and not row["telegram_card"]:
        try:
            from agent_inbox.notify import note_answered
            note_answered(entry_id, via, clean, row["priority"])
        except OSError as exc:
            print(f"telegram note failed: {exc}", file=sys.stderr)
    return {"entry": entry_id, "state": state, **payload}


COMMENT_MAX = 4000
COMMENTS_PER_ENTRY = 200
COMMENT_SPAN_MAX = 2000


def _comment_rows(conn: psycopg.Connection, entry_id: str) -> list[dict]:
    return conn.execute(
        "SELECT * FROM change_comments WHERE entry_id = %s ORDER BY path, start_line, id", (entry_id,),
    ).fetchall()


def _shape_comment(row: dict) -> dict:
    return {
        "id": row["id"], "path": row["path"], "side": row["side"], "start": row["start_line"],
        "end": row["end_line"], "commit": row["commit_sha"], "whole": row["whole"], "text": row["body"],
    }


def _whole_flag(value: Any, commit: Any, head: str) -> bool:
    """Whether this comment belongs to the whole-branch view.

    The latest commit's own page sends that commit's hash, which is also `head`. Inferring
    "whole" from `commit == head` mixed those two views, so a comment written on the latest
    commit's page vanished from under its lines. The page sends `whole` itself. A save with
    no `whole` still treats `commit == head` as the whole-branch view, so an older caller
    keeps working."""
    if value is None or value == "":
        return commit == head
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in ("1", "true", "yes", "on"):
        return True
    if text in ("0", "false", "no", "off"):
        return False
    raise ValidationError("whole must be true or false")


def _answer_comment(row: dict) -> dict:
    """A comment as the answer carries it: where it is, on which commit, and what it says."""
    return {key: value for key, value in _shape_comment(row).items() if key not in ("id", "whole")}


def list_comments(conn: psycopg.Connection, entry_id: str) -> list[dict]:
    entry_id = canonical_id(conn, entry_id)
    return [_shape_comment(row) for row in _comment_rows(conn, entry_id)]


def _commentable(conn: psycopg.Connection, entry_id: str) -> dict:
    row = _row(conn, entry_id, lock=True)
    if row["kind"] != "ask" or not row.get("change"):
        raise ValidationError(f"{row['id']} is not a change under review")
    if row["state"] != "open":
        raise ConflictError(_closed_message(row))
    return row


def _line(value: Any, name: str) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ValidationError(f"{name} must be a line number") from None
    if number < 1:
        raise ValidationError(f"{name} must be a line number")
    return number


def save_comment(
    conn: psycopg.Connection, entry_id: str, *, path: Any, side: Any, start: Any, end: Any,
    commit: Any, text: Any, comment_id: Any = None, whole: Any = None,
) -> list[dict]:
    """Add or edit a line comment on an open change question; return them all.

    `whole` says the comment was written on the whole-branch view. When it is omitted, a
    `commit` equal to the change's head still means that view. A comment on one commit,
    including the latest, stores that commit and shows on that commit's page. The path
    must be a file that diff shows."""
    from agent_inbox import changes
    with conn.transaction():
        row = _commentable(conn, entry_id)
        entry_id, change = row["id"], row["change"]
        if side not in ("old", "new"):
            raise ValidationError("side must be old or new")
        first, last = _line(start, "start"), _line(end, "end")
        if last < first:
            first, last = last, first
        if last - first >= COMMENT_SPAN_MAX:
            raise ValidationError("a comment covers at most 2000 lines")
        body = text.strip() if isinstance(text, str) else ""
        if not body:
            raise ValidationError("the comment is empty")
        if len(body) > COMMENT_MAX:
            raise ValidationError("a comment is at most 4000 characters")
        whole = _whole_flag(whole, commit, change["head"])
        if whole:
            if commit not in (None, "") and changes.in_range(change, str(commit)) != change["head"]:
                raise ValidationError("commit is not one of this change's commits")
            sha = change["head"]
        else:
            sha = changes.in_range(change, str(commit or ""))
            if not sha:
                raise ValidationError("commit is not one of this change's commits")
        if path not in changes.paths(change, None if whole else sha):
            raise ValidationError("path is not a file in this diff")
        if comment_id not in (None, ""):
            updated = conn.execute(
                "UPDATE change_comments SET path = %s, side = %s, start_line = %s, end_line = %s, commit_sha = %s,"
                " whole = %s, body = %s, updated_at = now() WHERE entry_id = %s AND id = %s RETURNING id",
                (path, side, first, last, sha, whole, body, entry_id, _line(comment_id, "id")),
            ).fetchone()
            if updated is None:
                raise NotFoundError(f"no comment {comment_id} on {entry_id}")
        else:
            count = conn.execute(
                "SELECT count(*) AS n FROM change_comments WHERE entry_id = %s", (entry_id,),
            ).fetchone()["n"]
            if count >= COMMENTS_PER_ENTRY:
                raise ValidationError("this change already has 200 comments")
            conn.execute(
                "INSERT INTO change_comments (entry_id, path, side, start_line, end_line, commit_sha, whole, body)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                (entry_id, path, side, first, last, sha, whole, body),
            )
        return [_shape_comment(r) for r in _comment_rows(conn, entry_id)]


def delete_comment(conn: psycopg.Connection, entry_id: str, comment_id: Any) -> list[dict]:
    with conn.transaction():
        row = _commentable(conn, entry_id)
        conn.execute(
            "DELETE FROM change_comments WHERE entry_id = %s AND id = %s", (row["id"], _line(comment_id, "id")),
        )
        return [_shape_comment(r) for r in _comment_rows(conn, row["id"])]


def blocked_with(conn: psycopg.Connection, entry: dict) -> list[dict]:
    """The other open questions waiting on the same blocker as this one, oldest first."""
    if entry.get("kind") != "ask" or not entry.get("blocker"):
        return []
    rows = conn.execute(
        "SELECT * FROM entries WHERE kind = 'ask' AND state = 'open' AND blocker = %s AND id <> %s "
        "AND delivery->>'dismissed' IS DISTINCT FROM 'true' ORDER BY created_at, id",
        (entry["blocker"], entry["id"]),
    ).fetchall()
    return [{k: v for k, v in _shape(r).items() if k not in LIST_HIDDEN} for r in rows]


def answer_blocker(
    conn: psycopg.Connection,
    entry_id: str,
    value: Any,
    *,
    comment: str | None = None,
    via: str = "web",
) -> dict:
    """Answer this question, then every other open question on the same blocker with the same answer.

    Each asker gets its own answer and delivery, as if it had been answered alone. This one must
    take the answer (its errors raise). Another one that cannot (its options differ, its session
    is held, it closed meanwhile) is skipped and stays open, and the result names why."""
    entry = get_entry(conn, entry_id)
    entry_id = entry["id"]
    others = blocked_with(conn, entry)
    result = answer(conn, entry_id, value, comment=comment, via=via)
    answered, skipped = [entry_id], []
    for other in others:
        try:
            answer(conn, other["id"], value, comment=comment, via=via)
            answered.append(other["id"])
        except (ConflictError, ValidationError, NotFoundError) as exc:
            skipped.append({"entry": other["id"], "reason": str(exc)})
    return {**result, "blocker": entry.get("blocker"), "answered": answered, "skipped": skipped}


def _set_state(conn: psycopg.Connection, row: dict, to: str, **extra: Any) -> None:
    sets = ["state = %s", "updated_at = now()"] + [f"{k} = %s" for k in extra]
    conn.execute(f"UPDATE entries SET {', '.join(sets)} WHERE id = %s", (to, *extra.values(), row["id"]))
    _event(conn, row["id"], "state", None, {"from": row["state"], "to": to})


def note_closed(row: dict, state: str, *, later: bool = False) -> None:
    """An ask left open without an answer; tell its topic, so it stops counting as waiting.
    `later` queues the note off the caller's thread (topics.note_later)."""
    (topics.note_later if later else topics.note)(
        "closed", row["id"], row.get("topic_path"), engine=row.get("engine"), session_id=row.get("session_id"),
        state=state,
    )


def add_followup(
    conn: psycopg.Connection, entry_id: str, text: str, *, via: str = "cli", reply_token: str | None = None,
) -> dict:
    _check_via(via)
    if not text.strip():
        raise ValidationError("follow-up text is empty")
    with conn.transaction():
        row = _row(conn, entry_id, lock=True)
        entry_id = row["id"]
        if row["kind"] == "ask" and row["state"] not in ASK_LIVE_STATES:
            raise ConflictError(_closed_message(row))
        if row["kind"] == "post":
            if not row["session_id"]:
                raise ValidationError(f"{entry_id} has no session to ask")
            if row["state"] == "archived":
                raise ConflictError(f"{entry_id} is archived")
        body = {"text": text}
        if reply_token is not None:
            body["reply_token"] = reply_token
        seq = _event(conn, entry_id, "followup", via, body)
        if row["kind"] == "post" and row["state"] == "unread":
            _set_state(conn, row, "read")
    return {"entry": entry_id, "event": "followup", "seq": seq}


def add_reply(
    conn: psycopg.Connection, entry_id: str, text: str, *, html: str | None = None,
    files: list[dict] | None = None, reply_token: str | None = None,
) -> dict:
    if not text.strip():
        raise ValidationError("reply text is empty")
    if html is not None and len(html.encode()) > HTML_MAX_BYTES:
        raise ValidationError("html exceeds 2 MB")
    with conn.transaction():
        row = _row(conn, entry_id, lock=True)
        entry_id = row["id"]
        if row["state"] in CLOSED_STATES:
            raise ConflictError(f"{entry_id} is {row['state']}")
        body: dict[str, Any] = {"text": text}
        if reply_token is not None:
            if conn.execute(
                "SELECT 1 FROM events WHERE entry_id = %s AND type = 'followup' AND body->>'reply_token' = %s",
                (entry_id, reply_token),
            ).fetchone() is None:
                raise ValidationError("reply token does not match a follow-up on this entry")
            body["reply_token"] = reply_token
        if html is not None:
            body["html"] = html
        if files:
            body["artifacts"] = artifacts.save(conn, entry_id, files)
        seq = _event(conn, entry_id, "reply", "agent", body)
    return {"entry": entry_id, "event": "reply", "seq": seq}


def update_entry(conn: psycopg.Connection, entry_id: str, raw: Any, *, files: list[dict] | None = None) -> dict:
    """Replace the text of an open question or non-archived post, or add artifacts to it. Omitted fields stay as they are."""
    fields = validate_update(raw, allow_empty=bool(files))
    with conn.transaction():
        row = _row(conn, entry_id, lock=True)
        entry_id = row["id"]
        if row["kind"] == "ask":
            if row["state"] != "open":
                raise ConflictError(_closed_message(row))
        elif row["kind"] == "post":
            if row["state"] == "archived":
                raise ConflictError(_closed_message(row))
        else:
            raise ValidationError(f"{entry_id} cannot be updated")
        if fields.get("picture") and row["kind"] != "ask":
            raise ValidationError('only a question takes "picture": a report shows its picture in place')
        if fields:
            assignments = ", ".join(f"{key} = %s" for key in fields)
            values = [_jsonb(value) if key == "links" else value for key, value in fields.items()]
            conn.execute(
                f"UPDATE entries SET {assignments}, updated_at = now() WHERE id = %s",
                (*values, entry_id),
            )
        body: dict[str, Any] = {"fields": sorted(fields)}
        if fields:
            body["old"] = {key: row[key] for key in fields}
        if files:
            body["artifacts"] = artifacts.save(conn, entry_id, files)
        seq = _event(conn, entry_id, "update", "agent", body)
    return {"entry": entry_id, "event": "update", "seq": seq, **body}


def max_event_seq(conn: psycopg.Connection, entry_id: str) -> int:
    entry_id = canonical_id(conn, entry_id)
    row = conn.execute("SELECT COALESCE(MAX(seq), 0) AS m FROM events WHERE entry_id = %s", (entry_id,)).fetchone()
    return int(row["m"]) if row else 0


def save_improve(conn: psycopg.Connection, entry_id: str, improve_data: dict) -> None:
    entry_id = canonical_id(conn, entry_id)
    conn.execute(
        "UPDATE entries SET improve = %s, updated_at = now() WHERE id = %s",
        (Jsonb(improve_data), entry_id),
    )


def revise(conn: psycopg.Connection, entry_id: str, control: Any) -> dict:
    new = validate_control(control)
    with conn.transaction():
        row = _row(conn, entry_id, lock=True)
        entry_id = row["id"]
        if row["kind"] != "ask":
            raise ValidationError(f"{entry_id} is not a question")
        if row["state"] != "open":
            raise ConflictError(_closed_message(row))
        conn.execute("UPDATE entries SET control = %s, updated_at = now() WHERE id = %s", (Jsonb(new), entry_id))
        seq = _event(conn, entry_id, "revise", "agent", {"old": row["control"], "new": new})
    return {"entry": entry_id, "event": "revise", "seq": seq}


def withdraw(conn: psycopg.Connection, entry_id: str, *, note_later: bool = False) -> dict:
    with conn.transaction():
        row = _row(conn, entry_id, lock=True)
        entry_id = row["id"]
        if row["kind"] != "ask":
            raise ValidationError(f"{entry_id} is not a question")
        if row["state"] != "open":
            raise ConflictError(_closed_message(row))
        _set_state(conn, row, "withdrawn")
    note_closed(row, "withdrawn", later=note_later)
    return {"entry": entry_id, "state": "withdrawn"}


def supersede(conn: psycopg.Connection, entry_id: str, *, by: str) -> dict:
    with conn.transaction():
        newer = _row(conn, by)
        by = newer["id"]
        if newer["kind"] != "ask":
            raise ValidationError(f"{by} is not a question")
        row = _row(conn, entry_id, lock=True)
        entry_id = row["id"]
        if entry_id == by:
            raise ValidationError("an entry cannot supersede itself")
        if row["kind"] != "ask":
            raise ValidationError(f"{entry_id} is not a question")
        if row["state"] != "open":
            raise ConflictError(_closed_message(row))
        _set_state(conn, row, "superseded", superseded_by=by)
    note_closed(row, "superseded")
    return {"entry": entry_id, "state": "superseded", "superseded_by": by}


def _post_transition(conn: psycopg.Connection, entry_id: str, allowed_from: tuple[str, ...], to: str) -> dict:
    with conn.transaction():
        row = _row(conn, entry_id, lock=True)
        entry_id = row["id"]
        if row["kind"] != "post":
            raise ValidationError(f"{entry_id} is not an info entry")
        if row["state"] in allowed_from:
            _set_state(conn, row, to)
    return {"entry": entry_id, "state": to if row["state"] in allowed_from else row["state"]}


def mark_read(conn: psycopg.Connection, entry_id: str) -> dict:
    return _post_transition(conn, entry_id, ("unread",), "read")


def archive(conn: psycopg.Connection, entry_id: str) -> dict:
    return _post_transition(conn, entry_id, ("unread", "read"), "archived")


def set_waiter(conn: psycopg.Connection, entry_id: str, pid: int) -> None:
    entry_id = canonical_id(conn, entry_id)
    conn.execute("UPDATE entries SET waiter_pid = %s, mode = 'wait' WHERE id = %s", (pid, entry_id))


def clear_waiter(conn: psycopg.Connection, entry_id: str, pid: int) -> None:
    try:
        entry_id = canonical_id(conn, entry_id)
    except NotFoundError:
        return
    conn.execute("UPDATE entries SET waiter_pid = NULL WHERE id = %s AND waiter_pid = %s", (entry_id, pid))


def switch_to_resume(conn: psycopg.Connection, entry_id: str) -> None:
    entry_id = canonical_id(conn, entry_id)
    conn.execute("UPDATE entries SET mode = 'resume', waiter_pid = NULL WHERE id = %s", (entry_id,))


def take_waiter_event(conn: psycopg.Connection, entry_id: str, after: int) -> dict | None:
    """What a blocked waiter should return now, or None to keep waiting.

    Returning an answer to a waiter is its delivery, so the entry moves to delivered.
    """
    with conn.transaction():
        row = _row(conn, entry_id, lock=True)
        entry_id = row["id"]
        if row["state"] in ("answered", "delivered"):
            if row["state"] == "answered":
                conn.execute("UPDATE entries SET state = 'delivered', updated_at = now() WHERE id = %s", (entry_id,))
            return {"entry": entry_id, "event": "answer", **row["answer"]}
        if row["state"] != "open":
            return {"entry": entry_id, "event": row["state"]}
        ev = conn.execute(
            "SELECT * FROM events WHERE entry_id = %s AND type = 'followup' AND seq > %s ORDER BY seq LIMIT 1",
            (entry_id, after),
        ).fetchone()
    if ev is None:
        return None
    shaped = _shape_event(ev)
    shaped.pop("type")
    return {"entry": entry_id, "event": "followup", **shaped}
