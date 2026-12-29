# The words and the report

The runner gives each handoff one word. The first row of this table that matches wins.

| Word        | The handoff has                                                                                                                                  |
| ----------- | ------------------------------------------------------------------------------------------------------------------------------------------------ |
| BLOCKED     | a dependency that is not `done` and not merged in this run, or a result that the worker calls `blocked`                                          |
| GAP         | a session that ended on an error, a time limit or a stop; no commit; or no usable result                                                         |
| ISSUES      | a `verify` that did not run or is still red after the last fix round                                                                             |
| BLOCKED     | the AFK review says `rework` or `reject`                                                                                                         |
| ISSUES      | the AFK review still says `fix` after the last fix round                                                                                         |
| GAP         | no usable verdict: the review did not finish, it changed the worktree or a guard hook, or a fix session changed nothing                          |
| ISSUES      | one cause from the list below                                                                                                                    |
| PASS        | a green `verify`, an AFK review that says `ship`, evidence that names each box, no open call and no judge changed. The work is in the run branch |
| NOT STARTED | nothing yet: the run ended before the handoff came up                                                                                            |

The causes of ISSUES, in the order that the runner checks them. The note of the handoff names the
first one that holds:

1. The worker left an open call. That is a choice the handoff does not settle. The prompt sends any
   other doubt to `What changed`, which the board shows and which stops nothing.
2. The worker reports `partial`.
3. The evidence does not name a box of `## Verify`.
4. A judge or a frozen path changed, or the session changed a guard hook. Also an uncommitted file
   that `verify` could use, or a worktree that is not on the work branch.
5. The run branch cannot take the work. It moved, or it is checked out in a worktree. Or the work branch
   holds a commit that `verify` did not see. Or it does not start from the run branch.
6. The board refused the text of the worker, or the run lost its lease and the board took no text.
   The row says which. The branch and the worktree hold what the worker wrote.

The causes of GAP are these:

- A session that ended on an error, a time limit, a hard stop or a stop.
- A setup or an export that failed, or a worktree that is gone.
- A protected branch that moved (`branch-moved`), so nothing was checked.
- No commit, or a brief copy that is missing or unusable.
- A runner error while it closed the handoff.

A GAP after a time limit or a hard stop can leave uncommitted work in the worktree. Read the
worktree before you discard the handoff.

- **The exit code of `verify` decides.** The words of the session do not.
- **The AFK review is input.** Each handoff still needs the owner's review.
- **The verdict and the findings are on the board, in `## Current state` of the handoff.** The line starts
  with `AFK review verdict`. The report gives only the word of the handoff.
- **A denied call alone changes no word.** The report lists each denied call under `Denied`.
- **A handoff that is not PASS does not stop the run.** Its dependents become BLOCKED. Two GAP
  results in a row stop the run.
- **A gap is never a pass.** When a review does not count because it changed something, the note still
  names its answer, such as `(fix, findings 1)`. The findings are in the `structured_output` of the last
  `result` line of `session.jsonl`, in the review folder of the run. Read them before you decide.

## The report

The report is a standalone board doc, such as `afk-2026-12-26-handoff`. A second run on one day takes
another name. The
runner writes it from its ledger with no LLM call, so `run-afk.py report RUN` can write it again.

```text
Stopped early — REASON                      only when the run ended early
AFK run RUN — 4 handoffs, 3 sessions, finished: queue empty
Started DATE, ended DATE
Limits: session 41 -> 44 %, week 14 -> 15 %
Run branch: wip/afk-RUN (2 merged), started from COMMIT

| Word | Handoff | Branch | Note |
| ---- | ------- | ------ | ---- |
| PASS | ID — TITLE | feature/ID | verify is green and the AFK review says ship; merged into the run branch |

### Retro             only in a retro run: the record, each score and each pick
### Open calls        each call of a worker, with its handoff
### Denied            each call that the guard or a rule refused
### Branches          the work branch, its base commit, and `merged` or `not merged`
### Judges, frozen paths and unsaved files
### Sessions          cost, turns, sub-agents, minutes and the use before and after
### Left out          each handoff that the plan refused
### Worktrees         the folder name of each worktree
### Notes
```

- A part with nothing in it is left out, except `Denied`.
- The note of a handoff gives the reason of its word.
- `Stopped early` names the reason: a hard stop, the time limit, two GAP results in a row, a stop
  request, an interrupt, `the retro gave no usable answer`, or `BRANCH moved during the run`. The last one means that a protected
  branch or the run branch changed, and the owner must look at it first.
- `THE LEASE IS STILL HELD` in a note means the runner could not hand the handoff back.
- A line in `Notes` that says a board write did not reach the remote means the CLI kept that write
  on this machine only. Push the board by hand.
- Worker text reaches the report only after the board accepted it. A longer detail stays in the
  ledger, in `~/.agents/afk/runs/RUN/`, a folder that only the owner can read.

## The retro part

```text
### Retro

Record: retro-2026-12-28-handoff
2 items were not judged
- prediction:retro-2026-11-20:1 — held
- ID — TITLE — built, PASS
- ID — TITLE — filed only
```

- A pick that the run built also has its row in the table of words.
- `filed only` means that the pick needs a frozen path or a decision of the owner. Nobody holds a lease on
  it. `filed, and the run ended before its build` means that a limit came first.
- `No record and no pick: REASON` means that the retro filed nothing, and the run stopped there. These
  are the reasons:
  - The session did not end well, or it returned no answer.
  - The session changed the worktree or a guard hook.
  - The answer has a defect, or the secret scan matched a text.
  - A script of the retro skill failed, or the board refused the record.
  - A protected branch moved.
- The defects themselves stay in the ledger, because the board has not scanned their text.
- An item that was not judged is on the watch list of the record.
- `the main checkout changed during the retro session` in `Notes` needs a look at `git status` there. The
  retro may change nothing, but the owner or another session can cause this line too.
- `ID is on the board and has no commit` in `Notes` means that the board refused the commit. Commit the
  doc by hand. A pick with no commit is not built.

## Where a run leaves things

- The board: the report doc, and each handoff handed back with `--for-review`, with its open calls. A
  retro run adds its record and its picks.
- The repository: one branch `feature/ID` and one worktree `REPO-afk-ID` for each handoff that
  started. They stay after the run, because the review reads them. The run branch `wip/afk-RUN` exists
  only when a handoff passed.
- `~/.agents/afk/runs/RUN/`: the ledger, `report.md` and, for each session, its log and settings. The
  folder `retro/` holds the digest that the retro read and the answer that it gave.
- One more worktree, `REPO-afk-retro-RUN`, when a retro session started. It holds no work.
- `~/.agents/afk/locks/`: one lock for each repository. A stale lock is taken over.
