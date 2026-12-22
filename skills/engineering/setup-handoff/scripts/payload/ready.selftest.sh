#!/usr/bin/env bash
# `handoff ready` cases: each reason a child of a bundle is not ready, the call estimate, and the
# promise that the command writes nothing.
# Not run on its own — handoff.selftest.sh sources it, so it uses that suite's frozen payload
# ($SRC), its helpers (mkboard, hb, chk, chk_contains, now) and its pass/fail counters.
# Run: bash handoff.selftest.sh
[ -n "${SRC:-}" ] && declare -F mkboard > /dev/null || {
  echo "ready.selftest.sh is sourced by handoff.selftest.sh — run that instead." >&2
  exit 2
}

RD="$(mkboard)"
RDB="$RD/.agents/handoff"
RDP=docs/plans/two.md
mkdir -p "$RD/docs/plans"
printf '# plan\n\n### Task 1: One\n\n### Task 2: Two\n' > "$RD/$RDP"
printf '# plan with no task heading\n' > "$RD/docs/plans/none.md"

# stdout only: a warning on stderr must not land inside the JSON.
rd_load() { RDJ="$(cd "$RD" && ./.agents/handoff/handoff ready rd-suite --json 2> /dev/null)"; }
rd_get() { # child-id field... -> the values joined by spaces, as JSON spells them
  printf '%s' "$RDJ" | python3 -I -c 'import json, sys
rows = {c["id"]: c for c in json.loads(sys.stdin.buffer.read().decode("utf-8"))["children"]}
vals = [rows[sys.argv[1]][k] for k in sys.argv[2:]]
out = " ".join(v if isinstance(v, str) else json.dumps(v) for v in vals)
sys.stdout.buffer.write(out.encode("utf-8"))' "$@" 2> /dev/null
}
rd_why() { rd_get "$1-handoff" reason; }
rd_new() { hb "$RD" new "$@" > /dev/null; } # id flags...

rd_new rd-ok --title "Ready one" --plan "$RDP" --severity high
rd_new rd-nohead --title "No headings" --plan docs/plans/none.md
rd_new rd-nest --orchestrator --children rd-ok --title "Nested"
rd_new rd-ref --standalone --title "Reference"
rd_new rd-blocked --title "Blocked" --plan "$RDP"
hb "$RD" release rd-blocked --status blocked --blocked-on "external: vendor" > /dev/null
rd_new rd-done --title "Done" --plan "$RDP"
hb "$RD" release rd-done --status done --verified-by "file.sh:1" > /dev/null
rd_new rd-review --title "Review" --plan "$RDP"
hb "$RD" release rd-review --for-review "built" > /dev/null
rd_new rd-secret --title "Restricted" --plan "$RDP" --sensitivity restricted
rd_new rd-noplan --title "No plan"
rd_new rd-later --title "Plan later" --plan docs/plans/later.md
rd_new rd-dep --title "Waits" --plan "$RDP" --after rd-ok
rd_new rd-depdone --title "Dependency landed" --plan "$RDP" --after rd-done
rd_new rd-held --title "Held" --plan "$RDP"
HANDOFF_SESSION_ID=sess-a hb "$RD" claim rd-held "working" > /dev/null
rd_new rd-stale --title "Stale lease" --plan "$RDP"
HANDOFF_SESSION_ID=sess-a hb "$RD" claim rd-stale "crashed" > /dev/null
grep -v '^expires=' "$RDB/.locks/rd-stale-handoff/owner" > "$RDB/.locks/rd-stale-handoff/owner.t"
printf 'expires=1\n' >> "$RDB/.locks/rd-stale-handoff/owner.t"
mv "$RDB/.locks/rd-stale-handoff/owner.t" "$RDB/.locks/rd-stale-handoff/owner"
rd_new rd-flight --title "In flight" --plan "$RDP"
hb "$RD" export rd-flight --to worker-a --no-claim > /dev/null
rd_new rd-suite --orchestrator --title "Suite" --children \
  rd-ok,rd-nohead,rd-gone,rd-nest,rd-ref,rd-blocked,rd-done,rd-review,rd-secret,rd-noplan,rd-later,rd-dep,rd-depdone,rd-held,rd-stale,rd-flight

