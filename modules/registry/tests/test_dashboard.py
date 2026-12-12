import json
import os
import threading
import urllib.error
import urllib.request
from agent_registry import ops
from agent_registry.dashboard import _warn_if_non_loopback, make_server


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
                board = response.read().decode()
            assert 'id="linked-session"' in board
            assert 'new URLSearchParams(location.search).get("session")' in board
            assert cli.main(["session-origins", "--", "live", "idle", "ended", "missing"]) == 0
            assert json.loads(capsys.readouterr().out) == {"sessions": sessions}
        finally:
            httpd.shutdown()


def test_board_linked_session_uses_matching_status_dot_on_old_daemon():
    import shutil
    import subprocess

    import pytest

    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    from agent_registry.dashboard import _STATIC_DIR

    script = (_STATIC_DIR / "dashboard.html").read_text()
    functions = "\n".join(
        ("async " if name in {"lookupLinkedSession", "renderLinkedSession", "poll"} else "")
        + _js_function(script, name)
        for name in (
            "dotStatus", "linkedSessionFromBoard", "lookupLinkedSession",
            "showLinkedSession", "renderLinkedSession", "poll",
        )
    )
    program = f"""
        {functions}
        const assert = require("node:assert/strict");
        const stale = {{session_id: "stale", status: "blocked"}};
        const live = {{
            attention: [{{session_id: "blocked", status: "blocked"}}, stale],
            stale: [stale],
        }};
        const recentArchive = {{ events: [] }};
        let liveData = live, archiveData = recentArchive;
        let linkedSession = "blocked", linkedLookupPending = false, linkedArchiveResult;
        let lastOkAt, pollOk, pollAgain = false, polling = false, revealed = false;
        let finishHistory, historyRequests = 0, targetedRequests = 0, liveRequests = 0;
        const watchdog = setTimeout(() => assert.fail("poll waited for the full archive"), 1000);
        const history = new Promise(resolve => {{ finishHistory = resolve; }});
        const panel = {{classList: {{remove() {{}}}}}};
        const document = {{getElementById: () => panel}};
        const rowHtml = (session, opts) => opts.statusLabel + ":" + dotStatus(session, opts.where);
        const fetch = async () => {{ targetedRequests++; return {{ok: false, status: 404}}; }};
        const fetchJson = async (url) => {{
            if (url === "/api/live") {{ liveRequests++; return live; }}
            if (url === "/api/archive?limit=100") return recentArchive;
            assert.equal(url, "/api/archive?limit=" + Number.MAX_SAFE_INTEGER);
            historyRequests++;
            return history;
        }};
        const reveal = () => {{ revealed = true; }};
        const noop = () => {{}};
        const clearError = noop, renderProjects = noop, renderOpen = noop,
            renderClosed = noop, renderArchive = noop, updateFresh = noop;
        const showError = (...args) => assert.fail(args.join(" "));
        (async () => {{
            await renderLinkedSession();
            assert.match(panel.innerHTML, /live:working/);
            assert.equal(linkedSessionFromBoard("stale").state, "idle");
            assert.equal(targetedRequests, 0);

            linkedSession = "ended";
            await poll();
            assert.equal(revealed, true);
            assert.match(panel.innerHTML, /Loading session details/);
            await poll();
            assert.equal(liveRequests, 2);
            assert.equal(historyRequests, 1);

            finishHistory({{events: [{{session: {{session_id: "ended"}}}}]}});
            await new Promise(setImmediate);
            assert.match(panel.innerHTML, /ended:archive/);
            await poll();
            await poll();
            assert.equal(targetedRequests, 1);
            assert.equal(historyRequests, 1);
            assert.match(panel.innerHTML, /ended:archive/);
            clearTimeout(watchdog);
        }})().catch(error => {{
            console.error(error);
            process.exitCode = 1;
        }});
    """
    result = subprocess.run([node, "-e", program], text=True, capture_output=True, timeout=5)
    assert result.returncode == 0, result.stderr
