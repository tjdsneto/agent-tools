#!/usr/bin/env python3
"""Contract tests for `agt models`. No live harness, no network: fakes stand in for the binaries."""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "modules" / "models"))
import models  # noqa: E402


def fail(msg: str) -> None:
    print(f"FAIL: {msg}")
    sys.exit(1)


def check(cond: bool, msg: str) -> None:
    if not cond:
        fail(msg)


class Run:
    def __init__(self, stdout: str, rc: int = 0):
        self.stdout = stdout
        self.returncode = rc


def test_parsers() -> None:
    check(models.parse_cursor("auto - Auto (current, default)\ngpt-5.2 - GPT-5.2\n")
          == [{"id": "auto", "name": "Auto (current, default)"}, {"id": "gpt-5.2", "name": "GPT-5.2"}],
          "cursor parse wrong")
    check(models.parse_codex({"result": {"data": [{"model": "gpt-6.2-sol", "displayName": "GPT-6.2-Sol", "isDefault": True}]}})
          == [{"id": "gpt-6.2-sol", "name": "GPT-6.2-Sol", "default": True}], "codex parse wrong")
    check(models.parse_claude({"response": {"response": {"models": [{"value": "opus", "displayName": "Opus 5.5", "description": "complex work"}]}}})
          == [{"id": "opus", "name": "Opus 5.5", "description": "complex work"}], "claude parse wrong")
    check(models.parse_deepseek({"data": [{"id": "deepseek-v4-pro", "name": "DeepSeek-V4-Pro", "context_window": 1048576}]})
          == [{"id": "deepseek-v4-pro", "name": "DeepSeek-V4-Pro", "context_window": 1048576}], "deepseek parse wrong")
    check(models.ALIAS_KINDS["claude"] == "alias" and models.ALIAS_KINDS["codex"] == "canonical", "id kinds wrong")
    check(models.parse_agy("Fetching available models...\ngemini-4-hydrogen-high\tGemini 4 Hydrogen (High)\n"
                           "gemini-4-hydrogen-low\tGemini 4 Hydrogen (Low)\n")
          == [{"id": "gemini-4-hydrogen-high", "name": "Gemini 4 Hydrogen (High)"},
              {"id": "gemini-4-hydrogen-low", "name": "Gemini 4 Hydrogen (Low)"}], "agy parse wrong")
    dump = ("- id: agent-default-model\n"
            "  name: '@deepseek-ai/dsh-agent-default-model'\n"
            "  config:\n"
            "    provider: deepseek-official\n"
            "    model: deepseek-flash\n"
            "- id: jobs\n")
    check(models.parse_dsh_dump(dump) == [{"id": "deepseek-flash", "name": "deepseek-flash",
                                           "provider": "deepseek-official", "default": True}],
          "dsh dump parse wrong")
    check(models.parse_dsh_dump("- id: jobs\n") == [], "dsh dump without a default entry not empty")


def test_discovery_and_cache() -> None:
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        models.HARNESS_BIN = {"cursor": "agent", "claude": "claude"}
        models.resolve_bin = lambda name: name
        models.discover_cursor("agent", run=lambda *a, **k: Run("auto - Auto\nopus - Opus 5.5\n"))
        out = models.discover("cursor", run=lambda *a, **k: Run("auto - Auto\nopus - Opus 5.5\n"))
        check(out["models"] == [{"id": "auto", "name": "Auto"}, {"id": "opus", "name": "Opus 5.5"}], f"discover wrong: {out}")
        bad = models.discover_safe("claude")  # no fake binary, and resolve_bin is stubbed to "claude"
        check(bad.get("error") is not None, f"missing binary not an error: {bad}")

        cache = tmp / "cache.json"
        cache.write_text(json.dumps({"catalogs": {"cursor": {
            "engine": "cursor", "at": "2026-12-07T10:00:00-03:00", "models": [{"id": "x", "name": "X"}], "live": True}}}))
        rec = models.catalog("cursor", cache, refresh=False, run=lambda *a, **k: Run("y - Y\n"))
        check(rec["live"] is False and rec["models"][0]["id"] == "x", f"cache not served: {rec}")
        rec2 = models.catalog("cursor", cache, refresh=True, run=lambda *a, **k: Run("y - Y\n"))
        check(rec2["live"] is True and rec2["models"][0]["id"] == "y", f"refresh ignored cache: {rec2}")


