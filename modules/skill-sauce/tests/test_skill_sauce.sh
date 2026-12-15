#!/usr/bin/env bash
# skill-sauce against a copy of tests/fixtures/sauce: pre and post output for a skill with sauce
# and one without, script sauce, legacy aliases, prefixed names, and the home-folder lookup.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
MOD="$(cd "$HERE/.." && pwd)"
ROOT="$(cd "$MOD/../.." && pwd)"
HOOK="$MOD/bin/skill-sauce"
T="$(mktemp -d)"
trap 'rm -rf "$T"' EXIT
fail=0
bad() { echo "FAIL $*"; fail=1; }

cp -R "$HERE/fixtures/sauce" "$T/sauce"
mkdir -p "$T/out" "$T/home"
export AGT_SKILL_SAUCE_HOME="$T/sauce" SAUCE_TEST_OUT="$T/out" HOME="$T/home"
unset XDG_CONFIG_HOME

payload() { jq -cn --arg s "$1" --arg a "${2:-}" '{tool_name: "Skill", tool_input: {skill: $s, args: $a}}'; }
field() { jq -r "$1" <<<"$2"; }

# A skill with sauce: pre injects the pre prompt and runs pre.sh.
out="$(payload demo-skill 42 | "$HOOK" pre)"
[ "$(field .hookSpecificOutput.hookEventName "$out")" = PreToolUse ] || bad "pre event: $out"
[ "$(field .hookSpecificOutput.additionalContext "$out")" = "Before demo-skill loads (args: 42): read this framing first." ] \
  || bad "pre prompt: $out"
[ "$(cat "$T/out/pre.env" 2>/dev/null)" = "demo-skill|demo-skill|42|pre" ] || bad "pre.sh env: $(cat "$T/out/pre.env" 2>/dev/null)"
[ "$(printf '%s' "$out" | wc -l | tr -d ' ')" -eq 0 ] && [ "$(printf '%s\n' "$out" | jq -s length)" -eq 1 ] \
  || bad "pre printed more than one JSON object: $out"

# ...and post injects the post prompt and runs post.sh with the hook JSON on stdin.
out="$(payload demo-skill 42 | "$HOOK" post)"
[ "$(field .hookSpecificOutput.hookEventName "$out")" = PostToolUse ] || bad "post event: $out"
[ "$(field .hookSpecificOutput.additionalContext "$out")" = "After demo-skill loaded (args: 42): also run the extra step." ] \
  || bad "post prompt: $out"
[ "$(cat "$T/out/post.env")" = "demo-skill|demo-skill|42|post" ] || bad "post.sh env: $(cat "$T/out/post.env")"
[ "$(jq -r .tool_input.skill "$T/out/post.stdin")" = demo-skill ] || bad "post.sh stdin"

# A skill without sauce: nothing on stdout, exit 0, in both phases.
for phase in pre post; do
  out="$(payload no-such-skill | "$HOOK" "$phase")"
  [ -z "$out" ] || bad "$phase without sauce printed: $out"
done
# A folder with only a pre prompt has no post sauce.
[ -z "$(payload pre-only | "$HOOK" post)" ] || bad "pre-only skill printed in post"

# A monorepo-prefixed name finds the bare folder; the prompt sees the normalized name.
rm -f "$T/out/post.env"
out="$(payload monorepo-demo-skill | "$HOOK" post)"
[ "$(field .hookSpecificOutput.additionalContext "$out")" = "After demo-skill loaded (args: ): also run the extra step." ] \
  || bad "prefixed name: $out"
[ "$(cut -d'|' -f1,2 "$T/out/post.env")" = "demo-skill|monorepo-demo-skill" ] || bad "prefixed SKILL/SKILL_RAW"
[ "$(field .hookSpecificOutput.additionalContext "$(payload monorepo:demo-skill | "$HOOK" pre)")" = \
  "Before demo-skill loads (args: ): read this framing first." ] || bad "monorepo: prefix"

