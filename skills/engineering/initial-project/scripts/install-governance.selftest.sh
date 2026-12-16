#!/usr/bin/env bash
# install-governance.selftest.sh — install-governance.sh and splice-governance-block.py, end to end.
#
# Offline and LLM-free. Each case builds a scratch git repo, runs the installer, and asserts on
# the exit code and the bytes it wrote. The scratch tree lives under mktemp -d and is left for the
# OS (ADR 0028).
#
# Usage: bash install-governance.selftest.sh     exits non-zero on any failed assertion
set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
INSTALL="$HERE/install-governance.sh"
SPLICE="$HERE/splice-governance-block.py"
ASSETS="$HERE/../assets/governance"
STAMP_TEXT="$(cat "$HERE/payload.version")"

# A hook (pre-commit) exports these, and they would point every scratch repo at the real one.
unset GIT_DIR GIT_INDEX_FILE GIT_WORK_TREE GIT_PREFIX GIT_COMMON_DIR
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1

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

# new_repo : print the path of a fresh scratch git repo.
new_repo() {
  local d
  d="$(mktemp -d "$SCRATCH/repo.XXXXXX")"
  git -C "$d" init -q
  printf '%s' "$d"
}

# snapshot DIR : a stable digest of every file under DIR, names and bytes (.git left out).
snapshot() {
  (cd "$1" && find . -path ./.git -prune -o -type f -print | LC_ALL=C sort | while read -r f; do
    printf '%s\n' "$f"
    cat "$f"
  done | cksum)
}

OLD_SECTION='# AGENTS.md

## Overview

Prose before.

## Coding guidelines

Follow the [Karpathy coding guidelines](docs/karpathy-guidelines.md) for all work.

## Commit conventions

Prose after.
'

# --- 1. fresh install
R="$(new_repo)"
"$INSTALL" "$R" > /dev/null 2>&1
RC=$?
chk "fresh install: exit 0" "0" "$RC"
chk "fresh install: AGENTS.md holds the block" "1" "$(grep -c -x -F "<!-- governance:begin $STAMP_TEXT -->" "$R/AGENTS.md")"
chk "fresh install: AGENTS.md ends the block" "1" "$(grep -c '^<!-- governance:end -->$' "$R/AGENTS.md")"
chk "fresh install: AGENTS.md starts with its heading" "# AGENTS.md" "$(head -1 "$R/AGENTS.md")"
chk "fresh install: every payload file but agents-block.md" "$(find "$ASSETS" -type f ! -name agents-block.md | wc -l | tr -d ' ')" "$(cd "$R/.agents/governance" && find . -type f ! -name .version | wc -l | tr -d ' ')"
chk "fresh install: agents-block.md not copied" "no" "$([ -e "$R/.agents/governance/agents-block.md" ] && echo yes || echo no)"
chk "fresh install: principles subfolder kept" "yes" "$([ -f "$R/.agents/governance/principles/prove-it-works.md" ] && echo yes || echo no)"
chk "fresh install: .version equals payload.version" "$(cat "$HERE/payload.version")" "$(cat "$R/.agents/governance/.version")"

# --- 2. a second run changes nothing
R="$(new_repo)"
"$INSTALL" "$R" > /dev/null 2>&1
BEFORE="$(snapshot "$R")"
chk "second run: exit 0" "0" "$(
  "$INSTALL" "$R" > /dev/null 2>&1
  echo $?
)"
chk "second run changes nothing" "$BEFORE" "$(snapshot "$R")"

# --- 3. the old section is refused
R="$(new_repo)"
printf '%s' "$OLD_SECTION" > "$R/AGENTS.md"
BEFORE="$(snapshot "$R")"
"$INSTALL" "$R" > /dev/null 2>&1
RC=$?
chk "old section refused: exit 3" "3" "$RC"
chk "old section refused: the whole repo is unchanged" "$BEFORE" "$(snapshot "$R")"
chk "old section refused: no .agents/governance" "no" "$([ -e "$R/.agents" ] && echo yes || echo no)"

# --- 3b. the old section directly above a sibling block keeps the sibling block whole
R2="$(new_repo)"
printf '# AGENTS.md\n\n## Coding guidelines\n\nFollow the Karpathy guidelines.\n\n<!-- graph-hooks:begin x -->\n\n## Knowledge Graph\n\nbody\n<!-- graph-hooks:end -->\n' > "$R2/AGENTS.md"
"$INSTALL" "$R2" --replace-old-section > /dev/null 2>&1
chk "old section above a sibling block: exit 0" "0" "$?"
chk "old section above a sibling block: begin marker kept" "1" "$(grep -c '^<!-- graph-hooks:begin x -->$' "$R2/AGENTS.md")"
chk "old section above a sibling block: end marker kept" "1" "$(grep -c '^<!-- graph-hooks:end -->$' "$R2/AGENTS.md")"
chk "old section above a sibling block: one blank line between the blocks" "1" "$(awk '/^<!-- governance:end -->$/ { getline a; getline b; if (a == "" && b ~ /^<!-- graph-hooks:begin/) n++ } END { print n + 0 }' "$R2/AGENTS.md")"

