#!/usr/bin/env bash
# Plan-link, verification-box and open-call cases for the handoff CLI: `new --plan` and the
# readers that show a plan beside a handoff.
# Not run on its own — handoff.selftest.sh sources it, so it uses that suite's frozen payload
# ($SRC), its helpers (mkboard, hb, chk, chk_contains, now) and its pass/fail counters.
# Run: bash handoff.selftest.sh
[ -n "${SRC:-}" ] && declare -F mkboard > /dev/null || {
  echo "slice.selftest.sh is sourced by handoff.selftest.sh — run that instead." >&2
  exit 2
}

printf '\nnew --plan links a handoff to its plan (ADR 0001)\n'
PL="$(mkboard)"
PLB="$PL/.agents/handoff"
mkdir -p "$PL/docs/plans"
printf '# plan\n' > "$PL/docs/plans/slice.md"
OUT="$(hb "$PL" new pl-a --title "Planned" --plan docs/plans/slice.md 2>&1)"
chk "plan is stored" "docs/plans/slice.md" "$(sed -n 's/^plan: "\{0,1\}\([^"]*\)"\{0,1\}$/\1/p' "$PLB/pl-a-handoff.md")"
chk "no missing-file warning when the plan exists" "0" "$(printf '%s' "$OUT" | grep -c 'plan file not found')"
chk_contains "a missing plan file warns" "$(hb "$PL" new pl-b --title "Later" --plan docs/plans/later.md 2>&1)" \
  "plan file not found: docs/plans/later.md (may be filed later)"
chk "and the doc is still created" "yes" "$([ -f "$PLB/pl-b-handoff.md" ] && echo yes || echo no)"
chk_contains "an absolute path is refused" "$(hb "$PL" new pl-c --title X --plan /tmp/p.md 2>&1)" "--plan"
UP=".." # built from a variable: the standalone gate reads a literal parent path as an escape
chk_contains "a .. segment is refused" "$(hb "$PL" new pl-d --title X --plan "docs/$UP/p.md" 2>&1)" "--plan"
chk_contains "a colon is refused" "$(hb "$PL" new pl-e --title X --plan 'a:b.md' 2>&1)" "--plan"
chk_contains "an empty value is refused" "$(hb "$PL" new pl-f --title X --plan '' 2>&1)" "--plan"
chk_contains "a bundle refuses --plan" "$(hb "$PL" new pl-g --orchestrator --children a --title X --plan docs/plans/slice.md 2>&1)" "--plan"
chk_contains "a standalone doc refuses --plan" "$(hb "$PL" new pl-h --standalone --title X --plan docs/plans/slice.md 2>&1)" "--plan"
# The refusals above would also pass on "unknown flag: --plan", so pin the real messages and that
# nothing reached the board.
chk_contains "an absolute path is refused as a bad path" "$(hb "$PL" new pl-c --title X --plan /tmp/p.md 2>&1)" "--plan must be a relative path"
chk_contains "a .. segment is refused as a bad path" "$(hb "$PL" new pl-d --title X --plan "docs/$UP/p.md" 2>&1)" "--plan must be a relative path"
chk_contains "a colon is refused as a bad path" "$(hb "$PL" new pl-e --title X --plan 'a:b.md' 2>&1)" "--plan must be a relative path"
chk_contains "an empty value is refused as empty" "$(hb "$PL" new pl-f --title X --plan '' 2>&1)" "--plan needs a non-empty path"
chk_contains "a bundle refuses --plan with the reason" "$(hb "$PL" new pl-g --orchestrator --children a --title X --plan docs/plans/slice.md 2>&1)" "--plan applies to a coordination doc only"
chk_contains "a standalone doc refuses --plan with the reason" "$(hb "$PL" new pl-h --standalone --title X --plan docs/plans/slice.md 2>&1)" "--plan applies to a coordination doc only"
chk "no refused --plan left a doc" "0" "$(ls "$PLB" | grep -c '^pl-[c-h]-handoff')"
# A credential-shaped plan value is refused BEFORE any message can print it. The token is built from
# parts at run time, so no literal credential sits in this file. The output is captured and compared
# with `case`, since `grep -q` under pipefail gives a false result on SIGPIPE.
PLTOK="AKIA""IOSFODNN7EXAMPLE"
PLRC=0
PLOUT="$(hb "$PL" new pl-s --title X --plan "docs/plans/$PLTOK.md" 2>&1)" || PLRC=$?
chk "a credential-shaped plan value is refused" "yes" "$([ "$PLRC" -ne 0 ] && echo yes || echo no)"
chk "and no doc is written for it" "no" "$([ -f "$PLB/pl-s-handoff.md" ] && echo yes || echo no)"
chk_contains "the refusal names the matched rule" "$PLOUT" "aws-access-key-id"
case "$PLOUT" in
  *"$PLTOK"*) chk "the refusal output never prints the plan value" "absent" "present" ;;
  *) chk "the refusal output never prints the plan value" "absent" "absent" ;;
