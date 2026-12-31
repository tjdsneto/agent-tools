# agent-inbox

Persistent inbox for AI agents to ask Tiago questions or leave him information. Answers are delivered back to the session that asked, even after it has exited.

**Design spec:** [docs/superpowers/specs/2026-11-23-agent-inbox-design.md](docs/superpowers/specs/2026-11-23-agent-inbox-design.md)

## Install

Postgres 17 from Homebrew, running as a service on port 5433 (5432 is Docker `am-video-db`, not used):

    HOMEBREW_NO_AUTO_UPDATE=1 brew install postgresql@17
    sed -i '' 's/^#port = 5432/port = 5433/' /opt/homebrew/var/postgresql@17/postgresql.conf
    brew services start postgresql@17
    /opt/homebrew/opt/postgresql@17/bin/createdb -h localhost -p 5433 agent_inbox

Then from the repo root: `./install.sh` (creates `modules/inbox/.venv`, links `agent-inbox` / `agt inbox`). The schema is created on first connect.

Store location: `AGENT_INBOX_DSN` (default `host=localhost port=5433 dbname=agent_inbox`).

Improve asks the session that wrote an entry for missing facts only when that
session is in the registry and not marked unreachable. An ana agent's question
gets no follow-up yet: the rewrite states the facts it is missing.

Improve uses Claude Code from the inbox process's PATH. If Claude is absent
from that PATH, the inbox checks the installed Node versions under
`~/.nvm` (or `NVM_DIR`) and picks the newest version with an executable
Claude. The launched process gets Claude's bin directory on its PATH so
npm launchers can find their accompanying Node runtime. For a custom install,
set `AGENT_INBOX_CLAUDE` to the absolute executable path in the inbox service's
environment.

## Usage

Request JSON on stdin (or `--file`). stdout is one JSON object; diagnostics go to stderr.

## Entry ids

A new entry id is `<project code>-<kind><number>`, for example `at-q42`.
The code is the agent-tools project registry code of the entry's project when the
id is assigned. `x` is reserved for a folder that belongs to no registered project.
`q` is a question and `i` is a post. The number is counted per project, shared by
questions and posts, starting at 1. An id never changes after it is assigned, even
if the entry later moves to another project. Lookup ignores case.

The inbox used to give ids like `ib-7k3q`. Those old ids stay as aliases and still
open the same entry. `agt inbox migrate-entry-ids` prints a preview of the one-time
renumber. The live inbox applies it once when the service starts, after taking a
database backup. Until that start-up apply begins, a new entry still gets an
`ib-` id, so a create between the code landing and the restart cannot take the
oldest entry's number. Those rows are in the same apply. A create while apply
runs waits, then gets a new id. Apply does not finish while any `ib-` row remains.
The service answers HTTP while the apply runs. If rewriting the registry topic
logs fails, the next start retries that rewrite.

Ask and return at once (resume mode):

    printf '%s' '{"title":"Which split?","control":{"type":"choice","options":[{"id":"a","label":"Tauri"},{"id":"b","label":"Go tray","recommended":true}]}}' \
      | agt inbox ask --engine claude --session-id "$SESSION_ID"

Ask and block (wait mode, default 30 min; on timeout the entry switches to resume):

    … | agt inbox ask --engine claude --session-id "$SESSION_ID" --wait

A follow-up returns `{"event":"followup","seq":N,…}`. Reply, then keep waiting:

    agt inbox reply at-q42 --text "C breaks the tray"

If the follow-up includes a reply command with `--reply-token`, use that command
so the answer goes back to the Improve round that requested it.
    agt inbox wait at-q42 --after N

For an ana question opened with `--script autopilot --agent <name> --item <id>`,
More info, Simplify, and Ask follow up save messages for the next run. Read the
entry with `agt inbox get <id>`, process `thread` events of type `followup`
with a `seq` greater than the last handled sequence, and record the latest
handled sequence. Use `agt inbox update` for a clarification of the original
question or `agt inbox reply` for a separate reply.

