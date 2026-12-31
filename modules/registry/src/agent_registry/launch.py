"""Permission flags a Claude or Codex session was launched with, kept for a later resume.

A resumed run gets only the flags of the new command. Without this record a resume
cannot keep the limits the session started with (for example a narrowed --allowedTools,
or a read-only Codex sandbox). The record lives in its own file because SessionEnd
deletes the sidecar.
"""
from __future__ import annotations

import ctypes
import ctypes.util
import json
import os
import sys
import tempfile
from pathlib import Path

from agent_registry.models import now_iso
from agent_registry.process_parent import ancestor_pids, ppid_of
from agent_registry.session_state import data_dir

# Flags that take no value.
SWITCHES = frozenset({"--dangerously-skip-permissions", "--allow-dangerously-skip-permissions"})
# Flags that take one value.
SINGLE = frozenset({"--permission-mode"})
# Flags that take values up to the next flag.
VARIADIC = frozenset({
    "--allowedTools", "--allowed-tools",
    "--disallowedTools", "--disallowed-tools",
    "--tools", "--add-dir",
})

_CTL_KERN, _KERN_ARGMAX, _KERN_PROCARGS2 = 1, 8, 49


def _macos_argv(pid: int) -> list[str] | None:
    libc = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)
    argmax = ctypes.c_int(0)
    size = ctypes.c_size_t(ctypes.sizeof(argmax))
    if libc.sysctl((ctypes.c_int * 2)(_CTL_KERN, _KERN_ARGMAX), 2, ctypes.byref(argmax), ctypes.byref(size), None, 0):
        return None
    buf = ctypes.create_string_buffer(argmax.value)
    size = ctypes.c_size_t(argmax.value)
    if libc.sysctl((ctypes.c_int * 3)(_CTL_KERN, _KERN_PROCARGS2, pid), 3, buf, ctypes.byref(size), None, 0):
        return None
    raw = buf.raw[: size.value]
    argc = int.from_bytes(raw[:4], sys.byteorder)
    # argc, then the exec path, NUL padding, then argv.
    rest = raw[4:]
    rest = rest[rest.find(b"\0"):].lstrip(b"\0")
    return [part.decode(errors="replace") for part in rest.split(b"\0")[:argc]]


def process_argv(pid: int) -> list[str] | None:
    """Exact argv of a process. ps joins it with spaces, which loses rules like `Bash(git log:*)`."""
    try:
        if sys.platform == "darwin":
            return _macos_argv(pid)
        raw = Path(f"/proc/{pid}/cmdline").read_bytes()
        return [part.decode(errors="replace") for part in raw.split(b"\0") if part]
    except (OSError, ValueError):
        return None


def permission_args(argv: list[str]) -> list[str]:
    """The permission flags in a Claude argv, normalized to `--flag value...` form."""
    out: list[str] = []
    i = 0
    while i < len(argv):
        arg = argv[i]
        name, eq, inline = arg.partition("=")
        if arg in SWITCHES:
            out.append(arg)
        elif name in SINGLE:
            if eq:
                out += [name, inline]
            elif i + 1 < len(argv):
                out += [name, argv[i + 1]]
                i += 1
        elif name in VARIADIC:
            values = [inline] if eq else []
            while not eq and i + 1 < len(argv) and not argv[i + 1].startswith("-"):
                values.append(argv[i + 1])
                i += 1
            if values:
                out += [name, *values]
        i += 1
    return out


# `codex exec resume` takes neither --sandbox nor --ask-for-approval, so both are
# replayed as the config keys they set.
CODEX_BYPASS = "--dangerously-bypass-approvals-and-sandbox"
CODEX_SWITCHES = {CODEX_BYPASS: CODEX_BYPASS, "--yolo": CODEX_BYPASS}
CODEX_AS_CONFIG = {
    "-s": "sandbox_mode", "--sandbox": "sandbox_mode",
    "-a": "approval_policy", "--ask-for-approval": "approval_policy",
}
# -c overrides replayed as given, by their key's first segment.
CODEX_CONFIG_KEYS = frozenset({
    "sandbox_mode", "approval_policy", "sandbox_workspace_write", "sandbox_permissions",
})
# Every other Codex option that takes a value, so its value is not read as a subcommand.
CODEX_VALUED = frozenset({
    "-c", "--config", "--enable", "--disable", "--remote", "--remote-auth-token-env",
    "-i", "--image", "-m", "--model", "--local-provider", "-p", "--profile", "-C", "--cd",
    "--add-dir", "--thread-source", "--cyber-access-program", "--output-schema",
    "-o", "--output-last-message", "--color",
    *CODEX_AS_CONFIG,
})
# Subcommands that are not a session of their own. A hook under one of these (the
# app server behind the desktop app and IDE extensions) has no launch flags to read.
CODEX_NOT_A_SESSION = frozenset({
    "agents", "login", "logout", "mcp", "mcp-server", "plugin", "app-server",
    "remote-control", "app", "completion", "update", "doctor", "sandbox", "debug",
    "apply", "a", "queue", "archive", "delete", "migrate-rollouts", "migrate-nfs-db",
    "unarchive", "cloud", "exec-server", "features", "help",
})


