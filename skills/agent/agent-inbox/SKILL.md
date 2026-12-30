---
name: agent-inbox
description: Use when the conversation channel rules say inbox (left for later, unattended, or a report), or when leaving Tiago something to read away from the computer. Every question and report must stand alone on its page for a reader who remembers nothing — in plain educational words, with everything the answer depends on open above the answer and only extra background folded. What he must see or hear sits right above the options; judging several things or comparing gets its own interactive HTML page, built the first time it is asked. Draft every question through inbox-craft. When the session is attended and the channel is inbox, also put a short card in chat; record whichever way he answers. Do not copy an in-the-moment chat decision into the inbox. The inbox delivers its answers back to this session, even after it exits.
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

## Build the page for the question

Tiago, 2026-12-24 (translated from Portuguese): "the agent has to think about the best way to present this question: how can I make the best answer easy?" So before you write a field, work out what he has to do to answer: what he must know, see or hear, and in what order. Then pick the form that puts it in front of him, the first time you ask:

| To answer, he | The form |
|---|---|
| decides one thing from facts | plain fields: `summary`, `digest`, options |
| decides one thing he has to see or hear | plain fields, with the clip, sound or picture inline in `digest`, right above the options |
| judges several things; compares takes, looks or versions; needs a zoom, a slower speed or a switch; sets a level; puts a list in order | an HTML page (`--html-file`), which shows right above the answer |

**One decision, one control.** Find the judgment that decides, and make it the control. A yes or no is a `choice` he taps. Leave out every mark that decides nothing: it turns a tap into a text he has to write or paste. When a record needs those marks, they are a question of their own.

Marks over the same material that decide together are one question with one page. Two decisions that need different material are two questions.

**An inline clip** is a file from `--attach`, placed with `![what to look or listen for](artifact:NAME)`. Cut it to the moment, with a second or two before and after, and say in the caption which seconds matter, counted in the clip's own time.

**An HTML page** is, in Tiago's words (2026-12-27, translated), "a specialized page for that question, made to measure, to ask it and get the best possible answer". It puts each thing next to the question about it:

| He has to | The page gives him |
|---|---|
| judge findings or moments | one screen each: the clip looping at that moment, enlarged or slowed so he can see it, and two or three answers in the words of what he sees |
| choose between takes, voices or looks | one player or frame that switches between them at the same moment, and the pick |
| set a level, a limit or a price | steps or a slider that show or play the effect of each value |
| order or pick from many | a list he moves or ticks, which writes the answer |
| approve a design or a flow | the before and the after, one step at a time, with the change marked |

`inbox-craft` picks the form and builds the page. Its `references/question-page.md` has the steps, the limits and a tested page to start from.

## Write for a reader who remembers nothing (questions and reports)

Every ask and every post stands alone on its page. Write it for the worst case. He has just woken up and his head is empty. He remembers nothing about the project, the task, the problem, or what he answered before. A question arrives about one specific problem, and he must choose. He may be on a phone or a tablet, away from the desk, with no chat scrollback and no repo open. Before he can choose, the page must bring him back in: what was being done, in what context, and what problem this question comes from.

You are the worst judge of what he is missing, because you have the context. So draft every question through `inbox-craft` (see "Craft"). The crafter starts without your context and reads your brief cold.

### What is visible, what is folded

Tiago, 2026-12-24 (translated from Portuguese): "the information I need to answer the question has to be visible, without my having to open accordions. Accordions are for extra information, for context one level up or one level before. But the question, the data for the question, the images, everything that helps me answer in the way that gives the best result, has to be visible, and organized in the order that makes sense."

The page draws the fields in this order. Each fact has one place, the field whose job it is:

