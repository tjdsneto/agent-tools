import json
import os
import subprocess
from pathlib import Path

from agent_registry import archive, ops, store


def test_evict_dead_pids_archives_and_removes(tmp_registry, monkeypatch):
    monkeypatch.setattr("agent_registry.transport.pid_alive", lambda pid: False)
    ops.register(
        agent_type="claude",
        session_id="dead-one",
        directory="/tmp/a",
        pid=999001,
    )
    ops.register(agent_type="cursor", session_id="no-pid", directory="/tmp/b")
    removed = ops.evict_dead_pids()
    assert [r["session_id"] for r in removed] == ["dead-one"]
    ids = {s.session_id for s in store.load().sessions}
    assert "dead-one" not in ids
    assert "no-pid" in ids
    events = archive.list_events(reason="dead_pid", limit=10)
    assert any(e["session"]["session_id"] == "dead-one" for e in events)


def test_title_update_without_touch_ping_keeps_last_ping(tmp_registry):
    sess = ops.register(agent_type="claude", session_id="t1", directory="/tmp")
    before = store.load().sessions[0].last_ping
    ops.update(sess.registry_id, title="/usage", touch_ping=False)
    after = store.load().sessions[0]
    assert after.title == "/usage"
    assert after.last_ping == before


def test_title_update_default_refreshes_last_ping(tmp_registry):
    import time

    sess = ops.register(agent_type="claude", session_id="t2", directory="/tmp")
    before = store.load().sessions[0].last_ping
    time.sleep(0.02)
    ops.update(sess.registry_id, title="named")
    after = store.load().sessions[0]
    assert after.title == "named"
    assert after.last_ping >= before


def test_live_poll_evicts_dead_pid(tmp_registry, monkeypatch):
    import http.client

    from agent_registry.daemon import serve_in_thread, stop_server

    monkeypatch.setattr("agent_registry.transport.pid_alive", lambda pid: False)
    ops.register(
        agent_type="claude",
        session_id="gone",
        directory="/tmp",
        pid=999002,
    )
    httpd = serve_in_thread("127.0.0.1", 0)
    port = httpd.server_address[1]
    try:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request("GET", "/api/live")
        resp = conn.getresponse()
        body = json.loads(resp.read().decode())
        conn.close()
        ids = [
            r["session_id"]
            for bucket in ("active", "stale", "attention")
            for r in body.get(bucket) or []
        ]
        assert "gone" not in ids
        assert any(
            e["session"]["session_id"] == "gone"
            for e in archive.list_events(reason="dead_pid", limit=10)
        )
    finally:
        stop_server(httpd)


HOOK_LOG = Path(__file__).resolve().parents[1] / "plugin" / "scripts" / "hook-log"


def test_hook_log_session_end_invokes_end(tmp_path):
    stub = tmp_path / "agent-registry"
    called = tmp_path / "called.txt"
    stub.write_text(
        f"""#!/bin/bash
echo "$@" >> "{called}"
exit 0
""",
        encoding="utf-8",
    )
    stub.chmod(0o755)
    env = {**os.environ, "AGENT_REGISTRY_BIN": str(stub)}
    proc = subprocess.run(
        [str(HOOK_LOG)],
        input=json.dumps({
            "session_id": "end-me",
            "hook_event_name": "SessionEnd",
            "cwd": "/tmp",
        }),
        env=env,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert proc.returncode == 0, proc.stderr
    lines = called.read_text(encoding="utf-8").splitlines()
    assert any(line.startswith("log debug hook") for line in lines)
    assert any(
        line.startswith("end --type claude --session-id end-me")
        or line == "end --type claude --session-id end-me"
        for line in lines
    )
