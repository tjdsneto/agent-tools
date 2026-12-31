import os

from agent_registry import launch, lifecycle
from agent_registry.transport import codex_resume_argv, cursor_resume_argv, resume_argv, wake

NARROW = [
    "claude", "-p", "--output-format", "json", "--session-id", "s1",
    "--allowedTools", "Read", "Grep", "Edit(.ana/**)", "Bash(git -C repo log:*)",
    "--model", "opus",
]
IDE = [
    "claude", "--output-format", "stream-json", "--permission-prompt-tool=stdio",
    "--permission-mode=bypassPermissions", "--allow-dangerously-skip-permissions",
]


def test_permission_args_keeps_only_permission_flags():
    assert launch.permission_args(NARROW[1:]) == [
        "--allowedTools", "Read", "Grep", "Edit(.ana/**)", "Bash(git -C repo log:*)",
    ]
    assert launch.permission_args(IDE[1:]) == [
        "--permission-mode", "bypassPermissions", "--allow-dangerously-skip-permissions",
    ]


def test_permission_args_inline_and_spaced_forms():
    argv = ["--permission-mode", "plan", "--disallowed-tools=Bash", "--add-dir", "/a", "/b", "-p"]
    assert launch.permission_args(argv) == [
        "--permission-mode", "plan", "--disallowed-tools", "Bash", "--add-dir", "/a", "/b",
    ]


def test_permission_args_default_launch_is_empty():
    assert launch.permission_args(["--resume", "s1", "-p", "hi"]) == []


def test_process_argv_reads_this_process():
    argv = launch.process_argv(os.getpid())
    assert argv and "python" in argv[0].lower()


def test_record_and_load(tmp_registry):
    assert launch.load("s1") is None
    assert launch.record("s1", 7, argv_of=lambda pid: NARROW) == launch.permission_args(NARROW[1:])
    assert launch.load("s1")[0] == "--allowedTools"


def test_record_default_launch_is_known_and_empty(tmp_registry):
    launch.record("s1", 7, argv_of=lambda pid: ["claude"])
    assert launch.load("s1") == []


def test_record_unreadable_argv_saves_nothing(tmp_registry):
    assert launch.record("s1", 7, argv_of=lambda pid: None) is None
    assert launch.load("s1") is None


def test_record_survives_session_end(tmp_registry, monkeypatch):
    monkeypatch.setattr(launch, "process_argv", lambda pid: NARROW)
    lifecycle.ensure("claude", "s1", "/proj", pid=7, record_launch=True)
    lifecycle.end("claude", "s1")
    assert launch.load("s1")[0] == "--allowedTools"


def test_ensure_records_only_when_asked(tmp_registry, monkeypatch):
    monkeypatch.setattr(launch, "process_argv", lambda pid: NARROW)
    lifecycle.ensure("claude", "s1", "/proj", pid=7)
    assert launch.load("s1") is None
    lifecycle.ensure("codex", "s2", "/proj", pid=7, record_launch=True)
    assert launch.load("s2") is None
    assert launch.load("s2", "codex") is None


def test_resume_replays_recorded_flags_before_settings():
    argv = resume_argv("s1", "the answer", claude="claude", permissions=["--allowedTools", "Read", "Grep"])
    assert "--dangerously-skip-permissions" not in argv
    i = argv.index("--allowedTools")
    assert argv[i:i + 3] == ["--allowedTools", "Read", "Grep"]
    # A variadic flag would swallow the message unless another flag ends it.
    assert argv[i + 3] == "--settings"
    assert argv[-1] == "the answer"


def test_resume_with_default_launch_adds_nothing():
    argv = resume_argv("s1", "m", claude="claude", permissions=[])
    assert argv == ["claude", "-p", "--resume", "s1", "--settings", argv[5], "m"]


def test_resume_unknown_bypasses_by_default(monkeypatch):
    monkeypatch.delenv("AGENT_REGISTRY_RESUME_BYPASS_UNKNOWN", raising=False)
    assert "--dangerously-skip-permissions" in resume_argv("s1", "m")


