# handoff ready Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`)
> syntax for tracking.

**Goal:** Add a read-only `handoff ready BUNDLE [--json]` command. It names each child of a bundle
ready or not ready, gives the first reason that fails, and shows a call estimate.

**Architecture:** One new subcommand in the handoff CLI, built from the helpers the CLI already has.
The rule for a dependency that has landed moves out of `warn_open_dependencies` into a shared
helper, so `claim` and `ready` cannot disagree. A second small change makes `export` clear an old
result date, so a second export reads as in flight.

**Tech Stack:** bash 3.2 and 5, awk, `python3 -I` for the JSON output, the bash selftest suite.

**Spec:** `docs/superpowers/specs/2026-12-21-delegation-swarm-design.md`, section 3 "`handoff ready`"

## Global Constraints

- `ready` writes nothing and starts nothing: no index run, no lease, no fetch, no migration offer.
- The call estimate is `tasks × 3 + 1`. A plan with no `### Task` heading shows `unknown`, never 0.
- The command takes one bundle id. It exits 0 when it read the bundle, also when no child is ready.
- A commit that touches `skills/engineering/setup-handoff/scripts/payload/` also moves
  `skills/engineering/setup-handoff/scripts/payload.version` by one. The base is `setup-handoff 117`,
  so Task 1 sets `118` and Task 2 sets `119`. Then run `bash scripts/sync-fixture-boards.sh` and
  stage what it changed.
- No schema bump. No new frontmatter field.
- bash 3.2 safe: no associative arrays, no `case` inside `$( )`, no regex intervals in awk.
- New selftest cases go in a new file, `ready.selftest.sh`, sourced by `handoff.selftest.sh`.
- Doc text follows 80% ASD-STE100. No emoji. Examples use neutral ids such as `auth-suite`.
- Run selftests with `env -u CLAUDE_CODE_SESSION_ID`.
- The glossary terms and the ADR land with slice 3, not here.

## Review Focus

1. A plan that shows a `### Task` heading inside a code fence, also a four-backtick fence that holds
   a three-backtick fence. Only the real headings count. Pinned in Task 1.
2. The CLI run from a subfolder of the repository, or on a dedicated board that has no repository
   root. The plan is still found. Pinned in Task 1.
3. A child id that names no doc. It shows as not ready with `MISSING`, and the other rows still
   print. Pinned in Task 1.
4. An expired lease. It does not block a child, because a claim takes it over. Pinned in Task 1.
5. A reopened handoff that is exported a second time. It reads as in flight. Pinned in Task 2.

---

### Task 1: The `ready` subcommand

**Files:**

- Create: `skills/engineering/setup-handoff/scripts/payload/ready.selftest.sh`
- Modify: `skills/engineering/setup-handoff/scripts/payload/handoff` (`warn_open_dependencies`, a new
  `cmd_ready` and its helpers after `cmd_show`, the dispatch, the usage line)
- Modify: `skills/engineering/setup-handoff/scripts/payload/handoff.selftest.sh` (source the new file
  after `slice.selftest.sh`)
- Modify: `skills/engineering/setup-handoff/scripts/payload/README.md`,
  `skills/engineering/run-handoff/SKILL.md`, `docs/usage/handoff.md`
- Modify: `skills/engineering/setup-handoff/scripts/payload.version` (`setup-handoff 118`)

**Interfaces:**

- Consumes: `children_of`, `doc_of`, `resolve_id`, `lock_state`, `is_restricted`, `is_orchestrator`,
  `is_standalone`, `depends_of`, `dep_path`, `load_doc_root`, `warn_schema_forward`.
- Produces, for slice 3:
  - `handoff ready BUNDLE` — a table with the columns `ID READY TASKS CALLS WHY NOT`.
  - `handoff ready BUNDLE --json` — one object,
    `{"bundle": ID, "children": [{"id", "ready", "reason", "severity", "plan", "tasks", "calls"}]}`.
    `ready` is a boolean. `reason` is `null` for a ready child. `plan`, `tasks` and `calls` are
    `null` when they are not known. The children keep the roster order.
- Produces, internal:
  - `open_dependencies DOC` — one line for each dependency that has not landed, as
    `DEP (WHY)` or `DEP (STATUS) — TITLE`. No output means that all have landed.
  - `plan_abs PLAN` — the path where a `plan:` value is read. The base is `$DOC_ROOT` after
    `load_doc_root`, else `$REPO_DIR`, else the current directory.
  - `plan_tasks FILE` — the number of `### Task` headings outside code fences.
  - `not_ready_reason DOC ID` — the first reason that fails, or nothing when the child is ready.