def _codex_option(arg: str, argv: list[str], i: int) -> tuple[str, str | None, int]:
    """(name, value, next index) of the option at argv[i]. value is None for a switch."""
    if arg.startswith("--"):
        name, eq, inline = arg.partition("=")
        if eq:
            return name, inline, i + 1
    elif len(arg) > 2 and arg[:2] in CODEX_VALUED:
        return arg[:2], arg[2:].removeprefix("="), i + 1
    else:
        name = arg
    if name in CODEX_VALUED:
        return name, (argv[i + 1] if i + 1 < len(argv) else None), i + 2
    return name, None, i + 1


def codex_args(argv: list[str]) -> list[str] | None:
    """The permission settings in a Codex argv, as flags `codex exec resume` accepts.

    None when the process is not a session launch (for example `codex app-server`).
    """
    overrides: list[str] = []
    settings: dict[str, str] = {}
    bypass = False
    first_positional = True
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--":
            break
        if not arg.startswith("-") or arg == "-":
            if first_positional and arg in CODEX_NOT_A_SESSION:
                return None
            first_positional = False
            i += 1
            continue
        name, value, i = _codex_option(arg, argv, i)
        if name in CODEX_SWITCHES:
            bypass = True
        elif name in CODEX_AS_CONFIG and value:
            settings[CODEX_AS_CONFIG[name]] = value
        elif name in ("-c", "--config") and value:
            if value.partition("=")[0].strip().split(".")[0] in CODEX_CONFIG_KEYS:
                overrides += ["-c", value]
    out = list(overrides)
    # After the -c overrides: a later -c wins, as --sandbox beats -c sandbox_mode.
    for key, value in settings.items():
        out += ["-c", f'{key}="{value}"']
    if bypass:
        out.append(CODEX_BYPASS)
    return out


def find_agy_pid(start: int, *, ancestors_of=None, argv_of=None) -> int | None:
    """The nearest `agy` process above start. The hook runs under it."""
    argv_of = argv_of or process_argv
    if ancestors_of is not None:
        for pid in ancestors_of(start):
            argv = argv_of(pid)
            if argv and Path(argv[0]).name == "agy":
                return pid
        return None
    pid = start
    seen: set[int] = set()
    for _ in range(16):
        parent = ppid_of(pid)
        if parent is None or parent <= 1 or parent in seen:
            break
        seen.add(parent)
        argv = argv_of(parent)
        if argv and Path(argv[0]).name == "agy":
            return parent
        pid = parent
    return None


def find_codex_pid(start: int, *, ancestors_of=None, argv_of=None) -> int | None:
    """The nearest `codex` process above start. The hook runs under it."""
    argv_of = argv_of or process_argv
    for pid in (ancestors_of or ancestor_pids)(start):
        argv = argv_of(pid)
        if argv and Path(argv[0]).name == "codex":
            return pid
    return None


# `cursor-agent` permission flags, kept for a later `--resume`. `--force` /
# `--yolo` are "Run Everything": force-allow unless explicitly denied, so they
# are the full-permission fallback an unrecorded resume gets (as `--yolo` maps
# to `--force`, the longer-lived spelling).
CURSOR_BYPASS = "--force"
CURSOR_SWITCHES = {
    "--force": CURSOR_BYPASS, "-f": CURSOR_BYPASS, "--yolo": CURSOR_BYPASS,
    "--plan": "--plan",
    "--auto-review": "--auto-review",
    "--approve-mcps": "--approve-mcps",
    "--trust": "--trust",
}
# Permission options that take one value.
CURSOR_SINGLE = frozenset({"--mode", "--sandbox"})
# Every other Cursor option that takes a value, so its value is not read as the
# first positional prompt (or, worse, as a not-a-session subcommand).
# `--resume` takes an optional chat id.
CURSOR_VALUED = frozenset({
    "-m", "--model", "-e", "--endpoint", "-H", "--header", "--api-key",
    "--output-format", "--workspace", "--add-dir", "--plugin-dir",
    "-w", "--worktree", "--worktree-base", "--resume",
    *CURSOR_SINGLE,
})
# Subcommands that are not a session of their own. A hook under one of these (a
# background worker, the ACP server, or a management command) has no launch
# flags to read. The IDE (`Cursor`) never reaches here: its permission mode
# lives in config, not argv, so `find_cursor_pid` does not match it.
CURSOR_NOT_A_SESSION = frozenset({
    "worker", "acp", "login", "logout", "mcp", "plugin", "status", "whoami",
    "models", "team", "bedrock", "about", "update", "create-chat",
    "generate-rule", "rule", "ls", "help",
    "install-shell-integration", "uninstall-shell-integration",
})


