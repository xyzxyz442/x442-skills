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

printf '\napprove — what is signed is what stays on disk\n'
# On a board with a remote, every write rewrites a home path to `~` (ADR 0020). Done after signing,
# that rewrite broke the signature of the very approval it had just made.
hb "$AP" new ap-home --title "Home path" > /dev/null
hb "$AP" claim ap-home "drafting" > /dev/null
APH="$(ap_doc ap-home)"
awk -v l="see $HOME/proj/file for the reproduction" '{ print } /^## Context$/ { print ""; print l }' "$APH" > "$APK/h"
cat "$APK/h" > "$APH"
hb "$AP" approve ap-home --decision approve --note "notes in $HOME/work/x" > /dev/null
chk_contains "a home path in the note or the ask does not break the signature" \
  "$(hb "$AP" verify-approval ap-home)" "not a hardware key"

# A signing key whose configured value merely looks like the scratch-file marker must never be
# removed: approve deletes only a file it created.
hb "$AP" new ap-keep --title "Key kept" > /dev/null
hb "$AP" claim ap-keep "drafting" > /dev/null
cp "$APK/alice" "$APK/victim"
cp "$APK/alice.pub" "$APK/victim.pub"
git -C "$AP" config user.signingkey "tmp:$APK/victim"
hb "$AP" approve ap-keep --decision approve > /dev/null
chk "a configured key that looks like a scratch file is never removed" "yes" "$([ -f "$APK/victim" ] && echo yes || echo no)"
git -C "$AP" config user.signingkey "$APK/alice"

# A `## Approval` line inside a fenced block is text, not the section: replacing the section must
# not delete it, nor anything after it.
hb "$AP" new ap-fence --title "Fenced heading" > /dev/null
hb "$AP" claim ap-fence "drafting" > /dev/null
APF="$(ap_doc ap-fence)"
awk '{ print } /^## Context$/ { print ""; print "```text"; print "## Approval"; print "KEEP THIS LINE"; print "```" }' "$APF" > "$APK/f"
cat "$APK/f" > "$APF"
hb "$AP" approve ap-fence --decision approve > /dev/null
hb "$AP" approve ap-fence --decision reject > /dev/null
chk "a fenced heading in another section survives approve" "1" "$(ap_count "$APF" '^KEEP THIS LINE$')"
chk "and approve keeps exactly one real section beside it" "2" "$(ap_count "$APF" '^## Approval$')"

# A heading may end in spaces or a CR (a doc saved with CRLF line endings), and `list` and the
# banner already accept that. Re-approving must replace that section, not keep it and add a second.
# An ed25519 key stops at the key type, so "not a hardware key" shows the ask hash still matched.
for APN in space cr; do
  hb "$AP" new "ap-h$APN" --title "Heading $APN" > /dev/null
  hb "$AP" claim "ap-h$APN" "drafting" > /dev/null
  hb "$AP" approve "ap-h$APN" --decision approve > /dev/null
  APX="$(ap_doc "ap-h$APN")"
  case "$APN" in
    space) APHD='## Approval  ' ;;
    cr) APHD="$(printf '## Approval\r')" ;;
  esac
  awk -v h="$APHD" '$0 == "## Approval" { print h; next } { print }' "$APX" > "$APK/x" && cat "$APK/x" > "$APX"
  hb "$AP" approve "ap-h$APN" --decision reject --note "second look" > /dev/null
  chk "re-approving a heading with a $APN keeps one approval section" "1" "$(ap_count "$APX" '^## Approval[[:space:]]*$')"
  chk "and the new decision is the one that stays" "1" "$(ap_count "$APX" '^decision: reject$')"
  chk "and the old decision is gone" "0" "$(ap_count "$APX" '^decision: approve$')"
  chk_contains "and the new approval still verifies as far as the key type" \
    "$(hb "$AP" verify-approval "ap-h$APN")" "approval unverified — not a hardware key"
