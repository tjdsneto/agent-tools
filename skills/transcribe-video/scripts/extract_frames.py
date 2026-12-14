#!/usr/bin/env python3
"""Hybrid keyframe extraction for LLM consumption.

Scene-change frames + density floor + near-duplicate drop, labeled contact
sheets (global numbering, timestamps burned in) and a JSON manifest pairing
every frame with its timestamp and origin (`cena` | `piso`).

Usage:
    extract_frames.py VIDEO --out DIR [--scene 0.3] [--floor 5] [--width 720]
                      [--cols 4] [--sheet-rows 5] [--min-gap 2]

Requires: ffmpeg, ffprobe, Pillow.
"""
import argparse, json, math, os, re, subprocess, sys

def run(cmd):
    subprocess.run(cmd, check=True, capture_output=True)

def probe_duration(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", path], check=True, capture_output=True, text=True)
    return float(out.stdout.strip())

def scene_timestamps(path, threshold, tmpdir):
    log = os.path.join(tmpdir, "scene.txt")
    run(["ffmpeg", "-y", "-v", "error", "-i", path,
         "-vf", f"select='gt(scene,{threshold})',metadata=print:file={log}",
         "-fps_mode", "vfr", "-f", "null", "-"])
    ts = [float(x) for x in re.findall(r"pts_time:([0-9.]+)", open(log).read())]
    return sorted(set([0.0] + ts))

def ahash(img, size=16):
    g = img.convert("L").resize((size, size))
    # Pillow 11+ renames getdata() -> get_flattened_data(); getdata() is removed in Pillow 14 (2027-10).
    px = list(g.get_flattened_data() if hasattr(g, "get_flattened_data") else g.getdata())
    avg = sum(px) / len(px)
    return "".join("1" if p > avg else "0" for p in px)

def hamming(a, b):
    return sum(c1 != c2 for c1, c2 in zip(a, b))

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("video")
    ap.add_argument("--out", required=True)
    ap.add_argument("--scene", type=float, default=0.3)
    ap.add_argument("--floor", type=float, default=5.0,
                    help="density floor in seconds (0 = scene only, not recommended)")
    ap.add_argument("--width", type=int, default=720)
    ap.add_argument("--cols", type=int, default=4)
    ap.add_argument("--sheet-rows", type=int, default=5,
                    help="rows per contact sheet; sheets split to keep text legible")
    ap.add_argument("--min-gap", type=float, default=2.0,
                    help="floor frame must be at least this far from a kept frame")
    ap.add_argument("--dedup-dist", type=int, default=18,
                    help="drop floor frames with aHash distance below this vs last kept")
    args = ap.parse_args()

    from PIL import Image, ImageDraw, ImageFont

    frames_dir = os.path.join(args.out, "frames")
    os.makedirs(frames_dir, exist_ok=True)
    duration = probe_duration(args.video)

    scene_ts = scene_timestamps(args.video, args.scene, args.out)
    floor_ts = []
    if args.floor > 0:
        t = 0.0
        while t < duration:
            floor_ts.append(t)
            t += args.floor

    merged = list(scene_ts)
    for t in floor_ts:
        if all(abs(t - k) >= args.min_gap for k in merged):
            merged.append(t)
    merged.sort()
    # Anchor the clip's ending. A held end-card / logo lockup is a run of
    # near-duplicates that dedup would otherwise drop wholesale, silently
    # losing the final seconds. Guarantee one representative at the very end.
    end_t = max(duration - 0.1, 0.0)
    if all(abs(end_t - k) > 0.2 for k in merged):  # skip only if a frame already sits at the end
        merged.append(end_t)
        merged.sort()
    print(f"duration={duration:.1f}s scene={len(scene_ts)} floor={len(floor_ts)} merged={len(merged)}")

    tmp = os.path.join(args.out, "_tmp.jpg")
    kept, last_hash = [], None
    for t in merged:
        run(["ffmpeg", "-y", "-v", "error", "-ss", str(t), "-i", args.video,
             "-frames:v", "1", "-vf", f"scale={args.width}:-1", "-q:v", "3", tmp])
        img = Image.open(tmp)
        h = ahash(img)
        is_scene = any(abs(t - s) < 0.6 for s in scene_ts)
        is_end = t == merged[-1]  # final anchor: always keep so the end-card survives dedup
        if not is_scene and not is_end and last_hash and hamming(h, last_hash) < args.dedup_dist:
            print(f"  drop {t:6.2f}s (near-duplicate, dist={hamming(h, last_hash)})")
            continue
        name = f"t{int(t // 60):02d}m{int(t % 60):02d}s.jpg"
        img.save(os.path.join(frames_dir, name), quality=88)
        kept.append({"t": round(t, 2), "file": name,
                     "origem": "cena" if is_scene else "piso"})
        last_hash = h
    if os.path.exists(tmp):
        os.remove(tmp)
    print(f"kept={len(kept)}")

    # Contact sheets: global numbering across sheets, timestamp burned per cell.
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 20)
    except Exception:
        font = ImageFont.load_default()
    per_sheet = args.cols * args.sheet_rows
    cw = 270
    for sheet_idx, start in enumerate(range(0, len(kept), per_sheet), 1):
        items = kept[start:start + per_sheet]
        ch = int(cw * 16 / 9)
        rows = math.ceil(len(items) / args.cols)
        label_h = 28
        canvas = Image.new("RGB", (args.cols * cw, rows * (ch + label_h)), "black")
        d = ImageDraw.Draw(canvas)
        for idx, it in enumerate(items):
            r, c = divmod(idx, args.cols)
            x, y = c * cw, r * (ch + label_h)
            im = Image.open(os.path.join(frames_dir, it["file"])).resize((cw, ch))
            canvas.paste(im, (x, y))
            mm, ss = int(it["t"] // 60), int(it["t"] % 60)
            d.rectangle([x, y + ch, x + cw, y + ch + label_h], fill=(30, 30, 30))
            d.text((x + 8, y + ch + 4),
                   f"#{start + idx + 1}  {mm:02d}:{ss:02d}  [{it['origem']}]",
                   fill=(255, 220, 0), font=font)
        path = os.path.join(args.out, f"contato-parte{sheet_idx}.jpg")
        canvas.save(path, quality=88)
        print(f"sheet: {path} (frames #{start + 1}-#{start + len(items)})")

    with open(os.path.join(args.out, "manifest.json"), "w") as f:
        json.dump(kept, f, indent=1, ensure_ascii=False)
    for k in kept:
        print(f"{k['t']:7.2f}s  {k['file']}  {k['origem']}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
