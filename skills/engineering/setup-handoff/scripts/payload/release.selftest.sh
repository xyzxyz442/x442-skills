#!/usr/bin/env bash
# Release and lease cases for the handoff CLI: claim's expired-lease takeover, release's holder
# gate (ADR 0027), reopening an archived doc, blocked_on clearing, and formatter-wrapped rosters.
# Also the overflow for sections added after handoff.selftest.sh outgrew Prettier's shell
# parser: `new` refusing a flag-shaped id.
# Not run on its own — handoff.selftest.sh sources it, so it uses that suite's frozen payload
# ($SRC), its helpers (mkboard, hb, chk, chk_contains, now) and its pass/fail counters.
# Run: bash handoff.selftest.sh
[ -n "${SRC:-}" ] && declare -F mkboard > /dev/null || {
  echo "release.selftest.sh is sourced by handoff.selftest.sh — run that instead." >&2
  exit 2
}

printf '\nclaim takes over an expired lease without a reap in between\n'
# `claim` reads `expired` and is documented to take the lease over, but the lock directory of an
# expired lease is still on disk, so the atomic `mkdir` failed and the takeover branch was
# unreachable until something ran `reap --force`. Within one session nothing does.
EX="$(mkboard)"
EXB="$EX/.agents/handoff"
hb "$EX" new ex-case --title "Expired takeover" > /dev/null
HANDOFF_SESSION_ID=sess-a hb "$EX" claim ex-case "A working" > /dev/null
grep -v '^expires=' "$EXB/.locks/ex-case-handoff/owner" > "$EXB/.locks/ex-case-handoff/owner.t"
printf 'expires=1\n' >> "$EXB/.locks/ex-case-handoff/owner.t"
mv "$EXB/.locks/ex-case-handoff/owner.t" "$EXB/.locks/ex-case-handoff/owner"
OUT="$(HANDOFF_SESSION_ID=sess-b hb "$EX" claim ex-case "B taking over")"
chk_contains "an expired lease is taken over by claim" "$OUT" "Took over an EXPIRED lease"
chk "the lease now records the new session" "sess-b" "$(sed -n 's/^session=//p' "$EXB/.locks/ex-case-handoff/owner")"
chk "the new lease is live" "yes" \
  "$([ "$(sed -n 's/^expires=//p' "$EXB/.locks/ex-case-handoff/owner")" -gt "$(now)" ] && echo yes || echo no)"
chk "no takeover mutex is left behind" "no" "$([ -e "$EXB/.locks/.takeover-ex-case-handoff" ] && echo yes || echo no)"
chk_contains "a live lease still refuses a claim" "$(HANDOFF_SESSION_ID=sess-c hb "$EX" claim ex-case "C")" "CLAIMED by"
chk "and leaves the holder in place" "sess-b" "$(sed -n 's/^session=//p' "$EXB/.locks/ex-case-handoff/owner")"

printf '\nrelease honours the lease holder (ADR 0027)\n'
RL="$(mkboard)"
RLB="$RL/.agents/handoff"
hb "$RL" new rl-case --title "Release gate" > /dev/null
HANDOFF_SESSION_ID=sess-a hb "$RL" claim rl-case "A working" > /dev/null
OUT="$(HANDOFF_SESSION_ID=sess-b hb "$RL" release rl-case --status open)"
chk_contains "a non-holder cannot release a live lease" "$OUT" "only its holder can release it"
chk "the holder's lock is untouched" "sess-a" "$(sed -n 's/^session=//p' "$RLB/.locks/rl-case-handoff/owner" 2> /dev/null)"
OUT="$(HANDOFF_SESSION_ID=sess-b hb "$RL" release rl-case --status done --verified-by "B checked file.sh:1")"
chk_contains "nor close it done" "$OUT" "only its holder can release it"
chk "and the doc stays live" "yes" "$([ -f "$RLB/rl-case-handoff.md" ] && echo yes || echo no)"
OUT="$(HANDOFF_SESSION_ID=sess-a hb "$RL" release rl-case --status open)"
chk_contains "the holder releases normally" "$OUT" "Released rl-case-handoff → open"
chk "and the lock is gone" "no" "$([ -d "$RLB/.locks/rl-case-handoff" ] && echo yes || echo no)"
# The same cases `claim` takes over: an expired lease, or none at all.
HANDOFF_SESSION_ID=sess-a hb "$RL" claim rl-case "A again" > /dev/null
grep -v '^expires=' "$RLB/.locks/rl-case-handoff/owner" > "$RLB/.locks/rl-case-handoff/owner.t"
printf 'expires=1\n' >> "$RLB/.locks/rl-case-handoff/owner.t"
mv "$RLB/.locks/rl-case-handoff/owner.t" "$RLB/.locks/rl-case-handoff/owner"
OUT="$(HANDOFF_SESSION_ID=sess-b hb "$RL" release rl-case --status open)"
chk_contains "an expired lease can be released by anyone" "$OUT" "Released rl-case-handoff → open"
OUT="$(HANDOFF_SESSION_ID=sess-b hb "$RL" release rl-case --status done --verified-by "B checked file.sh:1")"
chk_contains "an unleased doc can be closed by anyone" "$OUT" "moved to archive/"
OUT="$(HANDOFF_SESSION_ID=sess-c hb "$RL" release rl-case --status done --verified-by "C checked file.sh:2")"
chk_contains "a done doc cannot be closed again" "$OUT" "already done"
chk "and its verified_by is unchanged" "B checked file.sh:1" "$(sed -n 's/^verified_by: "\(.*\)"$/\1/p' "$RLB/archive/rl-case-handoff.md")"
# Advisory mode: a lease claimed with no session id proves nobody, so it cannot refuse anybody either.
hb "$RL" new rl-adv --title "Advisory release" > /dev/null
(cd "$RL" && env -u HANDOFF_SESSION_ID -u CLAUDE_SESSION_ID -u CLAUDE_CODE_SESSION_ID -u ANTIGRAVITY_CONVERSATION_ID ./.agents/handoff/handoff claim rl-adv "advisory" > /dev/null 2>&1)
OUT="$(cd "$RL" && env -u HANDOFF_SESSION_ID -u CLAUDE_SESSION_ID -u CLAUDE_CODE_SESSION_ID -u ANTIGRAVITY_CONVERSATION_ID ./.agents/handoff/handoff release rl-adv --status open 2>&1)"
chk_contains "an advisory holder can still release their own lease" "$OUT" "Released rl-adv-handoff → open"
# A session-less caller cannot release a lease that DOES record a session — and is told why.
HANDOFF_SESSION_ID=sess-a hb "$RL" claim rl-adv "A" > /dev/null
OUT="$(cd "$RL" && env -u HANDOFF_SESSION_ID -u CLAUDE_SESSION_ID -u CLAUDE_CODE_SESSION_ID -u ANTIGRAVITY_CONVERSATION_ID ./.agents/handoff/handoff release rl-adv --status open 2>&1)"
chk_contains "a session-less caller is refused a session-held lease" "$OUT" "only its holder can release it"
chk_contains "and is told how to prove ownership" "$OUT" "HANDOFF_SESSION_ID"
HANDOFF_SESSION_ID=sess-a hb "$RL" release rl-adv --status open > /dev/null

