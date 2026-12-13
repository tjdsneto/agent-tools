"""bin/chrome-bridge and the home folder: where data is read from, and the main path.

The main-path test starts the real daemon through the bin entry, in a temp home, and plays
the extension's part over HTTP (a poll with the pinned Origin, then a reply). No Chrome,
no launchd: `stop` is the only verb that calls launchctl, and nothing here runs it.
"""
import json
import os
import pathlib
import plistlib
import socket
import subprocess
import sys
import threading
import time
import urllib.request

import pytest

MODULE = pathlib.Path(__file__).resolve().parents[1]
BIN = MODULE / "bin" / "chrome-bridge"
PLIST = MODULE / "launchd" / "com.tjdsneto.chrome-bridge.plist"
sys.path.insert(0, str(MODULE / "daemon"))

import bridge  # noqa: E402

EXT = "abcdefghijklmnopabcdefghijklmnop"
ORIGIN = f"chrome-extension://{EXT}"


def run(*args, env=None, timeout=30):
    return subprocess.run([str(BIN), *args], capture_output=True, text=True,
                          env=env or dict(os.environ), timeout=timeout)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def home_with(tmp_path, ext_id=EXT):
    home = tmp_path / "cb-home"
    (home / "data").mkdir(parents=True)
    if ext_id:
        (home / "data" / "extension-id").write_text(ext_id + "\n")
    return home


# ------------------------------------------------------------------ path lookup

def test_daemon_default_data_dir_follows_the_env_var(tmp_path, monkeypatch):
    monkeypatch.setenv("AGT_CHROME_BRIDGE_HOME", str(tmp_path / "mine"))
    assert bridge.default_data_dir() == tmp_path / "mine" / "data"


def test_daemon_default_data_dir_without_the_env_var(tmp_path, monkeypatch):
    monkeypatch.delenv("AGT_CHROME_BRIDGE_HOME")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    assert bridge.default_data_dir() == tmp_path / "xdg/agent-tools/chrome-bridge/data"
    monkeypatch.setenv("XDG_CONFIG_HOME", "")
    monkeypatch.setenv("HOME", str(tmp_path / "h"))
    assert bridge.default_data_dir() == tmp_path / "h/.config/agent-tools/chrome-bridge/data"


def test_make_server_without_a_data_dir_writes_into_the_home(tmp_path, monkeypatch):
    monkeypatch.setenv("AGT_CHROME_BRIDGE_HOME", str(tmp_path / "fresh"))
    srv = bridge.make_server(extension_id=EXT, port=0)
    try:
        data = tmp_path / "fresh" / "data"
        assert (data / "token").stat().st_mode & 0o777 == 0o600
        assert (data / "port").read_text() == str(srv.server_address[1])
    finally:
        srv.server_close()


# -------------------------------------------------------------------- bin entry

def test_start_without_a_home_is_a_one_line_error_naming_path_and_env_var(tmp_path):
    env = dict(os.environ, AGT_CHROME_BRIDGE_HOME=str(tmp_path / "absent"))
    r = run("start", env=env)
    assert r.returncode == 2
    lines = r.stderr.strip().splitlines()
    assert len(lines) == 1, r.stderr
    assert str(tmp_path / "absent") in lines[0] and "AGT_CHROME_BRIDGE_HOME" in lines[0]


def test_start_without_an_extension_id_says_where_to_load_it_from(tmp_path):
    home = home_with(tmp_path, ext_id=None)
    env = dict(os.environ, AGT_CHROME_BRIDGE_HOME=str(home))
    r = run("start", env=env)
    assert r.returncode == 2
    assert str(home / "data" / "extension-id") in r.stderr
    assert f"Load unpacked -> {MODULE.resolve()}/extension" in r.stderr


def test_logs_reads_the_home_from_the_env_var(tmp_path):
    home = home_with(tmp_path)
    (home / "data" / "daemon.log").write_text("line one\nline two\n")
    env = dict(os.environ, AGT_CHROME_BRIDGE_HOME=str(home))
    r = run("logs", "1", env=env)
    assert r.returncode == 0, r.stderr
    assert r.stdout == "line two\n"


def test_logs_reads_the_default_home_under_xdg_config_home(tmp_path):
    home = tmp_path / "xdg" / "agent-tools" / "chrome-bridge"
    (home / "data").mkdir(parents=True)
    (home / "data" / "daemon.log").write_text("from the default home\n")
    env = dict(os.environ, XDG_CONFIG_HOME=str(tmp_path / "xdg"))
    env.pop("AGT_CHROME_BRIDGE_HOME")
    r = run("logs", env=env)
    assert r.returncode == 0, r.stderr
    assert "from the default home" in r.stdout


