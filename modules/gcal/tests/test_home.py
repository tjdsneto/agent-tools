"""The home folder: where config.toml, the token cache and data/ are read from,
and the scripts run as programs with the home set by the environment."""
import json
import os
import pathlib
import shutil
import subprocess
import sys

import pytest

import _gcal
import conftest

MODULE = pathlib.Path(__file__).resolve().parents[1]
GCAL_BIN = MODULE / "bin" / "gcal"


def test_home_from_env_var():
    assert _gcal.home_dir({"AGT_GCAL_HOME": "/x/gcal-home"}) == pathlib.Path("/x/gcal-home")


def test_home_defaults_under_xdg_config_home():
    assert _gcal.home_dir({"XDG_CONFIG_HOME": "/cfg"}) == pathlib.Path("/cfg/agent-tools/gcal")


def test_home_defaults_under_dot_config():
    assert _gcal.home_dir({}) == pathlib.Path.home() / ".config" / "agent-tools" / "gcal"


def test_config_cache_and_data_are_under_the_home():
    """The access-token cache keeps its old relative path, `.cache/`, so a home
    linked to the old tool folder finds the token already there."""
    assert _gcal.HOME == conftest.HOME
    assert _gcal.CONFIG_PATH == conftest.HOME / "config.toml"
    assert _gcal._cache_path("personal") == conftest.HOME / ".cache" / "personal-access.json"
    assert _gcal.MUTATIONS_LOG == conftest.HOME / "data" / "mutations.log"


def test_missing_config_names_the_path_and_the_env_var(tmp_path):
    with pytest.raises(SystemExit) as err:
        _gcal.load_config(tmp_path / "nope" / "config.toml")
    message = str(err.value)
    assert str(tmp_path / "nope" / "config.toml") in message
    assert "AGT_GCAL_HOME" in message
    assert "\n" not in message


def _script(name, *args, home):
    env = dict(os.environ, AGT_GCAL_HOME=str(home))
    return subprocess.run([sys.executable, str(MODULE / "scripts" / f"{name}.py"), *args],
                          capture_output=True, text=True, env=env)


def test_event_dry_run_as_a_program_logs_into_the_home(tmp_path):
    """The dry-run path needs no Google library and no 1Password: it reads the
    home's config and appends to the home's data/mutations.log."""
    home = tmp_path / "home"
    shutil.copytree(conftest.FIXTURE_HOME, home)
    result = _script("event", "create", "--account", "work", "--title", "Review",
                     "--start", "2026-08-11T14:00", "--end", "2026-08-11T15:00", home=home)
    assert result.returncode == 0, result.stderr
    assert "DRY-RUN" in result.stdout
    entry = json.loads((home / "data" / "mutations.log").read_text().splitlines()[-1])
    assert entry["account"] == "work" and entry["executed"] is False


def test_missing_home_fails_with_one_line(tmp_path):
    missing = tmp_path / "no-such-home"
    result = _script("agenda", home=missing)
    assert result.returncode != 0
    lines = result.stderr.strip().splitlines()
    assert len(lines) == 1, result.stderr
    assert str(missing / "config.toml") in lines[0] and "AGT_GCAL_HOME" in lines[0]


def test_cli_help_through_a_symlink(tmp_path):
    """`help` needs no venv; it proves the entry finds itself through a link."""
    link = tmp_path / "gcal"
    link.symlink_to(GCAL_BIN)
    result = subprocess.run([str(link), "help"], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert "gcal agenda" in result.stdout and "AGT_GCAL_HOME" in result.stdout


def test_shim_reaches_the_module_through_agt(tmp_path):
    """The `gcal` shim install.sh links into ~/.local/bin goes through agt."""
    link = tmp_path / "gcal"
    link.symlink_to(MODULE.parents[1] / "shims" / "gcal")
    result = subprocess.run([str(link), "help"], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert "gcal agenda" in result.stdout