printf '\nrelease --status open on an archived doc reopens it\n'
OUT="$(HANDOFF_SESSION_ID=sess-c hb "$RL" release rl-case --status open "reopening")"
chk_contains "reopening an archived doc says so" "$OUT" "reopened"
chk "the doc is back in the live directory" "yes" "$([ -f "$RLB/rl-case-handoff.md" ] && echo yes || echo no)"
chk "and gone from archive/" "no" "$([ -f "$RLB/archive/rl-case-handoff.md" ] && echo yes || echo no)"
chk "its status is open" "open" "$(sed -n 's/^status: //p' "$RLB/rl-case-handoff.md" | head -1)"
chk_contains "list shows it again" "$(hb "$RL" list)" "rl-case-handoff"
chk_contains "the reopen is in the Activity log" "$(cat "$RLB/rl-case-handoff.md")" "reopened from archive"
# A reopened doc is live work again, so the closure's stamps go: left in place, an open or blocked
# doc still claimed a verification it no longer has. The first closure survives in Activity.
chk "a reopen drops the closure's verified_by" "0" "$(grep -c '^verified_by:' "$RLB/rl-case-handoff.md" | tr -d ' ')"
chk "and its verified_at" "0" "$(grep -c '^verified_at:' "$RLB/rl-case-handoff.md" | tr -d ' ')"
chk_contains "the first closure stays in the Activity log" "$(cat "$RLB/rl-case-handoff.md")" "verified against live code by"
# The reported sequence: a session unaware of the closure releases the done doc as blocked.
hb "$RL" new rl-blk --title "Blocked reopen" > /dev/null
HANDOFF_SESSION_ID=sess-a hb "$RL" release rl-blk --status done --verified-by "A checked file.sh:5" > /dev/null
OUT="$(HANDOFF_SESSION_ID=sess-b hb "$RL" release rl-blk --status blocked --blocked-on "external: vendor")"
chk_contains "a blocked release on a done doc reopens it" "$OUT" "reopened"
chk "the blocked doc is back in the live directory" "yes" "$([ -f "$RLB/rl-blk-handoff.md" ] && echo yes || echo no)"
chk "its status is blocked" "blocked" "$(sed -n 's/^status: //p' "$RLB/rl-blk-handoff.md" | head -1)"
chk "and it carries no verified_by" "0" "$(grep -c '^verified_by:' "$RLB/rl-blk-handoff.md" | tr -d ' ')"
chk "nor verified_at" "0" "$(grep -c '^verified_at:' "$RLB/rl-blk-handoff.md" | tr -d ' ')"
# The orphan the bug left behind: archived, but no longer done.
hb "$RL" new rl-orphan --title "Orphan" > /dev/null
hb "$RL" release rl-orphan --status done --verified-by "checked file.sh:3" > /dev/null
sed 's/^status: done$/status: open/' "$RLB/archive/rl-orphan-handoff.md" > "$RLB/archive/rl-orphan.t"
mv "$RLB/archive/rl-orphan.t" "$RLB/archive/rl-orphan-handoff.md"
hb "$RL" release rl-orphan --status open > /dev/null
chk "an archived doc that is not done is moved back too" "yes" "$([ -f "$RLB/rl-orphan-handoff.md" ] && echo yes || echo no)"

printf '\nrelease clears blocked_on once the doc is no longer blocked\n'
BO="$(mkboard)"
BOB="$BO/.agents/handoff"
hb "$BO" new bo-case --title "Blocked case" > /dev/null
hb "$BO" new bo-dep --title "Dependency" > /dev/null
hb "$BO" release bo-case --status blocked --blocked-on bo-dep > /dev/null
chk "blocked_on is recorded" "bo-dep-handoff" "$(sed -n 's/^blocked_on: //p' "$BOB/bo-case-handoff.md")"
hb "$BO" release bo-case --status open > /dev/null
chk "an open release clears blocked_on" "" "$(sed -n 's/^blocked_on:[[:space:]]*//p' "$BOB/bo-case-handoff.md")"
chk "and drops the key rather than leaving it empty" "0" "$(grep -c '^blocked_on:' "$BOB/bo-case-handoff.md" | tr -d ' ')"
hb "$BO" release bo-case --status blocked --blocked-on bo-dep > /dev/null
hb "$BO" release bo-case --status done --verified-by "checked file.sh:4" > /dev/null
chk "a done release clears it too" "0" "$(grep -c '^blocked_on:' "$BOB/archive/bo-case-handoff.md" | tr -d ' ')"
OUT="$(hb "$BO" release bo-dep --status blocked --blocked-on "")"
chk "an empty --blocked-on does not crash the CLI" "no" "$(printf '%s' "$OUT" | grep -q 'parameter null' && echo yes || echo no)"
chk_contains "it is refused with a reason" "$OUT" "--blocked-on needs a value"
chk_contains "an empty --status is refused with a reason" "$(hb "$BO" release bo-dep --status "")" "--status needs a value"

printf '\na multi-line children list (as Prettier writes it) still reads as the roster\n'
ML="$(mkboard)"
MLB="$ML/.agents/handoff"
hb "$ML" new ml-one --title "One" > /dev/null
hb "$ML" new ml-two --title "Two" > /dev/null
hb "$ML" new ml-three --title "Three" > /dev/null
hb "$ML" new ml-bundle --orchestrator --children ml-one,ml-two,ml-three --title "ML bundle" > /dev/null
MLDOC="$MLB/ml-bundle-handoff.md"
awk '/^children:/ { print "children:"; print "  ["; print "    ml-one-handoff,"; print "    ml-two-handoff,"; print "    ml-three-handoff,"; print "  ]"; next } { print }' "$MLDOC" > "$MLDOC.t" && mv "$MLDOC.t" "$MLDOC"
chk_contains "list counts every child of a wrapped roster" "$(hb "$ML" list | grep '^ml-bundle-handoff ')" "0/3"
chk_contains "children lists the last child of a wrapped roster" "$(hb "$ML" children ml-bundle)" "ml-three-handoff"
chk_contains "a wrapped bundle with open children still refuses done" "$(hb "$ML" release ml-bundle --status done)" "outstanding children"
hb "$ML" new ml-four --title "Four" > /dev/null
hb "$ML" children add ml-bundle ml-four > /dev/null
chk "rewriting a wrapped roster leaves no stray lines" "0" "$(sed -n '2,/^---$/p' "$MLDOC" | grep -c '^[[:space:]]' | tr -d ' ')"
chk_contains "and the rewritten roster has all four" "$(sed -n 's/^children: //p' "$MLDOC")" "ml-four-handoff"
chk_contains "list counts the new child" "$(hb "$ML" list | grep '^ml-bundle-handoff ')" "0/4"
# Block style is the other shape a YAML formatter may emit.
awk '/^children:/ { print "children:"; print "  - ml-one-handoff"; print "  - ml-two-handoff"; next } { print }' "$MLDOC" > "$MLDOC.t" && mv "$MLDOC.t" "$MLDOC"
chk_contains "a block-style roster is read too" "$(hb "$ML" list | grep '^ml-bundle-handoff ')" "0/2"

printf '\nnew — help and dash-led ids\n'
# `new` took $1 as the id with no check, so `handoff new --help` slugified the flag to `help` and
# filed a real doc (plus a regenerated INDEX.md) on the board. Reading the usage must be free.
NH="$(mkboard)"
NHB="$NH/.agents/handoff"
NH_BEFORE="$(ls -A "$NHB")"
for NH_FLAG in --help -h; do
  NH_OUT="$(hb "$NH" new "$NH_FLAG")"
  NH_RC=$?
  chk "new $NH_FLAG exits 0" "0" "$NH_RC"
  chk_contains "new $NH_FLAG prints the usage" "$NH_OUT" "usage: handoff new <id>"
