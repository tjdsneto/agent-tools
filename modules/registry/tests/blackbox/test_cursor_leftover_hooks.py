"""E-2 / E-3: Cursor end/ping race, missed sessionStart, other hosts unchanged."""

import json
import subprocess
import time
from pathlib import Path

HOOK = Path(__file__).resolve().parents[2] / "plugin" / "scripts" / "registry-hook"


def _ids(box, env=None):
    data = box.agt_json("registry", "list", "--json", env=env)
    return [row["session_id"] for row in data["active"]]


def test_cursor_ping_after_end_within_100ms_does_not_reregister(box):
    """E-2: feed cursor end then ping for the same session_id within 100 ms."""
    payload = {
        "conversation_id": "race-e2",
        "session_id": "race-e2",
        "hook_event_name": "sessionStart",
        "cursor_version": "3",
        "workspace_roots": [str(box.root)],
    }
    start = box.hook("cursor", "ensure", payload)
    assert start.returncode == 0, start.stderr
    assert "race-e2" in _ids(box)

    end_payload = {**payload, "hook_event_name": "sessionEnd"}
    ping_payload = {**payload, "hook_event_name": "beforeSubmitPrompt"}
    ended = box.hook("cursor", "end", end_payload)
    assert ended.returncode == 0, ended.stderr
    t0 = time.monotonic()
    ping = subprocess.Popen(
        [str(HOOK), "cursor", "ping"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=box.env,
        text=True,
    )
    start_gap_ms = (time.monotonic() - t0) * 1000
    ping_out, ping_err = ping.communicate(json.dumps(ping_payload), timeout=60)
    assert ping.returncode == 0, ping_err
    assert start_gap_ms < 100, f"ping started {start_gap_ms:.1f} ms after end"
    assert "race-e2" not in _ids(box)


def test_cursor_ping_registers_never_seen_session(box):
    """E-3: a Cursor ping for a never-seen session id with no prior end registers a row."""
    r = box.hook("cursor", "ping", {
        "conversation_id": "c-missed-e3",
        "session_id": "c-missed-e3",
        "hook_event_name": "beforeSubmitPrompt",
        "cursor_version": "3",
        "workspace_roots": [str(box.root)],
    })
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == '{"continue":true}'
    assert _ids(box) == ["c-missed-e3"]


def test_claude_codex_agy_hooks_still_register(box):
    """E-3 / R-5: Claude, Codex and agy hook registration is unchanged."""
    ws = str(box.root)
    claude = box.hook("claude", "ensure", {
        "session_id": "claude-e3", "hook_event_name": "SessionStart", "cwd": ws,
    })
    assert claude.returncode == 0, claude.stderr
    codex = box.hook("codex", "ensure", {
        "session_id": "codex-e3", "hook_event_name": "SessionStart", "cwd": ws,
    })
    assert codex.returncode == 0, codex.stderr
    agy = box.hook("agy", "ensure", {
        "conversationId": "agy-e3", "workspacePaths": [ws],
    })
    assert agy.returncode == 0, agy.stderr
    ids = set(_ids(box))
    assert {"claude-e3", "codex-e3", "agy-e3"} <= ids


def test_cursor_suffixed_session_start_end_with_bare_prompt_and_stop(box):
    """E-2: sessionStart x:1, beforeSubmitPrompt x, stop x, sessionEnd x:1 leaves no row."""
    ws = str(box.root)
    start = box.hook("cursor", "ensure", {
        "conversation_id": "x:1",
        "session_id": "x:1",
        "hook_event_name": "sessionStart",
        "cursor_version": "3",
        "workspace_roots": [ws],
    })
    assert start.returncode == 0, start.stderr

    prompt = box.hook("cursor", "ping", {
        "conversation_id": "x",
        "session_id": "x",
        "hook_event_name": "beforeSubmitPrompt",
        "cursor_version": "3",
        "model": "default",
        "workspace_roots": [ws],
    })
    assert prompt.returncode == 0, prompt.stderr
    assert prompt.stdout.strip() == '{"continue":true}'

    mid = box.agt_json("registry", "poll")
    mid_ids = [r["session_id"] for r in mid["active"] + mid["stale"]]
    assert mid_ids == ["x"]
    assert mid["active"][0]["status"] == "working"
    assert mid["active"][0]["model"] == "default"

    stop = box.hook("cursor", "heartbeat", {
        "conversation_id": "x",
        "session_id": "x",
        "hook_event_name": "stop",
        "cursor_version": "3",
        "workspace_roots": [ws],
    })
    assert stop.returncode == 0, stop.stderr

    end = box.hook("cursor", "end", {
        "conversation_id": "x:1",
        "session_id": "x:1",
        "hook_event_name": "sessionEnd",
        "cursor_version": "3",
        "workspace_roots": [ws],
    })
    assert end.returncode == 0, end.stderr

    after = box.agt_json("registry", "poll")
    after_ids = [r["session_id"] for r in after["active"] + after["stale"]]
    assert "x" not in after_ids
    assert "x:1" not in after_ids


def test_cursor_overlapping_suffixed_turns_end_only_on_last_session_end(box):
    """Overlapping :1 and :2 turns keep single row `y` until both end."""
    ws = str(box.root)
    for sid in ("y:1", "y:2"):
        r = box.hook("cursor", "ensure", {
            "session_id": sid,
            "hook_event_name": "sessionStart",
            "cursor_version": "3",
            "workspace_roots": [ws],
        })
        assert r.returncode == 0, r.stderr

    assert box.hook("cursor", "end", {
        "session_id": "y:2",
        "hook_event_name": "sessionEnd",
        "cursor_version": "3",
        "workspace_roots": [ws],
    }).returncode == 0
    mid = box.agt_json("registry", "poll")
    assert [r["session_id"] for r in mid["active"]] == ["y"]

    assert box.hook("cursor", "end", {
        "session_id": "y:1",
        "hook_event_name": "sessionEnd",
        "cursor_version": "3",
        "workspace_roots": [ws],
    }).returncode == 0
    after = box.agt_json("registry", "poll")
    assert after["active"] == [] and after["stale"] == []


def test_cursor_hook_under_worker_start_records_no_pid_but_print_records_pid(box):
    """E-3: `cursor-agent ... worker start` records pid=None; `cursor-agent --print` records its pid."""
    import shutil

    node = shutil.which("node")
    assert node, "node is required for argv[0]=cursor-agent process-tree test"

    ws = str(box.root)
    fake_entry = box.root / "index.js"
    fake_entry.write_text(
        "const { execFileSync } = require('child_process');\n"
        "const fs = require('fs');\n"
        "const hook = process.env.HOOK_BIN;\n"
        "for (const [kind, envKey] of [['ensure', 'ENSURE_PAYLOAD'], ['ping', 'PING_PAYLOAD']]) {\n"
        "  const payload = process.env[envKey];\n"
        "  if (payload) execFileSync(hook, ['cursor', kind], { input: payload, stdio: ['pipe', 'ignore', 'inherit'] });\n"
        "}\n"
        "const ready = process.env.READY_FILE;\n"
        "if (ready) {\n"
        "  fs.writeFileSync(ready, '');\n"
        "  setInterval(() => {}, 1000);\n"
        "}\n",
        encoding="utf-8",
    )

    worker_env = {
        **box.env,
        "HOOK_BIN": str(HOOK),
        "ENSURE_PAYLOAD": json.dumps({
            "session_id": "bc-worker-e3:1",
            "hook_event_name": "sessionStart",
            "cursor_version": "3",
            "workspace_roots": [ws],
        }),
        "PING_PAYLOAD": json.dumps({
            "session_id": "bc-worker-e3",
            "hook_event_name": "beforeSubmitPrompt",
            "cursor_version": "3",
            "workspace_roots": [ws],
        }),
    }
    worker_proc = subprocess.run(
        [
            "cursor-agent",
            str(fake_entry),
            "--endpoint",
            "https://api2.cursor.sh",
            "worker",
            "start",
            "--worker-dir",
            ws,
        ],
        executable=node,
        env=worker_env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert worker_proc.returncode == 0, worker_proc.stderr

    # Now run a headless `--print` process that stays alive briefly so we can verify its pid was recorded.
    ready = box.root / "print.ready"
    print_env = {
        **box.env,
        "HOOK_BIN": str(HOOK),
        "READY_FILE": str(ready),
        "ENSURE_PAYLOAD": json.dumps({
            "session_id": "cli-print-e3",
            "hook_event_name": "sessionStart",
            "cursor_version": "2026.12.15-99da7c2",
            "workspace_roots": [ws],
        }),
    }
    print_proc = subprocess.Popen(
        ["cursor-agent", str(fake_entry), "--print", "run checks"],
        executable=node,
        env=print_env,
    )
    try:
        deadline = time.monotonic() + 10
        while not ready.exists():
            assert time.monotonic() < deadline, "timed out waiting for print process"
            time.sleep(0.05)

        poll = box.agt_json("registry", "poll")
        by_id = {r["session_id"]: r for r in poll["active"]}
        assert by_id["bc-worker-e3"]["pid"] is None
        assert by_id["cli-print-e3"]["pid"] == print_proc.pid
    finally:
        if print_proc.poll() is None:
            print_proc.terminate()
            print_proc.wait(timeout=5)
