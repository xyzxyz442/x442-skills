---
name: x442-run-handoff
description: >-
  Use when working in a repo that has a handoff board (.agents/handoff/) — before editing shared
  or cross-repo work, when picking up or filing a handoff, or when stopping mid-task. Enforces the
  "claim before you work, release when you stop" discipline — check the board, claim your unit, work
  under the lease, and release with an honest status (done requires evidence). Chains after
  setup-handoff, which installs the protocol.
---

# run-handoff

The day-to-day discipline for the lease-based handoff board that
[`setup-handoff`](../setup-handoff/SKILL.md) installs at `.agents/handoff/`. The board coordinates
work that crosses **sessions, agents, or repos** so two workers never clobber the same unit.

Invoke this whenever you are about to do tracked work in a repo that has a `.agents/handoff/`
directory, or when the session-start hook injects an "Open handoffs" board.

## The one rule

**Claim before you work. Release when you stop.** Everything below serves that rule.

All commands run the installed script, the CLI — `.agents/handoff/handoff` (shown as `handoff` below).

## 1. Read the board first

```text
handoff list
```

Each row shows status, who acts next (`audience`, cross-repo only), severity, and the lease
(`🔒 held` / `⚠️ stale` / `—` free). In Claude Code the session-start hook already injected this;
still run `list` before claiming so you act on current state.

Read one handoff by its id, not its path:

```text
handoff show <id>                     # the whole doc, found live or in the archive
handoff show <id> --section Verify    # one section; an absent section prints nothing
handoff show <id> --path              # where the doc is right now
```

A path goes stale when a doc is archived or moved to another board; an id does not. `show` is
read-only and offline, needs no lease, and looks only in your section. A restricted doc prints the
same handling banner as `claim`. Resolve `--path` when you need it, and never write it into a doc.

When you do not know the id, search. Do this before you grep `archive/` or read a month index:

```text
handoff search tenant rbac                          # every word must occur; live first, then newest
handoff search --month 2026-12 --repo acme-api      # filters work with or without words
```

A result is one line and one matching line of text, so it costs far less context than the files. Then
read the one you want with `show`. A restricted handoff matches on its id and title only.

**After your context is compacted, re-read what you hold before you continue.** On Claude Code the
session-start hook does it for you: it re-injects each held handoff's Current state, Verify,
Decisions, and Ruled out, and anything it cut ends with the `handoff show` command that prints the
rest. On Gemini CLI, Copilot CLI and Antigravity nothing does — when you notice a compaction (a summary where
your earlier turns were), run `handoff show <id> --section Verify` and the same for `Decisions` and
`"Ruled out"` for every handoff you hold before touching the work again.

## 2. Claim your unit

```text
handoff claim <id> "what you're doing"
```

- `claim` **fails** if someone holds a live lease. That is not an obstacle to route around — pick
  another handoff, or tell the user who holds it. **Never edit a handoff doc you do not hold the
  lease for** — the hook blocks it, and trying is a sign you skipped the claim.
- A **stale** lease (past its TTL) is reclaimable: claiming takes it over and logs the takeover.
- The lease auto-renews while you keep editing and auto-reaps if you crash — you do not babysit it.
- A lease commit touches only its own group's generated index, so two claims in different groups
  never contend on the same push. When two claims in the _same_ group do race, the loser fetches,
  confirms the lease is genuinely still free, rebuilds the generated files from what it fetched, and
  retries — up to three times — before it reports who won and asks you to re-run it. `release` and
  `checkpoint` retry the same way before falling back to today's warning; `claim` stays strict and
  refuses once the retries are spent, rather than half-taking a lease
  ([ADR 0019](../../../docs/adr/0019-a-lease-commit-touches-only-its-group-and-a-lost-race-retries.md)).
  Older commits this clone never pushed — a lease extend whose push was rejected, an offline
  release — travel onto the remote with the next write. If the remote changed the same file, the
  command stops and keeps every local commit; resolve that clone by hand.

## Restricted work stays in this session

A handoff whose frontmatter carries `sensitivity: restricted` is not a permission boundary —
everyone with board access can still read it — but it is a hard instruction to the CLI and the
dispatcher: never export it, never hand it to a delegated or external agent. If the session-start board or a `claim`
banner shows `[🔴 RESTRICTED — never export or delegate; do it in this session]`, do the work
yourself, right here. `handoff export` refuses it outright with no override, and a dispatcher wired
through `run-delegate-agent` refuses to run a brief carrying it. Whether _other_ work is fit to
delegate is the judgment [`delegate-handoff`](../delegate-handoff/SKILL.md) carries; a restricted
handoff never reaches that judgment — it is a gate above it. A `sensitivity` value that the CLI does
not know, such as a typo, is handled as `restricted`.