def test_resume_unknown_bypass_can_be_turned_off(monkeypatch):
    monkeypatch.setenv("AGENT_REGISTRY_RESUME_BYPASS_UNKNOWN", "0")
    assert "--dangerously-skip-permissions" not in resume_argv("s1", "m")


def test_wake_resume_uses_recorded_flags(tmp_registry, monkeypatch):
    monkeypatch.setattr(launch, "process_argv", lambda pid: NARROW)
    lifecycle.ensure("claude", "s1", "/proj", peer_name="n", pid=3, record_launch=True)
    calls = []

    def runner(argv, cwd):
        calls.append(argv)
        return "", 0

    wake("s1", "m", alive_check=lambda pid: False, runner=runner)
    assert "--dangerously-skip-permissions" not in calls[0]
    assert "Bash(git -C repo log:*)" in calls[0]


# Codex

CODEX_NARROW = [
    "/opt/homebrew/bin/codex", "-c", 'model="gpt-6"', "--sandbox", "read-only",
    "-a", "on-request", "-c", "sandbox_workspace_write.network_access=false",
    "--add-dir", "/x", "fix the bug",
]
CODEX_EXEC = [
    "codex", "exec", "-s=workspace-write", "--ask-for-approval=never",
    "-csandbox_permissions=[\"disk-full-read-access\"]", "-m", "o3", "do it",
]
CODEX_YOLO = ["codex", "--yolo", "resume", "thread-9"]
CODEX_APP = [
    "/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex",
    "-c", "features.code_mode_host=true", "app-server", "--analytics-default-enabled",
]


def test_codex_args_translates_sandbox_and_approval_to_config():
    assert launch.codex_args(CODEX_NARROW[1:]) == [
        "-c", "sandbox_workspace_write.network_access=false",
        "-c", 'sandbox_mode="read-only"',
        "-c", 'approval_policy="on-request"',
    ]


def test_codex_args_inline_forms_and_exec_subcommand():
    assert launch.codex_args(CODEX_EXEC[1:]) == [
        "-c", 'sandbox_permissions=["disk-full-read-access"]',
        "-c", 'sandbox_mode="workspace-write"',
        "-c", 'approval_policy="never"',
    ]


def test_codex_args_bypass_switch_and_alias():
    assert launch.codex_args(CODEX_YOLO[1:]) == ["--dangerously-bypass-approvals-and-sandbox"]
    assert launch.codex_args(["--dangerously-bypass-approvals-and-sandbox"]) == [
        "--dangerously-bypass-approvals-and-sandbox",
    ]


def test_codex_args_default_launch_is_empty():
    assert launch.codex_args([]) == []
    assert launch.codex_args(["exec", "-m", "o3", "hello"]) == []


def test_codex_args_app_server_is_not_a_launch():
    assert launch.codex_args(CODEX_APP[1:]) is None
    # A value that happens to be a subcommand name is a value, not the subcommand.
    assert launch.codex_args(["-m", "app-server", "-s", "read-only"]) == [
        "-c", 'sandbox_mode="read-only"',
    ]


def test_find_codex_pid_takes_nearest_codex_ancestor():
    argvs = {
        10: ["/bin/bash", "registry-hook"],
        11: ["/usr/bin/codex-code-mode-host"],
        12: ["/opt/homebrew/bin/codex", "-s", "read-only"],
        13: ["node", "/usr/lib/codex.js"],
    }
    found = launch.find_codex_pid(
        9, ancestors_of=lambda pid: [10, 11, 12, 13], argv_of=argvs.get,
    )
    assert found == 12
    assert launch.find_codex_pid(9, ancestors_of=lambda pid: [10, 11], argv_of=argvs.get) is None


def test_codex_record_and_load_kept_apart_from_claude(tmp_registry):
    launch.record("t1", 7, argv_of=lambda pid: CODEX_NARROW, agent_type="codex")
    assert launch.load("t1", "codex")[-1] == 'approval_policy="on-request"'
    assert launch.load("t1") is None


def test_codex_record_app_server_saves_nothing(tmp_registry):
    assert launch.record("t1", 7, argv_of=lambda pid: CODEX_APP, agent_type="codex") is None
    assert launch.load("t1", "codex") is None


