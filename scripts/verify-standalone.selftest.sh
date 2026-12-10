#!/usr/bin/env bash
# verify-standalone.selftest.sh — behaviour of verify-standalone.sh, offline and LLM-free.
#
# Each case is a fresh git repository with the script copied to scripts/. The names used here are
# invented; the real denylist never appears in this repo. What the cases pin down: the names check
# reads its list from STANDALONE_DENYLIST or from the clone's .git/info, and says so when it has
# none; a home path that is not a known placeholder fails; and commit messages are checked one at
# a time (--message, the commit-msg hook) and across the history (--messages, CI).
#
# Usage: bash scripts/verify-standalone.selftest.sh     exits non-zero on any failed assertion
set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
SCRIPT="$HERE/verify-standalone.sh"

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

new_repo() { # file-text -> prints a fresh repo with notes.md holding that text, committed
  local d
  d="$(mktemp -d "$SCRATCH/case.XXXXXX")"
  git -C "$d" init -q
  git -C "$d" config user.email t@example.com
  git -C "$d" config user.name t
  mkdir -p "$d/scripts"
  cp "$SCRIPT" "$d/scripts/verify-standalone.sh"
  printf '%s\n' "$1" > "$d/notes.md"
  git -C "$d" add -A
  git -C "$d" commit -q -m "chore(other): seed"
  printf '%s\n' "$d"
}

run() { # dir [args...] -> sets OUT and RC; STANDALONE_DENYLIST passes through from the caller
  local d="$1"
  shift
  OUT="$(cd "$d" && "${BASH:-bash}" scripts/verify-standalone.sh "$@" 2>&1)"
  RC=$?
}

# A case match, not `printf | grep -q`: under pipefail a grep that exits early can SIGPIPE the
# printf and turn a match into a false negative.
out_has() {
  case "$OUT" in
    *"$1"*) return 0 ;;
  esac
  return 1
}

echo "names come from STANDALONE_DENYLIST"
D="$(new_repo 'We wired this into zz-hidden-co last week.')"
STANDALONE_DENYLIST="zz-other, zz-hidden-co" run "$D"
chk "a denied name fails" 1 "$RC"
chk "the report names the check" yes "$(out_has '[names]' && echo yes || echo no)"

echo "names come from the clone's .git/info when the env is unset"
printf '# local list\nzz-hidden-co\n' > "$D/.git/info/standalone-denylist.txt"
(
  unset STANDALONE_DENYLIST
  run "$D"
  echo "$RC"
) > "$SCRATCH/rc"
chk "a denied name fails" 1 "$(tail -1 "$SCRATCH/rc")"

echo "no list at all"
D="$(new_repo 'We wired this into zz-hidden-co last week.')"
unset STANDALONE_DENYLIST
run "$D"
chk "the run passes" 0 "$RC"
chk "it says the names check was skipped" yes "$(out_has 'names check skipped' && echo yes || echo no)"

echo "home paths"
D="$(new_repo 'Run it from /Users/realperson/work/repo.')"
run "$D"
chk "a real-looking home path fails" 1 "$RC"
chk "the report names the check" yes "$(out_has '[paths]' && echo yes || echo no)"
D="$(new_repo 'A test home such as /Users/alice/x or /home/u/.ssh, and $HOME/x or /home/<name>.')"
run "$D"
chk "placeholder homes pass" 0 "$RC"

echo "one commit message (the commit-msg hook)"
D="$(new_repo 'clean')"
printf 'fix(bug): repair the claim\n\nReported from the zz-hidden-co board.\n' > "$D/msg.txt"
STANDALONE_DENYLIST="zz-hidden-co" run "$D" --message msg.txt
chk "a message naming a denied name fails" 1 "$RC"
printf 'fix(bug): repair the claim\n# zz-hidden-co appears only in a git comment line\n' > "$D/msg.txt"
STANDALONE_DENYLIST="zz-hidden-co" run "$D" --message msg.txt
chk "git comment lines are ignored" 0 "$RC"
printf 'fix(bug): repair the claim\n\nSeen at /home/realperson/src.\n' > "$D/msg.txt"
run "$D" --message msg.txt
chk "a message with a home path fails" 1 "$RC"

echo "every commit message (CI)"
D="$(new_repo 'clean')"
STANDALONE_DENYLIST="zz-hidden-co" run "$D" --messages
chk "a clean history passes" 0 "$RC"
git -C "$D" commit -q --allow-empty -m "docs(docs): note the zz-hidden-co install"
STANDALONE_DENYLIST="zz-hidden-co" run "$D" --messages
chk "a commit naming a denied name fails" 1 "$RC"
chk "the report names the commit" yes "$(out_has "commit $(git -C "$D" rev-parse --short HEAD)" && echo yes || echo no)"

echo
echo "verify-standalone.selftest: $PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
