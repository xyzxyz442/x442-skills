# The `afk.json` config

`x442-run-afk` reads `.agents/afk.json` from the folders of a cascade. The runner reads the config
once, at the start, from outside the worktrees. A session can change no setting of its own run.

## The layers

The layers are the home folder, then each folder from the root of the disk down to the repository.

- **The home layer** is `~/.agents/afk.json`. It is the user layer, and it can set every value,
  also a higher limit.
- **Every other layer** can only tighten a limit. It can add entries to `branches.protected`, `judges`,
  `frozen` and `reviewPluginsOff`. A higher limit in such a file is ignored.
- **`setup` and `verify`** belong to the repository. The file nearest to the repository wins.
- **A file inside a git work tree** may not set `models`, `branches.run` or `reviewPluginsOff`. The file
  is committable, so a planted file could otherwise choose the model of a run, or turn off a guard. When
  git cannot say if a folder is in a work tree, the file counts as inside one.

A bad file, an unknown key or a value out of range refuses the command. The message names the file.

## Add the file to a repository

1. Create `.agents/afk.json` in the root of the repository.
2. Set `verify` to the command that proves a change is good. The runner runs it in each worktree.
3. Set `setup` to the command that a new worktree needs first, such as an install. Leave it out when
   none is needed.
4. Add `judges` and `frozen` for the paths that decide or shape your own checks. Cover the file that
   defines `verify`.
5. Run `plan` and read the lines `setup:` and `verify:`. They run on the owner's machine.

```json
{
  "version": 1,
  "setup": "pnpm install --frozen-lockfile",
  "verify": "pnpm run ci",
  "judges": ["checks/baseline.json", "package.json"],
  "frozen": ["scripts/ci.sh", ".github/**"]
}
```

`setup` and `verify` each run with the same time limit as a session, `minutesPerSession`. The runner
never runs the `verify:` command of a handoff.

`setup` and `verify` run with the git guard on, as a session does. The guard sets `GIT_CONFIG_COUNT`
and the entries after it. A test that makes git repositories must clear every `GIT_CONFIG_*` entry
first. Otherwise the guard overrides the settings of its scratch repositories.

No `HANDOFF_*` variable of the owner's shell reaches `setup`, the session or `verify`. Only the runner
uses them, to find the board. A `verify` that tests a handoff CLI would otherwise write to that board.

A file that `setup` leaves in the worktree, and that git does not ignore, makes each handoff ISSUES.
`verify` could use such a file, so the runner counts it as unsaved. Add it to `.gitignore`.

The same holds for the cache of a test tool, such as `__pycache__/`. A review that leaves such a file
changed the worktree, so its verdict does not count. The ledger names the file.

## The judge rule

`judges` lists the paths that decide if work is good: graders, eval cases with their bars, and
`verify-*.sh`. A change that edits an existing judge can still be right, but a run cannot approve it.
The handoff becomes ISSUES and waits for the owner. A new file is not an edit. When a fix session changes
a judge that the build added, that is an edit.

**Put the file that defines `verify` in `judges`.** It is `package.json` when `verify` is
`pnpm run ci`, and it is a `Makefile` when `verify` is `make check`. A session that edits that file
could make `verify` pass. The runner has no list of such files, so you add it.

`frozen` lists the paths that a run never builds on. A change to one, new file or not, makes the
handoff ISSUES. In a workspace or repository file, both lists add to the defaults. In the home
file, they replace the defaults:

| List     | Defaults                                                           |
| -------- | ------------------------------------------------------------------ |
| `judges` | `harness/**/grade*.py`, `harness/**/evals/**`, `**/verify-*.sh`    |
| `frozen` | `skills/sdlc/run-afk/**`, `**/afk.json`, `.claude/**`, `.husky/**` |

A pattern must match the whole path. `*` also crosses `/`, and the match is case-sensitive.

## Keep the review cold

A memory plugin adds its notes at the start of each session. The review then reads what the build
session thought of its own work, so it does not start cold. List such a plugin in `~/.agents/afk.json`:

```json
{ "version": 1, "reviewPluginsOff": ["claude-mem@thedotmack"] }
```

