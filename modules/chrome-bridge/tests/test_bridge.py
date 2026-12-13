import http.client
import json
import pathlib
import sys
import threading
import time
import urllib.error
import urllib.request

import pytest

MODULE = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(MODULE / "daemon"))

import bridge  # noqa: E402

EXT = "abcdefghijklmnopabcdefghijklmnop"
ORIGIN = f"chrome-extension://{EXT}"


@pytest.fixture
def server(tmp_path):
    # A real park is bridge.POLL_SECONDS (25s); the idle-poll cases would otherwise wait
    # that out. The 25s value itself is asserted separately, against the measured 30.0s
    # MV3 kill. server_close() is safe here and does not hang: daemon_threads means
    # ThreadingMixIn never tracks handler threads, so it cannot join one parked in
    # ticket.wait() — verified.
    srv = bridge.make_server(data_dir=tmp_path, extension_id=EXT, port=0, poll_seconds=1.0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    srv.base = f"http://127.0.0.1:{srv.server_address[1]}"
    srv.token = srv.bridge_token
    yield srv
    srv.shutdown()
    srv.server_close()


def call(url, data=None, headers=None, method=None):
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, method=method)
    for key, value in (headers or {}).items():
        req.add_header(key, value)
    if body:
        req.add_header("content-type", "application/json")
    with urllib.request.urlopen(req, timeout=5) as res:
        raw = res.read()
        return res.status, (json.loads(raw) if raw else None)


def test_health_reports_no_extension_parked(server):
    status, body = call(f"{server.base}/health")
    assert status == 200
    assert body["extension_parked"] is False
    assert body["queue_depth"] == 0


def test_health_is_readable_by_the_extension_too(server):
    """The popup's status line reads /health, and without host_permissions that fetch is a
    real CORS request — with no echo the extension gets the response but cannot read it."""
    req = urllib.request.Request(f"{server.base}/health")
    req.add_header("Origin", ORIGIN)
    with urllib.request.urlopen(req, timeout=5) as res:
        assert res.headers.get("Access-Control-Allow-Origin") == ORIGIN


def test_health_does_not_echo_a_foreign_origin(server):
    """/health is deliberately unauthenticated so `chrome-bridge status` can curl it, but a
    web page must still not be able to read the body."""
    req = urllib.request.Request(f"{server.base}/health")
    req.add_header("Origin", "https://evil.example")
    with urllib.request.urlopen(req, timeout=5) as res:
        assert res.headers.get("Access-Control-Allow-Origin") is None


def test_poll_without_origin_is_rejected(server):
    with pytest.raises(urllib.error.HTTPError) as err:
        call(f"{server.base}/poll")
    assert err.value.code == 403


def test_poll_with_wrong_origin_is_rejected(server):
    with pytest.raises(urllib.error.HTTPError) as err:
        call(f"{server.base}/poll", headers={"Origin": "https://evil.example"})
    assert err.value.code == 403


def test_cmd_without_token_is_rejected(server):
    with pytest.raises(urllib.error.HTTPError) as err:
        call(f"{server.base}/cmd", data={"name": "ping"})
    assert err.value.code == 401


def test_poll_returns_204_when_idle(server):
    status, _ = call(f"{server.base}/poll", headers={"Origin": ORIGIN})
    assert status == 204


def test_full_round_trip_cmd_to_reply(server):
    """A CLI command reaches a parked poll and its reply comes back to the caller."""
    replies = {}

    def cli():
        replies["out"] = call(
            f"{server.base}/cmd?token={server.token}", data={"name": "ping", "args": {}}
        )

    thread = threading.Thread(target=cli, daemon=True)
    thread.start()

    commands = []
    for _ in range(20):
        status, body = call(f"{server.base}/poll", headers={"Origin": ORIGIN})
        if status == 200 and body["commands"]:
            commands = body["commands"]
            break
    assert [c["name"] for c in commands] == ["ping"]

    call(
        f"{server.base}/reply",
        data={"id": commands[0]["id"], "result": {"pong": True}},
        headers={"Origin": ORIGIN},
    )
    thread.join(timeout=5)
    status, body = replies["out"]
    assert body["result"] == {"pong": True}