Leave information (no question):

    printf '%s' '{"title":"Nightly run done","summary":"3 projects, 0 failures"}' | agt inbox post --script nightly

A post defaults to `"class": "report"`. Use `"class": "activity"` for routine run notices
that belong on Activity without adding to the unread count.

To migrate previous autopilot run notices once the inbox change is deployed, run
`agt inbox backfill-activity` to print the match count. Re-run with `--apply` to move
those notices to Activity. The dry run leaves entry data as it was. The command
matches autopilot's historical `project/agent finished (...)` and `failed (...)`
titles and its newer titles with a colon before the outcome.

Inbox entries created from linked Git worktrees use the main repository's project
name. To preview historical corrections with paths and affected row counts, run
`agt inbox backfill-worktree-projects`. Git identifies worktrees still on disk.
For removed worktrees, repeat `--map /absolute/old-worktree /absolute/main-repo`
for each known pair. After checking the preview, repeat the command with `--apply`.

New asks store the registered project root when the working folder maps to one
in the agent-tools project registry. Nested repos under an umbrella fold into
that umbrella. A folder under `.ana/` outside git stores that `.ana/` ancestor.
The bar's project picker lists registered projects first, then unregistered
projects, with scratch folders under one Other option. To preview rewriting
stored paths onto those roots, run `agt inbox backfill-registry-projects`.
After checking the preview, repeat with `--apply`.

Answer and manage:

    agt inbox answer at-q42 --value b --comment "keep it thin" --via web
    agt inbox followup at-q42 --text "why not C?"
    printf '%s' '{"detail":"the text he is judging","summary":"the short version"}' | agt inbox update at-q42
    agt inbox list            # table; --json for machines
    agt inbox poll            # one JSON line of that list, plus a rev
    agt inbox poll --rev R    # wait until the list changes, or 20s
    agt inbox get at-q42      # full entry, thread and revisions. An old ib- id still works.

`poll` takes the same filters as `list` (`--kind`, `--state`, `--project`, `--engine`, `--session-id`, `--limit`) and always prints JSON: `{"rev", "entries"}`. `rev` is an opaque token for that filtered list. Pass it back as `--rev` so the next call waits for a change instead of returning the same list. `--timeout` is seconds (default 20); when it elapses the current list is printed anyway. `--follow` stays open and prints another line only when that filtered list changes. A notify for an entry outside the filter does not count as a change.

Controls: `choice` (2–6 options; the page adds Other, which needs a `--comment`, and a comment with no option selected is that same reply), `multi`, `text` (`size`: short|long), `approve` (approve, or revise with a required `--comment`). An answer value of `other` means the comment on the entry is the reply. Do not use `other` as an option id. The topic log records the value and not the comment.

## Artifacts

Screenshots, recordings and sound go with the entry, not inside `html`. `--attach [NAME=]PATH` stores a file's bytes in the inbox when the command runs, so the page keeps working after the file or the worktree is gone. `--embed NAME=URL` adds a YouTube or Vimeo video as a player, with no upload. Both repeat, and work on `ask`, `post`, `update` and `reply`; an `update` with artifacts does not read stdin (a harness that leaves stdin open would hang it), so give its fields with `--file` or `--html-file`.

    printf '%s' '{"title":"Login fixed","html":"<p>Before and after:</p><img src=\"artifact:before.png\"> {{artifact:after.png}} {{artifact:walkthrough}}"}' \
      | agt inbox post --script ana --attach shots/before.png --attach after.png=/tmp/run/2.png --embed walkthrough=https://youtu.be/dQw4w9WgXcQ

