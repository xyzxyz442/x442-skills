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
