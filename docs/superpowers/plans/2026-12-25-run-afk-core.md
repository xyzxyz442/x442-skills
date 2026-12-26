# Run AFK core Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `run-afk.py run ID...` builds approved handoffs unattended, one fresh `claude -p` session each, and leaves a report on the board.

**Architecture:** A Python runner works from the main checkout and is the only writer to the board. Small modules own config, usage, the git guard, one session, the board and the report. Each session gets a brief, its own worktree and branch, and returns a result file.

**Tech Stack:** Python 3 standard library, bash 3.2 for the git hook, the handoff CLI, Claude Code 2.1.259 or later.

**Spec:** [2026-12-25-run-afk-design.md](../specs/2026-12-25-run-afk-design.md)

This plan covers slice 1 of the spec. The review session, the run branch and merges are slice 2. The retro loop and the `x442-run-rsi` alias are slice 3.

## Global Constraints

- Python standard library only. Each script and test runs as `python3 -I FILE`. A script adds its own folder to `sys.path` and sets `sys.dont_write_bytecode = True`, as `audit-skills.py` does.
- The hook is bash and must pass on bash 3.2.
- No test starts a real `claude`. Tests use `testdata/fake-claude`.
- Never `rm -r`, `shutil.rmtree`, `git reset --hard` or a force push. Worktrees and branches stay after a run.
- The runner never pushes the target repository and never merges.
- No value is guessed in the plan output. An unmeasured number prints as `unknown`.
- Never print a credential value. Session logs stay under `~/.agents/afk/runs/RUN/`, folder mode 700.
- The defaults are the values of the JSON block in Task 1, exactly.
- Protected patterns: `main`, `master`, `develop`, `release/*`, plus the default branch of the remote.
- Writing rules: at most 25 words in a sentence, 20 in an ordered-list step, no emoji, no real project names.
- Commits: `type(scope): subject`, lowercase imperative.

## Review Focus

1. The owner works in another worktree during the run and commits on a feature branch. The run goes on, and its report does not blame that branch. (Task 3)
2. The usage report has a new meter kind or a null percent. A new weekly kind counts, and a null percent stops the run. (Task 2)
3. The worker says `done` but made no commit, or left its brief copy out. The word is GAP, never PASS. (Task 6)
4. The Mac sleeps or the network drops in a session. The time limit uses the wall clock, and the report still gets written. (Tasks 4 and 6)
5. A handoff id, title or worker text holds a pipe, a line break or a colon. The report table and the board note stay readable. (Task 6)

## Before Task 1 — the live probe

Done on 2026-12-25, with the owner's approval. Every check passed. The answers are in the spec, under
"Verification".

## File structure

All paths below are under `skills/sdlc/run-afk/`.

| File                                         | Owns                                                   |
| -------------------------------------------- | ------------------------------------------------------ |
| `SKILL.md`                                   | Prepare, start and return, for the agent and the owner |
| `references/`                                | The config table, the words and the report layout      |
| `scripts/run-afk.py`                         | The CLI and its commands                               |
| `scripts/plan.py`                            | The preflight checks and the plan that they make       |
| `scripts/run.py`                             | The loop, and the end of each handoff                  |
| `scripts/common.py`                          | The errors, the clock and the output line              |
| `scripts/lock.py`                            | The lock of a repository and the stop request          |
| `scripts/procs.py`                           | The git calls, the shell commands and the signals      |
| `scripts/afkconfig.py`                       | The `afk.json` cascade                                 |
| `scripts/usage.py`                           | The limits: read, decide                               |
| `scripts/guard.py`, `scripts/guard-hook.sh`  | The git guard and the protected snapshot               |
| `scripts/session.py`, `scripts/agent-cap.py` | One `claude -p` session and its sub-agent cap          |
| `scripts/sessionsettings.py`                 | The settings file of a session and its count file      |
| `scripts/board.py`                           | Every read and write of the board                      |
| `scripts/report.py`                          | The ledger, the words and the report text              |
| `scripts/testdata/fake-claude`               | A scripted `claude` for the tests                      |
| `scripts/test_*.py`                          | One test file for each module                          |

