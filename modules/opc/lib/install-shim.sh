#!/usr/bin/env bash
# opc_install_shim <repo root> [<bin dir>] — link, remove or leave <bin dir>/op.
#
# The `op` shim stands in for the real 1Password CLI for everything that resolves `op`
# by name, so it is opt-in: linked only while opc's config.toml says `op_shim = true`.
#
#   op_shim = true    link <bin dir>/op -> modules/opc/bin/op
#   false or absent   remove <bin dir>/op, but only when it is a link into this repo
#   either way        any other <bin dir>/op (the real CLI installed there, someone
#                     else's wrapper) is left alone, with a one-line note
#
# <bin dir> defaults to $AGENT_TOOLS_BIN_DIR, then ~/.local/bin, as in install.sh.
# install.sh sources this file; tests/test_opc.sh calls the function on temp dirs.

opc_install_shim() {
  local root="$1"
  local bin_dir="${2:-${AGENT_TOOLS_BIN_DIR:-$HOME/.local/bin}}"
  local src="$root/modules/opc/bin/op" dst="$bin_dir/op" conf want ours=0

  . "$root/modules/opc/lib/config.sh"
  conf="$(opc_config_file)"
  want="$(opc_config_get op_shim "$conf" 2>/dev/null)" || want=""
  case "$want" in
    true|false|"") ;;
    *) echo "opc: op_shim = $want in $conf is neither true nor false; treating it as false"
       want=false ;;
  esac

  if [ -L "$dst" ]; then
    case "$(readlink "$dst")" in "$root"/*) ours=1 ;; esac
  fi

  if [ "$want" = true ]; then
    if { [ -e "$dst" ] || [ -L "$dst" ]; } && [ "$ours" -ne 1 ]; then
      echo "opc: left $dst alone (not a link into agent-tools); the op shim is not installed"
      return 0
    fi
    mkdir -p "$bin_dir"
    ln -sfn "$src" "$dst"
    echo "linked $dst -> $src"
  elif [ "$ours" -eq 1 ]; then
    rm -f "$dst"
    echo "removed $dst (op_shim is off in $conf)"
  elif [ -e "$dst" ] || [ -L "$dst" ]; then
    echo "opc: left $dst alone (not a link into agent-tools)"
  else
    echo "opc: op shim off (op_shim = true in $conf turns it on)"
  fi
  return 0
}
