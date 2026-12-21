import json
import os
import subprocess
import urllib.parse

import pytest

from agent_registry import forking, topics


class FakeRun:
    """Records each command; returns canned stdout keyed by the command's first three words."""

    def __init__(self, outputs=None, codes=None):
        self.calls = []
        self.envs = []
        self.outputs = outputs or {}
        self.codes = codes or {}

    def __call__(self, cmd, env=None):
        self.calls.append(list(cmd))
        self.envs.append(env)
        key = tuple(cmd[:3])
        return subprocess.CompletedProcess(cmd, self.codes.get(key, 0), stdout=self.outputs.get(key, ""), stderr="")


def test_cursor_backend_opens_glass_then_agents_deeplink(tmp_registry):
    topics.set_intent("claude", "p", "A")
    run = FakeRun()
    res = forking.fork("claude", "p", "Side", mode="side", brief_text="b", backend="cursor", directory="/proj", run=run)
    assert run.calls[0] == ["cursor", "--glass", "/proj"]
    assert run.calls[1][0] == "open"
    url = run.calls[1][1]
    assert url.startswith("cursor://anysphere.cursor-deeplink/prompt?")
    query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    assert query.get("mode") == ["agent"]
    prompt = query["text"][0]
    assert prompt == res["prompt"]
    assert f"agt registry intent --adopt {res['topic']['id']}" in prompt
    assert res["brief"] in prompt
    assert res["launched"] is True


def test_herdr_backend_splits_starts_and_prompts(tmp_registry):
    topics.set_intent("codex", "p", "A")
    run = FakeRun({("herdr", "pane", "split"): json.dumps({"result": {"pane": {"id": "p-9"}}})})
    res = forking.fork("codex", "p", "Side", mode="side", brief_text="b", backend="herdr", directory="/proj", run=run)
    name = f"fork-{res['topic']['id']}"
    assert run.calls[0] == [
        "herdr", "pane", "split", "--current", "--direction", "right", "--cwd", "/proj", "--no-focus",
    ]
    assert run.calls[1] == ["herdr", "agent", "start", name, "--kind", "codex", "--pane", "p-9"]
    assert run.calls[2] == ["herdr", "agent", "prompt", name, res["prompt"]]
    assert res["launched"] is True


def test_herdr_split_without_pane_id(tmp_registry):
    topics.set_intent("claude", "p", "A")
    run = FakeRun({("herdr", "pane", "split"): "{}"})
    res = forking.fork("claude", "p", "Side", mode="side", brief_text="b", backend="herdr", directory="/proj", run=run)
    assert res["launched"] is False
    assert "pane id" in res["error"]
    assert len(run.calls) == 1


def test_none_backend_runs_nothing(tmp_registry):
    topics.set_intent("claude", "p", "A")
    run = FakeRun()
    res = forking.fork("claude", "p", "Side", mode="side", brief_text="b", backend="none", directory="/proj", run=run)
    assert run.calls == []
    assert res["launched"] is False
    assert res["backend"] == "none"


def test_unknown_backend_writes_nothing(tmp_registry):
    topics.set_intent("claude", "p", "A")
    with pytest.raises(topics.TopicUsageError):
        forking.fork("claude", "p", "Side", mode="side", brief_text="b", backend="tmux", run=FakeRun())
    assert [e["event"] for e in topics.read_events("claude", "p")] == ["intent"]


def test_default_backend():
    assert forking.default_backend({"HERDR_ENV": "1"}) == "herdr"
    assert forking.default_backend({"CURSOR_LAYOUT": "glass"}) == "cursor"
    assert forking.default_backend({"CURSOR_AGENT": "1"}) == "cursor"
    assert forking.default_backend({"CURSOR_CONVERSATION_ID": "abc"}) == "cursor"
    assert forking.default_backend({}) == "none"


def test_default_backend_env_override_wins_over_herdr():
    assert forking.default_backend({"AGENT_REGISTRY_FORK_BACKEND": "none", "HERDR_ENV": "1"}) == "none"
    assert forking.default_backend({"AGENT_REGISTRY_FORK_BACKEND": "cursor", "HERDR_ENV": "1"}) == "cursor"
    assert forking.default_backend({"AGENT_REGISTRY_FORK_BACKEND": "bogus", "HERDR_ENV": "1"}) == "herdr"
    assert forking.default_backend({"AGENT_REGISTRY_FORK_BACKEND": "bogus"}) == "none"


def test_run_missing_binary_returns_127():
    res = forking._run(["definitely-not-a-binary-xyz"])
    assert res.returncode == 127
    assert res.stderr


ANA_RUN_MARKERS = (
    "AGENT_REGISTRY_TITLE",
    "ANA_RUN_DIR",
    "ANA_SESSION_ID",
    "ANA_RUN_PID",
)


def _set_ana_run_markers(monkeypatch):
    monkeypatch.setenv("AGENT_REGISTRY_TITLE", "worker · 0171")
    monkeypatch.setenv("ANA_RUN_DIR", "/tmp/ana-run-0171")
    monkeypatch.setenv("ANA_SESSION_ID", "ana-session-0171")
    monkeypatch.setenv("ANA_RUN_PID", "4242")


def _assert_runner_env_stripped(run):
    assert run.envs, "launcher was not called"
    for env in run.envs:
        assert env is not None
        for key in ANA_RUN_MARKERS:
            assert key not in env


def test_cursor_fork_strips_ana_run_markers_from_launcher_env(tmp_registry, monkeypatch):
    _set_ana_run_markers(monkeypatch)
    topics.set_intent("claude", "p", "A")
    run = FakeRun()
    forking.fork("claude", "p", "Side", mode="side", brief_text="b", backend="cursor", directory="/proj", run=run)
    _assert_runner_env_stripped(run)
    assert os_environ_still_has_markers()


def test_herdr_fork_strips_ana_run_markers_from_launcher_env(tmp_registry, monkeypatch):
    _set_ana_run_markers(monkeypatch)
    topics.set_intent("codex", "p", "A")
    run = FakeRun({("herdr", "pane", "split"): json.dumps({"result": {"pane": {"id": "p-9"}}})})
    forking.fork("codex", "p", "Side", mode="side", brief_text="b", backend="herdr", directory="/proj", run=run)
    _assert_runner_env_stripped(run)
    assert os_environ_still_has_markers()


def os_environ_still_has_markers():
    return all(os.environ.get(key) for key in ANA_RUN_MARKERS)


def test_herdr_failed_prompt_reports_error(tmp_registry):
    topics.set_intent("claude", "p", "A")
    run = FakeRun(
        {("herdr", "pane", "split"): json.dumps({"result": {"pane": {"id": "p-9"}}})},
        codes={("herdr", "agent", "prompt"): 1},
    )
    res = forking.fork("claude", "p", "Side", mode="side", brief_text="b", backend="herdr", directory="/proj", run=run)
    assert res["launched"] is False
    assert res["error"] == "herdr agent prompt failed"
    assert res["pane"] == "p-9"