In the page, `src="artifact:NAME"` (also `href`, `poster`) becomes the stored file's address, and `{{artifact:NAME}}` becomes the right element: an image, a video or audio player with controls, a clickable text-viewer button, or the embed's player with a link to open it on the site (a sandboxed frame can stop some players playing inline). In `summary` and `detail` Markdown, `[label](artifact:NAME)` and `{{artifact:NAME}}` resolve to stored artifacts too; clicking an attached text file opens a bounded in-entry viewer on the same page without navigating away. Each file shows once, where `![caption](artifact:NAME)` or the page's html puts it. A file nothing places (for a picture, clip or sound, a link does not count) shows open right above the answer with its name, and `ask`, `post` and `update` warn about each picture, clip or sound left that way (`media_not_placed`). A hosted player shows above the answer by itself; when the entry has a page, put it there with `{{artifact:NAME}}`, or it is only a link and the commands warn about it too. A name that is not attached shows as `[missing artifact: NAME]`. Attaching a name again replaces that file.

Allowed: png, jpg, gif, webp, mp4, m4v, mov, webm, mp3, m4a, wav, ogg, oga, opus, plus UTF-8 text files (txt, md, markdown, json, jsonl, csv, tsv, log, diff, patch, yaml, yml, toml, ini, cfg, conf, py, js, mjs, ts, sh, sql, xml, css). Media files must match their header signature so a renamed text file is refused; text files must be valid UTF-8 with no NUL bytes. At most 50 MB a media file, 2 MB a text file (the in-entry viewer shows a bounded 256 KB preview), and 100 MB an entry; host anything bigger and embed it. A refused file is a usage error (exit 1) that names the file and the limit, and nothing is created. Only paths given to `--attach` are read: a path in the request JSON is ignored, and the server reads artifacts by entry and name only, never from disk. Artifacts are deleted with the `html`, 90 days after the entry closes.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | ok (including a returned answer or follow-up) |
| 1 | usage or validation error |
| 2 | entry not found |
| 3 | store unreachable |
| 4 | conflict: already answered, or closed |
| 5 | wait timed out |

## Web

`agt inbox serve` also listens on `127.0.0.1:8797` (the feed) and `127.0.0.1:8798` (the HTML frame). On the tailnet those are `https://<machine>.ts.net:8444` and `:8445`. A page opened on `127.0.0.1` or `localhost` takes its frame from `127.0.0.1:8798` even when `INBOX_FRAME_ORIGIN` names the tailnet one. Port 443 is not used: it is the existing public Funnel. `8787` is the chrome bridge and `8788` is another local service.

A browser on this machine can open the localhost URL directly. A request that carries `Tailscale-User-Login` must start with `tjdsneto@`, otherwise it is 403. The LaunchAgent does not set `INBOX_ALLOW_INSECURE`. The frame is a different origin, sandboxed to scripts and popups. Links in it open in a new tab. It cannot submit an answer: a POST must come from the feed's own origin (`Origin` / `Sec-Fetch-Site`), and the `Host` must be localhost or the tailnet name.

### JSON

Two routes give the React pages what the HTML pages show, as JSON. They are read-only, and `src/agent_inbox/api.py` lists every field.

| Route | What it gives |
|---|---|
| `GET /api/feed` | What `/` lists for the same parameters (`kind`, `activity`, `history`, `project`, `sort`, `group`, `engine`, `state`, `intent`) and the same cookies: the view, the counts, the projects to pick from and the entries in their sections. The Runs view (`activity=1`) has `runs` in place of the entries. `next` is what to send back as `after` for the next page. `at=<id>`, which can be given more than once, is for the list beside an entry: the first page goes on until it has the first of those entries that is in the list and the one after it. An entry far down starts the list instead. |
| `GET /api/e/<id>` | What `/e/<id>` shows of the entry itself, by its id or an old one. The list beside it, and what comes next in it, are the feed's. |

