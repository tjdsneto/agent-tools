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
