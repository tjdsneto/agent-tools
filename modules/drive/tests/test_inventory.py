import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import inventory as inv

MOUNT = pathlib.Path(__file__).parent / "fixtures/mount"

def cat(name):
    return inv.classify(MOUNT / name)

def test_classify_categories():
    assert cat("Notes.gdoc") == "native-doc"
    assert cat("Photos/pic.jpg") == "media"
    assert cat("Resume.pdf") == "document"
    assert cat("node_modules/pkg/index.js") == "code-or-junk"
    assert cat("dup1.txt") == "document"   # .txt is a document

def test_walk_finds_all_regular_files():
    entries = inv.walk(MOUNT)
    rels = {e["path"] for e in entries}
    assert "Notes.gdoc" in rels
    assert "node_modules/pkg/index.js" in rels
    assert all("size" in e and "category" in e and "mtime" in e for e in entries)

def test_native_doc_id_parsed():
    entries = {e["path"]: e for e in inv.walk(MOUNT)}
    assert entries["Notes.gdoc"]["doc_id"] == "DOC123"

def test_exact_dupes_grouped():
    entries = inv.walk(MOUNT)
    clusters = inv.find_dupes(MOUNT, entries)
    # dup1.txt and sub/dup2.txt share bytes -> one cluster of 2
    two = [c for c in clusters if len(c["paths"]) == 2]
    assert any(set(c["paths"]) == {"dup1.txt", "sub/dup2.txt"} for c in two)

def test_same_name_clusters():
    entries = inv.walk(MOUNT)
    named = inv.same_name_clusters(entries)
    # Resume.pdf + "Resume (1).pdf" -> a near-name cluster on stem "resume"
    assert any("resume" in k for k in named)

import subprocess, hashlib as _h

def _tree_checksum(root):
    acc = _h.sha1()
    for p in sorted(pathlib.Path(root).rglob("*")):
        if p.is_file():
            acc.update(p.relative_to(root).as_posix().encode())
            acc.update(p.read_bytes())
    return acc.hexdigest()

def test_end_to_end_writes_outputs_and_does_not_touch_mount(tmp_path):
    before = _tree_checksum(MOUNT)
    data = tmp_path / "data"
    r = subprocess.run(
        ["python3", str(pathlib.Path(inv.__file__)), str(MOUNT),
         "--account", "personal", "--data-dir", str(data)],
        capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    acc = data / "personal"
    assert list(acc.glob("inventory-*.json"))
    md = list(acc.glob("inventory-*.md"))[0].read_text()
    assert "# Drive inventory" in md and "Duplicate" in md
    assert (acc / "taxonomy.md").exists()
    assert _tree_checksum(MOUNT) == before   # mount untouched

def test_size_dupe_candidates_no_reads():
    entries = inv.walk(MOUNT)
    cands = inv.size_dupe_candidates(entries)
    # dup1.txt and sub/dup2.txt share size -> candidate cluster (no content read needed)
    assert any(set(c["paths"]) == {"dup1.txt", "sub/dup2.txt"} for c in cands)
