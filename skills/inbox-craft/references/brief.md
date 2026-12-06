# Brief (primary → inbox-craft)

```yaml
kind: ask | post
title: string
intent: string              # one sentence: what Tiago decides or learns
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

# Deliverable (craft → primary)

```yaml
entry_file: ...             # title, summary, detail, priority, control?
html_file: ... | null
attach: []
warnings: []
clarity: pass | fail
```

Primary checklist before send:

1. Every fact in the draft is in the brief (or a safe rephrase).
2. Title matches intent.
3. Options match the brief; no extras.
4. Visual does not replace judged text.