---

### Task 1: The config cascade

**Files:**

- Create: `skills/sdlc/run-afk/scripts/afkconfig.py`
- Test: `skills/sdlc/run-afk/scripts/test_afkconfig.py`
- Modify: `scripts/ci.sh` (add `step "run-afk test_afkconfig.py" skills/sdlc/run-afk/scripts python3 -I test_afkconfig.py || rc=1` beside the `audit-skills` lines; Tasks 2 to 6 add their own line the same way)

**Interfaces:**

- Produces:
  - `class ConfigError(Exception)`
  - `Model(name: str, effort: str)`, a frozen dataclass
  - `Config`, a frozen dataclass: `session_stop: int`, `session_on_reach: str`, `weekly_stop: int`, `weekly_max_run: int`, `hard_stop: int`, `usd_per_session: float`, `usd_per_run: float | None`, `agents_per_session: int`, `handoffs: int`, `fix_rounds: int`, `minutes_per_session: int`, `hours: float`, `models: dict[str, Model]`, `run_branch: str`, `protected: tuple[str, ...]`, `judges: tuple[str, ...]`, `frozen: tuple[str, ...]`, `setup: str | None`, `verify: str | None`, `sources: tuple[str, ...]`
  - `load(scope: Path, home: Path) -> Config`

The file is `.agents/afk.json`:

```json
{
  "version": 1,
  "limits": {
    "session": { "stopAtPercent": 80, "onReach": "wait" },
    "weekly": { "stopAtPercent": 60, "maxRunPercent": 15 },
    "hardStopPercent": 95,
    "usdPerSession": 10,
    "usdPerRun": null,
    "agentsPerSession": 20,
    "handoffs": 3,
    "fixRounds": 1,
    "minutesPerSession": 180,
    "hours": 10
  },
  "branches": { "run": "wip/afk-{run}", "protected": ["main", "master", "develop", "release/*"] },
  "models": {
    "build": { "model": "claude-sonnet-5-5", "effort": "high" },
    "review": { "model": "claude-opus-5-6", "effort": "high" },
    "retro": { "model": "claude-opus-5-6", "effort": "high" }
  },
  "judges": ["harness/**/grade*.py", "harness/**/evals/**", "**/verify-*.sh"],
  "frozen": ["skills/sdlc/run-afk/**", "**/afk.json", ".claude/**", ".husky/**"],
  "setup": null,
  "verify": null
}
```

Layers are the ancestors of `scope`, root to leaf, with `home` always included, as in `.agents/bin/resolve-backends.py`. The home layer replaces a default. Each nearer layer only tightens: a number takes the lower value, `onReach` takes `stop` over `wait`, and the three lists take the union. `models` and `branches.run` from a layer inside a git work tree raise `ConfigError`. `setup` and `verify` take the nearest value.

- [ ] **Step 1: Write the failing tests**

  - `test_defaults_match_the_spec`: no file, then every default above, and `verify is None`.
  - `test_home_layer_can_raise_a_default`: home sets `handoffs` 5, then 5.
  - `test_home_layer_replaces_protected`: home sets `["trunk"]`, then `("trunk",)`.
  - `test_repo_layer_only_lowers`: home 5 and repo 9 give 5; home 5 and repo 2 give 2.
  - `test_repo_layer_adds_protected`: repo adds `hotfix/*`, then the defaults and `hotfix/*`.
  - `test_repo_stop_beats_wait`.
  - `test_repo_layer_cannot_set_models`: raises `ConfigError` that names the file.
  - `test_bad_values_are_refused`: subtests for a percent of 0, 96 and `true`, a negative number, an unknown key, `version` 2, and text that is not JSON.
  - `test_run_branch_must_not_be_protected`: `branches.run` as `release/{run}` raises `ConfigError`.