esac
PLF="$(mkboard)"
PLOUT="$(hb "$PLF" new pl-s --title X --plan "docs/plans/$PLTOK.md" --force-secret "test value" 2>&1)"
chk "--force-secret lets a credential-shaped plan through" "yes" "$([ -f "$PLF/.agents/handoff/pl-s-handoff.md" ] && echo yes || echo no)"
case "$PLOUT" in
  *"$PLTOK"*) chk "a forced plan value is not printed either" "absent" "present" ;;
  *) chk "a forced plan value is not printed either" "absent" "absent" ;;
esac

# A path-shaped field lands in an INDEX.md table cell and in a markdown link, so a character that
# ends the cell or the link target is refused at creation. A colon is not in this set: --plan
# refuses it for its own reason, and a --spec URL needs it.
printf '\npath fields refuse characters that break a table row\n'
PLC="$(mkboard)"
PLCB="$PLC/.agents/handoff"
PLN=0
for PLCH in '|' '<' '>' ')' $'\r' $'\t'; do
  PLN=$((PLN + 1))
  PLOUT="$(hb "$PLC" new pc-p$PLN --title X --plan "docs/a${PLCH}b.md" 2>&1)" || true
  chk_contains "--plan refuses character set member $PLN" "$PLOUT" "--plan must not contain"
  chk "and files no doc for --plan member $PLN" "no" "$([ -f "$PLCB/pc-p$PLN-handoff.md" ] && echo yes || echo no)"
  PLOUT="$(hb "$PLC" new pc-s$PLN --title X --spec "docs/a${PLCH}b.md" 2>&1)" || true
  chk_contains "--spec refuses character set member $PLN" "$PLOUT" "--spec must not contain"
  chk "and files no doc for --spec member $PLN" "no" "$([ -f "$PLCB/pc-s$PLN-handoff.md" ] && echo yes || echo no)"
done
chk_contains "the --plan refusal names the pipe" "$(hb "$PLC" new pc-n1 --title X --plan 'a|b.md' 2>&1)" "a pipe"
chk_contains "the --spec refusal names the pipe" "$(hb "$PLC" new pc-n2 --title X --spec 'a|b.md' 2>&1)" "a pipe"
chk_contains "a --spec URL with a pipe is refused" "$(hb "$PLC" new pc-n3 --title X --spec 'https://example.com/a|b' 2>&1)" "--spec must not contain"
chk_contains "a --spec URL with a closing parenthesis is refused" "$(hb "$PLC" new pc-n4 --title X --spec 'https://example.com/a)b' 2>&1)" "--spec must not contain"
chk_contains "a colon is still refused in --plan" "$(hb "$PLC" new pc-n5 --title X --plan 'a:b.md' 2>&1)" "--plan must be a relative path"
hb "$PLC" new pc-u --title "Linked spec" --spec 'https://example.com/spec?id=1&v=2' > /dev/null 2>&1
chk "a --spec URL with a colon is accepted" "https://example.com/spec?id=1&v=2" "$(meta "$PLCB/pc-u-handoff.md" spec)"
chk_contains "INDEX.md links the spec URL" "$(grep 'pc-u-handoff' "$PLCB/INDEX.md")" "[spec](https://example.com/spec?id=1&v=2)"
# A credential-shaped --spec is refused before any message can print it, as --plan is.
PLOUT="$(hb "$PLC" new pc-c --title X --spec "docs/specs/$PLTOK.md" 2>&1)" || true
chk_contains "a credential-shaped --spec names the matched rule" "$PLOUT" "aws-access-key-id"
chk "and no doc is written for it" "no" "$([ -f "$PLCB/pc-c-handoff.md" ] && echo yes || echo no)"
case "$PLOUT" in
  *"$PLTOK"*) chk "the --spec refusal output never prints the value" "absent" "present" ;;
  *) chk "the --spec refusal output never prints the value" "absent" "absent" ;;
