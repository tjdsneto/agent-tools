# Registry daemon

> **Scope:** `src/agent_registry/daemon.py`, `client.py`, `usage.py`, the daemon and dashboard commands in `cli.py`, and `static/dashboard.html`.
> **Baseline:** main @ a2b7d8b

Loopback daemon, CLI client, live usage, and board session actions. Each line below states what the code does and ends with the function that does it.

## Ownership

- The daemon is the only production opener of `registry.json`, `archive.jsonl`, the lock, and `by-session/`. The CLI never opens them; it forwards every command. — `agent_registry.daemon.dispatch`
- Tests of `ops`, `lifecycle`, `archive`, and `store` may still open the same files in-process. Nothing in `ops` or `store` forbids it. — `agent_registry.store.transact`

## CLI path

- Every CLI command except `daemon`, `dashboard`, and `poll` builds an `(op, params)` pair and sends it with `agent_registry.client.call`. The daemon runs it with `agent_registry.daemon.dispatch`. — `agent_registry.cli.main`
- A Claude `ensure` with no `--parent-session` asks `list` for live rows and sets `parent_session` to the nearest ancestor pid that belongs to another session. The CLI does not open `registry.json` to do that. `AGENT_REGISTRY_WAKE` skips the walk. — `agent_registry.cli._parent_from_process`
- `poll` prints one JSON line, `{rev, active, stale}`, the same public rows as `list` (no `registry_id`). With no `--rev` it returns the current list. With `--rev N` it waits until the revision passes N, or `--timeout` seconds (default 20), then prints the list it sees then. `--follow` prints the current list and another line each time the revision moves and the list differs, until the pipe closes. The same revision again is a heartbeat and prints nothing. `poll` does not open the registry file. — `agent_registry.cli._poll`, `agent_registry.client.poll_snapshot`, `agent_registry.client.changed_snapshots`
- `client.call` starts a detached `daemon run` when the port refuses the connection, waits for a healthy answer, then POSTs the command. A port that answers but is not this service is exit 3, and a live `daemon.pid` on a different port is exit 1. — `agent_registry.client.ensure_daemon`
- A command waits 30 seconds for the daemon's reply, then fails with exit 3 and `timed out` on stderr. `wake` waits up to an hour: a live Claude nudge runs a dialer turn that can pass 30 seconds, and a resume runs the session's whole turn. — `agent_registry.client._post_command`
- Port order: the live daemon's `daemon.port`, then the explicit argument, then `AGENT_REGISTRY_DAEMON_PORT`, then 8765. — `agent_registry.client._resolve_port`
- `dispatch` returns `(exit_code, data, error)`. Params that `_prepare_command` rejects (a missing key, or a non-string where it checks) and an unknown op are exit 1. Not every op type-checks its params. — `agent_registry.daemon.dispatch`
- An exception raised inside an op that `do_POST` does not map to a specific code, such as an `AttributeError` from a mistyped `end` `agent_type`, is exit 3, and the traceback is printed on the daemon's stderr. — `agent_registry.daemon.DaemonHandler.do_POST`
- `daemon run` on a port already held by this service exits 0 and leaves the first daemon in place. — `agent_registry.daemon.run_foreground`

## Dashboard

