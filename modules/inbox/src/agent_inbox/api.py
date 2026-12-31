"""The JSON the React pages read: the feed (GET /api/feed) and one entry (GET /api/e/<id>).

Each value comes from the function that gives it to the HTML page in web.py, so the two say the same.
Nothing here writes: no read mark, no cookie, and a database session that refuses to write. A field
whose name ends in _html holds HTML made here, with whatever HTML the agent wrote shown as text. Every
other string is plain text."""
from __future__ import annotations

import os

from agent_inbox import change_view, changes, db, grouping, improve, store, web
from agent_inbox.notify import urgent_counts

# The views by the address the HTML feed gives each one (web.TABS).
VIEWS = {"/": "to-answer", "/?kind=post": "updates", "/?activity=1": "runs", "/?history=1": "done"}


def _reading():
    conn = db.connect()
    conn.execute("SET default_transaction_read_only = on")
    return conn


def _when(value) -> dict | None:
    """A time: exact, as a list shows it (09:38 today, "Nov 23" before today), its hour, and its age."""
    when = web._local(value)
    if when is None:
        return None
    return {"at": when.isoformat(), "text": web._clock(value), "hour": web._hour(value), "ago": web._ago(value)}


def _session(entry: dict) -> dict | None:
    facts = web._session_facts(entry)
    return facts and {**facts, "last_seen": _when(facts["last_seen"])}


def _topics(path: list[dict]) -> list[dict]:
    return [{"id": node["id"], "title": grouping.name(node), "kind": node.get("kind")} for node in path]


def _trouble(entry: dict) -> dict | None:
    """What keeps an answer from the session that asked, and until when a held one is held."""
    trouble = web._trouble(entry)
    until = web._held_clock(entry.get("delivery") or {}) if trouble == "held" else ""
    return trouble and {"is": trouble, "until": until or None}


def _state(entry: dict) -> dict:
    """The state, and the words the page has for it. An ordinary open question has none."""
    said = web._state_label(entry)
    return {"state": entry["state"], "state_text": said[0] if said else None}


def _blocker(questions: list[dict]) -> dict:
    """The open questions on one blocker, this one among them. One answer goes to all."""
    return {
        "key": grouping.blocker_of(questions[0]),
        "questions": [{"id": row["id"], "title": row["title"], "item": grouping.blocked_item(row)} for row in questions],
    }


# --- the feed ----------------------------------------------------------------------------------


def _words(entry: dict, value) -> list[str]:
    """What was answered, in the words of what he pressed."""
    if (entry.get("control") or {}).get("type") == "approve":
        return [web._revise_label(bool(entry.get("change"))) if value == "revise" else "Approve"]
    return web._answer_words(entry, value)


def _row(row: dict, initials: dict[str, str], members: list[dict] = ()) -> dict:
    ask = row["kind"] == "ask"
    source, answer = row.get("source") if ask else None, row.get("answer") if ask else None
    return {
        "id": row["id"], "kind": row["kind"], "title": row["title"], "priority": row["priority"], **_state(row),
        "created": _when(row["created_at"]),
        "project": web._avatar_face(row, initials),
        "source": source and {"label": web._source_identity(source), "title": source["title"], "url": web._source_url(source) or None},
        "topic_path": [] if source else _topics(web._row_topic(row)),
        "session": _session(row),
        "trouble": _trouble(row),
        "suggested": web._recommended(row) or None,
        "answer": ", ".join(_words(row, answer.get("value"))) if answer else None,
        "blocker": _blocker(members) if len(members) > 1 else None,
    }


def _section(title: str | None, rows: list[dict], *, project: str = "", sections: list[dict] = ()) -> dict:
    return {"title": title, "project": project or None, "rows": rows, "sections": list(sections)}


def _sections(rows: list[dict], qs: dict, group: str, initials: dict[str, str]) -> tuple[str | None, list[dict]]:
    """What the list is divided by, and its parts: one with no title when it is not divided."""
    def folded(items: list[dict]) -> list[dict]:
        return [_row(lead, initials, members) for lead, members in grouping.clusters(items)]

    if group != "none":
        return group, [
            _section(
                top.title, folded(top.rows), project=web._group_project(top) if group != "project" else "",
                sections=[_section(sub.title, folded(sub.rows)) for sub in top.subs],
            )
            for top in grouping.group_rows(rows, group)
        ]
    if web._query_value(qs, "history") == "1":
        return "day", [_section(day, [_row(row, initials) for row in items]) for day, items in web._days(rows)]
    return None, [_section(None, folded(rows))] if rows else []


def _runs(rows: list[dict], projects: list[str]) -> list[dict]:
    return [
        {"title": day, "projects": [
            {"name": name, "failed": sum(run["failed"] for run in runs), "runs": [
                {"id": run["id"], "title": run["title"], "failed": run["failed"], "created": _when(run["created_at"])}
                for run in runs
            ]}
            for name, runs in groups
        ]}
        for day, groups in web._run_days(rows, projects)
    ]


