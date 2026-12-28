---
status: accepted
date: 2026-12-28
---

# An AFK retro files its own picks, and the owner merges

[ADR 0047](0047-an-unattended-run-starts-from-one-yes-and-never-merges.md) lets a run build handoffs that
the owner named. The owner also wants a run that learns. It finds repeated mistakes, picks a fix for each,
and builds it. In an attended retro, a person picks. In a run, nobody is there to pick.

So a run with `--retro` does two things that no run did before. It writes new handoffs, and it builds work
that no person has read. This record says what stands in for the missing pick.

## Decision

**The yes to `--retro` covers the picks, up to a number that the plan prints.** The number is
`limits.handoffs` less the handoffs of the run. With no free slot, the plan refuses `--retro`. Each pick
says on the board that no person picked it. The merge gate stays with the owner, for every pick.

**The runner makes the evidence and checks the answer. The session only judges.** The runner runs the
evidence script and gives the session the digest as a file. The session returns one JSON answer and may
change nothing. The runner writes the digest again from memory before the check, so an edited file cannot
add a key. A change in the worktree of the session voids its answer. A change in the main checkout goes
into the report and voids nothing, because the owner or another session can make it too.

**An answer with one defect files nothing.** No second session repairs it. The run stops with the reason, and
the next retro reads the same evidence.

**All text of the retro passes the secret scan of the board before the first write.** One match means that
nothing is filed. The CLI does not scan a standalone doc, so the runner calls `handoff scan`.

**The record is filed before the picks.** When the filing of a pick then fails, its prediction names a
handoff that does not exist. The next retro scores it `not merged`, and the evidence returns.

**A pick that needs a frozen path is filed and not built.** The runner decides this from the paths in the
pick, and the word of the session does not count. A pick can name one path and its build can change
another. When a build changes a frozen path, the handoff becomes ISSUES. So a run never merges a change
to its own runner, config or guard.

**Each pick makes a prediction, and the next retro scores it.**

- `done` on the board stands for merged. The board closes a handoff only with evidence, after the merge.
- The clock starts when the fix is done. A fix that waits two weeks for its merge still gets its full time.
- The script gives `held`, `too early` and `not merged`. The session can only change a word to `failed`,
  and it must cite a key with a date after the fix.

## Considered and rejected

- **The owner picks from a list before the run.** Then the run needs a retro session first, and the owner
  must wait for it. An attended retro already does this.
- **A second session that repairs a bad answer.** It costs more, and it can make the text fit the check in
  place of the evidence.
- **A pick that changes the text of a skill in place.** Then a change has no review and no handoff.
- **The session files its own picks.** It has no lease, and the guard keeps it away from the board.

## Consequences

- A bad pick costs up to `2 + 2 × fixRounds` sessions before the owner sees it. A lower `limits.handoffs`
  bounds that.
- One forgotten digest key does not void a retro. It goes to the watch list, and the report counts it.
- A prediction closes only when the owner closes its fix. Fixes that wait on the board stay `not merged`.
- A run cannot improve the runner itself. That work needs the owner present.
