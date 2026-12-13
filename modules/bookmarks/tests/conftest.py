"""Every test runs against throwaway homes, never the person's real ones.

Without this, a test that leaves journal_dir or data_dir at its default would read the
real ~/.config/agent-tools homes (and the real Chrome profile through HOME). Tests that
need a specific layout still pass their own paths or env on top of this.
"""
import pytest


@pytest.fixture(autouse=True)
def isolated_homes(tmp_path_factory, monkeypatch):
    base = tmp_path_factory.mktemp("isolated")
    monkeypatch.setenv("HOME", str(base / "home"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(base / "xdg"))
    monkeypatch.setenv("AGT_BOOKMARKS_HOME", str(base / "bookmarks-home"))
    monkeypatch.setenv("AGT_CHROME_BRIDGE_HOME", str(base / "chrome-bridge-home"))
    for name in ("BOOKMARKS_DATA", "BOOKMARKS_CHROME_DIR", "CHROME_PROFILE"):
        monkeypatch.delenv(name, raising=False)
    return base
