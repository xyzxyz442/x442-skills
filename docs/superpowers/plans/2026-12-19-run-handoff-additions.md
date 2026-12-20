# run-handoff additions Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development
> (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use
> checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give the handoff board a plan link, verification boxes and open calls. Each new check
warns and never refuses. Teach all three in `run-handoff`.

**Architecture:** Three CLI tasks change the handoff payload (`handoff`, `hooks.sh`, two
templates). Each task has its own selftest section in a new sourced file. One doc task changes
`run-handoff`, adds ADR 0041 and two glossary terms. One harness task drives the whole flow through
the board fixture.

**Tech Stack:** bash 3.2 and 5, awk, the x442 handoff CLI, the bash selftest suite, the python
harness grader.

**Spec:** `docs/superpowers/specs/2026-12-19-run-handoff-additions-design.md`

## Global Constraints

- Every new check **warns and never refuses** (level B). No exit code changes because of a box or an
  open call.
- A commit that touches `skills/engineering/setup-handoff/scripts/payload/` or
  `skills/engineering/setup-handoff/assets/` also moves
  `skills/engineering/setup-handoff/scripts/payload.version` by one. Task 1 sets
  `setup-handoff 105`, Task 2 `106`, Task 3 `107`. Then run `bash scripts/sync-fixture-boards.sh`
  and stage what it changed. Pre-commit refuses a payload commit without both.
- No schema bump. `plan:` is an optional field, and older CLIs keep unknown fields.
- `APPROVAL_SECTIONS="Context Where Verify Decisions"` does not change.
- Box line: `- NAME — TEXT` with NAME `[a-z][a-z0-9-]*` and the separator `—` (space, em dash,
  space). A box is `n/a` when TEXT starts with `n/a`.
- Open-call line: any `- ` line in `## Open calls`. It is answered when it holds `— answered —`.
- Fenced blocks and `<!-- … -->` comment blocks are never read as boxes or calls.
- bash 3.2 safe: no `${var,,}`, no associative arrays, no `case` inside `$( )`. `python3` one-liners
  carry `-I`.
- New selftest sections go in a new file `slice.selftest.sh`, sourced by `handoff.selftest.sh`
  after `approval.selftest.sh`. `handoff.selftest.sh` is too large for Prettier's shell parser.
- Skill and doc text follow 80% ASD-STE100: sentences ≤ 25 words, list steps ≤ 20. Docs carry no
  emoji and no `:` in a frontmatter value. Text stays tool-agnostic ("the tool's plan-execution
  engine").
- Standalone rule: no real project, person or machine path in any committed file. Examples use
  `acme-api` and neutral paths such as `docs/plans/slice.md`.
- Run selftests with `env -u CLAUDE_CODE_SESSION_ID`.
- Commits: `type(scope): subject`, lowercase imperative, scopes from `commitlint.config.mjs`, trailer
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Never `--no-verify`.

## Review Focus

1. Evidence that holds a box name only inside another word (`unittest passed` for box `unit`) must
   not cover the box. Pinned in Task 2.
2. A plan path with a space (`docs/my plan.md`) must round-trip through `new`, `meta` and the
   `INDEX.md` link. An empty `--plan ""` must be refused. Pinned in Task 1.
3. A call line that says "answered" without the exact marker (`- x — answered`) stays unanswered.
   A doc whose calls are all answered shows no count. Pinned in Task 3.
4. On a prefix-layout board, the banner count must equal the `list` count for the same doc. Pinned
   in Task 3 (parity case on a prefix board).
5. A `--for-review` release with no note must warn and name every box. It must not fail on the
   empty note. Pinned in Task 2.

---

### Task 1: The plan link (`--plan`)

**Files:**

- Modify: `skills/engineering/setup-handoff/scripts/payload/handoff` (`cmd_new` ~1857–2240,
  `cmd_list` ~3340, the `INDEX.md` row ~7213, `cmd_export` preflight note ~2960–2990, `usage` text)
- Create: `skills/engineering/setup-handoff/scripts/payload/slice.selftest.sh`
- Modify: `skills/engineering/setup-handoff/scripts/payload/handoff.selftest.sh` (source line only)
- Modify: `skills/engineering/setup-handoff/scripts/payload.version` → `setup-handoff 105`

**Interfaces:**

- Produces: frontmatter field `plan:`, quoted like `spec:`. `plan_link DOC` beside `spec_link`
  prints a markdown link labelled `plan` when the file exists, else the text `· plan PATH`. The
  list marker is `  · plan`.

- [ ] **Step 1: Create `slice.selftest.sh` with the sourced-file guard of `release.selftest.sh`,
      source it from `handoff.selftest.sh` after `approval.selftest.sh`, and write the failing cases**

```bash
printf '\nnew --plan links a handoff to its plan (ADR 0001)\n'
PL="$(mkboard)"
PLB="$PL/.agents/handoff"
mkdir -p "$PL/docs/plans"
printf '# plan\n' > "$PL/docs/plans/slice.md"
OUT="$(hb "$PL" new pl-a --title "Planned" --plan docs/plans/slice.md)"
chk "plan is stored" "docs/plans/slice.md" "$(sed -n 's/^plan: "\{0,1\}\([^"]*\)"\{0,1\}$/\1/p' "$PLB/pl-a-handoff.md")"
chk "no missing-file warning when the plan exists" "0" "$(printf '%s' "$OUT" | grep -c 'plan file not found')"
chk_contains "a missing plan file warns" "$(hb "$PL" new pl-b --title "Later" --plan docs/plans/later.md)" \
  "plan file not found: docs/plans/later.md (may be filed later)"
chk "and the doc is still created" "yes" "$([ -f "$PLB/pl-b-handoff.md" ] && echo yes || echo no)"
chk_contains "an absolute path is refused" "$(hb "$PL" new pl-c --title X --plan /tmp/p.md)" "--plan"
UP=".." # built from a variable: the standalone gate reads a literal parent path as an escape
chk_contains "a .. segment is refused" "$(hb "$PL" new pl-d --title X --plan "docs/$UP/p.md")" "--plan"
chk_contains "a colon is refused" "$(hb "$PL" new pl-e --title X --plan 'a:b.md')" "--plan"
chk_contains "an empty value is refused" "$(hb "$PL" new pl-f --title X --plan '')" "--plan"
chk_contains "a bundle refuses --plan" "$(hb "$PL" new pl-g --orchestrator --children a --title X --plan docs/plans/slice.md)" "--plan"
chk_contains "a standalone doc refuses --plan" "$(hb "$PL" new pl-h --standalone --title X --plan docs/plans/slice.md)" "--plan"
printf '# p\n' > "$PL/docs/plans/my plan.md"
hb "$PL" new pl-i --title "Spaced" --plan "docs/plans/my plan.md" > /dev/null
chk "a path with a space round-trips" "docs/plans/my plan.md" "$(sed -n 's/^plan: "\(.*\)"$/\1/p' "$PLB/pl-i-handoff.md")"
chk_contains "list marks a row with a plan" "$(hb "$PL" list | grep 'pl-a-handoff')" "· plan"
chk "list does not mark a row without one" "0" "$(
  hb "$PL" new pl-j --title Plain > /dev/null
  hb "$PL" list | grep 'pl-j-handoff' | grep -c '· plan'
)"
chk_contains "INDEX.md links the plan" "$(grep 'pl-a-handoff' "$PLB/INDEX.md")" "[plan](docs/plans/slice.md)"
hb "$PL" export pl-a --to "Alice" > /dev/null
chk_contains "the brief names the plan" "$(cat "$PLB/briefs/pl-a-handoff.brief.md")" "docs/plans/slice.md"
chk_contains "the brief's preflight stops on a missing plan" "$(cat "$PLB/briefs/pl-a-handoff.brief.md")" "STOP — the plan file is missing"
```

- [ ] **Step 2: Run it and see the new cases fail**

Run: `cd skills/engineering/setup-handoff/scripts/payload && env -u CLAUDE_CODE_SESSION_ID bash handoff.selftest.sh 2>&1 | grep -A30 'new --plan links' | grep -c FAIL`
Expected: a count of at least 10 (`--plan` is an unknown flag today).

- [ ] **Step 3: Implement `--plan` in `cmd_new`**

- Parse `--plan` with `require_value`. Add `[--plan PATH]` to the `usage` string.
- Refuse on `orchestrator` and `standalone` with `--plan applies to a coordination doc only`.
- Refuse a value that starts with `/`, holds a `..` path segment, or holds `:`, with a message that
  names `--plan`.
- When the path resolves neither against `$DIR` nor the current directory, print
  `plan file not found: PATH (may be filed later)` to stderr and go on.
- Store it with `set_field "$target" plan` beside `spec`, quoted the same way (line ~2068).
- Include the value in the same secret scan as `--spec`.

- [ ] **Step 4: Implement the readers**

- `plan_link()` beside `spec_link()`: link when the path exists against `$DIR` or the current
  directory, else plain text `· plan PATH`. Append it after `spec_c` in the `INDEX.md` row.
- `cmd_list`: append `  · plan` to `extra` when `meta "$f" plan` is non-empty.
- `cmd_export`: when the doc has `plan:`, add to the preflight note a line that names the path and
  this check: `[ -f 'PATH' ] || echo 'STOP — the plan file is missing in this checkout'`.

- [ ] **Step 5: Run the suite and see it pass**

Run: `cd skills/engineering/setup-handoff/scripts/payload && env -u CLAUDE_CODE_SESSION_ID bash handoff.selftest.sh 2>&1 | tail -1`
Expected: `--- N passed, 0 failed ---`

- [ ] **Step 6: Bump the stamp, sync fixtures, commit**

```bash
printf 'setup-handoff 105\n' > skills/engineering/setup-handoff/scripts/payload.version
bash scripts/sync-fixture-boards.sh
git add -A skills/engineering/setup-handoff harness
git commit -m "feat(feature): link a handoff to its plan with new --plan"
```

### Task 2: Verification boxes

**Files:**

- Modify: `skills/engineering/setup-handoff/scripts/payload/handoff` (helpers near `doc_section`
  ~585; `cmd_release` `done` branch ~6507–6600 and `for_review` branch ~6639)
- Modify: `skills/engineering/setup-handoff/scripts/payload/slice.selftest.sh`
- Modify: `skills/engineering/setup-handoff/scripts/payload.version` → `setup-handoff 106`

**Interfaces:**

- Consumes: `doc_section PATH HEADING`.
- Produces: `doc_boxes PATH -> lines "NAME" or "NAME n/a"`; `missing_boxes PATH EVIDENCE -> NAME
per line` (excludes `n/a` boxes; a match is whole-word, case-insensitive, `grep -qiwF`).

- [ ] **Step 1: Write the failing cases in `slice.selftest.sh`**

````bash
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
chk_contains "an empty note names every box" "$OUT" "unit, live"
hb "$VB" claim vb-b "r" > /dev/null
OUT="$(hb "$VB" release vb-b --status done --verified-by "UNIT — 14 passed; Live — list shows the row")"
chk "evidence that names every box warns about nothing" "0" "$(printf '%s' "$OUT" | grep -c 'does not name the box')"
hb "$VB" new vb-c --title "Old shape" > /dev/null
insert_into_verify "$VBB/vb-c-handoff.md" 'Run the selftest and read the output.'
OUT="$(hb "$VB" release vb-c --status done --verified-by "ran it — file.sh:1")"
chk "a doc with no boxes gets no box warning" "0" "$(printf '%s' "$OUT" | grep -c 'box')"
````

`insert_into_verify` is the helper `approval.selftest.sh` already uses. If its signature does not
take a multi-line string, add a local helper in `slice.selftest.sh` that appends the text after the
`## Verify` heading with awk.

- [ ] **Step 2: Run it and see the new cases fail**

Run: `cd skills/engineering/setup-handoff/scripts/payload && env -u CLAUDE_CODE_SESSION_ID bash handoff.selftest.sh 2>&1 | grep -A20 'verification boxes are named' | grep -c FAIL`
Expected: at least 4.

- [ ] **Step 3: Implement `doc_boxes` and `missing_boxes`**

`doc_boxes` pipes `doc_section "$1" Verify` through one awk program. That program toggles a fence
flag on lines that start with three backticks. It skips lines from `<!--` to `-->`. It prints `$2`
for a line that matches `^- [a-z][a-z0-9-]* — `, and adds ` n/a` when the text after the first
`—` starts with `n/a`.

- [ ] **Step 4: Call them in `cmd_release`**

- `done` branch, before `archive_doc`: when `missing_boxes "$f" "$verified_by"` is non-empty, print
  `⚠️  --verified-by does not name the box(es) declared in ## Verify: NAMES. Name each box and what it showed.`
  with NAMES joined by `, ` in declaration order.
- `for_review` branch: the same check against `$note`, printing
  `⚠️  the release note does not name the box(es) declared in ## Verify: NAMES. Name each box and what it showed.`
- Neither changes the exit status.

- [ ] **Step 5: Run the suite and see it pass**

Run: `cd skills/engineering/setup-handoff/scripts/payload && env -u CLAUDE_CODE_SESSION_ID bash handoff.selftest.sh 2>&1 | tail -1`
Expected: `--- N passed, 0 failed ---`

- [ ] **Step 6: Bump the stamp to `setup-handoff 106`, sync fixtures, commit**

`git commit -m "feat(feature): warn when release evidence leaves out a verification box"`

### Task 3: Open calls

**Files:**

- Modify: `skills/engineering/setup-handoff/scripts/payload/handoff` (`cmd_release` `done` branch,
  `cmd_list`)
- Modify: `skills/engineering/setup-handoff/scripts/payload/hooks.sh` (the banner `line` builder
  ~863)
- Modify: `skills/engineering/setup-handoff/assets/handoff-doc-template.md`
- Modify: `skills/engineering/setup-handoff/scripts/payload/slice.selftest.sh`,
  `skills/engineering/setup-handoff/scripts/payload/approval.selftest.sh`
- Modify: `skills/engineering/setup-handoff/scripts/payload.version` → `setup-handoff 107`

**Interfaces:**

- Produces: `open_calls PATH -> one unanswered call line per line`. Both `handoff` and `hooks.sh`
  define it. The awk program sits between the comment markers `# open-calls-awk:begin` and
  `# open-calls-awk:end` in each file, byte-identical. It reads the whole doc and finds
  `## Open calls` outside a fence. It stops at the next `## ` and skips fences and `<!-- … -->`. It
  prints each `- ` line without `— answered —`.

- [ ] **Step 1: Write the failing cases in `slice.selftest.sh`**

```bash
printf '\nopen calls go back to the person\n'
OC="$(mkboard)"
OCB="$OC/.agents/handoff"
hb "$OC" new oc-a --title "Calls" > /dev/null
cat >> "$OCB/oc-a-handoff.md" << 'EOF'

## Open calls

- Keep the old flag one more release? — remove it now — a script may still pass it
- Rename the column? — keep the name — a report reads it
- Split the module? — no — none — answered — not now
- Cache the index? — no — slow list — answered
EOF
chk_contains "list counts the unanswered calls" "$(hb "$OC" list | grep 'oc-a-handoff')" "3 open calls"
hb "$OC" claim oc-a "w" > /dev/null
OUT="$(hb "$OC" release oc-a --status done --verified-by "ran it — file.sh:1")"
chk_contains "done warns with the count" "$OUT" "closed with 3 unanswered open call(s)"
chk_contains "and lists a call" "$OUT" "Rename the column?"
chk_contains "and gives the way back" "$OUT" "release oc-a-handoff --status open, then release oc-a-handoff --for-review"
chk_contains "the Activity log records the exception" "$(cat "$OCB/archive/oc-a-handoff.md")" "closed with 3 unanswered open call(s)"
hb "$OC" new oc-b --title "All answered" > /dev/null
printf '\n## Open calls\n\n- A? — b — c — answered — b\n' >> "$OCB/oc-b-handoff.md"
chk "a doc with every call answered shows no count" "0" "$(hb "$OC" list | grep 'oc-b-handoff' | grep -c 'open call')"
hb "$OC" new oc-c --title "Template" > /dev/null
chk "a new doc from the template has an Open calls section" "1" "$(grep -c '^## Open calls$' "$OCB/oc-c-handoff.md")"
hb "$OC" claim oc-c "w" > /dev/null
OUT="$(hb "$OC" release oc-c --status done --verified-by "ran it — file.sh:1")"
chk "and closes with no box or call warning" "0" "$(printf '%s' "$OUT" | grep -c 'open call\|does not name the box')"
# Parity: the banner and list count the same calls, on a prefix-layout board too.
hb "$OC" new oc-d --title "Parity" > /dev/null
printf '\n## Open calls\n\n- One? — a — b\n- Two? — a — b\n' >> "$OCB/oc-d-handoff.md"
cp "$SRC/hooks.sh" "$OCB/scripts/hooks.sh"
OC_BANNER="$(cd "$OC" && printf '{}' | bash "$OCB/scripts/hooks.sh" --kind sessionstart --tool claude --project-dir "$OC" 2>&1)"
chk_contains "the banner shows the same count as list" "$(printf '%b' "$OC_BANNER" | grep 'oc-d-handoff')" "2 open calls"
chk "the counting program is identical in both files" \
  "$(sed -n '/# open-calls-awk:begin/,/# open-calls-awk:end/p' "$SRC/handoff")" \
  "$(sed -n '/# open-calls-awk:begin/,/# open-calls-awk:end/p' "$SRC/hooks.sh")"
```

Add one prefix-layout parity case the same way, using the prefix-board setup that
`handoff.selftest.sh` already uses for `LAYOUT=prefix` cases. In `approval.selftest.sh`, add one case
after an existing successful `verify-approval`: append a line to `## Open calls`, then
`verify-approval` still exits 0.

- [ ] **Step 2: Run it and see the new cases fail**

Run: `cd skills/engineering/setup-handoff/scripts/payload && env -u CLAUDE_CODE_SESSION_ID bash handoff.selftest.sh 2>&1 | grep -A25 'open calls go back' | grep -c FAIL`
Expected: at least 6.

- [ ] **Step 3: Implement `open_calls` in `handoff` and the same program in `hooks.sh`**

- [ ] **Step 4: Wire the readers**

- `cmd_release` `done` branch, before `archive_doc`: when there are N > 0 unanswered calls, print
  `⚠️  closed with N unanswered open call(s):`, each call indented four spaces, then
  `    To put them back in front of the person: release ID --status open, then release ID --for-review --reviewer HANDLE.`
  Add `log_activity "$f" "closed with N unanswered open call(s)"`.
- `cmd_list`: append `  · 1 open call` or `  · N open calls` to `extra`.
- `hooks.sh`: append ` · 1 open call` or ` · N open calls` to `line` for that doc.

- [ ] **Step 5: Change the doc template**

Add `## Open calls` after `## Ruled out`. Its comment says, in words: "Decisions only the person
can make, met inside the slice and not stopped for. Write one list line for each call. Join the
call, your recommended pick and the risk if the pick is wrong with spaced em dashes. The person answers on the same
line, after the word answered between two spaced em dashes. Hand back a slice with an unanswered
call with --for-review." Extend the `## Verify` comment in words. Each verification box is one list
line. It holds a lowercase name such as unit, live or perf, a spaced em dash, and how to check it.
A box that does not apply says n/a and why.
Neither comment may contain a line in box or call shape.

- [ ] **Step 6: Run the suite and see it pass**

Run: `cd skills/engineering/setup-handoff/scripts/payload && env -u CLAUDE_CODE_SESSION_ID bash handoff.selftest.sh 2>&1 | tail -1`
Expected: `--- N passed, 0 failed ---`

- [ ] **Step 7: Bump the stamp to `setup-handoff 107`, sync fixtures, commit**

`git commit -m "feat(feature): count open calls and warn when done leaves one unanswered"`

### Task 4: run-handoff text, ADR 0041 and the glossary

**Files:**

- Create: `skills/engineering/run-handoff/references/slices-and-hand-back.md`
- Modify: `skills/engineering/run-handoff/SKILL.md` (growth ≤ 40 lines)
- Create: `docs/adr/0041-a-slice-declares-its-boxes-and-hands-back-its-open-calls.md`
- Modify: `CONTEXT.md` (terms **verification box**, **open call**)
- Modify: `skills/engineering/setup-handoff/scripts/payload/README.md` only if it lists frontmatter
  fields; document `plan:` beside `spec:`. A README edit is a payload edit: bump to `108` in that
  case.

- [ ] **Step 1: Write the reference file.** Use the exact formats from Global Constraints. It has
      these sections:
  - **Slicing rules:** a slice fits one fresh context window; ask again until the person approves.
  - **Execution modes:** the ADR 0001 table. A plan goes to the tool's plan-execution engine.
    Mechanical work with one checkable definition of done goes to delegation. Anything else stays
    in this session. The lease wraps each mode.
  - **Implement a slice:** claim, read the plan and the boxes, build test-first, run the repo's
    checks, write each box's evidence, write the open calls, release.
  - **Verification boxes:** the format, `n/a`, both warnings. Boxes are declared in Verify and never
    ticked there.
  - **Open calls:** the format, the answer marker, the `--for-review` rule, the counts, and the way
    back after `done`.

- [ ] **Step 2: Edit `SKILL.md`.** In "Size every child as a slice", add the two rules and a link to
      the reference. Add `--plan` beside `--spec` where fields are described.
      Add short pointers in section 5 (release) to boxes and open calls. Add two anti-patterns: ticking
      a box inside `## Verify` (voids an approval), and closing a slice `done` with an unanswered open
      call.

- [ ] **Step 3: Write ADR 0041.** Status accepted, date 2026-12-19. It has these parts:
  - **Context:** the gate split and the three gaps.
  - **Decision:** boxes are declared in Verify and named in the evidence at `done` and
    `--for-review`. Open calls use the answer marker. Every check warns only. The `· plan` marker
    replaces the Plan column of ADR 0001.
  - **Considered options:** A, B and C from the spec.
  - **Consequences:** no schema bump, three payload bumps. The ADR amends ADR 0001 on the column
    only.

- [ ] **Step 4: Add the two `CONTEXT.md` terms**, each with the near-synonyms to avoid
      ("checkbox", "acceptance criterion" for box; "question", "TODO" for open call).

- [ ] **Step 5: Run check-skill and commit**

Run: `bash skills/engineering/check-skill/scripts/check-skill.sh --staged` after `git add`, or let
pre-commit run it.
Expected: no new finding against the baseline.
`git commit -m "docs(docs): teach plan links, verification boxes and open calls in run-handoff"`

### Task 5: Harness case `slice-hand-back`

**Files:**

- Modify: `harness/run-handoff-workspace/grade.py` (new `eval_id` branch, docstring list)
- Modify: `harness/run-handoff-workspace/evals/evals.json` (new entry, `kind: post-state`, fixture
  `fixtures/board-wired`)
- Modify: `harness/README.md` (list the case)

**Interfaces:**

- Consumes: `_handoff(target, *args, session=...)`, `gc.expectation`, `gc.frontmatter`.

- [ ] **Step 1: Write the branch.** It runs these steps in order:
  1. `new slice --title "Slice" --plan docs/plans/slice.md`.
  2. Write the three boxes from Task 2 into `## Verify`, and two unanswered calls into
     `## Open calls`.
  3. `claim`, then `release slice --for-review "unit — 3 passed"`, then read `list`.
  4. Edit both calls to answered, and `claim` with another session.
  5. `release slice --status done --verified-by "unit — ok; live — ok"`.

  Expectations, one each:
  1. "for-review names the missing live box" (output holds `## Verify: live`)
  2. "list shows 2 open calls before the answers"
  3. "done with every box named and every call answered prints no box or call warning"
  4. "the archived doc keeps its plan link" (`plan` frontmatter equals `docs/plans/slice.md`)
  5. "the archived doc carries verified_by" (frontmatter non-empty)

- [ ] **Step 2: Run it green**

Run: `python3 -I harness/run-handoff-workspace/grade.py harness/run-handoff-workspace/fixtures/board-wired slice-hand-back --out "$TMPDIR/g.json" && python3 -I -c 'import json,os;d=json.load(open(os.environ["TMPDIR"]+"/g.json"));print(sum(e["passed"] for e in d["expectations"]),len(d["expectations"]))'`
Expected: both numbers equal (all pass).

- [ ] **Step 3: Falsify it.** Write main's CLI to a scratch file and grade against it:
      `git show main:skills/engineering/setup-handoff/scripts/payload/handoff > "$TMPDIR/old-handoff"`,
      then rerun Step 2 with `HANDOFF_BIN="$TMPDIR/old-handoff"`. Expected: expectations 1, 2 and 4 fail.
      Record the output in the task report. Do not commit the scratch file.

- [ ] **Step 4: Run all harness workspaces and both CI runs**

Run: `uv run --no-project --python 3.12 harness/lib/run-evals.py` → every eval passes.
Run: `pnpm run ci` → green. Run: `pnpm run ci:linux` → green. If act cannot find the Docker
daemon, set `DOCKER_HOST` to the local socket. A bare exit 137 is the runtime: rerun that one job with
`scripts/ci.sh --linux -W .github/workflows/selftests.yml -j cli` (or `harness.yml -j graders`).

- [ ] **Step 5: Commit**

`git commit -m "test(test): grade the slice hand-back flow in the run-handoff harness"`
