#!/usr/bin/env python3
"""Generic video download: URL -> local file + metadata + provenance sidecar.

One capability, no opinions about what the file is for. Archiving, naming
taxonomies, indexing and transcription belong to caller skills
(e.g. transcribe-video, or a project's own archive skill).

    download_video.py URL --out-dir DIR [--name SLUG] [--item N|--all]
                        [--cookies-from-browser BROWSER]

Stdout (last line): JSON summary {file, info_json, source_txt, method, ...}.
Exit 3: multiple videos found, nothing downloaded -- summary lists entries,
re-run with --item/--all. Exit 4: target file exists. Exit 1: download failed
after all fallbacks (stderr says what was tried; nothing is invented).

Fallback order: plain yt-dlp -> yt-dlp --cookies-from-browser (ONLY when
--cookies-from-browser is passed) -> Reddit CDN (v.redd.it DASH, when the
post is Reddit and login blocks yt-dlp). Cookies are opt-in because reading
them triggers a macOS keychain prompt ("Chrome Safe Storage") that a
non-interactive shell cannot answer -- so it never runs unasked.
Requires: yt-dlp, ffmpeg/ffprobe.
"""
import argparse, datetime, json, os, re, subprocess, sys, urllib.request

def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True)

def yt_json(url, extra=()):
    r = run(["yt-dlp", "--dump-json", "--no-playlist", *extra, url])
    if r.returncode != 0:
        return None, r.stderr.strip().splitlines()[-1] if r.stderr.strip() else "yt-dlp failed"
    try:
        return json.loads(r.stdout), None
    except json.JSONDecodeError:
        return None, "could not parse yt-dlp JSON"

def playlist_entries(url):
    r = run(["yt-dlp", "--flat-playlist", "--dump-json", url])
    entries = []
    for line in r.stdout.splitlines():
        try:
            d = json.loads(line)
        except json.JSONDecodeError:
            continue
        entries.append({"id": d.get("id"), "title": d.get("title"),
                        "duration": d.get("duration"), "url": d.get("url") or d.get("webpage_url")})
    return entries if len(entries) > 1 else None

