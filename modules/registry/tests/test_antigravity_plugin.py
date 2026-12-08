"""Antigravity plugin: root hooks.json, staged install copy, and global-hook cleanup."""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
from pathlib import Path

import pytest

PLUGIN_DIR = Path(__file__).resolve().parents[1] / "plugin" / "antigravity"
SHARED_SKILL = Path(__file__).resolve().parents[1] / "plugin" / "skills" / "agent-registry"


def _load():
    spec = importlib.util.spec_from_file_location(
        "antigravity_build", PLUGIN_DIR / "build.py"
    )
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def build_mod():
    return _load()


def test_plugin_declares_the_skill_and_hook_block():
    manifest = json.loads((PLUGIN_DIR / "plugin.json").read_text(encoding="utf-8"))
    assert manifest["name"] == "agent-registry"
    assert manifest["skills"] == "./skills/"
    hooks = json.loads((PLUGIN_DIR / "hooks.json").read_text(encoding="utf-8"))
    names = set(hooks)
    assert names == {"agent-registry"}
    events = hooks["agent-registry"]
    assert set(events) == {"SessionStart", "PreInvocation", "Stop"}
    commands = [h["command"] for handlers in events.values() for h in handlers]
    assert all(c.startswith("__REGISTRY_HOOK__ ") for c in commands)
    assert commands == [
        "__REGISTRY_HOOK__ agy ensure",
        "__REGISTRY_HOOK__ agy ping",
        "__REGISTRY_HOOK__ agy heartbeat",
    ]


def test_render_hooks_absolutizes_every_command(build_mod):
    source = json.loads((PLUGIN_DIR / "hooks.json").read_text(encoding="utf-8"))
    rendered = build_mod.render_hooks(source, "/repo/plugin/scripts/registry-hook")
    commands = [
        handler["command"]
        for handlers in rendered["agent-registry"].values()
        for handler in handlers
    ]
    assert commands == [
        "/repo/plugin/scripts/registry-hook agy ensure",
        "/repo/plugin/scripts/registry-hook agy ping",
        "/repo/plugin/scripts/registry-hook agy heartbeat",
    ]
    # The source template is not mutated.
    assert all("__REGISTRY_HOOK__" in c for c in
               [h["command"] for hs in source["agent-registry"].values() for h in hs])


def test_strip_managed_removes_only_our_named_hook(build_mod):
    other = {"PostToolUse": [{"type": "command", "command": "impeccable hook"}]}
    global_hooks = {"impeccable": other, "agent-registry": {"Stop": []}}
    cleaned = build_mod.strip_managed(global_hooks)
    assert cleaned == {"impeccable": other}
    assert "agent-registry" in global_hooks


def test_stage_writes_absolute_commands_and_a_real_skill_copy(build_mod, tmp_path):
    dest = tmp_path / "agent-registry"
    build_mod.stage(PLUGIN_DIR, dest, "/repo/plugin/scripts/registry-hook", SHARED_SKILL)
    hooks = json.loads((dest / "hooks.json").read_text(encoding="utf-8"))
    commands = [
        handler["command"]
        for handlers in hooks["agent-registry"].values()
        for handler in handlers
    ]
    assert all(c.startswith("/repo/plugin/scripts/registry-hook agy ") for c in commands)
    skill = dest / "skills" / "agent-registry" / "SKILL.md"
    assert skill.is_file() and not skill.is_symlink()
    assert skill.read_text(encoding="utf-8") == (SHARED_SKILL / "SKILL.md").read_text(encoding="utf-8")
    assert (dest / "plugin.json").is_file()


def test_plugin_skill_copy_matches_the_shared_skill():
    """The in-plugin copy is what a plain `agy plugin install` ships; keep it in step."""
    copied = (PLUGIN_DIR / "skills" / "agent-registry" / "SKILL.md").read_text(encoding="utf-8")
    assert copied == (SHARED_SKILL / "SKILL.md").read_text(encoding="utf-8")


def test_antigravity_validates_the_plugin_when_installed():
    agy = shutil.which("agy")
    if not agy:
        pytest.skip("agy not installed")
    r = subprocess.run(
        [agy, "plugin", "validate", str(PLUGIN_DIR), "--strict"],
        capture_output=True, text=True,
    )
    assert r.returncode == 0, r.stdout + r.stderr
    assert "skills 1" in r.stdout and "hooks 1" in r.stdout