- [ ] **Step 2: Run them and see them fail**

  Run: `python3 -I skills/sdlc/run-afk/scripts/test_afkconfig.py`. Expected: `ModuleNotFoundError: No module named 'afkconfig'`.

- [ ] **Step 3: Implement `load`**

  A percent is an integer from 1 to 95. `bool` is not a number here. An unknown key is an error, so a typo cannot loosen a limit in silence.

- [ ] **Step 4: Run the tests.** Expected: `OK`.
- [ ] **Step 5: Commit** as `feat(feature): add the afk config cascade`.

### Task 2: The limits

**Files:**

- Create: `skills/sdlc/run-afk/scripts/usage.py`, `scripts/testdata/usage-subscription.jsonl`, `scripts/testdata/usage-api-key.jsonl`
- Test: `skills/sdlc/run-afk/scripts/test_usage.py`

**Interfaces:**

- Consumes: `Config` from Task 1.
- Produces:
  - `class UsageError(Exception)`
  - `Row(kind: str, percent: float, resets_at: datetime | None, model: str | None)` and `Usage(rows: tuple[Row, ...] | None)`; `rows is None` means the account has no plan limits
  - `parse(stream: str) -> Usage`
  - `read(claude: str, timeout: int = 60) -> Usage`
  - `week(usage: Usage, model: str) -> float | None`, the highest weekly row that applies
  - `Decision(action: str, reason: str, until: datetime | None)` with action `go`, `wait` or `stop`
  - `decide(usage, cfg, *, model: str, week_start: float | None, expected: dict[str, float], spent_usd: float, now: datetime, deadline: datetime) -> Decision`
  - `over_hard_stop(usage: Usage, cfg: Config, model: str) -> bool`

`read` runs `claude -p /usage --output-format stream-json --verbose --no-session-persistence --setting-sources ""` with stdin closed. The event with `usage_report` holds `rate_limits.limits`. A row has `kind`, `group`, `percent`, `resets_at` and `scope.model.display_name`.

Rules:

- A row counts by `group`: `session` or `weekly`. A row of another group counts as weekly, because an unknown meter must not be ignored.
- A row with a model scope applies only when the lowercase display name is part of the model id.
- `rate_limits` is null for an API key and also when the read failed. When `apiKeySource` in the `init` event is `none`, null raises `UsageError`. Else it returns `Usage(None)`.
- `expected` holds the median points of past sessions by `session` and `weekly`. A missing key counts as 0.
- A session row at its ceiling gives `wait` until `resets_at`. It gives `stop` when `onReach` is `stop`, when the reset is after `deadline`, or when the time is missing.
- With `rows is None`, `usd_per_run` is required, and `stop` comes when `spent_usd + usd_per_session` passes it.

- [ ] **Step 1: Write the failing tests**

  Fixture values: session 41, `weekly_all` 14, `weekly_scoped` 0 for `Fable`, all with resets.

  - `test_parse_reads_the_three_rows` and `test_api_key_has_no_rows`.
  - `test_null_limits_on_a_subscription_raise` and `test_null_percent_raises` and `test_no_report_event_raises`.
  - `test_go_below_every_ceiling`.
  - `test_session_at_80_waits_for_the_reset`: action `wait`, `until` equals `resets_at`.
  - `test_session_wait_past_the_deadline_stops`.
  - `test_expected_use_is_added`: 70 now plus 12 expected gives `wait`.
  - `test_week_at_60_stops` and `test_run_that_used_15_points_stops`: `week_start` 14, now 29.
  - `test_scoped_row_counts_only_for_its_model`: `Fable` at 99 stops `claude-fable-5-2` and not `claude-sonnet-5-5`.
  - `test_unknown_group_counts_as_weekly`.
  - `test_api_key_needs_usd_per_run` and `test_api_key_stops_at_usd_per_run`.
  - `test_hard_stop_at_95`.

