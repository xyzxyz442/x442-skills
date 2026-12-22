---
name: x442-swarm-handoff
description: Use when a bundle of handoffs has several planned slices that can be built at the same time — "swarm this bundle", "build the ready handoffs in parallel", "fan out workers", "one worker per slice", "run the bundle while I review". Lists the ready handoffs, shows the call count and waits for a yes, starts one worker per handoff in its own worktree, and hands every slice back for review. Not for one task, which goes to run-delegate-agent, and never merges or closes work. Chains after run-handoff, setup-delegate-agent.
---

# x442-swarm-handoff

One session becomes the **orchestrator** of a bundle. It starts one **feature worker** for each
approved **ready handoff**, and the workers run in parallel. Each worker builds one handoff from its
plan, in its own worktree. The orchestrator gets one report for each worker, not the worker's output.

The person keeps two gates: the call count before the fan-out, and the review of each slice after it.

## When to use

- A bundle has two or more children with an approved plan, and `handoff ready` lists them as ready.
- The person asks for a swarm, a fan-out, or one worker for each slice.

Do not use it for one task or one handoff: use
[`run-delegate-agent`](../../engineering/run-delegate-agent/SKILL.md). Do not use it to split work
that is not on the board. File the slices first with
[`run-handoff`](../../engineering/run-handoff/SKILL.md).

## Rules that never bend

- **No fan-out without an explicit yes** to the worker count and the call estimate. "Continue" from
  an earlier task is not that yes.
- **Three workers at most**, unless the person names another number.
- **A `restricted` handoff never reaches a worker.** `ready` leaves it out and `export` refuses it.
- **A worker writes only in its own worktree.**
- **A worker's claim is a claim.** The swarm never releases a handoff as `done`, never merges, and
  never pushes a branch.
- **A gap is never a pass.**
- **No automatic next swarm.** The person starts the next swarm after the review and the merge.

## Before you start

Check these once. If one fails, name the skill that fixes it and stop.

- `.agents/handoff/handoff ready BUNDLE` runs. If not, the board is old: `x442-setup-handoff`.
- `.agents/delegate/worker.md` exists and holds `This section wins over the brief`. If not:
  `x442-setup-delegate-agent`.
- The delegate block in `AGENTS.md` lists one or more agents. If not: `x442-register-delegate-agents`.

A native agent needs Claude Code. In another tool, only a cli agent can be a worker.

The commands below use the board of one repository. When the session banner names a board in another
place, use the `handoff` script of that board.

## Step 1 — Frame

1. Run `.agents/handoff/handoff ready BUNDLE`. It names each child ready or not, with the reason.
2. Stop if no child is ready, and report the reasons.
3. Leave out a child whose `home` or `audience` names another repository.
4. Record the base commit with `git rev-parse HEAD`. Every worker starts from it.
5. Run `git status --short` and keep the output. Uncommitted source changes do not reach a worker.
6. Pick an agent for each child. Read [references/cli-workers.md](references/cli-workers.md) before
   you pick a cli agent.

Order the children by severity, then by their order in the bundle. A ready child has no open
dependency, so `depends_on` needs no other check. When two children name the same files in
`## Where`, say so: the second merge will conflict.

A worker builds from its plan with `superpowers:subagent-driven-development`. That needs the `Agent`
tool and the superpowers plugin. Without them, the flow is `superpowers:executing-plans`. Every
worker needs `Read`, `Edit`, `Write` and `Bash`, so check the `tools:` line of a native agent file.

Done when each chosen child has an agent, a backend, a flow and a base commit.

## Step 2 — Approve

Show one table, then ask. Fill it from `ready` and the roster:

```text
Swarm BUNDLE — base COMMIT — 2 of 4 children are ready

| Handoff     | Backend | Agent       | Party      | Flow | Tasks | Calls |
| ----------- | ------- | ----------- | ---------- | ---- | ----- | ----- |
| digest-job  | native  | sonnet-high | same-party | SDD  | 2     | 7     |
| quiet-hours | native  | sonnet-high | same-party | SDD  | 1     | 4     |

Total — 2 workers, about 11 LLM calls. One retry for each worker can double that.
Left out — token-rotation (restricted), digest-email (waits on digest-job)
```

- The estimate is `tasks × 3 + 1` for each worker. Show `unknown` when `ready` shows it. Never show 0.
- With more ready children than the cap, propose the first three and name the others.
- Say it when an agent is `third-party`: the plan and the code go to a new observer.
- Say it when a cap of a cli agent is below the estimate, and propose a native worker.

Wait for an explicit yes. Then record it on the bundle, before any export:

```bash
.agents/handoff/handoff release BUNDLE --status open "swarm approved — 2 workers — 11 calls — digest-job, quiet-hours"
```

This line is the proof of the gate. It also tells a later session what was approved.

Done when the bundle's Activity log holds the `swarm approved` line.

## Step 3 — Fan out

For each approved handoff:

```bash
.agents/handoff/handoff export ID --to AGENT --branch feature/ID
```

`export` claims the lease for this session, stamps the doc, and prints the path of the brief. It
refuses a restricted handoff and a brief that holds a credential. A refusal removes that worker. Do
not work around it.

Fill the prompt in [references/worker-prompt.md](references/worker-prompt.md) for each worker. Then
start all the workers in one message:

- **native** — `Agent(subagent_type=AGENT_FILE, isolation="worktree", run_in_background=true)` with
  the prompt. A denial from the consent gate removes that worker.
