---
name: download-video
description: >-
  Download a video from YouTube, Instagram, Reddit, X/Twitter, Facebook or any
  yt-dlp-supported URL to a local file with metadata (.info.json) and a
  provenance sidecar (.source.txt). Generic capability only — no archiving,
  naming taxonomy or transcription. Use when the user asks to download/baixar
  a video or reel from a URL, save a clip locally, or another skill needs the
  file on disk first.
user-invocable: true
argument-hint: "<video URL> --out-dir <dir> [--name <slug>]"
---

# download-video — URL → file + metadata + provenance

Atomic capability layer. Caller skills own the opinions:

| Caller | What it adds on top of this skill |
|---|---|
| `transcribe-video` | transcript, keyframes, description package |
| a project's own archive skill | its naming scheme, index line, and tags |

## Needs

`yt-dlp` and `ffmpeg`/`ffprobe` on `PATH` (`brew install yt-dlp ffmpeg`), and Python 3 (standard library only). yt-dlp breaks when platforms change their pages: when plain downloads that used to work start failing, upgrade it first (`brew upgrade yt-dlp`).

## Run it

```bash
python3 "${CLAUDE_SKILL_DIR:-$HOME/.claude/skills/agt:download-video}/scripts/download_video.py" \
  "<URL>" --out-dir <dir> [--name <slug>]
```

`CLAUDE_SKILL_DIR` is set by Claude Code. In another harness, use the folder this `SKILL.md` was loaded from.

Outputs in `<dir>`: the media file (mp4 when mergeable), `<name>.info.json`
(full yt-dlp metadata) and `<name>.source.txt` (source, url, author, posted
date, title, caption, download method/date). Last stdout line is a JSON
summary — report the absolute `file` path from it, never a guessed name.

- **`--name`**: caller owns naming. This skill defaults to the platform video
  id and never invents slugs/prefixes.
- **Several videos in one post**: script downloads nothing, exits `3` and
  lists index/title/duration. Ask the user which, re-run with `--item N`
  (or `--all` only if they said all).
- **File already exists**: exit `4`, nothing overwritten (`--overwrite` only
  on explicit user say-so).

## Fallback ladder (script runs it, reports which rung worked)

1. **Plain `yt-dlp`** — public YouTube/Instagram/Reddit usually needs no auth.
2. **`--cookies-from-browser BROWSER`** — one retry when login/cookies block,
   **opt-in only**. Omit the flag and this rung is skipped; it runs only when
   you pass it (e.g. `--cookies-from-browser chrome`). Reason: reading browser
   cookies triggers a macOS keychain prompt ("Chrome Safe Storage") a
   non-interactive shell cannot answer, so it never fires unasked. For auth
   walls prefer **chrome-as-me** (the already-logged-in browser). Downloading
   is all that happens; **never** like/follow/comment/message or any other
   account action.
3. **Reddit CDN** — Reddit demands login from yt-dlp and its post JSON is
   403 without auth, but the public embed pages (`embed.reddit.com/…`) carry
   the `v.redd.it` media id: the script resolves `DASHPlaylist.mpd` from
   there and downloads that. Provenance on this rung is sparse (no
   title/author) — callers fill it from the post page if they need it.

All rungs failed → exit `1`, stderr lists what was tried. Report the error,
URL and attempts; **never invent a file, title or metadata**.

## Platform notes

- **Instagram**: public posts/reels work plain; private/login-walled go to
  rung 2. Still failing → stop; `chrome-as-me` can locate media in the user's
  Chrome, but the download itself stays account-free.
- **YouTube**: plain, including Shorts. Age-gated → rung 2.
- **Reddit**: expect rung 3; the resulting file is the raw post media
  (montages/overlays in it are content, not provenance — callers judge that).
- **X/Facebook/others**: whatever yt-dlp extracts; `--write-info-json` keeps
  the evidence either way.

## Not this skill

- Transcribing or describing frames → `transcribe-video`
- Deciding where a clip belongs, indexing, tagging bias/type → the calling
  project's archive skill
- Uploading, publishing, or acting on any account → out of scope entirely
