#!/usr/bin/env bash
# verify-vault.sh — is this vault set up? (read-only)
#
# Each part of a vault has one owner, and most owners ship a verifier. This checks the parts that no
# other verifier knows, then runs those two and shows their failures and warnings.
#
# Usage: verify-vault.sh [VAULT]   (defaults to the current folder)
# Exit 0 when nothing failed, 1 otherwise.
set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
cd "${1:-$PWD}" 2> /dev/null || {
  echo "no such path: ${1:-}" >&2
  exit 1
}

P=0
F=0
W=0
ok() {
  printf '  [PASS] %s\n' "$1"
  P=$((P + 1))
}
bad() {
  printf '  [FAIL] %s\n' "$1"
  F=$((F + 1))
}
warn() {
  printf '  [warn] %s\n' "$1"
  W=$((W + 1))
}

# The other skills sit beside this one, with or without the prefix of an installed skill.
sibling() { # skill script
  local base
  for base in "$HERE/../../x442-$1" "$HERE/../../$1" "$(cd "$HERE" && pwd -P)/../../$1"; do
    [ -f "$base/scripts/$2" ] && {
      echo "$base/scripts/$2"
      return
    }
  done
}

TOOLING="$(sibling setup-project-tooling vault-tooling.py)"
if [ -z "$TOOLING" ]; then
  echo "setup-project-tooling is not installed beside this skill, or it is too old for a vault." >&2
  exit 1
fi
python3 -I "$TOOLING" . > /dev/null 2>&1
if [ $? -eq 3 ]; then
  echo "$PWD is not a vault, or it is inside another repo" >&2
  exit 1
fi

echo "Vault: $PWD"
if [ -f .claude-obsidian.json ]; then
  ok "claude-obsidian knows this vault"
else
  warn "no .claude-obsidian.json: adopt the vault with claude-obsidian:wiki"
fi
# The owner may describe the folders under any heading, so look for the folders and not for a title.
if grep -qF '.raw/' AGENTS.md 2> /dev/null && grep -qF 'wiki/' AGENTS.md; then
  ok "AGENTS.md describes the vault"
else
  bad "AGENTS.md does not describe the vault: add the sections of agents-vault-section.md"
fi
if grep -q 'secret-guard:begin' AGENTS.md 2> /dev/null; then
  ok "AGENTS.md has the secret rules"
else
  bad "the secret rules are missing: run setup-secret-guard on this vault"
fi
if grep -qE 'graph-hooks:begin|<!-- handoff' AGENTS.md 2> /dev/null; then
  warn "AGENTS.md has the block of a code graph or a handoff board, which a vault does not need"
else
  ok "no block for a code graph or a handoff board"
fi

# Run the verifier of another skill. Show what needs work, and count it.
include() { # skill script
  local script out
  script="$(sibling "$1" "$2")"
  if [ -z "$script" ]; then
    bad "$1 is not installed beside this skill"
    return
  fi
  out="$(bash "$script" "$PWD" 2>&1)"
  echo
  echo "$1"
  grep -E '^  \[(FAIL|warn)\]' <<< "$out"
  P=$((P + $(grep -c '^  \[PASS\]' <<< "$out")))
  W=$((W + $(grep -c '^  \[warn\]' <<< "$out")))
  F=$((F + $(grep -c '^  \[FAIL\]' <<< "$out")))
  # A verifier that stops early prints no summary. Silence is not a pass.
  grep -q '^Summary: ' <<< "$out" || bad "$2 did not finish"
}
include initial-project verify-initial-project.sh
include setup-project-tooling verify-project-tooling.sh

echo
echo "Summary: $P passed, $W warnings, $F failed"
[ "$F" -eq 0 ]
