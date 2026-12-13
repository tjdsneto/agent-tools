#!/usr/bin/env python3
"""Write current.json into a Chrome Bookmarks file. Pure writer — the Chrome-closed
guard + backups live in apply.sh. Supports --dry-run (diff, no write)."""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import _bookmarks as b

# A push that drops more than this share of the existing bookmarks is treated as a
# mangled/truncated current.json rather than an intended prune. Real cleanups are
# nowhere near this; a broken file usually is. Override with --force.
MAX_LOSS_RATIO = 0.30

def diff(old, new):
    old_urls = {(u["_folder"], u["url"]) for u in b.iter_urls(old)}
    new_urls = {(u["_folder"], u["url"]) for u in b.iter_urls(new)}
    return new_urls - old_urls, old_urls - new_urls  # added, removed

def loss_guard(old, new, force=False):
    """Refuse a push that looks like data loss rather than an edit."""
    old_count = sum(1 for _ in b.iter_urls(old))
    new_count = sum(1 for _ in b.iter_urls(new))
    if not old_count or force:
        return
    lost = old_count - new_count
    if lost > 0 and lost / old_count > MAX_LOSS_RATIO:
        sys.exit(
            f"apply: refusing to write — this would drop {lost} of {old_count} bookmarks "
            f"({lost / old_count:.0%}). If that's intended, re-run with --force."
        )

def main():
    if len(sys.argv) < 3:
        sys.exit("usage: apply.py <src.json> <dest-Bookmarks> [--dry-run] [--force]")
    src, dest = sys.argv[1], sys.argv[2]
    flags = sys.argv[3:]
    dry, force = "--dry-run" in flags, "--force" in flags
    new = b.load(src)
    if not isinstance(new, dict) or "roots" not in new or "bookmark_bar" not in new.get("roots", {}):
        sys.exit("apply: refusing to write — current.json missing roots/bookmark_bar")
    if dry:
        old = b.load(dest) if pathlib.Path(dest).exists() else {"roots": {}}
        added, removed = diff(old, new)
        print(f"apply --dry-run: +{len(added)} added, -{len(removed)} removed")
        for f, u in sorted(removed): print(f"  - REMOVE {u}  ({f})")
        for f, u in sorted(added): print(f"  + ADD    {u}  ({f})")
        return
    if pathlib.Path(dest).exists():
        loss_guard(b.load(dest), new, force)
    new.pop("checksum", None)          # validated approach: let Chrome rebuild
    b.dump(new, dest)
    print(f"apply: wrote {dest}")

if __name__ == "__main__":
    main()
