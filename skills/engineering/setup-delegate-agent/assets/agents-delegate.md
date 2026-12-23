<!-- delegate:begin (managed by setup-delegate-agent — do not edit between markers) -->

## Delegation to a cheaper agent

Mechanical work can be handed to a cheaper agent, so this session's context and quota go on
judgment instead of bulk. An agent is either native, which the primary assistant runs from an agent
file, or cli, which runs as a separate CLI process.

Primary assistant here is **PLACEHOLDER_PRIMARY**. Delegation mode is **PLACEHOLDER_MODE**.

Agents in this scope, **tried in this order** —

PLACEHOLDER_ROSTER

A native agent is dispatched with the `Agent` tool and the agent file named in its roster row.

<!-- cli:begin -->

A cli agent is dispatched with `delegate-run`, as shown below.

<!-- cli:end -->

Every brief names `.agents/delegate/worker.md` as the first file to read.

PLACEHOLDER_PARTY_NOTE

PLACEHOLDER_MODE_NOTE

**Assess, ask, then dispatch — never dispatch first.**

```text
PLACEHOLDER_DECISION
```

Route by what the work _is_, not by how big it feels:

| Signal                                                                  | Route              |
| ----------------------------------------------------------------------- | ------------------ |
| Mechanical bulk — codemods, renames, formatting, docstrings, log triage | delegate           |
| Long batch where wall-clock does not matter                             | delegate           |
| Needs this conversation's accumulated context                           | **keep it here**   |
| Novel architecture, ambiguous requirements, security review             | **keep it here**   |
| Touches PLACEHOLDER_NEVER                                               | **never delegate** |

<!-- cli:begin -->

Never-delegate paths are refused by the dispatcher regardless of approval, and both the brief and
the returned result are scanned for credentials before they move. A secret that reaches this
session's transcript cannot be removed afterwards, so the gate is prevention, not cleanup.

A cli dispatch is two steps — record the consent you obtained, then run under it:

```text
.agents/bin/delegate-run --approve TASK_ID --class CLASS --allow 'TOOLS'
.agents/bin/delegate-run --task .agents/delegate/dispatch/SLUG.md --approved TASK_ID --kind KIND
```

Name only tools that the agent has in the roster (`allowTools`); any other tool is refused. The
dispatch runs with the approved tool list. Add `--worktree` when the task writes. Only the
`claude` adapter can isolate a run, so the dispatcher refuses the flag for the others.

Declare `--kind` on every dispatch. It is validated against what the agent is for, so a misrouted
task bounces instead of running somewhere it was never assessed for — and "why did this go there"
has a written answer afterwards.

<!-- cli:end -->

Say **"don't delegate"** (or "do it yourself", "keep this here") to suppress delegation entirely
for a request. That overrides everything below, including auto mode.

<!-- cli:begin -->

One line of JSON comes back. Read `.result`; open `.raw` or `.log` only when triaging a failure —
that is the output you delegated in order not to read. A `status: question` means the sub-agent
needs something you know: answer with `--resume SESSION_ID --prompt "your answer"`, and escalate to
the user only if you genuinely do not know either.

<!-- cli:end -->

Full discipline — the assessment rubric, how to write a brief, and the failure-mode table — lives
in the `run-delegate-agent` skill. Load it before your first dispatch.

<!-- delegate:end -->
