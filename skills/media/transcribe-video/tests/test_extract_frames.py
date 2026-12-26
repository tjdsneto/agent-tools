"""Tests for extract_frames.py on a generated clip. Needs ffmpeg and Pillow; skips without them.

Run with a Python that has Pillow: python3 skills/media/transcribe-video/tests/test_extract_frames.py -v
"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "extract_frames.py"

try:
    import PIL  # noqa: F401
    HAVE_PIL = True
except ImportError:
    HAVE_PIL = False


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "needs ffmpeg and ffprobe")
@unittest.skipUnless(HAVE_PIL, "needs Pillow in the Python running the tests")
class TestExtractFrames(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmpdir = tempfile.TemporaryDirectory()
        cls.tmp = Path(cls.tmpdir.name)
        cls.video = cls.tmp / "clip.mp4"
        # 12 s: three 4 s solid shots, so cuts sit at 4 s and 8 s and every shot is static.
        subprocess.run([
            "ffmpeg", "-v", "error", "-y",
            "-f", "lavfi", "-i", "color=c=red:s=320x240:d=4:r=25",
            "-f", "lavfi", "-i", "color=c=blue:s=320x240:d=4:r=25",
            "-f", "lavfi", "-i", "color=c=green:s=320x240:d=4:r=25",
            "-filter_complex", "[0:v][1:v][2:v]concat=n=3:v=1:a=0[v]", "-map", "[v]",
            "-pix_fmt", "yuv420p", str(cls.video),
        ], check=True, capture_output=True)
        cls.out = cls.tmp / "out"
        cls.result = subprocess.run(
            [sys.executable, str(SCRIPT), str(cls.video), "--out", str(cls.out),
             "--scene", "0.3", "--floor", "5", "--cols", "2", "--sheet-rows", "1"],
            capture_output=True, text=True)
        cls.manifest = json.loads((cls.out / "manifest.json").read_text()) if cls.result.returncode == 0 else []

    @classmethod
    def tearDownClass(cls):
        cls.tmpdir.cleanup()

    def test_runs(self):
        self.assertEqual(self.result.returncode, 0, self.result.stderr)

    def test_keeps_every_cut_and_drops_floor_duplicates(self):
        times = [k["t"] for k in self.manifest]
        cuts = [k["t"] for k in self.manifest if k["origem"] == "cena"]
        self.assertEqual(cuts[0], 0.0)
        self.assertTrue(any(abs(t - 4) < 0.6 for t in cuts), times)
        self.assertTrue(any(abs(t - 8) < 0.6 for t in cuts), times)
        # Floor frames at 5 s and 10 s repeat a static shot, so dedup or the min gap drops them.
        self.assertFalse(any(abs(t - 5) < 0.3 or abs(t - 10) < 0.3 for t in times), times)

    def test_anchors_the_last_frame(self):
        self.assertAlmostEqual(self.manifest[-1]["t"], 11.9, delta=0.15)

    def test_writes_each_frame_and_numbered_sheets(self):
        for k in self.manifest:
            self.assertTrue((self.out / "frames" / k["file"]).is_file(), k)
            self.assertRegex(k["file"], r"^t\d{2}m\d{2}s\.jpg$")
        sheets = sorted(p.name for p in self.out.glob("contato-parte*.jpg"))
        expected = [f"contato-parte{i}.jpg" for i in range(1, (len(self.manifest) + 1) // 2 + 1)]
        self.assertEqual(sheets, expected)
        self.assertFalse((self.out / "_tmp.jpg").exists())


if __name__ == "__main__":
    unittest.main()
