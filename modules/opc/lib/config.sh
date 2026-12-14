#!/usr/bin/env bash
# opc's config: one small TOML file in a home folder outside the repo.
#
#   home   $AGT_OPC_HOME, default ${XDG_CONFIG_HOME:-$HOME/.config}/agent-tools/opc
#   file   <home>/config.toml
#   keys   account = "<account url>"   which 1Password account opc targets; absent or
#                                      empty means op's own default account
#          op_shim = true | false      install.sh links the `op` shim only when true
#
# A missing home or file is not an error: both keys have defaults. Read in bash, not
# with a TOML library, because opc runs on every 1Password read an agent makes and must
# stay fast and dependency-free. The reader takes top-level `key = value` lines whose
# value is a "basic" or 'literal' string without escapes, or a bare word (true/false).
# Comments and blank lines are skipped; the first [table] header ends the top level.

opc_home() {
  printf '%s\n' "${AGT_OPC_HOME:-${XDG_CONFIG_HOME:-${HOME:-}/.config}/agent-tools/opc}"
}

opc_config_file() {
  printf '%s/config.toml\n' "$(opc_home)"
}

# opc_config_get <key> [<file>] — print the value, or return 1 when the key is absent.
opc_config_get() {
  local key="$1" file="${2:-}" line k v
  local kv_re='^[[:space:]]*([A-Za-z0-9_-]+)[[:space:]]*=[[:space:]]*(.*)$'
  local table_re='^[[:space:]]*\['
  [ -n "$file" ] || file="$(opc_config_file)"
  [ -r "$file" ] || return 1
  while IFS= read -r line || [ -n "$line" ]; do
    if [[ "$line" =~ $table_re ]]; then return 1; fi
    [[ "$line" =~ $kv_re ]] || continue
    k="${BASH_REMATCH[1]}"
    v="${BASH_REMATCH[2]}"
    [ "$k" = "$key" ] || continue
    case "$v" in
      \"*) v="${v#\"}"; v="${v%%\"*}" ;;
      \'*) v="${v#\'}"; v="${v%%\'*}" ;;
      *)   v="${v%%#*}"; v="${v%"${v##*[![:space:]]}"}" ;;
    esac
    printf '%s\n' "$v"
    return 0
  done < "$file"
  return 1
}