# --- 4. the old section is replaced with the flag
"$INSTALL" "$R" --replace-old-section > /dev/null 2>&1
RC=$?
chk "old section replaced with the flag: exit 0" "0" "$RC"
chk "old section replaced with the flag: old heading gone" "0" "$(grep -c '^## Coding guidelines' "$R/AGENTS.md")"
chk "old section replaced with the flag: block in place" "1" "$(grep -c '^<!-- governance:begin' "$R/AGENTS.md")"
chk "old section replaced with the flag: text before kept" "1" "$(grep -c '^Prose before\.$' "$R/AGENTS.md")"
chk "old section replaced with the flag: text after kept" "1" "$(grep -c '^Prose after\.$' "$R/AGENTS.md")"
chk "old section replaced with the flag: next heading kept" "1" "$(grep -c '^## Commit conventions$' "$R/AGENTS.md")"
AFTER="$(snapshot "$R")"
"$INSTALL" "$R" --replace-old-section > /dev/null 2>&1
chk "old section replaced with the flag: a second run changes nothing" "$AFTER" "$(snapshot "$R")"

# --- 5. a dry run writes nothing
R="$(new_repo)"
BEFORE="$(snapshot "$R")"
OUT="$("$INSTALL" "$R" --dry-run 2>&1)"
chk "dry run writes nothing: exit 0" "0" "$(
  "$INSTALL" "$R" --dry-run > /dev/null 2>&1
  echo $?
)"
chk "dry run writes nothing: repo unchanged" "$BEFORE" "$(snapshot "$R")"
chk "dry run prints the added block line" "1" "$(printf '%s\n' "$OUT" | grep -c '^+<!-- governance:begin')"
R="$(new_repo)"
printf '%s' "$OLD_SECTION" > "$R/AGENTS.md"
"$INSTALL" "$R" --dry-run > /dev/null 2>&1
chk "dry run with an old section: exit 3" "3" "$?"

# --- 6. a target that is not a git work tree
NOGIT="$SCRATCH/nogit"
mkdir -p "$NOGIT"
"$INSTALL" "$NOGIT" > /dev/null 2>&1
chk "not a git work tree: exit 2" "2" "$?"
chk "not a git work tree: nothing written" "no" "$([ -e "$NOGIT/.agents" ] && echo yes || echo no)"

# --- 7. a sibling block below the governance block stays one blank line away
R="$(new_repo)"
printf '# AGENTS.md\n\n<!-- governance:begin initial-project 0 -->\nold\n<!-- governance:end -->\n\n<!-- graph-hooks:begin x -->\nsib\n<!-- graph-hooks:end -->\n' > "$R/AGENTS.md"
"$INSTALL" "$R" > /dev/null 2>&1
ONE="$(cat "$R/AGENTS.md")"
"$INSTALL" "$R" > /dev/null 2>&1
chk "sibling block: exactly one blank line between the blocks" "1" "$(awk '/^<!-- governance:end -->$/ { getline a; getline b; if (a == "" && b ~ /^<!-- graph-hooks:begin/) n++ } END { print n + 0 }' "$R/AGENTS.md")"
chk "sibling block: the old governance body was replaced" "0" "$(grep -c '^old$' "$R/AGENTS.md")"
chk "sibling block: a second run changes nothing" "$ONE" "$(cat "$R/AGENTS.md")"

# --- 8. the template stamp matches payload.version
chk "template stamp matches payload.version" "1" "$(head -1 "$ASSETS/agents-block.md" | grep -c -F "$(cat "$HERE/payload.version")")"

# --- 9. the python selftest
chk "splice-governance-block.py --selftest passes" "0" "$(
  python3 -I "$SPLICE" --selftest > /dev/null 2>&1
  echo $?
)"

# --- 10. a symlink in the way is refused before any write (exit 2)
ELSEWHERE="$SCRATCH/elsewhere"
mkdir -p "$ELSEWHERE"
R="$(new_repo)"
mkdir -p "$R/.agents"
ln -s "$ELSEWHERE" "$R/.agents/governance"
"$INSTALL" "$R" > /dev/null 2>&1
chk "a symlinked .agents/governance folder: exit 2" "2" "$?"
chk "a symlinked .agents/governance folder: nothing written through it" "0" "$(find "$ELSEWHERE" -type f | wc -l | tr -d ' ')"
chk "a symlinked .agents/governance folder: no AGENTS.md written" "no" "$([ -e "$R/AGENTS.md" ] && echo yes || echo no)"

