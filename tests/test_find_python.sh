#!/usr/bin/env bash
# scripts/find-python picks the first Python 3.11+ and names the fix when there is none.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
FIND="$ROOT/scripts/find-python"
T="$(mktemp -d)"
trap 'rm -rf "$T"' EXIT
fail() { echo "FAIL $*"; exit 1; }

# fake <path> <version>: answers find-python's version probe like that interpreter would.
fake() {
  printf '#!/bin/sh\necho %s\n' "$2" > "$1"
  chmod +x "$1"
}

mkdir -p "$T/bin" "$T/old"
fake "$T/bin/python3" 3.9
fake "$T/bin/python3.12" 3.12
fake "$T/old/python3" 3.9
fake "$T/agt-python" 3.13
export AGT_HOMEBREW_PYTHON="$T/no-homebrew/python3"
unset AGT_PYTHON

# The 3.12 on PATH wins over an older python3.
got="$(PATH="$T/bin" /bin/bash "$FIND")" || fail "exit $? with python3.12 on PATH"
[ "$got" = "$T/bin/python3.12" ] || fail "picked $got, want $T/bin/python3.12"

# AGT_PYTHON comes first when it is new enough, and is passed over when it is not.
got="$(AGT_PYTHON="$T/agt-python" PATH="$T/bin" /bin/bash "$FIND")" || fail "exit $? with AGT_PYTHON"
[ "$got" = "$T/agt-python" ] || fail "picked $got, want AGT_PYTHON $T/agt-python"
got="$(AGT_PYTHON="$T/old/python3" PATH="$T/bin" /bin/bash "$FIND")" || fail "exit $? with an old AGT_PYTHON"
[ "$got" = "$T/bin/python3.12" ] || fail "picked $got past an old AGT_PYTHON, want $T/bin/python3.12"

# The Homebrew path comes before PATH.
mkdir -p "$T/brew"
fake "$T/brew/python3" 3.11
got="$(AGT_HOMEBREW_PYTHON="$T/brew/python3" PATH="$T/bin" /bin/bash "$FIND")" || fail "exit $? with Homebrew"
[ "$got" = "$T/brew/python3" ] || fail "picked $got, want Homebrew $T/brew/python3"

# Only 3.9: exit 1 with the exact message on stderr and nothing on stdout.
set +e
out="$(PATH="$T/old" /bin/bash "$FIND" 2>"$T/err")"
code=$?
set -e
[ "$code" = 1 ] || fail "exit $code with only 3.9, want 1"
[ -z "$out" ] || fail "printed '$out' with only 3.9"
[ "$(cat "$T/err")" = "agent-tools needs Python 3.11+; install it with: brew install python" ] \
  || fail "message was: $(cat "$T/err")"

echo "PASS find-python"
