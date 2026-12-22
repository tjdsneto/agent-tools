---
name: transcribe-video
description: >-
  Download a video (Instagram/YouTube/URL or local file) and turn it into an
  LLM-ready package: transcript with timestamps, keyframes, labeled contact
  sheets, and a unified visual timeline to paste/attach into ChatGPT or another
  chat. Use when the user asks to transcribe a video, download an Instagram
  reel/post and transcribe it, describe a video's images, or pass a video to
  ChatGPT/another LLM.
user-invocable: true
argument-hint: "<video URL or local path> [output dir]"
---

# transcribe-video — video → transcript + described keyframes for an LLM

A vision LLM does not watch video: it reads still frames + text. So the job is
**few, well-chosen frames + timestamped transcript, aligned on one timeline** —
not 1 frame/second (burns tokens, mostly duplicates).

## Needs

- `ffmpeg` and `ffprobe` on `PATH` (`brew install ffmpeg`).
- Python 3 with Pillow for `scripts/extract_frames.py` (a venv with `pip install Pillow`, or `uv run --with pillow python3 …`).
- `openai-whisper` for the transcript when the video has no subtitles (`brew install openai-whisper` or `pip install openai-whisper`).
- The `download-video` skill and its `yt-dlp` for URLs (step 1).

Script paths below use `CLAUDE_SKILL_DIR`, which Claude Code sets. In another harness, use the folder this `SKILL.md` was loaded from. `download-video` is installed next to it as `agt:download-video` (`agt-download-video` where a skill name cannot hold a colon). `scripts/download_video_script.py` prints that sibling's `download_video.py` path.

## One workflow only — hybrid sampler (read this first)

There is **no v1/v2 choice** in this skill. An earlier fixed-interval version
(1 frame every 10s) was superseded and is documented only as an anti-pattern in
`references/why-hybrid.md`. The sampler below absorbs it: fixed interval survives
only as the *density floor* inside the hybrid.

| Video shape | Strategy (all via `scripts/extract_frames.py`) |
|---|---|
| Cuts / slides / headlines / screen recording (default) | Scene-change `>0.3` **+ floor every 5s** |
| Talking head only (scene detection finds almost nothing) | Floor dominates: every 5s (short) / 10s (>3 min) |
| Continuous motion, no cuts (sports, gameplay) | Floor only, denser: every 2–3s |
| Long video (>10 min) | Scene `>0.35` + floor 15–30s, cap ~100 frames, then zoom into ranges of interest |

Budgets: ~40 frames for a ≤2 min clip, ≤~100 for anything longer. If over
budget, raise the scene threshold before dropping floor frames.

## Workflow

### 1. Get the video — delegate to `download-video`

```bash
python3 "$(python3 "${CLAUDE_SKILL_DIR:-$HOME/.claude/skills/agt:transcribe-video}/scripts/download_video_script.py")" \
  "<URL>" --out-dir <dir>
```

That skill owns the fallback ladder (plain → cookies → Reddit CDN),
`.info.json` metadata and the `.source.txt` provenance sidecar; read the post
caption/uploader from there. It exits non-zero with what was tried when all
rungs fail — report that, don't invent content (see `chrome-as-me` if media
must be located in the user's Chrome).
Local file: skip to step 2. Always `ffprobe` duration/resolution first.

### 2. Transcript — subtitles first, Whisper as fallback

1. Embedded/sidecar subtitles beat ASR: check `ffprobe` subtitle streams and
   `yt-dlp --list-subs`. Use them verbatim if present (clean proper nouns, no ASR).
2. **Gate the VO pass — many product videos are music-only.** Before running
   Whisper, confirm there is actual speech. A music bed is continuous audio with
   no silences; speech has gaps between phrases. Check with `silencedetect`:

   ```bash
   ffmpeg -i in.mp4 -af silencedetect=n=-30dB:d=0.5 -f null - 2>&1 | grep silence_
   ```

   No `silence_start` lines across the whole clip (wall-to-wall audio) ⇒ treat as
   **music-only: skip Whisper** — the burned-in text is the script (sample frames
   densely instead). If you still run Whisper on such a clip, **cap it** (e.g.
   `timeout 180 whisper …` and/or `--model tiny.en`): on a music bed the `small`
   model loops indefinitely producing no output. A clip with no audio stream at
   all (`ffprobe` shows no audio) obviously skips this entirely.
