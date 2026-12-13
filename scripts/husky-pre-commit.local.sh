#!/usr/bin/env bash
# This repo's own pre-commit gates. scripts/husky.sh (the setup-project-tooling asset, kept
# byte-identical) runs this file before lint-staged, and a non-zero exit stops the commit.
set -euo pipefail

fail() {
  echo "Error: $1" >&2
  exit 1
}

# The standalone rule is a hard gate, not a lint: a foreign-project reference that reaches
# main is a path that breaks on every other machine. Staged files only, so the hook stays fast.
echo "husky: verify-standalone"
scripts/verify-standalone.sh --staged

# Shipped tooling may only `rm -f` a named file it created; never a recursive delete (ADR 0028).
echo "husky: verify-no-rm"
scripts/verify-no-rm.sh --staged

echo "husky: verify-python-isolated"
scripts/verify-python-isolated.sh --staged

echo "husky: check-skill --staged"
check_status=0
python3 -I skills/engineering/check-skill/scripts/check-skill.py --staged || check_status=$?
case "$check_status" in
  0) ;;
  1) fail "check-skill found a change against the baseline (see above)." ;;
  *) fail "check-skill could not run, exit $check_status: a usage or config error (see above)." ;;
esac

# A payload edit must move that skill's payload.version. Nothing else catches this: the fixture
# check below compares fixtures against the payload, and no fixture carries the CLI, so a
# CLI-only edit drifts nothing and passes every other gate. Staged set, because the bump has to
# be staged with the change that needs it — the same discipline the fixture check already forces.
echo "husky: verify-payload-version --staged"
scripts/verify-payload-version.sh --staged \
  || fail "a payload changed without its payload.version bump (see above)."

# Harness fixture boards mirror setup-handoff's payload. Three payload bumps in a row shipped
# without the mirrors, and the graders were the first thing to notice. Whole tree, not staged
# files: a bump to payload.version is what makes every fixture stale, and the fixtures are not
# what is staged. Quiet on pass; the full drift list only when it refuses.
echo "husky: sync-fixture-boards --check"
if ! drift="$(bash scripts/sync-fixture-boards.sh --check 2>&1)"; then
  printf '%s\n' "$drift"
  fail "fixture boards have drifted from the payload — run: bash scripts/sync-fixture-boards.sh"
fi
printf '%s\n' "$drift" | tail -1

# .agents/governance/ and the AGENTS.md governance block are this repo's install of the
# initial-project payload. verify-initial-project.sh only warns on drift, so gate it here.
echo "husky: sync-governance --check"
if ! drift="$(bash scripts/sync-governance.sh --check 2>&1)"; then
  printf '%s\n' "$drift"
  fail "the governance install has drifted — edit the payload under skills/engineering/initial-project/assets/governance/, then run: bash scripts/sync-governance.sh"
fi
printf '%s\n' "$drift" | tail -1
