# skill-sauce

Add your own instructions or side effects to any skill without editing the skill. Shared and team skills have to stay free of one person's workflow (a timer they start, a log they keep, a reminder only they want). The extra lives in your sauce home instead, one folder per skill, and a Claude Code hook layers it on whenever that skill is invoked.

Claude Code only: it is the harness that emits hook events around its `Skill` tool. Other harnesses load skills without an event to hang this on.

## How it fires

`install` registers `bin/skill-sauce` twice in `~/.claude/settings.json`, both with matcher `Skill`:

- `PreToolUse` runs `skill-sauce pre`
- `PostToolUse` runs `skill-sauce post`

Every Skill-tool call runs both phases. Each reads the hook JSON on stdin, resolves the skill name, and applies that phase's sauce if a folder in the home matches. No folder, or no file for that phase, does nothing. The hook always exits 0, so a broken or slow sauce never blocks the skill.

```
model calls Skill(<name>)
        │  ◄── pre:  before the skill's instructions load
        ▼
skill instructions load ─► Skill tool returns
        │  ◄── post: after they load, before the model follows them
        ▼
model reads the skill plus your sauce, then acts on both
```

The Skill tool returns once the skill is loaded, not once the model has acted on it. So `post` also lands before the work: the model reads the skill and your addendum together. Neither phase means "after the skill finished".

## Files in a sauce folder (all optional)

| File | Phase | Effect |
|---|---|---|
| `pre-prompt.md` | pre | injected as `additionalContext` above the skill text, so your framing is read first |
| `pre.sh` | pre | run before the skill loads |
| `post-prompt.md` (alias `prompt.md`) | post | injected below the skill text; recency favors it as an override |
| `post.sh` (alias `sauce.sh`) | post | run after the skill loads |

Use a prompt file when the effect needs the model's judgment or live context (the arguments, the repo state). Use a script for a blind deterministic effect (start a timer, append to a log). A script runs only when it is executable, its output is discarded so it cannot corrupt the hook's JSON, and it gets:

- stdin: the raw hook JSON (on `post` it includes `tool_response`; on `pre` the tool has not run yet)
- `SKILL`: the normalized skill name; `SKILL_RAW`: the name exactly as reported
- `SKILL_ARGS`: the skill's argument string, possibly empty
- `SKILL_PHASE`: `pre` or `post`

In a prompt file, `{{args}}` becomes the argument string and `{{skill}}` the normalized skill name.

## The folder name is the match key

The hook looks for `<home>/<name>/`, where `<name>` is the skill name the Skill tool reports. It tries the raw name first, then the name with a leading `monorepo-` or `monorepo:` removed. A skill that a monorepo shares with other repos can be reported bare inside that monorepo and prefixed elsewhere; one folder with the bare name catches both. Name a folder with the exact raw form to target one form only. Any other prefix stays part of the name, so check the reported name before you name a folder.

To see the names the tool reports, read `<home>/_payloads.log`: the hook records the first 50 payloads it sees (phase-tagged) there, so the live `tool_input` shape and the skill names are on record.

## Set up the home folder

The hook reads sauce from `$AGT_SKILL_SAUCE_HOME`, default `${XDG_CONFIG_HOME:-$HOME/.config}/agent-tools/skill-sauce`. There is no config file: the home is just the sauce folders.

```
skill-sauce/
  _payloads.log          written by the hook (first 50 payloads)
  <skill-name>/
    pre-prompt.md
    pre.sh               chmod +x
    post-prompt.md       (or prompt.md)
    post.sh              (or sauce.sh), chmod +x
```

1. `mkdir -p ~/.config/agent-tools/skill-sauce/<skill-name>`, or link that path to a folder you already keep under version control.
2. Add any of the files above.
3. Invoke the skill in a new session and check the result.

New sauce folders are picked up on the next Skill call. A newly installed hook needs a new session.

`agt skill-sauce home` prints the home, or exits 1 with one line naming the path and `AGT_SKILL_SAUCE_HOME` when it is missing. In the hook phases a missing home just means no sauce. The hook never creates the home, so you can still put a link there; the payload log is written only into a home that exists.

## Install

`./install.sh` at the repo root runs `modules/skill-sauce/install` when Claude Code is enabled in `manifest.toml`. The merge removes any hook command whose program is `…/modules/skill-sauce/bin/skill-sauce` (or `skill-extra-sauce-hook`, this hook's earlier name), then appends the two `Skill` groups. Other hooks keep their place, and running it again changes nothing.

## Requirements

bash and `python3` (the hook parses JSON with the standard library); Python 3.11+ for `install` (it reads `manifest.toml`).

## Tests

```bash
bash modules/skill-sauce/tests/test_skill_sauce.sh   # pre/post output against tests/fixtures/sauce, home lookup
bash modules/skill-sauce/tests/test_install.sh       # install against a temp HOME
```
