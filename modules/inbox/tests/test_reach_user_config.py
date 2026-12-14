"""Inbox providers follow the user config's harness list (agent-tools 0121)."""

import importlib.util
import shutil
import sys
import tomllib
from pathlib import Path

from agent_inbox import reach

ROOT = Path(reach.__file__).resolve().parents[4]


def _config(tmp_path, monkeypatch, text):
    config = tmp_path / "xdg" / "agent-tools" / "config.toml"
    config.parent.mkdir(parents=True)
    config.write_text(text, encoding="utf-8")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))


def _enabled_providers():
    """Provider per harness listed in manifest [enabled], the fallback's expected result."""
    manifest = tomllib.loads((ROOT / "manifest.toml").read_text(encoding="utf-8"))
    listed = manifest["enabled"]["harnesses"]
    want = {}
    for harness, spec in manifest["harness"].items():
        if harness not in listed:
            continue
        for route in spec.get("engines", {}).values():
            if route.get("provider"):
                want[harness] = route["provider"]
                break
    return want


def test_cursor_only_config_gives_only_cursor(tmp_path, monkeypatch):
    _config(tmp_path, monkeypatch, 'harnesses = ["cursor"]\n')
    assert reach._load_providers() == {"cursor": "cursor-plan"}


def test_standalone_copy_without_user_config_reads_enabled(tmp_path, monkeypatch):
    _config(tmp_path, monkeypatch, 'harnesses = ["cursor"]\n')
    copy_root = tmp_path / "copy"
    target = copy_root / "modules/inbox/src/agent_inbox/reach.py"
    target.parent.mkdir(parents=True)
    shutil.copy(ROOT / "manifest.toml", copy_root / "manifest.toml")
    shutil.copy(reach.__file__, target)
    assert not (copy_root / "lib/user_config.py").exists()

    spec = importlib.util.spec_from_file_location("reach_standalone", target)
    module = importlib.util.module_from_spec(spec)
    # @dataclass looks its module up in sys.modules on Python 3.14; register the copy first.
    monkeypatch.setitem(sys.modules, spec.name, module)
    spec.loader.exec_module(module)

    want = _enabled_providers()
    assert module._load_providers() == want
    assert len(want) > 1


def test_unreadable_config_falls_back_to_enabled(tmp_path, monkeypatch):
    _config(tmp_path, monkeypatch, "harnesses = [\n")
    assert reach._load_providers() == _enabled_providers()
