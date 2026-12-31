# Agent Skills

A collection of reusable, model-agnostic capability packs that wire any repository for AI
coding assistants. The vocabulary below is the one this repo's skills install into other
repos — get a term wrong here and it is wrong in every consuming project.

## Skills

**Skill**:
A directory under `skills/` whose `SKILL.md` frontmatter tells an assistant _when_ to load
it and whose body tells it _how_. The unit this repo ships.
_Avoid_: plugin, module, command

**Payload**:
The artifacts a skill copies into a target repository — CLI, templates, hooks, config. What
can drift from the skill that wrote it.
_Avoid_: install, bundle, assets

**Harness**:
The per-skill evaluation workspace — fixtures, cases, and a grader wrapping the skill's
read-only verify script.
_Avoid_: test suite, eval

**Tool resolver**:
The per-language script in a target repository that hooks and scripts call to run that language's
code tool at its pinned version. It stops with an install command when the runtime is missing.
_Avoid_: wrapper, runner, shim
The verifier finding id `python.uv_runner` keeps its old word: a finding id is a stable key that
scripts match on, so it is exempt from _Avoid_ lists.

**Governance block**:
The managed block of coding and writing rules in a repository's `AGENTS.md`, copied from the
`initial-project` payload and stamped with its version. Its files live under `.agents/governance/`.
_Avoid_: rules section

**Baseline**:
The committed count of tier 0 findings for each file and each rule, kept in `.check-skill.json`.
A count above it fails the check, and so does a count below it until the baseline is lowered.
_Avoid_: allowlist, suppressions

**Arm**:
One side of a tier 2 comparison: the sessions that have the skill, or the sessions that do not.
_Avoid_: variant, group

**Preregistration**:
The committed bars, decisions and stop rules of a tier 2 run, written before its first session.
_Avoid_: eval plan, success criteria

**Routing map**:
The `.agents/skills.json` cascade that decides which skills and plugins a session sees in each
repository. `sync` renders it into Claude Code's switches and, on opt in, into GitHub Copilot's. It is
the only source of Claude Code `skillOverrides` and Copilot `disabledSkills`.
_Avoid_: skill config, skill list

**Pack**:
A group of third-party skills for one technology, defined in the routing map. Its members stay off
in a repo, and a pack pointer lists them.
_Avoid_: domain pack, skill bundle

**Pack pointer**:
The skill that `sync` generates in a repo's `.claude/skills/pack-<name>/`. Its `paths` make Claude
Code list it only after a matching file is touched. Its body points at each member's file.
_Avoid_: pack stub, proxy skill

**Suite audit**:
The retro for the installed skill set: snapshot everything installed on a machine, diff it with the
last snapshot, and propose changes. It never blocks; `check-skill` is the gate for one skill.
_Avoid_: skill scan, retro (the project phase skill)

**Audit snapshot**:
One folder under `~/.agents/audit/` that holds a `snapshot.json`. That file records five parts of the
installed set: inventory, cost, use, security and quality.
_Avoid_: baseline (that is a committed count of allowed findings)

**Upstream ledger**:
The committed `.agents/upstream.json` in x442. It lists each upstream that x442 adapted text from.
Each entry names the repository, folder, commit and licence, and the x442 files that hold the copy.
_Avoid_: upstream list, sources file

**Upstream watch**:
The monthly check of every upstream folder in the upstream ledger and the `npx skills` lock against
upstream HEAD. A person then decides, per change, to pull, adapt or ignore it.
_Avoid_: upstream sync, update check

**Debug loop**:
One command that drives a bug's code path, asserts the reported symptom, and goes red on that bug.
`x442-debug` builds it before any hypothesis, and it becomes the regression test.
_Avoid_: repro script, feedback loop

**Debug ledger**:
The record of every run in a debug session. A run that rules a hypothesis out goes to the
handoff's Ruled out section at once. The other runs stay in the session.
_Avoid_: breadcrumbs, run log (and never the upstream ledger, which lists upstream sources)

## Board

**Board**:
The directory of handoff documents, leases, and generated index that a group of sessions,
agents, or repositories coordinates through. The board of record is a git repository with a
remote.
_Avoid_: tracker, backlog, queue

