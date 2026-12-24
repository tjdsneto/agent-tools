# Cursor Stop hook CLI evidence

- Installed Cursor Agent CLI `2026.12.23-045d656` from `cursor-agent about` (2026-12-24).
- Earlier print-mode matrix used CLI `2026.12.15-99da7c2` (2026-12-18).
- [Upstream Stop hook revision `3ff20741cee33da15560d15c526e8908012864af`](https://github.com/udah1/cursor-chat-bridge/blob/3ff20741cee33da15560d15c526e8908012864af/hooks/bridge-stop.mjs).

## Finding (2026-12-24 interactive CLI)

Print mode (`cursor-agent -p`) still never fires `stop` on CLI `2026.12.23-045d656`. An unattended interactive TUI in a PTY does fire `stop`. The four Inbox outcomes below were recorded from those live Stop events against this worktree's `stop.py`.

The disposable workspace was a standalone git checkout at `/Users/tjdsneto/cursor-0159-ws`, outside the agent-tools tree, because a nested workspace under the repo loaded user hooks without writing that folder's project `.cursor/hooks.json`. Turns used the versioned Cursor binary (`node` + `index.js`) with `CURSOR_CLI=1`, so PATH did not hand the session to Grok Build.

Inbox asks used the current project ids (`at-q8`, `at-q10`, `at-q13`). `stop.py` now accepts those ids as well as the older `ib-` form. A no-answer window also needs a short process slack after `agt inbox poll`: killing the poll at the remaining wait turned re-arm into `inbox-unavailable`.

The four successful rows are also in [cli-traces-20261224.json](cli-traces-20261224.json). Raw PTY transcripts and hook logs stay under `.ana/tmp/worker/0159/live-20261224/` in the main project (scratch, not this branch). Hook payloads in that scratch redact `user_email`.

## Matrix rows (interactive PTY, real `stop.py` wired)

| Row | Conversation id | Inbox entry | Marker | Stop outcomes | Timestamps (UTC) | Hook / CLI excerpt |
| --- | --- | --- | --- | --- | --- | --- |
| Inactive listener | `39aa25c9-8d30-49c9-8d27-eee6ab59ccbf` | none | `INBOX_INACTIVE_0159` | `inactive` | 2026-12-24T04:54:09 → 04:55:40; Stop 04:54:23 | `stop` `status: completed`. `stop.py` outcome `inactive`. No follow-up. No receipt. |
| No answer through budget | `da2b656a-cff5-4da9-ab90-cb791fe07243` | `at-q13` | `INBOX_NOANSWER_0159`, then `INBOX_WAIT_0077` | `rearm` ×4, then `budget-ended` | armed 05:08:06, deadline +48s; Stop 05:08:25 / 33 / 41 / 47 `rearm`; Stop 05:08:52 `budget-ended` | Re-arm prompt `Inbox experiment: end this turn with INBOX_WAIT_0077`. Final Stop returned `{}`. No receipt. |
| Inbox unavailable | `f7e95aba-fc62-437b-b42b-d677fc56f1f3` | `at-q10` | `INBOX_DOWN_0159` | `inbox-unavailable` | 2026-12-24T04:59:27 → 05:00:57; Stop 04:59:41 | Marker DSN `host=127.0.0.1 port=1`. `stop.py` outcome `inbox-unavailable`. No follow-up. |
| Duplicate answer | `8881af30-667a-4701-8d64-5f3cff66b156` | `at-q8` | `INBOX_DUP_0159`, then `INBOX_DUP_FOLLOWUP_0159` | `delivered`, then `duplicate` | 2026-12-24T04:51:49 → 04:53:09; Stop 04:51:59 `delivered`; Stop 04:52:05 `duplicate` | Answer delivered once. Receipt `8881af30-….at-q8.consumed` exists. Second Stop returned `{}`. |

Example Stop payload (inactive row, email redacted):

```text
{"conversation_id":"39aa25c9-8d30-49c9-8d27-eee6ab59ccbf","hook_event_name":"stop",
 "status":"completed","cursor_version":"2026.12.23-045d656",
 "workspace_roots":["/Users/tjdsneto/cursor-0159-ws"],
 "user_email":"<redacted>"}
```

Example `stop.py` stderr line (budget final exit):

```text
{"at": 1798088934.650911, "conversation_id": "da2b656a-cff5-4da9-ab90-cb791fe07243", "outcome": "budget-ended"}
```

Print-mode probe on the same 2026-12-24 CLI still produced `sessionStart` / `sessionEnd` and no `stop`. That path remains historical for this item.

## Finding (2026-12-18 print mode)

On CLI `2026.12.15-99da7c2`, **project-level hooks load in print mode, but `stop` never runs.** Control probes: `preToolUse` / `postToolUse` fire when a turn uses a tool; `sessionEnd` fires on every completed print-mode turn; `stop` never fires.

| Row | Conversation id | Marker on stdout | Timestamps (UTC) | Hook / CLI excerpt |
| --- | --- | --- | --- | --- |
| Inactive listener | `49c79552-d241-4422-95e8-423e71c2d4b6` | `INBOX_INACTIVE_0159` | 2026-12-18T23:48:31 → 23:48:40 | CLI exit 0. Hooks: `sessionEnd` only. `stop.ndjson` empty. |
| No answer through budget | `f353191f-40e9-4cf6-b43b-b214e55421ed` | `INBOX_NOANSWER_0159` | 2026-12-18T23:48:42 → 23:48:58 | CLI exit 0. Hooks: `sessionEnd` only. |
| Inbox unavailable | `a84afd92-97f2-47ac-b431-3054deeead68` | `INBOX_DOWN_0159` | 2026-12-18T23:49:00 → 23:49:09 | CLI exit 0. Hooks: `sessionEnd` only. |
| Duplicate answer | `5f866d17-2099-48c3-9dc7-65ebead92420` | `INBOX_DUP_0159` | 2026-12-18T23:49:12 → 23:49:26 | CLI exit 0. Hooks: `sessionEnd` only. |

## Cleanup

After the traces: drop disposable Inbox database `agent_inbox_test_0159`; remove `/Users/tjdsneto/cursor-0159-ws/.cursor/hooks.json` and the runtime markers; leave scratch logs under `.ana/tmp/worker/0159/`. The main checkout still has no project `.cursor/hooks.json`.