def test_codex_ensure_records_from_launch_pid(tmp_registry, monkeypatch):
    seen = []
    monkeypatch.setattr(launch, "process_argv", lambda pid: seen.append(pid) or CODEX_NARROW)
    lifecycle.ensure("codex", "t1", "/proj", launch_pid=42, record_launch=True)
    assert seen == [42]
    assert 'sandbox_mode="read-only"' in launch.load("t1", "codex")
    lifecycle.end("codex", "t1")
    assert launch.load("t1", "codex") is not None


def test_codex_ensure_without_record_launch_saves_nothing(tmp_registry, monkeypatch):
    monkeypatch.setattr(launch, "process_argv", lambda pid: CODEX_NARROW)
    lifecycle.ensure("codex", "t1", "/proj", launch_pid=42)
    assert launch.load("t1", "codex") is None


def test_codex_resume_replays_recorded_settings():
    perms = launch.codex_args(CODEX_NARROW[1:])
    argv = codex_resume_argv("t1", "the answer", reply_path="/tmp/r", permissions=perms)
    assert argv[:3] == ["codex", "exec", "resume"]
    assert argv[3:3 + len(perms)] == perms
    assert "--dangerously-bypass-approvals-and-sandbox" not in argv
    assert argv[-2] == "t1"


def test_codex_resume_replays_recorded_bypass():
    argv = codex_resume_argv("t1", "m", permissions=["--dangerously-bypass-approvals-and-sandbox"])
    assert argv[3] == "--dangerously-bypass-approvals-and-sandbox"


def test_codex_resume_with_default_launch_adds_nothing():
    argv = codex_resume_argv("t1", "m", permissions=[])
    assert argv[:4] == ["codex", "exec", "resume", "--skip-git-repo-check"]
    assert "--dangerously-bypass-approvals-and-sandbox" not in argv


def test_codex_resume_unknown_bypasses_by_default(monkeypatch):
    monkeypatch.delenv("AGENT_REGISTRY_RESUME_BYPASS_UNKNOWN", raising=False)
    assert codex_resume_argv("t1", "m")[3] == "--dangerously-bypass-approvals-and-sandbox"


def test_codex_resume_unknown_bypass_can_be_turned_off(monkeypatch):
    monkeypatch.setenv("AGENT_REGISTRY_RESUME_BYPASS_UNKNOWN", "0")
    argv = codex_resume_argv("t1", "m")
    assert "--dangerously-bypass-approvals-and-sandbox" not in argv
    assert argv[3] == "--skip-git-repo-check"


def test_wake_codex_resume_uses_recorded_settings(tmp_registry, monkeypatch):
    monkeypatch.setattr(launch, "process_argv", lambda pid: CODEX_NARROW)
    lifecycle.ensure("codex", "t1", "/proj", launch_pid=42, record_launch=True)
    calls = []

    def runner(argv, cwd):
        calls.append(argv)
        return "", 0

    wake("t1", "m", codex_live=lambda sid: False, runner=runner)
    assert 'sandbox_mode="read-only"' in calls[0]
    assert "--dangerously-bypass-approvals-and-sandbox" not in calls[0]


def test_wake_codex_resume_existing_session_without_record_bypasses(tmp_registry, monkeypatch):
    monkeypatch.delenv("AGENT_REGISTRY_RESUME_BYPASS_UNKNOWN", raising=False)
    lifecycle.ensure("codex", "t1", "/proj")
    calls = []

    def runner(argv, cwd):
        calls.append(argv)
        return "", 0

    wake("t1", "m", codex_live=lambda sid: False, runner=runner)
    assert "--dangerously-bypass-approvals-and-sandbox" in calls[0]


def _ensure_params(monkeypatch, agent_type):
    from agent_registry import cli, client

    sent = []
    monkeypatch.setattr(client, "call", lambda op, params: sent.append((op, params)) or {"data": {}, "exit_code": 0})
    monkeypatch.setattr(cli, "_parent_from_process", lambda *a: None)
    cli.main(["ensure", "--type", agent_type, "--session-id", "t1", "--directory", "/proj"])
    return [p for op, p in sent if op == "ensure"][0]


