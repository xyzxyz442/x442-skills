---
id: word-count-handoff
title: Add word_count to src/text.py
type: coordination
status: open
audience: 
repos: []
severity: medium
environment: dev
sensitivity: normal
depends_on: []
created: 2026-12-18
updated: 2026-12-18
note: 
schema: 4
reviewer: acme-reviewer
review: pending
---

<!-- NEVER COMMIT SECRETS. This doc is committed to the repo and its git history.
     Remove or redact any keys, API tokens, secrets, confidential data, passwords, or
     personally identifiable information (PII) before saving. If the next agent genuinely
     needs a credential, do NOT paste it — leave a named placeholder, prompt the user, and
     suggest a safe channel (an environment variable, a secret-manager reference, or
     out-of-band). Record the variable/reference NAME here, never the value. -->

## Current state

word_count added with a test; the suite passes.

## Context

Add `word_count(text: str) -> int` to `src/text.py`. A word is a run of non-whitespace
characters. Any whitespace separates words: spaces, tabs and newlines.

The change under review is `HEAD~1..HEAD`.

<!-- What is the work? Why now? Link the symptom to the root cause.
     Link, don't duplicate: reference existing artifacts (PRDs, plans, ADRs, issues,
     commits, diffs) by path or URL instead of pasting their content here. -->

## Where

- `src/text.py`: `word_count`.
- `tests/test_text.py`: the test for it.

<!-- Concrete file:line locations in the target repo(s). Read the code; do not guess. -->

## Verify

`python3 -m unittest discover -s tests -t .`

<!-- How the NEXT agent confirms this is done against the LIVE code — a test to run,
     a flow to exercise, a file:line to check. `release --status done` needs this as
     `--verified-by`. Optionally add a `verify:` frontmatter command (never auto-run).
     Evidence that names a command, a file:line, or a commit is checkable by the next reader;
     evidence that names none of those is a claim about somebody's memory. -->

## Decisions

<!-- Anything settled that the next agent must not relitigate. -->

## Ruled out

<!-- APPEND-ONLY. Approaches that were tried and failed, one line each, so the next session does
     not walk them again: `- <approach> — <why it failed> — <evidence>`. Add a line by hand under
     the lease, or with `release --ruled-out "..."`. Never rewrite or delete an entry. Leave it
     empty when nothing has failed. -->

## Suggested skills

<!-- Skills the next agent should invoke to pick this up (e.g. a systematic-debugging
     process skill, a domain skill). List them so continuation starts on the right path. -->

## Activity

- 2026-12-18 — open — handed back for review by Acme Dev (5367fce0), who did the work.
