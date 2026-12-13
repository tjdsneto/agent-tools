#!/usr/bin/env python3
"""Read-only inventory of a locally-mounted Google Drive account.
Walk a mount → classify → dup candidates → write JSON + markdown report + draft taxonomy.
Never writes to the mount. By default does NOT read file contents (so it never forces
streamed Drive files to download): duplicates are size+name CANDIDATES. Pass --hash to
content-verify duplicates (slower; reads files).

Home folder: $AGT_DRIVE_HOME, default ${XDG_CONFIG_HOME:-~/.config}/agent-tools/drive.
Reports land in its data/<account>/. Its optional config.toml maps account names to
mounts ([accounts.<name>].mount), so the mount argument can be left out."""
import os, sys, json, hashlib, argparse, pathlib, tomllib

HOME_ENV = "AGT_DRIVE_HOME"

def home_dir(env=None):
    """$AGT_DRIVE_HOME, else ${XDG_CONFIG_HOME:-~/.config}/agent-tools/drive."""
    env = os.environ if env is None else env
    if env.get(HOME_ENV):
        return pathlib.Path(env[HOME_ENV]).expanduser()
    base = env.get("XDG_CONFIG_HOME") or str(pathlib.Path.home() / ".config")
    return pathlib.Path(base).expanduser() / "agent-tools" / "drive"

def mount_for(account, home):
    """The mount configured for an account in <home>/config.toml."""
    path = pathlib.Path(home) / "config.toml"
    try:
        with open(path, "rb") as f:
            cfg = tomllib.load(f)
    except FileNotFoundError:
        sys.exit(f"inventory: no mount given and no config at {path} "
                 f"(pass the mount, or set {HOME_ENV} to the folder holding config.toml)")
    mount = (cfg.get("accounts", {}).get(account) or {}).get("mount")
    if not mount:
        sys.exit(f"inventory: no [accounts.{account}].mount in {path}")
    return os.path.expanduser(mount)

NATIVE_EXT = {".gdoc", ".gsheet", ".gslides", ".gscript", ".gdraw", ".gform"}
IMG_EXT = {".jpg", ".jpeg", ".png", ".heic", ".gif", ".webp", ".bmp", ".tiff"}
VID_EXT = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v"}
DOC_EXT = {".pdf", ".docx", ".doc", ".xlsx", ".xls", ".xlsm", ".csv", ".pptx",
           ".ppt", ".txt", ".md", ".rtf", ".odt", ".ods"}
ARCHIVE_EXT = {".zip", ".tar", ".gz", ".tgz", ".rar", ".7z", ".dmg", ".iso"}
CODE_EXT = {".js", ".ts", ".jsx", ".tsx", ".php", ".java", ".class", ".c", ".h",
            ".cpp", ".rb", ".go", ".rs", ".o", ".pyc"}
JUNK_DIRS = {"node_modules", ".git", "target", "build", "dist", ".gradle",
             ".idea", "__pycache__", ".next", "vendor"}
HASH_SIZE_CAP = 200 * 1024 * 1024   # full-hash files up to 200MB; sample beyond

def classify(path):
    p = pathlib.Path(path)
    parts = set(p.parts)
    if parts & JUNK_DIRS:
        return "code-or-junk"
    ext = p.suffix.lower()
    if ext in CODE_EXT:
        return "code-or-junk"
    if ext in NATIVE_EXT:
        return "native-doc"
    if ext in IMG_EXT or ext in VID_EXT:
        return "media"
    if ext in DOC_EXT:
        return "document"
    if ext in ARCHIVE_EXT:
        return "archive"
    return "other"

def _doc_id(path):
    try:
        return json.loads(pathlib.Path(path).read_text(encoding="utf-8")).get("doc_id")
    except Exception:
        return None

def walk(mount):
    mount = pathlib.Path(mount)
    entries, unreadable = [], 0
    for root, dirs, files in os.walk(mount, followlinks=False):
        for name in files:
            fp = pathlib.Path(root) / name
            rel = str(fp.relative_to(mount))
            try:
                st = fp.stat()
            except OSError:
                unreadable += 1
                continue
            cat = classify(rel)
            e = {"path": rel, "size": st.st_size, "mtime": int(st.st_mtime), "category": cat}
            if cat == "native-doc":
                e["doc_id"] = _doc_id(fp)
            entries.append(e)
    walk.unreadable = unreadable
    return entries
