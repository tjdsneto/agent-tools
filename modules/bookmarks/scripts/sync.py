#!/usr/bin/env python3
"""Report drift between Chrome and the home's data folder so pull/push is never a guess.

Three-way, because two-way can't tell "added in Chrome" from "deleted in the home":

    base   = newest data/snapshots/<ts>.json  (state at the last pull)
    repo   = data/current.json                (base + any local edits; "home" in output)
    chrome = the live Chrome Bookmarks file

data/ is the bookmarks home's data folder ($AGT_BOOKMARKS_HOME/data, see _home.py).

chrome-vs-base = what changed in Chrome since the last pull.
repo-vs-base   = local edits waiting to be pushed.
Both non-empty = a real conflict; the caller decides, this only reports.
"""
import argparse
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import _bookmarks as b
import _home


def chrome_path(profile=None):
    """The live Chrome Bookmarks file: config.toml's chrome_user_data_dir + profile."""
    return _home.chrome_bookmarks(profile)


def newest_snapshot(data_dir=None):
    """The last pulled state — the common ancestor for the three-way compare.
    pre-apply-* snapshots are push backups, not pull points, so they're excluded."""
    data_dir = pathlib.Path(data_dir) if data_dir else _home.data_dir()
    snaps = sorted(p for p in (data_dir / "snapshots").glob("*.json")
                   if not p.name.startswith("pre-apply-"))
    return snaps[-1] if snaps else None


def snapshot_ts(base_path):
    """The last pull time as a chrome-bridge journal stamp, from the snapshot filename.

    Snapshots are named YYYY-MM-DD-HHMMSS.json. The `.000000Z` suffix is not decoration:
    journal stamps are fixed-width with microseconds, and comparison is lexicographic, so
    a bare `...:00Z` would sort ABOVE `...:00.500000Z` ("." < "Z") and silently drop every
    event in the same second as the snapshot. Anything unparseable means "summarise
    everything", which over-reports rather than under-reports.
    """
    if not base_path:
        return None
    try:
        date, clock = base_path.stem.rsplit("-", 1)
        if len(clock) != 6 or not clock.isdigit():
            return None
        return f"{date}T{clock[0:2]}:{clock[2:4]}:{clock[4:6]}.000000Z"
    except ValueError:
        return None


