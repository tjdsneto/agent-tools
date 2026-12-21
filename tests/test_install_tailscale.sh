#!/usr/bin/env bash
# Run a disposable installer copy with service commands replaced by stubs.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
fixture="$(mktemp -d)"
trap 'rm -rf "$fixture"' EXIT

AGT_PYTHON="$("$ROOT/scripts/find-python")"
export AGT_PYTHON
export HOME="$fixture/home"
export XDG_CONFIG_HOME="$HOME/.config"
unset AGT_OPC_HOME
export AGENT_TOOLS_BIN_DIR="$HOME/.local/bin"
export AGT_CHROME_BRIDGE_HOME="$HOME/.config/agent-tools/chrome-bridge"
export TAILSCALE_CALLS="$fixture/tailscale.calls"
export PATH="$fixture/bin:$PATH"
repo="$fixture/repo"
mkdir -p "$HOME" "$fixture/bin" "$repo/scripts" "$repo/modules/inbox/launchd" "$repo/modules/skills"
cp "$ROOT/install.sh" "$repo/"
cp "$ROOT/scripts/find-python" "$repo/scripts/"
printf 'print("skills linker stub")\n' > "$repo/modules/skills/skills.py"
cp -R "$ROOT/modules/opc" "$repo/modules/"
cp "$ROOT/modules/inbox/launchd/com.tjdsneto.agent-inbox.plist" "$repo/modules/inbox/launchd/"
cat > "$repo/scripts/manifest" <<'STUB'
#!/bin/bash
echo fixture-skill
STUB
cat > "$fixture/bin/launchctl" <<'STUB'
#!/bin/bash
exit 0
STUB
cat > "$fixture/bin/tailscale" <<'STUB'
#!/bin/bash
echo "$*" >> "$TAILSCALE_CALLS"
case "$*" in
  'status --json') echo '{"Self":{"DNSName":"test-node.example.ts.net."}}' ;;
  "serve --bg --yes --https=${FAIL_PORT:-unset} "*) exit 17 ;;
  serve*) ;;
  *) exit 99 ;;
esac
STUB
chmod +x "$fixture/bin/"* "$repo/scripts/manifest"

plist="$HOME/Library/LaunchAgents/com.tjdsneto.agent-inbox.plist"
assert_origins() {
  python3 - "$plist" "$@" <<'PY'
import plistlib
import sys

with open(sys.argv[1], "rb") as stream:
    env = plistlib.load(stream)["EnvironmentVariables"]
assert [env["INBOX_UI_ORIGIN"], env["INBOX_FRAME_ORIGIN"]] == sys.argv[2:], env
PY
}

assert_entry_url() {
  env -u INBOX_UI_ORIGIN PYTHONPATH="$ROOT/modules/inbox/src" python3 - "$1" <<'PYTHON'
import sys

from agent_inbox.links import entry_url

actual = entry_url("ib-example")
assert actual == sys.argv[1], actual
PYTHON
}

bash "$repo/install.sh" > "$fixture/base.log"
assert_entry_url http://127.0.0.1:8797/e/ib-example
if [ -e "$TAILSCALE_CALLS" ]; then
  echo "FAIL base install called Tailscale"
  exit 1
fi
assert_origins http://127.0.0.1:8797 http://127.0.0.1:8798

other_repo="$fixture/other-repo"
cp -R "$repo" "$other_repo"
cp "$plist" "$fixture/installed.plist"
if bash "$other_repo/install.sh" --serve-inbox > "$fixture/mismatch.log" 2>&1; then
  echo "FAIL serving accepted a different checkout"
  exit 1
fi
grep -F 'Run --serve-inbox from the checkout that installed the inbox' "$fixture/mismatch.log"
test ! -e "$TAILSCALE_CALLS"
cmp "$fixture/installed.plist" "$plist"

rc=0
FAIL_PORT=8445 bash "$repo/install.sh" --serve-inbox > "$fixture/failure.log" 2>&1 || rc=$?
test "$rc" -eq 17
grep -F 'Tailscale Serve failed on HTTPS port 8445' "$fixture/failure.log"
assert_origins http://127.0.0.1:8797 http://127.0.0.1:8798

: > "$TAILSCALE_CALLS"
bash "$repo/install.sh" --serve-inbox > "$fixture/serve.log"
cat > "$fixture/expected" <<'CALLS'
status --json
serve --bg --yes --https=8444 http://127.0.0.1:8797
serve --bg --yes --https=8445 http://127.0.0.1:8798
CALLS
diff -u "$fixture/expected" "$TAILSCALE_CALLS"
assert_origins https://test-node.example.ts.net:8444 https://test-node.example.ts.net:8445

assert_entry_url https://test-node.example.ts.net:8444/e/ib-example

bash "$repo/install.sh" > "$fixture/reinstall.log"
diff -u "$fixture/expected" "$TAILSCALE_CALLS"
assert_origins https://test-node.example.ts.net:8444 https://test-node.example.ts.net:8445
echo 'OK test_install_tailscale'
