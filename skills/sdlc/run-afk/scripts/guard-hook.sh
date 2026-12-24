#!/usr/bin/env bash
# guard-hook.sh — the git hook of an unattended run-afk session. guard.py copies it into a hook
# folder, once for each client-side hook name, and points core.hooksPath at that folder through
# GIT_CONFIG_* for the session only. It changes no config file of any repository.
#
# In the guarded repository (AFK_GUARD_COMMON_DIR) it refuses:
#   reference-transaction, state prepared: each refs/heads/* and refs/tags/* that is not
#                          AFK_GUARD_REF
#   pre-push:              every push
# It fails closed there. An empty AFK_GUARD_COMMON_DIR means the guarded repository, and so does
# a common folder it cannot read.
#
# Then it passes on to the repository's own hook of the same name, with the same arguments and
# standard input. That hook sits in the effective core.hooksPath without the guard's own entry,
# else in hooks/ of the common folder. A hook that is missing or not executable is skipped, as git
# does. The guard folder is never called, so no loop is possible. Written for bash 3.2.
set -u

hook=${0##*/}
guard_dir=$(cd "$(dirname "$0")" && pwd -P) || exit 1

# Hooks that read standard input. Read it once, because the guard and the repository hook need it.
stdin=""
reads_stdin=0
case "$hook" in
  pre-push | post-rewrite | reference-transaction) reads_stdin=1 ;;
esac
stdin_ok=1
if [ "$reads_stdin" = 1 ]; then
  if stdin=$(cat && printf x); then
    stdin=${stdin%x}
  else
    stdin=""
    stdin_ok=0
  fi
fi

# Status 0 when this is the guarded repository, or when that cannot be told.
guarded() {
  local common here
  [ -n "${AFK_GUARD_COMMON_DIR:-}" ] || return 0
  common=$(git rev-parse --path-format=absolute --git-common-dir 2> /dev/null) || return 0
  here=$(cd "$common" 2> /dev/null && pwd -P) || return 0
  [ "$here" = "$AFK_GUARD_COMMON_DIR" ]
}

refuse() {
  printf 'afk guard: %s is not the branch of this session\n' "$1" >&2
  exit 1
}

if [ "$hook" = reference-transaction ] && [ "${1:-}" = prepared ] && guarded; then
  if [ "$stdin_ok" != 1 ]; then
    printf 'afk guard: cannot read the ref transaction\n' >&2
    exit 1
  fi
  while read -r _ _ ref; do
    case "$ref" in
      refs/heads/* | refs/tags/*)
        [ "$ref" = "${AFK_GUARD_REF:-}" ] || refuse "$ref"
        ;;
    esac
  done <<< "$stdin"
fi

if [ "$hook" = pre-push ] && guarded; then
  printf 'afk guard: a push is not allowed in this session\n' >&2
  exit 1
fi

# The folder of the repository's own hooks.
hooks_dir() {
  local count=${GIT_CONFIG_COUNT:-0} i key_var val_var value top common
  case "$count" in
    '' | *[!0-9]*) count=0 ;;
  esac
  # Leave the guard's own entry out of the question, wherever it sits. Another key keeps the
  # numbering, and git ignores a key it has no use for.
  i=0
  while [ "$i" -lt "$count" ]; do
    key_var=GIT_CONFIG_KEY_$i
    val_var=GIT_CONFIG_VALUE_$i
    if [ "${!key_var:-}" = core.hooksPath ] && [ "${!val_var:-}" = "$guard_dir" ]; then
      export "$key_var=afk.guard-entry"
    fi
    i=$((i + 1))
  done
  value=$(git config --path --get core.hooksPath 2> /dev/null)
  if [ -n "$value" ]; then
    case "$value" in
      /*) printf '%s\n' "$value" ;;
      *)
        top=$(git rev-parse --show-toplevel 2> /dev/null) || top=$PWD
        printf '%s\n' "$top/$value"
        ;;
    esac
  else
    common=$(git rev-parse --path-format=absolute --git-common-dir 2> /dev/null) || return 1
    printf '%s\n' "$common/hooks"
  fi
}

dir=$(hooks_dir) || exit 0
target=$dir/$hook
[ -f "$target" ] && [ -x "$target" ] || exit 0
here=$(cd "$dir" 2> /dev/null && pwd -P) || exit 0
[ "$here" != "$guard_dir" ] || exit 0

if [ "$reads_stdin" = 1 ]; then
  printf '%s' "$stdin" | "$target" "$@"
  exit $?
fi
exec "$target" "$@"
