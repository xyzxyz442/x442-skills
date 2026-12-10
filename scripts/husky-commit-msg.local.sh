#!/usr/bin/env bash
# This repo's own commit-msg gates. scripts/husky.sh runs this file before commitlint, with the
# commit message file as $1; a non-zero exit stops the commit. Re-running setup-project-tooling
# never overwrites this file.
set -euo pipefail

# A commit message is public the moment it is pushed, and a force-push is the only way to take
# one back. Check it for foreign names and machine paths before it exists.
scripts/verify-standalone.sh --message "$1"