def _page_with(conn, qs: dict, sort: str, reach: list[str]) -> tuple[list[dict], str | None]:
    """The first page of the view, going on for as long as it takes to have the first entry of reach that is
    in the view, and what follows it. One past the first page starts the list, as beside an entry."""
    rows, following = web.load_feed_page(conn, qs, sort)
    if following is None:
        return rows, None
    ids = [row["id"] for row in rows]
    for at in reach:
        if at in ids[:-1]:
            return rows, following
        if at == ids[-1]:
            more, following = web.load_feed_page(conn, qs, sort, after=following)
            return rows + more, following
        if store.entry_in_feed(conn, at, **web._feed_spec(qs, sort)["where"]):
            row = store.get_entry(conn, at)
            more, following = web.load_feed_page(conn, qs, sort, after=row)
            return [row, *more], following
    return rows, following


def feed(qs: dict, cookies: str | None) -> dict:
    """The list / shows for the same parameters and cookies. project narrows this request alone, where /
    remembers it. The Runs view has `runs` in place of the entries. Each at names an entry the list must
    reach (_page_with), for the page of that entry."""
    group, _ = web._group_choice(qs, cookies)
    sort, _ = web._sort_choice(qs, cookies)
    since, _ = web._seen_choice(cookies)
    rows, next_cursor, intents = [], None, []
    with _reading() as conn:
        projects = store.list_picker_projects(conn)
        asked, _ = web._project_choice(qs, cookies, projects)
        # As on /, a project with no entry left is all of them.
        project = asked if asked in projects else None
        qs = web._scoped(qs, project)
        activity = store.activity_runs(conn, project) if web._query_value(qs, "activity") == "1" else None
        if activity is None:
            after = web._query_value(qs, "after")
            if after:
                rows, next_cursor = web.load_feed_page(conn, qs, sort, after=after)
            else:
                rows, next_cursor = _page_with(conn, qs, sort, qs.get("at") or [])
            intents = web.load_feed_intents(conn, qs, sort)
        banner = urgent_counts(conn, project)
        to_answer, updates = web.tab_counts(conn, project)
        new = web.new_since_count(conn, since, project)
    picked = {key: web._query_value(qs, key) for key in ("kind", "engine", "state", "intent")}
    home, _ = web._tab({key: value for key in ("activity", "kind", "history") if (value := web._query_value(qs, key))})
    labels = web._project_labels(projects)
    out = {
        "view": {"name": VIEWS[home], "project": project, "sort": sort, "group": group, **picked},
        "counts": {"to_answer": to_answer, "updates": updates},
        "new_since": since and {**_when(since), "count": new},
        "urgent": banner or None,
        "projects": [
            {"key": key, "name": labels[key], "registered": store.picker_group(key) == "registered"} for key in projects
        ],
    }
    if activity is not None:
        return {**out, "runs": _runs(activity, projects)}
    rows = web._with_session_origins(rows)
    divided_by, sections = _sections(rows, qs, group, web._initials_for(rows, projects))
    return {
        **out, "intents": [{"id": key, "title": title} for key, title in intents],
        "divided_by": divided_by, "sections": sections, "next": next_cursor,
    }


# --- one entry ---------------------------------------------------------------------------------


def _file(entry_id: str, item: dict, origin: str) -> dict:
    return {
        "name": item["name"], "kind": item.get("kind"), "size": int(item.get("size") or 0),
        "url": web._file_href(entry_id, item, origin), "provider": (item.get("embed") or {}).get("provider"),
    }


def _frame(entry: dict, framed: list[dict], origin: str, host: str | None) -> dict:
    """The agent's page: where it is, the sandbox it runs in, the options a click in it may pick, the
    images it may ask to open, and its files, for when it does not load."""
    return {
        "src": web._frame_src(entry, origin), "sandbox": web._frame_sandbox(origin, host),
        "choices": web._frame_choices(entry),
        "images": web._openable_images(entry["id"], entry.get("artifacts") or [], origin),
        "files": web._framed_links(entry["id"], framed, origin),
    }


def _control(entry: dict) -> dict | None:
    control = entry.get("control")
    if not control:
        return None
    return {
        "type": control.get("type"), "options": web._options(control), "other": web._offers_other(control),
        "long": control.get("size") == "long",
        "revise": web._revise_label(bool(entry.get("change"))) if control.get("type") == "approve" else None,
    }


def _comment(comment: dict) -> dict:
    return {**comment, "label": change_view.comment_label(comment)}


