import pathlib, subprocess, json
SCRIPTS = pathlib.Path(__file__).resolve().parents[1] / "scripts"
FIX = pathlib.Path(__file__).resolve().parent / "fixtures/Bookmarks"

def test_apply_writes_valid_bookmarks(tmp_path):
    dest = tmp_path / "Bookmarks"
    r = subprocess.run(["python3", str(SCRIPTS/"apply.py"), str(FIX), str(dest)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    d = json.loads(dest.read_text())
    assert d["version"] == 1 and "bookmark_bar" in d["roots"]
    assert ("checksum" not in d) or (len(d["checksum"]) == 32)

def test_dry_run_makes_no_write(tmp_path):
    dest = tmp_path / "Bookmarks"  # does not exist
    r = subprocess.run(["python3", str(SCRIPTS/"apply.py"), str(FIX), str(dest), "--dry-run"],
                       capture_output=True, text=True)
    assert r.returncode == 0
    assert not dest.exists()
