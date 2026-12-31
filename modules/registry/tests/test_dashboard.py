import json
import os
import struct
import threading
import urllib.error
import urllib.request
import zlib

import pytest

from agent_registry import ops
from agent_registry.dashboard import _warn_if_non_loopback, make_server


@pytest.fixture
def board_url():
    httpd = make_server("127.0.0.1", 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


@pytest.mark.parametrize("page", ["/", "/session/s-1", "/inspect"])
def test_every_page_links_the_app_icon(board_url, page):
    head = urllib.request.urlopen(board_url + page).read().decode().split("</head>")[0]
    assert '<link rel="icon" type="image/svg+xml" href="/favicon.svg">' in head
    assert '<link rel="apple-touch-icon" href="/apple-touch-icon.png">' in head


@pytest.mark.parametrize(("path", "media_type", "signature"), [
    ("/favicon.svg", "image/svg+xml", b"<svg"),
    ("/favicon.ico", "image/x-icon", b"\x00\x00\x01\x00"),
    ("/apple-touch-icon.png", "image/png", b"\x89PNG\r\n\x1a\n"),
])
def test_icon_addresses_answer_with_an_image(board_url, path, media_type, signature):
    with urllib.request.urlopen(board_url + path) as response:
        assert response.status == 200
        assert response.headers["Content-Type"] == media_type
        assert response.read().startswith(signature)


def test_apple_touch_icon_is_a_full_opaque_square(board_url):
    # The phone and the Cockpit round the corners themselves.
    png = urllib.request.urlopen(board_url + "/apple-touch-icon.png").read()
    width, height, depth, color_type = struct.unpack(">IIBB", png[16:26])
    assert width == height >= 180
    assert (depth, color_type) == (8, 2), "8-bit RGB: no alpha channel"
    assert b"tRNS" not in png
    start = png.index(b"IDAT")
    size = struct.unpack(">I", png[start - 4:start])[0]
    # Bytes 1-3 are the top-left pixel: nothing precedes it, so no PNG filter changes it.
    corner = zlib.decompressobj().decompress(png[start + 4:start + 4 + size], 4)[1:]
    assert corner == b"\x24\x30\x48", "the tile's blue reaches the corner"


def test_board_listens_for_writes_and_polls_slowly():
    from pathlib import Path

    html = (
        Path(__file__).resolve().parents[1]
        / "src"
        / "agent_registry"
        / "static"
        / "dashboard.html"
    ).read_text(encoding="utf-8")
    assert "new EventSource" in html
    assert '"/api/events"' in html or "'/api/events'" in html
    assert "const POLL_MS = 30000" in html
    assert "seenRev" in html
    assert "if (polling)" in html


def test_api_live_and_archive(tmp_registry):
    s = ops.register(agent_type="cursor", session_id="a", directory="/Users/x/projects/lindris")
    ops.update(s.registry_id, status="blocked", summary="need input")
    ops.unregister(s.registry_id)
    httpd = make_server("127.0.0.1", 0)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    try:
        live = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/api/live").read())
        assert "active" in live and "stale" in live and "attention" in live
        arch = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/api/archive").read())
        assert arch["events"][0]["reason"] == "unregister"
        assert "registry_id" not in arch["events"][0]["session"]
        assert arch["corrupt"] is False
        home = urllib.request.urlopen(f"http://127.0.0.1:{port}/").read().decode()
        assert "agent-registry" in home
        assert "Copy session id" in home
        assert "data-copy=" in home
    finally:
        httpd.shutdown()


def test_api_archive_corrupt_flag(tmp_registry):
    from agent_registry import archive

    archive.archive_path().write_text("not-json\n", encoding="utf-8")
    httpd = make_server("127.0.0.1", 0)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    try:
        arch = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/api/archive").read())
        assert arch["events"] == []
        assert arch["corrupt"] is True
    finally:
        httpd.shutdown()


def test_make_server_binds_loopback():
    httpd = make_server("127.0.0.1", 0)
    try:
        assert httpd.server_address[0] == "127.0.0.1"
        assert httpd.server_address[1] > 0
    finally:
        httpd.server_close()


def test_warn_if_non_loopback(capsys):
    _warn_if_non_loopback("0.0.0.0")
    err = capsys.readouterr().err
    assert "WARNING" in err
    assert "0.0.0.0" in err


def test_api_live_corrupt_flag(tmp_registry):
    tmp_registry.write_text("{not json", encoding="utf-8")
    httpd = make_server("127.0.0.1", 0)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    try:
        live = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/api/live").read())
        assert live["active"] == []
        assert live["stale"] == []
        assert live["attention"] == []
        assert live["corrupt"] is True
    finally:
        httpd.shutdown()


def test_archive_events_include_project(tmp_registry):
    s = ops.register(
        agent_type="cursor",
        session_id="a",
        directory="/Users/x/projects/lindris",
    )
    ops.unregister(s.registry_id)
    httpd = make_server("127.0.0.1", 0)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    try:
        arch = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/api/archive").read())
        assert arch["events"][0]["session"]["project"] == "lindris"
    finally:
        httpd.shutdown()

    httpd = make_server("127.0.0.1", 0)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    try:
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/archive?limit=-1")
            raise AssertionError("expected HTTPError")
        except urllib.error.HTTPError as e:
            assert e.code == 400
            body = json.loads(e.read())
            assert "error" in body
    finally:
        httpd.shutdown()


def test_board_actions_in_script(tmp_registry):
    from agent_registry.daemon import make_daemon

    claude = ops.register(
        agent_type="claude", session_id="c1", directory="/Users/x/projects/lindris", pid=os.getpid()
    )
    ops.register(
        agent_type="codex",
        session_id="x1",
        directory="/Users/x/projects/lindris",
        parent_session_id="c1",
    )
    httpd = make_server("127.0.0.1", 0)
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    daemon = make_daemon("127.0.0.1", 0)
    daemon_port = daemon.server_address[1]
    threading.Thread(target=daemon.serve_forever, daemon=True).start()
    try:
        home = urllib.request.urlopen(f"http://127.0.0.1:{port}/").read().decode()
        script = home[home.index("<script"):]
        # Engine marks keyed by lowercase agent_type.
        assert 'class="engine engine-' in script
        assert "agent_type" in script
        for mark in ("claude:", "codex:", "cursor:"):
            assert mark in script
        assert "m4.7144 15.9555" in script
        assert "M22.2819 9.8211" in script
        assert "M11.503.131" in script
        assert "side-resize" in home
        assert "function dirsFor" in script
        assert "function processOpen" in script
        assert "cursor_open" in script
        assert "function dotStatus" in script
        # Vocabulary: no old lifecycle words in the served board
        for banned in (">Live<", ">Stopped<", ">Running<", "No process open"):
            assert banned not in home and banned not in script
        assert ">Open<" in home or ">Open<" in script
        assert ">Closed<" in home or ">Closed<" in script
        assert "All Open" in home or "All Open" in script
        # Navigation hooks
        assert "All Open" in script or 'navRow("all-open"' in script or "all-open" in script
        assert 'selectedProject === "all-open"' in script
        assert 'navRow("all-open", "All Open"' in script
        assert "Other worktrees" in script
        assert "function isWorktreeLeaf" in script
        assert "function worktreeParentKey" in script
        assert "/.worktrees/" in script
        assert "nav-row.child" in home or "opts.child" in script or '{ child: true }' in script
        assert 'id="tabs"' in home
        assert 'getElementById("tabs")' in script
        assert 'classList.toggle("hidden", allOpen)' in script
        assert "group-by" in home.lower() or "groupby" in script.lower() or "LS_GROUP" in script
        assert 'id="group-by"' in home
        assert "agent-registry.groupBy.allOpen" in script
        assert "agent-registry.groupBy.project" in script
        assert "Latest activity" in home
        assert "By project" in home
        assert "By turn status" in home
        assert 'data-group="latest"' in home
        assert 'data-group="project"' in home
        assert 'data-group="status"' in home
        assert "function renderGroupedSections" in script
        assert "function sortByLatest" in script
        # Usage rendered only when present.
        assert "if (sess.tokens)" in script
        assert "input_tokens" in script and "output_tokens" in script
        assert "total_tokens" in script
        assert "if (sess.cpu_percent != null)" in script
        assert "cpu_percent" in script and "memory_bytes" in script
        # Action buttons and ops.
        for label in ("Kill", "Send Message", "Open"):
            assert f'actionBtn("{label}"' in script
        assert 'actionBtn("Resume"' in script
        assert 'if (!sess.pid) return ""' in script
        assert "function killBtn" in script
        assert "function deleteBtn" in script
        assert "TRASH_SVG" in script
        assert 'if (processOpen(sess)) return ""' in script
        assert "delete_session" in script and "kill_session" in script
        assert "send_session" in script
        assert "open_workspace" in script
        assert "Remove from board" in script
        assert "interrupt_reason" in script
        assert 'if (reason === "rate_limit") return "out of tokens"' in script
        assert "function interruptLabel" in script
        assert "function outOfTokensMark" in script
        assert 'class="token-stop"' in script
        assert 'aria-label="Out of tokens"' in script
        assert 'sess.interrupt_reason === "rate_limit"' in script
        assert 'return "out-of-tokens"' in script
        assert 'st === "out-of-tokens"' in script
        assert '? "paused"' in script
        assert 'return "Paused"' in script
        assert 'id="send-modal"' in home
        assert "openSendModal" in script
        assert "sendSuccessToast" in script
        assert "Can't send into a live Cursor IDE chat" in script
        assert 'type === "cursor"' in script or "type === 'cursor'" in script
        assert "Send Message is only for live sessions" in script
        assert "prompt(" not in script
        # Cursor still shows the control, but disabled (no data-act when disabled).
        assert 'actionBtn("Send Message"' in script
        assert "confirm(" not in script
        assert "session_id: sess.session_id" in script
        assert "registry_id" not in script
        assert '"Content-Type": "application/json"' in script
        assert "/api/command" in script
        # Engine communicated by icon only — no agent_type word in metaBits.
        assert "else if (sess.agent_type)" not in script
        assert 'class="label">model</span>' in script
        assert ".usage .sep" in home
        assert "document.hidden && revealed" in script
        # Nesting stays on buildForest / parent_session_id.
        assert "function buildForest" in script
        assert "parent_session_id" in script
        assert "buildForest(items)" in script
        from agent_registry import __version__
        assert f'const APP_VERSION = "{__version__}"' in script
        assert "function renderProjects" in script
        assert "Loading" in home

        live = json.loads(
            urllib.request.urlopen(f"http://127.0.0.1:{daemon_port}/api/live").read()
        )
        rows = {s["session_id"]: s for s in live["active"]}
        assert rows["x1"]["parent_session_id"] == "c1"
        assert rows["c1"]["pid"] == os.getpid()
        for row in rows.values():
            assert "registry_id" not in row
            if "tokens" in row:
                assert isinstance(row["tokens"], dict)
    finally:
        httpd.shutdown()
        daemon.shutdown()
        daemon.server_close()
    assert claude.registry_id


def _js_function(script, name):
    start = script.index(f"function {name}(")
    depth = 0
    for i in range(script.index("{", start), len(script)):
        if script[i] == "{":
            depth += 1
        elif script[i] == "}":
            depth -= 1
            if depth == 0:
                return script[start : i + 1]
    raise AssertionError(f"unterminated function {name}")


def test_board_row_shows_pid_only_when_known(tmp_registry):
    import shutil
    import subprocess

    import pytest

    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    httpd = make_server("127.0.0.1", 0)
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        home = urllib.request.urlopen(f"http://127.0.0.1:{port}/").read().decode()
    finally:
        httpd.shutdown()
    script = home[home.index("<script"):]
    funcs = "\n".join(_js_function(script, n) for n in ("esc", "interruptLabel", "metaBits"))
    rows = [
        {"status": "working", "model": "opus", "pid": 4242},
        {"status": "working", "model": "opus"},
        {"status": "working", "pid": "4242"},
        {"status": "working", "pid": 0},
    ]
    program = funcs + "\nconsole.log(JSON.stringify(" + json.dumps(rows) + ".map((s) => metaBits(s))));"
    out = subprocess.run([node, "-e", program], capture_output=True, text=True, check=True)
    with_pid, without_pid, string_pid, zero_pid = json.loads(out.stdout)
    assert '<span class="label">pid</span>4242</span>' in with_pid
    for html in (without_pid, string_pid, zero_pid):
        assert "pid" not in html


def test_board_renders_intent_and_topic(tmp_registry):
    httpd = make_server("127.0.0.1", 0)
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        home = urllib.request.urlopen(f"http://127.0.0.1:{port}/").read().decode()
    finally:
        httpd.shutdown()
    script = home[home.index("<script"):]
    assert "function intentLine" in script
    assert "sess.intent" in script and "sess.topic" in script
    # null-safe: no intent -> no line; no topic -> intent only
    assert "if (!intent) return" in script
    assert 'class="meta intent-line"' in script
    assert "intentLine(sess) +" in script
    # agent-written titles go through esc()
    assert "esc(intent)" in script and "esc(topic)" in script
    assert "intent-line" in home[: home.index("<script")]


def test_linked_session_lookup_includes_live_idle_and_archived_sessions(tmp_registry, capsys):
    from agent_registry import cli, topics

    live = ops.register(agent_type="cursor", session_id="live", directory="/projects/one")
    ops.update(live.registry_id, status="working")
    topics.set_intent("cursor", "live", "Prepare release")
    ops.register(agent_type="cursor", session_id="idle", directory="/projects/two", title="Waiting")
    ended = ops.register(agent_type="cursor", session_id="ended", directory="/projects/three", title="Finished")
    ops.unregister(ended.registry_id)

    with make_server("127.0.0.1", 0) as httpd:
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{httpd.server_address[1]}"
        try:
            with urllib.request.urlopen(f"{url}/api/sessions?id=live&id=idle&id=ended&id=missing") as response:
                sessions = json.load(response)["sessions"]
            assert {sid: row["state"] for sid, row in sessions.items()} == {
                "live": "live", "idle": "idle", "ended": "ended",
            }
            assert sessions["live"] == {
                "session_id": "live", "agent_type": "cursor", "project": "one",
                "title": "Prepare release", "last_ping": sessions["live"]["last_ping"], "state": "live",
            }
            assert sessions["live"]["last_ping"] and sessions["ended"]["last_ping"]
            assert sessions["idle"]["title"] == "Waiting"
            with urllib.request.urlopen(f"{url}/?session=ended") as response:
                page = response.read().decode()
                assert response.geturl() == f"{url}/session/ended"
            assert "← Board" in page
            assert "/api/session" in page
            assert 'id="projects"' not in page
            assert cli.main(["session-origins", "--", "live", "idle", "ended", "missing"]) == 0
            assert json.loads(capsys.readouterr().out) == {"sessions": sessions}
        finally:
            httpd.shutdown()


def test_session_page_routes_and_redirect(tmp_registry):
    import http.client

    with make_server("127.0.0.1", 0) as httpd:
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        port = httpd.server_address[1]
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            conn.request("GET", "/?session=abc-123")
            resp = conn.getresponse()
            resp.read()
            assert resp.status == 302
            assert resp.getheader("Location") == "/session/abc-123"
            conn.close()

            for path in ("/session/abc-123", "/session?id=abc-123", "/session"):
                html = urllib.request.urlopen(f"http://127.0.0.1:{port}{path}").read().decode()
                assert "← Board" in html
                assert "/api/session" in html
                assert 'id="projects"' not in html
                assert "All Open" not in html

            board = urllib.request.urlopen(f"http://127.0.0.1:{port}/?session=").read().decode()
            assert 'id="projects"' in board
        finally:
            httpd.shutdown()


def test_api_session_live_idle_ended_and_unknown(tmp_registry, monkeypatch):
    from agent_registry import topics, usage

    monkeypatch.setattr(
        usage,
        "tokens_for",
        lambda sess: (
            {"input_tokens": 1200, "output_tokens": 300, "cache_read_input_tokens": 4000, "cache_creation_input_tokens": 500}
            if sess.get("agent_type") == "claude"
            else None
        ),
    )
    monkeypatch.setattr(
        usage,
        "sample_process",
        lambda pid: {"cpu_percent": 2.5, "memory_bytes": 128 * 1024 * 1024} if pid == os.getpid() else None,
    )

    live = ops.register(
        agent_type="claude",
        session_id="live-1",
        directory="/projects/alpha",
        model="claude-opus-4",
        title="Build session page",
        pid=os.getpid(),
    )
    ops.update(live.registry_id, status="working", summary="Implementing endpoint")
    topics.set_intent("claude", "live-1", "Ship 0163")
    topics.open_topic("claude", "live-1", "Session API")

    ops.register(
        agent_type="cursor",
        session_id="idle-1",
        directory="/projects/beta",
        title="Waiting around",
    )

    ended = ops.register(
        agent_type="claude",
        session_id="ended-1",
        directory="/projects/gamma",
        model="claude-sonnet-4",
        title="Finished earlier",
    )
    topics.set_intent("claude", "ended-1", "Old intent")
    ops.unregister(ended.registry_id)

    with make_server("127.0.0.1", 0) as httpd:
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{httpd.server_address[1]}"
        try:
            live_payload = json.loads(urllib.request.urlopen(f"{url}/api/session?id=live-1").read())
            assert live_payload["found"] is True
            s_live = live_payload["session"]
            assert s_live["state"] == "live"
            assert s_live["status"] == "working"
            assert s_live["project"] == "alpha"
            assert s_live["agent_type"] == "claude"
            assert s_live["model"] == "claude-opus-4"
            assert s_live["pid"] == os.getpid()
            assert s_live["cpu_percent"] == 2.5
            assert s_live["memory_bytes"] == 128 * 1024 * 1024
            assert s_live["tokens"]["input_tokens"] == 1200
            assert s_live["registered_at"]
            assert s_live["last_ping"]
            assert s_live["intent"]["title"] == "Ship 0163"
            assert s_live["topic"]["title"] == "Session API"

            idle_payload = json.loads(urllib.request.urlopen(f"{url}/api/session?id=idle-1").read())
            assert idle_payload["found"] is True
            assert idle_payload["session"]["state"] == "idle"
            assert idle_payload["session"]["project"] == "beta"

            ended_payload = json.loads(urllib.request.urlopen(f"{url}/api/session?id=ended-1").read())
            assert ended_payload["found"] is True
            s_ended = ended_payload["session"]
            assert s_ended["state"] == "ended"
            assert s_ended["archive_reason"] == "unregister"
            assert s_ended["ended_at"]
            assert s_ended["project"] == "gamma"
            assert s_ended["intent"]["title"] == "Old intent"
            assert s_ended["tokens"]["input_tokens"] == 1200
            assert "cpu_percent" not in s_ended

            missing_payload = json.loads(urllib.request.urlopen(f"{url}/api/session?id=unknown-99").read())
            assert missing_payload == {"found": False, "session_id": "unknown-99", "session": None}

            try:
                urllib.request.urlopen(f"{url}/api/session")
                raise AssertionError("expected 400")
            except urllib.error.HTTPError as exc:
                assert exc.code == 400
        finally:
            httpd.shutdown()


def test_daemon_api_session_enriches_cursor_and_interrupt(tmp_registry, monkeypatch):
    from agent_registry import usage
    from agent_registry.daemon import make_daemon

    monkeypatch.setattr(usage, "open_cursor_chats", lambda: {"cur-open": "/projects/alpha"})
    monkeypatch.setattr(usage, "cursor_composer_names", lambda sids: {"cur-open": "Cursor chat title"})
    monkeypatch.setattr(usage, "claude_interrupt_reason", lambda sid: "rate_limit" if sid == "cl-limit" else None)

    cur = ops.register(agent_type="cursor", session_id="cur-open", directory="/projects/alpha")
    ops.update(cur.registry_id, status="working")
    ops.register(agent_type="claude", session_id="cl-limit", directory="/projects/alpha", pid=os.getpid())

    daemon = make_daemon("127.0.0.1", 0)
    port = daemon.server_address[1]
    threading.Thread(target=daemon.serve_forever, daemon=True).start()
    try:
        cur_data = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/api/session?id=cur-open").read())
        assert cur_data["session"]["cursor_open"] is True
        assert cur_data["session"]["title"] == "Cursor chat title"

        cl_data = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/api/session?id=cl-limit").read())
        assert cl_data["session"]["interrupt_reason"] == "rate_limit"
    finally:
        daemon.shutdown()
        daemon.server_close()


def test_session_html_renders_live_ended_and_unknown():
    import shutil
    import subprocess

    import pytest

    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    from agent_registry.dashboard import _STATIC_DIR

    html = (_STATIC_DIR / "session.html").read_text(encoding="utf-8")
    assert "All Open" not in html
    assert 'id="projects"' not in html
    assert "document.execCommand" in html
    assert 'href="/"' in html

    script = html[html.index("<script>") + len("<script>") : html.rindex("</script>")]
    program = f"""
        const assert = require("node:assert/strict");
        const rootEl = {{ innerHTML: "" }};
        const freshEl = {{ className: "", classList: {{ add() {{}}, remove() {{}} }} }};
        const freshText = {{ textContent: "" }};
        const bannerEl = {{ textContent: "", classList: {{ add() {{}}, remove() {{}} }} }};
        const modalEl = {{ classList: {{ add() {{}}, remove() {{}}, contains: () => true }}, addEventListener() {{}} }};
        const noopEl = {{
            className: "",
            textContent: "",
            value: "",
            classList: {{ add() {{}}, remove() {{}}, toggle() {{}}, contains: () => false }},
            setAttribute() {{}},
            addEventListener() {{}},
            focus() {{}},
            select() {{}},
        }};
        global.window = global;
        global.location = {{ pathname: "/session/live-1", search: "" }};
        global.document = {{
            title: "",
            hidden: false,
            body: {{ appendChild() {{}}, removeChild() {{}}, addEventListener() {{}} }},
            createElement: () => ({{ ...noopEl }}),
            querySelectorAll: () => [],
            addEventListener() {{}},
            getElementById(id) {{
                if (id === "root") return rootEl;
                if (id === "fresh") return freshEl;
                if (id === "fresh-text") return freshText;
                if (id === "banner") return bannerEl;
                if (id === "send-modal") return modalEl;
                return noopEl;
            }},
        }};
        global.fetch = async () => ({{ ok: true, json: async () => ({{ found: false, session: null }}) }});
        global.setInterval = () => 1;
        global.clearInterval = () => {{}};
        {script}
        const api = global.window.__SESSION_PAGE__;
        assert.equal(api.sessionIdFromLocation(), "live-1");
        global.location = {{ pathname: "/session", search: "?id=query-1" }};
        assert.equal(api.sessionIdFromLocation(), "query-1");

        api.renderSession({{
            session_id: "live-1",
            agent_type: "claude",
            project: "agent-tools",
            model: "claude-opus-4",
            title: "Build session page",
            summary: "Adding single session view",
            state: "live",
            status: "working",
            directory: "/Users/x/projects/agent-tools",
            pid: 4242,
            cpu_percent: 3.4,
            memory_bytes: 200 * 1024 * 1024,
            tokens: {{ input_tokens: 1000, output_tokens: 250, cache_read_input_tokens: 5000, cache_creation_input_tokens: 100 }},
            registered_at: "2026-12-18T10:00:00Z",
            last_ping: "2026-12-18T12:00:00Z",
            intent: {{ id: "tp-1", title: "Session page" }},
            topic: {{ id: "tp-2", title: "UI card" }},
        }});
        assert.match(rootEl.innerHTML, /data-state="live"/);
        assert.match(rootEl.innerHTML, /data-status="working"/);
        assert.match(rootEl.innerHTML, /Build session page/);
        assert.match(rootEl.innerHTML, /agent-tools/);
        assert.match(rootEl.innerHTML, /claude-opus-4/);
        assert.match(rootEl.innerHTML, /Session page/);
        assert.match(rootEl.innerHTML, /UI card/);
        assert.match(rootEl.innerHTML, /4242/);
        assert.match(rootEl.innerHTML, /3\\.4% CPU/);
        assert.match(rootEl.innerHTML, /200 MB/);
        assert.match(rootEl.innerHTML, /1,250 tokens/);
        assert.match(rootEl.innerHTML, /data-copy="live-1"/);
        assert.match(rootEl.innerHTML, /data-act="open_workspace"/);
        assert.match(rootEl.innerHTML, /data-act="send_session"/);
        assert.match(rootEl.innerHTML, /data-act="kill_session"/);
        assert.match(rootEl.innerHTML, /\\/inspect\\?session=live-1&agent=claude/);

        api.renderSession({{
            session_id: "ended-1",
            agent_type: "cursor",
            project: "agent-tools",
            title: "Finished run",
            state: "ended",
            archive_reason: "unregister",
            directory: "/Users/x/projects/agent-tools",
            registered_at: "2026-12-17T10:00:00Z",
            last_ping: "2026-12-17T11:00:00Z",
            ended_at: "2026-12-17T11:05:00Z",
        }});
        assert.match(rootEl.innerHTML, /data-state="ended"/);
        assert.match(rootEl.innerHTML, /unregister/);
        assert.doesNotMatch(rootEl.innerHTML, /data-act="open_workspace"/);
        assert.doesNotMatch(rootEl.innerHTML, /data-act="send_session"/);
        assert.doesNotMatch(rootEl.innerHTML, /data-act="kill_session"/);

        api.renderMissing("missing-123", "");
        assert.match(rootEl.innerHTML, /No session with this id/);
        assert.match(rootEl.innerHTML, /missing-123/);
        assert.match(rootEl.innerHTML, /href="\\/"/);
    """
    result = subprocess.run([node, "-e", program], text=True, capture_output=True, timeout=5)
    assert result.returncode == 0, result.stderr
