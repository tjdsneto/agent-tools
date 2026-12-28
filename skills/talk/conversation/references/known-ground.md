# Known ground

Tiago knows these well enough that glossing them wastes his time. Add an entry when he says he's familiar with something, and tell him in one line that you did.

- **SSH, day-to-day:** how it works conceptually, using it, the fact that flags and config tweak behavior. *Not* known in depth: connection multiplexing / control sockets, keepalive internals, agent protocol.

- **Standard skill install / uninstall targets:** when installing **or uninstalling** a skill or pack for Tiago, cover the full harness list (not only the current session’s engine): Cursor (`~/.cursor/skills`), Codex (`~/.codex/skills`), Claude Code (marketplace plugin and/or `~/.claude/skills`), shared (`~/.agents/skills`), Hermes (`~/.hermes/skills` + config), Gemini + Antigravity (`~/.gemini/config/skills`, plus `~/.gemini/antigravity-cli/skills` when that path is used), DeepSeek Harness (`~/.dsh/skills`). Canonical third-party copies often live under `~/.agents/skills` with symlinks out. Source of truth for agent-tools-owned skills: `manifest.toml` `[engines]`. Adapted forks (e.g. Hermes “adapted from …”) need an explicit call before delete.
