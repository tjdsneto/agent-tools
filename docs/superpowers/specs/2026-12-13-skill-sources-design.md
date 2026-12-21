# Skill sources: design

Drafted 2026-12-13 with Tiago. Status: approved by Tiago on 2026-12-13.

## Problem

Two installers link skills into every harness, and they disagree.

| | agent-tools `install.sh` → `link_skill` | tjdsneto-setup `install.sh` → `symlink_skill` / `install_skill_dirs` |
|---|---|---|
| What it links | `skills/<name>/` of this repo | personal buckets: `ai/skills/shared`, `ai/skills/claude`, `ai/skills/cursor`, `ai/claude/plugins/tn/skills` |
| Which harnesses get a skill | per skill, `[skill.*].engines` in `manifest.toml` | per bucket (shared → all, claude → Claude only, cursor → Cursor only, tn → all but Claude) |
| Link shape | per file: `SKILL.md`, `references/`, `scripts/`, `CORE.md` | per file (`SKILL.md`, `references/`, `scripts/`, `assets/`) for buckets; whole directory for tn skills |
| Destination already a symlinked directory | writes through it | skips (guards the self-referential `SKILL.md` bug) |
| A real `references/` or `scripts/` directory at the destination | `ln -sfn` nests a link inside it | skips, leaves it in place |
| A real `SKILL.md` at the destination (someone's own skill of the same name) | replaced by the link | replaced by the link |
| Stale links | hardcoded list of two retired skills | none for skills |
| Cursor root | `~/.cursor/skills` | `~/.cursor/skills-cursor` (`personal_skill_root`) |

A bug fixed in one stays alive in the other, and both can destroy a user's own `SKILL.md`.

The Cursor split already loses skills. On 2026-12-13, of the setup's 41 shared skills only `decide` and `laya-decide` were present in either Cursor root; `dotfiles`, `journal` and the rest were gone. `~/.cursor/skills-cursor` holds `.cursor-managed-skills-manifest.json` and Cursor's own built-in skills, so Cursor appears to manage that folder itself. The cause of the loss was not verified.

Personal choices also live in the shared repo. `manifest.toml [enabled] harnesses` is Tiago's list, and `[harness.*].instruction_source` paths are the layout of tjdsneto-setup's `ai/instructions/`. Someone else who clones agent-tools gets Tiago's six harnesses and has no way to add their own skills without editing agent-tools.

## Goal

Another person (the first one is Jessika) clones agent-tools on their own Mac, runs `./install.sh`, and gets the agent-tools skills in the harnesses they actually use, with no tjdsneto-setup on the machine. To add their own skills, they declare a folder in a config file and rerun one command.

Tiago's setup stops carrying a linker. It declares its folders in the same config file and calls agent-tools.

This design covers the skills part of the install. The rest of `install.sh` for a second user (Python version, launchd agents, `tailscale serve`, the registry plugin, the inbox database, identity in skill text) is issue 0118.

## Related work

- **0070, the Skill Manager canonical-distribution project** (split; parts 0072–0075). It wants one logical identity per skill with a canonical origin, tree digests, conflict detection and recoverable apply, and Hermes fed from the canonical origin through Cockpit (`agent-tools/skills` as an external dir, decided 2026-12-07, apply on hold). Its part 0073 leaves open "manifest format, transport per harness (copy, link or external dir), and storage of third-party sources". This design answers those three for the link-based harnesses: the user config is the manifest of sources, the transport is a directory symlink, and third-party sources are folders the user declares. The ledger here is the "last managed state" 0070 asks for. Skill Manager stays the inventory and UI and reads the ledger; it does not get a second writer.
- **0012, which setup hooks and tools move here.** Independent; this design moves only the linker.
- **0118, another person can install agent-tools.** Holds every non-skill install problem found in the same review.

## Non-goals

- Windows or Linux. macOS only, as today.
- Subagents (`~/.claude/agents`), slash commands, hooks, and ana project agents. The same pattern can follow later.
- Lindris-scoped skills (`lindris-skills-sync`): project-local, a different mechanism.
- Publishing skills, a registry, or installing from GitHub URLs.
- Copy mode. Symlinks only, so edits in a source are live.

## Anti-goals

- agent-tools code and manifest never name tjdsneto-setup or any of Tiago's paths. Only the user's config does.
- The linker never deletes, replaces or writes into anything it did not create. A link made by either old linker counts as created by it (section 5).

## Approaches

| | What | Trade-off | Verdict |
|---|---|---|---|
| **A. Declared sources** | A per-user config lists enabled harnesses and extra skill folders. agent-tools owns one linker that installs its own skills plus every declared folder, and records what it created so it can clean up. | Most work: a user-config layer, one linker that merges both edge-case sets, tests, and a migration for Tiago's existing links. | **Picked.** The per-user harness list has to exist anyway for a second user; once it does, declaring folders in it costs little. |
| B. Wrap the Vercel `skills` CLI | agent-tools and setup call `npx skills add <path> -g -a …`. | Less code to own and a tool people already know. But an npm dependency, and its coverage of DeepSeek Harness, Hermes and Tiago's Antigravity root is unverified. Every policy here (per-skill engines, the Hermes rule, never writing into Cursor's managed folder, cleanup by ledger) would sit in the wrapper anyway; the symlinking itself is the small part. | Not as a wrapper. It is used alongside, for skills that come from GitHub (section 7). |
| C. Extract the linker only | Move the setup's linker to `agent-tools/lib`; setup sources it. | Cheapest; ends the duplicated bugs. | Rejected: the second user still inherits Tiago's harness list and can't add skills. |

