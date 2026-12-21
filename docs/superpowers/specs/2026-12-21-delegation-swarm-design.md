# Delegation swarm — feature workers for ready handoffs, native and cli backends

Status: draft, 2026-12-21. Handoff: `sdlc-delegation-backends` (SDLC step 5).
Source: [the SDLC research report](../../research/2026-12-03-sdlc-skills-comparison.md), section 5
"Delegation (D4)", "pstack and the human gate", and the recommended order, step 5. Prior art:
pstack `swarm` (`skills/swarm/SKILL.md` in the `cursor/plugins` repository, MIT).

## Intent

The person plans a feature as a bundle of handoffs, and each handoff carries an approved plan. Today
one session builds those handoffs one after another, and its context fills with every slice.

This work lets one session act as an **orchestrator**. It starts one **feature worker** for each
ready handoff, and the workers run in parallel. Each worker builds its handoff with the superpowers
subagent-driven-development flow (SDD). For each task of the plan, SDD runs an implementer, then a
spec review, then a code review. The orchestrator gets back one report, not the workers' output. The person
keeps the gates: the call count before the fan-out, and the review of each slice after it.

This is a different use of subagents from SDD. SDD runs tasks of one plan in sequence, inside one
session. The swarm runs whole handoffs in parallel. Each worker can be a native subagent or an
external agent. An external agent is another CLI such as Codex, Copilot or `claude -p`, or a local
model.

## Goals

1. A delegate agent declares a **backend**: `native` or `cli`. `native` is the tool's own
   subagent, in Claude Code an agent file under `.claude/agents/`. `cli` is today's `delegate-run`
   dispatcher and adapters.
2. The delegate suite moves from `skills/personal/` to `skills/engineering/`. With only `native`
   agents declared, it installs on any machine.
3. The handoff CLI lists the **ready handoffs** of a bundle, with a call estimate for each, read-only.
4. A new skill, `x442-swarm-handoff`, runs frame, approve, fan out, aggregate and report over the
   ready handoffs of one bundle.
5. Every feature worker reads one shared worker rules file before its brief.

## Non-goals

- No change to SDD itself. The worker uses the installed superpowers skill as it is.
- No merge by the swarm. A slice merges only after `x442-review-handoff`, in `depends_on` order.
- No automatic next wave. When a wave is reviewed and merged, the person starts the next swarm.
- No race shape (N workers on one brief) and no ad-hoc partition outside the board. pstack has
  both; this work covers the handoff partition only. A race is a later addition if one is needed.
- No cloud sandboxes and no auto-mode workers. The person chose a worktree plus a tool allowlist.
- No Copilot, Gemini or Antigravity native backend. Claude Code comes first, as in routing map v2.

## Anti-goals

The work fails, even if it runs, when any of these is true:

- A fan-out starts without the person's explicit yes on the worker count and the call estimate.
- A worker's claim of success becomes `done` with no person or reviewer check.
- A handoff with `sensitivity: restricted` reaches a worker.
- A worker writes outside its own worktree.
- The CLI or a script starts LLM calls by itself. Every dispatch comes from a session that the
  person approved.

## Constraints

- **The user's batch rules apply.** Before any fan-out, compute and show the call count and wait for
  an explicit yes. The default cap is 3 workers, unless the person names another number.
