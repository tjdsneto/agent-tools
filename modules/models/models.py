#!/usr/bin/env python3
"""Model-catalog discovery and a generation probe per harness, for `agt models`.

Read-only: no tasks, no items, no agent definitions change. Each adapter lists the models its
harness accepts; none of it is a quota check, and none of it prints or stores credentials. A
catalog says what a harness will *accept*, not what it can still spend.

Usage:
  agt models [list] [engine...] [--refresh] [--json] [--limit N] [--offset N] [--cache F]
  agt models probe <engine/model> [prompt...] [--json] [--timeout N] [--workdir DIR]
"""
from __future__ import annotations

import argparse
import json
import os
import selectors
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "manifest.toml"

# Fallback only when manifest.toml is unavailable (a standalone copy of this module).
_FALLBACK_ROUTES = {
    "claude": {"binary": "claude", "id_kind": "alias", "tools_off": "disabled (--tools '')",
               "family": "claude", "provider": "anthropic"},
    "deepseek": {"binary": "claude-deepseek", "id_kind": "canonical", "tools_off": "disabled (--tools '')",
                 "family": "claude", "provider": "deepseek"},
    "cursor": {"binary": "agent", "id_kind": "model", "tools_off": "not supported (no tools flag)",
               "family": "cursor", "provider": "cursor-plan"},
    "codex": {"binary": "codex", "id_kind": "canonical", "tools_off": "not supported (no tools flag)",
              "family": "codex", "provider": "openai"},
    "agy": {"binary": "agy", "id_kind": "model", "tools_off": "read-only (--mode plan)",
            "family": "agy", "provider": "google"},
    "dsh": {"binary": "dsh", "id_kind": "model", "tools_off": "read-only (--permission-mode read-only)",
            "family": "dsh", "provider": "deepseek"},
}


def _enabled_harnesses(manifest: dict, root: Path) -> set[str]:
    """The harnesses the user config enables, read through ROOT/lib/user_config.py.

    A standalone copy without that file, or a config it cannot read, falls back to
    every harness manifest.toml defines."""
    fallback = set(manifest.get("harness", {}))
    lib = root / "lib" / "user_config.py"
    if not lib.is_file():
        return fallback
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("agent_tools_user_config", lib)
        user_config = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(user_config)
    except (OSError, ImportError, SyntaxError):
        return fallback
    try:
        cfg = user_config.load(user_config.config_path())
        return set(user_config.enabled_harnesses(manifest, cfg, Path.home()))
    except (user_config.ConfigError, OSError, RuntimeError):
        return fallback


def _load_routes() -> dict[str, dict]:
    """engine -> route fields from manifest.toml [harness.*.engines], with the enabled flag."""
    try:
        import tomllib
        manifest = tomllib.loads(MANIFEST.read_text(encoding="utf-8"))
    except (OSError, ValueError, ImportError):
        return {engine: {**route, "harness": None, "enabled": True}
                for engine, route in _FALLBACK_ROUTES.items()}
    enabled = _enabled_harnesses(manifest, ROOT)
    routes: dict[str, dict] = {}
    for harness, spec in manifest.get("harness", {}).items():
        for engine, route in spec.get("engines", {}).items():
            routes[engine] = {**route, "harness": harness, "enabled": harness in enabled}
    return routes or {engine: {**route, "harness": None, "enabled": True}
                      for engine, route in _FALLBACK_ROUTES.items()}


_ROUTES = _load_routes()
HARNESS_BIN = {engine: route["binary"] for engine, route in _ROUTES.items()}
ALIAS_KINDS = {engine: route["id_kind"] for engine, route in _ROUTES.items()}
TOOLS_OFF = {engine: route["tools_off"] for engine, route in _ROUTES.items()}
CLAUDE_FAMILY = frozenset(engine for engine, route in _ROUTES.items() if route.get("family") == "claude")
ENABLED_ENGINES = [engine for engine, route in _ROUTES.items() if route.get("enabled", True)]

DEFAULT_CACHE = Path.home() / ".local" / "state" / "agent-tools" / "models.json"