# An ancestor link counts too: every path below a symlinked .agents is a real path, but each write
# under it lands outside the repo.
AGENTS_ELSEWHERE="$SCRATCH/agents-elsewhere"
mkdir -p "$AGENTS_ELSEWHERE"
R="$(new_repo)"
ln -s "$AGENTS_ELSEWHERE" "$R/.agents"
"$INSTALL" "$R" > /dev/null 2>&1
chk "a symlinked .agents folder: exit 2" "2" "$?"
chk "a symlinked .agents folder: nothing written through it" "0" "$(find "$AGENTS_ELSEWHERE" -type f | wc -l | tr -d ' ')"

R="$(new_repo)"
mkdir -p "$R/.agents/governance"
ln -s "$ELSEWHERE/target.md" "$R/.agents/governance/writing-rules.md"
"$INSTALL" "$R" > /dev/null 2>&1
chk "a symlinked destination file: exit 2" "2" "$?"
chk "a symlinked destination file: nothing written through it" "no" "$([ -e "$ELSEWHERE/target.md" ] && echo yes || echo no)"

R="$(new_repo)"
mkdir -p "$R/.agents/governance"
ln -s "$ELSEWHERE/principles" "$R/.agents/governance/principles"
"$INSTALL" "$R" > /dev/null 2>&1
chk "a symlinked principles folder: exit 2" "2" "$?"

R="$(new_repo)"
printf '# Real\n' > "$ELSEWHERE/real-agents.md"
ln -s "$ELSEWHERE/real-agents.md" "$R/AGENTS.md"
"$INSTALL" "$R" --dry-run > /dev/null 2>&1
chk "a symlinked AGENTS.md: exit 2, even on a dry run" "2" "$?"
chk "a symlinked AGENTS.md: the target file is unchanged" "# Real" "$(cat "$ELSEWHERE/real-agents.md")"

# --- 11. --help prints the comment block only
HELP="$("$INSTALL" --help 2>&1)"
chk "--help: exit 0" "0" "$(
  "$INSTALL" --help > /dev/null 2>&1
  echo $?
)"
chk "--help: no shell code in the output" "0" "$(printf '%s\n' "$HELP" | grep -c 'set -uo pipefail')"
chk "--help: the usage line is printed" "1" "$(printf '%s\n' "$HELP" | grep -c 'install-governance.sh TARGET_REPO')"
chk "--help: the exit code table is printed" "1" "$(printf '%s\n' "$HELP" | grep -c 'Exit codes')"

# --- 12. the verifier compares bytes and words a malformed marker honestly
VERIFY="$HERE/verify-initial-project.sh"
# vmsg DIR ID : the --json messages (joined) of the findings with that ID, or "none".
vmsg() {
  bash "$VERIFY" "$1" --json 2> /dev/null | python3 -I -c '
import json, sys
try:
    got = [f["level"] + ":" + f["message"] for f in json.load(sys.stdin)["findings"] if f["id"] == sys.argv[1]]
    print(" | ".join(got) if got else "none")
except Exception:
    print("none")
' "$2"
}
R="$(new_repo)"
"$INSTALL" "$R" > /dev/null 2>&1
DRIFT_CLEAN="$(vmsg "$R" governance.drift)"
chk "verify: a fresh install reports no file drift" "pass:the governance block matches the shipped agents-block.md" "$DRIFT_CLEAN"
printf 'a local edit\n' >> "$R/.agents/governance/writing-rules.md"
DRIFT_FILE="$(vmsg "$R" governance.drift)"
chk "verify: an edited governance file is a governance.drift warn naming it" "1" "$(printf '%s\n' "$DRIFT_FILE" | grep -c 'warn:.*writing-rules.md')"
chk "verify: an edited file is not a governance.files failure" "pass:every governance file exists under .agents/governance/" "$(vmsg "$R" governance.files)"
mv "$R/.agents/governance/principles/prove-it-works.md" "$R/.agents/governance/prove-it-works.off"
chk "verify: a missing governance file stays a governance.files failure" "1" "$(vmsg "$R" governance.files | grep -c '^fail:')"

R="$(new_repo)"
"$INSTALL" "$R" > /dev/null 2>&1
printf '<!-- governance:begin x -->\n' >> "$R/AGENTS.md"
MARK_MSG="$(vmsg "$R" governance.block)"
chk "verify: a malformed marker tells the user to fix it by hand" "1" "$(printf '%s\n' "$MARK_MSG" | grep -c 'fix the markers by hand')"

printf '\n%s passed, %s failed\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
