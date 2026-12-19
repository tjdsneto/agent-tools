# projects

Machine-local registry of Tiago's projects for agent-tools. Each project has a unique short code (2–3 lowercase letters), one or more root paths, and an optional icon (emoji or image file) and colour. Other modules (the inbox first) look a cwd up through this registry instead of guessing from folder names.

`x` is reserved for “no project”.

## Home folder

| Setting | Meaning |
|---|---|
| `AGT_PROJECTS_STORE` | Full path of the registry JSON. Overrides the home folder. |
| `AGT_PROJECTS_HOME` | The home folder. |
| default | `${XDG_CONFIG_HOME:-~/.config}/agent-tools/projects` |

The store file is `registry.json` inside the home folder. The first write creates the folder. This follows the same config-area pattern as park, gmail, and bookmarks (`~/.config/agent-tools/…`), not the agent-registry's data dir under `~/.local/share`, because this registry is edited configuration rather than live session state.

## Commands

```bash
agt projects list [--json]
agt projects show <code|name> [--json]
agt projects add --name NAME --code XX --root PATH [--root PATH…] [--icon EMOJI_OR_FILE] [--colour '#rrggbb']
agt projects change <code|name> [--name NAME] [--code XX] [--add-root PATH] [--remove-root PATH] [--icon …] [--clear-icon] [--colour …] [--clear-colour]
agt projects lookup <cwd> [--json]
agt projects seed [--apply] [--ana-registry PATH] [--inbox-dsn DSN] [--json]
```

`add` and `change` refuse a code already in use (case-insensitive) and a root that overlaps another project's root; the error names the clash. `seed` proposes entries from ana's `registry.json` and from inbox-stored project paths that are git roots or hold `.ana/`. It prints a preview by default and writes only with `--apply`.

## Lookup

`project_for_cwd(cwd)` (Python) and `agt projects lookup`:

1. Linked git worktrees resolve to their main checkout (same idea as the inbox's 0103 fix).
2. Among registered roots that contain that path, the longest root wins.
3. A cwd under no root returns no project.

Import from other modules:

```python
from agent_projects import project_for_cwd, project_for_path, load
```

Put `modules/projects/src` on `PYTHONPATH` (the inbox launcher already does).

## Store format

```json
{
  "version": 1,
  "projects": [
    {
      "name": "agent-tools",
      "code": "at",
      "roots": ["/Users/tjdsneto/projects/agent-tools"],
      "icon": "🧰",
      "colour": "#336699"
    }
  ]
}
```

## Tests

```bash
cd modules/projects
python3 -m venv .venv && .venv/bin/pip install pytest
.venv/bin/python -m pytest -q
```