def reddit_dash_url(url):
    """Post JSON is often public even when yt-dlp demands login."""
    m = re.search(r"(reddit\.com/r/[^?#]+)", url)
    if m:
        req = urllib.request.Request("https://www." + m.group(1).rstrip("/") + ".json",
                                     headers={"User-Agent": "download-video/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.load(resp)
            post = data[0]["data"]["children"][0]["data"]
            media = post.get("secure_media") or post.get("media") or {}
            rv = media.get("reddit_video") or {}
            if rv.get("dash_url"):
                return rv["dash_url"], post.get("title")
        except Exception:
            pass
    m = re.search(r"v\.redd\.it/([A-Za-z0-9]+)", url)
    if m:
        return f"https://v.redd.it/{m.group(1)}/DASHPlaylist.mpd", None
    # Post JSON is 403 without auth (2026), but the embed pages are public
    # and carry the v.redd.it media id in their HTML.
    path = re.search(r"(reddit\.com/r/[^?#]+)", url)
    if path:
        for embed in (f"https://embed.{path.group(1).rstrip('/')}/",
                      f"https://www.redditmedia.com/{path.group(1).split('reddit.com/')[-1].rstrip('/')}/?embed=true"):
            try:
                req = urllib.request.Request(embed, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=20) as resp:
                    html = resp.read().decode("utf-8", "ignore")
                m = re.search(r"v\.redd\.it/([A-Za-z0-9]+)", html)
                if m:
                    return f"https://v.redd.it/{m.group(1)}/DASHPlaylist.mpd", None
            except Exception:
                continue
    return None, None

def download(target_url, out_dir, name, extra, method):
    out_tmpl = os.path.join(out_dir, f"{name}.%(ext)s") if name else os.path.join(out_dir, "%(id)s.%(ext)s")
    r = run(["yt-dlp", "--no-playlist", "--write-info-json",
             "--merge-output-format", "mp4", "-o", out_tmpl, *extra, target_url])
    if r.returncode != 0:
        return None, method, (r.stderr.strip().splitlines()[-1] if r.stderr.strip() else "failed")
    # the file yt-dlp just wrote: newest media file matching the template base
    info = None
    for f in sorted(os.listdir(out_dir), key=lambda f: os.path.getmtime(os.path.join(out_dir, f))):
        if f.endswith(".info.json"):
            info = os.path.join(out_dir, f)
    if not info:
        return None, method, "download reported success but no .info.json found"
    base = info[: -len(".info.json")]
    for ext in (".mp4", ".webm", ".mkv", ".mov"):
        if os.path.exists(base + ext):
            return base + ext, method, info
    return None, method, "media file not found next to .info.json"

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("url")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--name", help="output basename without extension (caller owns naming; default: video id)")
    ap.add_argument("--item", type=int, help="1-based index when the URL holds several videos")
    ap.add_argument("--all", action="store_true", help="download every video in the URL")
    ap.add_argument("--cookies-from-browser", default=None,
                    help="browser to read cookies from (e.g. chrome). Opt-in: "
                         "omit it and the cookies rung is skipped, so no macOS "
                         "keychain prompt fires.")
    ap.add_argument("--overwrite", action="store_true")
    args = ap.parse_args()
    os.makedirs(args.out_dir, exist_ok=True)

    entries = playlist_entries(args.url)
    targets = [args.url]
    if entries and not args.all and not args.item:
        print(json.dumps({"status": "multiple", "entries": entries}, ensure_ascii=False, indent=1))
        print("re-run with --item N or --all; nothing downloaded", file=sys.stderr)
        return 3
    if entries and args.item:
        targets = [entries[args.item - 1]["url"]]
    if entries and args.all:
        targets = [e["url"] for e in entries]

    results = []
    for target in targets:
        if args.name and len(targets) == 1:
            candidate = os.path.join(args.out_dir, args.name + ".mp4")
            if os.path.exists(candidate) and not args.overwrite:
                print(json.dumps({"status": "exists", "file": candidate}, ensure_ascii=False))
                return 4

        meta, err = yt_json(target)
        file, method, info_or_err = download(target, args.out_dir, args.name, (), "yt-dlp")
        tried = [f"yt-dlp: {info_or_err if not file else 'ok'}"]
        # Cookies are opt-in: the rung runs only when the caller passed
        # --cookies-from-browser. Reading browser cookies triggers a macOS
        # keychain prompt ("Chrome Safe Storage") that a non-interactive shell
        # cannot answer, so it never fires unasked. For auth walls the preferred
        # path is chrome-as-me (drive the already-logged-in browser).
        if not file and args.cookies_from_browser:
            file, method, info_or_err = download(
                target, args.out_dir, args.name,
                ("--cookies-from-browser", args.cookies_from_browser), "yt-dlp+cookies")
            tried.append(f"cookies({args.cookies_from_browser}): {info_or_err if not file else 'ok'}")
        if not file and ("reddit" in target or "v.redd.it" in target):
            dash, _title = reddit_dash_url(target)
            if dash:
                file, method, info_or_err = download(dash, args.out_dir, args.name, (), "reddit-cdn")
                tried.append(f"reddit-cdn: {info_or_err if not file else 'ok'}")
        if not file:
            print("download failed; tried: " + " | ".join(tried), file=sys.stderr)
            return 1

        info_path = info_or_err if isinstance(info_or_err, str) and info_or_err.endswith(".info.json") else None
        meta = {}
        if info_path and os.path.exists(info_path):
            try:
                meta = json.load(open(info_path))
            except Exception:
                meta = {}
        posted = meta.get("upload_date") or ""
        posted = f"{posted[:4]}-{posted[4:6]}-{posted[6:]}" if len(posted) == 8 else posted
        source_path = (file.rsplit(".", 1)[0] + ".source.txt")
        with open(source_path, "w") as f:
            f.write(f"source: {meta.get('extractor') or ''} / {meta.get('uploader') or ''}\n")
            f.write(f"url: {args.url}\n")
            if target != args.url:
                f.write(f"media: {target}\n")
            f.write(f"author: {meta.get('uploader') or ''}\n")
            f.write(f"posted: {posted}\n")
            f.write(f"title: {meta.get('title') or ''}\n")
            desc = (meta.get('description') or '').replace('\n', ' ')[:300]
            f.write(f"caption: {desc}\n")
            f.write(f"downloaded: {datetime.date.today().isoformat()} via {method} (download-video)\n")
            f.write(f"file: {os.path.basename(file)}\n")
        results.append({"status": "ok", "file": file, "info_json": info_path,
                        "source_txt": source_path, "method": method,
                        "title": meta.get("title"), "uploader": meta.get("uploader"),
                        "duration": meta.get("duration"), "id": meta.get("id")})
    print(json.dumps(results[0] if len(results) == 1 else {"status": "ok", "files": results},
                     ensure_ascii=False, indent=1))
    return 0

if __name__ == "__main__":
    sys.exit(main())
