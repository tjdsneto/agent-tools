import pathlib, subprocess
SCRIPTS = pathlib.Path(__file__).resolve().parents[1] / "scripts"
FIX = pathlib.Path(__file__).resolve().parent / "fixtures/Bookmarks"

def test_view_renders_tree(tmp_path):
    out = tmp_path / "current.md"
    r = subprocess.run(["python3", str(SCRIPTS/"view.py"), str(FIX), str(out)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    md = out.read_text()
    assert "- [Example](https://example.com/)" in md
    assert "- **Dev/**" in md
    assert "  - [Dead](https://this-domain-does-not-exist-zzz.invalid/)" in md
