#!/usr/bin/env bash
# verify-initial-project.sh — confirm the `initial-project` skill wired a repo correctly:
# shared guidelines in AGENTS.md, each per-tool entry file loading AGENTS.md the right way,
# and NO duplication of the shared guidance into a tool file. (Project dev tooling —
# commitlint, lint-staged, release-it — is verified by setup-project-tooling's own checker.)
#
# Read-only: it inspects files only. It never writes, never calls an LLM, never hits the
# network — so it is safe to run in CI or by hand, and respects the no-automated-LLM rule.
# It checks end-state + no-duplication (a proxy for the skill's idempotency: re-running the
# skill must not duplicate anything); it does not re-invoke the interactive skill itself.
#
# Usage: ./verify-initial-project.sh [/path/to/repo] [--json]   (path defaults to the current repo)
#
# --json emits every finding as a machine-readable object instead of prose. The advisory checks
# here — a stale governance stamp, a Copilot install with no .vscode/settings.json, a
# repo with no tool entry files yet — never move the exit code, so a grader reading only the exit
# status cannot see any of them. This is the channel that makes them gradeable.
#
# Every finding carries a STABLE ID. The id names the CHECK and `level` carries the outcome, so a
# grader asserts "tool.any_wired came back warn" rather than matching prose that any future
# rewording breaks. Where two outcomes of one check need different remediation they get different
# ids (tool.import.missing vs tool.import.duplicated) — same rule, applied where it earns itself.
set -uo pipefail

JSON=0
ARGS=""
for a in "$@"; do
  case "$a" in
    --json) JSON=1 ;;
    *) ARGS="$a" ;;
  esac
done
# The payload this verifier compares against sits beside it: assets/governance/ and payload.version.
HERE="$(cd "$(dirname "$0")" && pwd)"
PAYLOAD="$HERE/../assets/governance"
STAMP_FILE="$HERE/payload.version"
TARGET="${ARGS:-$PWD}"
cd "$TARGET" 2> /dev/null || {
  echo "no such path: $TARGET" >&2
  exit 1
}
ROOT=$(git rev-parse --show-toplevel 2> /dev/null) || ROOT="$PWD"
cd "$ROOT"

