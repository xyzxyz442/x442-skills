#!/usr/bin/env bash
# Signed approvals (ADR 0031): `approve` writes and signs an `## Approval` section, and
# `verify-approval` checks the signer, the approved sections and the user-presence flag.
# Not run on its own — handoff.selftest.sh sources it, so it uses that suite's frozen payload
# ($SRC), its helpers (mkboard, hb, chk, chk_contains, insert_into_verify) and its counters.
# Run: bash handoff.selftest.sh
[ -n "${SRC:-}" ] && declare -F mkboard > /dev/null || {
  echo "approval.selftest.sh is sourced by handoff.selftest.sh — run that instead." >&2
  exit 2
}

printf '\napprove — a signed approval section (ADR 0031)\n'
AP="$(mkboard)"
APB="$AP/.agents/handoff"
APK="$(mktemp -d)"
ssh-keygen -q -t ed25519 -N '' -C alice -f "$APK/alice"
ssh-keygen -q -t ed25519 -N '' -C bob -f "$APK/bob"
printf 'alice namespaces="handoff-approval" %s\n' "$(cut -d' ' -f1,2 "$APK/alice.pub")" > "$APB/signers"
git -C "$AP" config gpg.format ssh
git -C "$AP" config user.signingkey "$APK/alice"
export HANDOFF_HANDLE=alice
ap_doc() { printf '%s/%s-handoff.md' "$APB" "$1"; }
ap_count() { grep -c "$2" "$1" | tr -d ' '; }

hb "$AP" new ap-case --title "Approval case" > /dev/null
hb "$AP" claim ap-case "drafting" > /dev/null
OUT="$(hb "$AP" approve ap-case --decision approve --note "ship it")"
RC=$?
APD="$(ap_doc ap-case)"
chk "approve exits zero" "0" "$RC"
chk "the doc has exactly one approval section" "1" "$(ap_count "$APD" '^## Approval$')"
chk "the section records the decision" "1" "$(ap_count "$APD" '^decision: approve$')"
chk "the section records the signer" "1" "$(ap_count "$APD" '^signer: alice$')"
chk "the section carries the signature" "1" "$(ap_count "$APD" '^-----BEGIN SSH SIGNATURE-----$')"
chk "the section sits above Activity" "yes" "$(awk '/^## Approval$/ { a = NR } /^## Activity$/ { b = NR } END { print (a && b && a < b) ? "yes" : "no" }' "$APD")"
chk_contains "the activity log records the approval" "$(sed -n '/^## Activity/,$p' "$APD")" "approval (approve) signed by alice"
chk_contains "the output shows what is signed before the touch" "$OUT" "About to sign: approve on ap-case-handoff"

printf '\napprove — every refusal leaves the doc unchanged\n'
hb "$AP" new ap-nolease --title "No lease" > /dev/null
cp "$(ap_doc ap-nolease)" "$APK/before"
chk_contains "approve needs the lease" "$(hb "$AP" approve ap-nolease --decision approve)" "claim it first"
chk "and the doc is unchanged" "same" "$(cmp -s "$APK/before" "$(ap_doc ap-nolease)" && echo same || echo changed)"

hb "$AP" new ap-refuse --title "Refusals" > /dev/null
hb "$AP" claim ap-refuse "drafting" > /dev/null
APR="$(ap_doc ap-refuse)"
cp "$APR" "$APK/before"
ap_same() { cmp -s "$APK/before" "$APR" && echo same || echo changed; }

chk_contains "a bad decision is refused" "$(hb "$AP" approve ap-refuse --decision yes)" "approve|approve-with-changes|reject"
chk "and the doc is unchanged" "same" "$(ap_same)"

git -C "$AP" config --unset user.signingkey
chk_contains "approve with no signing key is refused" "$(hb "$AP" approve ap-refuse --decision approve)" "no signing key"
chk "and the doc is unchanged" "same" "$(ap_same)"

git -C "$AP" config user.signingkey "$APK/bob"
chk_contains "a key not enrolled for the handle is refused" "$(hb "$AP" approve ap-refuse --decision approve)" "not enrolled for 'alice'"
chk "and the doc is unchanged" "same" "$(ap_same)"
git -C "$AP" config user.signingkey "$APK/alice"

mv "$APB/signers" "$APK/signers.aside"
chk_contains "approve with no signers file is refused" "$(hb "$AP" approve ap-refuse --decision approve)" "no signers file"
chk "and the doc is unchanged" "same" "$(ap_same)"
mv "$APK/signers.aside" "$APB/signers"

chk_contains "a note holding a credential is refused" \
  "$(hb "$AP" approve ap-refuse --decision approve --note "key AKIAIOSFODNN7EXAMPLE")" "aws-access-key-id"
chk "and the doc is unchanged" "same" "$(ap_same)"

printf '\napprove — note handling, re-approval, and close is not gated\n'
hb "$AP" approve ap-refuse --decision approve-with-changes --note "$(printf 'line one\nline: two')" > /dev/null
chk "a multi-line note folds to one line, colon kept" "1" "$(ap_count "$APR" '^note: line one line: two$')"
hb "$AP" approve ap-refuse --decision reject --note "on second thought" > /dev/null
chk "re-approving keeps one approval section" "1" "$(ap_count "$APR" '^## Approval$')"
chk "the new decision replaces the old one" "1" "$(ap_count "$APR" '^decision: reject$')"
chk "the activity log keeps both approvals" "2" "$(ap_count "$APR" 'signed by alice')"
chk_contains "close is not gated by an approval" \
  "$(hb "$AP" release ap-refuse --status done --verified-by "ran approval.selftest.sh, close case")" "ap-refuse-handoff → done, moved to archive/"
unset HANDOFF_HANDLE