- `agent-registry dashboard` calls `client.ensure_daemon`, prints `http://127.0.0.1:<port>/`, opens it with `webbrowser.open` unless `--no-open` (which skips only the open, not the print), and binds no server of its own. A non-loopback `--host` is exit 1. — `agent_registry.cli._dashboard`
- The daemon serves `/api/health`, `/api/live`, `/api/archive`, and `POST /api/command`. `/api/health` answers `{"ok": true, "service": "agent-registry"}`. — `agent_registry.daemon.DaemonHandler.do_GET`
- `/api/live` returns `active`, `stale`, and `attention` with usage attached to each row. A corrupt registry returns empty lists with `corrupt: true`. — `agent_registry.daemon.DaemonHandler._serve_live`
- Concurrent `/api/live` pollers that see the same `registry.json` (path + mtime/size) within about one second share one build; a registry write forces a fresh one. A row that appears in both `stale` and `attention` is usage-sampled once per build. — `daemon.shared_live_body`, `DaemonHandler._live_payload`
- Sessions whose last ping is older than an hour are archived (`reason` `prune`) by the daemon, on startup and about once a minute (`AGENT_REGISTRY_EVICT_SECONDS`). A registry with none of them is not rewritten. A session that pinged within the hour stays. — `ops.evict_stale`, `daemon._evict_loop`
- A live row with a recorded `pid` that is no longer alive is archived (`reason` `dead_pid`) on each `/api/live` poll and on the same evict loop, and its sidecar is removed. Cursor chats with no pid are not touched. — `ops.evict_dead_pids`, `DaemonHandler._serve_live`, `daemon._evict_loop`
- Title and model backfill on `/api/live` call `ops.update(..., touch_ping=False)` so filling a title or model does not refresh `last_ping` and postpone prune or hide a dead pid. — `DaemonHandler._apply_harness_titles`, `DaemonHandler._apply_harness_models`, `ops.update`
- `GET /api/events` is a server-sent event stream of `{"rev": N}`. `N` increases when `registry.json`'s mtime or size changes. The same `N` sent again is a heartbeat, about every 15 seconds. — `DaemonHandler._serve_events`, `daemon._watch_registry`
- The board refetches live and archive when `rev` changes, and every 30 seconds as a fallback. A refetch already in flight is not stacked; one more runs when it finishes. The same `rev` again resets the freshness clock without a refetch. — `static/dashboard.html` `onRegistryEvent`, `poll`, `POLL_MS`
- `/api/archive` takes `reason` and `limit`; a bad `limit` is HTTP 400. — `agent_registry.dashboard.DashboardHandler._serve_archive`
- The board stays on Loading until the first live and archive fetch settles, then shows the page. A failed fetch still leaves the page, with the error banner. The first poll still runs even when `document.hidden` is true (menu-bar reopen race); later polls only run while visible. — `poll`, `reveal`
- The left sidebar lists All, then each project on the registry rows. A project's name is its `project` field. The badge is how many of that project's sessions have a process open. Choosing one filters Live, Stopped, and Archive to that project. The choice is kept in `localStorage` under `agent-registry.project`. — `renderProjects`
- Live is a session whose `pid` `ps` could sample, so the row has `cpu_percent`, or a Cursor chat selected in a Cursor window that is open. A Cursor chat has no process of its own. An open chat that was never registered is registered on this read, with the workspace directory and the composer name when Cursor has one. — `usage.open_cursor_chats`, `DaemonHandler._include_open_cursor_chats`, `processOpen`
- Multi-root Cursor windows: the title ends with ` (Workspace)`; strip that when matching. `workspace.json` may use a `workspace` URI to a `.code-workspace` file instead of `folder` — resolve that to the file's parent directory. — `usage._window_project_name`, `usage._workspace_directory`
- On the same live read, every registered Cursor row gets its `title` filled or refreshed from Cursor's composer `name` in `state.vscdb` when that name is present and differs from the stored title. That name is the harness display title, not `summary`. Lookup order: `composerHeaders`, then `cursorDiskKV` `composerData:<id>` when the header row is missing. — `usage.cursor_composer_names`, `DaemonHandler._sync_cursor_titles`
- Claude rows with an empty `title` are backfilled from the session jsonl: latest `custom-title`/`customTitle`, else latest `ai-title`/`aiTitle`. Cap how many scans run per live poll; prefer rows with a `pid`. A title that is still the intent or first-prompt fallback (below) counts as empty here, so a harness title replaces it once the jsonl has one. — `usage.claude_session_title`, `DaemonHandler._sync_claude_titles`
- After those harness syncs, any row still without a `title` that has an intent gets the intent title stored as its `title`. The harness title wins when it appears (Cursor's composer name on any later poll, Claude's jsonl title as above). — `DaemonHandler._sync_intent_titles`
- After intent, a Claude row that is still untitled gets its `title` from the first non-meta user message or slash command in the session jsonl (slash turns use `<command-name>`, e.g. `/usage`), trimmed and length-capped. This path does not overwrite a harness or intent title. A row with no harness title, no intent, and no first user/slash prompt stays untitled: the live sync never asks a model for a title. — `usage.claude_session_first_prompt`, `DaemonHandler._sync_first_prompt_titles`
- After first-prompt, a still-untitled Claude row with a live `pid` whose process cmdline is `claude -p /slash` (e.g. `/usage`) gets that slash as `title`. Covers headless budget polls before jsonl exists. — `usage.process_slash_title`, `DaemonHandler._sync_process_slash_titles`
- After process-slash, a still-untitled Codex row whose thread exists in `~/.codex/state_5.sqlite` gets a short board `title` derived from an ana autopilot preamble in `threads.title` / `first_user_message` (role plus started-for item ids, e.g. `worker · 0256`). Non-ana Codex threads stay untitled; the full preamble is never stored as the board title. Cap scans per live poll. — `usage.codex_ana_board_title`, `DaemonHandler._sync_codex_ana_titles`
- Claude rows get `model` filled or refreshed from the newest assistant `message.model` in the session jsonl (hooks often omit it). Cap how many scans run per live poll; prefer rows with a `pid`. — `usage.claude_session_model`, `DaemonHandler._sync_claude_models`
- The board meta line labels the model as `model <slug>`. The usage line (tokens / cpu / memory) uses the same separator spacing as meta/ids. — `static/dashboard.html` `metaBits`, `usageLine`
- Those sessions are on the Stopped tab. — `renderStopped`
- The circle is amber for a live idle session, green for working, blue for reviewing, and red for blocked. Stopped is a gray circle. Archive is an empty ring. The word on a live idle session is idle. — `dotStatus`
- Dragging the sidebar edge sets its width, kept in `localStorage` under `agent-registry.sidebarWidth`, between 160 and 520. A double-click returns it to 220. — `setupSidebarResize`
- The selected project's heading shows its directory. When every session directory sits inside the shortest one, that path is shown. Otherwise each directory is shown. — `dirsFor`
- The loading screen and the bottom of the sidebar show `APP_VERSION`, the same string as `agent_registry.__version__`.

