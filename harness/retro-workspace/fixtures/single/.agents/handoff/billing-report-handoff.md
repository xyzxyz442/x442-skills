---
id: billing-report-handoff
title: Fix the billing report total
type: coordination
status: open
audience: dev-a
repos: []
severity: medium
environment: dev
sensitivity: normal
depends_on: []
created: 2026-10-28
updated: 2026-12-07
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

The total rounds per line. Rework it to round once at the end.

## Context

The billing report total is off by a cent on some invoices.

## Where

- `src/billing.py`: `report_total`.

## Verify

`python3 -m unittest discover -s tests -t .`

## Decisions

## Ruled out

## Activity

- 2026-12-07 — reopened from archive by dev-a (a1b2c3d4).
