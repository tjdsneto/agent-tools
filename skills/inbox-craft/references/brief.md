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
judgments:                  # required for an ask: every thing he decides, one entry each
  - id: A
    question: ...           # what he decides about it, in plain words
    look_at: ...            # what he must see, hear or read, and where: file, seconds, part of the screen
    answers: [..., ...]     # the possible answers, in the words of what he would see
    changes: ...            # what each answer leads to, or "nothing": then it stays off the page
    lean: ...               # your own reading, why, and how sure you are
links:                      # every page he must open to answer; leave out when there is none
  - label: ...              # what he does there: "Vote the 20 pairs"
    url: ...                # lands on the thing itself and opens on his phone, never localhost
media: [...]                # full paths of the films, frames, sounds and screens, so the crafter can cut and zoom
presentation: string        # how you would make the best answer easy: what he sees first, and why; the crafter decides
judged:                     # texts he judges: they appear open on the page, word for word
  - id: A
    label: ...
    text: ...
options:                    # ask only
  - id: ...
    label: ...
    leads_to: ...           # what happens when he picks it
    recommended: true
notes: string               # accordion hints, tablet, etc.
channel: attended-later | unattended
```

Fill `context` as if he has never seen this project. The crafter does not have your context: what you leave out, it asks for, and what it does not get stays a gap on the page.

Say what he must judge, not where it goes. The crafter picks the form and the control, so leave out lines such as "`detail` holds the 23 items" or "control: text".

Craft HTML must work at phone width (~360–430px) and at the full desktop content column. The inbox list is collapsible / a drawer — do not depend on a fixed sidebar or a 720px canvas.


# Deliverable (craft → primary)

```yaml
entry_file: ...             # title, summary, digest, links, picture, context, detail, priority, control?
html_file: ... | null
attach: []
warnings: []
clarity: pass | fail
```

Primary checklist before send:

1. Every fact in the draft is in the brief (or a safe rephrase).
2. Every `missing context: …` warning is filled, or you send knowing it. Each `left out: …` judgment is dropped, or asked apart.
3. The cold-read checklist in `agent-inbox` passes on the draft.
4. Title matches intent.
5. With the folds closed, you can answer: every judgment that decides is there, next to the thing it is about, with what each answer leads to.
6. Options match the brief and answer the title; no extras.
7. Visual does not replace judged text.
