#!/usr/bin/env bash
# husky.selftest.sh — behaviour of assets/husky.sh's pre-commit and commit-msg extension points.
#
# Offline and LLM-free. Each case is a fresh git repository with the asset copied to
# scripts/husky.sh and no package.json, so the lint-staged step reports itself skipped and needs
# no node. What the cases pin down: a repo-owned scripts/husky-pre-commit.local.sh runs before
# lint-staged, a non-zero exit stops the commit, a missing file is skipped silently, and a file
# that is not executable is skipped with a warning. verify-project-tooling.sh reports the hook as a
# pass or a warning, never as a failure. scripts/husky-commit-msg.local.sh gets the same treatment
# before commitlint, and receives the message file.
#
# Usage: bash husky.selftest.sh     exits non-zero on any failed assertion
set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
HUSKY="$HERE/../assets/husky.sh"
VERIFY="$HERE/verify-project-tooling.sh"
LOCAL_HOOK="scripts/husky-pre-commit.local.sh"
LOCAL_MSG_HOOK="scripts/husky-commit-msg.local.sh"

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

SCRATCH="$(mktemp -d)"
# Case directories are left for the OS to clear: they hold files the cases wrote (ADR 0028).

new_case() { # [local-hook-body] [mode] -> prints a fresh repo dir
  local d
  d="$(mktemp -d "$SCRATCH/case.XXXXXX")"
  git -C "$d" init -q
  mkdir -p "$d/scripts"
  cp "$HUSKY" "$d/scripts/husky.sh"
  chmod +x "$d/scripts/husky.sh"
  if [ -n "${1:-}" ]; then
    printf '#!/bin/sh\n%s\n' "$1" > "$d/$LOCAL_HOOK"
    chmod "${2:-755}" "$d/$LOCAL_HOOK"
  fi
  printf '%s\n' "$d"
}

run_pre_commit() { # dir -> sets OUT and RC
  OUT="$(cd "$1" && scripts/husky.sh pre-commit 2>&1)"
  RC=$?
}

verify_level() { # dir id -> level of that finding, or "absent"
  (cd "$1" && bash "$VERIFY" --json 2> /dev/null) | python3 -c '
import json, sys
want = sys.argv[1]
doc = json.load(sys.stdin)
levels = [f["level"] for f in doc.get("findings", []) if f.get("id") == want]
print(levels[0] if levels else "absent")' "$2"
}

# A case match, not `printf | grep -q`: under pipefail a grep that exits early can SIGPIPE the
# printf and turn a match into a false negative.
out_has() { # text
  case "$OUT" in
    *"$1"*) return 0 ;;
  esac
  return 1
}

line_of() { # pattern -> the first matching line number in OUT, or none
  local n
  n="$(printf '%s\n' "$OUT" | grep -n -- "$1" | head -1 | cut -d: -f1)"
  printf '%s\n' "${n:-none}"
}

echo "a local pre-commit hook that passes"
D="$(new_case 'touch ran.marker')"
run_pre_commit "$D"
chk "pre-commit exits 0" 0 "$RC"
chk "the local hook ran" yes "$([ -f "$D/ran.marker" ] && echo yes || echo no)"
chk "the local hook runs before lint-staged" yes \
  "$([ "$(line_of "$LOCAL_HOOK")" != none ] && [ "$(line_of "$LOCAL_HOOK")" -lt "$(line_of lint-staged)" ] && echo yes || echo no)"

echo "a local pre-commit hook that fails"
D="$(new_case 'exit 3')"
run_pre_commit "$D"
chk "pre-commit fails" yes "$([ "$RC" -ne 0 ] && echo yes || echo no)"
chk "lint-staged is not reached" none "$(line_of lint-staged)"

echo "a local pre-commit hook that is not executable"
D="$(new_case 'touch ran.marker' 644)"
run_pre_commit "$D"
chk "pre-commit exits 0" 0 "$RC"
chk "the hook does not run" no "$([ -f "$D/ran.marker" ] && echo yes || echo no)"
chk "a warning names the file" yes \
  "$(out_has "WARNING: $LOCAL_HOOK is not executable" && echo yes || echo no)"

echo "no local pre-commit hook"
D="$(new_case)"
run_pre_commit "$D"
chk "pre-commit exits 0" 0 "$RC"
chk "nothing mentions the local hook" none "$(line_of "$LOCAL_HOOK")"

echo "verify-project-tooling reports the local hook, never as a failure"
chk "an executable local hook passes" pass "$(verify_level "$(new_case 'exit 0')" husky.local_pre_commit)"
chk "a local hook that is not executable warns" warn "$(verify_level "$(new_case 'exit 0' 644)" husky.local_pre_commit)"
chk "no local hook reports nothing" absent "$(verify_level "$(new_case)" husky.local_pre_commit)"

new_msg_case() { # local-hook-body [mode] -> prints a fresh repo dir with a commit-msg hook
  local d
  d="$(new_case)"
  printf '#!/bin/sh\n%s\n' "$1" > "$d/$LOCAL_MSG_HOOK"
  chmod "${2:-755}" "$d/$LOCAL_MSG_HOOK"
  printf '%s\n' "$d"
}

run_commit_msg() { # dir -> sets OUT and RC; the message file is msg.txt in the case dir
  printf 'chore(other): a message\n' > "$1/msg.txt"
  OUT="$(cd "$1" && scripts/husky.sh commit-msg msg.txt 2>&1)"
  RC=$?
}

echo "a local commit-msg hook that passes, and gets the message file"
D="$(new_msg_case 'cp "$1" seen.txt')"
run_commit_msg "$D"
chk "the local hook ran with the message file" "chore(other): a message" "$(cat "$D/seen.txt" 2> /dev/null)"
chk "the local hook is announced" yes "$(out_has "husky: $LOCAL_MSG_HOOK" && echo yes || echo no)"

echo "a local commit-msg hook that fails"
D="$(new_msg_case 'exit 3')"
run_commit_msg "$D"
chk "commit-msg fails" yes "$([ "$RC" -ne 0 ] && echo yes || echo no)"
chk "the failure names the local hook" yes "$(out_has "$LOCAL_MSG_HOOK failed" && echo yes || echo no)"

echo "a local commit-msg hook that is not executable"
D="$(new_msg_case 'touch ran.marker' 644)"
run_commit_msg "$D"
chk "the hook does not run" no "$([ -f "$D/ran.marker" ] && echo yes || echo no)"
chk "a warning names the file" yes \
  "$(out_has "WARNING: $LOCAL_MSG_HOOK is not executable" && echo yes || echo no)"

echo
echo "husky.selftest: $PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
