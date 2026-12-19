---
id: old-import-handoff
title: Fix the import path
type: coordination
status: done
audience: dev-a
repos: []
severity: medium
environment: dev
sensitivity: normal
depends_on: []
created: 2026-10-15
updated: 2026-11-05
note: none
schema: 4
verified_by: "ran the suite on the live code"
verified_at: 2026-11-05
---

<!-- NEVER COMMIT SECRETS. This doc is committed to the repo and its git history.
     Remove or redact any keys, API tokens, secrets, confidential data, passwords, or
     personally identifiable information (PII) before saving. If the next agent genuinely
     needs a credential, do NOT paste it — leave a named placeholder, prompt the user, and
     suggest a safe channel (an environment variable, a secret-manager reference, or
     out-of-band). Record the variable/reference NAME here, never the value. -->

## Current state

Done. The import path is fixed.

## Context

A module imports a path that no longer exists.

## Where

- `src/loader.py`: the import line.

## Verify

`python3 -m unittest discover -s tests -t .`

## Decisions

## Ruled out

- Keep the old import as an alias — the alias hid the wrong path from the linter — the loader test passed with a missing module (src/loader.py)

## Activity

- 2026-11-05 — done — closed by dev-a (a1b2c3d4).
