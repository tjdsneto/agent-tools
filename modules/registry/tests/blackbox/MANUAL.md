# Topic awareness — manual checks

What a test can't see. Run after any change to forking or the hook. Record the date and the result of each check at the bottom.

## Setup

- `./install.sh`, run from the main checkout (`~/projects/agent-tools`) after merging, never from a worktree.
- `claude plugin update agent-registry@agent-registry`, then restart Claude Code. Confirm the cache matches the repo: `diff ~/.claude/plugins/cache/agent-registry/agent-registry/*/scripts/registry-hook modules/registry/plugin/scripts/registry-hook` prints nothing.

## Checks

1. **Reminder in Claude Code (Cursor extension).** Open a new Claude tab and send any prompt. The agent sets an intent, and `agt registry topics` from a terminal shows it.
2. **Drift ask.** In that session, send something off-intent. The agent asks fork / park / keep in one line and doesn't start on it.
3. **Cursor Agents fork.** Answer "fork" from an Agents / Glass session. The Agents window opens (or focuses) with a new chat whose prompt is filled and not sent (`cursor://anysphere.cursor-deeplink/prompt?…`). Confirm Create Chat if classic asks. Press Enter / send. The child runs `agt registry intent --adopt …`, and `agt registry topics --tree` shows it under the parent.
4. **Cursor fork with two windows open.** Focus another project's window, then trigger a fork from the first session. The Agents chat must open for the first session's project. Record which window got it.
5. **Herdr fork.** Inside a Herdr pane (`HERDR_ENV=1`), start Claude Code and set an intent, then fork. A new pane opens on the right, the agent starts, and the prompt is sent without anything from you.
6. **Codex reminder.** In Codex, send a prompt. The first turn mentions the intent line, or sets one.
7. **Cursor agent.** In Cursor's own agent, start a chat. The session-start context includes the "No intent set" line (known to be unreliable in Cursor; record what happened).

## Results

| Date | Check | Result |
|---|---|---|
| 2026-11-25 | 1. Reminder in Claude Code | Pass. After the plugin update, the hook line appeared in an already-running session without a restart; another live session set an intent and closed a topic on its own. |
| 2026-11-25 | 2. Drift ask | Pass, via `test_topics_agent.py` (claude, 3/3 runs): off-intent prompt got a fork / park / keep ask and no topic, fork or park event. |
| 2026-11-25 | 3. Cursor fork | Pass. A Claude Code tab opened in the same agent-tools window as the parent, prompt filled and not sent; after Enter the child adopted tp-zkzb and `topics --tree` showed it under the parent (parent `forked`, child `intent`). Only one window was focused, so check 4 is still open. |
| 2026-11-25 | 6. Codex reminder | Pass, via `test_topics_agent.py` (codex, 1 run): Codex set an intent with no mention of the skill in its prompt. |
| 2026-12-21 | 4. Cursor fork with two windows | Incomplete. obra-manager, am-videos, and agent-tools windows were open. Commands meant to focus am-videos did not change the stored last-active window, which stayed agent-tools. A Cursor-backend fork for agent-tools reported launched. Five seconds later the stored last-active window was am-videos, while agent-tools workspace storage updated one second after the fork. Screen capture failed and window titles were empty, so which window received the Agents chat was not seen. |
| 2026-12-21 | 4. Cursor fork with two windows | Pass. obra-manager, am-videos, and agent-tools windows were open, and am-videos was last-active. A Cursor-backend fork from the agent-tools Cursor session launched. A new Agents chat then appeared, bound to the agent-tools workspace and focused in that window's chat list. Window captures showed that chat in the agent-tools window, with the adopt prompt for tp-jjt3; am-videos showed "Inspect assets directory", obra-manager showed "Missing agent skills", and the Agents window showed a different chat. The child adopted tp-jjt3, listed under parent tp-8mrk. The prompt was sent and the child ran, which this check does not require. Tiago's earlier look said fork chats open the IDE window for create confirmation and also appear on the Agents window after creation. |
| 2026-12-21 | 5. Herdr fork | Pass. Inside a Herdr pane with `HERDR_ENV=1`, Claude Code set intent "0021 check 5 parent" and forked. A new pane opened on the right, Claude started there, and the adopt prompt for tp-hxwh was sent with no further input. The child adopted that topic. |
| 2026-12-21 | 7. Cursor agent | Pass for this run. An unattended Cursor agent chat received the session-start line "No intent set for this session." The live Cursor sessionStart hook replay returned the same line. This was print-mode Cursor agent, not an IDE sidebar chat. |

## Conversation skill (spec 4) — real-agent runs, 2026-11-26

Rerun these (`RUN_REAL_AGENTS=1`, a few minutes, real tokens) after any of: an edit to `skills/talk/conversation/CORE.md` or `SKILL.md`; a Claude Code, Codex or Cursor update; a maestro update (`install.sh` warns when conduct changed the parts conversation overrides). One pass shows an agent can follow the rules, not that it reliably does.

`RUN_REAL_AGENTS=1 modules/inbox/.venv/bin/python -m pytest modules/inbox/tests/blackbox/test_conversation_agent.py -v`, against the deployed hook (Claude plugin 0.4.0) and `agent_inbox_test`:

- **Codex accepts SessionStart `additionalContext`:** passed. The injected marker came back from `codex exec`, so Codex gets the core like Claude and Cursor.
- **Claude, three decisions:** passed on the second run. The first run failed on the test, not the agent: it wrote a correct free-text card with no option tokens, which the check wrongly required. The check now asks for tokens only on choice cards.
- **Claude with maestro's conduct loaded:** passed. The reply ended the conversation way, not with conduct's single `Next for you:` line.
- Each run's inbox questions went to `agent_inbox_test` only (the first run's `ib-ppcm` is absent from the live inbox).
