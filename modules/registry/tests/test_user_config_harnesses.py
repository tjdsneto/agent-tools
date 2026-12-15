"""The harness list comes from the user config (agent-tools 0121)."""

import importlib.util
import shutil
import tomllib
from pathlib import Path

from agent_registry import constants

ROOT = Path(constants.__file__).resolve().parents[4]


def _config(tmp_path, monkeypatch, text):
    config = tmp_path / "xdg" / "agent-tools" / "config.toml"
    config.parent.mkdir(parents=True)
    config.write_text(text, encoding="utf-8")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))


def _load_copy(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_cursor_only_config_maps_only_cursor(tmp_path, monkeypatch):
    _config(tmp_path, monkeypatch, 'harnesses = ["cursor"]\n')
    session_env, providers = constants._load_registry()
    assert session_env == {"cursor": "CURSOR_CONVERSATION_ID"}
    assert providers == {"cursor": "cursor-plan"}


def test_standalone_copy_without_user_config_reads_enabled(tmp_path, monkeypatch):
    _config(tmp_path, monkeypatch, 'harnesses = ["cursor"]\n')
    copy_root = tmp_path / "copy"
    target = copy_root / "modules/registry/src/agent_registry/constants.py"
    target.parent.mkdir(parents=True)
    shutil.copy(ROOT / "manifest.toml", copy_root / "manifest.toml")
    shutil.copy(constants.__file__, target)
    assert not (copy_root / "lib/user_config.py").exists()

    session_env, _ = _load_copy(target, "constants_standalone")._load_registry()

    manifest = tomllib.loads((ROOT / "manifest.toml").read_text(encoding="utf-8"))
    listed = manifest["enabled"]["harnesses"]
    want = {
        harness: spec["engines"][harness]["session_env"]
        for harness, spec in manifest["harness"].items()
        if harness in listed and spec.get("engines", {}).get(harness, {}).get("session_env")
    }
    assert session_env == want
    assert len(want) > 1


def test_unreadable_config_falls_back_to_enabled(tmp_path, monkeypatch):
    _config(tmp_path, monkeypatch, "harnesses = [\n")
    session_env, _ = constants._load_registry()
    manifest = tomllib.loads((ROOT / "manifest.toml").read_text(encoding="utf-8"))
    assert set(session_env) == {
        harness for harness in manifest["enabled"]["harnesses"]
        if manifest["harness"][harness].get("engines", {}).get(harness, {}).get("session_env")
    }
