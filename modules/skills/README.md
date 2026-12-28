# agt skills

Links skills into every harness this machine enabled: agent-tools' own `skills/` (grouped under `skills/<family>/<name>/`) first, then each folder the user declares. Each link is one directory symlink, `<skill_root>/<name> -> <source>/<name>`, so a skill's `references/`, `scripts/` and other files come along with it. Edits in a source are live.

```
agt skills install [--dry-run]   # link, retarget and clean up; --dry-run prints the plan and changes nothing
agt skills status                # the same plan, with each link's source and harnesses
```

Each line is `<kind> <name> <dest> -> <target>  (<reason>)`, where kind is `create`, `noop`, `adopt`, `migrate`, `retarget`, `regenerate`, `skip` or `remove`; a line for a generated folder ends with `(from <source skill folder>)`. `status` shows a generated folder that `install` would rebuild as `stale`.

After a skill is changed, removed or added, run `agt skills install`. Nothing refreshes on its own. Warnings (a missing source, a name two providers both have) go to stderr.

## Config

`$XDG_CONFIG_HOME/agent-tools/config.toml`, default `~/.config/agent-tools/config.toml`, read by `lib/user_config.py`. With no config, `install` detects the harnesses (a binary on `PATH`, or the parent of a skill root exists) and writes a starter. It never rewrites an existing config, file or symlink.

```toml
harnesses = ["claude", "cursor"]       # names from manifest.toml [harness.*]; leave it out and none is enabled

[harness.claude]                       # optional: a different skill root on this machine
skill_root = "~/elsewhere/skills"

[[skills.source]]                      # a folder of <name>/SKILL.md skills
path = "~/my-skills"                   # relative paths resolve against the config file's real location
engines = ["claude"]                   # optional; omitted = every enabled harness that takes user sources
prefix = "amskills"                    # optional; its skills install as amskills:<name> (see Prefixes)
```

- agent-tools' own skills go where `[skill.<name>].engines` in `manifest.toml` says.
- A config without `harnesses` enables no harness, so `install` would remove every link it made; `scripts/manifest config check` and `agt skills install` warn about it. The starter always writes the key.
- A harness with `user_sources = false` in the manifest (Hermes) takes a source only when the source's `engines` names it. Hermes is linked only when its skill root exists.
- In a source, only `<name>/SKILL.md` folders count; names starting with `.` and folders without a `SKILL.md` are ignored.
- The first provider of a name wins at each destination; the later one is skipped with a warning naming both paths.

## Prefixes

A prefix marks where an installed skill came from. agent-tools' own skills take `[skills] prefix` from `manifest.toml` (`agt`), and a source takes its own `prefix`. The installed name is `<prefix>:<name>`, or `<prefix>-<name>` in a harness whose manifest entry sets `prefix_separator = "-"` (dsh, which drops names with `:`). A prefix is lowercase letters, digits and hyphens, starting with a letter or digit; a source with any other prefix is skipped with a warning. A source without one installs as before.

How the name reaches the harness depends on its manifest `skill_name`:

- `skill_name = "folder"` (Claude, Cursor): the harness names a skill after its folder, so the link itself carries the name: `<skill_root>/agt:conversation -> <source>/conversation`. Edits are live.
- otherwise (Codex, Antigravity, dsh, Hermes): the harness reads `name:` from `SKILL.md`, so the link points at a generated folder, `$XDG_STATE_HOME/agent-tools/generated-skills/<harness>/<installed name>/` (default `~/.local/state/...`). It holds a copy of the source `SKILL.md` with only the frontmatter `name:` value replaced, a symlink to each other top-level entry of the source skill (dotfiles left out), and `.agt-source`, a JSON marker with the source folder, the installed name, the source `SKILL.md` sha256 and the linked entries. A skill whose `SKILL.md` has no frontmatter `name:` is not installed in these harnesses; the run warns.

`install` rebuilds a generated folder (`regenerate`) when its source `SKILL.md` or entry list changed, and deletes it together with its link when the skill is no longer wanted. A folder without a marker is never replaced or deleted. Collisions are checked on the installed name. Ledger entries for generated folders also record `skill` (the source skill folder) and `generated: true`.

## agt instructions

```
agt instructions install [--dry-run]   # link each enabled harness's instruction file; --dry-run changes nothing
```

The destination is `[harness.<name>].instruction` in `manifest.toml` (`~/.claude/CLAUDE.md`, `~/AGENTS.md`, …); the source is the user config's `[instructions]` table, relative paths resolved like source paths:

```toml
[instructions]
claude = "../instructions/claude/CLAUDE.md"
```

A harness with no entry, or not enabled, is left alone. Destination absent: `create` the link. Already a link to the same file: `noop`. A real file: `backup` copies it to `<dest>.backup` once and puts the link in its place; when that backup already exists, the file is skipped instead, so a backup is never overwritten. A link elsewhere, a folder, or a missing source: `skip`. No config: nothing happens (`agt skills install` writes the starter).

## The ledger

`$XDG_STATE_HOME/agent-tools/skill-links.json`, default `~/.local/state/agent-tools/skill-links.json`:

```json
{"version": 1, "links": [{"dest": "...", "target": "...", "source": "agent-tools", "harnesses": ["claude"]}]}
```

One entry per destination; `source` is `agent-tools` or the source path as written in the config. Only a link in the ledger is ever retargeted or removed, and only while it still points where the ledger says. Anything else at a destination (a real file or folder, someone else's link) is skipped and left alone, and the linker never writes inside a symlinked folder. A ledger entry that is no longer wanted (skill deleted, source or harness removed, root moved) is removed on the next run. The file is replaced atomically.

## Links from the old linkers

A link counts as this tool's own when it points straight at a skill folder in agent-tools' `skills/` or in a declared source, even with no ledger entry (an old `install.sh` made it, or a run crashed before saving the ledger). The run adopts it, then treats it like a ledger entry: `adopt` when it already points at the wanted skill, `retarget` when another skill wins the name, `remove` when nothing wants it there.

- A real folder whose every entry is a symlink into one skill folder of those roots is an old per-file install: `migrate` replaces it with the directory link, or `remove` deletes the links and the empty folder when nothing wants it. A folder with anything else inside (a real file, a link elsewhere) is skipped, and so is an empty one.
- Each enabled harness's skill root is scanned, and so are its `legacy_skill_roots` in `manifest.toml` (Cursor: `~/.cursor/skills-cursor`). Nothing is ever created in a legacy root; only adopted links and per-file folders are removed from it. Cursor's own skills there are real folders and are not listed.
- A legacy install for a skill still wanted in the new root is removed only after the replacement points to the intended source and can load its `SKILL.md` without the old install. If that check fails, the install command reports the blocked move, keeps the old install and exits with an error.
- Before changing anything, the run works out how every skill in the scanned folders would read its `SKILL.md` once the whole plan is applied. A change that would leave a skill unreadable is not made: a link that would loop, or rest on a link this run removes, is refused, and a removal or retarget that a working skill reads through (another harness's link, someone else's link) is kept. Each one is reported as a blocked `skip`, and install exits with an error.
- A skill root reached through a symlink is reported and skipped. Install exits with an error and preserves any existing ledger entries there.
- Any other symlink in a scanned folder (the Vercel `skills` CLI's relative links, a link into an undeclared folder) is listed as `skip` and never touched.
