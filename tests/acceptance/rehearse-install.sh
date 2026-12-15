#!/usr/bin/env bash
# rehearse-install.sh — run ./install.sh twice under a throwaway HOME with a stock-Mac PATH,
# then the offline rows of second-mac-check.sh. A rehearsal, not the acceptance run: it
# shares this Mac's /usr/bin, /Applications and Homebrew prefix, and stubs launchd.
# docs/install-acceptance.md says which rows only the disposable account can settle.
#
# Usage: tests/acceptance/rehearse-install.sh [--python <python3>] [--tailscale absent|down|up] [--keep]
#   --python P     put P first on PATH as python3 (default: none, so /usr/bin/python3 3.9)
#   --tailscale M  absent (default): no tailscale on PATH; down: a stub whose every call
#                  exits 1, like a logged-out node; up: a stub that answers and logs calls
#   --keep         keep the throwaway directory and print its path
#
# Side effects outside the throwaway dir: install.sh creates missing module venvs inside
# the checkout (modules/*/.venv, ignored by git), which needs the network. Nothing is loaded
# into launchd and no real tailscale is called: neither is on the PATH it runs with.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
PYTHON=""
TS=absent
KEEP=0
while [ $# -gt 0 ]; do
  case "$1" in
    --python) PYTHON="$2"; shift ;;
    --tailscale) TS="$2"; shift ;;
    --keep) KEEP=1 ;;
    -h|--help) sed -n '2,15p' "$0"; exit 0 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
  shift
done

WORK="$(mktemp -d)"
[ "$KEEP" = 1 ] || trap 'rm -rf "$WORK"' EXIT
H="$WORK/home"
STUB="$WORK/stub"
mkdir -p "$H" "$STUB"

cat > "$STUB/launchctl" <<EOF
#!/bin/sh
echo "launchctl \$*" >> "$WORK/launchctl.calls"
exit 0
EOF
case "$TS" in
  absent) ;;
  down) printf '#!/bin/sh\necho "tailscale $*" >> "%s/tailscale.calls"\necho "Logged out." >&2\nexit 1\n' "$WORK" > "$STUB/tailscale" ;;
  up) printf '#!/bin/sh\necho "tailscale $*" >> "%s/tailscale.calls"\ncase "$1" in status) echo "{\\"Self\\":{\\"DNSName\\":\\"rehearsal.example.ts.net.\\"}}";; esac\nexit 0\n' "$WORK" > "$STUB/tailscale" ;;
  *) echo "--tailscale takes absent, down or up" >&2; exit 2 ;;
esac
chmod +x "$STUB"/*
if [ -n "$PYTHON" ]; then
  ln -s "$PYTHON" "$STUB/python3"
fi

run_install() {  # run_install <n>
  env -i HOME="$H" USER="${USER:-rehearsal}" LOGNAME="${LOGNAME:-rehearsal}" TMPDIR="${TMPDIR:-/tmp}" \
    PATH="$STUB:/usr/bin:/bin:/usr/sbin:/sbin" AGENT_TOOLS_BIN_DIR="$H/.local/bin" \
    bash "$ROOT/install.sh" > "$WORK/install-$1.log" 2>&1
}

rc1=0; run_install 1 || rc1=$?
sum1="$(shasum "$H/.claude/settings.json" 2>/dev/null | cut -c1-12 || true)"
rc2=0; run_install 2 || rc2=$?
sum2="$(shasum "$H/.claude/settings.json" 2>/dev/null | cut -c1-12 || true)"

echo "rehearsal: python=${PYTHON:-/usr/bin/python3} tailscale=$TS root=$ROOT"
echo "run 1 exit $rc1, last line: $(tail -1 "$WORK/install-1.log")"
echo "run 2 exit $rc2, last line: $(tail -1 "$WORK/install-2.log")"
echo "settings.json sha1 after run 1: ${sum1:-none}, after run 2: ${sum2:-none}"
echo "launchctl stub calls: $(cat "$WORK/launchctl.calls" 2>/dev/null | wc -l | tr -d " ")"
[ "$TS" = absent ] || echo "tailscale stub calls: $(cat "$WORK/tailscale.calls" 2>/dev/null | tr '\n' ';')"
echo "--- second-mac-check.sh --offline (run 1 log, throwaway HOME)"
env -i HOME="$H" PATH="$STUB:$H/.local/bin:/usr/bin:/bin:/usr/sbin:/sbin" TMPDIR="${TMPDIR:-/tmp}" \
  bash "$ROOT/tests/acceptance/second-mac-check.sh" --offline --root "$ROOT" --log "$WORK/install-1.log" || true
[ "$KEEP" = 1 ] && echo "kept: $WORK"
exit 0
