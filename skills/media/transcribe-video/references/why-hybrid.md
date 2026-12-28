# Why only the hybrid sampler is documented (v1 vs v2)

Worked example: a 91 s vertical Instagram reel (1080×1920) from a talk show:
a host speaking, cut-in headlines, reaction shots of other guests, and a held
end card. It is the case this skill was extracted from.

## The two runs

| | v1 — fixed interval | v2 — hybrid (kept) |
|---|---|---|
| Sampler | 1 frame / 10s | `scene>0.3` (31 cuts) + 5s floor, dedup by aHash |
| Frames | 9 | 39 |
| Headlines captured | ~half of them | all of them |
| Talking-head tail (00:59–01:31, no cuts) | covered by luck of the clock | covered by the floor, by design |
| End card (show name and air time) | missed | captured at 01:30 |
| Other participants reacting | missed | captured (00:20, 00:36) |

## Why not document both

1. **v1 is not a different workflow, it's the same pipeline with a worse
   sampler parameter.** Two documents would duplicate download, transcription,
   correction, description and packaging — and drift apart.
2. **An agent under time pressure picks the cheaper documented option.** If
   fixed-interval is written down as legitimate, it will be used on exactly
   the cut-heavy videos where it fails worst.
3. **Nothing of v1 is lost:** fixed interval survives as the density floor,
   which is the component that covers no-cut footage. The decision that
   remains (scene threshold, floor spacing, frame budget) is a table inside
   one workflow, not a fork between workflows.

Scene-only also fails alone: on this video it found 0 frames after 00:59
(single talking-head shot). That is the empirical reason the floor exists —
neither pure method is documented as sufficient.

## External basis

- Scene-change over clock sampling, `mpdecimate` dedup, timestamp manifest:
  ffmpeg-micro, "1 FPS burns tokens" — https://www.ffmpeg-micro.com/blog/1-fps-burns-tokens-extract-frames-for-llm-by-scene-change
- Contact sheet first, zoom second; ≤~100 frames per sweep:
  https://github.com/shaharsha/claude-skills/blob/main/skills/viewing-videos/SKILL.md
- Scene + density floor + subtitles-before-Whisper + unified timeline:
  https://github.com/nullponull/claude-real-video
- Sampling strategy measurably changes VLM accuracy:
  https://arxiv.org/html/2509.14769v2 · Adaptive Keyframe Sampling (CVPR 2025):
  https://openaccess.thecvf.com/content/CVPR2025/papers/Tang_Adaptive_Keyframe_Sampling_for_Long_Video_Understanding_CVPR_2025_paper.pdf
- ChatGPT video uploads may be analysed incompletely (hence this package):
  https://help.openai.com/en/articles/8400551-chatgpt-image-inputs-faq