def test_command_queued_while_no_extension_drains_on_next_poll(server):
    """The behavior proved in the spike: Chrome away means queued, not rejected."""
    out = {}

    def cli():
        out["res"] = call(
            f"{server.base}/cmd?token={server.token}", data={"name": "ping", "args": {}}
        )

    thread = threading.Thread(target=cli, daemon=True)
    thread.start()

    status, body = call(f"{server.base}/poll", headers={"Origin": ORIGIN})
    assert status == 200 and len(body["commands"]) == 1

    call(
        f"{server.base}/reply",
        data={"id": body["commands"][0]["id"], "result": "ok"},
        headers={"Origin": ORIGIN},
    )
    thread.join(timeout=5)
    assert out["res"][1]["result"] == "ok"


def test_event_is_appended_to_the_journal(server, tmp_path):
    call(
        f"{server.base}/event",
        data={"event": "onCreated", "node": {"id": "5", "url": "https://a.com"}},
        headers={"Origin": ORIGIN},
    )
    files = list((tmp_path / "journal").glob("*.jsonl"))
    assert len(files) == 1
    record = json.loads(files[0].read_text(encoding="utf-8").splitlines()[0])
    assert record["event"] == "onCreated"
    assert record["node"]["url"] == "https://a.com"


def test_event_without_origin_is_rejected(server):
    with pytest.raises(urllib.error.HTTPError) as err:
        call(f"{server.base}/event", data={"event": "onCreated"})
    assert err.value.code == 403


def test_allowed_origin_is_echoed_so_the_extension_can_read_responses(server):
    """Measured in Task 0: without host_permissions the extension's fetch is a real CORS
    request, so it cannot read a response that carries no Access-Control-Allow-Origin."""
    req = urllib.request.Request(f"{server.base}/poll")
    req.add_header("Origin", ORIGIN)
    with urllib.request.urlopen(req, timeout=30) as res:
        assert res.headers.get("Access-Control-Allow-Origin") == ORIGIN


def test_wildcard_cors_is_never_sent(server):
    """The echo must be the pinned origin only. A wildcard would open the daemon to
    every page in the browser."""
    req = urllib.request.Request(f"{server.base}/poll")
    req.add_header("Origin", ORIGIN)
    with urllib.request.urlopen(req, timeout=30) as res:
        assert res.headers.get("Access-Control-Allow-Origin") != "*"


def test_disallowed_origin_gets_no_echo_and_is_refused(server):
    """A page must be refused server-side, not merely blocked by the browser."""
    with pytest.raises(urllib.error.HTTPError) as err:
        call(f"{server.base}/event", data={"event": "x"},
             headers={"Origin": "https://evil.example"})
    assert err.value.code == 403
    assert err.value.headers.get("Access-Control-Allow-Origin") is None


def test_preflight_is_answered_for_json_posts(server):
    """content-type: application/json is not CORS-safelisted, so /reply and /event get an
    OPTIONS preflight. Unanswered, every event and reply silently fails."""
    req = urllib.request.Request(f"{server.base}/event", method="OPTIONS")
    req.add_header("Origin", ORIGIN)
    req.add_header("Access-Control-Request-Method", "POST")
    req.add_header("Access-Control-Request-Headers", "content-type")
    with urllib.request.urlopen(req, timeout=5) as res:
        assert res.status in (200, 204)
        assert res.headers.get("Access-Control-Allow-Origin") == ORIGIN
        assert "content-type" in res.headers.get("Access-Control-Allow-Headers", "").lower()


def test_preflight_from_a_disallowed_origin_is_refused(server):
    req = urllib.request.Request(f"{server.base}/event", method="OPTIONS")
    req.add_header("Origin", "https://evil.example")
    req.add_header("Access-Control-Request-Method", "POST")
    with pytest.raises(urllib.error.HTTPError) as err:
        urllib.request.urlopen(req, timeout=5)
    assert err.value.code == 403


def test_park_stays_under_the_measured_mv3_kill():
    """Measured on Chrome 151: the service worker is killed at exactly 30.0s of no
    dispatched events, and outstanding I/O does not count. A park at or above 30 kills the
    worker every cycle."""
    assert bridge.POLL_SECONDS < 30


