# Detection Recipes

Mechanical detections for `audit-skill` Step 2. Run from the repo root. Set `S` to the skill name once.
The paths assume `.claude/skills/$S/`; for another layout, point `F` at the skill's `SKILL.md` and read
`.claude/skills` as that folder in every command below.

```bash
S=create-pr                       # the skill under audit
F=".claude/skills/$S/SKILL.md"
mkdir -p "tmp/audit-skill-$S"
```

**Always run:** 1–3, 7, and 8 — cheap, objective, and each catches a defect that fails silently.
**Judgment required:** 4–6 and 9 — the commands only surface candidates; you classify every hit.

---

## 1. Consolidation history — has anyone ever gone back?

The strongest signal of accretion. Counts commits that net-**added** lines vs. net-**removed**.

```bash
grew=0; shrank=0
while read -r add del; do
  [ -z "$add" ] && continue
  if [ "$add" -gt "$del" ]; then grew=$((grew+1)); elif [ "$del" -gt "$add" ]; then shrank=$((shrank+1)); fi
done < <(git log --follow --numstat --format="" -- "$F" | awk 'NF==3{print $1, $2}')
echo "$S: ${grew} growing / ${shrank} reducing commits · $(wc -l < "$F" | tr -d ' ') lines"
```

**Reading it:** a grow:shrink ratio above ~8:1, or **zero** reducing commits, means the file has never
been consolidated. That is a reason to audit, not a defect by itself — a young skill legitimately only
grows. Weigh it against age and commit count.

## 2. Insertion-scar numbering

Decimal and lettered steps are fossils of insert-without-renumber.

```bash
# Permissive heading match, same reason as recipe 5 — styles vary across the corpus
# ("### Step 4:", "## Step 7 —", "### 1."). Requiring a trailing [:.] makes every
# em-dash heading invisible, and empty output is indistinguishable from "no scars".
grep -oE "^#+ (Step )?[0-9]+(\.[0-9]+)*[a-z]?" "$F" | sed 's/^#* *//' | tr '\n' ' '; echo
```

Flag:
- **Decimal steps** (`1.5`, `4.2`) — one insertion each
- **Second-order decimals** (`2.5` followed by `2.6`) — an insertion into an insertion
- **Lettered steps** (`2a`) — especially when they appear *before* their base number in document order,
  which is a genuine ordering defect, not just cosmetic
- **`Step 0`** — a step prepended because renumbering felt too expensive

Do not act on this without recipe 3.

## 3. Inbound cross-references — the renumbering trap

**Always run before proposing any heading change.** A stale step reference fails silently.

```bash
# References to this skill's step numbers from anywhere else
grep -rnoE "$S Step [0-9]+(\.[0-9]+)?" .claude/ docs/ 2>/dev/null | grep -v "^\.claude/skills/$S/"

# Any reference to the skill at all (invocation sites, prose mentions)
grep -rln "$S" .claude/ docs/ 2>/dev/null | grep -v "^\.claude/skills/$S/"
```

Note which **sync namespace** each referrer is in — `.claude/skills/`, `.claude/agents/`,
`.claude/commands/`, `docs/`. Cross-namespace referrers are the ones to leave alone: a step number in
one namespace is not safely renumbered when another namespace references it by number.

**Expect false positives and eyeball every hit.** The pattern matches prose that merely *mentions* a
step — worked examples, this file's own illustrations, review notes — not just live cross-references. A
hit is only load-bearing if an agent following that file would need the step to exist. Classify before
you renumber; the count alone tells you nothing.

### Also sweep the file you are renumbering, with a loose pattern

Inbound references are only half the risk. A skill's **own internal** references break just as silently,
and they hide behind pattern variation — plurals, ranges, en-dashes, missing parentheses:

```bash
# Every step reference in any form, headings excluded. Decimal-aware: without the
# optional (\.[0-9]+)? a reference to "Step 4.5" reads as "Step 4" and resolves
# against the surviving integer prefix, which is the renumbering trap this closes.
grep -nEi "steps? [0-9]+(\.[0-9]+)?(–[0-9]+(\.[0-9]+)?)?" "$F" | grep -vE ":#+ (Step )?[0-9]"

# Then assert each resolves to a heading that exists. Permissive heading match for
# the same reason as recipe 5 — hardcoding "^### Step" builds an EMPTY defined set
# on any skill using # or ##, and then reports every valid reference broken.
defined=$( { grep -oE "^#+ .*\bStep [0-9]+(\.[0-9]+)?" "$F" | grep -oE "[0-9]+(\.[0-9]+)?$"
             grep -oE "^#+ [0-9]+(\.[0-9]+)?[:.]" "$F" | grep -oE "[0-9]+(\.[0-9]+)?"; } | sort -u )
grep -oEi "steps? [0-9]+(\.[0-9]+)?(–[0-9]+(\.[0-9]+)?)?" "$F" | sort -u | while read -r ref; do
  for n in $(echo "$ref" | grep -oE "[0-9]+(\.[0-9]+)?"); do
    printf '%s\n' "$defined" | grep -qxF "$n" || echo "  BROKEN: \"$ref\" → Step $n does not exist"
  done
done
```

