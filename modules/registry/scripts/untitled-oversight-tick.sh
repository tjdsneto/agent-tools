#!/usr/bin/env bash
# Cursor-independent Live untitled sweep. launchd StartInterval owns the cadence;
# do not run this as a Cursor Shell background loop (those get aborted).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/../../.." && pwd)"
STATE_DIR="${UNTITLED_OVERSIGHT_STATE:-$HOME/.local/share/agent-registry/untitled-oversight}"
LOG="${UNTITLED_OVERSIGHT_LOG:-$STATE_DIR/tick.log}"
LAST_IDS="$STATE_DIR/last-untitled-ids"
LIVE_URL="${UNTITLED_OVERSIGHT_LIVE_URL:-http://127.0.0.1:8765/api/live}"
mkdir -p "$STATE_DIR"
touch "$LOG"

ts="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
tmp="$(mktemp)"
trap 'rm -f "$tmp"' EXIT

if ! curl -sS -m 15 "$LIVE_URL" -o "$tmp"; then
  echo "$ts live=unreachable untitled=? detail=curl_failed" | tee -a "$LOG"
  exit 0
fi
if [[ ! -s "$tmp" ]]; then
  echo "$ts live=unreachable untitled=? detail=empty_body" | tee -a "$LOG"
  exit 0
fi

parsed="$(python3 - "$tmp" <<'PY'
import json, sys
path = sys.argv[1]
try:
    with open(path, encoding="utf-8") as fh:
        d = json.load(fh)
except (OSError, json.JSONDecodeError):
    print("0\t-1\t\tbad_json")
    raise SystemExit(0)

rows = []
if isinstance(d, dict):
    for k in ("active", "stale", "attention"):
        for r in d.get(k) or []:
            if isinstance(r, dict):
                rows.append({**r, "_bucket": k})
elif isinstance(d, list):
    rows = [{**r, "_bucket": "?"} for r in d if isinstance(r, dict)]

def title(r):
    return (r.get("title") or "").strip()

untitled = [
    r for r in rows
    if not title(r) or title(r).lower() in ("untitled", "(untitled)")
]
ids = ",".join(
    sorted(r.get("session_id") or "" for r in untitled if r.get("session_id"))
)
details = []
for r in untitled[:12]:
    details.append(
        f"{r.get('_bucket')}|{r.get('agent_type')}|{r.get('session_id')}|"
        f"{r.get('directory')}|{r.get('provider')}"
    )
# tabs so empty ids/detail still parse with read
print(f"{len(rows)}\t{len(untitled)}\t{ids}\t{'; '.join(details)}")
PY
)"
IFS=$'\t' read -r live_count untitled_count untitled_ids untitled_detail <<<"$parsed"

echo "$ts live=$live_count untitled=$untitled_count ids=$untitled_ids" | tee -a "$LOG"

if [[ "$untitled_count" -le 0 ]]; then
  printf '' >"$LAST_IDS"
  exit 0
fi

prev=""
[[ -f "$LAST_IDS" ]] && prev="$(cat "$LAST_IDS")"
if [[ "$untitled_ids" == "$prev" ]]; then
  exit 0
fi

printf '%s' "$untitled_ids" >"$LAST_IDS"
echo "$ts notify detail=$untitled_detail" >>"$LOG"

if command -v agt >/dev/null 2>&1; then
  COUNT="$untitled_count" LIVE="$live_count" DETAIL="$untitled_detail" ROOT="$ROOT" \
    python3 - <<'PY' || true
import json, os, subprocess
body = {
    "title": f"Live board untitled: {os.environ['COUNT']}",
    "summary": f"live={os.environ['LIVE']} untitled={os.environ['COUNT']}",
    "detail": os.environ.get("DETAIL", ""),
}
subprocess.run(
    [
        "agt",
        "inbox",
        "post",
        "--script",
        "untitled-oversight",
        "--cwd",
        os.environ["ROOT"],
    ],
    input=json.dumps(body).encode(),
    check=False,
)
PY
fi
