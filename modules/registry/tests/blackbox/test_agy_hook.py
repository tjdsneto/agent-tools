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


def _write_run_meta(run_dir, engine):
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "meta.json").write_text(
        json.dumps({"engine": engine, "sessionId": "S"}),
        encoding="utf-8",
    )


def test_agy_rekeys_only_when_run_engine_is_agy(box):
    """E-2: ANA_SESSION_ID re-keys only for an agy Ana run, or when there is no run folder."""
    ws = str(box.root)
    payload_id = "agy-nested-conv"
    ana_sid = "S"

    cursor_run = box.root / "run-cursor"
    agy_run = box.root / "run-agy"
    antigravity_run = box.root / "run-antigravity"
    _write_run_meta(cursor_run, "cursor")
    _write_run_meta(agy_run, "agy")
    _write_run_meta(antigravity_run, "antigravity")

    # (a) nested agy inside a Cursor run: key on the payload conversation id
    r_a = box.hook(
        "agy", "ensure",
        {"conversationId": payload_id, "workspacePaths": [ws]},
        env={**box.env, "ANA_SESSION_ID": ana_sid, "ANA_RUN_DIR": str(cursor_run)},
    )
    assert r_a.returncode == 0, r_a.stderr
    active_a = box.agt_json("registry", "list", "--json")["active"]
    assert any(s["session_id"] == payload_id and s["agent_type"] == "agy" for s in active_a)
    assert not any(s["session_id"] == ana_sid for s in active_a)

    # drop the nested row so (b) can reuse the same scratch registry
    box.agt("registry", "end", "--type", "agy", "--session-id", payload_id)

    # (b) this agy process is the Ana run: key on S, keep conversation_id
    r_b = box.hook(
        "agy", "ensure",
        {"conversationId": payload_id, "workspacePaths": [ws]},
        env={**box.env, "ANA_SESSION_ID": ana_sid, "ANA_RUN_DIR": str(agy_run)},
    )
    assert r_b.returncode == 0, r_b.stderr
    active_b = box.agt_json("registry", "list", "--json")["active"]
    row_b = next(s for s in active_b if s["session_id"] == ana_sid)
    assert row_b["agent_type"] == "agy"
    assert row_b["conversation_id"] == payload_id
    assert not any(s["session_id"] == payload_id for s in active_b)

    box.agt("registry", "end", "--type", "agy", "--session-id", ana_sid)

    # antigravity alias is the same as agy
    r_alias = box.hook(
        "agy", "ensure",
        {"conversationId": payload_id, "workspacePaths": [ws]},
        env={**box.env, "ANA_SESSION_ID": ana_sid, "ANA_RUN_DIR": str(antigravity_run)},
    )
    assert r_alias.returncode == 0, r_alias.stderr
    active_alias = box.agt_json("registry", "list", "--json")["active"]
    row_alias = next(s for s in active_alias if s["session_id"] == ana_sid)
    assert row_alias["conversation_id"] == payload_id
    box.agt("registry", "end", "--type", "agy", "--session-id", ana_sid)

    # (c) no ANA_RUN_DIR: re-key as before
    r_c = box.hook(
        "agy", "ensure",
        {"conversationId": payload_id, "workspacePaths": [ws]},
        env={**box.env, "ANA_SESSION_ID": ana_sid},
    )
    assert r_c.returncode == 0, r_c.stderr
    active_c = box.agt_json("registry", "list", "--json")["active"]
    row_c = next(s for s in active_c if s["session_id"] == ana_sid)
    assert row_c["conversation_id"] == payload_id
    assert not any(s["session_id"] == payload_id for s in active_c)

    box.agt("registry", "end", "--type", "agy", "--session-id", ana_sid)

    # ANA_RUN_DIR set but meta.json missing: do not re-key
    missing_run = box.root / "run-missing-meta"
    missing_run.mkdir()
    r_missing = box.hook(
        "agy", "ensure",
        {"conversationId": payload_id, "workspacePaths": [ws]},
        env={**box.env, "ANA_SESSION_ID": ana_sid, "ANA_RUN_DIR": str(missing_run)},
    )
    assert r_missing.returncode == 0, r_missing.stderr
    active_missing = box.agt_json("registry", "list", "--json")["active"]
    assert any(s["session_id"] == payload_id for s in active_missing)
    assert not any(s["session_id"] == ana_sid for s in active_missing)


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


