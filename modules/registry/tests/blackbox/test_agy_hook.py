"""Offline: Antigravity hook fields map to ensure (conversationId → session, google provider)."""
import json


def test_agy_ensure_parses_conversation_fields(box):
    workspace = box.root / "agy-workspace"
    workspace.mkdir()
    payload = {
        "conversationId": "agy-conv-42",
        "workspacePaths": [str(workspace)],
        "parentConversationId": "agy-parent-1",
        "model": "gemini-3-flash",
    }
    r = box.hook("agy", "ensure", payload)
    assert r.returncode == 0, r.stderr
    active = box.agt_json("registry", "list", "--json")["active"]
    row = next(s for s in active if s["session_id"] == "agy-conv-42")
    assert row["agent_type"] == "agy"
    assert row["provider"] == "google"
    assert row["directory"] == str(workspace)
    assert row["parent_session_id"] == "agy-parent-1"
    assert row["model"] == "gemini-3-flash"


def test_agy_ping_heartbeats_after_ensure(box):
    workspace = str(box.root)
    ensure = box.hook(
        "agy",
        "ensure",
        {
            "conversationId": "agy-ping-1",
            "workspacePaths": [workspace],
        },
    )
    assert ensure.returncode == 0, ensure.stderr
    ping = box.hook(
        "agy",
        "ping",
        {
            "conversationId": "agy-ping-1",
            "workspacePaths": [workspace],
        },
    )
    assert ping.returncode == 0, ping.stderr
    active = box.agt_json("registry", "list", "--json")["active"]
    assert any(s["session_id"] == "agy-ping-1" and s["agent_type"] == "agy" for s in active)


def test_agy_ensure_uses_ana_session_id_and_keeps_conversation_id(box):
    """E-2 / R-1 / R-2 / R-3 / R-4: stub bin records exact CLI args for ensure."""
    import stat

    log_file = box.root / "calls.jsonl"
    stub_bin = box.root / "stub-agent-registry"
    stub_bin.write_text(
        "#!/usr/bin/env python3\n"
        "import json, os, sys\n"
        "with open(os.environ['STUB_LOG'], 'a') as fh:\n"
        "    fh.write(json.dumps(sys.argv[1:]) + '\\n')\n",
        encoding="utf-8",
    )
    stub_bin.chmod(stub_bin.stat().st_mode | stat.S_IXUSR)

    base_env = {**box.env, "AGENT_REGISTRY_BIN": str(stub_bin), "STUB_LOG": str(log_file)}
    ws = str(box.root)

    # agy with ANA_SESSION_ID=Y -> --session-id Y and --conversation-id X
    r1 = box.hook(
        "agy", "ensure",
        {"conversation_id": "X", "workspacePaths": [ws]},
        env={**base_env, "ANA_SESSION_ID": "Y"},
    )
    assert r1.returncode == 0, r1.stderr

    # agy without ANA_SESSION_ID -> --session-id X
    r2 = box.hook(
        "agy", "ensure",
        {"conversation_id": "X", "workspacePaths": [ws]},
        env=base_env,
    )
    assert r2.returncode == 0, r2.stderr

    # claude with session_id=Z and ANA_SESSION_ID=Y -> --session-id Z (not re-keyed)
    r3 = box.hook(
        "claude", "ensure",
        {"session_id": "Z", "cwd": ws},
        env={**base_env, "ANA_SESSION_ID": "Y"},
    )
    assert r3.returncode == 0, r3.stderr

    # cursor and codex with ANA_SESSION_ID=Y -> not re-keyed
    r4 = box.hook(
        "cursor", "ensure",
        {"conversation_id": "C1", "workspace_roots": [ws], "hook_event_name": "sessionStart"},
        env={**base_env, "ANA_SESSION_ID": "Y"},
    )
    assert r4.returncode == 0, r4.stderr
    r5 = box.hook(
        "codex", "ensure",
        {"session_id": "CX1", "cwd": ws},
        env={**base_env, "ANA_SESSION_ID": "Y"},
    )
    assert r5.returncode == 0, r5.stderr

    calls = [json.loads(line) for line in log_file.read_text(encoding="utf-8").splitlines()]
    ensures = [c for c in calls if c and c[0] == "ensure"]
    assert len(ensures) == 5

    def sid_arg(argv):
        return argv[argv.index("--session-id") + 1]

    def conv_arg(argv):
        return argv[argv.index("--conversation-id") + 1] if "--conversation-id" in argv else None

    assert sid_arg(ensures[0]) == "Y"
    assert conv_arg(ensures[0]) == "X"
    assert sid_arg(ensures[1]) == "X"
    assert sid_arg(ensures[2]) == "Z"
    assert conv_arg(ensures[2]) is None
    assert sid_arg(ensures[3]) == "C1"
    assert conv_arg(ensures[3]) is None
    assert sid_arg(ensures[4]) == "CX1"
    assert conv_arg(ensures[4]) is None


