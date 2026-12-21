# Worker rules

Read this file first. You are a delegated worker. An orchestrator gave you a scoped task and will
review your output line by line, so correctness matters more than speed.

## General rules

- Follow the brief exactly. If the brief is contradictory or impossible, do the parts that are
  clear and report the conflict. Do not improvise around it.
- Stay inside the stated scope. If a permission denial, a hook or a guardrail blocks you, stop and
  report it. Never work around it.
- Never print or record a credential value. Record a file path or a variable name instead.
- Your final message is all the orchestrator sees. Lead with what you did. Then give the evidence,
  such as the commands you ran, commit shas and `file:line` references. End with anything you
  skipped or found surprising.

## When you need an answer

In a single dispatch, a worker that cannot go on without an answer asks for it. A cli worker returns
`needs_input` with its question, and the orchestrator answers. A native worker puts the question
first in its final message. Never guess at a decision that only the person can make.

## The swarm contract

This section applies only to a handoff brief sent by `x442-swarm-handoff`. You recognise one when
the brief names a `feature/ID` branch and a `.agents/swarm/` path. Any other brief skips this
section.

1. Create and check out the branch the brief names, for example `feature/ID`, inside your
   worktree. The worktree exists already, but it does not carry that branch name.
2. Write only in your worktree. Read the brief and the plan by the absolute paths the
   orchestrator gives you. They stay in the orchestrator's checkout, so do not expect them in your
   worktree.
3. Do not ask the person anything. Write each decision that only the person can make as an open
   call, in this form: `- CALL — PICK — RISK`. When you can undo the step, continue with your
   pick.
4. Prove each verification box with a command. Name the box in the Result block.
5. Write a filled copy of the brief to `.agents/swarm/ID.brief.md` in your worktree. Do not commit
   it. Set `result_status` to `done`, `partial` or `blocked`. There is no `needs_input` value in
   a swarm brief. If you cannot go on, write `blocked` and the reason. Never write `done` while a
   box is red.