Keep credential VALUES out of every doc regardless of sensitivity. Every command that writes your
text to the board, or sends it off the board, scans it for anything shaped like a credential. That
includes the note of `claim`, because a shared board commits the lease. A match is refused by the
name of its rule, never the value. Record a credential's NAME — an env var or
secret-manager reference — never its value.

## 3. File a new handoff when work crosses a boundary

When you find work you will not finish here, or that another repo/session must pick up:

```text
handoff new <id> --title "…" --severity low|medium|high [--audience <repo>]
```

The doc file is always **`<id>-handoff.md`** and the id is the filename stem — the CLI auto-appends
`-handoff` (idempotent), and `claim`/`release` accept either the short or the full id.

**Ids are always lowercase kebab-case** and the CLI enforces it: whatever you pass is lowercased,
every run of non-alphanumeric characters collapses to a single `-`, and dashes are trimmed off the
ends. `new "RBAC Gap"`, `new RBAC_Gap`, and `new rbac-gap` all land the same `rbac-gap-handoff.md`;
`claim RBAC-GAP` resolves to it; an id with nothing alphanumeric in it is rejected. Pick the slug
you want rather than relying on the fold — and don't repeat `handoff` in the id, since the suffix
is already there (`new deploy-gap` → `deploy-gap-handoff.md`, not `handoff-deploy-gap`).

**Frontmatter values never contain `:`.** The doc writes them as unquoted YAML, so a colon inside a
value (`title: Handoff: auth`) breaks the frontmatter for every parser that reads it — markdown
preview included. Use an em dash instead (`--title "Handoff — auth suite"`). The CLI enforces this:
any `:` in a `--title`, `--note`, `--audience`, `--severity`, or in the H1 that `import` derives a
title from, is folded to `—`. The one blocker convention that reads as a colon — `--blocked-on
"external: vendor ticket"` — is still the spelling to type, but it is stored as
`blocked_on: external — vendor ticket`; both spellings are accepted.

**Solo session continuity is not a handoff.** Carrying your own work into tomorrow's session —
where you stopped, what to try next, a scratch to-do list — needs no lease, no board, and no
verifier. Keep it off the board, in whatever notes or session-continuity tool you already use. File
a handoff when the work crosses a boundary: another session or agent will pick it up, another repo
has to act, or the work must survive you. A board full of private reminders is a board nobody can
read for the work that actually needs coordinating.

**Every bug you find becomes a handoff — including one you fix on the spot.** Wrong behavior, a
silent failure, a gap that will bite the next agent: file it, with the reproduction you actually
ran. If you are not fixing it, the handoff is how it survives the session. If you _are_ fixing it,
file it anyway and close it `done` with the evidence — that record is what makes a repeat defect
recognizable as a repeat, and a bug that lives only in a session transcript may as well not have
been found. Include the command, the observed output, and the `file:line` where it goes wrong.

**Pick a type.** The default is a **coordination** handoff (the claim/release work item this skill
is about). For a self-contained reference/knowledge doc — a porting guide, an eval report, a
session-compaction brief — file a **standalone** handoff instead: it needs no claim, is freely
editable, and is listed apart from open work.

```text
handoff new <id> --standalone --title "…"        # a new standalone/reference doc
handoff import <file> --standalone [--id <id>]    # bring an existing file onto the board
```

**A compaction brief is a standalone doc, and it summarizes the _conversation_.** When this
session is running out of context and the work continues in a fresh one, file a standalone doc
rather than trusting the transcript to survive. Write what the transcript holds and the code does
not: the decisions you made and why, the approaches you ruled out (so the next agent does not
re-walk them), what you were mid-way through, and the exact next step. Anything already captured
in a commit, plan, or diff gets a path, not a paste. Fill in **Suggested skills** — a fresh agent
starts with no idea which skills this repo expects.

For a **bundle** of related handoffs that should be tracked together — a feature split across
several units, or the open work against one subsystem — file an **orchestrator**:

```text
handoff new <id> --orchestrator --children a,b,c --title "..."
```

**Size every child as a slice, and confirm the slices before you file.** A child is a **slice**
when all three hold:

1. It has its own runnable Verify — a command or check that passes when this child is done.
2. It lands as one change on its own, without waiting on a sibling to land in the same change.
3. It can be checked without another child's unfinished work.

A slice is a vertical cut through the work, not a layer of it: "API, then UI, then tests" is three
layers, none of which can be verified alone. The idea is borrowed from the common practice of
splitting a feature into vertical-slice tickets; there is no numeric size cap, only the three tests.
Two more rules apply. **A slice fits one fresh context window**, so an agent with no history can
read the plan, build the slice and check it. And **you ask about the slices until the user approves
them**. The execution modes and the routine for building a slice are in
[references/slices-and-hand-back.md](references/slices-and-hand-back.md).

