# run-handoff additions — plan link, verification boxes, open calls

Status: draft, 2026-12-19. Handoff: `sdlc-run-handoff-additions` (SDLC step 4, last child).
Source: [the SDLC research report](../../research/2026-12-03-sdlc-skills-comparison.md),
phases 3, 4 and 8, and "pstack and the human gate".

## Intent

The person owns two gates on each slice: slice approval at the start, and the close at the end.
Between those gates, the agent does not stop for a step it can undo. It collects every decision that
only the person can make, and it gives them back at the close.

Today the board cannot carry that shape:

- A handoff cannot point at its plan. ADR 0001 accepted a `plan:` field on 2026-08-23, but nothing
  built it.
- A slice has no declared proof. The `done` evidence is one free string, so nobody can see whether
  the unit, live and perf checks all ran.
- An open call has no place on the board. It lives in a chat message, and `done` archives the doc,
  so it is never seen again.

This work adds those three things to `run-handoff` and to the handoff CLI.

## Goals

1. A coordination doc can link its plan with `handoff new --plan PATH`.
2. A slice declares its proof as **verification boxes** in `## Verify`. `done` warns when the
   evidence leaves out a declared box.
3. A slice lists its **open calls** in `## Open calls`. `done` warns while an unanswered call is
   left, and `list` and the session banner show the count.
4. `run-handoff` teaches the two missing slicing rules, a short "implement a slice" routine, and the
   ADR 0001 "Execution modes" table.

## Non-goals

- No tool refuses on a box or an open call. Every new check is a warning (level B).
- No structured box field in frontmatter, and no new subcommand for open calls (level C, rejected).
- No change to approvals, to the tracker projections, or to `export` beyond the plan path.
- No loop-signal section (report phase 5). It is a separate piece of work.
- No new skill. ADR 0001 and the report (Q6) both keep this in `run-handoff`.
- No `delegate-handoff` change. ADR 0001 also says `delegate-handoff` reads a linked plan as the
  spec reference when it reviews a returned brief. That stays a follow-up handoff, filed when this
  work closes. _(Builder check; my call.)_

## Anti-goals

- A warning that fires on a doc written before this change. A doc with no box lines and no
  `## Open calls` section must behave exactly as today.
- Any edit that voids a signed approval. Box results and open-call answers must stay out of the
  four approved sections.
- A rule that an agent learns to work around. That is why nothing refuses.

## Constraints

- Payload rules: bump `payload.version` in the first payload commit, then run
  `scripts/sync-fixture-boards.sh`. The current stamp is `setup-handoff 104`.
- The CLI runs on bash 3.2 (macOS) and bash 5 (Linux CI). A `python3` one-liner carries `-I`.
- `APPROVAL_SECTIONS="Context Where Verify Decisions"` (`handoff:5881`). An edit to one of these
  sections voids an approval.
- Skill content stays tool-agnostic: "the tool's plan-execution engine", never a vendor's name
  (ADR 0001).
- No `:` in a frontmatter value. Plan paths are already refused when they hold a `:` (ADR 0001).
- `run-handoff/SKILL.md` is 621 lines. The report (T6) asks for less than 500 lines per body. New
  detail goes in a reference file, not in the body.
- Writing rules: 80% ASD-STE100. check-skill gates every changed doc.

## Approaches

The person picked **B**.

- **A — conventions in text only.** `run-handoff` describes the box list and the open-calls
  section. The CLI does not change. This is the cheapest, but nothing shows an open call to the
  person, so it is lost at `done` as it is today.
- **B — text plus a small CLI change (picked).** Build `--plan`, and add two warnings at `done` and
  an open-call count in `list` and the banner. A warning matches ADR 0015: the gate is about
  evidence, and it does not block.
- **C — full CLI.** The boxes become frontmatter, `done` refuses an unticked box, and a new command
  lists open calls. This is the strongest, but a refusal is something agents learn to work around,
  and it would need a schema bump.

The person added: ADR 0001 can be replaced by a later ADR if a better shape is worth it.

## Design

### 1. The plan link (ADR 0001, as written)

- `handoff new ID --plan PATH` stores `plan: PATH` in frontmatter on a coordination doc.
- The path is repo-relative. The CLI refuses a leading `/`, a `..` segment, or a `:`. It stores the
  path verbatim and never reads the plan's content.
