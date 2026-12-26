# Handoff CLI mktemp and TMPDIR Plan

**Goal:** The handoff CLI, `hooks.sh` and `tracker-github.sh` make every temp file inside `$TMPDIR`. A shell sandbox that allows only `$TMPDIR` can then run `claim` and `release`.

**Architecture:** Each of the three scripts gets one small helper, `mktemp_tmpdir`. It calls `mktemp` with a template under `${TMPDIR:-/tmp}`, so macOS and Linux agree. Every bare `mktemp` call becomes a helper call. A new payload selftest fails when a shipped script calls `mktemp` with no template.

**Tech Stack:** bash 3.2 compatible shell; the existing `handoff.selftest.sh` suite.

**Spec:** `.agents/handoff/handoff-cli-mktemp-tmpdir-handoff.md` and its exported brief.

## Global Constraints

- Scope is `payload/handoff`, `payload/hooks.sh` and `payload/tracker-github.sh`. The `*.selftest.sh` files, `setup-handoff.sh` and `verify-setup-handoff.sh` stay as they are.
- The helper calls `mktemp` with a template, so the selftest does not flag it.
- No `rm -r`. Existing cleanup stays as it is.
- `payload.version` moves once, in the first commit that edits the payload.

## Tasks

### Task 1: Selftest first (red)

- [ ] Add `payload/tmpdir.selftest.sh`, sourced by `handoff.selftest.sh`. It scans the three scripts for a `mktemp` command with no template. It also checks that the scan finds a planted bare call, so it cannot pass vacuously.
- [ ] Run `bash handoff.selftest.sh`. Expect the new cases to fail on the old code.

### Task 2: Fix the three scripts (green)

- [ ] Add `mktemp_tmpdir` to each script. Replace each bare `mktemp` call. Keep `-d` calls working.
- [ ] Move `payload.version`. Run `scripts/sync-fixture-boards.sh` and `--check`.
- [ ] Run the full selftest. Expect green.

### Task 3: Sandbox proof

- [ ] On a scratch board, run `claim` and `release` under `sandbox-exec`, with `TMPDIR` in a new folder and the default per-user temp folder denied. Both exit 0.
- [ ] Run the same on the old code to show it fails.

### Task 4: Gates

- [ ] `scripts/verify-payload-version.sh`, `scripts/sync-fixture-boards.sh --check`, `scripts/verify-no-rm.sh`, `scripts/verify-standalone.sh`.
