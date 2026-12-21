#!/usr/bin/env bash
# op_real_path — absolute path of the GENUINE 1Password CLI, never the `op` shim.
#
# Both sides of the shim arrangement need this, and they must agree:
#   • bin/op  — to fall through for everything it doesn't proxy.
#   • bin/opc — so the command it types into tmux can never resolve to bin/op, whose
#               entire job is to call opc. That would be an unbounded loop, and it is
#               a live risk rather than a theoretical one: the tmux session inherits
#               the same PATH, which puts the shim's bin dir *ahead* of the real CLI.
#
# Resolution is "PATH lookup, minus our own directory", so it keeps working if op
# moves (Homebrew prefix change, an /usr/local install, a version manager).
#
# The shim usually reaches PATH as a symlink (install.sh links ~/.local/bin/op to
# modules/opc/bin/op), so the PATH entry is NOT our own directory. The -ef test below
# is what skips it: it compares the files a name resolves to, not the names.
#
# Usage:  op_real_path "<dir holding the shim>"   → prints the path, or returns 1.

op_real_path() {
  local self_dir="${1:-}" d cand

  local oldifs="$IFS"
  IFS=:
  # Intentional word splitting on PATH.
  set -- $PATH
  IFS="$oldifs"

  for d in "$@"; do
    [ -n "$d" ] || continue
    if [ "$d" = "$self_dir" ]; then continue; fi
    cand="$d/op"
    [ -x "$cand" ] || continue
    # A symlink pointing back at our own shim would restart the loop we're
    # trying to prevent, so -ef (same inode) rather than a name comparison.
    if [ -n "$self_dir" ] && [ -e "$self_dir/op" ] && [ "$cand" -ef "$self_dir/op" ]; then
      continue
    fi
    printf '%s\n' "$cand"
    return 0
  done

  # PATH didn't have it (a cron/launchd shell with a minimal PATH, say). Then the
  # usual install locations, or the colon-separated OP_REAL_FALLBACK when it is set
  # (set and empty means none: the tests use that so no real CLI is ever reachable).
  IFS=:
  set -- ${OP_REAL_FALLBACK-/opt/homebrew/bin/op:/usr/local/bin/op}
  IFS="$oldifs"
  for cand in "$@"; do
    [ -n "$cand" ] || continue
    if [ -x "$cand" ]; then printf '%s\n' "$cand"; return 0; fi
  done

  return 1
}
