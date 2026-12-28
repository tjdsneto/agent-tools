# skills/

Skills are organized into ten family folders under `skills/`. Installed link names stay bare (or `agt:<name>` / `agt-<name>` when prefixed), so agents load every skill the same way regardless of its source folder.

| Folder | Scope |
|---|---|
| `session/` | Session presence, transcripts, wake, sweep, close, continuation |
| `agent/` | Agent voice and inbox writes (`agent-inbox`, `agent-read`, `agent-say`) |
| `inbox/` | Inbox workflows (`inbox`, `inbox-craft`, `inbox-reviews`) |
| `chatgpt/` | ChatGPT handoff and pickup |
| `talk/` | Conversation rules, probing, grilling, prompt polishing |
| `google/` | Google Workspace tools (`gmail`, `gcal`, `drive`) |
| `browser/` | Chrome bookmarks, `browser-use`, `chrome-as-me`, `chrome-bridge` |
| `media/` | Video download, video transcription, WhatsApp |
| `meta/` | Toolkit inventory, harnesses, usage, skill auditing and mining |
| `act/` | Acting in external apps (`opc`, `parked-ideas`, `recover-pasted-files`, `sentry`, `vendor-inspector`) |

## Choosing a group for a new skill

- Join its name family when it has one (`session-*`, `agent-*`, `inbox-*`, `chatgpt-*`).
- Otherwise place a Google tool in `google/`, a Chrome or browser tool in `browser/`, a video or WhatsApp tool in `media/`, a thinking or wording helper in `talk/`, an inventory/usage/audit/harness helper in `meta/`, and anything else that acts in external apps in `act/`.
- Keep `skills/` free of top-level skill folders and record `family = "<folder>"` on `[skill.<name>]` in `manifest.toml`. Lifecycle kind stays in Skill Manager data (`modules/skill-manager/`), not in folders.