**The dominant false positive is a qualified cross-skill reference** — `` `create-pr` Step 8.5 `` inside
`pre-review-pr`, or `` `review-pr` Step 7 `` inside `create-pr`. Both targets exist; they just live in
another file, and `defined` is built only from the file being audited. Check whether the reference names
another skill before treating a hit as broken.

**Run the assertion after every renumber, not just before.** A renumber can break
`"proceed straight to Steps 6–7"` — a plural with an en-dash and no parentheses, which a
`\(Step [0-9]+\)` pattern misses entirely. It is caught only when the sweep is re-run afterwards
with a looser pattern.

### Numeric ranges silently drop decimal members

A reference like `Checks 0–7` or `Steps 1–6` reads as the **integers**. Any decimal member — `0.5`,
`1.7`, `4.2` — falls outside how a reader enumerates the range, while still looking covered.

This is not theoretical: a skill once told the agent to `Run Checks 0–6` while `0.5` and `0.6` were
defined in its reference file, and those two checks went unrun for weeks. The same file's exemption
path said `skip Checks 0–7`, which would have skipped the integers and silently *retained* the decimals.

**Wherever a numbered set contains a decimal, replace ranges with explicit enumeration** — or with "every
item in the table" — and say why, so nobody re-collapses it into a range.

## 4. Duplicated and contradictory rules

The findings that actually matter. The commands surface candidates; **you** judge.

**Same threshold stated more than once** — a contradiction if the numbers differ:

```bash
grep -nE "[0-9]+ (words|lines|files|chars|characters|tests|days)" "$F" \
  .claude/skills/$S/references/*.md 2>/dev/null
```

**Repeated directives** — normalize and count. Two hits for one rule means two places to keep in sync:

```bash
cat "$F" .claude/skills/$S/references/*.md 2>/dev/null \
  | grep -oiE "(MUST|NEVER|ALWAYS|DO NOT|don't) [a-z ,'\`-]{10,60}" \
  | tr 'A-Z' 'a-z' | sed 's/[[:space:]]\+/ /g' \
  | sort | uniq -c | sort -rn | awk '$1>1'
```

**Severity or verdict vocabulary used inconsistently:**

```bash
grep -noE "\b(BLOCKER|CRITICAL|HIGH|MEDIUM|LOW|INFO|READY|NOT READY)\b" "$F" \
  | cut -d: -f2 | sort | uniq -c | sort -rn
```

For every candidate, decide: **identical restatement** (merge, keep one), **intentional reinforcement**
(a deliberate reminder at the point of use — keep both, and say so in the proposal), or **genuine
contradiction** (resolve, and surface the decision to the human).

Reinforcement is legitimate and common. Do not merge a rule that is repeated *at the moment it applies*
just because it also appears in an overview — that placement is usually load-bearing.

## 5. Dangling internal references and orphaned files

**Unqualified step references** — the defect that fails silently. A bare "see Step 3.8" gives an agent
no way to know *which* skill's Step 3.8, and nothing errors when it doesn't exist.

Save as `/tmp/dangling.sh` and run over one file (or loop `.claude/skills/*/SKILL.md` for a sweep):

```bash
#!/bin/bash
f="$1"
names=$(ls .claude/skills; ls .claude/agents 2>/dev/null | sed 's/\.md$//')
pat=$(echo "$names" | sort -u | tr '\n' '|' | sed 's/|$//')
# Permissive heading match — styles vary across the corpus ("### Step 4:", "## Step 7 —", "### 1.")
defined=$( { grep -oE "^#+ .*\bStep [0-9]+(\.[0-9]+)?" "$f" | grep -oE "[0-9]+(\.[0-9]+)?$"
             grep -oE "^#+ [0-9]+(\.[0-9]+)?\." "$f" | grep -oE "[0-9]+(\.[0-9]+)?"; } | sort -u )
grep -nE "Step [0-9]+(\.[0-9]+)?" "$f" | grep -v "^[0-9]*:#" | while IFS=: read -r line rest; do
  for n in $(echo "$rest" | grep -oE "Step [0-9]+(\.[0-9]+)?" | grep -oE "[0-9]+(\.[0-9]+)?"); do
    echo "$rest" | grep -qE "($pat)" && continue    # a skill/agent is named → cross-ref, fine
    echo "$defined" | grep -qxF "$n" && continue    # defined locally → fine
    echo "  $(basename $(dirname $f)) L$line: \"Step $n\" — $(echo "$rest" | sed 's/^ *//' | cut -c1-70)"
  done
done
```

