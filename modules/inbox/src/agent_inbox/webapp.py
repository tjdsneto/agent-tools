"""The built React app (modules/inbox/web/dist): its one page, and the files that page loads.

The build is made by `npm run build` and is not in the repository, so it can be missing. The entry pages
are then the ones web.py writes."""
from __future__ import annotations

import mimetypes
import re
from pathlib import Path

DIST = Path(__file__).resolve().parents[2] / "web" / "dist"
# Where the build says its files are (`base` in web/vite.config.ts).
ASSETS = "/next/assets/"
NOT_BUILT = (
    "The Inbox's React app is not built. Run npm ci and then npm run build in modules/inbox/web, "
    "and open this page again. Until then the entry is at {entry}"
)


def page() -> bytes | None:
    """The app's page, the same for every address it draws. None when there is no build."""
    try:
        return (DIST / "index.html").read_bytes()
    except OSError:
        return None


def asset(path: str) -> tuple[bytes, str] | None:
    """One built file and its type, by its address."""
    name = path.removeprefix(ASSETS)
    # One plain name, straight in the folder: no way out of it, and no hidden file.
    if not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9._-]*", name):
        return None
    try:
        data = (DIST / "assets" / name).read_bytes()
    except OSError:
        return None
    return data, mimetypes.guess_type(name)[0] or "application/octet-stream"
