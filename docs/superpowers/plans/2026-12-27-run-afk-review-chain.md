# Run AFK review and chain Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An AFK run reviews each build in a cold session and gives it one fix round. It merges each PASS into its own run branch, so a dependent handoff can start.

**Architecture:** `run.py` keeps the loop over the handoffs. One method starts every kind of session. A new module `review.py` owns the verdict and the prompts of the review and fix sessions. A new module `chain.py` owns the run branch. Only the runner merges.

**Tech Stack:** Python 3 standard library, bash 3.2 for the git hook, the handoff CLI, Claude Code 2.1.259 or later.

**Spec:** [2026-12-25-run-afk-design.md](../specs/2026-12-25-run-afk-design.md), sections "One run", "Sessions", "Branches", "The judge rule" and "The report and the return".

The retro loop and the `x442-run-rsi` alias are slice 3.

## Rulings on the spec

The spec leaves these open, or the code of slice 1 changed the facts. The owner approves them with this plan.

1. **The merge needs no second `verify`.** Sessions run one at a time, and each work branch starts from the tip of the run branch. So the merged tree is always the tree that `verify` already checked. The runner proves it: the work branch must descend from the tip. If it does not, the handoff is ISSUES and is not merged. In trial 2, one `verify` took 95 minutes. A second one costs that time again and proves nothing new. A merge conflict is then not possible, so the plan builds no detached worktree.
2. **Every work branch stands on the PASS work before it.** This holds for handoffs that do not depend on each other too. This is the spec's rule. The spec's return flow does not fit it. A merge of an accepted branch also brings the rejected work below it. So the return copies the commits of each accepted branch, `BASE..BRANCH`, onto a new branch. The report shows each `BASE`.
3. **A red `verify` goes to the fix session without a review first.** The review would report what the exit code already says. The maximum of four sessions for a handoff stays.
4. **The state line is `AFK review verdict — ship — DATE`**, not `Review verdict — …`. The attended `x442-review-handoff` skips a doc that starts with its own ship line. The owner's review must not be skipped.
5. **A review that the run could not finish is a GAP**, also when `verify` is green. The branch stays.
6. **The run branch is made at the first merge.** A run with no PASS leaves no empty branch.

## Global Constraints

- Python standard library only. Each script and test runs as `python3 -I FILE`. A script adds its own folder to `sys.path` and sets `sys.dont_write_bytecode = True`.
- The hook is bash and must pass on bash 3.2.
- No test starts a real `claude`. Tests use `testdata/fake-claude`.
- Never `rm -r`, `shutil.rmtree`, `git reset --hard` or a force push. Worktrees and branches stay after a run.
- The runner never pushes the target repository. It never moves a protected branch or the checkout.
- Only a PASS is merged, and only by the runner, and only into the run branch.
- No `HANDOFF_*` variable reaches `setup`, a session or `verify`. A failed test never prints a value from the environment.
- No value is guessed in the plan output. An unmeasured number prints as `unknown`.
- The report holds no worker text that the board has not scanned. The findings of a review go to the board doc only, through `checkpoint`.
- Sessions for each handoff: at most `2 + 2 × fixRounds`. Sub-agents for a review: at most 2.
- Writing rules: at most 25 words in a sentence, 20 in an ordered-list step, no emoji, no real project names.
- Commits: `type(scope): subject`, lowercase imperative, with the attribution trailer.

## Review Focus

1. The week limit is per model. The build runs on one model and the review on another, so a rise must compare the same rows. (Task 1)
2. The runner waits hours for a reset between the build and the review. The lease must stay alive in that wait. (Task 1)
3. The reviewer runs a test that writes a file, or it "fixes" the code. The verdict must not count for a changed tree. (Task 3)
4. The fix session makes no commit, or it edits a grader to turn the check green. The word is never PASS. (Task 3)
5. The owner commits in the checkout, or moves the run branch, while the run goes on. The run never overwrites it. (Task 4)

## File structure

All paths are under `skills/sdlc/run-afk/`.