Before running `handoff new --orchestrator`, **present the child list and its `depends_on` edges to
the user and wait for them to confirm.** If they ask for a change, change the list and ask again.
This step is required. The CLI does not prompt — it runs in agent shells with no terminal — so the
confirmation is yours to ask for. A roster filed without it is a plan nobody agreed to, and every
child it creates has to be re-sliced or pruned later.

A wide refactor that cannot land in one change still slices, as **expand–contract**: add the new
shape beside the old one, move callers across in batches, then remove the old shape. Each step
keeps the code working, so each is its own slice. Record the order in the bundle's `## Sequencing`:

```text
## Sequencing

- rename-expand — add the new `tenant_id` column and dual-write it; old readers keep working.
- rename-migrate-1 — move the billing readers to `tenant_id` (depends_on rename-expand).
- rename-migrate-2 — move the reporting readers to `tenant_id` (depends_on rename-expand).
- rename-contract — drop the old column once no reader uses it (depends_on both migrate slices).
```

It holds no work of its own, so it is never claimed; claim one of its children instead. `list` shows
live progress (`2/3 done`) derived from each child's own status, and the bundle doc carries that same
derivation as a **generated `## Children` table** — status, who acts next, lease holder, blocked-on,
one row per child — so a session opening the doc cold can pick up the bundle without reading every
child first. A child that names no doc shows as `MISSING`, and `release --status done` refuses while
anything is outstanding.

**A bundle closes itself** when its last child closes `done`
([ADR 0029](../../../docs/adr/0029-a-bundle-closes-itself-once-every-child-is-verified.md)). The
child's release checks the bundle first: every child done and archived, each with its evidence
(`verified_by` on a coordination child, `verified_at` on a nested bundle, nothing on a retired
standalone doc), and none awaiting review. When that holds, the bundle is archived in the same
release, and its own parent is checked next. When it does not, the bundle stays open and the release
names each child that failed and why. Fix that child, then close the bundle by hand. The manual
close runs the same check. A bundle that carries its own `verify:` command is never closed
automatically, because a command never runs on its own. Run it, then close the bundle yourself.

Everything between the doc's `handoff:children` markers is generated on every `index` run, exactly
like `INDEX.md`. Never write child status into it by hand: your copy is stale the moment a child
closes, and the next index run overwrites it anyway. Only the prose sections — **Bundle**,
**Sequencing**, **Notes** — are yours.

Change the roster with `children`, not by hand-editing `children:` — the command canonicalizes the
id, so you cannot record a child under a spelling that names no file:

```text
handoff children <parent>                  # print the table, write nothing
handoff children add <parent> <child>      # grow the bundle (the child need not exist yet)
handoff children rm  <parent> <child>      # prune it
```

To see which children can start now, ask the board instead of opening each doc:

```text
handoff ready <parent>            # ready or not, the first reason, and a call estimate
handoff ready <parent> --json     # the same, for a tool to read
```

A child is ready when it is open, unleased and not restricted, its plan file exists, and every
`depends_on` entry has landed. A child that was exported and has no result yet is in flight, so it
is not ready. It reads this clone only, so a lease taken on another machine shows after a
fetch; `claim` still checks the remote. The estimate is `tasks × 3 + 1` LLM calls. `ready` starts nothing, and its estimate is
not an approval: ask the person before you start several workers.

Then fill the doc (`.agents/handoff/<id>.md`): **Context** (symptom → root cause), **Where**
(concrete `file:line` in the target repo — read the code, do not guess), **Verify** (how the next
agent confirms it against the _live_ code), **Decisions**, **Suggested skills** (which skills the
next agent should invoke to pick this up). Claim it if you will start it now.

As you write:

- **Redact secrets.** The doc is committed to the repo and its git history. Never paste keys, API
  tokens, secrets, confidential data, passwords, or PII. If the next agent genuinely needs a
  credential, do not paste it — leave a named placeholder, prompt the user, and suggest a safe
  channel (an environment variable, a secret-manager reference, or out-of-band); record the
  variable/reference _name_, never the value.
- **Link, don't duplicate.** Reference existing artifacts (PRDs, plans, ADRs, issues, commits,
  diffs) by path or URL instead of pasting their content into the doc.

## The fields that carry the graph, the stage, and the evidence

Four things real boards record constantly and the template used to have nowhere to put. Getting
them into fields rather than prose is what makes them queryable — and a relationship the CLI
cannot see is one nobody is warned about.

