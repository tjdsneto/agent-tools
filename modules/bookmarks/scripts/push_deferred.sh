#!/usr/bin/env bash
# Wait for Chrome to exit, then push. Solves the ordering problem: a push while Chrome
# runs is invisible AND gets erased when Chrome saves its in-memory tree on exit. So the
# pending edits have to land in the gap between "Chrome gone" and "Chrome next started".
#
# Usage: push_deferred.sh [--interval SECONDS] [--force]
#   Run it in the background (bookmarks push --deferred does that for you).
#   Cancel by killing the PID it prints, or `pkill -f push_deferred.sh`.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
DATA="${BOOKMARKS_DATA:-${AGT_BOOKMARKS_HOME:-${XDG_CONFIG_HOME:-$HOME/.config}/agent-tools/bookmarks}/data}"
mkdir -p "$DATA"
LOG="$DATA/deferred-push.log"
INTERVAL=15
FORCE=""
while [ $# -gt 0 ]; do
  case "$1" in
    --interval) INTERVAL="$2"; shift 2 ;;
    --force) FORCE="--force"; shift ;;
    *) echo "push_deferred: unknown option '$1'" >&2; exit 2 ;;
  esac
done

log() { echo "$(date '+%Y-%m-%d %H:%M:%S')  $*" >> "$LOG"; }

log "watcher started (pid $$, interval ${INTERVAL}s)"
while pgrep -f "Google Chrome" >/dev/null 2>&1; do
  sleep "$INTERVAL"
done

# Chrome flushes bookmarks during shutdown; let that finish before overwriting the file.
log "chrome exited — waiting 5s for its final bookmark save"
sleep 5

if "$HERE/apply.sh" $FORCE >>"$LOG" 2>&1; then
  log "push applied — reopen Chrome to see it"
else
  log "push FAILED (exit $?) — see above"
  exit 1
fi
