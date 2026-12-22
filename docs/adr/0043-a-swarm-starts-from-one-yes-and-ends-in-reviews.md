---
status: accepted
date: 2026-12-22
---

# A swarm starts from one yes and ends in reviews

A person plans a feature as a bundle of slices, each with an approved plan. One session then builds
them one after another, and its context fills with every slice. `x442-swarm-handoff` lets one
session start one feature worker for each ready slice. The workers run in parallel.

A fan-out has two risks that a single dispatch does not have. It spends many LLM calls at once. And
it returns many claims of success at once, which are easy to accept without a check.

The owner chose approach A on 2026-12-21: a new skill over the delegate suite.

## Decision

**The person gives one yes, after the count.** The orchestrator shows each worker, its backend, its
party and its call estimate. The cap is three workers. It records the yes on the bundle as a
`swarm approved` line before it exports anything. The same yes covers the consent record of each cli
worker.

**The board is the record of the run.** The approval line, each export, each imported result and the
`swarm report` line are on the board. A session whose context was compacted reads them and goes on.

**A swarm ends in reviews, never in `done`.** Every exported handoff goes back with `--for-review`.
That includes a worker that returned nothing. The skill does not merge, push or start a next swarm.

**A return without evidence is a GAP.** `import` accepts a Result block with an empty Evidence part,
so the orchestrator checks for evidence first. It starts one fresh worker. A second miss is a GAP, and
a GAP is never a pass.

**The worker rules win over the brief.** `handoff export` writes a brief for an executor outside the
board. Its contract asks for a pull request, and its preflight stops when the plan file is missing in
the checkout. Both are wrong for a swarm worker. `worker.md` says which text wins, and the export
format stays as it is.

**The prompt gives the base commit.** A worktree that Claude Code makes starts from the default
branch of the remote. A worker creates its branch from the commit that the orchestrator names.

**A cli worker needs the `claude` adapter.** Only that adapter makes a worktree and also lets the
worker run a shell command. The design of 2026-12-21 allowed any cli agent. A dry run showed that
`copilot` denies the shell, and that `copilot`, `codex` and `gemini` ignore `--worktree`.

**The never-delegate floor lets a plain word pass.** `secrets/**` was matched as the word `secrets`.
Every exported brief says to never commit secrets, so the gate refused every one. A folder name used
as a plain word no longer counts, and neither does code that reads the environment. A path
character, a quote or a command such as `cd` beside the word makes it count again. This is looser
than before: `tar czf x.tgz secrets` now passes. The floor is a cheap pre-filter, and the credential
scan of the brief is the real check.

## Considered and rejected

- **A swarm mode in `run-delegate-agent` (approach B).** One skill would then own single dispatch
  and bundle orchestration.
- **A `handoff swarm` command (approach C).** The CLI would start LLM calls outside a session that a
  person approved.
- **Match every never-delegate pattern as a whole path name.** This was built first. A comparison with
  the old matcher showed that `.envrc`, `.env-prod` and `secrets.yaml` would pass.
- **A brief format for the swarm.** It would add a second format to the CLI for three lines that one
  rule settles.

## Consequences

- The harness plays the documented commands with the real CLI and stub workers. It also sends the
  documented prompt through the installed consent gate. No LLM call runs there.
- A real fan-out starts paid workers, so a person decides when to run one. None has run yet.
- A handoff that came back is never ready again, because `review: pending` clears only on `done`. To
  send a rejected slice to a worker again, the person edits the frontmatter.
- `delegate-run` ignores `--allow` and `--turns`, and `policy` does not lower an explicit
  `--timeout`. The skill works with that behaviour. The fix is a handoff of its own.