def test_commands_are_not_lost_when_a_poll_dies_before_delivery(server):
    """The bug Task 0's measurement exposed: the worker dies at 30.0s mid-park, so a poll
    can be handed commands that never arrive. They must return to the queue.

    The ordering here is the whole test. The command must arrive *after* the connection is
    already dead, because that is the real MV3 sequence — the worker is killed while
    parked and idle, and a command shows up later. Submitting first (so the poll is
    answered while the socket is still open) exercises nothing: the daemon writes
    successfully and the client merely throws the reply away.
    """
    server.poll_seconds = 20  # keep the park open while this test orchestrates

    # 1. Park a poll on an empty queue, so it is genuinely blocked in drain().
    conn = http.client.HTTPConnection(server.server_address[0], server.server_address[1],
                                      timeout=30)
    conn.putrequest("GET", "/poll")
    conn.putheader("Origin", ORIGIN)
    conn.endheaders()
    for _ in range(200):
        if call(f"{server.base}/health")[1]["extension_parked"]:
            break
        time.sleep(0.02)
    else:
        pytest.fail("poll never parked")

    # 2. The worker dies mid-park.
    conn.close()
    time.sleep(0.3)  # let the hang-up reach the daemon

    # 3. Only now does a command arrive, waking the dead poll's drain().
    out = {}

    def cli():
        out["res"] = call(
            f"{server.base}/cmd?token={server.token}", data={"name": "ping", "args": {}}
        )

    thread = threading.Thread(target=cli, daemon=True)
    thread.start()

    # The dead poll took the command off the queue. It must have put it back.
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        if call(f"{server.base}/health")[1]["queue_depth"] == 1:
            break
        time.sleep(0.05)
    else:
        pytest.fail("the dead poll swallowed the command instead of requeueing it")

    # 4. A healthy poll receives it and the original caller finally gets its reply.
    status, body = call(f"{server.base}/poll", headers={"Origin": ORIGIN})
    assert status == 200 and len(body["commands"]) == 1
    call(f"{server.base}/reply",
         data={"id": body["commands"][0]["id"], "result": "recovered"},
         headers={"Origin": ORIGIN})
    thread.join(timeout=10)
    assert out["res"][1]["result"] == "recovered"


def test_malformed_content_length_is_a_400_not_a_dropped_connection(server):
    """int('abc') used to raise out of the handler, killing the connection with no
    response at all — the caller saw an empty read rather than an error."""
    conn = http.client.HTTPConnection(server.server_address[0], server.server_address[1],
                                      timeout=5)
    conn.putrequest("POST", "/event")
    conn.putheader("Origin", ORIGIN)
    conn.putheader("content-type", "application/json")
    conn.putheader("content-length", "abc")
    conn.endheaders()
    res = conn.getresponse()
    assert res.status == 400
    conn.close()


def test_a_rejection_ends_the_connection_so_its_unread_body_cannot_corrupt_the_next_request(
    server,
):
    """Rejections answer before reading the body. On a keep-alive connection those unread
    bytes would be parsed as the next request line — measured, the follow-up request came
    back as '400 Bad request syntax'."""
    conn = http.client.HTTPConnection(server.server_address[0], server.server_address[1],
                                      timeout=5)
    body = json.dumps({"event": "x"}).encode()
    conn.putrequest("POST", "/event")
    conn.putheader("Origin", "https://evil.example")
    conn.putheader("content-type", "application/json")
    conn.putheader("content-length", str(len(body)))
    conn.endheaders()
    conn.send(body)
    res = conn.getresponse()
    assert res.status == 403
    res.read()
    assert res.will_close, "a rejection must not leave its undrained body on a live connection"
    conn.close()


def test_health_uptime_is_computed_not_hardcoded(server):
    """Two adjacent calls would both pass a `second >= first` check even for a constant,
    so wind the recorded start time back and assert the response follows it."""
    _, before = call(f"{server.base}/health")
    assert isinstance(before["uptime_seconds"], int)
    assert before["uptime_seconds"] >= 0

    server.started_monotonic -= 60
    _, after = call(f"{server.base}/health")
    assert after["uptime_seconds"] >= before["uptime_seconds"] + 59


def test_health_reports_no_poll_ever_seen_as_none(server):
    _, body = call(f"{server.base}/health")
    assert body["last_poll_seconds_ago"] is None


def test_health_remembers_a_poll_after_it_returns(server):
    """The flap this guards: extension_parked is false between 25s poll cycles, so a
    status command gating on it alone would intermittently claim Chrome is silent."""
    call(f"{server.base}/poll", headers={"Origin": ORIGIN})  # 204 after poll_seconds

    _, body = call(f"{server.base}/health")
    assert body["extension_parked"] is False, "no poll is parked once it has returned"
    assert body["last_poll_seconds_ago"] is not None
    assert body["last_poll_seconds_ago"] < 5