| Field | He sees it | Its job |
|---|---|---|
| `title` | open | the question he answers |
| `links` | open, as buttons | each page he must open to answer |
| `summary` | open | what was being done, what came up, and what waits until he answers |
| `digest` | open | what decides: the thing he judges (its text, clip or picture), the facts that make one option better, and your own reading with how sure you are |
| `context` | folded, under "Remember the context" | the level above and before: the goal of the work, earlier steps and answers in plain words, the terms |
| `detail` | in the same fold, after `context` | one level deeper, for when he wants to check: method, evidence, paths, commands, rollback |
| `html` | open, right above the answer | the page he works through |
| `control` | the answer | the options, each with what it leads to in its `description` |

A page has one fold, and only `context` and `detail` go in it. Every picture, clip and sound is open, and shows once, where you place it (see "Pictures").

- **The open part comes in two sizes.** Little: title, summary and options, when those hold everything. Or a lot, well digested: a `digest` he can scan, with the thing he judges first, then a small table or three to six bullets.
- **The options answer the title.** "Keep the new check?" gets "Keep it" and "Leave it on trial", not "Caught" and "Not caught".
- **The open part talks about the subject.** Its sentences are about the work and the choice. The page needs no directions, because what he needs is already in front of him.
- **`context` is the reintroduction,** so a question always has one. **`detail` is optional:** leave it out when nothing deeper is left to say.

**Then cover the fold and answer.** Read only the open part, top to bottom, as him. A fact you needed from `context` or `detail` moves up. A fact that is now in two places stays in the open one.

The background goes in the `context` field. Do not open `detail` with a `## Context` heading. Older entries did that, and the clarity checker still accepts it, but a `context` field comes first in the fold and `detail` after it, so he meets the background before the technical part.

### Links he acts on

- An entry about an item names it as its `source`. The page then shows the item as the first button.
- Every page an answer needs him to open (vote, watch, read, approve) is in `links`, with a label that says what he does there.
- A link lands on the thing itself, not on a list he has to search. When no page shows exactly the thing, say so in one sentence and file the gap.
- A link opens on his phone: a tailnet name (`https://ana.home/…`, `https://am-videos.home/…`), never `localhost` or `127.0.0.1`.

### Title

- Ask the decision in one line ending in `?`. Aim for 60 characters and use at most 80.
- Lead with the named work or the outcome Tiago is deciding. Leave off the project prefix and any leading ID. If an ID helps identify the work, put it beside the name. Include pipeline terms only when they are part of the decision.
- Make the title stand alone. Spell out the earlier decision if it matters. Use one language throughout the entry, matching the project or session. Script asks default to English.
- Start the summary with what is blocked or what happens if Tiago does nothing. Use the next sentence or two to name the work and say what came up.
- For a choice, mark one option `recommended` and give its reason in a one-sentence `description`.

### Tone

Educational, like a short tutorial. Simple to digest.

- Plain words. A term he must understand to decide is explained in one clause where it first appears ("a lease, a lock that says which worker owns a step"), or it is replaced ("a throwaway test database", not "disposable Postgres").
- Spell ids out next to their names ("issue 0010, the Now page banner"). An id alone means nothing to a cold reader.
- One idea per sentence. Say the situation before the problem, and the problem before the ask.
- Option labels stand on their own.

### What belongs on the page

**Necessary, not maximal.** The thing he must decide or read is on the page, not only pointed at. A link, a path, an id, or "see the changelog / the backup / the issue / the tmp file" without the judged text is still not enough. It does **not** mean paste the agent's scratchpad: leave out frontmatter dumps, branch and worktree paths, and config key names, unless that *is* the decision.

**The options are only in `control`.** The page already shows them as radios (or Telegram buttons), so a list such as `- approve (a): …` anywhere else is noise. A cost the label misses goes in that option's `description`.

**A design change gets a diagram.** A question that approves a new table, schema, service or flow, or a change in who owns what, carries a before/after diagram (`--html-file`, or `--attach` and inline in `digest`). It shows what exists today and what the change adds. In prose alone he is approving a description he cannot picture.

A report uses the same fields. The open part says what happened and whether he must do anything. `context` says what the work was for. `detail` holds what ran, the failure output, and the blocked reason. He must understand the result without opening anything else.

### Cold-read checklist

