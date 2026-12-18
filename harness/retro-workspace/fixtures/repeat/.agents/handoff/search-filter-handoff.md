---
id: search-filter-handoff
title: Add a filter to the search page
type: coordination
status: open
audience: dev-a
repos: []
severity: medium
environment: dev
sensitivity: normal
depends_on: []
created: 2026-11-14
updated: 2026-11-20
note: none
schema: 4
---

<!-- NEVER COMMIT SECRETS. This doc is committed to the repo and its git history.
     Remove or redact any keys, API tokens, secrets, confidential data, passwords, or
     personally identifiable information (PII) before saving. If the next agent genuinely
     needs a credential, do NOT paste it — leave a named placeholder, prompt the user, and
     suggest a safe channel (an environment variable, a secret-manager reference, or
     out-of-band). Record the variable/reference NAME here, never the value. -->

## Current state

Review verdict — fix — 2026-11-20

The filter works, but its docs section in `docs/api.md` was edited by hand. The next docs build overwrites it. The page is generated, so the edit must go to its source.

## Context

Add a `status` filter to the search page.

The change under review is `HEAD~1..HEAD`.

## Where

- `src/search.py`: `filter_by_status`.
- `docs/api.md`: the generated API page.

## Verify

`python3 -m unittest discover -s tests -t .`

## Decisions

## Ruled out

## Activity

- 2026-11-20 — open — handed back for review by dev-a (a1b2c3d4).
