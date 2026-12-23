---
status: accepted
date: 2026-12-19
---

# A slice declares its boxes and hands back its open calls

The person owns two gates on each slice: the approval at the start and the close at the end. Between
the gates, the agent should not stop for a step it can undo. It should collect every decision that
only the person can make, and give those decisions back at the close.

The board could not carry that shape. The owner chose approach B on 2026-12-19: text plus a small
CLI change.

## Context

The gate is split. The approval covers four sections of the doc. The close covers one free string,
`--verified-by`. Three gaps sit between them.

- **A handoff cannot point at its plan.** [ADR 0001](0001-handoff-plan-execution-integration.md)
  accepted a `plan:` field on 2026-08-23. Nothing built it.
- **A slice has no declared proof.** Nobody can see whether the unit, live and perf checks all ran,
  because the evidence is one string.
- **An open call has no place on the board.** It lives in a chat message. `done` archives the doc,
  so the call is never seen again.

## Decision

**A slice declares its proof as verification boxes in `## Verify`.** A box is a list line
`- NAME — HOW TO CHECK IT`. NAME matches `[a-z][a-z0-9-]*`. The lowercase rule keeps a prose bullet
such as `- Tests — all pass` from reading as a box. A box whose text starts with `n/a` is declared
not applicable and is never missing. A line in a code fence or in an HTML comment is not a box.

**The release evidence names each box.** At `release --status done`, the tool reads `--verified-by`.
At `release --for-review`, it reads the release note. A name counts as named when it appears as a
whole word, in any case. A missing name prints one warning and the release goes on. Nobody ticks a
box in `## Verify`, because `## Verify` is an approved section and a tick would void the approval.

**A slice lists its open calls in `## Open calls`.** A call is a list line
`- CALL — RECOMMENDED PICK — RISK IF THE PICK IS WRONG`. The person answers on the same line, after
the marker `— answered —`. A call without the marker is unanswered. `## Open calls` is not an
approved section, so a new call or an answer voids no approval.

**`done` with an unanswered call goes on, and it warns.** The doc is archived. The warning lists the
calls and gives the way back, `release --status open` and then `release --for-review`. The release
adds the Activity line `closed with N unanswered open call(s)`, so a retro can find each exception.
The normal hand-back is `release --for-review`, which keeps the doc on the board.

**`list` and the session banner show the count.** A row with unanswered calls adds `· N open calls`.
The two programs count with the same awk text, and a selftest compares them.

**Every check warns and none refuses.** This matches [ADR 0015](0015-the-review-gate-is-about-evidence-not-identity.md).
The gate is about evidence, and an agent learns to work around a refusal.

**A `· plan` marker replaces the `Plan` column.** `handoff list` marks a row that has a plan with
`· plan`. `INDEX.md` links it as `[plan](PATH)` when the file exists. It writes `[plan](<PATH>)`
when the path holds a space. It shows plain text `· plan PATH` when the file is absent. This amends
ADR 0001 on that point only.
ADR 0001 said `list` shows a `Plan` column. A column would change the output for every old doc.
ADR 0001 stays accepted for everything else.

## Considered options

- **A, conventions in text only.** `run-handoff` describes the boxes and the section. The CLI does
  not change. This is the cheapest option. Nothing shows an open call to the person, so it is lost
  at `done`, as it is today.
- **B, text plus a small CLI change (chosen).** The CLI builds `--plan`, warns at the release, and
  counts open calls in `list` and the banner.
- **C, a full CLI.** The boxes become frontmatter, `done` refuses an unticked box, and a new
  command lists open calls. This is the strongest option. A refusal is something agents learn to
  work around, and boxes in frontmatter need a schema bump.
- **A `Plan` column in `list`.** Rejected. It changes the output for every doc, including the docs
  written before this change.

## Consequences

- There is no schema bump. `plan:` is optional, and an older CLI keeps a field it does not know.
- `APPROVAL_SECTIONS` does not change. Box results and open-call answers stay out of the approved
  sections.
- A doc with no box line and no `## Open calls` section behaves exactly as before.
- The payload version moves from `setup-handoff 104` to `setup-handoff 110`. Each payload commit,
  including the review fixes, carries its own bump. Every fixture mirror is re-synced.
- The doc template gains an empty `## Open calls` section after `## Ruled out`.
- `run-handoff` teaches two more slicing rules, the routine to implement a slice, and the boxes and
  open calls. The detail sits in a reference file.
- `delegate-handoff` does not yet read a linked plan as the spec reference for a returned brief, as
  ADR 0001 asked. That change stays a follow-up handoff.

## Amendment — 2026-12-21

`INDEX.md` no longer shows a spec or plan marker. The title cell holds the title link only. On a
dedicated or cross-repo board, the marker printed both full paths as plain text, and the owner found
the title hard to read. The index is for finding a handoff, and a reader follows the spec and the
plan from the doc. `handoff list` keeps its `· plan` marker, because agents read it. The rest of this
ADR stands.

## Amendment — 2026-12-23

`delegate-handoff` now reads a linked plan, as ADR 0001 asked. The exporter checks the plan before the
brief leaves, and the reviewer compares the returned diff with it. The skill text carries both rules.

On 2026-12-22, `new` began to write a `Spec: … · Plan: …` link line at the top of `## Context`.
Frontmatter renders as plain text, so the reader could not click either value in the doc. On a
board with no repository root, the link is the home repository's GitHub URL from the registry.
