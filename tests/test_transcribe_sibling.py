#!/usr/bin/env python3
"""transcribe-video finds download-video next to a prefixed or generated install."""
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from modules.skills import generated  # noqa: E402

HELPER = ROOT / "skills/media/transcribe-video/scripts/download_video_script.py"
DOWNLOAD = "scripts/download_video.py"


def run_helper(skill_dir: Path) -> Path:
    helper = skill_dir / "scripts" / "download_video_script.py"
    result = subprocess.run(
        [sys.executable, str(helper)],
        check=False, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    found = Path(result.stdout.strip())
    assert found.is_file(), found
    return found


def test_source_tree_finds_unprefixed_sibling():
    found = run_helper(ROOT / "skills/media/transcribe-video")
    assert found.resolve() == (ROOT / "skills/media/download-video" / DOWNLOAD).resolve()


def test_folder_name_link_finds_sibling():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        skill = root / "agt:transcribe-video"
        skill.symlink_to(ROOT / "skills/media/transcribe-video")
        (root / "agt:download-video").symlink_to(ROOT / "skills/media/download-video")
        found = run_helper(skill)
        assert found.resolve() == (ROOT / "skills/media/download-video" / DOWNLOAD).resolve()


def test_generated_colon_install_finds_prefixed_or_source_sibling():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "codex"
        generated.build(ROOT / "skills/media/transcribe-video", root / "agt:transcribe-video", "agt:transcribe-video")
        generated.build(ROOT / "skills/media/download-video", root / "agt:download-video", "agt:download-video")
        found = run_helper(root / "agt:transcribe-video")
        assert found.is_file()
        # The old pwd -P + ../download-video path misses a generated install.
        old = subprocess.run(
            ["bash", "-c", 'ls "$(cd "$1" && pwd -P)/../download-video/scripts/download_video.py"',
             "bash", str(root / "agt:transcribe-video")],
            capture_output=True, text=True,
        )
        assert old.returncode != 0


def test_generated_hyphen_install_finds_sibling():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "dsh"
        generated.build(ROOT / "skills/media/transcribe-video", root / "agt-transcribe-video", "agt-transcribe-video")
        generated.build(ROOT / "skills/media/download-video", root / "agt-download-video", "agt-download-video")
        found = run_helper(root / "agt-transcribe-video")
        assert found.is_file()


if __name__ == "__main__":
    tests = [
        test_source_tree_finds_unprefixed_sibling,
        test_folder_name_link_finds_sibling,
        test_generated_colon_install_finds_prefixed_or_source_sibling,
        test_generated_hyphen_install_finds_sibling,
    ]
    failed = 0
    for test in tests:
        try:
            test()
            print(f"ok  {test.__name__}")
        except Exception as exc:
            failed += 1
            print(f"FAIL  {test.__name__}: {exc}")
    if not HELPER.is_file():
        print(f"FAIL  helper missing: {HELPER}")
        failed += 1
    sys.exit(1 if failed else 0)
