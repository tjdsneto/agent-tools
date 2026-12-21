"""Guards on the push path (repo -> Chrome). The risky direction, so the guards
matter more than the happy path: Chrome must be closed, a backup must exist, and a
mangled current.json must not be allowed to wipe the real bookmark tree."""
import json
import os
import pathlib
import stat
import subprocess

import pytest

SCRIPTS = pathlib.Path(__file__).resolve().parents[1] / "scripts"
FIX = pathlib.Path(__file__).resolve().parent / "fixtures/Bookmarks"
APPLY_PY = SCRIPTS / "apply.py"
APPLY_SH = SCRIPTS / "apply.sh"


def tree(urls, extra=None):
    """Minimal Chrome-format bookmarks doc with `urls` in the bar."""
    data = {
        "version": 1,
        "roots": {"bookmark_bar": {
            "name": "Bookmarks bar", "type": "folder",
            "children": [{"type": "url", "name": u, "url": u} for u in urls],
        }},
    }
    data.update(extra or {})
    return data


def write(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def run_apply(src, dest, *flags):
    return subprocess.run(["python3", str(APPLY_PY), str(src), str(dest), *flags],
                          capture_output=True, text=True)


# ---------------------------------------------------------------- apply.py writer

def test_checksum_is_dropped_so_chrome_rebuilds_it(tmp_path):
    src = write(tmp_path / "current.json", tree(["https://a.com"], {"checksum": "0" * 32}))
    dest = tmp_path / "Bookmarks"
    assert run_apply(src, dest).returncode == 0
    assert "checksum" not in json.loads(dest.read_text())


def test_write_is_atomic_leaving_no_temp_files(tmp_path):
    src = write(tmp_path / "current.json", tree(["https://a.com"]))
    dest = tmp_path / "Bookmarks"
    assert run_apply(src, dest).returncode == 0
    assert not list(tmp_path.glob(".tmp-bookmarks-*"))


def test_malformed_source_is_refused(tmp_path):
    src = write(tmp_path / "current.json", {"roots": {"other": {}}})  # no bookmark_bar
    dest = write(tmp_path / "Bookmarks", tree(["https://keep.com"]))
    r = run_apply(src, dest)
    assert r.returncode != 0
    assert "refusing to write" in r.stdout + r.stderr
    # The existing tree must survive a refused push untouched.
    assert json.loads(dest.read_text()) == tree(["https://keep.com"])


def test_mass_deletion_is_refused_unless_forced(tmp_path):
    dest = write(tmp_path / "Bookmarks", tree([f"https://{i}.com" for i in range(100)]))
    src = write(tmp_path / "current.json", tree(["https://1.com"]))  # 99% loss

    r = run_apply(src, dest)
    assert r.returncode != 0
    assert "would drop 99 of 100" in r.stdout + r.stderr
    assert len(json.loads(dest.read_text())["roots"]["bookmark_bar"]["children"]) == 100

    r = run_apply(src, dest, "--force")
    assert r.returncode == 0, r.stderr
    assert len(json.loads(dest.read_text())["roots"]["bookmark_bar"]["children"]) == 1


def test_ordinary_prune_is_allowed(tmp_path):
    """A real cleanup (10% of a tree) must not trip the loss guard."""
    dest = write(tmp_path / "Bookmarks", tree([f"https://{i}.com" for i in range(100)]))
    src = write(tmp_path / "current.json", tree([f"https://{i}.com" for i in range(90)]))
    assert run_apply(src, dest).returncode == 0
    assert len(json.loads(dest.read_text())["roots"]["bookmark_bar"]["children"]) == 90


def test_first_push_to_a_missing_dest_is_allowed(tmp_path):
    src = write(tmp_path / "current.json", tree(["https://a.com"]))
    dest = tmp_path / "Bookmarks"  # nothing to lose
    assert run_apply(src, dest).returncode == 0
    assert dest.exists()


def test_dry_run_reports_both_directions_and_writes_nothing(tmp_path):
    dest = write(tmp_path / "Bookmarks", tree(["https://old.com", "https://both.com"]))
    src = write(tmp_path / "current.json", tree(["https://both.com", "https://new.com"]))
    before = dest.read_text()

    r = run_apply(src, dest, "--dry-run")
    assert r.returncode == 0
    assert "+1 added, -1 removed" in r.stdout
    assert "REMOVE https://old.com" in r.stdout
    assert "ADD    https://new.com" in r.stdout
    assert dest.read_text() == before


def test_dry_run_skips_the_loss_guard(tmp_path):
    """Previewing a huge deletion must still be possible — it changes nothing."""
    dest = write(tmp_path / "Bookmarks", tree([f"https://{i}.com" for i in range(100)]))
    src = write(tmp_path / "current.json", tree(["https://1.com"]))
    r = run_apply(src, dest, "--dry-run")
    assert r.returncode == 0
    assert "-99 removed" in r.stdout


# ------------------------------------------------------------- apply.sh guards

@pytest.fixture
def fake_pgrep(tmp_path):
    """Shim `pgrep` on PATH so the Chrome-running guard is testable offline."""
    def make(chrome_running):
        bin_dir = tmp_path / "fakebin"
        bin_dir.mkdir(exist_ok=True)
        script = bin_dir / "pgrep"
        script.write_text(f"#!/bin/sh\nexit {0 if chrome_running else 1}\n")
        script.chmod(script.stat().st_mode | stat.S_IEXEC)
        env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}")
        return env
    return make


