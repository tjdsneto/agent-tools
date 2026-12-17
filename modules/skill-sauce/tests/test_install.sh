#!/usr/bin/env bash
# modules/skill-sauce/install against a temp HOME: both Skill hooks wired once, the earlier
# hook name replaced, other hooks kept, a second run changes nothing, the home never created.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
MOD="$(cd "$HERE/.." && pwd)"
HOOK="$MOD/bin/skill-sauce"
T="$(mktemp -d)"
trap 'rm -rf "$T"' EXIT
fail=0
bad() { echo "FAIL $*"; fail=1; }

export HOME="$T/home"
unset XDG_CONFIG_HOME AGT_SKILL_SAUCE_HOME
mkdir -p "$HOME/.claude"
cat > "$HOME/.claude/settings.json" <<'JSON'
{
  "hooks": {
    "PreToolUse": [
      {"matcher": "Skill", "hooks": [{"type": "command", "command": "/old/setup/ai/claude/scripts/skill-extra-sauce-hook pre", "timeout": 10}]},
      {"matcher": "Bash", "hooks": [{"type": "command", "command": "/elsewhere/bash-audit"}]}
    ],
    "PostToolUse": [
      {"matcher": "Skill", "hooks": [
        {"type": "command", "command": "/old/setup/ai/claude/scripts/skill-extra-sauce-hook post", "timeout": 10},
        {"type": "command", "command": "/elsewhere/skill-logger"}
      ]}
    ]
  }
}
JSON

"$MOD/install" > "$T/out1" 2>&1
cp "$HOME/.claude/settings.json" "$T/settings1"
"$MOD/install" > "$T/out2" 2>&1
cmp -s "$T/settings1" "$HOME/.claude/settings.json" || bad "second install changed settings.json"

S="$HOME/.claude/settings.json"
all="$(jq -r '[.hooks[][].hooks[].command] | join("\n")' "$S")"
grep -q 'skill-extra-sauce-hook' <<<"$all" && bad "earlier hook name still wired"
grep -qx '/elsewhere/bash-audit' <<<"$all" || bad "other PreToolUse hook lost"
grep -qx '/elsewhere/skill-logger' <<<"$all" || bad "other PostToolUse hook in the same group lost"
for phase in pre post; do
  event=PreToolUse; [ "$phase" = post ] && event=PostToolUse
  got="$(jq -r --arg e "$event" '[.hooks[$e][] | select(.matcher == "Skill") | .hooks[].command | select(test("skill-sauce"))] | join(",")' "$S")"
  [ "$got" = "$HOOK $phase" ] || bad "$event command is '$got'"
done
[ ! -e "$HOME/.config/agent-tools/skill-sauce" ] || bad "install created the sauce home"
grep -q 'no sauce home at' "$T/out1" || bad "install did not say where the home goes"

[ "$fail" -eq 0 ] || { cat "$T/out1"; exit 1; }
echo "OK test_install (skill-sauce: claude)"
