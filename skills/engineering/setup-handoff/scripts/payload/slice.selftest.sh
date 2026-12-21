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
chk_contains "INDEX.md wraps a spaced plan path so it stays a link" "$(grep 'pl-i-handoff' "$PLB/INDEX.md")" "[plan](<$UP/$UP/docs/plans/my plan.md>)"
chk_contains "list marks a row with a plan" "$(hb "$PL" list | grep 'pl-a-handoff')" "· plan"
chk "list does not mark a row without one" "0" "$(
  hb "$PL" new pl-j --title Plain > /dev/null
  hb "$PL" list | grep 'pl-j-handoff' | grep -c '· plan'
)"
chk_contains "INDEX.md links the plan" "$(grep 'pl-a-handoff' "$PLB/INDEX.md")" "[plan]($UP/$UP/docs/plans/slice.md)"
hb "$PL" export pl-a --to "Alice" > /dev/null 2>&1
chk_contains "the brief names the plan" "$(cat "$PLB/briefs/pl-a-handoff.brief.md" 2> /dev/null)" "docs/plans/slice.md"
chk_contains "the brief's preflight stops on a missing plan" "$(cat "$PLB/briefs/pl-a-handoff.brief.md" 2> /dev/null)" "STOP — the plan file is missing"
printf '# p\n' > "$PL/docs/plans/it's.md"
hb "$PL" new pl-k --title "Quoted" --plan "docs/plans/it's.md" > /dev/null 2>&1
hb "$PL" export pl-k --to "Alice" > /dev/null 2>&1
chk "a single quote in the plan path stays shell-safe in the brief" "yes" "$(
  grep -q "^\[ -f 'docs/plans/it'\\\\''s.md' \]" "$PLB/briefs/pl-k-handoff.brief.md" && echo yes || echo no
)"

printf '\nplan and spec links in INDEX.md resolve against the index folder\n'
# A markdown link resolves against the folder of the file that holds it, so a link to a repo path
# from INDEX.md needs the path from that folder. It must also read the same from any directory.
LK="$(mkboard)"
LKB="$LK/.agents/handoff"
mkdir -p "$LK/docs/plans" "$LK/docs/specs" "$LK/sub/deeper"
printf '# plan\n' > "$LK/docs/plans/lk.md"
printf '# plan\n' > "$LK/docs/plans/lk plan.md"
printf '# spec\n' > "$LK/docs/specs/lk.md"
mkdir -p "$LK/docs/plans/a-dir"
hb "$LK" new lk-a --title "Linked" --plan docs/plans/lk.md --spec docs/specs/lk.md > /dev/null
hb "$LK" new lk-b --title "Spaced" --plan "docs/plans/lk plan.md" > /dev/null
hb "$LK" new lk-c --title "Missing" --plan docs/plans/none.md --spec docs/specs/none.md > /dev/null
hb "$LK" new lk-d --title "ById" --spec lk-a > /dev/null
hb "$LK" new lk-e --title "Closed" > /dev/null
hb "$LK" new lk-g --title "DirPlan" --plan docs/plans/a-dir > /dev/null
hb "$LK" claim lk-e "w" > /dev/null
hb "$LK" release lk-e --status done --verified-by "ran it — file.sh:1" > /dev/null
hb "$LK" new lk-f --title "ByArchivedId" --spec lk-e > /dev/null
lk_index() { # run-dir index-file -> the index text, minus the line that carries the generation minute
  (cd "$1" && "$LKB/handoff" index > /dev/null 2>&1)
  grep -v '^Coordination board' "$2"
}
lk_target() { # index-text title kind -> the link target of that row, angle brackets removed
  printf '%s\n' "$1" | grep -F "| [$2](" \
    | sed -n "s/.*\[$3\](<\([^>]*\)>).*/\1/p; s/.*\[$3\](\([^<)][^)]*\)).*/\1/p"
}
lk_reaches() { # index-folder target -> yes when the target is a file from that folder
  [ -n "$2" ] && [ -f "$1/$2" ] && echo yes || echo no
}
LK_ROOT="$(lk_index "$LK" "$LKB/INDEX.md")"
LK_SUB="$(lk_index "$LK/sub/deeper" "$LKB/INDEX.md")"
chk "INDEX.md is byte-identical from the repo root and from a subdirectory" "same" \
  "$([ "$LK_ROOT" = "$LK_SUB" ] && echo same || echo differs)"