P=0
F=0
W=0
# Findings accumulate as TSV (level, id, section, message) and are rendered once at the end. TSV
# rather than JSON-per-line because bash cannot escape JSON safely and the renderer is python3
# anyway; tabs and newlines are stripped from the message so a field can never break the record.
FINDINGS="$(mktemp)"
SECTION=""
trap 'rm -f "$FINDINGS"' EXIT
section() { # human header AND the section label every finding below it carries
  SECTION="$1"
  echo
  echo "$1"
  printf '%s\n' "$(printf '%*s' "${#1}" '' | tr ' ' '-')"
}
emit() { # level id message
  printf '%s\t%s\t%s\t%s\n' "$1" "$2" "$SECTION" "$(printf '%s' "$3" | tr '\t\n' '  ')" >> "$FINDINGS"
}
ok() { # id message
  emit pass "$1" "$2"
  printf '  [PASS] %s\n' "$2"
  P=$((P + 1))
}
bad() { # id message
  emit fail "$1" "$2"
  printf '  [FAIL] %s\n' "$2"
  F=$((F + 1))
}
warn() { # id message
  emit warn "$1" "$2"
  printf '  [warn] %s\n' "$2"
  W=$((W + 1))
}
# In --json mode the prose goes to /dev/null and the JSON document is written to the real stdout at
# the end. Redirecting the fd rather than guarding every echo site keeps ONE rendering path: the
# human output and the findings can never disagree, because they are produced by the same call.
if [ "$JSON" = 1 ]; then
  exec 3>&1 1> /dev/null
fi

is_json() { python3 -I -c "import json,sys; json.load(open(sys.argv[1]))" "$1" 2> /dev/null; }

# A distinctive line from assets/governance/karpathy-guidelines.md. Its presence in a tool entry
# file means the shared guidance was copied where it must never live.
KARPATHY_PHRASE="Clean up only your own mess"

echo "Repo: $ROOT"
section "1. Shared guidelines in AGENTS.md"
if [ -f AGENTS.md ]; then
  ok agents.present "AGENTS.md present at repo root"
  # The governance block. The old-section test calls the installer's own splice script, so the
  # definition of "old section" lives in one place.
  NB=$(grep -cF '<!-- governance:begin' AGENTS.md)
  NE=$(grep -cF '<!-- governance:end -->' AGENTS.md)
  if [ "$NB" -eq 1 ] && [ "$NE" -eq 1 ]; then
    ok governance.block "AGENTS.md has exactly one governance block"
  else
    bad governance.block "AGENTS.md has $NB governance:begin and $NE governance:end markers (expected exactly one pair) — fix the markers by hand (one '<!-- governance:begin ... -->' line before one '<!-- governance:end -->' line), then re-run initial-project"
  fi
  if [ -f "$PAYLOAD/agents-block.md" ] && [ -f "$STAMP_FILE" ]; then
    MISSING=""
    DRIFTED=""
    FILE_LIST="$(cd "$PAYLOAD" && find . -type f ! -path ./agents-block.md | LC_ALL=C sort)"
    while IFS= read -r rel; do
      [ -n "$rel" ] || continue
      rel="${rel#./}"
      if [ ! -f ".agents/governance/$rel" ]; then
        MISSING="$MISSING $rel"
      elif ! cmp -s "$PAYLOAD/$rel" ".agents/governance/$rel"; then
        DRIFTED="$DRIFTED $rel"
      fi
    done << EOF_FILES
$FILE_LIST
EOF_FILES
    if [ -z "$MISSING" ]; then ok governance.files "every governance file exists under .agents/governance/"; else bad governance.files "missing under .agents/governance/:$MISSING — re-run initial-project"; fi
    if [ -n "$DRIFTED" ]; then
      warn governance.drift "differs from the shipped payload under .agents/governance/:$DRIFTED — re-run initial-project to restore"
    fi
    if [ "$NB" -eq 1 ] && [ "$NE" -eq 1 ]; then
      PAY_STAMP="$(tr -d '\n' < "$STAMP_FILE")"
      DIR_STAMP=""
      [ -f .agents/governance/.version ] && DIR_STAMP="$(tr -d '\n' < .agents/governance/.version)"
      MARK_STAMP="$(grep -F '<!-- governance:begin' AGENTS.md | head -n 1 | sed -E 's/^<!-- governance:begin[[:space:]]*(.*[^[:space:]])?[[:space:]]*-->.*$/\1/')"
      if [ "$DIR_STAMP" = "$PAY_STAMP" ] && [ "$MARK_STAMP" = "$PAY_STAMP" ]; then
        ok governance.stamp "governance stamp is current ($PAY_STAMP)"
      else
        warn governance.stamp "behind — re-run initial-project (.version '$DIR_STAMP', block marker '$MARK_STAMP', payload '$PAY_STAMP')"
      fi
      if python3 -I - AGENTS.md "$PAYLOAD/agents-block.md" << 'PYDRIFT'
import sys

BEGIN, END = "<!-- governance:begin", "<!-- governance:end -->"


def between(path):
    lines = open(path, encoding="utf-8").read().splitlines()
    inside, out = False, []
    for line in lines:
        if line.startswith(END):
            break
        if inside:
            out.append(line)
        elif line.startswith(BEGIN):
            inside = True
    return out


sys.exit(0 if between(sys.argv[1]) == between(sys.argv[2]) else 1)
PYDRIFT
      then
        ok governance.drift "the governance block matches the shipped agents-block.md"
      else
        warn governance.drift "governance block edited by hand — re-run initial-project to restore"
      fi
    fi
    python3 -I "$HERE/splice-governance-block.py" --file AGENTS.md --block "$PAYLOAD/agents-block.md" --dry-run > /dev/null 2>&1
    splice_rc="$?"
    if [ "$splice_rc" -eq 0 ]; then
      ok governance.old_section "no old unmarked Coding guidelines section"
    elif [ "$splice_rc" -eq 3 ]; then
      warn governance.old_section "AGENTS.md has an unmarked '## Coding guidelines' section that names Karpathy — upgrade to the block (re-run initial-project)"
    else
      bad governance.old_section "the governance splice refused AGENTS.md (exit $splice_rc) — fix the governance:begin / governance:end markers by hand"
    fi
  else
    bad governance.files "governance payload not found beside the verifier ($PAYLOAD)"
  fi
  if grep -qE '^#{1,6}[[:space:]]+Commit conventions' AGENTS.md; then ok agents.commit_conventions "AGENTS.md has a 'Commit conventions' section"; else bad agents.commit_conventions "AGENTS.md missing a 'Commit conventions' section"; fi
  if grep -qE 'commit-guidelines|commitlint\.config\.mjs' AGENTS.md; then ok agents.commit_ruleset_cited "AGENTS.md cites the commit ruleset (commit-guidelines / commitlint.config.mjs)"; else warn agents.commit_ruleset_cited "AGENTS.md 'Commit conventions' section does not cite commit-guidelines / commitlint.config.mjs"; fi
else
  bad agents.present "AGENTS.md missing at repo root (the single source of truth)"
fi

section "2. Per-tool entry files load AGENTS.md"
WIRED=0
# Claude Code / Gemini CLI: load via a single @AGENTS.md Markdown import line.
for f in CLAUDE.md GEMINI.md; do
  [ -f "$f" ] || continue
  n=$(grep -c '@AGENTS\.md' "$f")
  if [ "$n" -eq 1 ]; then
    ok tool.import "$f imports @AGENTS.md (exactly one line)"
    WIRED=$((WIRED + 1))
  elif [ "$n" -eq 0 ]; then
    bad tool.import.missing "$f present but has no @AGENTS.md import line"
  else bad tool.import.duplicated "$f has $n @AGENTS.md lines (duplicated — expected exactly one)"; fi
done
# Antigravity: reads AGENTS.md natively (v1.20.3+). ANTIGRAVITY.md is optional, overrides-only.
if [ -f ANTIGRAVITY.md ]; then
  n=$(grep -c '@AGENTS\.md' ANTIGRAVITY.md)
  if [ "$n" -le 1 ]; then
    ok antigravity.present "ANTIGRAVITY.md present (Antigravity reads AGENTS.md natively; no import required)"
    WIRED=$((WIRED + 1))
  else bad antigravity.present "ANTIGRAVITY.md has $n @AGENTS.md lines (duplicated)"; fi
fi
# GitHub Copilot: prose link must be ../AGENTS.md because the file lives in .github/.
CP=.github/copilot-instructions.md
if [ -f "$CP" ]; then
  if grep -q '\.\./AGENTS\.md' "$CP"; then
    ok copilot.link "$CP links ../AGENTS.md"
    WIRED=$((WIRED + 1))
  elif grep -q 'AGENTS\.md' "$CP"; then
    bad copilot.link.wrong_path "$CP references AGENTS.md but not as ../AGENTS.md (wrong relative path from .github/)"
  else bad copilot.link.missing "$CP present but does not reference AGENTS.md"; fi
  if [ -f .vscode/settings.json ]; then
    if is_json .vscode/settings.json; then
      python3 -I -c "import json,sys; d=json.load(open('.vscode/settings.json')); loc=d.get('chat.agentFilesLocations',{}); sys.exit(0 if isinstance(loc,dict) and loc.get('.') is True else 1)" 2> /dev/null \
        && ok copilot.vscode.agent_files_locations ".vscode/settings.json lists the repo root in chat.agentFilesLocations" \
        || bad copilot.vscode.agent_files_locations ".vscode/settings.json missing chat.agentFilesLocations \".\": true"
    else bad copilot.vscode.json_valid ".vscode/settings.json is not valid JSON"; fi
  elif [ -d .obsidian ] && [ ! -f package.json ]; then
    ok copilot.vscode.present "a vault for Obsidian needs no .vscode/settings.json"
  else warn copilot.vscode.present "Copilot wired but no .vscode/settings.json (root auto-load not configured)"; fi
fi
[ "$WIRED" -eq 0 ] && warn tool.any_wired "no tool entry files found yet (CLAUDE.md / GEMINI.md / ANTIGRAVITY.md / copilot-instructions.md)"

section "3. No duplication of the shared guidelines"
DUP=0
for f in CLAUDE.md GEMINI.md ANTIGRAVITY.md .github/copilot-instructions.md; do
  [ -f "$f" ] || continue
  if grep -qF "$KARPATHY_PHRASE" "$f" || grep -qE '^#{1,6}[[:space:]]+Coding guidelines' "$f" || grep -qF '<!-- governance:begin' "$f"; then
    bad guidelines.no_duplication "$f duplicates shared guidance (Karpathy text / Coding-guidelines section / governance block belongs only in AGENTS.md)"
    DUP=1
  fi
done
[ "$DUP" -eq 0 ] && ok guidelines.no_duplication "no tool file copies the Karpathy guidelines, a Coding-guidelines section or the governance block"

echo
echo "Summary: $P passed, $W warnings, $F failed"

if [ "$JSON" = 1 ]; then
  exec 1>&3
  python3 -I - "$FINDINGS" "$ROOT" "$P" "$W" "$F" << 'PY'
import json, sys

path, root, npass, nwarn, nfail = sys.argv[1:6]
findings = []
with open(path) as fh:
    for line in fh:
        line = line.rstrip("\n")
        if not line:
            continue
        parts = line.split("\t")
        if len(parts) != 4:
            continue
        level, fid, section, message = parts
        findings.append({"id": fid, "level": level, "section": section, "message": message})

print(json.dumps({
    "tool": "verify-initial-project",
    # Bumped only when the SHAPE changes. A consumer pins this, not the set of ids: ids are added
    # over time by design, and a grader that broke every time a new check appeared would be
    # abandoned within a release.
    "schema": 1,
    "repo": root,
    "summary": {"pass": int(npass), "warn": int(nwarn), "fail": int(nfail)},
    "findings": findings,
}, indent=2, sort_keys=True))
PY
fi
if [ "$F" -gt 0 ]; then exit 1; fi
exit 0