The reasons, in the order they are tested. The text is fixed, because slice 3 prints it:

| Test                                         | Reason text                                 |
| -------------------------------------------- | ------------------------------------------- |
| no doc has this id                           | `MISSING — no doc has this id`              |
| the child is an orchestrator                 | `a bundle — run handoff ready ID`           |
| the child is a standalone doc                | `a standalone doc, not work`                |
| `status` is not `open`                       | `status is STATUS`                          |
| `review: pending`                            | `awaiting review`                           |
| `sensitivity: restricted`                    | `restricted — work on it in a session`      |
| no `plan:`                                   | `no plan`                                   |
| the plan file is absent                      | `plan file not found: PLAN`                 |
| a dependency has not landed                  | `waits on` + first `open_dependencies` line |
| a live lease, this session's own included    | `leased by OWNER`                           |
| `delegated_at` is set and `result_at` is not | `in flight — exported DATE, no result`      |

- [ ] **Step 1: Write the failing cases in `ready.selftest.sh`**

Start the file with the sourced-file guard of `slice.selftest.sh`. Build one board with `mkboard`
and a plan of two tasks at `docs/plans/two.md`. Add a bundle with one child for each table row, and
one ready child `rd-ok`. Read rows with a local helper `rd_why ID`, which prints the `reason` value
from `ready rd-suite --json`, and `null` for a ready child.

The assertions:

```bash
chk "a ready child has no reason" "null" "$(rd_why rd-ok-handoff)"
chk "its estimate is tasks x 3 + 1" "2 7" "$(rd_num rd-ok-handoff)" # prints "TASKS CALLS"
chk "a missing child is named" "MISSING — no doc has this id" "$(rd_why rd-gone-handoff)"
chk "a nested bundle is not ready" "a bundle — run handoff ready rd-nest-handoff" "$(rd_why rd-nest-handoff)"
chk "a standalone child is not ready" "a standalone doc, not work" "$(rd_why rd-ref-handoff)"
chk "a blocked child is not ready" "status is blocked" "$(rd_why rd-blocked-handoff)"
chk "a done child is not ready" "status is done" "$(rd_why rd-done-handoff)"
chk "a child in review is not ready" "awaiting review" "$(rd_why rd-review-handoff)"
chk "a restricted child is not ready" "restricted — work on it in a session" "$(rd_why rd-secret-handoff)"
chk "a child with no plan is not ready" "no plan" "$(rd_why rd-noplan-handoff)"
chk "an absent plan file is named" "plan file not found: docs/plans/later.md" "$(rd_why rd-later-handoff)"
chk "an open dependency is named" "waits on rd-ok-handoff (open) — Ready one" "$(rd_why rd-dep-handoff)"
chk "a done dependency does not block" "null" "$(rd_why rd-depdone-handoff)"
chk "this session's own live lease blocks" "leased by test (sess-a)" "$(rd_why rd-held-handoff)"
chk "an expired lease does not block" "null" "$(rd_why rd-stale-handoff)"
chk "an export with no result is in flight" "in flight — exported $(date '+%Y-%m-%d'), no result" "$(rd_why rd-flight-handoff)"
```

Export `rd-flight` with `--no-claim`, so the lease test does not answer first. Take the `OWNER` text
from what `claim` records on the fixture board, and correct the literal above if it differs.

Then the cases that are not one row each:

- `plan_tasks` prints `2` for a file with two real headings and three fenced ones. The fences are
  three backticks, `~~~`, and four backticks that hold a three-backtick pair.
- A child whose plan has no task heading is ready, and its `tasks` and `calls` are `null`. Its row
  in the text table shows `unknown` twice.
- `ready` from the subfolder `docs/plans` gives the same output as from the root.
- A child on a dedicated board is ready. That board's folder is its own git root. The call goes
  through `HANDOFF_BOARD_PATH` from a separate repository that holds the plan.
- The bundle's text output starts with `Bundle rd-suite-handoff — N ready of M`.
- `ready` on a coordination id dies with `is not a bundle`. An unknown id gives the `no_such`
  message. No id and two ids give the usage. `--bogusflag` gives `unknown flag`.
- `ready` leaves `git status --porcelain` and the checksum of every file under the board the same.
- An `--json` run parses with `python3 -I -c 'import json,sys; json.load(sys.stdin)'` when a plan
  path holds a double quote written by hand into the frontmatter.

- [ ] **Step 2: Run it and see it fail**

Run: `cd skills/engineering/setup-handoff/scripts/payload && env -u CLAUDE_CODE_SESSION_ID bash handoff.selftest.sh 2>&1 | grep -E 'FAIL|passed'`
Expected: every new case fails, and every old case passes.

