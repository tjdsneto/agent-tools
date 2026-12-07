# Cursor CLI resume experiments — 2026-12-07

Scope is CLI-origin chats. [Earlier IDE delivery research](cursor-live-delivery.md) covers a different question. This run used Cursor Agent CLI 2026.12.04-3564be9. The live resume matrix is incomplete.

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
