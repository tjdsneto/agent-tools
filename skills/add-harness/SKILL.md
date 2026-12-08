---
name: add-harness
description: >-
  Checklist for adding support for a new agent harness, billing provider, or
  model family in agent-tools (and what may still need a project-local follow-up).
  Use when Tiago or a session introduces a new runtime (dsh, Antigravity, …),
  a new API/account to budget against, or a model that needs availability gating —
  or when asking "what do we update to support X?". Linked for Claude, Cursor,
  Codex, Antigravity (`agy`), and DeepSeek Harness (`dsh`).
---

# Add a harness, provider, or model

Three different things. Do not collapse them into one name. Full matrix (checked 2026-12-01): `tmp/harness-surface-matrix.md` in agent-tools (regenerate from this skill when it drifts).

| Term | Means | Examples |
|---|---|---|
| **Harness** | The agent runtime: hooks, session id, tools, wake/resume, transcripts | `claude`, `cursor`, `codex`, `agy` (Antigravity), `dsh` (DeepSeek Harness) |
| **Provider** | The billing / rate-limit account `agt budget` and inbox hold read | `anthropic`, `deepseek`, `openai`, `cursor-plan`, `google` |
| **Model** | The concrete model id the session runs | `claude-fable-…`, `deepseek-flash[1m]`, Gemini Flash |

`agent_type` = harness. `provider` = budget key (issue 0050 / `docs/specs/harness-provider.md`). A launch recipe (Ana `engines.deepseek` → `claude-deepseek`) sets **both**.

Decide which column you are adding. Most work touches one; a new product (Antigravity) often needs harness + provider.

## Easy path (do this in order)

1. **Name the three** — Write harness slug, provider slug, and one sample model id on one line.
2. **Open the matching checklist** below; every **Required** row for that column.
3. **Wire + install** — Code in agent-tools, then say what install/reload is waiting (`modules/registry/plugin/install`, Herdr reload, Ana allow-list). Do not run installs until Tiago says to.
4. **Smoke** — One live session on the board: correct `agent_type`, `provider`, model string. `agt registry list` shows it; inbox hold uses provider.
5. **Leave crumbs** — Update this skill’s “Known harnesses” if the hook shape was new; append a line to the surface matrix if a new surface appeared.

## Checklist — harness (new runtime)

| # | Surface | Where | Required |
|---|---|---|---|
| 1 | Session id | `SESSION_ENV` in `modules/registry/src/agent_registry/constants.py`; hook payload field (`session_id` / `conversationId`) | yes |
| 2 | Default provider | `DEFAULT_PROVIDERS` in `models.py` | yes |
| 3 | Registry hook host | `plugin/scripts/registry-hook` accepts `<host> ensure\|ping\|heartbeat\|end`; parse cwd / model / parent | yes |
| 4 | Hook install | Claude/Cursor/Codex via hooks/plugin; **agy = plugin** (`plugin/antigravity`, `agy plugin install`); **dsh = Cordis** (`plugin/dsh/README.md`) — all driven by `plugin/install` | yes |
| 5 | Wake | `transport.py` allow-list + resume flags — or document unsupported | yes |
| 6 | Board / Herdr mark | `cockpit/herdr/mods/cockpit-agents` `ENGINE` (+ icon under herdr-app icons) | yes |
| 7 | Inbox asker | `agt inbox ask --engine <harness>` + reach rules that key harness for alive/headless | yes |
| 8 | Tokens attach | `usage.py` if transcripts expose it | optional |
| 9 | Ana engine recipe | `ana/autopilot/config.json` `engines.<name>` argv | if unattended |
| 10 | Skills manifest | `manifest.toml` `[skill.*] engines` | if skills should list it |
| 11 | Conversation inject | SessionStart / `session-context` (agy: optional `injectSteps`) | optional |
| 12 | Tests | ensure/register fixture; provider default; hook field parse | yes |

## Checklist — provider (new billing account)

| # | Surface | Where | Required |
|---|---|---|---|
| 1 | Reader | `modules/waker/budget-usage.py` (isolated; no secrets in output) | yes |
| 2 | Native shape | Rate windows **or** prepaid — do not invent % | yes |
| 3 | `agt budget available` | Gate runnable / not | yes |
| 4 | Fixtures + tests | `tests/fixtures/budget/` | yes |
| 5 | Herdr usage strip | `cockpit-usage` column | yes |
| 6 | Inbox hold | `agent_inbox.reach` maps **provider** → reader | yes |
| 7 | Docs | README / fixture note | optional |