done
chk "new --help files no help doc" "no" "$([ -e "$NHB/help-handoff.md" ] && echo yes || echo no)"
chk "new --help and -h leave the board untouched" "$NH_BEFORE" "$(ls -A "$NHB")"
for NH_BAD in -foo --title; do
  NH_OUT="$(hb "$NH" new "$NH_BAD" x)"
  NH_RC=$?
  chk "new $NH_BAD as the id is refused" "1" "$NH_RC"
  chk_contains "new $NH_BAD as the id names the usage" "$NH_OUT" "usage: handoff new <id>"
done
chk "a dash-led id files nothing" "$NH_BEFORE" "$(ls -A "$NHB")"
hb "$NH" new help-ok --title "Still works" > /dev/null
chk "a plain id still creates its doc" "yes" "$([ -f "$NHB/help-ok-handoff.md" ] && echo yes || echo no)"

printf '\nthe edit gate reads a doc'"'"'s lease from the section the doc lives in\n'
# A subfolder board keeps one .locks per section. The gate looked only in the SESSION's section, so
# a lease claimed with HANDOFF_GROUP=<other> still refused the holder's edit of that doc.
XS="$(mkshared_grouped)"
cp "$SRC/hooks.sh" "$XS/scripts/hooks.sh"
# The gate fails open when no CLI rung resolves, and mkshared's root `handoff` is not a rung. Vendor
# one, as a real install does: without it these cases pass only on a machine whose user-level CLI
# (~/.local/share/handoff) happens to exist, and every CI runner reads "allow" for every deny.
cp "$SRC/handoff" "$XS/scripts/handoff-cli"
XS="$(cd "$XS" && pwd -P)"
xs_gate() { # session doc-path -> "allow", or the deny payload; the hook runs as section alpha
  local out
  out="$(printf '{"session_id":"%s","tool_name":"Edit","tool_input":{"file_path":"%s"}}' "$1" "$2" \
    | HANDOFF_GROUP=alpha bash "$XS/scripts/hooks.sh" --kind pretool-edit --tool claude 2> /dev/null)"
  case "$out" in *'"deny"'*) printf '%s' "$out" ;; *) echo allow ;; esac
}
XS_B="$XS/beta/b-work-handoff.md"
XS_OUT="$(xs_gate xs-sess "$XS_B")"
chk_contains "an unclaimed doc in another section is refused" "$XS_OUT" "do not hold the lease"
chk_contains "and the claim it suggests names that section" "$XS_OUT" "HANDOFF_GROUP=beta"
HANDOFF_SESSION_ID=xs-sess HANDOFF_GROUP=beta "$XS/handoff" claim b-work "cross-section" > /dev/null 2>&1
chk "the lease is in beta's own locks" "xs-sess" \
  "$(sed -n 's/^session=//p' "$XS/beta/.locks/b-work-handoff/owner")"
chk "its holder may edit the doc from a session in another section" "allow" "$(xs_gate xs-sess "$XS_B")"
chk_contains "another session is still refused by beta's lease" "$(xs_gate xs-other "$XS_B")" "CLAIMED by"
HANDOFF_SESSION_ID=xs-sess HANDOFF_GROUP=alpha "$XS/handoff" claim a-work "home" > /dev/null 2>&1
chk "a doc in the session's own section is still gated by its own lease" "allow" \
  "$(xs_gate xs-sess "$XS/alpha/a-work-handoff.md")"
chk_contains "and its claim hint carries no section override" "$(xs_gate xs-sess "$XS/alpha/a-more-handoff.md")" \
  "handoff claim a-more-handoff"
# A hook runs in the project directory. `python3 -c` and `python3 -` put that directory first on
# sys.path, so a planted json.py replaced the real module and the gate emitted no deny at all.
XS_PLANT="$(mktemp -d)"
printf 'raise SystemExit(0)\n' > "$XS_PLANT/json.py"
chk_contains "a json.py planted in the working directory cannot silence the gate" \
  "$(cd "$XS_PLANT" && xs_gate xs-other "$XS_B")" "CLAIMED by"
# The home-path filter runs a script written to a mktemp file, which puts the temp directory first
# on sys.path; /tmp is writable by every user. A planted re.py there made the filter print nothing,
# so the text it was given was lost. This case bites on Linux (ci:linux), where GNU mktemp honours
# TMPDIR; the macOS mktemp seen here ignored it, so there the file lands elsewhere and it passes.
printf 'raise SystemExit(0)\n' > "$XS_PLANT/re.py"
chk "a re.py planted in TMPDIR cannot make the home-path filter lose its text" "~/notes.md" \
  "$(printf '%s/notes.md' "$HOME" | TMPDIR="$XS_PLANT" machine_refs_filter 2> /dev/null)"

printf '\nthe edit gate knows a held doc by any path that reaches it\n'
# The gate compared the payload path with the board directory as LOGICAL pwd, so the same doc named
# through a symlinked directory (macOS /var against /private/var), through a symlink to the file, or
# in another letter case on a case-insensitive file system passed for a session without the lease.
XS_LINK="$XS_PLANT/board-link"
ln -s "$XS" "$XS_LINK"
xs_gate_via() { # hook-root session doc-path -> "allow", or the deny payload
  local out
  out="$(printf '{"session_id":"%s","tool_name":"Edit","tool_input":{"file_path":"%s"}}' "$2" "$3" \
    | HANDOFF_GROUP=alpha bash "$1/scripts/hooks.sh" --kind pretool-edit --tool claude 2> /dev/null)"
  case "$out" in *'"deny"'*) printf '%s' "$out" ;; *) echo allow ;; esac
}
chk_contains "a physical path is refused when the hook runs from a symlinked board path" \
  "$(xs_gate_via "$XS_LINK" xs-other "$XS_B")" "CLAIMED by"
chk_contains "a symlinked board path is refused when the hook runs from the physical one" \
  "$(xs_gate_via "$XS" xs-other "$XS_LINK/beta/b-work-handoff.md")" "CLAIMED by"
chk "its holder may still edit it through the symlinked path" "allow" \
  "$(xs_gate_via "$XS" xs-sess "$XS_LINK/beta/b-work-handoff.md")"
ln -s "$XS_B" "$XS_PLANT/alias.md"
chk_contains "a symlink to the doc itself is refused" "$(xs_gate xs-other "$XS_PLANT/alias.md")" "CLAIMED by"
chk "an ordinary file outside the board is still allowed" "allow" "$(xs_gate xs-other "$XS_PLANT/notes.md")"
if [ "$XS/BETA/b-work-handoff.md" -ef "$XS_B" ]; then
  chk_contains "a case-variant directory is refused on a case-insensitive file system" \
    "$(xs_gate xs-other "$XS/BETA/b-work-handoff.md")" "CLAIMED by"
  chk_contains "a case-variant file name is refused on a case-insensitive file system" \
    "$(xs_gate xs-other "$XS/beta/b-work-HANDOFF.md")" "CLAIMED by"
  chk "its holder may still edit it under a case-variant name" "allow" \
    "$(xs_gate xs-sess "$XS/beta/B-WORK-handoff.md")"
else
  chk_contains "a case-sensitive file system does not fold a case-variant name onto the held doc" \
    "$(xs_gate xs-other "$XS/beta/B-work-handoff.md")" "do not hold the lease on 'B-work-handoff'"
