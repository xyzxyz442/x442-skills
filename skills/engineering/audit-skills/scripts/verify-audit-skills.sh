#!/usr/bin/env bash
# verify-audit-skills.sh — read-only check of the newest suite-audit snapshot and the accept file.
# Writes nothing, calls no LLM, uses no network.
#
#   verify-audit-skills.sh [DIR]                 DIR defaults to ~/.agents/audit
#   verify-audit-skills.sh [--audit-dir DIR]     the same
#
# Checks: the snapshot schema, all five parts present with a status, MCP entries holding only
# name, scope and transport, a reason on every accepted finding, and a valid decision on every
# seen.json entry (skipped when there is no seen.json). No snapshot is a skip, not a
# failure. Ends with "Summary: N passed, W warnings, F failed" and exits 1 on any FAIL.
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [ "$#" -ge 1 ] && [ "$1" != "--audit-dir" ]; then
  set -- --audit-dir "$1"
fi
exec python3 -I "$DIR/audit-skills.py" check "$@"