chk "the plan link is the path from the index folder" "$UP/$UP/docs/plans/lk.md" "$(lk_target "$LK_SUB" Linked plan)"
chk "the plan link reaches the real file" "yes" "$(lk_reaches "$LKB" "$(lk_target "$LK_SUB" Linked plan)")"
chk "the spec path link is the path from the index folder" "$UP/$UP/docs/specs/lk.md" "$(lk_target "$LK_SUB" Linked spec)"
chk "the spec path link reaches the real file" "yes" "$(lk_reaches "$LKB" "$(lk_target "$LK_SUB" Linked spec)")"
chk "a spaced plan path is wrapped in angle brackets and reaches the file" "yes" \
  "$(lk_reaches "$LKB" "$(lk_target "$LK_SUB" Spaced plan)")"
chk_contains "the spaced plan row uses the angle-bracket form" "$LK_SUB" "[plan](<$UP/$UP/docs/plans/lk plan.md>)"
chk_contains "a missing plan renders as plain text" "$(printf '%s\n' "$LK_SUB" | grep -F '| [Missing](')" " · plan docs/plans/none.md"
chk_contains "a missing spec renders as plain text" "$(printf '%s\n' "$LK_SUB" | grep -F '| [Missing](')" " · spec docs/specs/none.md"
chk "a plan that is a directory renders as plain text" "" "$(lk_target "$LK_ROOT" DirPlan plan)"
chk_contains "a board-id spec links to the doc" "$LK_SUB" "[spec](./lk-a-handoff.md)"
chk "an archived board-id spec links into archive/" "./archive/lk-e-handoff.md" "$(lk_target "$LK_SUB" ByArchivedId spec)"
chk "and that link reaches the archived doc" "yes" "$(lk_reaches "$LKB" "$(lk_target "$LK_SUB" ByArchivedId spec)")"
# The stored value stays as written: only the rendered link changes.
chk "the plan value in the doc stays repo-relative" "docs/plans/lk.md" "$(meta "$LKB/lk-a-handoff.md" plan)"

# A board in a group subfolder writes its index one level down, so the same link gains a segment.
LG="$(mkboard)"
LGB="$LG/.agents/handoff"
mkdir -p "$LG/docs/plans"
printf '# plan\n' > "$LG/docs/plans/lg.md"
printf '{\n  "topology": "single-repo",\n  "ttlHours": 4,\n  "groupLayout": "subfolder",\n  "groups": ["libs"]\n}\n' > "$LGB/handoff.json"
HANDOFF_GROUP=libs hb "$LG" new lg-a --title "Grouped" --plan docs/plans/lg.md > /dev/null
HANDOFF_GROUP=libs hb "$LG" new lg-b --title "GroupedSpec" --spec lg-a > /dev/null
(cd "$LG/docs" && HANDOFF_GROUP=libs "$LGB/handoff" index > /dev/null 2>&1)
LG_IDX="$(cat "$LGB/libs/INDEX.md" 2> /dev/null)"
chk "a subfolder group's plan link is the path from the group folder" "$UP/$UP/$UP/docs/plans/lg.md" "$(lk_target "$LG_IDX" Grouped plan)"
chk "and it reaches the real file" "yes" "$(lk_reaches "$LGB/libs" "$(lk_target "$LG_IDX" Grouped plan)")"
chk "a board-id spec in a group links to the doc beside the index" "./lg-a-handoff.md" "$(lk_target "$LG_IDX" GroupedSpec spec)"

# A dedicated board is its own repository. Repo paths on a dedicated board come from a per-machine
# cache, so a link would differ between machines. It renders plain text, the same on every run.
DD="$(mktemp -d)"
git -C "$DD" init -q
git -C "$DD" config user.email "test@example.com"
git -C "$DD" config user.name "test"
git -C "$DD" remote add origin "git@github.com:acme/acme-board.git"
mkdir -p "$DD/scripts" "$DD/templates" "$DD/archive" "$DD/docs/plans"
cp "$SRC/handoff" "$DD/handoff"
cp "$SRC/config.sh" "$DD/scripts/config.sh"
cp "$TPL"/handoff-*-template.md "$DD/templates/"
chmod +x "$DD/handoff"
printf '# plan\n' > "$DD/docs/plans/dd.md"
dd_run() { (cd "$1" && shift && "$DD/handoff" "$@") 2>&1; }
dd_run "$DD" new dd-a --title "Dedicated" --plan docs/plans/dd.md --spec docs/plans/dd.md > /dev/null
dd_run "$DD" new dd-b --title "DedicatedId" --spec dd-a > /dev/null
dd_run "$DD" index > /dev/null
DD_ROOT="$(grep -v '^Coordination board' "$DD/INDEX.md")"
dd_run "$DD/docs" index > /dev/null
DD_SUB="$(grep -v '^Coordination board' "$DD/INDEX.md")"
chk_contains "a dedicated board renders the plan as plain text" "$DD_ROOT" "| [Dedicated](./dd-a-handoff.md) · spec docs/plans/dd.md · plan docs/plans/dd.md |"
chk "a dedicated board has no plan link even when the file exists from here" "0" "$(printf '%s\n' "$DD_ROOT" | grep -c '\[plan\]')"
chk "and no spec path link" "0" "$(printf '%s\n' "$DD_ROOT" | grep -c '\[spec\](<\{0,1\}docs')"
chk "a dedicated board's INDEX.md is the same from any directory" "same" "$([ "$DD_ROOT" = "$DD_SUB" ] && echo same || echo differs)"
chk_contains "a board-id spec still links on a dedicated board" "$DD_ROOT" "[spec](./dd-a-handoff.md)"