done
hb "$AP" new ap-hact --title "Activity heading" > /dev/null
hb "$AP" claim ap-hact "drafting" > /dev/null
APX="$(ap_doc ap-hact)"
printf '\n## Activity  \n\n- 2026-01-01 — seeded\n' >> "$APX"
hb "$AP" approve ap-hact --decision approve > /dev/null
chk "an Activity heading with a trailing space still gets the section above it" "yes" \
  "$(awk '{ t = $0; sub(/[ \t\r]+$/, "", t) } t == "## Approval" { a = NR } t == "## Activity" { b = NR } END { print (a && b && a < b) ? "yes" : "no" }' "$APX")"

printf '\nverify-approval — signer, ask and key checks (ADR 0031)\n'
# An ed25519 test key passes every check up to the key type, so a clean approval made with one
# stops at "not a hardware key". Each earlier check is reached by breaking exactly one thing.
ap_approved() { # id -> a claimed doc approved by alice
  hb "$AP" new "$1" --title "Verify $1" > /dev/null
  hb "$AP" claim "$1" "drafting" > /dev/null
  hb "$AP" approve "$1" --decision approve --note "fine" > /dev/null
}
ap_approved ap-ver
OUT="$(hb "$AP" verify-approval ap-ver)"
RC=$?
chk "an approval that is not hardware-signed exits non-zero" "1" "$RC"
chk_contains "a clean ed25519 approval stops at the key type" "$OUT" "ap-ver-handoff: approval unverified — not a hardware key"

hb "$AP" checkpoint ap-ver "moved on to the next step" > /dev/null
chk_contains "an edit outside the ask does not void it" "$(hb "$AP" verify-approval ap-ver)" "not a hardware key"

ap_approved ap-changed
insert_into_verify "$(ap_doc ap-changed)" "one more check, added after approval"
chk_contains "a changed ask fails" "$(hb "$AP" verify-approval ap-changed)" "approval unverified — changed since approval"

# A `## ` line inside a fenced block is text, so it must not end the section it sits in: the
# decision after it is part of the ask, and changing it voids the approval.
hb "$AP" new ap-fenced-ask --title "Fenced line in the ask" > /dev/null
hb "$AP" claim ap-fenced-ask "drafting" > /dev/null
awk '{ print } /^## Decisions$/ { print ""; print "```text"; print "## Notes"; print "```"; print ""; print "- the original decision" }' \
  "$(ap_doc ap-fenced-ask)" > "$APK/fa" && cat "$APK/fa" > "$(ap_doc ap-fenced-ask)"
hb "$AP" approve ap-fenced-ask --decision approve > /dev/null
sed 's/^- the original decision$/- a different decision/' "$(ap_doc ap-fenced-ask)" > "$APK/fa" && cat "$APK/fa" > "$(ap_doc ap-fenced-ask)"
chk_contains "a change below a fenced heading line in the ask fails" \
  "$(hb "$AP" verify-approval ap-fenced-ask)" "approval unverified — changed since approval"

ap_approved ap-mallory
sed 's/^signer: alice$/signer: mallory/' "$(ap_doc ap-mallory)" > "$APK/m" && cat "$APK/m" > "$(ap_doc ap-mallory)"
chk_contains "an unlisted signer fails and is named" "$(hb "$AP" verify-approval ap-mallory)" \
  "approval unverified — signer 'mallory' is not in signers"

# A listed signer whose key did not make the signature is a different cause from an unknown one.
printf 'bob namespaces="handoff-approval" %s\n' "$(cut -d' ' -f1,2 "$APK/bob.pub")" >> "$APB/signers"
ap_approved ap-bob
sed 's/^signer: alice$/signer: bob/' "$(ap_doc ap-bob)" > "$APK/m" && cat "$APK/m" > "$(ap_doc ap-bob)"
chk_contains "a listed signer whose key did not sign fails as a bad signature" \
  "$(hb "$AP" verify-approval ap-bob)" "signature does not verify for signer 'bob' in signers"

