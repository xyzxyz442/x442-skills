#!/usr/bin/env bash
# ci.selftest.sh — how scripts/ci.sh picks the base of the payload-version range.
#
# On a push, the workflow passes the commit before the push as CI_BASE. After a force-push that
# commit is not in the fetched history, and `git diff BASE...HEAD` used to fail the job. The cases
# run `scripts/ci.sh fixtures` on this checkout with bases that need no particular history, so they
# also pass in a clone fetched at depth 1.
#
# Read-only on the repository.
#
# Usage: bash scripts/ci.selftest.sh     exits non-zero on any failed assertion
set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"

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

has() { # text pattern -> yes or no; a fixed-string match, with no pipe (grep -q and pipefail)
  case "$1" in *"$2"*) echo yes ;; *) echo no ;; esac
}

run_fixtures() { # base -> sets OUT and RC
  OUT="$(CI_BASE="$1" bash "$HERE/ci.sh" fixtures 2>&1)"
  RC=$?
}

# A SHA that exists in no repository: what CI_BASE names after a force-push.
run_fixtures 1111111111111111111111111111111111111111
chk "a base missing from the clone does not fail the job" 0 "$RC"
chk "a base missing from the clone prints why it is not used" yes "$(has "$OUT" "is not in this clone")"
chk "a base missing from the clone reaches no git diff" no "$(has "$OUT" "Invalid symmetric difference")"

# The all-zero SHA: a push that creates the ref. It means "no base", not "a missing base".
run_fixtures 0000000000000000000000000000000000000000
chk "the all-zero base does not fail the job" 0 "$RC"
chk "the all-zero base is not reported as missing" no "$(has "$OUT" "is not in this clone")"

# HEAD exists, so it is used, and a range from HEAD to HEAD has nothing to compare.
run_fixtures "$(git -C "$HERE" rev-parse HEAD)"
chk "a base in the clone does not fail the job" 0 "$RC"
chk "a base in the clone is not reported as missing" no "$(has "$OUT" "is not in this clone")"

echo "ci.selftest: $PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