| File                                                        | Change                                                             |
| ----------------------------------------------------------- | ------------------------------------------------------------------ |
| `scripts/review.py`, `scripts/test_review.py`               | New: the verdict schema, its parser, its text, and the two prompts |
| `scripts/chain.py`, `scripts/test_chain.py`                 | New: the run branch: tip, check, merge                             |
| `scripts/session.py`, `sessionsettings.py`, `guard.py`      | A schema, more deny rules, and a guard that allows no branch       |
| `scripts/run.py`                                            | One session method, the review loop, the merge                     |
| `scripts/plan.py`, `scripts/report.py`                      | Session count, waits, verdict, run branch, branch bases            |
| `SKILL.md`, `references/*.md`, `harness/run-afk-workspace/` | The return flow, the words, new proofs                             |
| `docs/adr/`, `CONTEXT.md`, `README.md`, `skills/README.md`  | The merge rule and the terms                                       |

---

### Task 1: One method for every kind of session

**Files:**

- Modify: `scripts/session.py`, `scripts/sessionsettings.py`, `scripts/guard.py`, `scripts/run.py`
- Test: `scripts/test_session.py`, `scripts/test_guard.py`, `scripts/test_run_afk.py`

**Interfaces:**

- Produces:
  - `session.Spec` gets `schema: dict | None = None`. `argv` adds `--json-schema JSON` when it is set.
  - `session.Result` gets `data: dict | None = None`: the `structured_output` of the last `result` event that holds an object, and None when that event has `is_error`.
  - `sessionsettings.write_settings(dest: Path, cfg: Config, *, agents: int | None = None, read_only: bool = False) -> Path`. `agents` replaces the cap of the config. `read_only` adds `Edit`, `Write` and `NotebookEdit` to the deny rules.
  - `guard.install(dest: Path, repo: Path, branch: str | None) -> dict[str, str]`. None lets the session move no branch and no tag. An empty string still raises `GuardError`.
  - `Run.start(self, rec: Rec, role: str, name: str, prompt: str, *, schema: dict | None = None, agents: int | None = None, read_only: bool = False) -> session.Result`. `role` is `build`, `review` or `fix`. `name` is the folder of the session in the run folder, such as `ID-review-1`. It holds what `build` does now from the guard to the `session` event.
  - `Run.model_of(role: str) -> Model`: `fix` uses the `build` model.
  - `Run.await_go(self, role: str, id_: str | None = None)`. With an id it keeps the lease alive in a wait. It also stops on a stop request.
  - `Run.week_start: dict[str, float | None]`, by model name, filled for every model of the run at the first reading.

Each session gets its own folder, so its hooks, its log and its sub-agent count are its own. A `RunStop` inside a handoff sets `rec.end = "limit"` and halts the run with its own reason. `_END` gets `"limit": "the run reached a limit before the next session"`.

- [ ] **Step 1: Write the failing tests**
  - `test_schema_is_one_argument_and_is_absent_without_one`
  - `test_data_is_the_structured_output_of_the_last_result`, and `test_data_is_none_on_an_error_result`
  - `test_a_read_only_session_denies_the_edit_tools`: the settings file denies `Edit`, `Write` and `NotebookEdit`, and still denies `git push`.
  - `test_a_guard_with_no_branch_refuses_every_commit`: with `install(dest, repo, None)`, a commit on a branch and a new tag both fail. The test must fail when the hook is removed.
  - `test_the_week_rise_compares_rows_of_one_model`: the `Opus` week row starts at 50 % and the `Sonnet` row at 10 %. With `maxRunPercent` 15 and no rise, the review starts.
  - `test_a_wait_inside_a_handoff_keeps_the_lease`: the board gets a `touch` in the wait.
- [ ] **Step 2: Run them** — `python3 -I test_session.py`, `test_guard.py`, `test_run_afk.py`. Expected: the new tests fail, all others pass.
- [ ] **Step 3: Implement the interfaces above.** Move the code of `Run.build` into `Run.start` and change nothing else in the flow. The build is then the only caller.
- [ ] **Step 4: Run the three files again.** Expected: OK.
- [ ] **Step 5: Commit** — `refactor(feature): start every afk session through one method`

