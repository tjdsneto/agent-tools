# chrome-bridge

A live command channel between local agents and a running Chrome: an always-on local daemon plus an unpacked MV3 extension. Bookmark journalling is the first feature on it, not its purpose.

**Skill:** [`skills/browser/chrome-bridge`](../../skills/browser/chrome-bridge/SKILL.md) — diagnosing it, sending commands, and the rules that keep it working.

## Home folder

Code lives here; everything the daemon writes, and the extension id, live in a home folder outside the repo:

```
$AGT_CHROME_BRIDGE_HOME        default ${XDG_CONFIG_HOME:-~/.config}/agent-tools/chrome-bridge
└── data/
    ├── extension-id           the unpacked extension's id; you write it (see setup below)
    ├── token                  0600 CLI token, created by the daemon on first start
    ├── port                   the port the daemon listens on, written at start
    ├── journal/YYYY-MM.jsonl  bookmark change events, one raw Chrome event per line
    ├── journal.errors         journal writes that failed (only exists after a failure)
    └── daemon.log             stdout and stderr of the launchd agent
```

There is no `config.toml`: nothing is configurable beyond the port (`chrome-bridge start --port N`, but the extension hardcodes 8787 in `transport.js` and `popup/popup.js`, so changing it means editing both). `chrome-bridge start`, `logs` and `cmd` stop with a one-line error naming the path and `AGT_CHROME_BRIDGE_HOME` when the home folder is missing. The daemon creates `data/` and everything in it except `extension-id`.

The launchd agent does not see your shell's environment, so `install.sh` writes the resolved home into the plist (`EnvironmentVariables` and the log paths). If you change `AGT_CHROME_BRIDGE_HOME` or `XDG_CONFIG_HOME`, re-run `./install.sh`.

`bookmarks status` (the `bookmarks` module) reads `data/journal/` through this home, never through a path between the two module folders.

If the home is under git, committing `journal/` keeps the change history; keep `token`, `port`, `extension-id`, `daemon.log*` and `journal.errors` out of git (runtime or secret, and the id is machine-specific).

## One-time setup

1. `chrome://extensions` → **Developer mode** on → **Load unpacked** → `<agent-tools>/modules/chrome-bridge/extension`.
2. Create the home's `data/` folder and copy the ID from the extension card into `data/extension-id` (for example `mkdir -p ~/.config/agent-tools/chrome-bridge/data`, then paste the id into `~/.config/agent-tools/chrome-bridge/data/extension-id`).
3. `./install.sh` from the agent-tools root — renders and loads the launchd agent `com.tjdsneto.chrome-bridge` (it skips the agent until step 2 is done).
4. `chrome-bridge status` → `OK — daemon up, Chrome talking to the bridge.`

### Why the extension id is not in the repo, and what pins it

The manifest has no `key`, so Chrome derives an unpacked extension's id from the absolute path of the folder it was loaded from. A different checkout location, or moving this folder, gives a different id. The id is pinned in one place only: the home's `data/extension-id`. `bin/chrome-bridge start` reads it at start and passes it to the daemon as `--extension-id`, and the daemon uses it for two things: the `Origin` allowlist (`chrome-extension://<id>`) on `/poll`, `/reply`, `/event` and preflights, and the `Access-Control-Allow-Origin` echo. There is no native-messaging host manifest and no other allowed-origins list. `chrome-bridge status` also reads the file to print the `chrome://extensions/?id=<id>` reload link.

So when the id changes (the extension was loaded from a new folder):

1. In `chrome://extensions`, remove the old chrome-bridge card if it is still there, and **Load unpacked** from the new folder. An unpacked extension cannot be re-pointed at a new folder, and two loaded copies would both poll and both claim `Ctrl+Shift+B`.
2. Copy the new id from the card into the home's `data/extension-id`.
3. Restart the daemon, since it reads the id only at start: `launchctl kickstart -k gui/$(id -u)/com.tjdsneto.chrome-bridge`.
4. `chrome-bridge status` → `OK`, then `chrome-bridge cmd bridge.commands`.

