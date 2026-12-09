#!/usr/bin/env bash
# verify-check-skill.sh — confirm a repo is ready for the `check-skill` skill: a config, a clean
# run of the check, and a pre-commit hook that calls it.
#
# Read-only: it inspects files and runs check-skill.py in its non-writing `--all` mode. It never
# writes the baseline, never calls an LLM, never hits the network, so it is safe in CI or by hand.
#
# Usage: ./verify-check-skill.sh [/path/to/repo] [--json]   (path defaults to the current repo)
#
# --json emits every finding as a machine-readable object. Every finding carries a STABLE ID that
# names the CHECK; `level` carries the outcome (pass, warn, fail).
#
#   config.present  .check-skill.json exists at the repo root (FAIL when absent)
#   check.clean     check-skill.py --all passes; one FAIL per failing (file, rule); a warn when
#                   the check is skipped because the config is missing
#   hook.wired      a hook file calls check-skill.py (warn when none does)
set -uo pipefail

JSON=0
ARGS=""
for a in "$@"; do
  case "$a" in
    --json) JSON=1 ;;
    *) ARGS="$a" ;;
  esac
done
HERE="$(cd "$(dirname "$0")" && pwd)"
CHECK="$HERE/check-skill.py"
TARGET="${ARGS:-$PWD}"
cd "$TARGET" 2> /dev/null || {
  echo "no such path: $TARGET" >&2
  exit 1
}
ROOT=$(git rev-parse --show-toplevel 2> /dev/null) || ROOT="$PWD"
cd "$ROOT"

# The exact command that rewrites the baseline, with the script path from the repo root.
case "$CHECK" in
  "$ROOT"/*) UPDATE_CMD="python3 -I ${CHECK#"$ROOT"/} --all --update-baseline" ;;
  *) UPDATE_CMD="python3 -I $CHECK --all --update-baseline" ;;
esac

P=0
F=0
W=0
# Findings accumulate as TSV (level, id, section, message) and are rendered once at the end.
# Tabs and newlines are stripped from the message so a field can never break the record.
FINDINGS="$(mktemp)"
RESULT="$(mktemp)"
CHECK_ERR="$(mktemp)"
FAILING="$(mktemp)"
SECTION=""
trap 'rm -f "$FINDINGS" "$RESULT" "$CHECK_ERR" "$FAILING"' EXIT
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
# the end, so the human output and the findings are produced by the same call.
if [ "$JSON" = 1 ]; then
  exec 3>&1 1> /dev/null
fi

echo "Repo: $ROOT"
section "1. Configuration"
HAVE_CONFIG=0
if [ -f .check-skill.json ]; then
  ok config.present ".check-skill.json present at repo root"
  HAVE_CONFIG=1
else
  bad config.present ".check-skill.json missing — create it with your prefix first, for example {\"prefix\": \"x442-\"}, then run: $UPDATE_CMD"
fi

section "2. The check"
if [ "$HAVE_CONFIG" = 0 ]; then
  warn check.clean "check skipped: no .check-skill.json"
elif [ ! -f "$CHECK" ]; then
  bad check.clean "check-skill.py not found next to this script"
else
  python3 -I "$CHECK" --root "$ROOT" --all --json > "$RESULT" 2> "$CHECK_ERR"
  RC=$?
  if [ "$RC" -ne 0 ] && [ "$RC" -ne 1 ]; then
    bad check.clean "check-skill.py exited $RC: $(head -n 1 "$CHECK_ERR")"
  else
    # One TSV line per failing (file, rule): path, rule, count, baseline, status.
    python3 -I - "$RESULT" << 'PY' > "$FAILING" 2> /dev/null
import json, sys

with open(sys.argv[1]) as fh:
    data = json.load(fh)
for path, rules in sorted(data.get("files", {}).items()):
    for rule, info in rules.items():
        if info["status"] != "ok":
            print("\t".join([path, rule, str(info["count"]), str(info["baseline"]), info["status"]]))
PY
    if [ -s "$FAILING" ]; then
      while IFS="$(printf '\t')" read -r path rule count base status; do
        if [ "$status" = fell ]; then
          bad check.clean "$path $rule count $count, baseline $base — lower the baseline: run $UPDATE_CMD and stage .check-skill.json"
        else
          bad check.clean "$path $rule count $count, baseline $base — run check-skill.py --all --all-findings to list them"
        fi
      done < "$FAILING"
    elif [ "$RC" -ne 0 ]; then
      bad check.clean "check-skill.py exited $RC with no failing (file, rule) in its output"
    else
      ok check.clean "check-skill.py --all passes"
    fi
  fi
fi

section "3. Pre-commit hook"
HOOKED=0
if [ -d .husky ] && grep -rqF 'check-skill.py' .husky 2> /dev/null; then HOOKED=1; fi
if [ -f scripts/husky-pre-commit.local.sh ] && grep -qF 'check-skill.py' scripts/husky-pre-commit.local.sh; then HOOKED=1; fi
if [ "$HOOKED" = 1 ]; then
  ok hook.wired "a pre-commit hook calls check-skill.py"
else
  warn hook.wired "no file under .husky/ or scripts/husky-pre-commit.local.sh calls check-skill.py"
fi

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
    "tool": "verify-check-skill",
    # Bumped only when the SHAPE changes. A consumer pins this, not the set of ids.
    "schema": 1,
    "repo": root,
    "summary": {"pass": int(npass), "warn": int(nwarn), "fail": int(nfail)},
    "findings": findings,
}, indent=2, sort_keys=True))
PY
fi
if [ "$F" -gt 0 ]; then exit 1; fi
exit 0
