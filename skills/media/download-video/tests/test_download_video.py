"""Tests for download_video.py against a fake yt-dlp; no network.

Run: python3 skills/media/download-video/tests/test_download_video.py -v
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "download_video.py"

# FAKE_MODE: ok | multi | fail | cookies (only a --cookies-from-browser call succeeds)
# | reddit (only the v.redd.it DASH playlist succeeds). Every call is logged to FAKE_LOG.
FAKE_YT_DLP = r'''#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
with open(os.environ["FAKE_LOG"], "a") as log:
    log.write(json.dumps(args) + "\n")
mode = os.environ.get("FAKE_MODE", "ok")
url = args[-1]
if "--flat-playlist" in args:
    for i in range(2 if mode == "multi" else 1):
        print(json.dumps({"id": f"v{i + 1}", "title": f"Clip {i + 1}", "duration": 10 + i,
                          "url": f"https://video.example/v{i + 1}"}))
    sys.exit(0)
if "--dump-json" in args:
    sys.exit(1 if mode == "fail" else 0)
ok = (mode in ("ok", "multi")
      or (mode == "cookies" and "--cookies-from-browser" in args)
      or (mode == "reddit" and "DASHPlaylist" in url))
if not ok:
    print("ERROR: login required", file=sys.stderr)
    sys.exit(1)
base = args[args.index("-o") + 1].replace("%(id)s", "vid1").replace(".%(ext)s", "")
open(base + ".mp4", "wb").write(b"\0")
with open(base + ".info.json", "w") as f:
    json.dump({"id": "vid1", "title": "A clip", "uploader": "someone", "extractor": "fake",
               "upload_date": "20260102", "description": "line one\nline two", "duration": 12}, f)
'''


class DownloadTestCase(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.tmp = Path(self.tmpdir.name)
        bindir = self.tmp / "bin"
        bindir.mkdir()
        fake = bindir / "yt-dlp"
        fake.write_text(FAKE_YT_DLP)
        fake.chmod(0o755)
        self.out = self.tmp / "out"
        self.log = self.tmp / "calls.log"
        self.env = dict(os.environ, PATH=f"{bindir}{os.pathsep}{os.environ['PATH']}",
                        FAKE_LOG=str(self.log))

    def tearDown(self):
        self.tmpdir.cleanup()

    def run_dl(self, url, *args, mode="ok"):
        env = dict(self.env, FAKE_MODE=mode)
        return subprocess.run([sys.executable, str(SCRIPT), url, "--out-dir", str(self.out), *args],
                              capture_output=True, text=True, env=env)

    def calls(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def summary(self, result):
        return json.loads(result.stdout)


class TestDownload(DownloadTestCase):
    def test_writes_file_info_and_provenance(self):
        result = self.run_dl("https://video.example/watch?v=vid1", "--name", "my-clip")
        self.assertEqual(result.returncode, 0, result.stderr)
        out = self.summary(result)
        self.assertEqual(out["status"], "ok")
        self.assertEqual(out["method"], "yt-dlp")
        self.assertEqual(out["file"], str(self.out / "my-clip.mp4"))
        self.assertTrue(Path(out["file"]).is_file())
        source = (self.out / "my-clip.source.txt").read_text()
        self.assertIn("url: https://video.example/watch?v=vid1", source)
        self.assertIn("posted: 2026-01-02", source)
        self.assertIn("caption: line one line two", source)
        self.assertIn("via yt-dlp (download-video)", source)

    def test_default_name_is_the_video_id(self):
        result = self.run_dl("https://video.example/watch?v=vid1")
        self.assertEqual(self.summary(result)["file"], str(self.out / "vid1.mp4"))

    def test_several_videos_download_nothing_and_exit_3(self):
        result = self.run_dl("https://video.example/post", mode="multi")
        self.assertEqual(result.returncode, 3)
        out = self.summary(result)
        self.assertEqual(out["status"], "multiple")
        self.assertEqual([e["id"] for e in out["entries"]], ["v1", "v2"])
        self.assertEqual(list(self.out.iterdir()), [])

    def test_item_picks_one_of_several(self):
        result = self.run_dl("https://video.example/post", "--item", "2", mode="multi")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls()[-1][-1], "https://video.example/v2")

    def test_existing_file_exits_4_and_is_kept(self):
        self.out.mkdir()
        (self.out / "my-clip.mp4").write_text("keep me")
        result = self.run_dl("https://video.example/watch?v=vid1", "--name", "my-clip")
        self.assertEqual(result.returncode, 4)
        self.assertEqual((self.out / "my-clip.mp4").read_text(), "keep me")


class TestFallbacks(DownloadTestCase):
    def test_no_cookies_unless_asked(self):
        result = self.run_dl("https://video.example/private", mode="cookies")
        self.assertEqual(result.returncode, 1)
        self.assertIn("download failed; tried: yt-dlp:", result.stderr)
        self.assertFalse(any("--cookies-from-browser" in c for c in self.calls()))

    def test_cookies_rung_when_asked(self):
        result = self.run_dl("https://video.example/private", "--cookies-from-browser", "chrome",
                             mode="cookies")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.summary(result)["method"], "yt-dlp+cookies")

    def test_reddit_cdn_rung_from_a_media_url(self):
        result = self.run_dl("https://v.redd.it/abc123", mode="reddit")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.summary(result)["method"], "reddit-cdn")
        self.assertEqual(self.calls()[-1][-1], "https://v.redd.it/abc123/DASHPlaylist.mpd")

    def test_all_rungs_failing_invents_nothing(self):
        result = self.run_dl("https://video.example/gone", mode="fail")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertEqual(list(self.out.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