Context from research (2026-12-13): the `SKILL.md` format is an open standard (agentskills.io, now under the Linux Foundation's Agentic AI Foundation). How skills get installed is not standardized; Vercel's `skills` CLI is the most used installer. Some harnesses converge on reading `.agents/skills/`. A later option is one canonical `~/.agents/skills` store, linked only into harnesses that don't read it natively. Out of scope here.

## 1. The user config

`$XDG_CONFIG_HOME/agent-tools/config.toml`, default `~/.config/agent-tools/config.toml`. agent-tools already keeps `gemini-accounts` in that directory.

```toml
# Harnesses this machine uses. Names come from manifest.toml [harness.*].
harnesses = ["claude", "cursor", "codex", "agy", "dsh", "hermes"]

# Optional: a harness whose skill folder differs on this Mac.
# [harness.agy]
# skill_root = "~/.gemini/antigravity/global_skills"

# Extra skill folders. Each folder holds <name>/SKILL.md skill directories.
# engines omitted = every enabled harness that accepts user sources (see below).
[[skills.source]]
path = "~/projects/tjdsneto-setup/ai/skills/shared"

[[skills.source]]
path = "~/projects/tjdsneto-setup/ai/skills/claude"
engines = ["claude"]

[[skills.source]]
path = "~/projects/tjdsneto-setup/ai/claude/plugins/tn/skills"
engines = ["cursor", "codex", "agy", "dsh"]

# Global instruction file per harness (see section 4).
[instructions]
claude = "~/projects/tjdsneto-setup/ai/instructions/claude/CLAUDE.md"
cursor = "~/projects/tjdsneto-setup/ai/instructions/cursor/user-rules.md"
```

- **Who owns the file:** the user, not agent-tools. The agent-tools repo never holds a filled-in config; that would put one person's choices back in the shared repo. Tiago's setup repo versions his file (for example `ai/agent-tools/config.toml`) and its installer symlinks it to `~/.config/agent-tools/config.toml`, the same way it links `CLAUDE.md`. Someone without a setup repo keeps the generated file where it is, or versions it in their own dotfiles.
- **First run with no config:** `install.sh` detects harnesses (binary on `PATH`, or its skill root's parent exists), writes the config with that list and no sources, and prints what it chose and the file's path. When a config exists, as a file or a symlink, it is never rewritten.
- **`manifest.toml` keeps the catalog:** each harness's definition (skill root, instruction destination, engines) and each agent-tools skill's `engines`. `[enabled]`, `instruction_source` and Cursor's `personal_skill_root` move out or go away.
- **Root override:** `[harness.<name>] skill_root` in the config replaces the manifest's root for that machine. The ledger records destinations, so changing a root moves the links on the next run.
- **Hermes takes user sources only when asked.** The catalog marks Hermes `user_sources = false` (today's `personal_skills = false`). A source reaches Hermes only when its `engines` names `hermes`. Reason: on Tiago's Mac, Cockpit already feeds Hermes through `skills.external_dirs` (the setup's shared and claude buckets, and `agent-tools/skills`), and Hermes lets a local skill win a name clash, so links would shadow that route. A second user without Cockpit can opt a source in. agent-tools' own skills keep their `[skill.*].engines` (`inbox`, `whatsapp` link into Hermes as today).
- **One reader:** `scripts/manifest` reads the config for the enabled list, so `agt models`, `agt harnesses`, ana, the registry and budget all see the same list. tjdsneto-setup's `ai/harness-registry` becomes a thin call to `agt harnesses` (or is removed).
- A source path that does not exist is a warning, not an error, so a config can name a repo that isn't cloned yet.

## 2. One linker

`agt skills install [--dry-run]` and `agt skills status`. Python, next to `scripts/manifest`. It needs Python 3.11+ for `tomllib`, and stock macOS ships 3.9, so `install.sh` finds a 3.11+ interpreter first (Homebrew's, or `python3.1x` on `PATH`) and stops with a message naming `brew install python` when there is none.

**What gets linked.** agent-tools' own `skills/` first, gated by `[skill.*].engines`. Then each `[[skills.source]]` in config order, gated by its `engines`. A skill is any `<source>/<name>/SKILL.md`. Disabled harnesses get nothing. Hermes gets links only when its root exists, as today.

**One root per harness.** Every link for a harness goes to its one skill root. For Cursor that is `~/.cursor/skills`; the linker never writes into `~/.cursor/skills-cursor`, which Cursor manages.

**Name collision.** The first provider of a name wins. A later source with the same name is skipped with a warning that names both paths.

**Link shape.** One directory symlink per skill: `<skill_root>/<name> -> <source>/<name>`. It carries every sibling file (`references/`, `scripts/`, `assets/`, review-pr's phase files) without a list. Every harness here loads a directory-linked skill: the tn skills show it for Cursor, Codex, Antigravity and DeepSeek Harness; on 2026-12-13 six directory-linked skills in `~/.claude/skills` loaded in Claude Code, and `hermes skills list` showed the two in `~/.hermes/skills` as local and enabled (both relative links; an absolute one was not checked in Hermes).

**Ownership ledger.** `~/.local/state/agent-tools/skill-links.json` records each link the linker created: destination, target, which source, which harness. It is the only thing that authorizes a removal.

**Safety rules,** the union of both linkers today, plus the `SKILL.md` case neither covers:
- Destination absent: create the link and record it.
- Destination is a symlink to the same target: no-op.
- Destination is a symlink to somewhere else: skip and report, unless the ledger says it's ours (then retarget).
- Destination is a real directory or file: skip and report. One exception, for migration only (section 5).
- Never write through a symlinked directory.

**Cleanup.** After linking, every ledger entry not produced by this run is removed if the destination is still a symlink pointing at the recorded target, then dropped from the ledger. This covers a skill deleted from a source, a source removed from config, a harness disabled, and a root changed. It replaces the hardcoded retired-skill list in `install.sh`.

`--dry-run` prints the same plan (create / retarget / migrate / adopt / skip / remove) and changes nothing. `status` lists each skill, its source, and which harnesses have it, including skips and why.

## 3. What each repo does after

- **agent-tools `install.sh`:** finds Python 3.11+, then calls `agt skills install` instead of its own `link_skill` loop and retired list. The maestro links stay as they are (upstream plugin, separate concern).
- **tjdsneto-setup `install.sh`:** links its versioned `config.toml` into `~/.config/agent-tools/` (section 1), then its own skills step ("4/5 Skills") becomes a call to `agt skills install` when `agt` is on `PATH`, otherwise a skip with a message. `symlink_skill`, `install_skills`, `install_skill_dirs` go away.
- **tjdsneto-setup `ai/skills/cursor`:** not a source. Its folders are copies of Cursor's built-in skills, and Cursor rewrites them (four showed as modified in the setup repo on 2026-12-13). Whether the setup keeps them at all is a setup chore, outside this design.
- **skill-manager:** can read the ledger to show each skill's source. Optional, not part of this work.

## 4. Instructions

Same split, smaller. The manifest keeps each harness's destination (`~/.claude/CLAUDE.md`, `~/AGENTS.md`, …). The user config's `[instructions]` names the source file per harness. `agt instructions install` links them with the same safety rules (back up a real file once, as setup's `ai/instructions/install.sh` does today). A harness with no entry is left alone. This part is separable: it can ship after the skills part.

## 5. Migration for Tiago

**Adoption rule.** A link made by either old linker counts as the new linker's own when it points into agent-tools' `skills/` or into a declared source. The first run adopts it into the ledger, then treats it like any ledger entry: kept if the new layout produces it, retargeted or removed if not. A real directory whose every entry is a symlink into the same skill's source is a per-file install from an old linker; it is replaced with the directory link. A real directory with any non-symlink inside is skipped and reported.

This is what moves the tn directory links (28 on 2026-12-13) and the remaining per-file links out of `~/.cursor/skills-cursor` into `~/.cursor/skills`, without touching Cursor's own skills there.

1. Write `~/.config/agent-tools/config.toml` with today's six harnesses, the setup buckets as sources, and the instruction files.
2. `agt skills install --dry-run`. Expected: agent-tools skills and the shared buckets show as "migrate" (per-file directories become directory links), tn skills as "adopt", then "remove" from `skills-cursor` and "create" in `~/.cursor/skills`; nothing of Cursor's own skills appears.
3. Review the skips: any foreign link or real directory the dry run won't touch.
4. Run it. Check that a setup skill such as `dotfiles` now loads in Cursor. Then remove the linker from setup's `install.sh`.

## 6. A tool of its own

`agt skills` is registered in `manifest.toml` as a `[[tool]]`, so the README table lists it next to the others. Harnesses are entries in the catalog, not code paths: Hermes is one more `[harness.*]` with `user_sources = false`, and adding a harness is adding an entry (`add-harness` skill), not changing the linker.

## 7. Skills from GitHub

The Vercel `skills` CLI already runs on Tiago's Mac. On 2026-12-13, `~/.agents/skills` held 25 skills it installed from GitHub (`vercel-labs/skills`, `supabase/agent-skills`, the caveman set, …), with its lockfile `~/.agents/.skill-lock.json` (version 3: source repo, folder hash, install and update times), and relative links from harness roots such as `~/.claude/skills/impeccable`.

That stays as it is. It fetches, pins and updates third-party skills; this linker installs local folders. They meet only at the harness roots:
- A link the Vercel CLI made is foreign to this linker: skipped and reported by `status`, never removed.
- A name both provide: whoever linked first keeps it, and `status` shows the clash.
- Not done here: declaring `~/.agents/skills` as a source. The Vercel CLI already links those skills itself; two writers on one link is what this design removes.

## 8. Tests

Each runs against a temporary `HOME`:
- Fresh install, no config: detection writes the config; only detected harnesses get links.
- Second run changes nothing.
- A real `SKILL.md` at a destination survives untouched, and is reported.
- A skill removed from a source: its links go; a foreign symlink and a real directory with the same name stay.
- A harness removed from config, and a root changed in config: old links go, new ones appear.
- A source with no `engines`: linked to every enabled harness except Hermes; with `engines = ["hermes"]`: linked to Hermes.
- A config that is a symlink into another repo: read, never rewritten.
- A relative link made by another tool (the Vercel CLI's shape): skipped, reported, never removed.
- Collision between agent-tools and a source: agent-tools wins, warning printed.
- Migration: a per-file directory from each old linker becomes a directory link; a real directory with one non-symlink file inside is skipped; a link in `skills-cursor` into a declared source moves to `~/.cursor/skills`; an entry of Cursor's own in `skills-cursor` is untouched.
- Destination is a directory symlink into a source: no write-through.
- No Python 3.11+: `install.sh` stops with the message, before any link.

## Calls made in review

The draft went to an independent reader who had to plan from it. Its questions were settled as follows; each is the drafter's call unless Tiago changes it.

- **Cursor root:** `~/.cursor/skills` only; old links in `skills-cursor` that point into a source are adopted and moved.
- **Hermes:** no user sources unless a source names it; agent-tools' own Hermes skills unchanged.
- **Install scope:** skills only; the rest of `install.sh` is 0118.
- **Root override:** allowed per harness in the user config.

## Calls left to the builder

- Exact subcommand names and the ledger's format.
- Whether `install.sh` asks before writing the first config or just writes and prints it (default: write and print).

## Decided with Tiago after the draft

- **0073:** this design is the answer to 0073's open questions for link-based harnesses (2026-12-13). Hermes stays on Cockpit's external-dir route from 0070.

- **Approved with the design (2026-12-13):** the config belongs to the user and the setup repo versions Tiago's and links it in (section 1); the Vercel CLI is used alongside for GitHub skills, not wrapped (sections 6 and 7).
