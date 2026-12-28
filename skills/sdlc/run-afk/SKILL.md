---
name: x442-run-afk
description: Use when the owner will be away and wants approved handoffs built alone — "work on this while I sleep", "run this AFK", "run the handoffs unattended", "what happened in the run". Checks the handoffs, shows the plan with each refusal explained, prints the command for the owner to type, and after the run reads the report on the board and sends each handoff to review. Never starts a run, merges into your branches or closes work. Chains after run-handoff.
---

# x442-run-afk

An **AFK run** builds approved handoffs while the owner is away from the keyboard. The runner
`scripts/run-afk.py` takes one handoff at a time. It starts a fresh `claude -p` session to build it,
runs `verify` itself, and starts a cold session to review it. A red `verify` or a `fix` verdict gets one
fix round. Work that passes is merged into the **run branch**, `wip/afk-RUN`, so the next handoff can
stand on it. The runner gives each handoff one word and files a **run report** on the board.

A **retro run** ends with a retro, or is a retro alone. It scores the last fixes, picks new ones from
repeated mistakes, files them on the board and builds them. [`x442-run-rsi`](../run-rsi/SKILL.md) is an
alias that the owner types for a retro alone.

The skill has three parts: prepare the run, start it, and return from it. The owner keeps two
gates: the yes before the run, and the review and the merge after it.

## When to use

- The owner names handoffs on the board and wants them built while nobody watches.
- The owner wants the skills or the repository to improve from its own mistakes: use a retro run.
- The owner comes back and asks what a run did.

Do not use it for work with a person present: use [`run-handoff`](../../engineering/run-handoff/SKILL.md).
Do not use it to build a bundle in parallel from this session: use
[`swarm-handoff`](../swarm-handoff/SKILL.md).

## Rules that never bend

- **The agent never starts a run.** It prints the command. The owner types it and then types `yes`.
- **A run merges only into its own run branch, never into a protected one.** It never pushes the
  repository and never closes a handoff. It hands each handoff back with `--for-review`.
- **The runner is the only writer to the board.** A session gets a brief and returns a result.
- **A gap is never a pass.** A review that did not finish is a gap.
- **The AFK verdict is input.** The owner still reviews each handoff, a PASS too.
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

6. Read the plan with the owner. Explain each refusal with the file below.

For a retro run, add `--retro`. Put the ids before it when the run builds handoffs first. This is the plan
of a retro alone, with no handoff to name:

```bash
python3 -I SKILL_DIR/scripts/run-afk.py --repo REPO plan --retro
```

Tell the owner what the yes to `--retro` covers. The retro may pick as many fixes as there are free
slots, which is `limits.handoffs` less the handoffs of the run. The run then builds them, and no person
has seen them before. The plan prints this number and the highest number of sessions. For a small first
run, offer `--handoffs 1` on `plan` and on `run`. It lowers `limits.handoffs` for that command only.

### Add `.agents/afk.json` to a repository

The repository decides how a change is proved, so the owner approves this file. It holds these keys:

```json
{
  "version": 1,
  "setup": "pnpm install --frozen-lockfile",
  "verify": "pnpm run ci",
  "judges": ["checks/baseline.json", "package.json"],
  "frozen": ["scripts/ci.sh"]
}
```

- `verify` is the command that proves a change. The runner runs it in each worktree. Its exit code
  decides the word, and the words of the session do not.
- `setup` runs first in each new worktree, such as an install. Leave it out when none is needed.
- `judges` lists paths that decide if work is good, such as graders and baselines. A change to an
  existing judge makes the handoff ISSUES. Cover the file that defines `verify`, such as
  `package.json` or a `Makefile`. A session that edits that file could make `verify` pass.
- `frozen` lists paths that a run never builds on. A change to one makes the handoff ISSUES.
- A lower layer can only tighten the limits. `branches.run` must hold `{run}`. A file inside a git
  work tree may not set it, and may not set `models` or `reviewPluginsOff`.
- `reviewPluginsOff` turns plugins off in a review session. When the owner uses a memory plugin, offer to
  list it in `~/.agents/afk.json`. Otherwise the review reads the notes of the build session.

[references/config.md](references/config.md) lists every key, its default and the layers.

A handoff with a `plan:` is built from it. Without one, the build session writes a short plan first
and commits it. The plan shows `unknown` for any number that no earlier run measured. It never
guesses one.

### What the plan checks

`plan` starts no build session and writes nothing. It does call `claude --version` and `/usage`, and
`/usage` costs 0 turns and 0 USD.

The preflight REFUSES the whole run when a check fails. These are the checks:

- Claude Code is on `PATH` and is version 2.1.259 or later.
- `/usage` can be read. An account with no plan limits and `apiKeySource` other than `none` counts
  as an API key, and then `limits.usdPerRun` is required.
- The Mac is on AC power, and the power source can be read.
- `verify` is set, and `.agents/delegate/worker.md` holds `The AFK contract`.
- No other run holds the lock, the guard can read the branches, and the repository has a commit.
- The run branch can be made: its name matches no protected pattern, and no branch is in its way.
- With `--retro`: the skill [`x442-retro`](../retro/SKILL.md) is installed beside this one, a slot is
  free, the board CLI has `handoff scan`, and the evidence can be read.

The plan also shows the highest number of sessions, the models, and how often `verify` runs. A handoff
gets a build and a review, and each fix round adds a fix and a review.

The plan also prints the protected branches. When the clone records no default branch for the remote,
it says so. That branch is then protected only when a pattern in the list matches it. Run
`git remote set-head origin --auto` to record it.

