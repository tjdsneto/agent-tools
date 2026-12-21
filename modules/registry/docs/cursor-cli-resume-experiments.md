# Cursor CLI resume experiments — 2026-12-07

Scope is CLI-origin chats. [Earlier IDE delivery research](cursor-live-delivery.md) covers a different question. The 2026-12-07 probes used Cursor Agent CLI 2026.12.04-3564be9 with an isolated home and no login. The 2026-12-21 live matrix below used CLI 2026.12.15-99da7c2 on the normal login, after Tiago allowed a few short Auto turns.

## Candidate methods

Ordinal ranking favors preserving identity and context, then the ability to handle listener expiry. Visibility refers to the originating surface. Costs and maintenance below are design estimates.

| Rank and evidence | Exact identity | Visible result | Context | Cancellation | Cost | Maintenance | Safety |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1. Explicit headless CLI resume. Documented CLI flag, with community implementation. [CLI launch docs](https://cursor.com/blog/cli), [cursor-cp-cli](https://github.com/xabaras/cursor-cp-cli) | Target explicit ID and original workspace | CLI stdout, app untested | Intended to load prior CLI history, unverified here | Process termination can interrupt a turn. Never retry an uncertain write automatically | One model turn per delivery | Low to medium, version and storage checks | Back up first. Serialize by ID. Empty history fails |
| 2. Opt-in long-poll stop hook. Documented callback, community wiring. [Official hooks](https://docs.grok.com/build/agents-window/hooks#stop), [cursor-chat-bridge](https://github.com/udah1/cursor-chat-bridge) | Same opted-in ID while hook is waiting | Follow-up on originating surface, inferred from hook design | Same in-process conversation | Local typing disarms community loop. Use bounded deadline | No model call while blocked in the hook. Keep-alive turns can cost | Medium, hook and queue lifecycle | Expire and fail closed. Reuse existing Inbox only |
| 3. Persisted queue with a bounded turn-boundary check. Documented hook, proposed Inbox adaptation. [Official hook examples](https://github.com/cursor/cookbook/tree/main/hooks), [reported follow-up timing issue](https://forum.cursor.com/t/stop-hook-followups-fail-to-land-after-waiting-for-background-tasks/161164) | Match conversation ID at next hook | Originating surface on next accepted turn | Same history while chat remains available | Withdraw before consumption. Claim once per message | Low idle cost, plus each accepted turn | Medium, atomic claim and expiry needed | No idle wake from a boundary check alone |
| 4. Read-only export and file handoff. Community. [cursor-session-rs](https://github.com/julio-romero/cursor-session-rs) | Source identifiable, target may be a different chat | Explicit file or paste in a new chat | Captures exported context only | Withdraw before sharing | No model turn for export | Medium, parser depends on store format | Minimize data. Avoid copying secrets and tool payloads |
| 5. History copy/import bridge. Community, no documented native IDE↔CLI import found. [sync-chat](https://github.com/NealST/sync-chat), [Cursor forum staff](https://forum.cursor.com/t/local-ide-agent-chats-and-the-agent-cli-still-use-separate-session-stores/165486/5) | Copy can preserve metadata. Same session identity unproven | App acceptance unknown | Depends on format and migration fidelity | Stop before writes or restore from backup | Local IO | High, private schema changes | Read-only study here. Store writes risk clobbering history |

The forum's overwrite report concerns an IDE-origin ID and is external evidence. A separate [workspace mismatch report](https://forum.cursor.com/t/cli-agent-in-one-session-forgets-everything-when-switching-to-new-root/162955) motivates checking that a CLI resume uses the same workspace. Neither report establishes a local failure for populated CLI chats.

## Local CLI evidence

Workspace: `/Users/tjdsneto/projects/agent-tools/.ana/tmp/worker/0079/workspace`. Commands ran with an isolated home, without inherited auth variables, and model probes pointed to loopback port 1. No sign-in, permission override, or use of existing chats. Times below use UTC−03:00.

| Time | Probe | Result |
| --- | --- | --- |
| 19:02:14 | `create-chat` A | Printed `2fd4b54f-ee9c-4e5c-b539-f5a7a88aed2b`. Terminated after the command outlived its 4 s budget (143). |
| 19:02:18 | `create-chat` B | Printed `e6112ff9-7224-4050-9d76-713e98121962`. Same termination. |
| 19:02:18 | Seed A and B independently using `-p --mode ask --resume <id>` | Both exited 1. Empty stdout and authentication required on stderr. |
| 19:02:20 | Resume A with interactive A launcher still present after 1 s | Headless subprocess exited 1, authentication required. Interactive launcher printed startup escape sequences. No evidence of an active model turn or hook. |
| 19:02:21 | Terminate interactive launcher, then resume B with no B process running | B exited 1, authentication required. This exercises a stopped target at launch only. |
| 19:02:22 | Launch two headless resumes for A concurrently | Both exited 1. One reported ownership changing for A. The other reported authentication required. This demonstrates one ownership diagnostic at launch, with populated-history concurrency still open. |
| 19:02:42 | `cursor-agent ls`, wait 3 s then quit | Picker advanced from “Loading sessions...” to “No sessions found.” Desktop list uninspected. |

Diagnostic excerpts:

```text
stderr: Error: Authentication required. Please run 'agent login' first, or set CURSOR_API_KEY environment variable.
stderr: Chat 2fd4b54f-ee9c-4e5c-b539-f5a7a88aed2b may still be running, but Cursor could not verify its persistent session: Persistent chat ownership is currently changing for 2fd4b54f-ee9c-4e5c-b539-f5a7a88aed2b
```

The backup guard checked for and would have copied the isolated conversation tree before each seed/resume group. The timestamped inventory was `{}` at every boundary, so there was no transcript to copy, diff or restore. The empty result fails the continuation criterion. Only the disposable homes were cleaned up, with the probe and log retained in worker scratch.

## Reporting bar and remaining matrix

- **Unsupported by docs found:** same-visible desktop session injection for local CLI-origin chats. **Community exists:** per-ID headless resume, opted-in hook long polling, persisted queues, read-only exporters.
- **Tested in CLI:** UUIDs printed, auth refusal, one same-ID ownership diagnostic, empty picker. **Tested works in CLI:** no completed turn. **Appears in app / resumes same visible session:** untested.
- **After controlled expiry:** untested. Process termination in the launch probe did not exercise a timed-out stop-hook listener. **Hours/days old:** deferred. The generated IDs had no stored history and cannot serve as old disposable conversations. Once a permitted authenticated setup is available, seed A and B, make stable pre-run copies, run a real bounded stop-hook timeout for A, recall its unique marker, compare ordered turns for both IDs and inspect the picker/app. Preserve one seeded chat with its real creation time for the later age check. Do not change clocks or mtimes.
- The remaining tests require a disposable authenticated CLI configuration with a confirmed zero-spend path. A staff post described free-plan Auto in March 2026. Entitlement on this installed build remains untested. [Cursor staff reply](https://forum.cursor.com/t/cursor-cli-only-works-on-auto-mode/154524/4)

## Live CLI matrix — 2026-12-21

Tiago allowed this run on the normal Cursor CLI login, real home, `--model auto`, a few short turns. The worker did not read credentials. Before the first turn, `~/.cursor/chats` (58 folders) was copied, not moved, to `/Users/tjdsneto/cursor-chats-backup-0079-20261221-121610`. After cleanup, all 58 original folder names were still present. One new workspace hash remained, holding only the age-check chat.

Workspace: `/Users/tjdsneto/projects/agent-tools/.ana/tmp/worker/0079/live-20261221/workspace`. CLI `2026.12.15-99da7c2`. Times below are local UTC−03:00 unless marked Z.

Local `cursor-agent --help` documents `--resume [chatId]`, `create-chat`, `ls`, and `resume`. Public write-ups still describe the same flags: [Cursor CLI terminal reference](https://theloop.sh/cursor-cli), [resume across workspaces](https://theloop.sh/blog/cursor-cli-resume-across-workspaces). The earlier [CLI flags](https://www.developersdigest.tech/reference/cursor-cli/cli-flags) URL returned HTTP 404 on 2026-12-21 and is kept only as a dead citation. Stop-hook `followup_message` remains the documented turn-boundary inject. Headless `--resume` is still a separate process, not a visible IDE inject.

### Ranking after the live rows

| Rank and evidence | Exact identity | Visible result | Context | Cancellation | Cost | Maintenance | Safety |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1. Sequential `cursor-agent --resume <id> -p`. Documented flag, tested here. | Same CLI id and workspace cwd | CLI stdout. IDE store keys did not contain these ids | Seed markers recalled on later sequential resumes | Kill the resume process | One Auto turn per delivery | Low, recheck store after CLI upgrades | Serialize by id. Back up first |
| 2. Stop-hook follow-up while a listener is alive. Documented hook. Print mode did not fire Stop. A later interactive TUI round did fire Stop and expired a listener; `followup_message` inject was not tested | Same id only if Stop fires | Would land as another turn on that CLI chat | Same history if the hook runs | Deadline ends the wait | Listener itself is cheap; a follow-up is a turn | Medium | Print-mode Stop did not fire here. Interactive TUI later did fire Stop |
| 3. Persisted queue plus turn-boundary check. Documented hook, untested live | Needs a later accepted turn | Originating CLI surface | Same while the chat remains | Withdraw before consume | Low idle | Medium | No idle wake |
| 4. Read-only export. Community | Source id known; target is another chat | Paste | Export only | Before share | No model turn | Parser drift | Avoid secrets |
| 5. History copy/import. Community | Same-id unproven | Unknown | Format risk | Restore backup | Local IO | High | Do not write foreign stores |

Concurrent same-id resume is not a delivery method. Two print-mode resumes of A both exited 0 and both used session `802098ad-f68a-4109-bb34-4bbb5f755a09`, but the jsonl kept `CONCUR-TWO`'s user line, dropped `CONCUR-ONE`'s user line, then wrote assistant `CONCUR-ONE-0079` and assistant `CONCUR-TWO-0079`. That is a clobber risk.

### Chat ids

| Chat | Id | Marker | Role |
| --- | --- | --- | --- |
| A | `802098ad-f68a-4109-bb34-4bbb5f755a09` | `ALPHA-0079-A` | Resume, running, stopped, concurrent |
| B | `52bd4764-20fc-4670-977a-72e97286f809` | `BETA-0079-B` | Second chat, exact-target check |
| C | `88f0ca3f-d906-4918-a421-42152ad800aa` | `GAMMA-0079-C-AGE` | Kept for a later age resume |

`create-chat` printed each id and created no folder yet. The first `-p --resume <id>` turn created `~/.cursor/chats/4091c7039b93e2da4c07b457a9e81df6/<id>/` (`meta.json`, `store.db`) and `~/.cursor/projects/Users-tjdsneto-projects-agent-tools-ana-tmp-worker-0079-live-20261221-workspace/agent-transcripts/<id>/<id>.jsonl`. `meta.json` cwd matched the disposable workspace.

### Turns

| Time | Probe | Result |
| --- | --- | --- |
| 12:16:28–12:16:42 | Seed A, ask mode | stdout `ALPHA-0079-A`, session A |
| 12:16:42–12:16:55 | Seed B | stdout `BETA-0079-B`, session B |
| 12:16:55–12:17:19 | Seed C | stdout `GAMMA-0079-C-AGE`, session C |
| 12:18:15–12:18:26 | Sequential resume A while a 12s listener marker was armed | Recalled `ALPHA-0079-A`. Workspace Stop hook wrote no log |
| 12:18:35–12:20:50 | Interactive `--resume A` in a PTY, no prompt submitted | Process stayed up. Stop log still absent. PTY helper hung until killed |
| 12:20:50–12:21:01 | Print resume A while that interactive process was alive | Exit 0, stdout `RUNNING-PROBE-0079`, same session A. Transcript appended that turn |
| 12:21:21–12:21:35 | Resume A after the listener deadline and after the interactive process was gone | Recalled original `ALPHA-0079-A` |
| 12:21:35–12:21:44 | Resume B | Recalled `BETA-0079-B`, not A's marker |
| 12:21:44–12:21:54 | Two concurrent print resumes of A | Both exit 0, same session id. Transcript lost one user line |

Nine short ask-mode Auto turns ran. Stdout JSON `session_id` always matched the requested id.

A sequential resume excerpt, after seed:

```text
user: What marker did I ask you to remember earlier?
assistant: ALPHA-0079-A
```

B after its target resume still contained only B's two user turns and `BETA-0079-B`. C's jsonl stayed the seed pair.

### Listener expiry

A disposable workspace `.cursor/hooks.json` installed a Stop hook that would wait until a marker deadline, then return `{}`. User `~/.cursor/hooks.json` was not edited. The marker for A was armed twice. Neither the print-mode turns nor the interactive PTY process produced `runtime/stop.ndjson`. The later resume of A therefore happened after a wall-clock deadline, not after an observed Stop-listener process. That matches the earlier finding that this CLI build does not fire Stop in print mode.

The real user hooks did fire `sessionEnd` for A, B, and C on the seed turns, and again for later A and B print resumes. Registry log lines named those session ids. `agt registry poll` after the runs did not list the three ids. No Stop or heartbeat line for these ids appeared in the searched log tail.

### Picker and app

`cursor-agent ls` in the disposable workspace listed This workspace as `1/3`, then `2/3`, then `3/3`, with truncated titles `N` and times Today 12:21 PM, 12:21 PM, and 12:17 PM. The three ids and markers did not appear in the captured picker text. After All chats loaded, the same picker showed `1/388`. Cursor IDE `state.vscdb` key search found none of the three CLI ids. These CLI chats appeared in the CLI picker for this workspace. They did not appear as IDE composer keys.

### Backup, diff, cleanup

Pre-resume copies of A, B, and C were taken after the seed turns. After later resumes, A and B `store.db` hashes changed and jsonl grew; neither store was empty. C's jsonl stayed three lines. C later gained `store.db-shm` / `store.db-wal` after `ls`, while `meta.json` `updatedAtMs` stayed at the seed time.

A and B chat folders and transcripts were removed. C was left in place for a later age resume: id `88f0ca3f-d906-4918-a421-42152ad800aa`, created 2026-12-21 12:17 local, workspace path above, marker `GAMMA-0079-C-AGE`. Do not fake its timestamps. The dated chats backup was left on disk.

Original `~/.cursor/chats` names: 58 before, 58 still present after. After count 59 because of the new workspace hash that still holds C.

### Reporting bar

- **Unsupported by docs found:** inject into an already-visible IDE chat from a CLI id.
- **Community exists:** per-id headless resume, Stop long-poll, queues, exporters.
- **Tested works in CLI:** sequential `--resume <id>` kept the CLI transcript and recalled the marker; B stayed distinct from A; `ls` showed three workspace chats.
- **Tested in CLI, with a defect:** concurrent same-id resume completed twice and damaged the jsonl; print resume also succeeded while an interactive `--resume` of the same id was idle.
- **Appears in app:** CLI ids were absent from IDE DB keys. **Resumes same visible session:** not claimed.
- **After controlled expiry:** sequential resume worked after a wall-clock listener deadline. The Stop listener itself did not run on this print-mode path. The later interactive round below did run a real Stop listener and then resumed.
- **Hours/days old:** deferred. C is preserved with its real creation time for a later resume.

## Review follow-up — 2026-12-21 interactive Stop listener

The first live round used print mode, which never fired Stop on CLI `2026.12.15-99da7c2`. This follow-up used the same login and the same backup rules. Before the first turn of this round, `~/.cursor/chats` (59 folders, including the kept age-check hash) was copied to `/Users/tjdsneto/cursor-chats-backup-0079-r2-20261221-123518`. After cleanup, all 59 names were still present, and the live names matched that list.

A nested workspace under the agent-tools git tree, `/Users/tjdsneto/projects/agent-tools/.ana/tmp/worker/0079/live-r2/workspace`, loaded user hooks. Chat D `d90ff348-340b-45de-880b-cac2611106ab` recalled `DELTA-0079-D` there. The registry log recorded user `stop` for D at 15:35:52 UTC. The nested project `hooks.json` pointed at `live-r2/runtime/`, and that directory stayed empty, so those project hooks did not write. A standalone git workspace at `/Users/tjdsneto/cursor-0079-r2-ws` did load project hooks, including a dry `sessionStart`/`sessionEnd` abort with no model turn. That folder was removed after the run. Main checkout `.cursor/hooks.json` was not created.

Chat E: `1b92d2cf-05da-4aa9-a404-36f03978ed25`, marker `EPSILON-0079-E`, workspace and `meta.json` cwd `/Users/tjdsneto/cursor-0079-r2-ws`. Transcript path `~/.cursor/projects/Users-tjdsneto-cursor-0079-r2-ws/agent-transcripts/1b92d2cf-05da-4aa9-a404-36f03978ed25/1b92d2cf-05da-4aa9-a404-36f03978ed25.jsonl`. Times below are UTC unless marked local.

| Time (UTC) | Probe | Result |
| --- | --- | --- |
| 15:41:00–15:41:09 | Interactive TUI seed of E | Marker recorded. Project Stop `completed`. Listener inactive. |
| 15:41:56–15:42:00 | Interactive resume of E with listener armed | Recalled `EPSILON-0079-E`. Listener `armed`, remaining 9.90 s. |
| 15:42:10 | Listener deadline | `stop.ndjson` recorded `expired` for E. |
| 15:42:35–15:42:39 | Interactive resume of E after that expiry | Recalled `EPSILON-0079-E`. A second armed wait found remaining already negative and expired at once. |
| 15:42:50–15:42:58 | Print-mode `--resume` of E after expiry | stdout `EPSILON-0079-E`, same session id. Transcript appended that turn. |
| 15:43:08–15:43:17 | Print resume of E while interactive `--resume E` stayed alive | Interactive pid 94769 stayed alive before and after. stdout `RUNNING-PROBE-0079`. PTY capture kept, 4689 bytes, at `.ana/tmp/worker/0079/live-r2/logs/interactive-E-running.pty`. That capture shows the loaded conversation and the earlier marker, not the print-mode reply. |

The controlled expiry used for the resume-after-expiry claim is the 15:42:00 arm and 15:42:10 expire, not a wall-clock wait with no listener. Print mode still did not fire Stop: those two print resumes wrote user `sessionEnd` and no `stop`. Interactive TUI turns wrote user `stop`.

After the seed, E's jsonl was the seed pair plus `turn_ended`. After the later resumes it held those turns, the post-expiry recall `EPSILON-0079-E`, and the still-running reply `RUNNING-PROBE-0079`. It was not empty. `store.db` sha256 changed from `89a2318c76452be80e1d743f163f3dd96623b2b05604aa06985c6b5501238362` after seed to `a4db120e8c4644c4c96552a523e653b78f360975d2edf1c5a30eb9ac202ee433` after the later resumes, and the store was not empty.

This round did not recapture `cursor-agent ls` or IDE `state.vscdb` keys after E. The earlier live round already recorded picker counts for A/B/C. D and E chat folders and transcripts were cleaned. Age-check chat C was left in place.

This round spent more than a few short turns: D's nested interactive seed, then E's standalone seed, armed resume, post-expiry interactive resume, print resume after expiry, and print resume while the interactive process stayed up. User `~/.cursor/hooks.json` fired `beforeSubmitPrompt` and `stop` on the interactive turns.

### Reporting bar after the follow-up

- **After controlled expiry:** Stop listener ran, waited about 10 seconds, logged expiry, then `--resume` of the same CLI id recalled `EPSILON-0079-E`. Tested works in CLI.
- **Still-running process:** PTY transcript kept. Print resume succeeded while that interactive process was alive. Tested works in CLI.
- **Hours/days old:** still deferred on C.

IDE-origin ids are recorded in [cursor-ide-resume-experiments.md](cursor-ide-resume-experiments.md).