def cursor_args(argv: list[str]) -> list[str] | None:
    """The permission flags in a `cursor-agent` argv, as flags `cursor-agent --resume` accepts.

    None when the process is not a session launch (a worker, acp, create-chat, or
    a management subcommand). The bash wrapper renames the node process to
    ``cursor-agent`` and prepends its node flags and the ``index.js`` entrypoint
    before the real arguments; those are skipped, not read as the subcommand.
    """
    out: list[str] = []
    first_positional = True
    passed_entrypoint = False
    saw_print = False
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--":
            break
        if not arg.startswith("-") or arg == "-":
            # `…/index.js` is the node entrypoint the wrapper injects, not a
            # subcommand or prompt. Only the positional after it can be one.
            if not passed_entrypoint and Path(arg).name == "index.js":
                passed_entrypoint = True
                i += 1
                continue
            if first_positional and not saw_print and arg in CURSOR_NOT_A_SESSION:
                return None
            first_positional = False
            i += 1
            continue
        name, eq, inline = arg.partition("=")
        if name in ("-p", "--print"):
            saw_print = True
        if name in CURSOR_SWITCHES:
            out.append(CURSOR_SWITCHES[name])
        elif name in CURSOR_SINGLE:
            if eq:
                out += [name, inline]
            elif i + 1 < len(argv) and not argv[i + 1].startswith("-"):
                out += [name, argv[i + 1]]
                i += 1
        elif name in CURSOR_VALUED:
            if not eq and i + 1 < len(argv) and not argv[i + 1].startswith("-"):
                i += 1
        i += 1
    return out


CURSOR_BINARIES = frozenset({"cursor-agent", "agent"})


def is_cursor_non_session_pid(pid: int, *, argv_of=None) -> bool:
    """True when pid is a live Cursor binary running a non-session command (e.g. worker start)."""
    argv = (argv_of or process_argv)(pid)
    if not argv or Path(argv[0]).name not in CURSOR_BINARIES:
        return False
    return cursor_args(argv[1:]) is None


def find_cursor_pid(start: int, *, ancestors_of=None, argv_of=None) -> int | None:
    """The nearest headless `cursor-agent` session process above start.

    The IDE (`Cursor`) and non-session `cursor-agent` processes (such as Cursor's
    shared ``worker start`` daemon or ``acp``) are skipped so their pids are not
    recorded as a single chat's lifetime process.
    """
    argv_of = argv_of or process_argv
    for pid in (ancestors_of or ancestor_pids)(start):
        argv = argv_of(pid)
        if argv and Path(argv[0]).name in CURSOR_BINARIES:
            if cursor_args(argv[1:]) is None:
                continue
            return pid
    return None


def path(session_id: str, agent_type: str = "claude") -> Path:
    return data_dir() / "launch" / agent_type / f"{session_id.strip().replace('/', '_')}.json"


def record(session_id: str, pid: int, *, argv_of=None, agent_type: str = "claude") -> list[str] | None:
    """Save the permission flags of the session's process.

    None, and nothing saved, when its argv is unreadable or it is not a session launch.
    """
    argv = (argv_of or process_argv)(pid)
    if not argv:
        return None
    if agent_type == "codex":
        args = codex_args(argv[1:])
    elif agent_type == "cursor":
        args = cursor_args(argv[1:])
    else:
        args = permission_args(argv[1:])
    if args is None:
        return None
    target = path(session_id, agent_type)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=".tmp-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"pid": pid, "recorded_at": now_iso(), "args": args}, f)
            f.write("\n")
        os.replace(tmp, target)
    except Exception:
        Path(tmp).unlink(missing_ok=True)
        raise
    return args


def load(session_id: str, agent_type: str = "claude") -> list[str] | None:
    """Saved flags ([] when it launched with none), or None when nothing was recorded."""
    try:
        data = json.loads(path(session_id, agent_type).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    args = data.get("args")
    return args if isinstance(args, list) and all(isinstance(a, str) for a in args) else None
