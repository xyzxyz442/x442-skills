# check-skill tiers 1 and 2 Implementation Plan

**Goal:** Ship the grading library with `check-skill`, prove that every pre-state case can fail, and
add an opt-in A/B script.

**Architecture:** The library moves into the skill folder and the graders import it from there.
`ab-eval.py` stages a temporary plugin, calls `claude plugin eval`, and grades the kept workspaces with
the `grade.py` of the workspace.

**Tech Stack:** Python 3 standard library, bash, `claude plugin eval` 2.1.352.

**Spec:** [the design](../specs/2026-12-24-check-skill-tiers-1-2-design.md)

## Global Constraints

- Standard library only. Run shipped Python as `python3 -I`.
- No LLM session without `--run` and `--max-cost`. At most 3 runs for each case and arm.
- No test calls the real `claude`. A fake one on `PATH` stands in.
- Always pass `--no-publish`.

## Review Focus

- A run that ends on an error: it is graded, and the report names the error.
- A kept workspace that is missing or matches no arm: the script fails and names the run.
- A cost ceiling that stops the suite: the report says `partial`, and the exit code is not 0.
- A plan with a dirty `evals.json`: `--run` refuses before it starts a session.
- A repo path with a space: the scaffold still copies the case.

## Task 1: Move the library

**Files:** move four modules from `harness/lib/` to `skills/engineering/check-skill/scripts/harness/`.
Modify 21 `harness/*/grade.py`, `scripts/ci.sh`, `.gitignore`, `.github/workflows/harness.yml` and docs.

- [ ] Move with `git mv`, change the `sys.path` line of each grader, add `--root` to `run-evals.py`.
- [ ] Verify: the three `--selftest` runs pass, and `run-evals.py` reports the same total as `main`.

## Task 2: Able to fail

**Files:** `run-evals.py`, new `test_run_evals.py`, `harness/setup-handoff-workspace/{grade.py,evals/evals.json}`.

- [ ] Test first: a pre-state case that passes untouched makes `run-evals.py` exit 1 and names the case.
      A pre-state case that fails makes it exit 0. A grader that crashes is a problem.
- [ ] Verify on the real tree: it is red on `fresh`, `legacy-config` and `custom-location`.
- [ ] Relabel the four cases `behavioral`. Make the hook check of `layout-migration` count each
      `--kind` once, with no fixed number. Verify: green.

## Task 3: `ab-eval.py`

**Files:** new `ab-eval.py` and `test_ab_eval.py`, `aggregate.py` (a `workspace` argument),
`harness/review-handoff-workspace/evals/evals.json` (the `ab` key), `scripts/ci.sh`.

- [ ] Test first with a fake `claude`. Cover the plan, the refusals, the staged plugin and the flags.
      Cover the grading of both arms, the shared-check delta, and each line of Review Focus.
- [ ] Verify: the tests pass, and the plan for `review-handoff-workspace` says 6 sessions.

## Task 4: Docs and gate

**Files:** `check-skill/SKILL.md`, `harness/README.md`, `docs/harness-structure.md`, `CONTEXT.md`,
`skills/README.md`, ADR 0046.

- [ ] Verify: `check-skill --all`, `pnpm run ci` and `pnpm run ci:linux` pass.

## Task 5: Setup proof

- [ ] One session: case `defect`, one arm, one run. Verify: `grade.py` grades the kept workspace.
- [ ] Record the result, then ask the person about the pilot.