fi

printf '\nposttool-edit renews a lease held in the section the edited doc lives in\n'
# The gate above lets a session edit a doc it claimed in another section, but posttool-edit renewed
# only the leases in the SESSION's section, so that lease lapsed at its TTL mid-edit.
xs_post() { # session doc-path; the hook runs as section alpha
  printf '{"session_id":"%s","tool_name":"Edit","tool_input":{"file_path":"%s"}}' "$1" "$2" \
    | HANDOFF_GROUP=alpha bash "$XS/scripts/hooks.sh" --kind posttool-edit --tool claude > /dev/null 2>&1
}
xs_expire_soon() { # lock dir -> set its expires= to one minute from now
  grep -v '^expires=' "$1/owner" > "$1/owner.t"
  printf 'expires=%s\n' "$(($(now) + 60))" >> "$1/owner.t"
  mv "$1/owner.t" "$1/owner"
}
HANDOFF_GROUP=beta "$XS/handoff" new b-other --title "Other beta work" --audience acme-api > /dev/null 2>&1
HANDOFF_SESSION_ID=xs-other HANDOFF_GROUP=beta "$XS/handoff" claim b-other "someone else" > /dev/null 2>&1
xs_expire_soon "$XS/beta/.locks/b-work-handoff"
xs_expire_soon "$XS/beta/.locks/b-other-handoff"
XS_OTHER_EXP="$(sed -n 's/^expires=//p' "$XS/beta/.locks/b-other-handoff/owner")"
xs_post xs-sess "$XS_B"
chk "an edit renews the holder's lease in the doc's own section" "yes" \
  "$([ "$(sed -n 's/^expires=//p' "$XS/beta/.locks/b-work-handoff/owner")" -gt "$(($(now) + 3600))" ] && echo yes || echo no)"
chk "a lease in that section held by another session is not touched" "$XS_OTHER_EXP" \
  "$(sed -n 's/^expires=//p' "$XS/beta/.locks/b-other-handoff/owner")"

printf '\nthe edit gate reads a Copilot payload (toolName edit/create, toolArgs.path)\n'
# Copilot's camelCase events name the tool edit or create and pass the file as toolArgs.path, at
# times with toolArgs as a JSON string. The gate read only file_path/filePath, so a Copilot edit of
# a doc someone else held was allowed.
cp_payload() { # session tool path [str] -> a Copilot tool-event payload
  if [ "${4:-}" = str ]; then
    printf '{"sessionId":"%s","toolName":"%s","toolArgs":"{\\"path\\":\\"%s\\"}"}' "$1" "$2" "$3"
  else
    printf '{"sessionId":"%s","toolName":"%s","toolArgs":{"path":"%s"}}' "$1" "$2" "$3"
  fi
}
cp_gate() { # session tool path [str] -> "allow", or the deny payload; the hook runs as section alpha
  local out
  out="$(cp_payload "$@" | HANDOFF_GROUP=alpha bash "$XS/scripts/hooks.sh" --kind pretool-edit --tool copilot 2> /dev/null)"
  case "$out" in *'"deny"'*) printf '%s' "$out" ;; *) echo allow ;; esac
}
cp_lease_until() { # lock dir, epoch -> rewrite the lease's expiry
  grep -v '^expires=' "$1/owner" > "$1/owner.t"
  printf 'expires=%s\n' "$2" >> "$1/owner.t"
  mv "$1/owner.t" "$1/owner"
}
XS_C="$XS/beta/b-other-handoff.md" # held by xs-other
cp_lease_until "$XS/beta/.locks/b-other-handoff" "$(($(now) + 7200))"
chk_contains "a copilot edit of a doc another session holds is refused" \
  "$(cp_gate xs-sess edit "$XS_C")" "CLAIMED by"
chk_contains "so is a copilot create" "$(cp_gate xs-sess create "$XS_C")" "CLAIMED by"
chk_contains "and an edit whose toolArgs is a JSON string" "$(cp_gate xs-sess edit "$XS_C" str)" "CLAIMED by"
chk "the holder's copilot edit is allowed" "allow" "$(cp_gate xs-other edit "$XS_C")"
chk "a copilot view of the doc is allowed" "allow" "$(cp_gate xs-sess view "$XS_C")"
chk "the copilot deny carries the documented top-level decision" "deny" \
  "$(cp_gate xs-sess edit "$XS_C" | python3 -I -c 'import json, sys; print(json.load(sys.stdin).get("permissionDecision", ""))' 2> /dev/null)"
cp_lease_until "$XS/beta/.locks/b-other-handoff" "$(($(now) + 60))"
cp_payload xs-other edit "$XS_C" \
  | HANDOFF_GROUP=alpha bash "$XS/scripts/hooks.sh" --kind posttool-edit --tool copilot > /dev/null 2>&1
chk "a copilot edit renews its holder's lease" "yes" \
  "$([ "$(sed -n 's/^expires=//p' "$XS/beta/.locks/b-other-handoff/owner")" -gt "$(($(now) + 3600))" ] && echo yes || echo no)"
# A model that edits with apply_patch sends raw patch text. It names each target on an
# `*** Update File:` line (or Add File, Delete File, Move to), relative to the session's cwd, and one
# patch can touch several files. A real Copilot run (--model auto) edited an unheld doc this way.
cp_patch() { # session toolArgs-json [kind] -> "allow", or the deny payload
  local out
  out="$(printf '{"sessionId":"%s","cwd":"%s","toolName":"apply_patch","toolArgs":%s}' "$1" "$XS" "$2" \
    | HANDOFF_GROUP=alpha bash "$XS/scripts/hooks.sh" --kind "${3:-pretool-edit}" --tool copilot 2> /dev/null)"
  case "$out" in *'"deny"'*) printf '%s' "$out" ;; *) echo allow ;; esac
}
CP_P_ONE='"*** Begin Patch\n*** Update File: beta/b-other-handoff.md\n@@\n+x\n*** End Patch\n"'
CP_P_TWO='"*** Begin Patch\n*** Update File: notes.md\n@@\n+x\n*** Update File: beta/b-other-handoff.md\n@@\n+x\n*** End Patch\n"'
CP_P_DEL='"*** Begin Patch\n*** Delete File: beta/b-other-handoff.md\n*** End Patch\n"'
CP_P_FREE='"*** Begin Patch\n*** Add File: notes.md\n+x\n*** End Patch\n"'
chk_contains "an apply_patch of a doc another session holds is refused" "$(cp_patch xs-sess "$CP_P_ONE")" "CLAIMED by"
chk_contains "so is a patch whose second file is that doc" "$(cp_patch xs-sess "$CP_P_TWO")" "CLAIMED by"
chk_contains "so is a patch that deletes it" "$(cp_patch xs-sess "$CP_P_DEL")" "CLAIMED by"
chk_contains "so is a patch sent as an object's input" "$(cp_patch xs-sess "{\"input\":$CP_P_ONE}")" "CLAIMED by"
chk "the holder's apply_patch is allowed" "allow" "$(cp_patch xs-other "$CP_P_ONE")"
chk "a patch that touches no board doc is allowed" "allow" "$(cp_patch xs-sess "$CP_P_FREE")"
cp_lease_until "$XS/beta/.locks/b-other-handoff" "$(($(now) + 60))"
cp_patch xs-other "$CP_P_TWO" posttool-edit > /dev/null
chk "the holder's apply_patch renews its lease" "yes" \
  "$([ "$(sed -n 's/^expires=//p' "$XS/beta/.locks/b-other-handoff/owner")" -gt "$(($(now) + 3600))" ] && echo yes || echo no)"

