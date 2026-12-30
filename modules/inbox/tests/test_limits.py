"""A test waits by the shared limits. A short one of its own fails when the machine is busy, not when the code is wrong."""
import re
from pathlib import Path

HERE = Path(__file__).parent


def _lines(pattern: str, files) -> list[str]:
    return [
        f"{path.relative_to(HERE)}: {line.strip()}"
        for path in files if path.name != Path(__file__).name
        for line in path.read_text().splitlines() if re.search(pattern, line)
    ]


def test_a_request_and_a_browser_wait_by_the_shared_limits():
    python = sorted(HERE.glob("*.py"))
    requests = _lines(r"HTTPConnection\(", python)
    assert requests and [line for line in requests if "timeout=PATIENCE" not in line] == []
    browsers = _lines(r'"CHROME": CHROME\}?, timeout=|timeout=\w+, env=\{\*\*os\.environ, "CHROME"', python)
    assert browsers and [line for line in browsers if "timeout=BROWSER" not in line] == []


def test_one_place_waits_for_chrome_to_start():
    drivers = [*HERE.glob("browser/*.mjs"), *HERE.glob("visual/*.mjs")]
    assert {line.split(":")[0] for line in _lines("DevToolsActivePort", drivers)} == {"browser/throwaway-chrome.mjs"}