- A read changes nothing: no cookie is set, and a report stays unread until `POST /e/<id>/read`, which the React page sends when it shows one. `project=` narrows that one request, where `/` remembers it.
- A field whose name ends in `_html` holds HTML the server made, with any HTML the agent wrote shown as text. Every other string is plain text, so the page has to escape it. The agent's own page is never in the JSON: `frame` has its address on the frame's origin and the sandbox to give it.
- The posts are the HTML pages' own (`/e/<id>/answer`, `dismiss`, `followup`, `improve`, `review`, `rating`), with the same same-site check. Sent with `Accept: application/json`, one answers in JSON instead of sending the browser to a page: what it did, or `{"error": "…"}` with why not.
- The access rules are the HTML pages' own. No CORS header is sent, so a page on another origin cannot read an answer. A refusal is `{"error": "…"}` with its status: 403, 404, 405 for anything but a GET, or 503 when the store cannot be reached or the server is still starting.

## Delivery

`agt inbox serve` starts at login as `com.tjdsneto.agent-inbox`. While `waiter_pid` is a live process, that process's return is the delivery and the dispatcher does not wake the session. A dead waiter falls through to `agt registry wake`. Three failed wakes move the entry to `undelivered`. A held Claude session waits until `claude-budget` drops below 88 percent. A Codex session is held when its newest turn ended with Codex's usage-limit error, until the reset of the full window logged in its own session file (`agt registry resolve` returns it as `limit`); a past, missing or unreadable reset does not hold it. The held answer costs no wake attempt and is sent on the first sweep after the reset. An answer is refused while the session is held or unreachable.

Open questions show 🟢 live, 🔵 resumable, 🟡 held (with the reset time when known) or 🔴 unreachable, and the answer form is disabled for the last two. Serve re-checks each open question every 5 minutes, every minute while held, and writes only on a change. Urgent questions that leave held are announced in one push.

Telegram is for emergencies: only urgent entries push, at once, day or night, and only urgent questions get an "answered via" note when answered elsewhere. Normal and low entries wait in the inbox. Pushes go through `hermes send` to Hermes's home Telegram channel (`telegram`). Set `AGENT_INBOX_TELEGRAM_TO` to another Hermes target, or to an empty string to turn pushes off.

Choice and approve cards carry tap-to-answer buttons through the `inbox-buttons` Hermes plugin in `hermes-plugin/`. `./install.sh` links it into `~/.hermes/plugins`; turn it on once with `hermes plugins enable inbox-buttons`. Without it, cards fall back to numbered text replies.

## Topics

A script question needs a `source` or a named `topic`. Use `{"kind":"ana-issue","project":"agent-tools","id":"0099","title":"Every inbox question names its issue"}` for an ana issue. Other source kinds are `github-issue`, `github-pr` and `file`. A source may also carry an HTTP(S) `url`. An `ana-issue` source with no `url` links to the item's page in the ana panel, `<INBOX_ANA_PANEL_URL>/#/issues/<project>/<id>` (default `https://ana.home`), worked out when the page is drawn. Autopilot callers already passing `--item` (or with one claimed item) get their source from that issue's frontmatter under `ANA_ROOT`. An explicitly supplied source can point to a different project. Asks and posts still accept the earlier `kind`, `ref`, `url` shape: an issue reference (`0051`, `ana#0068`, `am-videos/0200`, kind `issue` or `ana`) is read as that issue, and any other reference displays as its text. A script question whose source names nothing (`{}`, a kind with no reference) is rejected like one with no source.

A question can name the shared blocker it waits on, `"blocker": "ana:main-checkout-dirty"` (one token of letters, digits and `. _ : / @ -`, up to 120 characters; a post takes none). Name the project and the resource in the key, so two projects' blockers never share one. Before asking about a blocker, look for an open question on it, `agent-inbox list --blocker <key> --state open --json`, and `update` that one with the newly blocked item instead of asking again. The feed folds open questions that share a key into one row with a count and the items they block, and the entry page says the answer goes to all of them. Answering any of them on the web, or with `agent-inbox answer <id> --all-blocked`, answers every open one with the same value and comment; each asker gets its own answer and delivery. One whose options cannot take that answer, or whose session is held or unreachable, stays open. Telegram and a plain `answer` answer only the one entry.

