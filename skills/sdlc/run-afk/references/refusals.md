# What the plan refuses

`plan` and `run` print their causes in the wording below. There are three kinds: a refusal of the whole
run, a refusal of one handoff, and a handoff that the run cannot start. Each row names what the owner
can do. The agent names the cause and the file, and never changes the config for the owner.

`plan` starts no build session. It does call `claude --version` and `/usage`, and `/usage` costs 0
turns and 0 USD. So `plan` needs a `claude` that is signed in.

## The whole run

The plan prints `The preflight REFUSES this run:` and one line for each cause. The exit code is 2.

| The plan prints                        | The cause                                                       | The owner can                                      |
| -------------------------------------- | --------------------------------------------------------------- | -------------------------------------------------- |
| `claude is not on PATH`                | no Claude Code on `PATH`                                        | install it, or fix `PATH`                          |
| `claude --version`                     | the command failed or printed no version                        | run `claude --version` by hand and repair it       |
| `is older than 2.1.259`                | the version is too old                                          | update Claude Code                                 |
| `the usage cannot be read`             | `/usage` failed or gave no report, so no limit is known         | run `usage`, sign in again, try again              |
| `limits.usdPerRun must be set`         | the account is an API key, with no plan limits                  | set `limits.usdPerRun` in `~/.agents/afk.json`     |
| `is not on AC power`                   | the Mac runs on its battery, or its power source cannot be read | plug it in, and check `pmset -g batt`              |
| `verify is not set`                    | no `verify` in any `afk.json`                                   | add `verify` to `REPO/.agents/afk.json`            |
| `The AFK contract`                     | `.agents/delegate/worker.md` has no such section                | run `x442-setup-delegate-agent` again              |
| `another run holds the lock`           | a run of this repository is alive                               | wait for it, or run `stop`                         |
| `the guard cannot read the repository` | git failed when it listed the protected branches                | run `git status` in `REPO` and repair what it says |
| `the repository has no commit`         | nothing to branch from                                          | make a first commit                                |
| `the run branch cannot be made`        | the rest of the line gives the reason, see below                | change `branches.run`, or rename the other branch  |

With `--retro`, the plan can also print these causes:

| The plan prints                                             | The cause                                                       | The owner can                                                                           |
| ----------------------------------------------------------- | --------------------------------------------------------------- | --------------------------------------------------------------------------------------- |
| `--retro needs the skill x442-retro next to this one`       | the retro skill is not installed in the same folder as this one | install `x442-retro` the same way as `x442-run-afk`                                     |
| `the board CLI has no scan command`                         | the board is older than `handoff scan`                          | update the board with `x442-setup-handoff`                                              |
| `--retro needs a free handoff slot, and limits.handoffs is` | the named handoffs use every slot                               | name fewer handoffs, or raise `--handoffs` or `limits.handoffs` in `~/.agents/afk.json` |
| `the retro evidence cannot be read`                         | the evidence script failed, and the rest of the line says why   | repair what the line names, such as the board folder                                    |

`the run branch cannot be made` has one of these reasons:

- `matches the protected pattern`: a run never merges into a protected branch.
- `is not a valid branch name`: git refuses the name in `branches.run`.
- `is in the way of`: git cannot hold a branch `wip` and a branch `wip/afk-RUN` at the same time.

An account counts as an API key when `/usage` reports no plan limits and `apiKeySource` is not
`none`. When `/usage` reports no plan limits and `apiKeySource` is `none` or missing, the runner
cannot tell, so it prints `the usage cannot be read` and refuses.

On a subscription, `/usage` can leave out the limits for about a minute. Run `plan` or `run` again after that.
During a run, the runner reads up to five times, one minute apart, before each session. Then it stops the run.

A few causes end the command before the plan, with `run-afk:` and exit code 2:

| The message holds                         | The cause                                              | The owner can                                                          |
| ----------------------------------------- | ------------------------------------------------------ | ---------------------------------------------------------------------- |
| `name a handoff, or use --retro`          | the command has no id and no `--retro`                 | name a handoff, or add `--retro`                                       |
| `--handoffs must be from 1 to`            | `--handoffs` can only lower the limit                  | use a lower number, or raise `limits.handoffs` in `~/.agents/afk.json` |
| `is not inside a git repository`          | `--repo` or the folder is not a repository             | pass the right `--repo`                                                |
| a path of an `afk.json` file and a reason | a bad file, an unknown key or a value out of range     | fix the file that the message names                                    |
| `the board cannot be read`                | the board is missing, or its CLI failed                | run `x442-setup-handoff` or `x442-repair-handoff`                      |
| `no board found for`                      | no pointer and no `.agents/handoff/` in the repository | add `board` to `.agents/handoff.json`                                  |
| `points at`                               | the board pointer names a folder that is gone          | correct the pointer                                                    |
| ``has no `handoff` command``              | the board is not installed                             | run `x442-setup-handoff`                                               |

