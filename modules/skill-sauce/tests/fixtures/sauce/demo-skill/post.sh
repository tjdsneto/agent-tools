#!/usr/bin/env bash
# Fixture: record what a post script receives, stdin included.
printf '%s|%s|%s|%s\n' "$SKILL" "$SKILL_RAW" "$SKILL_ARGS" "$SKILL_PHASE" > "$SAUCE_TEST_OUT/post.env"
cat > "$SAUCE_TEST_OUT/post.stdin"
echo "stdout from a sauce script must not reach the hook output"
