---
name: agent-inbox
description: Use when the conversation channel rules say inbox (left for later, unattended, or a report), or when leaving Tiago something to read away from the computer. Every question and report must stand alone on its page — context included, easy to digest, with an image, video, animation, or interactive UI when that helps, and that visual does not replace the material. When the session is attended and the channel is inbox, also put a short card in chat; record whichever way he answers. Do not copy an in-the-moment chat decision into the inbox. The inbox delivers its answers back to this session, even after it exits.
---

# agent-inbox

The inbox is where agents leave Tiago questions and reports. He answers on its web page (or by Telegram, for urgent ones), and the inbox delivers the answer back to the session that asked: a message into a live session, or a resume of one that exited.

## When to use it

Ask in the inbox when the `conversation` skill's channel table says inbox — not for every attended decision:

- **Unattended** (script / autopilot): always inbox via `--script`.
- **Attended, left for later:** he may open it on a tablet away from the desk, the material is long, or he must see something. File the ask with the material on the page; chat gets a short card + link.
- **Attended, short text** resolved in the moment, material already in the reply: **chat only**. Do not copy that decision into the inbox. Drift asks stay chat-only too.
- Use a post for a result he should read later: a run summary, what you found, what is blocked. A report follows the same stand-alone bar as a question.
- Do not ask about something you can decide yourself or look up.

## Self-contained entries (questions and reports)

Every ask and every post stands alone on its page. He may open it on a tablet at a time he is not at the desk, with no chat scrollback and no repo open. Introduce him into the topic, then give the necessary material — not everything you know. Make that material easy to digest.

**Necessary, not maximal.** Self-contained means the thing he must decide or read is in the entry (`summary` and `detail`), not only pointed at. It does **not** mean paste the agent's scratchpad. Leave out frontmatter dumps, branch and worktree paths, config key names, and other mechanism unless that *is* the decision. A link, a path, an id, or "see the changelog / the backup / the issue / the tmp file" without the judged text is still not enough.

**Shape.** `title` is the question (one line). `summary` is two or three plain sentences that introduce what happened and why it matters — enough to orient him before the detail. `detail` holds only what the decision turns on (the prompt, the diff, the wording, the list, or the short facts) plus consequences the option labels do not already say, and your recommendation with one sentence of why. Spell ids out next to their names ("issue 0010, the Now page banner"). Option labels stand on their own.

**Do not re-list `control` options in `detail`.** The page already shows them as radios (or Telegram buttons). Restating `- approve (a): …` under the form is noise. Put costs that the labels miss into `detail` in prose, or into each option's `description`.

For a report, the necessary material is what he needs to understand the result without opening anything else (what ran, what failed and the actual output, what is blocked and why) — still without a field dump.

**Specimen (bad → good, mechanism dump).** A real ask once put this in `detail`: "Frontmatter today: state review, reviewVerdict pass, branch tn/feat/…, worktree ../…. shipMode: ship" and then re-listed the three radio options, with no picture of the banner being approved. The clear version: a three-sentence summary of the pass and why ship is waiting; a short detail on what approve vs re-review does; a screenshot or html of the banner via `--attach` or `--html-file`; options only in `control`.

## Craft (organization on the page)

Channel picks *whether* to use the inbox; craft is *how the page is written* once you do.

1. **Material on the page.** Put the judged text in `summary` / `detail`. Do not file an ask or a report whose real payload is "see `tmp/….md`" or a chat scrollback pointer.
2. **Easy to digest.** Use the resource that helps him take the page in on a tablet: a screenshot or clip (`--attach`), a YouTube or Vimeo embed (`--embed`), or an animated or interactive page (`--html-file`, scripts run inside the sandbox). The visual serves the reading. It does not replace the text he must judge. Comparing prose or reply styles: the full arms stay in `detail` under clear headings. A figure beside those arms is right when it organizes the choice; a diagram in their place is not. Comparing a layout, icons, or a UI: the picture is required (see Pictures).
3. **Ask only when readable.** Do not expect a radio answer until the compared material is on the entry (include it in the first ask, or `update` / `reply` before treating it as answerable).
4. **Organization over chrome.** Structure so he can scan and pick. Mid-flight HTML swaps without a stable “here is what you are judging” block make it worse.
5. **Dispatch `inbox-craft` when the page needs craft.** Long tablet material, interaction (tabs, accordion, charts), Visual Explainer, or envelope-first HTML: hand a brief to the `inbox-craft` skill (subagent). It returns a draft; **you** review facts and send. It authors the custom HTML; you own the send. Do not invent a second theme inside the frame — sit on the inbox ground unless the color or layout is what he is judging. The UI is mobile-friendly and the content column can use the full width beside a collapsible list — craft must design for phone width and for that wide column, and must not push Send/Review below a wall of duplicated text.