esac
# The same value with a table-breaking character is refused, and the shape message must not echo it.
PLOUT="$(hb "$PLC" new pc-d --title X --spec "docs/specs/$PLTOK|x.md" 2>&1)" || true
case "$PLOUT" in
  *"$PLTOK"*) chk "a credential-shaped --spec with a pipe is never printed" "absent" "present" ;;
  *) chk "a credential-shaped --spec with a pipe is never printed" "absent" "absent" ;;
esac
PLOUT="$(hb "$PLC" new pc-e --title X --plan "docs/plans/$PLTOK|x.md" 2>&1)" || true
case "$PLOUT" in
  *"$PLTOK"*) chk "a credential-shaped --plan with a pipe is never printed" "absent" "present" ;;
  *) chk "a credential-shaped --plan with a pipe is never printed" "absent" "absent" ;;
esac
PLOUT="$(hb "$PLC" new pc-f --title X --spec "docs/specs/$PLTOK.md" --force-secret "test value" 2>&1)"
chk "--force-secret lets a credential-shaped --spec through" "yes" "$([ -f "$PLCB/pc-f-handoff.md" ] && echo yes || echo no)"
case "$PLOUT" in
  *"$PLTOK"*) chk "a forced --spec value is not printed either" "absent" "present" ;;
  *) chk "a forced --spec value is not printed either" "absent" "absent" ;;
esac
chk_contains "a forced --spec is recorded on the Activity log" "$(cat "$PLCB/pc-f-handoff.md")" "secret-scan OVERRIDDEN at creation"
# A title keeps its pipe in the doc but loses it in every INDEX.md cell, as the bundle table already
# does, so the row keeps its column count. A title is prose, so it is reshaped, not refused.
plcols() { # id -> the pipe count of the INDEX.md table row that links the doc
  grep -F "(./$1-handoff.md)" "$PLCB/INDEX.md" | grep '^|' | sed -n 1p | tr -cd '|' | wc -c | tr -d ' '
}
hb "$PLC" new pc-t --title "Build | Test" > /dev/null 2>&1
chk "a title with a pipe is accepted and kept in the doc" "Build | Test" "$(meta "$PLCB/pc-t-handoff.md" title)"
PLHDR="$(grep '^| Handoff | Status | Acts next' "$PLCB/INDEX.md" | tr -cd '|' | wc -c | tr -d ' ')"
chk "an Open row with a pipe in its title keeps the column count" "$PLHDR" "$(plcols pc-t)"
hb "$PLC" new pc-o --orchestrator --children pc-t --title "Bundle | Two" > /dev/null 2>&1
chk "a bundle row with a pipe in its title keeps the column count" "4" "$(plcols pc-o)"
hb "$PLC" new pc-r --standalone --title "Ref | Doc" > /dev/null 2>&1
chk "a standalone row with a pipe in its title keeps the column count" "4" "$(plcols pc-r)"
printf '# H\n' > "$PLC/imp.md"
hb "$PLC" import "$PLC/imp.md" --id pc-i --title "Imp | Doc" > /dev/null 2>&1
chk "an imported row with a pipe in its title keeps the column count" "4" "$(plcols pc-i)"

