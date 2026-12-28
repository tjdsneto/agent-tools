#!/usr/bin/env python3
"""Print download-video's download_video.py next to this transcribe-video install.

The installed sibling name depends on the harness: agt:download-video,
agt-download-video where a colon is not allowed, or download-video in the
source tree. A generated install is a real folder whose scripts/ entry is a
link to the source, so resolving this file finds the source sibling even when
the generated parent still uses the old unprefixed name.
"""
from __future__ import annotations

import sys
from pathlib import Path

SIBLING_NAMES = ("agt:download-video", "agt-download-video", "download-video")
SCRIPT = Path("scripts") / "download_video.py"


def candidates() -> list[Path]:
    here = Path(__file__)
    resolved = here.resolve()
    found: list[Path] = []
    # Source tree: this file lives in transcribe-video/scripts/.
    found.append(resolved.parents[2] / "download-video" / SCRIPT)
    skill_dir = here.parent.parent
    for parent in (skill_dir.parent, skill_dir.resolve().parent):
        for name in SIBLING_NAMES:
            found.append(parent / name / SCRIPT)
    # Keep first occurrence; a later miss must not hide an earlier hit.
    unique: list[Path] = []
    seen: set[str] = set()
    for path in found:
        key = str(path)
        if key not in seen:
            seen.add(key)
            unique.append(path)
    return unique


def find() -> Path | None:
    for path in candidates():
        if path.is_file():
            return path
    return None


def main() -> int:
    path = find()
    if path is None:
        print("download-video script not found next to transcribe-video", file=sys.stderr)
        return 1
    print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
