# park

Parks a session thread for later, so an idea you step away from is not lost, and recalls it by topic or by time. One JSON file holds two tiers: the **parking lot** (active, deliberately small) and the **graveyard** (stale ideas, never deleted). Recall is always started by the person; nothing resurfaces on its own.

**Skill:** [`skills/act/parked-ideas`](../../skills/act/parked-ideas/SKILL.md) writes the summary, detects the working context, and ranks fuzzy recall. This CLI only does the mechanical JSON work.

`park`, `agt park` and `bin/park` are the same command. Python 3 standard library only, no virtualenv.

## Commands

```bash
park add --session <id> --title T --summary S --keywords a,b \
  [--project P] [--cwd D] [--branch B] [--pr URL] [--repo org/repo] [--note N]
park list [--all] [--stale-days N] [--json]   # --all adds the graveyard
park search <terms...> [--all] [--json]       # every term must match title, summary, keywords, note or project
park show <id>                                # one entry as JSON
park bury <id>                                # move to the graveyard
park unpark <id>                              # back to the parking lot
park config staleDays <N>                     # entries older than N days are flagged in `park list` (default 30)
```

The id is the first 8 characters of the session id, longer only when another parked session shares that prefix. Parking the same session again updates its entry instead of adding a second one. `park add` prints `Parked <id>: <title>` (or `Updated parked idea <id>: <title>`); other tools read the id from that line.

## Home folder

The store is `parked-ideas.json` in the park home folder:

| Setting | Meaning |
|---|---|
| `PARK_STORE` | Full path of the store file. Overrides the home folder; kept from before the move. |
| `AGT_PARK_HOME` | The home folder. |
| default | `${XDG_CONFIG_HOME:-~/.config}/agent-tools/park` |

A new user needs no setup: the first `park add` creates the folder and the file. Until then, read commands print an empty lot and one line on stderr naming the path and `AGT_PARK_HOME`. There is no config file; the only setting, `staleDays`, lives inside the store.

To keep the store somewhere else (a synced or versioned folder), either set `AGT_PARK_HOME`, or link the home folder to it:

```bash
mkdir -p ~/.config/agent-tools
ln -s /path/to/your/kept/park ~/.config/agent-tools/park
```

Linking the file itself also works: writes go to the link's target, so the link survives (writes are atomic, a temp file renamed over the target). A home linked to a folder that does not exist fails on the first write with one line naming the path.

## Store format

```json
{
  "config": {"staleDays": 30},
  "entries": [
    {
      "id": "a1b2c3d4",
      "sessionId": "a1b2c3d4-…",
      "title": "…", "summary": "…", "keywords": ["…"],
      "project": null, "cwd": null, "branch": null, "pr": null, "repo": null, "note": null,
      "status": "parked",
      "parkedAt": "2026-01-01T00:00:00Z",
      "buriedAt": null
    }
  ]
}
```

`status` is `parked` or `buried`. A store that is not valid JSON makes every command exit 1 with one line on stderr, rather than overwrite it.

## Tests

```bash
python3 modules/park/tests/test_park.py -v
```

They run against a temp `HOME` and a temp park home, and cover every command, the home lookup (env var, XDG default, `PARK_STORE`, missing home, linked home and linked file, dangling link), and `agt park` plus the shim through a symlink.
