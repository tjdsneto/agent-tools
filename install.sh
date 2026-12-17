#!/usr/bin/env bash
# install.sh — link agt + shims into ~/.local/bin; symlink skills; refresh launchd templates.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
BIN_DIR="${AGENT_TOOLS_BIN_DIR:-$HOME/.local/bin}"

link_bin() {
  local src="$1" dest="$BIN_DIR/${1##*/}"
  if [ -L "$dest" ] && { [ "$(readlink "$dest")" = "$src" ] || [ "$dest" -ef "$src" ]; }; then
    echo "already linked $dest -> $src"
    return
  fi
  if [ -e "$dest" ] || [ -L "$dest" ]; then
    printf 'warning: kept existing command entry: %s. Move it aside and rerun to link %s.\n' "$dest" "$src" >&2
    return
  fi
  # Use the source basename in BIN_DIR so ln cannot descend into a command entry.
  ln -s "$src" "$BIN_DIR/"
  echo "linked $dest -> $src"
}

reload_agent() {
  local label="$1" plist="$2" uid
  uid="$(id -u)"
  launchctl bootout "gui/$uid/$label" 2>/dev/null || true
  if ! launchctl bootstrap "gui/$uid" "$plist"; then
    sleep 0.5
    launchctl bootout "gui/$uid/$label" 2>/dev/null || true
    launchctl bootstrap "gui/$uid" "$plist"
  fi
  echo "reloaded $label"
}

INBOX_PLIST_SRC="$ROOT/modules/inbox/launchd/com.tjdsneto.agent-inbox.plist"
INBOX_PLIST_DST="$HOME/Library/LaunchAgents/com.tjdsneto.agent-inbox.plist"

install_inbox_agent() {
  local dns="$1" ui_origin="http://127.0.0.1:8797" frame_origin="http://127.0.0.1:8798"
  [ -f "$INBOX_PLIST_SRC" ] || return 0
  if [ -n "$dns" ]; then
    ui_origin="https://${dns}:8444"
    frame_origin="https://${dns}:8445"
  fi
  mkdir -p "$ROOT/modules/inbox/tmp" "$(dirname "$INBOX_PLIST_DST")"
  sed -e "s|__ROOT__|$ROOT|g" -e "s|__HOME__|$HOME|g" \
      -e "s|__UI_ORIGIN__|$ui_origin|g" -e "s|__FRAME_ORIGIN__|$frame_origin|g" \
      "$INBOX_PLIST_SRC" > "$INBOX_PLIST_DST"
  reload_agent com.tjdsneto.agent-inbox "$INBOX_PLIST_DST"
}

installed_inbox_dns() {
  [ -f "$INBOX_PLIST_DST" ] || return 0
  python3 - "$INBOX_PLIST_DST" <<'PYTHON'
import plistlib
import re
import sys

try:
    with open(sys.argv[1], "rb") as stream:
        env = plistlib.load(stream)["EnvironmentVariables"]
    ui = env["INBOX_UI_ORIGIN"]
    frame = env["INBOX_FRAME_ORIGIN"]
except (OSError, ValueError, KeyError, TypeError, plistlib.InvalidFileException):
    sys.exit(0)

if isinstance(ui, str):
    match = re.fullmatch(r"https://([A-Za-z0-9.-]+):8444", ui)
    if match and frame == f"https://{match[1]}:8445":
        print(match[1])
PYTHON
}

inbox_installed_from_this_checkout() {
  python3 - "$INBOX_PLIST_DST" "$ROOT" <<'PYTHON'
import os
import plistlib
import sys

try:
    with open(sys.argv[1], "rb") as stream:
        installed_root = plistlib.load(stream)["WorkingDirectory"]
    matches = os.path.realpath(installed_root) == os.path.realpath(sys.argv[2])
except (OSError, ValueError, KeyError, TypeError, plistlib.InvalidFileException):
    matches = False

sys.exit(0 if matches else 1)
PYTHON
}

