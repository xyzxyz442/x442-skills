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

This section applies only to a worker that `x442-swarm-handoff` started. You recognise one when the
prompt names a `feature/ID` branch, a base commit and a `.agents/swarm/` path. Any other worker
skips this section.

**This section wins over the brief** and over the sections above. The brief is written for an executor outside the board, so
some of its lines do not fit a swarm. Where the two disagree, follow this section. In particular,
do not push, do not open a pull request, and do not edit the exported brief. When the brief's
preflight prints that the plan file is missing in this checkout, go on: you read the plan by its
absolute path. When it prints `WRONG REPO`, stop.

1. Get on your branch before you change anything. Your worktree exists already, but it can start
   from another commit. Run `git switch -c BRANCH BASE` with the branch and the base commit that the
   prompt gives.
2. Write only in your worktree. Read the brief and the plan by the absolute paths the
   orchestrator gives you. They stay in the orchestrator's checkout, so do not expect them in your
   worktree.
3. Do not ask the person anything. Write each decision that only the person can make as an open
   call, in this form: `- CALL — PICK — RISK`. Put it under "Open questions and follow-ups" in the
   Result block. When you can undo the step, continue with your pick.
4. Commit your work on that branch. Prove each verification box with a command. Name the box, the
   command and what it showed under "Evidence" in the Result block.
5. Write a filled copy of the brief to `.agents/swarm/ID.brief.md` in your worktree. Do not commit
   it. Set `result_status` to `done`, `partial` or `blocked`, and fill `result_by` and `result_at`.
   Write the same value under "Status" in the Result block.
   There is no `needs_input` value in a swarm brief. If you cannot go on, write `blocked` and the
   reason. Never write `done` while a box is red.