- An entry is `NAME@MARKETPLACE`, as `enabledPlugins` in the Claude Code settings spells it. Claude Code
  ignores a name that it does not know, so check the spelling.
- The plugin is off in a review session and in a retro session. A build and a fix session keep it.
- Do not list a plugin that guards credentials or commands. The review runs without it.
- The plan prints the list in the line that starts with `Plugins off in a review`.

## The keys

| Key                            | Default                                  | Effect                                                                                                                                                                                                                                                                     |
| ------------------------------ | ---------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `limits.session.stopAtPercent` | 80                                       | No new session starts at or above this use of the session window                                                                                                                                                                                                           |
| `limits.session.onReach`       | `wait`                                   | `wait` for the reset inside `hours`, or `stop`                                                                                                                                                                                                                             |
| `limits.weekly.stopAtPercent`  | 60                                       | The run stops at this use of any weekly row that applies                                                                                                                                                                                                                   |
| `limits.weekly.maxRunPercent`  | 15                                       | The run stops when the week rose by this many points since it began                                                                                                                                                                                                        |
| `limits.hardStopPercent`       | 95                                       | A running session ends when any row reaches this. The runner checks every 300 seconds, so the end can come up to five minutes late, and 30 seconds more for the stop                                                                                                       |
| `limits.usdPerSession`         | 10                                       | Passed as `--max-budget-usd`. An estimate, not a bill. Claude Code checks it after each response, so a session can pass it by [one full call](https://github.com/anthropics/claude-code/issues/100111)                                                                     |
| `limits.usdPerRun`             | none                                     | A ceiling on every account: no session starts when the spend plus `usdPerSession` is above it. Required when the account has no plan limits, such as an API key                                                                                                            |
| `limits.agentsPerSession`      | 20                                       | Sub-agents that one session may start. A bigger plan is refused                                                                                                                                                                                                            |
| `limits.handoffs`              | 3                                        | Handoffs that one run may start. The fixes that a retro picks count too                                                                                                                                                                                                    |
| `limits.minutesPerSession`     | 180                                      | A longer session, `setup` or `verify` is ended                                                                                                                                                                                                                             |
| `limits.hours`                 | 10                                       | No session starts after this                                                                                                                                                                                                                                               |
| `limits.fixRounds`             | 1                                        | Rounds of a fix session and a new review for each handoff, 0 or more. A handoff uses at most `2 + 2 × fixRounds` sessions                                                                                                                                                  |
| `models.build`                 | `claude-sonnet-5-5` high                 | The model and the effort of a build and of a fix session                                                                                                                                                                                                                   |
| `models.review`                | `claude-opus-5-6` high                   | The model and the effort of a review session                                                                                                                                                                                                                               |
| `models.retro`                 | `claude-opus-5-6` high                   | The model and the effort of the retro session. Only a run with `--retro` uses it                                                                                                                                                                                           |
| `branches.run`                 | `wip/afk-{run}`                          | The name of the run branch. It must hold `{run}` and match no protected pattern                                                                                                                                                                                            |
| `branches.protected`           | `main`, `master`, `develop`, `release/*` | Branches that a run never moves. The default branch of the remote is added when the clone records `origin/HEAD`. Run `git remote set-head origin --auto` to record it. Without it, that branch is protected only when a pattern matches it. The plan prints the final list |
| `reviewPluginsOff`             | none                                     | Plugins that a review or a retro session starts without. A list in a workspace file adds to the one it finds. See above                                                                                                                                                    |
| `setup`, `verify`              | none                                     | See above                                                                                                                                                                                                                                                                  |

**A list in the home file replaces the default.** This holds for `branches.protected`, `judges`,
`frozen` and `reviewPluginsOff`. A list in a workspace or repository file adds to the list that it finds. So a home list must
repeat each default that you want to keep, or the default is gone. The same file may set a lower limit
and nothing else changes.

A percent is a whole number from 1 to 95. A session does not start when the current use plus the
median of past sessions passes a ceiling. The plan shows that median, or `unknown`.

A weekly limit can belong to one model. The build and the review can use two models, so the runner checks
each session against the rows of its own model.
