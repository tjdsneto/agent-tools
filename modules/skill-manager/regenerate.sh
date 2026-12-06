#!/usr/bin/env bash
# Regenerate inventory + functional groups + app-data.json under out/.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"
mkdir -p out
python3 inventory.py
python3 classify.py
python3 build.py
echo "Data: $ROOT/out/app-data.json"
echo "UI: build web (cd web && npm run build), then: python3 serve.py"
echo "Tailnet: https://agent-skills.home/"
