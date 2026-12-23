import json
import os
import subprocess
from pathlib import Path

HOOK = Path(__file__).resolve().parents[1] / "plugin" / "scripts" / "registry-hook"
BIN = Path(__file__).resolve().parents[1] / "bin" / "agent-registry"


def _base_env(tmp_path: Path, port: int, registry: Path) -> dict[str, str]:
    env = {
        **os.environ,
        "HOME": str(tmp_path),
        "AGENT_REGISTRY_PATH": str(registry),
        "AGENT_REGISTRY_BIN": str(BIN),
        "AGENT_REGISTRY_SUMMARY_PROVIDER": "off",
        "AGENT_REGISTRY_DAEMON_PORT": str(port),
        "AGENT_REGISTRY_DAEMON_START_TIMEOUT": "5",
    }
    env.pop("AGENT_REGISTRY_TITLE", None)
    env.pop("AGENT_REGISTRY_PARENT_SESSION", None)
    env.pop("ANA_RUN_DIR", None)
    env.pop("ANA_SESSION_ID", None)
    return env


def _run_hook(event: str, payload: dict, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(HOOK), "claude", event],
        input=json.dumps(payload),
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )


def _session_row(registry: Path, session_id: str) -> dict:
    data = json.loads(registry.read_text(encoding="utf-8"))
    sessions = data.get("sessions") or []
    return next(s for s in sessions if s.get("session_id") == session_id)


def test_env_title_wins_on_beat_reregister_over_payload_and_transcript(
    daemon_port, tmp_registry, tmp_path
):
    sid = "claude-autopilot-rereg"
    projects = tmp_path / ".claude" / "projects" / "demo"
    projects.mkdir(parents=True)
    (projects / f"{sid}.jsonl").write_text(
        json.dumps({"type": "custom-title", "customTitle": "Some generated title"}) + "\n",
        encoding="utf-8",
    )

    env = {
        **_base_env(tmp_path, daemon_port, tmp_registry),
        "AGENT_REGISTRY_TITLE": "worker · 0569",
    }
    payload = {
        "session_id": sid,
        "cwd": str(tmp_path),
        "hook_event_name": "UserPromptSubmit",
        "session_title": "Some generated title",
    }
    proc = _run_hook("ping", payload, env)
    assert proc.returncode == 0, proc.stderr
    assert _session_row(tmp_registry, sid)["title"] == "worker · 0569"


def test_env_title_stays_across_heartbeat_even_when_payload_has_session_title(
    daemon_port, tmp_registry, tmp_path
):
    sid = "claude-autopilot-hb"
    env = {
        **_base_env(tmp_path, daemon_port, tmp_registry),
        "AGENT_REGISTRY_TITLE": "worker · 0569",
    }
    start_payload = {
        "session_id": sid,
        "cwd": str(tmp_path),
        "hook_event_name": "SessionStart",
    }
    assert _run_hook("ensure", start_payload, env).returncode == 0
    assert _session_row(tmp_registry, sid)["title"] == "worker · 0569"

    hb_payload = {
        "session_id": sid,
        "cwd": str(tmp_path),
        "hook_event_name": "Stop",
        "session_title": "Initialize video worker worktree and branch setup",
    }
    assert _run_hook("heartbeat", hb_payload, env).returncode == 0
    assert _session_row(tmp_registry, sid)["title"] == "worker · 0569"


def test_without_env_title_payload_title_wins_on_beat_ensure(
    daemon_port, tmp_registry, tmp_path
):
    sid = "claude-interactive-payload"
    env = _base_env(tmp_path, daemon_port, tmp_registry)
    payload = {
        "session_id": sid,
        "cwd": str(tmp_path),
        "hook_event_name": "UserPromptSubmit",
        "session_title": "User payload title",
    }
    proc = _run_hook("ping", payload, env)
    assert proc.returncode == 0, proc.stderr
    assert _session_row(tmp_registry, sid)["title"] == "User payload title"


def test_without_env_or_payload_title_transcript_rename_still_shows(
    daemon_port, tmp_registry, tmp_path
):
    from agent_registry.client import stop_if_ours

    sid = "claude-interactive-rename"
    projects = tmp_path / ".claude" / "projects" / "demo"
    projects.mkdir(parents=True)
    jsonl = projects / f"{sid}.jsonl"
    jsonl.write_text(
        json.dumps({"type": "custom-title", "customTitle": "Initial title"}) + "\n",
        encoding="utf-8",
    )

    env = _base_env(tmp_path, daemon_port, tmp_registry)
    assert _run_hook("ensure", {"session_id": sid, "cwd": str(tmp_path)}, env).returncode == 0
    assert _session_row(tmp_registry, sid)["title"] == "Initial title"

    stop_if_ours()
    with jsonl.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"type": "custom-title", "customTitle": "Renamed by user"}) + "\n")
    assert _run_hook("heartbeat", {"session_id": sid, "cwd": str(tmp_path)}, env).returncode == 0
    assert _session_row(tmp_registry, sid)["title"] == "Renamed by user"
