#!/usr/bin/env bash
# Regenerate inventory + functional groups + review.html under out/.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"
mkdir -p out
python3 inventory.py
python3 classify.py
python3 build.py
echo "Open: $ROOT/out/review.html"
echo "Serve (optional): python3 -m http.server --directory out 8765"
echo "Then visit http://127.0.0.1:8765/review.html"