Each entry carries `topic_path`: the asking session's intent and topic from the agent registry, root intent first, as a list of `{id, title, kind}` (`kind` is `intent` or `topic`). It's a snapshot taken when the entry is created, so the feed and entry pages never call the registry, and a topic renamed later keeps its old name here. An ask or post with `--engine` and `--session-id` gets the session's path. Any asker, not only a `--script` one, may instead name a topic in its request, `"topic": "tp-xxxx"`, which wins over the session's path; that's how an asker files a question under a discussion. An unknown named topic is exit 1. A missing, failing or slow registry (2 s timeout) is not an error: the entry is created with `topic_path: null` and one warning line on stderr. The registry client never raises, whatever `agt` prints.

The link runs the other way too. After the entry commits, the inbox appends a note to the topic's log with `agt registry topic-note`, inline and with the same 2 s timeout: `asked` or `posted` when it's created, `answered` when it's answered (web, Telegram, CLI or chat), and `closed` when an ask is withdrawn, superseded or expires unanswered. The `closed` notes of a batch withdraw on the web feed and of an expiry pass in `serve` are the exception: they go on a queue that one background thread writes in order, so a slow registry never holds the request or the serve loop for 2 s per entry. A note still queued when the process stops is lost. Notes are best effort and never fail the inbox operation. `agt registry topic --done` then lists the questions still waiting as `open_questions`. Each ask or post makes two registry calls (path, then note), each bounded by the 2 s timeout; on this machine that cost about 0.18 s (median 0.38 s against 0.20 s with no registry).

The feed shows the last two names of each row's path above its title, with `…` in front when the path is longer; on a narrow row the middle name is cut first, never the topic. A toolbar under the bar on each list view holds Sort by (`needs`, `newest`, `oldest`, `urgent`, `updated`), Group by (`none`, `project`, `topic`, `intent`, `tree`), and the Filters popover (`kind`, `engine`, `state`, `intent`); the sort and group choices travel in the URL and are remembered in cookies (`ib_sort`, `ib_group`). Group by `topic` groups entries under their topic heading (`No topic` last); Group by `project` groups by project (`No project` last); `intent` groups by asking intent; `tree` nests forked intents one level under their root. Sections holding an open question come first. Grouping applies to Done too, where the sections replace the day headings. An entry's page shows its full path above the title and, at the bottom, up to 10 other entries on the same topic, newest first. Entries from before this shipped show no path.

Topics is no longer a tab in the navigation bar; grouping entries by topic in the list toolbar replaces it for day-to-day triage. The `/topics` outline page remains reachable directly by URL. Each load runs `agt registry topics --tree --events` with the same 2 s timeout and renders every intent as an outline: its topics in the order they were opened, forks nested as their own intents under the topic they forked from, each topic's timeline (opened, asked, answered, closed, forked, parked, done, with links to the entries), and each session's state (Live, Idle, Ended or Unknown), with a resume command for a session that isn't live and whose engine has one. Intents with a question waiting or a fork no session picked up come first, then intents with open topics, then the rest, most recent activity first. Finished intents (nothing waiting, no open or parked topic, no live session) wait behind "Show finished", which the `ib_finished` cookie remembers. Whether a question still waits comes from the inbox's own entry state, in one query per load, because the log's notes are best effort. A registry that fails or times out shows a notice in place of the outline. The page is read-only apart from its links. On a copy of the 7 real logs of 2026-11-25, a load took 0.13 s (median of warm loads); the registry command alone took 0.10 s warm, and 0.22 to 0.24 s warm (0.44 s cold) against 1000 synthetic sessions.

`AGENT_INBOX_AGT` overrides the `agt` the inbox runs; the black-box tests point it at the checkout under test. Black-box checks: `.venv/bin/python -m pytest tests/blackbox -q`. The visual check (screenshots of the feed, the entry page and the Topics tab, phone and desktop, light and dark) lives in `tests/visual/`; its README says how to run it.

