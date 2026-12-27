---
status: accepted
date: 2026-12-23
---

# A missing shared board asks where to clone it

A developer who has the repo but not the shared board gets hooks that cannot run. We decided that the
session-start banner tells the agent to **ask the person** where to clone the board. The choices are
the wired path, `.agents/handoff/` inside the repo, or not now. This extends ADR 0010 and ADR 0022.

## Context

- GitHub Copilot denies a tool call when a `preToolUse` hook exits non-zero. Before the missing-board
  guard, one missing folder blocked every edit in every session.
- The guard told the agent to clone into the wired path. It named no URL and offered no other place.
- The wired path is often outside the repo, for example `../.agents/handoff`. Some developers keep one
  repo per folder, and do not want a sibling folder there.
- A hook has no terminal. It cannot prompt, but it can give the agent an instruction.

## Decision

- **The banner asks, the agent clones.** It lists three choices, and forbids a clone before an answer.
  When nobody can answer, the session continues without the board.
- **Hooks try two fixed paths:** the wired path, then `.agents/handoff/`. This is not the runtime
  search that ADR 0010 rejected. There is no walk, and the wired path wins when both exist. A board
  wired from inside the repo has one place only, also at a custom path such as `.claude/handoff/`.
- **An in-repo clone is recorded in `.agents/handoff.local.json`.** The hints then name the right path.
- **Setup writes the ignore rules for a shared board.** It adds `.agents/handoff/` and
  `.agents/handoff.local.json` to the member repo's `.gitignore`. ADR 0010 suggests such rules, because
  a personal board is a preference. This one is not: the board is its own repository, so a member repo
  must never commit it. `--local-wiring` and a tracked `.agents/handoff/` are left alone.
- **The clone URL is `boardRemote` in the committed `.agents/handoff.json`.** Setup copies it from the
  board, without any login or token in the URL.

- **A linked worktree tries the same two paths from its main checkout** (added 2026-12-27). Claude Code
  puts a worktree at `.claude/worktrees/TOPIC`, where the wired relative path names nothing. The banner
  then offered to clone a board that was already there, and edits were not lease-checked. Git names the
  main checkout, so this is still no walk. The two paths of the worktree win when they exist. The CLI
  does the same, but it uses an in-repo clone only when the main checkout's `handoff.local.json` names
  it. For the CLI, a configured board that is absent is a hard error.

## Consequences

- Every member repo reports drifted hook commands until setup runs there again.
- A board cloned inside one repo serves that repo only. Leases still agree, because each clone pushes
  to the same remote.

## Sources

- [GitHub Copilot hooks configuration](https://docs.github.com/en/copilot/reference/hooks-configuration)
  — fail-closed `preToolUse`, top-level `additionalContext`, `ask_user`.