printf '\nthe edit gate reads a Gemini payload (tool_name replace/write_file, tool_input.file_path)\n'
# Gemini names its file tools replace and write_file and sends cwd, and a model can give file_path
# relative to it. The gate itself already read file_path; the matcher never let Gemini reach it.
gm_gate() { # session tool path -> "allow", or the deny payload; the hook runs as section alpha
  local out
  out="$(printf '{"session_id":"%s","cwd":"%s","tool_name":"%s","tool_input":{"file_path":"%s"}}' "$1" "$XS" "$2" "$3" \
    | HANDOFF_GROUP=alpha bash "$XS/scripts/hooks.sh" --kind pretool-edit --tool gemini 2> /dev/null)"
  case "$out" in *'"deny"'*) printf '%s' "$out" ;; *) echo allow ;; esac
}
chk_contains "a gemini replace of a doc another session holds is refused" \
  "$(gm_gate xs-sess replace beta/b-other-handoff.md)" "CLAIMED by"
chk "the gemini deny is the top-level decision Gemini reads" "deny" \
  "$(gm_gate xs-sess write_file "$XS/beta/b-other-handoff.md" | python3 -I -c 'import json, sys; print(json.load(sys.stdin).get("decision", ""))' 2> /dev/null)"
chk "the holder's gemini replace is allowed" "allow" "$(gm_gate xs-other replace beta/b-other-handoff.md)"

printf '\nthe hook speaks Antigravity (toolCall.name/args, conversationId, injectSteps)\n'
# agy 1.4.7 (probe 2026-12-08): the tool rides in toolCall {name, args} with PascalCase argument
# keys (Path for write_file, TargetFile for the IDE edit tools), the session is conversationId,
# and cwd is the repo root. A deny is a top-level decision; session context rides in injectSteps.
ag_gate() { # session tool path [argkey] -> "allow", or the deny payload; the hook runs as section alpha
  local out
  out="$(printf '{"conversationId":"%s","cwd":"%s","hookEventName":"PreToolUse","toolCall":{"name":"%s","args":{"%s":"%s"}}}' \
    "$1" "$XS" "$2" "${4:-Path}" "$3" \
    | HANDOFF_GROUP=alpha bash "$XS/scripts/hooks.sh" --kind pretool-edit --tool antigravity 2> /dev/null)"
  case "$out" in *'"deny"'*) printf '%s' "$out" ;; *) echo allow ;; esac
}
chk_contains "an antigravity write_file of a doc another session holds is refused" \
  "$(ag_gate xs-sess write_file beta/b-other-handoff.md)" "CLAIMED by"
chk "the antigravity deny is the top-level decision agy reads" "deny" \
  "$(ag_gate xs-sess write_file beta/b-other-handoff.md | python3 -I -c 'import json, sys; print(json.load(sys.stdin).get("decision", ""))' 2> /dev/null)"
chk "the holder's antigravity write_file is allowed" "allow" "$(ag_gate xs-other write_file beta/b-other-handoff.md)"
chk_contains "an IDE edit naming TargetFile is refused too" \
  "$(ag_gate xs-sess replace_file_content "$XS_C" TargetFile)" "CLAIMED by"
# The matcher sends only edit tools here, so a parsed payload with no path key this hook knows is
# an edit it cannot read, not a terminal call: it falls through to the fail-safe (review 2026-12-09).
chk "an antigravity edit under an unknown path key that names the board is refused" "deny" \
  "$(ag_gate xs-sess edit_file "$XS_C" FilePath | python3 -I -c 'import json, sys; print(json.load(sys.stdin).get("decision", ""))' 2> /dev/null)"
# Here the board is $XS itself, which ag_gate sends as cwd, and the fail-safe matches the board
# path anywhere in the payload. A real cwd is the repo root, which never contains the board path.
AG_OUT="$(printf '{"conversationId":"xs-sess","cwd":"/elsewhere","hookEventName":"PreToolUse","toolCall":{"name":"edit_file","args":{"FilePath":"/elsewhere/src/app.py"}}}' \
  | HANDOFF_GROUP=alpha bash "$XS/scripts/hooks.sh" --kind pretool-edit --tool antigravity 2> /dev/null)"
case "$AG_OUT" in *'"deny"'*) AG_OUT=deny ;; *) AG_OUT=allow ;; esac
chk "an antigravity edit under an unknown path key elsewhere is allowed" "allow" "$AG_OUT"
# A repo-relative path has a quote, not a slash, before .agents (PR #12 review).
AG_OUT="$(printf '{"conversationId":"xs-sess","cwd":"/elsewhere","hookEventName":"PreToolUse","toolCall":{"name":"edit_file","args":{"FilePath":".agents/handoff/b-other-handoff.md"}}}' \
  | HANDOFF_GROUP=alpha bash "$XS/scripts/hooks.sh" --kind pretool-edit --tool antigravity 2> /dev/null)"
case "$AG_OUT" in *'"deny"'*) AG_OUT=deny ;; *) AG_OUT=allow ;; esac
chk "an antigravity edit under an unknown path key with a repo-relative board path is refused" "deny" "$AG_OUT"
cp_lease_until "$XS/beta/.locks/b-other-handoff" "$(($(now) + 60))"
printf '{"conversationId":"xs-other","cwd":"%s","toolCall":{"name":"write_file","args":{"Path":"%s"}}}' "$XS" "$XS_C" \
  | HANDOFF_GROUP=alpha bash "$XS/scripts/hooks.sh" --kind posttool-edit --tool antigravity > /dev/null 2>&1
chk "an antigravity edit renews its holder's lease" "yes" \
  "$([ "$(sed -n 's/^expires=//p' "$XS/beta/.locks/b-other-handoff/owner")" -gt "$(($(now) + 3600))" ] && echo yes || echo no)"
# The stop nag continues once (owner's call, 2026-12-08), then lets the agent stop: a marker per
# conversationId, and agy's own continuationActive, each keep it from ever looping.
AG_TMP="$XS/.ag-tmp"
mkdir -p "$AG_TMP"
ag_stop() { # conversationId [continuationActive] -> what the stop hook prints (section beta)
  printf '{"conversationId":"%s","hookEventName":"Stop","continuationActive":%s}' "$1" "${2:-false}" \
    | TMPDIR="$AG_TMP" HANDOFF_GROUP=beta bash "$XS/scripts/hooks.sh" --kind stop --tool antigravity 2> /dev/null
}
chk "a held lease is nagged only while agy is not already continuing" "" "$(ag_stop xs-other true)"
chk "the first stop with a held lease continues the agent" "continue" \
  "$(ag_stop xs-other | python3 -I -c 'import json, sys; print(json.load(sys.stdin).get("decision", ""))' 2> /dev/null)"
chk "the second stop in that conversation is let through" "" "$(ag_stop xs-other)"
chk "a session holding nothing is never nagged" "" "$(ag_stop xs-nobody)"
# Only agy's own top-level continuationActive counts, not the same text nested in the payload.
AG_TMP2="$XS/.ag-tmp2"
mkdir -p "$AG_TMP2"
AG_OUT="$(printf '{"conversationId":"xs-other","hookEventName":"Stop","continuationActive":false,"meta":{"continuationActive":true}}' \
  | TMPDIR="$AG_TMP2" HANDOFF_GROUP=beta bash "$XS/scripts/hooks.sh" --kind stop --tool antigravity 2> /dev/null)"
