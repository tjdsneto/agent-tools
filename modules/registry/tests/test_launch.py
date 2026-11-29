import os

from agent_registry import launch, lifecycle
from agent_registry.transport import codex_resume_argv, resume_argv, wake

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