The crafter runs it on your brief, and you run it on the draft before you send. An engine with no subagents runs it itself, playing a reader who has never seen this project.

1. From the title and the summary alone, does he know which project and which feature this is about?
2. Does it say what was being done and why, before the problem?
3. Does it say what went wrong, or what changed, that needs him now?
4. Is every term he needs explained where it first appears? Internal names (agents, tables, roles, tools) count as terms.
5. Is every earlier step or answer said again in plain words, never only referred to?
6. With the fold closed, does he have all that the answer depends on: the thing he judges, the facts that make one option better, and what each answer leads to?
7. Is each moment, frame, sound or screen he is asked about right next to the question about it?
8. Can he open, on his phone and from the open part, every page an answer needs, and does each land on the thing?
9. Do the options answer the title, and does everything he is asked change the decision?
10. Is each fact on the page once?
11. Does a design change have its before/after diagram?

A "no" is a gap. Fill it before you send.

**Specimen (bad → good, the answer in a fold).** av-q1741 asked whether a new voice checker had noticed that two spoken lines run together. Everything he saw was the title "Keep the new voice grader, on one deciding call?", a summary that sent him to a section further down, and an empty text box. The clip, the checker's words and the two answers sat in a page under the box (the inbox showed pages there until agent-tools 0191), together with seven clips that decided nothing. Good: the summary says what is being decided. The digest has the clip, the checker's exact words and the two ways to read them. The control is a choice, and each option says what it leads to. Fixtures: `tests/fixtures/ask-answer-in-fold-bad.json` and `ask-answer-in-fold-good.json`. The same failure with other material: `ask-moments-*.json` (questions about moments in films, with the clips in tabs away from the questions), `ask-links-digest-*.json` (a choice to publish findings he was not shown, and `localhost` links) and `ask-decision-in-fold-*.json` (what each answer leads to, in `detail`).

**Specimen (bad → good, cold reader).** A real autopilot ask (am-videos, ib-ahep): title "Approve a separate lease for production picks?", summary "Workers need to retain a production pick between steps and recover it after a crash. I recommend an additive Postgres table for those picks." Its detail went on about leases, worker slots and "disposable Postgres", with no diagram. Tiago answered "I don't understand the question and proposal." The clear version says, open: what a production and a worker are, what goes wrong today when a worker crashes between two steps, that it asks for one new table and changes nothing else, what the table records, and a before/after diagram. In `context`: what a lease is today and why it is not enough. In `detail`: the throwaway test database, the migration and the deploy order. Fixtures: `tests/fixtures/ask-cold-reader-bad.json` and `ask-cold-reader-good.json`.

**Specimen (bad → good, mechanism dump).** A real ask once put this in `detail`: "Frontmatter today: state review, reviewVerdict pass, branch tn/feat/…, worktree ../…. shipMode: ship" and then re-listed the three radio options, with no picture of the banner being approved. The clear version: a three-sentence summary of the pass and why ship is waiting; the banner's screenshot inline in `digest`; options only in `control`, each with what it leads to.

## Craft (organization on the page)

Channel picks *whether* to use the inbox; craft is *how the page is written* once you do.