def test_agy_autopilot_lifecycle_poll_and_archive(box):
    """E-1 / E-3: full lifecycle under ANA_SESSION_ID surfaces in poll and archive show."""
    ws = box.root / "autopilot-ws"
    ws.mkdir()
    ana_sid = "ana-run-session-123"
    conv_id = "agy-internal-conv-456"
    env = {
        **box.env,
        "ANA_SESSION_ID": ana_sid,
        "AGENT_REGISTRY_TITLE": "worker · 0155",
    }

    r_ens = box.hook(
        "agy", "ensure",
        {"conversationId": conv_id, "workspacePaths": [str(ws)]},
        env=env,
    )
    assert r_ens.returncode == 0, r_ens.stderr

    r_ping = box.hook(
        "agy", "ping",
        {"conversationId": conv_id, "workspacePaths": [str(ws)]},
        env=env,
    )
    assert r_ping.returncode == 0, r_ping.stderr

    poll = box.agt_json("registry", "poll", env=env)
    active = poll["active"]
    assert not any(s["session_id"] == conv_id for s in active)
    row = next(s for s in active if s["session_id"] == ana_sid)
    assert row["agent_type"] == "agy"
    assert row["title"] == "worker · 0155"
    assert row["conversation_id"] == conv_id
    assert row["status"] == "working"

    r_hb = box.hook(
        "agy", "heartbeat",
        {"conversationId": conv_id, "workspacePaths": [str(ws)]},
        env=env,
    )
    assert r_hb.returncode == 0, r_hb.stderr
    poll2 = box.agt_json("registry", "poll", env=env)
    row2 = next(s for s in poll2["active"] if s["session_id"] == ana_sid)
    assert row2["status"] == "idle"
    assert row2["conversation_id"] == conv_id

    r_end = box.hook(
        "agy", "end",
        {"conversationId": conv_id, "workspacePaths": [str(ws)]},
        env=env,
    )
    assert r_end.returncode == 0, r_end.stderr

    archived = box.agt_json("registry", "archive", "show", ana_sid, env=env)
    assert archived["session"]["session_id"] == ana_sid
    assert archived["session"]["conversation_id"] == conv_id
    assert archived["session"]["title"] == "worker · 0155"


def test_agy_ping_before_ensure_fallback_keeps_ana_session_id(box):
    """Missed SessionStart fallback from PreInvocation still keys on ANA_SESSION_ID."""
    ws = str(box.root)
    env = {**box.env, "ANA_SESSION_ID": "ana-missed-start"}
    r = box.hook(
        "agy", "ping",
        {"conversationId": "agy-conv-99", "workspacePaths": [ws]},
        env=env,
    )
    assert r.returncode == 0, r.stderr
    active = box.agt_json("registry", "poll", env=env)["active"]
    row = next(s for s in active if s["session_id"] == "ana-missed-start")
    assert row["conversation_id"] == "agy-conv-99"
