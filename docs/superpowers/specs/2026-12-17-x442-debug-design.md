# x442-debug — design

Status: approved by the owner on 2026-12-18. Handoff: `sdlc-debug-skill` (bundle `sdlc-revision`, step 4, the first
phase skill). Source: the research report
[2026-12-03-sdlc-skills-comparison.md](../../research/2026-12-03-sdlc-skills-comparison.md),
decision D1, section "6a · Debug (D1)", and questions Q2 and Q3. The owner compared the three
debug skills on 2026-12-17 and accepted every recommendation below.

## Intent

The owner debugs with three overlapping skills: 9arm `debug-mantra`, Matt Pocock `diagnosing-bugs`
and superpowers `systematic-debugging`. Each is strong at one stage and weak at the others, and
their triggers compete. D1 asks for one x442 skill that combines the strongest parts.

The x442 part is the board. A debug session records each disproved theory in the handoff's
`## Ruled out` section. So the session survives compaction, and a new session does not test a
disproved theory again. The exit artifact is a root cause plus a test that failed before the fix.

## Goals

- One skill, `x442-debug`, at `skills/sdlc/debug/SKILL.md`. It is the first skill in the new
  `sdlc/` category (Q3).
- The body follows one frame, `diagnosing-bugs`, and fills its weak stages from the other sources.
  The parts table below is the full list.
- Board-first. Each debug session runs under a handoff. Without a board, the same steps run and
  the ledger stays in the conversation.
- Every adapted source has an entry in `.agents/upstream.json`. The monthly upstream watch
  (`x442-audit-skills upstream`) then reports when a source changes, and the owner pulls, adapts
  or ignores the change. This is the periodic recheck the owner asked for on 2026-12-17.
- A harness workspace, `harness/debug-workspace/`, with fixtures, cases and a deterministic grader.
- After it lands, the routing map hides `debug-mantra` and `diagnosing-bugs`.

## Non-goals

- No post-mortem or write-up skill. A write-up belongs to the `retro` phase skill (step 4, later).
- No incident response for a live outage.
- No agent A/B run in this step. It needs LLM runs, and step 7 (`check-skill` tiers 1 and 2) owns
  the first real A/B.
- No change to the handoff CLI or its payload. The skill uses the commands that exist today.
  (The one change outside the new skill is to `x442-audit-skills`, under "Upstream entries".)

## Anti-goals

These make the skill a failure even if every check passes:

- A skill that reads as a copy of the three sources pasted together. The body uses one voice, one
  term per concept, and 80% ASD-STE100.
- A skill so long that it costs more context than the three it replaces. Target: under 250 lines
  in `SKILL.md`. Detail that is needed only sometimes goes in `references/`.
- A skill that asks for a handoff for a typo fix. A bug whose cause and fix are both obvious
  before any run needs no debug session.

## Constraints

- **Licences.** `diagnosing-bugs` (mattpocock/skills), `systematic-debugging` (obra/superpowers)
  and pstack (cursor/plugins) are MIT. Adapt their text, keep a `Source:` line, and ship each
  licence as `LICENSE-<source>.txt` beside the skill, as `initial-project/assets/governance/`
  does. 9arm-skills (thananon/9arm-skills) has no licence. Take its ideas only, in new words. Do
  not copy its recital text.
- **Routing limit.** `systematic-debugging` is a plugin skill. `skillOverrides` cannot hide it, so
  it stays listed next to `x442-debug`. The `x442-debug` description must name the triggers
  sharply enough to be chosen first.
- **Repo rules.** Frontmatter `name: x442-debug`, folder `debug`. Description under about 600
  characters, no `:` in any value. No emoji. No destructive command in an example. `check-skill`
  tier 0 passes with no new baseline entry.
- **No memory tool required** (D8). Nothing in the skill depends on claude-mem.
- **Standalone rule.** No real project, team or path in examples or fixtures.

## Approaches

The owner picked the frame and the board binding on 2026-12-17.

**Frame.**

1. **`diagnosing-bugs` as the frame, filled from the others (picked).** Its six phases end in
   checklists that a grader can test. Its weak stages, finding the fail path and testing
   hypotheses, are where `debug-mantra` is strongest.