**Specimen (bad → good, prose compare).** Bad: title asks which reply style to keep; `detail` points at `tmp/0062-style-ab-test.md` and a diagram stands in for the four wordings; radios fire before the arms are on the page. Good: `detail` has four short headed arms (A–D) with the full wording to judge, recommendation in one sentence, options only in `control`. A figure may sit beside the arms when it organizes them. Fixtures: `tests/fixtures/ask-prose-compare-bad.json` and `ask-prose-compare-good.json`.

## Ask in chat when the channel is inbox

When conversation's table says inbox and the session is attended:

1. Ask through the inbox (below) and keep the `entry` id and the `url` it prints.
2. Ask the same question in the chat as a decision card, the short form the `conversation` skill defines: its topic, the question, why it matters, the option ids with one-letter aliases, your recommendation, what you do next, and the link to its page, so he can answer either way. At most two cards per reply; any more are asked in the inbox only (see `conversation`). Do not use a blocking question tool (such as AskUserQuestion) for it: an inbox answer cannot close that dialog.

   ```
   - F1. *Registry refactor › Deploy order.* Merge the registry refactor before the inbox restart? CI is green; restarting first keeps the old board until the next deploy. Answer `merge` (m) or `restart` (r). Recommended: `merge`, because one restart picks up both. Next: merge, then restart the inbox. https://…:8444/e/ib-xxxx
   ```
3. End your turn.

Skip this section for chat-only attended decisions (no inbox entry) and for unattended `--script` asks (no chat).

Then exactly one of these happens:

- **He answers in the chat.** Record it, so the inbox, its page and Telegram show it as answered:

  ```bash
  agt inbox answer ib-xxxx --value <option id> --via chat          # --comment "..." for anything else he said
  ```

  A chat answer is marked delivered at once; nothing is sent back to you. If this fails with `already answered via telegram: ...` (or `via web`), he answered there first: that answer wins, so use it and tell him in the chat.
- **He answers in the inbox or on Telegram.** The answer arrives in this chat as a message (see "After asking"). Say in one line what he answered and carry on. Do not record it again.

For `multi`, repeat `--value` once per option. For `text`, `--value` is his words. For `approve`, `--value approve`, or `--value revise` with his reason in `--comment`.

Cursor: the inbox cannot reach an open Cursor chat (research 2026-12-06: no supported IDE inject by conversation id; see `modules/registry/docs/cursor-live-delivery.md`). An inbox answer resumes the conversation as a separate headless run, so in Cursor the chat answer is the reliable path while he is at the IDE.

## Who is asking

Pass your engine and your own session id, so the answer can find you. Read the id from the environment, never guess it from the directory:

| Engine | `--engine` | `--session-id` |
|---|---|---|
| Claude Code | `claude` | `$CLAUDE_CODE_SESSION_ID` |
| Codex | `codex` | `$CODEX_THREAD_ID` |
| Cursor | `cursor` | `$CURSOR_CONVERSATION_ID` |

An ask needs `--engine` and `--session-id`. The one exception is an asker that should never be woken, such as a script or an orchestrator that resumes its own agents: it passes `--script <name>` instead, and either blocks with `--wait` or reads the answer later with `agt inbox get <id>`. The inbox also records, with no flag, whether the asker is attended: unattended in an ana run (`ANA_RUN_DIR` set) or when `CLAUDE_CODE_SESSION_ATTENDED` is `0`, attended when it is `1`, unknown otherwise.

## Ask

Request JSON on stdin. `title` is the question, one line. `control` says how he answers.

```bash
cat <<'JSON' | agt inbox ask --engine claude --session-id "$CLAUDE_CODE_SESSION_ID"
{
  "title": "Merge the registry refactor before the inbox restart?",
  "summary": "CI is green. Restarting first keeps the old board until the next deploy.",
  "control": {"type": "choice", "options": [
    {"id": "merge", "label": "Merge now, then restart", "recommended": true},
    {"id": "restart", "label": "Restart first, merge after"}
  ]}
}
JSON
```

It prints `{"entry": "ib-xxxx", "state": "open", "url": "https://…/e/ib-xxxx"}`. Keep the id and the link.

Controls:

- `{"type": "choice", "options": [...]}`: pick one. 2 to 6 options, each `{"id", "label"}`, optional `"description"`, `"recommended": true`, `"default": true` (one at most). Do not use `other` as an option id. The web page adds an Other radio; sending it requires a comment, closes the question, and the answer value is `other`. A comment with no option selected is the same answer. The comment on the entry is the reply. Read it from the entry (`agt inbox get`), not from the topic log, which records the value only. Telegram shows the asker's options as buttons and does not add Other.
- `{"type": "multi", "options": [...]}`: pick several. Same options.
- `{"type": "text", "size": "short"}` or `"long"`: free text.
- `{"type": "approve"}`: Approve, or Revise with a required reason in the comment. Telegram shows an Approve button.

