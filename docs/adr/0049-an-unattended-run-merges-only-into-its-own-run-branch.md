---
status: accepted
date: 2026-12-27
---

# An unattended run merges only into its own run branch

[ADR 0047](0047-an-unattended-run-starts-from-one-yes-and-never-merges.md) lets a run build approved
handoffs and says that a run never merges. So a handoff that depends on another one waits for the owner,
and a night builds only the first of two linked handoffs. A PASS also rested on `verify` alone.

The owner allowed a special branch for chained work on 2026-12-25. It is never `develop`, `release/*`,
`main` or `master`, and the list is configurable. This amends ADR 0047, which keeps its other rules.

## Decision

**A cold review decides with `verify`.** After a green `verify`, the runner starts a fresh session that
follows `x442-review-handoff` and returns its verdict as JSON. The session can change nothing. A PASS
needs a green `verify` and the verdict `ship`. A red `verify` or a `fix` verdict gets one fix session, and
then a new `verify` and a new review. A red `verify` goes to the fix session without a review first. A review
that did not finish, or that changed the worktree, is a gap. When the fix session changes nothing, no second
review runs, because it could only disagree with the first one. The handoff is then never a PASS. A memory
plugin can hand the notes of the build session to the review, so the owner lists it in `reviewPluginsOff`.

**The runner merges a PASS into the run branch, and nothing else merges.** The run branch is
`wip/afk-RUN`. The plan refuses a name that matches a protected pattern. The runner makes the branch at
the first merge, so a run where nothing passed leaves none. No protected branch moves, and the
runner still pushes nothing of the repository.

**A merge needs no second `verify`.** Each work branch starts from the tip of the run branch, and the
runner handles one handoff at a time. So the tree that `verify` checked is the merged tree. The runner
proves that before each merge. The run branch must be where the runner left it. The work must descend from
it. The commit must be the one that `verify` saw. The branch moves with `git update-ref REF NEW OLD`, so git
refuses the move when anything else moved it. When the owner moved the run branch or checked it out, the
run stops.

**A dependency is met inside the run when this run merged it.** Work of an earlier run that waits for
review is still not met. A run never builds on work that the owner has not seen, except inside its own run
branch.

**The AFK verdict is input and never the owner's review.** Its line on the board starts with `AFK review
verdict`. An attended review skips a handoff that carries its own `Review verdict — ship` line, so the two
must not look the same. Each handoff still goes back with `--for-review`, and a run closes nothing.

**The owner brings the work back.** When all merged work is accepted, the run branch merges as it is.
When some is rejected, the owner copies each accepted range `BASE..BRANCH` onto a new branch with
`git cherry-pick`. A work branch holds the PASS work below it, so a merge of that branch would
bring back the rejected work too.

## Considered and rejected

- **A merge on a detached `HEAD` with a second `verify`.** The design asked for it. The tree is the
  same one, so the second run proves nothing and can double the time of a night.
- **Work branches that all start from the checkout.** Then a merge of one branch brings only its own
  work. But a dependent cannot stand on its dependency, and two branches can conflict with nobody there.
- **A session that merges.** A session can be wrong about its own work. Only the runner has the evidence.
- **A review on each red `verify`.** A paid review of work that fails its own check finds the same thing.

## Consequences

- A handoff uses at most `2 + 2 × fixRounds` sessions, so a night costs more than with ADR 0047 alone.
- Accepted work that sits on rejected work can conflict in the cherry-pick. The owner solves it, or hands
  the handoff back.
- The run branch and the work branches stay after the run, because the return reads them.
