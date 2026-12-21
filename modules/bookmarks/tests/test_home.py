"""The home folder: where config and data are read from, and the bin entry's main path.

Everything runs against temp folders (see conftest.py); Chrome is a fixture file in a fake
user data dir, so nothing here touches a real profile.
"""
import json
import os
import pathlib
import shutil
import subprocess
import sys

import pytest

MODULE = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = MODULE / "scripts"
BIN = MODULE / "bin" / "bookmarks"
FIX = pathlib.Path(__file__).resolve().parent / "fixtures/Bookmarks"
sys.path.insert(0, str(SCRIPTS))

import _home  # noqa: E402


def run(*args, env=None):
    return subprocess.run([str(BIN), *args], capture_output=True, text=True,
                          env=env or dict(os.environ), timeout=60)


def fake_chrome(user_data_dir, profile="Default"):
    profile_dir = user_data_dir / profile
    profile_dir.mkdir(parents=True)
    shutil.copy(FIX, profile_dir / "Bookmarks")
    return profile_dir / "Bookmarks"


# ------------------------------------------------------------------ path lookup

def test_env_var_names_the_home(tmp_path, monkeypatch):
    monkeypatch.setenv("AGT_BOOKMARKS_HOME", str(tmp_path / "mine"))
    assert _home.home() == tmp_path / "mine"
    assert _home.data_dir() == tmp_path / "mine" / "data"


def test_default_home_is_under_xdg_config_home(tmp_path, monkeypatch):
    monkeypatch.delenv("AGT_BOOKMARKS_HOME")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    assert _home.home() == tmp_path / "xdg" / "agent-tools" / "bookmarks"


def test_default_home_falls_back_to_dot_config(tmp_path, monkeypatch):
    """An empty XDG_CONFIG_HOME counts as unset, as ${XDG_CONFIG_HOME:-...} does in bash."""
    monkeypatch.delenv("AGT_BOOKMARKS_HOME")
    monkeypatch.setenv("XDG_CONFIG_HOME", "")
    monkeypatch.setenv("HOME", str(tmp_path / "h"))
    assert _home.home() == tmp_path / "h" / ".config" / "agent-tools" / "bookmarks"


def test_the_bridge_journal_comes_from_the_bridge_home(tmp_path, monkeypatch):
    monkeypatch.setenv("AGT_CHROME_BRIDGE_HOME", str(tmp_path / "bridge"))
    assert _home.journal_dir() == tmp_path / "bridge" / "data" / "journal"
    monkeypatch.delenv("AGT_CHROME_BRIDGE_HOME")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    assert _home.journal_dir() == tmp_path / "xdg/agent-tools/chrome-bridge/data/journal"


