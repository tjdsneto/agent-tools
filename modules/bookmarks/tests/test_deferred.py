"""The deferred push: wait for Chrome to exit, then write. Chrome is faked with a
`pgrep` shim on PATH that flips from "running" to "gone", so this stays offline."""
import json
import os
import pathlib
import stat
import subprocess

import pytest

SCRIPTS = pathlib.Path(__file__).resolve().parents[1] / "scripts"
DEFERRED = SCRIPTS / "push_deferred.sh"


def tree(urls):
    return {"version": 1, "roots": {"bookmark_bar": {
        "name": "Bookmarks bar", "type": "folder",
        "children": [{"type": "url", "name": u, "url": u} for u in urls]}}}


@pytest.fixture
def env(tmp_path):
    """A fake HOME with a Chrome profile, a data dir, and a scriptable pgrep."""
    data = tmp_path / "data"
    (data / "snapshots").mkdir(parents=True)
    (data / "current.json").write_text(json.dumps(tree(["https://pushed.com"])))
    profile = tmp_path / "Library/Application Support/Google/Chrome/Default"
    profile.mkdir(parents=True)
    (profile / "Bookmarks").write_text(json.dumps(tree(["https://original.com"])))

    bin_dir = tmp_path / "fakebin"
    bin_dir.mkdir()
    counter = tmp_path / "pgrep-calls"
    counter.write_text("0")

    def set_pgrep(running_for_calls):
        """Report Chrome running for the first N calls, then gone."""
        (bin_dir / "pgrep").write_text(
            "#!/bin/sh\n"
            f'n=$(cat "{counter}")\n'
            f'echo $((n+1)) > "{counter}"\n'
            f"[ $n -lt {running_for_calls} ] && exit 0\n"
            "exit 1\n"
        )
        (bin_dir / "pgrep").chmod(0o755)

    environ = dict(os.environ,
                   PATH=f"{bin_dir}:{os.environ['PATH']}",
                   HOME=str(tmp_path),
                   BOOKMARKS_DATA=str(data))
    return {"data": data, "profile": profile, "env": environ, "set_pgrep": set_pgrep,
            "counter": counter}


def run_deferred(env, extra=()):
    return subprocess.run([str(DEFERRED), "--interval", "1", *extra],
                          capture_output=True, text=True, env=env["env"], timeout=60)


def test_waits_for_chrome_then_pushes(env):
    env["set_pgrep"](running_for_calls=2)   # "running" twice, then gone
    dest = env["profile"] / "Bookmarks"

    r = run_deferred(env)
    assert r.returncode == 0, r.stderr

    written = json.loads(dest.read_text())
    assert written["roots"]["bookmark_bar"]["children"][0]["url"] == "https://pushed.com"
    # It genuinely waited rather than pushing immediately.
    assert int(env["counter"].read_text()) >= 3


def test_pushes_immediately_when_chrome_is_already_gone(env):
    env["set_pgrep"](running_for_calls=0)
    assert run_deferred(env).returncode == 0
    assert "https://pushed.com" in (env["profile"] / "Bookmarks").read_text()


def test_logs_the_outcome_for_later_reading(env):
    env["set_pgrep"](running_for_calls=1)
    run_deferred(env)
    log = (env["data"] / "deferred-push.log").read_text()
    assert "watcher started" in log
    assert "chrome exited" in log
    assert "push applied" in log


def test_a_failing_push_is_logged_and_nonzero(env):
    env["set_pgrep"](running_for_calls=0)
    # Mangled source: apply.py must refuse, and the watcher must surface that.
    (env["data"] / "current.json").write_text(json.dumps({"roots": {"other": {}}}))
    r = run_deferred(env)
    assert r.returncode != 0
    log = (env["data"] / "deferred-push.log").read_text()
    assert "refusing to write" in log
    assert "FAILED" in log


def test_unknown_option_is_rejected(env):
    r = subprocess.run([str(DEFERRED), "--bogus"], capture_output=True, text=True,
                       env=env["env"], timeout=30)
    assert r.returncode == 2
    assert "unknown option" in r.stderr
