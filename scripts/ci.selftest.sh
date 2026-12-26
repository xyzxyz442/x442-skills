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

# --linux takes one lock for all worktrees of a clone. act names a job container from the workflow
# and job names only, and force-removes a container with that name before it starts. Without the
# lock, a second worktree's run kills the first run's container (exit 137). The cases copy ci.sh into
# a scratch repository with a second worktree, and put stubs for act and docker first on PATH. The
# act stub logs when it starts and ends, so the log shows whether two runs overlapped.
T="$(mktemp -d)"
mkdir -p "$T/bin" "$T/main/scripts"
cat > "$T/bin/act" << 'STUB'
#!/usr/bin/env bash
for last in "$@"; do :; done
echo "$last start" >> "$ACT_LOG"
sleep "${ACT_SLEEP:-2}"
echo "$last end" >> "$ACT_LOG"
STUB
printf '#!/bin/sh\nexit 0\n' > "$T/bin/docker"
chmod +x "$T/bin/act" "$T/bin/docker"
cp "$HERE/ci.sh" "$T/main/scripts/ci.sh"
git -C "$T/main" init -q
git -C "$T/main" -c user.name=t -c user.email=t@example.invalid -c commit.gpgsign=false \
  commit -q --allow-empty -m init
git -C "$T/main" worktree add -q --detach "$T/wt" 2> /dev/null
mkdir -p "$T/wt/scripts"
cp "$HERE/ci.sh" "$T/wt/scripts/ci.sh"
LOCK="$T/main/.git/ci-linux.lock"
export ACT_LOG="$T/act.log"

linux() { # checkout run-id -> runs ci.sh --linux with the stubs, output in $T/run-id.out
  PATH="$T/bin:$PATH" bash "$T/$1/scripts/ci.sh" --linux "$2" > "$T/$2.out" 2>&1
}

linux main A &
a=$!
sleep 1
linux wt B &
b=$!
wait "$a"
rc_a=$?
wait "$b"
rc_b=$?
chk "two worktrees' --linux runs both finish" "0 0" "$rc_a $rc_b"
chk "the second --linux run waits until the first one ends" "A start,A end,B start,B end" \
  "$(tr '\n' ',' < "$ACT_LOG" | sed 's/,$//')"
chk "the waiting run says why it waits" yes "$(has "$(cat "$T/B.out")" "another ci:linux run")"
chk "the lock is gone after both runs" no "$([ -e "$LOCK" ] && echo yes || echo no)"

# A lock whose holder is no longer running: a run killed with SIGKILL skips its exit trap.
sleep 0 &
dead=$!
wait "$dead"
mkdir -p "$LOCK"
echo "$dead" > "$LOCK/pid"
: > "$ACT_LOG"
ACT_SLEEP=0 linux wt C &
c=$!
for _ in 1 2 3 4 5 6 7 8 9 10; do
  kill -0 "$c" 2> /dev/null || break
  sleep 1
done
if kill -0 "$c" 2> /dev/null; then
  kill "$c" 2> /dev/null
  chk "a run takes over a lock whose holder is gone" "finished" "still waiting after 10s"
else
  chk "a run takes over a lock whose holder is gone" "C start,C end" \
    "$(tr '\n' ',' < "$ACT_LOG" | sed 's/,$//')"
  chk "the takeover is reported" yes "$(has "$(cat "$T/C.out")" "took over")"
fi

# A shell that names a real handoff board: the suites would write their test documents to it. The
# fake `bash`, first on PATH, stands for a suite and prints the settings that it inherits.
mkdir -p "$T/envbin"
printf '#!/bin/sh\nenv | sed -n "s/^\\(HANDOFF_[A-Z_]*\\)=.*/leaked \\1/p"\necho suite ran\n' > "$T/envbin/bash"
chmod +x "$T/envbin/bash"
OUT="$(HANDOFF_BOARD_PATH="$T/board" HANDOFF_GROUP=g PATH="$T/envbin:$PATH" /bin/bash "$HERE/ci.sh" no-rm 2>&1)"
chk "the fake suite ran" yes "$(has "$OUT" "suite ran")"
chk "a job inherits no handoff setting" no "$(has "$OUT" "leaked HANDOFF_")"

echo "ci.selftest: $PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