## Loopback

- The daemon refuses to bind any host outside `127.0.0.1`, `localhost`, and `::1`. — `agent_registry.daemon.make_daemon`
- `POST /api/command` requires `Content-Type: application/json` and a loopback `Host`. Otherwise the envelope carries exit 1. — `agent_registry.daemon.DaemonHandler.do_POST`
- Any other POST path is 404. — `agent_registry.daemon.DaemonHandler.do_POST`
- The client opens every request through an opener with an empty proxy map, so `HTTP_PROXY`, `HTTPS_PROXY`, and `ALL_PROXY` are not honored. — `agent_registry.client._OPENER`
- The command envelope is `{"exit_code", "data", "error"}`. Exceptions map to codes: validation and unsupported transport to 1, unknown registry id and unknown session to 2, corrupt registry and I/O to 3. — `agent_registry.daemon.DaemonHandler.do_POST`

## Usage

- Usage fields are added when a view is served and are never written back to the registry. — `agent_registry.usage.attach_usage`
- CPU and memory come from `ps -o pcpu=,rss=` and are attached only when the row has a positive integer `pid` and `ps` returns a sample, so a dead pid gets neither. — `agent_registry.usage.sample_process`
- Claude: `tokens` sums `input_tokens`, `output_tokens`, `cache_read_input_tokens`, and `cache_creation_input_tokens` from each `message.usage` in `<session_id>.jsonl` under `~/.claude/projects/*/`. Other keys are ignored. A numeric value counts (a float is truncated); anything else counts as 0. No usage entry at all gives no `tokens`. — `agent_registry.usage._sum_claude` via `claude_tokens`
- Codex: `tokens` comes from `total_token_usage` in a rollout file named `rollout-<timestamp>-<session_id>.jsonl` (or `rollout-x-<session_id>.jsonl`) with the full session id. Only integer (non-bool) values for `input_tokens`, `output_tokens`, `cached_input_tokens`, `cache_write_input_tokens`, `reasoning_output_tokens`, and `total_tokens` are kept. The last object with at least one such field wins, and when a file has none, the next older matching file is tried. — `agent_registry.usage.codex_tokens`
- Cursor has no token reader, so its rows carry no `tokens`. — `agent_registry.usage.tokens_for`
- Default-home token reads are cached for 5 seconds per agent type and session id. — `agent_registry.usage._cached`

## Board session actions

