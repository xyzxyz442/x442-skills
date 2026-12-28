# x442-run-afk — design

Status: approved by the owner on 2026-12-25. A builder check ran on 2026-12-25, and its findings are in. The owner picked approach B on 2026-12-25 and set three requirements:

- a cap that follows the subscription limits
- a run branch for chained work
- sessions that use the skills suite, SDD and review included.

## Intent

The owner sleeps or is away from the keyboard (AFK). The agent goes on alone: it builds the work that is
ready, learns from repeated mistakes, and builds the fixes. It leaves a report on the handoff board.
When the owner returns, the owner reviews, decides and merges. Work continues with a person in the loop.

The loop is recursive across runs. Each run improves the skills that the next run uses, and each
retro first scores the fixes of the last one.

## Goals

- One command starts a **run**: a series of fresh `claude -p` sessions, one at a time.
- A run stops at limits that follow the account's session window and weekly window. The owner can
  configure each limit.
- Chained handoffs build on each other through a **run branch**. No run can move a protected branch.
- The board holds the full state. The owner needs no session log to review a run.
- After the queue is empty, a retro proposes and files up to the number of handoffs that is left.
- The next retro says if each earlier fix held.

## Non-goals

- No schedule. The owner starts each run by hand. A schedule is a later design with its own approval.
- No cloud run, no parallel sessions, and no other CLI than Claude Code.
- No push of code, no pull request, no release, and no merge into a protected branch.
- No paid A/B run. A changed skill text gets an open call that names the missing A/B result.

## Anti-goals

These make the feature a failure even if every check passes:

- A run that improves its own score: it edits a grader and calls the result a pass.
- A report that sounds better than the evidence. A gap is never a pass.
- A run that uses up the limits, so that the owner cannot work in the morning.
- A run that touches the branch of another live session.

## Approaches

- **A. One open session with a loop.** Least to build. One context fills up, and a crash ends the run.
- **B. A local runner that starts a fresh session for each step.** Picked by the owner. A failure
  costs one handoff, and the board carries the state. The Mac must stay on.
- **C. A cloud schedule.** Works with the Mac off. It has no local files and cannot run the macOS checks.

ADR 0043 rejected a `handoff swarm` command, because it would start LLM calls outside a session that a
person approved. This design keeps that rule: the person approves the plan of each run first. The
runner is a script of the skill, and the handoff CLI does not change. A new ADR records this.

## Shape

`skills/sdlc/run-afk/` holds one skill, `x442-run-afk`, and `scripts/run-afk.py` (Python standard
library only). The skill has three parts: prepare a run, start it, and return from it.

```text
run-afk.py plan ID... [--retro]     show the plan, start nothing (the default)
run-afk.py run ID... [--retro]      show the plan, ask for a yes in the terminal, then run
run-afk.py plan|run --retro         the self-improvement run: a retro, then its fixes
run-afk.py usage                    show the limits now
run-afk.py stop                     end the run after the current session
```

**One skill starts both kinds of run.** `x442-run-afk` holds the content. The self-improvement run (RSI,
recursive self-improvement) is a run with `--retro` and no ids. `x442-run-rsi` is an alias that the owner
types for it. The alias is a skill of a few lines with `disable-model-invocation: true`, so it adds nothing
to a session's listing and competes for no phrase. It lands with the retro loop, because it has nothing
to start before that. The skill prepares the run and prints the command. The owner types it.

`ID` is a handoff or a bundle. A bundle stands for its children that are open, not leased, not
restricted and not waiting for review. The yes covers the ids that the plan names. With `--retro`, the
plan says that the yes also covers up to N fixes that the retro picks. So the board needs no new
field. The yes needs a terminal, so an agent session cannot start a run by itself.

A handoff needs text in `## Context`, `## Where` and `## Verify`, or the plan refuses it. A `plan:` is
used when it exists. Without one, the build session writes a short plan first and commits it. This is
looser than `handoff ready`, which refuses a handoff with no plan, so the runner does its own check.

`run-afk.py report RUN` writes the report again from the ledger, for a run that crashed.

## One run

1. **Preflight.** The board is reachable and the usage is readable. No other run holds the lock.
   Claude Code is 2.1.259 or later. The Mac is on AC power. A failed check stops the run before it starts.
2. **Plan.** The plan shows the handoffs in order, the maximum number of sessions, and the limits.
   It names the branches, and the `setup` and `verify` commands. It shows the measured use of past sessions, or
   `unknown`. It never shows a guess.