HARMLESS_PROMPT = "Reply with the single word OK."


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def resolve_bin(name: str) -> str:
    """The absolute path of a harness binary, with the nvm fallback the daemon uses."""
    if os.sep in name:
        return name
    found = shutil.which(name)
    if found:
        return found
    nvm = Path.home() / ".nvm" / "versions" / "node"
    if nvm.is_dir():
        candidates = [p for p in nvm.glob(f"*/bin/{name}") if p.is_file() and os.access(p, os.X_OK)]
        candidates.sort(key=lambda p: [int(part) if part.isdigit() else 0
                                       for part in p.parents[1].name.lstrip("v").split(".")], reverse=True)
        if candidates:
            return str(candidates[0])
    for path in (Path.home() / ".local" / "bin" / name, Path("/opt/homebrew/bin") / name, Path("/usr/local/bin") / name):
        if path.is_file() and os.access(path, os.X_OK):
            return str(path)
    return name


# ---------- parsers (pure, so tests cover them with canned payloads) ----------

def parse_cursor(text: str) -> list[dict]:
    models = []
    for line in text.splitlines():
        if " - " not in line:
            continue
        identifier, label = line.strip().split(" - ", 1)
        models.append({"id": identifier, "name": label})
    return models


def parse_codex(data: dict) -> list[dict]:
    result = data.get("result", {})
    models = []
    for m in result.get("data", []):
        entry = {"id": m.get("model", m.get("id")), "name": m.get("displayName")}
        if m.get("isDefault") is not None:
            entry["default"] = bool(m.get("isDefault"))
        models.append(entry)
    return models


def parse_claude(data: dict) -> list[dict]:
    result = data.get("response", {}).get("response", {})
    models = []
    for m in result.get("models", []):
        entry = {"id": m.get("value", m.get("id")), "name": m.get("displayName", m.get("name"))}
        if m.get("description"):
            entry["description"] = m.get("description")
        models.append(entry)
    return models


def parse_agy(text: str) -> list[dict]:
    """`agy models` prints a banner line, then `id<TAB>Display Name` rows."""
    models = []
    for line in text.splitlines():
        line = line.strip()
        if not line or "\t" not in line:
            continue
        identifier, label = line.split("\t", 1)
        identifier, label = identifier.strip(), label.strip()
        if not identifier or " " in identifier:
            continue  # the banner ("Fetching available models...") and any prose
        models.append({"id": identifier, "name": label or None})
    return models


def parse_dsh_dump(text: str) -> list[dict]:
    """The profile's `agent-default-model` entry from `dsh --dump-config`: the route a fresh session uses.

    DSH has no model-listing command; its profile names one default provider/model, and the provider
    adapter advertises the rest. This reads the entry (four-space `provider:`/`model:` under `config:`).
    """
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.strip() != "- id: agent-default-model":
            continue
        provider = model = None
        for row in lines[i + 1:]:
            if row.startswith("- id:") or row.startswith("# =="):
                break
            key, _, value = row.strip().partition(":")
            if key in ("provider", "model") and value.strip():
                if key == "provider":
                    provider = value.strip()
                else:
                    model = value.strip()
            if provider and model:
                return [{"id": model, "name": model, "provider": provider, "default": True}]
    return []


def parse_deepseek(data: dict) -> list[dict]:
    models = []
    for m in data.get("data", []):
        entry = {"id": m["id"], "name": m.get("name")}
        if m.get("context_window") is not None:
            entry["context_window"] = m.get("context_window")
        models.append(entry)
    return models


# ---------- live discovery ----------

def _rpc(argv: list[str], initialize: dict, request: dict | None, notifications=()):
    proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    selector = selectors.DefaultSelector()
    selector.register(proc.stdout, selectors.EVENT_READ)
    pending = b""

    def send(message: dict) -> None:
        proc.stdin.write((json.dumps(message) + "\n").encode())
        proc.stdin.flush()

    def receive(predicate):
        nonlocal pending
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            while b"\n" in pending:
                line, pending = pending.split(b"\n", 1)
                try:
                    obj = json.loads(line)
                except ValueError:
                    continue
                if predicate(obj):
                    return obj
            if not selector.select(max(0, deadline - time.monotonic())):
                break
            chunk = os.read(proc.stdout.fileno(), 65536)
            if not chunk:
                raise RuntimeError("catalog process ended before a response")
            pending += chunk
        raise TimeoutError("catalog handshake timed out")

    try:
        send(initialize)
        if "request_id" in initialize:
            receive(lambda x: x.get("type") == "control_response"
                   and x.get("response", {}).get("request_id") == initialize["request_id"])
        else:
            receive(lambda x: x.get("id") == initialize["id"])
        if request is None:
            return None
        for note in notifications:
            send(note)
        send(request)
        return receive(lambda x: x.get("id") == request["id"])
    finally:
        selector.close()
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        proc.stdin.close()
        proc.stdout.close()