**`depends_on` vs `blocked_on`.** `depends_on` holds **board ids only** and means _this cannot
start before that lands_.
On a board with groups, a bare id means your own group; name a handoff in another group as
`group/id` — `--after libs/shared-dto`. A group the board does not host is refused, and a bundle's
children stay in one group ([ADR 0021](../../../docs/adr/0021-a-dependency-across-groups-names-its-group.md)).
`blocked_on` is free text, reserved for what the board cannot model
(`external: …`, `decision: …`). If your blocker is a handoff id it belongs in `depends_on`; put it
in `blocked_on` and the verifier will say so. **Waiting on a team that is not on the board** — an
infrastructure or devops group acting on live systems, a vendor, another company — is exactly what
the `external:` prefix is for: `--blocked-on "external: platform team — CHG-4471"`. That is how a
bundle child waits on such a team, and naming the change request in the blocker is what makes the
wait auditable later.

**Waiting on another board is the same prefix, in a recognised shape:**
`blocked_on: external — HOST/OWNER/REPO#ID`. `depends_on` still cannot cross boards — that other
board is a different trust boundary — but when you also have that board cloned on this machine,
`handoff list` shows its current status next to the wait: read-only, status only, never fetched. It
reads that only from your own `boards` map in `.agents/handoff.local.json`, and only when the
mapped clone's own remote actually matches the reference
([ADR 0018](../../../docs/adr/0018-a-trust-boundary-is-its-remote-owner-and-a-child-board-narrows-it.md)).

```text
handoff new prod-backfill --title "…" --env prod --after schema-change
```

Enforcement is **advisory** on purpose: `claim` warns when a prerequisite is still open and then
gets out of the way. Work legitimately proceeds out of order — a production incident gets fixed
before the pre-production backfill — and a rule that refused it would be routed around. If you
are working past a prerequisite, say so in `## Current state`.

**`environment`** is an open string defaulting to `dev`, with the common spellings normalized.
There is deliberately **no fanout command**: the prod follow-up to a dev fix is a different piece
of work with different evidence, and minting it automatically produces exactly the open-forever
documents these boards are already full of. `new --env prod --after <id>` is one line and says
more.

**`role`** applies to standalone docs and says what one is _for_ — `steering`, `spec`,
`reference`, `brief-archive` — where `type` says what its lifecycle is. A coordination doc points
at its spec with `spec:`, which the reader resolves as a path, then a URL, then a board id. It
points at its plan with `plan:`, a repo-relative path set by `handoff new --plan PATH`. The spec is
the design and the plan is the task list. `list` marks a row that has a plan with `· plan`.

**`external_ref` points at the ticket the work is planned under** (ADR 0011). When the board
attaches a tracker — a sprint tool or an issue tracker, declared once under `external` in the
board's `handoff.json` — record the ticket at filing time and find work by it later:

```text
handoff new ID --title "…" --ref ABC-123
handoff list --ref ABC-123
```

The reference must match the board's `refPattern` in full, and a board with no tracker refuses
`--ref`. It is a pointer, not a sync: nothing calls the tracker, and planning stays there.

**Evidence is a field.** `release --status done --verified-by "…"` now persists what you wrote as
`verified_by:`, not only as a sentence in the activity log. Write something the next reader can
re-run: a command, a `file:line`, a commit. Evidence naming none of those is a claim about your
memory, and the verifier reports it as such.

**`executed_by` says whether a human was in the loop** — `hitl` or `afk` — and it changes what
evidence the closure owes (ADR 0015). Work done on live systems with a person watching is answered
with the change reference, what they observed and when; unattended work has to be reproducible by
someone who was not there. It is set when work is handed out (`export --executed-by hitl`) and
defaults to `afk`, because assuming supervision that did not happen is the more expensive mistake.
It never changes who closes the handoff.

## Keep `## Current state` current, and the activity log boring

Every coordination and orchestrator doc carries a **`## Current state`** section. It is
**rewritable** — overwrite it, do not append. It is where the work actually stands, and it is the
first thing the next session reads.

`## Activity` is the opposite: one line per event, appended, never revised. When you find yourself
adding a `Resolution (date)` or `Execution log` heading, what you want is `## Current state` — the
boards that motivated this schema are full of exactly those improvised headings, and nobody can
find anything in them.

**Record what failed in `## Ruled out`** (ADR 0012). When an approach is tried and abandoned, add
one line so the next session does not walk it again:

```text
- <approach> — <why it failed> — <evidence>
handoff release ID --status open --ruled-out "Inline cache — stale after archive — selftest run"
```

Write it by hand under the lease, or pass `--ruled-out` on `release`, which runs the same secret
scan as the evidence. It is append-only: never rewrite or delete an entry. The section is optional
— a doc without one reads as nothing ruled out, and `migrate` never adds it. Read it before you
pick an approach, not after you have spent an hour on one it already lists.

**Checkpoint long work instead of sitting silent until release** (ADR 0011). On a board with a
remote, other machines see progress only when it is pushed, and a release is the last push:

```text
handoff checkpoint ID "Parser written and tested; wiring the CLI next."
```