def test_agy_autopilot_and_interactive_evicted_when_process_exits(box):
    """E-2: autopilot and interactive agy rows record their agy pid, survive while alive, and archive on exit."""
    import json as _json
    import shlex
    import subprocess
    import time
    from pathlib import Path

    env = {**box.env, "AGENT_REGISTRY_EVICT_SECONDS": "0.1"}
    hook = Path(__file__).resolve().parents[2] / "plugin" / "scripts" / "registry-hook"
    ws = box.root / "ws"
    ws.mkdir()

    def spawn_agy(session_env: dict, conv_id: str, ready_file: Path) -> subprocess.Popen:
        payload = _json.dumps({"conversationId": conv_id, "workspacePaths": [str(ws)]})
        script = (
            f"printf %s {shlex.quote(payload)} | {shlex.quote(str(hook))} agy ensure; "
            f"printf %s {shlex.quote(payload)} | {shlex.quote(str(hook))} agy ping; "
            f"printf %s {shlex.quote(payload)} | {shlex.quote(str(hook))} agy heartbeat; "
            f"touch {shlex.quote(str(ready_file))}; "
            "while true; do sleep 0.2; done"
        )
        return subprocess.Popen(
            ["/bin/bash", "-c", f"exec -a agy /bin/bash -c {shlex.quote(script)}"],
            env={**env, **session_env},
        )

    auto_ready = box.root / "auto.ready"
    inter_ready = box.root / "inter.ready"
    p_auto = spawn_agy(
        {"ANA_SESSION_ID": "ana-auto-e2", "AGENT_REGISTRY_TITLE": "worker · 0156"},
        "agy-conv-auto",
        auto_ready,
    )
    p_inter = spawn_agy({}, "agy-conv-inter", inter_ready)
    try:
        deadline = time.monotonic() + 10
        while not (auto_ready.exists() and inter_ready.exists()):
            assert time.monotonic() < deadline, "timed out waiting for fake agy hooks"
            time.sleep(0.05)

        # Let the daemon's evict loop tick while both processes live.
        time.sleep(0.35)
        poll_live = box.agt_json("registry", "poll", env=env)
        by_id = {s["session_id"]: s for s in poll_live["active"]}
        assert by_id["ana-auto-e2"]["pid"] == p_auto.pid
        assert by_id["agy-conv-inter"]["pid"] == p_inter.pid

        # Exit both agy processes; daemon evict loop must archive them as dead_pid.
        p_auto.terminate()
        p_inter.terminate()
        p_auto.wait(timeout=5)
        p_inter.wait(timeout=5)

        deadline = time.monotonic() + 5
        while True:
            poll_after = box.agt_json("registry", "poll", env=env)
            remaining = {s["session_id"] for s in poll_after["active"] + poll_after["stale"]}
            if "ana-auto-e2" not in remaining and "agy-conv-inter" not in remaining:
                break
            assert time.monotonic() < deadline, f"rows still live after process exit: {remaining}"
            time.sleep(0.1)

        archived = box.agt_json("registry", "archive", "list", "--json", "--reason", "dead_pid", env=env)
        archived_ids = {e["session"]["session_id"] for e in archived["events"]}
        assert {"ana-auto-e2", "agy-conv-inter"} <= archived_ids
    finally:
        for p in (p_auto, p_inter):
            if p.poll() is None:
                p.terminate()
                p.wait(timeout=5)


