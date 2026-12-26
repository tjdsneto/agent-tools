# bookmarks

Snapshot, organize, and (with approval) write back Chrome bookmarks. The bookmarks live in a data folder the person owns, so every pull is a snapshot they can diff and every push has a backup.

**Skill:** [`skills/browser/bookmarks`](../../skills/browser/bookmarks/SKILL.md) — the propose, decide, push workflow agents follow.

## Model: the agent proposes, the person decides, the scripts execute

An agent never changes Chrome on its own. It writes recommendation reports; the person approves; then the agent edits `data/current.json` and runs `bookmarks push` (which refuses to run while Chrome is open, and backs up first).

## Home folder

Code lives here; config and data live in a home folder outside the repo:

```
$AGT_BOOKMARKS_HOME            default ${XDG_CONFIG_HOME:-~/.config}/agent-tools/bookmarks
├── config.toml                optional, see below
└── data/
    ├── current.json           canonical copy of the bookmarks (Chrome's own JSON format)
    ├── current.md             readable view of current.json
    ├── snapshots/             one file per pull, plus pre-apply-* backups before each push
    ├── reports/               dead-link and other recommendation reports
    └── deferred-push.log      what `push --deferred` did
```

`bookmarks pull` creates the home and `data/` the first time it runs. Every other command needs the home to exist and says so in one line, naming the path and `AGT_BOOKMARKS_HOME`, when it does not.

`config.toml` is optional; every key has a default:

```toml
# Chrome's user data folder. Default: the macOS location.
chrome_user_data_dir = "~/Library/Application Support/Google/Chrome"
# Profile folder inside it. Default: "Default". CHROME_PROFILE in the environment wins.
chrome_profile = "Default"
```

To keep the history of `current.json` and `current.md`, put the home under git; snapshots are large (about 1 MB each for a thousand bookmarks) and only serve as local undo and as the base of the three-way compare, so a `.gitignore` with `snapshots/` in `data/` is a good default.

If chrome-bridge is installed, `bookmarks status` also reads its change journal from chrome-bridge's own home (`$AGT_CHROME_BRIDGE_HOME/data/journal`, default `${XDG_CONFIG_HOME:-~/.config}/agent-tools/chrome-bridge/data/journal`). A missing journal is normal and changes nothing.

## Sync: use the `bookmarks` command

```sh
bookmarks status [--verbose]   # which side changed since the last pull
bookmarks pull                 # Chrome -> home (snapshot + current.json + current.md)
bookmarks push [--dry-run]     # home -> Chrome (quit Chrome first; backs up)
bookmarks push --deferred      # wait for Chrome to quit, then push
bookmarks links / dupes        # reports (never delete anything)
```

`bookmarks`, `agt bookmarks` and `modules/bookmarks/bin/bookmarks` are the same command.

`status` is a **three-way** compare, because two-way can't tell "added in Chrome" from "deleted in the home". The newest pull snapshot is the common ancestor:

| Verdict | Meaning |
|---|---|
| `in-sync` | Chrome and the home agree |
| `pull` | Chrome moved ahead — snapshot it |
| `push` | the home has local edits Chrome hasn't seen |
| `conflict` | **both** changed since the last pull; pulling loses local edits, pushing loses Chrome's |

A URL is the sync identity, but the full set of folders it's filed in is compared too, because one URL can be filed in several folders and moving a single copy must still show up. Counts print as `URLs / entries` for that reason.

## Scripts (all under scripts/)

- `export.sh` — Chrome -> `data/current.json` + `data/snapshots/<ts>.json` (safe anytime)
- `sync.py` — three-way drift report (backs `bookmarks status`)
- `view.py` — `data/current.json` -> `data/current.md` (readable)
- `check-links.py` — probe URLs -> `data/reports/<ts>-dead-links.md` (flags, never deletes)
- `dupes.py` — duplicate-URL report (flags, never deletes)
- `apply.sh` / `apply.py` — `data/current.json` -> Chrome (quit Chrome first; `--dry-run` to preview)
- `push_deferred.sh` — waits for Chrome to exit, then runs `apply.sh`
- `_home.py` — resolves the home, its `config.toml`, and the chrome-bridge journal
- `checksum_probe.py` — re-validates the write-back strategy against a real Chrome (below)

`bin/bookmarks` resolves the home once and exports `BOOKMARKS_DATA`, `BOOKMARKS_CHROME_DIR` and `CHROME_PROFILE` to the shell scripts. Run on their own, the shell scripts fall back to the same defaults but do not read `config.toml`.

## Requirements

macOS and Google Chrome. Python 3.11+ to read a `config.toml` (it uses `tomllib`); without one, pull, status and dupes also ran on the macOS system Python 3.9. The scripts use the standard library only; the module's `.venv` exists for pytest.

## Tests

```sh
bookmarks test        # or: modules/bookmarks/.venv/bin/python -m pytest modules/bookmarks/tests
```

`./install.sh` builds the `.venv` from `requirements.txt`. The tests run against temp homes and a fake Chrome profile (`tests/conftest.py` points `HOME`, `XDG_CONFIG_HOME`, `AGT_BOOKMARKS_HOME` and `AGT_CHROME_BRIDGE_HOME` at temp folders), and `pgrep` is faked where Chrome must look running or gone.

## Write-back mechanics

`apply.py` writes `current.json` to Chrome's `Bookmarks` file with the `checksum` key **dropped** so Chrome rebuilds it on next launch (and `apply.sh` removes `Bookmarks.bak` so Chrome can't restore the old tree).

This was confirmed against a real Chrome (151), not assumed: `scripts/checksum_probe.py` seeds a throwaway `--user-data-dir` with a checksum-less file carrying a `PROBE-MARKER` bookmark, launches Chrome against it, quits, and re-reads. Chrome **kept our tree** and wrote a fresh 32-char checksum. The probe is automated, never touches the real profile, and is safe to re-run after any Chrome major upgrade (`python3 modules/bookmarks/scripts/checksum_probe.py`; exit 0 = still good).

If a future Chrome ever rejects a checksum-less file, the probe will say `REJECTED`; the fix is a `compute_checksum` helper in `_bookmarks.py` that sets the MD5 Chrome expects.

### Why there is no live "refresh Chrome" path

Chrome loads bookmarks into memory at startup, never re-reads the file, and overwrites it from memory on save/exit — so a push while Chrome runs is invisible **and** gets erased. The alternatives were investigated and don't exist:

| Approach | Verdict |
|---|---|
| Chrome CLI flags | No bookmark-related switch exists; flags are startup-only |
| AppleScript **read** (`get title/URL`, folder lists) | works live |
| AppleScript **edit** an existing item's title/URL | works live, applies instantly |
| AppleScript **create** (`make new bookmark item`) | **CRASHES Chrome** (SIGTRAP in `NSCreateCommand`, Chrome 151) — never run it |
| AppleScript **delete** | Not functional |

So adding or removing a bookmark through files can only happen with Chrome closed. Hence `bookmarks push --deferred`: it backgrounds a watcher that waits for Chrome to exit and writes in the gap before the next launch. Log: `data/deferred-push.log`; cancel with `pkill -f push_deferred.sh`. For live single-bookmark writes, chrome-bridge's `bookmarks.create` / `remove` / `update` commands go through the extension API instead.

### Push safety net

`apply.py` refuses any push that would drop **more than 30%** of the existing bookmarks — that shape is a mangled `current.json`, not a cleanup. Real prunes pass; use `--force` for a deliberate mass deletion. `--dry-run` skips the guard so you can always preview.