Optional fields:

- `summary` and `detail` render as Markdown. Raw HTML in them is shown as text.
- `html` is a picture shown in a sandboxed frame above the answer (see "Pictures"). Pass a file with `--html-file`.
- `--attach [NAME=]PATH` (CLI flag, not JSON): store an image, video or audio with the entry; the page shows it. Prefer this for a real screenshot of a UI.
- `priority`: `normal` (default) waits in the inbox with no push. `urgent` pushes a Telegram card at once, day or night: Telegram is for emergencies, so use it only when something is broken or blocked and cannot wait for him to look. `low` is for posts nobody needs to see soon.
- `source`: `{"kind", "ref", "url"}`, a link back to what the question is about.
- `expires_at`: an ISO time with an offset, after which the question closes.
- `topic`: a topic id (`tp-xxxx`, from `agt registry topics`). You rarely need it: with `--engine` and `--session-id` the inbox records your session's intent and topic by itself, and shows them on the entry. Any asker can pass it to file the question under that discussion, and it wins over your session's own topic. An unknown id is exit 1.

Apply "Self-contained entries" and "Craft" above. The summary and detail are the card's long form for a later read on a tablet: introduce the topic, include the material and the recommendation — not a second copy of the radio options. The `conversation` skill owns the channel table and the short chat card; this skill owns the entry's clarity bar.

Before you send, draft the JSON and run this skill's `scripts/check-ask-clarity` on it (add `--attached` when you will pass `--attach`). It flags a long summary, mechanism dumps, options restated under the radios, a visual topic with no picture, a file-pointer-only detail, and a prose A/B whose arms are missing from the page — not a density contest; a pass means none of those habits showed up, not that the ask reads well.

## Pictures

He may read this page later, away from the computer. A visual is how the entry becomes easy to digest, not a special case.

**Required** when the decision is about something he sees: a banner, layout, mockup, side-by-side UI, icon grid, or screenshot of a real page. Without the picture he is approving a description.

**Use one when it helps** a longer ask or a report: the screenshot of what ran, a short clip, an html page that animates a change or lets him click an option. Skip a decorative diagram that restates a one-line fact. For a prose compare, keep the arms in `detail`; add a figure only when it organizes those arms.

How to attach it:

- `--attach` — image, video, or audio stored with the entry. Prefer this for a real screenshot or a clip.
- `--embed NAME=URL` — a YouTube or Vimeo player.
- `--html-file` / `html` — a mock, animation, or interactive page in the sandboxed frame (scripts run; it cannot reach the inbox, submit the form, or record the answer).

The answer is still the control below the frame. The retired `visual-ask` path is not used; inbox + `html` is the interactive surface.

A new version is a reply that carries the page: `agt inbox reply ib-xxxx --text "Moved the legend to the left." --html-file v2.html`. The frame always shows the newest version. If he has started typing an answer, the open page swaps the picture and the conversation in place and keeps what he typed. `agt inbox update` with `html` replaces the page the same way, without a message in the thread.

**Click bridge.** Add `"bridge": true` to a `choice` or `multi` control, and mark elements in the page with `data-choice="<option id>"`. A click on one pre-selects that option below; it never sends. The page accepts the click only from this entry's frame and only for one of your option ids. Use it when the picture is the choice: a grid of variants, or "click the part that looks wrong" with each part an option. A mockup with labelled options (A, B, C) keeps a normal choice without the bridge: the labels are already the choice, and the radio buttons are clearer on a phone.

## After asking

End your turn, or keep working on something that does not need the answer. Do not poll.

The answer arrives as a message like this:

```
Inbox answer for ib-xxxx ("Merge the registry refactor before the inbox restart?"): merge
{"entry": "ib-xxxx", "event": "answer", "value": "merge", "comment": null, "via": "telegram", ...}
```

If you exited, the inbox resumes you with that message (Claude Code comes back with the permissions it was launched with). Read `value`, and `comment` when there is one, then carry on.

`--wait` blocks until the answer comes instead, for up to 30 minutes (`--timeout` seconds). It exits 0 with the answer, or 5 on timeout. On timeout the question stays open and switches to the resume path, so stop and let delivery wake you.

## Follow-ups

Tiago can add a follow-up to an open question. It arrives the same way, as `"event": "followup"` with its `text` and `seq`. Answer an ordinary follow-up with a reply.

A follow-up that says he cannot answer from the page, or that asks for the missing material or a simpler version, means the entry failed. Update this same entry (below). Put the missing material in `detail`, and rewrite `summary` when he asked for a simpler version. Do not point at a file, and do not open a second question. `revise` only changes the choices. A thread reply changes only the picture, and only when it carries `--html-file` (see "Pictures").