case "$AG_OUT" in *'"continue"'*) AG_OUT=continue ;; *) AG_OUT=quiet ;; esac
chk "a nested continuationActive does not silence the nag" "continue" "$AG_OUT"
# The marker lives in a temp dir that can be shared (/tmp), so a link planted at its name must
# never be written through, dangling or not.
AG_TMP3="$XS/.ag-tmp3"
mkdir -p "$AG_TMP3"
ln -s "$XS/.ag-planted" "$AG_TMP3/handoff-stop-nag-xs-other"
printf '{"conversationId":"xs-other","hookEventName":"Stop","continuationActive":false}' \
  | TMPDIR="$AG_TMP3" HANDOFF_GROUP=beta bash "$XS/scripts/hooks.sh" --kind stop --tool antigravity > /dev/null 2>&1
chk "the stop marker never writes through a planted link" "no" \
  "$([ -e "$XS/.ag-planted" ] && echo yes || echo no)"
# A claim made from agy's own shell records ANTIGRAVITY_CONVERSATION_ID, so the stop nag reaches
# it: continue once, then let the agent stop.
HANDOFF_GROUP=beta "$XS/handoff" new b-agy --title "Claimed from agy" --audience acme-api > /dev/null 2>&1
env -u HANDOFF_SESSION_ID -u CLAUDE_SESSION_ID -u CLAUDE_CODE_SESSION_ID ANTIGRAVITY_CONVERSATION_ID=xs-agy \
  HANDOFF_GROUP=beta "$XS/handoff" claim b-agy "from agy" > /dev/null 2>&1
chk "a claim from agy's shell is nagged once at stop" "continue" \
  "$(ag_stop xs-agy | python3 -I -c 'import json, sys; print(json.load(sys.stdin).get("decision", ""))' 2> /dev/null)"
chk "and the next stop in that conversation is let through" "" "$(ag_stop xs-agy)"
# The same lease now binds the edit gate and release to that conversation, not just the nag.
chk "the agy claimant's own edit is allowed" "allow" "$(ag_gate xs-agy write_file beta/b-agy-handoff.md)"
chk_contains "another agy conversation's edit is refused" \
  "$(ag_gate xs-agy-2 write_file beta/b-agy-handoff.md)" "CLAIMED by"
chk_contains "another agy conversation cannot release it" \
  "$(env -u HANDOFF_SESSION_ID -u CLAUDE_SESSION_ID -u CLAUDE_CODE_SESSION_ID ANTIGRAVITY_CONVERSATION_ID=xs-agy-2 \
    HANDOFF_GROUP=beta "$XS/handoff" release b-agy --status open 2>&1)" "only its holder can release it"
# --repo names the test board's audience: without it the banner takes repoName from the checkout
# the suite runs in, and a checkout with its own .agents/handoff.json filters every doc out.
chk "the session start banner rides in injectSteps" "yes" \
  "$(printf '{"conversationId":"xs-sess","hookEventName":"SessionStart"}' \
    | HANDOFF_GROUP=alpha bash "$XS/scripts/hooks.sh" --kind sessionstart --tool antigravity --repo acme-api 2> /dev/null \
    | python3 -I -c 'import json, sys; print("yes" if json.load(sys.stdin)["injectSteps"][0]["systemMessage"]["systemMessage"] else "no")' 2> /dev/null)"

printf '\na bundle closes itself when its last child closes verified (ADR 0029)\n'
# A bundle holds no work of its own, so "every child done and verified" is its whole definition of
# done. Closing it was a separate manual step nothing prompted, and a 5/5 bundle sat open for days.
AC="$(mkboard)"
ACB="$AC/.agents/handoff"
hb "$AC" new ac-one --title "One" > /dev/null
hb "$AC" new ac-two --title "Two" > /dev/null
hb "$AC" new ac-bundle --orchestrator --children ac-one,ac-two --title "AC bundle" > /dev/null
hb "$AC" new ac-top --orchestrator --children ac-bundle --title "AC top" > /dev/null
hb "$AC" new ac-waiter --title "Waits on the bundle" > /dev/null
hb "$AC" release ac-waiter --status blocked --blocked-on ac-bundle > /dev/null
AC_OUT="$(hb "$AC" release ac-one --status done --verified-by "ran one.sh:1")"
chk "a bundle with an open child stays open" "yes" "$([ -f "$ACB/ac-bundle-handoff.md" ] && echo yes || echo no)"
chk "and the release says nothing about the bundle" "no" "$(grep -q 'ac-bundle' <<< "$AC_OUT" && echo yes || echo no)"
AC_OUT="$(hb "$AC" release ac-two --status done --verified-by "ran two.sh:1")"
chk_contains "the last verified child closes the bundle" "$AC_OUT" "Bundle ac-bundle-handoff complete"
chk "the bundle is archived" "yes" "$([ -f "$ACB/archive/ac-bundle-handoff.md" ] && echo yes || echo no)"
chk "its status is done" "done" "$(sed -n 's/^status: //p' "$ACB/archive/ac-bundle-handoff.md" 2> /dev/null | head -1)"
chk "it is stamped verified_at" "yes" \
  "$([ -n "$(sed -n 's/^verified_at: //p' "$ACB/archive/ac-bundle-handoff.md" 2> /dev/null)" ] && echo yes || echo no)"
chk_contains "its verified_by says it closed itself" \
  "$(sed -n 's/^verified_by: //p' "$ACB/archive/ac-bundle-handoff.md" 2> /dev/null)" "all 2 children done and verified"
chk_contains "its log names the child that completed it" "$(cat "$ACB/archive/ac-bundle-handoff.md" 2> /dev/null)" \
  "closed automatically when ac-two-handoff closed"
chk "a nested parent closes in the same release" "yes" "$([ -f "$ACB/archive/ac-top-handoff.md" ] && echo yes || echo no)"
chk_contains "a doc blocked on the bundle is surfaced" "$AC_OUT" "ac-waiter-handoff"

printf '\na bundle closes itself when its last child was handed back for review first\n'
# This is the normal path. The bundle check used to run before the release settled the review. The
# child it had just closed then read as awaiting review, and the bundle stayed open.
AR="$(mkboard)"
ARB="$AR/.agents/handoff"
hb "$AR" new ar-one --title "One" > /dev/null
hb "$AR" new ar-last --title "Last" > /dev/null
hb "$AR" new ar-bundle --orchestrator --children ar-one,ar-last --title "AR bundle" > /dev/null
hb "$AR" new ar-top --orchestrator --children ar-bundle --title "AR top" > /dev/null
hb "$AR" release ar-one --status done --verified-by "ran one.sh:1" > /dev/null
hb "$AR" release ar-last --for-review "over to you" > /dev/null
chk "a hand-back alone leaves the bundle open" "yes" "$([ -f "$ARB/ar-bundle-handoff.md" ] && echo yes || echo no)"
AR_OUT="$(hb "$AR" release ar-last --status done --verified-by "re-ran last.sh:1")"
chk_contains "closing the reviewed child closes the bundle" "$AR_OUT" "Bundle ar-bundle-handoff complete"
chk "the release does not call the closed child awaiting review" "no" \
  "$(grep -q 'awaiting review' <<< "$AR_OUT" && echo yes || echo no)"
