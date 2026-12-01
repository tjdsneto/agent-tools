# dsh registry plugin (Cordis)

DeepSeek Harness does **not** load Gemini/Claude-style `hooks.json`. Presence comes from a Cordis plugin mounted into a profile (`cordis.patch.yml` or `dsh plugin --profile <name> add …`).

## Status

Scaffold only. The registry hook binary already accepts host `dsh` (provider defaults to `deepseek`). The Cordis `apply(ctx)` that calls `agent-registry ensure|heartbeat|end` on session lifecycle events is tracked as a follow-up issue — it needs `pnpm` on PATH for `dsh plugin` and a stable session-id field from the Cordis session service.

## Intended shape

1. Package under this folder (or npm) exporting `apply(ctx)`.
2. On session create / resume: spawn `registry-hook dsh ensure` with JSON stdin `{conversationId|session_id, cwd, model}`.
3. On turn boundaries: `ping` / `heartbeat`; on dispose: `end`.
4. Overlay into `~/.dsh/profiles/tui` and `web` (and any personal profiles Tiago uses).

Until that ships, register a headless or TUI session only by wrapping launch:

```bash
AGENT_REGISTRY_PROVIDER=deepseek agt registry ensure --type dsh --session-id "$ID" --directory "$PWD"
```