printf '\nready names each child ready, or the first reason it is not\n'
rd_load
chk "a ready child has no reason" "true null" "$(rd_get rd-ok-handoff ready reason)"
chk "its estimate is tasks x 3 + 1" "2 7" "$(rd_get rd-ok-handoff tasks calls)"
chk "its severity and plan are reported" "high $RDP" "$(rd_get rd-ok-handoff severity plan)"
chk "a missing child is named" "MISSING — no doc has this id" "$(rd_why rd-gone)"
chk "a nested bundle is not ready" "a bundle — run handoff ready rd-nest-handoff" "$(rd_why rd-nest)"
chk "a standalone child is not ready" "a standalone doc, not work" "$(rd_why rd-ref)"
chk "a blocked child is not ready" "status is blocked" "$(rd_why rd-blocked)"
chk "a done child is not ready" "status is done" "$(rd_why rd-done)"
chk "a child in review is not ready" "awaiting review" "$(rd_why rd-review)"
chk "a restricted child is not ready" "restricted — work on it in a session" "$(rd_why rd-secret)"
chk "a child with no plan is not ready" "no plan" "$(rd_why rd-noplan)"
chk "an absent plan file is named" "plan file not found: docs/plans/later.md" "$(rd_why rd-later)"
chk "an open dependency is named" "waits on rd-ok-handoff (open) — Ready one" "$(rd_why rd-dep)"
chk "a done dependency does not block" "null" "$(rd_why rd-depdone)"
chk "a live lease blocks" "leased by test (sess-a)" "$(rd_why rd-held)"
chk "an expired lease does not block" "null" "$(rd_why rd-stale)"
chk "an export with no result is in flight" "in flight — exported $(date '+%Y-%m-%d'), no result" "$(rd_why rd-flight)"
chk "a not-ready child carries no estimate" "false null null" "$(rd_get rd-dep-handoff ready tasks calls)"
chk "a lease this session holds blocks too" "leased by test (sess-a)" \
  "$(HANDOFF_SESSION_ID=sess-a rd_load && rd_why rd-held)"

printf '\nready shows unknown, never 0, for a plan with no task heading\n'
chk "the child is ready with no estimate" "true null null" "$(rd_get rd-nohead-handoff ready tasks calls)"
RDT="$(hb "$RD" ready rd-suite)"
chk "its table row says unknown twice" "rd-nohead-handoff yes unknown unknown" \
  "$(printf '%s\n' "$RDT" | awk '$1 == "rd-nohead-handoff" { print $1, $2, $3, $4 }')"
chk "a ready table row has the estimate" "rd-ok-handoff yes 2 7" \
  "$(printf '%s\n' "$RDT" | awk '$1 == "rd-ok-handoff" { print $1, $2, $3, $4 }')"
chk "the table starts with the count" "Bundle rd-suite-handoff — 4 ready of 16" "$(printf '%s\n' "$RDT" | sed -n 1p)"
chk_contains "the table gives a not-ready reason" "$(printf '%s\n' "$RDT" | grep '^rd-noplan-handoff ')" "no plan"
chk_contains "the table says what the calls are" "$RDT" "Calls are an estimate: tasks × 3 + 1."

printf '\nplan_tasks counts headings outside code fences\n'
cat > "$RD/fences.md" << 'DOCEOF'
### Task 1: Real

```text
### Task 90: fenced
```

````markdown
### Task 91: in the outer fence
```bash
### Task 92: in the inner fence
```
### Task 93: still in the outer fence
````

