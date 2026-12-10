# dsh registry plugin (Cordis)

DeepSeek Harness does **not** load Gemini/Claude-style `hooks.json`. Presence comes from this Cordis plugin, mounted into a profile (`cordis.patch.yml` or `dsh plugin --profile <name> add …`).

## What it does

`apply(ctx)` injects `sessions` and maps:

| Cordis event | registry-hook |
|---|---|
| `session/created` | `dsh ensure` |
| `agent/created` (when initial model is set) | `dsh ensure` |
| `session/event` with `user/message` | `dsh ping` |
| `session/event` with `session/title`, `model/selection`, `request/header`, or `request/context` (when title/model changes) | `dsh ensure` |
| `session/event` with `turn/end` | `dsh heartbeat` |
| `session/disposed` | `dsh end` |

Stable session id: `session.id` (same string as `session.header.id` on `@deepseek-ai/dsh-session`). Stdin JSON includes `session_id`, `cwd` (from `session.header.cwd` when set), `parent_session_id` when the header has `parentSession`, and `title` / `model` when known (omitted when absent). The title is the latest `session/title` in the session's own log (`session.snapshotEvents()`, the same fold dsh's `SessionTitleService.get` does), so a resumed chat keeps its stored title. The model is the latest one seen in a `model/selection`, `request/header`, `request/context` or `agent/created` event, else `session.requestHeader().config.model`, else `session.requestContext().model`. The plugin reads no other Cordis service: it injects only `sessions`, and Cordis throws on a read of any service a plugin does not inject. Provider defaults to `deepseek` via `AGENT_REGISTRY_PROVIDER` / registry-hook.

## Install

`modules/registry/plugin/install` overlays an absolute-path insert into `~/.dsh/profiles/desktop`, `tui`, `web`, and `headless` `cordis.patch.yml` (no pnpm required for that path). The insert names the plugin's **entry file** (`…/plugin/dsh/index.js`): Cordis resolves `name` as an ES module, and a directory raises `ERR_UNSUPPORTED_DIR_IMPORT`. `desktop` is the Electron app's profile; the app applies the same user patch layer.

Manual / marketplace-style install **does** need `pnpm` on `PATH`, because `dsh plugin` forwards to pnpm:

```bash
# corepack enable && corepack prepare pnpm@9 --activate   # if pnpm is missing
dsh plugin --profile tui add /path/to/modules/registry/plugin/dsh
dsh plugin --profile web add /path/to/modules/registry/plugin/dsh
# desktop is app-managed: `dsh plugin --profile desktop` refuses, so use the
# plugin/install overlay into ~/.dsh/profiles/desktop/cordis.patch.yml instead.
# then ensure cordis.patch.yml inserts id: agent-registry → agent-registry-dsh
# (see cordis.patch.yml in this folder)
```

`--dump-config` only checks composition; it does not import the plugin. A startup log line `agent-registry … failed to import` means the insert path is wrong. Confirm the row is composed:

```bash
dsh --dump-config --profile tui | grep -A1 agent-registry
```

## Wake / resume

There is no inbound nudge for a live dsh pane. Registry wake resumes headless:

```bash
dsh --profile headless --session-id "$ID" "$MESSAGE"
```

(`agt registry wake` uses the same argv for `agent_type=dsh`.)

## Manual ensure (without the plugin)

```bash
AGENT_REGISTRY_PROVIDER=deepseek agt registry ensure --type dsh --session-id "$ID" --directory "$PWD"
```
