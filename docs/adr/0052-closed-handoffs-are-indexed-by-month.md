---
status: accepted
date: 2026-12-30
---

# Closed handoffs are indexed by month

A section index listed every closed handoff in one table. On a board in daily use, that table was 91% of
the file, and every claim and release rewrote it and committed it. The owner wanted closed work out of the
way, grouped by month, and still easy to find.

## Decision

**Each month of closed work has its own generated file.** It sits in `archive/`, beside the handoffs that it
lists. The section index holds one line for each month.

**No handoff moves.** The CLI, the hooks and existing links find a closed handoff by its path in `archive/`.

**A month index has no generation time, and is written only when its content differs.** A claim then changes
none of them. This keeps the promise of
[ADR 0019](0019-a-lease-commit-touches-only-its-group-and-a-lost-race-retries.md): a lease commit carries
only what it changed.

**The children of a closed bundle follow the bundle, in its month.** The bundle is what a reader looks for,
and a child read alone has lost its context. Until the bundle closes, a closed child is in its own month.

**An empty month keeps its file.** Reopening the last handoff of a month leaves nothing to list. The CLI
deletes no board file, so the file stays and says that the month is empty.

**Another program reads the board as JSON, never from the tables.** `list`, `show` and `search` print one
object with a `schema` number. A change that breaks a reader moves that number, so the tables stay free to
change.

## Considered options

- **A folder for each month.** Rejected. Every lookup by path in the CLI and the hooks would change, and
  existing links to closed handoffs would break.
- **No list of closed work, and search alone.** Rejected. The web view of a board would then show no closed
  work at all.
- **Months by `updated` alone.** Rejected. A later edit of a closed handoff would move it to another month.

## Consequences

- Two machines can create the same month index before either one pushes. Git refuses to
  write over an untracked file, so the catch-up takes the copy of the remote first. The rebuild then adds
  the local rows.
- Every place that knows an index by its name also knows a month index. These are the lease commit, the
  catch-up, the edit gate and the board detector.
  - _2027-01-02:_ the mirror workflow was missing from that list. On a board with no sections, its index
    step committed `INDEX.md` without the month files that it links. The step now commits both.
- One process reads all closed handoffs, where each one needed several before.
- An existing board needs no migration. Its first index run writes the files.
