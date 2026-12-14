#!/usr/bin/env bash
# verify-skill-routing.sh — read-only check that the skill routing render matches the
# .agents/skills.json cascade. Writes nothing, calls no LLM, uses no network.
#
#   verify-skill-routing.sh [REPO]          check the user target, every place, and REPO
#   verify-skill-routing.sh [--repo REPO]   the same
#
# REPO defaults to the git top level of the current folder, else the current folder.
# Ends with "Summary: N passed, W warnings, F failed" and exits 1 on any FAIL.
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [ "$#" -ge 1 ] && [ "$1" != "--repo" ]; then
  set -- --repo "$1"
fi
exec python3 -I "$DIR/skill-routing.py" check "$@"