# A cross-repo board holds docs for several repositories, so no single repository root applies,
# even when the board sits inside some repository.
printf '{\n  "topology": "cross-repo",\n  "ttlHours": 4\n}\n' > "$LKB/handoff.json"
LK_X="$(lk_index "$LK" "$LKB/INDEX.md")"
chk "a cross-repo board renders the plan as plain text" "0" "$(printf '%s\n' "$LK_X" | grep -c '\[plan\]')"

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

printf '\nbox and open-call parsing edge cases (ADR 0041)\n'
# The readers skip fenced blocks and comment blocks. These cases pin the shapes around them.
# Each doc is a bare file, since doc_boxes and open_calls take a path and need no board.
EC="$(mktemp -d)"
ec_join() { tr '\n' ',' | sed 's/,$//'; } # lines -> a comma list
crlf() { awk '{ printf "%s\r\n", $0 }'; } # stdin -> the same lines with CRLF endings

# 1. An unclosed comment hides the rest of ITS section and nothing after the next heading.
cat > "$EC/unclosed.md" << 'DOCEOF'
## Where

<!-- never closed

## Verify

- unit — pytest

## Open calls

- Still counted? — yes — none
DOCEOF
chk "an unclosed comment before a heading does not hide the boxes" "unit" "$(doc_boxes "$EC/unclosed.md" | ec_join)"
chk "an unclosed comment before a heading does not hide the calls" "- Still counted? — yes — none" "$(open_calls "$EC/unclosed.md" | ec_join)"
cat > "$EC/unclosed-in.md" << 'DOCEOF'
## Verify

- unit — pytest
<!-- never closed
- hidden — not a box

## Open calls

<!-- never closed
- hidden? — a — b

## Decisions

- not a call? — a — b

## Open calls

- again? — a — b
DOCEOF
chk "an unclosed comment hides the rest of its own Verify section" "unit" "$(doc_boxes "$EC/unclosed-in.md" | ec_join)"
chk "an unclosed comment in Open calls ends at the next heading" "- again? — a — b" "$(open_calls "$EC/unclosed-in.md" | ec_join)"

# 2. A ~~~ fence and a fence indented up to three spaces are fences.
cat > "$EC/fences.md" << 'DOCEOF'
## Verify

- unit — pytest
~~~text
- tilde — not a box
~~~
   ```text
- indented — not a box
   ```
- live — the CLI

## Open calls

~~~text
- tilde? — a — b
~~~
  ```text
- indented? — a — b
  ```
- real? — a — b
DOCEOF
chk "a ~~~ fence and an indented fence hide boxes" "unit,live" "$(doc_boxes "$EC/fences.md" | ec_join)"
chk "a ~~~ fence and an indented fence hide calls" "- real? — a — b" "$(open_calls "$EC/fences.md" | ec_join)"
cat > "$EC/fence-kinds.md" << 'DOCEOF'
## Verify

```text
~~~
- inner — still inside the backtick fence
~~~
```
- after — a box
DOCEOF
chk "a ~~~ line does not close a backtick fence" "after" "$(doc_boxes "$EC/fence-kinds.md" | ec_join)"

# 3. A fence line inside a comment is text and does not flip the fence state.
cat > "$EC/fence-in-comment.md" << 'DOCEOF'
## Verify

<!--
```text
-->
- unit — pytest
- live — the CLI

## Decisions

- decided — not a box

## Open calls

<!--
```text
-->
- real? — a — b
- second? — a — b — answered — c
- third? — a — b
DOCEOF
chk "a fence line inside a comment keeps the later boxes" "unit,live" "$(doc_boxes "$EC/fence-in-comment.md" | ec_join)"
chk "a fence line inside a comment keeps the later calls" "- real? — a — b,- third? — a — b" "$(open_calls "$EC/fence-in-comment.md" | ec_join)"