printf '# p\n' > "$PL/docs/plans/my plan.md"
hb "$PL" new pl-i --title "Spaced" --plan "docs/plans/my plan.md" > /dev/null 2>&1
chk "a path with a space round-trips" "docs/plans/my plan.md" "$(sed -n 's/^plan: "\(.*\)"$/\1/p' "$PLB/pl-i-handoff.md")"
chk "meta reads a spaced plan path whole" "docs/plans/my plan.md" "$(meta "$PLB/pl-i-handoff.md" plan)"
chk_contains "INDEX.md wraps a spaced plan path so it stays a link" "$(grep 'pl-i-handoff' "$PLB/INDEX.md")" "[plan](<docs/plans/my plan.md>)"
chk_contains "list marks a row with a plan" "$(hb "$PL" list | grep 'pl-a-handoff')" "· plan"
chk "list does not mark a row without one" "0" "$(
  hb "$PL" new pl-j --title Plain > /dev/null
  hb "$PL" list | grep 'pl-j-handoff' | grep -c '· plan'
)"
chk_contains "INDEX.md links the plan" "$(grep 'pl-a-handoff' "$PLB/INDEX.md")" "[plan](docs/plans/slice.md)"
hb "$PL" export pl-a --to "Alice" > /dev/null 2>&1
chk_contains "the brief names the plan" "$(cat "$PLB/briefs/pl-a-handoff.brief.md" 2> /dev/null)" "docs/plans/slice.md"
chk_contains "the brief's preflight stops on a missing plan" "$(cat "$PLB/briefs/pl-a-handoff.brief.md" 2> /dev/null)" "STOP — the plan file is missing"
printf '# p\n' > "$PL/docs/plans/it's.md"
hb "$PL" new pl-k --title "Quoted" --plan "docs/plans/it's.md" > /dev/null 2>&1
hb "$PL" export pl-k --to "Alice" > /dev/null 2>&1
chk "a single quote in the plan path stays shell-safe in the brief" "yes" "$(
  grep -q "^\[ -f 'docs/plans/it'\\\\''s.md' \]" "$PLB/briefs/pl-k-handoff.brief.md" && echo yes || echo no
)"

printf '\nverification boxes are named in the evidence\n'
VB="$(mkboard)"
VBB="$VB/.agents/handoff"
hb "$VB" new vb-a --title "Boxes" > /dev/null
insert_into_verify "$VBB/vb-a-handoff.md" '- unit — pytest tests/test_parser.py
- live — run the CLI on the fixture board
- perf — n/a — no hot path in this slice
```text
- fenced — not a box
```
<!--
- commented — not a box
-->
- Tests — prose, not a box'
hb "$VB" claim vb-a "w" > /dev/null
OUT="$(hb "$VB" release vb-a --for-review "unittest passed")"
chk_contains "for-review warns about the boxes the note leaves out" "$OUT" "does not name the box(es) declared in ## Verify: unit, live"
chk "a box inside another word is not covered" "1" "$(printf '%s' "$OUT" | grep -c 'unit, live')"
chk "fenced, commented and capitalised lines are not boxes" "0" "$(printf '%s' "$OUT" | grep -c 'fenced\|commented\|Tests')"
chk "an n/a box is never missing" "0" "$(printf '%s' "$OUT" | grep -c 'perf')"
chk "the release still happens" "pending" "$(sed -n 's/^review: //p' "$VBB/vb-a-handoff.md")"
hb "$VB" claim vb-a "r" > /dev/null
OUT="$(hb "$VB" release vb-a --status done --verified-by "unit — ok")"
chk_contains "done warns and names the missing box" "$OUT" "--verified-by does not name the box(es) declared in ## Verify: live"
chk "and still archives" "yes" "$([ -f "$VBB/archive/vb-a-handoff.md" ] && echo yes || echo no)"
hb "$VB" new vb-b --title "Covered" > /dev/null
insert_into_verify "$VBB/vb-b-handoff.md" '- unit — pytest
- live — the CLI'
hb "$VB" claim vb-b "w" > /dev/null
OUT="$(hb "$VB" release vb-b --for-review)"
chk_contains "an empty note names every box" "$OUT" "does not name the box(es) declared in ## Verify: unit, live"
hb "$VB" claim vb-b "r" > /dev/null
OUT="$(hb "$VB" release vb-b --status done --verified-by "UNIT — 14 passed; Live — list shows the row")"
chk_contains "evidence that names every box still closes the doc" "$OUT" "→ done"
chk "evidence that names every box warns about nothing" "0" "$(printf '%s' "$OUT" | grep -c 'does not name the box')"
hb "$VB" new vb-c --title "Old shape" > /dev/null
insert_into_verify "$VBB/vb-c-handoff.md" 'Run the selftest and read the output.'
OUT="$(hb "$VB" release vb-c --status done --verified-by "ran it — file.sh:1")"
chk_contains "a doc with no boxes still closes" "$OUT" "→ done"
chk "a doc with no boxes gets no box warning" "0" "$(printf '%s' "$OUT" | grep -c 'box')"

