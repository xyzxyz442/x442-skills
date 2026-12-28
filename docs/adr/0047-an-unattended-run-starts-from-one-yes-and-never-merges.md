---
status: accepted
date: 2026-12-25
---

# An unattended run starts from one yes and never merges

[ADR 0049](0049-an-unattended-run-merges-only-into-its-own-run-branch.md) amends the merge rule: a run
merges work that passed into its own run branch, and never into a protected one.
[ADR 0050](0050-an-afk-retro-files-its-own-picks-and-the-owner-merges.md) amends what the yes covers: with
`--retro`, it also covers the fixes that the retro picks.

The owner wants approved handoffs built while nobody is at the keyboard. `x442-run-afk` does this
with a runner that starts one fresh `claude -p` session for each handoff and leaves a report on the
board. A run spends paid sessions while the owner is away, so the gates must hold without a person
to watch them.

ADR 0043 rejected a `handoff swarm` command, because the CLI would start LLM calls outside a session
that a person approved. This design keeps that rule. The runner is a script of the skill, and the
handoff CLI does not change.

The owner picked approach B on 2026-12-25: a local runner that starts a fresh session for each step.
A live probe on 2026-12-25 with Claude Code 2.1.352 passed every check that the design needs.

## Decision

**One yes, typed at a terminal, starts a run.** The agent prepares the run and prints the command. The
runner shows the plan, asks for `yes`, and starts only on that word. It exits when it has no terminal.
The yes covers the handoff ids, the ceilings, the `setup` and `verify` commands, and the sub-agents
that a session may start.

**A run never merges and never closes a handoff.** It pushes nothing of the target repository. Each
handoff goes back with `--for-review`, and a PASS says `no AFK review yet`. The owner reviews and
merges after the run.

**The runner owns each board write.** A session gets a brief and returns a result file. The board
pointer and the hooks of a repository can be git-ignored. A new worktree then has neither, and a
session there cannot claim or release. The runner works from the main checkout with one session id
and keeps the leases alive. It removes each `HANDOFF_*` variable from the environment of a session,
of `setup` and of `verify`, so a test suite cannot reach the board. It tries to hand every lease back on every path. The report names a lease
that it could not hand back.

**The `verify` command decides.** The runner runs the `verify` of the repository in each worktree. Its
exit code decides, and the words of the session do not. A change to a judge or a frozen path is ISSUES.

**The report holds no unscanned worker text.** The board scans the text of a coordination handoff but
not the body of a standalone doc. The report holds only fixed phrases, names that the runner made, and
lines that the board accepted. A longer detail stays in the ledger, a private file of the owner.

**The limits come from `/usage`.** Before each session the runner reads the plan limits that
`claude -p /usage` reports. A reading that is missing or null on a subscription stops the run. A number
that no session measured prints as `unknown`, and the runner never guesses one.

**The guard stops mistakes and is not a sandbox.** It has three layers. These are deny rules in the
session, a git hook folder with a push rewrite, and a check of the protected branches after each session.

## Considered and rejected

- **Sessions that claim for themselves.** A new worktree has no board pointer and no hooks. A session
  could not claim, keep alive or release a lease.
- **A cloud schedule (approach C).** It works with the Mac off. It has no local files and cannot run
  the macOS checks, and each run would need its own approval design.
- **One long session with a loop (approach A).** One context fills up, and a crash ends the run.
- **A `handoff run` command in the CLI.** This is the option that ADR 0043 rejected, again.
- **A `--bare` session.** The secret guard is a user-level hook and must run in each session.

## Consequences

- No test makes an LLM call. The unit tests and the harness drive the real runner with a fake
  `claude`. The first paid run is a supervised run that the owner starts, and none has run yet.
- The guard has known gaps: `git send-pack`, a remote with an explicit `pushurl`, `git -c
core.hooksPath=...`, and a SIGKILL of the runner. The `usdPerSession` cap still bounds a session.
- The docs call the `usage_report` shape experimental. If it changes, the runner stops and does not
  guess.
- This slice has no review session, no run branch and no merge. A dependency that the board does not
  call `done` makes a handoff BLOCKED. The next slices add these, each with its own approval.