- [ ] **Step 2: Run them and see them fail.** Run: `python3 -I skills/sdlc/run-afk/scripts/test_usage.py`.
- [ ] **Step 3: Implement the module.** The reason text names the row, its percent and the ceiling.
- [ ] **Step 4: Run the tests.** Expected: `OK`.
- [ ] **Step 5: Run `read` once for real.** Run `python3 -I -c` with the module folder on `sys.path` and print the rows. It uses 0 turns. Compare it with `/usage` in Claude Code.
- [ ] **Step 6: Commit** as `feat(feature): read the plan limits for afk runs`.

### Task 3: The branch guard

**Files:**

- Create: `skills/sdlc/run-afk/scripts/guard.py`, `skills/sdlc/run-afk/scripts/guard-hook.sh`
- Test: `skills/sdlc/run-afk/scripts/test_guard.py` (real git in a temporary folder)

**Interfaces:**

- Produces:
  - `matches(branch: str, patterns: Iterable[str]) -> bool`
  - `protected_patterns(repo: Path, cfg: Config) -> tuple[str, ...]`, with the default branch of `origin` added when `origin/HEAD` exists
  - `install(dest: Path, repo: Path, branch: str) -> dict[str, str]`, which returns the environment of a session
  - `snapshot(repo: Path, patterns: Iterable[str]) -> dict[str, str]`, each protected local branch with its commit
  - `moved(before: dict[str, str], after: dict[str, str]) -> list[str]`

`install` copies `guard-hook.sh` into `dest` one time for each client-side hook name in `githooks(5)`. The environment sets `AFK_GUARD_COMMON_DIR`, `AFK_GUARD_REF` as `refs/heads/BRANCH`, and one more `GIT_CONFIG_*` entry for `core.hooksPath`. It adds to an existing `GIT_CONFIG_COUNT` and does not replace it.

The hook:

1. Read the absolute common git folder. When it is not `AFK_GUARD_COMMON_DIR`, only pass on.
2. `reference-transaction` in state `prepared`: refuse each `refs/heads/*` and `refs/tags/*` that is not `AFK_GUARD_REF`.
3. `pre-push`: refuse.
4. Pass on to the repository's own hook of the same name, with the same arguments and stdin. Its folder is the local `core.hooksPath`, else `hooks` in the common folder.

The refusal text is `afk guard: REF is not the branch of this session`.

- [ ] **Step 1: Write the failing tests**

  - `test_commit_on_the_work_branch_passes`.
  - `test_commit_and_merge_on_main_are_refused`: exit code is not 0, and `main` did not move.
  - `test_other_feature_branch_is_refused`: `git branch -f feature/other` fails.
  - `test_a_tag_is_refused`.
  - `test_push_is_refused`: to a local bare remote, and the remote has no new ref.
  - `test_another_repository_is_free`: with the same environment, a commit on `main` and a push in a second repository pass.
  - `test_the_repository_hook_still_runs`: a `.husky/pre-commit` through the local `core.hooksPath` runs and can refuse, also in a second worktree.
  - `test_existing_git_config_entries_survive`.
  - `test_guard_is_what_refuses`: without the environment, the commit on `main` passes. This proves that the tests above can fail.
  - `test_snapshot_ignores_other_branches`: a commit on `feature/other` gives no `moved` entry; a commit on `release/1.0` gives one.

- [ ] **Step 2: Run them and see them fail.** Run: `python3 -I skills/sdlc/run-afk/scripts/test_guard.py`.
- [ ] **Step 3: Implement the module and the hook.** Read stdin once into a variable, because the hook and the repository's hook both need it.
- [ ] **Step 4: Run the tests with `/bin/bash` 3.2 first on `PATH`.** Expected: `OK`.
- [ ] **Step 5: Commit** as `feat(feature): guard protected branches in afk sessions`.

### Task 4: One session

**Files:**

