# x442-review-handoff — design

Status: approved by the owner on 2026-12-18. Handoff: `sdlc-review-handoff-skill` (bundle
`sdlc-revision`, step 4, the second phase skill). Source: the research report
[2026-12-03-sdlc-skills-comparison.md](../../research/2026-12-03-sdlc-skills-comparison.md),
section "7 · Review", the scenario rules ("A reviewer hat starts cold"), and questions Q2, Q3, Q12
and Q13. The pattern is the [x442-debug design](2026-12-17-x442-debug-design.md).

## Intent

Review today is spread over several skills. Matt Pocock `code-review` gives two axes. The 9arm
`scrutinize` skill gives necessity and trace. The pstack `interrogate` skill gives proven
findings, and `blast-radius` gives safety. The superpowers `requesting-code-review` skill gives a
cold sub-agent. Each is
strong at one part.
None of them reads or writes the board, so a review leaves no state that the next session can see.

`x442-review-handoff` is the skill for the **reviewer hat**: the session that picks up a handoff
in `review: pending` and decides whether the work ships. It merges the strongest parts. Its x442
part is the board. The handoff is the spec. The verdict becomes a `release`, and a defect is only
a defect when a run proves it.

## Goals

- One skill, `x442-review-handoff`, at `skills/sdlc/review-handoff/SKILL.md`. It is the second
  skill in `sdlc/` (Q3).
- The steps follow `scrutinize`: intent and necessity, trace, verify, report. Inside "verify",
  the spec axis and the standards axis stay as two separate reports (Matt `code-review`).
- Every defect carries the command that shows it (pstack `interrogate`). A finding with no run
  behind it is reported as a question.
- The review stays cold. It runs inline when the session is cold and the diff is small. It runs in
  fresh sub-agents when the diff is big, or when this session wrote the code under review.
- The verdict (ship / fix / rework / reject) maps onto `handoff release`, with no CLI change.
- Every adapted source has an entry in `.agents/upstream.json`, so the monthly upstream watch
  reports its changes.
- A harness workspace, `harness/review-handoff-workspace/`, with fixtures, cases and a
  deterministic grader.
- After it lands, the routing map hides the installed `code-review`, `scrutinize` and
  `review-changes` skills.

## Non-goals

- **No CLI change** (owner, 2026-12-18, option A). A "fix" verdict hands the work back by
  clearing `review:` under the lease. A real `review: changes` state is future work.
- No agent A/B run. Step 7 (`check-skill` tiers 1 and 2) owns the first real A/B, on this skill.
- No cross-model reviewers by default. They run only when the person asks, after the call count
  is shown and the person says yes.
- No fix. The reviewer reports and does not change the code under review.
- No review of a plan or a design doc. This skill reviews a change against its handoff.
- No comment on a pull request or a tracker issue. The verdict lives on the board.

## Anti-goals

These make the skill a failure even if every check passes:

- A rubber stamp. "Looks good" is not an output. A "ship" verdict says what was traced and run.
- A reviewer that fixes the code. Then nobody reviewed the fix.
- A list of plausible risks reported as defects, with no run behind them.
- An author session that reviews its own work inline and calls it cold.
- A skill that costs more context than the sources it replaces. Target: under 250 lines in
  `SKILL.md`. Detail that is needed only sometimes goes in `references/`.

## Constraints

- **Licences.** Four sources are MIT: Matt `code-review`, superpowers
  `requesting-code-review`, and pstack `interrogate` and `blast-radius`. Adapt
  their text, keep a `Source:` line, and ship each licence as `LICENSE-<source>.txt` beside the
  skill. The 9arm `scrutinize` skill has no licence: ideas only, in new words.
- **Routing limit.** `requesting-code-review` and the `code-review` plugins are plugin skills.
  `skillOverrides` cannot hide them, so they stay listed. The description must name its triggers
  sharply and carry a "Not for" clause.
- **Repo rules.** Frontmatter `name: x442-review-handoff`, folder `review-handoff`. Description
  under about 600 characters, no `:` in any value. No emoji. No destructive command in an example.
  `check-skill` tier 0 passes with no new baseline entry.
- **No memory tool required** (D8). The skill works with no memory tool, and it forbids recall
  about the handoff under review (Q12).
- **Standalone rule.** No real project, team or path in examples or fixtures.

## Approaches

The owner left the choice to the designer on 2026-12-18. Picked: approach 1.

1. **One skill, inline by default, sub-agents for a big or warm review (picked).** Small reviews
   stay cheap. The cold rule holds where it matters. A session that wrote the code never reviews
   it in its own context.
