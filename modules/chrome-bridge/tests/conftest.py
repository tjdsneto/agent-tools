"""Every test runs against a throwaway home, never the person's real one.

Without this, anything left at its default data dir would read or write the real
~/.config/agent-tools/chrome-bridge (token, journal, log). Tests that need a specific
layout still pass their own paths or env on top of this.
"""
import pytest


@pytest.fixture(autouse=True)
def isolated_home(tmp_path_factory, monkeypatch):
    base = tmp_path_factory.mktemp("isolated")
    monkeypatch.setenv("HOME", str(base / "home"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(base / "xdg"))
    monkeypatch.setenv("AGT_CHROME_BRIDGE_HOME", str(base / "chrome-bridge-home"))
    monkeypatch.delenv("CHROME_BRIDGE_EXT_ID", raising=False)
    return base
