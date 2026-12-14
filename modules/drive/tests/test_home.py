"""The home folder: where reports go and where account mounts are configured,
through the script and through the `drive` entry reached by a symlink."""
import os
import pathlib
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
import inventory as inv

MODULE = pathlib.Path(__file__).resolve().parents[1]
MOUNT = pathlib.Path(__file__).parent / "fixtures/mount"


def test_home_from_env_var():
    assert inv.home_dir({"AGT_DRIVE_HOME": "/x/drive-home"}) == pathlib.Path("/x/drive-home")


def test_home_defaults_under_xdg_config_home():
    assert inv.home_dir({"XDG_CONFIG_HOME": "/cfg"}) == pathlib.Path("/cfg/agent-tools/drive")


def test_home_defaults_under_dot_config():
    assert inv.home_dir({}) == pathlib.Path.home() / ".config" / "agent-tools" / "drive"


def _run(argv, home, entry=None):
    env = dict(os.environ, AGT_DRIVE_HOME=str(home))
    cmd = [str(entry)] if entry else ["python3", str(MODULE / "scripts" / "inventory.py")]
    return subprocess.run(cmd + argv, capture_output=True, text=True, env=env)


def _config(home, mount=MOUNT):
    home.mkdir(parents=True, exist_ok=True)
    (home / "config.toml").write_text(f'[accounts.personal]\nmount = "{mount}"\n')


def test_reports_default_to_the_home_data_folder(tmp_path):
    """With an explicit mount and no config, the home need not exist yet: the
    data folder it writes into is created."""
    home = tmp_path / "home"
    r = _run([str(MOUNT), "--account", "personal"], home)
    assert r.returncode == 0, r.stderr
    acc = home / "data" / "personal"
    assert list(acc.glob("inventory-*.json")) and list(acc.glob("inventory-*.md"))
    assert (acc / "taxonomy.md").exists()


def test_mount_comes_from_config_when_left_out(tmp_path):
    home = tmp_path / "home"
    _config(home)
    r = _run(["--account", "personal"], home)
    assert r.returncode == 0, r.stderr
    md = next((home / "data" / "personal").glob("inventory-*.md")).read_text()
    assert "Notes.gdoc" in md


def test_missing_config_without_a_mount_fails_with_one_line(tmp_path):
    home = tmp_path / "no-such-home"
    r = _run(["--account", "personal"], home)
    assert r.returncode != 0
    lines = r.stderr.strip().splitlines()
    assert len(lines) == 1, r.stderr
    assert str(home / "config.toml") in lines[0] and "AGT_DRIVE_HOME" in lines[0]


def test_unknown_account_names_the_missing_key(tmp_path):
    home = tmp_path / "home"
    _config(home)
    r = _run(["--account", "work"], home)
    assert r.returncode != 0
    assert "[accounts.work].mount" in r.stderr


def test_entry_through_a_symlink(tmp_path):
    home = tmp_path / "home"
    _config(home)
    link = tmp_path / "drive"
    link.symlink_to(MODULE / "bin" / "drive")
    r = _run(["inventory", "--account", "personal"], home, entry=link)
    assert r.returncode == 0, r.stderr
    assert list((home / "data" / "personal").glob("inventory-*.json"))
    h = _run(["help"], home, entry=link)
    assert h.returncode == 0 and "drive inventory" in h.stdout


def test_shim_reaches_the_module_through_agt(tmp_path):
    """The `drive` shim install.sh links into ~/.local/bin goes through agt."""
    link = tmp_path / "drive"
    link.symlink_to(MODULE.parents[1] / "shims" / "drive")
    r = subprocess.run([str(link), "help"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert "drive inventory" in r.stdout


def test_configured_mount_expands_the_home_tilde(tmp_path):
    _config(tmp_path, mount="~/Library/CloudStorage/GoogleDrive-me@example.com/My Drive")
    assert inv.mount_for("personal", tmp_path) == os.path.expanduser(
        "~/Library/CloudStorage/GoogleDrive-me@example.com/My Drive")