## One handoff, under `Refused`

| The plan prints                       | The cause                                                | The owner can                                                              |
| ------------------------------------- | -------------------------------------------------------- | -------------------------------------------------------------------------- |
| `status is`                           | the handoff is not `open`                                | reopen it, or leave it out                                                 |
| `leased by`                           | another session holds the lease                          | wait until that session hands it back, or until the lease ends (see below) |
| `restricted`                          | a run never builds a restricted handoff                  | build it with a person present                                             |
| `the work branch`                     | the work branch `feature/ID` matches a protected pattern | change `branches.protected`, or leave it out                               |
| `waits for review`                    | earlier work still waits for a review                    | review it first with `x442-review-handoff`                                 |
| `review is`                           | the review field holds another state                     | settle the review, then plan again                                         |
| `a standalone doc, not work`          | the id names a reference doc                             | name a coordination handoff                                                |
| `empty section:`                      | `Context`, `Where` or `Verify` has no text               | write it                                                                   |
| `in a cycle of depends_on`            | handoffs wait on each other                              | break the cycle on the board                                               |
| `over the limit of`                   | more handoffs than `limits.handoffs`                     | raise it in `~/.agents/afk.json`, or split                                 |
| `sub-agents, and agentsPerSession is` | the plan is bigger than one session holds                | split the plan, or raise `agentsPerSession`                                |
| `the plan file`                       | the file in `plan:` cannot be read                       | fix the path, or remove `plan:`                                            |
| `no such handoff`                     | the id is not on the board                               | correct the id                                                             |

When the plan refuses every handoff, `plan` exits 2. With `--retro` it exits 0, because the retro can run
alone. When at least one is ready, it exits 0. A bundle
with no open child gives no refusal. The plan prints `none: every handoff that you named is done`, and
`plan` exits 2.

A refusal that the board gives for an id that it cannot read shows the end of the CLI message after
the id. When that message says `you have no HANDOFF_GROUP set`, the board has sections and the
repository names none. Add `group` to `.agents/handoff.json`, or put `HANDOFF_GROUP=SECTION` before
the `run-afk.py` command.

**After a crashed run, `leased by` stays until the lease ends.** A crashed run hands nothing back, and
only the session that holds a lease can release it. That session is gone. The lease ends after the TTL
of the board: `ttlHours` in the `handoff.json` of the board, 4 hours by default. `handoff list` then
shows the row as `STALE`, and the next plan accepts the handoff again. A run that ends in a normal way
hands back each lease that it can, and the report names each lease that it could not.

## One handoff that the run cannot start

The plan lists it with the others and marks it. The run gives it the word BLOCKED and starts no session.

A line `starts only when ID passes` is no refusal. The handoff waits on an earlier one of the same run. It
starts when that one is a PASS and merged, and else it becomes BLOCKED.

| The plan prints                                                           | The cause                                                                    | The owner can                                          |
| ------------------------------------------------------------------------- | ---------------------------------------------------------------------------- | ------------------------------------------------------ |
| `BLOCKED, no session: waits on`, `is not done and not merged in this run` | the dependency is not `done`, and no earlier handoff of this run can meet it | close the dependency first, or name it in the same run |
| `BLOCKED, no session: waits on`, `cannot be read`                         | a dependency is not on the board                                             | correct `depends_on`                                   |

Work of an earlier run that still waits for review is not met. So a run never builds on work that the
owner has not seen, except inside its own run branch.

## At the start of `run`

| The message holds                                | The cause                                         | The owner can                                                                        |
| ------------------------------------------------ | ------------------------------------------------- | ------------------------------------------------------------------------------------ |
| `run-afk needs a person at a terminal`           | the command has no terminal                       | type it in a terminal                                                                |
| `no handoff is ready to build`                   | every handoff was refused                         | fix the refusals, then plan again                                                    |
| `not started: the answer was not yes`            | the owner typed another word                      | start again and type `yes`                                                           |
| `another run holds the lock for this repository` | another run took the lock after the plan          | wait for it, or run `stop`                                                           |
| `the stale lock` and `cannot be taken`           | the folder of a dead run's lock cannot be removed | check that no run is alive, then move the folder that the message names to the trash |
| `could not be taken`, `was taken by another run` | two runs started at the same time                 | start again after the other run ends                                                 |