~~~
### Task 94: tilde fence
```
### Task 95: a backtick line does not close a tilde fence
~~~

### Task 2: Real too
#### Task 96: a deeper heading
### Tasks overview
DOCEOF
chk "only the two real headings count" "2" "$(plan_tasks "$RD/fences.md")"
chk "a plan with none counts 0" "0" "$(plan_tasks "$RD/docs/plans/none.md")"

printf '\nready finds the plan from any folder and on a dedicated board\n'
chk "a subfolder gives the same answer" "$RDT" "$(cd "$RD/docs/plans" && "$RDB/handoff" ready rd-suite 2>&1)"
RDD="$(mktemp -d)" # a dedicated board: its folder is its own git root and holds no plan
git -C "$RDD" init -q
mkdir -p "$RDD/scripts" "$RDD/templates" "$RDD/archive"
cp "$SRC/handoff" "$RDD/handoff"
cp "$SRC/config.sh" "$RDD/scripts/config.sh"
cp "$TPL"/handoff-*-template.md "$RDD/templates/"
rd_ded() { (cd "$RD/docs" && HANDOFF_BOARD_PATH="$RDD" bash "$RDD/handoff" "$@") 2>&1; }
rd_ded new dd-a --title "Dedicated" --plan "$RDP" > /dev/null
rd_ded new dd-suite --orchestrator --children dd-a --title "Dedicated suite" > /dev/null
chk "a plan is read from the caller's checkout" "dd-a-handoff yes 2 7" \
  "$(rd_ded ready dd-suite | awk '$1 == "dd-a-handoff" { print $1, $2, $3, $4 }')"

printf '\nready is read-only and refuses a bad call\n'
rd_sums() { (cd "$RDB" && find . -type f | LC_ALL=C sort | while IFS= read -r one; do cksum "$one"; done); }
RDS="$(rd_sums)"
RDRC=0
hb "$RD" ready rd-suite > /dev/null || RDRC=$?
hb "$RD" ready rd-suite --json > /dev/null || RDRC=$?
chk "it exits 0 on a bundle it can read" "0" "$RDRC"
chk "no file on the board changed" "$RDS" "$(rd_sums)"
chk_contains "a coordination doc is not a bundle" "$(hb "$RD" ready rd-ok)" "rd-ok-handoff is not a bundle"
chk_contains "an unknown id is named" "$(hb "$RD" ready rd-nothing)" "no such handoff: rd-nothing-handoff"
chk_contains "no id gives the usage" "$(hb "$RD" ready)" "usage: handoff ready"
chk_contains "two ids give the usage" "$(hb "$RD" ready rd-suite rd-nest)" "usage: handoff ready"
chk_contains "an unknown flag is refused" "$(hb "$RD" ready rd-suite --bogusflag)" "unknown flag: --bogusflag"
# A hand-edited value is untrusted text: a quote and a backslash must not break the JSON.
awk '/^plan: / { print "plan: docs/a\"b\\c.md"; next } { print }' "$RDB/rd-later-handoff.md" > "$RDB/rd-later.t"
cat "$RDB/rd-later.t" > "$RDB/rd-later-handoff.md"
rm -f "$RDB/rd-later.t"
rd_load
chk "a quote in a plan path keeps the JSON valid" 'docs/a"b\c.md' "$(rd_get rd-later-handoff plan)"

# A closed handoff keeps its old result date. Reopened and exported again, it is out with a second
# worker, so that date must not read as this worker's answer.
printf '\na second export reads as in flight\n'
rd_new rd-again --title "Again" --plan "$RDP"
hb "$RD" export rd-again --to worker-a --no-claim > /dev/null
RDBR="$RDB/briefs/rd-again-handoff.brief.md"
fill_brief "$RDBR" partial # defined in handoff.selftest.sh; reports as Alice on 2026-08-22
hb "$RD" import --result "$RDBR" > /dev/null
chk "the first result is dated" "2026-08-22" "$(meta "$RDB/rd-again-handoff.md" result_at)"
hb "$RD" release rd-again --status done --verified-by "file.sh:2" > /dev/null
hb "$RD" release rd-again --status open > /dev/null
hb "$RD" children add rd-suite rd-again > /dev/null
rd_load
chk "reopened with its result in, it is ready" "null" "$(rd_why rd-again)"
hb "$RD" export rd-again --to worker-b --no-claim > /dev/null
rd_load
chk "a second export clears the old result date" "" "$(meta "$RDB/rd-again-handoff.md" result_at)"
chk "and the child is in flight" "in flight — exported $(date '+%Y-%m-%d'), no result" "$(rd_why rd-again)"
chk "who reported the first result is kept" "Alice" "$(meta "$RDB/rd-again-handoff.md" result_from)"

# A hand-edited value with trailing text is not an exact match, so ready accepts only the values it
# knows to be safe and refuses the rest.
printf '\nready fails closed on a sensitivity or review value it does not know\n'
rd_new rd-odd --title "Odd values" --plan "$RDP"
hb "$RD" children add rd-suite rd-odd > /dev/null
rd_set() { # key value -> write the raw line into rd-odd's frontmatter, with no trimming
  set_field "$RDB/rd-odd-handoff.md" "$1" "$2"
  rd_load
}
rd_set sensitivity "normal"
chk "normal is ready" "null" "$(rd_why rd-odd)"
rd_set sensitivity "restricted  "
chk "restricted with trailing spaces is not ready" "false" "$(rd_get rd-odd-handoff ready)"
rd_set sensitivity "restricted # do not send"
chk "restricted with a comment is not ready" "restricted — work on it in a session" "$(rd_why rd-odd)"
rd_set sensitivity "Restricted"
chk "restricted in another case is not ready" "false" "$(rd_get rd-odd-handoff ready)"
rd_set sensitivity "normal"
rd_set review "pending "
chk "a pending review with a trailing space is not ready" "false" "$(rd_get rd-odd-handoff ready)"
rd_set review "done"
chk "a review that is done does not block" "null" "$(rd_why rd-odd)"

# Review findings on `ready`: each state below needs a hand edit or an odd title, so the CLI never
# writes it, but the board is a folder of text files and anyone can.
# A board of its own: `ready` walks the whole bundle on each read, and the one above is long.
RD="$(mkboard)"
RDB="$RD/.agents/handoff"
mkdir -p "$RD/docs/plans"
printf '# plan\n\n### Task 1: One\n' > "$RD/$RDP"
rd_new rd-ok --title "Ready one" --plan "$RDP"
rd_new rd-suite --orchestrator --title "Suite" --children rd-ok
printf '\nready refuses a hand-edited plan path that new --plan refuses\n'
rd_new rd-shape --title "Plan shape" --plan "$RDP"
hb "$RD" children add rd-suite rd-shape > /dev/null
rd_plan() { # value -> write it raw into rd-shape's plan field
  set_field "$RDB/rd-shape-handoff.md" plan "$1"
  rd_load
}
RDOUT="plan is not a relative path inside the repository"
rd_plan "docs/../$RDP"
chk "a .. segment is not ready, though the file exists" "$RDOUT: docs/../$RDP" "$(rd_why rd-shape)"
rd_plan "/$RDP"
chk "a leading / is not ready" "$RDOUT: /$RDP" "$(rd_why rd-shape)"
cp "$RD/$RDP" "$RD/docs/plans/two..v2.md"
rd_plan "docs/plans/two..v2.md"
chk "two dots inside a file name are fine" "null" "$(rd_why rd-shape)"

printf '\nan open doc moved into archive/ by hand has not landed\n'
rd_new rd-moved --title "Moved" --plan "$RDP"
rd_new rd-waits --title "Waits on it" --plan "$RDP" --after rd-moved
hb "$RD" children add rd-suite rd-moved rd-waits > /dev/null
mv "$RDB/rd-moved-handoff.md" "$RDB/archive/rd-moved-handoff.md"
rd_load
chk "the archived child is not ready" "status is open, but the doc is in archive/" "$(rd_why rd-moved)"
chk "a child that depends on it waits" "waits on rd-moved-handoff (open, in archive/) — Moved" "$(rd_why rd-waits)"
chk_contains "claim warns about it too" "$(HANDOFF_SESSION_ID=sess-a hb "$RD" claim rd-waits "go")" \
  "  - rd-moved-handoff (open, in archive/) — Moved"
HANDOFF_SESSION_ID=sess-a hb "$RD" release rd-waits --status open > /dev/null
hb "$RD" release rd-moved --status open > /dev/null
rd_load
chk "a release to open brings it back, and it is ready" "null" "$(rd_why rd-moved)"

printf '\na control byte in a field reaches the reader as text\n'
rd_new rd-ctl --title "Unit"$'\037'"separator" --plan "$RDP"
rd_new rd-ctldep --title "Waits on the odd title" --plan "$RDP" --after rd-ctl
hb "$RD" children add rd-suite rd-ctl rd-ctldep > /dev/null
rd_load
chk "--json stays valid and keeps the byte" "waits on rd-ctl-handoff (open) — Unit"$'\037'"separator" \
  "$(rd_why rd-ctldep)"
chk "the table keeps the text after it" "1" \
  "$(hb "$RD" ready rd-suite | grep -c '^rd-ctldep-handoff .*separator$')"

printf '\na child listed twice is one child\n'
rd_new rd-noplan --title "No plan"
rd_new rd-twice --orchestrator --title "Twice" --children rd-ok,rd-noplan
set_field "$RDB/rd-twice-handoff.md" children "[rd-ok-handoff, rd-noplan-handoff, rd-ok, rd-ok-handoff]"
RDT="$(hb "$RD" ready rd-twice)"
chk "ready counts it once" "Bundle rd-twice-handoff — 1 ready of 2" "$(printf '%s\n' "$RDT" | sed -n 1p)"
chk "ready shows it once" "1" "$(printf '%s\n' "$RDT" | grep -c '^rd-ok-handoff ')"
chk_contains "the children table counts it once" "$(hb "$RD" children rd-twice)" "**0/2 done.**"
cp "$SRC/hooks.sh" "$RDB/scripts/hooks.sh"
chk_contains "the session banner counts it once" \
  "$(cd "$RD" && printf '{}' | bash "$RDB/scripts/hooks.sh" --kind sessionstart --tool claude --project-dir "$RD" 2>&1)" "(0/2 done)"

# The title is another person's text. Before `ready`, this warning went through printf %b, which
# turned a typed backslash-n into a line break, so a title could write its own line of output.
printf '\nthe claim warning prints a backslash in a title as written\n'
rd_new rd-slash --title 'Path C:\new\table' --plan "$RDP"
rd_new rd-slashdep --title "After it" --plan "$RDP" --after rd-slash
chk_contains "no escape is expanded" "$(HANDOFF_SESSION_ID=sess-a hb "$RD" claim rd-slashdep "go")" \
  "\\new\\table"
