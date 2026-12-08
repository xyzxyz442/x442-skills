---
status: accepted
date: 2026-12-08
---

# The secret guard hook timeout covers a stalled machine

The installer wrote the read-path hook with `"timeout": 5`. When a `PreToolUse` hook runs past its
timeout, Claude Code cancels it and the tool call goes ahead as if the hook had allowed it. Nothing
is announced. Transcripts show this twice in one week: both times the guard was cancelled at about
6 s, and the guarded Bash command ran and returned its normal output. Each time, unrelated hooks
stalled at the same instant, so the cause was a busy machine, not the guard. The guard itself
takes about 60 ms.

This is a second fail-open path beside the one the skill already documents ("Engine present but
throws"), and a worse one: it is silent, and it opens exactly when the machine is under load.

## Decision

**The installer writes the guard hook with a 30 s timeout.** A stall now delays a command instead
of letting it through unchecked. An install that carries an older value is raised in place on the
next run, and `payload.version` moves so the verifier tells older installs to re-run.

**The timeout stays finite, and the residual fail-open is documented.** A stall longer than 30 s
still lets a command through. The `permissions.deny` rules the installer writes are evaluated by
Claude Code itself, not by a hook, so they hold during any stall; they are the backstop.

## Considered options

- **Keep 5 s and document it.** Rejected: the observed stalls lasted 6 to 9 s, so the guard opened
  on ordinary load, not only in a rare case.
- **A very long timeout (minutes).** Rejected: a hung guard would freeze every Bash, Grep and Read
  call for that long, which is the wedged session the read path's fail-open posture exists to
  avoid.
- **Fail closed on timeout.** Not available: the hook configuration has no setting for it, and the
  cancelled hook gets no chance to answer.

## Consequences

- A normal call is unchanged; only a stalled machine waits longer.
- Every existing install keeps 5 s until setup runs again. The payload bump is what tells it to.
- The guard remains a cooperative guard (ADR 0025, ADR 0026), not a boundary. A command that
  reaches the shell during a stall longer than 30 s is not checked.
- The hook `timeout` field is documented in the Claude Code hooks reference
  (https://docs.claude.com/en/docs/claude-code/hooks). The run-on-timeout behavior is recorded from
  observed transcripts, not from that page; re-check it if Claude Code changes how it treats a
  cancelled hook.