def discover_cursor(binary: str, run=None) -> list[dict]:
    run = run or subprocess.run
    p = run([binary, "models"], capture_output=True, text=True, timeout=45)
    if p.returncode != 0:
        raise RuntimeError(f"{binary} models exited {p.returncode}")
    models = parse_cursor(p.stdout)
    if not models:
        raise RuntimeError("no models parsed from the CLI response")
    return models


def discover_codex(binary: str) -> list[dict]:
    data = _rpc([binary, "app-server", "--stdio"],
                {"id": 1, "method": "initialize", "params": {"clientInfo": {"name": "agt_model_catalog", "version": "1.0"}}},
                {"id": 2, "method": "model/list", "params": {"limit": 100, "includeHidden": False}},
                [{"method": "initialized"}])
    if "error" in data:
        raise RuntimeError(json.dumps(data["error"])[:160])
    models = parse_codex(data)
    if not models:
        raise RuntimeError("model/list returned no models")
    return models


def discover_claude(binary: str) -> list[dict]:
    argv = [binary, "-p", "--safe-mode", "--tools", "", "--input-format", "stream-json",
            "--output-format", "stream-json", "--verbose", "--no-session-persistence"]
    data = _rpc(argv, {"type": "control_request", "request_id": "agt-catalog-init",
                       "request": {"subtype": "initialize", "hooks": None}})
    response = data.get("response", {})
    if response.get("subtype") == "error":
        raise RuntimeError(str(response.get("error", "control initialization failed"))[:160])
    models = parse_claude(data)
    if not models:
        raise RuntimeError("initialize returned no model catalog; response keys: "
                           + ", ".join(response.get("response", {})))
    return models


def _deepseek_key(run) -> str:
    p = run(["opc", "item", "get", "DeepSeek - API Key", "--vault", "Private",
             "--account", "my.1password.com", "--fields", "label=credential", "--reveal"],
            capture_output=True, text=True, timeout=40)
    if p.returncode != 0:
        raise RuntimeError("1Password read failed with exit " + str(p.returncode))
    key = p.stdout.strip()
    if not key:
        raise RuntimeError("1Password returned no credential")
    return key


def discover_deepseek(run=None, key_reader=None) -> list[dict]:
    run = run or subprocess.run
    key = (key_reader or _deepseek_key)(run)
    req = urllib.request.Request("https://api.deepseek.com/models", headers={"Authorization": "Bearer " + key})
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.load(resp)
    models = parse_deepseek(data)
    if not models:
        raise RuntimeError("DeepSeek /models returned no models")
    return models


def discover_agy(binary: str, run=None) -> list[dict]:
    run = run or subprocess.run
    p = run([binary, "models"], capture_output=True, text=True, timeout=45)
    if p.returncode != 0:
        raise RuntimeError(f"{binary} models exited {p.returncode}")
    models = parse_agy(p.stdout)
    if not models:
        raise RuntimeError("no models parsed from `agy models`")
    return models


def discover_dsh(binary: str, run=None, key_reader=None) -> list[dict]:
    """The profile's default route, plus the DeepSeek listing its adapter advertises when it can be read."""
    run = run or subprocess.run
    p = run([binary, "--profile", "headless", "--dump-config"], capture_output=True, text=True, timeout=60)
    if p.returncode != 0:
        raise RuntimeError(f"{binary} --dump-config exited {p.returncode}")
    default = parse_dsh_dump(p.stdout)
    if not default:
        raise RuntimeError("no agent-default-model entry in the headless profile")
    if not default[0]["provider"].startswith("deepseek"):
        return default  # another provider's route: only the configured selection is certain
    try:
        for entry in discover_deepseek(run=run, key_reader=key_reader):
            entry["provider"] = default[0]["provider"]
            entry["default"] = entry["id"] == default[0]["id"]
            default.append(entry) if entry["id"] != default[0]["id"] else None
    except Exception:  # noqa: BLE001 - the API listing is advisory; the default route still stands
        pass
    return default


DISCOVERY = {
    "cursor": discover_cursor,
    "codex": discover_codex,
    "claude": discover_claude,
    "deepseek": discover_deepseek,
    "agy": discover_agy,
    "dsh": discover_dsh,
}

SOURCES = {
    "cursor": "agent models",
    "codex": "Codex app-server model/list",
    "claude": "Claude Code SDK control initialize response, without user prompt",
    "deepseek": "authenticated GET https://api.deepseek.com/models",
    "agy": "agy models",
    "dsh": "dsh --profile headless --dump-config, plus the provider's advisory listing",
}