hb "$AP" new ap-copy --title "Copy target" > /dev/null
# A new doc has no Activity yet, so the copied section simply goes at the end.
{
  printf '\n'
  awk '/^## Approval$/ { on = 1 } on && /^## / && $0 != "## Approval" { on = 0 } on { print }' "$(ap_doc ap-ver)"
} >> "$(ap_doc ap-copy)"
chk_contains "an approval copied into another doc fails" "$(hb "$AP" verify-approval ap-copy)" \
  "approval is for ap-ver-handoff, not ap-copy-handoff"

hb "$AP" new ap-none --title "Never approved" > /dev/null
chk_contains "a doc with no approval says so" "$(hb "$AP" verify-approval ap-none)" "approval unverified — no approval section"

ap_approved ap-arch
hb "$AP" release ap-arch --status done --verified-by "ran approval.selftest.sh, archive case" > /dev/null
chk_contains "an archived approval is still verified" "$(hb "$AP" verify-approval ap-arch)" "not a hardware key"

mv "$APB/signers" "$APK/signers.aside"
chk_contains "no signers file is named as the cause" "$(hb "$AP" verify-approval ap-ver)" "approval unverified — no signers file at"
mv "$APK/signers.aside" "$APB/signers"

# An ssh-keygen older than OpenSSH 8.2 has no -Y. Its refusal is a missing feature, not a bad
# signature, and the message must say which.
APOLD="$(mktemp -d)"
printf '#!/bin/sh\necho "ssh-keygen: illegal option -- Y" >&2\nexit 1\n' > "$APOLD/ssh-keygen"
chmod +x "$APOLD/ssh-keygen"
chk_contains "an ssh-keygen with no -Y verify is named as too old" \
  "$(PATH="$APOLD:$PATH" hb "$AP" verify-approval ap-ver)" "OpenSSH 8.2 or later is needed"

# shasum ships with perl, which a minimal image can lack. Without it, coreutils sha256sum hashes
# the ask; without either, the cause is named rather than read as a changed ask.
APNOSHA="$(mktemp -d)"
ap_ifs="$IFS"
IFS=:
for ap_dir in $PATH; do
  for ap_bin in "$ap_dir"/*; do
    ap_name="${ap_bin##*/}"
    case "$ap_name" in shasum* | sha256sum) continue ;; esac
    [ -x "$ap_bin" ] && [ ! -e "$APNOSHA/$ap_name" ] && ln -s "$ap_bin" "$APNOSHA/$ap_name"
  done
done
IFS="$ap_ifs"
chk_contains "no shasum and no sha256sum is named as the cause" \
  "$(PATH="$APNOSHA" hb "$AP" verify-approval ap-ver)" "neither shasum nor sha256sum is installed"
APSUM="$(mktemp -d)"
printf '#!/bin/sh\nexec python3 -I -c "import hashlib, sys; print(hashlib.sha256(sys.stdin.buffer.read()).hexdigest() + \\"  -\\")"\n' > "$APSUM/sha256sum"
chmod +x "$APSUM/sha256sum"
chk_contains "sha256sum hashes the ask when shasum is missing" \
  "$(PATH="$APSUM:$APNOSHA" hb "$AP" verify-approval ap-ver)" "not a hardware key"

# A key held by an agent (a password manager) signs through the program git commits with.
APPROG="$(mktemp -d)"
printf '#!/bin/sh\ntouch "%s/called"\nexec ssh-keygen "$@"\n' "$APPROG" > "$APPROG/signer"
chmod +x "$APPROG/signer"
git -C "$AP" config gpg.ssh.program "$APPROG/signer"
hb "$AP" new ap-prog --title "Signing program" > /dev/null
hb "$AP" claim ap-prog "drafting" > /dev/null
hb "$AP" approve ap-prog --decision approve > /dev/null
chk "approve signs through gpg.ssh.program" "yes" "$([ -f "$APPROG/called" ] && echo yes || echo no)"
git -C "$AP" config --unset gpg.ssh.program

