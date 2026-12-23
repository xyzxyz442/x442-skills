---
name: x442-delegate-handoff
description: >-
  Use when a handoff goes to someone outside the board — a contractor, junior dev, other team, or
  AI tool without the protocol. Exports a brief, reads back their claim, never closes it for you.
  Chains after run-handoff.
---

# delegate-handoff

The judgment layer over `handoff export` and `handoff import --result` — the two commands
[`setup-handoff`](../setup-handoff/SKILL.md) installs so a handoff can leave the board entirely
and come back as a report. The CLI enforces mechanics (repo identity, format version, the secret
scan). This skill carries what the CLI cannot: whether a handoff is ready to leave, and whether
what came back is actually true.

Invoke this when you are about to hand tracked work to someone who will not run the board's
hooks or skills — a contractor, a junior engineer, another team, or an AI tool with no
`.agents/handoff/` installed. Read [`run-handoff`](../run-handoff/SKILL.md) first if you have
not — delegation only ever exports a handoff that already exists on the board.

## The one rule

**Export never closes a handoff, and import never closes one either.** Whatever the executor
reports is a claim, not a verdict. `done` stays an action a reviewer takes after reproducing the
evidence themselves — that is the entire reason this loop exists instead of just emailing someone
the doc.

## 1. Is this brief-able?

Delegating does not save work if the handoff was not ready to leave the room. Exporting a vague
handoff does not make it less vague — it hands your own uncertainty to a stranger, who now has to
resolve it with less context than you had, at a slower feedback loop, and reports back something
you still have to untangle. That is more expensive than finishing the investigation yourself.