- **Native nesting is possible, and it is limited.** Claude Code lets a subagent start its own
  subagents, up to three layers below the main conversation
  ([sub-agents](https://code.claude.com/docs/en/sub-agents),
  `CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH`). The orchestrator is layer 0, the worker is layer 1, and
  the SDD subagents are layer 2. The same page says that background subagents get a smaller
  built-in tool set. A spike on 2026-12-21 showed that a background worker keeps the `Agent` tool (see Risks).
- **The delegate cascade only narrows** (`register-delegate-agents`). A repo layer cannot define an
  agent, and that holds for a native agent too.
- **The shipped tooling rules hold**: no `rm -r`, Python under `-I`, the standalone rule, and a
  payload version bump with the first payload commit.
- **Leases.** The lease TTL is 4 hours. A worker can run longer than that, so the orchestrator must
  keep its leases alive (`handoff touch`).

## Approaches

| Approach                                                    | Trade-off                                                                                                                                            | Verdict    |
| ----------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------- | ---------- |
| **A. A new swarm skill over the delegate suite**            | One more skill, but each skill keeps one purpose. Single dispatch stays in `run-delegate-agent`. A read-only CLI command keeps the ready rule fixed. | **picked** |
| B. Swarm as a mode of `run-delegate-agent`                  | No new skill, but one skill then owns single dispatch and bundle orchestration.                                                                      | rejected   |
| C. A `handoff swarm` command that starts the workers itself | Most automatic, but the CLI makes LLM calls in a loop outside an approved session. The user's rules forbid that.                                     | rejected   |

The person picked A on 2026-12-21. Earlier in the same conversation, the person also chose:

- the board partition (one worker per planned handoff) over ad-hoc parts, with SDD inside each
  worker;
- worktree plus tool allowlist for worker permissions, over auto mode and over cloud sandboxes.

## Design

### The flow

```text
orchestrator session (layer 0), holds the bundle
  1 frame     handoff ready BUNDLE           -> ready handoffs + call estimate each
  2 approve   show: handoff, backend, agent, party, tasks, calls; total; cap 3
              wait for an explicit yes
  3 fan out   per approved handoff:
                handoff export ID --to AGENT --branch feature/ID     (claims the lease)
                native: Agent(subagent_type=AGENT, isolation="worktree", run_in_background)
                cli:    delegate-run --task BRIEF --worktree --allow LIST  (background shell)
              feature worker (layer 1): read worker rules -> read brief -> read plan
                -> SDD over the plan (layer 2 subagents), or executing-plans with no subagents
                -> fill the brief's Result block: evidence per box, open calls, branch, commits
  4 aggregate per return: handoff import --result BRIEF          (review: pending)
              no evidence or no branch -> one fresh worker, same brief + prior report
              second miss -> a gap; a gap is never a pass
  5 report    one table: handoff, worker, PASS / ISSUES / BLOCKED / GAP, boxes, open calls
then, per slice and outside the swarm: x442-review-handoff -> release -> merge, in depends_on order
```

### 1. Backends in the delegate cascade

An agent entry in `.agents/delegate.json` gains `backend`. The value is `cli` when the key is
absent, so every existing roster keeps its meaning.

```jsonc
"agents": {
  "sonnet-high": { "backend": "native", "agentFile": "sonnet-high", "rank": 1, "kinds": ["*"] },
  "local-qwen":  { "backend": "cli", "adapter": "copilot", "rank": 2, "kinds": ["codemod"] }
}
```

- A `native` agent names an agent file (`agentFile`, the `name` that `subagent_type` takes). It has
  no `adapter`, `command` or `configDir`. Its party is `same-party`, because the primary assistant
  runs it.
- `resolve.py` validates the two shapes and keeps every narrowing rule for both.
- `setup-delegate-agent` installs the adapters, the wrapper and the broker only for a roster with a
  `cli` agent. Every roster gets the worker rules file, the AGENTS.md block, the consent gate,
  `delegate-run` and the resolver. It also checks that each named agent file exists in the user or
  repo `.claude/agents/`.
- On Claude Code the consent gate watches the `Agent` tool. A call to a native agent from the
  roster gets the cli brief checks through `delegate-run --check`. These are the never-delegate
  paths, the `sensitivity: restricted` stop and the credential scan. They were added after the
  slice 1 review, so a native dispatch does not skip them.
- The AGENTS.md block lists both backends. For a `native` agent, a dispatch is an `Agent` call. For
  a `cli` agent, it is `delegate-run`.
- `run-delegate-agent` keeps its six steps (assess, ask, brief, dispatch, verify, report) for both
  backends. It gains one "do not use for" clause in its description: a bundle of handoffs goes to
  `x442-swarm-handoff`.

### 2. The worker rules file

One file, `assets/worker.md` in `setup-delegate-agent`, installed at `.agents/delegate/worker.md`.
Every brief names it as the first file to read. It holds the rules that today live in the body of
`~/.claude/agents/sonnet-high.md`, plus the worker contract:

- First, create and check out the branch the brief names (`feature/ID`) inside your worktree. A
  native `Agent(isolation="worktree")` and `delegate-run --worktree` make the worktree but not that
  branch name (`export --branch` only writes the name into the brief, `handoff:3254-3255`).
- Write only in your worktree. Read the brief and the plan by the absolute paths the orchestrator
  gives you. They stay in the orchestrator's checkout, so nothing needs a commit before the fan-out.
- Do not ask the person anything. Write each decision only the person can make as an open call:
  `- CALL — PICK — RISK` (ADR 0041). When the step can be undone, continue with your pick.
- Prove each verification box with a command, and name the box in the Result block.
- Write a filled copy of the brief to `.agents/swarm/ID.brief.md` in your worktree, and do not
  commit it. Set `result_status` to one of the three values `import` accepts (`handoff:2506-2510`):
  `done`, `partial` or `blocked`. There is no `needs_input`: a worker that cannot go on writes
  `blocked` and the reason. Never write `done` with a red box.

A cli worker fills that file itself. The one line of JSON from `delegate-run` tells the
orchestrator only whether the process ended well (`ok`, `timeout`, `error` and so on).

### The return path, and the status words

`import --result` accepts only the path in the doc's `brief:` field (`handoff:2562-2573`). That
path is in the orchestrator's checkout. So, for each worker that ends, the orchestrator:

1. copies `WORKTREE/.agents/swarm/ID.brief.md` over the exported brief, then
2. runs `handoff import --result BRIEF`.

The worker never writes outside its worktree. The copy is the orchestrator's write.

| Worker end                                                          | Report word |
| ------------------------------------------------------------------- | ----------- |
| `done`, every box named, no open call                               | PASS        |
| `done` with an open call or an unnamed box, or `partial`            | ISSUES      |
| `blocked`                                                           | BLOCKED     |
| no filled brief, no branch, or an `import` refusal, after one retry | GAP         |

Only GAP triggers the retry. ISSUES and BLOCKED go to review as they are.

### 3. `handoff ready`

A new read-only subcommand of the handoff CLI:

```text
handoff ready BUNDLE [--json]
```

A child of BUNDLE is **ready** when all of these hold:

- it is a `coordination` doc with `status: open` and no `review: pending`;
- it is not `sensitivity: restricted`;
- it has a `plan:` and the plan file exists;
- every `depends_on` entry is `done`;
- no live lease is held, by any session, this one included;
- it was not exported without a result: a doc with `delegated_at` and no `result_at` is
  **in flight**, not ready. This stops a second fan-out of the same handoff.

The plan check reads the plan path against the orchestrator's checkout, because workers read the
plan from there.

For each child, the output names it ready or not ready, with the first reason that fails. A ready
row also shows the plan's task count, from the `### Task` headings that `writing-plans` writes. It
also shows a call estimate of `tasks × 3 + 1`. That is an implementer, a spec review and a code
review for each task, plus one final review. The command writes nothing and starts nothing.

### 4. `x442-swarm-handoff`

A new skill in `skills/sdlc/swarm-handoff/`. It holds the five steps of the flow above, and these
rules:

- **Approve before the fan-out.** The message shows each worker's handoff, backend, agent, party,
  task count and call estimate, then the total, then the cap. With more than 3 ready handoffs, it
  proposes the first 3 by `depends_on` order and severity, and the person can name others.
- **The orchestrator holds every lease.** `export` claims each handoff for this session, or extends
  a lease the session already holds (`handoff:3344-3351`), so leases work the same for both backends.
- **A heartbeat keeps the leases alive.** With the fan-out, the orchestrator starts one background
  shell loop that runs `handoff touch` on each held lease every 50 minutes. It is a plain shell loop
  and makes no LLM call. The orchestrator stops it by its process id after the aggregate step. The
  orchestrator also touches every lease on each worker notification.
- **One yes covers the cli consent records.** After the person's yes, the skill writes the
  `delegate-run --approve` record for each cli worker with the approved allowlist. The person is not
  asked twice. The dispatch uses `--kind feature`, so a cli agent takes a whole handoff only when
  its roster entry lists `feature` or `*`.
- **Caps follow the estimate.** For a cli worker, `--timeout` is 3 minutes for each estimated call,
  and `policy.*.timeout` still narrows it. When the narrowed cap is below the estimate, the approval
  message says so and proposes a native worker for that handoff. The `delegate-run` footprint veto
  applies to the brief as it does today. A plan too large for an agent's context makes that agent
  not eligible for the handoff.
- **Fresh worker on a retry.** A retry gets the original brief and the prior worker's report and
  branch, as pstack does. There is one retry for each handoff.
- **The report never pastes worker output.** It reads each imported Result block, not the log.
- **Hand back for review.** After the import, the orchestrator releases each handoff with
  `--for-review`. It names the reviewer and puts the boxes and open calls in the note. It never
  releases a swarm handoff as `done`.

### 5. Move to `engineering/`

`register-delegate-agents`, `setup-delegate-agent` and `run-delegate-agent` move to
`skills/engineering/`. The link scripts install them by default. The `--personal` flag no longer
covers them. The skill index in `AGENTS.md`, the skills catalog and the harness paths follow the
move. No repo in the workspace has the dispatcher installed today, so no installed repo breaks.

### Slices

| Slice                       | Lands                                                                       | depends_on        |
| --------------------------- | --------------------------------------------------------------------------- | ----------------- |
| `delegation-native-backend` | backend field, worker rules file, move to `engineering/`, the nesting spike | —                 |
| `handoff-ready-command`     | `handoff ready`, its selftest, a payload bump                               | —                 |
| `swarm-handoff-skill`       | the skill, its harness workspace, ADR, glossary terms                       | both slices above |

The two first slices can run in parallel. `sdlc-delegation-backends` becomes the bundle that holds
them.

## Risks

- **A background native worker may lose the `Agent` tool.** Then it cannot run SDD. The spike ran
  on 2026-12-21 and passed. A background `sonnet-high` subagent with `isolation: "worktree"` had the
  `Agent` tool. Its nested subagent ran in the same worktree path and wrote `spike.txt`. If a later
  Claude Code version breaks this, a native worker runs `superpowers:executing-plans` instead, and
  the report says so.
- **A cli worker may have no subagents or no superpowers.** The worker rules then say to use
  `executing-plans`. The approval message names the flow for each worker.
- **Long runs.** `delegate-run` has wall-clock and turn caps. An SDD run of a whole handoff can pass
  them. The skill sets the caps from the call estimate, and `policy.*.timeout` still narrows them.

## Verify

- backend — `resolve.py` accepts a `native` agent and a `cli` agent. It rejects a native agent
  with an `adapter`. The setup selftest installs no dispatcher for a native-only roster.
- spike — a background native worker in a worktree starts a nested subagent. The nested subagent
  writes in the same worktree. The command and its output go in the release evidence.
- ready — the handoff selftest covers each not-ready reason and one ready child with its estimate.
- swarm — the harness grades a run on a fixture bundle. It checks four things:
  - no fan-out before the approval line;
  - an import for every return;
  - a gap for a result with no evidence;
  - a `--for-review` release for every handoff.
- move — `pnpm run ci` and `pnpm run ci:linux` pass, and `verify-standalone.sh` passes.

## Left to the builder

- The exact `--allow` list for a cli worker, and the `tools:` list a native worker needs.
- The table layout of the report and of the approval message.
- The ADR number and its title; the CONTEXT.md entries for swarm, feature worker, backend and ready
  handoff.
- Whether `handoff ready` takes a bundle id only, or also a list of ids.
- How the call estimate rounds when a plan has no `### Task` headings (show `unknown`, never 0).

## Calls made in the design (the person can override each)

These came from the builder check on 2026-12-21. The code or the user's rules settled each one.

1. The worker writes its filled brief in its worktree. The orchestrator copies it over the
   exported brief before `import`.
2. Workers read the brief and the plan by absolute path, so nothing is committed before a fan-out.
3. The worker creates the `feature/ID` branch itself.
4. The status words map to `import`'s three values. Only GAP triggers a retry.
5. One yes covers the cli consent records, and a cli worker needs the `feature` kind.
6. A cli worker's timeout is 3 minutes for each estimated call.
7. A shell heartbeat touches the leases every 50 minutes.
8. An exported handoff with no result is in flight, not ready.