**The fix is to name the skill, not to renumber**: `via review-pr Step 7 (Route & dispatch specialist agents)`.
That makes the reference survive renumbering *and* tells the reader where to look. Naming the target is
the cheap structural fix for this whole defect class.

Two known limitations, both deliberate:

- **Prose illustrations produce false positives.** A skill discussing step numbering in the abstract
  (this reference file does) will show up. Eyeball each hit.
- **Heading detection is permissive on purpose.** The corpus mixes `### Step 4:`, `## Step 7 —`, and
  `### 1.` styles. A strict pattern reports a skill's own headings as dangling — far more noise than the
  false positives above.

**Named sections referenced across files** (e.g. a reference file citing a section by title):

```bash
grep -rhoE '→ \*[^*]+\*|→ "[^"]+"' "$F" .claude/skills/$S/references/*.md 2>/dev/null | sort -u
# then confirm each title exists:
grep -n "^#\+ " "$F" .claude/skills/$S/references/*.md 2>/dev/null
```

**Orphaned `references/` files** — bulk nobody loads:

```bash
for r in .claude/skills/$S/references/*.md; do
  [ -e "$r" ] || continue
  b=$(basename "$r")
  n=$(grep -rc "$b" "$F" .claude/skills/$S/references/ 2>/dev/null | awk -F: '{s+=$2} END{print s+0}')
  # -eq 0, not -le 1: grep counts the file's own self-mentions (normally zero), so a
  # reference cited exactly once from SKILL.md scores n=1 — the correctly-wired case.
  [ "$n" -eq 0 ] && echo "ORPHAN? $b (referenced $n×)"
done
```

An orphan is either dead weight or a broken link — check which before proposing removal.

## 6. Extraction candidates

The primary lever. A large `SKILL.md` with no `references/` is the shape to fix.

```bash
main=$(wc -l < "$F" | tr -d ' ')
refs=$(cat .claude/skills/$S/references/*.md 2>/dev/null | wc -l | tr -d ' ')
echo "$S: SKILL.md=$main  references/=$refs"
```

Good extraction candidates — self-contained, consulted rather than followed inline:

- Finding/output templates and format specs
- Long decision tables read once per run
- Per-check definitions (a small `SKILL.md` that dispatches into one doc per check)
- Worked examples and before/after pairs

**Poor candidates** — anything an agent must see *while executing the step it governs*. Extracting a
guardrail from its point of use is how guardrails stop being followed. If the skill says "read this
lazily, only when a check fails," that lazy-load instruction is itself load-bearing and must survive.

## 7. Duplicate field labels with divergent value sets

A **label collision**: the same field name asked twice in one document, meaning two different things.
Recipe 4 does not catch it — that matches repeated *directives*, not repeated *field labels*, and the two
sides of a collision are worded differently by definition.

This is worse than ordinary duplication. Ordinary duplication risks drift; a collision guarantees wrong
data, because the author cannot tell which question they are answering and the consumer cannot tell which
answer it received.

```bash
#!/bin/bash
# Field shapes: "**Label:** value"  or  "- **Label:** value"
f="$1"
sed -E 's/^[[:space:]]*[-*][[:space:]]+//' "$f" \
| grep -oE '^\*\*[A-Z][^*:]{2,40}:?\*\*:?[^|]*' \
| sed -E 's/^\*\*([^*:]+):?\*\*:?[[:space:]]*/\1\t/' \
| awk -F'\t' 'NF==2 {lab=tolower($1); v=$2;
    if (seen[lab]!="" && seen[lab]!=v)
      print "  DUP LABEL \"" $1 "\"\n    (a) " seen[lab] "\n    (b) " v;
    else seen[lab]=v}'
```

Run it over a skill's templates as well as the skill itself — the collision usually lives in the artifact
the skill *produces*, not in the prose that describes it.

**Resolve by renaming, not by merging.** Two questions that happen to share a name are still two
questions; deleting one loses a real field. Decide which meaning owns the existing name — normally the one
with downstream consumers — and rename the other. Then check the loser's name is not itself referenced
somewhere.

