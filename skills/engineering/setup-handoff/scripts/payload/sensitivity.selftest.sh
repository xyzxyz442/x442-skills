#!/usr/bin/env bash
# `sensitivity` read from a hand-edited doc: every gate treats a line it does not know as
# restricted, and a spelling of `normal` still works.
# Not run on its own — handoff.selftest.sh sources it, so it uses that suite's frozen payload
# ($SRC), its helpers (mkboard, hb, mih, set_field, chk, chk_contains) and its pass/fail counters.
# Run: bash handoff.selftest.sh
[ -n "${SRC:-}" ] && declare -F mkboard > /dev/null || {
  echo "sensitivity.selftest.sh is sourced by handoff.selftest.sh — run that instead." >&2
  exit 2
}

printf '\nany sensitivity line but normal reads as restricted\n'
SVT="$(mktemp -d)"
sv_reads() { # frontmatter lines -> yes when the CLI handles a doc with these lines as restricted
  printf -- '---\nid: x\n%s\nstatus: open\n---\n\n## Context\n' "$1" > "$SVT/doc.md"
  if is_restricted "$SVT/doc.md"; then echo restricted; else echo normal; fi
}
# The value: another case, spaces, a comment, quotes, a typo, an unknown word. Then the line: a
# duplicate, since `new` already wrote `sensitivity: normal`, and a key or a value that is legal
# YAML but not the one spelling the CLI writes.
for SVV in 'sensitivity: restricted' 'sensitivity: restricted  ' 'sensitivity: restricted # do not send' \
  'sensitivity: Restricted' 'sensitivity: RESTRICTED' 'sensitivity: "restricted" # note' \
  'sensitivity: restrcted' 'sensitivity: confidential' 'sensitivity: normal, restricted' \
  'sensitivity: normal#restricted' $'sensitivity:\trestricted' $'sensitivity: restricted\r' \
  $'sensitivity: normal\nsensitivity: restricted' $'sensitivity: restricted\nsensitivity: normal' \
  $'sensitivity: normal\nowner: x\nSensitivity: restricted' 'Sensitivity: restricted' ' sensitivity: restricted' \
  'sensitivity : restricted' '"sensitivity": restricted' $'sensitivity:\n  restricted' $'sensitivity:\n- restricted' \
  $'sensitivity: # why\n  restricted' $'sensitivity: |\n  restricted' $'sensitivity:\n\n  restricted'; do
  chk "restricted: $(printf '%q' "$SVV")" "restricted" "$(sv_reads "$SVV")"
done
for SVV in 'sensitivity: normal' 'sensitivity:' 'owner: x' 'sensitivity: normal  ' 'sensitivity: Normal' \
  'sensitivity: normal # not restricted' 'sensitivity: # not set' $'sensitivity: normal\r' 'sensitivity: "normal" # default' \
  "sensitivity: 'Normal'" $'sensitivity: normal\nsensitivity: normal' $'sensitivity: normal\n# about restricted work' \
  $'sensitivity: normal\nnote: sensitivity: restricted is not set'; do
  chk "normal: $(printf '%q' "$SVV")" "normal" "$(sv_reads "$SVV")"
done
printf -- '---\nid: x\n---\n\nsensitivity: restricted\n' > "$SVT/body.md"
chk "the word in the body does not restrict a doc" "no" "$(is_restricted "$SVT/body.md" && echo yes || echo no)"
printf -- '\357\273\277---\r\nsensitivity: restricted\r\n---\r\n' > "$SVT/bom.md"
chk "a byte-order mark and CRLF lines hide nothing" "yes" "$(is_restricted "$SVT/bom.md" && echo yes || echo no)"
printf -- '\n---\nsensitivity: restricted\n---\n' > "$SVT/blank.md"
chk "nor does a blank first line" "yes" "$(is_restricted "$SVT/blank.md" && echo yes || echo no)"
chk "a doc that cannot be read is restricted" "yes" "$(is_restricted "$SVT/none.md" 2> /dev/null && echo yes || echo no)"