def test_cli_codex_ensure_sends_the_codex_ancestor(monkeypatch):
    from agent_registry.constants import WAKE_ENV

    monkeypatch.delenv(WAKE_ENV, raising=False)
    monkeypatch.setattr(launch, "find_codex_pid", lambda start: 4242)
    params = _ensure_params(monkeypatch, "codex")
    assert params["launch_pid"] == 4242
    assert params["record_launch"] is True
    assert _ensure_params(monkeypatch, "claude")["launch_pid"] is None


def test_cli_codex_ensure_under_wake_sends_no_launch(monkeypatch):
    from agent_registry.constants import WAKE_ENV

    monkeypatch.setenv(WAKE_ENV, "1")
    monkeypatch.setattr(launch, "find_codex_pid", lambda start: 4242)
    params = _ensure_params(monkeypatch, "codex")
    assert params["launch_pid"] is None
    assert params["record_launch"] is False


# Cursor

# The bash wrapper renames the node process to `cursor-agent` and prepends its
# node flags plus the `index.js` entrypoint before the real arguments.
CURSOR_ENTRYPOINT = "/Users/tjdsneto/.local/share/cursor-agent/versions/2026.12.04-3564be9/index.js"
CURSOR_NARROW = [
    "cursor-agent", "--disable-sigusr1", "--use-system-ca", CURSOR_ENTRYPOINT,
    "--resume", "chat-9", "--mode", "plan", "--sandbox", "enabled", "review the plan",
]
CURSOR_FULL = [
    "cursor-agent", "--disable-sigusr1", "--use-system-ca", CURSOR_ENTRYPOINT,
    "--resume", "chat-10", "--force", "-p", "do it",
]
CURSOR_YOLO = ["cursor-agent", "--yolo", "resume", "chat-11"]
CURSOR_MODE_INLINE = ["cursor-agent", "--mode=ask", "--trust", "explain this"]
CURSOR_WORKER = [
    "cursor-agent", "--disable-sigusr1", "--use-system-ca", CURSOR_ENTRYPOINT,
    "--endpoint", "https://api2.cursor.sh", "worker", "start", "--worker-dir", "/proj",
]


def test_cursor_args_keeps_only_permission_flags():
    assert launch.cursor_args(CURSOR_NARROW[1:]) == ["--mode", "plan", "--sandbox", "enabled"]
    assert launch.cursor_args(CURSOR_FULL[1:]) == ["--force"]
    assert launch.cursor_args(CURSOR_MODE_INLINE[1:]) == ["--mode", "ask", "--trust"]


def test_cursor_args_yolo_maps_to_force():
    assert launch.cursor_args(CURSOR_YOLO[1:]) == ["--force"]


def test_cursor_args_default_launch_is_empty():
    assert launch.cursor_args([]) == []
    assert launch.cursor_args(["--resume", "chat-9", "-p", "hi"]) == []


def test_cursor_args_worker_is_not_a_launch():
    assert launch.cursor_args(CURSOR_WORKER[1:]) is None
    # A value that happens to be a subcommand name is a value, not the subcommand.
    assert launch.cursor_args(["-m", "worker", "--force"]) == ["--force"]


def test_find_cursor_pid_takes_nearest_cursor_agent_ancestor():
    argvs = {
        10: ["/bin/bash", "registry-hook"],
        11: ["/Applications/Cursor.app/Contents/MacOS/Cursor"],  # IDE: no flags in argv
        12: ["/Users/tjdsneto/.local/bin/cursor-agent", "--mode", "plan"],
        13: ["node", "/usr/lib/index.js"],
    }
    found = launch.find_cursor_pid(
        9, ancestors_of=lambda pid: [10, 11, 12, 13], argv_of=argvs.get,
    )
    assert found == 12
    # The IDE is not a cursor-agent, so nothing is found below it.
    assert launch.find_cursor_pid(9, ancestors_of=lambda pid: [10, 11], argv_of=argvs.get) is None