NOTES = {
    "cursor": "Catalog presence does not establish remaining quota.",
    "codex": "No Codex task was started; listing is not a quota or generation test.",
    "claude": "Picker aliases are distinct from canonical model ids reported by generation.",
    "deepseek": "[1m] is a Claude Code context suffix, not a DeepSeek API model id. API credentials are not saved.",
    "agy": "Antigravity models are the Gemini family it routes; Google's quota is not read here.",
    "dsh": "A DeepSeek Harness session picks a route per session; `ana` pins one with a profile patch. IDs are the profile default and its provider's listing.",
}


def discover(engine: str, run=None, key_reader=None, at: str | None = None) -> dict:
    binary = resolve_bin(HARNESS_BIN[engine])
    fn = DISCOVERY[engine]
    models = (fn(binary, run=run, key_reader=key_reader) if engine in ("deepseek", "dsh") else
              fn(binary, run=run) if engine in ("cursor", "agy") else fn(binary))
    return {
        "engine": engine, "harness": binary, "source": SOURCES[engine], "id_kind": ALIAS_KINDS[engine],
        "at": at or now_iso(), "live": True, "note": NOTES[engine], "models": models,
    }


def discover_safe(engine: str, run=None, key_reader=None, at: str | None = None) -> dict:
    try:
        return discover(engine, run=run, key_reader=key_reader, at=at)
    except Exception as exc:  # noqa: BLE001
        return {
            "engine": engine, "harness": resolve_bin(HARNESS_BIN[engine]), "source": SOURCES.get(engine, ""),
            "id_kind": ALIAS_KINDS.get(engine), "at": at or now_iso(), "live": True, "note": NOTES.get(engine),
            "models": [], "error": {"type": type(exc).__name__, "detail": str(exc)[:180]},
        }


# ---------- cache ----------