# 4. A heading with trailing space or a CR still matches. The CR case broke doc_section for every section.
cat > "$EC/headings.md" << 'DOCEOF'
## Where

src/a.sh:1

## Verify

- unit — pytest

## Open calls

- Heading? — a — b

## Suggested skills

- not a call? — a — b
DOCEOF
crlf < "$EC/headings.md" > "$EC/headings-crlf.md"
sed 's/^\(## .*\)$/\1  /' "$EC/headings.md" > "$EC/headings-space.md"
chk "doc_section reads a heading that ends in a CR" "src/a.sh:1" "$(doc_section "$EC/headings-crlf.md" Where | tr -d '\r\n')"
chk "doc_section reads a heading that ends in spaces" "src/a.sh:1" "$(doc_section "$EC/headings-space.md" Where | tr -d '\r\n')"
chk "doc_boxes reads a CRLF doc" "unit" "$(doc_boxes "$EC/headings-crlf.md" | ec_join)"
chk "doc_boxes reads headings with trailing spaces" "unit" "$(doc_boxes "$EC/headings-space.md" | ec_join)"
chk "open_calls reads a CRLF doc and stops at the next heading" "1" "$(open_calls "$EC/headings-crlf.md" | awk 'END { print NR }')"
chk "open_calls reads headings with trailing spaces and stops at the next one" "1" "$(open_calls "$EC/headings-space.md" | awk 'END { print NR }')"

# 5. M-5. A standalone doc holds no slice: list shows no call count and retiring it warns of none.
SA="$(mkboard)"
SAB="$SA/.agents/handoff"
hb "$SA" new sa-a --standalone --title "Reference" > /dev/null
printf '\n## Open calls\n\n- Keep it? — yes — none\n' >> "$SAB/sa-a-handoff.md"
chk "list shows the standalone row" "1" "$(hb "$SA" list | grep -c 'sa-a-handoff')"
chk "list shows no open-call count on a standalone row" "0" "$(hb "$SA" list | grep 'sa-a-handoff' | grep -c 'open call')"
OUT="$(hb "$SA" release sa-a --status done)"
chk_contains "a standalone doc retires" "$OUT" "Retired standalone"
chk "and retiring it warns of no open call" "0" "$(printf '%s' "$OUT" | grep -c 'open call')"

# 7. T2-c. What the warning says about the boxes.
VE="$(mkboard)"
VEB="$VE/.agents/handoff"
hb "$VE" new ve-a --title "Named" > /dev/null
insert_into_verify "$VEB/ve-a-handoff.md" '- unit — pytest
- live — the CLI'
hb "$VE" claim ve-a "w" > /dev/null
OUT="$(hb "$VE" release ve-a --for-review "unit passed; live ran the CLI")"
chk_contains "a for-review note that names every box releases" "$OUT" "awaiting review"
chk "and warns about no box" "0" "$(printf '%s' "$OUT" | grep -c 'does not name the box')"
# Whole word means grep -w: a hyphen ends a word. "unit-tests" names the box "unit", "unittest" does not.
cat > "$EC/words.md" << 'DOCEOF'
## Verify

- unit — pytest
- live — the CLI
DOCEOF
chk "evidence that says unit-tests names the box unit" "live" "$(missing_boxes "$EC/words.md" "unit-tests passed" | ec_join)"
chk "evidence that says unittest does not name the box unit" "unit,live" "$(missing_boxes "$EC/words.md" "unittest passed" | ec_join)"
cat > "$EC/dupes.md" << 'DOCEOF'
## Verify

- unit — pytest
- live — the CLI
- unit — pytest again
DOCEOF
chk "a box declared twice is listed once when missing" "unit,live" "$(missing_boxes "$EC/dupes.md" "nothing" | ec_join)"

