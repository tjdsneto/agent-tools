#!/usr/bin/env bash
# opc, the op shim and the install link function, against a fake 1Password CLI.
#
# The real CLI is never reachable: every command runs under `env -i` with PATH set to
# temp dirs plus /usr/bin:/bin, tmux is linked into a temp dir on its own (its Homebrew
# dir also holds the real op), and OP_REAL_FALLBACK is empty so op_real_path has no
# install locations to fall back on. The tmux server lives under its own socket dir,
# so a running opc session on this machine is never touched.
#
# Run: bash modules/opc/tests/test_opc.sh
set -Eeuo pipefail
MOD="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
ROOT="$(cd "$MOD/../.." && pwd -P)"

TMUX_BIN="$(command -v tmux || true)"
if [ -z "$TMUX_BIN" ]; then
  echo "SKIP test_opc: tmux not installed"
  exit 0
fi

T="$(mktemp -d)"
# The tmux pane starts in the first caller's directory; keep anything it writes here.
cd "$T"
# tmux puts its socket at $TMUX_TMPDIR/tmux-<uid>/default, and a socket path must stay
# under ~104 bytes, so this one lives in /tmp rather than a long $TMPDIR.
SOCK_DIR="$(mktemp -d /tmp/opct.XXXXXX)"
SOCK="$SOCK_DIR/tmux-$(id -u)/default"
SESSION="opc-test-$$"
cleanup() {
  "$TMUX_BIN" -S "$SOCK" kill-session -t "$SESSION" 2>/dev/null || true
  "$TMUX_BIN" -S "$SOCK" kill-server 2>/dev/null || true
  rm -rf "$T" "$SOCK_DIR"
}
trap cleanup EXIT

# fd 3 is the original stdout, so a FAIL is seen even from a call whose output is
# redirected or captured.
exec 3>&1
fail() { echo "FAIL $*" >&3; exit 1; }
# An unchecked command that fails ends the run under set -e; say where. Silent inside
# the set +e stretches that expect a failure.
trap 'rc=$?; [[ $- == *e* ]] && echo "FAIL line $LINENO: a command exited $rc" >&3' ERR

mkdir -p "$T/home" "$T/tmp" "$T/bin" "$T/fake" "$T/tools" "$T/links"
ln -s "$TMUX_BIN" "$T/tools/tmux"

# The fake real CLI: prints each argument in brackets, writes stderr:<msg> args to
# stderr, exits N for a fail:<N> arg, and records how it was reached. Behaviour rides
# the arguments because the tmux pane does not inherit the caller's environment.
cat > "$T/fake/op" <<'EOF'
#!/bin/bash
here="$(cd "$(dirname "$0")" && pwd)"
printf 'tmux=%s shim_off=%s args=%s\n' "${TMUX:+yes}" "${OP_SHIM_OFF:-}" "$*" >> "$here/calls.log"
code=0
for a in "$@"; do
  case "$a" in
    fail:*) code="${a#fail:}" ;;
    stderr:*) printf '%s\n' "${a#stderr:}" >&2 ;;
    nest:*) op read "${a#nest:}" ;;   # a child process calling op, as under `op run`
  esac
  printf '[%s]' "$a"
done
printf '\n'
exit "$code"
EOF
chmod +x "$T/fake/op"
CALLS="$T/fake/calls.log"

# As install.sh links them: opc through shims/opc, op straight to the module's shim
# (through a relative link and an absolute one, to walk a symlink chain).
ln -s "$ROOT/shims/opc" "$T/bin/opc"
ln -s "$MOD/bin/op" "$T/links/op"
ln -s ../links/op "$T/bin/op"

