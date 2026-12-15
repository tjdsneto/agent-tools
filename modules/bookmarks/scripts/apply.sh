#!/usr/bin/env bash
# Write the home's data/current.json BACK into Chrome. Refuses while Chrome runs; backs up first.
# Usage: apply.sh [--dry-run] [--force] [--allow-chrome-running]
#   --force                 overrides apply.py's loss guard (push dropping >30%).
#   --allow-chrome-running  writes anyway with Chrome open. The write itself is atomic
#                           and safe, but Chrome holds bookmarks in memory and never
#                           re-reads this file: it won't show the change, and it will
#                           overwrite our file from memory on its next save or on exit.
#                           So the likely outcome is a SILENTLY LOST push, not damage.
# bin/bookmarks sets BOOKMARKS_DATA, BOOKMARKS_CHROME_DIR and CHROME_PROFILE from the home's
# config.toml; the defaults below are the same ones, for running this script on its own.
set -euo pipefail
PROFILE="${CHROME_PROFILE:-Default}"
CHROME_DIR="${BOOKMARKS_CHROME_DIR:-$HOME/Library/Application Support/Google/Chrome}"
DEST="$CHROME_DIR/$PROFILE/Bookmarks"
HERE="$(cd "$(dirname "$0")" && pwd)"
DATA="${BOOKMARKS_DATA:-${AGT_BOOKMARKS_HOME:-${XDG_CONFIG_HOME:-$HOME/.config}/agent-tools/bookmarks}/data}"
SRC="$DATA/current.json"
DRY=""; FORCE=""; ALLOW=""
for arg in "$@"; do
  case "$arg" in
    --dry-run) DRY="--dry-run" ;;
    --force)   FORCE="--force" ;;
    --allow-chrome-running) ALLOW="1" ;;
    *) echo "apply: unknown option '$arg'" >&2; exit 2 ;;
  esac
done

[ -f "$SRC" ] || { echo "apply: no $SRC (run export + edits first)" >&2; exit 1; }

if [ -z "$DRY" ]; then
  if pgrep -f "Google Chrome" >/dev/null 2>&1; then
    if [ -z "$ALLOW" ]; then
      echo "apply: Chrome is running — quit it first (it overwrites Bookmarks on exit)." >&2
      echo "apply: to write anyway (expect the push to be lost): --allow-chrome-running" >&2
      exit 2
    fi
    echo "apply: WARNING — Chrome is running. Writing anyway (--allow-chrome-running)." >&2
    echo "apply: Chrome won't re-read this file and will overwrite it from memory." >&2
  fi
  ts="$(date +%Y-%m-%d-%H%M%S)"
  mkdir -p "$DATA/snapshots"
  [ -f "$DEST" ] && cp "$DEST" "$DATA/snapshots/pre-apply-$ts.json"
  [ -f "$DEST.bak" ] && rm -f "$DEST.bak"   # prevent Chrome restoring the old tree
fi

python3 "$HERE/apply.py" "$SRC" "$DEST" $DRY $FORCE
# `[ -z "$DRY" ] && echo …` would make a successful dry-run exit 1 (the test is the
# script's last command), so this stays an if-statement.
if [ -z "$DRY" ]; then
  echo "apply: done. Reopen Chrome to verify."
fi