- The board posts `session_id` and never `registry_id`. The daemon looks the row up by `session_id`, and a `registry_id` in the request is ignored. Public views drop `registry_id`. — `agent_registry.daemon._session_by_id`
- Archive (`archive_session`) still unregisters into `archive.jsonl` (reason `unregister`). The board does not expose Archive for now — Archive vs Delete remains a later product split. — `agent_registry.daemon._prepare_command` (`archive_session`)
- Delete removes only that session from the live registry and does **not** append an archive record. It does not touch children or the parent. An unknown session is exit 2. The board shows Delete as a trash icon on closed/stopped rows only (`!processOpen`). — `ops.delete`, `agent_registry.daemon._prepare_command` (`delete_session`), `static/dashboard.html` `deleteBtn`
- Kill sends SIGTERM to only that session's pid, and only when `usage.sample_process` returns a sample. It then unregisters that session and no other. A missing pid, a pid with no sample, or a pid that vanishes before the signal is exit 1 and leaves the row in place. An unknown session is exit 2. Cursor chats have no per-chat pid, so Kill never appears for them; this app cannot close a Cursor IDE chat. — `agent_registry.daemon._prepare_command` (`kill_session`)
- Send Message is `send_session` → `transport.wake` for **live** Claude/Codex sessions only. The board opens a modal for the message (no `prompt()`). An empty or whitespace message is exit 1 and does not call `wake`. A `wake` result other than `landed` or `already_awake` is exit 1. Cursor rows show Send Message **disabled** with a tooltip (no IDE-chat inject; headless resume is not offered as Send Message; research lock in `docs/cursor-live-delivery.md`). Closed/non-live Claude/Codex rows also show it disabled. — `agent_registry.daemon._prepare_command` (`send_session`), `static/dashboard.html` `sendBtn`, `openSendModal`
- Open is `open_workspace`: resolve the session's directory and open it in Cursor (`cursor -r` or `open -a Cursor`). Workspace-only — does not select a chat. Missing session/directory is exit 2/1. — `agent_registry.daemon._prepare_command` (`open_workspace`)
- Claude live rows may carry `interrupt_reason` (`rate_limit` or `token_limit`) only when the newest turn-ending jsonl event is still that interrupt (a later user/assistant message clears it). Every Claude row with a pid is checked. Rows without a pid are checked until 40 of them have been read. The board shows Resume when set; Resume opens the Send Message modal with a continue prefill. The row shows `rate_limit` as an amber empty-battery pill labeled `out of tokens`, aligned with the title. The turn-status word and dot say `paused` instead of the hook status, and group-by turn status uses `Paused`. The Resume modal still says `out of tokens`. `token_limit` stays the meta text `token limit`. The stored hook status is unchanged. The wire value stays `rate_limit`. — `usage.claude_interrupt_reason`, `daemon.attach_interrupt_reasons`, `static/dashboard.html` `outOfTokensMark`, `dotStatus`, `turnStatusOf`, `interruptLabel`, `resumeBtnAction`
- The board shows Kill only for a positive numeric `pid`; Delete (trash) only when not `processOpen`; Send Message enabled only for live Claude/Codex (`processOpen`); Cursor Send Message disabled with tooltip; Open when a directory is present. Engine type appears as the icon only (not repeated as a meta word). — `static/dashboard.html` `killBtn`, `deleteBtn`, `sendBtn`, `openBtn`, `metaBits`
- The board sends no Send Message request for an empty modal. — `static/dashboard.html` `send-modal-submit`
- Engine marks are the Claude, OpenAI, and Cursor icons, in a span with class `engine-{type}`. An unknown type keeps its first letter. — `static/dashboard.html` `engineMark`
- The parent link stays `parent_session_id`; the board nests a row under the row whose `session_id` matches it, and marks the row an orphan when no such row is listed. — `static/dashboard.html` `buildForest`, `renderForest`
- Inspect is a link to `/inspect?session=<id>&agent=<type>` on every Claude and Codex row, live or closed. Other harnesses show Inspect disabled with a tooltip. — `static/dashboard.html` `inspectBtn`

## Session inspection