**Month index**:
The generated list of the handoffs that one group closed in one month. The index of the board links
it, and the handoffs that it lists stay where they are.
_Avoid_: archive bundle, archive folder

**Dedicated board**:
A board in its own repository, owned by no member repository. Distinguished from an
**in-repo board**, which lives inside the single repository it serves.
_Avoid_: shared board, standalone board (standalone is a document type)

**Local board**:
A board with no remote; its material stays on one machine.
_Avoid_: scratch board, offline board

**Personal board**:
A board whose audience is one developer — a word for people, never a setting.
_Avoid_: private board (every board is private), scratch board

**Team board**:
A board whose audience is a team.
_Avoid_: shared board

**Group**:
A named partition of a dedicated board, holding one set of peer repositories. A board may have
many; a board with one is the ordinary case.
_Avoid_: team, workspace, namespace

**Member repository**:
One repository of a group, wired to the group's section of a dedicated board. It files and
filters under its **audience**, which defaults to its alias and is never its folder's name.
_Avoid_: member repo

**Section**:
Where a group's documents physically live on the board — a subfolder or an id prefix. A
group's layout, not the group itself. A **flat** board has no sections: its one group's documents
sit at the board root.

**Trust boundary**:
The line between organizations whose material must not mix — an employer, a client, a person's
own projects. Read from a board's git remote host and owner, never declared, and never the host
account used to reach it. One boundary holds one or more boards, and no board spans two; a
child board narrows a boundary without leaving it.
_Avoid_: tenant, account

**Child board**:
A board declaring it is narrower than a **parent board**: work moves into it freely, out of it
only by naming the target. A child under another owner is linked from both sides and still
never receives restricted work.
_Avoid_: sub-board, nested board

**Host account**:
The host identity a developer uses for one board, recorded per developer. It never defines or
joins a trust boundary.
_Avoid_: gh user, credential, identity

**External tracker**:
The project tracker a handoff's issue is mirrored into — the one declared for its **home**
repository on the board, where planning lives. A sprint tool is linked by reference and never
mirrored; an issue tracker the team uses as its backlog can be. Never the board.
_Avoid_: board, backend, sync target

**Tracker rule**:
A group-level declaration that each member repository mirrors into its own tracker.
Distinguished from a **tracker entry**, which names one repository's tracker and overrides a
rule.
_Avoid_: default tracker, tracker template

**Home**:
The repository whose tracker owns a handoff's issue, pinned when the handoff is created and never
changed afterwards. Distinguished from **Audience**, which names the repository acting next and
changes freely — a flip relabels the issue, it never moves it.
_Avoid_: owner repo, target repo, primary repo

**Projection**:
How much of a handoff its issue carries — `summary` (the current state) by default, `full`
adding context and verification, or `complete` adding Decisions, Ruled out and Evidence, on a
private tracker only. Activity is never sent, at any level.
_Avoid_: sync level, detail level, fidelity

**Board identity**:
The derived name a mirrored issue carries so that one tracker is written by one board. Every
clone of a board shares it; a board kept at another path in the same repository does not.
_Avoid_: board id field, board key

**Sub-issue link**:
A **bundle**'s parent/child relationship expressed in the tracker's own native form, so a
progress bar appears where the checklist was inert text. Projected from an orchestrator's
roster only, and only onto issues the mirror itself made. Distinguished from the **checklist**,
which states the same relationship portably and remains alongside it.
_Avoid_: nesting, linked issue, epic

**Tracker drift**:
A divergence between an issue's state and its handoff's, once they disagree — the issue closed
while the handoff is still open. It is reported, never reconciled — status changes only on the
board, with evidence — and is recorded in a generated file, not on the document.
_Avoid_: out of sync, conflict, stale mirror

**Machine reference**:
A path, host, or port that resolves on one machine only. Rewritten or flagged before it leaves
one.
_Avoid_: local path, private path

**Local config**:
One developer's board and section choices for one checkout, never committed. Outranks the
repository's committed config. The user-level layer above both is read only when opted into.
_Avoid_: personal config, user config

