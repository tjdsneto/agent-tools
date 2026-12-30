import threading
from http.client import HTTPConnection

from agent_inbox import store
from agent_inbox.frame import make_server
from agent_inbox.validate import validate_request
from limits import PATIENCE

CHOICE = {"type": "choice", "options": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}]}


def get_frame(conn, path):
    server = make_server("127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address
    try:
        client = HTTPConnection(host, port, timeout=PATIENCE)
        client.request("GET", path)
        resp = client.getresponse()
        return resp.status, {k: v for k, v in resp.getheaders()}, resp.read().decode()
    finally:
        server.shutdown()
        server.server_close()


def test_frame_serves_the_agent_document(conn):
    e = store.create_entry(
        conn, "ask",
        validate_request({
            "title": "t",
            "html": "<p>diagram</p><a href=\"https://example.com\">x</a>",
            "control": CHOICE,
        }, "ask"),
        engine="claude", session_id="s-1",
    )
    status, headers, body = get_frame(conn, f"/h/{e['id']}")
    assert status == 200
    assert "<p>diagram</p>" in body
    assert '<base target="_blank">' in body
    assert "background: transparent" in body and "overflow: hidden" in body
    csp = headers["Content-Security-Policy"]
    assert "frame-ancestors http://127.0.0.1:8797" in csp
    assert "https://inbox.home" in csp and "https://inbox.localhost" in csp
    assert "sandbox allow-scripts allow-popups allow-same-origin" in csp
    assert "allow-forms" not in csp and "allow-top-navigation" not in csp
    assert "8797" not in body


def test_frame_unknown_id_is_404(conn):
    status, _, _ = get_frame(conn, "/h/ib-none")
    assert status == 404


def test_frame_serves_the_newest_page(conn):
    e = store.create_entry(
        conn, "ask", validate_request({"title": "t", "html": "<p>v1</p>", "control": CHOICE}, "ask"),
        engine="claude", session_id="s-1",
    )
    assert store.get_entry(conn, e["id"])["html_version"] == 0
    store.add_reply(conn, e["id"], "a note")
    reply = store.add_reply(conn, e["id"], "here is v2", html="<p>v2</p>")
    entry = store.get_entry(conn, e["id"])
    assert entry["html_version"] == reply["seq"]
    body = get_frame(conn, f"/h/{e['id']}?v={reply['seq']}")[2]
    assert "<p>v2</p>" in body and "<p>v1</p>" not in body
    # An update after the reply replaces the entry's own page, and that is now the newest.
    store.update_entry(conn, e["id"], {"html": "<p>v3</p>"})
    assert "<p>v3</p>" in get_frame(conn, f"/h/{e['id']}")[2]


def test_bridge_script_only_when_asked_and_open(conn):
    plain = store.create_entry(
        conn, "ask", validate_request({"title": "t", "html": "<p>x</p>", "control": CHOICE}, "ask"),
        engine="claude", session_id="s-1",
    )
    bridged = store.create_entry(
        conn, "ask", validate_request({"title": "t", "html": "<p>x</p>", "control": {**CHOICE, "bridge": True}}, "ask"),
        engine="claude", session_id="s-1",
    )
    plain_body = get_frame(conn, f"/h/{plain['id']}")[2]
    assert 'postMessage({ inbox: "height"' in plain_body
    assert 'postMessage({ inbox: "choice"' not in plain_body
    bridged_body = get_frame(conn, f"/h/{bridged['id']}")[2]
    assert 'postMessage({ inbox: "height"' in bridged_body
    assert 'postMessage({ inbox: "choice"' in bridged_body
    store.answer(conn, bridged["id"], "a", via="cli")
    closed = get_frame(conn, f"/h/{bridged['id']}")[2]
    assert 'postMessage({ inbox: "height"' in closed
    assert 'postMessage({ inbox: "choice"' not in closed