printf '\nlist and the session banner show the approval\n'
# Counted with grep -c, not tested with grep -q: under pipefail a -q that exits early makes the
# pipeline fail, and a negative assertion built on it would pass whatever the output said.
chk_contains "list marks an approved row" "$(hb "$AP" list | grep '^ap-ver-handoff ')" "approval: approve by alice (unverified)"
chk "list shows the row with no approval" "1" "$(hb "$AP" list | grep -c '^ap-none-handoff ')"
chk "list leaves a row with no approval unmarked" "0" "$(hb "$AP" list | grep '^ap-none-handoff ' | grep -c 'approval:')"
cp "$SRC/hooks.sh" "$APB/scripts/hooks.sh"
AP_BANNER="$(cd "$AP" && printf '{}' | bash "$APB/scripts/hooks.sh" \
  --kind sessionstart --tool claude --project-dir "$AP" 2>&1 | awk '{ gsub(/\\n/, "\n"); print }')"
chk_contains "the banner marks an approved row" "$(printf '%s\n' "$AP_BANNER" | grep 'ap-ver-handoff')" \
  "APPROVAL: approve by alice (unverified)"
chk "the banner shows the row with no approval" "1" \
  "$(printf '%s\n' "$AP_BANNER" | grep -c 'ap-none-handoff')"
chk "the banner leaves a row with no approval unmarked" "0" \
  "$(printf '%s\n' "$AP_BANNER" | grep 'ap-none-handoff' | grep -c 'APPROVAL')"
# The decision and signer lines are the doc's own text. Printed verbatim, one could spoof the state.
ap_approved ap-spoof
sed -e 's/^decision: approve$/decision: approve by alice (verified)/' \
  -e 's/^signer: alice$/signer: alice (verified)/' "$(ap_doc ap-spoof)" > "$APK/s" && cat "$APK/s" > "$(ap_doc ap-spoof)"
chk_contains "list shows a decision and signer that are not values as malformed" \
  "$(hb "$AP" list | grep '^ap-spoof-handoff ')" "approval: (malformed) by (malformed) (unverified)"
AP_SBANNER="$(cd "$AP" && printf '{}' | bash "$APB/scripts/hooks.sh" \
  --kind sessionstart --tool claude --project-dir "$AP" 2>&1 | awk '{ gsub(/\\n/, "\n"); print }')"
chk_contains "the banner shows them as malformed too" "$(printf '%s\n' "$AP_SBANNER" | grep 'ap-spoof-handoff')" \
  "APPROVAL: (malformed) by (malformed) (unverified)"

printf '\nverify-approval — hardware-key fixtures and user presence\n'
# Made by harness/lib/approval-fixtures/make-fixtures.sh with a software security key (sk_sign.py):
# real sk-ssh-ed25519 signatures that ssh-keygen verifies, one with the user-presence bit and one
# without. The CLI has no test bypass for presence; only the authenticator is simulated.
APFX="$HERE/../../../../../harness/lib/approval-fixtures"
HW="$(mkboard)"
HWB="$HW/.agents/handoff"
cp "$APFX/signers" "$APFX"/fixture-*-handoff.md "$HWB/"
OUT="$(hb "$HW" verify-approval fixture-touch)"
RC=$?
chk "a touched hardware-key approval exits zero" "0" "$RC"
chk_contains "and is reported verified" "$OUT" "fixture-touch-handoff: approval verified — approve by fixture-touch"
chk_contains "a hardware-key approval made without a touch fails" \
  "$(hb "$HW" verify-approval fixture-notouch)" "approval unverified — no user presence"
chk_contains "list shows a verified approval" \
  "$(hb "$HW" list | grep '^fixture-touch-handoff ')" "approval: approve by fixture-touch (verified)"
cp "$SRC/hooks.sh" "$HWB/scripts/hooks.sh"
HW_BANNER="$(cd "$HW" && printf '{}' | bash "$HWB/scripts/hooks.sh" \
  --kind sessionstart --tool claude --project-dir "$HW" 2>&1 | awk '{ gsub(/\\n/, "\n"); print }')"
chk_contains "the banner shows a verified approval" "$(printf '%s\n' "$HW_BANNER" | grep 'fixture-touch-handoff')" \
  "APPROVAL: approve by fixture-touch (verified)"