serve_inbox() {
  local dns route status
  if ! command -v tailscale >/dev/null; then
    echo "Inbox serving requires tailscale on PATH." >&2
    return 1
  fi
  if [ ! -f "$INBOX_PLIST_DST" ]; then
    echo "Run ./install.sh before enabling inbox serving." >&2
    return 1
  fi
  if [ ! -f "$INBOX_PLIST_SRC" ] || ! inbox_installed_from_this_checkout; then
    echo "Run --serve-inbox from the checkout that installed the inbox." >&2
    return 1
  fi
  if ! dns="$(tailscale status --json | python3 -c 'import json, sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))')" ||
     [[ ! "$dns" =~ ^[A-Za-z0-9.-]+$ ]]; then
    echo "Could not determine the Tailscale DNS name for inbox serving." >&2
    return 1
  fi

  # Use dedicated tailnet ports alongside any existing HTTPS route.
  for route in 8444:8797 8445:8798; do
    tailscale serve --bg --yes --https="${route%%:*}" "http://127.0.0.1:${route#*:}" || {
      status=$?
      echo "Tailscale Serve failed on HTTPS port ${route%%:*} (exit $status)." >&2
      return "$status"
    }
  done
  install_inbox_agent "$dns"
}

case "${1:-}" in
  --serve-inbox)
    serve_inbox
    exit
    ;;
  "") ;;
  *)
    echo "Usage: $0 [--serve-inbox]" >&2
    exit 2
    ;;
esac

mkdir -p "$BIN_DIR"
link_bin "$ROOT/agt/agt"
for s in agent-registry session-waker claude-budget session-report active-sessions \
         rename-session list-sessions rename-claude-sessions session-context session-review \
         session-waker-deregister session-locate session-search play-stop-sound tool-registry \
         agent-say agent-read agent-inbox browser-harness park gmail gcal drive bookmarks chrome-bridge opc; do
  link_bin "$ROOT/shims/$s"
done
# The op shim stands in for the real 1Password CLI on PATH, so it is linked only while
# opc's config.toml says op_shim = true (modules/opc/README.md).
. "$ROOT/modules/opc/lib/install-shim.sh"
opc_install_shim "$ROOT" "$BIN_DIR"

# link_skill <name> <dest roots...>
link_skill() {
  local name="$1"; shift
  local src="$ROOT/skills/$name"
  [ -d "$src" ] || return 0
  for dest_root in "$@"; do
    mkdir -p "$dest_root/$name"
    ln -sfn "$src/SKILL.md" "$dest_root/$name/SKILL.md"
    # Bundle refs/scripts if present
    for bundled in references scripts CORE.md; do
      [ -e "$src/$bundled" ] && ln -sfn "$src/$bundled" "$dest_root/$name/$bundled"
    done
    echo "skill $name -> $dest_root/$name"
  done
}

# Skills: manifest.toml [enabled] + [harness.*] say which enabled skill roots get each one
# (Hermes only when installed).
skill_lines="$("$ROOT/scripts/manifest" skills)"
while IFS=$'\t' read -r -a fields; do
  link_skill "${fields[@]}"
done <<< "$skill_lines"
# maestro is Justin Sternberg's plugin (maestro@jtsternberg). Claude gets it as a plugin;
# Cursor links its skills straight from the marketplace clone, so there is no copy to drift.
MAESTRO="$HOME/.claude/plugins/marketplaces/jtsternberg/plugins/maestro/skills"
for pair in conduct:maestro-conduct patient-waiting:maestro-patient-waiting; do
  up="${pair%%:*}"; name="${pair##*:}"
  rm -rf "$HOME/.claude/skills/$name"   # the plugin provides it in Claude now
  if [ -f "$MAESTRO/$up/SKILL.md" ]; then
    mkdir -p "$HOME/.cursor/skills/$name"
    ln -sfn "$MAESTRO/$up/SKILL.md" "$HOME/.cursor/skills/$name/SKILL.md"
    [ -e "$MAESTRO/$up/references" ] && ln -sfn "$MAESTRO/$up/references" "$HOME/.cursor/skills/$name/references"
    echo "skill $name -> $HOME/.cursor/skills/$name (upstream maestro)"
  else
    echo "maestro marketplace clone missing; run: claude plugin install maestro@jtsternberg"
  fi
done
# conversation overrides conduct's human-facing parts; warn (never fail) when upstream changed them.
maestro_rc=0
"$ROOT/skills/conversation/scripts/check-maestro" >/dev/null 2>&1 || maestro_rc=$?
case $maestro_rc in
  1) echo "warning: maestro's conduct changed the parts conversation overrides; run skills/conversation/scripts/check-maestro" ;;
  2) echo "warning: maestro's conduct not found; conversation's override has nothing to check" ;;