def journal_summary(journal_dir, since_ts):
    """{event_name: count} for chrome-bridge events newer than since_ts, or None.

    The journal is observation, not truth: this never changes a verdict, it only explains
    one. An absent journal (the bridge is not installed, or has never seen an event) is a
    normal state, not an error.

    The journal lives in chrome-bridge's home (`_home.journal_dir()`), found through
    $AGT_CHROME_BRIDGE_HOME or its default, never by a path between the module folders.
    Reads the files directly rather than importing chrome-bridge's daemon/journal.py on
    purpose — coupling this capability to the bridge's internals would mean `bookmarks
    status` breaks when the bridge is refactored, and the two want different shapes
    (counts by event here, whole records there).
    """
    journal_dir = pathlib.Path(journal_dir)
    if not journal_dir.is_dir():
        return None
    counts = {}
    for path in sorted(journal_dir.glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue        # a truncated tail from a hard kill must not break status
            if since_ts and record.get("ts", "") <= since_ts:
                continue
            event = record.get("event")
            if event:
                counts[event] = counts.get(event, 0) + 1
    return counts


def index(path):
    """{url: (folder, ...)} — every folder a URL is filed in, sorted.

    A URL is the identity for sync purposes, but one URL can sit in more than one
    folder; keeping the full folder tuple (rather than the last one seen)
    means moving any single copy still registers as a change, and the comparison
    doesn't depend on traversal order.
    """
    folders = {}
    for u in b.iter_urls(b.load(path)):
        folders.setdefault(u["url"], []).append(u["_folder"])
    return {url: tuple(sorted(f)) for url, f in folders.items()}


def compare(base, other):
    """What `other` changed relative to `base`."""
    return {
        "added": sorted(set(other) - set(base)),
        "removed": sorted(set(base) - set(other)),
        "moved": sorted(url for url in set(base) & set(other)
                        if base[url] != other[url]),
    }


def is_empty(delta):
    return not (delta["added"] or delta["removed"] or delta["moved"])


def describe(label, delta):
    if is_empty(delta):
        return f"{label}: no changes"
    return (f"{label}: +{len(delta['added'])} added, "
            f"-{len(delta['removed'])} removed, ~{len(delta['moved'])} moved")


def status(profile=None, data_dir=None, verbose=False, journal_dir=None):
    data_dir = pathlib.Path(data_dir) if data_dir else _home.data_dir()
    journal_dir = journal_dir if journal_dir is not None else _home.journal_dir()
    live = chrome_path(profile)
    repo = data_dir / "current.json"
    if not live.exists():
        raise SystemExit(f"sync: no Chrome bookmarks at {live}")
    if not repo.exists():
        raise SystemExit("sync: no data/current.json — run `bookmarks pull` first")

    base_path = newest_snapshot(data_dir)
    chrome, repo_idx = index(live), index(repo)
    base = index(base_path) if base_path else repo_idx

    chrome_delta = compare(base, chrome)
    repo_delta = compare(base, repo_idx)

    report = {
        "base_snapshot": base_path.name if base_path else None,
        "counts": {
            "chrome": len(chrome), "repo": len(repo_idx), "base": len(base),
            # Entries exceed URLs when the same URL is filed in several folders.
            "chrome_entries": sum(len(f) for f in chrome.values()),
            "repo_entries": sum(len(f) for f in repo_idx.values()),
        },
        "chrome_since_pull": chrome_delta,
        "repo_since_pull": repo_delta,
        "verdict": verdict(chrome_delta, repo_delta),
        # What changed in Chrome, not just that something did. Snapshot diffing can only
        # say "these URLs differ"; the journal knows an add from a move.
        "journal": journal_summary(journal_dir, snapshot_ts(base_path)),
    }
    return report


def verdict(chrome_delta, repo_delta):
    chrome_dirty, repo_dirty = not is_empty(chrome_delta), not is_empty(repo_delta)
    if chrome_dirty and repo_dirty:
        return "conflict"     # both sides moved since the last pull
    if chrome_dirty:
        return "pull"         # Chrome is ahead
    if repo_dirty:
        return "push"         # repo has edits Chrome hasn't seen
    return "in-sync"


VERDICT_HELP = {
    "in-sync": "Chrome and the home agree — nothing to do.",
    "pull": "Chrome is ahead. Run `bookmarks pull` to snapshot the new state.",
    "push": "The home has local edits. Run `bookmarks push --dry-run`, then push.",
    "conflict": ("Both sides changed since the last pull. Pulling overwrites the local "
                 "edits; pushing discards the Chrome-side changes. Decide deliberately."),
}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", default=None,
                        help="Chrome profile folder (default: CHROME_PROFILE, then config.toml)")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    parser.add_argument("--verbose", action="store_true", help="list the changed URLs")
    args = parser.parse_args(argv)

    report = status(args.profile, verbose=args.verbose)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0

    counts = report["counts"]
    print(f"Chrome: {counts['chrome']} URLs / {counts['chrome_entries']} entries "
          f"| home: {counts['repo']} / {counts['repo_entries']} "
          f"| last pull: {report['base_snapshot'] or '(none)'}")
    print(describe("  Chrome since last pull", report["chrome_since_pull"]))
    print(describe("  Home since last pull  ", report["repo_since_pull"]))
    if report["journal"]:
        detail = ", ".join(f"{name} {count}"
                           for name, count in sorted(report["journal"].items()))
        print(f"  Bridge journal        : {detail}")
    print(f"\n{report['verdict'].upper()}: {VERDICT_HELP[report['verdict']]}")

    if args.verbose:
        for side in ("chrome_since_pull", "repo_since_pull"):
            delta = report[side]
            if is_empty(delta):
                continue
            print(f"\n{side}:")
            for kind in ("added", "removed", "moved"):
                for url in delta[kind]:
                    print(f"  {kind:8s} {url}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