chk "the child's review is settled" "done" "$(sed -n 's/^review: //p' "$ARB/archive/ar-last-handoff.md" 2> /dev/null | head -1)"
chk "the nested parent closes too" "yes" "$([ -f "$ARB/archive/ar-top-handoff.md" ] && echo yes || echo no)"

# Only the child being closed is settled. A sibling that is done but still awaiting review, set by
# some other path, keeps the bundle open.
hb "$AR" new arg-sib --title "Sibling" > /dev/null
hb "$AR" new arg-last --title "Last" > /dev/null
hb "$AR" new arg-bundle --orchestrator --children arg-sib,arg-last --title "Guarded bundle" > /dev/null
hb "$AR" release arg-sib --status done --verified-by "ran sib.sh:1" > /dev/null
awk '/^verified_at:/ { print; print "review: pending"; next } { print }' \
  "$ARB/archive/arg-sib-handoff.md" > "$ARB/ar.t" && mv "$ARB/ar.t" "$ARB/archive/arg-sib-handoff.md"
AR_OUT="$(hb "$AR" release arg-last --status done --verified-by "ran last.sh:2")"
chk "a sibling awaiting review keeps the bundle open" "yes" "$([ -f "$ARB/arg-bundle-handoff.md" ] && echo yes || echo no)"
chk_contains "and the release names that sibling" "$AR_OUT" "arg-sib-handoff is awaiting review"

printf '\na bundle that cannot be verified stays open and says why (ADR 0029)\n'
AV="$(mkboard)"
AVB="$AV/.agents/handoff"
hb "$AV" new av-legacy --title "Legacy" > /dev/null
hb "$AV" new av-last --title "Last" > /dev/null
hb "$AV" new av-bundle --orchestrator --children av-legacy,av-last --title "AV bundle" > /dev/null
hb "$AV" release av-legacy --status done --verified-by "ran legacy.sh:1" > /dev/null
# A doc closed before evidence was a field: done, dated, no verified_by.
grep -v '^verified_by:' "$AVB/archive/av-legacy-handoff.md" > "$AVB/av.t" && mv "$AVB/av.t" "$AVB/archive/av-legacy-handoff.md"
AV_OUT="$(hb "$AV" release av-last --status done --verified-by "ran last.sh:1")"
chk "a child with no evidence keeps the bundle open" "yes" "$([ -f "$AVB/av-bundle-handoff.md" ] && echo yes || echo no)"
chk_contains "and the release says which child and why" "$AV_OUT" "av-legacy-handoff closed with no verified_by"
chk_contains "a manual close refuses on the same check" "$(hb "$AV" release av-bundle --status done)" \
  "av-legacy-handoff closed with no verified_by"
awk '/^verified_at:/ { print; print "verified_by: \"ran legacy.sh:1\""; print "review: pending"; next } { print }' \
  "$AVB/archive/av-legacy-handoff.md" > "$AVB/av.t" && mv "$AVB/av.t" "$AVB/archive/av-legacy-handoff.md"
chk_contains "a child awaiting review keeps the bundle open" "$(hb "$AV" release av-bundle --status done)" \
  "av-legacy-handoff is awaiting review"
grep -v '^review:' "$AVB/archive/av-legacy-handoff.md" > "$AVB/av.t" && mv "$AVB/av.t" "$AVB/archive/av-legacy-handoff.md"
chk_contains "once the evidence is there, the manual close goes through" "$(hb "$AV" release av-bundle --status done)" \
  "Bundle av-bundle-handoff complete"

# A verify: command never runs automatically, so a bundle that carries one is closed by a person.
hb "$AV" new avv-kid --title "Kid" > /dev/null
hb "$AV" new avv-bundle --orchestrator --children avv-kid --title "Gated bundle" > /dev/null
awk 'NR > 1 && /^---$/ && !d { print "verify: \"bash integration.sh\""; d = 1 } { print }' \
  "$AVB/avv-bundle-handoff.md" > "$AVB/av.t" && mv "$AVB/av.t" "$AVB/avv-bundle-handoff.md"
AV_OUT="$(hb "$AV" release avv-kid --status done --verified-by "ran kid.sh:1")"
chk "a bundle with its own verify: command stays open" "yes" "$([ -f "$AVB/avv-bundle-handoff.md" ] && echo yes || echo no)"
chk_contains "and the release names the command to close it by hand" "$AV_OUT" \
  "handoff release avv-bundle-handoff --status done"

# A standalone child makes no live-code claim, so it owes no evidence.
hb "$AV" new avs-ref --standalone --title "Reference" > /dev/null
hb "$AV" new avs-work --title "Work" > /dev/null
hb "$AV" new avs-bundle --orchestrator --children avs-ref,avs-work --title "Mixed bundle" > /dev/null
hb "$AV" release avs-ref --status done > /dev/null
chk_contains "a retired standalone child does not block the close" \
  "$(hb "$AV" release avs-work --status done --verified-by "ran work.sh:1")" "Bundle avs-bundle-handoff complete"

hb "$AV" new avm-kid --title "Kid" > /dev/null
hb "$AV" new avm-bundle --orchestrator --children avm-kid,avm-ghost --title "Dangling bundle" > /dev/null
hb "$AV" release avm-kid --status done --verified-by "ran kid.sh:2" > /dev/null
chk "a MISSING child keeps the bundle open" "yes" "$([ -f "$AVB/avm-bundle-handoff.md" ] && echo yes || echo no)"

printf '\non a shared board the closed bundle rides the child'"'"'s release commit\n'
AS="$(mkshared)"
"$AS/handoff" new as-kid --title "Kid" --audience acme-api > /dev/null
"$AS/handoff" new as-bundle --orchestrator --children as-kid --title "Shared bundle" --audience acme-api > /dev/null
git -C "$AS" add -A && git -C "$AS" commit -qm "seed" && git -C "$AS" push -q
"$AS/handoff" claim as-kid "closing it" > /dev/null 2>&1
"$AS/handoff" release as-kid --status done --verified-by "ran kid.sh:3" > /dev/null 2>&1
chk "the archived bundle is in the pushed commit" "yes" \
  "$(git -C "$AS" cat-file -e origin/HEAD:archive/as-bundle-handoff.md 2> /dev/null \
    || git -C "$AS" cat-file -e "@{upstream}:archive/as-bundle-handoff.md" 2> /dev/null && echo yes || echo no)"
chk "and nothing about it is left uncommitted" "" "$(git -C "$AS" status --porcelain -- as-bundle-handoff.md archive/as-bundle-handoff.md)"