## Checklist — model (new family or id)

1. Availability matching (`available --model` family or provider-level flag).
2. Wrapper defaults (shim env, Antigravity `--model`, dsh Models page).
3. Ana agent `model` / `fallbacks` strings.
4. Board already shows `model`; no new harness for an id-only change.

## Known harnesses (hook shape)

| Harness | Hook system | Install target | Session id field | Default provider |
|---|---|---|---|---|
| `claude` | Claude plugin hooks | `plugin/install` → Claude settings + marketplace | `session_id` | `anthropic` (or `deepseek` via Base URL) |
| `cursor` | `~/.cursor/hooks.json` | same install | conversation id | `cursor-plan` |
| `codex` | `~/.codex/hooks.json` | same install | thread id | `openai` |
| `agy` | Antigravity plugin (root `hooks.json`) | `plugin/install` → stages `plugin/antigravity` and runs `agy plugin install` → `~/.gemini/config/plugins/agent-registry` | `conversationId` | `google` |
| `dsh` | **Cordis plugin** (not hooks.json) | `plugin/install` → `~/.dsh/profiles/{desktop,tui,web,headless}/cordis.patch.yml` (absolute **entry-file** insert, `…/plugin/dsh/index.js`; see `plugin/dsh/README.md`) | `session.id` / `session.header.id` | `deepseek` |

Wake: `agy` resumes via `transport.agy_resume_argv` → `agy --conversation <id> --print <msg>`. `dsh` resumes via `transport.dsh_resume_argv` → `dsh --profile headless --session-id <id> <msg>` (always resume-only, like `agy` / `cursor`).

### Antigravity events we use

`SessionStart` → ensure · `PreInvocation` → ping · `Stop` → heartbeat. Payload: `conversationId`, `workspacePaths[]`, optional `parentConversationId`. They live in the Antigravity plugin's root `hooks.json` as one named hook (`agent-registry`), with the absolute `registry-hook` path rendered at install time by `plugin/antigravity/build.py`; `agy plugin install` copies the plugin to `~/.gemini/config/plugins/agent-registry`. Older installs merged the same named hook into `~/.gemini/config/hooks.json`; `plugin/install` now removes only that block and keeps other named hooks.

### dsh note

Cordis lifecycle is shipped (`plugin/dsh`, events `session/created` → ensure, `user/message` → ping, `turn/end` → heartbeat, `session/disposed` → end). The overlay covers `desktop` too; `dsh --dump-config --profile desktop` refuses because the Electron app owns it, but the app applies the same user patch layer. Prefer `modules/registry/plugin/install` for the profile overlay (no pnpm). Manual `dsh plugin add` still needs `pnpm` on PATH. Without the plugin, register with:

`AGENT_REGISTRY_PROVIDER=deepseek agt registry ensure --type dsh --session-id <id> --directory <cwd>`

## Project-local follow-up

- `.ana/settings.json` autopilot `engines` allow-list
- Project `.agents/hooks.json` (agy) if hooks should be workspace-scoped
- Cockpit persona / Hermes model routes
- Herdr reload after icon or usage-strip changes

## Anti-patterns

- Naming a harness after a vendor (`deepseek` as `agent_type` when the binary is still Claude Code).
- Holding DeepSeek/Google sessions on Anthropic windows.
- Printing API keys or upstream error bodies from budget readers.
- Shipping only a Herdr icon and skipping hooks / wake / inbox.
- Editing `~/.gemini/config/hooks.json` by hand. Antigravity hooks are a plugin now; `plugin/install` only removes the stale `agent-registry` block there and must keep other named hooks (impeccable, etc.).
- Pointing an Antigravity plugin at a skill symlink outside its folder: `agy plugin install` refuses it. `plugin/antigravity/build.py stage` copies the shared skill in instead.
- Rewriting a whole `cordis.patch.yml` because it starts with `#` — preserve non-managed sequence entries; only replace the agent-registry insert (`merge_cordis_patch`).

## Related

- Spec: `modules/registry/docs/specs/harness-provider.md`
- Matrix snapshot: `tmp/harness-surface-matrix.md`
- Budget: `agt budget` / `modules/waker/budget-usage.py`
- Hooks: `modules/registry/plugin/scripts/registry-hook`, `plugin/install`, `plugin/antigravity/{plugin.json,hooks.json,build.py}`, `plugin/dsh/README.md`
