#!/usr/bin/env bash
# `sensitivity` read from a hand-edited doc: every gate treats a value it does not know as
# restricted, and a spelling of `normal` still works.
# Not run on its own — handoff.selftest.sh sources it, so it uses that suite's frozen payload
# ($SRC), its helpers (mkboard, hb, mih, set_field, chk, chk_contains) and its pass/fail counters.
# Run: bash handoff.selftest.sh
[ -n "${SRC:-}" ] && declare -F mkboard > /dev/null || {
  echo "sensitivity.selftest.sh is sourced by handoff.selftest.sh — run that instead." >&2
  exit 2
}

printf '\nan unknown sensitivity is handled as restricted\n'
SV="$(mkboard)"
SVB="$SV/.agents/handoff"
sv_new() { # id raw-value -> a doc whose sensitivity line holds exactly that value
  hb "$SV" new "$1" --title "Doc $1" > /dev/null
  set_field "$SVB/$1-handoff.md" sensitivity "$2"
}
sv_brief() { [ -f "$SVB/briefs/$1-handoff.brief.md" ] && echo written || echo none; }

SVN=0
for SVV in 'restricted' 'restricted  ' 'restricted # do not send' 'Restricted' 'RESTRICTED' \
  '"restricted" # note' 'restrcted' 'confidential' $'restricted\r'; do
  SVN=$((SVN + 1))
  sv_new "sv-r$SVN" "$SVV"
  SVO="$(hb "$SV" export "sv-r$SVN" --to worker --no-claim)"
  chk "export writes no brief for restricted spelling $SVN" "none" "$(sv_brief "sv-r$SVN")"
  chk_contains "and says why for spelling $SVN" "$SVO" "sensitivity: restricted"
done
SVN=0
for SVV in 'normal' '' 'normal  ' 'Normal' 'normal # reviewed' '# not set' $'normal\r'; do
  SVN=$((SVN + 1))
  sv_new "sv-n$SVN" "$SVV"
  hb "$SV" export "sv-n$SVN" --to worker --no-claim > /dev/null
  chk "export still works for normal spelling $SVN" "written" "$(sv_brief "sv-n$SVN")"
done

sv_new sv-typo 'restrcted'
chk_contains "the refusal quotes a value it did not know" "$(hb "$SV" export sv-typo --to worker --no-claim)" 'restrcted'
chk_contains "claim prints the banner for it" "$(hb "$SV" claim sv-typo "here")" "RESTRICTED"
sv_new sv-kid 'normal'
hb "$SV" new sv-pack --orchestrator --children sv-kid,sv-typo --title "Pack" > /dev/null
chk_contains "a bundle with such a child is refused whole" "$(hb "$SV" export sv-pack --to worker --no-claim)" "restricted child"
chk "and writes no brief for the other child" "none" "$(sv_brief sv-kid)"

mih "$MI" new sv-mirror --title "Odd value" > /dev/null
set_field "$MIB/sv-mirror-handoff.md" sensitivity 'Restricted # note'
chk_contains "mirror skips it" "$(mih "$MI" mirror --dry-run)" "skip sv-mirror-handoff — restricted"

printf '\nthe session banner marks an unknown sensitivity as restricted\n'
cp "$SRC/hooks.sh" "$SVB/scripts/hooks.sh"
SVH="$(cd "$SV" && printf '{}' | bash "$SVB/scripts/hooks.sh" \
  --kind sessionstart --tool claude --project-dir "$SV" 2>&1 | awk '{ gsub(/\\n/, "\n"); print }')"
chk_contains "a value with a comment is marked" "$(printf '%s\n' "$SVH" | grep 'sv-r3-handoff')" "RESTRICTED"
chk_contains "a typo is marked" "$(printf '%s\n' "$SVH" | grep 'sv-typo-handoff')" "RESTRICTED"
case "$(printf '%s\n' "$SVH" | grep 'sv-n5-handoff')" in
  *RESTRICTED*) chk "a normal value with a comment is not marked" "plain" "marked" ;;
  *sv-n5*) chk "a normal value with a comment is not marked" "plain" "plain" ;;
  *) chk "a normal value with a comment is not marked" "plain" "row missing" ;;
esac
chk "hooks.sh and the CLI read the value with the same code" \
  "$(sed -n '/# sensitivity-read:begin/,/# sensitivity-read:end/p' "$SRC/handoff")" \
  "$(sed -n '/# sensitivity-read:begin/,/# sensitivity-read:end/p' "$SRC/hooks.sh")"
chk "and that code is not empty" "yes" \
  "$([ -n "$(sed -n '/# sensitivity-read:begin/,/# sensitivity-read:end/p' "$SRC/handoff")" ] && echo yes || echo no)"
