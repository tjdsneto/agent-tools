#!/usr/bin/env bash
# Every fixture in cases.tsv through every harness entry point, each in its own input shape:
# `check`, Claude Code (`claude`), Antigravity (`agy`), and DeepSeek Harness (dsh/index.js).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
MOD="$(cd "$HERE/.." && pwd)"
ROOT="$(cd "$MOD/../.." && pwd)"
GUARD="$MOD/bin/secret-guard"
fail=0
bad() { echo "FAIL $*"; fail=1; }

claude_json() { jq -cn --arg c "$1" '{tool_name: "Bash", tool_input: {command: $c}}'; }
agy_json() { jq -cn --arg c "$1" '{toolCall: {name: "run_command", args: {CommandLine: $c}}}'; }

n=0
while IFS=$'\t' read -r expect cmd; do
  case "$expect" in ''|\#*) continue ;; esac
  n=$((n + 1))

  if out="$("$GUARD" check "$cmd")"; then got=allow; else got=deny; fi
  [ "$got" = "$expect" ] || bad "check $expect: $cmd (got $got: $out)"

  out="$(claude_json "$cmd" | "$GUARD" claude)"
  got="$(printf '%s' "$out" | jq -r '.hookSpecificOutput.permissionDecision // "allow"')"
  [ "${got:-allow}" = "$expect" ] || bad "claude $expect: $cmd (got $out)"
  if [ "$expect" = deny ]; then
    [ "$(printf '%s' "$out" | jq -r '.hookSpecificOutput.hookEventName')" = PreToolUse ] || bad "claude event name: $out"
  fi

  out="$(agy_json "$cmd" | "$GUARD" agy)"
  got="$(printf '%s' "$out" | jq -r '.decision // "allow"')"
  [ "${got:-allow}" = "$expect" ] || bad "agy $expect: $cmd (got $out)"
  if [ "$expect" = deny ]; then
    printf '%s' "$out" | jq -e '.reason | test("secret file")' >/dev/null || bad "agy reason: $out"
  fi
done < "$HERE/cases.tsv"
[ "$n" -ge 7 ] || bad "only $n fixtures read"

# Hook modes fail open and always exit 0.
[ -z "$(printf 'not json' | "$GUARD" claude)" ] || bad "claude: malformed payload printed something"
[ -z "$(printf '' | "$GUARD" claude)" ] || bad "claude: empty payload printed something"
[ -z "$(jq -cn '{toolCall: {name: "read_file", args: {CommandLine: "cat .env"}}}' | "$GUARD" agy)" ] \
  || bad "agy: a non-shell tool was checked"
NOJQ="$(mktemp -d)"
trap 'rm -rf "$NOJQ"' EXIT
for tool in bash cat grep awk; do ln -s "$(command -v "$tool")" "$NOJQ/$tool"; done
set +e
out="$(claude_json 'cat .env' | PATH="$NOJQ" "$GUARD" claude 2>"$NOJQ/err")"
code=$?
set -e
[ "$code" -eq 0 ] && [ -z "$out" ] || bad "no jq: exit $code, output '$out' (want 0 and allow)"
grep -q 'jq is not on PATH' "$NOJQ/err" || bad "no jq: no warning on stderr"

set +e
"$GUARD" nonsense </dev/null >/dev/null 2>&1
code=$?
set -e
[ "$code" -eq 1 ] || bad "unknown mode exit $code (want 1)"

# agt dispatches to the module.
out="$(claude_json 'cat .env' | "$ROOT/agt/agt" secret-guard claude | jq -r '.hookSpecificOutput.permissionDecision')"
[ "$out" = deny ] || bad "agt secret-guard claude: $out"

node "$HERE/test_dsh_plugin.mjs" || fail=1

[ "$fail" -eq 0 ] || exit 1
echo "OK test_secret_guard ($n cases x check, claude, agy; dsh above)"