---

### Task 2: The verdict and the two prompts

**Files:**

- Create: `scripts/review.py`
- Test: `scripts/test_review.py`
- Modify: `scripts/ci.sh` (one `step "run-afk test_review.py"` line beside the others)

**Interfaces:**

- Produces:
  - `SCHEMA: dict`, JSON Schema draft-07, with no `$schema` key.
  - `Finding(axis: str, where: str, what: str, command: str, output: str, change: str)`, frozen. `axis` is `necessity`, `spec` or `standards`.
  - `Verdict(word: str, reason: str, findings: tuple[Finding, ...], questions: tuple[str, ...], checked: tuple[str, ...])`, frozen. `word` is `ship`, `fix`, `rework` or `reject`.
  - `read(data: dict | None) -> Verdict | None`
  - `state_text(v: Verdict, day: str) -> str`
  - `review_prompt(run: str, repo: Path, id_: str, brief: Path, result: Path, branch: str, base: str) -> str`
  - `fix_prompt(run: str, repo: Path, id_: str, brief: Path, result: Path, branch: str, base: str, findings: Path, agents: int) -> str`

`read` returns None for a value that is no usable verdict. These are: no object, an unknown word, an empty reason, `fix` with no finding, and a finding with an empty `where`, `what` or `command`. A `ship` with a finding is not usable, because it contradicts itself.

`state_text` starts with `AFK review verdict — WORD — DAY — REASON`. Then it has one line for each finding, `N. [AXIS] WHERE — WHAT — proof: COMMAND — change: CHANGE`, then the questions, then `checked`. The output of a command stays out of the board. It goes only to the findings file of the fix session.

The review prompt says, in this order:

- The run line of slice 1, "Nobody is at the keyboard, so nobody can answer a question."
- Follow `x442-review-handoff`, steps 1 to 9. The spec is `brief`. The range is `base..branch`. The author's claims are in `result`, and they are not evidence.
- Do not touch the board, do not claim, do not release: the runner writes the verdict.
- Change no file and make no commit. A session that changes the tree loses its verdict.
- The yes to the run covers two sub-agents for a big diff. This session is cold.
- A finding needs a command that you ran twice. Without one it is a question.
- Return the verdict through the schema.

The fix prompt names the findings file, and says to fix only the proven findings. It says to write a failing test first where one fits, to commit, and to bring `result` up to date. A finding that the session disputes becomes an open call. It repeats the no-push and no-grader rules of the build.

- [ ] **Step 1: Write the failing tests**
  - `test_each_word_reads_back`
  - `test_an_unusable_verdict_is_none`: one subtest for each case above.
  - `test_the_state_text_starts_with_the_afk_line_and_holds_no_command_output`
  - `test_the_review_prompt_names_no_board_command`
  - `test_both_prompts_name_the_paths_the_range_and_the_no_push_rule`
  - `test_the_schema_accepts_what_read_accepts`: the required keys of `SCHEMA` are the fields of `Verdict` and `Finding`.
- [ ] **Step 2: Run** — `python3 -I test_review.py`. Expected: FAIL, no module `review`.
- [ ] **Step 3: Implement `review.py`.**
- [ ] **Step 4: Run again.** Expected: OK.
- [ ] **Step 5: Commit** — `feat(feature): add the verdict and the prompts of an afk review`

---

### Task 3: The review and the fix round

**Files:**

- Modify: `scripts/run.py`, `scripts/report.py`
- Test: `scripts/test_run_afk.py`, `scripts/test_report.py`

**Interfaces:**

