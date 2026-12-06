#!/usr/bin/env bash
# Generator for the security-key approval fixtures (ADR 0031). Writes, beside this script:
#   fixture-touch-handoff.md    approved, signed with the user-presence bit set   -> verifies
#   fixture-notouch-handoff.md  approved, signed without the user-presence bit    -> "no user presence"
#   signers                     enrols both security keys for the approval namespace
#
# No authenticator is needed. sk_sign.py is a software security key: it makes the same
# `sk-ssh-ed25519@openssh.com` signature an authenticator makes, with the flags byte chosen, and
# `ssh-keygen -Y verify` checks it exactly as it checks a hardware one. The CLI is not changed and
# has no test bypass; only the authenticator is simulated, as OpenSSH's regress suite does with
# sk-dummy.
#
# How: the real `handoff approve` signs each doc with a throwaway ed25519 key, so the section's
# format comes from the CLI itself. The six signed lines are then re-signed with the software
# security key, and that signature and its public key replace the ed25519 ones.
#
# Run from the repo root (needs uv, which fetches `cryptography`):
#   bash harness/lib/approval-fixtures/make-fixtures.sh
# Re-run when the approval section format or the doc template changes. The scratch directory is
# left for the OS to clear; nothing outside it and this folder is written.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PAYLOAD="$(cd "$HERE/../../../skills/engineering/setup-handoff/scripts/payload" && pwd)"
ASSETS="$(cd "$PAYLOAD/../../assets" && pwd)"
W="$(mktemp -d)"
sk() { uv run -q --no-project --with cryptography python3 "$HERE/sk_sign.py" "$@"; }

R="$W/repo"
B="$R/.agents/handoff"
git init -q "$R"
git -C "$R" config user.email "fixture@example.com"
git -C "$R" config user.name "fixture"
git -C "$R" remote add origin "git@github.com:acme/acme-api.git"
printf 'x\n' > "$R/README.md"
git -C "$R" add -A
git -C "$R" commit -qm "initial commit"
mkdir -p "$B/scripts" "$B/templates" "$B/archive"
cp "$PAYLOAD/handoff" "$B/handoff"
cp "$PAYLOAD/config.sh" "$B/scripts/config.sh"
cp "$ASSETS"/handoff-*-template.md "$B/templates/"
chmod +x "$B/handoff"
git -C "$R" config gpg.format ssh

: > "$HERE/signers"
for k in touch notouch; do
  h="fixture-$k"
  ssh-keygen -q -t ed25519 -N '' -C "$h" -f "$W/$k"
  printf '%s namespaces="handoff-approval" %s\n' "$h" "$(cut -d' ' -f1,2 "$W/$k.pub")" > "$B/signers"
  git -C "$R" config user.signingkey "$W/$k"
  (
    cd "$R"
    export HANDOFF_SESSION_ID="fixture-gen" HANDOFF_HANDLE="$h"
    ./.agents/handoff/handoff new "$h" --title "Approval fixture ($k)" > /dev/null
    ./.agents/handoff/handoff claim "$h" "generating the fixture" > /dev/null
    ./.agents/handoff/handoff approve "$h" --decision approve --note "fixture" > /dev/null 2>&1
  )
  doc="$B/$h-handoff.md"
  # The six signed lines, exactly as approve wrote them.
  awk '/^## Approval$/ { on = 1; next } on && /^## / { on = 0 } on && /^(id|decision|signer|time|sections|note):/' \
    "$doc" > "$W/$k.msg"
  flags=0x00
  [ "$k" = touch ] && flags=0x01
  sk keygen "$W/$k.sk"
  sk sign "$W/$k.sk" handoff-approval "$flags" < "$W/$k.msg" > "$W/$k.sig"
  printf '%s namespaces="handoff-approval" %s\n' "$h" "$(sk pubkey "$W/$k.sk")" >> "$HERE/signers"
  # Swap the ed25519 signature in the section for the security-key one.
  awk -v sf="$W/$k.sig" '
    /^## Approval$/ { sec = 1 }
    sec && /^```text$/ { print; while ((getline line < sf) > 0) print line; skip = 1; next }
    skip && /^```$/ { skip = 0; sec = 0 }
    skip { next }
    { print }
  ' "$doc" > "$HERE/$h-handoff.md"
done
echo "Wrote $HERE/signers and the two fixture docs. Run the handoff selftest next."
