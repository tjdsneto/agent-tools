import os, subprocess, pathlib, shutil, json

SCRIPTS = pathlib.Path(__file__).resolve().parents[1] / "scripts"
FIX = pathlib.Path(__file__).resolve().parent / "fixtures/Bookmarks"

def test_export_copies_to_current_and_snapshot(tmp_path):
    fake_home = tmp_path / "home"
    prof = fake_home / "Library/Application Support/Google/Chrome/Default"
    prof.mkdir(parents=True)
    shutil.copy(FIX, prof / "Bookmarks")
    data_dir = tmp_path / "data"
    env = {**os.environ, "HOME": str(fake_home), "BOOKMARKS_DATA": str(data_dir)}
    r = subprocess.run(["bash", str(SCRIPTS / "export.sh")], env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert (data_dir / "current.json").exists()
    snaps = list((data_dir / "snapshots").glob("*.json"))
    assert len(snaps) == 1
    assert json.loads((data_dir / "current.json").read_text())["version"] == 1