3. **For each handoff**, in `depends_on` order:
   1. The runner claims and exports the handoff with `handoff export`, as the swarm does.
   2. It creates the branch `feature/ID` and a worktree, and runs `setup`.
   3. A **build session** works from the brief, commits, and fills the Result block of its brief copy.
      It names a command for each box in `## Verify`, and lists each decision for a person as an open call.
   4. The runner itself runs `verify` in the worktree. The exit code decides, not the session's words.
   5. A **review session** starts cold, follows `x442-review-handoff`, and returns its verdict as JSON.
      `reviewPluginsOff` turns off a memory plugin that would hand it the notes of the build (amended 2026-12-27).
   6. A `fix` verdict or a red `verify` gets one fix session, one more `verify` and one more review.
      A red `verify` goes to the fix session without a review first (amended 2026-12-27).
   7. The runner imports the result and copies the open calls. It writes the findings and the line
      `AFK review verdict — WORD — DATE` into `## Current state` (amended 2026-12-27).
   8. The runner merges a PASS into the run branch and gives the handoff one word. Then it releases the
      handoff with `--for-review`. The merge comes after the board took the text (amended 2026-12-27).
4. **Retro**, with `--retro`, when the queue is empty and a handoff slot is left. See "The retro".
   The plan refuses `--retro` when the named handoffs use every slot (amended 2026-12-28).
5. **Report.** The runner writes the report from the board and its ledger, with no LLM call.

Maximum sessions are `handoffs × (2 + 2 × fixRounds) + 1` for the retro. With the defaults that is 13.

The words are those of `x442-swarm-handoff`:

| Result                                                                       | Word    |
| ---------------------------------------------------------------------------- | ------- |
| Verdict `ship`, `verify` is green, no open call, no judge changed            | PASS    |
| Open call, verdict still `fix`, `verify` is red, judge changed, or conflict  | ISSUES  |
| Verdict `rework` or `reject`, a result `blocked`, or a dependency not merged | BLOCKED |
| No commit, no verdict, or a session that ended on an error or a time limit   | GAP     |

A review that did not finish, or that changed the worktree, gives no verdict (amended 2026-12-27).

A handoff that is not PASS does not stop the run. Its dependents become BLOCKED and do not start.
Two GAP results in a row stop the run. The report lists each denied call. A denied call alone does not make
a handoff BLOCKED, because the session can find an allowed way.

A dependency is met when the board says `done`, or when this run merged it into the run branch.
Work of an earlier run that still waits for review is not met. So a run never builds on work that the
owner has not seen, except inside its own run branch. `handoff ready` cannot give this order,
because it leaves out each child with an open dependency.

## Sessions

**Only the runner writes to the board.** The board pointer and the handoff hooks of a repository can be
git-ignored, so a new worktree does not have them. A session there cannot claim or release. The
runner works from the main checkout with one session id of its own, and it keeps the leases alive. A
session gets a brief and returns a result. This is the contract of `x442-swarm-handoff`.

- Each session is `claude -p` with `--permission-mode auto`, `--permission-prompts none`, a USD cap, and
  a time limit. It is not `--bare`, because the secret guard is a user-level hook and must run.
- A session can use sub-agents, because the suite needs them. `Workflow` is off. "Skills in a run" says
  which skills run and how the calls are counted.
- The runner raises `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS` to the session time limit. The default ends a
  background sub-agent 10 minutes after the last turn.
- The review session never edits the change. It has no `Edit` or `Write`, and the runner checks that the
  worktree did not change.
- The run's settings deny `git push`, `gh pr`, `gh release` and package publishing. The runner pushes
  the board through the handoff CLI, outside the sessions.
- `models` sets the model and effort for `build`, `review` and `retro`. The plan shows them. Proposed
  default: `claude-sonnet-5-5` for a build and `claude-opus-5-6` for a review and a retro, all at high
  effort. A build is scoped work with a brief. A review and a retro are judgment. SDD picks the model of
  its sub-agents by its own rules, inside the agents that the repository permits.

## Skills in a run

The x442 suite comes first. An outside skill fills a step only where the suite has no owner. The run copies
no skill: each session follows the installed one, as an attended session does.

