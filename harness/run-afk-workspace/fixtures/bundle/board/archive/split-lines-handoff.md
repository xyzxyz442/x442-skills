---
id: split-lines-handoff
title: Split lines
type: coordination
status: done
audience: acme-api
repos: []
severity: medium
environment: dev
sensitivity: normal
depends_on: []
created: 2026-07-20
updated: 2026-07-20
verified_at: 2026-07-20
verified_by: python3 -m unittest
note:
schema: 4
home: acme-api
---

## Current state

Done.

## Context

The importer must split each line into cells.

## Where

`src/app.py`

## Verify

- unit — run the unit tests

## Decisions

## Ruled out

- Split on one space — a row with two spaces lost a cell — src/app.py:1
- Run verify with no setup — the check failed on a new clone — .agents/afk.json:1
- Read the file twice — it was slow — src/app.py:1

## Open calls

## Suggested skills