def test_agy_heartbeat_waiting_with_child_process_and_idle_without(box):
    """E-2: fake agy parent sends --status waiting with a non-hook child, and --status idle with none."""
    import json as _json
    import shlex
    import stat
    import subprocess
    import time
    from pathlib import Path

    hook = Path(__file__).resolve().parents[2] / "plugin" / "scripts" / "registry-hook"
    real_bin = box.env["AGENT_REGISTRY_BIN"]
    log_file = box.root / "calls.jsonl"
    rec_bin = box.root / "rec-agent-registry"
    rec_bin.write_text(
        "#!/usr/bin/env python3\n"
        "import json, os, sys\n"
        "with open(os.environ['REC_LOG'], 'a', encoding='utf-8') as fh:\n"
        "    fh.write(json.dumps(sys.argv[1:]) + '\\n')\n"
        "os.execv(os.environ['REAL_BIN'], [os.environ['REAL_BIN'], *sys.argv[1:]])\n",
        encoding="utf-8",
    )
    rec_bin.chmod(rec_bin.stat().st_mode | stat.S_IXUSR)

    env = {
        **box.env,
        "AGENT_REGISTRY_BIN": str(rec_bin),
        "REAL_BIN": real_bin,
        "REC_LOG": str(log_file),
    }
    ws = box.root / "ws-bg"
    ws.mkdir()
    payload = _json.dumps({"conversationId": "agy-bg-conv", "workspacePaths": [str(ws)]})

    # (a) Fake agy parent with a non-hook child process (sleep) -> heartbeat sends --status waiting.
    # Then (b) terminate the child, ping -> working, heartbeat with no child -> --status idle.
    step_a_done = box.root / "step_a.done"
    step_b_done = box.root / "step_b.done"
    script = (
        f"printf %s {shlex.quote(payload)} | {shlex.quote(str(hook))} agy ensure; "
        f"printf %s {shlex.quote(payload)} | {shlex.quote(str(hook))} agy ping; "
        "sleep 30 & bg_pid=$!; "
        f"printf %s {shlex.quote(payload)} | {shlex.quote(str(hook))} agy heartbeat; "
        f"touch {shlex.quote(str(step_a_done))}; "
        "kill $bg_pid 2>/dev/null || true; "
        "wait $bg_pid 2>/dev/null || true; "
        f"printf %s {shlex.quote(payload)} | {shlex.quote(str(hook))} agy ping; "
        f"printf %s {shlex.quote(payload)} | {shlex.quote(str(hook))} agy heartbeat; "
        f"touch {shlex.quote(str(step_b_done))}"
    )
    proc = subprocess.Popen(
        ["/bin/bash", "-c", f"exec -a agy /bin/bash -c {shlex.quote(script)}"],
        env=env,
    )
    try:
        deadline = time.monotonic() + 15
        while not step_a_done.exists():
            assert proc.poll() is None or step_a_done.exists()
            assert time.monotonic() < deadline, "timed out waiting for step (a)"
            time.sleep(0.05)

        poll_a = box.agt_json("registry", "poll", env=box.env)
        row_a = next(s for s in poll_a["active"] if s["session_id"] == "agy-bg-conv")
        assert row_a["status"] == "waiting"

        proc.wait(timeout=15)
        assert proc.returncode == 0
        assert step_b_done.exists()

        poll_b = box.agt_json("registry", "poll", env=box.env)
        row_b = next(s for s in poll_b["active"] if s["session_id"] == "agy-bg-conv")
        assert row_b["status"] == "idle"

        calls = [_json.loads(line) for line in log_file.read_text(encoding="utf-8").splitlines()]
        heartbeats = [c for c in calls if c and c[0] == "heartbeat"]
        statuses = [c[c.index("--status") + 1] for c in heartbeats]
        # ping -> working, (a) heartbeat -> waiting, ping -> working, (b) heartbeat -> idle
        assert statuses == ["working", "waiting", "working", "idle"]
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=5)
