# Handoff Protocol

A lease-based coordination board for work that crosses **sessions, agents, or repos**. One
directory (`.agents/handoff/`) holds every handoff doc; ownership is settled by an atomic
file lock, not by editing the doc. Wired by [`setup-handoff`](https://github.com/xyzxyz442/x442-skills)
and operated per the [`run-handoff`] discipline.

## What `./handoff` is

`<board>/handoff` is a **dispatcher**, not the CLI. It is a few dozen lines whose only job is to
say which board you are on and which CLI to run, then hand over. The CLI itself is ~180 KB and
changes constantly; a copy of it on every board (and in every test fixture) made each bugfix an
N-file regeneration, so board and binary were separated.

Nothing about how you invoke it changed — `./handoff list`, `./handoff claim <id>`, and every
wired hook command still point at `<board>/handoff`.

**Which CLI runs** — first match wins:

| Source             | Where                                                                                           |
| ------------------ | ----------------------------------------------------------------------------------------------- |
| `$HANDOFF_BIN`     | an explicit override — testing an unreleased CLI                                                |
| vendored copy      | `<board>/scripts/handoff-cli` — this board runs the CLI it was installed with                   |
| user-level install | `${XDG_DATA_HOME:-$HOME/.local/share}/handoff/handoff`, for a board carrying no copy of its own |

**Which board it acts on** — first match wins:

| Source                              | Where                                                                                                              |
| ----------------------------------- | ------------------------------------------------------------------------------------------------------------------ |
| `$HANDOFF_BOARD_PATH`               | explicit. `<board>/handoff` sets it to its own directory, so invoking a board's dispatcher always means that board |
| the CLI's own directory             | when the CLI file itself sits in a board — the vendored install, and every board predating the split               |
| `<repo>/.agents/handoff.local.json` | its `board` — one developer's choice, never committed                                                              |
| `<repo>/.agents/handoff.json`       | its `board`, what a cross-repo install records (`boardPath` is a legacy alias, still read)                         |
| `<repo>/.agents/handoff/`           | an in-repo board. Outside a repo, `./.agents/handoff/` only                                                        |

**Nothing above the repo is searched** (ADR 0010). A board in a parent folder is found once, by
setup, and written into config; a lookup that walked upward would resolve a board from whatever
workspace happens to enclose the repo — another trust boundary, reached silently.

**A linked worktree uses the board of its main checkout.** A relative `board` that names nothing in
the worktree is tried again from the main checkout. If that also names nothing, the board in the main
checkout's own `handoff.local.json` is used. Git names the main checkout, so this is not a search.

`$HANDOFF_BOARD_PATH` is how you point a repo at a different board **without editing any committed
file**. A board that is named but absent is a hard error, never a silent fallback to a different
one — writing leases into the wrong board is not a failure anyone would notice.

**The repo-location cache lives in the board**, as `.locations.json` — per machine, and listed in the
board's `.gitignore`. It used to be the `locations` map in `~/.agents/handoff.json`; that map is still
read until you move it. `./handoff locations` counts what is left there and `./handoff locations
--move` moves this board's entries, leaving the user file and every other entry in place. A write
from a terminal offers the same move.

`./handoff --which` prints both answers and where each came from. Reach for it whenever the board
behaves like a different board, or a fixed bug appears to still be present.

If no CLI resolves at all, the dispatcher says so and the **lease gate fails open**: edits to
handoff docs are allowed and the session banner says loudly that nothing is being checked. Denying
edits would leave people locked out of their own repo by an error whose fix the tool cannot run.
(An unparseable hook payload is the opposite case and still fails closed — there, ownership is
genuinely unverifiable.)

## Naming

Every handoff doc is a file named **`<id>-handoff.md`**, and the **id is the filename stem**
(e.g. `rbac-gap-handoff.md` → id `rbac-gap-handoff`). The tool auto-appends `-handoff` (idempotent),
so `handoff new rbac-gap` and `handoff new rbac-gap-handoff` both land `rbac-gap-handoff.md`, and
`claim rbac-gap` resolves to it. A file is a handoff doc **iff** it matches `*-handoff.md` — that
whitelist is why `README.md`, `INDEX.md`, `config`, and the `*-template.md` scaffolds are never
mistaken for handoffs.

Ids are always **lowercase kebab-case**, and the tool enforces it: whatever you pass is lowercased,
every run of non-alphanumeric characters becomes a single `-`, and leading/trailing dashes are
trimmed. So `handoff new "RBAC Gap"`, `new RBAC_Gap`, and `new rbac-gap` all land the same
`rbac-gap-handoff.md`, and `claim RBAC-GAP` resolves to it. An id with nothing alphanumeric in it
(`"!!!"`) is rejected rather than silently becoming `-handoff.md`.

This matters beyond tidiness: ids are compared as literal strings for lease directory names under
`.locks/`, for `blocked_on` cross-references, and by the hooks' case-sensitive `*-handoff.md` gate.
Without folding, `claim RBAC-Gap` and `claim rbac-gap` would take two separate leases on one doc —
and on a case-insensitive filesystem (macOS default) the edit gate would fail open.

Docs created before this rule keep their filenames — nothing is renamed, because a rename would
break `blocked_on` references and git history. `claim`/`release`/`touch` fall back to the old
spelling when only that file exists, so existing boards keep working; only new docs are slugified.

Frontmatter values are **colon-free**. The doc writes them as unquoted YAML, so a `:` inside a value
(`title: Handoff: auth`) turns the line into a nested mapping and breaks every frontmatter parser
that reads it — markdown preview included. `new` and `import` therefore fold any `:` to an em dash
(`Handoff: auth` → `Handoff — auth`) in every free-text value they write: `title` (including one
derived from a source H1), `note`, `audience`, and `severity`. `release` folds `blocked_on` the same
way, so the documented `--blocked-on "external: vendor ticket"` is stored as
`external — vendor ticket` — type either spelling. Write the em dash yourself rather than relying on
the fold. Ids and children are unaffected: they are slugified, which strips colons already.

## The rule

**Claim before you work. Release when you stop.**

```bash
cd .agents/handoff
./handoff list                                  # what exists, what's open, who holds what
./handoff show rbac-gap --section Verify        # read one doc by id (live or archived), never by path
./handoff search tenant rbac                    # find a doc by its words, live or archived
./handoff new rbac-gap --title "Close RBAC gap" # file a new handoff (or write the .md by hand)
./handoff claim rbac-gap "adding policies to the payment module"
#   ... do the work, updating the doc as you go ...
./handoff release rbac-gap --status done --verified-by "e2e green: rbac.e2e.ts"
```

`claim` **fails** if someone else holds a live lease. That is not an obstacle to route around —
pick a different handoff, or tell the user who holds it. Never edit a handoff doc you do not
hold the lease for (the hooks block it).

## Three types of handoff

Every doc carries a `type:` (absent ⇒ `coordination`, so legacy docs are unaffected):

| type                     | gate                                                      | lifecycle                                               | listed as              |
| ------------------------ | --------------------------------------------------------- | ------------------------------------------------------- | ---------------------- |
| `coordination` (default) | **claim before edit** — the lease gate blocks non-holders | `release --status open/blocked/done --verified-by`      | Open work              |
| `standalone`             | **exempt** — freely editable, no lease needed             | retire via `release --status done` (no `--verified-by`) | Standalone / reference |
| `orchestrator`           | **exempt** — freely editable, no lease needed             | `release --status done` only once every child is done   | Orchestrators          |

A **standalone** handoff is a self-contained reference/knowledge doc — a porting guide, an eval
report, a session-compaction brief. It is not claimable work: `claim` refuses it, the `pretool-edit`
gate allows editing it without a lease, and it is listed apart so it is not mistaken for open work.

An **orchestrator** indexes a **bundle** of related handoffs via a `children:` list. It holds no work
of its own — the children do — so it is never claimed. Its progress is **derived** from each child's
own frontmatter every time `list` runs, never stored: a written-down count is stale the moment a
child closes, which is the rot an orchestrator exists to prevent. A child naming no file is reported
`MISSING` rather than counted as done, and `release --status done` refuses while anything is
outstanding, so a bundle cannot be closed on a doc that says it is finished. When the last child
closes `done`, the bundle closes itself in the same release, but only if every child also carries its
evidence and none is awaiting review. Otherwise it stays open, and the release says which child
failed and why (ADR 0029).

The bundle doc carries that derivation as a **generated children table**, so a session that opens it
cold can pick up the bundle without reading every child first — which child is next, who holds it,
what it is blocked on, which children are not filed yet:

```markdown
## Children

<!-- prettier-ignore-start -->
<!-- handoff:children:begin -->

**1/3 done.** Outstanding — token-refresh-handoff (open), audit-logs-handoff (MISSING)

| Child                                       | Status    | Acts next | Severity | Updated    | Blocked on | Lease         |
| ------------------------------------------- | --------- | --------- | -------- | ---------- | ---------- | ------------- |
| [RBAC gap](./archive/rbac-gap-handoff.md)   | `done`    | acme-api  | high     | 2026-03-04 | —          | —             |
| [Token refresh](./token-refresh-handoff.md) | `open`    | acme-lib  | medium   | 2026-03-06 | —          | 🔒 dana       |
| `audit-logs-handoff`                        | `MISSING` | —         | —        | —          | —          | not filed yet |

<!-- handoff:children:end -->
<!-- prettier-ignore-end -->
```

Everything between the markers is **generated**, exactly like `INDEX.md`: it is rebuilt from the
child docs on every `index` run — which every mutating command already triggers — so it cannot
drift, and a hand-edit inside the markers is overwritten on the next run. The `prettier-ignore`
pair is there because the generated table is unaligned markdown — without it, a repo that runs
prettier over its docs would re-align the table on every commit and the next `index` run would
un-align it again, churning forever on a bundle nobody touched. Only the doc's prose
sections (Bundle, Sequencing, Notes) are yours to write. An existing bundle doc gains the section
automatically on the next `index`, above its Activity log.

**Rosters are bounded where they are read constantly.** The session banner shows a bundle as one
line with a count; `handoff list` shows the first few outstanding children and `… and N more`;
`list --verbose` restores the full roster. The generated table inside the bundle doc always carries
every child, one row each — nothing is lost, it is just not reprinted into every agent's context on
every session. One live board carries a bundle declaring 100 children of which 97 were never filed.

**A child that names no doc is reported, not silently tolerated.** `verify-setup-handoff.sh` flags
it as `bundle.children.dangling`: such a bundle can never close, because `release --status done`
refuses while anything is outstanding. Declaring a roster before authoring its docs is legitimate
planning, so this is detect-only — and `children add --stub` is the cheap fix, filing each missing
id as a real, claimable handoff rather than a thinner second kind of document (the verifier also
warns `bundle.child.verify_empty` for an open child whose `## Verify` holds only the template
comment — a child is sized to be checked on its own, so it has to say how):

```text
./handoff children add --stub <parent> <child> [child...]
```

It files a child that is ALREADY on the roster, which is the case it exists for.

Change the roster with `children`, never by hand-editing `children:`: the command canonicalizes each
id the same way `--children` does, so a child recorded under a spelling that names no file — and
therefore reads `MISSING` for the bundle's whole life — is not a failure mode you can reach.

```bash
./handoff new port-guide --standalone --title "Porting guide" # create a standalone doc
./handoff import ./NOTES.md --id notes --standalone           # bring an existing file onto the board
./handoff new auth-suite --orchestrator --children rbac-gap,token-refresh --title "Auth bundle"
./handoff children auth-suite                  # print the table without writing anything
./handoff children add auth-suite audit-logs   # grow the bundle (the child need not exist yet)
./handoff children rm auth-suite token-refresh # prune it
./handoff ready auth-suite                     # which children a worker could start now
```

`ready <bundle> [--json]` lists each child as ready or not ready. A child that is not ready shows
the first reason that applies, in this order:

1. No doc has its id, or the doc is a bundle or a standalone doc.
2. Its `status` is not `open`, its doc is in `archive/`, or it waits for a review.
3. Its `sensitivity` is anything but `normal`.
4. It has no `plan:`, the plan is not a relative path inside the repository, or the file does not exist.
5. A `depends_on` entry has not landed. An entry has landed when its `status` is `done`.
6. Somebody holds a live lease on it. Your own lease counts too.
7. It is **in flight**: it was exported and no result came back.

A ready child also shows the number of `### Task` headings in its plan, and a call estimate of
`tasks × 3 + 1`. A plan with no such heading shows `unknown`. The plan is read from the board's
repository. On a board with a repository of its own, it is read from the checkout you run the
command in. Like every read, it never contacts the remote, so a lease taken on another machine shows only after
a fetch. `claim` and `export` do check the remote. The command writes nothing and starts nothing, and it exits 0 whenever it can read the
bundle. `--json` prints `{"bundle", "children": [{"id", "ready", "reason", "severity", "plan",
"tasks", "calls"}]}`, with `null` for a value that is not known. `tasks` and `calls` are given for a
ready child only.

`import` copies a file in (never moves it), normalizing its frontmatter (`id/title/type/status/
created/updated`); if the source has no YAML frontmatter, a fresh block is prepended above the
content verbatim.

## How the lock works

- A lease is an atomic `mkdir` of `.locks/<id>/` — two agents racing cannot both win. (This is
  why ownership is _not_ stored in the doc's frontmatter: a frontmatter edit is read-modify-write
  and would let both claimants think they won.)
- Ownership lives **only** in `.locks/`. Durable state lives **only** in the doc's frontmatter.
  They cannot desync because neither duplicates the other.
- The lease records `session=<raw session id>` — the same id the tool puts in its hook payload.
  That equality is the whole basis of the enforcement gate.
- A lease expires after **4 hours** (`HANDOFF_TTL_HOURS`). Expired leases are **auto-reaped** at
  the start of every session, and an active session's leases are **auto-touched** on every edit,
  so a crashed session self-heals and a working one never expires mid-flight. `./handoff reap`
  and `./handoff touch <id>` remain as manual escape hatches.
- After a Claude Code compaction, the session-start hook re-injects the held handoffs' Current
  state, Verify, Decisions, and Ruled out, capped at `HANDOFF_COMPACT_DOC_CHARS` (2000) per doc and
  `HANDOFF_COMPACT_TOTAL_CHARS` (6000) in total, naming ids and never doc paths (ADR 0012). Other
  tools have no hook that can do this; re-read with `./handoff show <id>`.
- `./handoff mirror [--dry-run] [--repo <alias>]` projects this section's open work one way into the
  issue trackers its handoffs are homed at — one pass per tracker, through `scripts/tracker-<system>.sh`;
  the GitHub adapter uses `gh`, so no credential lives on the board. A handoff goes to the tracker
  declared for its `home` under `trackers` (ADR 0017), or, on a single-repository board that declares
  `external` instead, to that one tracker. Each issue carries the title, the labels and
  `## Current state`; a tracker with `"projection": "full"` also gets `## Context` and `## Verify`.
  `./handoff export <id> --to-issue` and `./handoff import --result --from-issue <id>` delegate one
  handoff through an issue in its home's tracker and bring the reply back for review (ADR 0011). A
  **public** repository is published to only when that tracker sets `allowPublic: true` AND the doc
  carries `share: public` (ADR 0013); visibility is checked on every run, for every tracker, before
  any of them is written to, and unknown counts as public. An issue records the identity of the board
  that wrote it, so a second board mirroring into the same tracker refuses and names the first.
- `./handoff move <id> --to <board>` transfers a handoff to another board (ADR 0011): it lands
  unclaimed through the target's own `import`, records `moved_from`, and leaves an archived
  pointer carrying `moved_to`. Same git host and owner, or a target with no remote, proceeds;
  a different owner needs `--to-remote host/owner`, and a restricted doc never crosses one.
- `./handoff checkpoint <id> ["current state"]` publishes progress without releasing: it rewrites
  `## Current state`, commits and pushes, and keeps the lease. Only the holding session may run it.

### On a board with a remote, the lock crosses machines

`mkdir` excludes every other process on **one** machine. What excludes the other machines is
`git push`, which is a compare-and-swap: `claim` writes the lease, commits it, and pushes, and a
rejected non-fast-forward push means somebody claimed first. That is real mutual exclusion with no
server, and the losing claim is undone rather than kept locally.

A board earns this by being **its own git repository with a remote**. Nothing changes on a board
without one: leases stay gitignored machine state, and no command touches the network.

|                                             | Board with a remote                                                                       | Local-only board                          |
| ------------------------------------------- | ----------------------------------------------------------------------------------------- | ----------------------------------------- |
| `.locks/`                                   | committed — shared state of record                                                        | gitignored — ephemeral machine state      |
| `claim`                                     | **strict**: fetches first, and refuses outright if the remote is unreachable              | offline, as always                        |
| `release`                                   | **optimistic**: commits and pushes, but a failed push is a warning and the release stands | offline, as always                        |
| every read (`list`, `index`, the edit gate) | offline and free                                                                          | offline and free                          |
| lease expiry                                | stamped from the lease's **commit time**                                                  | stamped from the claiming machine's clock |

The asymmetry between `claim` and `release` is the design. A claim asserts something about the
future ("nobody else may work this"), and asserting that without seeing the other machines' leases
is not exclusion — it is a local file. A release records something that already happened, so
refusing it offline would strand a lease whose holder has already stopped.

Expiry is read from the commit rather than the file because two machines' clocks do not agree: a
claimer running an hour fast would otherwise hand every peer a lease that already looks expired.

One thing to watch: a board that gains a remote later is still gitignoring `.locks/`, and that
combination is silent — every claim commits, pushes, and reports success while carrying no lease.
The next `claim` removes the rule and says so; `verify-setup-handoff.sh` reports it too.

## Current state, and why the activity log stays boring

`## Current state` is **rewritable**: overwrite it, do not append. It is where a session says where
things stand, and it is the first thing the next session reads.

`## Activity` is the opposite — **one line per event**, appended, never revised. Two live boards
grew activity logs forty entries deep with multi-paragraph revisions inside them, plus hand-rolled
`Resolution (date)`, `Execution log (date)` and `Recheck <date> — still unfixed` headings. All of
that is people improvising the rewritable channel the template did not give them. One section that
is always current, one that is always append-only, and neither has to do the other's job.

`## Ruled out` holds what was tried and failed, one line each —
`- <approach> — <why it failed> — <evidence>` — added by hand under the lease or with
`release --ruled-out "..."`, which runs the write-path secret scan. It is append-only by
convention, like Activity, but it is read at a different moment: before choosing an approach,
where Activity would have to be replayed to find a dead end. It is **optional and not a schema
change** (ADR 0012): a doc without it reads as nothing ruled out, and `migrate` never adds it.

`new --plan PATH` links a coordination handoff to the plan file that carries its slice. It writes
the optional `plan:` frontmatter field. The path stays relative to the repository: no leading `/`,
no `..` segment and no colon. A reader on another machine then resolves it the same way. An empty
value is refused, and so is a bundle or a standalone doc. A path that names no file only warns,
because a handoff is often filed before its plan is committed. The value goes through the
write-path secret scan before any message can print it. A credential-shaped value is refused, naming
the rule and never the value, unless `--force-secret "reason"` records the exception. `new --spec`
goes through the same scan. Both flags also refuse `|`, `<`, `>`, `)`, a carriage return, a tab and
a line break. Each one breaks a markdown table row or link. A spec URL that holds `)` cannot go
in `spec:`. Put it in the doc body instead. A `|` in a `--title` is dropped from the `INDEX.md`
cell only. `INDEX.md` shows neither the spec nor the plan: the index is for finding a handoff, and
a reader follows both from the doc. Frontmatter renders as plain text, so `new` also writes one
line at the top of `## Context`, such as `Spec: [PATH](TARGET) · Plan: [PATH](TARGET)`. A URL links
to itself, and a spec that names a board doc links to that doc. A path links relatively on a board
inside the repository. On a board with no repository root, it links
`https://github.com/OWNER/REPO/blob/HEAD/PATH`, from the origin the registry records for the
doc's `home`. Any other case shows the path as code. The line is written once and never rewritten. `list` marks the row with `· plan`, and
`export` names the plan in the brief and tells the executor to stop if the file is missing. `plan:`
is **optional and not a schema change** (ADR 0041): an older CLI keeps the field, and `migrate`
never adds it.

`## Verify` may declare verification boxes, one line each — `- NAME — TEXT` — with NAME in
`[a-z][a-z0-9-]*` and an em dash as the separator. A box whose TEXT starts with `n/a` is not
applicable and is never missing. Lines inside a fenced block or a `<!-- -->` comment block are text,
never boxes. The check is a **warning only**. `release --status done` compares `--verified-by` with
the boxes, and `release --for-review` compares the note, which may be empty. The warning names each
box that the text leaves out. A name counts as named only as a whole word, in any case, so
`unittest passed` does not cover the box `unit`. The release still happens, and a doc with no
boxes gets no warning.

`## Open calls` holds the decisions a slice hands back to the person. Each call is one list line. A
call is **answered** when its line holds the word `answered` between two em dashes. Each dash has a
space on both sides. A line that says only "answered" stays unanswered. Fenced and comment blocks
are text, never calls. A line that starts with a date is an Activity log line, not a call. `list`
and the session banner show the same count, `· 1 open call` or `· N open calls`. They show nothing
when every call is answered. `release --status done` **warns** with the count and lists each
unanswered call. It logs the exception on the Activity log and still closes the doc. It never
refuses. Boxes and calls are **optional and not a schema change** (ADR 0041). A doc with no box
line and no call line reads as having none.

## Two version numbers, and what each one does

A board carries **`payload`** (the installed CLI, templates and hooks) and **`schema`** (the
document format). They move at very different rates, and on a shared board they move _per person_.

- **`payload`** drift is a verifier warning saying re-run the installer. Nothing else.
- **`schema`** is the only thing that ever triggers a migration.

One number would mean a routine CLI bugfix prompting a whole-board rewrite for every member of
every group. The compatibility rule is deliberately asymmetric:

|                                        | Older CLI, newer document                                  |
| -------------------------------------- | ---------------------------------------------------------- |
| `list`, `index`, reading               | **works** — one warning naming both versions, printed once |
| `claim`, `release`, `export`, `import` | **refused**, naming both versions                          |

Refusing to write is what makes reading safe: warn-and-proceed covers reading and says nothing
about writing, so an older CLI could read a newer document, run `release` on it, and silently drop
every field it did not understand.

```text
./handoff migrate [--dry-run] [--yes]
```

**Migration moves structure, never values.** It adds, renames and moves keys — `environment: dev`
is the explicit spelling of what an absent environment already meant, not a new claim. It never
infers: not a sensitivity, not a summary seeded from an activity log. A script that stamps a
default sensitivity onto a document about a credential exposure writes an actively false claim, and
no script can decide which of forty activity entries is the current state. Judgment stays
lazy-on-touch, and `verify-setup-handoff.sh` lists what is still missing.

It is **gated**, because on a shared board it is a distributed mass write racing everyone's
in-flight work:

1. the board must be under version control — a whole-board rewrite with no history has no undo;
2. no live lease in this section — migrating rewrites the file its holder is working in (a lease
   in another section is somebody else's business and does not block);
3. a clean worktree, then fetch and fast-forward, so the rewrite starts from what everyone can see;
4. one commit, pushed as a compare-and-swap — a rejected push rolls the migration back rather than
   leaving it half-applied.

And it is **never silent**. An interactive caller is asked; a hook prints one line and does
nothing; `--yes` is the explicit consent for CI and local boards.

It is also **offered rather than waited for**. A board that is behind takes every write safely, so
nothing refuses it — which is exactly why it could sit at an old schema forever with `migrate`
never typed. A write command (`claim`, `release`, `new`, `import`, `export`, `children`) run from a
terminal therefore asks once whether to migrate first, runs it if you say yes, and **does the write
either way**: declining, a migration that hits one of its own gates, no answer at all — none of
them is a reason the command you typed fails. It stays quiet where an offer would be wrong: under a
hook or a script (no tty), under `$HANDOFF_NONINTERACTIVE`, and while any lease is held in this
section, since gate 2 would refuse the migration in that state and every `release` is holding one.

**Downstream forks extend with flat `x_*` keys**, which upstream validation ignores. Flat, not
nested — every frontmatter reader here is a line-matcher.

## Approvals

A person's decision on a handoff's ask, signed with their SSH hardware key (ADR 0031). It is shown
and never enforced: no release reads it.

```bash
./handoff approve ID --decision approve --note "TEXT" # under your lease
./handoff verify-approval ID                          # exit 0 only when verified
```

`--decision` is one of `approve`, `approve-with-changes` or `reject`. `verify-approval` prints one
line for each id: the result, or the first cause that stopped it.

- `approve` writes an `## Approval` section and signs it with the key git uses for SSH commit
  signing (`gpg.format ssh`, `user.signingkey`), through `gpg.ssh.program` when git names one.
  Your `handle` must be enrolled in `signers`.
- `signers` sits at the board root, in `allowed_signers` format: one line per signer, principal =
  tracker handle, `namespaces="handoff-approval"`, hardware key types only. It changes by review.
- An approval verifies when the signature checks out for the named signer, the `## Context`,
  `## Where`, `## Verify` and `## Decisions` sections are unchanged, and the signature carries the
  key's user-presence flag. Anything else is shown as `(unverified)` with the cause.

## Fields

| Field                                          | Meaning                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| ---------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `type`                                         | `coordination` (default; lease-gated work item), `standalone` (self-contained reference doc, gate-exempt), or `orchestrator` (an index over a bundle of children, gate-exempt). Absent ⇒ `coordination`. See "Three types of handoff".                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| `children`                                     | Orchestrators only: the handoff ids in the bundle. Progress is derived from them at read time and never stored here. Change it with `handoff children add\|rm`, not by hand.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             |
| `status`                                       | `open` (needs work) · `blocked` (waiting — see `blocked_on`) · `done` (verified, archived)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| `home`                                         | _(schema 4)_ **Which repo's tracker owns this handoff's issue.** Pinned by `new` (`--home`, else `$HANDOFF_REPO`, else the `audience` — a default is resolved to the registry alias it names, or left unset) and never changed afterwards — the issue keeps one number and one history while `audience` moves. Standalone docs carry none and are never mirrored; `migrate` backfills it, and a doc it cannot resolve stays unmirrored until someone sets one (ADR 0017).                                                                                                                                                                                                                                                                |
| `audience`                                     | **Which repo acts next** (cross-repo topology only). An agent in `main-api` only claims `audience: main-api` docs. This, not the lock, is what keeps a backend and a frontend agent off each other's toes. On a shared board, `handoff new` **requires** `--audience` (no default identity — see below).                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| `repos`                                        | Every repo the handoff touches (for search, and to scope `verify:`). Absent or empty (`[]`, the template default) means "this repo's own doc"; naming other repos marks it foreign and blocks `--run-verify`. Flow (`[a, b]`) and block (`- a`) lists both count, and the match is on the whole name — `[api-gateway]` is not repo `api`.                                                                                                                                                                                                                                                                                                                                                                                                |
| `schema`                                       | The document format version. Absent means schema 0 — written before the format was versioned, which is a known shape, not an unknown one. An older CLI **reads** a newer document and **refuses to write** it. `handoff migrate` moves them.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             |
| `depends_on`                                   | **Board ids only**, as a list — `group/id` for a handoff in another group of the same board (ADR 0021). Means _this cannot start before that lands_. `claim` **warns** when a target is still open and proceeds anyway — `depends_on` is about starting, and work legitimately starts out of order; `release --status done` is never gated on it. Set it with `new --after <id>` or `--after <group>/<id>`. If your blocker is a board id it belongs here, not in `blocked_on`.                                                                                                                                                                                                                                                          |
| `superseded_by`                                | The handoff id that replaced this one. First-class because it already occurred in the wild.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              |
| `environment`                                  | Which stage the work targets. An **open string**, not an enum — every fleet names its stages differently — but the common spellings are normalized (`prd`/`production`/`live` ⇒ `prod`; `stg`/`uat`/`qa` ⇒ `staging`). **Absent reads as `dev`**, so no existing doc changes meaning by gaining the field. Order them for your board with `environments` in `handoff.json`.                                                                                                                                                                                                                                                                                                                                                              |
| `role`                                         | Standalone docs only: what the doc is **for**, where `type` is its lifecycle. `steering` (the decisions and their evidence) · `spec` (what is to be built) · `reference` (knowledge transfer) · `brief-archive` (a finished delegation, kept). Absent ⇒ `reference`.                                                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| `sensitivity`                                  | `normal` (default) or `restricted` — a **handling flag, not an access boundary** (board membership is). `restricted` refuses `export` outright, prints a handling banner on `claim`, and is refused by a delegated agent's dispatcher. Absent reads as `normal`, and any value the CLI does not know reads as `restricted`; `handoff migrate` never backfills it. Set at `new --sensitivity restricted` or by hand; refused on a `--standalone` doc (never exported, so the flag has nothing to apply to). See "Sensitivity and the secret scanner" below.                                                                                                                                                                               |
| `spec`                                         | _(optional)_ what this work is specified by. Resolved by the reader in order — a path, then a URL, then a board id. Not validated at creation: a handoff is routinely filed before its spec is written.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| `external_ref`                                 | _(optional, schema 2)_ the ticket this work is planned under in this handoff's tracker — the one its `home` names. Set at `new --ref`, which refuses a value that does not match that tracker's `refPattern` in full, and refuses on a board with no tracker. `list --ref` filters by it. A pointer only — nothing calls the tracker (ADR 0011).                                                                                                                                                                                                                                                                                                                                                                                         |
| `share`                                        | _(optional)_ `public` marks a doc whose audience may be the public. Honoured only when the doc's own tracker sets `allowPublic`; on a private tracker it changes nothing. Set at `new --share public`; refused with `restricted` (restricted wins) and on standalone docs; `migrate` never backfills it (ADR 0013).                                                                                                                                                                                                                                                                                                                                                                                                                      |
| `reviewer`                                     | _(optional, schema 3)_ the tracker **handle** of the person this work is waiting on. Set at `new --reviewer` or `release --for-review --reviewer`; a leading `@` is stripped and a handle with whitespace, a colon or a quote is refused rather than folded, since a mangled handle assigns nobody. Projected as the issue's **assignee**, set on create and never reconciled — so reassigning in the tracker survives. A **pointer, never a gate**: nothing compares a closer against it (ADR 0016). Matched against `handle` in `handoff.local.json` to say `AWAITING YOUR REVIEW` on the banner.                                                                                                                                      |
| `blocked_on`                                   | The handoff id (or `external: …`) this one is waiting on. Validated at release: a blocker that names no doc, or the doc itself, is **refused** — an unclosable blocker deadlocks silently. `external: …` is accepted unvalidated, since it is for blockers off the board; it is stored colon-folded (`external — …`) to keep the frontmatter valid YAML. When the blocker closes `done` (including a retired standalone or a completed bundle), this handoff is surfaced as newly unblocked at the next session start.                                                                                                                                                                                                                   |
| `updated` / `verified_at` / `verified_by`      | `verified_at` is a claim about the **live code**, not the doc. `release --status done` stamps it, requires `--verified-by`, and now **persists that evidence as `verified_by`** rather than only as prose in the activity log — evidence that lives in a log can be read but not queried, which is how boards end up with hundreds of verification dates and a handful of retrievable checks. Evidence naming no command, file reference, or commit is reported by `verify-setup-handoff.sh`.                                                                                                                                                                                                                                            |
| `verify`                                       | _(optional)_ a command that machine-checks "done". **Never auto-run** — see below. **Quote it** — it is the one field whose colons are not folded, so an unquoted command breaks the doc's YAML; readers strip one surrounding quote pair.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| `delegated_to` / `delegated_at` / `brief`      | Written by `export`: who it went to, when, and the path to the rendered brief under `briefs/`. See "Delegating off-board".                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| `result_from` / `result_at` / `result_claimed` | Written by `import --result`: who reported back, when, and what they claimed (`done`/`partial`/`blocked`). A **claim**, not a verdict — `status` is untouched until a reviewer runs `release`. A new `export` clears `result_at`.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        |
| `review` / `executed_by`                       | `review: pending` has two writers. `import --result` sets it for work done off the board; `release --for-review` sets it for a collaborator who is on the board. While a review is pending, `release --status done` compares `--verified-by` against the executor's own account — the reported Result block, or, where there is none, the doc's `## Current state` — and a word-for-word match is **refused** when someone else reported the work and **warned** otherwise. `executed_by` is a different axis: whether a **human was in the loop** (`hitl` / `afk`), not who acted. It is set when work is handed out (`export --executed-by`), defaults to `afk`, survives an import, and decides what evidence a closure is asked for. |

## Configuration

**One filename, `handoff.json`, at every layer.** The layers are told apart by _where_ they sit,
not by what they are called — the same shape `AGENTS.md` already uses. Nearest wins:

```text
env  >  <repo>/.agents/handoff.json  >  <board>/handoff.json  >  built-in default
```

Environment is for **overrides** — a one-off run, debugging, CI. Normal operating configuration
belongs in a committed file, where it can be reviewed and where the whole team gets it.

Five predecessors are still **read**, each at lower precedence than the file that replaced it in
the same directory, so a board or repo that has not been re-installed keeps working untouched:
`<board>/config.json`, the KEY=value `<board>/config`, `<board>/repos.json`, `<board>/.version`,
and `<repo>/.agents/handoff.config.json`. Re-running the installer or the cross-repo sync folds
each into `handoff.json` and renames the old file to `*.superseded` — renamed, never deleted.

One consequence worth knowing: because the registry now shares a file with the board's policy, a
**corrupt `handoff.json` is fatal to every command** rather than degrading one feature. That is the
right direction — a board whose own config will not parse should not answer questions about itself —
and it is loud: exit 3, naming the file and the parse error. A board still on the standalone
`repos.json` keeps the old softer behavior, so nothing regresses for an install that has not moved.

**`<board>/handoff.json`** — board-global. On a shared board this file is read by every member
repository, so it must never carry any one repo's identity.

| Key              | Default                    | Meaning                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| ---------------- | -------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `topology`       | `"single-repo"`            | `single-repo` or `cross-repo`. Structural; the installer owns it.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| `repoName`       | `""`                       | This board's repo. Written for a single-repo board **only**.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    |
| `groups`         | `[]`                       | Sections a shared board hosts, as a JSON array.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| `groupLayout`    | `""`                       | `subfolder` or `prefix` — how each section is laid out.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| `ttlHours`       | `4`                        | Hours a claim holds before it self-reaps.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| `allowVerifyCmd` | `false`                    | `true` lets `release --run-verify` execute a command from a local doc.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                          |
| `environments`   | `["dev","staging","prod"]` | The board's environment ladder, lowest first — what `environment` is ordered by.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                |
| `trackers`       | _(none)_                   | One tracker per repository alias (ADR 0017): `{"<alias>": {"kind": "issues"\|"sprints", "system": "<name>", "repo": "<owner>/<name>", "refPattern": "<extended regex>", "projection": "summary"\|"full", "allowPublic": true}}`. A handoff reaches the entry its `home` names; an alias with no entry is never mirrored. Every `repo` must share one host and owner, and the board's own remote if it has one — one board is one trust boundary. `projection` defaults to `summary`. Read from the board file only, and preserved across a re-install.                                                          |
| `external`       | _(none)_                   | The single pre-0017 tracker, still honoured on a **single-repository** board, where it serves every document and `home` is not consulted. On a cross-repository board it routes nothing and the verifier warns. Shape (ADR 0011): `{"kind": "issues"\|"sprints", "system": "<name>", "refPattern": "<extended regex>"}`. `kind` decides what the tracker may later be used for — a sprint tool is never mirrored. Read from the board file only; a member repository cannot override it. `allowPublic: true` is the board half of publishing to a public repository (ADR 0013); it is read only from this file. |
| `schema`         | current on a fresh board   | The board's DOCUMENT schema, and the only migration trigger — distinct from the payload version, which moves on every CLI fix.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| `_generated`     | absent                     | **Owned by the tooling — do not hand-edit.** The cross-repo sync writes `repos` (the projected registry) here and the installer writes `payloadVersion`. Fenced off under one key so a re-sync can never clobber your `ttlHours` and a hand-edit can never masquerade as a projection of the manifest.                                                                                                                                                                                                                                                                                                          |

**`<repo>/.agents/handoff.json`** — per-consumer, written only for cross-repo installs.

| Key     | Meaning                                                                             |
| ------- | ----------------------------------------------------------------------------------- |
| `repo`  | This repo's identity on the board (its `audience` name).                            |
| `group` | This repo's section, on a grouped board.                                            |
| `board` | Path from this repo to the shared board. `boardPath` is a legacy alias, still read. |

**A key names its subject from the point of view of the file it sits in.** That is why the board
says `repoName` ("the repo this board belongs to") where a member repository says `repo` ("who I
am on this board") — and why `groups` is the sections a board hosts while `group` is the one section a
repo is in. The two identity keys are not two spellings of one entry: they are **never written to
the same board.** `repoName` goes in the board config for a single-repo board only, and a
single-repo board has no repo config at all; a cross-repo board must name no repo of its own and
gets one repo config per member instead. Either spelling resolves to the same value, so a board
that predates the split keeps working (ADR 0006).

This is not licence for aliases generally. `board` and `boardPath` really are two names for one
key in one file, and that is drift: `board` is canonical, `boardPath` is read-only and on its way
out. The test is whether the two names sit in the same file describing the same subject.

**Environment overrides** keep the `HANDOFF_` prefix, so the two are never confused: a `HANDOFF_`
name always means "override this run", a camelCase key always means "configured".

The full surface is below. It is listed in full deliberately: the names that drifted from the
tool's own vocabulary were the ones nobody had written down, so an undocumented name is treated
here as a defect rather than an omission.

**Public — set these yourself.**

| Name                       | Overrides                                                                                                       |
| -------------------------- | --------------------------------------------------------------------------------------------------------------- |
| `HANDOFF_BOARD_PATH`       | Which board this CLI acts on. Beats every config layer.                                                         |
| `HANDOFF_BIN`              | Which `handoff` binary the dispatcher runs.                                                                     |
| `HANDOFF_REPO`             | This repo's identity on the board (repo config `repo`, board config `repoName`).                                |
| `HANDOFF_GROUP`            | This repo's section on a grouped board (config key `group`).                                                    |
| `HANDOFF_GROUPS`           | The board's sections (board config key `groups`).                                                               |
| `HANDOFF_GROUP_LAYOUT`     | `subfolder` or `prefix` (board config key `groupLayout`).                                                       |
| `HANDOFF_TTL_HOURS`        | Lease lifetime (board config key `ttlHours`).                                                                   |
| `HANDOFF_ALLOW_VERIFY_CMD` | Permit `release --run-verify` (board config key `allowVerifyCmd`).                                              |
| `HANDOFF_ENVIRONMENTS`     | The environment ladder (board config key `environments`).                                                       |
| `HANDOFF_SESSION_ID`       | Who is acting. Falls back to `CLAUDE_SESSION_ID`, `CLAUDE_CODE_SESSION_ID`, then `ANTIGRAVITY_CONVERSATION_ID`. |
| `HANDOFF_NONINTERACTIVE`   | Never prompt. Set it in CI, where a prompt is a hang.                                                           |
| `HANDOFF_ROSTER_LIMIT`     | How many roster entries a bundle prints before eliding (default 5).                                             |

**Internal — set by the machinery. Reading them is fine; setting them is not supported.**

| Name                   | Set by                                                                                                                                                                                                                                                                      |
| ---------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `HANDOFF_BOARD_SOURCE` | The dispatcher, so `--which` can say how the board was resolved.                                                                                                                                                                                                            |
| `HANDOFF_CLI_PATH`     | The dispatcher, naming the binary it chose.                                                                                                                                                                                                                                 |
| `HANDOFF_CLI_SOURCE`   | The dispatcher, naming which rung of the ladder answered.                                                                                                                                                                                                                   |
| `HANDOFF_NO_MAIN`      | The self-test alone, to source the CLI without running its dispatch block.                                                                                                                                                                                                  |
| `HANDOFF_HDPATH`       | **Legacy.** The relative board path that payloads before 22 baked into each tool's hook command. `hooks.sh` still reads it so those installs keep printing the right path in a deny message; nothing sets it any more. Not a board override — that is `HANDOFF_BOARD_PATH`. |

`CLAUDE_SESSION_ID`, `CLAUDE_CODE_SESSION_ID` and `ANTIGRAVITY_CONVERSATION_ID` are **vendor-owned** and read as fallbacks only.
They are never renamed or aliased here, and neither is `USER`.

Two more names live in the **installer**, not in this payload, and are never read by anything
under `<board>/`: `HANDOFF_TOOL` and `HANDOFF_PRIMARY`, which `setup-handoff.sh` passes to
`merge-hooks.py`. They are listed here only so a `grep` for `HANDOFF_` has no unexplained hits.

Two keys behave differently on re-install, deliberately:

- **`ttlHours` is preserved.** Once you commit a value, re-running the installer keeps it. Lease
  policy is a team decision, not something an install should quietly revert.
- **`allowVerifyCmd` follows its `--allow-verify-cmd` flag** and is **not** preserved. It permits
  `release --run-verify` to execute a command out of a doc, and a security opt-in that nobody
  re-affirmed is not one worth inheriting.

JSON has no comments, which is why this table exists. The config is **parsed, never sourced** — on a
shared board it is written by every member's installer, so executing it would let one repo run shell
in its siblings' sessions.

## Shared (cross-repo) board: per-repo identity

A cross-repo board is **shared by N repos**, so no single repo's name may live in the board's
`handoff.json` — the last installer to run would clobber every sibling's identity. Instead each
consuming repo commits its own `.agents/handoff.json` (table above), and `hooks.sh` finds it
by resolving the calling repo: the `--project-dir` anchor in the hook command first, then the git
toplevel. Audience routing, the INDEX label, and `doc_is_local` therefore reflect the **calling**
repo, not whoever installed last.

On a shared board, `handoff new` **requires** `--audience <repo>` when no identity resolves.

Single-repo boards keep it simple: no repo config file at all, identity comes from the board's own
`repoName`.

## Two rules that exist because trackers rot

1. **`done` means verified against the live code, not "the doc says resolved."** `release
--status done` **requires `--verified-by "<how>"`** — a test run, a `file:line`, an evidence
   string — recorded into `verified_at` and the Activity log. Trust-closing is disabled. When the
   work is finished but somebody else should look before it closes, `release --for-review` is the
   honest answer: `status` stays `open`, the doc stays on the board, the lease drops so the reviewer
   can claim it, and the row carries `⇤ review` until they close it with `--verified-by`.
2. **Generated state is generated** and must never be hand-edited. A hand-maintained tracker is
   exactly the thing that goes stale.
   - `INDEX.md`, the month indexes and an orchestrator's `## Children` table come from `./handoff index`.
     It reads the docs' own frontmatter, and the hooks run it after every doc edit.
   - `TRACKER-DRIFT.md` comes from `./handoff mirror`. It exists only while the tracker and the board
     disagree.

## Authoring a doc: redact, suggest, link

- **Redaction (docs are committed).** A handoff doc lives in the repo and its git history — a
  pasted secret persists there. Remove or redact any keys, API tokens, secrets, confidential data,
  passwords, or PII before saving. If the next agent genuinely needs a credential, do **not** paste
  it: leave a named placeholder, prompt the user, and suggest a safe channel (an environment
  variable, a secret-manager reference, or out-of-band) — record the variable/reference **name**,
  never the value. `handoff new` and `release --status done` print a reminder.
- **Suggested skills.** List the skills the next agent should invoke to pick the work up, so
  continuation starts on the right path.
- **Link, don't duplicate.** Reference existing artifacts (PRDs, plans, ADRs, issues, commits,
  diffs) by path or URL instead of pasting their content into the doc.

## Sensitivity and the secret scanner

Two protections from ADR 0005 layer on top of the redaction habit above.

**`sensitivity: normal | restricted`** on a `coordination` or `orchestrator` doc marks work that
must never leave the board. Absent reads as `normal`; `handoff migrate` never backfills it —
stamping a default sensitivity onto a document about a credential exposure would write an actively
false claim, so it is set by the author, at `new --sensitivity restricted` or by hand. It is
refused at creation on a `--standalone` doc: a standalone/reference doc is never exported, so the
flag has nothing to apply to.

**An unknown value is handled as `restricted`.** Case, spaces and a trailing `# comment` do not
matter. A typo such as `restrcted` still keeps the doc on the board, and the refusal quotes the
value so that you can correct it.

**Every `sensitivity` line in the frontmatter counts.** `new` writes `sensitivity: normal`, so a
line that you add below it is a second one. The doc is `normal` only when every such line says so.
A line also counts when its key has a capital, quotes, an indent or a space before the colon.

**It is a handling flag, not an access boundary.** Board membership is the access control —
anyone who can read the board can read a restricted document. What `restricted` changes is what
the tooling **does** with the document:

- `export` refuses it outright, with no override. A bundle export refuses the WHOLE bundle if the
  parent or any child is restricted, before a cover file, a child brief, a lease, or a stamp is
  written.
- `claim` still succeeds, then prints a handling banner restating the boundary.
- The session-start banner marks the row:
  `[🔴 RESTRICTED — never export or delegate; do it in this session]`.
- A dispatch to a delegated or external agent refuses it (`misrouted`, exit 77 in `delegate-run`).
- The board index still shows a restricted doc's **title**. Redacting it would make the board
  useless for exactly the work that most needs coordination, and the id discloses as much as the
  title does.

**The secret scanner runs on the CLI write path** — `new`, `release`, `import`, `import --result`, and
`export` — not as a pre-commit hook: a pre-commit hook has nothing to attach to on a board that is
not a repository, which is precisely the board most likely to need it. `export` scans the
**rendered brief**, before the claim and before anything is written — the outbound half that used
to be missing, when only a returned brief was ever checked for a pasted credential. On a match the
command dies naming the RULE that fired, never the value, and nothing is written — no doc, no
brief, no lease, no stamp.

**`--force-secret "<reason>"`** overrides the scanner on `new`, `release`, `import`, `import --result`,
and `export`. The reason is required and is recorded on the doc's Activity log next to the rules that
fired — the honest answer to a scanner that will occasionally misfire on legitimate prose is a
recorded decision, not a silent bypass. It overrides the scanner only: nothing overrides
`sensitivity: restricted` on export.

**`scan <file>...`** asks the same scanner about files that are not on the board. It prints one line
`FILE: RULE, RULE` for each file with a match, and never the value. It exits 0 when every file is clean,
1 on a match, and 2 when a file cannot be read or none is given. It writes nothing and needs no lease.

## `verify:` is safe by default

A doc may carry a `verify:` command as a machine gate for `done`. Because a cross-repo doc is
**untrusted** (you read it from a repo you did not write), the command is **never run
automatically**. `release --status done` prints it and relies on `--verified-by`. Auto-execution
requires BOTH `--run-verify` on the command line AND the install-time opt-in
`HANDOFF_ALLOW_VERIFY_CMD=1`, and even then only for a doc that belongs to this repo — `repos:`
absent or empty, or naming this repo outright. A doc scoped to other repos never auto-executes.

**Quote the command.** It is the one field the colon fold does not apply to — folding would
corrupt the command itself — so a command containing `:` (nearly all of them do) must be quoted
or the doc stops being valid YAML:

```yaml
verify: "sqlite3 'file:graph.db?mode=ro' 'select count(*) from embeddings;'"
```

Readers strip one surrounding quote pair, so the command still reaches the shell verbatim. An
unquoted command keeps working, but only for tools that read frontmatter the way this board does;
a strict parser (markdown preview included) rejects the whole doc.

## Delegating off-board

Every command above assumes the person doing the work has this board — leases, hooks, skills, all
of it. `export`/`import --result` are for when they do not: a contractor, a junior engineer,
another team, or an AI tool with no `.agents/handoff/` installed. The judgment for when a handoff
is ready to leave and how to review what comes back lives in the `delegate-handoff` skill, not
here; this section documents the mechanics the CLI enforces.

```bash
./handoff export rbac-gap --to "a contractor" --branch fix/rbac-gap
#   ... they pull the branch, do the work, fill in the Result block, open a PR ...
./handoff import --result briefs/rbac-gap-handoff.brief.md
./handoff release rbac-gap --status done --verified-by "reproduced their fix: e2e green"
```

**`export <id>`** claims the id (unless `--no-claim`), stamps `delegated_to`/`delegated_at`/
`brief` on the doc, and renders `briefs/<id>.brief.md` — a single self-contained markdown file
carrying:

- a **preflight** the executor runs before touching anything, checking their checkout's root
  commit against the one recorded at export time, so a brief naming `src/auth/tenant.ts:88` can
  never silently land against the wrong repository's file at that path;
- the assignment itself — Context, Where, Decisions, Verify — copied from the doc;
- an **executor contract** inlining the scope discipline, evidence requirements, secret redaction,
  and no-`rm` rule that the missing hooks and skills would otherwise carry;
- an empty **Result** block bounded by `<!-- handoff:result:begin/end -->` markers, with
  `result_status`, `result_by`, `result_at` left blank in the frontmatter for the executor to fill.

Refuses on a `standalone` handoff (send the file — it is already self-contained) and on one
already `done` (nothing left to delegate). On an `orchestrator` it renders one cover brief with the
Sequencing section plus one brief per child.

A lease **this session already holds** is extended rather than re-claimed, so `claim X` then
`export X` works and ends with the full TTL a fresh claim would have given. A lease held by
**another** session still refuses — and on a bundle it refuses the whole export before anything is
written, rather than stranding half the children claimed and stamped.

**Repo identity on a grouped board.** When a handoff's `audience` names a repo other than the one
`export` runs in, the target is resolved through `_generated.repos` in `<board>/handoff.json` — the
projection of the
group manifest that `register-cross-repo-handoff`'s sync writes, where each member carries its path
(relative to the board) and its root commit as an attestation. `export` reads the live root commit
at that path and records identity only when the two agree; a stale entry, a missing registry, an
undeclared or doubly-claimed audience, or an unreachable checkout each degrade to
`repo_root_commit: unverified` with a warning naming the cause. It never matches an audience
against a directory name. `_generated` is generated — fix the manifest and re-sync, do not edit it.

**Commit the brief** before telling the executor — they pull it from the branch, they are not
attached a file out of band. `export` prints a reminder to redact anything that should not enter
git history before that commit.

**`import --result <brief>`** reads the executor's filled-in brief back. It refuses, in order: an
unrecognized `brief:` format version; a `repo_root_commit` that does not match this checkout
(`unverified` requires `--force-repo` and your own manual confirmation); an id that does not
resolve to a live handoff; a missing or invalid `result_status`; a Result block still holding only
the template's placeholder comments; a Result whose text matches the shape of a committed
credential; and a target doc that was never delegated, or whose `brief:` pointer names a different
file — stops a stray or hand-edited `handoff:` id from stamping a result onto a doc that was never
exported. Passing all of those, it splices the Result under `## Result (reported)` — replacing
on re-import rather than duplicating — and stamps `result_from`, `result_at`, `result_claimed`,
and `review: pending`.

**It never writes `status`.** Not for `done`, not even for `blocked`, which still needs a reviewer
to supply a validated `--blocked-on`. `result_claimed` sits in the frontmatter next to a `status`
field it did not touch, precisely so nobody mistakes an executor's account for a verdict.
`release --status done --verified-by "..."` remains the only way this handoff closes, same as
every other handoff on the board — the reviewer runs it after reproducing the evidence themselves,
not after reading that someone else claims to have done so.

## Closed handoffs, by month

`INDEX.md` shows live work and one line for each month of closed work. Each line links a **month
index**, such as `archive/INDEX-2026-12.md`. A prefix board names the group too, as in
`archive/INDEX-auth--2026-12.md`.

- The month is the month of `verified_at`, or of `updated` when `verified_at` holds no date. A handoff
  with neither is in `INDEX-undated.md`.
- The newest handoff is first. The children of a closed bundle follow it, marked `↳`, in its month.
- A month index is written only when its content changes, so a claim never touches one.
- When the last handoff of a month is reopened, the file stays and says that the month is empty.

To find one handoff, search instead of reading the lists:

```bash
./handoff search tenant rbac # every word must occur, in any order
./handoff search --month 2026-12 --repo acme-api
./handoff search "exact phrase" --status done --limit 5
```

- A word is literal text, and case is ignored. Put `--` before a word that starts with a dash.
- Live handoffs come first, then closed ones, newest first. The default limit is 20.
- A word is matched against the id, the title, the text, and the fields `note`, `external_ref`,
  `blocked_on` and `verified_by`. The `-handoff` at the end of an id does not count.
- A word is not matched against `audience`, `repos`, `severity` or `type`. `--repo` covers the first two.
- A hit shows the first line of the text that holds one of the words.
- Search reads your section. With no section set, it reads all of them.
- Comments in a handoff are not searched, because the template puts the same ones in every handoff.
- A restricted handoff matches on its id and title only, and shows none of its text.

The handoff files do not move, so a link or a path into `archive/` stays true
([ADR 0052](https://github.com/xyzxyz442/x442-skills/blob/main/docs/adr/0052-closed-handoffs-are-indexed-by-month.md)).

## Reading a board from a program

`list`, `show` and `search` take `--json`, so a program never has to parse a table. It needs `python3`.
Like the text forms, it is read-only and offline.

```bash
./handoff list --json               # {"schema": 1, "handoffs": [...]} — the live handoffs
./handoff show rbac-gap --json      # {"schema": 1, "handoff": {...}} — one, live or archived
./handoff search tenant rbac --json # {"schema": 1, "total": 7, "handoffs": [...]}
```

- **Check `schema` first.** A change that would break a reader moves the number.
- An absent value is `null`. `path` is relative to the board.
- `lease` is `null`, or an object with `state` (`held` or `expired`), `owner` and `expires`. The deadline
  is in seconds since 1970.
- `children` is `null`, or `{"done": 1, "total": 3}` on a bundle.
- `month` is the month a closed handoff is listed in, as `YYYY-MM` or `undated`. It is `null` on a live one.
- `show` adds `verified_by` and `body`, the text after the frontmatter.
- `total` counts every match, also those that `--limit` leaves out.
- With no section set, `list --json` covers every section, and `group` names the section.
- The output can hold the text of a restricted handoff, as `show` does. The field `restricted` marks it,
  and the same handling rule applies to the program that reads it.

## Layout

Machinery lives in subfolders; the board root holds only the entry point and the content.

```text
.agents/handoff/
├── handoff                 # the lease script — the entry point, stays at the root
├── README.md               # this file
├── INDEX.md                # GENERATED — never hand-edit
├── TRACKER-DRIFT.md        # GENERATED by `mirror` — present only while the tracker disagrees
├── config                  # TOPOLOGY + REPO_NAME (committed)
├── scripts/
│   └── hooks.sh            # the enforcement hooks
├── templates/
│   ├── handoff-doc-template.md          # scaffold for `handoff new`
│   ├── handoff-standalone-template.md   # scaffold for `handoff new --standalone`
│   ├── handoff-orchestrator-template.md # scaffold for `handoff new --orchestrator`
│   └── handoff-brief-template.md        # scaffold for `handoff export`
├── *-handoff.md            # open + blocked handoffs
├── archive/*-handoff.md    # done / superseded
├── archive/INDEX-*.md      # GENERATED — one list of closed handoffs for each month
├── briefs/*.brief.md       # rendered by `export`, committed for the executor to pull
└── .locks/                 # live leases (gitignored)
```

A board installed before this layout keeps `hooks.sh` and the templates at the root. Re-running
`setup-handoff` migrates it (`git mv`, so history follows) and rewrites each tool's hook command to
the `scripts/hooks.sh` path. Until then nothing breaks: `hooks.sh` locates the board root by probing
for the sibling `handoff` CLI, and the CLI falls back to root-level templates.
