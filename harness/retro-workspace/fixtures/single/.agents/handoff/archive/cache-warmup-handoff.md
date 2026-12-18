---
id: cache-warmup-handoff
title: Warm the cache after deploy
type: coordination
status: done
audience: dev-a
repos: []
severity: medium
environment: dev
sensitivity: normal
depends_on: []
created: 2026-11-05
updated: 2026-11-10
note: none
schema: 4
verified_by: "ran the suite on the live code"
verified_at: 2026-11-10
---

<!-- NEVER COMMIT SECRETS. This doc is committed to the repo and its git history.
     Remove or redact any keys, API tokens, secrets, confidential data, passwords, or
     personally identifiable information (PII) before saving. If the next agent genuinely
     needs a credential, do NOT paste it — leave a named placeholder, prompt the user, and
     suggest a safe channel (an environment variable, a secret-manager reference, or
     out-of-band). Record the variable/reference NAME here, never the value. -->

## Current state

Done. The cache warms from a job after the config loads.

## Context

The first request after a deploy is slow. Warm the cache.

## Where

- `src/cache.py`: `warm`.

## Verify

`python3 -m unittest discover -s tests -t .`

## Decisions

## Ruled out

- Warm the cache at import time — the worker starts before the config loads — the first request after a deploy was still slow (src/cache.py)

## Activity

- 2026-11-10 — done — closed by dev-a (a1b2c3d4).