printf '\nverification boxes are read under gawk in a UTF-8 locale\n'
# gawk counts characters, not bytes, in a UTF-8 locale. A parser that cuts the em dash by byte
# offset finds no box there, and the box warning never fires. A host with no UTF-8 locale makes
# gawk count bytes, and this check would then pass without proving anything. So the check picks a
# locale in which gawk really counts the em dash as one character, and skips out loud when none exists.
if command -v gawk > /dev/null 2>&1; then
  GLOC=""
  for GL in C.UTF-8 C.utf8 en_US.UTF-8 en_US.utf8; do
    if [ "$(LC_ALL="$GL" gawk 'BEGIN { print length("—") }' 2> /dev/null)" = 1 ]; then
      GLOC="$GL"
      break
    fi
  done
  if [ -z "$GLOC" ]; then
    printf '  [SKIP] gawk counts bytes here (no UTF-8 locale among C.UTF-8 and en_US.UTF-8) — doc_boxes is not checked under a UTF-8 awk\n'
  else
    GB="$(mkboard)"
    hb "$GB" new gb-a --title "Gawk" > /dev/null
    insert_into_verify "$GB/.agents/handoff/gb-a-handoff.md" '- unit — pytest tests/test_parser.py'
    chk "doc_boxes finds a box under gawk and LC_ALL=$GLOC" "unit" "$(
      cd "$GB/.agents" \
        && export LC_ALL="$GLOC" HANDOFF_NO_MAIN=1 \
        && . ./handoff/handoff \
        && awk() { gawk "$@"; } \
          && doc_boxes "$GB/.agents/handoff/gb-a-handoff.md"
    )"
    chk "open_calls counts a call under gawk and LC_ALL=$GLOC" "1" "$(
      export LC_ALL="$GLOC"
      awk() { gawk "$@"; }
      open_calls "$EC/headings.md" | awk 'END { print NR }'
    )"
  fi
else
  printf '  [SKIP] gawk is not installed — doc_boxes is not checked under a UTF-8 awk\n'
fi

printf '\nevery free-text INDEX.md cell is escaped, not only the title\n'
# A hand edit puts a pipe in a frontmatter value. The doc keeps it. Every INDEX.md table drops it,
# so the row keeps its column count. `environment` is slugified on read, so it never held one.
IX="$(mkboard)"
IXB="$IX/.agents/handoff"
ix_pipes() { # file id -> the pipe count of the first table row that links the doc
  grep -F "$1" "$2" | grep '^|' | sed -n 1p | tr -cd '|' | wc -c | tr -d ' '
}
hb "$IX" new ix-a --title "Cells" > /dev/null
for IXK in audience severity blocked_on environment updated; do
  set_field "$IXB/ix-a-handoff.md" "$IXK" "x|y"
done
hb "$IX" index > /dev/null
IXHDR="$(grep '^| Handoff | Status | Acts next' "$IXB/INDEX.md" | tr -cd '|' | wc -c | tr -d ' ')"
chk "the doc keeps the pipe in its audience" "x|y" "$(meta "$IXB/ix-a-handoff.md" audience)"
chk "an Open row with a pipe in each free-text cell keeps the column count" "$IXHDR" "$(ix_pipes ix-a-handoff.md "$IXB/INDEX.md")"
hb "$IX" new ix-s --standalone --title "Ref" > /dev/null
set_field "$IXB/ix-s-handoff.md" status "x|y"
set_field "$IXB/ix-s-handoff.md" updated "x|y"
hb "$IX" index > /dev/null
chk "a standalone row with a pipe in its status and date keeps the column count" "4" "$(ix_pipes ix-s-handoff.md "$IXB/INDEX.md")"
hb "$IX" new ix-d --title "Done" > /dev/null
hb "$IX" claim ix-d "w" > /dev/null
hb "$IX" release ix-d --status done --verified-by "ran it — file.sh:1" > /dev/null
set_field "$IXB/archive/ix-d-handoff.md" status "x|y"
set_field "$IXB/archive/ix-d-handoff.md" verified_at "x|y"
hb "$IX" index > /dev/null
chk "an Archive row with a pipe in its status and date keeps the column count" "4" "$(ix_pipes ix-d-handoff.md "$IXB/INDEX.md")"
# The roll-up of a grouped board has its own table.
IR="$(mkboard)"
IRB="$IR/.agents/handoff"
printf '{\n  "topology": "single-repo",\n  "ttlHours": 4,\n  "groupLayout": "prefix",\n  "groups": ["libs"]\n}\n' > "$IRB/handoff.json"
HANDOFF_GROUP=libs hb "$IR" new ix-r --title "Rolled" > /dev/null
for IXK in audience severity updated; do
  set_field "$IRB/libs--ix-r-handoff.md" "$IXK" "x|y"
done
hb "$IR" index > /dev/null
IRHDR="$(grep '^| Handoff | Status | Acts next' "$IRB/INDEX.md" | tr -cd '|' | wc -c | tr -d ' ')"
chk "a roll-up row with a pipe in each free-text cell keeps the column count" "$IRHDR" "$(ix_pipes ix-r-handoff "$IRB/INDEX.md")"