# Legacy post aliases: prompt.md and sauce.sh.
out="$(payload legacy-skill | "$HOOK" post)"
[ "$(field .hookSpecificOutput.additionalContext "$out")" = "Legacy alias prompt for legacy-skill." ] || bad "prompt.md alias: $out"
[ "$(cat "$T/out/legacy.ran" 2>/dev/null)" = post ] || bad "sauce.sh alias did not run"

# Only the Skill tool counts; empty or malformed input is a no-op.
[ -z "$(jq -cn '{tool_name: "Bash", tool_input: {skill: "demo-skill"}}' | "$HOOK" pre)" ] || bad "non-Skill tool acted"
[ -z "$(printf '' | "$HOOK" pre)" ] || bad "empty input printed"
[ -z "$(printf 'not json' | "$HOOK" post)" ] || bad "malformed input printed"

# The payload log lives in the home and stops at 50 lines.
[ -s "$T/sauce/_payloads.log" ] || bad "no payload log in the home"
for _ in $(seq 60); do payload no-such-skill | "$HOOK" pre >/dev/null; done
[ "$(wc -l < "$T/sauce/_payloads.log" | tr -d ' ')" -eq 50 ] || bad "payload log not capped at 50"

# Home lookup: the env var wins; else XDG_CONFIG_HOME; else ~/.config.
[ "$("$HOOK" home)" = "$T/sauce" ] || bad "home with AGT_SKILL_SAUCE_HOME"
mkdir -p "$T/xdg/agent-tools/skill-sauce" "$T/home/.config/agent-tools"
cp -R "$T/sauce/demo-skill" "$T/xdg/agent-tools/skill-sauce/"
[ "$(env -u AGT_SKILL_SAUCE_HOME XDG_CONFIG_HOME="$T/xdg" "$HOOK" home)" = "$T/xdg/agent-tools/skill-sauce" ] \
  || bad "home from XDG_CONFIG_HOME"
out="$(payload demo-skill | env -u AGT_SKILL_SAUCE_HOME XDG_CONFIG_HOME="$T/xdg" "$HOOK" pre)"
[ "$(field .hookSpecificOutput.hookEventName "$out")" = PreToolUse ] || bad "sauce from the XDG home: $out"
ln -s "$T/sauce" "$T/home/.config/agent-tools/skill-sauce"
[ "$(env -u AGT_SKILL_SAUCE_HOME "$HOOK" home)" = "$T/home/.config/agent-tools/skill-sauce" ] || bad "default home"
out="$(payload legacy-skill | env -u AGT_SKILL_SAUCE_HOME "$HOOK" post)"
[ "$(field .hookSpecificOutput.additionalContext "$out")" = "Legacy alias prompt for legacy-skill." ] \
  || bad "sauce through a linked default home: $out"

# A missing home: hooks stay silent and do not create it; `home` names the path and the env var.
export AGT_SKILL_SAUCE_HOME="$T/missing"
[ -z "$(payload demo-skill | "$HOOK" pre)" ] || bad "missing home printed"
[ ! -e "$T/missing" ] || bad "the hook created the missing home"
set +e
err="$("$HOOK" home 2>&1 >/dev/null)"
code=$?
set -e
[ "$code" -eq 1 ] || bad "home on a missing folder exit $code (want 1)"
[[ "$err" == *"$T/missing"* && "$err" == *AGT_SKILL_SAUCE_HOME* ]] || bad "home error: $err"
[ "$(printf '%s\n' "$err" | wc -l | tr -d ' ')" -eq 1 ] || bad "home error is not one line"

# agt dispatches to the module.
[ "$(AGT_SKILL_SAUCE_HOME="$T/sauce" "$ROOT/agt/agt" skill-sauce home)" = "$T/sauce" ] || bad "agt skill-sauce home"

[ "$fail" -eq 0 ] || exit 1
echo "OK test_skill_sauce"
