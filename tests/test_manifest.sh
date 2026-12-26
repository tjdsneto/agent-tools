#!/usr/bin/env bash
# manifest.toml must match skills/, agt/agt and the README; each kind of drift must fail the check.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

"$ROOT/scripts/manifest" check || { echo "FAIL manifest check"; exit 1; }
"$ROOT/scripts/manifest" readme --check || { echo "FAIL README tables stale"; exit 1; }

COPY="$(mktemp -d)"
trap 'rm -rf "$COPY"' EXIT
fresh() {
  rm -rf "${COPY:?}"/*
  cp -R "$ROOT/manifest.toml" "$ROOT/README.md" "$ROOT/scripts" "$ROOT/lib" "$ROOT/skills" "$ROOT/agt" "$ROOT/shims" "$COPY/"
}
must_fail() {
  local what="$1"; shift
  if "$@" 2>/dev/null; then echo "FAIL drift not caught: $what"; exit 1; fi
}

# The copy itself must pass, or every must_fail below passes for the wrong reason.
fresh; "$COPY/scripts/manifest" check || { echo "FAIL fresh copy fails the check"; exit 1; }

fresh; mkdir "$COPY/skills/new-skill"; touch "$COPY/skills/new-skill/SKILL.md"
must_fail "top-level skill folder outside a family" "$COPY/scripts/manifest" check

fresh; mkdir "$COPY/skills/meta/new-skill"; touch "$COPY/skills/meta/new-skill/SKILL.md"
must_fail "skill folder missing from the manifest" "$COPY/scripts/manifest" check

fresh; rm -rf "${COPY:?}/skills/session/end-session"
must_fail "manifest skill with no folder" "$COPY/scripts/manifest" check

fresh; sed -i '' '/^\[skill\.end-session\]$/,/^$/s/family = "session"/family = "meta"/' "$COPY/manifest.toml"
must_fail "manifest skill family mismatch" "$COPY/scripts/manifest" check

fresh; sed -i '' 's/^  say)$/  speak)/' "$COPY/agt/agt"
must_fail "agt command not in the manifest" "$COPY/scripts/manifest" check

fresh; sed -i '' 's/^  agt glue scan/  agt glu scan/' "$COPY/agt/agt"
must_fail "agt command missing from agt help" "$COPY/scripts/manifest" check

fresh; rm "$COPY/shims/park"
must_fail "bare cli name with no shim" "$COPY/scripts/manifest" check

fresh; sed -i '' 's/^cli = \["agt browser"\]$/cli = ["agt browser", "browser-harness"]/' "$COPY/manifest.toml"
grep -q '"browser-harness"\]$' "$COPY/manifest.toml" || { echo "FAIL test setup: browser cli not edited"; exit 1; }
"$COPY/scripts/manifest" check || { echo "FAIL cli shim name with a shims/ file rejected"; exit 1; }

fresh; sed -i '' 's/^cli = \["agt browser"\]$/cli = ["agt browser", "no-such-shim"]/' "$COPY/manifest.toml"
must_fail "cli shim name with no shims/ file" "$COPY/scripts/manifest" check

fresh; sed -i '' 's|^legacy_skill_roots = .*|legacy_skill_roots = "~/.cursor/skills-cursor"|' "$COPY/manifest.toml"
grep -q '^legacy_skill_roots = "' "$COPY/manifest.toml" || { echo "FAIL test setup: legacy_skill_roots not edited"; exit 1; }
must_fail "legacy_skill_roots that is not a list" "$COPY/scripts/manifest" check

fresh; sed -i '' 's/^user_sources = false$/user_sources = "no"/' "$COPY/manifest.toml"
grep -q '^user_sources = "no"' "$COPY/manifest.toml" || { echo "FAIL test setup: user_sources not edited"; exit 1; }
must_fail "user_sources that is not a boolean" "$COPY/scripts/manifest" check

# How a harness names a skill, and the prefix agent-tools' own skills take (agt skills).
fresh; sed -i '' 's/^skill_name = "folder"\(.*\)$/skill_name = "folders"\1/' "$COPY/manifest.toml"
grep -q '^skill_name = "folders"' "$COPY/manifest.toml" || { echo "FAIL test setup: skill_name not edited"; exit 1; }
must_fail "skill_name that is neither folder nor frontmatter" "$COPY/scripts/manifest" check
fresh; sed -i '' 's/^prefix_separator = "-"\(.*\)$/prefix_separator = "\/"\1/' "$COPY/manifest.toml"
grep -q '^prefix_separator = "/"' "$COPY/manifest.toml" || { echo "FAIL test setup: prefix_separator not edited"; exit 1; }
must_fail "prefix_separator that is neither : nor -" "$COPY/scripts/manifest" check
fresh; sed -i '' 's/^prefix = "agt"\(.*\)$/prefix = "Agt Tools"\1/' "$COPY/manifest.toml"
grep -q '^prefix = "Agt Tools"' "$COPY/manifest.toml" || { echo "FAIL test setup: [skills] prefix not edited"; exit 1; }
must_fail "an invalid [skills] prefix" "$COPY/scripts/manifest" check

# The owner's choices live in the user config; the catalog rejects them coming back.
fresh; printf '\n[enabled]\nharnesses = ["claude"]\n' >> "$COPY/manifest.toml"
must_fail "an [enabled] table in the manifest" "$COPY/scripts/manifest" check
fresh; sed -i '' 's|^instruction = "~/.claude/CLAUDE.md"$|&\ninstruction_source = "claude/CLAUDE.md"|' "$COPY/manifest.toml"
grep -q '^instruction_source = ' "$COPY/manifest.toml" || { echo "FAIL test setup: instruction_source not added"; exit 1; }
must_fail "instruction_source in the manifest" "$COPY/scripts/manifest" check
fresh; sed -i '' 's|^skill_root = "~/.cursor/skills"$|&\npersonal_skill_root = "~/.cursor/skills-cursor"|' "$COPY/manifest.toml"
grep -q '^personal_skill_root = ' "$COPY/manifest.toml" || { echo "FAIL test setup: personal_skill_root not added"; exit 1; }
must_fail "personal_skill_root in the manifest" "$COPY/scripts/manifest" check

fresh; sed -i '' 's/Reads text or a file aloud/Reads text aloud/' "$COPY/README.md"
must_fail "README edited by hand" "$COPY/scripts/manifest" readme --check

export XDG_CONFIG_HOME="$COPY/config"
mkdir -p "$XDG_CONFIG_HOME/agent-tools"
CONFIG="$XDG_CONFIG_HOME/agent-tools/config.toml"
for invalid in '7' '"cursor"' '[["cursor"]]'; do
  printf 'harnesses = %s\n' "$invalid" > "$CONFIG"
  for subcommand in harnesses; do
    status=0
    output=$("$ROOT/scripts/manifest" "$subcommand" 2>&1) || status=$?
    if [[ "$status" != 1 || "$output" != "manifest: harnesses: expected an array of harness names" ]]; then
      echo "FAIL manifest $subcommand with harnesses = $invalid (exit $status): $output"
      exit 1
    fi
  done
done

check_invalid_override() {
  local override="$1" diagnostic="$2" status output
  printf 'harnesses = ["cursor"]\n%b\n' "$override" > "$CONFIG"
  for subcommand in harnesses; do
    local args=("$subcommand")
    if [[ "$subcommand" == harnesses ]]; then args+=(--json); fi
    status=0
    output=$("$ROOT/scripts/manifest" "${args[@]}" 2>&1) || status=$?
    if [[ "$status" != 1 || "$output" != "manifest: $diagnostic" ]]; then
      echo "FAIL manifest $subcommand with $override (exit $status): $output"
      exit 1
    fi
  done
  # Whatever stops the manifest commands, `config check` must reject too.
  status=0
  output=$("$ROOT/scripts/manifest" config check 2>&1) || status=$?
  if [[ "$status" != 1 || "$output" != *"error: $diagnostic"* ]]; then
    echo "FAIL manifest config check with $override (exit $status): $output"
    exit 1
  fi
}

check_invalid_override 'harness = 7' '[harness]: expected a table'
check_invalid_override '[harness]\ncursor = 7' '[harness.cursor]: expected a table'
check_invalid_override '[harness.cursor]\nskill_root = 7' '[harness.cursor].skill_root: expected a nonempty path string'
check_invalid_override '[harness.cursor]\nskill_root = " "' '[harness.cursor].skill_root: expected a nonempty path string'
check_invalid_override '[harness.cursor]\nskill_root = "~nonexistent_agt_review_user/skills"' \
  '[harness.cursor].skill_root: cannot expand ~ in ~nonexistent_agt_review_user/skills'
check_invalid_override '[harness.cursor]\nskill_root = "relative/skills"' \
  '[harness.cursor].skill_root: expected an absolute path or one starting with ~'

printf 'harnesses = ["cursor"]\n[harness.cursor]\nskill_root = "~/moved-skills"\n' > "$CONFIG"
"$ROOT/scripts/manifest" config check || { echo "FAIL manifest config check rejected a ~/ skill root"; exit 1; }

printf 'harnesses = ["cursor", "unknown-harness"]\n' > "$CONFIG"
"$ROOT/scripts/manifest" harnesses --json | python3 -c \
  'import json, sys; assert json.load(sys.stdin)["enabled"] == ["cursor"]'

# A bad [instructions] entry must not cost the hook installers their harness list.
printf 'harnesses = ["cursor"]\ninstructions = "not-a-table"\n' > "$CONFIG"
[ "$("$ROOT/scripts/manifest" harnesses --tsv | cut -f1)" = cursor ] \
  || { echo "FAIL harnesses --tsv broke on a bad [instructions]"; exit 1; }

echo "OK test_manifest"