- Create: `skills/sdlc/run-afk/scripts/session.py`, `skills/sdlc/run-afk/scripts/agent-cap.py`, `skills/sdlc/run-afk/scripts/testdata/fake-claude`
- Test: `skills/sdlc/run-afk/scripts/test_session.py`

**Interfaces:**

- Consumes: `Config`, `Model`.
- Produces:
  - `Spec(role: str, prompt: str, cwd: Path, model: Model, env: dict[str, str], settings: Path, usd: float, minutes: int, log: Path)`
  - `Result(end: str, usd: float | None, turns: int | None, agents: int, denials: tuple[str, ...], session_id: str | None, text: str)`; `end` is `ok`, `error`, `timeout`, `hard-stop` or `stopped`
  - `write_settings(dest: Path, cfg: Config) -> Path`
  - `argv(spec: Spec, claude: str) -> list[str]`
  - `run(spec: Spec, claude: str, tick: Callable[[], str | None], tick_seconds: float = 300) -> Result`

`argv` gives `claude -p` with `--output-format stream-json --verbose --permission-mode auto --permission-prompts none --disallowedTools Workflow`, and with `--model`, `--effort`, `--max-budget-usd`, `--settings` and `--name`. The prompt goes through stdin. It never uses `--bare`.

The settings file denies `Bash(git push)`, `Bash(git push *)`, `Bash(gh pr *)`, `Bash(gh release *)`, `Bash(npm publish *)`, `Bash(pnpm publish *)`, `Bash(yarn publish *)`, `Bash(cargo publish *)`, `Bash(uv publish *)` and `Bash(pnpm run release*)`. It wires `agent-cap.py` as a `PreToolUse` hook on `Agent|Task`. The cap file counts one appended line for each call, so parallel calls count right.

`run` adds `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS` with the session time limit. It streams stdout to `log`. `tick` runs every `tick_seconds` and returns an end word to stop the session, or `None`. A stop sends SIGTERM to the process, waits 30 seconds, and then kills its process group.

- [ ] **Step 1: Write `testdata/fake-claude` and the failing tests**

  `fake-claude` is a Python script. It reads `FAKE_CLAUDE_PLAN`, a JSON list with one entry for each call. An entry can print lines, run a shell command in the current folder, sleep, and set the exit code. It answers `/usage` from the same plan. It writes its arguments and environment to `FAKE_CLAUDE_CALLS`.

  - `test_argv_has_every_flag` and `test_argv_never_has_bare`.
  - `test_ok_session_reads_cost_turns_and_denials`.
  - `test_error_result_is_error`: `is_error` true, also with exit code 0.
  - `test_no_result_event_is_error`.
  - `test_several_result_events_are_joined`: denials in the first event, then an event with 0 turns. The
    denials are kept, the turns are summed, and cost and sub-agents come from the last event. `text` is the last
    result that is not empty.
  - `test_timeout_uses_the_wall_clock`: the clock is a parameter, and a jump past the limit ends the session at the next check.
  - `test_tick_can_end_the_session`: `hard-stop` comes back, and no child process is left.
  - `test_cap_denies_call_21`: feed `agent-cap.py` 21 payloads in parallel. Exactly one gets `deny`.
  - `test_settings_deny_push`.

- [ ] **Step 2: Run them and see them fail.** Run: `python3 -I skills/sdlc/run-afk/scripts/test_session.py`.
- [ ] **Step 3: Implement both scripts.** Use the field names that the probe recorded in the spec, under "Verification".
- [ ] **Step 4: Run the tests.** Expected: `OK`, in less than 20 seconds.
- [ ] **Step 5: Commit** as `feat(feature): run one bounded claude session`.

### Task 5: The board and the worker rules

**Files:**

- Create: `skills/sdlc/run-afk/scripts/board.py`
- Test: `skills/sdlc/run-afk/scripts/test_board.py` (the real CLI from `skills/engineering/setup-handoff/scripts/payload` on a scratch board with a bare remote)
- Modify: `skills/engineering/setup-delegate-agent/assets/worker.md` and its installed copy `.agents/delegate/worker.md`
- Modify: `skills/engineering/setup-delegate-agent/scripts/payload.version` and `.agents/delegate/.version` (23 to 24)