It overwrites `## Current state` with that text (or, with no text, publishes the doc as you already
edited it), secret-scans it, commits and pushes, and **keeps your lease**. Only the session holding
the lease can checkpoint. Checkpoint at a natural stopping point — a passing test, a design
decision, before a long build — not on every edit.

## Sharing work through the team's issue tracker

A board that declares an issue tracker can show its open work to teammates who never open the board.
Each handoff goes to the tracker of its **home** — the repository it belongs to, pinned when it was
created (`trackers` in the board's `handoff.json`, or `external` on a single-repository board):

```text
HANDOFF_GROUP=SECTION handoff mirror --dry-run    # what it would create, update, close, skip
HANDOFF_GROUP=SECTION handoff mirror
```

`handoff mirror --repo ALIAS` runs one tracker instead of all of them.

It is **one way**: issues carry a hidden marker, the board is never written, and an edit made in the
tracker is overwritten on the next run. Open coordination docs and bundles go out; `restricted`
docs, bundles with a restricted child, standalone docs, and docs already linked to a ticket
(`external_ref`) never do. A doc whose rendered text looks like it carries a credential is refused
by name and the run exits non-zero. When a doc closes, moves, or becomes restricted, its issue is
closed with a one-line reason. A board whose tracker is a sprint tool is never mirrored.

**An issue carries a summary, not the whole handoff.** By default a tracker receives the title, the
labels and `## Current state`; `## Context` and `## Verify` go out only where that tracker asked for
`projection: full`. A **private** tracker can opt into `projection: complete`, which also carries
Decisions, Ruled out and Evidence — never Activity, and refused outright wherever the board cannot
confirm the tracker is private
([ADR 0020](../../../docs/adr/0020-trackers-are-declared-by-group-rule-and-a-complete-projection-stays-private.md)).
Short of `complete`, your ruled-out options, notes and evidence never leave the board. Write
`## Current state` as the line you would want a teammate to read in their own repository's issues.

**A large team declares this once per group, not once per repository.** A `trackerRules` entry on
the group mirrors every registered member into its own origin repository, and a per-repository
`trackers` entry still overrides it for the one repo that needs to differ (ADR 0020) — see
[`setup-handoff`](../setup-handoff/SKILL.md#a-tracker-rule-for-a-group-instead-of-a-repository).

**Machine references never survive the trip.** A path under your home directory becomes `~`; a
path under the workspace root becomes a portable token. Another user's home path, a local port, or
a `*.local` hostname is warned about instead of rewritten. This runs on every mirrored issue body,
just as it does on every exported brief — never inside a `verify:` command, where the rewrite would
corrupt the command.

**A host account is recorded per developer.** `mirror` refuses when the `gh` account currently
active differs from the `hostAccount` recorded in `.agents/handoff.local.json`, rather than writing
under whichever account happens to be signed in — see
[`setup-handoff`](../setup-handoff/SKILL.md#notes) (ADR 0018).

**Who acts next is a label, not a move.** `audience` becomes an `audience:ALIAS` label on the issue,
and the issue stays in its home repository for its whole life — one number, one history, one place a
pull request can link to. An audience the registry has no alias for is cut to fit GitHub's
50-character label limit and ends in a short hash. Whenever the label is not the audience as written,
the full name goes into the issue body. So when the next step belongs to another team:

- **A quick hand-back** — they run a check and pass it straight back — is just the audience flip. The
  label and the assignee (`--reviewer`) change on the next mirror run.
- **Work that team owns** is a handoff of its own: file it with `--home THEIR_REPO` and order it with
  `--after THIS_ID`, or make the two children of one bundle. Each team then gets a real issue in the
  tracker it watches, instead of a label in a repository it does not.

**A bundle becomes a real parent issue where the tracker can express one** (ADR 0014). On GitHub the
mirror links the bundle's issue to its children's issues as native sub-issues, so teammates get the
parent progress bar instead of an inert checklist. The `## Children` checklist stays either way — it
is the portable form for trackers with no such relationship, and the only place a public bundle's
count of unshared children can live.

You do not ask for this and there is no flag: a tracker that reports its links gets them, one that
does not keeps the checklist alone. Three rules are worth knowing because they look like bugs
otherwise. A sub-issue **you** attached by hand is never removed — only links the mirror made are
reconciled. A child that already has a different parent is **left with it**, and the run says so
rather than re-parenting it. And a child closed as `done` **stays linked** while the bundle is open,
so the parent's progress reads as finished work rather than vanished work.

**Drift is reported, never reconciled** (ADR 0014). An issue closed in the tracker while its handoff
is still open here does not make that handoff `done` — status changes on the board, with evidence,
and nothing else does it. So the mirror neither reopens the issue nor sends it anything: it names
the divergence in its output, writes a generated `TRACKER-DRIFT.md` beside the section's `INDEX.md`,
and still exits zero. `handoff list` and the session banner then mark the affected handoff, so you
meet the divergence before you pick the work up rather than after.

That report carries no timestamp and exists only while something diverges — it is rewritten when the
set of diverging handoffs changes and removed the moment both sides agree, so a mirror running
unattended commits nothing in between. Never hand-edit it; clear the drift instead, by closing the
handoff with evidence or by reopening the issue if it was closed by mistake. `handoff list
--tracker` asks the tracker for the same answer live, at the cost of a round trip, and still writes
nothing.

**A public repository needs two opt-ins** (ADR 0013). The mirror asks the tracker for the
repository's visibility on every run, and treats "could not tell" as public. On a public repository
it refuses — sending nothing, and listing any issues it already put there — unless the board's
committed `handoff.json` sets `external.allowPublic: true`. Even then only docs marked
`share: public` (`handoff new … --share public`) go out; a public bundle's checklist counts the
children nobody marked instead of naming them, and never links them either — a link names a child
as surely as a title does. Removing the mark closes the issue, but the issue
stays readable: publishing cannot be undone, so ask the user before marking anything public.

To hand work to someone through an issue instead, see
[`delegate-handoff`](../delegate-handoff/SKILL.md) (`export --to-issue`) — one handoff, or a whole bundle
as a parent issue with one issue per child, each returning on its own.

## Moving a handoff to another board

A handoff has **one board of record**. When work belongs on a different board — a draft on your
own board that is ready for the team, or work filed in the wrong place — move it, never copy it
(ADR 0011):

```text
handoff claim ID "moving it"
handoff move ID --to ../workspace/.agents/handoff [--group SECTION] [--id NEW-ID]
```

The doc lands on the target unclaimed, and an archived one-line pointer stays behind. Its
`depends_on` cannot cross boards, so it becomes an external blocker naming the ids it waited on.
`move` runs the same secret scan as `export`.

**The remote decides the trust boundary.** Same git host and owner, or a target with no remote,
proceeds. A different owner is refused and both remotes are named. Move only if the user confirms
the material belongs there, then name the target with `--to-remote HOST/OWNER`. A
`sensitivity: restricted` handoff never crosses a differing remote, even when named.

**Moving out of a declared child needs the target named, even under the same owner.** A board that
declares `parent` (its own committed `handoff.json`) is narrower than that parent by design — work
moves into it freely, but moving it back out is refused unless you name the target explicitly. The
one exception is a target with no remote: staying on this machine widens nothing. Moving in the
other direction, from the parent into the child, proceeds like any same-owner move
([ADR 0018](../../../docs/adr/0018-a-trust-boundary-is-its-remote-owner-and-a-child-board-narrows-it.md)).

## When the board refuses to let you write

`claim`/`release`/`export` can refuse with _"this doc is schema N and this CLI understands M"_.
That is not a bug and not something to work around: the doc carries fields your CLI does not know,
and writing it here would silently drop them. Update the payload (re-run `setup-handoff`), then
`./handoff migrate`. Reading — `list`, the index, the doc itself — keeps working throughout.

The reverse direction — a board that _predates_ the current schema — is never a refusal, because
writing to it is safe. It is a one-line note on the session banner, and, when you write from a
terminal, an **offer**: `claim`, `new`, `import` and the rest ask once whether to migrate first,
run it if you say yes, and do what you typed either way. Answer `n` freely; nothing about the
command changes. Nothing offers when there is nobody to ask — a hook, a script, `$HANDOFF_NONINTERACTIVE` —
and nothing offers while a lease is held in your section, since migration would refuse in that
state anyway. Migration rewrites every document on the board, so it asks first, refuses while
anyone holds a lease in your section, and never runs itself.

## 4. Work under the lease

Edit code and keep the doc current as you learn. The `posttool-edit` hook regenerates `INDEX.md`
after any doc change — **never hand-edit `INDEX.md`** (it is generated). Update the doc's
frontmatter and body, not the index.

## 5. Release with an honest status

```text
handoff release <id> --status open                                  # more work remains
handoff release <id> --status blocked --blocked-on <id|"external: …">   # waiting on something
handoff release <id> --for-review [--reviewer HANDLE] "<what you did>"  # finished — a reviewer acts next
handoff release <id> --status done --verified-by "<how you verified LIVE code>"
```

- **`done` means verified against the live code**, not "the doc says resolved." It **requires
  `--verified-by`** — a test you ran, a `file:line` you checked, an evidence string. Read the code,
  then close. `done` archives the doc and stamps `verified_at`.
- **`blocked` requires `--blocked-on`** — name the handoff id (or `external: …`) you are waiting
  on. The id is validated: naming a handoff that does not exist, or the doc itself, is refused,
  because an unclosable blocker leaves the doc blocked forever and it is never surfaced again. File
  the blocker first, or use `external: …` for something off the board. When the blocker closes
  `done` — including a retired standalone or a completed bundle — this handoff is surfaced as newly
  unblocked at the next session start.
- **`--for-review` is "finished, over to you" — the fourth honest answer.** Use it when the work is
  done as far as you can tell but somebody else should look before it closes: a junior handing back
  to a senior, or your own work parked to re-read with fresh eyes. It keeps `status: open`, leaves
  the doc on the board, sets `review: pending`, and drops the lease so the reviewer can claim it;
  the row then carries `⇤ review` in `list` and `AWAITING REVIEW` on the session banner, exactly as delegated work awaiting review does — so the next agent reviews it instead of starting it again. The
  reviewer closes it the ordinary way, with `--status done --verified-by`. `--for-review` together
  with `--status done` is refused — one hands the work on, the other closes it.
- **`--reviewer` names who it is waiting on** (ADR 0016). Without it, `AWAITING REVIEW` is addressed
  to every reader and therefore to none, and nothing tells a human that work is waiting on them. Pass
  a **tracker handle** — the login, not a display name — either at filing time (`new --reviewer`,
  when the person filing will review it) or at hand-back (`release --for-review --reviewer`):

  ```text
  handoff new auth-gap --title "…" --reviewer alice
  handoff release auth-gap --for-review --reviewer alice "parser done, wiring reviewed separately"
  ```

  It is **a pointer, never a gate**: nothing compares a closer against it, because a board has no
  roles and a session is not a person. On a board with a tracker it is projected as the issue's
  **assignee** — set when the issue is created and never reconciled afterwards, so reassigning in
  the tracker is a legitimate act that survives every later run. Set your own handle in
  `.agents/handoff.local.json` (`{"handle": "alice"}`, uncommitted) and the session banner tells you
  `AWAITING YOUR REVIEW` instead of the generic marker. `--reviewer` on a plain
  `open`/`blocked`/`done` release is refused — a release that names nobody as next has no reviewer to
  record, and silently dropping the handle would hide a mistyped hand-back. A leading `@` is
  stripped; a handle with whitespace, a colon or a quote is refused rather than reshaped, since a
  mangled handle becomes an assignment to somebody who does not exist.

- **A slice declares verification boxes, and the evidence names each one** (ADR 0041). A box is a
  line `- NAME — HOW TO CHECK IT` in `## Verify`, with NAME in lowercase. Name every box in
  `--verified-by` at `done`, or in the release note at `--for-review`. A box that starts `n/a` needs
  no name. A missing name prints a warning and the release goes on. Never tick a box in `## Verify`,
  because that edit voids the approval.
- **A slice hands back its open calls** (ADR 0041). An open call is a decision only the person can
  make. Write it as a line `- CALL — PICK — RISK` in `## Open calls`. The person answers on the same
  line after `— answered —`. A slice with an unanswered call goes back with `--for-review`, not
  `done`. `list` and the session banner show the count. `done` with an open call archives the doc
  and warns. The way back is `release --status open`, then `release --for-review`. Details are in
  [references/slices-and-hand-back.md](references/slices-and-hand-back.md).
- **Release only what you hold** (ADR 0027). `release` refuses a live lease held by another
  session, the same lease `claim` refuses — wait for it to expire, or ask the holder. An expired
  lease, or a doc nobody holds, can be released by anyone. A doc that is already `done` cannot be
  closed again, so the first closer's `verified_by` stands. `release --status open` or
  `--status blocked` on an archived doc **reopens** it: it moves back out of `archive/`, shows in
  `list` again, and loses its `verified_by` and `verified_at` — the closure stays in its Activity
  log. Run `handoff show <id>` first if you are not sure the doc is still open. An `open` or
  `done` release drops `blocked_on`, so there is nothing to clear by hand.
- **The gate is about evidence, not identity** (ADR 0015). Nothing stops you closing work you
  yourself asked to have reviewed: a board has no roles, and the same person in tomorrow's session
  is a different session id, so a rule keyed on that would fire on honest work and miss the rest.
  What the CLI does check is whether your `--verified-by` is word-for-word the account already in
  the doc — the delegate's reported Result, or, for on-board work, your own `## Current state`. It
  warns; for delegated work it refuses. Re-run the check and write what **you** observed.
- Don't hold a lease you are not working. The stop hook nags if you end a session still holding
  one — release it so others are not blocked.
- **A release refused for looking like a secret is not a bug to route around.** Redact the
  `--verified-by`/`--blocked-on`/note text and re-run. Reach for `--force-secret "<reason>"` only
  when it is a genuine false positive, and say concretely why the match is safe — the override is
  recorded on the doc's Activity log, not silently applied. `handoff scan <file>` checks a file with
  the same rules before you import it.

## Approval

Some work needs a person's decision before it goes on: approve, approve with changes, or reject.
A board records that as an **approval**, signed with the person's own hardware key
([ADR 0031](../../../docs/adr/0031-an-approval-is-signed-by-a-hardware-key-and-gates-nothing.md)).
Text such as "approved by alice" in a doc is not an approval, because any session can write it.

- **Ask; do not approve.** When work needs a decision, put the ask in `## Context`, `## Where`,
  `## Verify` and `## Decisions`, release the doc, and tell the person. Never run
  `handoff approve` yourself. The command signs as the person whose key is configured, and that
  person is not you.
- **The hook asks first.** On Claude Code, Copilot and Antigravity, a hook asks the person before
  `handoff approve` runs. Gemini CLI has no such prompt, so the key touch is the only one there. An
  unattended session (`claude -p`, the Copilot cloud agent, autopilot) gets a deny instead.
- **A touch the person did not expect is a refusal.** `approve` prints the decision and a hash
  before the key asks for a touch. If the person did not start it, they must not touch the key.
- **Check, do not trust.** `handoff verify-approval <id>` exits 0 only when a **signer** listed in
  the board's `signers` file signed with a hardware key and a touch, and the ask has not changed
  since. `list` and the session banner show `(verified)` or `(unverified)` next to the decision.
- **An approval gates nothing.** Closing a handoff never reads it, and an unverified approval is
  shown, not refused. A tool that needs a verified approval runs `verify-approval` and decides for
  itself.
- **Edits after approval.** A change to the four sections above voids the approval: ask again.
  Current state, Ruled out and Activity can change freely.

## `verify:` commands are not auto-run

A doc may carry a `verify:` command as a machine gate for `done`. It is **never executed
automatically** — a cross-repo doc is untrusted. `release --status done` prints it; you run it and
pass `--verified-by`. Only re-release with `--run-verify` if the install opted in
(`HANDOFF_ALLOW_VERIFY_CMD=1`) and the doc is local to this repo.

**Quote the command** — `verify: "sqlite3 'file:x?mode=ro' 'select 1;'"`. It is the one field
whose colons are not folded (that would corrupt the command), so an unquoted one breaks the doc's
YAML. Readers strip one surrounding quote pair, so the command still runs verbatim.

## Anti-patterns

- Editing a doc or its code without claiming → the hook denies it; claim first.
- Closing `done` on trust ("the doc said it was fixed") → the exact failure trackers rot into; the
  CLI refuses without `--verified-by`.
- Hand-editing `INDEX.md` or `TRACKER-DRIFT.md` → both are regenerated; your edit is lost and
  misleading.
- Closing a handoff `done` because its issue was closed in the tracker → that is drift, not
  evidence; check the live code, or reopen the issue.
- Writing a compaction brief that restates the diff → the next agent can read the diff; what it
  cannot recover is why you chose that approach and what you already ruled out.
- Filing a bundle without confirming its slices with the user → a roster nobody agreed to, re-sliced
  after the work has started.
- Writing child status into an orchestrator by hand, or hand-editing its `children:` list →
  the `## Children` table is generated and your edit is overwritten on the next `index`; use
  `handoff children add|rm` to change the roster.
- Pasting a secret/key/password/PII into a doc → it lands in git history; redact it and request the
  value via a safe channel (env var / secret-manager ref) instead.
- Sitting on a lease after you stop → blocks others; release `open`/`blocked`/`done`.
- Putting a handoff id in `blocked_on` → it belongs in `depends_on`, where the CLI can see it.
- Appending a `Resolution (date)` heading → that is what `## Current state` is for; rewrite it.
- Abandoning an approach without a `## Ruled out` line → the next session tries it again.
- Closing delegated work by quoting the delegate's own report back as `--verified-by` → refused,
  and rightly: nobody checked anything.
- Releasing finished-but-unreviewed work `open` (the "someone should look at this" signal is lost)
  or `done` (it archives work nobody reviewed) → that is what `--for-review` is for.
- Expecting `reviewer` to stop the wrong person closing a handoff → it is a pointer, not a gate; the
  check that exists is on the evidence, not on identity.
- Hand-editing a tracker assignee back onto the board because the two disagree → the tracker wins by
  design; the board is not corrected and nothing reports it.
- Exporting or delegating a handoff marked `sensitivity: restricted` → refused, with no override;
  do the work in this session instead.
- Ticking a box inside `## Verify` → that section is approved, so the tick voids the approval;
  write the result in the release evidence.
- Closing a slice `done` with an unanswered open call → the call is archived out of sight; hand the
  slice back with `--for-review`.
- Reaching for `--force-secret` to push past a real credential match → redact and rotate it
  instead; the flag is for false positives, and every use is permanently logged.