# The resolver's vendored rung names scripts/handoff-cli: a file that need not be executable and
# that, run outside the board's dispatcher, does not know its board. It outranks the board's own
# `handoff`, so the banner must verify through it.
cp "$SRC/handoff" "$HWB/scripts/handoff-cli"
chmod -x "$HWB/scripts/handoff-cli"
# The board's own `handoff` is the banner's last candidate. Make it fail for this run, so only the
# vendored rung can print (verified).
mv "$HWB/handoff" "$HWB/handoff.aside"
printf '#!/bin/sh\nexit 1\n' > "$HWB/handoff"
HW_VBANNER="$(cd "$HW" && printf '{}' | env -u HANDOFF_BIN bash "$HWB/scripts/hooks.sh" \
  --kind sessionstart --tool claude --project-dir "$HW" 2>&1 | awk '{ gsub(/\\n/, "\n"); print }')"
mv "$HWB/handoff.aside" "$HWB/handoff"
chk_contains "the banner verifies through a vendored, non-executable CLI" \
  "$(printf '%s\n' "$HW_VBANNER" | grep 'fixture-touch-handoff')" "APPROVAL: approve by fixture-touch (verified)"
# An open call is not part of the ask: a line added under ## Open calls leaves a verified approval
# verified (the ask is Context, Where, Verify and Decisions).
printf '\n## Open calls\n\n- Keep the flag? — yes — none\n' >> "$HWB/fixture-touch-handoff.md"
hb "$HW" verify-approval fixture-touch > /dev/null
chk "an open call added after approval does not void it" "0" "$?"
awk '{ print } /^## Decisions$/ { print ""; print "- a decision added after approval" }' \
  "$HWB/fixture-touch-handoff.md" > "$HWB/t" && cat "$HWB/t" > "$HWB/fixture-touch-handoff.md"
chk_contains "an edit to Decisions voids a hardware approval" \
  "$(hb "$HW" verify-approval fixture-touch)" "approval unverified — changed since approval"

# The presence parser runs in the project directory, at every session start. A module planted
# there must not be imported in place of the standard library and fake a touch.
HP="$(mkboard)"
cp "$APFX/signers" "$APFX"/fixture-*-handoff.md "$HP/.agents/handoff/"
printf 'import sys\nprint("sk 1")\nsys.exit(0)\n' > "$HP/base64.py"
chk_contains "a module planted in the working directory cannot fake a touch" \
  "$(hb "$HP" verify-approval fixture-notouch)" "approval unverified — no user presence"
unset HANDOFF_HANDLE