The token does not change: it lives in the home and the extension never sees it. Until step 3, the daemon 403s every poll from the new copy, and `status` reports that as "daemon up, Chrome not talking".

## Versions, and why they matter here

Neither half hot-reloads, so "is the thing running the code on disk?" is a real question.

- The **extension** declares its `manifest.json` version on every poll; `/health` surfaces it as `extension_version`, and `chrome-bridge status` prints `STALE EXTENSION` when it differs from `extension/manifest.json` here. Bump the version and add an `extension/CHANGELOG.md` entry in the same commit as any change under `extension/` — a test asserts the two agree.
- The **daemon** has no equivalent check: a running daemon keeps serving old code silently. After editing anything under `daemon/`, restart it: `launchctl kickstart -k gui/$(id -u)/com.tjdsneto.chrome-bridge`.

## Commands

```sh
chrome-bridge status              # daemon up? Chrome talking?
chrome-bridge cmd bookmarks.count # send a command, print the reply
chrome-bridge cmd bookmarks.tree
chrome-bridge logs -f             # tail the daemon log
chrome-bridge test                # pytest suite
```

`chrome-bridge`, `agt chrome-bridge` and `modules/chrome-bridge/bin/chrome-bridge` are the same command.

`status` answers three questions, not two, because these look identical from the outside and have completely different fixes:

| Verdict | Meaning | Fix |
|---|---|---|
| `DAEMON DOWN` | nothing listening on the port | `chrome-bridge start`, or `launchctl kickstart gui/$(id -u)/com.tjdsneto.chrome-bridge` |
| `DAEMON UP, CHROME NOT TALKING` | the extension is not polling | Chrome running? extension enabled? `data/extension-id` current? |
| `NOT THE BRIDGE` | something else holds the port | `lsof -nP -iTCP:8787 -sTCP:LISTEN` |

## How it works

The extension parks a `GET /poll`; the daemon answers it the moment a command is queued. Replies and change events come back as POSTs. One `COMMANDS` registry in the extension is called by all three surfaces — CLI, `Ctrl+Shift+B`, and the toolbar popup — so a feature is implemented once.

A command sent while Chrome is closed is **queued, not rejected**, and applies when Chrome returns (bounded: 100 commands, 90s per command).

### Four things that look wrong and are not

Each is measured (Chrome 151), and each has cost real debugging. Do not "simplify" them.

1. **`manifest.json` has no `host_permissions`.** Host permissions make Chrome bypass CORS, and a non-CORS request carries no `Origin` — the header the daemon authenticates by. Adding `http://127.0.0.1/*` silently breaks auth: every request arrives with no Origin and gets a 403.
2. **The daemon echoes `Access-Control-Allow-Origin`.** Because of (1) the extension's fetches are real CORS requests, so without the echo it cannot read any response. Always the pinned origin, never `*`.
3. **The park is 25s and the keepalive is a 30s alarm.** An MV3 worker is killed at exactly 30.0s of no dispatched events, and outstanding I/O does **not** count — a parked fetch was measured *not* to keep it alive. A conventional 60s long-poll would kill the worker every cycle.
4. **`/poll` checks whether the peer is still there before handing over commands.** On macOS loopback a write to a closed socket *succeeds*; EPIPE only surfaces on a later write. So `try/except OSError` alone silently lost every command drained to a worker that had just died.

## Security

- Bound to `127.0.0.1` only. Never a wildcard CORS header.
- The **extension** authenticates by `Origin` — a browser sets it and a page cannot forge it, which blocks the real threat: a web page probing localhost. Proven by an integration test that runs a real page's `fetch` in a real browser and asserts it is blocked while the same URL is readable from the extension.
- The **CLI** authenticates by the `0600` `data/token` in the home.
- `Origin` is *not* a defense against local processes — anything running as you can send any Origin with curl. That is what the token is for, and its value is modest by design: such a process can already read your `Bookmarks` file and this folder.
- Not defended: root, or a compromised extension.

