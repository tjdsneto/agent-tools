# Cursor live delivery (research, 2026-12-06)

**Question:** Can inbox (or another agent) deliver a message into an already-open Cursor IDE chat, keyed by that chat's real conversation id?

**Finding (bounded search on this machine):** No supported inbound path into an existing IDE/Agents chat was found. Wake stays a headless `cursor-agent --resume <id> --force -p <msg>`. That is not delivery into the visible transcript. Do not claim impossibility forever — only that the surfaces below do not offer it on the versions tested. The 2026-12-21 live IDE resume matrix is in [cursor-ide-resume-experiments.md](cursor-ide-resume-experiments.md).

## Versions probed

| Surface | Version |
|---|---|
| Cursor IDE | 3.33.23 (`Cursor.app`) |
| Cursor Agent CLI (`cursor-agent` / `agent`) | 2026.12.04-3564be9 |

## What was checked

| Candidate | Result | Why it fails the done criteria |
|---|---|---|
| `cursor-agent --resume <id> -p <msg>` | Works for headless follow-up | Separate process; third-party MCP (`cursor-meta-mcp`) and prior Rhizome research state it does **not** append to the IDE sidebar transcript. Already what `transport.wake` uses for every Cursor row. |
| `cursor-agent create-chat` | Returns a new chat id | Empty new chat only; no message, no target of an existing id. |
| `cursor://anysphere.cursor-deeplink/prompt?text=…&mode=agent` | Prefills a **new** Agents chat (fork path) | Not delivery to an existing conversation. Classic may confirm Create Chat. |
| Other deeplinks in the app bundle | `automations`, `background-agent?bcId=`, `command/create` | No “send to composerId / conversationId” deeplink found. |
| `agent acp` | Starts an ACP **server** | `session/prompt` / steer apply to sessions the caller hosts through ACP, not to an idle IDE composer. |
| Extension / VS Code commands | Staff: no official inject ([forum 157654](https://forum.cursor.com/t/is-it-possible-to-submit-chat-programmatically/157654), [forum 43555](https://forum.cursor.com/t/adding-text-to-chat-from-extension/43555)). Clipboard + paste / unofficial `composer.startGeneration` hacks exist | Not an exact-session API; focus/clipboard races; not safe for inbox wake. Bundle exposes internal `composer.submitChat*` telemetry/command strings — not a documented CLI or IPC to a given id. |
| Hooks (`stop.followup_message`, `additional_context`) | Documented turn-boundary injection | Only while that chat's hook pipeline runs; cannot wake an idle open chat from outside. |
| Unofficial remote injectors (e.g. patched `composerChatService` / localhost HTTP) | Third-party | Requires patching or a local remote server; out of scope for a supported inbox transport. |

## Classic editor vs Agents / Glass

Session lists and fork UX differ (Agents uses `--glass` + deeplink; classic may confirm Create Chat). Neither surface exposed an inbound “message this open composer id” API in the CLI help or deeplink inventory. IDE chat stores (`state.vscdb` composers) and CLI chats (`~/.cursor/chats/`) are separate; `CURSOR_CONVERSATION_ID` / `--resume` target the CLI/agent chat id used by registry hooks, not a proven IDE-sidebar inject handle.

## Exact-session targeting

Could not run a live two-open-chat inject proof: there is no supported send API to aim at chat A while chat B stays quiet. Headless `--resume <id>` is exact on the **headless** transcript id; that is not proof the visible IDE tab received the message. Busy vs idle IDE accept/queue: unknown without an inject surface; uncertain sends must not be retried through another path (deeplink / create-chat / clipboard).

## Agent-to-agent handoff (Skill Manager use case)

Same gap. Reuse candidates for Hermes → active Cursor session:

1. **Documented today:** headless resume (background run) or open a **new** prefilled Agents chat via deeplink (fork).
2. **Not found:** push into the already-active Skill Manager (or any) IDE chat by id.
3. Do not invent a parallel inbox/approval bus for this.

## Code consequences (unchanged behaviour, locked by tests)

- `resolve_session` forces `alive=False` for Cursor (no nudge address).
- `wake` always uses `cursor_resume_argv` → mode `resume`.
- Inbox `classify` always marks Cursor `resumable` with `headless=True`, even if a view claimed alive.
- Skill workaround: while Tiago is at the IDE, answer in the Cursor chat (`agt inbox answer … --via chat`); do not rely on wake to land in that tab.

## Sources

- Local CLI `--help` / `about` / `create-chat` / `acp` on the versions above.
- Cursor.app bundle string scan for deeplinks and `composer.*` / `workbench.action.chat.*` commands (2026-12-06).
- Cursor forum staff replies on programmatic chat submit / extension add-text (links above).
- [Rhizome #31 Cursor integration research](https://github.com/aliengiraffe/rhizome/issues/31) (2026-10-20): “Push into a running chat: none for IDE or interactive CLI chats.”
- [cursor-meta-mcp](https://github.com/trevsm/cursor-meta-mcp): documents IDE send via `--resume -p` as headless-only, not sidebar.
- Existing agent-tools transport comments and inbox design note (“delivered (headless)”).
