#!/usr/bin/env python3
"""Where bookmarks keeps its config and data, and where Chrome keeps its bookmarks.

The code lives in agent-tools; everything personal lives in a home folder outside it:

    $AGT_BOOKMARKS_HOME   (default ${XDG_CONFIG_HOME:-~/.config}/agent-tools/bookmarks)
        config.toml       optional; every key has a default
        data/             current.json, current.md, snapshots/, reports/, deferred-push.log

config.toml keys:

    chrome_user_data_dir = "~/Library/Application Support/Google/Chrome"
    chrome_profile       = "Default"     # CHROME_PROFILE in the environment overrides it

The chrome-bridge change journal is read from that tool's own home
($AGT_CHROME_BRIDGE_HOME, default ${XDG_CONFIG_HOME:-~/.config}/agent-tools/chrome-bridge),
never through a path between the two module folders.

Everything is resolved at call time, not import time, so a test (or a caller) that changes
the environment gets the paths it set.

Run as a script, it prints values for bin/bookmarks:

    _home.py shell     three lines: data dir, Chrome user data dir, profile
    _home.py require   exit 1 with a one-line message when the home folder is missing
"""
import os
import pathlib
import sys

ENV = "AGT_BOOKMARKS_HOME"
BRIDGE_ENV = "AGT_CHROME_BRIDGE_HOME"
DEFAULT_CHROME_DIR = "~/Library/Application Support/Google/Chrome"
DEFAULT_PROFILE = "Default"
KEYS = ("chrome_user_data_dir", "chrome_profile")


def _agent_tools_config_root():
    # `or`, not a get() default: an empty XDG_CONFIG_HOME means unset, as in the shell's
    # ${XDG_CONFIG_HOME:-...}, and the two must agree on where the home is.
    base = os.environ.get("XDG_CONFIG_HOME") or str(pathlib.Path.home() / ".config")
    return pathlib.Path(base).expanduser() / "agent-tools"


def home():
    env = os.environ.get(ENV)
    return pathlib.Path(env).expanduser() if env else _agent_tools_config_root() / "bookmarks"


def bridge_home():
    env = os.environ.get(BRIDGE_ENV)
    return pathlib.Path(env).expanduser() if env else _agent_tools_config_root() / "chrome-bridge"


def data_dir():
    return home() / "data"


def journal_dir():
    """chrome-bridge's change journal. Absent is normal: the bridge may not be installed."""
    return bridge_home() / "data" / "journal"


def require_home():
    path = home()
    if not path.is_dir():
        raise SystemExit(
            f"bookmarks: no home folder at {path} (set {ENV}, or run `bookmarks pull` to create it)"
        )
    return path


def config():
    path = home() / "config.toml"
    if not path.is_file():
        return {}
    try:
        import tomllib
    except ModuleNotFoundError:
        raise SystemExit(f"bookmarks: reading {path} needs Python 3.11+ (tomllib)")
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as err:
        raise SystemExit(f"bookmarks: cannot parse {path}: {err}")
    unknown = sorted(set(data) - set(KEYS))
    if unknown:
        raise SystemExit(f"bookmarks: unknown key(s) in {path}: {', '.join(unknown)}")
    for key, value in data.items():
        if not isinstance(value, str) or not value:
            raise SystemExit(f"bookmarks: {key} in {path} must be a non-empty string")
    return data


def chrome_user_data_dir():
    return pathlib.Path(config().get("chrome_user_data_dir", DEFAULT_CHROME_DIR)).expanduser()


def profile():
    return os.environ.get("CHROME_PROFILE") or config().get("chrome_profile", DEFAULT_PROFILE)


def chrome_bookmarks(profile_name=None):
    return chrome_user_data_dir() / (profile_name or profile()) / "Bookmarks"


def main(argv):
    if argv == ["shell"]:
        print(data_dir())
        print(chrome_user_data_dir())
        print(profile())
        return 0
    if argv == ["require"]:
        require_home()
        return 0
    print("usage: _home.py shell|require", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