def read_cache(path: Path) -> dict:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def write_cache(path: Path, catalogs: dict[str, dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps({"catalogs": catalogs}, ensure_ascii=False, indent=2) + "\n")
    tmp.replace(path)
    return path


def catalog(engine: str, cache_path: Path, refresh: bool, run=None, key_reader=None, at: str | None = None) -> dict:
    cache = read_cache(cache_path).get("catalogs", {})
    if not refresh and engine in cache and cache[engine].get("models"):
        record = dict(cache[engine])
        record["live"] = False
        return record
    record = discover_safe(engine, run=run, key_reader=key_reader, at=at)
    if not record.get("error"):
        cache[engine] = record
        write_cache(cache_path, cache)
    return record


# ---------- probe ----------

def probe_command(engine: str, model: str, prompt: str, workdir: Path) -> list[str]:
    binary = resolve_bin(HARNESS_BIN[engine])
    if engine in CLAUDE_FAMILY:
        return [binary, "-p", "--output-format", "json", "--model", model,
                "--tools", "", "--session-id", str(uuid.uuid4()), prompt]
    if engine == "codex":
        return [binary, "-c", 'shell_environment_policy.inherit="all"', "exec", "--json",
                "--color", "never", "--skip-git-repo-check", "--model", model,
                "--output-last-message", str(workdir / "last_message.md"), "-"]
    if engine == "cursor":
        return [binary, "-p", "--print", "--output-format", "json", "--force", "--trust",
                "--model", model, prompt]
    if engine == "agy":
        return [binary, "--model", model, "--mode", "plan", "--output-format", "json",
                f"--print={prompt}"]
    if engine == "dsh":
        patch = workdir / "model-patch.yml"
        patch.write_text(
            "- id: agent-default-model\n"
            "  name: '@deepseek-ai/dsh-agent-default-model'\n"
            "  config:\n"
            "    provider: deepseek-official\n"
            f"    model: {model}\n"
        )
        return [binary, "--profile", "headless", "--patch", str(patch), "--json",
                "--permission-mode", "read-only", "-"]
    raise ValueError(f"no probe adapter for engine {engine!r}")


def _classify(code: int, timed_out: bool, text: str) -> str | None:
    low = text.lower()
    if timed_out:
        return "timeout"
    if "usage limit" in low or "rate limit" in low or ("hit your" in low and "limit" in low):
        return "usage_limit"
    if "authentication" in low or "unauthorized" in low or "invalid api key" in low or "401" in text:
        return "auth"
    if "prompt is too long" in low or "too many tokens" in low or "context_length" in low:
        return "prompt_too_long"
    if code != 0:
        return f"exit_{code}"
    return None


def _reported_model(engine: str, stdout: str) -> str:
    text = (stdout or "").strip()
    if not text:
        return "not reported"
    if engine in ("agy", "dsh"):
        return "not reported"  # neither prints the route it used
    if engine in CLAUDE_FAMILY:
        try:
            obj = json.loads(text)
        except ValueError:
            return "not reported"
        usage = obj.get("modelUsage") if isinstance(obj, dict) else None
        return ", ".join(sorted(usage.keys())) if isinstance(usage, dict) and usage else "not reported"
    found = []
    for line in text.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            for key in ("model", "model_name", "model_id"):
                if row.get(key):
                    found.append(str(row[key]))
    if found:
        return ", ".join(dict.fromkeys(found))
    try:
        obj = json.loads(text)
    except ValueError:
        return "not reported"
    return str(obj["model"]) if isinstance(obj, dict) and obj.get("model") else "not reported"


def run_probe(engine: str, model: str, prompt: str = HARMLESS_PROMPT, timeout: int = 120,
              workdir: Path | None = None) -> dict:
    try:
        if workdir is None:
            with tempfile.TemporaryDirectory(prefix="agt-models-probe-") as t:
                return _run_probe(engine, model, prompt, timeout, Path(t))
        workdir.mkdir(parents=True, exist_ok=True)
        return _run_probe(engine, model, prompt, timeout, workdir)
    except (OSError, ValueError) as exc:
        return {
            "engine": engine, "harness": None, "model_requested": model, "model_reported": "not reported",
            "tools": TOOLS_OFF.get(engine, "unknown"), "isolation": {"cwd": None, "session": "throwaway"},
            "exit": None, "timed_out": False, "failure": type(exc).__name__, "response": "",
            "error_tail": str(exc)[:500],
        }


def _run_probe(engine: str, model: str, prompt: str, timeout: int, tmp: Path) -> dict:
    command = probe_command(engine, model, prompt, tmp)
    try:
        proc = subprocess.run(command, cwd=tmp, input=(prompt + "\n") if engine in ("codex", "dsh") else None,
                              capture_output=True, text=True, timeout=timeout)
        timed_out = False
    except subprocess.TimeoutExpired:
        proc = None
        timed_out = True
    stdout = proc.stdout if proc else ""
    stderr = proc.stderr if proc else ""
    (tmp / "output.json").write_text(stdout)
    (tmp / "stderr.log").write_text(stderr)
    text = f"{stdout}\n{stderr}"
    exit_code = proc.returncode if proc else None
    response = ""
    if engine == "codex" and (tmp / "last_message.md").is_file():
        response = (tmp / "last_message.md").read_text().strip()
    elif engine == "agy" and stdout.strip():
        try:
            response = str(json.loads(stdout.strip()).get("response") or "").strip()[:500]
        except ValueError:
            response = stdout.strip()[:500]
    elif engine == "dsh" and stdout.strip():
        for line in stdout.splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and row.get("type") == "final":
                response = str(row.get("text") or "").strip()[:500]
        response = response or stdout.strip()[:500]
    elif stdout.strip():
        try:
            obj = json.loads(stdout.strip())
            response = str(obj.get("result") or "") if isinstance(obj, dict) else stdout.strip()[:500]
        except ValueError:
            response = stdout.strip()[:500]
    return {
        "engine": engine, "harness": command[0], "model_requested": model,
        "model_reported": _reported_model(engine, stdout) if not timed_out else "not reported",
        "tools": TOOLS_OFF.get(engine, "unknown"), "isolation": {"cwd": str(tmp), "session": "throwaway"},
        "exit": exit_code, "timed_out": timed_out, "failure": _classify(exit_code or 0, timed_out, text),
        "response": response[:2000], "error_tail": "\n".join((stderr or "").strip().splitlines()[-5:]),
    }


# ---------- output ----------

def _model_line(model: dict) -> str:
    bits = [f"  {model.get('id')}", model.get("name")]
    if model.get("description"):
        bits.append(f"— {model['description']}")
    if model.get("default"):
        bits.append("[default]")
    if model.get("context_window") is not None:
        bits.append(f"ctx {model['context_window']}")
    return "  ".join(str(b) for b in bits if b)


def _print_catalog(catalog: dict) -> None:
    live = "live" if catalog.get("live") else "cache"
    print(f"{catalog.get('engine')}  {catalog.get('harness') or 'not found'}  "
          f"({catalog.get('id_kind', '?')} ids)  {live} {catalog.get('at', '')}")
    if catalog.get("error"):
        print(f"  error: {catalog['error'].get('type')}: {catalog['error'].get('detail')}")
        return
    for model in catalog.get("models", []):
        print(_model_line(model))
    total = len(catalog.get("models", []))
    print(f"  {total} model{'s' if total != 1 else ''}; source: {catalog.get('source', '')}")
    if catalog.get("note"):
        print(f"  note: {catalog['note']}")


def cmd_list(args) -> int:
    engines = list(args.engine) or (list(HARNESS_BIN) if args.all else list(ENABLED_ENGINES))
    unknown = [e for e in engines if e not in HARNESS_BIN]
    if unknown:
        print(f"agt models: unknown engine {unknown[0]!r}; there are: {', '.join(HARNESS_BIN)}", file=sys.stderr)
        return 1
    disabled = [e for e in engines if e not in ENABLED_ENGINES]
    if disabled:
        print(f"agt models: {', '.join(disabled)} not enabled in the user config's harnesses (~/.config/agent-tools/config.toml)", file=sys.stderr)
    cache_path = Path(args.cache or os.environ.get("AGT_MODELS_CACHE") or DEFAULT_CACHE)
    catalogs = [catalog(e, cache_path, args.refresh) for e in engines]
    if args.json:
        out = []
        for c in catalogs:
            total = len(c["models"])
            models = c["models"][args.offset:args.offset + args.limit] if args.limit else c["models"][args.offset:]
            out.append({**c, "models": models, "total": total, "offset": args.offset, "limit": args.limit})
        print(json.dumps({"at": now_iso(), "catalogs": out}, ensure_ascii=False, indent=2))
        return 0
    for i, c in enumerate(catalogs):
        if i:
            print()
        _print_catalog(c)
    return 0


def _print_probe(result: dict) -> None:
    print(f"probe {result.get('engine')}/{result.get('model_requested')}")
    print(f"  harness: {result.get('harness') or 'not found'}")
    print(f"  requested: {result.get('model_requested')}   reported: {result.get('model_reported')}")
    print(f"  exit: {result.get('exit')}   failure: {result.get('failure') or 'none'}   timed out: {result.get('timed_out')}")
    print(f"  tools: {result.get('tools')}")
    print(f"  isolation: {result.get('isolation', {}).get('cwd')} ({result.get('isolation', {}).get('session')})")
    if result.get("response"):
        print(f"  response: {result['response']}")
    if result.get("error_tail"):
        print(f"  error tail: {result['error_tail']}")


def cmd_probe(args) -> int:
    if "/" not in args.model:
        print("agt models probe: model must be ENGINE/MODEL, e.g. claude/claude-opus-5-5", file=sys.stderr)
        return 2
    engine, _, model = args.model.partition("/")
    if engine not in HARNESS_BIN:
        print(f"agt models probe: unknown engine {engine!r}", file=sys.stderr)
        return 2
    prompt = " ".join(args.prompt) or HARMLESS_PROMPT
    result = run_probe(engine, model, prompt=prompt, timeout=args.timeout, workdir=args.workdir)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        _print_probe(result)
    return 0 if result.get("failure") is None and result.get("exit") == 0 else 1


def main() -> int:
    parser = argparse.ArgumentParser(prog="agt models", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command")
    p = sub.add_parser("list", help="list the models each harness accepts (live or cached)")
    p.add_argument("engine", nargs="*", help="only these engines (default: all)")
    p.add_argument("--refresh", action="store_true")
    p.add_argument("--json", action="store_true")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--offset", type=int, default=0)
    p.add_argument("--all", action="store_true", help="include engines whose harness is disabled")
    p.add_argument("--cache", help="cache file (default: ~/.local/state/agent-tools/models.json)")
    p.set_defaults(handler=cmd_list)
    q = sub.add_parser("probe", help="run one ENGINE/MODEL with a harmless prompt, tools off where supported")
    q.add_argument("model", help="ENGINE/MODEL")
    q.add_argument("prompt", nargs="*", help="prompt (default: a harmless one)")
    q.add_argument("--json", action="store_true")
    q.add_argument("--timeout", type=int, default=120)
    q.add_argument("--workdir", type=Path, help="keep probe evidence here (a supervised smoke test)")
    q.set_defaults(handler=cmd_probe)
    args = parser.parse_args()
    if args.command is None:
        args = parser.parse_args(["list", *sys.argv[1:]])
    return args.handler(args)


if __name__ == "__main__":
    sys.exit(main())
