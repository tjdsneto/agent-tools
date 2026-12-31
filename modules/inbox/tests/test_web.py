import html
import json
import os
import re
import subprocess
import threading
import time
from datetime import datetime, timedelta, timezone
from http.client import HTTPConnection
from pathlib import Path
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import pytest
from psycopg.types.json import Jsonb

from agent_inbox import artifacts, db, reach, serve, store, topics
from agent_inbox.validate import validate_request
from agent_inbox.web import make_server
from limits import PATIENCE

CHOICE = {"type": "choice", "options": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}]}
os.environ["INBOX_ALLOW_INSECURE"] = "1"


@pytest.fixture
def http(conn):
    server = make_server("127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address
    yield host, port
    server.shutdown()
    server.server_close()


def _get(http, path, headers=None):
    conn = HTTPConnection(http[0], http[1], timeout=PATIENCE)
    conn.request("GET", path, headers=headers or {})
    resp = conn.getresponse()
    return resp.status, resp.read().decode()


def _post(http, path, body, headers=None):
    conn = HTTPConnection(http[0], http[1], timeout=PATIENCE)
    conn.request(
        "POST", path, body=body,
        headers={"Content-Type": "application/x-www-form-urlencoded", **(headers or {})},
    )
    resp = conn.getresponse()
    return resp.status, resp.getheader("Location"), resp.read().decode()


@pytest.mark.parametrize("page", ["/", "/entry", "/topics"])
def test_inbox_pages_link_local_icons(conn, http, page):
    if page == "/entry":
        entry = _open_ask(conn)
        page = f"/e/{entry['id']}"
    status, body = _get(http, page)
    assert status == 200
    assert '<link rel="icon" type="image/svg+xml" href="/favicon.svg">' in body
    assert '<link rel="apple-touch-icon" href="/apple-touch-icon.png">' in body


@pytest.mark.parametrize(("path", "media_type", "signature"), [
    ("/favicon.svg", "image/svg+xml", b"<svg"),
    ("/favicon.ico", "image/x-icon", b"\x00\x00\x01\x00"),
    ("/apple-touch-icon.png", "image/png", b"\x89PNG\r\n\x1a\n"),
])
def test_inbox_serves_icon(http, path, media_type, signature):
    client = HTTPConnection(*http, timeout=PATIENCE)
    try:
        client.request("GET", path)
        response = client.getresponse()
        assert response.status == 200
        assert response.getheader("Content-Type") == media_type
        assert response.read().startswith(signature)
    finally:
        client.close()


def test_to_answer_and_updates_separate_questions_from_reports(conn, http):
    q = store.create_entry(conn, "ask", validate_request({"title": "Q", "control": CHOICE}, "ask"), engine="claude", session_id="s-1")
    info = store.create_entry(conn, "post", validate_request({"title": "I"}, "post"), script="cron")
    old = store.create_entry(conn, "post", validate_request({"title": "Old"}, "post"), script="cron")
    store.archive(conn, old["id"])
    status, body = _get(http, "/")
    assert status == 200
    assert q["id"] in body and info["id"] not in body and old["id"] not in body
    _, updates = _get(http, "/?kind=post")
    assert info["id"] in updates and q["id"] not in updates and old["id"] not in updates
    # Live reload, except once a field was touched: then the page offers it.
    assert "if (dirty ||" in body and "location.reload()" in body
    # Leaving the page stops the stream, so a read mark cannot cancel the navigation.
    assert 'addEventListener("beforeunload", () => { leaving = true; es.close(); })' in body


def test_entry_layers(conn, http):
    e = store.create_entry(
        conn, "ask",
        validate_request({"title": "Which split?", "summary": "because", "html": "<p>diagram</p>", "control": CHOICE}, "ask"),
        engine="claude", session_id="s-1",
    )
    status, body = _get(http, f"/e/{e['id']}")
    assert status == 200
    assert "Which split?" in body and "because" in body
    # Its own origin, the frame origin: Claude's browser pane blocks a frame with none (0186).
    assert 'sandbox="allow-scripts allow-popups allow-same-origin"' in body
    assert "allow-forms" not in body and "allow-top-navigation" not in body
    assert f"http://127.0.0.1:8798/h/{e['id']}" in body
    # The picture is part of the question: open, above the answer (0191).
    assert body.index('<div class="frame">') < body.index("<legend>Your answer</legend>")
    assert "<p>Answer below.</p>" in body and "Reference only" not in body and "Background" not in body


def test_a_foreign_tailscale_login_is_forbidden(conn, http, monkeypatch):
    monkeypatch.delenv("INBOX_ALLOW_INSECURE", raising=False)
    assert _get(http, "/")[0] == 200
    assert _get(http, "/", {"Tailscale-User-Login": "tjdsneto@example.com"})[0] == 200
    assert _get(http, "/", {"Tailscale-User-Login": "someone@example.com"})[0] == 403


def test_answer_posts_and_a_second_answer_conflicts(conn, http):
    e = store.create_entry(conn, "ask", validate_request({"title": "Q", "control": CHOICE}, "ask"), engine="claude", session_id="s-1")
    status, location, _ = _post(http, f"/e/{e['id']}/answer", "value=b&via=web")
    assert status == 303
    # No next in the form: Finish, back to the inbox.
    assert location == "/"
    assert store.get_entry(conn, e["id"])["state"] == "answered"
    status, _, body = _post(http, f"/e/{e['id']}/answer", "value=a&via=web")
    assert status == 409
    assert "already answered" in body


def test_opening_info_marks_it_read(conn, http):
    info = store.create_entry(conn, "post", validate_request({"title": "note"}, "post"), script="cron")
    status, _ = _get(http, f"/e/{info['id']}")
    assert status == 200
    assert store.get_entry(conn, info["id"])["state"] == "read"


def test_dismiss_hides_an_undelivered_question(conn, http):
    e = store.create_entry(conn, "ask", validate_request({"title": "stuck", "control": CHOICE}, "ask"), engine="claude", session_id="s-1")
    conn.execute("UPDATE entries SET state = 'undelivered' WHERE id = %s", (e["id"],))
    status, location, _ = _post(http, "/batch", f"action=dismiss&id={e['id']}")
    assert status == 303
    assert location == "/"
    assert store.get_entry(conn, e["id"])["delivery"]["dismissed"] is True
    assert store.get_entry(conn, e["id"])["state"] == "undelivered"
    _, body = _get(http, "/")
    assert "stuck" not in body


def _open_ask(conn):
    req = validate_request({"title": "Q", "control": CHOICE}, "ask")
    return store.create_entry(conn, "ask", req, engine="claude", session_id="s-1")


@pytest.mark.parametrize("headers", [
    {"Origin": "http://evil.example"},
    {"Origin": "null"},
    {"Sec-Fetch-Site": "cross-site"},
    {"Sec-Fetch-Site": "same-site"},
])
def test_a_post_from_another_site_is_refused(conn, http, headers):
    e = _open_ask(conn)
    status, _, _ = _post(http, f"/e/{e['id']}/answer", "value=b", headers)
    assert status == 403
    assert store.get_entry(conn, e["id"])["state"] == "open"


def test_a_post_from_the_ui_origin_is_accepted(conn, http):
    e = _open_ask(conn)
    origin = f"http://127.0.0.1:{http[1]}"
    status, _, _ = _post(http, f"/e/{e['id']}/answer", "value=b", {"Origin": origin, "Sec-Fetch-Site": "same-origin"})
    assert status == 303


def test_the_configured_tailnet_origin_is_accepted(conn, http, monkeypatch):
    monkeypatch.setenv("INBOX_UI_ORIGIN", "https://box.example.ts.net:8444")
    e = _open_ask(conn)
    status, _, _ = _post(
        http, f"/e/{e['id']}/answer", "value=b",
        {"Origin": "https://box.example.ts.net:8444", "Host": "box.example.ts.net:8444"},
    )
    assert status == 303


def test_a_frame_on_the_pages_own_origin_keeps_no_origin(conn, http, monkeypatch):
    """With scripts allowed, a frame on the inbox page's own origin could lift its sandbox and act as
    the inbox. A misconfigured frame origin that is the page's own keeps the frame opaque."""
    req = validate_request({"title": "Q", "html": "<p>diagram</p>", "control": CHOICE}, "ask")
    e = store.create_entry(conn, "ask", req, engine="claude", session_id="s-1")
    monkeypatch.setenv("INBOX_FRAME_ORIGIN", f"http://127.0.0.1:{http[1]}")
    status, body = _get(http, f"/e/{e['id']}")
    assert status == 200
    assert f'src="http://127.0.0.1:{http[1]}/h/{e["id"]}' in body
    assert 'sandbox="allow-scripts allow-popups"' in body
    assert "allow-same-origin" not in body
    monkeypatch.setenv("INBOX_FRAME_ORIGIN", "http://127.0.0.1:8798")
    assert 'sandbox="allow-scripts allow-popups allow-same-origin"' in _get(http, f"/e/{e['id']}")[1]


@pytest.mark.parametrize("frame, page_host, ui, same_origin", [
    ("http://127.0.0.1:8798", None, "", True),
    ("https://box.example.ts.net:8445", "box.example.ts.net:8444", "", True),
    ("https://box.example.ts.net:8444", "box.example.ts.net:8444", "", False),
    ("https://BOX.example.ts.net:8444", "box.example.ts.net:8444", "", False),
    # A Host without a port is the page's default port: 443 or 80.
    ("https://box.example.ts.net", "box.example.ts.net", "", False),
    ("https://box.example.ts.net:8445", "box.example.ts.net", "", True),
    ("https://frame.home", "inbox.home", "", True),
    ("https://inbox.home", None, "", False),
    ("https://inbox-frame.localhost", "inbox.localhost", "", True),
    ("https://inbox.localhost", None, "", False),
    ("http://localhost:8797", None, "", False),
    ("https://box.example.ts.net:8444", None, "https://box.example.ts.net:8444", False),
    ("https://box.example.ts.net:8445", None, "https://box.example.ts.net:8444", True),
])
def test_frame_sandbox_never_gives_the_frame_the_pages_origin(frame, page_host, ui, same_origin, monkeypatch):
    from agent_inbox.web import _frame_sandbox

    monkeypatch.setenv("INBOX_UI_ORIGIN", ui)
    monkeypatch.delenv("INBOX_HTTP_PORT", raising=False)
    flags = _frame_sandbox(frame, page_host)
    assert flags == "allow-scripts allow-popups" + (" allow-same-origin" if same_origin else "")


@pytest.mark.parametrize("host, configured, port, expected", [
    # A page on this machine gets its frame from this machine: the Claude pane blocks every request
    # a page on the tailnet host makes.
    ("127.0.0.1:8797", "https://box.example.ts.net:8445", None, "http://127.0.0.1:8798"),
    ("localhost:8797", "https://box.example.ts.net:8445", None, "http://127.0.0.1:8798"),
    ("LOCALHOST:8797", "", None, "http://127.0.0.1:8798"),
    ("127.0.0.1:8797", "https://box.example.ts.net:8445", "9100", "http://127.0.0.1:9100"),
    ("127.0.0.1:8797", "https://box.example.ts.net:8445,http://localhost:7000", None, "http://localhost:7000"),
    # Anywhere else, as before.
    ("box.example.ts.net:8444", "https://box.example.ts.net:8445", None, "https://box.example.ts.net:8445"),
    ("box.example.ts.net:8444", "", None, "https://box.example.ts.net:8445"),
    (None, "https://box.example.ts.net:8445", None, "https://box.example.ts.net:8445"),
    (None, "", None, "http://127.0.0.1:8798"),
    ("inbox.home", "https://box.example.ts.net:8445", None, "https://frame.home"),
    # The loopback twin of inbox.home: its frame stays on a loopback name too.
    ("inbox.localhost", "https://box.example.ts.net:8445", None, "https://inbox-frame.localhost"),
    ("INBOX.localhost:443", "", None, "https://inbox-frame.localhost"),
])
def test_the_frame_comes_from_the_machine_the_page_was_opened_on(host, configured, port, expected, monkeypatch):
    from agent_inbox.web import _frame_origin

    monkeypatch.setenv("INBOX_FRAME_ORIGIN", configured)
    monkeypatch.delenv("INBOX_FRAME_HOME_ORIGIN", raising=False)
    monkeypatch.delenv("INBOX_FRAME_LOCALHOST_ORIGIN", raising=False)
    if port:
        monkeypatch.setenv("INBOX_FRAME_PORT", port)
    else:
        monkeypatch.delenv("INBOX_FRAME_PORT", raising=False)
    assert _frame_origin(host) == expected


def test_a_local_page_frames_from_this_machine_and_a_tailnet_page_from_the_tailnet(conn, http, monkeypatch):
    monkeypatch.setenv("INBOX_FRAME_ORIGIN", "https://box.example.ts.net:8445")
    monkeypatch.setenv("INBOX_UI_ORIGIN", "https://box.example.ts.net:8444")
    monkeypatch.delenv("INBOX_FRAME_PORT", raising=False)
    req = validate_request({"title": "Q", "html": "<p>diagram</p>", "control": CHOICE}, "ask")
    e = store.create_entry(conn, "ask", req, engine="claude", session_id="s-1")
    _, local = _get(http, f"/e/{e['id']}")
    assert f'src="http://127.0.0.1:8798/h/{e["id"]}?v=' in local
    _, tailnet = _get(http, f"/e/{e['id']}", {"Host": "box.example.ts.net:8444"})
    assert f'src="https://box.example.ts.net:8445/h/{e["id"]}?v=' in tailnet
    assert "http://127.0.0.1:8798" not in tailnet


def test_a_rebound_host_is_refused(conn, http):
    assert _get(http, "/", {"Host": f"evil.example:{http[1]}"})[0] == 403


def test_the_localhost_twin_is_the_inboxs_own_name(conn, http, monkeypatch):
    monkeypatch.delenv("INBOX_FRAME_LOCALHOST_ORIGIN", raising=False)
    req = validate_request({"title": "Q", "html": "<p>diagram</p>", "control": CHOICE}, "ask")
    e = store.create_entry(conn, "ask", req, engine="claude", session_id="s-1")
    status, body = _get(http, f"/e/{e['id']}", {"Host": "inbox.localhost"})
    assert status == 200
    assert f'src="https://inbox-frame.localhost/h/{e["id"]}?v=' in body
    assert 'sandbox="allow-scripts allow-popups allow-same-origin"' in body
    status, _, _ = _post(
        http, f"/e/{e['id']}/answer", "value=b",
        {"Host": "inbox.localhost", "Origin": "https://inbox.localhost", "Sec-Fetch-Site": "same-origin"},
    )
    assert status == 303
    assert store.get_entry(conn, e["id"])["answer"]["value"] == "b"


def test_the_localhost_frame_origin_can_be_configured(monkeypatch):
    from agent_inbox.web import _frame_origin

    monkeypatch.setenv("INBOX_FRAME_LOCALHOST_ORIGIN", "https://pictures.localhost/")
    assert _frame_origin("inbox.localhost") == "https://pictures.localhost"


def test_the_form_cannot_choose_its_surface(conn, http):
    e = _open_ask(conn)
    _post(http, f"/e/{e['id']}/answer", "value=b&via=telegram")
    assert store.get_entry(conn, e["id"])["answer"]["via"] == "web"


def test_more_info_and_simplify_ask_the_session_to_update_the_entry(conn, http):
    e = store.create_entry(conn, "ask", validate_request({"title": "Q", "control": CHOICE}, "ask"), engine="claude", session_id="s-1")
    _, body = _get(http, f"/e/{e['id']}")
    assert f'formaction="/e/{e["id"]}/followup"' in body
    assert ">More info</button>" in body and ">Simplify</button>" in body
    status, _, _ = _post(http, f"/e/{e['id']}/followup", "clarify=more")
    assert status == 303
    text = store.get_entry(conn, e["id"])["thread"][0]["text"]
    assert store.get_entry(conn, e["id"])["state"] == "open"
    assert e["id"] in text and "agt inbox update" in text and "missing material" in text
    status, _, _ = _post(http, f"/e/{e['id']}/followup", "clarify=simpler")
    assert status == 303
    simpler = store.get_entry(conn, e["id"])["thread"][1]["text"]
    assert "one read" in simpler and "agt inbox update" in simpler
    status, _, page = _post(http, f"/e/{e['id']}/followup", "clarify=nope")
    assert status == 400 and "clarify must be more or simpler" in page


def test_ana_question_followups_stay_in_the_thread_for_the_agent(conn, http, monkeypatch):
    req = validate_request({"title": "Which split?", "control": CHOICE}, "ask")
    entry = store.create_entry(
        conn, "ask", {**req, "topic": "tp-fixture"}, script="autopilot", asker_identity={"agent": "worker", "item": "0110"},
    )
    url = f"/e/{entry['id']}"
    status, page = _get(http, url)
    assert status == 200
    assert ">More info</button>" in page and ">Simplify</button>" in page
    assert "data-open-follow>Ask follow up</button>" in page
    dialog = page[page.index('<dialog class="review follow-dialog">'):]
    assert "worker answers on its next run. The question stays open." in dialog[:dialog.index("</dialog>")]

    for form in ("clarify=more", "clarify=simpler", "text=Could+you+show+an+example?"):
        assert _post(http, f"{url}/followup", form)[:2] == (303, url)

    dispatches = []
    monkeypatch.setattr(serve, "dispatch_entry", lambda *args: dispatches.append(args))
    serve.sweep(conn)
    assert dispatches == []
    saved = store.get_entry(conn, entry["id"])
    assert saved["state"] == "open" and saved["delivery"] == {}
    assert [event["type"] for event in saved["thread"]] == ["followup"] * 3
    _, page = _get(http, url)
    assert "Could you show an example?" in page
    assert "held by the session" not in page
    assert "Unreachable" not in page


@pytest.mark.parametrize("identity", [None, {"agent": "worker"}, {"item": "0110"}])
def test_script_question_needs_both_ana_identity_fields_for_followup_controls(conn, http, identity):
    req = validate_request({"title": "Which split?", "control": CHOICE}, "ask")
    entry = store.create_entry(conn, "ask", {**req, "topic": "tp-fixture"}, script="autopilot", asker_identity=identity)
    page = _main(_get(http, f"/e/{entry['id']}")[1])
    assert ">More info</button>" not in page and ">Simplify</button>" not in page
    assert "Ask follow up" not in page and "data-open-follow>" not in page
    assert "answers on its next run" not in page


def test_clarify_buttons_need_a_session_and_stay_available_while_held(conn, http):
    scripted = store.create_entry(conn, "ask", validate_request({"title": "Q", "control": CHOICE, "topic": "tp-fixture"}, "ask"), script="cron")
    _, body = _get(http, f"/e/{scripted['id']}")
    assert "More info" not in body
    held = store.create_entry(conn, "ask", validate_request({"title": "Held", "control": CHOICE}, "ask"), engine="claude", session_id="s-1")
    conn.execute(
        """UPDATE entries SET delivery = delivery || '{"reachability": "held", "reachable_at": "2026-11-24T02:10:00"}' WHERE id = %s""",
        (held["id"],),
    )
    _, body = _get(http, f"/e/{held['id']}")
    assert "<fieldset disabled>" in body and ">More info</button>" in body
    assert body.index("</fieldset>") < body.index(">More info</button>")


def test_answer_and_followup_buttons_can_show_progress(conn, http):
    e = store.create_entry(conn, "ask", validate_request({"title": "Q", "control": CHOICE}, "ask"), engine="claude", session_id="s-1")
    _, body = _get(http, f"/e/{e['id']}")
    assert ".btn.busy" in body and "Sending…" in body
    assert "form.dataset.sending" in body
    assert body.index('type="submit">Send answer') < body.index("Sending…")


def test_entry_page_fits_a_phone_and_puts_the_comment_before_submit(conn, http):
    opts = [{"id": "a", "label": "A", "description": "the safe one", "default": True}, {"id": "b", "label": "B"}]
    req = validate_request({"title": "Q", "detail": "x" * 300, "control": {"type": "choice", "options": opts}}, "ask")
    e = store.create_entry(conn, "ask", req, engine="claude", session_id="s-1")
    _, body = _get(http, f"/e/{e['id']}")
    assert "white-space: pre-wrap" in body
    assert body.index('name="comment"') < body.index('type="submit">Send answer')
    assert 'value="a" checked' in body and "the safe one" in body


def test_a_held_question_shows_when_and_cannot_be_answered(conn, http):
    e = store.create_entry(conn, "ask", validate_request({"title": "Q", "control": CHOICE}, "ask"), engine="claude", session_id="s-1")
    conn.execute(
        """UPDATE entries SET delivery = delivery || '{"reachability": "held", "reachable_at": "2026-11-24T02:10:00"}' WHERE id = %s""",
        (e["id"],),
    )
    _, body = _get(http, f"/e/{e['id']}")
    assert "Held, answerable at ~02:10" in body
    assert "out of tokens" in body
    assert "<fieldset disabled>" in body
    _, feed = _get(http, "/")
    assert "Held until ~02:10" in feed


def _row_anchor(body: str, entry_id: str) -> str:
    match = re.search(rf'<a class="row[^"]*" href="/e/{re.escape(entry_id)}(?:\?[^"]*)?"[^>]*>(.*?)</a>', body, re.S)
    assert match, entry_id
    return match.group(1)


def test_row_shows_about_line_title_and_suggested_option(conn, http):
    options = [
        {"id": "a", "label": "Provide a zero-spend CLI setup", "recommended": True},
        {"id": "b", "label": "Defer the live matrix"},
    ]
    source = {
        "kind": "ana-issue", "project": "agent-tools", "id": "0079",
        "title": "Cursor resume experiment matrix",
    }
    request = validate_request({
        "title": "Can you set up a free Cursor CLI login so the resume experiment can run?",
        "control": {"type": "choice", "options": options},
        "source": source,
    }, "ask")
    asked = store.create_entry(conn, "ask", request, engine="claude", session_id="s-1", cwd="/x/agent-tools")
    plain = store.create_entry(
        conn, "ask", validate_request({"title": "A plain question", "control": CHOICE}, "ask"),
        engine="claude", session_id="s-2", cwd="/x/agent-tools",
    )
    _, feed = _get(http, "/")
    row = _row_anchor(feed, asked["id"])
    assert 'class="ctx" title="agent-tools · 0079 Cursor resume experiment matrix"' in row
    assert '<span class="ctx-id">agent-tools · 0079</span>' in row
    assert '<span class="ctx-title">&nbsp;Cursor resume experiment matrix</span>' in row
    assert "<b>Can you set up a free Cursor CLI login so the resume experiment can run?</b>" in row
    assert '<span class="sg">Suggested: <span>Provide a zero-spend CLI setup</span></span>' in row
    assert 'class="row has-ctx has-sg"' in feed
    # The title clamps to two lines at every width, not only on a phone.
    assert "-webkit-line-clamp: 2" in feed and "-webkit-box-orient: vertical" in feed
    # A row with no recommended option has no suggested line.
    plain_row = _row_anchor(feed, plain["id"])
    assert 'class="sg"' not in plain_row and "Suggested:" not in plain_row


def test_rows_show_only_exception_chips_and_no_deliver_section(conn, http):
    def ask(title, **kwargs):
        return store.create_entry(
            conn, "ask", validate_request({"title": title, "control": CHOICE}, "ask"),
            engine="claude", session_id=f"s-{title.lower().replace(' ', '-')}", cwd="/x/agent-tools", **kwargs,
        )

    normal = ask("Normal")
    resumable = ask("Waiting question")
    unreachable = ask("Gone question")
    held = ask("Held question")
    urgent = store.create_entry(
        conn, "ask",
        validate_request({"title": "Burning question", "control": CHOICE, "priority": "urgent"}, "ask"),
        engine="claude", session_id="s-urgent", cwd="/x/agent-tools",
    )
    for entry, reachability in ((resumable, "resumable"), (unreachable, "unreachable")):
        conn.execute(
            "UPDATE entries SET delivery = %s WHERE id = %s",
            (Jsonb({"reachability": reachability}), entry["id"]),
        )
    conn.execute(
        """UPDATE entries SET delivery = delivery || '{"reachability": "held", "reachable_at": "2026-11-24T02:10:00"}'
           WHERE id = %s""",
        (held["id"],),
    )
    undelivered = ask("Not landed")
    store.answer(conn, undelivered["id"], "a", via="web")
    conn.execute("UPDATE entries SET state = 'undelivered' WHERE id = %s", (undelivered["id"],))
    _, feed = _get(http, "/")
    for entry in (normal, resumable, unreachable):
        assert '<span class="chips"></span>' in _row_anchor(feed, entry["id"])
    assert '<span class="chip amber"><i></i>Held until ~02:10</span>' in _row_anchor(feed, held["id"])
    assert '<span class="chip red"><i></i>Not delivered</span>' in _row_anchor(feed, undelivered["id"])
    assert '<span class="chip red">Urgent</span>' in _row_anchor(feed, urgent["id"])
    for gone in ("Needs answer", "Resumable", "Unreachable", "Can't deliver yet"):
        assert gone not in feed


def test_row_omits_entry_id_and_engine_but_entry_page_keeps_them(conn, http):
    entry = store.create_entry(
        conn, "ask", validate_request({"title": "Which split?", "control": CHOICE}, "ask"),
        engine="claude", session_id="s-1", cwd="/x/agent-tools",
    )
    _, feed = _get(http, "/")
    row = _row_anchor(feed, entry["id"])
    assert entry["id"] not in row
    assert "claude" not in row
    assert 'class="rid"' not in row and '<span class="id">' not in row
    _, page = _get(http, f"/e/{entry['id']}")
    assert f'<span class="id">{entry["id"]}</span>' in page
    assert '<div class="entry-origin">' in page and "<span>claude</span>" in page


def test_projects_sharing_an_initial_get_two_letter_avatars(conn, http):
    asks = {}
    for name in ("ana", "agent-tools", "obra"):
        asks[name] = store.create_entry(
            conn, "ask", validate_request({"title": f"Question from {name}", "control": CHOICE}, "ask"),
            engine="claude", session_id=f"s-{name}", cwd=f"/x/{name}",
        )
    _, feed = _get(http, "/")
    assert 'role="img" aria-label="Question">An<i class="kb q">' in _row_anchor(feed, asks["ana"]["id"])
    assert 'role="img" aria-label="Question">Ag<i class="kb q">' in _row_anchor(feed, asks["agent-tools"]["id"])
    assert 'role="img" aria-label="Question">O<i class="kb q">' in _row_anchor(feed, asks["obra"]["id"])
    _, page = _get(http, f"/e/{asks['ana']['id']}")
    assert '<span class="av av' in page and ' sm" aria-hidden="true">An</span>' in page


def test_avatar_initials_know_a_source_project_outside_the_store_projects(conn, http):
    # Only agent-tools has entries of its own; the question's source is ana, which shares the A.
    sourced = store.create_entry(
        conn, "ask",
        validate_request({
            "title": "Question about an ana issue", "control": CHOICE,
            "source": {"kind": "ana-issue", "project": "ana", "id": "0001", "title": "An ana issue"},
        }, "ask"),
        engine="claude", session_id="s-ana", cwd="/x/agent-tools",
    )
    plain = store.create_entry(
        conn, "ask", validate_request({"title": "Question from tools", "control": CHOICE}, "ask"),
        engine="claude", session_id="s-tools", cwd="/x/agent-tools",
    )
    _, feed = _get(http, "/")
    assert 'role="img" aria-label="Question">An<i class="kb q">' in _row_anchor(feed, sourced["id"])
    assert 'role="img" aria-label="Question">Ag<i class="kb q">' in _row_anchor(feed, plain["id"])
    # The entry page's own avatar follows the same map.
    _, page = _get(http, f"/e/{sourced['id']}")
    assert ' sm" aria-hidden="true">An</span>' in page


def test_avatar_uses_registry_icon_when_present(conn, http, tmp_path, monkeypatch):
    from agent_projects.store import add_project, save

    reg = tmp_path / "registry.json"
    monkeypatch.setenv("AGT_PROJECTS_STORE", str(reg))
    data = {"version": 1, "projects": []}
    add_project(
        data, name="agent-tools", code="at",
        roots=["/x/agent-tools"], icon="🧰",
    )
    save(data)
    with_icon = store.create_entry(
        conn, "ask", validate_request({"title": "Has registry icon", "control": CHOICE}, "ask"),
        engine="claude", session_id="s-icon", cwd="/x/agent-tools",
    )
    no_icon = store.create_entry(
        conn, "ask", validate_request({"title": "Initials only", "control": CHOICE}, "ask"),
        engine="claude", session_id="s-plain", cwd="/x/other-project",
    )
    _, feed = _get(http, "/")
    assert 'class="av emoji"' in _row_anchor(feed, with_icon["id"])
    assert "🧰" in _row_anchor(feed, with_icon["id"])
    assert "🧰" not in _row_anchor(feed, no_icon["id"])
    assert ">O<" in _row_anchor(feed, no_icon["id"]) or ">Ot<" in _row_anchor(feed, no_icon["id"])

def test_updates_rows_keep_a_file_source_off_the_about_line(conn, http):
    post = store.create_entry(
        conn, "post", validate_request({"title": "Worker finished", "summary": "Done."}, "post"),
        script="cron", cwd="/x/agent-tools",
    )
    path = "/Users/tjdsneto/projects/agent-tools/.ana/issues/0104-inbox-row-anatomy.md"
    conn.execute(
        "UPDATE entries SET source = %s::jsonb WHERE id = %s",
        (Jsonb({"kind": "file", "project": "agent-tools", "id": path, "title": ""}), post["id"]),
    )
    status, updates = _get(http, "/?kind=post")
    assert status == 200
    row = _row_anchor(updates, post["id"])
    assert path not in row and "/Users/" not in row and 'class="ctx' not in row
    assert "<small>agent-tools</small>" in row
    tag = re.search(rf'<a class="[^"]*" href="/e/{re.escape(post["id"])}[^"]*"', updates).group(0)
    assert 'class="row unread"' in tag and "has-ctx" not in tag
    # A post with a canonical source also keeps the source line off its row.
    sourced = store.create_entry(
        conn, "post",
        validate_request({
            "title": "A report about an issue", "summary": "Done.",
            "source": {"kind": "ana-issue", "project": "agent-tools", "id": "0099", "title": "Question source"},
        }, "post"),
        script="cron", cwd="/x/agent-tools",
    )
    _, updates = _get(http, "/?kind=post")
    post_row = _row_anchor(updates, sourced["id"])
    assert "Question source" not in post_row and 'class="ctx' not in post_row
    assert "<small>agent-tools</small>" in post_row


def test_a_resumable_question_can_be_answered(conn, http):
    e = store.create_entry(conn, "ask", validate_request({"title": "Q", "control": CHOICE}, "ask"), engine="claude", session_id="s-1")
    conn.execute("""UPDATE entries SET delivery = delivery || '{"reachability": "resumable"}' WHERE id = %s""", (e["id"],))
    _, body = _get(http, f"/e/{e['id']}")
    assert "Resumable" not in body
    assert "<fieldset>" in body


def test_summary_and_detail_render_markdown_without_raw_html(conn, http):
    detail = "## Why\n\n- **fast**\n- `agt inbox`\n\n[docs](https://example.com) [bad](javascript:alert(1))\n\n<script>alert(1)</script>"
    e = store.create_entry(conn, "post", validate_request({"title": "I", "summary": "Run **done**", "detail": detail}, "post"), script="cron")
    _, body = _get(http, f"/e/{e['id']}")
    assert "Run <strong>done</strong>" in body
    assert "<h2>Why</h2>" in body and "<li><strong>fast</strong></li>" in body and "<code>agt inbox</code>" in body
    assert '<a href="https://example.com">docs</a>' in body
    assert 'href="javascript:' not in body
    assert "<script>alert(1)</script>" not in body and "&lt;script&gt;alert(1)&lt;/script&gt;" in body


def test_answer_card_shows_one_tick_when_sent_and_two_when_delivered(conn, http):
    e = store.create_entry(conn, "ask", validate_request({"title": "Q", "control": CHOICE}, "ask"), engine="claude", session_id="s-1")
    conn.execute(
        """UPDATE entries SET state = 'answered', answer = '{"value": "a", "via": "telegram", "at": "2026-11-24T10:00:00-03:00"}' WHERE id = %s""",
        (e["id"],),
    )
    _, body = _get(http, f"/e/{e['id']}")
    assert 'data-state="sent"' in body and 'aria-label="Sent"' in body and 'class="t2"' not in body
    assert "From Telegram" in body
    conn.execute("UPDATE entries SET state = 'delivered' WHERE id = %s", (e["id"],))
    _, body = _get(http, f"/e/{e['id']}")
    assert 'data-state="delivered"' in body and 'aria-label="Delivered"' in body and 'class="t2"' in body


def test_follow_up_bubbles_tick_by_delivered_seq(conn, http):
    e = store.create_entry(conn, "ask", validate_request({"title": "Q", "control": CHOICE}, "ask"), engine="claude", session_id="s-1")
    first = store.add_followup(conn, e["id"], "one", via="web")
    store.add_followup(conn, e["id"], "two", via="web")
    seq = first.get("seq") or store.get_entry(conn, e["id"])["thread"][0]["seq"]
    conn.execute("UPDATE entries SET delivery = delivery || jsonb_build_object('delivered_seq', %s::int) WHERE id = %s", (seq, e["id"]))
    _, body = _get(http, f"/e/{e['id']}")
    assert body.count('class="msg me"') == 2
    assert body.count('aria-label="Delivered"') == 1 and body.count('aria-label="Sent"') == 1


def test_a_given_up_follow_up_never_shows_delivered(conn, http):
    e = store.create_entry(conn, "ask", validate_request({"title": "Q", "control": CHOICE}, "ask"), engine="claude", session_id="s-1")
    first = store.add_followup(conn, e["id"], "one", via="web")["seq"]
    second = store.add_followup(conn, e["id"], "two", via="web")["seq"]
    delivery = {"delivered_seq": second, "failed_seqs": [first]}
    conn.execute("UPDATE entries SET delivery = %s WHERE id = %s", (Jsonb(delivery), e["id"]))
    _, body = _get(http, f"/e/{e['id']}")
    assert body.count('aria-label="Delivered"') == 1 and body.count('aria-label="Sent"') == 1


def test_entry_page_lists_the_feed_beside_it_and_marks_the_current_one(conn, http):
    a = store.create_entry(conn, "ask", validate_request({"title": "First", "control": CHOICE}, "ask"), engine="claude", session_id="s-1")
    b = store.create_entry(conn, "ask", validate_request({"title": "Second", "control": CHOICE}, "ask"), engine="claude", session_id="s-2")
    _, body = _get(http, f"/e/{b['id']}")
    assert '<body class="entry split" data-entry="' in body and 'id="inbox-pane"' in body
    assert 'class="pane-toggle"' in body and 'aria-controls="inbox-pane"' in body
    assert 'class="pane-resize"' in body
    assert 'class="pane-scrim"' in body
    assert f'href="/e/{b["id"]}" aria-current="page"' in body
    assert f'href="/e/{a["id"]}">' in body
    # The pane is navigation only: batch checkboxes stay on the feed.
    pane = body[body.index('id="inbox-pane"'):body.index("<main>")]
    assert 'type="checkbox"' not in pane
    # View pills and filters sit in the top bar, not the pane, and keep him on this entry (Topics still leaves).
    assert 'aria-label="Views"' not in pane
    bar = body[body.index('<header class="bar">'):body.index("</header>")]
    assert 'aria-label="Views"' in bar and 'class="filt"' in bar
    assert f'href="/e/{b["id"]}" aria-current="page" aria-label="To answer, 2 questions">To answer <span class="n">2</span></a>' in bar
    assert f'href="/e/{b["id"]}?kind=post">Updates</a>' in bar
    assert f'href="/e/{b["id"]}?history=1">Done</a>' in bar
    assert 'href="/topics"' not in bar
    # The filter panel narrows the list beside this entry, so it stays here; Group by only shapes the feed.
    assert f'<form method="get" action="/e/{b["id"]}">' in bar
    assert 'name="sort"' in bar and 'name="group"' not in bar


def test_entry_pane_pills_narrow_the_list_on_this_entry(conn, http):
    ask = store.create_entry(conn, "ask", validate_request({"title": "A question", "control": CHOICE}, "ask"), engine="claude", session_id="s-1")
    post = store.create_entry(conn, "post", validate_request({"title": "A report"}, "post"), script="cron")
    _, body = _get(http, f"/e/{ask['id']}?kind=post")
    bar = body[body.index('<header class="bar">'):body.index("</header>")]
    assert f'href="/e/{ask["id"]}?kind=post" aria-current="page" aria-label="Updates, 1 unread">Updates <span class="n">1</span></a>' in bar
    pane = body[body.index('class="pane"'):body.index("<main>")]
    assert post["id"] in pane
    # The open entry stays in the pane even when the filter would drop it, and its rows keep the view.
    assert f'href="/e/{ask["id"]}?kind=post" aria-current="page"' in pane
    assert f'href="/e/{post["id"]}?kind=post"' in pane


def test_answered_questions_leave_the_default_view_for_history(conn, http):
    done = store.create_entry(conn, "ask", validate_request({"title": "Done one", "control": CHOICE}, "ask"), engine="claude", session_id="s-1")
    sent = store.create_entry(conn, "ask", validate_request({"title": "Sent one", "control": CHOICE}, "ask"), engine="claude", session_id="s-2")
    waiting = store.create_entry(conn, "ask", validate_request({"title": "Waiting one", "control": CHOICE}, "ask"), engine="claude", session_id="s-3")
    conn.execute("""UPDATE entries SET state = 'delivered', answer = '{"value": "a", "via": "telegram"}' WHERE id = %s""", (done["id"],))
    conn.execute("""UPDATE entries SET state = 'answered', answer = '{"value": "a", "via": "web"}' WHERE id = %s""", (sent["id"],))
    _, feed = _get(http, "/")
    assert waiting["id"] in feed and done["id"] not in feed and sent["id"] not in feed
    _, history = _get(http, "/?history=1")
    assert done["id"] in history and sent["id"] in history
    # The row says it was answered, and what with, like a chat preview.
    label = next(o["label"] for o in CHOICE["options"] if o["id"] == "a")
    assert f"You: {label}" in history
    # A normal row carries no state chip; the entry page carries the Answered delivery mark.
    assert '<span class="chip green"><svg class="ticks"' not in history
    assert 'aria-label="Delivered"></svg>' not in history  # ticks are drawn, not empty
    _, done_page = _get(http, f"/e/{done['id']}")
    assert '<span class="chip green"><svg class="ticks"' in done_page and "Answered</span>" in done_page
    # An explicit state filter still finds them.
    _, filtered = _get(http, "/?state=delivered")
    assert done["id"] in filtered


def test_an_answered_entry_still_marks_itself_in_the_pane(conn, http):
    e = store.create_entry(conn, "ask", validate_request({"title": "Done", "control": CHOICE}, "ask"), engine="claude", session_id="s-1")
    conn.execute("""UPDATE entries SET state = 'delivered', answer = '{"value": "a", "via": "web"}' WHERE id = %s""", (e["id"],))
    _, body = _get(http, f"/e/{e['id']}")
    pane = body[body.index('class="pane"'):body.index("<main>")]
    assert f'href="/e/{e["id"]}" aria-current="page"' in pane


def test_a_read_report_leaves_updates_for_done(conn, http):
    fresh = store.create_entry(conn, "post", validate_request({"title": "Fresh"}, "post"), script="cron")
    seen = store.create_entry(conn, "post", validate_request({"title": "Seen"}, "post"), script="cron")
    store.mark_read(conn, seen["id"])
    _, updates = _get(http, "/?kind=post")
    assert fresh["id"] in updates and seen["id"] not in updates
    _, history = _get(http, "/?history=1")
    assert seen["id"] in history
    _, info = _get(http, "/?kind=post&state=read")
    assert seen["id"] in info


def test_an_answered_script_ask_says_it_waits_for_the_script(conn, http):
    e = store.create_entry(conn, "ask", validate_request({"title": "Ship?", "control": CHOICE, "topic": "tp-fixture"}, "ask"), script="autopilot")
    store.answer(conn, e["id"], "a", via="web")
    _, body = _get(http, f"/e/{e['id']}")
    assert "Saved for autopilot to pick up" in body and 'data-state="saved"' in body


def test_filters_narrow_the_current_tab_and_count_what_they_change(conn, http):
    _, plain = _get(http, "/")
    assert '<a href="/" aria-current="page">To answer</a>' in plain
    assert 'class="filt"' in plain and 'aria-label="Filters"' in plain
    _, info = _get(http, "/?kind=post&engine=codex")
    assert '<a href="/?kind=post" aria-current="page">Updates</a>' in info
    assert '<option value="post" selected>Report</option>' in info
    assert 'class="filt on"' in info and 'aria-label="Filters, 1 on"' in info
    assert '<a class="btn" href="/?kind=post">Clear</a>' in info
    # Old Needs answer URL lands on To answer with no filter badge; another state counts as a filter.
    _, needs = _get(http, "/?kind=ask&state=open")
    assert '<a href="/" aria-current="page">To answer</a>' in needs and 'class="filt"' in needs
    _, other = _get(http, "/?kind=ask&state=expired")
    assert '<a href="/" aria-current="page">To answer</a>' in other and 'Filters, 1 on' in other
    _, done = _get(http, "/?history=1")
    assert '<a href="/?history=1" aria-current="page">Done</a>' in done and 'class="filt"' in done


def test_next_walks_the_feed_and_survives_reading_and_answering(conn, http):
    first = store.create_entry(conn, "post", validate_request({"title": "First"}, "post"), script="cron")
    second = store.create_entry(conn, "post", validate_request({"title": "Second"}, "post"), script="cron")
    third = store.create_entry(conn, "post", validate_request({"title": "Third"}, "post"), script="cron")
    _, feed = _get(http, "/?kind=post")
    order = [e["id"] for e in (first, second, third)]
    order.sort(key=feed.index)
    top, middle, last = order
    # Opening the middle report marks it read, but Next still goes to the row below it, not the top.
    _, page = _get(http, f"/e/{middle}?kind=post")
    assert f'<a class="step" href="/e/{last}?kind=post" rel="next" title="Next (J)">' in page
    _, page = _get(http, f"/e/{last}?kind=post")
    # The last one finishes: back to Updates.
    assert '<a class="step" href="/?kind=post" title="Finish (J)">Finish' in page
    # An answered question has left the feed; the answer form carries Next and the post lands there.
    q = store.create_entry(conn, "ask", validate_request({"title": "Q", "control": CHOICE}, "ask"), engine="claude", session_id="s-1")
    q2 = store.create_entry(conn, "ask", validate_request({"title": "Q2", "control": CHOICE}, "ask"), engine="claude", session_id="s-2")
    conn.execute("UPDATE entries SET delivery = delivery || '{\"reachability\": \"live\"}' WHERE id = %s", (q["id"],))
    _, page = _get(http, f"/e/{q['id']}")
    assert f'action="/e/{q["id"]}/answer?next={q2["id"]}"' in page
    status, location, _ = _post(http, f"/e/{q['id']}/answer?next={q2['id']}", "value=a")
    assert status == 303 and location == f"/e/{q2['id']}"
    _, page = _get(http, location)
    assert '<a class="step" href="/" title="Finish (J)">Finish' in page


def test_entry_dismiss_clears_unreachable_and_undelivered(conn, http):
    open_q = store.create_entry(
        conn, "ask", validate_request({"title": "Gone", "control": CHOICE}, "ask"),
        engine="claude", session_id="s-gone",
    )
    conn.execute(
        "UPDATE entries SET delivery = delivery || '{\"reachability\": \"unreachable\"}' WHERE id = %s",
        (open_q["id"],),
    )
    next_ask = store.create_entry(
        conn, "ask", validate_request({"title": "After", "control": CHOICE}, "ask"),
        engine="claude", session_id="s-after",
    )
    _, page = _get(http, f"/e/{open_q['id']}")
    assert "Unreachable" not in page
    assert "Dismiss clears it from the inbox." not in page
    assert f'action="/e/{open_q["id"]}/dismiss?next={next_ask["id"]}"' in page
    assert f'action="/e/{open_q["id"]}/answer' not in page  # unreachable: dismiss only, no answer form
    assert 'class="dismiss"' in page
    # E presses the full-width Dismiss too. The session is gone, so it does not ask first.
    assert '<button class="btn" type="submit" data-dismiss title="Dismiss (E)">Dismiss</button>' in page
    status, location, _ = _post(http, f"/e/{open_q['id']}/dismiss?next={next_ask['id']}", "")
    assert status == 303 and location == f"/e/{next_ask['id']}"
    assert store.get_entry(conn, open_q["id"])["state"] == "withdrawn"

    failed = store.create_entry(
        conn, "ask", validate_request({"title": "Stuck", "control": CHOICE}, "ask"),
        engine="claude", session_id="s-stuck",
    )
    conn.execute("UPDATE entries SET state = 'undelivered', answer = '{\"value\": \"a\", \"via\": \"web\"}'::jsonb WHERE id = %s", (failed["id"],))
    _, page = _get(http, f"/e/{failed['id']}")
    assert f'action="/e/{failed["id"]}/dismiss"' in page
    status, location, _ = _post(http, f"/e/{failed['id']}/dismiss", "")
    assert status == 303 and location == "/"
    assert store.get_entry(conn, failed["id"])["delivery"]["dismissed"] is True
    assert store.get_entry(conn, failed["id"])["state"] == "undelivered"


def test_a_live_open_question_can_be_dismissed_and_only_once(conn, http):
    e = store.create_entry(
        conn, "ask", validate_request({"title": "Live", "control": CHOICE}, "ask"),
        engine="claude", session_id="s-live",
    )
    conn.execute("UPDATE entries SET delivery = delivery || '{\"reachability\": \"live\"}' WHERE id = %s", (e["id"],))
    _, page = _get(http, f"/e/{e['id']}")
    # The answer form stays; Dismiss sits beside the state, not full width.
    assert f'action="/e/{e["id"]}/answer' in page
    assert f'<form class="drop" method="post" action="/e/{e["id"]}/dismiss">' in page
    assert 'class="dismiss"' not in page
    # Withdrawing a live question ends the agent's wait, so the button (and E, which presses it) asks first.
    assert 'data-dismiss data-confirm="Withdraw this question? The agent stops waiting for an answer."' in page
    assert "btn.dataset.confirm && !confirm(btn.dataset.confirm)" in page
    status, location, _ = _post(http, f"/e/{e['id']}/dismiss", "")
    assert status == 303 and location == "/"
    assert store.get_entry(conn, e["id"])["state"] == "withdrawn"
    # Gone from the feed, and its page offers no second Dismiss.
    _, feed = _get(http, "/")
    assert e["id"] not in feed
    _, page = _get(http, f"/e/{e['id']}")
    assert "/dismiss" not in page
    status, _, body = _post(http, f"/e/{e['id']}/dismiss", "")
    assert status == 400 and "is already withdrawn" in body


def test_every_kind_of_entry_can_be_dismissed(conn, http):
    unread = store.create_entry(conn, "post", validate_request({"title": "Unread"}, "post"), script="cron")
    read = store.create_entry(conn, "post", validate_request({"title": "Read"}, "post"), script="cron")
    store.mark_read(conn, read["id"])
    states = {}
    for state in ("answered", "delivered", "expired"):
        q = store.create_entry(conn, "ask", validate_request({"title": state, "control": CHOICE}, "ask"), engine="claude", session_id=f"s-{state}")
        conn.execute("UPDATE entries SET state = %s WHERE id = %s", (state, q["id"]))
        states[state] = q["id"]
    ids = [unread["id"], read["id"], *states.values()]
    for entry_id in ids:
        _, page = _get(http, f"/e/{entry_id}")
        assert f'action="/e/{entry_id}/dismiss' in page, entry_id
        # Only a live question's Dismiss asks first; the rest are not withdrawals.
        assert "data-confirm=" not in page, entry_id
    status, location, _ = _post(http, "/batch?kind=post", "action=dismiss&" + "&".join(f"id={i}" for i in ids))
    # The batch bar goes back to the view it was used in.
    assert status == 303 and location == "/?kind=post"
    assert store.get_entry(conn, unread["id"])["state"] == "archived"
    assert store.get_entry(conn, read["id"])["state"] == "archived"
    for state, entry_id in states.items():
        got = store.get_entry(conn, entry_id)
        # A question that is no longer open keeps its state and its place in History.
        assert got["state"] == state and got["delivery"]["dismissed"] is True
    _, feed = _get(http, "/")
    assert states["expired"] not in feed
    _, history = _get(http, "/?history=1")
    assert states["delivered"] in history


def test_history_lists_the_newest_first(conn, http):
    # The old one is urgent, so the feed's urgent-first order would list it first.
    old = store.create_entry(conn, "post", validate_request({"title": "Old", "priority": "urgent"}, "post"), script="cron")
    new = store.create_entry(conn, "post", validate_request({"title": "New"}, "post"), script="cron")
    conn.execute("UPDATE entries SET created_at = now() - interval '2 days' WHERE id = %s", (old["id"],))
    for e in (old, new):
        store.mark_read(conn, e["id"])
    _, body = _get(http, "/?history=1")
    assert body.index(new["id"]) < body.index(old["id"])


def test_filters_pick_a_type(conn, http):
    here = store.create_entry(conn, "post", validate_request({"title": "Here"}, "post"), script="cron", cwd="/x/agent-tools")
    store.create_entry(conn, "ask", validate_request({"title": "There", "control": CHOICE}, "ask"),
                       engine="claude", session_id="s-1", cwd="/x/am-videos")
    _, page = _get(http, "/")
    assert '<option value="ask">Question</option>' in page
    # The project is the bar's picker, not a field of the filter panel.
    panel = page[page.index('<details class="filt'):page.index("</details>")]
    assert 'name="project"' not in panel and "Any project" not in panel
    # In Done, Type narrows the tab instead of switching to Updates.
    store.mark_read(conn, here["id"])
    _, page = _get(http, "/?history=1&kind=post")
    assert 'aria-current="page">Done</a>' in page and here["id"] in page and "Filters, 1 on" in page


def _fetch(http, path, cookie=None):
    """status, headers (lower-case names), body. cookie is the Cookie header to send."""
    conn = HTTPConnection(http[0], http[1], timeout=PATIENCE)
    conn.request("GET", path, headers={"Cookie": cookie} if cookie else {})
    resp = conn.getresponse()
    return resp.status, {name.lower(): value for name, value in resp.getheaders()}, resp.read().decode()


def _picker(page):
    """The bar's project picker form."""
    start = page.index('<form class="proj')
    return page[start:page.index("</form>", start)]


def _two_projects(conn):
    """A report in agent-tools and an open question in am-videos."""
    here = store.create_entry(conn, "post", validate_request({"title": "Here"}, "post"), script="cron", cwd="/x/agent-tools")
    there = store.create_entry(conn, "ask", validate_request({"title": "There", "control": CHOICE}, "ask"),
                               engine="claude", session_id="s-1", cwd="/x/am-videos")
    return here, there


AGENT_TOOLS = "ib_project=%2Fx%2Fagent-tools"


def test_project_picker_defaults_to_all_projects(conn, http):
    here, there = _two_projects(conn)
    status, headers, page = _fetch(http, "/")
    assert status == 200 and "ib_project=" not in headers.get("set-cookie", "")
    picker = _picker(page)
    # All projects first and picked, then every project with an entry, most recently active first.
    assert picker.index('<option value="all" selected>All projects</option>') \
        < picker.index('<option value="/x/am-videos">am-videos</option>') \
        < picker.index('<option value="/x/agent-tools">agent-tools</option>')
    assert '<form class="proj" method="get" action="/">' in picker
    # The picker sits in the bar, beside the title.
    assert '<div class="lead"><h1>Inbox</h1><form class="proj"' in page
    assert there["id"] in page and here["id"] not in page
    _, _, updates = _fetch(http, "/?kind=post")
    assert here["id"] in updates and there["id"] not in updates


def test_picking_a_project_remembers_it_and_scopes_every_tab(conn, http):
    here, there = _two_projects(conn)
    mine = store.create_entry(conn, "ask", validate_request({"title": "Mine", "control": CHOICE}, "ask"),
                              engine="claude", session_id="s-2", cwd="/x/agent-tools")
    # The pick is remembered, then dropped from the address; the tab's filters stay.
    status, headers, _ = _fetch(http, "/?kind=post&project=/x/agent-tools")
    assert status == 303 and headers["location"] == "/?kind=post"
    assert headers["set-cookie"].startswith(f"{AGENT_TOOLS}; Path=/; Max-Age=")
    for path in ("/", "/?kind=ask&state=open", "/?kind=post"):
        _, _, page = _fetch(http, path, AGENT_TOOLS)
        assert there["id"] not in page, path
        assert '<form class="proj on"' in page and '<option value="/x/agent-tools" selected>agent-tools</option>' in page, path
        # The tab links carry no project: the cookie holds it.
        assert "project=" not in page, path
        # The pick is not a filter: the filter button keeps no badge for it.
        assert '<details class="filt"><summary aria-label="Filters" title="Filters">' in page, path
    _, _, feed = _fetch(http, "/", AGENT_TOOLS)
    assert mine["id"] in feed and here["id"] not in feed
    store.mark_read(conn, here["id"])
    _, _, history = _fetch(http, "/?history=1", AGENT_TOOLS)
    assert here["id"] in history and there["id"] not in history
    # The picker keeps the tab it is used on.
    _, _, info = _fetch(http, "/?kind=post", AGENT_TOOLS)
    assert '<input type="hidden" name="kind" value="post">' in _picker(info)


def test_all_projects_forgets_the_pick(conn, http):
    here, there = _two_projects(conn)
    status, headers, _ = _fetch(http, "/?project=all", AGENT_TOOLS)
    assert status == 303 and headers["location"] == "/"
    assert headers["set-cookie"].startswith("ib_project=; Path=/; Max-Age=0")
    _, _, page = _fetch(http, "/")
    assert there["id"] in page
    _, _, updates = _fetch(http, "/?kind=post")
    assert here["id"] in updates


def test_a_remembered_project_with_no_entries_is_all_projects(conn, http):
    here, there = _two_projects(conn)
    _, _, page = _fetch(http, "/", "ib_project=%2Fx%2Fgone")
    assert there["id"] in page
    _, _, updates = _fetch(http, "/?kind=post", "ib_project=%2Fx%2Fgone")
    assert here["id"] in updates
    assert '<option value="all" selected>All projects</option>' in page and "/x/gone" not in page


def test_a_picked_project_with_nothing_active_is_caught_up(conn, http):
    here, _ = _two_projects(conn)
    store.mark_read(conn, here["id"])
    _, _, page = _fetch(http, "/", AGENT_TOOLS)
    assert "All caught up" in page and "Nothing matches" not in page
    _, _, page = _fetch(http, "/?kind=ask", AGENT_TOOLS)
    assert "Nothing matches this view." in page


def test_a_project_path_with_a_space_or_semicolon_round_trips(conn, http):
    odd = store.create_entry(conn, "ask", validate_request({"title": "Odd", "control": CHOICE}, "ask"),
                             engine="claude", session_id="s-odd", cwd="/x/my proj;a")
    _, there = _two_projects(conn)
    status, headers, _ = _fetch(http, "/?" + urlencode({"project": "/x/my proj;a"}))
    cookie = headers["set-cookie"].split(";")[0]
    assert status == 303 and cookie == "ib_project=%2Fx%2Fmy%20proj%3Ba"
    _, _, page = _fetch(http, "/", cookie)
    assert odd["id"] in page and there["id"] not in page


def test_two_projects_with_one_name_show_their_parent(conn, http):
    store.create_entry(conn, "post", validate_request({"title": "A"}, "post"), script="cron", cwd="/a/web")
    store.create_entry(conn, "post", validate_request({"title": "B"}, "post"), script="cron", cwd="/b/web")
    store.create_entry(conn, "post", validate_request({"title": "C"}, "post"), script="cron", cwd="/c/api")
    _, _, page = _fetch(http, "/")
    picker = _picker(page)
    assert ">a/web</option>" in picker and ">b/web</option>" in picker and ">api</option>" in picker


def test_counts_follow_the_picked_project(conn, http):
    _two_projects(conn)
    store.create_entry(conn, "ask", validate_request({"title": "Loud", "control": CHOICE, "priority": "urgent"}, "ask"),
                       engine="codex", session_id="s-3", cwd="/x/am-videos")
    _, _, page = _fetch(http, "/")
    bar = page[page.index('<header class="bar">'):page.index("</header>")]
    assert "waiting" not in bar
    assert 'aria-label="To answer, 2 questions">To answer <span class="n">2</span></a>' in bar
    assert 'aria-label="Updates, 1 unread">Updates <span class="n">1</span></a>' in bar
    assert "Urgent and waiting: 1 from codex" in page
    _, _, page = _fetch(http, "/", AGENT_TOOLS)
    # agent-tools has no open question and one unread report.
    assert "To answer <span" not in page and "Urgent and waiting" not in page
    assert 'aria-label="Updates, 1 unread">Updates <span class="n">1</span></a>' in page
    _, _, page = _fetch(http, "/", "ib_project=%2Fx%2Fam-videos")
    assert 'aria-label="To answer, 2 questions">To answer <span class="n">2</span></a>' in page
    assert "Updates <span" not in page and "Urgent and waiting: 1 from codex" in page
    _, _, topics_page = _fetch(http, "/topics", AGENT_TOOLS)
    assert "To answer <span" not in topics_page and "waiting" not in topics_page


def test_an_entry_from_another_project_keeps_its_place_in_a_scoped_list(conn, http):
    mine = store.create_entry(conn, "post", validate_request({"title": "Mine"}, "post"), script="cron", cwd="/x/agent-tools")
    linked = store.create_entry(conn, "post", validate_request({"title": "Linked"}, "post"), script="cron", cwd="/x/am-videos")
    sibling = store.create_entry(conn, "post", validate_request({"title": "Sibling"}, "post"), script="cron", cwd="/x/am-videos")
    # Opened by a link (a push, Topics, On this topic) while agent-tools is picked.
    status, _, page = _fetch(http, f"/e/{linked['id']}?kind=post", AGENT_TOOLS)
    assert status == 200 and "Linked" in page
    start = page.index('aria-label="Inbox entries"')
    pane = page[start:page.index("</nav>", start)]
    # The open entry heads the list, marked current; the rest is the picked project only.
    assert pane.index(f'href="/e/{linked["id"]}?kind=post" aria-current="page"') < pane.index(f'href="/e/{mine["id"]}?kind=post"')
    assert sibling["id"] not in pane
    assert f'<a class="step" href="/e/{mine["id"]}?kind=post" rel="next" title="Next (J)">' in page
    # The pick is unchanged.
    assert '<option value="/x/agent-tools" selected>agent-tools</option>' in page


def test_entry_page_lists_and_walks_the_picked_project(conn, http):
    first = store.create_entry(conn, "post", validate_request({"title": "First"}, "post"), script="cron", cwd="/x/agent-tools")
    other = store.create_entry(conn, "post", validate_request({"title": "Other"}, "post"), script="cron", cwd="/x/am-videos")
    last = store.create_entry(conn, "post", validate_request({"title": "Last"}, "post"), script="cron", cwd="/x/agent-tools")
    _, _, feed = _fetch(http, "/?kind=post", AGENT_TOOLS)
    top, below = sorted((first["id"], last["id"]), key=feed.index)
    status, _, page = _fetch(http, f"/e/{top}?kind=post", AGENT_TOOLS)
    assert status == 200
    pane = page[page.index('aria-label="Inbox entries"'):page.index("</nav>", page.index('aria-label="Inbox entries"'))]
    assert below in pane and other["id"] not in pane
    # Next skips the other project's report.
    assert f'<a class="step" href="/e/{below}?kind=post" rel="next" title="Next (J)">' in page
    assert f'<form class="proj on" method="get" action="/e/{top}">' in page
    # A link to an entry that names a project remembers it and drops it from the address.
    status, headers, _ = _fetch(http, f"/e/{top}?project=/x/am-videos")
    assert status == 303 and headers["location"] == f"/e/{top}"
    assert headers["set-cookie"].startswith("ib_project=%2Fx%2Fam-videos;")


def test_answering_keeps_the_project_out_of_the_address(conn, http):
    q = store.create_entry(conn, "ask", validate_request({"title": "Q", "control": CHOICE}, "ask"),
                           engine="claude", session_id="s-1", cwd="/x/agent-tools")
    conn.execute("UPDATE entries SET delivery = delivery || '{\"reachability\": \"live\"}' WHERE id = %s", (q["id"],))
    _, _, page = _fetch(http, f"/e/{q['id']}?kind=ask", AGENT_TOOLS)
    assert f'action="/e/{q["id"]}/answer?kind=ask"' in page
    status, location, _ = _post(http, f"/e/{q['id']}/answer?kind=ask&project=/x/agent-tools", "value=a",
                                headers={"Cookie": AGENT_TOOLS})
    assert status == 303 and location == "/?kind=ask"


def test_history_groups_entries_by_day(conn, http):
    today = store.create_entry(conn, "post", validate_request({"title": "Today"}, "post"), script="cron")
    before = store.create_entry(conn, "post", validate_request({"title": "Before"}, "post"), script="cron")
    conn.execute("UPDATE entries SET created_at = now() - interval '1 day' WHERE id = %s", (before["id"],))
    for e in (today, before):
        store.mark_read(conn, e["id"])
    _, body = _get(http, "/?history=1")
    assert body.index("<h2>Today</h2>") < body.index(today["id"]) < body.index("<h2>Yesterday</h2>") < body.index(before["id"])
    _, feed = _get(http, "/")
    assert 'class="day"' not in feed


def test_rows_mark_questions_and_reports_apart(conn, http):
    store.create_entry(conn, "ask", validate_request({"title": "Q", "control": CHOICE}, "ask"), engine="claude", session_id="s-1")
    store.create_entry(conn, "post", validate_request({"title": "R"}, "post"), script="cron")
    _, feed = _get(http, "/")
    assert 'role="img" aria-label="Question"' in feed and '<i class="kb q">' in feed
    _, updates = _get(http, "/?kind=post")
    assert 'role="img" aria-label="Report"' in updates and '<i class="kb r">' in updates


ROOT = {"id": "tp-root", "title": "Topic awareness", "kind": "intent"}
PLAN = {"id": "tp-plan", "title": "Write the plan", "kind": "topic"}
FORK = {"id": "tp-fork", "title": "Manual check", "kind": "intent"}
OTHER = {"id": "tp-othr", "title": "Inbox restyle", "kind": "intent"}


def _get_resp(http, path, headers=None):
    conn = HTTPConnection(http[0], http[1], timeout=PATIENCE)
    conn.request("GET", path, headers=headers or {})
    resp = conn.getresponse()
    return resp.status, resp.getheader("Set-Cookie"), resp.read().decode()


def _with_path(conn, fake_registry, path, title="Q", kind="ask", explicit=False):
    """An entry from session s-1 in project agent-tools whose registry path is `path`."""
    fake_registry.replies["topic-path"] = path
    if kind == "ask":
        req = validate_request({"title": title, "control": CHOICE, **({"topic": path[-1]["id"]} if explicit else {})}, "ask")
    else:
        req = validate_request({"title": title}, "post")
    return store.create_entry(conn, kind, req, engine="claude", session_id="s-1", cwd="/x/agent-tools")


def test_rows_show_the_last_two_path_names_above_the_title(conn, http, fake_registry):
    deep = _with_path(conn, fake_registry, [ROOT, PLAN, FORK], title="Deep", explicit=True)
    flat = _with_path(conn, fake_registry, None, title="Flat")
    _, body = _get(http, "/")
    # The last name has its own span so a narrow row cuts the names before it, never the topic.
    assert (
        '<span class="ctx" title="Topic awareness › Write the plan › Manual check">'
        '<span class="ctx-more">…&nbsp;›&nbsp;</span><span class="ctx-lead">Write the plan</span>'
        '<span class="ctx-last">&nbsp;› Manual check</span></span>'
    ) in body
    assert f'<a class="row has-ctx" href="/e/{deep["id"]}"' in body
    assert f'<a class="row" href="/e/{flat["id"]}"' in body


def test_a_one_name_context_line_is_just_its_last_name(conn, http, fake_registry):
    _with_path(conn, fake_registry, [ROOT], title="Root only", explicit=True)
    _, body = _get(http, "/")
    assert '<span class="ctx" title="Topic awareness"><span class="ctx-last">Topic awareness</span></span>' in body


def test_a_two_name_context_line_has_no_leading_ellipsis(conn, http, fake_registry):
    _with_path(conn, fake_registry, [ROOT, PLAN], title="Two", explicit=True)
    _, body = _get(http, "/")
    assert (
        '<span class="ctx" title="Topic awareness › Write the plan"><span class="ctx-lead">Topic awareness</span>'
        '<span class="ctx-last">&nbsp;› Write the plan</span></span>'
    ) in body


def test_the_context_line_is_escaped(conn, http, fake_registry):
    _with_path(conn, fake_registry, [{"id": "tp-x", "title": '<img src=x onerror="alert(1)">', "kind": "intent"}], explicit=True)
    _, body = _get(http, "/")
    assert "<img src=x" not in body
    assert "&lt;img src=x onerror=&quot;alert(1)&quot;&gt;" in body


def test_group_by_is_remembered_in_a_cookie(conn, http, fake_registry):
    _with_path(conn, fake_registry, [ROOT, PLAN], title="On plan")
    status, cookie, body = _get_resp(http, "/?group=intent")
    assert status == 200 and cookie.startswith("ib_group=intent;") and "SameSite=Lax" in cookie
    assert '<section class="grp"><h2 title="Topic awareness · agent-tools">Topic awareness · agent-tools</h2>' in body
    assert '<option value="intent" selected>Intent</option>' in body
    _, cookie, remembered = _get_resp(http, "/", headers={"Cookie": "ib_group=intent"})
    assert "ib_group=" not in (cookie or "") and 'class="grp"' in remembered
    # Group by is a view, not a filter: it doesn't light the filter badge.
    assert 'aria-label="Filters"' in remembered
    _, cookie, plain = _get_resp(http, "/?group=none", headers={"Cookie": "ib_group=intent"})
    assert cookie.startswith("ib_group=none;") and 'class="grp"' not in plain
    # A bad value, in the URL or the cookie, is today's feed.
    _, cookie, odd = _get_resp(http, "/?group=sideways", headers={"Cookie": "ib_group=sideways"})
    assert "ib_group=" not in (cookie or "") and 'class="grp"' not in odd and '<option value="none" selected>None</option>' in odd


def test_a_refused_batch_still_offers_the_intent_filter(conn, http, fake_registry):
    _with_path(conn, fake_registry, [ROOT, PLAN], title="On plan")
    status, _, body = _post(http, "/batch", "action=withdraw")
    assert status == 409 and "nothing selected" in body
    assert '<select name="intent">' in body and "Topic awareness</option>" in body


def test_a_batch_withdraw_does_not_wait_on_the_registry_per_entry(conn, http, fake_registry):
    ids = [_with_path(conn, fake_registry, [ROOT, PLAN], title=f"Q{n}")["id"] for n in range(3)]
    gate = threading.Event()
    fake_registry.replies["topic-note"] = lambda *args: gate.wait(PATIENCE)
    started = time.monotonic()
    status, _, _ = _post(http, "/batch", "action=withdraw&" + "&".join(f"id={i}" for i in ids))
    assert status == 303
    assert time.monotonic() - started < PATIENCE / 2 and not gate.is_set()
    assert all(store.get_entry(conn, i)["state"] == "withdrawn" for i in ids)
    gate.set()
    topics.drain()
    closed = [n for n in fake_registry.notes() if n[0] == "closed"]
    assert sorted(n[2] for n in closed) == sorted(f"--entry={i}" for i in ids)


def test_a_row_reads_its_title_before_its_topic_path(conn, http, fake_registry):
    _with_path(conn, fake_registry, [ROOT, PLAN], title="On plan", explicit=True)
    _, body = _get(http, "/")
    row = body[body.index('<a class="row'):]
    assert row.index("On plan</b>") < row.index('class="ctx"')


@pytest.mark.parametrize("cookie", [
    'a={"x":1}; ib_group=tree',
    "ib_group=tree; a={\"x\":1}",
    "a=has a space; b=2; ib_group=tree",
])
def test_group_by_survives_other_cookies(conn, http, fake_registry, cookie):
    _with_path(conn, fake_registry, [ROOT, PLAN], title="On plan")
    _, _, body = _get_resp(http, "/", headers={"Cookie": cookie})
    assert '<option value="tree" selected>Topic tree</option>' in body


def test_group_by_ignores_a_garbage_cookie_value_beside_others(conn, http, fake_registry):
    _, _, body = _get_resp(http, "/", headers={"Cookie": 'a={"x":1}; ib_group=sideways'})
    assert '<option value="none" selected>None</option>' in body


def test_group_by_tree_nests_forks_and_ends_with_no_topic(conn, http, fake_registry):
    fork_q = _with_path(conn, fake_registry, [ROOT, PLAN, FORK], title="Fork question")
    root_r = _with_path(conn, fake_registry, [ROOT, PLAN], title="Root question")
    loose = _with_path(conn, fake_registry, None, title="Loose question")
    _, _, body = _get_resp(http, "/?group=tree")
    root_at = body.index('<h2 title="Topic awareness · agent-tools">')
    sub_at = body.index('<section class="grp sub"><h3 title="Manual check">Manual check</h3>')
    none_at = body.index('<h2 title="No topic">No topic</h2>')
    assert root_at < body.index(root_r["id"]) < sub_at < body.index(fork_q["id"]) < none_at < body.index(loose["id"])


def test_the_intent_filter_lists_intents_in_view_and_narrows(conn, http, fake_registry):
    _, empty = _get(http, "/")
    assert 'name="intent"' not in empty
    mine = _with_path(conn, fake_registry, [ROOT, PLAN], title="Mine")
    theirs = _with_path(conn, fake_registry, [OTHER], title="Theirs")
    _, body = _get(http, "/")
    assert (
        '<select name="intent"><option value="">Any intent</option>'
        '<option value="tp-root">Topic awareness</option><option value="tp-othr">Inbox restyle</option></select>'
    ) in body
    _, body = _get(http, "/?intent=tp-othr")
    assert theirs["id"] in body and mine["id"] not in body and "Filters, 1 on" in body
    assert '<option value="tp-othr" selected>Inbox restyle</option>' in body


def test_entry_page_shows_the_full_path_as_a_breadcrumb(conn, http, fake_registry):
    e = _with_path(conn, fake_registry, [ROOT, PLAN, FORK], title="Deep", explicit=True)
    _, body = _get(http, f"/e/{e['id']}")
    crumbs = (
        '<nav class="crumbs" aria-label="Topic"><ol><li>Topic awareness</li><li>Write the plan</li>'
        "<li>Manual check</li></ol></nav>"
    )
    # Under the title, among the meta lines: nothing sits above the title (0181 R-11).
    assert crumbs in body and body.index('<h1 class="title">') < body.index(crumbs) < body.index('class="meta sub"')
    loose = _with_path(conn, fake_registry, None, title="Loose")
    _, body = _get(http, f"/e/{loose['id']}")
    assert 'class="crumbs"' not in body and 'class="ontopic"' not in body


def test_on_this_topic_lists_the_other_entries_newest_first(conn, http, fake_registry):
    older = _with_path(conn, fake_registry, [ROOT, PLAN], title="Older", kind="post")
    newer = _with_path(conn, fake_registry, [ROOT, PLAN], title="Newer")
    elsewhere = _with_path(conn, fake_registry, [ROOT], title="Elsewhere", kind="post")
    conn.execute("UPDATE entries SET created_at = now() - interval '2 hours' WHERE id = %s", (older["id"],))
    here = _with_path(conn, fake_registry, [ROOT, PLAN], title="Here")
    _, body = _get(http, f"/e/{here['id']}")
    section = body[body.index('<section class="ontopic"'):]
    assert section.index(f'href="/e/{newer["id"]}"') < section.index(f'href="/e/{older["id"]}"')
    assert elsewhere["id"] not in section and f'href="/e/{here["id"]}"' not in section
    assert "2 h ago" in section and "Unread" in section and "Needs answer" not in section


def test_on_this_topic_stops_at_ten(conn, fake_registry):
    entries = [_with_path(conn, fake_registry, [ROOT, PLAN], title=f"E{i}", kind="post") for i in range(12)]
    assert len(store.same_topic(conn, entries[0])) == 10
    assert store.same_topic(conn, {"id": "ib-none", "topic_path": None}) == []


def test_a_comment_with_no_option_answers_as_other(conn, http):
    e = store.create_entry(conn, "ask", validate_request({"title": "Q", "control": CHOICE}, "ask"), engine="claude", session_id="s-1")
    status, location, _ = _post(http, f"/e/{e['id']}/answer", "comment=because+this")
    # No next in the form: Finish, back to the inbox.
    assert status == 303 and location == "/"
    got = store.get_entry(conn, e["id"])
    assert got["answer"]["value"] == "other" and got["answer"]["comment"] == "because this"


def test_posting_other_with_a_comment_answers_and_a_blank_comment_does_not(conn, http):
    e = store.create_entry(conn, "ask", validate_request({"title": "Q", "control": CHOICE}, "ask"), engine="claude", session_id="s-1")
    status, _, page = _post(http, f"/e/{e['id']}/answer", "value=other&comment=%20%20")
    assert status == 400 and "other needs a comment" in page
    assert store.get_entry(conn, e["id"])["state"] == "open"
    status, location, _ = _post(http, f"/e/{e['id']}/answer", "value=other&comment=because+this")
    # No next in the form: Finish, back to the inbox.
    assert status == 303 and location == "/"
    got = store.get_entry(conn, e["id"])
    assert got["state"] == "answered"
    assert got["answer"]["value"] == "other" and got["answer"]["comment"] == "because this"
    assert [o["id"] for o in got["control"]["options"]] == ["a", "b"]


def test_a_choice_page_offers_other_and_a_stored_other_is_not_duplicated(conn, http):
    e = store.create_entry(conn, "ask", validate_request({"title": "Q", "control": CHOICE}, "ask"), engine="claude", session_id="s-1")
    _, body = _get(http, f"/e/{e['id']}")
    assert 'value="other"' in body
    assert "None of these. The comment is the reply." in body
    assert 'placeholder="Comment (this alone is the reply)"' in body
    assert body.index('value="b"') < body.index('value="other"')
    assert body.index('value="other"') < body.index("</fieldset>")
    conn.execute(
        """UPDATE entries SET control = '{"type":"choice","options":[{"id":"other","label":"Something else"},{"id":"a","label":"A"}]}'::jsonb WHERE id = %s""",
        (e["id"],),
    )
    _, body = _get(http, f"/e/{e['id']}")
    assert body.count('value="other"') == 1
    assert "Something else" in body
    assert "None of these. The comment is the reply." not in body
    assert 'placeholder="Comment (optional)"' in body


def test_an_id_that_only_differs_by_case_still_gets_the_reserved_radio(conn, http):
    opts = [{"id": "Other", "label": "Else"}, {"id": "a", "label": "A"}]
    e = store.create_entry(
        conn, "ask", validate_request({"title": "Q", "control": {"type": "choice", "options": opts}}, "ask"),
        engine="claude", session_id="s-1",
    )
    _, body = _get(http, f"/e/{e['id']}")
    assert 'value="Other"' in body and 'value="other"' in body


def test_other_controls_do_not_gain_the_radio(conn, http):
    multi = {"type": "multi", "options": [{"id": "x", "label": "X"}, {"id": "y", "label": "Y"}]}
    text = {"type": "text", "size": "short"}
    approve = {"type": "approve"}
    for control in (multi, text, approve):
        e = store.create_entry(conn, "ask", validate_request({"title": "Q", "control": control, "topic": "tp-fixture"}, "ask"), script="cron")
        _, body = _get(http, f"/e/{e['id']}")
        assert 'value="other"' not in body
        assert "Comment (this alone is the reply)" not in body


def test_the_receipt_says_other_and_shows_the_comment(conn, http):
    e = store.create_entry(conn, "ask", validate_request({"title": "Q", "control": CHOICE, "topic": "tp-fixture"}, "ask"), script="cron")
    store.answer(conn, e["id"], "other", comment="because this", via="web")
    _, body = _get(http, f"/e/{e['id']}")
    assert "<b>Other</b>" in body and "because this" in body
    stored = store.create_entry(conn, "ask", validate_request({"title": "Q2", "control": CHOICE, "topic": "tp-fixture"}, "ask"), script="cron")
    conn.execute(
        """UPDATE entries SET control = '{"type":"choice","options":[{"id":"other","label":"Something else"},{"id":"a","label":"A"}]}'::jsonb WHERE id = %s""",
        (stored["id"],),
    )
    store.answer(conn, stored["id"], "other", via="web")
    _, body = _get(http, f"/e/{stored['id']}")
    assert "<b>Something else</b>" in body


def test_a_held_choice_disables_other_with_the_other_radios(conn, http):
    e = store.create_entry(conn, "ask", validate_request({"title": "Q", "control": CHOICE}, "ask"), engine="claude", session_id="s-1")
    conn.execute(
        """UPDATE entries SET delivery = delivery || '{"reachability": "held", "reachable_at": "2026-11-24T02:10:00"}' WHERE id = %s""",
        (e["id"],),
    )
    _, body = _get(http, f"/e/{e['id']}")
    assert "<fieldset disabled>" in body
    assert body.index('value="other"') < body.index("</fieldset>")


def test_entry_frame_carries_its_version_and_choices(conn, http):
    e = store.create_entry(
        conn, "ask",
        validate_request({"title": "Pick", "html": "<p>v1</p>", "control": {**CHOICE, "bridge": True}}, "ask"),
        engine="claude", session_id="s-1",
    )
    body = _get(http, f"/e/{e['id']}")[1]
    assert f"/h/{e['id']}?v=0" in body
    assert 'data-choices="[&quot;a&quot;, &quot;b&quot;]"' in body
    assert "Click a choice in the picture" in body
    assert "e.source !== frame.contentWindow" in body and "catchUp()" in body
    assert 'e.data.inbox === "height"' in body and 'Math.ceil(h)' in body
    assert "border: 0" in body and "background: transparent" in body and 'scrolling="no"' in body
    reply = store.add_reply(conn, e["id"], "v2 is up", html="<p>v2</p>")
    body = _get(http, f"/e/{e['id']}")[1]
    assert f"/h/{e['id']}?v={reply['seq']}" in body
    assert "v2 is up<small>New version of the picture above.</small>" in body


def test_a_reply_page_alone_shows_the_frame(conn, http):
    e = store.create_entry(conn, "ask", validate_request({"title": "Q", "control": CHOICE}, "ask"), engine="claude", session_id="s-1")
    assert "<iframe" not in _get(http, f"/e/{e['id']}")[1]
    store.add_reply(conn, e["id"], "a picture", html="<p>pic</p>")
    body = _get(http, f"/e/{e['id']}")[1]
    assert "<iframe" in body and "data-choices" not in body and "Answer below." in body


def test_review_stays_on_the_entry_and_does_not_wake_the_agent(conn, http):
    e = store.create_entry(conn, "ask", validate_request({"title": "Nightly", "control": CHOICE}, "ask"), engine="claude", session_id="s-1")
    page = _get(http, f"/e/{e['id']}")[1]
    # Leave feedback is in the Improve menu, not a button of its own beside the answer (0191 R-6).
    menu = page[page.index('<div class="improve-menu"'):]
    assert "data-open-review>Leave feedback</button>" in menu[:menu.index("</div>")]
    assert page.count("data-open-review>") == 1 and ">Review</button>" not in page
    status, location, _ = _post(http, f"/e/{e['id']}/review", "verdict=failed")
    assert status == 400
    status, location, _ = _post(
        http, f"/e/{e['id']}/review",
        "verdict=mixed&tag=context&tag=digest&note=faltou+o+texto+na+pagina",
    )
    assert status == 303 and location == f"/e/{e['id']}"
    saved = store.get_entry(conn, e["id"])
    assert saved["review"]["verdict"] == "mixed"
    assert saved["review"]["tags"] == ["context", "digest"]
    assert saved["review"]["note"] == "faltou o texto na pagina"
    assert saved["thread"] == []
    events = conn.execute("SELECT type FROM events WHERE entry_id = %s", (e["id"],)).fetchall()
    assert events == []
    body = _get(http, f"/e/{e['id']}")[1]
    assert "Última revisão: Mais ou menos" in body
    assert "faltou o texto na pagina" in body


@pytest.mark.parametrize(("case", "dismiss"), [("answered", True), ("dismissed", False), ("archived", False)])
def test_leave_feedback_is_in_the_more_menu_when_there_is_no_improve(conn, http, case, dismiss):
    kind = "post" if case == "archived" else "ask"
    request = {"title": "Q"} | ({"control": CHOICE} if kind == "ask" else {})
    e = store.create_entry(conn, kind, validate_request(request, kind), engine="claude", session_id="s-1")
    if case == "archived":
        store.archive(conn, e["id"])
    else:
        _post(http, f"/e/{e['id']}/answer", "value=a")
    if case == "dismissed":
        _post(http, f"/e/{e['id']}/dismiss", "")
    page = _get(http, f"/e/{e['id']}")[1]
    assert 'class="improve-split"' not in page
    menu = page[page.index('<details class="more-menu">'):]
    menu = menu[:menu.index("</details>")]
    assert "data-open-review>Leave feedback</button>" in menu and ("data-dismiss" in menu) is dismiss
    assert page.count("data-open-review>") == 1 and '<dialog class="review review-dialog">' in page


def test_ask_follow_up_replaces_the_form_at_the_bottom(conn, http):
    """0191 R-7: one button where More info and Simplify are, or would be, and a dialog."""
    ask = store.create_entry(conn, "ask", validate_request({"title": "Q", "control": CHOICE}, "ask"), engine="claude", session_id="s-1")
    page = _main(_get(http, f"/e/{ask['id']}")[1])
    row = page[page.index('<div class="pair clarify">'):]
    row = row[:row.index("</div>")]
    assert re.findall(r">([^<]+)</button>", row) == ["More info", "Simplify", "Ask follow up"]
    _post(http, f"/e/{ask['id']}/answer", "value=a")
    post = store.create_entry(conn, "post", validate_request({"title": "Report"}, "post"), engine="claude", session_id="s-1")
    for e in (ask, post):
        store.add_followup(conn, e["id"], "first line\nsecond line")
        page = _main(_get(http, f"/e/{e['id']}")[1])
        assert page.count("data-open-follow>Ask follow up</button>") == 1 and "More info" not in page
        assert page.index("data-open-follow>") < page.index('<section class="thread"') < page.index('class="review follow-dialog"')
        assert '<span class="said">first line\nsecond line</span>' in page
        assert "The question stays open." not in page and 'class="follow"' not in page


def test_the_comment_keeps_its_lines(conn, http):
    """0191 R-9. A browser posts a textarea's line breaks as CRLF."""
    e = _open_ask(conn)
    page = _get(http, f"/e/{e['id']}")[1]
    assert re.search(r'<textarea class="field comment" name="comment"[^>]* placeholder="Comment \(this alone is the reply\)"', page)
    _post(http, f"/e/{e['id']}/answer", "value=other&comment=one%0D%0Atwo%0D%0Athree")
    assert store.get_entry(conn, e["id"])["answer"]["comment"] == "one\ntwo\nthree"
    assert '<p class="said">one\ntwo\nthree</p>' in _get(http, f"/e/{e['id']}")[1]


def test_an_entry_opened_from_a_filtered_feed_keeps_the_filter(conn, http):
    mine = [store.create_entry(conn, "post", validate_request({"title": f"Codex {i}"}, "post"), engine="codex", session_id=f"s-{i}") for i in range(3)]
    other = store.create_entry(conn, "post", validate_request({"title": "Claude one"}, "post"), engine="claude", session_id="s-c")
    _, feed = _get(http, "/?kind=post&engine=codex")
    # Feed rows link with the view, so the entry page lists the same feed.
    for e in mine:
        assert f'href="/e/{e["id"]}?kind=post&amp;engine=codex"' in feed
    assert other["id"] not in feed
    order = sorted((e["id"] for e in mine), key=feed.index)
    _, page = _get(http, f"/e/{order[0]}?kind=post&engine=codex")
    pane = page[page.index('id="inbox-pane"'):page.index("<main>")]
    assert all(e["id"] in pane for e in mine) and other["id"] not in pane
    bar = page[page.index('<header class="bar">'):page.index("</header>")]
    # Back, Next and the filter panel all keep it; the filter counts the engine.
    assert '<a class="back" href="/?kind=post&amp;engine=codex">' in bar
    assert f'<a class="step" href="/e/{order[1]}?kind=post&amp;engine=codex" rel="next"' in bar
    assert 'class="filt on"' in bar and '<option value="codex" selected>codex</option>' in bar
    assert f'<a class="btn" href="/e/{order[0]}?kind=post">Clear</a>' in bar
    # Dismiss walks on inside the view; at the end Finish goes back to the filtered feed.
    status, location, _ = _post(http, f"/e/{order[1]}/dismiss?kind=post&engine=codex&next={order[2]}", "")
    assert status == 303 and location == f"/e/{order[2]}?kind=post&engine=codex"
    _, page = _get(http, location)
    assert '<a class="step" href="/?kind=post&amp;engine=codex" title="Finish (J)">' in page


def test_the_entry_list_applies_the_intent_filter(conn, http, fake_registry):
    other = {"id": "tp-other", "title": "Another intent", "kind": "intent"}
    a = _with_path(conn, fake_registry, [ROOT, PLAN], title="On plan", kind="post")
    b = _with_path(conn, fake_registry, [other], title="Elsewhere", kind="post")
    _, page = _get(http, f"/e/{a['id']}?kind=post&intent={ROOT['id']}")
    pane = page[page.index('id="inbox-pane"'):page.index("<main>")]
    assert a["id"] in pane and b["id"] not in pane
    # The intent picker still offers both, as the feed's does.
    assert f'<option value="{ROOT["id"]}" selected>' in page and f'<option value="{other["id"]}">' in page


def test_sort_orders_the_feed_and_next_follows_it(conn, http):
    old = store.create_entry(conn, "ask", validate_request({"title": "Old", "control": CHOICE}, "ask"), engine="claude", session_id="s-old")
    mid = store.create_entry(conn, "ask", validate_request({"title": "Mid", "priority": "urgent", "control": CHOICE}, "ask"), engine="claude", session_id="s-mid")
    new = store.create_entry(conn, "ask", validate_request({"title": "New", "control": CHOICE}, "ask"), engine="claude", session_id="s-new")
    for hours, e in ((3, old), (2, mid), (1, new)):
        conn.execute("UPDATE entries SET created_at = now() - make_interval(hours => %s), updated_at = now() - make_interval(hours => %s) WHERE id = %s", (hours, hours, e["id"]))
    conn.execute("UPDATE entries SET updated_at = now() WHERE id = %s", (old["id"],))

    def order(body):
        return sorted((old["id"], mid["id"], new["id"]), key=lambda i: body.index(f'href="/e/{i}'))

    _, body = _get(http, "/")
    assert order(body) == [mid["id"], old["id"], new["id"]]  # needs you first: urgent, then oldest
    assert '<option value="needs" selected>Needs you first</option>' in body
    conn_http = HTTPConnection(*http, timeout=PATIENCE)
    conn_http.request("GET", "/?sort=newest")
    resp = conn_http.getresponse()
    body = resp.read().decode()
    # The pick is remembered next to Group by, and is not counted as a filter.
    assert any(h.startswith("ib_sort=newest;") for h in resp.headers.get_all("Set-Cookie"))
    assert order(body) == [new["id"], mid["id"], old["id"]]
    assert '<option value="newest" selected>Newest</option>' in body and 'class="filt"' in body
    _, body = _get(http, "/", headers={"Cookie": "ib_sort=oldest"})
    assert order(body) == [old["id"], mid["id"], new["id"]]
    _, body = _get(http, "/", headers={"Cookie": "ib_sort=updated"})
    assert order(body)[0] == old["id"]
    _, body = _get(http, "/", headers={"Cookie": "ib_sort=urgent"})
    assert order(body) == [mid["id"], new["id"], old["id"]]
    # Next walks the list in the same order.
    _, page = _get(http, f"/e/{new['id']}", headers={"Cookie": "ib_sort=newest"})
    assert f'<a class="step" href="/e/{mid["id"]}" rel="next"' in page
    # An unknown value falls back to the feed's own order (new was answered just now, so it left To answer).
    store.answer(conn, new["id"], "a", via="web")
    _, body = _get(http, "/?sort=bogus")
    assert body.index(f'href="/e/{mid["id"]}') < body.index(f'href="/e/{old["id"]}') and new["id"] not in body


def test_held_delivery_shows_why_and_what_to_do(conn, http):
    e = store.create_entry(conn, "ask", validate_request({"title": "Which split?", "control": CHOICE}, "ask"), engine="claude", session_id="s-1")
    store.answer(conn, e["id"], "b", via="web")
    delivery = {
        "reachability": "live",
        "attempts": 1,
        "results": [{"at": "2026-12-09T12:00:00+00:00", "result": "held", "mode": "nudge"}],
    }
    conn.execute("UPDATE entries SET state = 'undelivered', delivery = %s WHERE id = %s", (Jsonb(delivery), e["id"]))
    _, feed = _get(http, "/")
    row = feed.split(f'href="/e/{e["id"]}"', 1)[1].split("</a>", 1)[0]
    assert '<span class="chip red"><i></i>Not delivered</span>' in row
    assert "Answered, held" not in row
    _, page = _get(http, f"/e/{e['id']}")
    assert '<span class="chip amber"><i></i>Answered, held</span>' in page
    assert '<span class="chip amber"><i></i>Not delivered: held by the session</span>' in page
    assert "The session held this answer" in page
    assert "permission mode differs" in page
    assert f"agt inbox get {e['id']}" in page
    assert "dismiss this entry" in page
    assert f'action="/e/{e["id"]}/dismiss"' in page


def test_held_followup_shows_guidance_notice(conn, http):
    e = store.create_entry(conn, "ask", validate_request({"title": "Which split?", "control": CHOICE}, "ask"), engine="claude", session_id="s-1")
    seq = store.add_followup(conn, e["id"], "check this?", via="web")["seq"]
    delivery = {
        "reachability": "live",
        "failed_seqs": [seq],
        "results": [{"at": "2026-12-09T12:00:00+00:00", "result": "held", "mode": "nudge"}],
    }
    conn.execute("UPDATE entries SET delivery = %s WHERE id = %s", (Jsonb(delivery), e["id"]))
    _, page = _get(http, f"/e/{e['id']}")
    assert "The session held the last follow-up" in page
    assert f"agt inbox get {e['id']}" in page


def _get_raw(http, path, headers=None):
    conn = HTTPConnection(http[0], http[1], timeout=PATIENCE)
    conn.request("GET", path, headers=headers or {})
    resp = conn.getresponse()
    return resp.status, dict(resp.getheaders()), resp.read()


FOLD = '<details class="entry-fold"><summary>Remember the context</summary>'
REPORT_FOLD = '<details class="entry-fold"><summary>Full report</summary>'


def _main(page: str) -> str:
    return page[page.index("<main>"):page.index("</main>")]


@pytest.mark.parametrize("kind", ["ask", "post", "answered"])
@pytest.mark.parametrize(("context", "detail"), [
    ("What came before.", "é" * 601), ("What came before.", None), (None, "One short paragraph."),
])
def test_one_fold_holds_the_context_then_the_detail(conn, http, kind, context, detail):
    request = {"title": "Entry with background", "summary": "The short of it.", "digest": "The material."}
    request |= {"context": context} if context else {}
    request |= {"detail": detail} if detail else {}
    if kind != "post":
        request |= {"control": CHOICE, "source": {"kind": "ana-issue", "project": "agent-tools", "id": "0111", "title": "Fixture"}}
    stored = "post" if kind == "post" else "ask"
    entry = store.create_entry(conn, stored, validate_request(request, stored), script="fixture")
    if kind == "answered":
        store.answer(conn, entry["id"], "a", via="web")
    status, page = _get(http, f"/e/{entry['id']}")
    assert status == 200
    main = _main(page)
    # On a post the detail is the report itself, so the fold says so (0205).
    fold = REPORT_FOLD if kind == "post" and detail else FOLD
    assert main.count("<details") == 1 and main.count(fold) == 1  # one fold, so none inside another
    inside = main.split(fold, 1)[1].split("</details>", 1)[0]
    assert inside == "".join(f'<div class="md"><p>{text}</p>\n</div>' for text in (context, detail) if text)
    # After the summary and the digest, before the answer.
    after = {"ask": "<legend>Your answer</legend>", "answered": '<section class="answered"'}.get(kind)
    assert main.index("The short of it.") < main.index("The material.") < main.index(fold)
    assert after is None or main.index(fold) < main.index(after)
    assert "Background" not in main


@pytest.mark.parametrize("kind", ["ask", "post", "answered"])
def test_a_report_shows_its_evidence_then_its_body_and_folds_the_rest_last(conn, http, tmp_path, kind):
    """0205: a report has no answer for the background to come before, so its fold comes last."""
    loose = tmp_path / "loose.png"
    loose.write_bytes(b"\x89PNG\r\n\x1a\n")
    request = {"title": "Entry with everything", "summary": "The short of it.", "digest": "The material.",
               "context": "What came before.", "detail": "The whole report.", "html": "<p>evidence</p>"}
    if kind != "post":
        request |= {"control": CHOICE}
    stored = "post" if kind == "post" else "ask"
    entry = store.create_entry(conn, stored, validate_request(request, stored), engine="claude", session_id="s-1",
                               files=artifacts.to_items([str(loose)], None))
    if kind == "answered":
        store.answer(conn, entry["id"], "a", via="web")
    main = _main(_get(http, f"/e/{entry['id']}")[1])
    summary, digest = main.index("The short of it."), main.index("The material.")
    frame, unplaced = main.index('<div class="frame">'), main.index('<div class="unplaced">')
    if kind == "post":
        order = [summary, frame, unplaced, digest, main.index(REPORT_FOLD)]
        assert FOLD not in main and main.index("What came before.") < main.index("The whole report.")
        assert main.index(REPORT_FOLD) < main.index("Ask follow up")
    else:
        order = [summary, digest, main.index(FOLD), frame, unplaced]
        assert REPORT_FOLD not in main
    assert order == sorted(order), (kind, order)


def test_an_entry_with_no_background_has_no_fold(conn, http):
    entry = store.create_entry(conn, "ask", validate_request({"title": "Q", "summary": "S", "control": CHOICE}, "ask"),
                               engine="claude", session_id="s-1")
    assert "<details" not in _main(_get(http, f"/e/{entry['id']}")[1])


def test_entry_context_folds_links_and_artifacts_below_summary(conn, http, tmp_path):
    notes = tmp_path / "background.md"
    notes.write_text("# Previous result")
    req = validate_request({
        "title": "Review the result",
        "summary": "The first run passed.",
        "context": "Read [the notes](artifact:background.md) and [the guide](https://example.com/guide).",
        "control": CHOICE,
        "source": {"kind": "ana-issue", "project": "agent-tools", "id": "0111", "title": "Fixture"},
    }, "ask")
    entry = store.create_entry(conn, "ask", req, script="fixture", files=artifacts.to_items([str(notes)], None))
    status, page = _get(http, f"/e/{entry['id']}")
    assert status == 200
    fold = '<details class="entry-fold"><summary>Remember the context</summary>'
    assert page.index("The first run passed.") < page.index(fold)
    folded_html = page.split(fold, 1)[1].split("</details>", 1)[0]
    path = f'/e/{entry["id"]}/a/background.md'
    assert f'href="{path}" data-artifact="background.md"' in folded_html
    assert 'href="https://example.com/guide"' in folded_html
    assert _get_raw(http, path)[-1] == b"# Previous result"


def _unplaced(page: str) -> str:
    """The files no text places, as the page draws them: open, before the answer or the end of the page."""
    main = _main(page)
    start = main.index('<div class="unplaced">')
    assert main.count("<details", 0, start) == main.count("</details>", 0, start)
    assert "<legend>Your answer</legend>" not in main or start < main.index("<legend>Your answer</legend>")
    return main[start:main.index("</div>", start)]


def test_text_artifact_mentions_open_in_entry_viewer_and_keep_access_checks(conn, http, tmp_path, monkeypatch):
    notes = tmp_path / "notes.md"
    notes.write_text("# Notes\n\n<script>alert(1)</script>\n")
    diff = tmp_path / "patch.diff"
    diff.write_text("+added\n-removed\n")
    extra = tmp_path / "extra.txt"
    extra.write_text("unmentioned attachment\n")
    shot = tmp_path / "shot.png"
    shot.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)
    files = artifacts.to_items([str(notes), str(diff), str(extra), str(shot)], None)

    e = store.create_entry(
        conn, "ask",
        validate_request({
            "title": "Review the notes",
            "summary": 'Read [the notes](artifact:notes.md), [titled](artifact:notes.md "Notes title"), and `artifact:notes.md`.',
            "detail": "Also {{artifact:patch.diff}} and [missing](artifact:nope.txt) and [disk](file:///etc/passwd).",
            "control": CHOICE,
        }, "ask"),
        engine="claude", session_id="s-1", files=files,
    )
    store.add_reply(conn, e["id"], "Updated via {{artifact:notes.md}}")

    status, page = _get(http, f"/e/{e['id']}")
    assert status == 200
    assert f'href="/e/{e["id"]}/a/notes.md" data-artifact="notes.md"' in page
    assert ">titled</a>" in page
    assert "new TextEncoder().encode(body).length" in page
    assert f'href="/e/{e["id"]}/a/patch.diff" data-artifact="patch.diff"' in page
    assert "<code>artifact:notes.md</code>" in page
    assert "[missing artifact: nope.txt]" in page
    assert 'href="artifact:' not in page
    assert 'href="file:' not in page
    # What the text does not name is open on the page: the picture drawn, the text file a button.
    loose = _unplaced(page)
    assert f'href="/e/{e["id"]}/a/extra.txt" data-artifact="extra.txt"' in loose
    assert "<figcaption>shot.png</figcaption>" in loose
    assert "notes.md" not in loose and "patch.diff" not in loose
    assert '<dialog class="viewer"' in page and "data-close-viewer" in page

    # Entry with only text artifacts renders no iframe.
    text_only = store.create_entry(
        conn, "post",
        validate_request({"title": "Log", "summary": "See [log](artifact:extra.txt)."}, "post"),
        script="cron", files=artifacts.to_items([str(extra)], None),
    )
    _, text_page = _get(http, f"/e/{text_only['id']}")
    assert "<iframe" not in text_page
    assert 'class="unplaced"' not in text_page

    # Stored text is served as plain text with sandbox/nosniff headers, never from disk.
    notes.unlink()
    st, hdrs, body = _get_raw(http, f"/e/{e['id']}/a/notes.md")
    assert st == 200
    assert body.decode() == "# Notes\n\n<script>alert(1)</script>\n"
    assert hdrs["Content-Type"] == "text/plain; charset=utf-8"
    assert hdrs["X-Content-Type-Options"] == "nosniff"
    assert hdrs["Content-Security-Policy"] == "sandbox; default-src 'none'"
    assert hdrs["X-Artifact-Truncated"] == "0"

    # Existing artifact access checks hold on the text endpoint.
    for bad in ("..%2F..%2Fetc%2Fpasswd", "%2Fetc%2Fpasswd", "..", "notes.md%00", "shot.png", "other.txt"):
        assert _get_raw(http, f"/e/{e['id']}/a/{bad}")[0] == 404
    assert _get_raw(http, f"/e/{e['id']}/a/../../etc/passwd")[0] == 404
    assert _get_raw(http, f"/e/ib-none/a/notes.md")[0] == 404

    monkeypatch.setenv("INBOX_ALLOW_INSECURE", "0")
    assert _get_raw(http, f"/e/{e['id']}/a/notes.md", {"Tailscale-User-Login": "mallory@example.com"})[0] == 403
    assert _get_raw(http, f"/e/{e['id']}/a/notes.md", {"Host": "evil.example"})[0] == 403
    monkeypatch.setenv("INBOX_ALLOW_INSECURE", "1")

    # Truncation flag when a text file exceeds the viewer byte bound.
    monkeypatch.setattr(artifacts, "TEXT_VIEW_MAX_BYTES", 7)
    st, hdrs, body = _get_raw(http, f"/e/{e['id']}/a/notes.md")
    assert st == 200 and body == b"# Notes" and hdrs["X-Artifact-Truncated"] == "1"


