---
status: accepted
date: 2026-12-18
---

# A debug session runs under a handoff, and its ledger is Ruled out

`x442-debug` combines the strongest parts of three upstream debug skills. One of them keeps a
ledger of every run, and checks each new hypothesis against all earlier runs. In the upstream
skill that ledger lives in the conversation. A compaction loses it, and the next session tests a
disproved theory again.

The board already has an append-only section for approaches that failed: `## Ruled out`
([ADR 0012](0012-context-returns-after-compaction-and-ruled-out-is-not-schema.md)). On Claude Code the session-start hook re-injects
it after a compaction.

## Decision

**A debug session runs under a handoff.** When the repo has a board, the session uses the handoff
it holds for the bug, or files one and claims it. This applies the `run-handoff` rule that every
bug becomes a handoff.

**The ledger lives in the handoff.**

- A run that rules a hypothesis out becomes one `## Ruled out` line at once.
- Runs that support a hypothesis stay in the conversation. Their summary goes in
  `## Current state` at each checkpoint, which keeps `## Ruled out` short.
- The command that goes red on the bug goes in `## Verify`.
- The close names the regression test as `verified_by`. The test failed before the fix commit and
  passes after it.

**Without a board, the same steps run.** The ledger stays in the conversation, and the skill says
once that it does not survive compaction.

## Considered and rejected

- **Board-optional.** Write to `## Ruled out` only when the session already holds a handoff. It is
  lighter for a small bug, but a session that holds no handoff loses its ledger at compaction. That
  is the failure this decision exists to prevent.
- **Every run in `## Ruled out`.** The section is append-only and is read before each hypothesis.
  Runs that rule nothing out would bury the lines that matter.

## Consequences

- A bug whose cause and fix are both clear before any run needs no debug session, and so no
  handoff.
- The skill needs no change to the handoff CLI. It uses `new`, `claim`, `checkpoint` and `release`.
- Gemini CLI, Copilot CLI and Antigravity do not re-inject `## Ruled out` after a compaction. There
  the session reads it again by hand, as `run-handoff` says.
