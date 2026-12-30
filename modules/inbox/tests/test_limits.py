"""A test waits by the shared limits. A short one of its own fails when the machine is busy, not when the code is wrong."""
import ast
import re
from pathlib import Path

HERE = Path(__file__).parent


def _call_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        prefix = _call_name(node.value)
        return f"{prefix}.{node.attr}" if prefix else node.attr
    return ""


def _kw_is(call: ast.Call, key: str, expected: str) -> bool:
    for kw in call.keywords:
        if kw.arg == key:
            return isinstance(kw.value, ast.Name) and kw.value.id == expected
    return False


def _arg0_is(call: ast.Call, expected: str) -> bool:
    return bool(call.args) and isinstance(call.args[0], ast.Name) and call.args[0].id == expected


def _browser_arg(call: ast.Call) -> bool:
    return any(
        any(tok in ast.unparse(arg) for tok in ("DRIVER", "SHOT", "SPLIT_DRIVER", ".mjs"))
        for arg in call.args
    )


def _walk_calls(tree: ast.AST, *, in_finally: bool = False):
    if isinstance(tree, ast.Call):
        yield tree, in_finally
    for field, value in ast.iter_fields(tree):
        child_finally = in_finally or (isinstance(tree, ast.Try) and field == "finalbody")
        items = value if isinstance(value, list) else [value]
        for item in items:
            if isinstance(item, ast.AST):
                yield from _walk_calls(item, in_finally=child_finally)


def test_a_request_and_a_browser_wait_by_the_shared_limits():
    python = sorted(HERE.rglob("*.py"))
    requests = []
    bad_requests = []
    browsers = []
    bad_browsers = []

    for path in python:
        if path.name == Path(__file__).name:
            continue
        rel = path.relative_to(HERE)
        src = path.read_text()
        tree = ast.parse(src, filename=str(rel))
        uses_browser = any(tok in src for tok in ("browser/", ".mjs", "CHROME"))
        for call, in_finally in _walk_calls(tree):
            name = _call_name(call.func)
            loc = f"{rel}:{call.lineno}"
            if name in ("HTTPConnection", "urllib.request.urlopen", "_OPENER.open"):
                requests.append(loc)
                if not _kw_is(call, "timeout", "PATIENCE"):
                    bad_requests.append(f"{loc}: {ast.unparse(call)}")
            elif name.endswith(".settimeout"):
                requests.append(loc)
                if not _arg0_is(call, "PATIENCE"):
                    bad_requests.append(f"{loc}: {ast.unparse(call)}")
            elif name in ("subprocess.run", "subprocess.check_output", "subprocess.check_call") and _browser_arg(call):
                browsers.append(loc)
                if not _kw_is(call, "timeout", "BROWSER"):
                    bad_browsers.append(f"{loc}: {ast.unparse(call)}")
            elif uses_browser and name.endswith(".wait") and not in_finally:
                browsers.append(loc)
                if not _kw_is(call, "timeout", "BROWSER"):
                    bad_browsers.append(f"{loc}: {ast.unparse(call)}")

    assert requests and bad_requests == [], bad_requests
    assert browsers and bad_browsers == [], bad_browsers


def test_one_place_waits_for_chrome_to_start_and_one_place_polls_the_page():
    js_files = sorted([*HERE.glob("browser/*.mjs"), *HERE.glob("visual/*.mjs")])
    py_browser = sorted(HERE.glob("*_browser.py"))
    assert js_files and py_browser

    chrome_waiters = {
        str(p.relative_to(HERE))
        for p in js_files
        if "DevToolsActivePort" in p.read_text()
    }
    assert chrome_waiters == {"browser/throwaway-chrome.mjs"}

    bad_waits = []
    for p in [*js_files, *py_browser]:
        rel = str(p.relative_to(HERE))
        if rel == "browser/throwaway-chrome.mjs":
            continue
        text = p.read_text()
        if rel == "visual/cdpshot.mjs":
            text = re.sub(r"const installUntil = \(\) => evaluate\(`[\s\S]*?`\);", "", text)
        if re.search(r"\b(?:const|let|var|function)\s+until\b", text):
            bad_waits.append(f"{rel}: defines its own until")
        if re.search(r"\bDate\.now\s*\(\)", text):
            bad_waits.append(f"{rel}: uses Date.now()")
        for m in re.finditer(
            r"(?:for\s*\([^;\n]*;[^;\n]*<\s*\d{2,}[^)\n]*\)|while\s*\([^)\n]*\))[\s\S]{0,160}?\b(?:sleep|wait|setTimeout)\s*\(",
            text,
        ):
            bad_waits.append(f"{rel}: inline wait loop ({m.group(0).splitlines()[0].strip()})")
    assert bad_waits == [], bad_waits