## Components (React)

The Inbox moves to React one page at a time, in `web/`. An entry's page (`/e/<id>`) is React. The feed, Runs, Topics and the Commits and Changes tabs of an entry are still the HTML that `src/agent_inbox/web.py` writes.

**The entry page needs a build.** `npm run build` writes it to `web/dist`, which is not in the repository, and the service serves it from there: `/e/<id>` is `dist/index.html`, whatever the entry, and its files are at `/next/assets/`. A new build is served at once, with no restart. With no build, `/e/<id>` is the page `web.py` writes, and `/next/e/<id>`, where the React page was before it took over, says what to run.

**Its code** is in `web/src/entry/`. `EntryPage.tsx` is the one place that knows the address and the JSON, and `server.ts` has everything it asks of the service: it reads `/api`, posts to the same routes as the HTML pages, and hears of changes from `/events`. `shown.ts` turns the JSON into the plain values the components take. The page's stories bring a service of their own, so each hard state has one: loading, failed, held, unreachable, not delivered, deleted while open, sent with no network.

Everything it draws is a component, seen in Storybook with made-up entries and no database.

    cd modules/inbox/web && npm install      # once per checkout or worktree
    npm run storybook                        # http://127.0.0.1:6017
    STORYBOOK_PORT=6018 npm run storybook    # a second checkout, at the same time
    npm test                                 # every story, in a real browser
    npm run lint && npm run build

`npm test` opens each story at 390 and 1280 px, light and dark. It fails, naming the story, when one throws, when its own check fails, when axe finds an accessibility problem, or when the page scrolls sideways. It needs the Chromium of the Playwright version in `package.json` (`npx playwright install chromium` when it is missing).

**A component** gets plain values and says what the person did (`onAnswer`, `onSelectedChange`). It does not fetch, and does not know the store or the address: `npm run lint` fails, naming the component, when it imports anything but React, another component or an icon, or uses `fetch`, the address or the browser's storage. Only `Markdown` puts HTML on the page, and it takes only what the service has already made safe: the lint fails anything else that does. A component lives in `web/src/components/`, with its stories beside it, one for each state it can be in and for the hard cases: a very long text, nothing, many. The icons are in `web/src/icons/`, and Storybook shows every one under Icons. Colours and sizes come from `web/src/theme.css` by name. Where the look differs from the live pages is in `DESIGN.md`, under "The React version".

**Every entry in a story is made up.** This repository is public. No real question, answer, title or session id goes into it.

### Testing and reviewing a component change

In this order, for whoever makes the change and again for whoever reviews it:

1. **In Storybook, on its own.** Run `npm test`, then `npm run storybook` and look at every story of the component: phone width and desktop, light and dark (both are in the toolbar). Use it with the keyboard alone. Read the Accessibility panel, its "Inconclusive" list too.
2. **On the page that uses it:** its stories (`entry/EntryPage` in Storybook), then the built page on a server of your own (`tests/visual/README.md`).

The report names the stories and shows them. The reviewer opens them, and does not go by the report's pictures. A component without a story does not pass, and neither does a new state without one.

## Tests

    cd modules/inbox && .venv/bin/python -m pytest -q

Each run makes its own database on `localhost:5433` (`agent_inbox_test_run_<pid>_<random>`), drops its tables before every test, and drops the database at the end of the run (cleaning up any leftover `agent_inbox_test_run_*` databases from earlier killed runs that have no open connection). Set `AGENT_INBOX_TEST_DSN` only when pointing the suite at a fixed database, which the suite will not drop.

The tests run as if the React app were not built, so they see the pages that `web.py` writes whatever this checkout has. The React entry page has its own, `tests/test_entry_page*_browser.py`: they open the built page in Google Chrome at 390 and 1280 px, on a server and a database of their own (`tests/react_page.py`), and are skipped when there is no build, no Node or no Chrome. Build again before you run them: they test `web/dist`, not the source.
