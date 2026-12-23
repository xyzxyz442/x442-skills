# x442-swarm-handoff Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or
> superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Ship `x442-swarm-handoff`. The person approves the count. Then it starts one feature worker
for each ready handoff of a bundle, and it hands each slice back for review.

**Architecture:** One markdown skill over two parts that exist already: `handoff ready` and the
delegate suite. The skill ships no script. A harness workspace drives the real handoff CLI with stub
workers, so the documented command sequence is tested with no LLM call.

**Spec:** `docs/superpowers/specs/2026-12-21-delegation-swarm-design.md`, section 4.

## Global constraints

- No script and no CLI command starts an LLM call. Every dispatch comes from an approved session.
- `worker.md` is a payload file. The commit that edits it moves `setup-delegate-agent`. Start at `17`,
  because the open branch `fix/delegate-gate-restricted-shapes` already uses `16`.
- Skill text follows 80% ASD-STE100. No emoji. No `:` in a frontmatter value.
- `delegate-run` changes only for Task 0. Its flag defects go to a handoff of their own.

## Facts measured before the build

1. A native worktree starts from the remote's default branch, not from the local `HEAD`
   ([worktrees](https://code.claude.com/docs/en/worktrees)). The prompt must give a base commit.
2. The exported brief asks for a pull request. Its preflight prints STOP when the plan file is not
   in the checkout. The swarm contract says otherwise, so it must win.
3. Only the `claude` adapter passes `--worktree` on. The `copilot` adapter denies `shell`, and
   `codex` and `gemini` ignore the worktree.
4. The roster's `allow_tools` and `max_turns` replace the `--allow` and `--turns` flags. An explicit
   `--timeout` is not narrowed by `policy`.
5. `import --result` does not copy open calls into `## Open calls`. It also accepts a block with an
   empty Evidence part.
6. The consent gate refuses every exported brief. It matches `secrets/**` as the word `secrets`, and
   the brief template holds that word. The handoff `never-delegate-path-match` describes the fix.

### Task 0: The never-delegate floor lets a plain word pass

`delegate-run`, from the handoff `never-delegate-path-match`. Verify: new cases on both backends, and a
comparison of the old and the new matcher on generated text.

### Task 1: The worker contract wins over the brief

`skills/engineering/setup-delegate-agent/assets/worker.md`: a precedence line, the base commit, no
push and no pull request, the plan by absolute path. Verify: the setup-delegate-agent harness passes.

### Task 2: The skill

`skills/sdlc/swarm-handoff/`: `SKILL.md`, `references/worker-prompt.md`,
`references/cli-workers.md`, the pstack licence, and the ledger entry. Verify: `check-skill --all`.

### Task 3: The harness

`harness/swarm-handoff-workspace/`: one fixture bundle, a grader, and a `proofs` case. The proofs
drive the real CLI with stub workers. Each bad run breaks one rule and must fail exactly the
expectations named for it. Verify: `run-evals.py`.

### Task 4: ADR, glossary, indexes and guide

ADR 0043, the CONTEXT.md terms, the skill index, both catalogs, the harness docs and the delegate
usage guide. Verify: `scripts/ci.sh all` and `pnpm run ci:linux`.
