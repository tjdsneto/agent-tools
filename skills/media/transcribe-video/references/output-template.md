# PARA-CHATGPT.md — template

Copy, fill, ship as the paste-ready deliverable. Attach the contact sheets
named in the header when pasting into ChatGPT. Write it in the user's
language: the headings below are the structure, translate them with the rest.
Keep the file names the script wrote (`contato-parte*.jpg`, `frames/`) and its
origin tags (`[cena]` = scene cut, `[piso]` = density floor), since the
contact sheets show those tags burned in.

```markdown
# Video for analysis — <@account / title>

**Paste this text and attach:** `contato-parte1.jpg` + `contato-parte2.jpg`
(single frames in `frames/`, the video in `<video>.mp4`)

**How to read the images:** <N> frames numbered #1–#N in time order,
left→right, top→bottom; timestamp MM:SS burned under each cell.
`[cena]` = detected cut · `[piso]` = coverage frame.

**Source:** <URL> — <author/channel> · **Speaker:** <name> · **Length:** <m:ss>
**Post caption:** “<caption verbatim>”

## 1. TRANSCRIPT WITH TIMESTAMPS
- **[00:00–00:10]** <corrected speech>
- …

## 2. UNIFIED TIMELINE — frame × visual × speech
| Time | Frame | What is on screen (type / subject / on-screen text verbatim) | Speech |
|---|---|---|---|
| 00:00 | #1 | … | … |

## 3. WHAT THE IMAGES ADD (vs. the audio alone)
1. …

---
*Method: scene (ffmpeg scene><threshold>) + <N>s floor + dedup — <N> frames.
Whisper transcript checked against burned-in captions/on-screen text.*
```