- Consumes: `Run.start`, `Run.await_go`, `review.*`
- Produces:
  - `Rec` gets `verdict: review.Verdict | None = None` and `rounds: int = 0`.
  - `report.Outcome` gets `verdict: str | None`, the word of the last review.
  - The `outcome` event gets `verdict` and `findings` (a count). The `session` event has the role `build`, `review` or `fix`.
  - The ledger gets `{"kind": "verify", "id", "exit", "minutes"}` for each `verify`.

The flow for one handoff, after the build session and its `inspect`:

```text
for round in 0 .. fixRounds:
    stop when the session did not end "ok", made no commit, left no result, or says blocked
    if verify is green:
        review; stop on no verdict, ship, rework or reject
    stop when round == fixRounds
    fix session, with the findings, or with the end of verify.log when verify is red
    inspect again: commits, judges, result, unsaved files, verify
```

The word table, first match wins. New rows are marked.

| Order | Condition                                                                 | Word    |
| ----- | ------------------------------------------------------------------------- | ------- |
| 1     | A dependency is not met, or the worker says `blocked`                     | BLOCKED |
| 2     | A session ended badly, no commit, or no result                            | GAP     |
| 3     | `verify` is red                                                           | ISSUES  |
| 4     | **new** No usable verdict                                                 | GAP     |
| 5     | **new** `rework` or `reject`                                              | BLOCKED |
| 6     | **new** `fix` after the last round                                        | ISSUES  |
| 7     | Open calls, `partial`, a box without evidence, a judge or an unsaved file | ISSUES  |
| 8     | The rest: `verify` is green and the review says `ship`                    | PASS    |

`inspect` runs once for each session that may commit, so it sets `rec.touched` anew each time and never adds to old entries. The change list always starts at `rec.base`, so an edit of a judge in either session counts.

The review is void when `HEAD`, the branch or the unsaved files differ before and after it. Then the verdict is None, and the reason is `the review changed the worktree`.

The state text holds the line of slice 1 first, then `review.state_text`. `No AFK review yet` goes away. When the board refuses the findings, the neutral text holds the verdict word only.

- [ ] **Step 1: Give the test helper `turns` a `ship` review after each build,** so the tests of slice 1 keep their meaning. Add `verdict_line(word, findings=0)` beside `result_line`.
- [ ] **Step 2: Write the failing tests**
  - `test_a_ship_review_is_pass`: two sessions, roles `build` and `review`. The review argv holds `--json-schema` and the review model.
  - `test_a_fix_verdict_gets_one_fix_round`: `fix`, then a fix commit, then `ship`. The word is PASS, with 4 sessions and 2 `verify` events.
  - `test_a_second_fix_verdict_is_issues`: the state on the board holds the findings of the second review.
  - `test_a_red_verify_goes_to_the_fix_session_first`: roles `build`, `fix`, `review`. The findings file holds the end of `verify.log`.
  - `test_rework_and_reject_are_blocked`
  - `test_no_usable_verdict_is_gap`: no `structured_output`, an error end, and a `fix` with no finding.
  - `test_a_review_that_changes_the_tree_is_void`: once with a commit, once with a new file.
  - `test_a_grader_edited_in_the_fix_session_is_issues`
  - `test_a_limit_before_the_review_is_a_gap_and_hands_back`: the lease is free, the branch stays, and the run stops.
  - `test_zero_fix_rounds_reviews_and_never_fixes`
  - `test_a_credential_in_a_finding_never_reaches_the_board`, with the real CLI, in the class `Credentials`.
  - In `test_report.py`: one test for each new row of the word table.
- [ ] **Step 3: Run them.** Expected: the new tests fail.
- [ ] **Step 4: Implement the loop and the rows.** The review gets `min(2, agentsPerSession)` sub-agents.
- [ ] **Step 5: Run every `test_*.py` of the skill.** Expected: OK.
- [ ] **Step 6: Commit** — `feat(feature): review each afk build and give it one fix round`

---

### Task 4: The run branch

**Files:**

- Create: `scripts/chain.py`
- Test: `scripts/test_chain.py`, `scripts/test_run_afk.py`
- Modify: `scripts/run.py`, `scripts/plan.py`, `scripts/report.py`, `scripts/ci.sh`