esac
# Retired skills: drop their old links, but only ones that point into this repo.
for pair in topic-awareness:conversation visual-ask:agent-inbox; do
  old="${pair%%:*}"; new="${pair##*:}"
  for root in "$HOME/.claude/skills" "$HOME/.cursor/skills" "$HOME/.codex/skills"; do
    removed=0
    for link in "$root/$old"/*; do
      if [ -L "$link" ] && [ "$(readlink "$link")" = "$ROOT/skills/$old/$(basename "$link")" ]; then
        rm -f "$link"
        removed=1
      fi
    done
    if [ "$removed" = 1 ]; then
      rmdir "$root/$old" 2>/dev/null || true
      echo "removed $root/$old (replaced by $new)"
    fi
  done
done

# Hooks that live in their modules: each installer wires the enabled harnesses it serves and
# keeps every other hook in those harnesses' settings. registry/plugin gives sessions their
# registry presence and the session-start context.
for mod in secret-guard skill-sauce registry/plugin; do
  "$ROOT/modules/$mod/install" || echo "warning: $mod hooks not wired (see above)" >&2
done

if [ -d "$HOME/.hermes/skills" ]; then
  # Linked, not enabled: `hermes plugins enable inbox-buttons` writes Hermes config, which Cockpit owns.
  mkdir -p "$HOME/.hermes/plugins"
  ln -sfn "$ROOT/modules/inbox/hermes-plugin/inbox-buttons" "$HOME/.hermes/plugins/inbox-buttons"
  echo "plugin inbox-buttons -> $HOME/.hermes/plugins/inbox-buttons"
else
  echo "hermes skills dir missing; skipped the inbox skill and plugin"
fi

# Ensure module venvs exist (idempotent).
for mod in registry say read inbox browser gcal bookmarks chrome-bridge; do
  if [ -f "$ROOT/modules/$mod/requirements.txt" ] && [ ! -x "$ROOT/modules/$mod/.venv/bin/python" ]; then
    python3 -m venv "$ROOT/modules/$mod/.venv"
    "$ROOT/modules/$mod/.venv/bin/pip" install -r "$ROOT/modules/$mod/requirements.txt"
  fi
done

# glue-miner launchd: replace __ROOT__ with absolute repo path, then reload.
PLIST_SRC="$ROOT/modules/glue-miner/launchd/com.tjdsneto.glue-miner.plist"
PLIST_DST="$HOME/Library/LaunchAgents/com.tjdsneto.glue-miner.plist"
if [ -f "$PLIST_SRC" ]; then
  mkdir -p "$ROOT/modules/glue-miner/reports"
  mkdir -p "$(dirname "$PLIST_DST")"
  if [ -f "$PLIST_DST" ]; then
    cp -f "$PLIST_DST" "${PLIST_DST}.bak-pre-agent-tools"
    echo "backed up $PLIST_DST -> ${PLIST_DST}.bak-pre-agent-tools"
  fi
  sed "s|__ROOT__|$ROOT|g" "$PLIST_SRC" > "$PLIST_DST"
  uid="$(id -u)"
  launchctl bootout "gui/$uid/com.tjdsneto.glue-miner" 2>/dev/null || true
  launchctl bootstrap "gui/$uid" "$PLIST_DST"
  echo "reloaded com.tjdsneto.glue-miner"
fi

# Keep the origins from a previous explicit setup when refreshing the plist.
install_inbox_agent "$(installed_inbox_dns)"

BACKUP_PLIST_SRC="$ROOT/modules/inbox/launchd/com.tjdsneto.agent-inbox-backup.plist"
BACKUP_PLIST_DST="$HOME/Library/LaunchAgents/com.tjdsneto.agent-inbox-backup.plist"
if [ -f "$BACKUP_PLIST_SRC" ]; then
  mkdir -p "$(dirname "$BACKUP_PLIST_DST")"
  sed "s|__ROOT__|$ROOT|g" "$BACKUP_PLIST_SRC" > "$BACKUP_PLIST_DST"
  reload_agent com.tjdsneto.agent-inbox-backup "$BACKUP_PLIST_DST"
fi

# untitled Live-board oversight (every 5m; not a Cursor Shell loop).
UNTITLED_PLIST_SRC="$ROOT/modules/registry/launchd/com.tjdsneto.untitled-oversight.plist"
UNTITLED_PLIST_DST="$HOME/Library/LaunchAgents/com.tjdsneto.untitled-oversight.plist"
if [ -f "$UNTITLED_PLIST_SRC" ]; then
  mkdir -p "$HOME/.local/state/untitled-oversight"
  mkdir -p "$HOME/.local/share/agent-registry/untitled-oversight"
  mkdir -p "$(dirname "$UNTITLED_PLIST_DST")"
  sed -e "s|__ROOT__|$ROOT|g" -e "s|__HOME__|$HOME|g" \
      "$UNTITLED_PLIST_SRC" > "$UNTITLED_PLIST_DST"
  reload_agent com.tjdsneto.untitled-oversight "$UNTITLED_PLIST_DST"
fi

# skill-manager UI (https://agent-skills.home → :8801). Needs web/dist + out/app-data.json.
SKILL_MGR_PLIST_SRC="$ROOT/modules/skill-manager/launchd/com.tjdsneto.skill-manager.plist"
SKILL_MGR_PLIST_DST="$HOME/Library/LaunchAgents/com.tjdsneto.skill-manager.plist"
if [ -f "$SKILL_MGR_PLIST_SRC" ]; then
  mkdir -p "$ROOT/modules/skill-manager/tmp"
  mkdir -p "$(dirname "$SKILL_MGR_PLIST_DST")"
  if [ ! -f "$ROOT/modules/skill-manager/web/dist/index.html" ]; then
    echo "skill-manager: web/dist missing — run: (cd modules/skill-manager/web && npm ci && npm run build)"
  fi
  if [ ! -f "$ROOT/modules/skill-manager/out/app-data.json" ]; then
    echo "skill-manager: out/app-data.json missing — run: (cd modules/skill-manager && bash regenerate.sh)"
  fi
  sed -e "s|__ROOT__|$ROOT|g" -e "s|__HOME__|$HOME|g" \
      "$SKILL_MGR_PLIST_SRC" > "$SKILL_MGR_PLIST_DST"
  reload_agent com.tjdsneto.skill-manager "$SKILL_MGR_PLIST_DST"
fi

# skill-manager inventory refresh: WatchPaths on skill roots + 30m interval (debounced).
SKILL_MGR_REFRESH_SRC="$ROOT/modules/skill-manager/launchd/com.tjdsneto.skill-manager-refresh.plist"
SKILL_MGR_REFRESH_DST="$HOME/Library/LaunchAgents/com.tjdsneto.skill-manager-refresh.plist"
if [ -f "$SKILL_MGR_REFRESH_SRC" ]; then
  mkdir -p "$ROOT/modules/skill-manager/tmp"
  mkdir -p "$(dirname "$SKILL_MGR_REFRESH_DST")"
  chmod +x "$ROOT/modules/skill-manager/refresh.sh" 2>/dev/null || true
  sed -e "s|__ROOT__|$ROOT|g" -e "s|__HOME__|$HOME|g" \
      "$SKILL_MGR_REFRESH_SRC" > "$SKILL_MGR_REFRESH_DST"
  reload_agent com.tjdsneto.skill-manager-refresh "$SKILL_MGR_REFRESH_DST"
fi

# chrome-bridge daemon. Its data (token, extension id, journal, log) lives in the tool's home,
# not here. Loaded only once that home has an extension id: the daemon exits 2 without one,
# and launchd would keep restarting it. The id comes from loading the unpacked extension.
CB_PLIST_SRC="$ROOT/modules/chrome-bridge/launchd/com.tjdsneto.chrome-bridge.plist"
CB_PLIST_DST="$HOME/Library/LaunchAgents/com.tjdsneto.chrome-bridge.plist"
CB_HOME="${AGT_CHROME_BRIDGE_HOME:-${XDG_CONFIG_HOME:-$HOME/.config}/agent-tools/chrome-bridge}"
if [ -f "$CB_PLIST_SRC" ]; then
  if [ -s "$CB_HOME/data/extension-id" ]; then
    mkdir -p "$(dirname "$CB_PLIST_DST")"
    sed -e "s|__ROOT__|$ROOT|g" -e "s|__CHROME_BRIDGE_HOME__|$CB_HOME|g" \
        "$CB_PLIST_SRC" > "$CB_PLIST_DST"
    reload_agent com.tjdsneto.chrome-bridge "$CB_PLIST_DST"
  else
    echo "chrome-bridge: no extension id at $CB_HOME/data/extension-id; daemon not loaded"
    echo "  load $ROOT/modules/chrome-bridge/extension unpacked at chrome://extensions (Developer mode),"
    echo "  put the id it shows into that file, then re-run ./install.sh"
  fi
fi

# session-waker: if any sessions registered, start monitor via PATH shim
if command -v session-waker >/dev/null && [ -d "$HOME/.session-waker/sessions" ] \
   && [ -n "$(ls -A "$HOME/.session-waker/sessions" 2>/dev/null || true)" ]; then
  session-waker start || true
fi

echo "agent-tools install complete. Try: agt help && agent-registry --help"