printf '\nevery gate refuses such a doc\n'
SV="$(mkboard)"
SVB="$SV/.agents/handoff"
sv_new() { # id lines -> a doc whose sensitivity line is replaced with these lines
  hb "$SV" new "$1" --title "Doc $1" > /dev/null
  SV_TEXT="$2" awk '/^sensitivity:/ { print ENVIRON["SV_TEXT"]; next } { print }' "$SVB/$1-handoff.md" > "$SVT/new"
  cat "$SVT/new" > "$SVB/$1-handoff.md"
}
sv_brief() { [ -f "$SVB/briefs/$1-handoff.brief.md" ] && echo written || echo none; }
sv_new sv-typo 'sensitivity: restrcted'
sv_new sv-dup $'sensitivity: normal\nsensitivity: restricted'
sv_new sv-next $'sensitivity:\n  restricted'
sv_new sv-ok 'sensitivity: Normal # reviewed'
SVO="$(hb "$SV" export sv-typo --to worker --no-claim)"
chk "export writes no brief for a typo" "none" "$(sv_brief sv-typo)"
chk_contains "says that it is restricted" "$SVO" "sensitivity: restricted"
chk_contains "and quotes the value it did not know" "$SVO" 'restrcted'
SVO="$(hb "$SV" export sv-dup --to worker --no-claim)"
chk "export writes no brief for a line added below normal" "none" "$(sv_brief sv-dup)"
chk "and does not explain a value it knows" "0" "$(printf '%s' "$SVO" | grep -c 'the doc says')"
hb "$SV" export sv-ok --to worker --no-claim > /dev/null
chk "export still works for a commented normal" "written" "$(sv_brief sv-ok)"
chk_contains "claim prints the banner" "$(hb "$SV" claim sv-typo "here")" "RESTRICTED"
sv_new sv-kid 'sensitivity: normal'
hb "$SV" new sv-pack --orchestrator --children sv-kid,sv-dup --title "Pack" > /dev/null
chk_contains "a bundle with such a child is refused whole" "$(hb "$SV" export sv-pack --to worker --no-claim)" "restricted child"
chk "and writes no brief for the other child" "none" "$(sv_brief sv-kid)"
mih "$MI" new sv-mirror --title "Odd value" > /dev/null
set_field "$MIB/sv-mirror-handoff.md" sensitivity 'Restricted # note'
chk_contains "mirror skips it" "$(mih "$MI" mirror --dry-run)" "skip sv-mirror-handoff — restricted"

printf '\nthe session banner agrees with the CLI\n'
cp "$SRC/hooks.sh" "$SVB/scripts/hooks.sh"
SVH="$(cd "$SV" && printf '{}' | bash "$SVB/scripts/hooks.sh" \
  --kind sessionstart --tool claude --project-dir "$SV" 2>&1 | awk '{ gsub(/\\n/, "\n"); print }')"
for SVV in sv-typo sv-dup sv-next; do
  chk_contains "$SVV is marked" "$(printf '%s\n' "$SVH" | grep "$SVV-handoff")" "RESTRICTED"
done
SVO="$(printf '%s\n' "$SVH" | grep 'sv-ok-handoff')"
chk_contains "a normal doc is on the banner" "$SVO" "Doc sv-ok"
chk "and it is not marked" "0" "$(printf '%s' "$SVO" | grep -c RESTRICTED)"
chk "hooks.sh and the CLI read the field with the same code" \
  "$(sed -n '/# sensitivity-read:begin/,/# sensitivity-read:end/p' "$SRC/handoff")" \
  "$(sed -n '/# sensitivity-read:begin/,/# sensitivity-read:end/p' "$SRC/hooks.sh")"
chk "and that code is not empty" "yes" \
  "$([ -n "$(sed -n '/# sensitivity-read:begin/,/# sensitivity-read:end/p' "$SRC/handoff")" ] && echo yes || echo no)"
