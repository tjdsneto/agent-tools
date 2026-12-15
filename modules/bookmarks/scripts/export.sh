#!/usr/bin/env bash
# Export Chrome bookmarks -> the home's data/ (read-only w.r.t. Chrome; safe anytime).
# bin/bookmarks sets BOOKMARKS_DATA, BOOKMARKS_CHROME_DIR and CHROME_PROFILE from the home's
# config.toml; the defaults below are the same ones, for running this script on its own.
set -euo pipefail
PROFILE="${CHROME_PROFILE:-Default}"
CHROME_DIR="${BOOKMARKS_CHROME_DIR:-$HOME/Library/Application Support/Google/Chrome}"
SRC="$CHROME_DIR/$PROFILE/Bookmarks"
DATA="${BOOKMARKS_DATA:-${AGT_BOOKMARKS_HOME:-${XDG_CONFIG_HOME:-$HOME/.config}/agent-tools/bookmarks}/data}"

[ -f "$SRC" ] || { echo "export: no Bookmarks at $SRC" >&2; exit 1; }
mkdir -p "$DATA/snapshots"
ts="$(date +%Y-%m-%d-%H%M%S)"
cp "$SRC" "$DATA/snapshots/$ts.json"
cp "$SRC" "$DATA/current.json"
echo "export: $PROFILE -> $DATA/current.json (+ snapshots/$ts.json)"
