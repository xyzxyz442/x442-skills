---
name: x442-run-afk
description: Use when the owner will be away and wants approved handoffs built alone — "work on this while I sleep", "run this AFK", "run the handoffs unattended", "what happened in the run". Checks the handoffs, shows the plan with each refusal explained, prints the command for the owner to type, and after the run reads the report on the board and sends each handoff to review. Never starts a run, merges or closes work. Chains after run-handoff.
---

# x442-run-afk

An **AFK run** builds approved handoffs while the owner is away from the keyboard. The runner
`scripts/run-afk.py` starts one fresh `claude -p` session for each handoff, one at a time. It runs
`verify` itself, gives each handoff one word, and files a **run report** on the board.

The skill has three parts: prepare the run, start it, and return from it. The owner keeps two
gates: the yes before the run, and the review and the merge after it.

## When to use

- The owner names handoffs on the board and wants them built while nobody watches.
- The owner comes back and asks what a run did.

Do not use it for work with a person present: use [`run-handoff`](../../engineering/run-handoff/SKILL.md).
Do not use it to build a bundle in parallel from this session: use
[`swarm-handoff`](../swarm-handoff/SKILL.md).

## Rules that never bend

- **The agent never starts a run.** It prints the command. The owner types it and then types `yes`.
- **A run never merges, never pushes the repository and never closes a handoff.** It hands each
  handoff back with `--for-review`.
- **The runner is the only writer to the board.** A session gets a brief and returns a result.
- **A gap is never a pass.** A PASS in this slice still says `no AFK review yet`.
- **Never fix a refusal for the owner by editing the config of the run.** Name the cause and the
  file. The owner decides.

## Before you start

Check these once. If one fails, name the skill that fixes it and stop.

- The repository has a handoff board: `x442-setup-handoff`.
- `.agents/delegate/worker.md` holds `The AFK contract`: `x442-setup-delegate-agent`.
- Claude Code is 2.1.259 or later, and `python3` runs.

In the commands below, `SKILL_DIR` is the folder of this skill and `REPO` is the target repository.
`ID1` and `ID2` stand for the handoff ids of the owner, one or more.

## Step 1 — Prepare

1. Name the handoffs with the owner. An id is a handoff or a bundle. A bundle stands for its open
   children that nobody leased.
2. Open each handoff. `## Context`, `## Where` and `## Verify` must hold text.
3. Check `## Verify`. It needs one box for each check, as a list line: `- unit — how to check it`.
4. Check that `REPO/.agents/afk.json` sets `verify`. When the file is missing, add it. See below.
5. Run the plan. It writes nothing and starts nothing:

```bash
python3 -I SKILL_DIR/scripts/run-afk.py --repo REPO plan ID1 ID2
```

6. Read the plan with the owner. Explain each refusal with the table below.

### Add `.agents/afk.json` to a repository

The repository decides how a change is proved, so the owner approves this file. It holds these keys:

```json
{
  "version": 1,
  "setup": "pnpm install --frozen-lockfile",
  "verify": "pnpm run ci",
  "judges": ["checks/baseline.json"],
  "frozen": ["scripts/ci.sh"]
}
```

- `verify` is the command that proves a change. The runner runs it in each worktree. Its exit code
  decides the word, and the words of the session do not.
- `setup` runs first in each new worktree, such as an install. Leave it out when none is needed.
- `judges` lists paths that decide if work is good, such as graders and baselines. A change to an
  existing judge makes the handoff ISSUES.
- `frozen` lists paths that a run never builds on. A change to one makes the handoff ISSUES.
- A lower layer can only tighten the limits. `branches.run` must hold `{run}`. A file inside a git
  work tree may not set it, and may not set `models`.

[references/config.md](references/config.md) lists every key, its default and the layers.

A handoff with a `plan:` is built from it. Without one, the build session writes a short plan first
and commits it. The plan shows `unknown` for any number that no earlier run measured. It never
guesses one.

### What the plan checks

The preflight REFUSES the whole run when one of these fails. The plan prints each cause in this
wording.

| The plan prints                        | The cause                                      | The owner can                                   |
| -------------------------------------- | ---------------------------------------------- | ----------------------------------------------- |
| `claude is not on PATH`                | no Claude Code                                 | install it, or fix `PATH`                       |
| `is older than 2.1.259`                | the version is too old                         | update Claude Code                              |
| `the usage cannot be read`             | `/usage` failed, so no limit is known          | run `usage`, sign in again, try again           |
| `limits.usdPerRun must be set`         | the account is an API key, with no plan limits | set `limits.usdPerRun` in `~/.agents/afk.json`  |
| `is not on AC power`                   | the Mac runs on its battery                    | plug it in                                      |
| `verify is not set`                    | no `verify` in any `afk.json`                  | add `verify` to `REPO/.agents/afk.json`         |
| `The AFK contract`                     | `worker.md` is old                             | run `x442-setup-delegate-agent` again           |
| `another run holds the lock`           | a run of this repository is alive              | wait for it, or run `stop`                      |
| `the guard cannot read the repository` | git failed on the branch snapshot              | run `git status` in `REPO`, repair what it says |
| `the repository has no commit`         | nothing to branch from                         | make a first commit                             |

