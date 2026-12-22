# The worker prompt

`x442-swarm-handoff` sends this prompt to each feature worker. Fill each uppercase word. Give every
path as an absolute path, because the worker runs in another checkout. Send nothing from this
session's history: the brief and the plan must be enough.

```text
Read these three files first, in this order:
1. ROOT/.agents/delegate/worker.md — your rules. The section "The swarm contract" applies to you.
2. BRIEF — your assignment.
3. ROOT/PLAN — the plan for that assignment.

Branch: BRANCH
Base commit: BASE
Result file: .agents/swarm/ID.brief.md in your worktree

Start with `git switch -c BRANCH BASE`. Then build the plan with FLOW.
Your final message is one short paragraph: the result status, the branch, and what is missing.
```

- **ROOT** is the orchestrator's checkout, from `git rev-parse --show-toplevel`.
- **BRIEF** is the path that `handoff export` printed.
- **PLAN** is the value of `plan:` in the handoff.
- **ID** is the full id, such as `digest-job-handoff`. The brief carries it in `handoff:`.
- **FLOW** is `the superpowers:subagent-driven-development skill`. When the worker has no `Agent`
  tool or no superpowers plugin, it is `the superpowers:executing-plans skill`. When the plugin is
  missing, it is `one task at a time, test first`.

Name no more than these three files. On Claude Code, the consent gate checks the first four files
that a native prompt names.

## Why the base commit is in the prompt

A worktree that Claude Code makes starts from the default branch of the remote, not from your local
`HEAD` ([worktrees](https://code.claude.com/docs/en/worktrees), "Choose the base branch"). A slice
that depends on work you merged but did not push would start from the wrong code.

## The retry prompt

Use the same prompt with the new branch and base. Add this at the end:

```text
Another worker tried this and returned no usable result. Its final message was:
MESSAGE
Its commits, if any, are already in your base. Check them before you build on them.
```
