# A page built for one question

Use a page when Tiago judges several things, compares versions, or needs a zoom, a slower speed, a switch or a slider. One thing to see or hear needs no page: it goes inline in `digest`, right above the options. A question page puts each thing he judges next to the question about it, and does every other part of the work for him. `../assets/guided-page.html` is a tested page to start from: one judgment per screen, clips, sounds and pictures, switching between takes, comments, saved answers, and the finished answer to copy. Copy it, fill `PAGE` and `#park`, and change what this question needs. Write another page when the question has another shape (a slider, a list he orders, a before and after he steps through).

## 1. Work out what he has to do

1. List the judgments: each one thing to look at or hear, and one question about it.
2. Find what each answer changes, and keep the ones that decide something. Leave out the ones that decide nothing. When only one is left, there is no page to build: it is a `choice`, with its clip in `digest`.
3. Fill in what he already answered elsewhere, and ask him only to confirm it.
4. Order the rest so that the same film, file or theme stays together.
5. Stop as soon as the decision is settled, and say what his answers decide. The steps after that point are the guided page's `optional` ones.
6. When knowing which marks decide would sway him, do not tell him: ask them all in one run, grouped by film or theme, and say what they decided after he answers.

"I can't tell" and a skipped step are not a "no". Read them as no mark, and say in the brief's `changes` what happens then.

Twenty-three findings became fourteen short screens this way: eight of them could not change the outcome.

## 2. Put the thing in front of him

- **A moment in a film:** attach the film (or a cut of it) once and give each step its `from` and `to`, with one or two seconds before the moment. The clip loops. `zoom` enlarges the part that matters and `rate: 0.25` slows a fast change. He can always go back to the whole picture.
- **A sound:** `sound: true`, and `marks` that name the sound on the picture when it plays.
- **Two states of the same thing:** both in one step's `media`, so one tap switches between them at the same moment. Or put the two pictures side by side in one image.
- **Takes, voices, looks:** one step whose `media` are the takes and whose answers are their names. Takes are separate files. Put a voice or music take on its film first, so that he judges it in place: `ffmpeg -i film.mp4 -i take.m4a -map 0:v -map 1:a -c:v copy -c:a aac -shortest film-take.mp4`.
- **A step that depends on an earlier answer:** `media` can be a function of the answers, so the level he sets plays in the voice he picked.
- **Text:** the exact sentence, with the part in question marked. Not a summary of it.

Look at the first frame, the moment and the last frame of every clip before you send. A cut that ends on the next shot, or a zoom that misses the defect, makes him judge the wrong thing.

```bash
ffmpeg -ss 24.2 -to 28.6 -i film.mp4 -vf scale=960:-2 -c:v libx264 -crf 24 -c:a aac -movflags +faststart shop.mp4
ffmpeg -v error -i shop.mp4 -vf "fps=4,scale=320:-2,tile=5x4" -frames:v 1 check.jpg      # then look at check.jpg
```

## 3. Ask in the words of what he sees

- The question is about the picture or the sound: "Does the bell belong in this shot?" Not about your process: "Is finding M15 real?"
- The answers say what he would see: "The leaves end naturally" or "The leaves are cut flat". The first one is "nothing is wrong here".
- `hint` says where to look or what to listen for. It does not say what you think.
- Your own reading, with how sure you are, stays closed under "What I think". Say there what you cannot perceive, such as a sound.
- Every step has "I can't tell" and a comment.

## 4. How the answer comes back

The page cannot send. The control does.

| The answer is | Control | The page |
|---|---|---|
| one of up to 6 options | `choice` with `"bridge": true` | elements with `data-choice="<option id>"` pick the option |
| several of up to 6 options | `multi` with `"bridge": true` | the same |
| anything else: many marks, a number, an order | `text`, `"size": "long"` | ends with the finished answer and a Copy button; he pastes it |

The guided page writes `id: value | comment` lines, so you can read them back without guessing.

## 5. Where the page appears

The page shows open, right above the answer box, after the title, the summary, the digest and the closed fold with the background. It needs no key: `--html-file` is enough.

The summary says how much there is: "14 short clips, about 5 minutes". It gives no directions to the page, because the page is the next thing he sees. Do not repeat on the page what the summary and the digest say, or in `detail` what the page shows.

Each attached file shows once, where the page or the text places it. A picture, clip or sound that nothing places shows on its own between the page and the answer box, and the inbox warns you about it (`media_not_placed`), so attach only what you use. For moments of one film, attach the film once and use `from` and `to`, instead of one file per step.

## 6. Limits

- `artifact:NAME` works only in `src`, `href` and `poster` attributes in the markup. It does not work inside a script, so every media element is in `#park`.
- The page is a fragment of at most 2 MB. A media file is at most 50 MB and an entry 100 MB. Media goes through `--attach`, never as data in the page.
- The ground is transparent and follows light and dark mode. No inner scrolling, no `#` links, nothing that needs hover.
- A page that shows one screen at a time sends `parent.postMessage({ inbox: "top" }, "*")` each time it shows another one, never when it loads. The inbox then scrolls to the top of the page, just under its header. Do not use `scrollIntoView()` for this: iPhone Safari ignores it inside the inbox, so he would land on the answers before he sees the question. The guided page does this already.
- A phone or an iPad may refuse sound until he taps. The guided page then covers the clip with "Play with sound".
- Answers are saved in the browser under `PAGE.key`. Give each question its own key, and change it after you test so he starts clean.

## 7. Try it before you send

Serve the page next to its media, with a server that supports seeking in a video:

```bash
sed 's#"artifact:#"#g' page.html > preview/index.html      # the media files are in preview/ too
caddy file-server --listen 127.0.0.1:8774 --root preview
```

Go through every screen at 390 px and at desktop width: each clip shows the moment, the sound is on where it is needed, Back works, and the final text says what you clicked. After sending, open the entry itself once and check that the media loads there.