- **cli** — `delegate-run` in a background shell, as
  [references/cli-workers.md](references/cli-workers.md) shows.

A lease lasts 4 hours and a worker can run longer. Start one heartbeat in a background shell. It
makes no LLM call, and it ends by itself after 10 hours:

```bash
for _ in 1 2 3 4 5 6 7 8 9 10 11 12; do
  sleep 3000
  for id in ID1 ID2; do .agents/handoff/handoff touch "$id"; done
done
```

Done when each approved handoff has a running worker or a named refusal, and the heartbeat runs.

## Step 4 — Aggregate

Do this for each worker when it ends. Do not read its log.

1. Find its worktree by its branch, not by a path that the worker reports:

   ```bash
   git worktree list --porcelain | awk -v b="branch refs/heads/feature/ID" '/^worktree /{p=substr($0,10)} $0==b{print p}'
   ```

2. Check the return. It is **usable** when all of these hold:
   - `WORKTREE/.agents/swarm/ID.brief.md` exists and `result_status` is set;
   - its Evidence part holds text, not only the template comment;
   - for `done` or `partial`, `git log BASE..feature/ID` lists a commit.

   When `git log BASE..feature/ID -- .agents/swarm` lists a commit, the worker committed its brief.
   Say so in the release note, because a merge would bring the file along.

3. Copy the usable brief over the exported brief, then import it:

   ```bash
   cp WORKTREE/.agents/swarm/ID.brief.md BRIEF
   .agents/handoff/handoff import --result BRIEF
   ```

4. Copy each open call from the Result block into the doc's `## Open calls`. Keep the form
   `- CALL — PICK — RISK`. `import` does not do this, and `list` counts only that section.
5. Give the handoff one word:

| Worker end                                                     | Word    |
| -------------------------------------------------------------- | ------- |
| `done`, the evidence names every box, no open call             | PASS    |
| `done` with an open call or a box that is not named; `partial` | ISSUES  |
| `blocked`                                                      | BLOCKED |
| no usable return, or a refused `import`, after the one retry   | GAP     |

**One retry, and only for a missing return or a refused `import`.** ISSUES and BLOCKED go to review
as they are. Start a fresh worker with the same brief, the first worker's final message, and the
branch `feature/ID-2`. Its base is the tip of `feature/ID` when that branch has commits. Else its base is the same base
commit. Then look for `feature/ID-2` in the check above. A second miss is a GAP. Do not import it,
and do not fill the brief for the worker.

When the last worker ends, run `git status --short` in this checkout. Compare it with the output
from step 1. Only board files and briefs may differ. Report any other change as a worker that wrote
outside its worktree.

Done when each handoff has one word, and each word other than GAP has an imported result.

## Step 5 — Report and hand back

Stop the heartbeat by its process or task id. Then release every handoff for review, a GAP too:

```bash
.agents/handoff/handoff release ID --for-review --reviewer HANDLE "PASS — unit — 12 passed; live — ran the job once; branch feature/ID"
```

- The note starts with the word. Then it names each box with what the worker showed, and the branch.
- A GAP note says what was missing: `GAP — no evidence after one retry; branch feature/ID-2`.
- Leave `--reviewer` out when you do not know the person's tracker handle.

Record the report on the bundle, in one line:

```bash
.agents/handoff/handoff release BUNDLE --status open "swarm report — digest-job PASS, quiet-hours ISSUES"
```

Then show the person one table: handoff, worker, word, boxes, open calls, and branch with its
worktree. Write one line below it for each issue, blocker and gap. Never paste worker output.

Say what comes next: [`review-handoff`](../review-handoff/SKILL.md) for each slice, then the merge in
`depends_on` order. Leave the worktrees in place, because the review reads them.

Done when:

- [ ] Every exported handoff shows `⇤ review` in `handoff list`, and this session holds no lease.
- [ ] The bundle holds the `swarm report` line, with one word for each worker.
- [ ] The heartbeat is stopped.

## After a compaction

The board holds the state. Read the bundle's Activity log for the `swarm approved` line. Then run
`handoff show ID` for each handoff on it:

- `delegated_at` with no `result_at` — the worker still runs, or it ended with no import. Look for
  its worktree and go to step 4. Do not export it again.
- `review: pending` — it is handed back.
- No `delegated_at` — it was approved and not started.

## Red flags

| You think                                         | Do this                                                          |
| ------------------------------------------------- | ---------------------------------------------------------------- |
| "They said to swarm it, so that is the yes."      | The yes comes after the count. Show the table and wait.          |
| "Four are ready, so I start four."                | The cap is three. Ask for another number.                        |
| "The worker says all tests pass."                 | Look for the evidence in its brief. The reviewer runs the tests. |
| "The brief is empty, but the commits look right." | That is a missing return. Retry once, then GAP.                  |
| "I can fill in the Result block from the diff."   | Then nobody reported. Retry or GAP.                              |
| "This one is clean, I can close it."              | Release it `--for-review`. The person closes it.                 |
| "The dependency just landed, so I start more."    | That is a new swarm. The person starts it.                       |

## Sources

Source: commit `93b916d4a1e806507e22f4716b352fa91f2b227e` of cursor/plugins, the pstack `swarm` skill, MIT. The licence is in `LICENSE-pstack.txt` in this folder. The wording is restated in x442's own words.
