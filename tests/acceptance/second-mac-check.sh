#!/usr/bin/env bash
# second-mac-check.sh — the scriptable rows of the second-Mac install acceptance matrix
# (docs/install-acceptance.md). Read-only: it writes nothing and loads nothing.
#
# Usage: tests/acceptance/second-mac-check.sh [--offline] [--log <install-log>] [--root <checkout>]
#   --offline   skip the rows that ask live services (claude CLI, launchd, tailscale, ports).
#               The rehearsal uses it; a run on the disposable account does not.
#   --log FILE  the captured output of ./install.sh, for rows L1–L3.
#   --root DIR  the checkout that was installed (default: the one holding this script).
#
# Prints one line per row: PASS, FAIL, SKIP or INFO, then the row id and what it saw.
# Exit 0 when no row failed, 1 otherwise. Written for the stock macOS bash 3.2 on purpose:
# the account it checks may have nothing newer.
set -uo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
OFFLINE=0
LOG=""
while [ $# -gt 0 ]; do
  case "$1" in
    --offline) OFFLINE=1 ;;
    --log) LOG="$2"; shift ;;
    --root) ROOT="$(cd "$2" && pwd)"; shift ;;
    -h|--help) sed -n '2,13p' "$0"; exit 0 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
  shift
done

fails=0
row() {  # row <PASS|FAIL|SKIP|INFO> <id> <text>
  printf '%-4s %-3s %s\n' "$1" "$2" "$3"
  [ "$1" = FAIL ] && fails=$((fails + 1))
  return 0
}
# A JSON/plist reader that exists on a stock Mac with the Command Line Tools (git needs them).
PY=/usr/bin/python3
[ -x "$PY" ] || PY="$(command -v python3 || true)"

OWNER_RE='Tiago|tjdsneto'
uid="$(id -u)"

# ---------- T: tool prerequisites ----------
if command -v python3 >/dev/null && python3 -c 'import tomllib' 2>/dev/null; then
  row PASS T1 "python3 on PATH has tomllib ($(python3 --version 2>&1))"
else
  row FAIL T1 "python3 on PATH lacks tomllib, need 3.11+ ($(python3 --version 2>&1 || echo 'no python3'))"
fi

if "$ROOT/scripts/manifest" harnesses >/dev/null 2>&1; then
  row PASS T2 "scripts/manifest runs: harnesses $("$ROOT/scripts/manifest" harnesses --tsv 2>/dev/null | cut -f1 | tr '\n' ' ')"
else
  row FAIL T2 "scripts/manifest fails: $("$ROOT/scripts/manifest" harnesses 2>&1 | tail -1)"
fi

bash_major="$(bash -c 'echo ${BASH_VERSINFO[0]}' 2>/dev/null || echo 0)"
if [ "$bash_major" -ge 4 ]; then
  row PASS T3 "bash on PATH is $bash_major.x (session-locate uses declare -A)"
else
  row FAIL T3 "bash on PATH is $bash_major.x; session-locate's declare -A needs 4+"
fi

if command -v jq >/dev/null; then row PASS T4 "jq on PATH"
else row FAIL T4 "jq missing; secret-guard stays off"; fi

if [ -x /opt/homebrew/bin/python3 ]; then row PASS T5 "/opt/homebrew/bin/python3 exists (skill-manager plist runs it)"
else row FAIL T5 "/opt/homebrew/bin/python3 missing; the skill-manager agent cannot start"; fi

if command -v claude >/dev/null; then row PASS T6 "claude on PATH ($(command -v claude))"
else row FAIL T6 "claude not on PATH; the registry plugin is not installed and rows H1, R1 cannot pass"; fi

if command -v npm >/dev/null; then row INFO T7 "npm on PATH (skill-manager web build possible)"
else row INFO T7 "npm missing; skill-manager web/dist cannot be built"; fi

if [ -x /opt/homebrew/opt/postgresql@17/bin/pg_dump ]; then row INFO T8 "postgresql@17 installed (inbox backup path)"
else row INFO T8 "postgresql@17 not installed; inbox and its backup have no database"; fi

# ---------- L: install log ----------
if [ -z "$LOG" ]; then
  row SKIP L1 "no --log given"
elif [ ! -f "$LOG" ]; then
  row FAIL L1 "log $LOG not found"