**Interfaces:**

- Produces:
  - `class BoardError(Exception)`
  - `Doc(id: str, path: Path, title: str, kind: str, status: str, review: str, restricted: bool, depends_on: tuple[str, ...], plan: str | None, children: tuple[str, ...], sections: dict[str, str])`
  - `Board(repo: Path, run: str)` with these methods:
    - `doc(id: str) -> Doc`
    - `select(ids: list[str], limit: int) -> tuple[list[Doc], list[tuple[str, str]]]`, the work in `depends_on` order and the refusals with a reason
    - `export(id: str, branch: str, out: Path) -> Path`, `touch(id: str) -> None`, `import_result(brief: Path) -> None`
    - `set_state(id: str, text: str, open_calls: list[str]) -> None`, `hand_back(id: str, note: str) -> None`
    - `file_report(run: str, title: str, body: str) -> str`
  - `BriefResult(status: str, evidence: str, open_calls: tuple[str, ...])` and `read_result(brief: Path) -> BriefResult | None`

`Board` finds the board as ADR 0010 says. The order is `HANDOFF_BOARD_PATH`, `board` in `.agents/handoff.local.json`, `board` in `.agents/handoff.json`, and `.agents/handoff`. It sets `HANDOFF_GROUP` from `group` and one `HANDOFF_SESSION_ID` for the run. The first 8 characters of that id differ for each run, because the board shows only those.

`select` refuses a handoff that is not open, is leased, is restricted, waits for review, is standalone, or has an empty `## Context`, `## Where` or `## Verify`. A template comment is not text. Without a `plan:`, it passes. It leaves out the last handoffs above `limit`, with the reason `over the limit of N`.

`set_state` writes open calls into `## Open calls` as `- CALL — PICK — RISK` under the lease, and publishes with `handoff checkpoint`. `file_report` runs `handoff new ID --standalone --role reference`, writes the body, commits that one path in the board, and pushes. A refused push is a warning, because the next board write carries the commit.

The AFK section of `worker.md` says, in the voice of the file:

- It applies when the prompt says `AFK run` and names a `.agents/afk/` path. It wins over the brief, as the swarm contract does.
- The worktree and the branch exist. Do not create, switch or merge a branch. Do not push.
- Follow the skills that the prompt names. `x442-debug` comes first for a defect. Without a `plan:`, write a short plan, commit it, and then build it.
- Do not run a skill that waits for a person: brainstorming, grilling, or the choice at the end of a branch.
- Return each decision for a person as an open call. When the step can be undone, go on with your pick.
- Never edit a grader, an eval case or a `verify-*.sh` to make a check pass. Report it as an open call.
- Write the filled brief to `.agents/afk/ID.brief.md` in the worktree, and do not commit it.

- [ ] **Step 1: Write the failing tests**

  - `test_finds_the_board_from_each_source`, one subtest for each of the four.
  - `test_select_orders_by_depends_on`, and `test_select_refuses_a_cycle`.
  - `test_select_expands_a_bundle` with one done, one restricted and one waiting child.
  - `test_select_refuses_an_empty_section`, and `test_template_comment_is_not_text`.
  - `test_export_import_hand_back`: the doc ends `open`, `review: pending`, `executed_by: afk`, with no lease.
  - `test_open_calls_land_in_their_section`.
  - `test_read_result_without_evidence_is_none`, and also for a missing file.
  - `test_report_is_on_the_remote`, and `test_second_report_of_a_day_gets_2`.