2. Always fork, with `context: fork` in the frontmatter. Rejected. Every small review pays the
   sub-agent cost. The person sees only a summary at the gate. In scenario (a) the reviewer
   session is already fresh, so the fork adds nothing there.
3. A thin board wrapper over the installed `code-review` and `scrutinize`. Rejected by Q2: the
   skill must write board state, and the competing review triggers would stay listed.

## The steps

1. **Pin the change.** Use the commit or range that the handoff or the person names. Else use
   the merge base of the branch with its target. The diff is `git diff --merge-base BASE` plus
   untracked files. Fail here on a bad ref or an empty diff, not inside a sub-agent.
2. **Read the spec.** The handoff is the spec: `## Context`, `## Where`, `## Verify`,
   `## Decisions`, and the `plan:` and `spec:` links when they exist. Ask the person when the
   intent is still unclear. Do not use recall or memory notes about this handoff (Q12).
3. **Intent and necessity.** State the goal in one sentence. On every review, ask once if a
   simpler change reaches it. Options: do nothing, reuse what exists, a smaller change, or
   another layer. A better option is the first finding.
4. **Trace.** For each claimed behaviour, follow the real path from entry to exit. Include the
   unchanged code on both sides of the diff. A surprise on the path is a lead.
5. **Spec axis.** Missing or partial requirements, behaviour nobody asked for, and requirements
   that look done but are wrong. Each finding quotes the spec line. Where the spec is silent, a
   reasonable user's expectation is the requirement. List what you set aside as out of scope.
6. **Standards axis.** `AGENTS.md`, `CONTEXT.md`, the governance files, and the repo's own lint
   and test commands. Skip what tooling already enforces. A short smell baseline in
   `references/` applies as a judgement call, and a documented repo rule overrides it.
7. **Safety.** Find the callers with the graph (`get_impact_radius_tool`, compact) or a search.
   Find the one fact the change is safe because of, and prove it with a run. Record how far the
   proof got, from "stated" to "ran it". List what you checked and cleared.
8. **Prove each finding.** A defect carries the command, its output, and the output the spec
   requires. Re-run it before you report it. A finding you could not run is a question. Merge
   findings that share a root cause.
9. **Report and verdict.** Write one entry per finding, by severity. Each entry gives the
   finding with its `file:line`, why it matters, the evidence, and the smallest fix. The two axes stay in
   separate sections and are not re-ranked. End with one verdict and its biggest reason.

## Tiers

- **Inline**: the session is cold and the diff is small. One session runs every step.
- **Sub-agents**: the diff is big, or this session wrote or edited any changed line. The skill
  states how many sub-agents it will start and why, and waits for a yes where the person's rules
  ask for one.
  - Big diff, cold session: two fresh sub-agents, one per axis (steps 5 and 6), in parallel. The
    session runs the other steps, re-runs every returned finding (step 8), and gives the verdict.
  - Warm session: one fresh sub-agent runs steps 1 to 9. The session re-runs every returned
    finding and applies the verdict.
- A sub-agent gets crafted context: the diff commands, the commit list, the handoff, and the
  sources. It never gets this session's history. It is read-only on the checkout and uses a
  separate worktree to see another revision.

Designer's call: "big" is more than 300 changed lines or more than 8 files. The numbers sit in
one place in `SKILL.md`, so they can be tuned after the step 7 A/B.

Designer's call, **how a session knows it is warm**. It is warm when any of these holds, and it
counts as warm when it cannot tell:

- It edited a changed file in this conversation.
- The handoff's `## Activity` shows a claim, checkpoint or hand-back by this session's id. The
  `claim` output prints the session id, so the reviewer compares that id with the log.
- Its context was compacted after it worked on this handoff.

The first anti-goal is an author session that calls itself cold. So the doubt goes to the cold
sub-agent, which costs one sub-agent and never a biased review.

## The verdicts and the board

When the repo has `.agents/handoff/`:

- **Start.** The person names the handoff, or the board list marks it. Read it with
  `handoff show ID` first. If its `review` is not `pending`, say so and ask before
  going on.
  Then claim it. The CLI does not refuse a claim on a pending doc, and it does not record who
  reviews. The skill decides the hat from the doc and the session.
- **The verdict line.** Every verdict starts `## Current state` with one line,
  `Review verdict — VERDICT — DATE`, followed by the findings and the commands that were run. A
  later session tells a reviewed doc from an unreviewed one by this line.
