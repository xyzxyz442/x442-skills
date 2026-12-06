#!/usr/bin/env bash
# verify-python-isolated.sh — every python3 one-liner in shipped shell runs with -I (read-only).
#
# `python3 -c CODE` and `python3 -` (program on stdin) put the working directory first on
# sys.path. A hook runs in the project directory, so a json.py planted there replaces the real
# module, and the hook silently decides nothing: the handoff edit gate emitted no deny, the
# delegate consent gate allowed a credential read. `-I` (isolated mode) leaves the working
# directory, PYTHON* variables and the user site off the path.
#
# Rule: in a shell script, a python3 call whose program is `-c` or `-` carries `-I` among its
# flags. `python3 FILE` puts FILE's own directory on the path instead; that is safe for a script
# shipped beside its skill, and a reviewer checks the one case this gate cannot see: a script
# written to a mktemp file, whose directory is the shared temp directory (run it with -I too).
#
# Scope: shell scripts under scripts/ and skills/*/*/scripts/. Selftests (*.selftest.sh) are out:
# they run in temp directories they create themselves.
#
# Usage: scripts/verify-python-isolated.sh [--staged] [PATH...]
#   --staged     check only files staged for commit (what the pre-commit hook runs)
#   PATH...      check only these paths (scope still applies)
#   (no args)    check every git-tracked file in scope
#
# Exit 0 clean, 1 on any violation.

set -euo pipefail

SCOPE='^(scripts/|skills/[^/]+/[^/]+/scripts/)'

case "${1:-}" in
  --staged) files="$(git diff --cached --name-only --diff-filter=ACMR)" ;;
  "") files="$(git ls-files)" ;;
  *) files="$(printf '%s\n' "$@")" ;;
esac

files="$(printf '%s\n' "$files" | grep -E "$SCOPE" | grep -v '\.selftest\.sh$' || true)"
[ -n "$files" ] || {
  echo "verify-python-isolated: nothing in scope"
  exit 0
}

printf '%s\n' "$files" | python3 -I -c '
import re, sys

# python3, then its flags, ending in -c or a lone - (program on stdin).
CALL = re.compile(r"\bpython3((?:\s+-[A-Za-z]+)*?)\s+-(?:c\b|(?=\s|$))")


def is_shell(path, first):
    if path.endswith(".py"):
        return False
    return path.endswith(".sh") or bool(re.match(r"#!.*\b(ba)?sh\b", first))


bad = 0
for path in sys.stdin.read().split():
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except (OSError, UnicodeDecodeError):
        continue
    if not is_shell(path, lines[0] if lines else ""):
        continue
    for n, line in enumerate(lines, 1):
        if line.strip().startswith("#"):
            continue
        for m in CALL.finditer(line):
            if "-I" not in m.group(1).split():
                print("  %s:%d  python3 one-liner without -I" % (path, n), file=sys.stderr)
                bad += 1

if bad:
    print("verify-python-isolated: %d violation(s). Rule: AGENTS.md house rules." % bad, file=sys.stderr)
    sys.exit(1)
print("verify-python-isolated: clean")
'