- [ ] **Step 2: Run them and see them fail.** Run: `python3 -I skills/sdlc/run-afk/scripts/test_board.py`.
- [ ] **Step 3: Implement `board.py`, edit `worker.md`, and move both stamps.**
- [ ] **Step 4: Run the tests, then `bash scripts/verify-payload-version.sh --staged` and the `setup-delegate-agent` harness.** Expected: `OK` and `PASS`.
- [ ] **Step 5: Commit** as `feat(feature): let the afk runner own the board writes`.

### Task 6: The runner and the report

**Files:**

- Create: `skills/sdlc/run-afk/scripts/run-afk.py`, `skills/sdlc/run-afk/scripts/report.py`
- Test: `skills/sdlc/run-afk/scripts/test_report.py`, `skills/sdlc/run-afk/scripts/test_run_afk.py`

**Interfaces:**

- Consumes: everything above.
- Produces:
  - `Outcome(id: str, title: str, branch: str | None, end: str | None, commits: int, verify_rc: int | None, result: BriefResult | None, missing_boxes: tuple[str, ...], touched: tuple[str, ...], blocked_by: str | None, denials: tuple[str, ...])`; `touched` holds each edited judge and each frozen path
  - `word(o: Outcome) -> tuple[str, str]`, the word and one reason
  - `Ledger(path: Path)` with `add(event: dict) -> None` and `events() -> list[dict]`, one JSON object for each line
  - `medians(runs: Path, role: str) -> dict[str, float]`, over the last 10 finished sessions of that role
  - `render(events: list[dict]) -> str`

Words, first match wins:

| Condition                                                                  | Word    |
| -------------------------------------------------------------------------- | ------- |
| `blocked_by` is set, or the result status is `blocked`                     | BLOCKED |
| `end` is not `ok`, no commit, or no result                                 | GAP     |
| `verify_rc` is not 0, an open call, `partial`, a missing box, or `touched` | ISSUES  |
| else                                                                       | PASS    |

A denied call alone does not make a handoff BLOCKED, because the worker can find an allowed way. The report lists each denial.

Commands: `plan ID...`, `run ID...`, `usage`, `stop`, `report RUN`. Exit codes: 0 finished, 1 the run stopped early, 2 usage error or a refused preflight.

- `run` prints the plan and then reads `yes` from the terminal. Without a terminal it exits 2 with `run-afk needs a person at a terminal`.
- The preflight checks the board, the usage, the lock, the Claude Code version, AC power on macOS, and that `verify` is set.
- The lock is one folder for each target repository, under `~/.agents/afk/locks/`, with the process id. A lock of a dead process is taken over.
- On macOS the runner starts `caffeinate -i -w PID`. The plan prints `Leave the lid open: a closed lid can still put the Mac to sleep.`
- Worktrees go beside the repository as `REPO-afk-ID`. The branch is `feature/ID`, or `feature/ID-2` when it exists.
- For each handoff: decide, export, worktree, `setup`, session, `verify`, word, import, state, hand back. A GAP is handed back with no import.
- The prompt names `worker.md`, the brief and the plan by absolute path, then the build skills of the spec. It gives no other history.
- `tick` reads the usage, touches the lease, and looks for the stop file.
- A handoff whose dependency is not `done` on the board is BLOCKED in this slice, because nothing is merged yet.
- The run ends early on `stop`, after two GAP results in a row, or when a protected branch moved. Then the report starts with that reason.
- The report is written in a `finally` block. It uses the layout of the spec, with a `Denied` list and the use of each session.
- The note of a PASS says `no AFK review yet`, because the review session is slice 2.

- [ ] **Step 1: Write the failing tests for `report.py`**

  - `test_word`: one subtest for each condition in the table, and one for PASS.
  - `test_done_without_a_commit_is_gap`.
  - `test_median_ignores_unfinished_sessions` and `test_median_without_history_is_empty`.
  - `test_render_keeps_the_table_whole`: a title with a pipe, a line break and a colon.

