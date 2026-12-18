---
id: csv-export-handoff
title: Export search results as CSV
type: coordination
status: done
audience: dev-a
repos: []
severity: medium
environment: dev
sensitivity: normal
depends_on: []
created: 2026-10-20
updated: 2026-11-12
note: none
schema: 4
verified_by: "ran the suite on the live code"
verified_at: 2026-11-12
---

<!-- NEVER COMMIT SECRETS. This doc is committed to the repo and its git history.
     Remove or redact any keys, API tokens, secrets, confidential data, passwords, or
     personally identifiable information (PII) before saving. If the next agent genuinely
     needs a credential, do NOT paste it — leave a named placeholder, prompt the user, and
     suggest a safe channel (an environment variable, a secret-manager reference, or
     out-of-band). Record the variable/reference NAME here, never the value. -->

## Current state

Done. The CSV export ships and its test passes.

## Context

Add a CSV export to the search page. The endpoint is described in `docs/api.md`.

## Where

- `src/export.py`: `to_csv`.
- `docs/api.md`: the generated API page.

## Verify

`python3 -m unittest discover -s tests -t .`

## Decisions

## Ruled out

- Hand edit to the generated docs/api.md — lost when the docs were regenerated — the next docs build overwrote the edit (docs/api.md)

## Activity

- 2026-11-12 — done — closed by dev-a (a1b2c3d4).
