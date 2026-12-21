#!/usr/bin/env bash
# Fixture test for second-mac-check.sh: the failure rows fire on a bad install, and the same
# rows pass on a clean one. Throwaway HOME, stubbed claude / launchctl / tailscale / agt.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
CHECK="$ROOT/tests/acceptance/second-mac-check.sh"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
fail() { echo "FAIL: $*"; exit 1; }

make_home() {  # make_home <dir> <bad|good>
  local h="$1" mode="$2" stub="$1/stub" src="$1/src"
  mkdir -p "$h/.claude/skills/demo" "$h/Library/LaunchAgents" "$stub" "$src"
  # The installer links files, so the owner's name sits behind a symlink.
  if [ "$mode" = bad ]; then echo "How you talk to Tiago, see /Users/someoneelse/x" > "$src/SKILL.md"
  else echo "How you talk to the user" > "$src/SKILL.md"; fi
  ln -s "$src/SKILL.md" "$h/.claude/skills/demo/SKILL.md"
  cat > "$h/Library/LaunchAgents/com.example.inbox.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>Label</key><string>com.example.inbox</string>
<key>ProgramArguments</key><array><string>$ROOT/modules/inbox/bin/agent-inbox</string></array>
<key>KeepAlive</key><true/>
</dict></plist>
EOF
  cp "$h/Library/LaunchAgents/com.example.inbox.plist" "$h/Library/LaunchAgents/com.tjdsneto.agent-inbox.plist"
  [ "$mode" = good ] && rm "$h/Library/LaunchAgents/com.tjdsneto.agent-inbox.plist"
  local runs=1 exitc='(never exited)' serve='No serve config' enabled=true
  if [ "$mode" = bad ]; then runs=9; exitc=1; serve='https://node.example.ts.net:8444 proxy http://127.0.0.1:8797'; enabled=false; fi
  printf '#!/bin/sh\n[ "$1" = print ] || exit 0\nprintf "\\tstate = not running\\n\\truns = %s\\n\\tlast exit code = %s\\n"\n' "$runs" "$exitc" > "$stub/launchctl"
  printf '#!/bin/sh\necho "%s"\n' "$serve" > "$stub/tailscale"
  printf '#!/bin/sh\necho %s\n' "'[{\"id\":\"agent-registry@agent-registry\",\"enabled\":$enabled,\"readFromFolder\":\"$ROOT/modules/registry/plugin\"}]'" > "$stub/claude"
  printf '#!/bin/sh\necho Active\necho "claude · abc · idle · /tmp"\n' > "$stub/agt"
  chmod +x "$stub"/*
}

run_check() {  # run_check <home>
  env -i HOME="$1" PATH="$1/stub:/usr/bin:/bin:/usr/sbin:/sbin" TMPDIR="${TMPDIR:-/tmp}" \
    bash "$CHECK" --root "$ROOT" 2>&1 || true
}
has() { grep -qE "^$1 +$2 " <<< "$3" || fail "expected $1 $2 in:"$'\n'"$3"; }

make_home "$T/bad" bad
out="$(run_check "$T/bad")"
has FAIL I1 "$out"; has FAIL I2 "$out"; has FAIL I4 "$out"
has FAIL S1 "$out"; has FAIL S3 "$out"; has FAIL H1 "$out"
grep -q 'com.example.inbox respawning: runs=9 last exit=1' <<< "$out" || fail "S1 text: $out"

make_home "$T/good" good
out="$(run_check "$T/good")"
has PASS I1 "$out"; has PASS I2 "$out"; has PASS I4 "$out"
has PASS S3 "$out"; has PASS H1 "$out"; has INFO R1 "$out"
grep -qE '^FAIL S1 ' <<< "$out" && fail "S1 failed on a healthy agent: $out"
grep -q '1 claude rows' <<< "$out" || fail "R1 count: $out"

# L1: an early stop passes only when its last line names what to install.
l1() {  # l1 <last line> → the L1 row
  printf 'linked x\n%s\n' "$1" > "$T/install.log"
  env -i HOME="$T/good" PATH="$T/good/stub:/usr/bin:/bin" TMPDIR="${TMPDIR:-/tmp}" \
    bash "$CHECK" --offline --root "$ROOT" --log "$T/install.log" 2>&1 | grep -E '^[A-Z]+ +L1 ' || true
}
l1 'agent-tools install complete. Try: agt help' | grep -q '^PASS' || fail "L1 complete"
l1 'manifest: needs Python 3.11+ (tomllib); try: brew install python' | grep -q '^PASS' || fail "L1 named stop"
l1 'Logged out.' | grep -q '^FAIL' || fail "L1 tailscale stop"
echo "OK test_second_mac_check"