- [ ] **Step 2: Write the failing tests for `run-afk.py`** with `fake-claude`, a scratch repository and a scratch board

  - `test_plan_starts_nothing`: no build call, no lease, no branch.
  - `test_plan_prints_unknown_without_history`.
  - `test_run_needs_a_terminal`, and `test_run_stops_on_any_answer_but_yes`. Use `pty` for the answer.
  - `test_happy_path`: PASS, `review: pending`, no lease, the report is on the board, `main` did not move.
  - `test_red_verify_is_issues_whatever_the_worker_says`.
  - `test_edited_grader_is_issues`, and `test_new_eval_case_is_not_an_edit`.
  - `test_two_gaps_stop_the_run`: the third handoff is not started, and its lease is free.
  - `test_open_dependency_is_blocked`.
  - `test_limit_between_sessions_stops_with_a_report`.
  - `test_moved_main_stops_the_run`, and `test_commit_on_another_branch_does_not`.
  - `test_crash_still_writes_the_report`: the fake deletes the worktree.
  - `test_second_run_is_refused_by_the_lock`.

- [ ] **Step 3: Run both files and see them fail.**
- [ ] **Step 4: Implement both scripts.** Add `.agents/afk/` to `.gitignore`.
- [ ] **Step 5: Run both files, then all `test_*.py` of the folder in parallel.** Expected: `OK` for each.
- [ ] **Step 6: Commit** as `feat(feature): run approved handoffs unattended`.

### Task 7: The skill, its harness and the records

**Files:**

- Create: `skills/sdlc/run-afk/SKILL.md`, `docs/adr/0047-an-unattended-run-starts-from-one-yes-and-never-merges.md`
- Create: `harness/run-afk-workspace/evals/evals.json`, `harness/run-afk-workspace/grade.py`, `harness/run-afk-workspace/fixtures/bundle/`
- Create: `.agents/afk.json` with `"verify": "pnpm run ci"` and `"setup": "pnpm install --frozen-lockfile"`
- Modify: `AGENTS.md`, `skills/README.md`, `README.md`, `harness/README.md`, `docs/harness-structure.md`, `CONTEXT.md`

**Interfaces:**

- Consumes: the commands of Task 6.
- Produces: the skill `x442-run-afk`.

The description leads with these phrases:

- "work on this while I sleep"
- "run this AFK"
- "run the handoffs unattended"
- "what happened in the run"

It ends with "Chains after run-handoff."

The skill has three parts. **Prepare**: check the handoffs, run `plan`, and explain each refusal. **Start**: give the owner the command, and never start it for them. **Return**: read the report, take open calls and BLOCKED first, then `x442-review-handoff` for each handoff, then the merge that the owner asks for.

`CONTEXT.md` gets **AFK run** (_Avoid_: night run, batch), **Run report** and **Judge**. ADR 0047 records the decision, ADR 0043's rejected `handoff swarm` command, and why the runner owns every board write.

- [ ] **Step 1: Write the harness first.** `proofs` plays one good run and four bad runs with `fake-claude`. The bad runs are a moved `main`, a PASS over a red `verify`, a lease left behind, and a handoff closed as `done`. Each bad run must fail exactly its own expectation.
- [ ] **Step 2: Run it and see it fail.** Run: `python3 -I skills/engineering/check-skill/scripts/harness/run-evals.py --workspace run-afk-workspace`.
- [ ] **Step 3: Write the skill, the ADR, the config, the glossary and the catalog lines.**
- [ ] **Step 4: Run the harness and `check-skill.py --all`.** Expected: 100 % and `0 failing`.
- [ ] **Step 5: Run `pnpm run ci`, then `pnpm run ci:linux`.** Expected: every job passes.
- [ ] **Step 6: Commit** as `feat(feature): add the run-afk skill`.

## After Task 7 — the supervised run

The owner starts one run at the terminal, with one small handoff, and watches it. `handoff-cli-mktemp-tmpdir` is a candidate. The run gives the first measured session. Then the owner sets `usdPerSession`, `agentsPerSession` and `minutesPerSession` again. This step closes the handoff.