walk.unreadable = 0

def file_digest(path, size):
    h = hashlib.sha1()
    try:
        with open(path, "rb") as f:
            if size <= HASH_SIZE_CAP:
                for chunk in iter(lambda: f.read(1024 * 1024), b""):
                    h.update(chunk)
            else:  # sample: size + first/last 64KB (scale guard)
                h.update(str(size).encode())
                h.update(f.read(65536))
                f.seek(-65536, os.SEEK_END)
                h.update(f.read(65536))
    except OSError:
        return None
    return h.hexdigest()

def find_dupes(mount, entries):
    mount = pathlib.Path(mount)
    by_size = {}
    for e in entries:
        if e["category"] == "native-doc" or e["size"] == 0:
            continue
        by_size.setdefault(e["size"], []).append(e)
    digests = {}
    for size, group in by_size.items():
        if len(group) < 2:      # unique size can't be an exact dup
            continue
        for e in group:
            d = file_digest(mount / e["path"], size)
            if d:
                digests.setdefault(d, []).append(e["path"])
    clusters = [{"digest": d, "paths": sorted(paths), "size": None}
                for d, paths in digests.items() if len(paths) > 1]
    return clusters

def size_dupe_candidates(entries):
    """Fast dup CANDIDATES by identical size — no file reads (so it never forces a
    streamed Drive file to download). Not content-verified; run with --hash to confirm."""
    by_size = {}
    for e in entries:
        if e["category"] == "native-doc" or e["size"] == 0:
            continue
        by_size.setdefault(e["size"], []).append(e["path"])
    return [{"paths": sorted(paths), "size": size}
            for size, paths in by_size.items() if len(paths) > 1]

def _stem_key(path):
    stem = pathlib.Path(path).stem.lower()
    # collapse trailing " (1)", " copy", digits/space
    for suffix in (" copy", "-copy"):
        if stem.endswith(suffix):
            stem = stem[: -len(suffix)]
    while stem and (stem[-1].isdigit() or stem[-1] in " ()-_"):
        stem = stem[:-1]
    return stem.strip()

def same_name_clusters(entries):
    groups = {}
    for e in entries:
        k = _stem_key(e["path"])
        if k:
            groups.setdefault(k, []).append(e["path"])
    return {k: sorted(v) for k, v in groups.items() if len(v) > 1}

def build_report(entries, dupes, named, dupe_mode="content-verified"):
    from collections import Counter
    cats = Counter(e["category"] for e in entries)
    total = sum(e["size"] for e in entries)
    biggest = sorted(entries, key=lambda e: e["size"], reverse=True)[:15]
    dir_sizes = {}
    for e in entries:
        top = e["path"].split("/", 1)[0] if "/" in e["path"] else "(root)"
        dir_sizes[top] = dir_sizes.get(top, 0) + e["size"]
    top_dirs = sorted(dir_sizes.items(), key=lambda kv: kv[1], reverse=True)[:15]
    reclaim = sum((len(c["paths"]) - 1) for c in dupes)
    natives = [e for e in entries if e["category"] == "native-doc"]
    return {
        "counts": dict(cats), "total_bytes": total, "biggest": biggest,
        "top_dirs": top_dirs, "dupe_clusters": dupes, "same_name": named,
        "reclaimable_dupes": reclaim, "natives": natives, "dupe_mode": dupe_mode,
        "unreadable": getattr(walk, "unreadable", 0),
    }

def _mb(n): return f"{n/1048576:.1f} MB"