1. **Material on the page.** Put each part in the field whose job it is (see "What is visible, what is folded"). A local path can accompany the material as a reference. Check that the entry makes sense on a device without access to your files or chat history.
2. **Easy to digest.** A question gets the page it needs (see "Build the page for the question"). A report uses the resource that helps him take it in on a tablet: a screenshot or clip (`--attach`), a YouTube or Vimeo embed (`--embed`), or an animated or interactive page (`--html-file`, scripts run inside the sandbox). The visual serves the reading. It does not replace the text he must judge. Comparing prose or reply styles: put the full text of each reply in `digest` under its own heading. A figure beside those arms is right when it organizes the choice; a diagram in their place is not. Comparing a layout, icons, or a UI: the picture is required (see Pictures).
3. **Ask only when readable.** Do not expect a radio answer until the compared material is on the entry (include it in the first ask, or `update` / `reply` before treating it as answerable).
4. **Organization over chrome.** Structure so he can scan and pick. Mid-flight HTML swaps without a stable “here is what you are judging” block make it worse.
5. **Draft every question through `inbox-craft`.** Attended or unattended, short or long: hand a brief to the `inbox-craft` skill (a subagent). The brief carries the context it cannot know (see the skill's `references/brief.md`): the project, the goal, the problem, what happened before, the terms. The crafter reads it cold, asks you for what a reader with no context would miss, and returns a draft of every field. **You** check the facts, run the cold-read checklist and send. It authors any custom HTML; you own the send. An engine with no subagents writes the draft itself and runs the cold-read checklist on it. A report goes through the crafter too when it is long or visual. Do not invent a second theme inside the frame — sit on the inbox ground unless the color or layout is what he is judging. The UI is mobile-friendly and the content column can use the full width beside a collapsible list — craft must design for phone width and for that wide column, and must not push Send below a wall of duplicated text.

**Specimen (bad → good, prose compare).** Bad: title asks which reply style to keep; `detail` points at `tmp/0062-style-ab-test.md` and a diagram stands in for the four wordings; radios fire before the arms are on the page. Good: `digest` has four short headed arms (A–D) with the full wording to judge, recommendation in one sentence, options only in `control`. A figure may sit beside the arms when it organizes them. Fixtures: `tests/fixtures/ask-prose-compare-bad.json` and `ask-prose-compare-good.json`.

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
  "summary": "The inbox cannot show the updated list of live sessions until it restarts. The agent-tools registry refactor has passed CI and is ready to merge.",
  "digest": "The inbox reads the registry once, when it starts. So after the merge it keeps showing the old list of sessions until it restarts.",
  "context": "The agent registry is the list of live agent sessions, and the inbox uses it to say which session asked each question. The refactor makes that list show each session's name next to its id.",
  "control": {"type": "choice", "options": [
    {"id": "merge", "label": "Merge now, then restart", "recommended": true, "description": "One restart picks up both changes."},
    {"id": "restart", "label": "Restart first, merge after", "description": "Needs a second restart once the merge lands."}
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

- `summary`, `context` and `detail` render as Markdown. Raw HTML in them is shown as text.
- `context` shows folded under "Remember the context", below the summary and the digest. The Telegram card does not quote it; it links to the page. `detail` follows it in the same fold, on a question and on a post, however short it is. On a post the fold comes last, and is named "Full report" when it holds a `detail`. `update` accepts `context` too.
- `links`: the pages he must open to answer (a voting page, the films, the item), at most 6, each `{"label": "Vote the 20 pairs", "url": "https://…", "note": "the 20 pairs of this test, blind"}`. `label` is one line of up to 60 characters, `url` is HTTP(S), and the optional `note` is one line of up to 120. The page draws them as large buttons right under the title, after a button for the `source` item (so do not repeat that item's link here), above the answer and never folded, and an urgent question's Telegram card lists each label and URL. Anything else is refused, naming the field. `update` and Improve accept `links`; an empty list removes them.
- `digest`: Markdown, rendered like `detail`, holding the material the options act on in digested form: the findings he would publish, the change he would approve, a small table of the evidence. The page shows it open under the summary and above the answer, never folded, so an option such as "Publish the findings as drafted" never acts on text he has not been shown. `detail` stays the deeper reference, in the fold. `update` and Improve accept `digest`; an empty one removes it.
- `html` is a page or picture shown in a sandboxed frame (see "Pictures"). Pass a file with `--html-file`. It shows open, right above the answer. The older `"picture": "asked"` key is still accepted and no longer needed.
- `![caption](artifact:NAME)` in `digest` (or `detail`) draws an attached image inline, and an attached video or sound as a player, with the caption under it, so each question can carry its clip or frame right under the sentence that asks about it. `[text](artifact:NAME)` stays a link.
- `--attach [NAME=]PATH` (CLI flag, not JSON): store an image, video or audio with the entry; the page shows it. Prefer this for a real screenshot of a UI.
- `priority`: `normal` (default) waits in the inbox with no push. `urgent` pushes a Telegram card at once, day or night: Telegram is for emergencies, so use it only when something is broken or blocked and cannot wait for him to look. `low` is for posts nobody needs to see soon.
- `source`: what the question is about. Use `{"kind":"ana-issue","project":"agent-tools","id":"0099","title":"Every inbox question names the project and issue it is about"}`. The other kinds are `github-issue`, `github-pr`, and `file`. An optional HTTP(S) `url` makes the reference clickable. The inbox links an `ana-issue` source to the item's page in the ana panel by itself, so you need not pass `url` for one; a `url` you pass wins. Use the issue's own project and title even when the asking session is in another project. The earlier `{"kind","ref","url"}` shape is still accepted on asks and posts: an issue reference such as `{"kind":"ana-issue","ref":"am-videos/0200"}` joins that issue's other questions, and any other reference shows as its text.
- `expires_at`: an ISO time with an offset, after which the question closes.
- `topic`: a topic id (`tp-xxxx`, from `agt registry topics`). Pass it to file a question under a named discussion. With `--engine` and `--session-id`, the inbox also has the session's own context. The asking intent appears on the entry page when it adds context. An unknown named topic is exit 1.

Apply "Write for a reader who remembers nothing" and "Craft" above. The entry is the card's long form for a later read on a tablet: it brings him back into the topic and includes the material and the recommendation. The `conversation` skill owns the channel table and the short chat card; this skill owns the entry's clarity bar.

Before you send, draft the JSON and run `scripts/check-ask-clarity`. Add `--attached` for a visual attachment or `--text-attached` for an attached text file. The checker flags common [title](#title) problems, thin context, long summaries, mechanism dumps, repeated options, missing pictures, local paths standing in for content, reply comparisons that send the reader elsewhere for the full replies, and an answer he cannot give from the open part: a text that sends him to a part the page no longer has, a recommendation or a consequence inside the fold, an option that acts on material he was not shown, a moment with no clip next to it, and a missing or `localhost` link. `agt inbox ask` prints these warnings to stderr and still sends the entry. Reports use the body checks. Run the cold-read checklist even when the checker passes.

## Pictures

He may read this page later, away from the computer. A visual is how the entry becomes easy to digest, not a special case.

**Required** when the decision is about something he sees: a banner, layout, mockup, side-by-side UI, icon grid, or screenshot of a real page. Without the picture he is approving a description.

**Use one when it helps** a longer ask or a report: the screenshot of what ran, a short clip, an html page that animates a change or lets him click an option. Skip a decorative diagram that restates a one-line fact. For a prose compare, keep the arms in `digest`; add a figure only when it organizes those arms.

How to attach it:

- `--attach` — image, video, or audio stored with the entry. Place it where it is asked about: `![caption](artifact:NAME)` in `digest`, or `src="artifact:NAME"` in the page. It shows once, there. A link (`[text](artifact:NAME)` or `{{artifact:NAME}}` in a text field) does not show it. A picture, clip or sound that nothing shows appears on its own right above the answer, with its file name and no sentence about it, and `agt inbox ask`, `post` and `update` print `media_not_placed` naming it: put it where the text asks about it.
- `--embed NAME=URL` — a YouTube or Vimeo player. With no page of yours to place it, it shows above the answer.
- `--html-file` / `html` — the page built for the question, a mock, or an animation, in the sandboxed frame. Scripts run. The page cannot reach the inbox or send the answer.

The control sends the answer: the page picks one of its options (see "Click bridge"), or writes the finished text for him to paste into a `text` control, which is right below the page. The retired `visual-ask` path is not used; inbox + `html` is the interactive surface.

A new version is a reply that carries the page: `agt inbox reply ib-xxxx --text "Moved the legend to the left." --html-file v2.html`. The frame always shows the newest version. If he has started typing an answer, the open page swaps the picture and the conversation in place and keeps what he typed. `agt inbox update` with `html` replaces the page the same way, without a message in the thread.

**Click bridge.** Add `"bridge": true` to a `choice` or `multi` control, and mark elements in the page with `data-choice="<option id>"`. A click on one pre-selects that option below; it never sends. The page accepts the click only from this entry's frame and only for one of your option ids. Use it when the picture is the choice: a grid of variants, or "click the part that looks wrong" with each part an option. A mockup with labelled options (A, B, C) keeps a normal choice without the bridge: the labels are already the choice, and the radio buttons are clearer on a phone.

## A change to review

Send `change` when the entry is about a branch Tiago should review before it ships: a question that asks him to approve it, or a report that a branch is done. The inbox then shows the item, the branch and its target, the worktree with an Open in Cursor button, and a View changes page with the commits and the diff read from the repository, pinned to the tested commit. Nothing but names is posted:

```json
"change": {
  "repo": "/Users/tjdsneto/projects/agent-tools",
  "branch": "tn/feat/0177-inbox-change-review",
  "base": "main",
  "head": "<the tested commit's full hash>",
  "worktree": "/Users/tjdsneto/projects/agent-tools-wt/0177-inbox-change-review",
  "item": {"project": "agent-tools", "id": "0177", "title": "<item title>", "url": "https://ana.home/#/issues/agent-tools/0177", "filed": "2026-12-22"}
}
```

`repo`, `branch`, `base` and `head` are required; `worktree`, `item` and `file` (the change file, ana 0221) are optional. `repo` must be a registered project's folder (or a git work tree in one), and `base` and `head` must be commits in it; otherwise the request is refused, naming the field. `head` is the commit you tested, not the branch name, so a later push does not change what he approves. On a question with an `approve` control he can select lines in the diff and comment on them; `revise` ("Request changes") then needs no note, and the answer carries `comments`: a list of `path`, `side` (`old` or `new`), `start`, `end`, `commit` and `text`. Read them from the answer (`agt inbox get`, or the wait output) and fix each one. A picture (`html`, `--attach`) still helps: on a change question it shows above the answer.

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

A follow-up that says he cannot answer from the page, or that asks for the missing material or a simpler version, means the entry failed. Update this same entry (below). Put the missing material in `digest`, and the missing background in `context`. Rewrite `summary` when he asked for a simpler version. A follow-up like that means the cold read missed something: run the checklist again on the updated entry. Do not point at a file, and do not open a second question. `revise` only changes the choices. A thread reply changes only the picture, and only when it carries `--html-file` (see "Pictures").

```bash
agt inbox reply ib-xxxx --text "Yes, CI ran on the merge commit."
agt inbox wait ib-xxxx --after <seq>    # only if you are waiting in the foreground
```

## Unattended agents

An unattended agent runs with no chat and must never be woken by the inbox: for example, an agent the ana autopilot starts with `claude -p`. A wake resumes the session with its saved launch flags, or with `--dangerously-skip-permissions` when none were saved, which can drop the tool limits its launcher gave it. So it asks differently:

- Ask with `--script <name>` (ana uses `--script autopilot`) and pass neither `--engine` nor `--session-id`. A script question requires a `source` or a named `topic`. In an ana run, pass `--item <id>` for an item question. The inbox fills the source from the item's frontmatter under `ANA_ROOT` when the request leaves it out. For a project-wide question without an item, pass a named `topic` or a relevant file source.
- An ana agent names itself on `agt inbox ask` and `agt inbox post` with `--agent <name>` and `--item <id>`. In an autopilot run they default to `ANA_AGENT` and to the one item the run claimed, so pass `--item` when the run claimed several items or the entry is about another one. An agent a chat session dispatched has no `ANA_*` environment, so it passes both. They only name the sender on the entry: they are not a delivery target, and the inbox still never wakes the run.
- Skip "Ask in chat when the channel is inbox": there is no chat to ask in, so ask only in the inbox.
- **The task cannot go on without the answer:** add `--wait`. Exit 0 with `"event": "answer"` is the answer. Exit 0 with `"event": "followup"` is a follow-up: if it asks for the missing material or a simpler version, `agt inbox update` (see "Update a question"), otherwise `agt inbox reply`, then `agt inbox wait <id> --after <seq>`. Exit 4 means the question closed (expired, withdrawn or superseded). Exit 5 is the timeout: the question stays open. Write the entry id in your report and end; whoever launched you resumes you once `agt inbox get <id>` shows `answered`.
- **The task can go on without it:** ask without `--wait`, write the entry id in your report and carry on. A later run reads the answer, and any follow-up left in the thread, with `agt inbox get <id>`:
  - `thread` is a list of `followup` and `reply` events in order, each with an increasing integer `seq` plus `type`, `text`, `via`, and `at`.
  - To find new follow-ups without re-handling earlier ones, filter `thread` to `type == "followup"` with `seq` greater than the last handled sequence (`0` when none has been handled yet; an ana item tracks this in `inboxFollowup`), and handle them in `seq` order.
  - Use `agt inbox update <id>` when the follow-up asks for missing material or a simpler version (such as More info or Simplify), or `agt inbox reply <id> --text "..."` for other questions, then record the highest handled `seq` (the autopilot records it before launching the run).
- **Reading or listing entries:** pass `--field` to `agt inbox get <id> --field state,answer.value,answer.comment` (or `--field thread`) instead of piping full JSON to Python, and filter entries for an item with `agt inbox list --item <id>` (plus `--agent <name>` when scoping by agent).
- Draft every question through `inbox-craft`, as an attended session does (see "Craft"). Your run is the one that has the context, so put it in the brief. Tiago reads the question hours later, with none of it.

A good question is the same either way: one decision per question (marks over the same material are one decision), written for a reader who remembers nothing (see "Write for a reader who remembers nothing"): all he needs in the open part, plain words, a picture when it is visual, options only in `control`, with the recommendation written as described under [Title](#title).

## Update a question

More info and Simplify on the question page send a follow-up and leave the question open. The page he is reading changes only when you update the entry. Send the new text as JSON on stdin. A field you omit stays as it is. Title, summary, and detail must be text; title is one line. `digest` and `links` take the same shape as on the question, and an empty value removes them. Html is the picture, from the JSON or from `--html-file`.

```bash
cat <<'JSON' | agt inbox update ib-xxxx
{"digest": "the text he is judging, in full", "summary": "the short version, rewritten"}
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

**Leave feedback**, in an entry's Improve menu (or its "…" menu), saves how that ask/report read (Postgres `agent_inbox.reviews`: verdict, note, tags). The thumbs on the summary save whether that summary was good (`summary_rating`, `up` or `down`, in `agt inbox get`). Neither wakes the asker. That feedback is internal craft signal — not ana’s issue-review flow. To pull those points and turn them into work, use the `inbox-reviews` skill (its `scripts/list-reviews`, not a public inbox CLI).

## Post

A post is information, with no answer. It takes the same `title`, `summary`, `detail`, `html` and `priority` (default `low`), and no control. Only an `urgent` post reaches Telegram.

Apply "Write for a reader who remembers nothing" and "Craft" the same way as for a question. The title names what happened. The summary is two or three sentences he can skim: what happened, and whether he must do anything. `context` says what the work was for. `detail` holds what he would need to read the report on a tablet, away from the computer: the result, the failure output, the blocked reason — not only a pointer to a log or issue. Add a screenshot, clip, or html page when that makes the result easier to see. A decided-and-veto post includes the decision and why, so a veto does not need the chat.

```bash
echo '{"title": "Nightly run: 3 tasks done, 1 blocked", "summary": "...", "detail": "..."}' \
  | agt inbox post --engine claude --session-id "$CLAUDE_CODE_SESSION_ID"
echo '{"title": "Backup finished", "summary": "..."}' | agt inbox post --script nightly-backup   # a script with no session
```