3. Otherwise Whisper on extracted audio
   (`ffmpeg -i in.mp4 -vn -c:a libmp3lame -q:a 2 audio.mp3`):

```bash
whisper audio.mp3 --model small --language <pt|en|…> --output_format all --fp16 False
```

- **Default `small`, language explicit.** On CPU, `medium` did not finish a
  91s clip in >6 min; `small` took ~95s and was accurate after correction.
  Only use `medium`/`large-v3-turbo` if `small` garbles names AND time allows.
  Under heavy parallelism (many clips at once), `tiny.en` finishes where `small`
  starves — prefer it when a box is contended.
- Keep the `.srt` — timestamps are the spine of the unified timeline.

### 3. Correct the transcript against burned-in text

If the video has burned-in subtitles (yellow captions, headlines), they are
ground truth for proper nouns — Whisper *will* garble them (a name
like `Elon Musk` comes out as `"Ilomanski"`, and a verb turns into its
near-homophone).
Spot-check frames at each garbled segment and fix. Full OCR of the subtitle
band (crop bottom, dedup identical frames, Tesseract/EasyOCR) is optional;
manual spot-check is faster for clips <3 min.

### 4. Extract frames (hybrid)

```bash
python3 "${CLAUDE_SKILL_DIR:-$HOME/.claude/skills/agt:transcribe-video}/scripts/extract_frames.py" \
  video.mp4 --out ./out --scene 0.3 --floor 5
```

Outputs: `frames/tMMmSSs.jpg` (720px wide), `contato-parte*.jpg` (contact
sheets, frames numbered **globally** across sheets, timestamp burned under
each cell, split so text stays legible), `manifest.json` (timestamp + origin
under the key `origem`: `cena` = scene cut, `piso` = density floor). The
output names are Portuguese; they are the script's interface, so keep them.

### 5. Describe + build the deliverable

Read the contact sheets (vision), zooming into individual frames only where
text is small. Describe each distinct visual with this schema — never free-form
"a man talking":

`timestamp · shot type (talking head / headline / illustration / protest / card) · subject · action · on-screen text verbatim · what it adds vs. the audio`

Then write the package using `references/output-template.md`:

```
<out-dir>/
├── <video>.mp4
├── PARA-CHATGPT.md        # paste-ready ("for ChatGPT"): context, timestamped transcript,
│                          # unified timeline (frame × visual × speech), takeaways
├── contato-parte1.jpg …   # attach these to ChatGPT
├── frames/  manifest.json
└── transcricao.srt        # the transcript
```

Deliver in chat: where the folder is, the video file, and the paste-ready
block (transcript + image description) inline — the user asked for something
to *paste*, not just files. Write the package in the user's language.

## Hard rules

- Never fixed-interval-only sampling, never 1 fps dumps. Hybrid or justified floor-only.
- Never ship a Whisper transcript without the burned-in-text correction pass.
- Contact-sheet numbering must be global and timestamps burned in — a sheet
  whose numbering restarts per page misaligns every citation after it.
- Transcription keeps the speaker's words, including profanity; clean up only
  ASR errors, never tone.
- ChatGPT accepts video uploads but may not analyse all of it/audio — the
  frame+transcript package is the deliverable, the `.mp4` is a bonus.

## Related

- `download-video` — step 1 (URL → file + metadata + provenance)
- `chatgpt-handoff` — actually sending the result to ChatGPT Remote via Tray
- `chrome-as-me` — authenticated Instagram/Chrome when yt-dlp is blocked
- `references/why-hybrid.md` — v1 vs v2 evidence (why only one workflow is kept)