def test_find_cursor_pid_skips_worker_start_and_keeps_print_sessions():
    argvs = {
        10: ["/bin/bash", "registry-hook"],
        11: CURSOR_WORKER,
        12: ["/Users/tjdsneto/.local/bin/agent", "--print", "fix bug"],
        13: ["/Users/tjdsneto/.local/bin/cursor-agent", "--print", "fix bug"],
        14: ["/Users/tjdsneto/.local/bin/cursor-agent", "acp"],
        15: ["/Users/tjdsneto/.local/bin/cursor-agent", "-p", "worker"],
    }
    # Cursor's shared `worker start` daemon is not a single chat's process.
    assert launch.find_cursor_pid(9, ancestors_of=lambda pid: [10, 11], argv_of=argvs.get) is None
    assert launch.find_cursor_pid(9, ancestors_of=lambda pid: [10, 14], argv_of=argvs.get) is None
    # Headless `--print` runs keep their pid, even if `worker start` sits higher in the tree.
    assert launch.find_cursor_pid(9, ancestors_of=lambda pid: [10, 12, 11], argv_of=argvs.get) == 12
    assert launch.find_cursor_pid(9, ancestors_of=lambda pid: [10, 13], argv_of=argvs.get) == 13
    # `-p worker` is a print prompt, not the `worker` subcommand.
    assert launch.find_cursor_pid(9, ancestors_of=lambda pid: [10, 15], argv_of=argvs.get) == 15


def test_cursor_record_and_load_kept_apart_from_claude(tmp_registry):
    launch.record("t1", 7, argv_of=lambda pid: CURSOR_NARROW, agent_type="cursor")
    assert launch.load("t1", "cursor") == ["--mode", "plan", "--sandbox", "enabled"]
    assert launch.load("t1") is None


def test_cursor_record_worker_saves_nothing(tmp_registry):
    assert launch.record("t1", 7, argv_of=lambda pid: CURSOR_WORKER, agent_type="cursor") is None
    assert launch.load("t1", "cursor") is None


def test_cursor_ensure_records_from_launch_pid(tmp_registry, monkeypatch):
    seen = []
    monkeypatch.setattr(launch, "process_argv", lambda pid: seen.append(pid) or CURSOR_NARROW)
    lifecycle.ensure("cursor", "t1", "/proj", launch_pid=42, record_launch=True)
    assert seen == [42]
    assert "--mode" in launch.load("t1", "cursor")
    lifecycle.end("cursor", "t1")
    assert launch.load("t1", "cursor") is not None


def test_cursor_resume_replays_recorded_settings():
    perms = launch.cursor_args(CURSOR_NARROW[1:])
    argv = cursor_resume_argv("t1", "the answer", permissions=perms)
    assert argv[:2] == ["cursor-agent", "--resume"]
    assert argv[2] == "t1"
    assert argv[3:3 + len(perms)] == perms
    assert "--force" not in argv
    assert argv[-2:] == ["-p", "the answer"]


def test_cursor_resume_replays_recorded_force():
    argv = cursor_resume_argv("t1", "m", permissions=["--force"])
    assert "--force" in argv


def test_cursor_resume_with_default_launch_adds_nothing():
    argv = cursor_resume_argv("t1", "m", permissions=[])
    assert argv == ["cursor-agent", "--resume", "t1", "-p", "m"]
    assert "--force" not in argv


def test_cursor_resume_unknown_bypasses_by_default(monkeypatch):
    monkeypatch.delenv("AGENT_REGISTRY_RESUME_BYPASS_UNKNOWN", raising=False)
    assert "--force" in cursor_resume_argv("t1", "m")


def test_cursor_resume_unknown_bypass_can_be_turned_off(monkeypatch):
    monkeypatch.setenv("AGENT_REGISTRY_RESUME_BYPASS_UNKNOWN", "0")
    argv = cursor_resume_argv("t1", "m")
    assert "--force" not in argv
    assert argv == ["cursor-agent", "--resume", "t1", "-p", "m"]


def test_wake_cursor_resume_uses_recorded_settings(tmp_registry, monkeypatch):
    monkeypatch.setattr(launch, "process_argv", lambda pid: CURSOR_NARROW)
    lifecycle.ensure("cursor", "t1", "/proj", launch_pid=42, record_launch=True)
    calls = []

    def runner(argv, cwd):
        calls.append(argv)
        return "", 0

    wake("t1", "m", runner=runner)
    assert "--mode" in calls[0]
    assert "--force" not in calls[0]