- [ ] **Step 3: Extract `open_dependencies` from `warn_open_dependencies`**

Move the loop. `warn_open_dependencies` prints each line with its present ` -` prefix, so the text
of the `claim` warning does not change. The existing dependency cases are the proof.

- [ ] **Step 4: Write `plan_abs`, `plan_tasks`, `not_ready_reason` and `cmd_ready`**

`plan_tasks` keeps the fence character and the fence length. A fence closes only on a line with the
same character, at least the same length, and nothing after it. Count the run with a loop, because
mawk has no regex intervals. A heading matches `/^### Task /`.

`cmd_ready` walks `children_of` once and collects one record for each child, with `\037` between the
fields. The text table and the JSON both come from those records. The JSON goes through
`python3 -I`, which decodes stdin as UTF-8 from `sys.stdin.buffer`. With no `python3`, `--json` dies
with `--json needs python3`, and the text table still works.

The table ends with the line `Calls are an estimate: tasks × 3 + 1.` when any child is ready.

- [ ] **Step 5: Add the dispatch branch and the usage text**

Add `ready` after `show` in the dispatch, and `ready <bundle> [--json]` after `show` in the usage.

- [ ] **Step 6: Run the suite on both shells**

Run: the Step 2 command with `/bin/bash` (3.2), and once with `/opt/homebrew/bin/bash` (5).
Expected: `0 failed` on each.

- [ ] **Step 7: Document the command**

- `payload/README.md`: one paragraph and one example after the orchestrator section, with the
  reasons in the order of the table above.
- `run-handoff/SKILL.md`: two or three sentences in the bundle part of section 3. Say what `ready`
  shows, that it starts nothing, and that the estimate is not an approval.
- `docs/usage/handoff.md`: one line beside `handoff show`.

- [ ] **Step 8: Bump the payload, sync the fixtures, commit**

```bash
bash scripts/sync-fixture-boards.sh
bash scripts/sync-fixture-boards.sh --check
git commit -m "feat(feature): add handoff ready to list the children a worker can start"
```

### Task 2: A second export reads as in flight

**Files:**

- Modify: `skills/engineering/setup-handoff/scripts/payload/handoff` (`export_one`)
- Test: `skills/engineering/setup-handoff/scripts/payload/ready.selftest.sh`
- Modify: `skills/engineering/setup-handoff/scripts/payload/README.md` (the `result_from` row)
- Modify: `skills/engineering/setup-handoff/scripts/payload.version` (`setup-handoff 119`)

**Interfaces:**

- Consumes: `drop_field`, and `not_ready_reason` from Task 1.
- Produces: after `export`, a doc has no `result_at`. `result_from`, `result_claimed` and the Result
  block stay, because `release` uses `result_from` to refuse copied evidence.

- [ ] **Step 1: Write the failing case**

Export a child, fill its brief's `result_status`, `result_by` and `result_at`, and import it. Close
it `done`, reopen it with `release --status open`, and export it again with `--no-claim`.

```bash
chk "a second export clears the old result date" "" "$(meta "$RDB/rd-again-handoff.md" result_at)"
chk "and the child is in flight" "in flight — exported $(date '+%Y-%m-%d'), no result" "$(rd_why rd-again-handoff)"
chk "who reported the first result is kept" "worker-a" "$(meta "$RDB/rd-again-handoff.md" result_from)"
```

- [ ] **Step 2: Run it and see the first two cases fail**

Expected: `result_at` still holds the first date, and the reason is `null`.

- [ ] **Step 3: Drop `result_at` in `export_one`, beside the `delegated_at` stamp**

- [ ] **Step 4: Run the suite and `trackers.selftest.sh`, which covers the issue export**

Expected: `0 failed` on each.

- [ ] **Step 5: Bump the payload, sync the fixtures, commit**

```bash
git commit -m "fix(bug): clear the old result date when a handoff is exported again"
```

### Task 3: Prove it live and pass the merge gate

**Files:** none.

- [ ] **Step 1: Run the new CLI on a real board**

Run the worktree's CLI with `HANDOFF_BOARD_PATH` on a board that holds a bundle, from the checkout
that holds the plans. Compare each row with `handoff list`. Then run `git status --porcelain` in the
board. Expected: the rows agree, and the board has no change.

- [ ] **Step 2: Run `pnpm run ci` and `pnpm run ci:linux`**

Expected: both exit 0. `ci:linux` needs the Docker daemon.

- [ ] **Step 3: Get one independent review of the branch, then hand the handoff back**

Release with `--for-review`. Name the boxes `unit`, `live` and `ci` in the note.