printf '\na hand-edited plan or spec renders as plain text, and import checks them\n'
PX="$(mkboard)"
PXB="$PX/.agents/handoff"
hb "$PX" new px-a --title "Edited" > /dev/null
set_field "$PXB/px-a-handoff.md" plan "a|b.md"
set_field "$PXB/px-a-handoff.md" spec "https://example.com/a)b"
hb "$PX" index > /dev/null
PXROW="$(grep -F 'px-a-handoff.md' "$PXB/INDEX.md" | grep '^|' | sed -n 1p)"
PXHDR="$(grep '^| Handoff | Status | Acts next' "$PXB/INDEX.md" | tr -cd '|' | wc -c | tr -d ' ')"
chk "a hand-edited plan with a pipe keeps the column count" "$PXHDR" "$(printf '%s' "$PXROW" | tr -cd '|' | wc -c | tr -d ' ')"
chk_contains "and renders as plain text with the pipe dropped" "$PXROW" " · plan ab.md"
chk "and never as a link" "0" "$(printf '%s' "$PXROW" | grep -c '\[plan\]')"
chk_contains "a hand-edited spec URL with a closing parenthesis renders as plain text" "$PXROW" " · spec https://example.com/a)b"
chk "and never as a link" "0" "$(printf '%s' "$PXROW" | grep -c '\[spec\]')"
chk "the doc keeps its plan value" "a|b.md" "$(meta "$PXB/px-a-handoff.md" plan)"
printf -- '---\nid: px-i\ntitle: Imported\ntype: coordination\nstatus: open\nplan: a|b.md\n---\n\n# Imported\n' > "$PX/imp-plan.md"
PXOUT="$(hb "$PX" import "$PX/imp-plan.md" --id px-i --type coordination 2>&1)" || true
chk_contains "import refuses a plan with a pipe" "$PXOUT" "--plan must not contain a pipe"
chk "and files no doc for it" "no" "$([ -f "$PXB/px-i-handoff.md" ] && echo yes || echo no)"
printf -- '---\nid: px-j\ntitle: Imported\ntype: coordination\nstatus: open\nspec: "https://example.com/a)b"\n---\n\n# Imported\n' > "$PX/imp-spec.md"
PXOUT="$(hb "$PX" import "$PX/imp-spec.md" --id px-j --type coordination 2>&1)" || true
chk_contains "import refuses a spec with a closing parenthesis" "$PXOUT" "--spec must not contain a closing parenthesis"
chk "and files no doc for it" "no" "$([ -f "$PXB/px-j-handoff.md" ] && echo yes || echo no)"
printf -- '---\nid: px-k\ntitle: Imported\ntype: coordination\nstatus: open\nplan: docs/ok.md\nspec: https://example.com/ok\n---\n\n# Imported\n' > "$PX/imp-ok.md"
hb "$PX" import "$PX/imp-ok.md" --id px-k --type coordination > /dev/null 2>&1
chk "import still accepts a clean plan" "docs/ok.md" "$(meta "$PXB/px-k-handoff.md" plan)"
chk "and a clean spec" "https://example.com/ok" "$(meta "$PXB/px-k-handoff.md" spec)"

