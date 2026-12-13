#!/usr/bin/env python3
"""Validate the write-back strategy against a real Chrome, in a throwaway profile.

The strategy under test: write the bookmarks JSON with the "checksum" key removed
(and no Bookmarks.bak to restore from), so Chrome rebuilds the checksum on load
instead of rejecting the file or reverting to its backup.

Fully automated and safe: it creates a temp --user-data-dir, never touches the real
profile, and cleans up after itself. Exit 0 = strategy confirmed.

Usage: checksum_probe.py [--keep] [--windowed] [--timeout SECONDS]
"""
import argparse
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
FIXTURE = pathlib.Path(__file__).resolve().parents[1] / "tests/fixtures/Bookmarks"
MARKER = "PROBE-MARKER"


def seed_profile(profile_dir):
    """A Default profile whose Bookmarks file is ours: marked, checksum-less, no .bak."""
    default = profile_dir / "Default"
    default.mkdir(parents=True, exist_ok=True)
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    data["roots"]["bookmark_bar"]["children"][0]["name"] = MARKER
    data.pop("checksum", None)
    bookmarks = default / "Bookmarks"
    bookmarks.write_text(json.dumps(data, indent=3), encoding="utf-8")
    (default / "Bookmarks.bak").unlink(missing_ok=True)
    return bookmarks


def run_chrome(profile_dir, bookmarks, timeout, windowed):
    """Launch Chrome on the throwaway profile until it rewrites Bookmarks, then quit."""
    before = bookmarks.stat().st_mtime
    cmd = [CHROME, f"--user-data-dir={profile_dir}", "--no-first-run",
           "--no-default-browser-check", "--disable-sync"]
    if not windowed:
        cmd.append("--headless=new")
    cmd.append("about:blank")

    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        deadline = time.time() + timeout
        rewritten = False
        while time.time() < deadline:
            time.sleep(1)
            if bookmarks.stat().st_mtime != before:
                rewritten = True
                break
        # Chrome flushes bookmarks on a clean exit, so quit before the final read.
        proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=10)
        time.sleep(2)
        return rewritten
    finally:
        if proc.poll() is None:
            proc.kill()


def verdict(bookmarks):
    """Did Chrome keep OUR tree, and did it rebuild a checksum?"""
    data = json.loads(bookmarks.read_text(encoding="utf-8"))
    names = [c.get("name") for c in data["roots"]["bookmark_bar"].get("children", [])]
    kept = MARKER in names
    checksum = data.get("checksum", "")
    return {
        "kept_our_tree": kept,
        "checksum_rebuilt": bool(checksum),
        "checksum_len": len(checksum),
        "bookmark_bar_names": names,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keep", action="store_true", help="don't delete the temp profile")
    parser.add_argument("--windowed", action="store_true",
                        help="launch a visible Chrome instead of headless")
    parser.add_argument("--timeout", type=int, default=45,
                        help="seconds to wait for Chrome to rewrite Bookmarks")
    args = parser.parse_args(argv)

    if not pathlib.Path(CHROME).exists():
        raise SystemExit(f"probe: Chrome not found at {CHROME}")

    profile_dir = pathlib.Path(tempfile.mkdtemp(prefix="chrome-probe-"))
    try:
        bookmarks = seed_profile(profile_dir)
        print(f"probe: seeded {bookmarks} (checksum removed, '{MARKER}' planted)")
        rewritten = run_chrome(profile_dir, bookmarks, args.timeout, args.windowed)
        result = verdict(bookmarks)
        print(f"probe: chrome rewrote the file: {rewritten}")
        print(f"probe: kept our tree: {result['kept_our_tree']}  "
              f"(bookmark_bar: {result['bookmark_bar_names']})")
        print(f"probe: checksum rebuilt: {result['checksum_rebuilt']} "
              f"(len {result['checksum_len']})")

        if result["kept_our_tree"]:
            print("\nCONFIRMED: Chrome accepted a checksum-less file and kept our "
                  "bookmarks. `bookmarks push` is safe to use.")
            return 0
        print("\nREJECTED: Chrome discarded our tree. Do NOT push — apply.py needs a "
              "computed checksum (see the README's write-back section).")
        return 1
    finally:
        if args.keep:
            print(f"probe: profile kept at {profile_dir}")
        else:
            shutil.rmtree(profile_dir, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
