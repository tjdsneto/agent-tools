import json
import subprocess
from pathlib import Path

import pytest

from agent_registry import applog
from agent_registry.cli import main


def test_write_json_line_next_to_registry(tmp_registry, monkeypatch):
    monkeypatch.delenv("AGENT_REGISTRY_LOG_PATH", raising=False)
    monkeypatch.setenv("AGENT_REGISTRY_LOG_LEVEL", "debug")
    applog.write("debug", "hook", host="claude", lifecycle="end", hook="SessionEnd", session="abc")
    path = tmp_registry.parent / "agent-registry.log"
    assert path.exists()
    row = json.loads(path.read_text(encoding="utf-8").splitlines()[-1])
    assert row["level"] == "debug"
    assert row["msg"] == "hook"
    assert row["host"] == "claude"
    assert row["lifecycle"] == "end"
    assert row["hook"] == "SessionEnd"
    assert row["session"] == "abc"
    assert "ts" in row


def test_log_path_override(tmp_path, monkeypatch):
    custom = tmp_path / "custom.log"
    monkeypatch.setenv("AGENT_REGISTRY_LOG_PATH", str(custom))
    monkeypatch.setenv("AGENT_REGISTRY_LOG_LEVEL", "debug")
    applog.write("debug", "x")
    assert custom.exists()


def test_level_filter_drops_debug_when_info(tmp_registry, monkeypatch):
    monkeypatch.delenv("AGENT_REGISTRY_LOG_PATH", raising=False)
    monkeypatch.setenv("AGENT_REGISTRY_LOG_LEVEL", "info")
    applog.write("debug", "hook")
    applog.write("info", "kept")
    path = tmp_registry.parent / "agent-registry.log"
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0])["msg"] == "kept"


def test_write_never_raises(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_REGISTRY_LOG_PATH", str(tmp_path / "nope" / "x.log"))
    monkeypatch.setenv("AGENT_REGISTRY_LOG_LEVEL", "debug")
    # Parent is a file so mkdir fails — still must not raise.
    (tmp_path / "nope").write_text("not-a-dir", encoding="utf-8")
    applog.write("debug", "hook")


def test_cli_log_writes(tmp_registry, monkeypatch, capsys):
    monkeypatch.delenv("AGENT_REGISTRY_LOG_PATH", raising=False)
    monkeypatch.setenv("AGENT_REGISTRY_LOG_LEVEL", "debug")
    code = main([
        "log", "debug", "hook",
        "--host", "claude",
        "--lifecycle", "ping",
        "--hook", "UserPromptSubmit",
        "--session-id", "s1",
    ])
    assert code == 0
    path = tmp_registry.parent / "agent-registry.log"
    row = json.loads(path.read_text(encoding="utf-8").splitlines()[-1])
    assert row["lifecycle"] == "ping"
    assert row["session"] == "s1"


HOOK = Path(__file__).resolve().parents[1] / "plugin" / "scripts" / "registry-hook"
HOOK_LOG = Path(__file__).resolve().parents[1] / "plugin" / "scripts" / "hook-log"
BIN = Path(__file__).resolve().parents[1] / "bin" / "agent-registry"


@pytest.mark.parametrize("script", [HOOK, HOOK_LOG])
def test_hook_scripts_log_debug_line(tmp_path, monkeypatch, script):
    log_path = tmp_path / "agent-registry.log"
    env = {
        **{k: v for k, v in __import__("os").environ.items()},
        "AGENT_REGISTRY_PATH": str(tmp_path / "registry.json"),
        "AGENT_REGISTRY_LOG_PATH": str(log_path),
        "AGENT_REGISTRY_LOG_LEVEL": "debug",
        "AGENT_REGISTRY_BIN": str(BIN),
        "AGENT_REGISTRY_SUMMARY_PROVIDER": "off",
    }
    payload = {
        "session_id": "sess-hook-log",
        "hook_event_name": "SessionEnd",
        "cwd": str(tmp_path),
    }
    if script == HOOK:
        proc = subprocess.run(
            [str(HOOK), "claude", "end"],
            input=json.dumps(payload),
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )
    else:
        proc = subprocess.run(
            [str(HOOK_LOG)],
            input=json.dumps(payload),
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )
    assert proc.returncode == 0, proc.stderr
    assert log_path.exists(), proc.stderr
    rows = [json.loads(line) for line in log_path.read_text().splitlines() if line.strip()]
    hook_rows = [r for r in rows if r.get("msg") == "hook"]
    assert hook_rows, rows
    last = hook_rows[-1]
    assert last["level"] == "debug"
    assert last["session"] == "sess-hook-log"
    assert last["hook"] == "SessionEnd"