- When the file does not exist at `new`, the CLI prints `plan file not found: PATH (may be filed
later)` to stderr and goes on.
- The missing-file warning resolves the path the way `spec_link` does (`handoff:7097`): first
  against the board directory, then against the current directory. _(Builder check; my call.)_
- `INDEX.md` links the plan the way it links `spec:` today (` · [plan](PATH)`). `handoff list` adds
  a `· plan` marker only to a row that has one. There is no new `Plan` column, because a column would
  change the output for every old doc. This replaces the column in ADR 0001. _(My call.)_
- `--plan` on an orchestrator or a standalone doc is refused, as `--spec` is. _(My call.)_
- `export` puts the plan path into the brief, and the brief's preflight checks that the file exists
  in the executor's checkout. A missing plan there is a stop condition.
- `plan:` stays separate from `spec:`. The spec is the design doc, and the plan is the task list.
  Both are files.

### 2. Verification boxes

A box is a line in `## Verify` with this exact shape:

```text
- NAME — HOW TO CHECK IT
```

- `NAME` is one lowercase word: `[a-z][a-z0-9-]*`. Common names are `unit`, `live` and `perf`,
  but the set is open. Lowercase is required so that a prose bullet such as `- Tests — all pass`
  or `- R7-1 — verified` is not read as a box. _(Builder check; my call.)_
- The separator is `—` (space, em dash, space). A line without it, or with more than one word
  before it, is prose, not a box.
- A box that does not apply reads `- perf — n/a — no hot path in this slice`. It is declared and
  explained, not left out.
- Boxes live in `## Verify` because that section is the ask the person approves. The agent does not
  tick them there, because a tick would void the approval.
- On 2026-12-19, 114 boards and fixtures on the author's machine held one `## Verify` line of the
  form `- Word — text`: `- R7-1 — verified …`, in an archived doc. The lowercase rule excludes it.
  So old docs declare no boxes, and the check stays silent.
- The box reader skips HTML comment blocks (`<!-- … -->`) as well as fenced blocks. Template
  guidance inside a comment is then never read as a box.

**The check runs at two releases** _(builder check; my call)_:

- At `release --status done`, against `--verified-by`.
- At `release --for-review`, against the release note. That note is the executor's account of the
  work, and it is written to the Activity log. A slice with open calls goes back with
  `--for-review`. Without this second check, the executor's release would never check its boxes.
- The reviewer then runs the boxes again and names each one in its own `--verified-by` at `done`.
  The copied-evidence check compares that text with `## Current state` (`handoff:6526`), not with
  the Activity note. So honest evidence that resembles the executor's note does not trip it.

**How each check works:**

- The CLI reads the box names from `## Verify` with `doc_section` (`handoff:585`), so a fenced
  example is not read as a box.
- For each box, it looks for the name as a whole word in `--verified-by`, case-insensitive. An `n/a`
  box counts as covered.
- When a name is missing, the release still goes on. It prints one warning that names every missing
  box, for example: `warning: --verified-by does not mention the box(es) declared in ## Verify:
live, perf. Name each box and what it showed.`
- The good evidence form is one clause per box:
  `--verified-by "unit — pytest 14 passed; live — list shows 2 open calls; perf — n/a"`.

### 3. Open calls

An open call is a decision that only the person can make, met inside a slice and not stopped for.

- It lives in `## Open calls`. That section is not in `APPROVAL_SECTIONS`, so an edit to it voids
  nothing.
- Each call is one list line: `- CALL — RECOMMENDED PICK — RISK IF THE PICK IS WRONG`.
- The person answers on the same line, after the marker `— answered —`:
  `- Keep the old flag one more release? — remove it now — a script may still pass it — answered — keep it until v2`.
  The line stays as a record. It is never deleted.
- A call is **unanswered** when its line does not hold `— answered —`. Only `- ` lines count, so
  prose, fenced blocks and HTML comments in the section are ignored.
- **Who writes the answer.** The person can edit the line in their editor; the lease hook binds
  agent sessions only. An agent session that writes the person's answer claims the doc first, as it
  does for any edit. The reviewer session already holds that claim. _(Builder check; answered by
  the existing board rules.)_

**What the tool does with them:**