2. `systematic-debugging` as the frame. Rejected. Its reproduction step is thin. It also tests one
   hypothesis at a time. The other two sources reject that, because one hypothesis anchors on the
   first plausible idea.
3. A thin board wrapper over the installed upstream skills. Rejected by D1 and Q2: the skill must
   write board state, and three competing triggers would stay listed.

**Board binding.**

- **A. Board-first (picked).** The session runs under a handoff and files one if none exists. This
  matches the `run-handoff` rule that every bug becomes a handoff.
- B. Board-optional: write to `## Ruled out` only when the session already holds a handoff.
  Rejected: a session that holds no handoff loses its ledger at compaction.

## The parts

| Part                                                                                                                                                                                                          | Taken from                                                    | How                                |
| ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------- | ---------------------------------- |
| Six phases: loop, reproduce and minimise, hypothesise, instrument, fix with a regression test, clean up. Each phase ends in a "done when" checklist                                                           | `diagnosing-bugs`                                             | adapt (MIT)                        |
| Build a loop that goes red on this bug before any theory. The ranked ways to build one, shortened. The loop must fail on this bug, give the same verdict on every run, run in seconds, and run with no person | `diagnosing-bugs`                                             | adapt (MIT)                        |
| No loop: stop, list what was tried, ask for access, an artifact or permission to instrument                                                                                                                   | `diagnosing-bugs`, `debug-mantra`                             | adapt (MIT), idea                  |
| A flaky bug: raise the reproduction rate until it is debuggable                                                                                                                                               | `diagnosing-bugs`, `debug-mantra`                             | adapt (MIT), idea                  |
| Minimise: cut one element at a time until every element left is needed                                                                                                                                        | `diagnosing-bugs`                                             | adapt (MIT)                        |
| Find the fail path in this order: debugger, then a source trace with a list of every setting that can change the result, then tagged probes in the code                                                       | `debug-mantra`                                                | idea                               |
| Check recent changes. Find similar code that works and list every difference                                                                                                                                  | `systematic-debugging`                                        | adapt (MIT)                        |
| Trace a bad value backward to where it starts; log each component boundary                                                                                                                                    | `systematic-debugging` (`root-cause-tracing.md`)              | adapt (MIT), folded into the body  |
| 3 to 5 ranked hypotheses. Each states a prediction. Run the disproof first                                                                                                                                    | `diagnosing-bugs`, `debug-mantra`                             | adapt (MIT), idea                  |
| Binary-search the cause: each run takes the split that removes the most of what is left                                                                                                                       | pstack `bug-fix` playbook                                     | adapt (MIT)                        |
| The ledger: every run is recorded, and each new hypothesis is checked against all past runs                                                                                                                   | `debug-mantra`                                                | idea; the x442 board part          |
| A performance bug: measure a baseline first, then bisect. Logs are usually the wrong tool                                                                                                                     | `diagnosing-bugs`                                             | adapt (MIT)                        |
| Is the state that triggered the bug legitimate? If it is not, a guard hides the bug. Fix the pattern, not only the one instance                                                                               | pstack `principle-fix-root-causes`                            | adapt (MIT)                        |
| When evidence refutes a hypothesis, revert the change it motivated. Ship only the smallest change the evidence supports                                                                                       | pstack `bug-fix` playbook                                     | adapt (MIT)                        |
| Regression test only at a correct seam. Force the red, and diff to prove the forced change landed. No correct seam is itself a finding                                                                        | `diagnosing-bugs`                                             | adapt (MIT)                        |
| Commit the failing test before the fix                                                                                                                                                                        | pstack `bug-fix` playbook                                     | adapt (MIT)                        |
| Two failed fixes: write down the premise they share and test it before a third. Three failed fixes: stop and ask the person whether the design is wrong                                                       | pstack `principle-attack-the-premise`, `systematic-debugging` | adapt (MIT)                        |
| Clean up: the original loop is green, the regression test passes, no probe tag is left (one grep), the cause is in the commit message                                                                         | `diagnosing-bugs`                                             | adapt (MIT)                        |
| Do not close without a repro, a root cause and a fix that the loop proves                                                                                                                                     | 9arm `post-mortem`                                            | idea                               |
| Redact secrets in every command, output and artifact shown                                                                                                                                                    | `diagnosing-bugs`                                             | adapt (MIT)                        |
| A short opening recital of four lines, in x442 words                                                                                                                                                          | `debug-mantra`                                                | idea                               |
| A short red-flag table, about six rows                                                                                                                                                                        | `systematic-debugging`                                        | adapt (MIT)                        |
| A script that drives a person through a repro step by step                                                                                                                                                    | `diagnosing-bugs` (`hitl-loop.template.sh`)                   | adapt (MIT), shipped in `scripts/` |