| Step            | Owner                                                                                     |
| --------------- | ----------------------------------------------------------------------------------------- |
| Pick up, slice  | `x442-run-handoff`: the claim, the slices and the boxes in `## Verify`                    |
| Brief, dispatch | `x442-swarm-handoff`: its worker prompt, worker rules, result words and `export`/`import` |
| Sub-agents      | `x442-run-delegate-agent`: the permitted agents, the brief rules and the consent gate     |
| Find a cause    | `x442-debug`, before the build, when the handoff reports a defect                         |
| Check the text  | `x442-check-skill`, at each commit                                                        |
| Review          | `x442-review-handoff` with its own tiers, so a big diff gets its two axis sub-agents      |
| Fix             | The build owner again, on the proven findings only                                        |
| Learn           | `x442-retro` in AFK mode, on the board and git (amended 2026-12-28, no audit diff)        |
| Return, close   | `x442-review-handoff` and `x442-run-handoff`, with the owner present                      |
| Write a plan    | outside: `superpowers:writing-plans`, only when the handoff has no `plan:`                |
| Build the plan  | outside: `superpowers:subagent-driven-development` (SDD), which also works test first     |

- The two outside steps follow the accepted SDLC plan of 2026-12-03, phases 3 and 5. The suite routes to a
  plan engine and does not rebuild one (ADR 0001). `x442-swarm-handoff` already builds with SDD.
- A run is a swarm of one worker at a time, with the yes given before the owner leaves. The swarm skill
  itself does not run, because it waits for a yes in the session and starts workers in parallel.
- SDD already runs without a pause between tasks. It records each ruling that it makes alone. The build
  session returns those rulings as open calls when a person must judge them.
- Without the superpowers plugin, the build falls back as the swarm's worker prompt says.
- A step that waits for a person does not run: `superpowers:brainstorming`, `grilling` and
  `superpowers:finishing-a-development-branch`. The rules file `.agents/delegate/worker.md` gets an AFK
  section that says so. It says to return an open call in place of a question.
- When a skill needs a yes to a sub-agent count, the yes to the plan covers it, up to `agentsPerSession`.
- Sub-agents use the agents that the repository permits in `delegate.json`. The consent gate stays on.
  On 2026-12-25 it let two plain sub-agent requests pass with no question.

**Count.** The plan shows sessions and sub-agents apart. The estimate for a build is `tasks × 3 + 1`, as in the
swarm. A review adds at most 2. A handoff with no plan shows `unknown`, and `agentsPerSession` is
its ceiling. A hook in the run's settings counts the `Agent` calls and denies each call above it.

## Limits