def data_dir_with(tmp_path, urls):
    data = tmp_path / "data"
    (data / "snapshots").mkdir(parents=True)
    write(data / "current.json", tree(urls))
    return data


def test_push_refuses_while_chrome_is_running(tmp_path, fake_pgrep):
    data = data_dir_with(tmp_path, ["https://a.com"])
    dest = write(tmp_path / "Bookmarks", tree(["https://original.com"]))
    env = fake_pgrep(chrome_running=True)
    env.update(BOOKMARKS_DATA=str(data), HOME=str(tmp_path))

    r = subprocess.run([str(APPLY_SH)], capture_output=True, text=True, env=env)
    assert r.returncode == 2
    assert "Chrome is running" in r.stderr
    assert json.loads(dest.read_text()) == tree(["https://original.com"])


def test_push_backs_up_chrome_and_removes_the_bak(tmp_path, fake_pgrep):
    data = data_dir_with(tmp_path, ["https://new.com"])
    profile = tmp_path / "Library/Application Support/Google/Chrome/Default"
    profile.mkdir(parents=True)
    dest = write(profile / "Bookmarks", tree(["https://original.com"]))
    bak = write(profile / "Bookmarks.bak", tree(["https://stale.com"]))
    env = fake_pgrep(chrome_running=False)
    env.update(BOOKMARKS_DATA=str(data), HOME=str(tmp_path))

    r = subprocess.run([str(APPLY_SH)], capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stderr

    # New tree landed, the pre-push state is recoverable, and Chrome can't restore .bak.
    assert json.loads(dest.read_text())["roots"]["bookmark_bar"]["children"][0]["url"] \
        == "https://new.com"
    backups = list((data / "snapshots").glob("pre-apply-*.json"))
    assert len(backups) == 1
    assert "https://original.com" in backups[0].read_text()
    assert not bak.exists()


def test_dry_run_through_the_wrapper_exits_zero(tmp_path, fake_pgrep):
    """`[ -z "$DRY" ] && echo …` as the last line made a successful dry-run exit 1."""
    data = data_dir_with(tmp_path, ["https://a.com"])
    profile = tmp_path / "Library/Application Support/Google/Chrome/Default"
    profile.mkdir(parents=True)
    write(profile / "Bookmarks", tree(["https://a.com"]))
    env = fake_pgrep(chrome_running=True)   # dry-run must not care about Chrome
    env.update(BOOKMARKS_DATA=str(data), HOME=str(tmp_path))

    r = subprocess.run([str(APPLY_SH), "--dry-run"], capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stderr


def test_chrome_running_can_be_overridden_explicitly(tmp_path, fake_pgrep):
    data = data_dir_with(tmp_path, ["https://new.com"])
    profile = tmp_path / "Library/Application Support/Google/Chrome/Default"
    profile.mkdir(parents=True)
    dest = write(profile / "Bookmarks", tree(["https://old.com"]))
    env = fake_pgrep(chrome_running=True)
    env.update(BOOKMARKS_DATA=str(data), HOME=str(tmp_path))

    r = subprocess.run([str(APPLY_SH), "--allow-chrome-running"],
                       capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stderr
    assert "WARNING" in r.stderr
    assert "https://new.com" in dest.read_text()
    # Still backs up, even on the override path.
    assert len(list((data / "snapshots").glob("pre-apply-*.json"))) == 1


def test_push_without_a_current_json_fails_cleanly(tmp_path, fake_pgrep):
    data = tmp_path / "data"
    (data / "snapshots").mkdir(parents=True)
    env = fake_pgrep(chrome_running=False)
    env.update(BOOKMARKS_DATA=str(data), HOME=str(tmp_path))

    r = subprocess.run([str(APPLY_SH)], capture_output=True, text=True, env=env)
    assert r.returncode == 1
    assert "no " in r.stderr and "current.json" in r.stderr