PATH_ONLY="$T/bin:$T/fake:$T/tools:/usr/bin:/bin"
SHIM_LOG="$T/state/op-shim.log"
BASE_ENV=(
  HOME="$T/home" PATH="$PATH_ONLY" TMPDIR="$T/tmp" TMUX_TMPDIR="$SOCK_DIR"
  OPC_TMUX="$SESSION" SHELL=/bin/bash BASH_SILENCE_DEPRECATION_WARNING=1 TERM=xterm
  OP_SHIM_LOG="$SHIM_LOG" OP_REAL_FALLBACK=
)
# run <command…> — under the test env, capped at 30s. Some regressions (a shim that
# finds itself as the real op, stderr folded into stdout) hang on a fifo forever
# rather than fail, so a hang has to count as a failure.
run() {
  env -i "${BASE_ENV[@]}" "$@" &
  local pid=$! i=0
  while kill -0 "$pid" 2>/dev/null; do
    if [ "$i" -ge 300 ]; then
      pkill -TERM -P "$pid" 2>/dev/null || true
      kill -TERM "$pid" 2>/dev/null || true
      wait "$pid" 2>/dev/null || true
      fail "timed out after 30s: $*"
    fi
    i=$((i + 1))
    sleep 0.1
  done
  local rc=0
  wait "$pid" || rc=$?
  return "$rc"
}

# Never reach the real CLI: under this PATH, `op` is the shim and the fake comes next.
[ "$(run /bin/sh -c 'command -v op')" = "$T/bin/op" ] || fail "test PATH: op is not the shim"
if run /bin/sh -c 'ls "$TMUX_TMPDIR"/tmux-*/default' >/dev/null 2>&1; then
  fail "test tmux socket dir already has a server"
fi

OHOME="$T/ohome"
mkdir -p "$OHOME"
cat > "$OHOME/config.toml" <<'EOF'
# opc test config
account = "acct.example.com"   # inline comment
op_shim = false
EOF

expect_file() {  # expect_file <what> <file> <printf format> [args...]
  local what="$1" file="$2"; shift 2
  # shellcheck disable=SC2059
  printf "$@" > "$T/expected"
  cmp -s "$T/expected" "$file" || {
    echo "--- expected"; cat -vet "$T/expected"; echo "--- got"; cat -vet "$file"
    fail "$what"
  }
}

# ─── config reader ───────────────────────────────────────────────────────────

(
  export HOME="$T/home"
  . "$MOD/lib/config.sh"
  f="$T/parse.toml"
  cat > "$f" <<'EOF'
# comment = "no"
  account='lit.example.com'  # trailing
op_shim = true   # on
empty = ""

[later]
late = "table keys are not top-level"
EOF
  [ "$(opc_config_get account "$f")" = "lit.example.com" ] || fail "parse literal string"
  [ "$(opc_config_get op_shim "$f")" = "true" ] || fail "parse bare word with comment"
  [ "$(opc_config_get empty "$f")" = "" ] || fail "parse empty string"
  if opc_config_get late "$f" >/dev/null; then fail "parse read a key from a table"; fi
  if opc_config_get comment "$f" >/dev/null; then fail "parse read a commented key"; fi
  if opc_config_get account "$T/no-such.toml" >/dev/null; then fail "parse missing file"; fi
  [ "$(AGT_OPC_HOME=/x/y opc_home)" = "/x/y" ] || fail "opc_home from AGT_OPC_HOME"
  [ "$(AGT_OPC_HOME= XDG_CONFIG_HOME=/c opc_home)" = "/c/agent-tools/opc" ] || fail "opc_home from XDG"
  [ "$(unset AGT_OPC_HOME XDG_CONFIG_HOME; HOME=/h opc_home)" = "/h/.config/agent-tools/opc" ] || fail "opc_home from HOME"
)

# ─── op_real_path ────────────────────────────────────────────────────────────

(
  . "$MOD/lib/op-real.sh"
  # Without the -ef test the link would win: it comes first on this PATH.
  [ "$(PATH="$T/bin:$T/fake:/usr/bin:/bin" command -v op)" = "$T/bin/op" ] || fail "real_path setup"
  got="$(PATH="$T/bin:$T/fake:/usr/bin:/bin" op_real_path "$MOD/bin")"
  [ "$got" = "$T/fake/op" ] || fail "op_real_path took the symlinked shim: $got"
)

# ─── opc ─────────────────────────────────────────────────────────────────────

out="$(run AGT_OPC_HOME="$T/nohome" opc status)"
[[ "$out" == *"no session yet"* ]] || fail "status before session: $out"
[[ "$out" == *"no config at $T/nohome/config.toml (AGT_OPC_HOME moves it)"* ]] || fail "status names a missing config: $out"

