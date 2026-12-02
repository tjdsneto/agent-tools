# Harness, provider, and model

> **Scope:** vocabulary — governs registry rows, inbox hold, and `agt budget` keys.

Three different things. Do not collapse them into one name on a session row.

| Term | Means | Examples | Where it lives |
|---|---|---|---|
| **Harness** | The agent runtime: hooks, session id, wake/resume, transcripts | `claude`, `codex`, `cursor`, `agy`, `dsh` | `agent_type` |
| **Provider** | The billing / rate-limit account budget and inbox hold read | `anthropic`, `deepseek`, `openai`, `cursor-plan`, `google` | `provider` |
| **Model** | The concrete model id the session runs | `claude-fable-…`, `deepseek-flash[1m]` | `model` |

`agent_type` stays the harness for compatibility. `provider` is optional on register / ensure / heartbeat / ping / update. When it is missing, the export and board resolve today's implied mapping:

- `claude` → `anthropic`
- `codex` → `openai`
- `cursor` → `cursor-plan`
- `agy` → `google`
- `dsh` → `deepseek`

A launch recipe such as Ana's `engines.deepseek` → `claude-deepseek` sets both: harness `claude`, provider `deepseek`. Hooks may set provider from `AGENT_REGISTRY_PROVIDER`, or for Claude from `ANTHROPIC_BASE_URL` containing `deepseek`, without inventing a `claude-deepseek` harness name. Antigravity hooks live in `~/.gemini/config/hooks.json` (host `agy`); dsh uses a Cordis plugin (`plugin/dsh/`), not hooks.json.

Presence, wake, and transcripts still key on the harness. The board icon stays the harness mark; the tooltip / list line may show `provider:…` when it differs from the default for that harness. Wake for `agy` resumes with `agy --conversation <id> --print <message>` (no inbound nudge). Wake for `dsh` resumes with `dsh --profile headless --session-id <id> <message>` (no inbound nudge; Cordis plugin owns presence).

Inbox reach / hold keys on **provider**: Anthropic windows via `claude-budget`, DeepSeek prepaid via `agt budget available --engine deepseek`, OpenAI session limits from the registry resolve payload. A Claude harness on DeepSeek credit must not be held by Anthropic windows.

Verified against `models.resolve_provider`, `ops.register` / `lifecycle.ensure`, `plugin/scripts/registry-hook`, and `agent_inbox.reach` on 2026-12-01.