An account whose `apiKeySource` is not `none` counts as an API key. It has no plan limits, so
`limits.usdPerRun` is required.

The plan also lists each handoff that it leaves out, under `Refused`, and each one that it cannot
start.

| The plan prints                       | The cause                                 | The owner can                                |
| ------------------------------------- | ----------------------------------------- | -------------------------------------------- |
| `restricted`                          | a run never builds a restricted handoff   | build it with a person present               |
| `leased by`                           | another session holds the lease           | wait until that session hands it back        |
| `waits for review`                    | earlier work still waits for a review     | review it first with `x442-review-handoff`   |
| `status is`                           | the handoff is not open                   | reopen it, or leave it out                   |
| `empty section: Verify`               | a section has no text                     | write it; the same for `Context` and `Where` |
| `over the limit of`                   | more handoffs than `limits.handoffs`      | raise it in `~/.agents/afk.json`, or split   |
| `sub-agents, and agentsPerSession is` | the plan is bigger than one session holds | split the plan, or raise `agentsPerSession`  |
| `BLOCKED, no session: waits on`       | a dependency is not `done` on the board   | close the dependency first                   |

In this slice a dependency counts only when the board says `done`. Work that still waits for review
is not met, so a run never builds on work that the owner has not seen.

Done when the plan prints no `REFUSES` block, and each handoff that the owner wants is in the list.

## Step 2 — Start

Print the command. Do not run it:

```bash
python3 -I SKILL_DIR/scripts/run-afk.py --repo REPO run ID1 ID2
```

The yes needs a person at a terminal, and a session of an agent has none. The runner prints the plan
again, asks for `yes`, and starts only on that word. In a pipe or an agent session it exits with
`run-afk needs a person at a terminal`.

Tell the owner:

- Leave the lid open and keep the Mac on power. `caffeinate` keeps it awake, but a closed lid can
  still put it to sleep.
- To stop after the current session, run `stop` in another terminal:

  ```bash
  python3 -I SKILL_DIR/scripts/run-afk.py --repo REPO stop
  ```

- To stop at once, press Ctrl-C. The runner ends the session and still writes the report.
- Read the limits at any time with `usage`:

  ```bash
  python3 -I SKILL_DIR/scripts/run-afk.py --repo REPO usage
  ```

Done when the owner has the command. The skill ends there.

## Step 3 — Return

Do this with the owner present.

1. Read the report. The run prints its board doc, such as `afk-2026-12-26-handoff`. A copy is in
   `~/.agents/afk/runs/RUN/report.md`. Read the doc with `handoff show` on the board.
2. Read the first line. A report that starts with `Stopped early` says why the run ended.
3. Take the open calls and each BLOCKED handoff first. These need the owner's decision.
4. Run [`x442-review-handoff`](../review-handoff/SKILL.md) for each handoff, a PASS too.
5. Merge only the branches that the owner accepts and asks you to merge, in `depends_on` order. Run
   the repository's own merge gate first.
6. Close each accepted handoff with evidence, as [`run-handoff`](../../engineering/run-handoff/SKILL.md)
   says.

[references/report.md](references/report.md) says what each word means and how the report reads.

A run that crashed leaves a ledger and no board doc. Write the report again and file it:

```bash
python3 -I SKILL_DIR/scripts/run-afk.py --repo REPO report RUN
```

A row that says `THE LEASE IS STILL HELD` names a handoff that the runner could not hand back.
Release it by hand with the handoff CLI, then review it.

Done when each handoff of the report is merged, rejected or waiting, and the owner knows which.

## Limits of the guard

The guard stops mistakes. It is not a sandbox. A program that means to get around it can.

- Each session gets deny rules for `git push`, `gh pr`, `gh release` and package publishing.
- A git hook lets a session move only its own branch, and refuses every push of the repository.
  A rewrite of each remote URL stops `git push --no-verify`.
- The runner compares the protected branches after each session. A change stops the run, and the
  report starts with it.

Known gaps:

- `git send-pack` pushes without the hook and without the rewrite.
- A remote with an explicit `pushurl` is not rewritten.
- `git -c core.hooksPath=...` replaces the hook folder of the session.
- A SIGKILL of the runner skips its clean-up. The USD cap still bounds the session.
- A server-side hook of another local repository does not run in a session.

## What this slice does not do

- No review session: the run gives a PASS only on its own `verify` and the evidence.
- No run branch: each work branch starts from the checkout, so a dependent waits for a human merge.
- No merge, and no close of a handoff.
- No retro.

## Red flags

| You think                                       | Do this                                                  |
| ----------------------------------------------- | -------------------------------------------------------- |
| "I can start it, the owner said go."            | Print the command. The yes needs a person at a terminal. |
| "The plan refuses one thing. I fix the config." | Name the cause and the file. The owner decides.          |
| "The report says PASS, so I merge."             | A PASS says `no AFK review yet`. Review first.           |
| "The owner is back, so I skip the open calls."  | Take the open calls and BLOCKED handoffs first.          |
| "A GAP is almost done."                         | A GAP is a gap. Read the branch and the report note.     |