def test_probe() -> None:
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        claude = tmp / "fake-claude"
        claude.write_text("#!" + sys.executable + "\nimport json\n"
                          "print(json.dumps({'result': 'OK', 'modelUsage': {'claude-opus-5-5': {'canonicalModel': 'claude-opus-5-5'}}}))\n")
        claude.chmod(0o755)
        models.HARNESS_BIN = {"claude": str(claude), "codex": str(tmp / "codex"), "cursor": "agent"}
        models.resolve_bin = lambda name: name
        result = models.run_probe("claude", "claude-opus-5-5")
        check(result["exit"] == 0 and result["failure"] is None, f"claude probe failed: {result}")
        check(result["model_reported"] == "claude-opus-5-5" and result["response"] == "OK", f"claude probe wrong: {result}")

        limited = tmp / "fake-limited"
        limited.write_text("#!" + sys.executable + "\nimport sys\nsys.stderr.write(\"You've hit your usage limit\")\nsys.exit(1)\n")
        limited.chmod(0o755)
        models.HARNESS_BIN["claude"] = str(limited)
        result = models.run_probe("claude", "opus")
        check(result["failure"] == "usage_limit", f"usage limit not classified: {result}")

        codex = tmp / "fake-codex"
        codex.write_text("#!" + sys.executable + "\nimport json,sys\nsys.stdin.read()\n"
                         "print(json.dumps({'type': 'thread.started', 'model': 'gpt-6.2-sol'}))\n")
        codex.chmod(0o755)
        models.HARNESS_BIN["codex"] = str(codex)
        result = models.run_probe("codex", "gpt-6.2-sol")
        check(result["exit"] == 0 and result["model_reported"] == "gpt-6.2-sol", f"codex probe wrong: {result}")


def test_agy_and_dsh_probe() -> None:
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        agy = tmp / "fake-agy"
        agy.write_text("#!" + sys.executable + "\nimport json\nprint(json.dumps({'conversation_id': 'c', 'status': 'SUCCESS', 'response': 'OK'}))\n")
        agy.chmod(0o755)
        dsh = tmp / "fake-dsh"
        dsh.write_text("#!" + sys.executable + "\nimport json,sys\nsys.stdin.read()\n"
                       "print(json.dumps({'type': 'final', 'sessionId': 's', 'text': 'OK'}))\n")
        dsh.chmod(0o755)
        models.HARNESS_BIN = {"agy": str(agy), "dsh": str(dsh)}
        models.resolve_bin = lambda name: name
        result = models.run_probe("agy", "gemini-4-hydrogen-low")
        check(result["exit"] == 0 and result["response"] == "OK" and result["model_reported"] == "not reported",
              f"agy probe wrong: {result}")
        result = models.run_probe("dsh", "deepseek-flash")
        check(result["exit"] == 0 and result["response"] == "OK", f"dsh probe wrong: {result}")
        command = models.probe_command("dsh", "deepseek-v4-pro", "hi", tmp)
        check(command[:4] == [str(dsh), "--profile", "headless", "--patch"] and "--json" in command
              and command[-1] == "-", f"dsh probe command wrong: {command}")
        check((tmp / "model-patch.yml").read_text().count("deepseek-v4-pro") == 1, "dsh probe patch missing the model")
        check(models.probe_command("agy", "m", "hi", tmp)[-1] == "--print=hi", "agy probe prompt not attached")


def _load_copy(path: Path, name: str):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _with_config(text: str, fn) -> None:
    """Run fn with XDG_CONFIG_HOME pointing at a temp agent-tools config holding text."""
    import os
    with tempfile.TemporaryDirectory() as t:
        config = Path(t) / "agent-tools" / "config.toml"
        config.parent.mkdir()
        config.write_text(text, encoding="utf-8")
        saved = os.environ.get("XDG_CONFIG_HOME")
        os.environ["XDG_CONFIG_HOME"] = t
        try:
            fn()
        finally:
            if saved is None:
                os.environ.pop("XDG_CONFIG_HOME", None)
            else:
                os.environ["XDG_CONFIG_HOME"] = saved


def test_user_config_harnesses() -> None:
    def cursor_only() -> None:
        routes = models._load_routes()
        enabled = sorted(engine for engine, route in routes.items() if route["enabled"])
        check(enabled == ["cursor"], f"cursor-only config enabled {enabled}")
        check({route["harness"] for route in routes.values()} >= {"claude", "codex"},
              "disabled harnesses dropped from the routes instead of marked disabled")
        reloaded = _load_copy(Path(models.__file__), "models_cursor_only")
        check(reloaded.ENABLED_ENGINES == ["cursor"], f"ENABLED_ENGINES {reloaded.ENABLED_ENGINES}")

    _with_config('harnesses = ["cursor"]\n', cursor_only)


def test_standalone_copy_falls_back_to_enabled() -> None:
    import shutil
    import tomllib

    def standalone() -> None:
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            (root / "modules" / "models").mkdir(parents=True)
            shutil.copy(models.ROOT / "manifest.toml", root / "manifest.toml")
            copy = root / "modules" / "models" / "models.py"
            shutil.copy(Path(models.__file__), copy)
            check(not (root / "lib" / "user_config.py").exists(), "fixture still has lib/user_config.py")
            module = _load_copy(copy, "models_standalone")
        manifest = tomllib.loads((models.ROOT / "manifest.toml").read_text(encoding="utf-8"))
        listed = set(manifest["enabled"]["harnesses"])
        want = [engine for harness, spec in manifest["harness"].items() if harness in listed
                for engine in spec.get("engines", {})]
        check(module.ENABLED_ENGINES == want, f"standalone copy enabled {module.ENABLED_ENGINES}, want {want}")

    _with_config('harnesses = ["cursor"]\n', standalone)


def main() -> None:
    test_parsers()
    test_discovery_and_cache()
    test_probe()
    test_agy_and_dsh_probe()
    test_user_config_harnesses()
    test_standalone_copy_falls_back_to_enabled()
    print("ok: models")


if __name__ == "__main__":
    main()