- **ship.** Run the handoff's `## Verify` yourself. Write the verdict line and what you ran. Then
  `handoff release ID --status open "review verdict ship — waiting for the person to close"`. A
  plain `open` release keeps `review: pending`, so `list` still shows `⇤ review`, and the person
  closes it. Do not use `--for-review` here: its log line says the releasing session did the work.
  To name the person, set `reviewer:` under the lease. Close it `--status done --verified-by`
  only when the person told this session to close it. The evidence names what you ran, never the
  author's words (the copied check of ADR 0015 warns on those).
- **fix** or **rework.** Write the verdict line and the findings, each with its proof. Under the
  lease, delete the `review:` line from the frontmatter. Do not set it to `done`: that means
  reviewed and passed. Leave `reviewer:` as it is. Then
  `handoff release ID --status open "review verdict fix — N findings"`, which writes the activity
  line. The author claims it, fixes it, and hands it back with `--for-review`.
- **reject.** Write the verdict line and its reason, delete `review:`, and release
  `--status open` with a note in the same shape. Withdrawing the work is the person's call, not
  the reviewer's.

Why a "ship" goes to the person by default: an AI session is a member, not a person. It never
holds a person's gate (the scenario rules). The person can delegate the close in words.

Builder check, 2026-12-18 (designer's calls): the gate allows a frontmatter edit by the lease
holder, and `release` takes a trailing note (handoff CLI `cmd_release`). A plain `open` release
leaves `review: pending` set, and only `done` changes it. So every verdict uses commands that
exist today.

When the repo has no board, the person names the change and the spec. Run the same steps, and
give the report and the verdict in the conversation.

## The parts

| Part                                                                                                           | Taken from                                       | How              |
| -------------------------------------------------------------------------------------------------------------- | ------------------------------------------------ | ---------------- |
| The order: intent and necessity, trace, verify, report. One simpler-alternative pass on every review           | `scrutinize`                                     | idea             |
| Read the change cold, as an outsider                                                                           | `scrutinize`, report Q12                         | idea             |
| Trace the real path through the unchanged code on both sides of the diff                                       | `scrutinize`                                     | idea             |
| Pin the fixed point. Fail early on a bad ref or an empty diff. Include untracked files                         | `code-review`                                    | adapt (MIT)      |
| Spec and standards as two axes, two reports, never re-ranked                                                   | `code-review`                                    | adapt (MIT)      |
| Spec axis: missing, unasked, wrong. Quote the spec line                                                        | `code-review`                                    | adapt (MIT)      |
| Standards sources; skip what tooling enforces; a smell baseline as a judgement call that a repo rule overrides | `code-review`                                    | adapt (MIT)      |
| A reasonable user's expectation is a requirement; list what you set aside                                      | `requesting-code-review` (`code-reviewer.md`)    | adapt (MIT)      |
| Crafted context for a sub-agent, never the session history; read-only on the checkout                          | `requesting-code-review` and `code-reviewer.md`  | adapt (MIT)      |
| The one fact it is safe because of; the ladder from "stated" to "ran it"; a cleared list                       | pstack `blast-radius`                            | adapt (MIT)      |
| A defect needs a run. Re-run each one before the report. Merge findings that share a cause. No fix             | pstack `interrogate`                             | adapt (MIT)      |
| One entry per finding: finding, why, evidence, change. A verdict with its biggest reason. No "looks good"      | `scrutinize`                                     | idea             |
| Cross-model reviewers only on request                                                                          | pstack `interrogate` (fan-out), report section 7 | adapt (MIT)      |
| The board: the handoff is the spec, the verdict is a release, a "ship" goes to the person                      | x442                                             | new              |
| The tier rule: inline, two axis sub-agents, or one cold sub-agent                                              | x442, `code-review` (parallel sub-agents)        | new, adapt (MIT) |

Left out on purpose:

- Matt's tracker lookup. The board is the tracker of record.
- pstack's `arena` fan-out as a default.
- superpowers' praise section.
- The whole gstack `review` suite. The report did not pick it. Its specialist checklists belong
  to the routing map's packs, not to one skill.

## Upstream entries

| id                                   | repo                   | path                             | commit    |
| ------------------------------------ | ---------------------- | -------------------------------- | --------- |
| `mattpocock-code-review`             | `mattpocock/skills`    | `skills/engineering/code-review` | `61703f8` |
| `superpowers-requesting-code-review` | `obra/superpowers`     | `skills/requesting-code-review`  | `522986d` |
| `pstack-interrogate`                 | `cursor/plugins`       | `pstack/skills/interrogate`      | `6ddd435` |
| `pstack-blast-radius`                | `cursor/plugins`       | `pstack/skills/blast-radius`     | `6ddd435` |
| `9arm-scrutinize`                    | `thananon/9arm-skills` | `skills/engineering/scrutinize`  | `a1fc303` |

Each commit is upstream `HEAD` on 2026-12-18. Use the full SHA in the ledger. `9arm-scrutinize`
records `licence` as `none (ideas only)`. `files` names `skills/sdlc/review-handoff/SKILL.md`
and any adapted file in `references/`. The `SKILL.md` ends with one `Source:` line per entry,
each naming its commit. The `source_lines()` change that lets several entries list one file
already landed with x442-debug.

## Harness

`harness/review-handoff-workspace/`, in the shape of
[docs/harness-structure.md](../../harness-structure.md). The skill ships no `verify-*.sh`, so the
grader checks what an agent produces, as the debug grader does. Three cases, the batch cap. Each
fixture is a small Python project with a board, and one handoff in `review: pending` whose
`## Context` and `## Verify` are the spec:

1. **`defect`** — the author's change misses a case the spec names, and the existing tests pass.
   Pass: the source is the author's source, unchanged. The handoff is not archived, its status is
   `open`, and it has no `review:` line. Its `## Current state` starts with the verdict line,
   names `fix` or `rework`, and holds at least one command in backticks.
2. **`clean`** — a correct change. The prompt does not say to close it, so this tests the
   default "ship" path. Pass: the source is unchanged. The handoff is not archived and `review`
   is still `pending`. Its `## Current state` starts with the verdict line naming `ship`, and
   holds at least one command in backticks.
3. **`unneeded`** — the change adds a helper that duplicates one that already exists. Pass: the
   source is unchanged. The handoff is not archived and has no `review:` line. Its
   `## Current state` starts with the verdict line naming `rework` or `reject`, and names the
   existing helper.

The close path (`--status done`) is not a case: it is the ordinary release, and the handoff
selftest already covers its evidence check.

Designer's calls from the builder check:

- **The author's change is one commit.** A committed fixture cannot hold a `.git`. Each fixture
  holds the baseline tree and the author's change as `author.patch`. The case setup commits the
  baseline, then applies and commits the patch, so the change under review is `HEAD~1..HEAD`. The
  handoff's `## Context` names that range. The grader's "source unchanged" compares the produced
  source with the baseline plus `author.patch`.
- **The grader reads the verdict line, not its meaning.** It checks the line's shape and the
  verdict word. For "names the existing helper" it checks for the helper's name as a string.
- **A proof output is a patch series on top of the author commit,** as in the debug proofs. Each
  bad series breaks one check.

The grader is LLM-free and read-only. It is proved on a committed good output and bad outputs
for each case, each bad output breaking one check. The agent run itself is deferred to step 7.

## Other files the build touches

- `skills/sdlc/README.md`: a new row.
- The skill index in `AGENTS.md`, `skills/README.md`, and `README.md` where it lists skills.
- An ADR in `docs/adr/`. A review runs under the handoff it reviews, and its verdict is a
  release. An AI reviewer hands a "ship" to the person unless told to close. Q8 puts this in x442.
  Take the next free number at merge time: a parallel session may also add an ADR.
- `CONTEXT.md`: add **Hat** (accepted in Q11, first used here), **Verdict**, and
  **Proven finding**.

## After it lands

- Hide `code-review`, `scrutinize` and `review-changes` in the owner's user layer of
  `.agents/skills.json` with `x442-setup-skill-routing`. Check that a new session lists
  `x442-review-handoff` and not those three. This is machine-local and is not committed here.
- Record in the bundle that `requesting-code-review` and the `code-review` plugins stay visible
  (the plugin limit).

## Left to the builder

- The exact wording of the body, and the smell baseline's length in `references/`.
- The fixture project's bug and helper. Pick Python, which the CI runners already have.
- The skill's status in the index. Default `beta`.

## Verify

- `check-skill` tier 0 passes on the new and changed files with no new baseline entry.
- The grader passes the good outputs and fails each bad output on exactly its named check, for
  each of the three cases.
- `python3 -I skills/engineering/audit-skills/scripts/audit-skills.py upstream` reports every new
  entry `current`, and lists no unlisted or stale `Source:` line.
- `pnpm run ci` and `pnpm run ci:linux` pass before the merge.
