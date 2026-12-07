# Cursor Stop hook CLI evidence

- Installed Cursor Agent CLI `2026.12.04-3564be9` from `cursor-agent about`.
- Installed Cursor IDE `3.33.30` from the application bundle. The IDE was inspected for its version only.
- [Upstream Stop hook revision `3ff20741cee33da15560d15c526e8908012864af`](https://github.com/udah1/cursor-chat-bridge/blob/3ff20741cee33da15560d15c526e8908012864af/hooks/bridge-stop.mjs).

## CLI invocation

Used a throwaway workspace under `.ana/tmp/worker/0077-cli/workspace`. The temporary project hook
config pointed at the worktree prototype and an empty listener directory. The macOS process
sandbox denied network access to prevent model spend and confined file writes to the scratch
directory (plus `/dev/null`).

```text
2026-12-07T21:37:25.872272+00:00  cursor-agent create-chat
a72f8a92-cb77-4926-a8cb-2087edb0525a
timeout=20s
2026-12-07T21:37:45.886504+00:00

2026-12-07T21:37:45.886878+00:00  cursor-agent --trust -p --mode ask --output-format stream-json
Prompt: Reply only INBOX_INACTIVE_0077. Do not use tools.
Error: [unavailable] getaddrinfo ENOTFOUND api2.cursor.sh
exit=1
2026-12-07T21:37:46.420085+00:00
```

The ID printed by `create-chat` belongs to that command. The subsequent print-mode attempt
emitted no conversation ID, assistant message, or Stop-hook log. It failed before the hook could
poll Inbox, so there was no Inbox entry for this invocation.

| Requested row | Evidence obtained |
| --- | --- |
| Inactive listener | CLI invocation aborted before a turn completed. Hook fixture returned empty JSON without polling for both absent and disabled markers. |
| No answer through budget | Hook fixture re-armed after one window and exited without another follow-up at the budget. Live CLI turn untested. |
| Inbox down | Hook fixture covered missing command, subprocess timeout, and nonzero exit. Live CLI turn untested. |
| Duplicate answer | Hook subprocess read a real disposable Inbox answer and returned empty JSON on the second invocation. Live CLI turn untested. |

A model-backed turn is required to measure whether this CLI build fires Stop and accepts a
follow-up. The no-spend boundary prevented that check in this unattended run. Earlier CLI
behavior has varied by mode and version. [Cursor headless hook support discussion](https://forum.cursor.com/t/cursor-cli-2026-11-05-macos-user-level-cursor-hooks-json-is-never-loaded-project-level-cursor-hooks-json-works/177989)

## Cleanup

Removed the scratch hook config, runtime, and sandboxed CLI workspace. The experiment did not
install a hook, edit the main checkout's Cursor config, or start a listener process.