printf '\nopen calls go back to the person\n'
OC="$(mkboard)"
OCB="$OC/.agents/handoff"
hb "$OC" new oc-a --title "Calls" > /dev/null
cat >> "$OCB/oc-a-handoff.md" << 'DOCEOF'

## Open calls

- Keep the old flag one more release? — remove it now — a script may still pass it
- Rename the column? — keep the name — a report reads it
- Split the module? — no — none — answered — not now
- Cache the index? — no — slow list — answered
DOCEOF
chk_contains "list counts the unanswered calls" "$(hb "$OC" list | grep 'oc-a-handoff')" "3 open calls"
hb "$OC" claim oc-a "w" > /dev/null
OUT="$(hb "$OC" release oc-a --status done --verified-by "ran it — file.sh:1")"
chk_contains "done warns with the count" "$OUT" "closed with 3 unanswered open call(s)"
chk_contains "and lists a call" "$OUT" "Rename the column?"
chk_contains "and gives the way back" "$OUT" "release oc-a-handoff --status open, then release oc-a-handoff --for-review"
chk_contains "the Activity log records the exception" "$(cat "$OCB/archive/oc-a-handoff.md")" "closed with 3 unanswered open call(s)"
chk "the release still closes the doc" "yes" "$([ -f "$OCB/archive/oc-a-handoff.md" ] && echo yes || echo no)"
hb "$OC" new oc-b --title "All answered" > /dev/null
printf '\n## Open calls\n\n- A? — b — c — answered — b\n' >> "$OCB/oc-b-handoff.md"
chk "a doc with every call answered shows no count" "0" "$(hb "$OC" list | grep 'oc-b-handoff' | grep -c 'open call')"
hb "$OC" new oc-c --title "Template" > /dev/null
chk "a new doc from the template has an Open calls section" "1" "$(grep -c '^## Open calls$' "$OCB/oc-c-handoff.md")"
chk "and the template comments hold no call or box line" "0" "$(grep -c '^- ' "$OCB/oc-c-handoff.md")"
hb "$OC" claim oc-c "w" > /dev/null
OUT="$(hb "$OC" release oc-c --status done --verified-by "ran it — file.sh:1")"
chk_contains "the template doc closes" "$OUT" "→ done"
chk "and closes with no box or call warning" "0" "$(printf '%s' "$OUT" | grep -c 'open call\|does not name the box')"
# One call counts once: a single call reads "1 open call", and "answered" without the marker stays open.
hb "$OC" new oc-e --title "One" > /dev/null
printf '\n## Open calls\n\n- x — answered\n' >> "$OCB/oc-e-handoff.md"
chk_contains "one call reads as singular" "$(hb "$OC" list | grep 'oc-e-handoff')" "· 1 open call"
chk "and not as plural" "0" "$(hb "$OC" list | grep 'oc-e-handoff' | grep -c 'open calls')"
# A call inside a fence or a comment is text, and a call after the next heading is not in the section.
hb "$OC" new oc-f --title "Fenced" > /dev/null
cat >> "$OCB/oc-f-handoff.md" << 'DOCEOF'

## Open calls

```text
- fenced? — a — b
```
<!--
- commented? — a — b
-->
- real? — a — b

## Suggested skills

- not a call? — a — b
DOCEOF
chk_contains "only the real call counts" "$(hb "$OC" list | grep 'oc-f-handoff')" "· 1 open call"
# Parity: the banner and list count the same calls, on a prefix-layout board too.
hb "$OC" new oc-d --title "Parity" > /dev/null
printf '\n## Open calls\n\n- One? — a — b\n- Two? — a — b\n' >> "$OCB/oc-d-handoff.md"
cp "$SRC/hooks.sh" "$OCB/scripts/hooks.sh"
oc_rows() { # board -> the banner, one row per line
  (cd "$1" && printf '{}' | bash "$1/.agents/handoff/scripts/hooks.sh" --kind sessionstart --tool claude --project-dir "$1" 2>&1) \
    | awk '{ gsub(/\\n/, "\n"); print }'
}
chk_contains "the banner shows the same count as list" "$(oc_rows "$OC" | grep 'oc-d-handoff')" "2 open calls"
chk "the counting program is identical in both files" \
  "$(sed -n '/# open-calls-awk:begin/,/# open-calls-awk:end/p' "$SRC/handoff")" \
  "$(sed -n '/# open-calls-awk:begin/,/# open-calls-awk:end/p' "$SRC/hooks.sh")"
