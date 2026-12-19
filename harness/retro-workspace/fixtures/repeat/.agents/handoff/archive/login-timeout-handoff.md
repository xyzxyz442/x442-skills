---
id: login-timeout-handoff
title: Raise the login timeout
type: coordination
status: done
audience: dev-a
repos: []
severity: medium
environment: dev
sensitivity: normal
depends_on: []
created: 2026-11-10
updated: 2026-11-15
note: none
schema: 4
verified_by: "ran the suite on the live code"
verified_at: 2026-11-15
---

<!-- NEVER COMMIT SECRETS. This doc is committed to the repo and its git history.
     Remove or redact any keys, API tokens, secrets, confidential data, passwords, or
     personally identifiable information (PII) before saving. If the next agent genuinely
     needs a credential, do NOT paste it — leave a named placeholder, prompt the user, and
     suggest a safe channel (an environment variable, a secret-manager reference, or
     out-of-band). Record the variable/reference NAME here, never the value. -->

## Current state

Done. The login timeout is 30 seconds.

## Context

The login call times out on a slow network. Raise the limit.

## Where

- `src/login.py`: `TIMEOUT`.

## Verify

`python3 -m unittest discover -s tests -t .`

## Decisions

## Ruled out

## Activity

- 2026-11-15 — lease taken over from dev-a (a1b2c3d4) (expired 2026-11-15 09:00) by dev-b (e5f6a7b8)
- 2026-11-15 — done — closed by dev-b (e5f6a7b8).