- `release --status done` with an unanswered call goes on, but warns. The doc is archived as usual,
  because level B never refuses. _(Builder check; my call.)_
  - The warning lists the unanswered calls and gives the way back: `release ID --status open`, then
    `release ID --for-review --reviewer HANDLE`.
  - The release also adds an Activity line, `closed with N unanswered open call(s)`, so a retro can
    find each exception later.
- `release --for-review` is the normal hand-back. It keeps the doc on the board and marks it
  `AWAITING REVIEW`, so the calls stay in front of the person.
- `list` adds `· N open calls` to a row with one or more unanswered calls. The session banner adds
  the same count to that doc's line.
- The banner lives in `hooks.sh`, which has its own `meta()` and does not call the CLI on the
  session-start path. So the count is computed twice: once in `handoff` and once in `hooks.sh`, by
  the same awk program. A parity selftest runs both on the same docs and compares the counts.
  _(Builder check; my call.)_
- The rule in `run-handoff`: a slice with an unanswered open call goes back with `--for-review`, not
  `done`. When every call is answered, the slice can close `done`.

### 4. The doc template

`handoff-doc-template.md` gains an empty `## Open calls` section after `## Ruled out`, with a
comment that describes the line format. The `## Verify` comment describes boxes in words. Neither
comment holds a line in box or call shape. An empty section produces no warning and no count.
Fixture mirrors refresh through `scripts/sync-fixture-boards.sh`, as with every payload bump.
_(Builder check; my call.)_

### 5. run-handoff text

`SKILL.md` gets short pointers. The detail goes in a new
`skills/engineering/run-handoff/references/slices-and-hand-back.md`.

- **Slicing rules.** Add the two rules that are missing. First, a slice fits one fresh context
  window. Second, the agent asks the person about the slices again until they approve them. The
  "confirm before you file" step becomes a loop, not one question.
- **Execution modes.** Add the ADR 0001 table. A slice with a plan goes to the tool's
  plan-execution engine. A mechanical slice with one checkable definition of done goes to
  delegation. Anything else stays in this session. The lease wraps each mode: claim before, release after.
- **Implement a slice.** Claim, read the plan and the boxes, build test-first, run the repo's
  checks, fill each box's evidence, write the open calls, then release.
- **Verification boxes and open calls.** The two formats above, the `n/a` rule, the answer marker,
  and the `--for-review` rule.
- Two new anti-patterns: ticking a box inside `## Verify` (it voids the approval), and closing a
  slice `done` with an unanswered open call.

### 6. Decision record

A new ADR (next number: 0041) records the boxes and open calls, and the `list` marker that replaces
ADR 0001's `Plan` column. It states that it amends ADR 0001 on that point only. ADR 0001 stays
`accepted`. `CONTEXT.md` gets two terms: **verification
box** and **open call**.

## Verify

- `release.selftest.sh` and `handoff.selftest.sh` gain cases for each behaviour above, and each new
  case is seen to fail on the code before the change:
  - `--plan` stores the path; refuses an absolute path, a path with a `..` segment, and a path with a `:`; warns on a missing file.
  - A doc with boxes `unit`, `live`, `perf — n/a`: `done` with `--verified-by "unit ok"` warns and
    names `live` only; `done` that names both warns about nothing.
  - A box inside a fenced block or an HTML comment is not read as a box; `- Tests — ok` is not a
    box.
  - `--for-review "unit ok"` on the same doc warns and names `live`.
  - A doc has two unanswered calls and one answered call. `done` warns, names two, and adds the
    Activity line. `list` shows `2 open calls`. The banner shows the same count (parity test).
  - A new doc from the template: no box, no open call, no warning.
  - An old-shape doc (prose Verify, no Open calls section): no new output from `done`, `list` or the
    banner.
  - An approved doc: an edit to `## Open calls` keeps `verify-approval` at exit 0.
- `harness/run-handoff-workspace` gains cases that drive these flows through the board fixture,
  graded with no LLM, plus a bad-series proof the grader fails.
- `pnpm run ci` and `pnpm run ci:linux` pass.

## Left to the builder

- The exact warning wording, inside the shapes above.
- The awk program that counts open calls, as long as `handoff` and `hooks.sh` run the same one.
- The harness case names and fixture docs.
- Where in `SKILL.md` each pointer goes, as long as the body does not grow by more than about 40
  lines.