def render_md(account, rep):
    L = [f"# Drive inventory — {account}", ""]
    L.append(f"- Total: {sum(rep['counts'].values())} files, {_mb(rep['total_bytes'])}")
    for c, n in sorted(rep["counts"].items(), key=lambda kv: -kv[1]):
        L.append(f"  - {c}: {n}")
    if rep["unreadable"]:
        L.append(f"- Unreadable (skipped): {rep['unreadable']}")
    L += ["", "## Biggest directories (top-level)"]
    L += [f"- {name} — {_mb(sz)}" for name, sz in rep["top_dirs"]]
    L += ["", "## Biggest files"]
    L += [f"- {_mb(e['size'])} — {e['path']}" for e in rep["biggest"]]
    L += ["", f"## Duplicate clusters — {rep.get('dupe_mode','')} ({len(rep['dupe_clusters'])}; ~{rep['reclaimable_dupes']} removable)"]
    for c in rep["dupe_clusters"][:100]:
        L.append(f"- {len(c['paths'])}×: {', '.join(c['paths'])}")
    L += ["", f"## Same-name clusters ({len(rep['same_name'])})"]
    for k, paths in list(rep["same_name"].items())[:100]:
        L.append(f"- {k}: {', '.join(paths)}")
    L += ["", f"## Native docs ({len(rep['natives'])}) — for future export"]
    for e in rep["natives"][:200]:
        L.append(f"- {e['path']} (doc_id: {e.get('doc_id')})")
    return "\n".join(L) + "\n"

TAXONOMY_STUB = """# Drive organization taxonomy (draft)

> The reusable org logic. Edit to define the target structure + rules; future acting-passes
> apply it. Generated once; not overwritten by re-runs.

## Proposed top-level folders
- Documents/ (pdf, docx, spreadsheets)
- Media/ (photos, videos)
- Projects/ (code — but consider: does it belong in Drive at all?)
- Archive/ (old/rarely-touched)
- _Preserve/ (historical-value items to also copy into an archive you own)

## Rules (draft)
- code-or-junk (node_modules, .class, build dirs): candidate to remove from Drive entirely.
- exact duplicates: keep one (prefer shortest path / oldest), remove the rest.
- native docs of historical value: export + copy into your own archive before any work-account loss.
"""

def write_outputs(account, data_dir, entries, rep):
    acc = pathlib.Path(data_dir) / account
    acc.mkdir(parents=True, exist_ok=True)
    ts = os.environ.get("INVENTORY_TS") or __import__("time").strftime("%Y-%m-%d-%H%M%S")
    (acc / f"inventory-{ts}.json").write_text(
        json.dumps({"account": account, "entries": entries, "report": {
            k: v for k, v in rep.items() if k != "biggest" and k != "natives"}}, indent=2),
        encoding="utf-8")
    (acc / f"inventory-{ts}.md").write_text(render_md(account, rep), encoding="utf-8")
    tax = acc / "taxonomy.md"
    if not tax.exists():
        tax.write_text(TAXONOMY_STUB, encoding="utf-8")
    return ts

def main(argv=None):
    ap = argparse.ArgumentParser(description="Read-only Google Drive inventory.")
    ap.add_argument("mount", nargs="?",
                    help="the mounted Drive folder (default: [accounts.<account>].mount in config.toml)")
    ap.add_argument("--account", required=True)
    ap.add_argument("--data-dir", default=None,
                    help=f"where reports go (default: ${HOME_ENV}/data)")
    ap.add_argument("--hash", action="store_true",
                    help="content-hash same-size files to CONFIRM duplicates. Reads files, which "
                         "forces streamed Google Drive files to download and is slow on large drives. "
                         "Default: fast size+name candidates only (no file reads).")
    a = ap.parse_args(argv)
    home = home_dir()
    if a.data_dir is None:
        a.data_dir = str(home / "data")
    if a.mount is None:
        a.mount = mount_for(a.account, home)
    if not pathlib.Path(a.mount).is_dir():
        sys.exit(f"inventory: not a directory: {a.mount}")
    entries = walk(a.mount)
    if a.hash:
        dupes = find_dupes(a.mount, entries)
        mode = "content-verified"
    else:
        dupes = size_dupe_candidates(entries)
        mode = "same-size candidates (not content-verified; re-run with --hash to confirm)"
    named = same_name_clusters(entries)
    rep = build_report(entries, dupes, named, dupe_mode=mode)
    ts = write_outputs(a.account, a.data_dir, entries, rep)
    print(f"inventory: {len(entries)} files ({mode.split(' (')[0]} dupes) → "
          f"{a.data_dir}/{a.account}/inventory-{ts}.{{json,md}}")

if __name__ == "__main__":
    main()