def test_cmd_without_a_token_names_the_token_path(tmp_path):
    home = home_with(tmp_path)
    env = dict(os.environ, AGT_CHROME_BRIDGE_HOME=str(home))
    r = run("cmd", "bookmarks.count", env=env)
    assert r.returncode == 2
    assert str(home / "data" / "token") in r.stderr


def test_the_entry_works_through_a_symlink(tmp_path):
    link = tmp_path / "bin" / "chrome-bridge"
    link.parent.mkdir()
    link.symlink_to(BIN)
    r = subprocess.run([str(link), "help"], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    assert "chrome-bridge status" in r.stdout


def test_main_path_start_cmd_status_through_the_home(tmp_path):
    """bin start reads the id from the home and creates the token and port there; bin cmd
    reads that token and reaches a (simulated) extension; bin status reads the port and
    flags the version the poll declared as stale against extension/manifest.json."""
    home = home_with(tmp_path)
    env = dict(os.environ, AGT_CHROME_BRIDGE_HOME=str(home))
    port = free_port()
    daemon = subprocess.Popen([str(BIN), "start", "--port", str(port)], env=env,
                              stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    try:
        deadline = time.monotonic() + 10
        while not (home / "data" / "port").exists():
            assert daemon.poll() is None, daemon.stderr.read()
            assert time.monotonic() < deadline, "daemon never wrote data/port"
            time.sleep(0.05)
        assert (home / "data" / "port").read_text() == str(port)
        assert (home / "data" / "token").stat().st_mode & 0o777 == 0o600

        def fake_extension():
            for _ in range(40):
                req = urllib.request.Request(f"http://127.0.0.1:{port}/poll?v=0.0.1")
                req.add_header("Origin", ORIGIN)
                try:
                    with urllib.request.urlopen(req, timeout=30) as res:
                        if res.status != 200:
                            continue
                        commands = json.loads(res.read())["commands"]
                except OSError:
                    time.sleep(0.1)
                    continue
                for c in commands:
                    reply = urllib.request.Request(
                        f"http://127.0.0.1:{port}/reply",
                        data=json.dumps({"id": c["id"], "result": {"echo": c["name"]}}).encode(),
                        method="POST",
                    )
                    reply.add_header("Origin", ORIGIN)
                    reply.add_header("content-type", "application/json")
                    urllib.request.urlopen(reply, timeout=5).read()
                return

        poller = threading.Thread(target=fake_extension, daemon=True)
        poller.start()

        r = run("cmd", "bridge.commands", env=env, timeout=60)
        assert r.returncode == 0, r.stderr
        assert json.loads(r.stdout) == {"result": {"echo": "bridge.commands"}}
        poller.join(timeout=10)

        r = run("status", env=env)
        on_disk = json.loads((MODULE / "extension" / "manifest.json").read_text())["version"]
        assert "STALE EXTENSION" in r.stdout and f"0.0.1, {MODULE.resolve()}/extension has {on_disk}" in r.stdout
        assert "OK — daemon up, Chrome talking to the bridge." in r.stdout
        assert r.returncode == 0
    finally:
        daemon.terminate()
        try:
            daemon.wait(timeout=10)
        except subprocess.TimeoutExpired:
            daemon.kill()


# ------------------------------------------------------------------ launchd plist

def test_the_plist_template_renders_to_a_valid_plist(tmp_path):
    """Rendered with the same substitutions install.sh applies; every path in the result
    is absolute and the daemon is told its home explicitly (launchd has no shell env)."""
    home = tmp_path / "rendered-home"
    rendered = subprocess.run(
        ["sed", "-e", "s|__ROOT__|/opt/agent-tools|g",
         "-e", f"s|__CHROME_BRIDGE_HOME__|{home}|g", str(PLIST)],
        capture_output=True, text=True, check=True,
    ).stdout
    assert "__ROOT__" not in rendered and "__CHROME_BRIDGE_HOME__" not in rendered
    out = tmp_path / "rendered.plist"
    out.write_text(rendered)
    if pathlib.Path("/usr/bin/plutil").exists():
        subprocess.run(["/usr/bin/plutil", "-lint", str(out)], check=True,
                       capture_output=True)
    plist = plistlib.loads(rendered.encode())
    assert plist["Label"] == "com.tjdsneto.chrome-bridge"
    assert plist["ProgramArguments"] == [
        "/opt/agent-tools/modules/chrome-bridge/bin/chrome-bridge", "start"]
    assert plist["EnvironmentVariables"] == {"AGT_CHROME_BRIDGE_HOME": str(home)}
    assert plist["StandardOutPath"] == f"{home}/data/daemon.log"
    assert plist["StandardErrorPath"] == f"{home}/data/daemon.log"
    # The template's own ProgramArguments path must exist in this checkout.
    assert (MODULE / "bin" / "chrome-bridge").is_file()
