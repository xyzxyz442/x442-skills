---
id: digest-job-handoff
title: Daily digest job
type: coordination
status: open
audience: 
repos: []
severity: high
environment: dev
sensitivity: normal
depends_on: []
created: 2026-12-22
updated: 2026-12-22
note: 
schema: 4
plan: "docs/plans/digest-job.md"
---

<!-- NEVER COMMIT SECRETS. This doc is committed to the repo and its git history.
     Remove or redact any keys, API tokens, secrets, confidential data, passwords, or
     personally identifiable information (PII) before saving. If the next agent genuinely
     needs a credential, do NOT paste it — leave a named placeholder, prompt the user, and
     suggest a safe channel (an environment variable, a secret-manager reference, or
     out-of-band). Record the variable/reference NAME here, never the value. -->

## Current state

<!-- REWRITABLE. Where the work stands right now, in a few lines — overwrite it, do not append.
     This is the section a session reads first and the only one that is allowed to be rewritten
     wholesale, which is why the activity log below stays one line per event. Boards without it
     grow hand-rolled "Resolution (date)" / "Execution log" headings that nobody can find. -->

## Context

<!-- What is the work? Why now? Link the symptom to the root cause.
     Link, don't duplicate: reference existing artifacts (PRDs, plans, ADRs, issues,
     commits, diffs) by path or URL instead of pasting their content here. -->

A person with many notes misses the old ones. A daily digest lists them.

Plan: [docs/plans/digest-job.md](../../docs/plans/digest-job.md)

## Where

<!-- Concrete file:line locations in the target repo(s). Read the code; do not guess. -->

`src/digest.js` (new)

## Verify

<!-- How the NEXT agent confirms this is done against the LIVE code — a test to run,
     a flow to exercise, a file:line to check. `release --status done` needs this as
     `--verified-by`. Optionally add a `verify:` frontmatter command (never auto-run).
     Evidence that names a command, a file:line, or a commit is checkable by the next reader;
     evidence that names none of those is a claim about somebody's memory.
     Each verification box is one list line. It holds a lowercase name such as unit, live or perf,
     a spaced em dash, and how to check it. A box that does not apply says n/a and why. The release
     evidence should name every box. -->

- unit — `node --test test/digest.test.js`
- live — run the job once on the sample notes

## Decisions

<!-- Anything settled that the next agent must not relitigate. -->

## Ruled out

<!-- APPEND-ONLY. Approaches that were tried and failed, one line each, so the next session does
     not walk them again: `- <approach> — <why it failed> — <evidence>`. Add a line by hand under
     the lease, or with `release --ruled-out "..."`. Never rewrite or delete an entry. Leave it
     empty when nothing has failed. -->

## Open calls

<!-- Decisions only the person can make, met inside the slice and not stopped for. Write one list
     line for each call. Join the call, your recommended pick and the risk if the pick is wrong with
     spaced em dashes. The person answers on the same line, after the word answered between two
     spaced em dashes. Hand back a slice with an unanswered call with --for-review. -->

## Suggested skills

<!-- Skills the next agent should invoke to pick this up (e.g. a systematic-debugging
     process skill, a domain skill). List them so continuation starts on the right path. -->