# Arguments pass through byte-exact, trailing newline included. No config: no account.
run AGT_OPC_HOME="$T/nohome" opc read 'a b' '' 'q"uote' "it's" '$HOME' '*' '!x' \
  "$(printf 'tab\tx')" 'é' 'back\slash' > "$T/out"
expect_file "args byte-exact" "$T/out" '[read][a b][][q"uote][it'"'"'s][$HOME][*][!x][tab\tx][é][back\\slash]\n'
tail -n 1 "$CALLS" | grep -q '^tmux=yes shim_off=1 ' || fail "opc did not run op in its tmux pane: $(tail -n 1 "$CALLS")"

# Exit code propagates.
set +e
run AGT_OPC_HOME="$T/nohome" opc read fail:3 > /dev/null
code=$?
set -e
[ "$code" -eq 3 ] || fail "exit code: $code"

# stdout and stderr stay separate.
run AGT_OPC_HOME="$T/nohome" opc read stderr:oops > "$T/out" 2> "$T/err"
expect_file "stdout without stderr" "$T/out" '[read][stderr:oops]\n'
grep -qx 'oops' "$T/err" || fail "stderr: $(cat "$T/err")"

# The config's account is injected.
run AGT_OPC_HOME="$OHOME" opc read x > "$T/out"
expect_file "config account" "$T/out" '[--account][acct.example.com][read][x]\n'

# Default home: $XDG_CONFIG_HOME/agent-tools/opc, then ~/.config/agent-tools/opc.
mkdir -p "$T/xdg/agent-tools/opc" "$T/home/.config/agent-tools/opc"
echo 'account = "xdg.example.com"' > "$T/xdg/agent-tools/opc/config.toml"
echo "account = 'home.example.com'" > "$T/home/.config/agent-tools/opc/config.toml"
run XDG_CONFIG_HOME="$T/xdg" opc read x > "$T/out"
expect_file "XDG default home" "$T/out" '[--account][xdg.example.com][read][x]\n'
run opc read x > "$T/out"
expect_file "HOME default home" "$T/out" '[--account][home.example.com][read][x]\n'

# OPC_ACCOUNT: empty forces none, a value beats the config.
run AGT_OPC_HOME="$OHOME" OPC_ACCOUNT= opc read x > "$T/out"
expect_file "OPC_ACCOUNT empty" "$T/out" '[read][x]\n'
run AGT_OPC_HOME="$OHOME" OPC_ACCOUNT=env.example.com opc read x > "$T/out"
expect_file "OPC_ACCOUNT value" "$T/out" '[--account][env.example.com][read][x]\n'

# A caller's own --account wins and is not duplicated.
run AGT_OPC_HOME="$OHOME" opc --account caller.example.com read x > "$T/out"
expect_file "caller --account" "$T/out" '[--account][caller.example.com][read][x]\n'
run AGT_OPC_HOME="$OHOME" opc read --account=caller.example.com x > "$T/out"
expect_file "caller --account=" "$T/out" '[read][--account=caller.example.com][x]\n'

# status with a session and a config; agt opc and a direct link to bin/opc agree.
out="$(run AGT_OPC_HOME="$OHOME" opc status)"
[[ "$out" == *"session '$SESSION' up (account acct.example.com)"* ]] || fail "status: $out"
[[ "$out" == *"opc: config $OHOME/config.toml"* ]] || fail "status config line: $out"
[ "$(run AGT_OPC_HOME="$OHOME" "$ROOT/agt/agt" opc status)" = "$out" ] || fail "agt opc status differs"
ln -s "$MOD/bin/opc" "$T/links/opc-direct"
[ "$(run AGT_OPC_HOME="$OHOME" "$T/links/opc-direct" status)" = "$out" ] || fail "linked bin/opc status differs"

# Overlapping calls queue on the lock and each gets its own output.
for i in 1 2 3 4; do
  run AGT_OPC_HOME="$T/nohome" opc read "par$i" > "$T/par$i" &
done
wait
for i in 1 2 3 4; do expect_file "parallel call $i" "$T/par$i" '[read][par%s]\n' "$i"; done

