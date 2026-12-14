#!/usr/bin/env bash
# Re-sync this repo's own governance install from the initial-project payload.
#
# .agents/governance/ and the governance block in AGENTS.md are this repo's install of
# skills/engineering/initial-project/assets/governance/. An edit on one side only is drift.
# verify-initial-project.sh reports it as a governance.drift warning, which stops nothing. This
# script wraps the installer, which is idempotent, so the list of files lives in one place.
#
# The payload is the source. To change a rule, edit it under assets/governance/, then run this.
#   bash scripts/sync-governance.sh          # write
#   bash scripts/sync-governance.sh --check  # report drift, write nothing (exit 1 if any)
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
INSTALL="$ROOT/skills/engineering/initial-project/scripts/install-governance.sh"

case "${1:-}" in
  "") exec bash "$INSTALL" "$ROOT" ;;
  --check) ;;
  *)
    echo "usage: sync-governance.sh [--check]" >&2
    exit 2
    ;;
esac

out="$(bash "$INSTALL" "$ROOT" --dry-run 2>&1)"
rc=$?
if [ "$rc" -ne 0 ]; then
  printf '%s\n' "$out"
  echo "sync-governance: the installer dry-run failed, exit $rc" >&2
  exit 2
fi
case "$out" in
  *"would:"*)
    printf '%s\n' "$out"
    echo "sync-governance: the governance install has drifted from the initial-project payload" >&2
    exit 1
    ;;
esac
echo "sync-governance: the governance install matches the payload"
