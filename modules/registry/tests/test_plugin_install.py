"""plugin/install against a temporary HOME: Claude Code gets the registry plugin and only the
hooks this installer owns, the user's own hooks survive, and a second run changes nothing.

A fake `claude` records `plugin install`; the real binary is never called. PATH holds only the
fake tools, a Python with tomllib (scripts/manifest needs 3.11+), and /usr/bin:/bin.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

MODULE = Path(__file__).resolve().parents[1]
ROOT = MODULE.parents[1]
INSTALL = MODULE / "plugin" / "install"
HOOK_LOG = str(MODULE / "plugin" / "scripts" / "hook-log")
REGISTRY_EVENTS = ("SessionStart", "UserPromptSubmit", "PreToolUse", "Stop", "SessionEnd")
PLUGIN_INSTALL_ARGS = "plugin install agent-registry@agent-registry --scope user"

USER_SETTINGS = {
    "model": "opus",
    "hooks": {
        "SessionStart": [
            {"hooks": [{"type": "command", "command": "agt sessions context", "timeout": 5}]},
            {"hooks": [
                {"type": "command", "command": "/old/setup/bin/agent-registry-hook claude ensure"},
                {"type": "command", "command": "/elsewhere/autorename"},
            ]},
        ],
        "UserPromptSubmit": [
            {"hooks": [{"type": "command", "command": "date", "timeout": 5}]},
        ],
        "PreToolUse": [
            {"matcher": "Bash", "hooks": [{"type": "command", "command": "/elsewhere/bash-audit"}]},
        ],
        "Notification": [
            {"hooks": [{"type": "command", "command": "/elsewhere/notify"}]},
        ],
    },
}
STALE_REGISTRY = ("SessionStart", "/old/setup/bin/agent-registry-hook claude ensure")


def base_python() -> str:
    exe = os.path.realpath(getattr(sys, "_base_executable", sys.executable))
    if sys.version_info < (3, 11):
        pytest.skip("scripts/manifest needs Python 3.11+")
    return exe


def write_fake_claude(bin_dir: Path, exit_code: int = 0) -> None:
    fake = bin_dir / "claude"
    fake.write_text(
        "#!/bin/sh\n"
        'echo "$*" >> "$HOME/claude.log"\n'
        f"exit {exit_code}\n",
        encoding="utf-8",
    )
    fake.chmod(0o755)


@pytest.fixture
def home(tmp_path: Path) -> Path:
    h = tmp_path / "home"
    (h / ".claude").mkdir(parents=True)
    (h / ".claude" / "settings.json").write_text(json.dumps(USER_SETTINGS, indent=2) + "\n", encoding="utf-8")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "python3").symlink_to(base_python())
    return h


def run(installer: Path, home: Path, *, check: bool = True) -> subprocess.CompletedProcess:
    tmp = home.parent
    env = {
        "HOME": str(home),
        "PATH": f"{tmp / 'bin'}:/usr/bin:/bin",
        "AGENT_TOOLS_BIN_DIR": str(tmp / "local-bin"),
        "TMPDIR": str(tmp),
    }
    proc = subprocess.run([str(installer)], env=env, capture_output=True, text=True)
    if check:
        assert proc.returncode == 0, proc.stdout + proc.stderr
    return proc


def commands(settings: dict) -> set[tuple[str, str]]:
    out = set()
    for event, groups in (settings.get("hooks") or {}).items():
        for group in groups:
            for item in group.get("hooks") or []:
                out.add((event, item.get("command")))
    return out


def settings_of(home: Path) -> dict:
    return json.loads((home / ".claude" / "settings.json").read_text(encoding="utf-8"))


def test_adds_only_the_registry_hooks_and_installs_the_plugin(home: Path) -> None:
    write_fake_claude(home.parent / "bin")
    run(INSTALL, home)
    after = settings_of(home)

    before = commands(USER_SETTINGS)
    now = commands(after)
    assert now - before == {(event, HOOK_LOG) for event in REGISTRY_EVENTS}
    assert before - now == {STALE_REGISTRY}

    assert after["model"] == "opus"
    assert after["enabledPlugins"] == {"agent-registry@agent-registry": True}
    assert after["extraKnownMarketplaces"]["agent-registry"]["source"] == {
        "source": "directory", "path": str(MODULE),
    }
    known = json.loads((home / ".claude" / "plugins" / "known_marketplaces.json").read_text(encoding="utf-8"))
    assert known["agent-registry"]["installLocation"] == str(MODULE)
    # The marketplace the settings name lists the plugin folder whose hooks.json the session runs.
    market = json.loads((MODULE / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
    assert [p["source"] for p in market["plugins"] if p["name"] == "agent-registry"] == ["./plugin"]
    assert (MODULE / "plugin" / ".claude-plugin" / "plugin.json").is_file()

    assert (home / "claude.log").read_text(encoding="utf-8").splitlines() == [PLUGIN_INSTALL_ARGS]
    link = home.parent / "local-bin" / "agent-registry"
    assert os.readlink(link) == str(MODULE / "bin" / "agent-registry")
    assert not (home / ".local" / "bin").exists()


def test_install_sh_hook_modules_twice_keep_user_hooks_and_change_nothing(home: Path) -> None:
    write_fake_claude(home.parent / "bin")
    loop = re.search(r"^for mod in ([^;]+); do\n\s+\"\$ROOT/modules/\$mod/install\"", (ROOT / "install.sh").read_text(encoding="utf-8"), re.M)
    assert loop, "install.sh hook loop not found"
    mods = loop.group(1).split()
    assert "registry/plugin" in mods

    for _ in range(2):
        for mod in mods:
            run(ROOT / "modules" / mod / "install", home)
        if _ == 0:
            first = (home / ".claude" / "settings.json").read_bytes()
    assert (home / ".claude" / "settings.json").read_bytes() == first

    now = commands(settings_of(home))
    assert commands(USER_SETTINGS) - now == {STALE_REGISTRY}
    for event in REGISTRY_EVENTS:
        hooks = settings_of(home)["hooks"][event]
        assert sum(item["command"] == HOOK_LOG for group in hooks for item in group["hooks"]) == 1
    assert (home / "claude.log").read_text(encoding="utf-8").splitlines() == [PLUGIN_INSTALL_ARGS] * 2


def test_without_claude_on_path_it_says_what_to_run(home: Path) -> None:
    proc = run(INSTALL, home)
    assert "claude not on PATH" in proc.stdout
    assert PLUGIN_INSTALL_ARGS.replace("plugin install", "claude plugin install") in proc.stdout
    assert settings_of(home)["enabledPlugins"] == {"agent-registry@agent-registry": True}


def test_a_failed_plugin_install_warns_and_does_not_stop_the_install(home: Path) -> None:
    write_fake_claude(home.parent / "bin", exit_code=1)
    proc = run(INSTALL, home)
    assert "warning: claude plugin install failed" in proc.stderr
    assert "agent-registry plugin applied" in proc.stdout