```bash
agt inbox reply ib-xxxx --text "Yes, CI ran on the merge commit."
agt inbox wait ib-xxxx --after <seq>    # only if you are waiting in the foreground
```

## Unattended agents

An unattended agent runs with no chat and must never be woken by the inbox: for example, an agent the ana autopilot starts with `claude -p`. A wake resumes the session with its saved launch flags, or with `--dangerously-skip-permissions` when none were saved, which can drop the tool limits its launcher gave it. So it asks differently:

- Ask with `--script <name>` (ana uses `--script autopilot`) and pass neither `--engine` nor `--session-id`. The inbox wakes any ask that carries a session id, even with `--script`.
- An ana agent names itself on `agt inbox ask` and `agt inbox post` with `--agent <name>` and `--item <id>`. In an autopilot run they default to `ANA_AGENT` and to the one item the run claimed, so pass `--item` when the run claimed several items or the entry is about another one. An agent a chat session dispatched has no `ANA_*` environment, so it passes both. They only name the sender on the entry: they are not a delivery target, and the inbox still never wakes the run.
- Skip "Ask in chat when the channel is inbox": there is no chat to ask in, so ask only in the inbox.
- **The task cannot go on without the answer:** add `--wait`. Exit 0 with `"event": "answer"` is the answer. Exit 0 with `"event": "followup"` is a follow-up: if it asks for the missing material or a simpler version, `agt inbox update` (see "Update a question"), otherwise `agt inbox reply`, then `agt inbox wait <id> --after <seq>`. Exit 4 means the question closed (expired, withdrawn or superseded). Exit 5 is the timeout: the question stays open. Write the entry id in your report and end; whoever launched you resumes you once `agt inbox get <id>` shows `answered`.
- **The task can go on without it:** ask without `--wait`, write the entry id in your report and carry on. A later run reads the answer, and any follow-up left in the thread, with `agt inbox get <id>`:
  - `thread` is a list of `followup` and `reply` events in order, each with an increasing integer `seq` plus `type`, `text`, `via`, and `at`.
  - To find new follow-ups without re-handling earlier ones, filter `thread` to `type == "followup"` with `seq` greater than the last handled sequence (`0` when none has been handled yet; an ana item tracks this in `inboxFollowup`), and handle them in `seq` order.
  - Use `agt inbox update <id>` when the follow-up asks for missing material or a simpler version (such as More info or Simplify), or `agt inbox reply <id> --text "..."` for other questions, then record the highest handled `seq` (the autopilot records it before launching the run).

A good question is the same either way: one decision per question, a clear introduction and the necessary material in the entry (see "Self-contained entries"), a picture when it is visual, options only in `control` with your recommendation marked `recommended`, and the reason in the summary or detail.

## Update a question

More info and Simplify on the question page send a follow-up and leave the question open. The page he is reading changes only when you update the entry. Send the new text as JSON on stdin. A field you omit stays as it is. Title, summary, and detail must be text; title is one line. Html is the picture, from the JSON or from `--html-file`.

```bash
cat <<'JSON' | agt inbox update ib-xxxx
{"detail": "the text he is judging, in full", "summary": "the short version, rewritten"}
JSON
```

It prints `{"entry", "event": "update", "fields"}`. The question stays open. A closed question is a conflict: the page he would have read is already gone.

## Change or cancel a question

```bash
agt inbox revise ib-xxxx --control '{"type": "choice", "options": [...]}'   # new options
agt inbox withdraw ib-xxxx                  # no longer needed
agt inbox supersede ib-xxxx --by ib-yyyy    # a newer question replaces it
agt inbox get ib-xxxx                       # current state and answer, as JSON
```

## Reviews

The **Review** button on an entry saves how that ask/report read (Postgres `agent_inbox.reviews`: verdict, note, tags). It does not wake the asker. That feedback is internal craft signal — not ana’s issue-review flow. To pull those points and turn them into work, use the `inbox-reviews` skill (its `scripts/list-reviews`, not a public inbox CLI).

## Post

A post is information, with no answer. It takes the same `title`, `summary`, `detail`, `html` and `priority` (default `low`), and no control. Only an `urgent` post reaches Telegram.

Apply "Self-contained entries" and "Craft" the same way as for a question. The title names what happened. The summary is two or three sentences he can skim. `detail` holds what he would need to read the report on a tablet, away from the computer: the result, the failure output, the blocked reason — not only a pointer to a log or issue. Add a screenshot, clip, or html page when that makes the result easier to see. A decided-and-veto post includes the decision and why, so a veto does not need the chat.

```bash
echo '{"title": "Nightly run: 3 tasks done, 1 blocked", "summary": "...", "detail": "..."}' \
  | agt inbox post --engine claude --session-id "$CLAUDE_CODE_SESSION_ID"
echo '{"title": "Backup finished", "summary": "..."}' | agt inbox post --script nightly-backup   # a script with no session
```