**Move**:
Transferring a handoff's board of record to another board. The source keeps an archived
pointer; the handoff is never copied.
_Avoid_: copy, sync

**Handoff**:
One unit of coordinated work, or one self-contained reference document, recorded as a single
markdown file with frontmatter.
_Avoid_: ticket, issue, task, card

**Lease**:
The exclusive hold one session has on a handoff while working it. On a board with a remote
it is enforced by a compare-and-swap push and expires on a TTL stamped from commit time.
_Avoid_: lock, assignment, ownership

**Claim**:
Taking the lease. **Release** is giving it back with a status. Neither is the lease itself —
one handoff has many claims over its life and one lease at a time. A **checkpoint** publishes
Current state while the lease is kept.

**Gate**:
The tool-side hook that refuses an edit to a handoff document the editing session does not
hold the lease for.
_Avoid_: guard, check

**Review gate**:
The hold on a handoff that is finished but not closed, asking for a reader before it can be
archived. Set by an imported result, or by the author with `release --for-review`. It checks the
evidence, not who wrote it: the board has no roles, so it cannot require a second person, and what
it does catch is a closure whose stated evidence merely restates the claim. Unrelated to the edit
gate.

**Reviewer**:
The optional tracker **handle** of the person a handoff is waiting on, projected as the tracker's
assignee — the one mechanism here that reaches a person rather than whoever is already looking. It
is a pointer and never a gate: nothing compares a closer against it, because a board has no roles.
Distinguished from **Audience**, which names a repo, and from the **review gate**, which is the hold
itself rather than who is asked.
_Avoid_: owner, assignee (the projection, not the field), approver

**Hat**:
The part of the SDLC a session plays: author, reviewer or lead. It follows from what the session
claims on the board, so a session that claims a handoff in `review: pending` wears the reviewer
hat. A hat is a habit of work, never a permission: the board has no roles.
_Avoid_: role, persona

