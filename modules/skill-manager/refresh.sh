#!/usr/bin/env bash
# Rebuild out/app-data.json from the live skill trees. Debounced for WatchPaths / UI.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
TMP="$ROOT/tmp"
mkdir -p "$TMP"
LOCKDIR="$TMP/refresh.lock.d"
STAMP="$TMP/last-refresh"
MIN_SECONDS="${SKILL_MANAGER_REFRESH_MIN_SECONDS:-90}"

now="$(date +%s)"
if [ -f "$STAMP" ]; then
  last="$(cat "$STAMP" 2>/dev/null || echo 0)"
  if [ $((now - last)) -lt "$MIN_SECONDS" ] && [ "${1:-}" != "--force" ]; then
    echo "refresh skipped (debounced; last $((now - last))s ago)"
    exit 0
  fi
fi

if ! mkdir "$LOCKDIR" 2>/dev/null; then
  # Stale lock from a killed run older than 10 minutes → reclaim.
  if [ -d "$LOCKDIR" ]; then
    age=$(( now - $(stat -f %m "$LOCKDIR" 2>/dev/null || echo "$now") ))
    if [ "$age" -gt 600 ]; then
      rmdir "$LOCKDIR" 2>/dev/null || true
      mkdir "$LOCKDIR"
    else
      echo "refresh already running"
      exit 0
    fi
  else
    echo "refresh already running"
    exit 0
  fi
fi
trap 'rmdir "$LOCKDIR" 2>/dev/null || true' EXIT

cd "$ROOT"
bash regenerate.sh
date +%s >"$STAMP"
echo "refresh ok $(date -Iseconds)"