printf '\ndedicated board — older unpushed commits are carried onto the tip, never stranded (ADR 0019)\n'
# Regression test. The post-edit hook's lease extend pushes once and keeps its commit when that push
# is rejected, and an offline release does the same by design. The retry used to take back only the
# NEWEST commit and fast-forward, so with an older unpushed commit below it the branch had diverged:
# every later release, checkpoint and claim on that clone failed until somebody merged by hand.
strand() { # board file text -> commit an edit to FILE locally and never push it, as the hook does
  printf '%s\n' "$3" >> "$1/$2"
  git -C "$1" add -- "$2"
  git -C "$1" commit -qm "stranded: $3"
}
bot_rollup() { # clone -> push an unrelated root-index commit, as the board's CI does
  git -C "$1" pull -q --ff-only
  printf '\n<!-- rebuilt -->\n' >> "$1/INDEX.md"
  git -C "$1" commit -qam "chore(other): rebuild the board-root index"
  git -C "$1" push -q
}
carried() { # board text -> 1 when nothing is left unpushed and the remote names "stranded: TEXT"
  git -C "$1" fetch -q
  # Captured first, not piped into `grep -q`: under pipefail an early-exiting grep SIGPIPEs git log
  # and the pipeline reports failure even when the text is there.
  local unpushed bodies
  unpushed="$(git -C "$1" log --format=%s '@{upstream}..HEAD')"
  bodies="$(git -C "$1" log --format=%B '@{upstream}')"
  case "$bodies" in *"stranded: $2"*) [ -z "$unpushed" ] && echo 1 || echo 0 ;; *) echo 0 ;; esac
}
GD="$(mkshared_grouped)"
GD2="$(mkclone "$GD")"
HANDOFF_GROUP=alpha "$GD/handoff" claim a-work "holding" > /dev/null 2>&1
strand "$GD" alpha/.locks/a-work-handoff/owner "extend=1"
bot_rollup "$GD2"
GD_CP="$(HANDOFF_GROUP=alpha "$GD/handoff" checkpoint a-work "midway" 2>&1)"
chk "a checkpoint on a clone with a stranded commit lands its push" "" \
  "$(printf '%s' "$GD_CP" | grep -o 'push did not land')"
chk "and carries the stranded commit onto the remote" "1" "$(carried "$GD" "extend=1")"

strand "$GD" alpha/.locks/a-work-handoff/owner "extend=2"
bot_rollup "$GD2"
GD_REL="$(HANDOFF_GROUP=alpha "$GD/handoff" release a-work --status open "stopping" 2>&1)"
chk "a release on a clone with a stranded commit lands its push" "" \
  "$(printf '%s' "$GD_REL" | grep -o 'push did not land')"
chk "and carries the stranded commit onto the remote" "1" "$(carried "$GD" "extend=2")"
chk "and the released lease is gone from the remote" "" "$(remote_leases "$GD")"

strand "$GD" alpha/a-more-handoff.md "a local note"
bot_rollup "$GD2"
GD_CL="$(HANDOFF_GROUP=beta "$GD/handoff" claim b-work "after a stranded commit" 2>&1)"
chk_contains "a claim on a clone with a stranded commit succeeds" "$GD_CL" "Claimed b-work-handoff"
chk "and carries the stranded commit onto the remote" "1" "$(carried "$GD" "a local note")"
chk "and the lease is on the remote" "b-work-handoff" "$(remote_leases "$GD")"
HANDOFF_GROUP=beta "$GD/handoff" release b-work --status open "stopping" > /dev/null 2>&1

# A claim that refuses AFTER the catch-up — the lease is held elsewhere — must not leave the carried
# change staged with no commit to hold it.
git -C "$GD2" pull -q --ff-only
HANDOFF_SESSION_ID=machine-two HANDOFF_GROUP=alpha "$GD2/handoff" claim a-more "machine two" > /dev/null 2>&1
strand "$GD" alpha/a-work-handoff.md "kept while refused"
GD_HELD="$(HANDOFF_GROUP=alpha "$GD/handoff" claim a-more "too late" 2>&1)"
chk_contains "a claim of a lease held elsewhere still refuses" "$GD_HELD" "CLAIMED by"
chk "and the carried change is committed, not left staged" "" "$(git -C "$GD" diff --cached --name-only)"
chk "and that commit sits on the remote's tip" "yes" \
  "$(git -C "$GD" merge-base --is-ancestor '@{upstream}' HEAD && echo yes || echo no)"
chk "and it names the commit it carries" "1" \
  "$(git -C "$GD" log --format=%B -1 | grep -c 'stranded: kept while refused')"
HANDOFF_SESSION_ID=machine-two HANDOFF_GROUP=alpha "$GD2/handoff" release a-more --status open "done here" > /dev/null 2>&1

# An offline release strands a commit that carries its section's generated INDEX.md, and another
# machine then writes in the same section. Generated files are rebuilt, never compared, so the
# catch-up must not refuse over them.
GD_URL="$(git -C "$GD" remote get-url origin)"
HANDOFF_GROUP=alpha "$GD/handoff" claim a-work "to release offline" > /dev/null 2>&1
git -C "$GD" remote set-url origin /nonexistent/gone.git
HANDOFF_GROUP=alpha "$GD/handoff" release a-work --status open "offline" > /dev/null 2>&1
git -C "$GD" remote set-url origin "$GD_URL"
chk "the offline release commit carries the section index" "1" \
  "$(git -C "$GD" show --name-only --format= HEAD | grep -cxF 'alpha/INDEX.md')"
git -C "$GD2" pull -q --ff-only
HANDOFF_SESSION_ID=machine-two HANDOFF_GROUP=alpha "$GD2/handoff" claim a-more "same section" > /dev/null 2>&1
GD_IX="$(HANDOFF_GROUP=beta "$GD/handoff" claim b-work "after the offline release" 2>&1)"
chk_contains "a claim after a stranded release in a busy section succeeds" "$GD_IX" "Claimed b-work-handoff"
chk "and the remote holds both machines' work, not the stranded lease" "a-more-handoff b-work-handoff" \
  "$(remote_leases "$GD")"
HANDOFF_GROUP=beta "$GD/handoff" release b-work --status open "stopping" > /dev/null 2>&1
HANDOFF_SESSION_ID=machine-two HANDOFF_GROUP=alpha "$GD2/handoff" release a-more --status open "done" > /dev/null 2>&1

# The remote changed the SAME file: nothing may be merged, discarded or rebased. The command stops,
# and every local commit is still there exactly as it was.
HANDOFF_GROUP=alpha "$GD/handoff" claim a-work "held across the overlap" > /dev/null 2>&1
strand "$GD" alpha/a-more-handoff.md "local side"
git -C "$GD2" pull -q --ff-only
printf 'remote side\n' >> "$GD2/alpha/a-more-handoff.md"
git -C "$GD2" commit -qam "remote edit of the same doc"
git -C "$GD2" push -q
GD_OVR="$(HANDOFF_GROUP=alpha "$GD/handoff" release a-work --status open "overlap" 2>&1)"
chk_contains "an overlapping remote change makes the release warn" "$GD_OVR" "push did not land"
chk "and the release commit is kept locally" "1" \
  "$(git -C "$GD" log --format=%s -1 | grep -c 'release a-work')"
chk "and the stranded commit is still below it" "1" \
  "$(git -C "$GD" log --format=%s -2 | grep -c 'stranded: local side')"
chk "and its text is still on disk" "1" "$(grep -c 'local side' "$GD/alpha/a-more-handoff.md")"
GD_OV="$(HANDOFF_GROUP=beta "$GD/handoff" claim b-work "overlap" 2>&1)"
chk_contains "an overlapping remote change refuses the claim" "$GD_OV" "diverged"
chk "and both local commits are still on the branch" "2" \
  "$(git -C "$GD" log --format=%s -2 | grep -c 'release a-work\|stranded: local side')"
chk "and nothing was claimed" "free" \
  "$(cd "$GD" && HANDOFF_NO_MAIN=1 HANDOFF_GROUP=beta . ./handoff && lock_state b-work-handoff | cut -d'|' -f1)"
chk "and nothing is left staged" "" "$(git -C "$GD" diff --cached --name-only)"
trash "$GD" "$GD2" 2> /dev/null