**Verdict**:
A review's one-word outcome: `ship`, `fix`, `rework` or `reject`. It is written as the first line
of the handoff's `## Current state`, as `Review verdict — VERDICT — DATE`. A later session tells a
reviewed handoff from an unreviewed one by this line.
_Avoid_: result, decision, approval (a person's signed decision, see **Approval**)

**Proven finding**:
A defect reported with the command that shows it, the output of that command, and the output the
spec requires. A finding with no run behind it is a question, not a defect.
_Avoid_: issue, concern, risk

**Approval**:
A person's decision on a handoff's ask — approve, approve with changes, or reject — signed with
that person's hardware key. It is **verified** only when a **signer** made it with a touch and the
ask has not changed since. It is shown, never enforced: closing a handoff does not consult it.
Distinguished from the **review gate**, which checks evidence, and from **Reviewer**, which only
says who is asked.
_Avoid_: sign-off, approved-by (text a session can write is not an approval)

**Signer**:
A person enrolled on a board to make approvals: their tracker **handle** with their hardware key,
listed in a committed file that changes only by review. Being a signer is not a role — any signer's
approval counts, and nothing is refused to someone who is not one.
_Avoid_: approver, authorizer

**Mistake class**:
One cause behind repeated mistakes, seen in two or more docs or commits.
_Avoid_: pattern, theme

**Retro record**:
The standalone board doc that a retro writes, which marks where the next retro starts.

**Prediction**:
What a picked fix must stop, and by which date. An AFK retro writes one for each pick, in its **retro
record**. The clock starts when the fix is done on the board.
_Avoid_: forecast, goal, bet

**Score**:
The word that a later retro gives to a **prediction**: `held`, `failed`, `too early` or `not merged`.
The first two close it.
_Avoid_: grade, verdict, result

## Document

**Type**:
A handoff's **lifecycle** declaration — whether it needs a lease, is claimable, and archives
on close. One of `coordination`, `standalone`, `orchestrator`.

**Role**:
What a `standalone` document _is for_ — steering, spec, reference, brief archive. Role does
not change lifecycle; type does. A steering document and a porting guide share a type and
differ in role.

**Orchestrator**:
A handoff that indexes a bundle of children and holds no work of its own. Its children table
is generated; its roster is not.

**Current state**:
The rewritable section saying where a handoff stands right now. Distinguished from
**Activity**, the append-only one-line-per-event log. A reader should never have to replay
Activity to learn Current state.

**Ruled out**:
The optional, append-only section listing approaches that were tried and failed — each with why
and the evidence. Distinguished from **Decisions**, which says what to do and is read before
starting; Ruled out says what not to retry and is read when an approach looks tempting.
_Avoid_: dead ends, tried, rejected approaches

**Slice**:
One child of an orchestrator, sized so it has its own runnable Verify, lands as one change on its
own, and can be checked without another child's unfinished work. A vertical cut through the work,
not a layer of it.
_Avoid_: subtask, ticket, chunk

**Verification box**:
One named check that a **slice** declares in its `## Verify` section. The release **evidence** must
name it — `unit`, `live` and `perf` are common. A box that does not apply is declared `n/a`. It is
never ticked in `## Verify`, because that section is an **approved** ask. Distinguished from
**Evidence**, which is the written result.
_Avoid_: checkbox, acceptance criterion

**Open call**:
A decision that only the person can make, met inside a **slice** and not stopped for. It is listed
in `## Open calls` with a recommended pick and its risk. The person answers on the same line, and
the line stays as a record. A slice with an unanswered open call goes back for review, not closed.
_Avoid_: question, TODO, blocker

**Evidence**:
What a closing session recorded to show it verified against live code — a command and its
output, or a file reference it checked. Persisted as a field, not as prose.
_Avoid_: proof, justification

**Brief**:
The self-contained document exported for an executor with no board access, carrying its own
contract and a result block. Not a handoff — it has no lease and cannot set status.

**Depends on**:
A structural prerequisite: this cannot _start_ before that lands. Board ids only — a **qualified
id** when the prerequisite is in another group. Distinguished from **blocked on**, which is the
reason someone _stopped_ and is reserved for what the board cannot model.

**Qualified id**:
A handoff id prefixed by its group, `group/id`, naming a handoff in another group of the same board.
A **bare id** always means the caller's own group; ids repeat across groups, so a bare id is never
searched for elsewhere.
_Avoid_: full id (the id with its `-handoff` suffix), path, cross-board id

**Environment**:
The stage a piece of work targets. An open string, ordered per board by a **ladder** running
lowest to highest; an unlabelled document reads as the lowest. Naming an environment does not
duplicate the work — the same fix at two stages is two documents with two pieces of evidence.
_Avoid_: stage, deployment target, and `tier` **as a synonym for this**. `tier` is not a
reserved word — see **search tier**, which is a different concept in a different subsystem.

**Sensitivity**:
How the tooling must handle a document — whether it may be exported, delegated, or shown
without a banner. A handling flag, never an access boundary; board membership is the access
boundary. Distinguished from **redaction**, which it is often confused with — sensitivity is
_declared_ by a person about a whole document and decides whether content moves at all;
redaction is _detected_ from the content itself and decides what survives when it does. A
restricted document is refused outright and never reaches a redactor.

**Share**:
Whether a document's audience may be the public — declared on the document itself, and honoured
only when its board also allows a public tracker. Distinguished from **sensitivity**,
which decides how carefully the tooling handles a document at all: a restricted document is never
shared, and a normal one is not shared publicly unless someone marks it.
_Avoid_: public, visibility, published

**Schema**:
The version of the document format. Distinguished from **payload version**, which is the
version of the installed tooling. They move at different rates and only schema triggers
migration.

## Graph

**Search tier**:
What the graph's semantic search _can_ do in a repo, set by which vectors it holds —
**custom** (an external OpenAI-compatible provider), **local** (the built-in model), or
**keyword** (no vectors, name matching only). A property of the repo, not of a query.
Distinguished from **search mode**, which is what one query actually did. Unrelated to
**environment**, which is where work is deployed.
_Avoid_: search level, embedding quality, provider tier

**Search mode**:
What a single `semantic_search_nodes_tool` call actually used — `semantic`, `fts`, or
`keyword` — returned per call. A mode below the repo's **search tier** means the vectors did
not answer that query, which is the one case where falling back to `grep` is warranted.
_Avoid_: search type, fallback

**Provider**:
Which embedding backend writes and reads a repo's vectors. Three buckets, by transport, not
by vendor: **local** (in-process model), **openai-compatible** (anything speaking
`/v1/embeddings`), and **native** (a backend with its own SDK path). `ollama` and `lmstudio`
are aliases _within_ openai-compatible — presets that autofill an endpoint and a model — never
peers of it.
_Avoid_: vendor, service, backend, LLM

**Driven**:
Of a provider — one this repo's tooling configures for you, writing its credentials and
mirroring them to the read path. Only **local** and **openai-compatible** are driven.
A provider can be **recognised** and health-checked without being driven; the two are
independent, and conflating them is what produced ADR 0007.
_Avoid_: supported, enabled

**Embedding identity**:
The string stamped on every vector recording who wrote it — `local:<model>` or
`openai:<model>@<endpoint>`. What **drift** is measured against, and why mixing two providers
in one index degrades every later search.
_Avoid_: provider string, signature

## Secrets

**Secret guard**:
The interception point that decides how credential-bearing content may be handled before it
reaches a transcript, a committed document, or an external recipient. Named for what it does —
intercept and decide — not for any one of its outcomes.
_Avoid_: scanner, filter, blocker

**Detection**:
Finding that content holds a credential, and which rule matched. Reports the rule, never the
value — a refusal that prints what it caught has put that credential in a terminal, a
scrollback, and probably a transcript, which is the harm the check exists to prevent.
Distinguished from a **finding**, which is a verify-script check outcome; one word for both
would cover two unrelated things.
_Avoid_: scan result, hit, match

**Redaction**:
Replacing a credential value with a stable, non-reversible fingerprint while preserving the
surrounding structure — key names, nesting, types. Distinguished from removal, which loses the
structure, and from refusal, which yields nothing. The same secret fingerprints identically in
two files, which answers whether two environments share a credential without disclosing either.
_Avoid_: masking, scrubbing, sanitising

**Cluster-API read**:
A command that prints credentials it fetched from a cluster or a deployment controller rather than
from a file — an Argo CD Application's inline Helm values, a Helm release's values, a
Kubernetes Secret. It names no path, so no rule keyed on file paths can see it.
_Avoid_: remote read, API leak

**Producer**:
A command the **secret guard** recognises as a **cluster-API read** and routes through the
redacting viewer, inserted straight after it so a filter downstream still works on the redacted
output. One line each, kept as data. Distinguished from a read verb (`cat`, `head`), which is
recognised by the path it opens.
_Avoid_: source, emitter

**Backstop**:
A second, independent check that asks the same question in a different shape and prefers a prompt
over a silent pass. It exists for the outcome a **secret guard** cannot report on itself — a
credential read it failed to recognise is not refused, it is simply allowed. Distinguished from a
fallback, which takes over when the first path fails visibly; a backstop fires precisely when the
first path believed it had succeeded.
_Avoid_: fallback, safety net, second pass

## Delegation

**Delegate**:
To dispatch scoped work to another agent, native or cli, under a consent gate. Distinguished from **export**, which sends a brief to an executor outside the board
entirely.

**Backend**:
How a **delegate** runs. `native` is a subagent of the primary assistant, from an agent file. `cli`
is another agent process, started by the dispatcher.
_Avoid_: adapter, provider, engine

**Swarm**:
One run that starts a **feature worker** for each approved **ready handoff** of a bundle, in parallel,
and hands every slice back for review. The session that runs it is the orchestrator. Distinguished
from **Delegate**, which sends out one task.
_Avoid_: batch, wave

**Feature worker**:
The agent that builds one whole handoff of a **swarm**, in its own worktree and on its own branch. Its
result is a claim until a review checks it.
_Avoid_: sub-agent, builder, executor

**Ready handoff**:
A child of a bundle that a worker can start now. It is open, unleased, not restricted, has a plan
file, and waits on nothing. It is not in flight and not in review. Ready is not approved: the person
still says yes to the count.
_Avoid_: unblocked, available, startable

**Gap**:
The word for a **feature worker** that returned no usable result, also after one retry. A gap goes to
review and is never counted as a pass.
_Avoid_: failure, dropout, timeout

**AFK run**:
One run of `x442-run-afk`. While the owner is away, a runner works on approved handoffs, one at a time.
Each step gets a fresh `claude -p` session: a build, a cold review, and a fix round when it needs one.
The runner runs `verify` itself and files a **run report** on the board. The owner types one yes at a
terminal. It merges only into its **run branch** and never closes a handoff. Distinguished from a
**Swarm**, which a session starts and watches.
_Avoid_: night run, batch

**Retro run**:
An **AFK run** with `--retro`. When its queue is empty, a retro scores the open **predictions** and picks
new fixes. The runner files each pick on the board and builds those that need no frozen path. The owner's
yes covers the picks, and the merge stays with the owner.
_Avoid_: RSI run, self-improvement loop

**Run branch**:
The branch where an **AFK run** merges the work that passed, in order. Each work branch starts from its
tip, so a dependent stands on the work below it. Only the runner moves it, and it is never a protected
branch. The owner merges it, or copies the accepted part of it.
_Avoid_: integration branch, staging branch

**Run report**:
The standalone board doc that an **AFK run** files at its end. It gives each handoff one word, and
it lists each open call, each denied call and each **judge** change. It holds no worker text that
the board has not scanned. It is a claim until a review checks it.
_Avoid_: log, summary

**Judge**:
A path that decides if work is good: a grader, an eval case with its bar, or a `verify-*.sh`. An
**AFK run** cannot approve a change to an existing judge, so the handoff becomes ISSUES. Distinguished
from a frozen path, which a run never builds on at all.
_Avoid_: test file, oracle

**Executed by**:
Whether a human was in the loop for the work behind a closure — **HITL** if a person was present,
**AFK** if nobody watched. Agent-executed work is AFK by default, because assuming supervision that
did not happen is the more expensive mistake. It decides how much independent review a closure needs
and what its evidence even looks like: HITL work is answered with a change reference, what was
observed and when; AFK work must be reproducible by someone who was not there. Not to be confused
with _who_ acted — an outside contractor's unattended agent and an engineer watching a change land
are both off the board, and need opposite amounts of scrutiny.
_Avoid_: who ran it, executor type

## Knowledge

**Vault**:
One folder of Markdown pages with one audience. Who may read it defines it, not its topic. The person
picks its name, and no rule depends on that name.
_Avoid_: knowledge base, wiki, second brain

**Reference vault**:
A vault with the default **level** `public`. It holds general concepts, and preferences that are not
private. Every other vault may link to it, and it never links to a narrower vault.
_Avoid_: shared vault, public wiki

**Personal vault**:
A vault that only its owner reads.
_Avoid_: private vault

**Level**:
How far one page may travel: `public`, `internal`, `confidential` or `restricted`. An unknown value
counts as `restricted`. A handling flag, never an access boundary. Distinguished from
**sensitivity**, which belongs to a handoff document and decides whether that document moves at all.
_Avoid_: classification, clearance

**Vault map**:
The file that names each vault and says which folder may read it, and up to which **level**. It also
names the one vault that a folder may save to. It lives outside every repo and is never committed.
_Avoid_: vault config, registry

**Agent file**:
A file at the root of a **vault** that holds rules for an AI tool, such as `AGENTS.md`. It is not a page, so a
search of the vault skips it, and Obsidian hides it.
_Avoid_: config note, project file

**Knowledge place**:
One entry of the **vault map**: some folders and the vaults that they may read. The nearest entry
decides alone. Distinguished from a place of the skill routing map, where layers merge.
_Avoid_: scope, workspace

**Ground**:
To read the vaults before a decision, and to cite the pages used.
_Avoid_: look up, recall

**Promote**:
To propose one page for a vault from finished work. The owner says yes before the save.
_Avoid_: capture, archive

**Dependency record**:
The ledger entry of an upstream tool that x442 uses and copies nothing from. It names the strengths
that x442 relies on and the limits that it works around. Distinguished from an adapted entry, which
names text that x442 restated.
_Avoid_: vendor entry
