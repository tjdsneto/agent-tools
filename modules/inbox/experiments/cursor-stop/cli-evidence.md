# Cursor Stop hook CLI evidence

- Installed Cursor Agent CLI `2026.12.15-99da7c2` from `cursor-agent about` (2026-12-18).
- Installed Cursor IDE `3.35.5` from the application bundle (version only; no IDE Stop turns in this item).
- [Upstream Stop hook revision `3ff20741cee33da15560d15c526e8908012864af`](https://github.com/udah1/cursor-chat-bridge/blob/3ff20741cee33da15560d15c526e8908012864af/hooks/bridge-stop.mjs).

## Finding (2026-12-18 live runs)

On this CLI build, **project-level hooks load in print mode, but `stop` never runs.**

Control probes in a disposable workspace under `.ana/tmp/worker/0159-cli/` (project `.cursor/hooks.json`):

| Hook | `cursor-agent --trust -p` | Notes |
| --- | --- | --- |
| `preToolUse` / `postToolUse` | Fires when the turn uses a tool | Confirmed with `echo canary0159` |
| `sessionEnd` | Fires on every completed print-mode turn | `final_status: completed` |
| `stop` | **Never fires** | Probe log has no `EVENT=stop`; experiment `stop.ndjson` stays empty |

This matches Cursor staff / third-party notes that print/headless mode skips `stop` (and `beforeSubmitPrompt`). A peer consult on this run also found no unattended path (ACP / `persist` / cloud worker also skip `stop`). Stop is expected on IDE Agent chat and on an **attended** interactive CLI turn that actually completes — not on unattended `-p` automation.

Interactive attempts under `script` / `expect` with a prompt argv exited in about one second with `sessionEnd` (`model: unknown`, no transcript) and no `stop`. They did not produce a real completed turn.

## Matrix rows (print mode, real `stop.py` wired)

Disposable workspace: `.ana/tmp/worker/0159-cli/matrix-ws` with hooks pointing at this worktree's `stop.py` and a probe logger. Runtime: `.ana/tmp/worker/0159-cli/runtime-matrix`. Raw logs kept under `.ana/tmp/worker/0159-evidence/logs/` (and the run scratch `0159-cli/logs/`).

Harmless reply markers were observed on stdout. **`stop.py` was never invoked** (empty `stop.ndjson` for every row), so Inbox entry ids and re-arm / duplicate / unavailable outcomes could not be observed through the Stop path. Disposable Inbox asks for the armed rows failed separately (`agt inbox ask --script` required a `source` or `topic`); that did not matter for Stop, which never ran.

| Row | Conversation id | Marker on stdout | Timestamps (UTC) | Hook / CLI excerpt |
| --- | --- | --- | --- | --- |
| Inactive listener | `49c79552-d241-4422-95e8-423e71c2d4b6` | `INBOX_INACTIVE_0159` | 2026-12-18T23:48:31 → 23:48:40 | CLI exit 0. Hooks: `sessionEnd` only. `stop.ndjson` empty. No listener marker. |
| No answer through budget | `f353191f-40e9-4cf6-b43b-b214e55421ed` | `INBOX_NOANSWER_0159` | 2026-12-18T23:48:42 → 23:48:58 | CLI exit 0. Hooks: `sessionEnd` only. Marker file was written under the runtime dir; `stop.py` never read it. |
| Inbox unavailable | `a84afd92-97f2-47ac-b431-3054deeead68` | `INBOX_DOWN_0159` | 2026-12-18T23:49:00 → 23:49:09 | CLI exit 0. Hooks: `sessionEnd` only. Marker used a dead DSN; unused because Stop did not run. |
| Duplicate answer | `5f866d17-2099-48c3-9dc7-65ebead92420` | `INBOX_DUP_0159` | 2026-12-18T23:49:12 → 23:49:26 | CLI exit 0. Hooks: `sessionEnd` only. No Stop delivery / second-invocation suppression observed. |

Example `sessionEnd` payload (inactive row):

```text
2026-12-18T23:48:39+0000 EVENT=sessionEnd
{"conversation_id":"49c79552-d241-4422-95e8-423e71c2d4b6","hook_event_name":"sessionEnd",
 "final_status":"completed","cursor_version":"2026.12.15-99da7c2",
 "workspace_roots":[".../0159-cli/matrix-ws"], ...}
```

Earlier offline attempt (2026-12-07, CLI `2026.12.04-3564be9`) failed before any turn with `[unavailable] getaddrinfo ENOTFOUND api2.cursor.sh`. That row is historical only.

## Cleanup

Removed the disposable probe and matrix workspaces, runtime marker dirs, and expect drivers under `.ana/tmp/worker/0159-cli/`. Dropped `agent_inbox_test_0159`. Left evidence logs under `.ana/tmp/worker/0159-evidence/logs/`. The main checkout was not given a project hook file; `git status` on main stayed clean of experiment config.
