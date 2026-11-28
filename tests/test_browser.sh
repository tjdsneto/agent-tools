#!/usr/bin/env bash
# The browser-harness shim reaches modules/browser's venv through a symlink, and says how to build a missing venv.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

COPY="$(mktemp -d)"
trap 'rm -rf "$COPY"' EXIT
mkdir -p "$COPY/repo/modules/browser" "$COPY/bin"
cp -R "$ROOT/agt" "$ROOT/shims" "$COPY/repo/"
cp -R "$ROOT/modules/browser/bin" "$ROOT/modules/browser/requirements.txt" "$COPY/repo/modules/browser/"
ln -s "$COPY/repo/shims/browser-harness" "$COPY/bin/browser-harness"

set +e
err="$(PATH="$COPY/bin:/usr/bin:/bin" browser-harness --help 2>&1 >/dev/null)"
code=$?
set -e
[[ "$code" -eq 127 ]] || { echo "FAIL missing venv exit: $code"; exit 1; }
[[ "$err" == *"no virtualenv at $COPY/repo/modules/browser/.venv"* ]] || { echo "FAIL missing venv message: $err"; exit 1; }

mkdir -p "$COPY/repo/modules/browser/.venv/bin"
cat > "$COPY/repo/modules/browser/.venv/bin/browser-harness" <<'EOF'
#!/usr/bin/env bash
echo "fake-harness:$*"
exit 5
EOF
chmod +x "$COPY/repo/modules/browser/.venv/bin/browser-harness"

set +e
out="$(PATH="$COPY/bin:/usr/bin:/bin" browser-harness --doctor x)"
code=$?
set -e
[[ "$out" == "fake-harness:--doctor x" ]] || { echo "FAIL shim args: $out"; exit 1; }
[[ "$code" -eq 5 ]] || { echo "FAIL shim exit code: $code"; exit 1; }

echo "OK test_browser"
