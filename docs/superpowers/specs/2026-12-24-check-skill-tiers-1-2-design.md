# check-skill tiers 1 and 2 — design

Status: approved on 2026-12-24. Handoff: `sdlc-check-skill-tiers-1-2-handoff`.

## Intent

Tier 0 lints a skill. It cannot say if a skill works. Tier 1 proves that the graders of a skill repo
work, with no LLM. Tier 2 measures what a skill changes in the work of an agent. The first subject is
`x442-review-handoff`. The team port needs this evidence.

## Goals

- The grading library ships with `check-skill`, so a repo that has the skill has the library.
- CI fails when a case that must fail before the skill runs passes instead.
- One script plans, runs and grades an A/B, and it starts no LLM session by default.

## Non-goals

- Trigger tests, pressure tests and LLM judges.
- A copy of the check in a repo that does not have the skill. The tier 0 spec planned that copy for
  tier 1. A repo that ports the skill already has the scripts, so nobody needs the copy yet.
- Tier 2 on a tool other than Claude Code. The script says that it is not available there.

## Approaches

1. **`claude plugin eval` runs, `grade.py` grades (picked).** The command gives each run a temporary
   home with a working sign-in, a no-skill arm and a cost ceiling. Its own graders read one named file
   and cannot compare trees, so `grade.py` grades a copy of the workspace.
2. **An own runner over `claude -p`.** It needs its own isolation. A scratch `HOME` stops at "Not
   logged in", and the real `HOME` loads the skills and memory of the person.
3. **Only the built-in graders.** They can match text in an edited handoff. They cannot compare the code
   with the author's change, and each check would exist two times.

## Tier 1

- `harness/lib/{grade_common,aggregate,reorg,run-evals}.py` move to
  `skills/engineering/check-skill/scripts/harness/`. `fake-tracker.sh` and `approval-fixtures/` stay,
  because only selftests use them.
- `run-evals.py` takes `--root DIR`. It defaults to the git top level.
- **Able to fail.** `run-evals.py` also grades each `pre-state` case untouched. The case must fail at
  least one expectation. A pass is a problem: the label or the grader is wrong.
- Four cases in `setup-handoff-workspace` run the installer themselves, so they are `behavioral`:
  `fresh`, `legacy-config`, `custom-location` and `layout-migration`. The last one holds a stale
  check that the wrong label hid.

## Tier 2

`ab-eval.py WORKSPACE` prints a plan and stops. `--run --max-cost USD` starts the sessions.

- **The plan** names the cases, the arms, the runs, the number of sessions and an estimate. The USD
  figure is a list-price measure of token usage. On a subscription it counts against the plan limits.
- **Preregistration** is the `ab` key of `evals.json`. It holds the model, the bars, the decisions and
  the stop rules. `--run` refuses when the key is absent or when `evals.json` has uncommitted changes.
- **Limits.** The default is 1 run for each case and arm. More than 3 is refused.
- **Staging.** The script builds a temporary plugin from the skill and the skills that its `SKILL.md`
  links to. A case starts from the `prepare(case)` of the grader, or else from its fixture. The `ab.copy` map
  places extra files in the workspace, such as the handoff CLI, and hides them from git.
- **Blind prompts.** A prompt that holds `eval`, `judge`, `grader` or `rubric` is refused.
- **Session count.** The `Agent` tool is off, so one run is one session.
- **Nothing is published.** The script always passes `--no-publish`.
- **Fair comparison.** `ab.skill_only` lists the expectations that only a reader of the skill can meet,
  such as an exact verdict line. The report gives the pass rate on all checks and on the shared
  checks. The delta bar applies to the shared checks.
- **Results** go to `iterations/iteration-N/` in the shape that `aggregate.py` reads.

The plugin of the no-skill arm holds no skill, so the delta covers the skill and the skills it links to. A run
does not load the `AGENTS.md` of the fixture on its own. This is the same in both arms.

## Change on 2026-12-24 — a hook copies the workspace out

The first test session showed that `claude plugin eval` 2.1.352 moves a kept workspace to a folder with
no permissions. This is a safeguard, because an agent may have written anything there. The script does
not open that folder. A Stop hook in the staged plugin copies the workspace and the transcript out
before the seal. Both arms have the same hook. The git config and the git hooks of the session are not
copied to the graded tree. The owner picked this over opening the seal and over the built-in graders.

Each arm is one `claude plugin eval` call. The no-skill arm gets a plugin that holds only the hook, so
a workspace always belongs to a known arm.

## Gates

The person approves each stage by its session count. The setup proof is 1 session and is approved. The
pilot is 6 sessions. The step to 3 runs for each arm is 12 more. When the kept workspace cannot be
graded, the work stops and the person picks the alternative.

## Change on 2026-12-25 — the review findings

- The graded copy takes only the commits, the index and the refs from the `.git` of the session. A
  linked or missing `.git` is a problem of that run, and the result file is still written.
- A problem, a spent ceiling, or a first arm in which no session opened the skill ends the run.
- The prompts of `review-handoff-workspace` tell both arms to write the result in `## Current state`.
  Before that, the shared checks measured if the agent edited the handoff at all.