chk "and the shared program is not empty" "yes" "$([ -n "$(sed -n '/# open-calls-awk:begin/,/# open-calls-awk:end/p' "$SRC/handoff")" ] && echo yes || echo no)"
OP="$(mkboard)"
OPB="$OP/.agents/handoff"
printf '{\n  "topology": "single-repo",\n  "ttlHours": 4,\n  "groupLayout": "prefix",\n  "groups": ["libs"]\n}\n' > "$OPB/handoff.json"
ohp() { HANDOFF_GROUP=libs hb "$OP" "$@"; }
ohp new op-a --title "Prefix parity" > /dev/null
printf '\n## Open calls\n\n- One? — a — b\n- Two? — a — b\n- Three? — a — b — answered — c\n' >> "$OPB/libs--op-a-handoff.md"
cp "$SRC/hooks.sh" "$OPB/scripts/hooks.sh"
chk_contains "list counts the calls on a prefix board" "$(ohp list | grep 'op-a-handoff')" "2 open calls"
OP_BANNER="$( (cd "$OP" && printf '{}' | HANDOFF_GROUP=libs bash "$OPB/scripts/hooks.sh" --kind sessionstart --tool claude --project-dir "$OP" 2>&1) | awk '{ gsub(/\\n/, "\n"); print }')"
chk_contains "the banner shows the same count on a prefix board" "$(printf '%s\n' "$OP_BANNER" | grep 'op-a-handoff')" "2 open calls"

printf '\nopen calls ignore the Activity log lines that follow them\n'
# log_activity appends "- DATE — message" at the end of the file, so a doc whose Open calls section
# comes after Activity (an older doc, or a hand-appended section) has log lines under that heading.
OA="$(mkboard)"
OAB="$OA/.agents/handoff"
hb "$OA" new oa-a --title "Late section" > /dev/null
printf '\n## Activity\n\n- 2026-01-01 — made\n\n## Open calls\n\n- Real call? — yes — none\n' >> "$OAB/oa-a-handoff.md"
hb "$OA" claim oa-a "w" > /dev/null
hb "$OA" release oa-a --status open > /dev/null
hb "$OA" claim oa-a "w" > /dev/null
hb "$OA" checkpoint oa-a "moved on" > /dev/null
chk "the log lines really sit under the Open calls heading" "yes" "$(
  awk '/^## Open calls$/ { i = 1; next } i && /^- [0-9][0-9][0-9][0-9]-/ { f = 1 } END { print f ? "yes" : "no" }' "$OAB/oa-a-handoff.md"
)"
chk_contains "list counts the one real call" "$(hb "$OA" list | grep 'oa-a-handoff')" "· 1 open call"
chk "and not as plural" "0" "$(hb "$OA" list | grep 'oa-a-handoff' | grep -c 'open calls')"
OUT="$(hb "$OA" release oa-a --status done --verified-by "ran it — file.sh:1")"
chk_contains "done counts only the real call" "$OUT" "closed with 1 unanswered open call(s)"
chk_contains "and lists it" "$OUT" "Real call?"
chk "and lists no log line as a call" "0" "$(printf '%s\n' "$OUT" | grep -c '^    - [0-9][0-9][0-9][0-9]-')"

printf '\nverification boxes are read under gawk in a UTF-8 locale\n'
# gawk counts characters, not bytes, in a UTF-8 locale. A parser that cuts the em dash by byte
# offset finds no box there, and the box warning never fires.
if command -v gawk > /dev/null 2>&1; then
  GB="$(mkboard)"
  hb "$GB" new gb-a --title "Gawk" > /dev/null
  insert_into_verify "$GB/.agents/handoff/gb-a-handoff.md" '- unit — pytest tests/test_parser.py'
  chk "doc_boxes finds a box under gawk and LC_ALL=C.UTF-8" "unit" "$(
    cd "$GB/.agents" \
      && export LC_ALL=C.UTF-8 HANDOFF_NO_MAIN=1 \
      && . ./handoff/handoff \
      && awk() { gawk "$@"; } \
        && doc_boxes "$GB/.agents/handoff/gb-a-handoff.md"
  )"
else
  printf '  [SKIP] gawk is not installed — doc_boxes is not checked under a UTF-8 awk\n'
fi
