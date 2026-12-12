# Brief (primary → inbox-craft)

```yaml
kind: ask | post
title: string
intent: string              # one sentence: what Tiago decides or learns
context:                    # required for an ask: what a reader who remembers nothing needs
  project: string           # the project and the feature, in plain words
  goal: string              # what was being done, and why
  problem: string           # what came up that needs Tiago now
  history:                  # what was tried or decided before, earlier answers included, in plain words
    - ...
  terms:                    # every term the page uses that he may not know
    - term: ...
      means: ...            # one plain clause
facts:                      # verified only; craft must not add
  - ...
judged:                     # must appear on the page
  - id: A
    label: ...
    text: ...
options:                    # ask only
  - id: ...
    label: ...
    recommended: true
visual: none | figure | compare | interactive | image
notes: string               # accordion hints, tablet, etc.
channel: attended-later | unattended
```

Fill `context` as if he has never seen this project. The crafter does not have your context: what you leave out, it asks for, and what it does not get stays a gap on the page.

Craft HTML must work at phone width (~360–430px) and at the full desktop content column. The inbox list is collapsible / a drawer — do not depend on a fixed sidebar or a 720px canvas.


# Deliverable (craft → primary)

```yaml
entry_file: ...             # title, summary, context (until 0111: the top of detail), detail, priority, control?
html_file: ... | null
attach: []
warnings: []
clarity: pass | fail
```

Primary checklist before send:

1. Every fact in the draft is in the brief (or a safe rephrase).
2. Every `missing context: …` warning is filled, or you send knowing it.
3. The cold-read checklist in `agent-inbox` passes on the draft.
4. Title matches intent.
5. Options match the brief; no extras.
6. Visual does not replace judged text.
