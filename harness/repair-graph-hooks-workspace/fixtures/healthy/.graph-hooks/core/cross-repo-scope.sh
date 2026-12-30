#!/usr/bin/env bash
# cross-repo-scope.sh — resolve the in-scope sibling repos this repo may READ.
# No stdin. stdout: one "alias<TAB>abs-path<TAB>stale" line per sibling whose graph can actually
# answer (stale is 1 when the sibling's graph.db predates its .git/HEAD, else 0).
# Prints nothing (exit 0) when this repo has no cross-repo scope — the same "silence means the
# feature is off" contract embed-provider.sh uses, so callers need no feature flag.
#
# The rules live in scope() in steer.py, which the pre-tool hooks call without a second process.
set -uo pipefail

python3 -I "$(dirname "$0")/steer.py" --scope 2> /dev/null || true
exit 0