def _answer(entry: dict) -> dict | None:
    answer = entry.get("answer")
    if not answer:
        return None
    delivery = web._answer_delivery(entry)
    if delivery["is"] == "held":
        delivery["command"] = web._get_command(entry["id"])
    return {
        "value": answer.get("value"), "words": _words(entry, answer.get("value")),
        "comment": answer.get("comment") or None, "comments": [_comment(c) for c in answer.get("comments") or []],
        "from": web.VIA.get(answer.get("via"), answer.get("via")), "sent": _when(answer.get("at")), "delivery": delivery,
    }


def _message(entry: dict, event: dict, by_name: dict[str, dict], origin: str) -> dict:
    """One message of the thread: the agent's reply, or his follow-up and whether the session has it."""
    said = {"seq": event["seq"], "sent": _when(event.get("at"))}
    text = event.get("text") or ""
    if event.get("type") == "followup":
        return {**said, "from": "me", "text": text, "delivered": web._followup_landed(entry, event)}
    return {
        **said, "from": "agent", "text_html": web._reply_with_artifacts(text, entry["id"], by_name, origin),
        "new_page": event.get("html") is not None,
    }


def _change(change: dict, drafts: list[dict]) -> dict:
    """The change header. drafts are his line comments not sent yet."""
    summary, tree = changes.summary(change), change.get("worktree")
    gone = change_view.gone(change, summary)
    worktree = None
    if tree:
        there = os.path.isdir(tree)
        worktree = {"path": tree, "open_url": change_view.open_url(tree) if there else None, "editor": change_view.ide()[1]}
    return {
        "item": change.get("item") or None, "branch": change["branch"], "target": change_view.target_name(change, summary),
        "worktree": worktree, "gone": gone,
        "size": None if gone else {
            "commits": len(summary.commits), "files": len(summary.files), "added": summary.added, "removed": summary.removed,
        },
        "drafts": [_comment(c) for c in drafts],
    }


def _improve(entry: dict) -> dict | None:
    status, round_, error = web._improve_facts(entry)
    return status and {"status": status, "round": round_, "error": error if status == "failed" else None}


def entry(entry_id: str, host: str | None) -> dict:
    """What /e/<id> shows of the entry itself, by its id or an old alias of it. The list beside it, and
    what comes next in it, are the feed's. host is the request's Host header: the frame's origin and its
    sandbox depend on it."""
    with _reading() as conn:
        row = store.get_entry(conn, entry_id)
        projects = store.list_picker_projects(conn)
        related, blocked = store.related_entries(conn, row), store.blocked_with(conn, row)
        ask, open_ask = row["kind"] == "ask", row["kind"] == "ask" and row["state"] == "open"
        drafts = store.list_comments(conn, row["id"]) if row.get("change") and open_ask else []
    row, = web._with_session_origins([row])
    origin = web._frame_origin(host).rstrip("/")
    by_name = {item["name"]: item for item in row.get("artifacts") or []}

    def text(field: str) -> str | None:
        return web._md_with_artifacts(row[field], row["id"], by_name, origin) if row.get(field) else None

    source_text, links = web._link_facts(row)
    context, detail = text("context"), text("detail")
    has_frame, framed, loose = web._file_places(row)
    follow_up, agent = web._follow_up(row)
    trouble = _trouble(row)
    return {
        "id": row["id"], "kind": row["kind"], "class": row.get("class"), "title": row["title"],
        "priority": row["priority"], **_state(row),
        "created": _when(row["created_at"]),
        "project": web._avatar_face(row, web._initials_for([row], projects)),
        "source_text": source_text or None, "links": links,
        "session": _session(row),
        "working_on": web._working_on(row) or None if ask else None,
        "topic_path": _topics(web._header_path(row)),
        "trouble": trouble,
        "can": {
            "answer": open_ask and trouble is None, "follow_up": follow_up, "improve": improve.improvable(row),
            "dismiss": row.get("class") != "activity" and web._dismissable(row),
        },
        "follow_up_agent": agent,
        "summary_html": text("summary"),
        "summary_rating": row.get("summary_rating"),
        "summary_mark": store.summary_mark(row["summary"]) if row.get("summary") else None,
        "digest_html": text("digest"),
        "fold": {"label": web._fold_label(not ask, detail), "context_html": context, "detail_html": detail}
        if context or detail else None,
        "frame": _frame(row, framed, origin, host) if has_frame else None,
        "files": [_file(row["id"], item, origin) for item in loose],
        "control": _control(row),
        "blocker": _blocker(web._blocker_group(row, blocked)) if open_ask and blocked else None,
        "answer": _answer(row),
        "thread": [_message(row, event, by_name, origin) for event in row.get("thread") or []],
        "followup_held": web._followup_held(row),
        "change": _change(row["change"], drafts) if row.get("change") else None,
        "improve": _improve(row),
        "review": row.get("review"),
        "related": {"label": web._related_label(row), "entries": [
            {"id": other["id"], "title": other["title"], **_state(other), "created": _when(other["created_at"])} for other in related
        ]},
    }
