"""The React app's page and files, and the routes its page posts to."""
from __future__ import annotations

import json
import threading
from http.client import HTTPConnection

import pytest

from agent_inbox import store, web, webapp
from agent_inbox.validate import validate_request
from entry_states import CHOICE
from limits import PATIENCE

HOST = "127.0.0.1"
JSON = {"Accept": "application/json"}


@pytest.fixture
def http(conn, monkeypatch):
    monkeypatch.setenv("INBOX_ALLOW_INSECURE", "1")
    server = web.make_server(HOST, 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_address
    server.shutdown()
    server.server_close()


@pytest.fixture
def built(monkeypatch, tmp_path):
    """A build of one page and one file, so these tests need no Node."""
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>Built</title>")
    (dist / "assets" / "index-abc123.js").write_text("1")
    (dist / "secret.txt").write_text("not served")
    monkeypatch.setattr(webapp, "DIST", dist)


def _add(conn, kind="ask", **request) -> str:
    request = {"title": "Which day?", **({"control": CHOICE} if kind == "ask" else {}), **request}
    return store.create_entry(conn, kind, validate_request(request, kind), engine="codex", session_id="s-1")["id"]


def _send(http, method, path, body=None, headers=None):
    client = HTTPConnection(*http, timeout=PATIENCE)
    kind = {"Content-Type": "application/x-www-form-urlencoded"} if method == "POST" else {}
    client.request(method, path, body=body, headers={**kind, **(headers or {})})
    response = client.getresponse()
    return response.status, response.headers, response.read().decode()


def test_the_page_is_the_same_for_every_entry_and_asked_again_each_time(http, built):
    # /next/e/ is where the page was before /e/ served it. An address kept from then still opens it.
    for path in ("/e/ib-one", "/e/ib-two?kind=post", "/next/e/ib-one"):
        status, headers, body = _send(http, "GET", path)
        assert (status, body) == (200, "<!doctype html><title>Built</title>")
        assert headers["Content-Type"].startswith("text/html") and headers["Cache-Control"] == "no-cache"


def test_a_built_file_is_served_for_good_under_its_name(http, built):
    status, headers, body = _send(http, "GET", "/next/assets/index-abc123.js")
    assert (status, body) == (200, "1") and "javascript" in headers["Content-Type"]
    assert "immutable" in headers["Cache-Control"]


@pytest.mark.parametrize("name", ["missing.js", "../secret.txt", "..%2fsecret.txt", ".hidden", "", "a/b.js"])
def test_nothing_else_is_served(http, built, name):
    assert _send(http, "GET", f"/next/assets/{name}")[0] == 404


def test_without_a_build_the_address_says_so_and_the_entry_page_still_works(conn, http, monkeypatch, tmp_path):
    monkeypatch.setattr(webapp, "DIST", tmp_path / "none")  # as on a machine that never ran the build
    entry = _add(conn)
    status, _, body = _send(http, "GET", f"/next/e/{entry}")
    assert status == 503 and "not built" in body and f"/e/{entry}" in body
    status, _, body = _send(http, "GET", f"/e/{entry}")
    assert status == 200 and "Which day?" in body


def test_the_picked_project_and_order_are_remembered_from_the_page(http, built):
    status, headers, _ = _send(http, "GET", "/e/ib-one?project=weather&kind=post")
    assert status == 303 and headers["Location"] == "/e/ib-one?kind=post" and "ib_project=weather" in headers["Set-Cookie"]
    assert "ib_sort=newest" in _send(http, "GET", "/e/ib-one?sort=newest")[1]["Set-Cookie"]


def test_an_answer_asked_for_in_json_says_which_questions_it_answered(conn, http):
    entry = _add(conn)
    status, headers, body = _send(http, "POST", f"/e/{entry}/answer", "value=now&comment=ok", JSON)
    assert status == 200 and headers["Content-Type"] == "application/json" and json.loads(body) == {"answered": [entry]}
    assert store.get_entry(conn, entry)["answer"]["value"] == "now"


def test_an_answer_on_a_shared_blocker_names_them_all(conn, http):
    source = {"kind": "ana-issue", "project": "demo", "id": "0001", "title": "The key"}
    both = [_add(conn, title=title, blocker="demo-key", source=source) for title in ("One?", "Two?")]
    _, _, body = _send(http, "POST", f"/e/{both[0]}/answer", "value=now", JSON)
    assert sorted(json.loads(body)["answered"]) == sorted(both)


@pytest.mark.parametrize(("path", "body", "status"), [
    ("answer", "value=", 400), ("answer", "value=nope", 400), ("review", "verdict=nope", 400), ("followup", "text=", 400),
])
def test_a_refused_post_gives_its_reason_in_json(conn, http, path, body, status):
    entry = _add(conn)
    got, headers, said = _send(http, "POST", f"/e/{entry}/{path}", body, JSON)
    assert got == status and headers["Content-Type"] == "application/json" and json.loads(said)["error"]


def test_a_second_answer_is_a_conflict_and_a_missing_entry_is_not_found(conn, http):
    entry = _add(conn)
    _send(http, "POST", f"/e/{entry}/answer", "value=now", JSON)
    status, _, said = _send(http, "POST", f"/e/{entry}/answer", "value=wait", JSON)
    assert status == 409 and json.loads(said)["error"]
    status, _, said = _send(http, "POST", "/e/ib-nope/dismiss", "", JSON)
    assert status == 404 and json.loads(said)["error"]


def test_a_form_post_still_gets_a_page(conn, http):
    status, headers, _ = _send(http, "POST", f"/e/{_add(conn)}/answer", "value=now")
    assert status == 303 and headers["Location"] == "/"


def test_reading_a_report_marks_it_and_nothing_else_changes(conn, http):
    report, question = _add(conn, "post", title="It shipped"), _add(conn)
    assert json.loads(_send(http, "POST", f"/e/{report}/read", "", JSON)[2]) == {"state": "read"}
    assert store.get_entry(conn, report)["state"] == "read"
    store.archive(conn, report)
    for entry, state in ((report, "archived"), (question, "open")):
        assert json.loads(_send(http, "POST", f"/e/{entry}/read", "", JSON)[2]) == {"state": state}
        assert store.get_entry(conn, entry)["state"] == state


@pytest.mark.parametrize("action", ["answer", "dismiss", "followup", "improve", "review", "read", "rating"])
@pytest.mark.parametrize("origin", ["null", "frame"])
def test_the_agents_frame_cannot_post(conn, http, monkeypatch, action, origin):
    frame = "http://127.0.0.1:8798"
    monkeypatch.setenv("INBOX_FRAME_ORIGIN", frame)
    entry = _add(conn, "post" if action == "read" else "ask")
    before = store.get_entry(conn, entry)
    status, _, said = _send(
        http, "POST", f"/e/{entry}/{action}", "value=now&text=hello&verdict=worked&rating=up", {**JSON, "Origin": frame if origin == "frame" else origin},
    )
    assert status == 403 and json.loads(said) == {"error": "cross-site request refused"}
    assert store.get_entry(conn, entry) == before
