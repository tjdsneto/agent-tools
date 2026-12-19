STALE_SECONDS = 3600
EVICT_SECONDS = 60  # how often the daemon archives dead-pid rows and quiet rows whose day is over; override via AGENT_REGISTRY_EVICT_SECONDS
END_TOMBSTONE_SECONDS = 5  # refuse to re-register a Cursor session this soon after end; override via AGENT_REGISTRY_END_TOMBSTONE_SECONDS
HEARTBEAT_SECONDS = 60  # min seconds between registry writes; override via AGENT_REGISTRY_HEARTBEAT_SECONDS
ACTIVE_GAP_SECONDS = 300  # max gap still counted as active continuation; override via AGENT_REGISTRY_ACTIVE_GAP_SECONDS
STATUSES = frozenset({"idle", "working", "reviewing", "blocked", "waiting"})
ARCHIVE_REASONS = frozenset({"unregister", "prune", "replace", "dead_pid"})
DASHBOARD_DEFAULT_PORT = 8765
WAKE_ENV = "AGENT_REGISTRY_WAKE"  # set on sessions wake starts; their launch flags are not recorded
DAEMON_SERVICE = "agent-registry"
DAEMON_START_TIMEOUT = 5.0
EXIT_OK = 0
EXIT_USAGE = 1
EXIT_NOT_FOUND = 2
EXIT_IO = 3
EXIT_CONFLICT = 4
# Same alphabet as inbox ids (no 0/1/i/l/o): topic ids are read and typed by a person.
TOPIC_ALPHABET = "23456789abcdefghjkmnpqrstuvwxyz"
TOPIC_ID_PREFIX = "tp-"
TOPIC_ID_LEN = 4
# Harness/engine facts come from agent-tools/manifest.toml, the canonical registry.
_FALLBACK_SESSION_ENV = {
    "claude": "CLAUDE_CODE_SESSION_ID",
    "codex": "CODEX_THREAD_ID",
    "cursor": "CURSOR_CONVERSATION_ID",
    "agy": "AGY_CONVERSATION_ID",
    "dsh": "DSH_SESSION_ID",
}
_FALLBACK_PROVIDERS = {
    "claude": "anthropic",
    "codex": "openai",
    "cursor": "cursor-plan",
    "agy": "google",
    "dsh": "deepseek",
}


def _enabled_harnesses(manifest: dict, root) -> set[str]:
    """The harnesses the user config enables, read through ROOT/lib/user_config.py.

    A standalone copy without that file, or a config it cannot read, falls back to
    manifest.toml [enabled]."""
    from pathlib import Path
    fallback = set(manifest.get("enabled", {}).get("harnesses", []))
    lib = Path(root) / "lib" / "user_config.py"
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


def _load_registry():
    try:
        import tomllib
        from pathlib import Path
        root = Path(__file__).resolve().parents[4]
        data = tomllib.loads((root / "manifest.toml").read_text(encoding="utf-8"))
    except (OSError, ValueError, ImportError):
        return {}, {}
    session_env: dict[str, str] = {}
    providers: dict[str, str] = {}
    enabled = _enabled_harnesses(data, root)
    for harness, spec in data.get("harness", {}).items():
        if harness not in enabled:
            continue
        engines = spec.get("engines", {})
        for engine, route in engines.items():
            # agent_type is the harness; `deepseek` is an engine under claude and
            # shares Claude Code's env, so it has no separate harness identity.
            if engine == harness and route.get("session_env"):
                session_env[engine] = route["session_env"]
        for route in engines.values():
            if route.get("provider"):
                providers[harness] = route["provider"]
                break
    return session_env, providers


_SESSION_ENV, _PROVIDERS = _load_registry()
# Where each engine puts the session's own id in its shell environment.
SESSION_ENV = _SESSION_ENV or _FALLBACK_SESSION_ENV
# Billing account for budget / inbox hold. Distinct from agent_type (harness).
DEFAULT_PROVIDERS = _PROVIDERS or _FALLBACK_PROVIDERS