else
  # 0118 accepts an early stop only on a line that names what to install ("needs X; try: …").
  last="$(tail -1 "$LOG")"
  if grep -q '^agent-tools install complete' "$LOG"; then row PASS L1 "install reached its last line"
  elif echo "$last" | grep -qiE 'needs .*; *try: '; then row PASS L1 "install stopped early, naming what to install: $last"
  else row FAIL L1 "install stopped early; last line: $last"; fi
  nwarn="$(grep -ciE 'warning|missing|skipped|not on PATH|not loaded' "$LOG" || true)"
  row INFO L2 "$nwarn skip/warning lines in the log (read them against rows S1–S5)"
  if grep -qE 'Traceback|command not found|No such file or directory' "$LOG"; then
    row FAIL L3 "log has an unhandled error: $(grep -m1 -E 'Traceback|command not found|No such file or directory' "$LOG")"
  else
    row PASS L3 "no tracebacks, missing commands or missing files in the log"
  fi
fi

# ---------- I: identity ----------
# Every skill root an installer may write. grep -R follows the symlinks the installers make.
roots=""
for r in "$HOME/.claude/skills" "$HOME/.cursor/skills" "$HOME/.codex/skills" "$HOME/.dsh/skills" \
         "$HOME/.gemini/config/plugins" "$HOME/.hermes/skills" "$HOME/.agents/skills"; do
  [ -d "$r" ] && roots="$roots $r"
done
if [ -z "$roots" ]; then
  row FAIL I1 "no skill root exists under $HOME; nothing was installed"
else
  # The installers link files, and macOS grep -R does not follow a symlink it meets while
  # walking (only -S does, and GNU grep has no -S), so find -L lists the targets instead.
  # shellcheck disable=SC2086
  skill_grep() { find -L $roots -type f -print0 2>/dev/null | xargs -0 grep -IE "$@" 2>/dev/null; }
  owner_files="$(skill_grep -l "$OWNER_RE")"
  hits="$(printf '%s' "$owner_files" | grep -c . || true)"
  if [ "$hits" = 0 ]; then row PASS I1 "installed skills never name the owner"
  else
    row FAIL I1 "$hits installed skill files name the owner, e.g. $(printf '%s\n' "$owner_files" | head -3 | sed "s|^$HOME/||" | tr '\n' ' ')"
  fi
  foreign="$(skill_grep -oh '/Users/[A-Za-z0-9._-]+' | sort -u | grep -vx "$HOME" | tr '\n' ' ')"
  if [ -z "$foreign" ]; then row PASS I2 "installed skills name no other user's home"
  else row FAIL I2 "installed skills name other homes: $foreign"; fi
fi

core="$ROOT/skills/talk/conversation/CORE.md"
if [ ! -f "$core" ]; then
  row FAIL I3 "conversation core missing at $core"
elif grep -qE "$OWNER_RE|/Users/" "$core"; then
  row FAIL I3 "the session-start core names the owner: $(grep -m1 -oE "$OWNER_RE|/Users/[^ ]*" "$core")"
else
  row PASS I3 "the session-start core names no one"
fi

agents_dir="$HOME/Library/LaunchAgents"
owner_labels="$(ls "$agents_dir" 2>/dev/null | grep -E '^com\.tjdsneto\.' | tr '\n' ' ')"
if [ -z "$owner_labels" ]; then row PASS I4 "no LaunchAgent label names the owner"
else row FAIL I4 "LaunchAgents with the owner's label: $owner_labels"; fi

plist_homes="$(cat "$agents_dir"/com.tjdsneto.*.plist 2>/dev/null | grep -oE '/Users/[A-Za-z0-9._-]+' | sort -u | grep -vx "$HOME" | tr '\n' ' ')"
if [ -z "$plist_homes" ]; then row PASS I5 "installed plists name no other user's home"
else row FAIL I5 "installed plists name other homes: $plist_homes"; fi

# ---------- H: Claude hooks and plugin ----------
settings="$HOME/.claude/settings.json"
if [ ! -f "$settings" ]; then
  row FAIL H2 "$settings missing; no Claude hook was wired"
else
  row INFO H3 "settings.json sha1 $(shasum "$settings" | cut -c1-12) (compare across two installs)"
  counts="$("$PY" - "$settings" <<'PY'
import json, sys
hooks = json.load(open(sys.argv[1])).get("hooks", {})
for event in ("SessionStart", "UserPromptSubmit", "PreToolUse", "Stop", "SessionEnd"):
    n = sum("registry" in h.get("command", "") and "hook-log" in h.get("command", "")
            for group in hooks.get(event, []) for h in group.get("hooks", []))
    print(f"{event}={n}")