**Worked example (found by this recipe, on the commit that introduced it).** A `bug_report.md` template
carried two `Environment` fields fifteen lines apart:

- `[Browser + version / OS / account or plan / app version]` — the reporter's setup, a reproduction detail
- `[Production / Staging / Dev environment]` — the deployment tier, an urgency signal that downstream
  triage ranks `production > staging > dev`

The deployment tier kept the name (it has consumers); the reproduction field became `Client environment`.
Note what was *not* done: the enclosing `<details><summary>Reproduction & environment</summary>` kept its
name, because other files referenced that summary by string — recipe 3's rule applies to summaries too.

## 8. Unresolved placeholders in executable code blocks

An agent paste-executes a fenced block literally, so a `<slot>` inside one either errors loudly or —
worse — lands in something user-facing.

**Match fences at any indent level.** This is the reason the recipe exists: placeholders hide easily
inside `bash` blocks nested in numbered list items (3+ leading spaces) — anchored-at-column-0 patterns
like ``^```bash$`` miss them. A column-0 pattern reports a file clean while a nested block still carries
slots.

```bash
#!/bin/bash
f="$1"
awk '
  BEGIN{inb=0; lang=""; flen=0}
  {
    line=$0
    t=line; sub(/^[[:space:]]+/,"",t)                  # strip indent before matching the fence
    # Capture the fence LENGTH: `t ~ /^```/` also matches a four-backtick fence, and
    # substr(t,4) then starts one char late, labelling the language `bash instead of
    # bash -- which a grep "\[bash\]" triage filter silently drops. Only a fence at
    # least as long as the opener closes the block.
    isfence=0
    if (match(t, /^`+/) && RLENGTH >= 3) {
      n=RLENGTH
      if (!inb)           { inb=1; flen=n; lang=substr(t,n+1); sub(/[[:space:]].*$/,"",lang); isfence=1 }
      else if (n >= flen) { inb=0; lang=""; flen=0; isfence=1 }
    }
    if (isfence) next
    # <[A-Za-z_][^<>]*> not [A-Za-z0-9_-]*: the narrow class admits only word chars and
    # hyphens, so a slot containing a space or an apostrophe was unmatchable -- including
    # ones that ship to a human through a PR comment. HTML tags are still carved out below.
    # (No apostrophe in this comment on purpose: the awk program is single-quoted.)
    if (inb && line ~ /<[A-Za-z_][^<>]*>/) {
      if (line ~ /<\/?(details|summary|br|b|i|code|pre)>/) next   # HTML tags are not slots
      printf "  L%d [%s] %s\n", NR, (lang==""?"plain":lang), substr(line,1,110)
    }
  }' "$f"
```

**Triage by fence language, then by consequence.**

- **`bash` / `sh` fences → real violations.** Fix by lifting the slot into a variable set above the
  block, using a concrete example value (`S=create-pr`), or moving the template out of the fence.
- **`plain` / `text` / `json` fences → usually the carve-out.** Invocation syntax (`/audit-skill
  <skill>`), output shapes, and report templates are "template the agent fills in", which is permitted.
  Do not mass-rewrite these.

**Weight by where the output goes.** A slot in a block whose result is *displayed* fails loudly and
someone notices. A slot in a block that *writes somewhere user-facing* — a PR comment, an issue body, a
commit message — ships the literal `<name>` to a human. A skill once built a NOT_READY comment from a
heredoc containing `<name>` and `<what's missing>`, so every failing gate would have posted
`Check N — <name>: <what's missing>` onto the PR: the author's only signal for what to fix, rendered
useless. Fix that class first.

**Re-run after any fix, and scan every fence rather than the reported one.** This defect class has a
recorded partial-recall history: a first pass caught 6 instances, a follow-up found 4 more in the same
file.

## 9. History narration

A skill states what to do now, not how it used to work.

```bash
grep -inE "used to|previously|no longer lives|replaces the old|was removed|historically|is more ceremony" \
  "$F" .claude/skills/$S/references/*.md 2>/dev/null
```

**Keep** present-tense scope boundaries ("does **not** rank candidates") — those are live guardrails
that stop removed machinery being re-added. Strip only the evolution story around them.

**This file trips its own detector**, and so will any skill that discusses these patterns rather than
just using them — the regex above matches the regex above. Same class as the false positives in recipes
3, 5, and 8: every hit needs an eyeball, and a self-referential document is the clearest case of a hit
that is nothing.