# A leftover job in the pane is interrupted, and the next call still runs.
"$TMUX_BIN" -S "$SOCK" send-keys -t "$SESSION" "sleep 300" Enter
pane_pid="$("$TMUX_BIN" -S "$SOCK" display-message -p -t "$SESSION" '#{pane_pid}')"
busy=0
for _ in $(seq 1 50); do   # wait until sleep holds the pane's foreground
  read -r pg fg < <(ps -o pgid=,tpgid= -p "$pane_pid")
  if [ "$fg" != "$pg" ]; then busy=1; break; fi
  sleep 0.1
done
[ "$busy" -eq 1 ] || fail "test setup: the pane never went busy"
run AGT_OPC_HOME="$T/nohome" opc read after-busy > "$T/out" 2> "$T/err"
expect_file "call after a busy pane" "$T/out" '[read][after-busy]\n'
grep -q 'pane busy with a leftover call' "$T/err" || fail "busy pane not reported: $(cat "$T/err")"

# reset kills the session; the next call brings it back.
out="$(run opc reset)"
[[ "$out" == *"session '$SESSION' killed"* ]] || fail "reset: $out"
out="$(run AGT_OPC_HOME="$T/nohome" opc status)"
[[ "$out" == *"no session yet"* ]] || fail "status after reset: $out"

# ─── the op shim ─────────────────────────────────────────────────────────────

# A piped read is proxied through opc, with no account forced even though the config
# names one: op's own default has to win when the shim stands in for op.
run AGT_OPC_HOME="$OHOME" op read x > "$T/out"
expect_file "shim proxied read" "$T/out" '[read][x]\n'
tail -n 1 "$CALLS" | grep -q '^tmux=yes shim_off=1 args=read x$' || fail "shim read not via opc: $(tail -n 1 "$CALLS")"
tail -n 1 "$SHIM_LOG" | grep -Eq ' proxy +read +caller=.* target=x$' || fail "shim log proxy: $(tail -n 1 "$SHIM_LOG")"

# A write goes straight to the real CLI.
run AGT_OPC_HOME="$OHOME" op item create foo > "$T/out"
expect_file "shim write passthrough" "$T/out" '[item][create][foo]\n'
tail -n 1 "$CALLS" | grep -q '^tmux= shim_off= args=item create foo$' || fail "shim write was proxied: $(tail -n 1 "$CALLS")"
tail -n 1 "$SHIM_LOG" | grep -Eq ' direct +item create +caller=.* reason=not-a-read$' || fail "shim log write: $(tail -n 1 "$SHIM_LOG")"

# Exit codes come back through the shim on both paths.
set +e
run op read fail:4 > /dev/null; c1=$?
run op item create fail:5 > /dev/null; c2=$?
set -e
[ "$c1" -eq 4 ] && [ "$c2" -eq 5 ] || fail "shim exit codes: $c1 $c2"

# Guards that send a read straight to the real CLI.
run OP_SHIM_OFF=1 op read x > /dev/null
tail -n 1 "$SHIM_LOG" | grep -q 'reason=shim-off$' || fail "shim-off: $(tail -n 1 "$SHIM_LOG")"
run OP_SHIM_DEPTH=1 op read x > /dev/null
tail -n 1 "$SHIM_LOG" | grep -q 'reason=shim-depth$' || fail "shim-depth: $(tail -n 1 "$SHIM_LOG")"
run op item get x --help > /dev/null
tail -n 1 "$SHIM_LOG" | grep -q 'reason=help-or-version$' || fail "help: $(tail -n 1 "$SHIM_LOG")"

# stdout, not stdin, decides: a terminal on stdout stays direct, a terminal on stdin
# with stdout piped is proxied.
if command -v script >/dev/null 2>&1; then
  run script -q /dev/null op read x < /dev/null > /dev/null 2>&1
  tail -n 1 "$SHIM_LOG" | grep -q 'reason=tty-stdout$' || fail "tty stdout: $(tail -n 1 "$SHIM_LOG")"
  run script -q /dev/null /bin/sh -c 'op read y | cat' < /dev/null > /dev/null 2>&1
  tail -n 1 "$SHIM_LOG" | grep -Eq ' proxy +read .* target=y$' || fail "tty stdin, piped stdout: $(tail -n 1 "$SHIM_LOG")"
else
  echo "note: script(1) missing; skipped the tty cases"
fi