Left out on purpose: one hypothesis at a time, the long tables of excuses and partner signals,
and the 9arm recital text. `defense-in-depth.md`, `condition-based-waiting.md` and
`find-polluter.sh` are left out too, because they belong to build and test.

## The recital

The first response of a debug session states four lines, in these words or close to them:

1. Loop first — one command that goes red on this bug.
2. Find where it fails — debugger, then trace, then probes.
3. Disprove before you believe.
4. Every run goes in the ledger.

When the person says to skip it, skip the recital and keep the steps.

## The board

When the repo has `.agents/handoff/`:

- **Start.** If the session holds a handoff for this bug, use it. If not, file one with
  `handoff new` and claim it. Its title names the symptom.
- **The loop.** When the red command exists, write it in `## Verify` and run `handoff checkpoint`.
- **The ledger.** Each run that rules a hypothesis out becomes one `## Ruled out` line at once:
  `- <hypothesis> — <why it failed> — <the run that showed it>`. Runs that support a hypothesis
  stay in the conversation. Their summary, with the current lead, goes in `## Current state` at
  each checkpoint. This split is the builder's call; it keeps `## Ruled out` append-only and short.
- **Read first.** Before the first hypothesis, read `## Ruled out` and do not test a listed theory
  again without new evidence.
- **Close.** `handoff release --status done --verified-by` names the regression test, and states
  that it failed before the fix commit and passes after. Use `--for-review` when the person should
  look first.
- **No repro.** Release `--status blocked --blocked-on "external — …"` that names what was asked
  for, or `--status open` with `## Current state` saying what is missing.

When the repo has no board, run the same steps. Keep the ledger in the conversation, and say once
that it does not survive compaction.

## Upstream entries

Add one ledger entry for each upstream folder the skill adapts, with `files` naming
`skills/sdlc/debug/SKILL.md` and any adapted file in `scripts/` or `references/`:

| id                                 | repo                   | path                                         |
| ---------------------------------- | ---------------------- | -------------------------------------------- |
| `mattpocock-diagnosing-bugs`       | `mattpocock/skills`    | `skills/engineering/diagnosing-bugs`         |
| `superpowers-systematic-debugging` | `obra/superpowers`     | `skills/systematic-debugging`                |
| `pstack-bug-fix`                   | `cursor/plugins`       | `pstack/skills/poteto-mode/playbooks`        |
| `pstack-fix-root-causes`           | `cursor/plugins`       | `pstack/skills/principle-fix-root-causes`    |
| `pstack-attack-the-premise`        | `cursor/plugins`       | `pstack/skills/principle-attack-the-premise` |
| `9arm-debug-mantra`                | `thananon/9arm-skills` | `skills/engineering/debug-mantra`            |
| `9arm-post-mortem`                 | `thananon/9arm-skills` | `skills/engineering/post-mortem`             |

Pin `commit` to upstream `HEAD` on the build day. The 9arm entries record `licence` as
`none (ideas only)`. The `SKILL.md` ends with one `Source:` line for each entry, 9arm included,
and each line names its entry's commit. The installed `debug-mantra` and `diagnosing-bugs` stay in
the `npx skills` lock as well, so the watch also reports them as installed entries.