[references/refusals.md](references/refusals.md) lists every cause that the plan or the run can print,
in the words of the plan. Each cause has what the owner can do. The list covers a refusal of the
whole run, a refusal of one handoff, and a handoff that the run cannot start. Explain each line of the plan
from that file. A dependency is met when the board says `done`, or when this run merged it. The plan
then prints `starts only when ID passes`.

Done when the plan prints no `REFUSES` block, and each handoff that the owner wants is in the list.

## Step 2 — Start

Print the command. Do not run it:

```bash
python3 -I SKILL_DIR/scripts/run-afk.py --repo REPO run ID1 ID2
```

For a retro alone, print this one. With handoffs, put `--retro` after their ids:

```bash
python3 -I SKILL_DIR/scripts/run-afk.py --repo REPO run --retro
```

The yes needs a person at a terminal, and a session of an agent has none. The runner prints the plan
again, asks for `yes`, and starts only on that word. In a pipe or an agent session it exits with
`run-afk needs a person at a terminal`.

Tell the owner:

- Leave the lid open and keep the Mac on power. `caffeinate` keeps it awake, but a closed lid can
  still put it to sleep.
- Do not commit on a protected branch while the run goes on, and do not check out or move the run branch.
  Each of these stops the run.
- To stop after the current session, run `stop` in another terminal:

  ```bash
  python3 -I SKILL_DIR/scripts/run-afk.py --repo REPO stop
  ```

- To stop at once, press Ctrl-C. The runner sends SIGTERM to the session and kills it after 30
  seconds if it still runs. Then it writes the report. A second Ctrl-C skips the wait.
- A hard stop is not at once. The runner reads the usage every 300 seconds during a session.
  A session can run up to five minutes past the hard stop.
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
4. After a retro run, read `### Retro`. See "Read the retro" below.
5. Run [`x442-review-handoff`](../review-handoff/SKILL.md) for each handoff, a PASS too. The line
   `AFK review verdict` in `## Current state` is input. The owner decides.
6. Bring back the work that the owner accepts, as the next section says. Merge only when the owner asks.
7. Close each accepted handoff with evidence, as [`run-handoff`](../../engineering/run-handoff/SKILL.md)
   says.
8. Hand each rejected handoff back with its findings.

[references/report.md](references/report.md) says what each word means and how the report reads.

### Read the retro

The report names the **retro record** on the board. Open it with `handoff show`.

- **Scores.** Check each `held` and each `failed` with the owner. A `failed` fix came back, so its class
  should have a new pick at a higher level.
- **Built picks.** Review them as the other handoffs. Ask one question more: is this class worth a fix?
  No person picked it.
- **Filed picks.** They hold no lease and wait for the owner, because each one needs a frozen path or a
  decision. The owner keeps it, or closes it.
- **Items that were not judged.** The next retro reads them again from the watch list.

A retro that gave no usable answer files nothing and stops the run. The next retro reads the same
evidence. The clock of a prediction starts when its fix is closed as done, so close each fix that the
owner merges.

### Bring back the accepted work

The report holds the values. `Run branch:` names the run branch and `START`, the commit that the run
started from. The part `### Branches` gives `BRANCH` and `BASE` for each handoff.

**The owner accepts all merged work.** Switch to the run branch, and run the merge gate of the repository
there. Then go back to the branch that takes the work, and merge:

```bash
git -C REPO merge --no-ff wip/afk-RUN
```

**The owner rejects some of it.** Never merge a work branch then. It holds the work below it, so the
rejected work comes back with it. Copy only the accepted work onto a new branch:

1. Make the branch from the start commit:

   ```bash
   git -C REPO switch --create wip/return-RUN START
   ```

2. Leave out each handoff that depends on a rejected one.
3. Copy each accepted handoff, in the order of the report:

   ```bash
   git -C REPO cherry-pick BASE..BRANCH
   ```

4. On a conflict, stop and show it to the owner. `git cherry-pick --abort` goes back.
5. Run the merge gate on the new branch, and merge it in place of the run branch.

An ISSUES handoff is not in the run branch. When the owner accepts one, use the same steps. When the run
merged work and the owner rejects none of it, start the new branch from `wip/afk-RUN`, not from `START`.

### After a crash

A run that crashed leaves a ledger and no board doc. Write the report again and file it:

```bash
python3 -I SKILL_DIR/scripts/run-afk.py --repo REPO report RUN
```

A row that says `THE LEASE IS STILL HELD` names a handoff that the runner could not hand back.
A crashed run hands back nothing, so its leases stay too. Only the session that holds a lease can
release it. After a crash that session is gone. The lease then ends after the TTL of the board,
which is `ttlHours` in the `handoff.json` of the board, 4 hours by default. `handoff list` then
marks it stale, and the plan no longer refuses the handoff. Review the handoff after that.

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

## What a run does not do

- No merge into a branch of the owner, and no close of a handoff.
- No merge of a change to its own runner, config or guard. A retro files such a fix for the owner. When
  a build changes one of these paths, its handoff becomes ISSUES.
- No second try for a retro answer with a defect.

## Red flags

| You think                                       | Do this                                                  |
| ----------------------------------------------- | -------------------------------------------------------- |
| "I can start it, the owner said go."            | Print the command. The yes needs a person at a terminal. |
| "The plan refuses one thing. I fix the config." | Name the cause and the file. The owner decides.          |
| "The report says PASS, so I merge."             | The AFK verdict is input. Review with the owner first.   |
| "One is rejected, so I merge the other branch." | That branch can hold the rejected work. Cherry-pick.     |
| "The owner is back, so I skip the open calls."  | Take the open calls and BLOCKED handoffs first.          |
| "A GAP is almost done."                         | A GAP is a gap. Read the branch and the report note.     |
