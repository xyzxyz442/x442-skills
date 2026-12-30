#!/usr/bin/env bash
# verify-graph-hooks.selftest.sh — the post-commit reachability check compares where the hook is
# with where git looks, however core.hooksPath spells that place.
#
# Offline and LLM-free. Each case runs verify-graph-hooks.sh in a scratch git repo that holds a
# managed post-commit hook, sets core.hooksPath one way, and asserts whether the verifier says git
# never runs the hook. `install:dev` writes an absolute core.hooksPath, so the absolute spellings
# are the common case, not an edge case.
#
# Usage: bash verify-graph-hooks.selftest.sh     exits non-zero on any failed assertion
set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
VERIFY="$HERE/verify-graph-hooks.sh"

PASS=0
FAIL=0
chk() { # description expected actual
  if [ "$2" = "$3" ]; then
    PASS=$((PASS + 1))
    printf '  ok   %s\n' "$1"
  else
    FAIL=$((FAIL + 1))
    printf '  FAIL %s\n       expected: %s\n       actual:   %s\n' "$1" "$2" "$3"
  fi
}

# A caller can put a git config in the environment (`GIT_CONFIG_COUNT`, `GIT_CONFIG_KEY_n` and
# `GIT_CONFIG_VALUE_n`), as `run-afk` does for `verify`. Such an entry would override the
# core.hooksPath of the scratch repos, so clear them before any repo exists.
for _v in $(compgen -v | grep -E '^GIT_CONFIG_(COUNT|KEY_|VALUE_)' || true); do unset "$_v"; done

SCRATCH="$(mktemp -d)"
# The verifier reads the user's own config for predecessor hooks; keep it off the real one.
export GRAPH_HOOKS_USER_DIR="$SCRATCH/user"
mkdir -p "$GRAPH_HOOKS_USER_DIR"

# new_repo DIR HOOK_DIR: a git repo with a managed post-commit hook in HOOK_DIR (repo-relative).
new_repo() {
  git init -q "$1"
  mkdir -p "$1/$2"
  printf '#!/bin/sh\n# graph-hooks-managed\n' > "$1/$2/post-commit"
  chmod +x "$1/$2/post-commit"
}

# unreached DIR: "warn" when the verifier reports the hook as never run, else "none".
# Capture first: a scratch repo fails other checks, so the verifier exits non-zero, and under
# pipefail a `verify | grep` pipeline would read as no match whatever grep found.
unreached() {
  local out
  out="$(bash "$VERIFY" "$1" 2>&1)"
  if printf '%s\n' "$out" | grep -F 'git never runs it' > /dev/null; then
    echo warn
  else
    echo none
  fi
}

R="$SCRATCH/rel"
new_repo "$R" .husky
git -C "$R" config core.hooksPath .husky
chk "relative .husky, hook in .husky: reached" none "$(unreached "$R")"

R="$SCRATCH/abs"
new_repo "$R" .husky
git -C "$R" config core.hooksPath "$(cd "$R" && pwd -P)/.husky"
chk "absolute .husky, hook in .husky: reached" none "$(unreached "$R")"

R="$SCRATCH/abs-underscore"
new_repo "$R" .husky
git -C "$R" config core.hooksPath "$(cd "$R" && pwd -P)/.husky/_"
chk "absolute .husky/_, hook in .husky: reached" none "$(unreached "$R")"

R="$SCRATCH/dark"
new_repo "$R" .git/hooks
git -C "$R" config core.hooksPath "$(cd "$R" && pwd -P)/.husky"
chk "absolute .husky, hook only in .git/hooks: never run" warn "$(unreached "$R")"

# An ignore file that no pipe can hold: `tr | grep -q` loses the match under pipefail, because grep
# exits at the match and tr gets SIGPIPE.
R="$SCRATCH/large-ignore"
new_repo "$R" .husky
mkdir -p "$R/Assets" "$R/ProjectSettings"
printf 'm_EditorVersion: 6000.0.1f1\n' > "$R/ProjectSettings/ProjectVersion.txt"
FILLER="$(awk 'BEGIN { for (i = 0; i < 24000; i++) print "filler-entry/" }')"
printf '%s\n' .code-review-graph/ graphify-out/ "$FILLER" > "$R/.gitignore"
printf '%s\n' Library/ "$FILLER" > "$R/.graphifyignore"
OUT="$(bash "$VERIFY" "$R" 2>&1)"
chk "both graph folders are found in a large .gitignore" 2 "$(grep -c '\.gitignore excludes' <<< "$OUT")"
chk "Library/ is found in a large graph ignore file" 1 "$(grep -c "graphifyignore excludes Unity's" <<< "$OUT")"

printf '\n%d passed, %d failed\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