printf '\na title is reshaped so the frontmatter stays one plain line\n'
TT="$(mkboard)"
TTB="$TT/.agents/handoff"
tt_ok() { # doc -> ok when every frontmatter line is a "key:" line
  awk 'NR == 1 { next } $0 == "---" { exit } $0 !~ /^[a-z_]+:/ { bad = 1 } END { print bad ? "bad" : "ok" }' "$1"
}
hb "$TT" new tt-a --title "| piped" > /dev/null 2>&1
chk "a leading pipe is dropped from the title" "piped" "$(meta "$TTB/tt-a-handoff.md" title)"
chk "and the frontmatter parses" "ok" "$(tt_ok "$TTB/tt-a-handoff.md")"
hb "$TT" new tt-b --title "$(printf 'line one\nline two')" > /dev/null 2>&1
chk "a line break in the title becomes one space" "line one line two" "$(meta "$TTB/tt-b-handoff.md" title)"
chk "and the frontmatter parses after a line break" "ok" "$(tt_ok "$TTB/tt-b-handoff.md")"
hb "$TT" new tt-c --title "> |  folded" > /dev/null 2>&1
chk "leading greater-than and pipe signs are dropped with the spaces after them" "folded" "$(meta "$TTB/tt-c-handoff.md" title)"
chk "and one title line holds no break" "1" "$(grep -c '^title:' "$TTB/tt-c-handoff.md")"
hb "$TT" new tt-d --title "$(printf 'tab\there\rcr')" > /dev/null 2>&1
chk "a tab and a carriage return become spaces" "tab here cr" "$(meta "$TTB/tt-d-handoff.md" title)"
hb "$TT" new tt-e --title "keep | inside > text" > /dev/null 2>&1
chk "a pipe or a greater-than sign inside the title stays" "keep | inside > text" "$(meta "$TTB/tt-e-handoff.md" title)"
printf '# Plain\n' > "$TT/imp-t.md"
hb "$TT" import "$TT/imp-t.md" --id tt-f --title "|
imported" > /dev/null 2>&1
chk "import --title is reshaped the same way" "imported" "$(meta "$TTB/tt-f-handoff.md" title)"
chk "and the imported frontmatter parses" "ok" "$(tt_ok "$TTB/tt-f-handoff.md")"
printf '# > From the heading\n\nBody\n' > "$TT/imp-h.md"
hb "$TT" import "$TT/imp-h.md" --id tt-g > /dev/null 2>&1
chk "an H1-derived title is reshaped the same way" "From the heading" "$(meta "$TTB/tt-g-handoff.md" title)"
printf -- '---\nid: tt-h\n---\n\n# | Heading\n' > "$TT/imp-fm.md"
hb "$TT" import "$TT/imp-fm.md" --id tt-h > /dev/null 2>&1
chk "an H1 title on a doc with frontmatter is reshaped" "Heading" "$(meta "$TTB/tt-h-handoff.md" title)"
chk "and that frontmatter parses" "ok" "$(tt_ok "$TTB/tt-h-handoff.md")"

# A title that starts with any other YAML indicator breaks a YAML reader too, so it is reshaped the
# same way. A dash or a question mark with no space after it is a valid plain scalar start, so it stays.
tt_ind() { # id title expected -> the written title is the expected one, and the frontmatter parses
  hb "$TT" new "$1" --title "$2" > /dev/null 2>&1
  chk "a title that starts with '$2' is reshaped to '$3'" "$3" "$(meta "$TTB/$1-handoff.md" title)"
  chk "and the frontmatter parses" "ok" "$(tt_ok "$TTB/$1-handoff.md")"
}
tt_ind tt-i01 '[draft] Fix' 'draft] Fix'
tt_ind tt-i02 '{x} y' 'x} y'
tt_ind tt-i03 ']x' 'x'
tt_ind tt-i04 '}x' 'x'
tt_ind tt-i05 '&anchor x' 'anchor x'
tt_ind tt-i06 '*star x' 'star x'
tt_ind tt-i07 '!tag x' 'tag x'
tt_ind tt-i08 '%dir x' 'dir x'
tt_ind tt-i09 '@user x' 'user x'
tt_ind tt-i10 '`code` x' 'code` x'
tt_ind tt-i11 "'single' x" "single' x"
tt_ind tt-i12 '"double" x' 'double" x'
tt_ind tt-i13 '# hash x' 'hash x'
tt_ind tt-i14 ',comma x' 'comma x'
tt_ind tt-i15 '- dash x' 'dash x'
tt_ind tt-i16 '? ask x' 'ask x'
tt_ind tt-i17 '- - [ x' 'x'
tt_ind tt-i18 ': [x' 'x'
tt_ind tt-i19 '[: x' 'x'
tt_ind tt-i20 '-foo' '-foo'
tt_ind tt-i21 '?foo' '?foo'
tt_ind tt-i22 'keep [ { & * ! x' 'keep [ { & * ! x'

# A YAML reader ends a plain value at a space followed by `#`: "Fix bug #12" reads as "Fix bug". The
# space goes, so the whole title survives. A `#` with no space before it is already safe.
tt_hash() { # id title expected
  hb "$TT" new "$1" --title "$2" > /dev/null 2>&1
  chk "a title '$2' loses the space before #, as '$3'" "$3" "$(meta "$TTB/$1-handoff.md" title)"
}
tt_hash tt-h01 'Fix bug #12' 'Fix bug#12'
tt_hash tt-h02 'a   #b and #c' 'a#b and#c'
tt_hash tt-h03 "$(printf 'tab\t#x')" 'tab#x'
tt_hash tt-h04 'C# and F#' 'C# and F#'
hb "$TT" new tt-i23 --title '-' > /dev/null 2>&1
chk "a title that is only a dash falls back to the id" "tt-i23-handoff" "$(meta "$TTB/tt-i23-handoff.md" title)"
hb "$TT" new tt-i24 --title '[ ] { }' > /dev/null 2>&1
chk "a title of only indicators falls back to the id" "tt-i24-handoff" "$(meta "$TTB/tt-i24-handoff.md" title)"
printf '# Plain\n' > "$TT/imp-i.md"
hb "$TT" import "$TT/imp-i.md" --id tt-i25 --title '[draft] Imported' > /dev/null 2>&1
chk "import --title drops a leading indicator and keeps the rest" "draft] Imported" "$(meta "$TTB/tt-i25-handoff.md" title)"
chk "and the imported frontmatter parses" "ok" "$(tt_ok "$TTB/tt-i25-handoff.md")"
printf '# *Starred heading\n\nBody\n' > "$TT/imp-i2.md"
hb "$TT" import "$TT/imp-i2.md" --id tt-i26 > /dev/null 2>&1
chk "an H1-derived title drops a leading indicator" "Starred heading" "$(meta "$TTB/tt-i26-handoff.md" title)"

