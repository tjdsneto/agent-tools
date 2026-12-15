#!/usr/bin/env bash
# Fixture: record what a pre script receives.
printf '%s|%s|%s|%s\n' "$SKILL" "$SKILL_RAW" "$SKILL_ARGS" "$SKILL_PHASE" > "$SAUCE_TEST_OUT/pre.env"
echo "stdout from a sauce script must not reach the hook output"