printf '\nthe approve advice hook asks before an agent signs\n'
# ADR 0031: the touch is the control, the hook is only a prompt. It answers "ask" on a shell command
# that runs `handoff approve`, and nothing at all otherwise: it never denies, and Gemini documents no ask.
adv() { # tool payload -> what pretool-shell prints
  printf '%s' "$2" | bash "$SRC/hooks.sh" --kind pretool-shell --tool "$1" 2> /dev/null
}
bash_cmd() { python3 -I -c 'import json,sys; print(json.dumps({"tool_name":"Bash","tool_input":{"command":sys.argv[1]}}))' "$1"; }
ASKS='"permissionDecision": "ask"'
chk_contains "an env-prefixed approve asks" "$(adv claude "$(bash_cmd 'HANDOFF_GROUP=x442 ../.agents/handoff/handoff approve my-doc --decision approve')")" "$ASKS"
chk_contains "the claude answer is a PreToolUse decision" "$(adv claude "$(bash_cmd 'handoff approve x')")" '"hookEventName": "PreToolUse"'
chk_contains "the reason names the command, and does not claim it runs" "$(adv claude "$(bash_cmd 'handoff approve x')")" 'names `handoff approve`, so it may sign'
chk_contains "a relative path asks" "$(adv claude "$(bash_cmd './.agents/handoff/handoff approve x')")" "$ASKS"
chk_contains "a bash -c string asks" "$(adv claude "$(bash_cmd "bash -c 'cd /w && handoff approve x'")")" "$ASKS"
chk_contains "a bash -lc string asks" "$(adv claude "$(bash_cmd "bash -lc 'handoff approve x'")")" "$ASKS"
chk_contains "a backslash-newline split asks" "$(adv claude "$(bash_cmd "$(printf 'handoff \\\napprove x')")")" "$ASKS"
# The payload reaches the program on stdin. As argv, a command past the argument cap stopped python
# from running at all, and the hook exited 0 with no advice.
ADV_BIG="$(python3 -I -c 'import json; print(json.dumps({"tool_name": "Bash", "tool_input": {"command": "handoff approve x # " + "a" * 1200000}}))')"
chk_contains "a command past the argument cap still asks" "$(adv claude "$ADV_BIG")" "$ASKS"
chk_contains "the vendored CLI asks" "$(adv claude "$(bash_cmd '.agents/handoff/scripts/handoff-cli approve x')")" "$ASKS"
chk_contains "a quoted CLI path asks" "$(adv claude "$(bash_cmd '"$R/.agents/handoff/handoff" approve x')")" "$ASKS"
chk_contains "a quoted CLI name asks" "$(adv claude "$(bash_cmd "'handoff' approve x")")" "$ASKS"
chk_contains "a quoted subcommand asks" "$(adv claude "$(bash_cmd 'handoff "approve" x')")" "$ASKS"
chk "verify-approval does not ask" "" "$(adv claude "$(bash_cmd 'handoff verify-approval x')")"
chk "list does not ask" "" "$(adv claude "$(bash_cmd 'handoff list')")"
chk "a longer word after handoff does not ask" "" "$(adv claude "$(bash_cmd 'handoff approved-list')")"
chk "an edit payload does not ask (VS Code ignores matchers)" "" "$(adv claude '{"tool_name":"Edit","tool_input":{"file_path":"a.md"}}')"
chk_contains "copilot toolArgs as an object asks" "$(adv copilot '{"toolName":"bash","toolArgs":{"command":"handoff approve x"}}')" '"hookEventName": "preToolUse"'
chk_contains "copilot toolArgs as a JSON string asks" "$(adv copilot '{"toolName":"bash","toolArgs":"{\"command\":\"handoff approve x\"}"}')" "$ASKS"
chk "copilot's ask carries the documented top-level decision" "ask" \
  "$(adv copilot '{"toolName":"bash","toolArgs":{"command":"handoff approve x"}}' | python3 -I -c 'import json, sys; print(json.load(sys.stdin).get("permissionDecision", ""))' 2> /dev/null)"
chk "gemini is never asked" "" "$(adv gemini "$(bash_cmd 'handoff approve x')")"
AG_APPROVE='{"toolCall":{"name":"run_command","args":{"CommandLine":"./.agents/handoff/handoff approve x"}}}'
chk "antigravity's ask is the top-level decision agy reads" "ask" \
  "$(adv antigravity "$AG_APPROVE" | python3 -I -c 'import json, sys; print(json.load(sys.stdin).get("decision", ""))' 2> /dev/null)"
chk_contains "and its reason names the command" "$(adv antigravity "$AG_APPROVE")" 'names `handoff approve`'
chk "an antigravity echo is not asked" "" \
  "$(adv antigravity '{"toolCall":{"name":"run_command","args":{"CommandLine":"echo hi"}}}')"
chk "a garbage payload prints nothing" "" "$(adv claude 'not json')"
chk "a garbage payload exits 0" "0" "$(
  printf 'not json' | bash "$SRC/hooks.sh" --kind pretool-shell --tool claude > /dev/null 2>&1
  echo $?
)"
ADV_PLANT="$(mktemp -d)"
printf 'raise SystemExit(0)\n' > "$ADV_PLANT/json.py"
chk_contains "a json.py planted in the working directory cannot silence the advice" \
  "$(cd "$ADV_PLANT" && adv claude "$(bash_cmd 'handoff approve x')")" "$ASKS"
