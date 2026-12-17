import json
from agent_registry.cli import main
from agent_registry.constants import EXIT_NOT_FOUND, EXIT_OK


def test_cli_ensure_heartbeat_end(tmp_registry, capsys, daemon_port):
    assert main([
        "ensure", "--type", "claude", "--session-id", "s1", "--directory", "/p"
    ]) == 0
    out = json.loads(capsys.readouterr().out)
    assert "registry_id" in out["session"]

    assert main(["heartbeat", "--type", "claude", "--session-id", "s1"]) == 0
    hb = json.loads(capsys.readouterr().out)
    assert "skipped" in hb

    assert main(["end", "--type", "claude", "--session-id", "s1"]) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True


def test_cli_self_success(tmp_registry, capsys, daemon_port):
    assert main([
        "ensure", "--type", "cursor", "--session-id", "c1", "--directory", "/p"
    ]) == EXIT_OK
    ensured = json.loads(capsys.readouterr().out)
    rid = ensured["session"]["registry_id"]

    assert main(["self", "--type", "cursor", "--session-id", "c1"]) == EXIT_OK
    view = json.loads(capsys.readouterr().out)
    assert view["registry_id"] == rid
    assert view["session_id"] == "c1"


def test_cli_self_not_found(tmp_registry, capsys, daemon_port):
    assert main(["self", "--type", "claude", "--session-id", "gone"]) == EXIT_NOT_FOUND
    err = capsys.readouterr().err
    assert "not found" in err.lower()


def test_cli_ensure_and_heartbeat_conversation_id(tmp_registry, capsys, daemon_port):
    assert main([
        "ensure", "--type", "agy", "--session-id", "ana-1", "--directory", "/p",
        "--conversation-id", "conv-1",
    ]) == EXIT_OK
    ensured = json.loads(capsys.readouterr().out)
    assert ensured["session"]["session_id"] == "ana-1"
    assert ensured["session"]["conversation_id"] == "conv-1"

    assert main([
        "heartbeat", "--type", "agy", "--session-id", "ana-1",
        "--conversation-id", "conv-2",
    ]) == EXIT_OK
    hb = json.loads(capsys.readouterr().out)
    assert hb["skipped"] is False
    assert hb["session"]["conversation_id"] == "conv-2"


def test_cli_claude_short_run_archives_model_without_live_request(
    tmp_registry, capsys, tmp_path, monkeypatch
):
    import socket
    from agent_registry.client import stop_if_ours

    monkeypatch.setenv("HOME", str(tmp_path))
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    monkeypatch.setenv("AGENT_REGISTRY_DAEMON_PORT", str(port))
    monkeypatch.setenv("AGENT_REGISTRY_DAEMON_START_TIMEOUT", "5")

    projects = tmp_path / ".claude" / "projects" / "demo"
    projects.mkdir(parents=True)
    sid = "claude-cli-short-run"
    jsonl = projects / f"{sid}.jsonl"

    try:
        assert main([
            "ensure", "--type", "claude", "--session-id", sid, "--directory", "/p"
        ]) == EXIT_OK
        ensured = json.loads(capsys.readouterr().out)
        assert ensured["session"]["model"] is None

        jsonl.write_text(
            json.dumps(
                {
                    "type": "assistant",
                    "message": {
                        "role": "assistant",
                        "model": "claude-opus-5-5",
                        "content": [{"type": "text", "text": "pong"}],
                    },
                }
            )
            + "\n",
            encoding="utf-8",
        )

        assert main(["end", "--type", "claude", "--session-id", sid]) == EXIT_OK
        assert json.loads(capsys.readouterr().out)["ok"] is True

        assert main(["archive", "show", sid]) == EXIT_OK
        archived = json.loads(capsys.readouterr().out)
        assert archived["session"]["model"] == "claude-opus-5-5"
    finally:
        stop_if_ours()