## Adding a feature

Add `extension/features/<name>.js`, call `register('<name>.<verb>', handler)`, and import it from `sw.js`. Nothing in `registry.js`, `transport.js` or the daemon should need to change. If it does, the registry boundary is wrong.

## Requirements

macOS, Google Chrome, `curl`. The daemon and CLI use the Python standard library only; the suite passed on Python 3.9 (the macOS system Python, which launchd's default `PATH` finds) and 3.15. The module's `.venv` exists for pytest; `./install.sh` builds it from `requirements.txt`.

## Tests

```sh
chrome-bridge test                                    # daemon + CLI suite (fast)
CHROME_BRIDGE_E2E=1 chrome-bridge test -k integration # launches a real, throwaway Chrome
```

The fast suite runs against temp homes (`tests/conftest.py` points `HOME`, `XDG_CONFIG_HOME` and `AGT_CHROME_BRIDGE_HOME` at temp folders). `test_cli.py` starts the real daemon through `bin/chrome-bridge start` in a temp home and plays the extension's part over HTTP, and checks the launchd template renders to a valid plist.

The extension JavaScript has **no unit tests** — there is no JS runner here, by design (adding one means Node, which this tool deliberately avoids). It is covered only by the integration test, which loads a staged copy of the extension over CDP, drives real `chrome.bookmarks` mutations inside the service worker, and asserts the events land in the journal on disk. **If you skip that test, the extension is untested.** Keep `sw.js` thin accordingly. Chrome mechanics that test depends on, all measured on Chrome 151: `--load-extension` is silently ignored, so the extension is loaded with CDP `Extensions.loadUnpacked`; that call does not start the service worker, so the test opens a page that sends a runtime message; and the staged copy gets its own id, since the id follows the folder path.

## Journal

Bookmark changes land in `data/journal/YYYY-MM.jsonl`, one raw Chrome event per line. `bookmarks status` summarises what changed since the last pull.

The journal is **observation, not truth**. `bookmarks pull` remains the only thing that refreshes the bookmarks home's `data/current.json`. Never reconstruct state from these records.

## Writes: three single-node commands, the rest is plan 2

All apply to a running Chrome immediately:

```sh
chrome-bridge cmd bookmarks.create '{"title":"probe","url":"https://example.com"}'
chrome-bridge cmd bookmarks.remove '{"id":"1384","expectUrl":"https://example.com"}'
chrome-bridge cmd bookmarks.update '{"id":"1384","expectUrl":"https://example.com","title":"new","url":"https://example.org"}'
```

`update` returns the **previous** title and url as well as the new ones. That is not decoration: `chrome.bookmarks.onChanged` reports only the new values, so the reply is the only record of what was overwritten — the journal cannot tell you what a bookmark used to be. (Editing an existing title/url was also the one write plain AppleScript could do live, so this command replaces an awkward path rather than opening a new one.)

`remove` and `update` both require **`expectUrl`** and refuse unless the node at that id actually has that url. That guard is what makes them safe to expose: Chrome's bookmark ids are small integers reused across sessions, so a stale or mistyped id could otherwise delete or rewrite something real. Both also refuse folders — deleting one is a different intent (`removeTree` would take its whole contents), and folder rename is simply not exposed.

**The line is drawn at "one node at a time", not at "no writes".** What is still plan 2 is the *declarative* direction: `move`, and any `apply`/`sync` that treats `current.json` as desired state and computes deletions from it. That is where a malformed or truncated file deletes hundreds of bookmarks, which is why plan 2 owes a reconciler plus the >30% loss guard `modules/bookmarks/scripts/apply.py` already has. Until then, `bookmarks push` still uses the file path with Chrome closed and `push --deferred` is untouched.

Recovery, if a single-node write goes wrong: the bookmarks home's `data/snapshots/` holds every pull, and if that home is under git, the history of `current.json` is a full backup too.
