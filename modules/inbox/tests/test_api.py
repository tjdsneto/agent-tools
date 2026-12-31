"""The JSON routes say what the HTML pages say, for a made-up entry in each state, and change nothing."""
from __future__ import annotations

import html
import json
import re
import threading
from http.client import HTTPConnection

import pytest

from agent_inbox import boot, db, reach, store, web
from agent_inbox.errors import StoreError
from agent_inbox.validate import validate_request
from change_fixture import make_change
from entry_states import BLOCKER, CHOICE, INTENT, make_states
from limits import PATIENCE

HOST = "127.0.0.1"
SEEN = "ib_seen=2026-12-01T12:00:00.000000Z"
PING = "2026-11-20T10:00:00+00:00"


@pytest.fixture
def http(conn, monkeypatch):
    monkeypatch.setenv("INBOX_ALLOW_INSECURE", "1")
    for name in ("INBOX_FRAME_ORIGIN", "INBOX_FRAME_PORT", "INBOX_UI_ORIGIN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(reach, "session_origins", lambda entries: {
        sid: {"state": "live", "title": "Release <prep>", "project": "demo", "last_ping": PING, "agent_type": "claude"}
        for entry in entries if (sid := reach.origin_session_id(entry)) and sid != "session-short text"
    })
    server = web.make_server(HOST, 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_address
    server.shutdown()
    server.server_close()


@pytest.fixture
def states(conn, http, tmp_path):
    return make_states(conn, make_change(tmp_path).field())


def _add(conn, kind="ask", *, cwd=None, **request) -> str:
    """One entry, for a test that needs no more: making one for each state takes seconds."""
    request = {"title": "Which day?", **({"control": CHOICE} if kind == "ask" else {}), **request}
    return store.create_entry(conn, kind, validate_request(request, kind), engine="codex", session_id="s-1", cwd=cwd)["id"]


def _ask(http, path, method="GET", **headers):
    client = HTTPConnection(*http, timeout=PATIENCE)
    client.request(method, path, headers={key.replace("_", "-"): value for key, value in headers.items()})
    response = client.getresponse()
    return response.status, response.headers, response.read().decode()


def _page(http, path, **headers) -> str:
    status, _, body = _ask(http, path, **headers)
    assert status == 200, (path, status)
    return body


def _json(http, path, **headers) -> dict:
    status, got, body = _ask(http, path, **headers)
    assert status == 200 and got["Content-Type"] == "application/json", (path, status, body[:200])
    return json.loads(body)


def _text(markup: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", markup))


def _part(page: str, start: str, end: str) -> str:
    """What the page has between two marks, or "" when it does not have the first."""
    _, found, rest = page.partition(start)
    return rest.partition(end)[0] if found else ""


_read: list[tuple[str, str, dict]] = []


@pytest.fixture
def pairs(request):
    """(name, page, JSON) of every entry, read once for all the tests that only compare the two."""
    if not _read:
        states, http = request.getfixturevalue("states"), request.getfixturevalue("http")
        for name, entry_id in states.items():
            # The page goes first: opening it marks a report read.
            page = _page(http, f"/e/{entry_id}")
            _read.append((name, page, _json(http, f"/api/e/{entry_id}")))
    # The list beside the entry has titles and chips of its own.
    return [(name, page[page.index("<main>"):page.index("</main>")], got) for name, page, got in _read]


def _of(pairs, name: str) -> dict:
    return next(got for one, _, got in pairs if one == name)


# --- one entry ---------------------------------------------------------------------------------


def test_an_entry_says_what_its_page_says_about_it(pairs):
    for name, page, got in pairs:
        assert got["title"] == _text(_part(page, '<h1 class="title">', "</h1>")), name
        meta = _part(page, '<div class="meta sub">', "<span>")
        chips = [_text(chip) for chip in re.findall(r'<span class="chip[^"]*">.*?</span>', meta)]
        run = got["class"] == "activity"
        assert chips == ([] if run else ["Urgent"] * (got["priority"] == "urgent") + [got["state_text"]] * bool(got["state_text"])), name
        who = _part(page, '<p class="meta who">', "</p>")
        assert got["created"]["text"] in who and got["created"]["ago"] in who, name
        assert f'>{html.escape(got["project"]["initials"])}</span>' in who, name
        nav = _part(page, '<nav class="links"', "</nav>")
        assert [(link["url"], link["label"], link["note"] or "") for link in got["links"]] == [
            (html.unescape(url), _text(label), _text(note)) for url, label, note
            in re.findall(r'<a href="([^"]*)"[^>]*><span><b>(.*?)</b>.*?</span>(?:<small>(.*?)</small>)?</a>', nav)
        ], name
        assert (got["source_text"] or "") == _text(_part(page, '<p class="source-line">', "</p>")), name
        assert [node["title"] for node in got["topic_path"]] == [
            _text(node) for node in re.findall(r"<li>(.*?)</li>", _part(page, '<nav class="crumbs"', "</nav>"))
        ], name
    assert _of(pairs, "open")["title"] == "Which day <b>ships</b> the report?"


def test_an_entry_says_who_asked_and_whether_an_answer_reaches_them(pairs):
    for name, page, got in pairs:
        origin, session = _part(page, '<div class="entry-origin">', "</div>"), got["session"]
        assert session, name
        who = " · ".join(filter(None, (session["agent"], session["item"]))) or session["script"]
        said = [session["engine"], (session["id"] or "")[:8], who, (session["state"] or "").capitalize()]
        assert "".join(filter(None, said)) == _text(_part(origin, "</svg>", "</a>" if session["id"] else "</div>")), name
        label = {True: "Interactive", False: "Unattended", None: "Attendance unknown"}[session["attended"]]
        assert f'aria-label="{label}"' in origin, name
        if session["id"]:
            assert f'href="{html.escape(session["url"])}"' in origin, name
            seen = f"Seen {session['last_seen']['ago']}" if session["last_seen"] else "Last seen unknown"
            assert " · ".join(filter(None, (session["title"], session["project"], seen))) == _text(
                _part(origin, '<p class="origin-detail">', "</p>")), name
        working = _text(_part(origin, '<p class="origin-intent">', "</p>"))
        assert working == (f"Working on: {got['working_on']}" if got["working_on"] else ""), name

        form = _part(page, f'action="/e/{got["id"]}/answer', "</form>")
        trouble = got["trouble"] and got["trouble"]["is"]
        assert got["can"]["answer"] == bool(form and "<fieldset disabled>" not in form), name
        assert (trouble == "held") == ("<fieldset disabled>" in form), name
        if trouble == "unanswerable":
            assert not form and got["state"] == "open", name
        until = (got["trouble"] or {}).get("until")
        assert (f"You can answer at ~{until}." in page) if until else ("You can answer at" not in page), name
        assert got["can"]["follow_up"] == ("data-open-follow" in page), name
        assert got["can"]["improve"] == ("improve-main" in page), name

    unknown = _of(pairs, "short text")["session"]
    assert (unknown["state"], unknown["last_seen"], unknown["title"]) == ("unknown", None, None)
    held = _of(pairs, "held")
    assert held["trouble"] == {"is": "held", "until": "02:10"} and held["can"]["answer"] is False
    assert _of(pairs, "held for now")["trouble"] == {"is": "held", "until": None}
    assert _of(pairs, "open")["can"] == {"answer": True, "follow_up": True, "improve": True, "dismiss": True}


def test_dismiss_is_offered_exactly_where_the_page_offers_it(pairs):
    """Its button is in the page's bar for most entries, outside the part the other tests read."""
    for name, page, got in _read:
        assert got["can"]["dismiss"] == (f'action="/e/{got["id"]}/dismiss' in page), name


def test_the_control_offers_what_the_form_offers(pairs):
    checked = set()
    for name, page, got in pairs:
        form, control = _part(page, f'action="/e/{got["id"]}/answer', "</form>"), got["control"]
        assert (control is None) == (got["kind"] == "post"), name
        if not form:
            continue
        checked.add(control["type"])
        offered = [
            (value, _text(label), _text(description), bool(on), bool(rec)) for value, on, label, description, rec in re.findall(
                r'<label class="opt"><input type="(?:radio|checkbox)" name="value" value="([^"]*)"( checked)?>'
                r"<span>(.*?)(?:<small>(.*?)</small>)?</span>(<em>Recommended</em>)?</label>", form)
        ]
        other = [offered.pop()] if control["other"] else []
        assert [option[:2] for option in other] == [("other", "Other")] * control["other"], name
        assert offered == [
            (o["id"], o["label"], o.get("description", ""), o.get("default", False), o.get("recommended", False)) for o in control["options"]
        ], name
        assert control["long"] == ('<textarea class="field" name="value"' in form), name
        assert (control["type"] == "text" and not control["long"]) == ('<input class="field" name="value"' in form), name
        assert (control["revise"] or "") == _text(_part(form, 'value="revise">', "</button>")), name
    assert checked == {"choice", "multi", "text", "approve"}
    assert _of(pairs, "change")["control"]["revise"] == "Request changes"
    assert _of(pairs, "approve")["control"]["revise"] == "Revise"
    own = _of(pairs, "own other")["control"]
    assert own["other"] is False and own["options"][-1]["label"] == "Something else"


STANDS = {
    "sent": {"is": "sent", "now": False}, "sending": {"is": "sent", "now": True}, "change answered": {"is": "sent", "now": False},
    "saved": {"is": "saved", "for": "nightly"}, "delivered": {"is": "delivered", "resumed": False},
    "resumed": {"is": "delivered", "resumed": True}, "written": {"is": "delivered", "resumed": False},
    "approved": {"is": "delivered", "resumed": False}, "not delivered": {"is": "failed"}, "dismissed": {"is": "failed"},
    "held back": {"is": "held"},
}


def _stands(delivery: dict) -> str:
    """The page's words for where an answer stands."""
    return {
        "sent": "Delivering to the session" if delivery.get("now") else "Sent, waiting to deliver",
        "saved": f"Saved for {delivery.get('for')} to pick up",
        "delivered": "Delivered, the session resumed to read it" if delivery.get("resumed") else "Delivered to the session",
        "failed": "Not delivered: the session never picked it up",
        "held": "Not delivered: held by the session",
    }[delivery["is"]]


def test_the_answer_and_its_delivery_are_the_pages(pairs):
    answered = {}
    for name, page, got in pairs:
        card, answer = _part(page, '<section class="answered"', "</section>"), got["answer"]
        assert bool(card) == bool(answer), name
        if not answer:
            continue
        answered[name] = {k: v for k, v in answer["delivery"].items() if k != "command"}
        # That page says "revise" where its button said "Request changes".
        said = {"approve": "Approve", "revise": "Request changes"} if got["control"]["type"] == "approve" else {}
        there = _text(_part(card, "<b>", "</b>"))
        assert ", ".join(answer["words"]) == said.get(there, there), name
        assert (answer["comment"] or "") == _text(_part(card, '<p class="said">', "</p>")), name
        assert [(c["label"], c["text"]) for c in answer["comments"]] == [
            (_text(where), _text(said)) for where, said in re.findall(r"<li><code>(.*?)</code> (.*?)</li>", card)
        ], name
        status = _text(_part(card, '<p class="status">', "</p>"))
        assert status == f"{_stands(answer['delivery'])}From {answer['from']} · {answer['sent']['text']}", name
        command = answer["delivery"].get("command")
        assert (command == f"agt inbox get {got['id']}" and f"<code>{command}</code>" in page) if name == "held back" else not command, name
    assert answered == STANDS
    multi = _of(pairs, "delivered")["answer"]
    assert multi["value"] == ["a", "c"] and multi["words"] == ["Alpha", "Gamma"]
    assert _of(pairs, "change answered")["answer"]["comments"][0]["label"] == "b.md:1"


def test_the_agents_text_is_the_html_the_page_draws(pairs):
    for name, page, got in pairs:
        fold = got["fold"] or {}
        for start, field, value in (
            ('<div class="md sum">', "summary", got["summary_html"]), ('<div class="md digest">', "digest", got["digest_html"]),
        ):
            assert (start + value in page) if value else (start not in page), (name, field)
        folded = _part(page, '<details class="entry-fold">', "</details>")
        layers = [layer for layer in (fold.get("context_html"), fold.get("detail_html")) if layer]
        assert folded == (f"<summary>{fold['label']}</summary>" + "".join(f'<div class="md">{layer}</div>' for layer in layers) if layers else ""), name
        if got["summary_html"]:
            assert f'data-mark="{got["summary_mark"]}"' in page, name
            assert ('value="up" aria-pressed="true"' in page) == (got["summary_rating"] == "up"), name
        messages = re.findall(r'<div class="msg (agent|me)"[^>]*?(?:data-state="(\w+)")?>(.*?)<span class="when">', page, flags=re.S)
        assert len(messages) == len(got["thread"]), name
        for (who, state, body), message in zip(messages, got["thread"]):
            assert who == message["from"], name
            if who == "agent":
                assert body == message["text_html"], name
            else:
                assert _text(body) == message["text"] and (state == "delivered") == message["delivered"], name
        assert got["followup_held"] == ("The session held the last follow-up" in page), name


def _fields(value, key=""):
    if isinstance(value, dict):
        for name, inner in value.items():
            yield from _fields(inner, name)
    elif isinstance(value, list):
        for inner in value:
            yield from _fields(inner, key)
    else:
        yield key, value


def test_no_html_an_agent_wrote_survives_in_an_html_field(pairs):
    seen = set()
    for name, _, got in pairs:
        for key, value in _fields(got):
            if key.endswith("_html") and value:
                assert "<script" not in value, (name, key)
                if "&lt;script&gt;alert(1)&lt;/script&gt;" in value:
                    seen.add(key)
    assert seen == {"summary_html", "digest_html", "detail_html", "text_html"}


def test_the_frame_and_the_files_are_the_pages(pairs):
    framed = set()
    for name, page, got in pairs:
        tag, frame = _part(page, "<iframe ", ">"), got["frame"]
        assert bool(tag) == bool(frame), name
        if frame:
            framed.add(name)
            attributes = {key: html.unescape(value) for key, value in re.findall(r'([\w-]+)="([^"]*)"', tag)}
            assert (attributes["src"], attributes["sandbox"]) == (frame["src"], frame["sandbox"]), name
            assert json.loads(attributes.get("data-choices", "null")) == frame["choices"], name
            assert json.loads(attributes.get("data-images", "{}")) == frame["images"], name
            fail = _part(page, '<p class="frame-fail"', "</p>")
            assert [f["url"] for f in frame["files"]] == [html.unescape(u) for u in re.findall(r'href="([^"]*)"', fail)][1:], name
        loose = _part(page, '<div class="unplaced">', "</div>")
        assert bool(loose) == bool(got["files"]), name
        for file in got["files"]:
            assert f'="{html.escape(file["url"])}"' in loose and file["name"] in loose, name
    assert framed == {"framed", "player"}


def test_the_frames_address_and_sandbox_come_from_the_server(conn, http, monkeypatch):
    framed = f"/api/e/{_add(conn, html='<p data-choice=now>x</p>', control={**CHOICE, 'bridge': True})}"
    frame = _json(http, framed)["frame"]
    assert frame["src"].startswith(f"http://127.0.0.1:8798/h/{framed[7:]}?v=")
    assert frame["sandbox"] == "allow-scripts allow-popups allow-same-origin" and frame["choices"] == ["wait", "now"]
    # A frame origin that is the page's own loses its origin, as on the page.
    monkeypatch.setenv("INBOX_FRAME_ORIGIN", f"http://127.0.0.1:{http[1]}")
    assert _json(http, framed)["frame"]["sandbox"] == "allow-scripts allow-popups"
    monkeypatch.setenv("INBOX_UI_ORIGIN", "https://box.example.ts.net:8444")
    monkeypatch.setenv("INBOX_FRAME_ORIGIN", "https://box.example.ts.net:8445")
    away = _json(http, framed, Host="box.example.ts.net:8444")["frame"]
    assert away["src"].startswith("https://box.example.ts.net:8445/h/")


def test_a_shared_blocker_names_every_question_the_answer_goes_to(pairs):
    shared = {f"blocked {n}" for n in ("0080", "0081", "0083")}
    for name, page, got in pairs:
        notice = _part(page, '<div class="notice blocker">', "</div>")
        assert bool(notice) == bool(got["blocker"]) == (name in shared), name
        if notice:
            assert got["blocker"]["key"] == BLOCKER
            assert [(q["id"], q["title"], q["item"]) for q in got["blocker"]["questions"]] == [
                (i, html.unescape(t), _text(n)) for i, t, n in re.findall(r'<a href="/e/([^"?]+)[^"]*" title="([^"]*)">(.*?)</a>', notice)
            ]
            assert [q["id"] for q in got["blocker"]["questions"]] == [_of(pairs, n)["id"] for n in sorted(shared)]


def test_the_change_header_is_the_pages(conn, http, tmp_path):
    change = make_change(tmp_path)
    entry_id = _add(conn, control={"type": "approve"}, change=change.field())
    store.save_comment(conn, entry_id, path="a.py", side="new", start="5", end="6", commit=change.c2, text="Why 500?")
    page, got = _page(http, f"/e/{entry_id}"), _json(http, f"/api/e/{entry_id}")["change"]
    header = _part(page, '<section class="chg"', "</section>")
    assert _text(_part(header, '<p class="chg-branch">', "</p>")) == f"{got['branch']} → {got['target']}" == "tn/x → main"
    assert f'href="{got["item"]["url"]}"' in header and f"{got['item']['id']} · {got['item']['title']}" in header
    assert got["worktree"]["path"] in header and f'href="{got["worktree"]["open_url"]}">Open in {got["worktree"]["editor"]}' in header
    size = got["size"]
    assert size["commits"] == 2 and f"{size['commits']} commits · {size['files']} files" in header
    assert f"+{size['added']}<" in header and f"{size['removed']}</span>" in header and got["gone"] is None
    assert [(d["label"], d["text"]) for d in got["drafts"]] == [("a.py:5–6", "Why 500?")]
    assert "<code>a.py:5–6</code></a> Why 500?" in page
    # A tested commit the repository lost.
    conn.execute("""UPDATE entries SET change = change || '{"head": "%s", "worktree": "/gone"}' WHERE id = '%s'""" % ("0" * 40, entry_id))
    page, got = _page(http, f"/e/{entry_id}"), _json(http, f"/api/e/{entry_id}")["change"]
    assert got["size"] is None and got["gone"] == {"what": "commit", "name": "0000000", "repo": "demo"}
    assert "The commit <code>0000000</code> is no longer in demo" in page
    assert got["worktree"]["open_url"] is None and "(removed)" in page
    assert _json(http, f"/api/e/{_add(conn)}")["change"] is None


def test_related_entries_the_rewrite_and_the_review_are_the_pages(pairs):
    labels = set()
    for name, page, got in pairs:
        block, related = _part(page, '<section class="ontopic"', "</section>"), got["related"]
        assert bool(block) == bool(related["entries"]), name
        if block:
            labels.add(related["label"])
            assert f"<h2>{related['label']}</h2>" in block, name
        assert [(r["id"], r["title"], r["state_text"] or "", r["created"]["ago"]) for r in related["entries"]] == [
            (i, _text(t), _text(chip), ago) for i, t, chip, ago
            in re.findall(r'<a href="/e/([^"?]+)[^"]*"><b>(.*?)</b><span class="end">(.*?)<time>(.*?)</time>', block)
        ], name
        notice, rewrite = _text(_part(page, 'improve-status" role="', "</p>")).partition(">")[2], got["improve"]
        assert notice == ("" if not rewrite else f"Improving… (round {rewrite['round']})" if rewrite["status"] == "running"
                          else f"Improve failed (round {rewrite['round']}): {rewrite['error']}"), name
        assert bool(got["review"]) == ('class="review-saved"' in page) == (name == "rewrite failed"), name
    assert labels == {"On this issue", "On this topic"}


def test_reading_an_unread_report_leaves_it_unread(conn, http):
    entry_id = _add(conn, "post")
    assert _json(http, f"/api/e/{entry_id}")["state"] == "unread"
    assert store.get_entry(conn, entry_id)["state"] == "unread"
    _page(http, f"/e/{entry_id}")
    assert store.get_entry(conn, entry_id)["state"] == "read"


def test_an_old_id_and_an_unknown_one(conn, http):
    entry_id = _add(conn)
    conn.execute("INSERT INTO entry_aliases (old_id, entry_id) VALUES ('ib-old1', %s)", (entry_id,))
    assert _json(http, "/api/e/ib-old1")["id"] == entry_id
    for path, message in (("/api/e/ib-none", "no entry ib-none"), ("/api/e/%3Cb%3E", "no entry <b>"), ("/api/nope", "not found"), ("/api/e/", "not found")):
        status, headers, body = _ask(http, path)
        assert (status, headers["Content-Type"], json.loads(body)) == (404, "application/json", {"error": message}), path


# --- the feed ----------------------------------------------------------------------------------

QUERIES = [
    f"/?{view}&group={group}&sort={sort}"
    for view in ("", "kind=post", "history=1", "history=1&state=open")
    for group, sort in (("none", "needs"), ("project", "newest"), ("topic", "needs"), ("intent", "oldest"), ("tree", "updated"))
] + ["/?engine=claude", "/?state=undelivered", "/?state=archived", f"/?intent={INTENT['id']}", "/?sort=bogus&group=bogus", "/?after=bad"]


def _shown_rows(listing: str) -> list[dict]:
    rows = []
    for item in re.findall(r'<li class="item">.*?</li>', listing, flags=re.S):
        chips = re.findall(r'<span class="chip[^"]*">(?:<i></i>)?(.*?)</span>', _part(item, '<span class="chips">', "</a>"))
        rows.append({
            "id": re.search(r'<a class="row[^"]*" href="/e/([^"?]+)', item)[1],
            "title": _text(re.search(r"</span><b>(.*?)</b>|<b>(.*?)</b>", item)[0]).removeprefix("?"),
            "unread": bool(re.search(r'<a class="row unread', item)),
            "time": _part(item, "<time>", "</time>"),
            "suggested": _text(_part(item, "Suggested: <span>", "</span>")),
            "meta": _text(_part(item, "<small>", "</small>")),
            "context": html.unescape(_part(item, '<span class="ctx" title="', '"')),
            "chips": [_text(chip) for chip in chips],
            "blocks": [_text(n) for n in re.findall(r"<a [^>]*>(.*?)</a>", _part(item, '<p class="blocked"', "</p>"))],
            "session": html.unescape(_part(item, 'class="origin-pill" href="', '"')),
        })
    return rows


def _said_rows(rows: list[dict], *, by_day: bool) -> list[dict]:
    """The rows of the JSON in the words of the page."""
    # The page has no words of its own for what was pressed under a question to approve.
    pressed = {"Approve": "approve", "Request changes": "revise", "Revise": "revise"}
    out = []
    for row in rows:
        trouble, source, blocker = row["trouble"] or {}, row["source"], row["blocker"]
        chips = ["Urgent"] if row["priority"] == "urgent" else []
        if trouble.get("is") == "held":
            chips.append(f"Held until ~{trouble['until']}" if trouble["until"] else "Held")
        if trouble.get("is") == "not-delivered":
            chips.append("Not delivered")
        if blocker:
            chips.append(f"{len(blocker['questions'])} questions")
        out.append({
            "id": row["id"], "title": row["title"], "unread": row["state"] == "unread",
            "time": row["created"]["hour" if by_day else "text"], "suggested": row["suggested"] or "",
            "answer": f"You: {pressed.get(row['answer'], row['answer'])}" if row["answer"] else "",
            "context": f"{source['label']} {source['title']}".strip() if source else " › ".join(n["title"] for n in row["topic_path"]),
            "chips": chips, "blocks": [q["item"] for q in blocker["questions"]] if blocker else [],
            "session": (row["session"] or {}).get("url") or "",
        })
    return out


def test_the_feed_lists_what_the_page_lists(states, http):
    for cookie in ("", f"{SEEN}; ib_project=%2Fx%2Fdemo"):
        listed = set()
        for query in QUERIES:
            page, got = _page(http, query, Cookie=cookie), _json(http, "/api/feed" + query[1:], Cookie=cookie)
            body = page[page.index("<main>"):page.index("</main>")]
            shown, by_day = _shown_rows(body), got["divided_by"] == "day"
            flat = [row for top in got["sections"] for part in (top, *top["sections"]) for row in part["rows"]]
            said = _said_rows(flat, by_day=by_day)
            for one, other in zip(shown, said):
                meta, answer = one.pop("meta"), other.pop("answer")
                assert meta.endswith(answer) and ("You: " in meta) == bool(answer), query
            assert shown == said, query
            heads = [_text(head) for head in re.findall(r"<h[23][^>]*>(.*?)</h[23]>", body)]
            assert heads == [
                " · ".join(filter(None, (part["title"], part["project"])))
                for top in got["sections"] for part in (top, *top["sections"]) if part["title"]
            ], query
            listed |= {row["id"] for row in flat}
            # The counts on the views, what is new, and the banner.
            tabs = _part(page, '<nav class="tabs"', "</nav>")
            counts = [int(n) for n in re.findall(r'<span class="n">(\d+)</span>', tabs)]
            assert counts == [n for n in (got["counts"]["to_answer"], got["counts"]["updates"]) if n], query
            since, new = _text(_part(page, '<span class="since" role="status">', "</span></span>")), got["new_since"]
            assert since == (f"{new['count']} new since {new['hour']}" if new else ""), query
            assert bool(new) == bool(cookie), query
            assert (got["urgent"] or "") == _text(_part(page, '<p class="notice warn">', "</p>")), query
            # The picker, and the intents its filter offers.
            picker = re.findall(r'<option value="([^"]*)"( selected)?>(.*?)</option>', _part(page, '<select name="project"', "</select>"))
            assert [(p["key"], p["name"]) for p in got["projects"]] == [(html.unescape(k), _text(n)) for k, _, n in picker[1:]], query
            assert [html.unescape(k) for k, on, _ in picker if on] == [got["view"]["project"] or "all"], query
            intents = re.findall(r'<option value="([^"]+)"[^>]*>(.*?)</option>', _part(page, '<select name="intent"', "</select>"))
            assert [(i["id"], i["title"]) for i in got["intents"]] == [(k, _text(n)) for k, n in intents], query
            for key in ("sort", "group"):
                choice = _part(page, f'<select name="{key}"', "</select>")
                assert f'<option value="{got["view"][key]}" selected>' in choice, query
        # A run notice is only in Runs, and a script with no project is in no project's list.
        elsewhere = ("run", *(("from an agent", "from a script", "saved") if cookie else ()))
        assert listed == set(states.values()) - {states[name] for name in elsewhere}


@pytest.mark.parametrize("query, name", [
    ("", "to-answer"), ("?kind=ask&state=open", "to-answer"), ("?kind=post", "updates"), ("?activity=1", "runs"), ("?history=1", "done"),
])
def test_each_view_has_its_name(http, query, name):
    assert _json(http, f"/api/feed{query}")["view"]["name"] == name


def test_the_runs_view_lists_the_runs(conn, http):
    _add(conn)
    run = _add(conn, "post", title="demo/worker failed: no disk", **{"class": "activity"})
    page, got = _page(http, "/?activity=1"), _json(http, "/api/feed?activity=1")
    (day,) = got["runs"]
    (project,) = day["projects"]
    assert f"<h2>{day['title']}</h2>" in page
    assert f"<b>{project['name']}</b> <span>· 1 run · {project['failed']} failed</span>" in page and project["failed"] == 1
    assert [(run["id"], run["title"], run["failed"]) for run in project["runs"]] == [(run, "demo/worker failed: no disk", True)]
    assert "sections" not in got and got["counts"]["to_answer"] == 1


def test_no_entries_at_all(http):
    got = _json(http, "/api/feed")
    assert got["sections"] == got["projects"] == got["intents"] == [] and got["next"] is None and got["urgent"] is None
    assert got["counts"] == {"to_answer": 0, "updates": 0} and got["new_since"] is None and got["view"]["project"] is None
    assert _json(http, "/api/feed?activity=1")["runs"] == []


def test_a_project_in_the_request_narrows_that_request_alone(conn, http):
    away, _ = _add(conn, cwd="/y/away"), _add(conn, cwd="/x/demo")

    def ids(path, cookie=""):
        got = _json(http, path, Cookie=cookie)
        return got["view"]["project"], {row["id"] for part in got["sections"] for row in part["rows"]}

    key = next(p["key"] for p in _json(http, "/api/feed")["projects"] if p["name"] == "away")
    assert away in ids("/api/feed")[1] and len(ids("/api/feed")[1]) > 1
    assert ids(f"/api/feed?project={key}") == (key, {away})
    assert ids("/api/feed", f"ib_project={key}") == (key, {away})
    assert ids("/api/feed?project=all", f"ib_project={key}") == ids("/api/feed")
    # One with no entry left is all of them, as on the page.
    assert ids("/api/feed?project=/nowhere") == ids("/api/feed")


def test_show_more_goes_on_where_the_page_does(conn, http, monkeypatch):
    made = [_add(conn, title=f"Question {n}?") for n in range(5)]
    monkeypatch.setattr(web, "FEED_PAGE_SIZE", 2)
    after, pages = None, []
    while True:
        query = f"?after={after}" if after else ""
        page, got = _page(http, "/" + query), _json(http, "/api/feed" + query)
        pages.append([row["id"] for part in got["sections"] for row in part["rows"]])
        assert pages[-1] == [row["id"] for row in _shown_rows(page)]
        more = re.search(r'href="/\?after=([^"&]+)">Show more', page)
        assert (more and more[1]) == got["next"]
        after = got["next"]
        if not after:
            break
    assert [len(page) for page in pages] == [2, 2, 1] and sum(pages, []) == made


# --- what the routes refuse and never do -------------------------------------------------------


def test_the_list_beside_an_entry_reaches_it_and_what_follows(conn, http, monkeypatch):
    monkeypatch.setattr(web, "FEED_PAGE_SIZE", 2)
    made = [_add(conn, title=f"Question {n}?") for n in range(6)]

    def listed(*reach: str) -> tuple[list[str], bool]:
        feed = _json(http, "/api/feed?group=none" + "".join(f"&at={at}" for at in reach))
        return [row["id"] for section in feed["sections"] for row in section["rows"]], feed["next"] is not None

    assert listed(made[0]) == (made[:2], True)
    # The last of a page: the next one comes along, so what follows it is known.
    assert listed(made[1]) == (made[:4], True)
    # Past the first page: the list starts at it.
    assert listed(made[3]) == (made[3:6], False)
    assert listed(made[5]) == (made[5:], False)
    # Not in this view, or nowhere: the first page, as with no entry named.
    report = _add(conn, "post", title="It ran")
    assert listed(report) == listed("ib-nope") == (made[:2], True)
    # One that has left the view as he opened it: the list goes on from the one after it.
    assert listed(report, made[3]) == listed(made[3])


def test_another_origin_gets_no_leave_to_read(conn, http):
    for path, expected in (("/api/feed", 200), (f"/api/e/{_add(conn)}", 200), ("/api/e/none", 404)):
        status, headers, _ = _ask(http, path, Origin="http://other.test", Sec_Fetch_Site="cross-site")
        assert status == expected and not [name for name in headers if name.lower().startswith("access-control")], path
        assert headers["X-Content-Type-Options"] == "nosniff" and headers["Cache-Control"] == "no-store", path


@pytest.mark.parametrize("method, status", [("POST", 405), ("PUT", 501), ("DELETE", 501), ("OPTIONS", 501)])
def test_only_get_is_answered(conn, http, method, status):
    for path in ("/api/feed", f"/api/e/{_add(conn)}"):
        got, headers, body = _ask(http, path, method)
        assert got == status, path
        if method == "POST":
            assert headers["Allow"] == "GET" and json.loads(body) == {"error": "read only"}


def test_the_refusals_of_the_pages_hold_and_are_json(http, monkeypatch):
    status, _, body = _ask(http, "/api/feed", Host="evil.test")
    assert (status, json.loads(body)) == (403, {"error": "cross-site request refused"})
    monkeypatch.delenv("INBOX_ALLOW_INSECURE")
    status, _, body = _ask(http, "/api/feed", Tailscale_User_Login="someone@example.com")
    assert (status, json.loads(body)) == (403, {"error": "tailnet login required"})
    assert _ask(http, "/api/feed", Tailscale_User_Login="tjdsneto@example.com")[0] == 200


def test_a_store_that_is_down_or_not_ready_is_a_503(http, monkeypatch):
    def down():
        raise StoreError("no")
    with monkeypatch.context() as patch:
        patch.setattr(db, "connect", down)
        status, _, body = _ask(http, "/api/feed")
        assert (status, json.loads(body)) == (503, {"error": "store unreachable"})
    with monkeypatch.context() as patch:
        patch.setattr(boot, "ready", threading.Event())
        status, _, body = _ask(http, "/api/e/x")
        assert (status, json.loads(body)) == (503, {"error": "inbox is updating entry ids"})


def _everything(conn) -> dict[str, str]:
    tables = [row["tablename"] for row in conn.execute("SELECT tablename FROM pg_tables WHERE schemaname = current_schema()")]
    return {t: conn.execute(f'SELECT md5(coalesce(string_agg(t::text, chr(10) ORDER BY t::text), \'\')) AS sum FROM "{t}" t').fetchone()["sum"] for t in tables}


def test_reading_changes_nothing(states, http, conn):
    before = _everything(conn)
    assert "entries" in before and "events" in before
    paths = ["/api/feed" + query[1:] for query in QUERIES] + ["/api/feed?activity=1", "/api/feed?project=all&group=topic&sort=newest"]
    for path in paths + [f"/api/e/{entry_id}" for entry_id in states.values()]:
        _, headers, _ = _ask(http, path, Cookie=SEEN)
        assert "Set-Cookie" not in headers, path
    assert _everything(conn) == before
