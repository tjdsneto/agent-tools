from __future__ import annotations

import json
import os
import socket
import subprocess
from pathlib import Path

from agent_registry import claude_tasks, cli, lifecycle, ops, origins, session_state


HOOK = Path(__file__).resolve().parents[1] / "plugin" / "scripts" / "registry-hook"
BIN = Path(__file__).resolve().parents[1] / "bin" / "agent-registry"


def _write_jsonl(path: Path, events: list[dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")
    return path


def test_plain_idle_transcript_is_not_waiting(tmp_path):
    t = _write_jsonl(
        tmp_path / "sess.jsonl",
        [
            {"type": "user", "timestamp": "2026-12-17T10:00:00Z", "message": {"content": "hi"}},
            {
                "type": "assistant",
                "timestamp": "2026-12-17T10:00:01Z",
                "message": {"content": [{"type": "text", "text": "hello"}]},
            },
        ],
    )
    res = claude_tasks.has_background_tasks("s1", transcript_path=t)
    assert res == {"waiting": False, "source": "transcript", "tasks": []}


def test_background_bash_launch_then_completion(tmp_path):
    t = tmp_path / "sess.jsonl"
    _write_jsonl(
        t,
        [
            {
                "type": "assistant",
                "timestamp": "2026-12-17T10:00:01Z",
                "message": {
                    "content": [
                        {
                            "type": "tool_use",
                            "id": "tu-1",
                            "name": "Bash",
                            "input": {"command": "sleep 120", "run_in_background": True},
                        }
                    ]
                },
            },
            {
                "type": "user",
                "timestamp": "2026-12-17T10:00:02Z",
                "message": {"content": [{"type": "tool_result", "tool_use_id": "tu-1", "content": "ok"}]},
                "toolUseResult": {"backgroundTaskId": "b123"},
            },
        ],
    )
    res = claude_tasks.has_background_tasks("s-bash", transcript_path=t)
    assert res["waiting"] is True
    assert res["tasks"] == [{"id": "b123", "kind": "bash"}]

    # Completion notification closes the task.
    _write_jsonl(
        t,
        [
            *[json.loads(line) for line in t.read_text(encoding="utf-8").splitlines()],
            {
                "type": "queue-operation",
                "operation": "enqueue",
                "timestamp": "2026-12-17T10:02:02Z",
                "content": "<task-notification>\n<task-id>b123</task-id>\n<status>completed</status>\n</task-notification>",
            },
        ],
    )
    done = claude_tasks.has_background_tasks("s-bash", transcript_path=t)
    assert done == {"waiting": False, "source": "transcript", "tasks": []}


def test_background_subagent_stays_waiting_without_child_os_process(tmp_path):
    t = _write_jsonl(
        tmp_path / "sess.jsonl",
        [
            {
                "type": "assistant",
                "timestamp": "2026-12-17T10:00:01Z",
                "message": {
                    "content": [
                        {
                            "type": "tool_use",
                            "id": "tu-agent",
                            "name": "Agent",
                            "input": {"prompt": "check", "run_in_background": True},
                        }
                    ]
                },
            },
            {
                "type": "user",
                "timestamp": "2026-12-17T10:00:02Z",
                "message": {"content": [{"type": "tool_result", "tool_use_id": "tu-agent", "content": "launched"}]},
                "toolUseResult": {"isAsync": True, "status": "async_launched", "agentId": "a999"},
            },
        ],
    )
    # Live claude pid with zero background OS children must still keep waiting=True for async subagents.
    ps_lines = [
        "100 1 /Applications/Claude.app/Contents/MacOS/claude",
        "101 100 /Users/x/.local/bin/mempalace-mcp",
    ]
    res = claude_tasks.has_background_tasks(
        "s-agent", transcript_path=t, pid=100, ps_lines=ps_lines, exclude_pids=set()
    )
    assert res["waiting"] is True
    assert res["tasks"] == [{"id": "a999", "kind": "agent"}]


def test_monitor_intermediate_event_stays_waiting_then_expires_or_stops(tmp_path):
    t = tmp_path / "sess.jsonl"
    base = [
        {
            "type": "assistant",
            "timestamp": "2026-12-17T10:00:01Z",
            "message": {
                "content": [
                    {
                        "type": "tool_use",
                        "id": "tu-mon",
                        "name": "Monitor",
                        "input": {"command": "tail -f log", "description": "watch"},
                    }
                ]
            },
        },
        {
            "type": "user",
            "timestamp": "2026-12-17T10:00:02Z",
            "message": {"content": [{"type": "tool_result", "tool_use_id": "tu-mon", "content": "started"}]},
            "toolUseResult": {"taskId": "m111", "timeoutMs": 60000, "persistent": False},
        },
        {
            "type": "queue-operation",
            "operation": "enqueue",
            "timestamp": "2026-12-17T10:00:10Z",
            "content": "<task-notification>\n<task-id>m111</task-id>\n<summary>Monitor event</summary>\n<event>line 1</event>\n</task-notification>",
        },
    ]
    _write_jsonl(t, base)
    # Within timeout window and only intermediate event: still waiting.
    mid = claude_tasks.open_tasks_in_transcript(t, now=1797501620.0)
    assert mid == [{"id": "m111", "kind": "monitor"}]

    # Past timeoutMs + grace: considered expired.
    launch_ts = claude_tasks._parse_iso_ts("2026-12-17T10:00:02Z")
    assert launch_ts is not None
    assert claude_tasks.open_tasks_in_transcript(t, now=launch_ts + 70.0) == []

    # Or closed by [Monitor expired ...] event even with earlier `now`.
    _write_jsonl(
        t,
        [
            *base,
            {
                "type": "queue-operation",
                "operation": "enqueue",
                "timestamp": "2026-12-17T10:00:20Z",
                "content": "<task-notification>\n<task-id>m111</task-id>\n<event>[Monitor expired after 1m with 1 event delivered.]</event>\n</task-notification>",
            },
        ],
    )
    assert claude_tasks.open_tasks_in_transcript(t, now=launch_ts + 20.0) == []


def test_task_stop_closes_and_errored_task_stop_does_not(tmp_path):
    t = _write_jsonl(
        tmp_path / "sess.jsonl",
        [
            {
                "type": "assistant",
                "timestamp": "2026-12-17T10:00:01Z",
                "message": {"content": [{"type": "tool_use", "id": "tu-1", "name": "Bash"}]},
            },
            {
                "type": "user",
                "timestamp": "2026-12-17T10:00:02Z",
                "message": {"content": [{"type": "tool_result", "tool_use_id": "tu-1", "content": "ok"}]},
                "toolUseResult": {"backgroundTaskId": "b-stop"},
            },
            {
                "type": "assistant",
                "timestamp": "2026-12-17T10:00:03Z",
                "message": {"content": [{"type": "tool_use", "id": "tu-2", "name": "TaskStop"}]},
            },
            {
                "type": "user",
                "timestamp": "2026-12-17T10:00:04Z",
                "message": {"content": [{"type": "tool_result", "tool_use_id": "tu-2", "is_error": True, "content": "err"}]},
                "toolUseResult": {"task_id": "b-stop"},
            },
        ],
    )
    assert claude_tasks.open_tasks_in_transcript(t) == [{"id": "b-stop", "kind": "bash"}]

    _write_jsonl(
        t,
        [
            *[json.loads(line) for line in t.read_text(encoding="utf-8").splitlines()],
            {
                "type": "user",
                "timestamp": "2026-12-17T10:00:05Z",
                "message": {"content": [{"type": "tool_result", "tool_use_id": "tu-3", "content": "stopped"}]},
                "toolUseResult": {"task_id": "b-stop", "task_type": "local_bash"},
            },
        ],
    )
    assert claude_tasks.open_tasks_in_transcript(t) == []


def test_resumed_session_ignores_pre_start_tasks_from_session_json(tmp_path):
    sessions_dir = tmp_path / "sessions"
    sessions_dir.mkdir()
    started_s = claude_tasks._parse_iso_ts("2026-12-17T10:05:00Z")
    assert started_s is not None
    (sessions_dir / "555.json").write_text(
        json.dumps({"pid": 555, "sessionId": "s-resume", "startedAt": int(started_s * 1000)}),
        encoding="utf-8",
    )
    t = _write_jsonl(
        tmp_path / "sess.jsonl",
        [
            {
                "type": "user",
                "timestamp": "2026-12-17T09:50:00Z",
                "message": {"content": [{"type": "tool_result", "tool_use_id": "tu-old", "content": "ok"}]},
                "toolUseResult": {"backgroundTaskId": "b-old"},
            }
        ],
    )
    res = claude_tasks.has_background_tasks("s-resume", transcript_path=t, sessions_dir=sessions_dir)
    assert res == {"waiting": False, "source": "transcript", "tasks": []}


def test_ui_killed_bash_task_pruned_when_claude_has_no_background_children(tmp_path):
    t = _write_jsonl(
        tmp_path / "sess.jsonl",
        [
            {
                "type": "user",
                "timestamp": "2026-12-17T10:00:02Z",
                "message": {"content": [{"type": "tool_result", "tool_use_id": "tu-1", "content": "ok"}]},
                "toolUseResult": {"backgroundTaskId": "b-killed-ui"},
            }
        ],
    )
    ps_lines = [
        "200 1 /Applications/Claude.app/Contents/MacOS/claude",
        "201 200 /opt/homebrew/bin/uv tool uvx mcp-grafana",
        "202 201 /Users/x/.cache/uv/mcp-grafana",
        "203 200 node /Users/x/pyright-langserver --stdio",
        "204 200 /bin/sh -c exec 3<&0; \"$@\" & sh /usr/bin/git status",
    ]
    res = claude_tasks.has_background_tasks(
        "s-ui", transcript_path=t, pid=200, ps_lines=ps_lines, exclude_pids=set()
    )
    assert res == {"waiting": False, "source": "transcript+process", "tasks": []}


def test_process_fallback_ignores_helpers_and_catches_snapshot_shell(tmp_path):
    # No transcript file available -> falls back to child process inspection.
    idle_ps = [
        "300 1 /Users/x/bin/claude",
        "301 300 /opt/homebrew/bin/uv tool uvx mcp-grafana",
        "302 301 /Users/x/.cache/uv/mcp-grafana",
        "303 300 /opt/homebrew/bin/python3 /Users/x/.local/bin/mempalace-mcp",
        "304 300 node /Users/x/bin/pyright-langserver --stdio",
        "305 300 /bin/sh -c exec 3<&0; \"$@\" & sh /usr/bin/git status",
        "306 300 /bin/bash /repo/modules/registry/plugin/scripts/registry-hook claude heartbeat",
    ]
    assert (
        claude_tasks.has_background_tasks(
            "missing-jsonl",
            pid=300,
            projects_root=tmp_path,
            sessions_dir=tmp_path,
            ps_lines=idle_ps,
            exclude_pids={306},
        )["waiting"]
        is False
    )

    # A shell-snapshot background command even with 'mcp' in its args must count as waiting.
    busy_ps = [
        *idle_ps,
        "307 300 /bin/zsh -c source ~/.claude/shell-snapshots/snap.sh && pytest tests/test_mcp_server.py",
    ]
    res = claude_tasks.has_background_tasks(
        "missing-jsonl",
        pid=300,
        projects_root=tmp_path,
        sessions_dir=tmp_path,
        ps_lines=busy_ps,
        exclude_pids={306},
    )
    assert res == {"waiting": True, "source": "process", "tasks": []}


def test_waiting_status_allowed_in_ops_and_origins(tmp_registry):
    s = ops.register(agent_type="claude", session_id="s-wait", directory="/tmp/p")
    session_state.write_state("claude", "s-wait", registry_id=s.registry_id, last_heartbeat_at="2026-12-17T10:00:00+00:00")
    hb = lifecycle.heartbeat("claude", "s-wait", status="waiting")
    assert hb["skipped"] is False
    assert hb["session"]["status"] == "waiting"

    found = origins.lookup({"s-wait"})
    assert found["s-wait"]["state"] == "live"


def test_registry_hook_claude_heartbeat_waiting_and_idle(tmp_path):
    registry = tmp_path / "registry.json"
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()

    transcript = tmp_path / "s-hook.jsonl"
    _write_jsonl(
        transcript,
        [
            {"type": "user", "timestamp": "2026-12-17T10:00:00Z", "message": {"content": "run sleep"}},
            {
                "type": "user",
                "timestamp": "2026-12-17T10:00:02Z",
                "message": {"content": [{"type": "tool_result", "tool_use_id": "tu-1", "content": "ok"}]},
                "toolUseResult": {"backgroundTaskId": "b-hook"},
            },
        ],
    )

    strip_vars = {
        "ANA_SESSION_ID",
        "ANA_RUN_DIR",
        "AGENT_REGISTRY_TITLE",
        "CLAUDE_CODE_SESSION_ID",
        "CODEX_THREAD_ID",
        "CURSOR_CONVERSATION_ID",
    }
    env = {
        **{k: v for k, v in os.environ.items() if k not in strip_vars},
        "AGENT_REGISTRY_PATH": str(registry),
        "AGENT_REGISTRY_BIN": str(BIN),
        "AGENT_REGISTRY_SUMMARY_PROVIDER": "off",
        "AGENT_REGISTRY_DAEMON_PORT": str(port),
        "AGENT_REGISTRY_DAEMON_START_TIMEOUT": "5",
    }

    def run_hook(host: str, event: str, payload: dict) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [str(HOOK), host, event],
            input=json.dumps(payload),
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )

    base_payload = {
        "session_id": "s-hook",
        "cwd": str(tmp_path),
        "transcript_path": str(transcript),
    }

    try:
        assert run_hook("claude", "ensure", {**base_payload, "hook_event_name": "SessionStart"}).returncode == 0
        assert run_hook("claude", "ping", {**base_payload, "hook_event_name": "UserPromptSubmit"}).returncode == 0
        assert run_hook("claude", "heartbeat", {**base_payload, "hook_event_name": "Stop"}).returncode == 0

        list_proc = subprocess.run(
            [str(BIN), "list"], env=env, capture_output=True, text=True, timeout=15
        )
        assert list_proc.returncode == 0, list_proc.stderr
        assert "claude · s-hook · waiting" in list_proc.stdout

        # Finish background task and run next turn Stop -> returns to idle.
        _write_jsonl(
            transcript,
            [
                *[json.loads(line) for line in transcript.read_text(encoding="utf-8").splitlines()],
                {
                    "type": "queue-operation",
                    "operation": "enqueue",
                    "timestamp": "2026-12-17T10:02:02Z",
                    "content": "<task-notification>\n<task-id>b-hook</task-id>\n<status>completed</status>\n</task-notification>",
                },
            ],
        )
        assert run_hook("claude", "ping", {**base_payload, "hook_event_name": "UserPromptSubmit"}).returncode == 0
        assert run_hook("claude", "heartbeat", {**base_payload, "hook_event_name": "Stop"}).returncode == 0

        list_idle = subprocess.run(
            [str(BIN), "list"], env=env, capture_output=True, text=True, timeout=15
        )
        assert list_idle.returncode == 0, list_idle.stderr
        assert "claude · s-hook · idle" in list_idle.stdout

        # Non-Claude/non-agy host keeps idle on Stop even when fullyIdle=false or transcript has tasks.
        assert run_hook("codex", "ensure", {"session_id": "codex-idle", "cwd": str(tmp_path), "hook_event_name": "SessionStart"}).returncode == 0
        assert run_hook("codex", "heartbeat", {"session_id": "codex-idle", "cwd": str(tmp_path), "transcript_path": str(transcript), "fullyIdle": False, "hook_event_name": "Stop"}).returncode == 0
        list_codex = subprocess.run(
            [str(BIN), "list"], env=env, capture_output=True, text=True, timeout=15
        )
        assert "codex · codex-idle · idle" in list_codex.stdout

        # agy Stop with fullyIdle=false -> waiting; PreInvocation ping -> working; fullyIdle=true -> idle.
        agy_payload = {"conversationId": "agy-payload-1", "workspacePaths": [str(tmp_path)]}
        assert run_hook("agy", "ensure", {**agy_payload, "hookEventName": "SessionStart"}).returncode == 0
        assert run_hook("agy", "ping", {**agy_payload, "hookEventName": "PreInvocation"}).returncode == 0
        assert run_hook("agy", "heartbeat", {**agy_payload, "fullyIdle": False, "hookEventName": "Stop"}).returncode == 0
        list_agy_wait = subprocess.run(
            [str(BIN), "list"], env=env, capture_output=True, text=True, timeout=15
        )
        assert "agy · agy-payload-1 · waiting" in list_agy_wait.stdout

        assert run_hook("agy", "ping", {**agy_payload, "hookEventName": "PreInvocation"}).returncode == 0
        list_agy_work = subprocess.run(
            [str(BIN), "list"], env=env, capture_output=True, text=True, timeout=15
        )
        assert "agy · agy-payload-1 · working" in list_agy_work.stdout

        assert run_hook("agy", "heartbeat", {**agy_payload, "fullyIdle": True, "hookEventName": "Stop"}).returncode == 0
        list_agy_idle = subprocess.run(
            [str(BIN), "list"], env=env, capture_output=True, text=True, timeout=15
        )
        assert "agy · agy-payload-1 · idle" in list_agy_idle.stdout
    finally:
        # Stop the temp daemon started by BIN so we leave no orphan daemon behind.
        pid_file = tmp_path / "daemon.pid"
        if pid_file.is_file():
            try:
                os.kill(int(pid_file.read_text().strip()), 15)
            except OSError:
                pass


def test_agy_background_tasks_payload_and_process_fallback():
    ps_with_child = [
        "400 1 /Users/x/.local/bin/agy --print hi",
        "401 400 /bin/sh -c /repo/modules/registry/plugin/scripts/registry-hook agy heartbeat",
        "402 400 /opt/homebrew/bin/uv tool uvx mcp-grafana",
        "403 400 <defunct>",
        "404 400 /bin/sleep 120",
    ]
    ps_idle_only = ps_with_child[:-1]

    # Payload fullyIdle is authoritative when present.
    assert claude_tasks.has_agy_background_tasks(
        "s-agy", pid=400, fully_idle=False, ps_lines=ps_idle_only, exclude_pids={401}
    ) == {"waiting": True, "source": "payload", "tasks": []}
    assert claude_tasks.has_agy_background_tasks(
        "s-agy", pid=400, fully_idle=True, ps_lines=ps_with_child, exclude_pids={401}
    ) == {"waiting": False, "source": "payload", "tasks": []}

    # Omitted fullyIdle falls back to non-helper child processes of agy pid.
    assert claude_tasks.has_agy_background_tasks(
        "s-agy", pid=400, fully_idle=None, ps_lines=ps_with_child, exclude_pids={401}
    ) == {"waiting": True, "source": "process", "tasks": []}
    assert claude_tasks.has_agy_background_tasks(
        "s-agy", pid=400, fully_idle=None, ps_lines=ps_idle_only, exclude_pids={401}
    ) == {"waiting": False, "source": "process", "tasks": []}
    assert claude_tasks.has_agy_background_tasks(
        "s-agy", pid=None, fully_idle=None, ps_lines=ps_idle_only, exclude_pids={401}
    ) == {"waiting": False, "source": "none", "tasks": []}