def test_wake_cursor_resume_existing_session_without_record_bypasses(tmp_registry, monkeypatch):
    monkeypatch.delenv("AGENT_REGISTRY_RESUME_BYPASS_UNKNOWN", raising=False)
    lifecycle.ensure("cursor", "t1", "/proj")
    calls = []

    def runner(argv, cwd):
        calls.append(argv)
        return "", 0

    wake("t1", "m", runner=runner)
    assert "--force" in calls[0]


def test_find_agy_pid_takes_nearest_agy_ancestor():
    argvs = {
        10: ["/bin/sh", "-c", "registry-hook agy ensure"],
        11: ["/Users/tjdsneto/.local/bin/agy", "--print", "nested"],
        12: ["/Applications/Antigravity.app/Contents/MacOS/Antigravity"],
        13: ["/Users/tjdsneto/.local/bin/agy", "--print", "outer"],
    }
    assert launch.find_agy_pid(
        9, ancestors_of=lambda pid: [10, 11, 12, 13], argv_of=argvs.get,
    ) == 11
    # Desktop IDE process is not `agy` CLI and is skipped.
    assert launch.find_agy_pid(
        9, ancestors_of=lambda pid: [10, 12], argv_of=argvs.get,
    ) is None


def test_find_agy_pid_stops_at_first_agy_in_ppid_walk(monkeypatch):
    parents = {10: 11, 11: 12, 12: 13, 13: 1}
    visited = []
    argvs = {
        11: ["/bin/sh", "-c", "registry-hook agy ensure"],
        12: ["/Users/tjdsneto/.local/bin/agy", "-i"],
        13: ["/Users/tjdsneto/.local/bin/agy", "--print"],
    }

    def fake_ppid(pid):
        visited.append(pid)
        return parents.get(pid)

    monkeypatch.setattr(launch, "ppid_of", fake_ppid)
    assert launch.find_agy_pid(10, argv_of=argvs.get) == 12
    assert visited == [10, 11]


def test_cli_agy_ensure_and_heartbeat_send_agy_pid(monkeypatch):
    from agent_registry import cli, client

    sent = []
    monkeypatch.setattr(client, "call", lambda op, params: sent.append((op, params)) or {"data": {}, "exit_code": 0})
    monkeypatch.setattr(cli, "_parent_from_process", lambda *a: None)
    monkeypatch.setattr(launch, "find_agy_pid", lambda start: 4242)

    cli.main(["ensure", "--type", "agy", "--session-id", "a1", "--directory", "/proj"])
    cli.main(["heartbeat", "--type", "agy", "--session-id", "a1", "--status", "idle"])
    cli.main(["ensure", "--type", "agy", "--session-id", "a2", "--directory", "/proj", "--pid", "99"])
    cli.main(["ensure", "--type", "claude", "--session-id", "c1", "--directory", "/proj"])

    assert sent[0] == ("ensure", {**sent[0][1], "pid": 4242})
    assert sent[1] == ("heartbeat", {**sent[1][1], "pid": 4242})
    assert sent[2] == ("ensure", {**sent[2][1], "pid": 99})
    assert sent[3][1]["pid"] is None


def test_cli_cursor_ensure_and_heartbeat_send_cursor_pid(monkeypatch):
    from agent_registry import cli, client

    sent = []
    monkeypatch.setattr(client, "call", lambda op, params: sent.append((op, params)) or {"data": {}, "exit_code": 0})
    monkeypatch.setattr(cli, "_parent_from_process", lambda *a: None)
    monkeypatch.setattr(launch, "find_cursor_pid", lambda start: 4343)

    cli.main(["ensure", "--type", "cursor", "--session-id", "cur1", "--directory", "/proj"])
    cli.main(["heartbeat", "--type", "cursor", "--session-id", "cur1", "--status", "working"])
    cli.main(["ensure", "--type", "cursor", "--session-id", "cur2", "--directory", "/proj", "--pid", "99"])
    cli.main(["ensure", "--type", "claude", "--session-id", "c1", "--directory", "/proj"])

    assert sent[0][1]["pid"] == 4343
    assert sent[1][1]["pid"] == 4343
    assert sent[2][1]["pid"] == 99
    assert sent[3][1]["pid"] is None
