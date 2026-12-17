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


def test_evict_dead_pids_keeps_live_agy_and_evicts_after_exit(tmp_registry, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from agent_registry import lifecycle, session_state

    alive = {1001: True, 1002: True}
    monkeypatch.setattr("agent_registry.transport.pid_alive", lambda pid: alive.get(pid, False))

    lifecycle.ensure("agy", "ana-autopilot-1", "/tmp/auto", conversation_id="conv-1", pid=1001)
    lifecycle.ensure("agy", "agy-interactive-1", "/tmp/inter", pid=1002)

    # Simulate rare pinging (45 minutes old, still within the 1h stale threshold).
    old_ping = (datetime.now(timezone.utc) - timedelta(minutes=45)).isoformat()

    def _age(reg):
        for s in reg.sessions:
            s.last_ping = old_ping

    store.transact(_age)

    assert ops.evict_dead_pids() == []
    live_ids = {s.session_id for s in store.load().sessions}
    assert live_ids == {"ana-autopilot-1", "agy-interactive-1"}

    # Once both processes exit, evict_dead_pids archives them and clears their sidecars.
    alive[1001] = False
    alive[1002] = False
    removed = ops.evict_dead_pids()
    assert {r["session_id"] for r in removed} == {"ana-autopilot-1", "agy-interactive-1"}
    assert store.load().sessions == []
    assert session_state.read_state("agy", "ana-autopilot-1") is None
    assert session_state.read_state("agy", "agy-interactive-1") is None
    archived_ids = {
        e["session"]["session_id"] for e in archive.list_events(reason="dead_pid", limit=10)
    }
    assert {"ana-autopilot-1", "agy-interactive-1"} <= archived_ids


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


def test_evict_dead_pids_backfills_claude_model(tmp_registry, monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr("agent_registry.transport.pid_alive", lambda pid: False)
    projects = tmp_path / ".claude" / "projects" / "demo"
    projects.mkdir(parents=True)
    sid = "dead-claude-model"
    (projects / f"{sid}.jsonl").write_text(
        json.dumps(
            {
                "type": "assistant",
                "message": {
                    "role": "assistant",
                    "model": "claude-opus-5-5",
                    "content": [{"type": "text", "text": "done"}],
                },
            }
        )
        + "\n",
        encoding="utf-8",
    )
    ops.register(agent_type="claude", session_id=sid, directory="/tmp/a", pid=999001)
    ops.evict_dead_pids()
    events = archive.list_events(reason="dead_pid", limit=10)
    archived = [e for e in events if e["session"]["session_id"] == sid]
    assert len(archived) == 1
    assert archived[0]["session"]["model"] == "claude-opus-5-5"