def test_extension_facing_responses_all_echo_the_origin(server):
    """Nothing else catches a dropped echo: urllib ignores CORS, so a missing header
    passes every body-level test and breaks only inside a real browser."""
    _, body = call(f"{server.base}/health")  # prime nothing; just ensure server is up
    assert body is not None

    req = urllib.request.Request(
        f"{server.base}/event", data=json.dumps({"event": "onCreated"}).encode(),
        method="POST",
    )
    req.add_header("Origin", ORIGIN)
    req.add_header("content-type", "application/json")
    with urllib.request.urlopen(req, timeout=5) as res:
        assert res.headers.get("Access-Control-Allow-Origin") == ORIGIN

    req = urllib.request.Request(
        f"{server.base}/reply", data=json.dumps({"id": 999999, "result": 1}).encode(),
        method="POST",
    )
    req.add_header("Origin", ORIGIN)
    req.add_header("content-type", "application/json")
    with urllib.request.urlopen(req, timeout=5) as res:
        assert res.headers.get("Access-Control-Allow-Origin") == ORIGIN


def test_poll_response_carrying_commands_echoes_the_origin(server):
    """The 204 path is covered elsewhere; this covers the 200-with-commands path, which
    is the one the extension actually needs to read."""
    threading.Thread(
        target=lambda: call(
            f"{server.base}/cmd?token={server.token}", data={"name": "ping", "args": {}}
        ),
        daemon=True,
    ).start()

    for _ in range(30):
        req = urllib.request.Request(f"{server.base}/poll")
        req.add_header("Origin", ORIGIN)
        with urllib.request.urlopen(req, timeout=30) as res:
            if res.status == 200:
                assert res.headers.get("Access-Control-Allow-Origin") == ORIGIN
                return
        time.sleep(0.05)
    raise AssertionError("never got a 200 poll response carrying commands")


def test_cmd_without_a_name_is_a_400(server):
    with pytest.raises(urllib.error.HTTPError) as err:
        call(f"{server.base}/cmd?token={server.token}", data={"args": {}})
    assert err.value.code == 400


def test_cmd_is_refused_with_503_when_the_queue_is_full(server):
    """Bounded queue: the daemon must refuse rather than grow without limit."""
    server.bus.max_depth = 1
    threading.Thread(
        target=lambda: call(
            f"{server.base}/cmd?token={server.token}", data={"name": "first", "args": {}}
        ),
        daemon=True,
    ).start()
    for _ in range(50):
        if server.bus.pending_count() >= 1:
            break
        time.sleep(0.02)

    with pytest.raises(urllib.error.HTTPError) as err:
        call(f"{server.base}/cmd?token={server.token}", data={"name": "second", "args": {}})
    assert err.value.code == 503


def test_health_reports_the_version_the_poll_declared(server):
    """The extension declares its version on every poll so a stale extension is detectable
    without a round trip. Before any poll it is unknown, not guessed."""
    _, before = call(f"{server.base}/health")
    assert before["extension_version"] is None
    assert before["daemon_version"]

    call(f"{server.base}/poll?v=9.9.9", headers={"Origin": ORIGIN})

    _, after = call(f"{server.base}/health")
    assert after["extension_version"] == "9.9.9"


def test_a_poll_without_a_version_leaves_the_last_known_one(server):
    """An older extension omits ?v= entirely; that must not erase what we already know."""
    call(f"{server.base}/poll?v=1.2.3", headers={"Origin": ORIGIN})
    call(f"{server.base}/poll", headers={"Origin": ORIGIN})

    _, health = call(f"{server.base}/health")
    assert health["extension_version"] == "1.2.3"


def test_the_changelog_and_manifest_agree_on_the_version():
    """Bumping one without the other is the failure mode this guards: the changelog is how
    a reader learns what a version contains, and the manifest is what Chrome reports."""
    import pathlib
    import re

    root = pathlib.Path(__file__).resolve().parents[1]
    manifest = json.loads((root / "extension/manifest.json").read_text(encoding="utf-8"))
    changelog = (root / "extension/CHANGELOG.md").read_text(encoding="utf-8")

    headings = re.findall(r"^## (\d+\.\d+\.\d+)", changelog, re.MULTILINE)
    assert headings, "no version headings in CHANGELOG.md"
    assert headings[0] == manifest["version"], (
        f"manifest is {manifest['version']} but the newest changelog entry is {headings[0]}"
    )
