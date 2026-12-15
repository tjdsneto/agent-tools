#!/usr/bin/env bash
# modules/secret-guard/install against a temp HOME: each harness gets the guard, other hooks stay,
# and a second run changes nothing. A fake `agy` records the plugin install.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
MOD="$(cd "$HERE/.." && pwd)"
GUARD="$MOD/bin/secret-guard"
T="$(mktemp -d)"
trap 'rm -rf "$T"' EXIT
fail=0
bad() { echo "FAIL $*"; fail=1; }

export HOME="$T/home"
unset XDG_CONFIG_HOME
mkdir -p "$HOME/.claude" "$HOME/.dsh/profiles/tui" "$HOME/.dsh/profiles/headless" "$T/bin"

cat > "$HOME/.claude/settings.json" <<'JSON'
{
  "model": "opus",
  "hooks": {
    "UserPromptSubmit": [
      {"hooks": [{"type": "command", "command": "date", "timeout": 5}]}
    ],
    "PreToolUse": [
      {"matcher": "Skill", "hooks": [{"type": "command", "command": "/elsewhere/other-skill-hook pre"}]},
      {"matcher": "Bash", "hooks": [
        {"type": "command", "command": "/old/setup/ai/claude/scripts/secret-leak-guard-hook", "timeout": 5},
        {"type": "command", "command": "/elsewhere/bash-audit"}
      ]}
    ]
  }
}
JSON
cat > "$HOME/.dsh/profiles/tui/cordis.patch.yml" <<'YAML'
- disable:
    - some-stock-plugin

# agent-registry Cordis plugin (managed by modules/registry/plugin/install)
- insert:
    - id: agent-registry
      name: '/repo/modules/registry/plugin/dsh/index.js'
YAML

cat > "$T/bin/agy" <<'SH'
#!/usr/bin/env bash
# Fake agy: `plugin install <dir>` copies the plugin where agy keeps it.
echo "$*" >> "$HOME/agy.log"
if [ "$1 $2" = "plugin install" ]; then
  dest="$HOME/.gemini/config/plugins/$(basename "$3")"
  rm -rf "$dest"; mkdir -p "$(dirname "$dest")"; cp -R "$3" "$dest"
fi
SH
chmod +x "$T/bin/agy"
export PATH="$T/bin:$PATH"

"$MOD/install" > "$T/out1"
cp "$HOME/.claude/settings.json" "$T/settings1"
cp "$HOME/.dsh/profiles/tui/cordis.patch.yml" "$T/tui1"
"$MOD/install" > "$T/out2"
cmp -s "$T/settings1" "$HOME/.claude/settings.json" || bad "claude: second install changed settings.json"
cmp -s "$T/tui1" "$HOME/.dsh/profiles/tui/cordis.patch.yml" || bad "dsh: second install changed the tui patch"

S="$HOME/.claude/settings.json"
[ "$(jq -r .model "$S")" = opus ] || bad "claude: other settings key lost"
[ "$(jq -r '.hooks.UserPromptSubmit[0].hooks[0].command' "$S")" = date ] || bad "claude: UserPromptSubmit hook lost"
jq -e '[.hooks.PreToolUse[].hooks[].command] | index("/elsewhere/other-skill-hook pre")' "$S" >/dev/null \
  || bad "claude: other PreToolUse hook lost"
jq -e '[.hooks.PreToolUse[].hooks[].command] | index("/elsewhere/bash-audit")' "$S" >/dev/null \
  || bad "claude: other Bash hook in the same group lost"
jq -e '[.hooks.PreToolUse[].hooks[].command | select(test("secret-leak-guard-hook"))] | length == 0' "$S" >/dev/null \
  || bad "claude: earlier guard name still wired"
cmd="$(jq -r '[.hooks.PreToolUse[] | select(.matcher == "Bash") | .hooks[].command | select(test("secret-guard"))] | if length == 1 then .[0] else "count=\(length)" end' "$S")"
[ "$cmd" = "$GUARD claude" ] || bad "claude: guard command is '$cmd'"
out="$(jq -cn '{tool_name: "Bash", tool_input: {command: "cat .env"}}' | bash -c "$cmd")"
[ "$(printf '%s' "$out" | jq -r .hookSpecificOutput.permissionDecision)" = deny ] || bad "claude: wired command did not deny"

P="$HOME/.dsh/profiles/tui/cordis.patch.yml"
grep -q 'some-stock-plugin' "$P" || bad "dsh: other patch entry lost"
[ "$(grep -c 'id: agent-registry' "$P")" -eq 1 ] || bad "dsh: registry insert lost or doubled"
[ "$(grep -c 'id: secret-guard' "$P")" -eq 1 ] || bad "dsh: guard insert missing or doubled"
grep -qF "name: '$MOD/dsh/index.js'" "$P" || bad "dsh: insert does not name the entry file"
grep -q 'id: secret-guard' "$HOME/.dsh/profiles/headless/cordis.patch.yml" || bad "dsh: headless profile not wired"
[ ! -e "$HOME/.dsh/profiles/web" ] || bad "dsh: created a profile that did not exist"

A="$HOME/.gemini/config/plugins/secret-guard"
[ "$(grep -c 'plugin install' "$HOME/agy.log")" -eq 2 ] || bad "agy: plugin install not called once per run"
acmd="$(jq -r '."secret-guard".PreToolUse[0].hooks[0].command' "$A/hooks.json")"
[ "$acmd" = "$GUARD agy" ] || bad "agy: plugin command is '$acmd'"
[ "$(jq -r '."secret-guard".PreToolUse[0].matcher' "$A/hooks.json")" = run_command ] || bad "agy: matcher"
out="$(jq -cn '{toolCall: {name: "run_command", args: {CommandLine: "grep KEY .env"}}}' | bash -c "$acmd")"
[ "$(printf '%s' "$out" | jq -r .decision)" = deny ] || bad "agy: wired command did not deny"
grep -q '__BIN__' "$MOD/antigravity/hooks.json" || bad "agy: the source plugin was rendered in place"
REAL_AGY="$(PATH="${PATH#"$T/bin:"}" command -v agy || true)"
if [ -n "$REAL_AGY" ]; then
  "$REAL_AGY" plugin validate "$A" --strict >/dev/null || bad "agy: the installed copy does not validate"
fi

[ "$fail" -eq 0 ] || { cat "$T/out1"; exit 1; }
echo "OK test_install (secret-guard: claude, dsh, agy${REAL_AGY:+ + agy validate})"
