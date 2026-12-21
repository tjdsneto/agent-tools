#!/usr/bin/env bash
# Exercise the installer entry point with a temporary home and a command-only repo fixture.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
FIXTURE="$(mktemp -d)"
trap 'rm -rf "$FIXTURE"' EXIT
# The fixture PATH below has no Python 3.11; hand find-python this machine's.
AGT_PYTHON="$("$ROOT/scripts/find-python")"
export AGT_PYTHON
export HOME="$FIXTURE/home"
export XDG_CONFIG_HOME="$HOME/.config"
unset AGT_OPC_HOME
export AGENT_TOOLS_BIN_DIR="$HOME/custom bin"
export PATH="$FIXTURE/stubs:/usr/bin:/bin"
REPO="$FIXTURE/repo"
BIN="$AGENT_TOOLS_BIN_DIR"

mkdir -p "$REPO/scripts" "$REPO/modules/skills" "$BIN" "$FIXTURE/stubs"
cp -R "$ROOT/install.sh" "$ROOT/agt" "$ROOT/shims" "$REPO/"
cp -R "$ROOT/modules/opc" "$REPO/modules/"
cp "$ROOT/scripts/find-python" "$REPO/scripts/"
printf '#!/usr/bin/env bash\nprintf "unused\\n"\n' > "$REPO/scripts/manifest"
printf 'print("skills linker stub")\n' > "$REPO/modules/skills/skills.py"
for command in launchctl tailscale session-waker; do
  printf '#!/usr/bin/env bash\nexit 99\n' > "$FIXTURE/stubs/$command"
done
chmod +x "$REPO/scripts/manifest" "$FIXTURE/stubs/"*

ln -s '../../repo/agt/agt' "$BIN/agt"
printf '#!/bin/sh\necho existing\n' > "$FIXTURE/executable"
cp "$FIXTURE/executable" "$BIN/session-waker"
chmod +x "$BIN/session-waker"
ln -s "$FIXTURE/missing" "$BIN/claude-budget"
mkdir "$FIXTURE/foreign-dir"
ln -s "$FIXTURE/foreign-dir" "$BIN/session-report"
mkdir "$BIN/active-sessions"

fail() {
  echo "FAIL: $*" >&2
  cat "$FIXTURE/stderr" >&2
  exit 1
}

# The Tailscale stub succeeds so the current installer's unrelated setup can finish.
printf '#!/usr/bin/env bash\nexit 0\n' > "$FIXTURE/stubs/tailscale"
for run in first second; do
  bash "$REPO/install.sh" > "$FIXTURE/stdout" 2> "$FIXTURE/stderr" || fail "install.sh failed on $run run"
  [ "$(readlink "$BIN/agent-registry")" = "$REPO/shims/agent-registry" ] || fail "missing command on $run run"
  [ "$(readlink "$BIN/agt")" = '../../repo/agt/agt' ] || fail "matching link changed"
  [ ! -L "$BIN/session-waker" ] && [ -x "$BIN/session-waker" ] &&
    cmp -s "$FIXTURE/executable" "$BIN/session-waker" || fail "existing executable changed"
  [ "$(readlink "$BIN/claude-budget")" = "$FIXTURE/missing" ] || fail "dangling foreign link changed"
  [ "$(readlink "$BIN/session-report")" = "$FIXTURE/foreign-dir" ] &&
    [ -z "$(ls -A "$FIXTURE/foreign-dir")" ] || fail "foreign directory link changed"
  [ -d "$BIN/active-sessions" ] && [ -z "$(ls -A "$BIN/active-sessions")" ] || fail "directory modified"
  for name in session-waker claude-budget session-report active-sessions; do
    grep -F "kept existing command entry: $BIN/$name" "$FIXTURE/stderr" >/dev/null || fail "missing collision warning for $name"
  done
  grep -F 'Move it aside and rerun' "$FIXTURE/stderr" >/dev/null || fail "missing collision remedy"
  if grep -F "kept existing command entry: $BIN/agt" "$FIXTURE/stderr"; then
    fail "matching link reported as a collision"
  fi
done

echo "OK test_install_bin"
