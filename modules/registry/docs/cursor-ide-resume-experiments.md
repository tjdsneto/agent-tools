# Cursor IDE-origin resume experiments — 2026-12-21

Attended session `8e8042d1-fa19-405b-a863-a5920a6b3267`. Inbox scheduling answer `ib-byzu`: `after-ship`. CLI-origin baseline: [cursor-cli-resume-experiments.md](cursor-cli-resume-experiments.md). Earlier IDE delivery research: [cursor-live-delivery.md](cursor-live-delivery.md).

This matrix asks whether a chat that started in the Cursor window can later be continued by `cursor-agent --resume` in that same visible conversation, with the earlier context still there.

## Versions and setup

- Cursor IDE `3.35.12`
- Cursor Agent CLI `2026.12.15-99da7c2`
- Disposable workspace: `/Users/tjdsneto/cursor-0080-ws`
- Before the first resume, `~/.cursor/chats` (60 folders) was copied to `/Users/tjdsneto/cursor-chats-backup-0080-20261221-161616` and again to `/Users/tjdsneto/cursor-chats-backup-0080-resume-20261221-164642`
- Disposable IDE artifacts were copied under `.ana/tmp/0080/` before resume
- A first seed pair landed in `/Users/tjdsneto/cursor-0078-ws` and was left unused
- No Cursor restart. User hooks were not edited. Main checkout had no project hooks

A log-only project hook in the disposable workspace recorded ids. It did not inject follow-ups.

## Ids each surface exposed

| Surface | Id type | Value | How it was read |
| --- | --- | --- | --- |
| classic | conversation / session | `a1e189d2-4425-4274-8c5e-fca792153342` | hook `conversation_id` and `session_id`; classic jsonl path; `composerHeaders` |
| classic | per-request generation | `c34bdb29-65c6-4ebc-b758-8fbbabcb9bdc` | hook `generation_id` on the seed turn |
| Agents/Glass | conversation / session | `0b8d0ee4-0712-4031-b302-9baee52bc02c` | hook `conversation_id` and `session_id`; Agents transcript under `~/.grok/agent-host-daemon/` |
| Agents/Glass | per-request generation | `090dee1e-e7ce-435d-a479-35da74fe0801` | hook `generation_id` on the seed turn |

Classic hooks reported `cursor_version: 3.35.12` and wrote `~/.cursor/projects/Users-tjdsneto-cursor-0080-ws/agent-transcripts/a1e189d2-4425-4274-8c5e-fca792153342/`. Agents hooks reported `cursor_version: headless` and `transcript_path: null`. The Agents seed lived in the Grok agent-host transcript, not in the classic composer store, until later reopen. Neither seed id was in `~/.cursor/chats` before resume.

Seed markers: classic `CLASSIC-0080` at 19:45:33Z; Agents `GLASS-0080` at 19:45:58Z.

## Resume attempts

Each resume used `cursor-agent --resume <id> --trust --model auto -p` from the disposable workspace. The first classic attempt without `--trust` exited 1 with a workspace-trust prompt and wrote no turn. Later attempts used `--trust`. The prompt asked the model to recall the earlier marker.

| Time (UTC) | Target | CLI result | CLI / headless history | Visible chat | App list |
| --- | --- | --- | --- | --- | --- |
| 19:47:16 | classic conversation id, no `--trust` | exit 1, trust required | unchanged | not observed yet | not observed yet |
| 19:47:22–19:47:37 | classic conversation id | exit 0; stdout said no earlier marker | same id gained a CLI chat folder; classic jsonl replaced by the resume turn only | still showed only `CLASSIC-0080` | later list still showed the original classic title |
| 19:47:40–19:47:51 | Agents conversation id | exit 0; stdout said no earlier marker | same id gained a CLI chat folder and a classic-style jsonl with only the resume turn; Agents seed transcript stayed | still showed only `GLASS-0080` | later list still showed the original Agents title |
| 19:54:03–19:54:15 | classic generation id | exit 0; stdout said no earlier marker | new CLI chat `c34bdb29-…`; original classic transcript unchanged by this attempt | not rechecked after this attempt | generation-id chats were absent from the later list screenshot |
| 19:54:19–19:54:29 | Agents generation id | exit 0; stdout said no earlier marker | new CLI chat `090dee1e-…` | not rechecked after this attempt | generation-id chats were absent from the later list screenshot |

After the conversation-id resumes, Tiago reopened both chats and reported that nothing changed. Classic close logged `sessionEnd` with reason `user_close`. Composer bubbles still held the seed texts. The overwritten classic jsonl was restored from the pre-resume copy after that observation.

The chat-list screenshot shows `Classic-0080 reply constraint` and `Glass-0080 response code` under `cursor-0080-ws`. It does not show a new row for the resume turns.

Screenshots: `cursor-ide-resume-shots/classic-visible-after-resume.png`, `glass-visible-after-resume.png`, `chat-list-after-resume.png`.

## Reporting bar

- **Unsupported by docs found:** continuing an already-visible IDE chat by CLI resume into that same window.
- **Community exists:** per-id `cursor-agent --resume`.
- **Tested in CLI:** conversation ids and generation ids were accepted. None recalled the IDE seed marker. Generation-id resume created new CLI chats.
- **Appears in app:** the original IDE chats stayed in the list. The resume turns did not appear as updates to those rows.
- **Resumes the same visible session:** not observed. The windows kept the seed and did not show the CLI continuation.
- **Clobber:** classic conversation-id resume replaced the classic jsonl with the resume turn only. That is a failure, not a continuation. Composer bubbles still held the seed, and the visible classic chat matched those bubbles.

Empty or overwritten history is not success. A new CLI chat is not delivery to the original visible conversation.

## Comparison with the cooperative wait path

0078 showed that a live Stop-hook listener can continue the same visible chat with a later turn, including two chats in one workspace. That path needs the chat to still be running its hook pipeline.

This resume matrix did not reproduce that visible continuity. After a listener expires, CLI resume of the IDE conversation id is not a measured fallback for getting the earlier context back into the open window. It also risked overwriting the classic transcript file. No other fallback is proposed from this run.

## Cleanup

Removed the disposable log hook. Removed the CLI workspace hash and generation-id transcripts created by the resumes. Restored the classic seed jsonl. Left the disposable IDE chats in place. All 60 original `~/.cursor/chats` folder names were still present. After cleanup the live folder count was 60 again.

Nothing was installed globally. A production path would still need a way to address the visible IDE conversation; this CLI resume did not provide that.