**Interfaces:**

- Produces:
  - `chain.Chain(repo: Path, branch: str, start: str)`, with `tip: str`, which is `start` until the first merge, and `merged: list[str]`.
  - `Chain.why_not(work: str) -> str | None`: a reason when `work` does not descend from `tip`, or when the run branch is not where the runner left it.
  - `Chain.merge(work: str, id_: str) -> str`: the new commit. It raises `chain.ChainMoved` when the run branch moved.
  - `chain.refusal(repo: Path, branch: str, patterns: Iterable[str]) -> str | None`: the branch matches a protected pattern, or it exists.
  - `plan.dependency_block(bd, doc, merged: Collection[str] = ()) -> str | None`
  - `Plan.waits: dict[str, str]`: a handoff that waits for an earlier one of the same run.

`merge` makes one commit with `git commit-tree TREE -p TIP -p WORK`, where TREE is the tree of the work branch. Then it runs `git update-ref refs/heads/BRANCH NEW OLD`. OLD is the tip, or 40 zeros at the first merge, so git refuses the update when anything else moved the branch. It needs no worktree, and it never touches the checkout. The subject is `chore(other): merge ID`.

`start` is the `HEAD` of the checkout, read once at the start of the run. A work branch starts from `chain.tip`.

The end of a handoff keeps this order: the word, the import, the state, the merge, the hand back. `why_not` runs before the word, and a reason makes the handoff ISSUES. So the merge comes last, after the board accepted every text. `ChainMoved` makes the handoff ISSUES, stops the run, and overwrites nothing.

A dependency is met when the board says `done`, or when its id is in `chain.merged`. At plan time, a dependency on an earlier handoff of the same run prints `starts only when ID passes`, not BLOCKED.

- [ ] **Step 1: Write the failing tests for `chain.py`, on real git**
  - `test_the_first_merge_makes_the_branch_and_leaves_the_checkout_alone`
  - `test_the_merge_has_two_parents_and_the_tree_of_the_work_branch`
  - `test_a_work_branch_that_left_the_tip_is_refused`
  - `test_a_run_branch_that_the_owner_moved_is_never_overwritten`
  - `test_a_protected_or_existing_run_branch_is_refused`
- [ ] **Step 2: Write the failing tests for the run**
  - `test_a_dependent_starts_from_the_run_branch`: B depends on A, and both PASS. The worktree of B holds the file of A. The run branch holds both, and `main` did not move.
  - `test_a_dependent_of_an_issues_handoff_is_blocked` stays, and its reason names the handoff.
  - `test_an_independent_handoff_goes_on_after_an_issues_one`: it starts from the tip without the ISSUES work.
  - `test_issues_work_is_never_merged`: once with an edited grader, once with an open call.
  - `test_a_run_with_no_pass_makes_no_run_branch`
  - `test_the_owner_commits_in_the_checkout_and_the_chain_goes_on`: the commit is on a branch that is not protected.
  - `test_a_run_branch_that_matches_a_protected_pattern_is_refused_at_plan_time`: with the recorded default branch of the remote too.
  - `test_the_real_board_exports_a_dependent_of_open_work`, with the real CLI.
- [ ] **Step 3: Run them.** Expected: the new tests fail.
- [ ] **Step 4: Implement `chain.py`, then use it in `run.py` and `plan.py`.**
- [ ] **Step 5: Change the plan output.** It prints `Sessions: at most N`, with N = handoffs × (2 + 2 × `fixRounds`), and the three roles with their models. It prints the run branch, the start commit, and `verify runs at most 1 + fixRounds times for each handoff`. It prints the medians of each role and of `verify`, or `unknown`.
- [ ] **Step 6: Change the report.** It prints `Run branch: NAME (N merged)`, or `Run branch: none, no handoff passed`. The note of a PASS is `merged into the run branch`. A new section `### Branches` holds one line for each handoff with commits: `- ID — BRANCH — BASE — merged` or `not merged`. BASE has 12 characters.
- [ ] **Step 7: Run every `test_*.py` of the skill.** Expected: OK.
- [ ] **Step 8: Commit** — `feat(feature): merge afk work that passes into a run branch`

