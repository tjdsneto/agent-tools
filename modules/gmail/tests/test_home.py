"""The home folder: where config.toml and data/ are read from, and the CLI entry
reached through a symlink, the way install.sh puts it on PATH."""
import os
import pathlib
import shutil
import subprocess

import pytest

import _gmail
import conftest

GMAIL_BIN = pathlib.Path(__file__).resolve().parents[1] / "bin" / "gmail"
GMAIL_SHIM = pathlib.Path(__file__).resolve().parents[3] / "shims" / "gmail"


def test_home_from_env_var():
    assert _gmail.home_dir({"AGT_GMAIL_HOME": "/x/gmail-home"}) == pathlib.Path("/x/gmail-home")


def test_home_defaults_under_xdg_config_home():
    assert _gmail.home_dir({"XDG_CONFIG_HOME": "/cfg"}) == pathlib.Path("/cfg/agent-tools/gmail")


def test_home_defaults_under_dot_config():
    assert _gmail.home_dir({}) == pathlib.Path.home() / ".config" / "agent-tools" / "gmail"


def test_paths_are_under_the_home_set_at_import():
    assert _gmail.HOME == conftest.HOME
    assert _gmail.CONFIG_PATH == conftest.HOME / "config.toml"
    assert _gmail.MUTATIONS_LOG == conftest.HOME / "data" / "mutations.log"


def test_missing_config_names_the_path_and_the_env_var(tmp_path):
    with pytest.raises(SystemExit) as err:
        _gmail.load_config(tmp_path / "nope" / "config.toml")
    message = str(err.value)
    assert str(tmp_path / "nope" / "config.toml") in message
    assert "AGT_GMAIL_HOME" in message
    assert "\n" not in message


def _cli(tmp_path, *args, home, target=GMAIL_BIN):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    link = bin_dir / "gmail"
    if not link.exists():
        link.symlink_to(target)
    env = dict(os.environ, AGT_GMAIL_HOME=str(home))
    return subprocess.run([str(link), *args], capture_output=True, text=True, env=env)


def test_cli_through_a_symlink_reads_and_writes_the_home(tmp_path):
    """unsub-pending needs no mailbox: it reads config.toml and the journal from
    the home and writes its note back into the home's data/."""
    home = tmp_path / "home"
    shutil.copytree(conftest.FIXTURE_HOME, home)
    result = _cli(tmp_path, "unsub-pending", home=home)
    assert result.returncode == 0, result.stderr
    assert "1 sender(s) still not unsubscribed" in result.stdout
    assert "hello@example.org" in result.stdout
    note = home / "data" / "unsubscribes-pending.md"
    assert "hello@example.org" in note.read_text()


def test_cli_with_a_missing_home_fails_with_one_line(tmp_path):
    missing = tmp_path / "no-such-home"
    result = _cli(tmp_path, "review", home=missing)
    assert result.returncode != 0
    lines = result.stderr.strip().splitlines()
    assert len(lines) == 1, result.stderr
    assert str(missing / "config.toml") in lines[0] and "AGT_GMAIL_HOME" in lines[0]


def test_cli_help_through_a_symlink(tmp_path):
    result = _cli(tmp_path, "help", home=tmp_path)
    assert result.returncode == 0
    assert "gmail review" in result.stdout and "AGT_GMAIL_HOME" in result.stdout


def test_shim_reaches_the_module_through_agt(tmp_path):
    """The `gmail` shim install.sh links into ~/.local/bin goes through agt."""
    home = tmp_path / "home"
    shutil.copytree(conftest.FIXTURE_HOME, home)
    result = _cli(tmp_path, "unsub-pending", home=home, target=GMAIL_SHIM)
    assert result.returncode == 0, result.stderr
    assert "hello@example.org" in result.stdout
