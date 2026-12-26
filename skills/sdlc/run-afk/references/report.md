# The words and the report

The runner gives each handoff one word. The first row of this table that matches wins.

| Word        | The handoff has                                                                               |
| ----------- | --------------------------------------------------------------------------------------------- |
| BLOCKED     | a dependency that the board does not call `done`, or a result that the worker calls `blocked` |
| GAP         | a session that ended on an error, a time limit or a stop; no commit; or no usable result      |
| ISSUES      | one cause from the list below                                                                 |
| PASS        | a commit, a green `verify`, evidence that names each box, no open call and no judge changed   |
| NOT STARTED | nothing yet: the run ended before the handoff came up                                         |

The causes of ISSUES, in the order that the runner checks them. The note of the handoff names the
first one that holds:

1. `verify` did not run, or it exited with a code other than 0.
2. The worker left an open call.
3. The worker reports `partial`.
4. The evidence does not name a box of `## Verify`.
5. A judge or a frozen path changed, or the session changed a guard hook. Also an uncommitted file
   that `verify` could use, or a worktree that is not on the work branch.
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
- **A PASS says `no AFK review yet`.** This slice has no review session, so each handoff needs the
  owner's review.
- **A denied call alone changes no word.** The report lists each denied call under `Denied`.
- **A handoff that is not PASS does not stop the run.** Its dependents become BLOCKED. Two GAP
  results in a row stop the run.
- **A gap is never a pass.**

## The report

The report is a standalone board doc, such as `afk-2026-12-26-handoff`. A second run on one day takes
another name. The
runner writes it from its ledger with no LLM call, so `run-afk.py report RUN` can write it again.

```text
Stopped early — REASON                      only when the run ended early
AFK run RUN — 4 handoffs, 3 sessions, finished: queue empty
Started DATE, ended DATE
Limits: session 41 -> 44 %, week 14 -> 15 %

| Word | Handoff | Branch | Note |
| ---- | ------- | ------ | ---- |
| PASS | ID — TITLE | feature/ID | verify is green ...; no AFK review yet |

### Open calls        each call of a worker, with its handoff
### Denied            each call that the guard or a rule refused
### Judges, frozen paths and unsaved files
### Sessions          cost, turns, sub-agents, minutes and the use before and after
### Left out          each handoff that the plan refused
### Worktrees         the folder name of each worktree
### Notes
```

- A part with nothing in it is left out, except `Denied`.
- The note of a handoff gives the reason of its word.
- `Stopped early` names the reason: a hard stop, the time limit, two GAP results in a row, a stop
  request, an interrupt, or `BRANCH moved during the run`. The last one means that a protected
  branch changed, and the owner must look at it first.
- `THE LEASE IS STILL HELD` in a note means the runner could not hand the handoff back.
- A line in `Notes` that says a board write did not reach the remote means the CLI kept that write
  on this machine only. Push the board by hand.
- Worker text reaches the report only after the board accepted it. A longer detail stays in the
  ledger, in `~/.agents/afk/runs/RUN/`, a folder that only the owner can read.

## Where a run leaves things

- The board: the report doc, and each handoff handed back with `--for-review`, with its open calls.
- The repository: one branch `feature/ID` and one worktree `REPO-afk-ID` for each handoff that
  started. They stay after the run, because the review reads them.
- `~/.agents/afk/runs/RUN/`: the ledger, `report.md` and, for each session, its log and settings.
- `~/.agents/afk/locks/`: one lock for each repository. A stale lock is taken over.
