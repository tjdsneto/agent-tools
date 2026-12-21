# 0078 — Cursor stop-hook live IDE two-chat matrix

Date: 2026-12-21. Attended session `8e8042d1-fa19-405b-a863-a5920a6b3267`. Inbox scheduling answer `ib-97e8`: `run`.

## Versions and setup

- Cursor IDE `3.35.12`
- Cursor Agent CLI `2026.12.15-99da7c2`
- Disposable workspace: `/Users/tjdsneto/cursor-0078-ws` (standalone git repo, so project hooks load)
- Prototype: shipped `modules/inbox/experiments/cursor-stop/stop.py` (0077), window 2s, hook timeout 5s, `loop_limit` 3
- Throwaway Inbox: `host=localhost port=5433 dbname=agent_inbox_test_0078` (no delivery daemon)
- Main checkout had no project `.cursor/hooks.json`. User `~/.cursor/hooks.json` was not edited.
- Instrumentation in the disposable workspace logged hook payloads and, later, `stop-begin`. The shipped `stop.py` was not modified.

Classic IDE hooks reported `cursor_version: 3.35.12` and wrote transcripts under `~/.cursor/projects/Users-tjdsneto-cursor-0078-ws/agent-transcripts/`. Agents/Glass hooks reported `cursor_version: headless`, `transcript_path: null`, and left no jsonl in that folder. Visible Glass evidence is screenshots.

A chat-recorded Inbox answer (`--via chat`) becomes `delivered` at once. The prototype polls `--state answered` and requires `state == answered`, so those answers were invisible and the hook re-armed. Later rows used `--via web`, which stays `answered`.

## Conversation ids

| Surface | Role | Conversation id | Seed marker |
| --- | --- | --- | --- |
| classic | stray earlier chat, unused for targeting | `536cda2c-24a8-4e21-92c3-4880d2508329` | — |
| classic | unused sessionStart | `45c1ddf4-043d-4135-bb1d-bf4519ff3aae` | — |
| classic | A | `52683238-9067-414d-b0fe-02cad28a5043` | `ALPHA-0078-A` |
| classic | B | `e31b2b0d-546e-4d14-bb37-cb282512b843` | `BETA-0078-B` |
| Glass | A | `96c17ec2-3fd1-4671-933e-e0098fad9396` | `ALPHA-0078-GLASS` |
| Glass | B | `3c03d82c-da33-475c-8475-e73555cd7129` | `BETA-0078-GLASS` |
| classic | near-simultaneous A | `1d4bcf2f-5c3e-40dd-9660-26925e62beb0` | `ALPHA-0078-SIM` |
| classic | near-simultaneous B | `7153637f-a563-45bd-8132-f7700108ecde` | `BETA-0078-SIM` |

## Matrix

| Row | Surface | Expected | Observed |
| --- | --- | --- | --- |
| Inactive listener | classic + Glass | no follow-up | Stop `inactive` on seed turns |
| Chat-via answer | classic A | targeting delivery | Answer stored as `delivered`; Stop `rearm` three times; keep-alive `INBOX_WAIT_0077` appeared; B untouched. `ib-c2ka` |
| Expired listener | classic A | no follow-up | WAIT-A2 at 14:54, deadline ended ~14:42; Stop `budget-ended`; no follow-up |
| Two-chat targeting | classic | A gets A, B gets B | A `ANSWER-A4-0078` (`ib-8mm6`); B `ANSWER-B4-0078` (`ib-umwt`); no cross delivery. Follow-up Stop `duplicate` |
| Answer while turn running | classic A | observe queue/delay | Answer written mid-turn; follow-up `ANSWER-BUSY-A-0078` after the count finished (`ib-mvtg`) |
| Local typing while waiting | classic A | observe cancel/race | `LOCAL-TYPE-A-0078` kept; raced a keep-alive; loop continued; last Stop `inbox-unavailable`. No `beforeSubmitPrompt` guard in the prototype. `beforeSubmitPrompt` logged the keep-alive, not the local line |
| Answer while Stop waiting | classic A | observe | Answer written ~0.4s after `stop-begin`; delivered `ANSWER-WAIT-A-0078` (`ib-rwgq`) |
| Closed session | classic B | observe | Close: no Stop, transcript unchanged, `ib-pxts` stayed `answered`. Reopen + wait turn delivered `ANSWER-CLOSED-B-0078` |
| Two-chat targeting | Glass | A gets A, B gets B | A `ANSWER-A-GLASS-0078` (`ib-gaaz`); B `ANSWER-B-GLASS-0078` (`ib-vyqj`); no cross delivery. Follow-up Stop `duplicate` |
| Busy / typing / closed / wait-window | Glass | separately | Not re-run. Glass applicability recorded: Stop and `followup_message` work; targeting works |
| Near-simultaneous answers | classic | observe | Review follow-up: answers `ANSWER-A-0078-SIM` (`at-q1`) and `ANSWER-B-0078-SIM` (`at-q2`) written 360ms apart at 19:26:33Z. Wait prompts landed 1.5s apart. A delivered only A; B delivered only B. Stops `delivered` then `duplicate`. B used tools while composing its reply and read A's transcript; the injected follow-up was still B's own answer. Two earlier wait attempts did not deliver because the answers had not been written yet. Glass near-simultaneous was not re-run |
| Duplicate continuation | classic + Glass | no second inject | After each successful delivery, the follow-up turn Stop returned `duplicate` and injected nothing |

Acknowledgement: the prototype writes a receipt before emitting `followup_message`. Observed once per armed entry. Not claimed as exactly-once beyond that receipt.

## Screenshots

Under `ide-shots/`: classic A re-arm miss, B untouched, A4 delivery, B4 delivery, busy, local type, closed reopen; Glass A and Glass B deliveries; cleanup turn; classic A and B near-simultaneous deliveries; second cleanup turn. WAITHOOK confirmation was shown in chat; classic transcript and Stop log record `ANSWER-WAIT-A-0078`. Hook logs: `ide-hooks.ndjson`, `ide-stop.ndjson`. Near-simultaneous rerun logs: `ide-hooks-sim.ndjson`, `ide-stop-sim.ndjson`. Account email is omitted from the committed hook logs.

## Production note

Nothing was installed globally. A production path would still need a project or user Stop hook, a listener marker, and an Inbox answer that remains `answered` long enough for the hook to read it. Chat-via answers are marked `delivered` immediately and the shipped prototype does not see them. No Cursor restart was done.

## Cleanup

Removed the disposable workspace `.cursor/hooks.json` and listener markers. Dropped `agent_inbox_test_0078`. Left chat transcripts in place. Main checkout still has no project hooks. User hooks were not edited. No Cursor restart.

After cleanup, a new Glass chat replied only `CLEANUP-0078` and stopped. The experiment hook log has no CLEANUP line, so the project Stop hook was no longer armed.

## Review follow-up cleanup

After the near-simultaneous rerun, the disposable `.cursor/hooks.json` and listener markers were removed again and `agent_inbox_test_0078` was dropped. Main checkout still has no project hooks. User hooks were not edited. No Cursor restart.

A new classic chat `4bf6ab97-e688-4e14-9c7c-54f092080b50` replied only `CLEANUP2-0078` and stopped. The experiment hook log ends at the earlier duplicate Stop, with no CLEANUP2 line.