The watch compares folder trees (`git/trees/HEAD:PATH`), so a `path` is always a folder.
`pstack-bug-fix` therefore watches the whole `playbooks` folder, and a change to another playbook
reports it as `changed`. That noise is accepted (designer's call).

**This build also changes `x442-audit-skills`**, as the designer's call from the builder check.

The check is `source_lines()` in `upstream.py` of the audit-skills scripts folder.
Today it maps each file to one ledger entry: the last entry that lists it. `SKILL.md` adapts text from four
repos. So the check would always report the lines of the other repos as stale. Change it so a file can
have several entries. A `Source:` line is stale only when its commit matches none of the entries
that list the file. It is unlisted when no entry lists the file. Add the cases to
`test_upstream.py`, and say it in the audit-skills `SKILL.md`. Rejected: splitting the adapted
text into one file per source, because that shapes the skill around the checker and not around
the reader.

## Harness

`harness/debug-workspace/`, in the shape of [docs/harness-structure.md](../../harness-structure.md).
The skill ships no `verify-*.sh`, so the grader checks what an agent produces, as the
`delegate-handoff` grader does. Three cases, the batch cap:

1. **`fixable`** — a small project, a board, and a bug report with a reproducible bug. Pass when all
   four hold. A new test fails on the fixture source and passes on the produced source. No probe
   tag is left. The bug's handoff is archived `done`, and its `verified_by` names that test. The
   test commit comes before the fix commit.
2. **`no-repro`** — the bug needs an environment the fixture does not have. Pass: the source is
   unchanged, and the handoff is open or blocked and names what is missing.
3. **`no-board`** — the `fixable` bug in a project with no board. Pass: the test and the fix as in
   case 1, and no `.agents/handoff/` was created.

The grader is LLM-free and read-only. It is proved on a committed good output and a bad output for
each case. The agent run itself is deferred to step 7.

Designer's calls from the builder check:

- **The bug report is text, not a filed handoff.** The fixture board holds no handoff for the bug,
  so the case tests the "file one" path. The grader finds the bug's handoff as the one doc that is
  on the produced board and not on the fixture board. Zero or several such docs fail the case.
- **A proof output is a patch series, not a nested git history.** A committed fixture cannot hold
  a `.git`. Each good or bad output is the fixture plus ordered patches (for example `1-test.patch`,
  `2-fix.patch`). The grader's self-test copies the fixture into a temporary git root, as the
  `delegate-handoff` grader does, and commits one patch at a time. A real agent run produces the
  git history itself.
- **"Names what is missing" is a structural check.** `no-repro` passes when the handoff is
  `blocked` with a `blocked_on` that starts with `external`, or `open` with a `## Current state`
  that differs from the template. The grader does not judge the meaning of the text.

## Other files the build touches

- `skills/sdlc/README.md`, the new category page, in the shape of `skills/productivity/README.md`.
- The skill index in `AGENTS.md`, `skills/README.md`, and `README.md` where it lists skills.
- An ADR in `docs/adr/`: the debug ledger is the handoff's `## Ruled out` section, and a debug
  session runs under a handoff. Q8 puts this in x442, because it is how x442 implements a phase.
- `CONTEXT.md`: add a term only for a new concept. The likely one is the red-capable loop.

## After it lands

- Hide `debug-mantra` and `diagnosing-bugs` in the owner's user layer of `.agents/skills.json` with
  `x442-setup-skill-routing`, and check that a new session lists `x442-debug` and not those two.
  This is machine-local and is not committed here.
- Record in the bundle that `systematic-debugging` stays visible (the plugin limit).

## Left to the builder

- The exact wording of the body, the shortened list of ways to build a loop, and the red-flag rows.
- What goes in `references/` and what stays in `SKILL.md`, within the 250-line target.
- The fixture project's language and bug. Pick one the CI runners already have (bash or Python).
- Whether the fixture boards need `scripts/sync-fixture-boards.sh` to keep them in step.
- The skill's status in the index. Default `beta`.

## Verify

- `check-skill` tier 0 passes on the new and changed files with no new baseline entry.
- The grader passes the good outputs and fails the bad outputs, for each of the three cases.
- `python3 -I skills/engineering/audit-skills/scripts/audit-skills.py upstream` reports every new
  entry `current`, and lists no unlisted or stale `Source:` line.
- `test_upstream.py` passes, with new cases for a file that several entries list.
- `pnpm run ci` and `pnpm run ci:linux` pass before the merge.