---

### Task 5: The return flow, the docs and the harness

**Files:**

- Modify: `SKILL.md`, `references/config.md`, `references/refusals.md`, `references/report.md`, `CONTEXT.md`, `README.md`, `skills/README.md`, the spec
- Create: the next free ADR, "An unattended run merges only into its own run branch". It amends ADR 0047 and holds rulings 1 and 2.
- Modify: `harness/run-afk-workspace/grade.py`, `evals/evals.json`, the fixtures

Step 3 of the skill, "Return", becomes:

1. Read the report. Take the open calls and each BLOCKED handoff first.
2. Review each handoff with `x442-review-handoff`. The AFK verdict is input, and the owner decides.
3. **All merged work is accepted:** merge the run branch, after the merge gate of the repository.
4. **Some is rejected:** make a new branch from the start commit. For each accepted handoff, in the order of the report, run `git cherry-pick BASE..BRANCH`. Leave out each dependent of a rejected handoff. Then run the merge gate and merge that branch.
5. Close each accepted handoff with evidence. Hand a rejected one back with its findings.

The rule "A run never merges" becomes "A run merges only into its own run branch, never into a protected one". The frontmatter description says `Never starts a run, merges into your branches or closes work`. "What this slice does not do" keeps the retro and the close.

- [ ] **Step 1: Add the harness checks and their bad runs first.** The fixture gets a dependent of the passing handoff. The new checks are four. The dependent holds the work below it. The run branch holds only PASS work. Each PASS has a `ship` verdict. `main` did not move. Each check gets one bad run that fails exactly on it. A check of the skill text runs both return commands on the finished world.
- [ ] **Step 2: Run** `python3 -I skills/engineering/check-skill/scripts/harness/run-evals.py` for `harness/run-afk-workspace`. Expected: the check of the skill text fails.
- [ ] **Step 3: Write the docs and the ADR.** Amend the spec at "Branches", "One run" step 7 and "The report and the return" with rulings 1 to 6.
- [ ] **Step 4: Run the harness again and** `scripts/ci.sh check-skill`. Expected: every proof passes, and 0 files fail.
- [ ] **Step 5: Commit** — `feat(docs): document the afk review, the run branch and the return`

---

### Task 6: Proof

- [ ] **Step 1: One live probe of the review session** (needs the owner's yes). One cheap session with `--json-schema`, one background sub-agent and the read-only settings, in a scratch repository. It must return `structured_output`, and its `Edit` call must be denied. No unit test can prove this, because the fake `claude` prints what we expect.
- [ ] **Step 2: One cold review of the whole branch** by one `sonnet-high` sub-agent, then the fixes, then one second look at the fixes.
- [ ] **Step 3: The merge gate.** `pnpm run ci` and `pnpm run ci:linux`, after a merge of the current `main`. Run the full `verify` with the guard on, as slice 1 did.
- [ ] **Step 4: The supervised chain.** Build a scratch repository and a scratch board with two small handoffs, B on A. `verify` there takes seconds. The owner types the command. Pass: two PASS words, a run branch with both, an unmoved `main`, and a report that names each base.
- [ ] **Step 5: Hand back** with `release --for-review`. The owner decides the merge into `main`.

## Verification against the handoff

| Box       | Proof                                                                                |
| --------- | ------------------------------------------------------------------------------------ |
| review    | Task 3, `test_a_fix_verdict_gets_one_fix_round`                                      |
| chain     | Task 4, `test_a_dependent_starts_from_the_run_branch`                                |
| protected | Task 4, `test_a_run_branch_that_matches_a_protected_pattern_is_refused_at_plan_time` |
| judge     | Task 4, `test_issues_work_is_never_merged`                                           |
| live      | Task 6, step 4                                                                       |