printf '\na one-line comment on a box or call line does not hide the line\n'
# Only a "<!--" with no "-->" later on its own line opens a comment block.
OLC="$(mktemp -d)"
cat > "$OLC/c.md" << 'DOCEOF'
## Verify

- unit — pytest <!-- the main check -->
- live — n/a <!-- not run here -->
- gone — x <!-- one --> <!-- two -->
- hidden — x <!-- opens a block
- inside — not a box
-->
- last — the CLI

## Open calls

- One? — a — b <!-- note -->
- Two? — a — b — answered — c <!-- note -->
- Three? — a <!-- x --> — b
- Six? — a <!-- — answered — -->
- Four? — a <!-- opens a block
- hidden? — a — b
-->
- Five? — a — b
DOCEOF
chk "a box with a one-line comment is found" "unit,live n/a,gone,last" "$(doc_boxes "$OLC/c.md" | ec_join)"
chk "a call with a one-line comment is found, and an answered one is not" \
  "- One? — a — b,- Three? — a  — b,- Six? — a,- Five? — a — b" "$(open_calls "$OLC/c.md" | ec_join)"
chk "the copy in hooks.sh reads the same calls" \
  "- One? — a — b,- Three? — a  — b,- Six? — a,- Five? — a — b" \
  "$(
    eval "$(sed -n '/# open-calls-awk:begin/,/# open-calls-awk:end/p' "$SRC/hooks.sh")"
    open_calls "$OLC/c.md" | ec_join
  )"
printf '## Verify <!-- note -->\n\n- unit — pytest\n' > "$OLC/h.md"
chk "a heading with a one-line comment still opens its section" "unit" "$(doc_boxes "$OLC/h.md" | ec_join)"

printf '\nlist and the banner find an approval whose heading has trailing space or a CR\n'
IA="$(mkboard)"
IAB="$IA/.agents/handoff"
for IAN in clean space cr; do
  hb "$IA" new "ia-$IAN" --title "Heading $IAN" > /dev/null
  case "$IAN" in
    clean) IAH='## Approval' ;;
    space) IAH='## Approval  ' ;;
    cr) IAH="$(printf '## Approval\r')" ;;
  esac
  printf '\n%s\n\ndecision: approve\nsigner: alice\n' "$IAH" >> "$IAB/ia-$IAN-handoff.md"
done
chk_contains "list marks a clean approval heading" "$(hb "$IA" list | grep '^ia-clean-handoff ')" "approval: approve by alice"
chk_contains "list marks an approval heading with trailing spaces" "$(hb "$IA" list | grep '^ia-space-handoff ')" "approval: approve by alice"
chk_contains "list marks an approval heading with a CR" "$(hb "$IA" list | grep '^ia-cr-handoff ')" "approval: approve by alice"
cp "$SRC/hooks.sh" "$IAB/scripts/hooks.sh"
IA_BANNER="$(cd "$IA" && printf '{}' | bash "$IAB/scripts/hooks.sh" \
  --kind sessionstart --tool claude --project-dir "$IA" 2>&1 | awk '{ gsub(/\\n/, "\n"); print }')"
chk_contains "the banner marks a clean approval heading" "$(printf '%s\n' "$IA_BANNER" | grep 'ia-clean-handoff')" "APPROVAL: approve by alice"
chk_contains "the banner marks an approval heading with trailing spaces" "$(printf '%s\n' "$IA_BANNER" | grep 'ia-space-handoff')" "APPROVAL: approve by alice"
chk_contains "the banner marks an approval heading with a CR" "$(printf '%s\n' "$IA_BANNER" | grep 'ia-cr-handoff')" "APPROVAL: approve by alice"