# Two shims on one PATH: another one after ours passes through to the first op it
# finds, which is ours again. The pid brake stops the ping-pong.
mkdir -p "$T/other"
cat > "$T/other/op" <<'EOF'
#!/bin/bash
here="$(cd "$(dirname "$0")" && pwd)"
IFS=:
for d in $PATH; do
  [ "$d" = "$here" ] && continue
  [ -x "$d/op" ] && exec "$d/op" "$@"
done
exit 127
EOF
chmod +x "$T/other/op"
set +e
err="$(run PATH="$T/bin:$T/other:$T/fake:$T/tools:/usr/bin:/bin" op item create x 2>&1 >/dev/null)"
code=$?
set -e
[ "$code" -eq 126 ] || fail "two shims: exit $code ($err)"
[[ "$err" == *"$T/other/op leads back to this shim"* ]] || fail "two shims message: $err"

# A nested op call from a child of the real CLI is not taken for that loop.
run op item create nest:y > "$T/out"
expect_file "nested op call" "$T/out" '[item][create][read][y]\n[nest:y]\n'

# With no real CLI on PATH and no fallback, the shim says so instead of looping.
set +e
err="$(run PATH="$T/bin:$T/tools:/usr/bin:/bin" op read x 2>&1 >/dev/null)"
code=$?
set -e
[ "$code" -eq 127 ] || fail "shim with no real op: exit $code"
[[ "$err" == *"cannot locate the real 1Password CLI"* ]] || fail "shim with no real op: $err"

# opc log reads the shim log.
out="$(run opc log 1)"
[ "$out" = "$(tail -n 1 "$SHIM_LOG")" ] || fail "opc log: $out"
[ "$(run opc log path)" = "$SHIM_LOG" ] || fail "opc log path"

# ─── install link function ───────────────────────────────────────────────────

(
  . "$MOD/lib/install-shim.sh"
  export HOME="$T/home" AGENT_TOOLS_BIN_DIR="$T/ibin" AGT_OPC_HOME="$T/ihome"
  dst="$T/ibin/op"

  out="$(opc_install_shim "$ROOT")"
  [ ! -e "$dst" ] && [ ! -L "$dst" ] || fail "install: linked with no config"
  [[ "$out" == *"op shim off"* ]] || fail "install no config note: $out"

  mkdir -p "$T/ihome"
  echo 'op_shim = true' > "$T/ihome/config.toml"
  out="$(opc_install_shim "$ROOT")"
  [ "$(readlink "$dst")" = "$ROOT/modules/opc/bin/op" ] || fail "install on: $(readlink "$dst" || true)"
  out="$(opc_install_shim "$ROOT")"
  [ "$(readlink "$dst")" = "$ROOT/modules/opc/bin/op" ] || fail "install on twice"

  echo 'op_shim = false' > "$T/ihome/config.toml"
  out="$(opc_install_shim "$ROOT")"
  [ ! -e "$dst" ] && [ ! -L "$dst" ] || fail "install off: link left"
  [[ "$out" == "removed $dst"* ]] || fail "install off note: $out"

  # Someone else's op (here a regular file) is left alone, on or off.
  printf 'not ours\n' > "$dst"
  for v in true false; do
    echo "op_shim = $v" > "$T/ihome/config.toml"
    out="$(opc_install_shim "$ROOT")"
    [ "$(cat "$dst")" = "not ours" ] && [ ! -L "$dst" ] || fail "install $v replaced a foreign file"
    [[ "$out" == *"left $dst alone"* ]] || fail "install $v foreign note: $out"
  done
  rm -f "$dst"
  ln -s /somewhere/else/op "$dst"
  echo 'op_shim = false' > "$T/ihome/config.toml"
  opc_install_shim "$ROOT" > /dev/null
  [ "$(readlink "$dst")" = "/somewhere/else/op" ] || fail "install off removed a foreign link"

  # An explicit bin dir beats AGENT_TOOLS_BIN_DIR, as install.sh passes its own.
  echo 'op_shim = true' > "$T/ihome/config.toml"
  opc_install_shim "$ROOT" "$T/ibin2" > /dev/null
  [ "$(readlink "$T/ibin2/op")" = "$ROOT/modules/opc/bin/op" ] || fail "install explicit bin dir"
)

echo "OK test_opc"