def test_without_config_chrome_is_at_the_macos_default(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    assert _home.chrome_bookmarks() == (
        tmp_path / "Library/Application Support/Google/Chrome/Default/Bookmarks"
    )


def test_config_moves_chrome_and_the_profile(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    (home / "config.toml").write_text(
        f'chrome_user_data_dir = "{tmp_path / "chrome"}"\nchrome_profile = "Profile 2"\n'
    )
    monkeypatch.setenv("AGT_BOOKMARKS_HOME", str(home))
    assert _home.chrome_bookmarks() == tmp_path / "chrome" / "Profile 2" / "Bookmarks"
    # The environment still wins over the file, as CHROME_PROFILE always has.
    monkeypatch.setenv("CHROME_PROFILE", "Profile 9")
    assert _home.profile() == "Profile 9"


def test_a_malformed_config_names_its_path(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    (home / "config.toml").write_text("chrome_profile = \n")
    monkeypatch.setenv("AGT_BOOKMARKS_HOME", str(home))
    with pytest.raises(SystemExit, match="config.toml"):
        _home.config()


def test_an_unknown_config_key_is_refused(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    (home / "config.toml").write_text('chrome_dir = "/x"\n')
    monkeypatch.setenv("AGT_BOOKMARKS_HOME", str(home))
    with pytest.raises(SystemExit, match="unknown key.*chrome_dir"):
        _home.config()


# -------------------------------------------------------------------- bin entry

def test_a_missing_home_is_a_one_line_error_naming_path_and_env_var(tmp_path):
    env = dict(os.environ, AGT_BOOKMARKS_HOME=str(tmp_path / "absent"))
    r = run("status", env=env)
    assert r.returncode == 1
    lines = r.stderr.strip().splitlines()
    assert len(lines) == 1, r.stderr
    assert str(tmp_path / "absent") in lines[0]
    assert "AGT_BOOKMARKS_HOME" in lines[0]


def test_an_unknown_command_is_rejected_before_the_home_is_checked(tmp_path):
    env = dict(os.environ, AGT_BOOKMARKS_HOME=str(tmp_path / "absent"))
    r = run("nope", env=env)
    assert r.returncode == 2
    assert "unknown command" in r.stderr


def test_pull_then_status_reads_chrome_from_config_and_data_from_the_home(tmp_path):
    """The main path: pull snapshots the configured Chrome into the home, then status
    compares the three sides and folds in the bridge journal from the bridge's home."""
    home = tmp_path / "bm-home"
    home.mkdir()
    chrome = tmp_path / "chrome-user-data"
    fake_chrome(chrome, profile="Profile 1")
    (home / "config.toml").write_text(
        f'chrome_user_data_dir = "{chrome}"\nchrome_profile = "Profile 1"\n'
    )
    bridge = tmp_path / "bridge-home"
    journal = bridge / "data" / "journal"
    journal.mkdir(parents=True)
    (journal / "2999-01.jsonl").write_text(
        json.dumps({"ts": "2999-01-01T00:00:00.000000Z", "event": "onCreated"}) + "\n"
    )
    env = dict(os.environ, AGT_BOOKMARKS_HOME=str(home), AGT_CHROME_BRIDGE_HOME=str(bridge))

    r = run("pull", env=env)
    assert r.returncode == 0, r.stderr
    data = home / "data"
    assert json.loads((data / "current.json").read_text())["version"] == 1
    assert "- [Example](https://example.com/)" in (data / "current.md").read_text()
    assert len(list((data / "snapshots").glob("*.json"))) == 1
    assert "IN-SYNC" in r.stdout

    r = run("status", env=env)
    assert r.returncode == 0, r.stderr
    assert "IN-SYNC" in r.stdout
    assert "Bridge journal        : onCreated 1" in r.stdout


def test_pull_creates_the_default_home(tmp_path):
    """No env var, no config: Chrome at the macOS default under HOME, the home under
    XDG_CONFIG_HOME, created by the pull that first writes into it."""
    fake_home = tmp_path / "h"
    fake_chrome(fake_home / "Library/Application Support/Google/Chrome")
    env = dict(os.environ, HOME=str(fake_home), XDG_CONFIG_HOME=str(tmp_path / "xdg"))
    env.pop("AGT_BOOKMARKS_HOME")

    r = run("pull", env=env)
    assert r.returncode == 0, r.stderr
    assert (tmp_path / "xdg/agent-tools/bookmarks/data/current.json").is_file()


def test_the_entry_works_through_a_symlink(tmp_path):
    """install.sh links the shim into ~/.local/bin; the entry must still find scripts/."""
    link = tmp_path / "bin" / "bookmarks"
    link.parent.mkdir()
    link.symlink_to(BIN)
    r = subprocess.run([str(link), "help"], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    assert "bookmarks status" in r.stdout


def test_dupes_reads_the_home_by_default(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / "data").mkdir(parents=True)
    shutil.copy(FIX, home / "data" / "current.json")
    env = dict(os.environ, AGT_BOOKMARKS_HOME=str(home))
    r = run("dupes", env=env)
    assert r.returncode == 0, r.stderr
    assert "https://example.com/" in r.stdout and "2×" in r.stdout