PY
)"
  if echo "$counts" | grep -qv '=1$'; then row FAIL H2 "registry hook-log per event is not exactly one: $(echo "$counts" | tr '\n' ' ')"
  else row PASS H2 "one registry hook-log per event: $(echo "$counts" | tr '\n' ' ')"; fi
fi

if [ "$OFFLINE" = 1 ]; then
  row SKIP H1 "offline"
elif ! command -v claude >/dev/null; then
  row FAIL H1 "claude not on PATH"
else
  h1="$(claude plugin list --json 2>/dev/null | "$PY" -c '
import json, sys
want = sys.argv[1]
for p in json.load(sys.stdin):
    if p.get("id", "").startswith("agent-registry@"):
        ok = p.get("enabled") is True and p.get("readFromFolder") == want
        print(("PASS " if ok else "FAIL ") + "enabled=%s readFromFolder=%s" % (p.get("enabled"), p.get("readFromFolder")))
        break
else:
    print("FAIL agent-registry plugin not listed")
' "$ROOT/modules/registry/plugin" 2>&1)"
  row "${h1%% *}" H1 "${h1#* }"
fi

# ---------- S: services and optional infrastructure ----------
if [ "$OFFLINE" = 1 ]; then
  row SKIP S1 "offline"; row SKIP S2 "offline"; row SKIP S3 "offline"; row SKIP S4 "offline"
else
  # Only the agents this checkout installed, whatever their label; a KeepAlive agent that keeps exiting non-zero
  # is respawning (a scheduled job that failed its last run is not).
  for plist in "$agents_dir"/*.plist; do
    [ -f "$plist" ] || continue
    grep -q "$ROOT" "$plist" || continue
    label="$(basename "$plist" .plist)"
    keepalive="$(plutil -extract KeepAlive raw "$plist" 2>/dev/null || echo false)"
    info="$(launchctl print "gui/$uid/$label" 2>/dev/null)"
    if [ -z "$info" ]; then row INFO S1 "$label: not loaded"; continue; fi
    runs="$(echo "$info" | awk -F'= ' '/^\truns =/{print $2; exit}')"
    lastexit="$(echo "$info" | awk -F'= ' '/last exit code =/{print $2; exit}')"
    state="$(echo "$info" | awk -F'= ' '/^\tstate =/{print $2; exit}')"
    if [ "$keepalive" = true ] && [ "${runs:-0}" -ge 3 ] && [ -n "$lastexit" ] && [ "$lastexit" != 0 ] && [ "$lastexit" != "(never exited)" ]; then
      row FAIL S1 "$label respawning: runs=$runs last exit=$lastexit state=$state"
    else
      row INFO S1 "$label: keepalive=$keepalive state=$state runs=${runs:-?} last exit=${lastexit:-?}"
    fi
  done
  if nc -z 127.0.0.1 5433 2>/dev/null; then row INFO S2 "something listens on 5433 (inbox Postgres)"
  else row INFO S2 "nothing on 5433; the inbox has no database (S1 shows whether its agent loops)"; fi
  if ! command -v tailscale >/dev/null; then
    row PASS S3 "tailscale not installed; nothing to expose"
  elif tailscale serve status 2>/dev/null | grep -qE ':8444|:8445|127\.0\.0\.1:879[78]'; then
    row FAIL S3 "tailscale serve exposes the inbox (8444/8445) after a base install"
  else
    row PASS S3 "tailscale serve does not expose the inbox"
  fi
  code="$(curl -s -o /dev/null -m 5 -w '%{http_code}' http://127.0.0.1:8797/ 2>/dev/null || true)"
  row INFO S4 "inbox http://127.0.0.1:8797/ answers ${code:-nothing}"
fi

# ---------- R: registry ----------
if [ "$OFFLINE" = 1 ]; then
  row SKIP R1 "offline"
elif command -v agt >/dev/null; then
  if out="$(agt registry list 2>&1)"; then row INFO R1 "agt registry list works; $(echo "$out" | grep -c '^claude · ') claude rows (start a session for the live check)"
  else row FAIL R1 "agt registry list failed: $(echo "$out" | tail -1)"; fi
else
  row FAIL R1 "agt not on PATH"
fi

echo "---"
echo "$fails row(s) failed"
[ "$fails" = 0 ]