def _seed_entries(conn, count: int, *, kind: str, state: str, prefix: str, start_hours_ago: int = 500, topic_path=None):
    base = datetime.now(timezone.utc) - timedelta(hours=start_hours_ago)
    rows = []
    for i in range(count):
        ts = base + timedelta(minutes=i)
        eid = f"ib-{prefix}{i:04d}"
        control = Jsonb(CHOICE) if kind == "ask" else None
        rows.append((
            eid, kind, ts, ts, "claude", f"s-{prefix}-{i}", "normal",
            "resume" if kind == "ask" else None, f"{prefix} {i}", control, state,
            Jsonb(topic_path) if topic_path is not None else None,
        ))
    with conn.cursor() as cur:
        cur.executemany(
            """
            INSERT INTO entries (id, kind, created_at, updated_at, engine, session_id, priority, mode, title, control, state, topic_path)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            rows,
        )
    return [r[0] for r in rows]


def test_to_answer_lists_open_question_past_200_done_rows(conn, http):
    done_ids = _seed_entries(conn, 205, kind="ask", state="delivered", prefix="d", start_hours_ago=500)
    post = store.create_entry(conn, "post", validate_request({"title": "Fresh report"}, "post"), script="cron")
    ask = store.create_entry(conn, "ask", validate_request({"title": "Fresh question", "control": CHOICE}, "ask"), engine="claude", session_id="s-q")
    status, body = _get(http, "/")
    assert status == 200
    assert ask["id"] in body and post["id"] not in body
    assert done_ids[0] not in body and done_ids[-1] not in body


def test_info_feed_lists_unread_post_past_200_read_posts(conn, http):
    read_ids = _seed_entries(conn, 205, kind="post", state="read", prefix="r", start_hours_ago=500)
    fresh = store.create_entry(conn, "post", validate_request({"title": "Unread December report"}, "post"), script="cron")
    status, body = _get(http, "/?kind=post")
    assert status == 200
    assert fresh["id"] in body
    assert read_ids[0] not in body and read_ids[-1] not in body


def test_next_from_entry_page_walks_past_first_200_rows(conn, http):
    ids = _seed_entries(conn, 205, kind="post", state="unread", prefix="n", start_hours_ago=500)
    # Last row of page 1 (index 99) must step across the page boundary to index 100.
    _, page_100 = _get(http, f"/e/{ids[99]}?kind=post")
    assert f'<a class="step" href="/e/{ids[100]}?kind=post" rel="next"' in page_100
    # Row 200 (index 199) must step to row 201 (index 200), not Finish or wrap to row 1.
    _, page_200 = _get(http, f"/e/{ids[199]}?kind=post")
    assert f'<a class="step" href="/e/{ids[200]}?kind=post" rel="next"' in page_200
    # Row 201 (index 200) must step to row 202 (index 201) and appear current in the pane.
    _, page_201 = _get(http, f"/e/{ids[200]}?kind=post")
    assert f'<a class="step" href="/e/{ids[201]}?kind=post" rel="next"' in page_201
    assert f'href="/e/{ids[200]}?kind=post" aria-current="page"' in page_201
    # Last row (index 204) finishes back to the filtered feed.
    _, page_last = _get(http, f"/e/{ids[204]}?kind=post")
    assert '<a class="step" href="/?kind=post" title="Finish (J)">Finish' in page_last


def test_show_more_appears_past_page_size_and_loads_next_page(conn, http, monkeypatch):
    from agent_inbox import web

    monkeypatch.setattr(web, "FEED_PAGE_SIZE", 5)
    ids = _seed_entries(conn, 12, kind="post", state="unread", prefix="m", start_hours_ago=100)

    def page_rows(body: str) -> list[str]:
        return re.findall(r'<a class="row[^"]*" href="/e/(ib-[^"?]+)', body)

    def more_link(body: str) -> str | None:
        match = re.search(r'<p class="more"><a class="btn" href="([^"]+)">Show more</a></p>', body)
        return html.unescape(match.group(1)) if match else None

    _, p1 = _get(http, "/?kind=post")
    assert page_rows(p1) == ids[:5]
    href1 = more_link(p1)
    assert href1 is not None and "kind=post" in href1 and "after=" in href1

    _, p2 = _get(http, href1)
    assert page_rows(p2) == ids[5:10]
    href2 = more_link(p2)
    assert href2 is not None

    _, p3 = _get(http, href2)
    assert page_rows(p3) == ids[10:12]
    assert more_link(p3) is None

    # Sort by newest (cookie) pages in reverse order without skips or duplicates.
    _, newest_p1 = _get(http, "/?kind=post", headers={"Cookie": "ib_sort=newest"})
    assert page_rows(newest_p1) == list(reversed(ids))[:5]
    _, newest_p2 = _get(http, more_link(newest_p1), headers={"Cookie": "ib_sort=newest"})
    assert page_rows(newest_p2) == list(reversed(ids))[5:10]

    # A view that fits in one page does not show the link.
    _, small = _get(http, "/?kind=ask")
    assert more_link(small) is None


def test_intent_filter_reaches_entries_past_200_rows(conn, http):
    _seed_entries(conn, 205, kind="ask", state="open", prefix="i", start_hours_ago=500, topic_path=[ROOT])
    late = _seed_entries(conn, 1, kind="ask", state="open", prefix="z", start_hours_ago=10, topic_path=[OTHER])[0]
    _, feed = _get(http, "/")
    assert f'<option value="{ROOT["id"]}">' in feed
    assert f'<option value="{OTHER["id"]}">' in feed
    _, narrowed = _get(http, f"/?intent={OTHER['id']}")
    assert late in narrowed


def test_a_chat_is_never_called_the_autopilot(conn, http):
    """The ana commands sign as `autopilot` whoever runs them, and only a run the daemon started is one."""

    def post(title, **asker):
        req = validate_request({"title": title}, "post")
        return store.create_entry(conn, "post", req, cwd="/x/demo", **asker)["id"]

    chat = post("From a chat", script="autopilot", asker_identity={"attended": True})
    agent = post("An agent a chat sent", script="autopilot", asker_identity={"attended": True, "agent": "shipper", "item": "0007"})
    by_hand = post("A script run by hand", script="nightly", asker_identity={"attended": True})
    run = post("From a run", script="autopilot", asker_identity={"attended": False, "run": "r1"})
    daemon = post("From the daemon", script="autopilot", asker_identity={"attended": None})
    alone = post("A script on its own", script="nightly", asker_identity={"attended": False})
    unknown = post("A script nobody knows more of", script="nightly", asker_identity={"attended": None})
    _, feed = _get(http, "/?kind=post")
    drawings = {}
    for entry, label, name, script in (
        (chat, "Attended", "", None),
        (agent, "Attended", "shipper · 0007", None),
        (by_hand, "Attended", "nightly", "nightly"),
        (alone, "Unattended", "nightly", "nightly"),
        (run, "Autopilot", "autopilot", "autopilot"),
        (daemon, "Autopilot", "autopilot", "autopilot"),
        (unknown, "Attendance unknown", "nightly", "nightly"),
    ):
        row = re.search(rf'<li class="item[^"]*">(?:(?!</li>).)*href="/e/{entry}[^"]*".*?</li>', feed, re.S)[0]
        _, page = _get(http, f"/e/{entry}")
        for markup in (row, page):
            pill = re.search(r'<span class="origin-pill">.*?</svg>((?:<span>[^<]*</span>)*)</span>', markup, re.S)
            assert f'aria-label="{label}"' in pill[0], entry
            assert re.sub(r"<[^>]+>", "", pill[1]) == name, entry
            drawings.setdefault(label, set()).add(re.search(r"<svg[^>]*>(.*?)</svg>", pill[0])[1])
        session = json.loads(_get(http, f"/api/e/{entry}")[1])["session"]
        assert (session["script"], (session["mode"] or "Attendance unknown").capitalize()) == (script, label), entry
    # One drawing for each way of running, and no two share one.
    assert [len(paths) for paths in drawings.values()] == [1] * 4 and len(set.union(*drawings.values())) == 4


def test_session_origins_in_feed_and_entry(conn, http, monkeypatch):
    import json
    from subprocess import CompletedProcess

    req = validate_request({"title": "Question", "control": CHOICE}, "ask")
    interactive = store.create_entry(
        conn, "ask", req, engine="claude", session_id="interactive-session",
        asker_identity={"attended": True},
    )
    unattended = store.create_entry(
        conn, "ask", {**req, "topic": "tp-fixture"}, engine="codex", script="autopilot",
        asker_identity={"attended": False, "agent": "worker", "item": "0006", "ana_session_id": "unattended-session"},
    )
    legacy = store.create_entry(conn, "ask", req, engine="cursor", session_id="legacy-session")
    script = store.create_entry(conn, "ask", {**req, "topic": "tp-fixture"}, script="nightly")
    store.create_entry(conn, "ask", validate_request({"title": "Follow-up", "control": CHOICE}, "ask"),
                       engine="claude", session_id="interactive-session")
    calls = []
    last_ping = (datetime.now(timezone.utc) - timedelta(minutes=12)).isoformat()

    def lookup(argv, *, timeout, **kwargs):
        assert argv[:4] == ["agt", "registry", "session-origins", "--"]
        calls.append(argv[4:])
        rows = {
            sid: {"state": state, "last_ping": last_ping, "title": "Release prep", "project": "agent-tools"}
            for sid, state in (("interactive-session", "live"), ("unattended-session", "idle"),
                               ("legacy-session", "ended"))
        }
        return CompletedProcess(argv, 0, json.dumps({"sessions": rows}))

    monkeypatch.setattr(reach.subprocess, "run", lookup)
    monkeypatch.setattr(reach, "REGISTRY_BOARD", "http://127.0.0.1:8765")
    status, body = _get(http, "/")
    assert status == 200
    assert calls == [["interactive-session", "legacy-session", "unattended-session"]]
    assert body.count('class="origin-pill"') == 5
    for entry, state, attendance, text, sid in (
        (interactive, "live", "Attended", "<span>claude</span><span>interact</span>", "interactive-session"),
        (unattended, "idle", "Autopilot", "<span>codex</span><span>unattend</span><span>worker · 0006</span>", "unattended-session"),
        (legacy, "ended", "Attendance unknown", "<span>cursor</span><span>legacy-s</span>", "legacy-session"),
        (script, None, "Attendance unknown", "<span>nightly</span>", None),
    ):
        row = re.search(rf'<li class="item">(?:(?!</li>).)*href="/e/{entry["id"]}".*?</li>', body)[0]
        status, page = _get(http, f"/e/{entry['id']}")
        assert status == 200
        detail = page.split('class="entry-origin"', 1)[1].split("</div>", 1)[0]
        for markup in (row, detail):
            assert f'aria-label="{attendance}"' in markup and text in markup
            if sid:
                assert f'href="http://127.0.0.1:8765/session/{sid}"' in markup
                assert f'data-state="{state}"' in markup
            else:
                assert "data-state=" not in markup and "/session/" not in markup
        if sid:
            assert 'Release prep · agent-tools · <span class="nw">Seen 12 min ago</span>' in detail


@pytest.mark.parametrize("error", [subprocess.TimeoutExpired, FileNotFoundError])
def test_session_lookup_failure_renders_unknown(conn, http, monkeypatch, error):
    entry = _open_ask(conn)

    def lookup(argv, *, timeout, **kwargs):
        assert timeout == 0.5
        if error is subprocess.TimeoutExpired:
            raise error(argv, timeout)
        raise error()

    monkeypatch.setattr(reach.subprocess, "run", lookup)
    for path in ("/", f"/e/{entry['id']}"):
        status, page = _get(http, path)
        assert status == 200
        assert 'data-state="unknown">Unknown' in page
    assert "Last seen unknown" in page


def test_tabs_order_and_old_urls_land_on_matching_tab(conn, http):
    _, body = _get(http, "/")
    nav = body[body.index('<nav class="tabs"'):body.index("</nav>", body.index('<nav class="tabs"'))]
    labels = re.findall(r"<a [^>]*>(.*?)</a>", nav)
    assert labels == ["To answer", "Updates", "Runs", "Done"]
    assert (
        '<a href="/" aria-current="page">To answer</a>'
        '<a href="/?kind=post">Updates</a>'
        '<a href="/?activity=1">Runs</a>'
        '<a href="/?history=1">Done</a>'
    ) in nav
    assert 'href="/topics"' not in nav
    for path, current in (
        ("/", '<a href="/" aria-current="page">To answer</a>'),
        ("/?kind=ask&state=open", '<a href="/" aria-current="page">To answer</a>'),
        ("/?kind=post", '<a href="/?kind=post" aria-current="page">Updates</a>'),
        ("/?history=1", '<a href="/?history=1" aria-current="page">Done</a>'),
    ):
        status, page = _get(http, path)
        assert status == 200 and current in page, path
    status, _ = _get(http, "/topics")
    assert status == 200


def test_tab_counts_exclude_held_and_unreachable_and_omit_waiting(conn, http):
    live = store.create_entry(conn, "ask", validate_request({"title": "Live", "control": CHOICE}, "ask"), engine="claude", session_id="s-1")
    resumable = store.create_entry(conn, "ask", validate_request({"title": "Resumable", "control": CHOICE}, "ask"), engine="cursor", session_id="s-2")
    store.create_entry(conn, "ask", validate_request({"title": "Script", "control": CHOICE, "topic": "tp-fixture"}, "ask"), script="autopilot")
    held = store.create_entry(conn, "ask", validate_request({"title": "Held", "control": CHOICE}, "ask"), engine="claude", session_id="s-3")
    gone = store.create_entry(conn, "ask", validate_request({"title": "Gone", "control": CHOICE}, "ask"), engine="claude", session_id="s-4")
    conn.execute("UPDATE entries SET delivery = '{\"reachability\": \"live\"}'::jsonb WHERE id = %s", (live["id"],))
    conn.execute("UPDATE entries SET delivery = '{\"reachability\": \"resumable\"}'::jsonb WHERE id = %s", (resumable["id"],))
    conn.execute("UPDATE entries SET delivery = '{\"reachability\": \"held\"}'::jsonb WHERE id = %s", (held["id"],))
    conn.execute("UPDATE entries SET delivery = '{\"reachability\": \"unreachable\"}'::jsonb WHERE id = %s", (gone["id"],))
    store.create_entry(conn, "post", validate_request({"title": "Unread 1"}, "post"), script="cron")
    store.create_entry(conn, "post", validate_request({"title": "Unread 2"}, "post"), script="cron")
    read_post = store.create_entry(conn, "post", validate_request({"title": "Read"}, "post"), script="cron")
    store.mark_read(conn, read_post["id"])

    _, page = _get(http, "/")
    bar = page[page.index('<header class="bar">'):page.index("</header>")]
    assert "waiting" not in bar
    assert 'aria-label="To answer, 3 questions">To answer <span class="n">3</span></a>' in bar
    assert 'aria-label="Updates, 2 unread">Updates <span class="n">2</span></a>' in bar


def test_bar_new_since_cookie_and_empty_case(conn, http):
    old = store.create_entry(conn, "ask", validate_request({"title": "Old", "control": CHOICE}, "ask"),
                             engine="claude", session_id="s-old", cwd="/x/agent-tools")
    conn.execute("UPDATE entries SET created_at = now() - interval '3 hours' WHERE id = %s", (old["id"],))

    # First visit sets ib_seen and omits the new-since indicator.
    status, headers, first = _fetch(http, "/")
    assert status == 200 and 'class="since"' not in first
    seen_cookie = next(c for c in headers["set-cookie"].split(", ") if c.startswith("ib_seen=")).split(";")[0]

    # Empty case: no entries newer than ib_seen.
    _, _, empty = _fetch(http, "/", seen_cookie)
    assert 'class="since"' not in empty

    # With entries newer than a prior visit cookie (one fresh post and one fresh ask = 2 new).
    store.create_entry(conn, "post", validate_request({"title": "Fresh post"}, "post"), script="cron", cwd="/x/am-videos")
    store.create_entry(conn, "ask", validate_request({"title": "Fresh ask", "control": CHOICE}, "ask"),
                       engine="claude", session_id="s-fresh", cwd="/x/am-videos")
    since_dt = (datetime.now(timezone.utc) - timedelta(hours=2)).replace(microsecond=0)
    expected_hhmm = since_dt.astimezone(ZoneInfo("America/Sao_Paulo")).strftime("%H:%M")
    cookie_2h = f"ib_seen={since_dt.strftime('%Y-%m-%dT%H:%M:%S.000000Z')}"
    _, _, page = _fetch(http, "/", cookie_2h)
    assert f'<span class="since" role="status">2 new<span class="lg"> since {expected_hhmm}</span></span>' in page

    # Scoped to the picked project: agent-tools has no entry newer than 2h ago.
    _, _, scoped = _fetch(http, "/", f"{cookie_2h}; {AGENT_TOOLS}")
    assert 'class="since"' not in scoped


def test_list_views_show_toolbar_with_sort_group_and_filter_controls(conn, http):
    store.create_entry(conn, "ask", validate_request({"title": "Q", "control": CHOICE}, "ask"),
                       engine="claude", session_id="s-1", cwd="/x/agent-tools")
    for path in ("/", "/?kind=post", "/?history=1"):
        status, page = _get(http, path)
        assert status == 200
        bar_end = page.index("</header>")
        toolbar_at = page.index('<div class="toolbar"')
        assert bar_end < toolbar_at, path
        toolbar = page[toolbar_at:page.index("</div>", page.index("</details>", toolbar_at))]
        for opt in ("needs", "newest", "oldest"):
            assert f'<option value="{opt}"' in toolbar, (path, opt)
        for grp in ("none", "project", "topic"):
            assert f'<option value="{grp}"' in toolbar, (path, grp)
        assert '<details class="filt"' in toolbar
        assert 'name="kind"' in toolbar and 'name="engine"' in toolbar and 'name="state"' in toolbar
        # Project picker stays in the header bar while filter popover sits in the toolbar.
        assert 'name="project"' in page[:bar_end]


def test_toolbar_sort_and_group_choices_travel_in_the_url(conn, http, fake_registry, monkeypatch):
    from agent_inbox import web

    monkeypatch.setattr(web, "FEED_PAGE_SIZE", 2)
    a = _with_path(conn, fake_registry, [ROOT, PLAN], title="First")
    b = _with_path(conn, fake_registry, [OTHER], title="Second")
    c = _with_path(conn, fake_registry, [ROOT], title="Third")
    for hours, e in ((3, a), (2, b), (1, c)):
        conn.execute("UPDATE entries SET created_at = now() - make_interval(hours => %s) WHERE id = %s", (hours, e["id"]))

    _, newest_topic = _get(http, "/?sort=newest&group=topic")
    assert newest_topic.index(c["id"]) < newest_topic.index(b["id"])
    # Tabs carry sort and group across views.
    assert 'href="/?group=topic&amp;sort=newest"' in newest_topic
    assert 'href="/?kind=post&amp;group=topic&amp;sort=newest"' in newest_topic
    assert 'href="/?history=1&amp;group=topic&amp;sort=newest"' in newest_topic
    # Show more, batch action, filter hidden inputs, and row links keep sort and group.
    assert "group=topic" in newest_topic and "sort=newest" in newest_topic
    assert f'href="/e/{c["id"]}?group=topic&amp;sort=newest"' in newest_topic
    assert '<input type="hidden" name="group" value="topic">' in newest_topic
    assert '<input type="hidden" name="sort" value="newest">' in newest_topic

    # Entry page Back, Next, Finish, and tab links keep the choice in the URL.
    _, entry_page = _get(http, f"/e/{c['id']}?group=topic&sort=newest")
    assert '<a class="back" href="/?group=topic&amp;sort=newest">' in entry_page
    assert f'<a class="step" href="/e/{b["id"]}?group=topic&amp;sort=newest" rel="next"' in entry_page
    assert 'href="/e/' + c["id"] + '?kind=post&amp;group=topic&amp;sort=newest"' in entry_page
    _, last_entry = _get(http, f"/e/{a['id']}?group=topic&sort=newest")
    assert '<a class="step" href="/?group=topic&amp;sort=newest" title="Finish (J)">Finish' in last_entry

    # Oldest order works via URL parameter too (first 2 on page 1, 3rd via Show more).
    _, oldest_feed = _get(http, "/?sort=oldest")
    assert oldest_feed.index(a["id"]) < oldest_feed.index(b["id"])
    more = re.search(r'<p class="more"><a class="btn" href="([^"]+)">Show more</a></p>', oldest_feed)
    assert more is not None and "sort=oldest" in more.group(1)
    _, oldest_p2 = _get(http, html.unescape(more.group(1)))
    assert c["id"] in oldest_p2


def test_group_by_project_and_topic_render_sections_on_feed(conn, http, fake_registry):
    ag_q = store.create_entry(
        conn, "ask", validate_request({"title": "Ag Q", "control": CHOICE}, "ask"),
        engine="claude", session_id="s-1", cwd="/x/agent-tools",
    )
    am_p = store.create_entry(
        conn, "post", validate_request({"title": "Am P"}, "post"),
        script="cron", cwd="/x/am-videos",
    )
    no_proj = store.create_entry(
        conn, "post", validate_request({"title": "Script P"}, "post"),
        script="cron",
    )
    # Group by project on Done: open/asked project first, no repeated "agent-tools · agent-tools", No project last.
    _, by_proj = _get(http, "/?history=0&kind=post&group=project")
    assert '<h2 title="am-videos">am-videos</h2>' in by_proj
    assert "am-videos · am-videos" not in by_proj
    assert by_proj.index(am_p["id"]) < by_proj.index('<h2 title="No project">No project</h2>') < by_proj.index(no_proj["id"])

    # Group by topic: topic heading for entries with topic_path, "No topic" last for entries without one.
    plan_q = _with_path(conn, fake_registry, [ROOT, PLAN], title="On plan")
    loose_q = _with_path(conn, fake_registry, None, title="Loose", kind="ask")
    _, by_topic = _get(http, "/?group=topic")
    assert '<h2 title="Write the plan · agent-tools">Write the plan · agent-tools</h2>' in by_topic
    assert '<h2 title="No topic">No topic</h2>' in by_topic
    assert (
        by_topic.index('<h2 title="Write the plan · agent-tools">')
        < by_topic.index(plan_q["id"])
        < by_topic.index('<h2 title="No topic">No topic</h2>')
        < by_topic.index(loose_q["id"])
    )
    assert ag_q["id"] in by_topic


def test_activity_groups_by_local_day_and_project(conn, http):
    from agent_inbox import web

    def post(title, cwd="/work/ana", activity=True):
        raw = {"title": title}
        if activity:
            raw["class"] = "activity"
        return store.create_entry(conn, "post", validate_request(raw, "post"), script="autopilot", cwd=cwd)

    finished = post("ana/worker finished (schedule)")
    failed = post("ana/shipper failed: exit 1")
    other_day = post("ana/worker finished: wrote a report")
    other_project = post("agent-tools/worker finished: updated the inbox", "/work/agent-tools")
    report = post("Worker completion report", activity=False)
    for entry, at in (
        (finished, "2026-12-12T23:00:00Z"),
        (failed, "2026-12-13T02:59:59Z"),
        (other_day, "2026-12-13T03:00:00Z"),
        (other_project, "2026-12-13T01:00:00Z"),
    ):
        conn.execute("UPDATE entries SET created_at = %s WHERE id = %s", (at, entry["id"]))

    assert finished["class"] == "activity"
    assert finished["state"] != "unread"
    assert web.tab_counts(conn) == (0, 1)
    assert web.new_since_count(conn, datetime(2020, 1, 1, tzinfo=timezone.utc)) == 1
    status, activity_page = _get(http, "/?activity=1")
    assert status == 200
    assert '<a href="/?activity=1" aria-current="page">Runs</a>' in activity_page
    assert activity_page.count('class="day"') == 2
    assert activity_page.count('class="activity-group"') == 3
    assert "<b>ana</b> <span>· 2 runs · 1 failed</span>" in activity_page
    assert "<b>ana</b> <span>· 1 run · 0 failed</span>" in activity_page
    assert "<b>agent-tools</b> <span>· 1 run · 0 failed</span>" in activity_page
    assert report["title"] not in activity_page

    _, scoped = _get(http, "/?activity=1", {"Cookie": "ib_project=%2Fwork%2Fana"})
    assert scoped.count('class="activity-group"') == 2
    assert other_project["title"] not in scoped

    for path in ("/?kind=post", "/?history=1"):
        _, feed = _get(http, path)
        assert finished["title"] not in feed
        assert failed["title"] not in feed
    _, updates = _get(http, "/?kind=post")
    assert report["title"] in updates

    _, detail = _get(http, f"/e/{failed['id']}?activity=1")
    assert "Run notice" in detail
    assert '<a href="/?activity=1" aria-current="page">Runs</a>' in detail
    assert '<a href="/?kind=post"' in detail
    assert 'data-state="unread"' not in detail


def test_question_source_labels_and_groups_by_issue_identity(conn, http, fake_registry):
    source = {"kind": "ana-issue", "project": "agent-tools", "id": "0099", "title": "Inbox question source"}
    fake_registry.replies["topic-path"] = [ROOT, PLAN]

    def question(title, subject):
        request = validate_request({"title": title, "control": CHOICE, "source": subject}, "ask")
        return store.create_entry(conn, "ask", request, engine="claude", session_id="s-source")

    main = question("Show the source?", source)
    sibling = question("Earlier wording", {**source, "title": "Old issue name"})
    legacy = question("Legacy source", source)
    conn.execute("UPDATE entries SET source = %s::jsonb WHERE id = %s",
                 ('{"kind":"issue","ref":"agent-tools/0099"}', legacy["id"]))
    other = question("Different issue", {**source, "project": "ana"})
    _, feed = _get(http, "/")
    row = feed.split(f'href="/e/{main["id"]}"', 1)[1].split("</a>", 1)[0]
    assert 'class="ctx" title="agent-tools · 0099 Inbox question source"' in row
    assert "Write the plan" not in row and "Topic awareness" not in row

    _, detail = _get(http, f"/e/{main['id']}")
    assert "<section class=\"about\"" not in detail
    assert _source_row(detail).startswith(
        '<a href="https://ana.home/#/issues/agent-tools/0099" target="_blank" rel="noopener">'
        "<span><b>agent-tools · 0099</b>"
    )
    assert "<small>Inbox question source</small>" in _source_row(detail)
    assert "Working on: Topic awareness" in detail and "Asked from" not in detail
    related = detail.split('<section class="ontopic" aria-label="On this issue">')[1].split("</section>")[0]
    assert sibling["id"] in related and legacy["id"] in related and other["id"] not in related

    fake_registry.replies["topic-path"] = [{**ROOT, "title": source["title"]}]
    same_intent = question("Same intent", source)
    _, detail = _get(http, f"/e/{same_intent['id']}")
    assert "Working on:" not in detail


ANA_SOURCE = {"kind": "ana-issue", "project": "am-videos", "id": "0465", "title": "Compare films"}


def _source_row(detail):
    """What sits right under the title: the links row, the source first, or a source's plain line (0181 R-12)."""
    after = detail.split('<h1 class="title">', 1)[1].split("</h1>", 1)[1]
    if after.startswith('<p class="source-line">'):
        return after.split("</p>", 1)[0] + "</p>"
    assert after.startswith('<nav class="links" aria-label="Links to open">'), after[:200]
    return after.split('<nav class="links" aria-label="Links to open">', 1)[1].split("</nav>", 1)[0]


def _about(conn, http, source):
    """What sits under the title of a question about source."""
    request = validate_request({"title": "Which film?", "control": CHOICE, "source": source}, "ask")
    entry = store.create_entry(conn, "ask", request, engine="claude", session_id="s-panel")
    _, detail = _get(http, f"/e/{entry['id']}")
    return _source_row(detail)


def test_a_question_about_an_ana_item_links_to_its_panel_page(conn, http, monkeypatch):
    monkeypatch.delenv("INBOX_ANA_PANEL_URL", raising=False)
    about = _about(conn, http, ANA_SOURCE)
    assert about.startswith(
        '<a href="https://ana.home/#/issues/am-videos/0465" target="_blank" rel="noopener">'
        "<span><b>am-videos · 0465</b>"
    )
    assert about.split("</a>", 1)[0].endswith("<small>Compare films</small>")


def test_a_question_stored_before_the_panel_link_gets_it_when_drawn(conn, http, monkeypatch):
    monkeypatch.delenv("INBOX_ANA_PANEL_URL", raising=False)
    request = validate_request({"title": "Old question", "control": CHOICE}, "ask")
    entry = store.create_entry(conn, "ask", request, engine="claude", session_id="s-panel")
    # The shape an ana agent's ask stored before this change: no url.
    conn.execute("UPDATE entries SET source = %s WHERE id = %s", (Jsonb(ANA_SOURCE), entry["id"]))
    _, detail = _get(http, f"/e/{entry['id']}")
    assert _source_row(detail).startswith(
        '<a href="https://ana.home/#/issues/am-videos/0465" target="_blank" rel="noopener"><span><b>am-videos · 0465</b>'
    )


def test_the_panel_address_is_a_setting_and_an_askers_url_wins(conn, http, monkeypatch):
    monkeypatch.setenv("INBOX_ANA_PANEL_URL", "https://panel.test/")
    assert _about(conn, http, ANA_SOURCE).startswith('<a href="https://panel.test/#/issues/am-videos/0465" ')
    own = {**ANA_SOURCE, "url": "https://example.test/items/465"}
    about = _about(conn, http, own)
    assert about.startswith('<a href="https://example.test/items/465" ')
    assert "panel.test" not in about


def test_a_report_about_an_ana_item_links_it_under_the_title(conn, http, monkeypatch):
    monkeypatch.delenv("INBOX_ANA_PANEL_URL", raising=False)
    request = validate_request({"title": "Films compared", "summary": "Done.", "source": ANA_SOURCE}, "post")
    entry = store.create_entry(conn, "post", request, script="cron")
    _, detail = _get(http, f"/e/{entry['id']}")
    assert _source_row(detail).startswith(
        '<a href="https://ana.home/#/issues/am-videos/0465" target="_blank" rel="noopener"><span><b>am-videos · 0465</b>'
    )
    # The row carries the link, so the old line at the bottom is gone (0181 R-12).
    assert "Open source" not in detail


def test_a_report_with_no_linkable_source_names_it_in_a_plain_line(conn, http):
    request = validate_request({"title": "Note", "summary": "Done.",
                                "source": {"kind": "file", "project": "agent-tools", "id": "README.md", "title": "Readme"}}, "post")
    entry = store.create_entry(conn, "post", request, script="cron")
    _, detail = _get(http, f"/e/{entry['id']}")
    assert _source_row(detail) == '<p class="source-line">agent-tools · README.md Readme</p>'
    assert 'class="links"' not in detail


def test_the_panel_link_escapes_project_and_id_and_needs_both(conn, http, monkeypatch):
    from agent_inbox import web

    monkeypatch.delenv("INBOX_ANA_PANEL_URL", raising=False)
    about = _about(conn, http, {**ANA_SOURCE, "project": "a b", "id": "0#1"})
    assert about.startswith('<a href="https://ana.home/#/issues/a%20b/0%231" ')

    # A stored source can lose its project: the entry had none to fill it from.
    request = validate_request({"title": "No project", "control": CHOICE}, "ask")
    entry = store.create_entry(conn, "ask", request, engine="claude", session_id="s-panel")
    conn.execute("UPDATE entries SET source = %s WHERE id = %s", (Jsonb({**ANA_SOURCE, "project": ""}), entry["id"]))
    _, detail = _get(http, f"/e/{entry['id']}")
    assert _source_row(detail) == '<p class="source-line">0465 Compare films</p>'


    # normalize_source never hands the page an ana item without an id, so the helper is checked directly.
    assert web._source_url({**ANA_SOURCE, "id": ""}) == ""
    assert web._source_url({key: value for key, value in ANA_SOURCE.items() if key != "id"}) == ""
    assert web._source_url({**ANA_SOURCE, "kind": "github-issue"}) == ""


@pytest.mark.parametrize("named_topic", [None, "tp-fixture"])
def test_unattended_question_shows_origin_without_a_delivery_session(conn, http, fake_registry, named_topic):
    def topic_path(*args):
        if "--topic=tp-fixture" in args:
            return [{"id": "tp-fixture", "kind": "topic", "title": "Explicit subject"}]
        assert args[1:] == ("--type=codex", "--session-id=source-thread")
        return [ROOT, PLAN]

    fake_registry.replies["topic-path"] = topic_path
    source = {"kind": "ana-issue", "project": "agent-tools", "id": "0099", "title": "Question source"}
    request = validate_request({
        "title": "Show unattended origin?", "source": source, "control": CHOICE, "topic": named_topic,
    }, "ask", script="autopilot")
    entry = store.create_entry(
        conn, "ask", request, script="autopilot", engine="codex",
        asker_identity={"origin_session_id": "source-thread"},
    )
    assert entry["asker"]["session_id"] is None
    _, feed = _get(http, "/")
    row = feed.split(f'href="/e/{entry["id"]}"', 1)[1].split("</a>", 1)[0]
    assert "Topic awareness" not in row
    _, detail = _get(http, f"/e/{entry['id']}")
    origin = detail.split('<div class="entry-origin">', 1)[1].split("</div>", 1)[0]
    assert "Working on: Topic awareness" in origin


def test_historical_link_only_source_is_visible_and_clickable(conn, http):
    request = validate_request({"title": "Open the historical report?", "control": CHOICE}, "ask")
    entry = store.create_entry(conn, "ask", request, engine="claude", session_id="s-source")
    conn.execute("UPDATE entries SET source = %s::jsonb WHERE id = %s",
                 ('{"kind":"report","url":"https://example.com/report"}', entry["id"]))
    _, detail = _get(http, f"/e/{entry['id']}")
    assert '<a href="https://example.com/report" target="_blank" rel="noopener">' in detail


def test_feed_row_hover_highlights_whole_item_css(conn, http):
    status, page = _get(http, "/")
    assert status == 200
    assert ".item:hover { background: var(--surf); }" in page
    assert ".item:hover .kb { box-shadow: 0 0 0 2px var(--surf); }" in page
    assert ".row:hover" not in page
    assert '.pane .row-body:has(.row[aria-current="page"]) { background: var(--line); }' in page
    assert '.pane .row-body:has(.row[aria-current="page"]) .kb { box-shadow: 0 0 0 2px var(--line); }' in page


def test_every_feed_row_and_entry_page_shows_copyable_id_outside_row_anchor(conn, http):
    from html.parser import HTMLParser

    class RowInteractiveCheck(HTMLParser):
        def __init__(self):
            super().__init__()
            self.in_row = 0
            self.nested_interactive: list[str] = []

        def handle_starttag(self, tag, attrs):
            attr_map = dict(attrs)
            cls = (attr_map.get("class") or "").split()
            if tag == "a" and "row" in cls:
                self.in_row += 1
                return
            if self.in_row:
                if tag in {"a", "button", "input", "select", "textarea", "details", "summary"} or "tabindex" in attr_map:
                    self.nested_interactive.append(tag)

        def handle_endtag(self, tag):
            if tag == "a" and self.in_row:
                self.in_row -= 1

    ask = store.create_entry(
        conn, "ask", validate_request({"title": "Open question", "control": CHOICE}, "ask"),
        engine="claude", session_id="s-ask", cwd="/x/agent-tools",
    )
    post = store.create_entry(
        conn, "post", validate_request({"title": "Unread report", "summary": "All good."}, "post"),
        script="cron", cwd="/x/agent-tools",
    )
    done = store.create_entry(
        conn, "ask", validate_request({"title": "Answered question", "control": CHOICE}, "ask"),
        engine="claude", session_id="s-done", cwd="/x/agent-tools",
    )
    store.answer(conn, done["id"], "a", via="web")
    b1 = store.create_entry(
        conn, "ask", validate_request({"title": "Blocker 1", "control": CHOICE, "blocker": "shared:lock"}, "ask"),
        engine="claude", session_id="s-b1", cwd="/x/agent-tools",
    )
    b2 = store.create_entry(
        conn, "ask", validate_request({"title": "Blocker 2", "control": CHOICE, "blocker": "shared:lock"}, "ask"),
        engine="claude", session_id="s-b2", cwd="/x/agent-tools",
    )

    for path, expected_ids in (
        ("/", [ask["id"], b1["id"], b2["id"]]),
        ("/?kind=post", [post["id"]]),
        ("/?history=1", [done["id"]]),
        (f"/e/{ask['id']}", [ask["id"], b1["id"], b2["id"]]),
    ):
        status, body = _get(http, path)
        assert status == 200, path
        checker = RowInteractiveCheck()
        checker.feed(body)
        assert checker.nested_interactive == [], (path, checker.nested_interactive)
        for eid in expected_ids:
            assert f'class="copy-id" data-copy="{eid}"' in body, (path, eid)
            assert f'<span class="id">{eid}</span>' in body, (path, eid)

    # Blocker cluster row renders a copy button for every question in the cluster.
    _, feed = _get(http, "/")
    items = re.findall(r'<li class="item">.*?</li>', feed, flags=re.S)
    cluster_item = next(item for item in items if b1["id"] in item)
    assert re.findall(r'class="copy-id" data-copy="([^"]+)"', cluster_item) == [b1["id"], b2["id"]]

    # Entry page header meta line uses the same copy control and includes the clipboard fallback.
    _, entry_page = _get(http, f"/e/{ask['id']}")
    meta_sub = re.search(r'<div class="meta sub">.*?</div>', entry_page, flags=re.S).group(0)
    assert f'class="copy-id" data-copy="{ask["id"]}"' in meta_sub
    assert 'document.execCommand("copy")' in entry_page
    assert "navigator.clipboard" in entry_page


def _files(tmp_path, *names):
    blobs = {".png": b"\x89PNG\r\n\x1a\n" + b"\x00" * 32, ".mp4": b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 16,
             ".mp3": b"ID3\x04\x00" + b"\x01" * 32, ".md": b"# notes\n"}
    for name in names:
        (tmp_path / name).write_bytes(blobs[Path(name).suffix])
    return artifacts.to_items([str(tmp_path / name) for name in names], None)


def _file_url(conn, entry_id, name):
    sha = {a["name"]: a["sha256"][:12] for a in store.get_entry(conn, entry_id)["artifacts"]}
    return html.escape(f"http://127.0.0.1:9/h/{entry_id}/a/{name}?h={sha[name]}")


def test_a_silent_frame_says_so_and_links_its_own_files(conn, http, tmp_path, monkeypatch):
    monkeypatch.setenv("INBOX_FRAME_ORIGIN", "http://127.0.0.1:9")
    e = store.create_entry(
        conn, "post",
        validate_request({
            "title": "Shots", "summary": "The first is [a-shot](artifact:a-shot.png).",
            "html": '<img src="artifact:b-shot.png">{{artifact:notes.md}}',
        }, "post"),
        script="ana", files=_files(tmp_path, "a-shot.png", "b-shot.png", "c-shot.png", "notes.md"),
    )
    _, page = _get(http, f"/e/{e['id']}")
    # The mention in the summary opens the viewer.
    assert 'data-image="a-shot.png" data-image-size="40">a-shot</a>' in page
    # The page, not the frame, knows each image's address.
    images = json.loads(html.unescape(re.search(r'data-images="([^"]+)"', page).group(1)))
    assert set(images) == {"a-shot.png", "b-shot.png", "c-shot.png"}
    assert images["b-shot.png"] == {"url": html.unescape(_file_url(conn, e["id"], "b-shot.png")), "size": 40}
    # Hidden until the frame stays silent: one line, the picture's page, and the files only it shows.
    fail = re.search(r'<p class="frame-fail" role="status" hidden>(.*?)</p>', page).group(1)
    assert fail.startswith("The picture did not load. ")
    assert f'href="http://127.0.0.1:9/h/{e["id"]}?v=0"' in fail
    assert re.findall(r">([^<]+)</a>", fail) == ["Open it in a new tab", "b-shot.png"]
    assert "watchFrame();" in page and 'inbox: "measure"' in page
    assert '<figure class="viewer-pic" hidden>' in page and 'class="viewer-open"' in page


def test_a_file_the_html_page_places_shows_once_and_the_rest_open_on_the_page(conn, http, tmp_path, monkeypatch):
    monkeypatch.setenv("INBOX_FRAME_ORIGIN", "http://127.0.0.1:9")
    e = store.create_entry(
        conn, "ask",
        validate_request({
            "title": "Which defects are real?", "control": CHOICE, "context": "What came before.",
            "html": '<img src="artifact:a-shot.png"><video src="artifact:b-clip.mp4"></video>{{artifact:notes.md}}'
                    '<script>const later = ["artifact:d-shot.png"]</script>',
        }, "ask"),
        engine="claude", session_id="s-gallery",
        files=_files(tmp_path, "a-shot.png", "b-clip.mp4", "c-shot.png", "d-shot.png", "e-voice.mp3", "list.md", "notes.md"),
    )
    _, page = _get(http, f"/e/{e['id']}")
    loose = _unplaced(page)
    # The page draws what nothing places, each with its name. A name only a script holds places nothing.
    assert re.findall(r"<figcaption>([^<]+)</figcaption>", loose) == ["c-shot.png", "d-shot.png", "e-voice.mp3"]
    url = _file_url(conn, e["id"], "c-shot.png")
    assert loose.count(f'<img src="{url}"') == 1
    assert f'href="{url}" target="_blank" rel="noopener" data-image="c-shot.png" data-image-size="40"' in loose
    assert f'<audio src="{_file_url(conn, e["id"], "e-voice.mp3")}" controls' in loose
    assert 'data-artifact="list.md"' in loose and "notes.md" not in loose
    # What the html page places is drawn there only: no gallery and no list of files.
    main = _main(page)
    assert main.index('<div class="frame">') < main.index('<div class="unplaced">')
    page_itself = main.split("<dialog", 1)[0].replace(loose, "")
    assert "<img" not in page_itself and "<video" not in page_itself and "<audio" not in page_itself
    assert 'class="gallery"' not in page and "Pictures and clips" not in page
    assert 'class="attachments"' not in page and "Attached files" not in page


def test_an_entry_with_files_and_no_html_page_draws_them_itself(conn, http, tmp_path):
    e = store.create_entry(
        conn, "post", validate_request({"title": "Shots"}, "post"), script="ana", files=_files(tmp_path, "shot.png"),
    )
    _, page = _get(http, f"/e/{e['id']}")
    assert "<figcaption>shot.png</figcaption>" in _unplaced(page)
    assert '<div class="frame">' not in page


def test_a_reply_that_names_a_text_file_places_it_and_a_picture_still_shows(conn, http, tmp_path):
    e = store.create_entry(conn, "ask", validate_request({"title": "Q", "control": CHOICE}, "ask"), engine="claude", session_id="s-1")
    files = _files(tmp_path, "one.png", "one.md", "two.md")
    store.add_reply(conn, e["id"], "The new one is artifact:one.png, its notes artifact:one.md", files=files)
    loose = _unplaced(_get(http, f"/e/{e['id']}")[1])
    assert "<figcaption>one.png</figcaption>" in loose and "two.md" in loose and "one.md" not in loose


def test_a_hosted_player_nothing_places_shows_open(conn, http):
    players = artifacts.to_items(None, ["demo=https://youtu.be/dQw4w9WgXcQ"])
    alone = store.create_entry(conn, "post", validate_request({"title": "Demo"}, "post"), script="ana", files=players)
    _, page = _get(http, f"/e/{alone['id']}")
    assert '<div class="frame">' in page and 'class="unplaced"' not in page
    # The text can only link it, so naming it there does not take the player away.
    named = validate_request({"title": "Demo", "detail": "![The demo](artifact:demo)"}, "post")
    linked = store.create_entry(conn, "post", named, script="ana", files=players)
    page = _get(http, f"/e/{linked['id']}")[1]
    assert '<div class="frame">' in page and 'class="unplaced"' not in page
    # Beside an html page, which owns the frame, it is a button to the site.
    paged = store.create_entry(
        conn, "post", validate_request({"title": "Demo", "html": "<p>x</p>"}, "post"), script="ana", files=players)
    loose = _unplaced(_get(http, f"/e/{paged['id']}")[1])
    assert 'href="https://www.youtube.com/watch?v=dQw4w9WgXcQ"' in loose and "Open demo on YouTube" in loose


def test_a_change_right_after_the_first_live_message_reaches_the_page(http, conn, monkeypatch):
    """The page asks for updates from its first message on, so the stream is listening before it sends that one."""
    connect = db.connect

    def slow_connect():  # a loaded machine: the gap where a change used to be lost
        time.sleep(0.5)
        return connect()

    monkeypatch.setattr("agent_inbox.db.connect", slow_connect)
    client = HTTPConnection(http[0], http[1], timeout=PATIENCE)
    client.request("GET", "/events")
    stream = client.getresponse()
    assert stream.readline() == b"data: refresh\n"
    assert stream.readline() == b"\n"
    made = store.create_entry(conn, "post", validate_request({"title": "Done", "summary": "It ran."}, "post"), script="t")
    # A socket timeout here is the lost change. It names its entry, so another entry's page stays put.
    assert stream.readline() == f"data: {made['id']}\n".encode()
    client.close()


def test_a_closed_page_gives_its_database_connection_back(http, conn, monkeypatch):
    """Every open page holds one of the store's connections, which all the inbox's programs share.
    A closed page used to hold its own until the next change, so a quiet inbox ran out of them."""
    monkeypatch.setattr("agent_inbox.web.STREAM_BEAT", 0.1)

    def listening() -> set[int]:
        rows = conn.execute("SELECT pid FROM pg_stat_activity WHERE datname = current_database() AND query LIKE 'LISTEN%'")
        return {row["pid"] for row in rows}

    before = listening()
    client = HTTPConnection(http[0], http[1], timeout=PATIENCE)
    client.request("GET", "/events")
    stream = client.getresponse()
    assert [stream.readline(), stream.readline()] == [b"data: refresh\n", b"\n"]
    # While it is open, the stream shows it is alive with a comment, which the page does not see as a change.
    assert [stream.readline(), stream.readline()] == [b": open\n", b"\n"]
    held = listening() - before
    assert len(held) == 1
    stream.close()
    client.close()
    give_up = time.monotonic() + PATIENCE
    while held & listening() and time.monotonic() < give_up:
        time.sleep(0.05)
    assert not held & listening()