- `GET /inspect` serves `static/inspect.html`. The page reads `GET /api/inspect?session=<id>[&agent=<type>]` and renders it. A missing session id, or one containing `/` or `\`, is HTTP 400. — `agent_registry.dashboard.DashboardHandler._serve_inspect`
- Without `agent`, the harness comes from the registry row or the archive for that session id (`origins.lookup`). With neither, Claude and then Codex transcript folders are tried. The registry row, when found, is returned as `origin`. — `DashboardHandler._serve_inspect`, `session_inspect.inspect_session`
- Claude Code (`~/.claude/projects/*/<id>.jsonl`) and Codex (`~/.codex/sessions/*/*/*/rollout-*-<id>.jsonl`) are read. Any other harness, or a session with no transcript, returns `supported: false` with a `reason`, and the page shows it. — `session_inspect.inspect_session`, `transcript_files`
- Skills loaded are listed with how each arrived: `model` (a Claude `Skill` tool call), `slash` (an `invokedSkill` with no `sourceToolUseID`), `hook` (named in hook-injected text by "content of your 'x' skill", a frontmatter `name:`, or a `#` heading that equals an available skill name), and `file_read` (a Read or shell command on a `SKILL.md` path). A Skill call and its expanded text are one load. Available skills come from Claude `skill_listing` attachments and the Codex `<skills_instructions>` list; `available_not_loaded` is the rest, matching `ns:name` and `name` as one skill. — `session_inspect._Builder`, `detect_injected_skills`, `_skill_from_path`
- Turns open on a typed prompt, a slash command, or a Claude `queued_command` sent mid-turn. Interrupt markers and `<…>` system text do not open a turn. Codex turns open on a user message (the text under `## My request` when files are attached) or a `user_message` event, and the same prompt twice in a row opens one turn. Turn 0 holds what happened before the first prompt. — `session_inspect._claude_prompt`, `_codex_user_prompt`, `_codex_turn`
- One step is one model call. A Claude message streamed over several lines is one step, and its usage counts once. Codex steps come from `token_usage_record`, with `token_count` used only when a rollout has no records; Codex cached input is split out of `input_tokens`. — `session_inspect.inspect_claude`, `inspect_codex`, `codex_tokens`
- Cost is an estimate at the API list prices in `prices.json`: input, output, cache reads at the listed rate (0.1× input when unlisted), cache writes at 1.25× input (5-minute) and 2× input (1-hour). Haiku 5.5 uses its long-context rates above 100K prompt tokens; a `fast` step uses the model's `fast_multiplier`. A model or speed with no price keeps its tokens, gets `cost_usd: null`, and is named in `unpriced_models`; it is never guessed. — `session_inspect.step_cost`, `prices.json`
- A tool call is an error when Claude marks its result `is_error`, or a Codex output reports a non-zero exit code. — `session_inspect._claude_user`, `inspect_codex`
- Tool details and prompts are clipped and pass through a token and password redaction before they leave the daemon. — `session_inspect.redact`, `_clip`
- The page keeps the list of expected skills typed into it in `localStorage` under `agent-registry.inspect.expected-skills` and marks each as loaded or not. — `static/inspect.html` `wireExpected`

## Service lifecycle

- `daemon install` is macOS only and is exit 1 elsewhere, before any registry read or write. — `agent_registry.cli._daemon`
- `daemon install` writes `~/Library/LaunchAgents/com.tjdsneto.agent-registry.plist` and bootstraps it into `gui/<uid>`. The label is `com.tjdsneto.agent-registry`, with `RunAtLoad` and `KeepAlive` true and program arguments `daemon run`. Logs go to `daemon.log` beside the registry. — `agent_registry.client.install_launchd`
- `daemon uninstall` boots the plist out and deletes it; a missing plist is success. — `agent_registry.client.uninstall_launchd`
- `daemon start` bootstraps an installed plist, or spawns a detached daemon when none is installed. — `agent_registry.client.start_daemon`
- `daemon stop` sends SIGTERM to the pid in `daemon.pid` when that pid is alive, then boots the plist out when one is installed, so `KeepAlive` does not restart it. — `agent_registry.client.stop_daemon`
- A running daemon writes `daemon.pid` and `daemon.port` beside the registry and removes both on a clean exit. — `agent_registry.daemon.run_foreground`

## Notes outside the behavior-line rule

- The menu-bar client is `desktop/` and [menu-bar.md](menu-bar.md). It does not open `registry.json`.
- No CLI command calls `agent_registry.dashboard.run_dashboard`. — `agent_registry.cli.main`
- `DaemonHandler` subclasses `DashboardHandler` and serves its `/`, `/api/archive`, `/inspect`, and `/api/inspect` routes by inheritance. — `agent_registry.daemon.DaemonHandler`
- Default `pytest` does not collect `tests/blackbox`. `pytest tests/blackbox -q` runs `test_claude_session_shows_tokens_on_the_board`. The HTML shell contains `engine-claude` and `tokens` and does not contain the token digits; those are on `/api/live`.