Before each session, the runner sends `/usage` with `claude -p` and reads `usage_report.rate_limits`.
Tested on 2026-12-25 with Claude Code 2.1.352: it returned the `session`, `weekly_all` and
`weekly_scoped` rows with 0 turns and 0 USD. The docs call this shape experimental
([SDKUsageReport](https://code.claude.com/docs/en/agent-sdk/typescript)).

| Setting                 | Default | Effect                                                                                                                                                          |
| ----------------------- | ------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `session.stopAtPercent` | 80      | No new session starts at or above this use of the session window                                                                                                |
| `session.onReach`       | `wait`  | `wait` for the reset inside the `hours` limit, or `stop`                                                                                                        |
| `weekly.stopAtPercent`  | 60      | The run stops at this use of any weekly row that applies                                                                                                        |
| `weekly.maxRunPercent`  | 15      | The run stops when the week rose by this many points since it began                                                                                             |
| `hardStopPercent`       | 95      | A running session is ended when any row reaches this                                                                                                            |
| `agentsPerSession`      | 20      | Sub-agents that one session may start. A bigger plan is refused at plan time                                                                                    |
| `usdPerSession`         | 10      | Passed as `--max-budget-usd`, sub-agents included. An estimate, not a bill                                                                                      |
| `usdPerRun`             | none    | A ceiling on every account: no session starts when the spend plus `usdPerSession` is above it. Required when the account has no plan limits, such as an API key |
| `handoffs`              | 3       | Handoffs that one run may start, retro picks included                                                                                                           |
| `fixRounds`             | 1       | Fix and second-review rounds for each handoff                                                                                                                   |
| `minutesPerSession`     | 180     | A longer session is ended                                                                                                                                       |
| `hours`                 | 10      | No session starts after this                                                                                                                                    |

- **Measure.** The ledger records the percent before and after each session, its USD estimate and its
  time. The plan shows the median of past sessions for each kind. The windows count the whole
  account, so the owner's own use is in the numbers.
- **First values.** `usdPerSession`, `agentsPerSession` and `minutesPerSession` are first guesses. No SDD
  session was measured yet. The supervised run gives the first numbers, and the owner sets them again.
- **Fit.** A session does not start when the current percent plus that median passes a ceiling.
- **Watch.** While a session runs, the runner reads the usage every five minutes for `hardStopPercent`.
- **Fail closed.** When the usage cannot be read on a subscription, no session starts.

## Branches

```text
main --------------------------------------------- (never moved by a run)
  \-- wip/afk-2026-12-26 --o-------o               run branch: PASS work, merged in order
        \-- feature/a ----/       /
              \-- feature/b -----/                 b depends on a, so it starts from the run branch
```

- Each work branch starts from the tip of the run branch. The run branch starts from the current
  branch of the checkout.
- Only the runner merges. No session merges. The merge is one commit with two parents, and no checkout
  takes part in it (amended 2026-12-27, [ADR 0049](../../adr/0049-an-unattended-run-merges-only-into-its-own-run-branch.md)).
  - A work branch starts from the tip of the run branch, and one handoff runs at a time. So the tree that
    `verify` checked is the merged tree. A second `verify` and a conflict are not possible.
  - The runner checks that before each merge. When it does not hold, the handoff becomes ISSUES.
  - The run branch is made at the first merge. When something else moved it, the run stops.
- Worktrees and branches stay after a run, because the review reads them.
- `branches.run` sets the name pattern of the run branch. The default is `wip/afk-{run}`.
- `branches.protected` lists patterns. The default is `main`, `master`, `develop` and `release/*`. The
  default branch of the remote is added when the clone records `origin/HEAD`. The command
  `git remote set-head origin --auto` records it. The plan prints the final list, and it warns when the
  default branch is unknown. A run branch that matches a pattern is refused.

**The guard** has three layers:

1. The deny rules of the session.
2. A git hook folder that the runner sets through `GIT_CONFIG_*` for its sessions only. Its
   `reference-transaction` hook lets a session move only its own work branch. Its `pre-push` hook
   refuses each push of code. Both act on the target repository only, so the board and scratch test
   repositories work as before. All other hooks pass on to the repository's own hooks.
3. The runner compares the protected branches before and after each session. A change stops the run,
   and the report starts with it.

A scratch test on 2026-12-25 showed layer 2 refuse a commit and a merge on `main`, and allow a commit on
a work branch. The guard stops mistakes. It is not a sandbox against a hostile program.

Layer 2 also rewrites a push. For each remote URL of the repository, `url.SCHEME.pushInsteadOf` sends a
push to a helper that does not exist, so `git push --no-verify` fails too. A fetch is not affected.

Known gaps of the guard:

- `git send-pack` pushes without the hook and without the rewrite.
- A remote with an explicit `pushurl` is not rewritten.
- `git -c core.hooksPath=...` replaces the hook folder of the session.
- A SIGKILL of the runner skips its clean-up. The USD cap still bounds the session.
- A server-side hook of another local repository does not run in a session.
- An account whose `apiKeySource` is not `none` counts as an API key, and `usdPerRun` is then required.

## The judge rule

`judges` lists the paths that decide if work is good: graders, eval cases with their bars, and
`verify-*.sh`. A change that edits an existing judge can still be right, but a run cannot approve it. It
becomes ISSUES and waits for the owner. A new test or a new case is not an edit.

`frozen` lists the paths that a run never builds on: `skills/sdlc/run-afk/`, the `afk.json` files,
Claude Code settings and git hooks. A handoff that needs one is filed and not built. The runner reads its
config one time, at the start, from outside the worktrees.

## The retro

`x442-retro` gets an AFK mode. The attended flow stays the same.

- The mode picks the highest-ranked classes, up to the free handoff slots. The record marks each pick
  `afk`, so the owner can see that no person made it.
- It applies nothing in place. A text pick becomes a handoff too.
- The runner runs the evidence script and gives the session the digest as a file. An answer with one
  defect files nothing, and no second session repairs it
  (amended 2026-12-28, [ADR 0050](../../adr/0050-an-afk-retro-files-its-own-picks-and-the-owner-merges.md)).
- Every text of the retro passes `handoff scan` before the first write. The record is filed before the
  picks (amended 2026-12-28).
- A pick that needs a frozen path is filed and not built. The runner decides it (amended 2026-12-28).
- The retro session returns its picks as JSON. The runner files each pick as a handoff with `## Context`,
  `## Where` and `## Verify`, and then builds it like any other. The owner's yes to `--retro` and the
  merge gate stand in for the pick at Step 6 of the retro.
- It leaves out the handoffs of the current run, because no person has reviewed them. It also leaves
  out the restricted handoffs (amended 2026-12-28).
- Each picked class gets a **prediction**: what must not happen again, and by which date. The default
  is 30 days. The clock starts when the fix is done on the board (amended 2026-12-28).
- The retro starts with a **score** of each open prediction from earlier records: `held`, `failed`,
  `too early` or `not merged`. A failed fix moves up one fix level. A `not merged` class returns to the
  evidence, because nothing fixed it. No second fix is filed while the first one is open. The script
  gives each word but `failed`, which the session must prove with a key (amended 2026-12-28).
- `retro-evidence.py` prints the earlier predictions, so the score does not depend on memory.
- No class is a valid result. Then the run ends.

## The report and the return

The report is a standalone board doc, `afk-YYYY-MM-DD-handoff`, because the CLI adds the suffix. A second
run on one day takes `-2` before the suffix.

The board does not scan the body of a standalone doc. So worker text must pass the board's scan first. The
report holds only fixed phrases, names that the runner made, and lines that the board accepted:

```text
AFK run 2026-12-26 — 3 handoffs, 9 sessions, stopped: queue empty
Limits: session 41 -> 63 %, week 14 -> 21 %
Run branch: wip/afk-2026-12-26 (2 merged)

PASS     handoff-cli-mktemp-tmpdir   feature/...   merged into the run branch
ISSUES   retro-pick-1                feature/...   open call: A or B?
BLOCKED  routing-fix                 -             waits on retro-pick-1
```

The return part of the skill runs with the owner present:

1. Show the report. Take the open calls and the blocked work first.
2. Review each handoff that waits. The AFK verdict is input, and the owner's decision is the gate.
3. Merge. When the owner accepts all, merge the run branch. When the owner rejects one, make a new branch
   from the start commit. Copy each accepted range `BASE..BRANCH` onto it with `git cherry-pick`, in order.
   A work branch also holds the work below it, so do not merge it here (amended 2026-12-27). A dependent of a rejected handoff stays out.
4. Close each handoff with evidence. Run the repository's merge gate first.

## Configuration

`afk.json` follows the cascade of `delegate.json`: user, then workspace, then repository. The user layer
can set each value. A lower layer can only tighten: a lower limit, or more entries in `protected`,
`judges` and `frozen`. `setup` and `verify` belong to the repository. The plan prints both before the yes,
because they run on the owner's machine. For this repository, `verify` is `pnpm run ci`. The Linux run
stays in the merge gate at the return, because it needs Docker. The runner never runs the `verify:`
command of a handoff.

## Verification

- **The live probe passed on 2026-12-25** with Claude Code 2.1.352, one Haiku session and one sub-agent, 0.14 USD.
  - A hook that asks is denied under `--permission-prompts none`, and the session goes on.
  - The guard refused a commit on `main` from the session and from its sub-agent.
  - A deny rule in the `--settings` file stopped `git push` in auto mode.
  - One session can send more than one `result` event, because a background sub-agent starts a new turn.
    `total_cost_usd` and `subagent_stats.spawned` are totals, so the last event counts. `permission_denials`
    and `num_turns` belong to one event, so the runner joins them. The last event can have no turn.
- Unit tests drive the runner with a fake `claude` that replays fixed output. They cover each word,
  each limit, the wait, the chain and the fail-closed cases. No test makes an LLM call.
- The guard tests use real git in a scratch folder. Each must fail when its hook is removed.
- A harness workspace grades the skill, as `docs/harness-structure.md` asks.
- One supervised live run on one small handoff proves the full path. The owner approves its cost first.
- The first `--retro` run comes after that. A read-only digest on 2026-12-25 held 161 items.

## Order of work

1. **Runner core**: config, plan, limits, guard, build session with SDD, report. Live proof with one handoff.
2. **Review and chain**: review session, fix round, run branch, return flow.
3. **Retro loop**: AFK mode, predictions, score.

Each is one handoff in a bundle. The first is useful alone.

## Left to the builder

The builder decides the file layout inside `scripts/`, the ledger format, the prompt texts and the lock.
The builder also decides how to keep the Mac awake; `caffeinate` is on the machine. A closed lid can still put the Mac to sleep, so the
plan must say it.