**First, the one question that is not a judgment call: is it restricted?** A handoff whose
frontmatter carries `sensitivity: restricted` is never brief-able, full stop — this is a hard gate
above the four criteria below, not one more thing to weigh against convenience. `handoff export`
refuses it outright, with no override, and refuses the WHOLE bundle if an orchestrator's parent or
any child carries it. If it is restricted, stop here: do the work yourself, in a session with
board access — see [`run-handoff`](../run-handoff/SKILL.md#restricted-work-stays-in-this-session)
for what that means day to day. `sensitivity` is a handling flag, not an access boundary — board
membership is — but it is absolute with respect to this skill's two commands.

Once a handoff clears that gate, check all four:

- **Context links symptom to root cause.** Not "the tests fail sometimes" — the actual mechanism,
  written down.
- **Where names `file:line` you opened**, not a guess at which module probably owns this. An
  executor who has to relocate the bug before fixing it has been handed a different, harder task
  than the one you think you delegated. **When the work is on live systems rather than in a
  repository**, the same criterion reads one level out: name the cluster, service, pipeline or
  environment precisely enough that the executor does not have to work out which one you meant.
  There is no `file:line` to give, and demanding one would rule out an entire class of legitimately
  brief-able work.
- **Verify is runnable by someone who was not in this conversation.** A command they can paste, or
  a concrete state they can check — not "confirm it feels right." For live-systems work that is an
  observation anyone can go and make (a dashboard, a health check, a queue depth), not a test run.
- **Decisions are settled.** Anything still open is a design question, and a design question
  handed to an executor gets answered by whoever is cheapest to guess, not by whoever should
  decide it.

**If the doc has a `plan:` field, open the plan as well.** The handoff is one slice of that plan, and
the executor works from both. The brief carries only the path of the plan. Check three things:

- **The executor can read the plan.** It is committed on the branch that they start from. The
  preflight in the brief tells them to stop when the file is missing.
- **The plan and the handoff agree.** Compare the plan's tasks for this slice with Where, Verify and
  Decisions. A conflict is an open decision, so settle it before you export.
- **The plan may leave.** Export scans the brief, not the plan file. Read the plan for credentials,
  restricted work and internal details yourself.

If any of the four is missing, the fix is to go do that work yourself first, not to export anyway
and hope the Executor contract section covers the gap. It does not — it constrains scope, it does
not supply missing judgment.

A handoff whose type is `standalone` holds no work and cannot be exported — send the file. A
handoff already `done` has nothing left to delegate.

## 2. Exporting

```text
handoff export <id> [--to WHO] [--out DIR] [--branch NAME] [--no-claim] [--force-secret "<reason>"]
```

- `<id>` must resolve to a live `coordination` or `orchestrator` handoff on the board.
- `--to WHO` — who is executing this, recorded in `delegated_to`. Free text, colons folded to an
  em dash like every other free-text field.
- `--out DIR` — write the brief somewhere other than the default `.agents/handoff/briefs/`. Rarely
  needed; the default is what the executor's checkout expects.
- `--branch NAME` — the branch the executor works on and opens a PR from. Defaults to `fix/<id>`,
  the repo's own git-flow convention. Pick something more specific yourself when the default would
  collide or mislead.
- `--no-claim` — skip taking the lease. Use only when you are certain no one else could pick up
  this id while it is out for delegation; normally you want the claim, because it is what stops a
  second agent from claiming the same work while the executor has it.

**Already holding the lease is fine.** Claiming a handoff, investigating it, and then deciding to
delegate is the normal order, so export extends a lease this session already holds instead of
refusing on it — you end up with the same thing a fresh claim would have given you, a lease you own
with a full TTL, and it says so. A lease held by **another** session still refuses, and on a bundle
it refuses the whole export before anything is written. That is the point: reach for `--no-claim`
only for the case it is actually for, not to get around your own lease.

Export refuses a `standalone` handoff (send the file) and a handoff already `done` (nothing to
delegate). For an `orchestrator`, it renders one cover brief carrying the Sequencing section plus
one brief per child — the whole bundle goes out together.

The brief inlines everything the missing hooks and skills would otherwise enforce: a preflight
that checks the executor is in the right repository before they touch a line, the Context/Where/
Decisions/Verify from the doc — never `## Current state` or `## Activity`; the board's internal
chronology stays on the board — and an executor contract spelling out scope discipline, evidence
requirements, and the no-`rm` rule. None of that is optional reading for the executor — it is the
whole reason a bare file can carry what normally lives in tooling.

**Export scans the rendered brief before writing anything.** The write-path scanner (ADR 0005)
checks the Context/Where/Decisions/Verify it just spliced together for anything shaped like a
credential — an AWS key, a GitHub/GitLab/Slack token, a private-key block, a JWT, a quoted
`token: "…"` assignment — and refuses before the claim, before the brief lands on disk, and before
any stamp is written. It dies naming the RULE that matched, never the value. If it is a genuine
false positive, re-run with `--force-secret "<why this is safe>"`; the reason is required and gets
recorded on the doc's Activity log next to the rules that fired. This closes the gap that used to
exist: the CLI checked a returned brief for a pasted credential but spliced document sections
verbatim into an outbound one with no check at all.

**Export also rewrites machine references before the brief is written.** A path under your home
directory becomes `~`; a path under the workspace root becomes a portable token. Another user's
home path, a local port, or a `*.local` hostname is warned about instead of rewritten, since the
executor is a different machine by definition
([ADR 0020](../../../docs/adr/0020-trackers-are-declared-by-group-rule-and-a-complete-projection-stays-private.md)).
This is a portability check, not the secret guard — read what you are about to send anyway; see
[What to send](#3-what-to-send) below.

### Delegating through an issue

When the executor works from the team's issue tracker rather than a file you hand them, and the
board declares one for this handoff's **home** repository (`trackers` in its `handoff.json`, or
`external` on a single-repository board):

```text
handoff export ID --to-issue
```

It renders the same brief — same restricted refusal, same outbound secret scan, same machine-reference
rewrite, same claim — and opens it as an issue in the home repository's tracker, recording the issue
as the doc's `external_ref` and `delegated_to: issue #N`. It refuses a doc that is already linked to
a ticket. On a **public** repository it refuses unless the board allows it
(`allowPublic` on that tracker) and the doc is marked `share: public` (ADR 0013) — the brief would be
readable by anyone, permanently. It also refuses when the `gh` account currently active differs from
the `hostAccount` recorded for you in `.agents/handoff.local.json` (ADR 0018) — the same check
`mirror` runs. The executor answers with **one comment** holding a
`result_status:` line and the filled Result block; the import in step 5 reads it from there.

**A bundle goes out as a bundle** (ADR 0015), provided it is one tracker's bundle: a parent whose
children are homed in other repositories is refused by name, because a parent issue and its children
live in one tracker (ADR 0017) — export those children on their own. `export <bundle> --to-issue`
opens a parent issue
carrying the cover — the Bundle and Sequencing sections, and the Units list — plus **one issue per
child**, linked beneath it as sub-issues where the tracker expresses them. One issue per child, not
one issue holding every brief: a child is claimed, answered and reviewed on its own, and a single
issue cannot carry N results. Each child gets its own `external_ref` and returns through its own
`handoff import --result --from-issue <child-id>`; nothing is ever reported against the parent, and
the parent issue says so.

Three things follow, and they look like bugs if you do not expect them:

- **A refusal refuses the whole bundle.** A `restricted` parent or _any_ restricted child sends
  nothing at all — the cover names every child, so a partial bundle would disclose the unit you held
  back. Same for the ADR 0013 public gate: the parent and every child need `share: public`.
- **`--branch` is refused**, because each child gets its own default `fix/<child-id>` and one branch
  name cannot apply to N independent children. Same answer as the file-based bundle export.
- **A part-way failure is resumed, not rolled back.** Opening N+1 issues is a multi-write operation
  and an issue that exists has been seen, so there is nothing to undo. The run fails and leaves what
  it made; re-run the same command and `external_ref` makes it idempotent — every doc already out
  there is skipped and only the missing issues are opened.

A delegated bundle then **leaves the mirror**: every doc involved carries an `external_ref`, and the
mirror skips those as "linked elsewhere", so one issue always has one owner.

A delegated child still counts as part of its bundle. Where the tracker expresses parent/child
natively, the mirror finds a delegated child's issue through its `external_ref` and links it under
the bundle's issue like any other, so one bundle issue can hold a mix of mirrored and delegated
children (ADR 0014). What it does **not** do is close the loop for you: an issue closed in the
tracker never becomes `done` on the board — you import the result and close it with evidence.

### Say whether a human will be watching

```text
handoff export ID --to "Platform team" --executed-by hitl
```

`executed_by` records **whether a human was in the loop**, not who acted (ADR 0015) — because who
acted does not decide how much independent review a closure needs. A contractor's agent grinding
through a migration unattended and an engineer watching a change land are both outside the board,
and they need opposite amounts of scrutiny.

- **`hitl`** — a person is present. Their evidence is an observation: the change reference, what
  they saw, and when. There is no diff to re-run.
- **`afk`** — nobody is watching, so the evidence has to be reproducible by someone who was not
  there. This is the high-scrutiny case.

**It defaults to `afk`, and that default is a decision.** Assuming supervision that did not happen
is the more expensive mistake: under-reviewing unwatched work is how a wrong change closes, while
over-reviewing watched work costs a second look. Set it when you hand the work out — that is when
you decide what evidence you will accept, and the value survives the import rather than being
overwritten when a result arrives. Where the board mirrors to a tracker, it shows there as a
`mode:` label.

Neither value changes who closes the handoff: **you** verify, either way.

## 3. What to send

Export writes `.agents/handoff/briefs/<id>.brief.md`. **Commit it** before telling the executor —
they need to pull it from the branch, not receive it as an attachment. A brief that only exists in
your working tree is not exported yet.

Before committing, reread it once for anything that should not enter git history permanently — an
internal URL that names a system the executor should not see, business context, or anything else
that is not shaped like a credential. `export` scans the rendered brief and refuses on a
credential-shaped match (see above), but the scanner only catches what LOOKS like a secret; it is
not a substitute for reading what you are about to send.

## 4. Reviewing the return

The executor returns a branch and a PR, with the brief's Result block filled in on that branch.
Two artifacts, one order:

**Read the PR diff first. Read the Result second.** Deliberately, in that order. If you read the
narrative first, it tells you what to look for in the code, and you will find what it primed you
to find. Reading the diff cold — as if no one had told you what it does — is what catches a fix
that does not match its own description.

**When the doc has a `plan:` field, compare the diff with the plan next, still before the Result.**
The plan is the spec for this slice, and Verify is only its final check. Look for three things:

- A task of this slice that the diff does not do, or does only in part.
- A change that no task of this slice asks for.
- An edit to the plan itself. Compare with the plan as it was at `source_commit`, because a changed
  plan always matches its own diff.

A difference is a question for the executor, not always a defect. Record each accepted one in
`## Decisions` before you close.

Then reproduce the evidence yourself. `result_claimed: done` in the frontmatter is a string an
outsider wrote about code you have not run. Run the command they named. Open the `file:line` they
checked. A claim that turns out to be true costs you one command; a claim that turns out to be
false and gets trusted anyway costs everyone downstream of it.

Two signals worth weighing before you trust the report at all:

- **`result_claimed: done` with no commit or PR named** — the CLI already warns on import when
  this happens. Treat it as a reason to look harder, not as noise to dismiss.
- **Drift between `source_commit` and current `HEAD`.** The brief was rendered against a snapshot;
  if the repo has moved a lot since, the Where anchors it named may no longer point at what they
  did when you wrote them.

## 5. Importing and closing

```text
handoff import --result <path/to/id.brief.md> [--force-repo]
handoff import --result --from-issue ID [--force-repo]      # delegated with --to-issue
```

`--from-issue` takes the most recent comment on the issue that carries a result, records its author
as who reported it, and runs the same import — every check below applies unchanged, and it still
never sets `status`.

This splices the Result block into the board doc under `## Result (reported)`, stamps
`result_from`, `result_at`, `result_claimed`, and sets `review: pending`. Re-importing the same
brief replaces the spliced block rather than stacking a second copy, so pulling a corrected brief
and importing again is safe.

`import` takes no `--reviewer`: the reviewer of delegated work is normally whoever delegated it, and
they are the one running this command. Name them at filing time instead (`new --reviewer <handle>`,
ADR 0016) and the returned work arrives already pointing at the person who has to look at it — which
is also what puts their name on the tracker issue. The handle never travels in the brief.

**`import` never sets `status`.** Not for `done`, not even for `blocked` — a `blocked` claim still
needs you to supply a validated `--blocked-on` before the doc can carry it. The executor's account
lands in `result_claimed`, sitting next to a `status` field it did not touch. After you have
reproduced the evidence from step 4, you close it the same way you would close anything else:

```text
handoff release <id> --status done --verified-by "how YOU verified live code"
```

**What good evidence looks like depends on the executor kind.** For `afk` work, something
reproducible: a command, a `file:line`, a commit. For `hitl` work, the change reference, what the
person observed, and when — asking for a command there is asking for evidence that cannot exist,
and a rule people cannot satisfy honestly gets satisfied dishonestly. The tool says which it
expects when you close, and enforces neither.

If `--verified-by` echoes text already present in the executor's reported Result block — the
check is scoped to that spliced block, never the rest of the doc — the CLI warns you: that is
closing on their word with extra steps, and the warning exists to catch exactly that shortcut.

## Anti-patterns

- **Closing `done` on the executor's evidence string.** Copying `result_claimed`'s text into
  `--verified-by` is not verification; it is transcription. Reproduce the check yourself first.
- **Delegating a bundle with an empty Sequencing section.** An orchestrator export with no
  ordering guidance hands the executor a pile of children and no sense of what blocks what —
  they will guess an order, possibly the wrong one.
- **Re-exporting after a scope change instead of amending and re-sending.** If the assignment
  changed while the executor was mid-flight, editing the board doc and telling them directly is
  faster and clearer than a second export they now have to reconcile against the first.
- **Exporting a handoff that was never specified well enough to delegate**, to buy time on a
  handoff you have not actually diagnosed. This does not buy time — see [Is this
  brief-able?](#1-is-this-brief-able) above.
- **Reading the Result before the PR diff.** Reverses the order that keeps the review honest.
- **Reaching for `--force-secret` on a `sensitivity: restricted` handoff.** Wrong override —
  `--force-secret` overrides the credential scanner, not the sensitivity gate, and nothing
  overrides that one. See [Is this brief-able?](#1-is-this-brief-able) above.

## Notes

- **No `repair-*` sibling.** This skill manages no state outside the files `export` and `import`
  already write to the board doc and the brief. Drift that outlives its lease — an export that was
  claimed and never came back — is a board-state defect, and the check for it lives in
  [`repair-handoff`](../repair-handoff/SKILL.md), not here.
- **No payload version stamp of its own.** `export` and `import --result` ship as part of
  `setup-handoff`'s payload; this skill just drives them.
- **Cross-repo boards.** A handoff whose `audience` names another repo gets its identity from the
  board's `repos.json` — the manifest projection that
  [`register-cross-repo-handoff`](../register-cross-repo-handoff/SKILL.md) writes and attests with
  each member's root commit. Resolution never falls back to matching the audience against a
  directory name. When it cannot resolve and attest a target — the registry is missing or stale,
  the checkout moved, two members claim the audience — the brief carries
  `repo_root_commit: unverified`, the preflight downgrades to a name-and-origin check, and the
  brief says which of those happened. Importing that result requires `--force-repo` and an extra
  manual confirmation that it targets the right repo — treat an unverified brief's evidence with
  the same extra scrutiny, and prefer re-running the cross-repo sync and re-exporting.
