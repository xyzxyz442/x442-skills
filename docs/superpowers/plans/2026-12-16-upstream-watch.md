# Upstream watch Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development
> (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use
> checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add `audit-skills.py upstream` to `x442-audit-skills`. It is a no-LLM monthly check that
lists upstream changes to what x442 adapted and what `npx skills` installed, and records the
owner's decision on each.

**Architecture:** One new standard-library module, `upstream.py`, beside the existing audit
modules. The CLI gains one `upstream` subcommand with three actions: `check` (default), `accept`
and `install-reminder`. A tiny `upstream-due.py` is the session-start reminder. GitHub is reached
only through `gh api`; tests put a stub `gh` on `PATH`.

**Tech Stack:** Python 3.9+ standard library only, run as `python3 -I`; `gh` CLI; unittest files
run as scripts.

**Spec:** [docs/superpowers/specs/2026-12-16-upstream-watch-design.md](../specs/2026-12-16-upstream-watch-design.md)

## Global Constraints

- All code in `skills/engineering/audit-skills/scripts/`. Every module starts with
  `from __future__ import annotations`; tests insert `Path(__file__).resolve().parent` into
  `sys.path`, as the existing tests do. Run tests as `python3 -I test_X.py`.
- No LLM call. The only network use is `gh api` (and the existing SkillSpector and clone paths).
- No `rm -r` (ADR 0028). Writes to a shared file go through a temp file in the same folder and
  `os.replace`.
- Fixtures, tests and docs use placeholders (`acme-*`) only. Never write a real lock source name
  from this machine into a committed file.
- Audit root default `~/.agents/audit`; upstream reports in `AUDIT/upstream/`. Lock default
  `~/.agents/.skill-lock.json`. Ledger default `<git root of cwd>/.agents/upstream.json`.
- States: `current`, `changed`, `unreachable`. Reminder limit: 30 days. `--jobs` default 8.
- Commit format `type(scope): subject`, scope from the commitlint list, with the session trailer.

## Review Focus

1. `gh` is missing, signed out, or rate-limited mid-run. Each affected entry is `unreachable`
   with the first stderr line. The run still writes its report and exits 0. (Task 1 test.)
2. `~/.claude/settings.json` holds other hooks, is missing, or is not JSON. Other hooks stay
   unchanged. A missing file is created. A file that is not JSON is refused, with no write.
   (Task 4 tests.)
3. A skill sits at a repo root, so its path is empty. The tree ref is `HEAD` alone, and the
   commits query has no `path`. (Task 1 test.)
4. A lock entry with no `skillFolderHash`, or a `sourceType` other than `github`: `unreachable`,
   reason `lock records no folder hash` or `not a github source`. (Task 1 test.)
5. More than 100 commits on a folder: the list stops at 100 and the report says `100+`. (Task 1
   test.)

---

### Task 1: Entries and the tree check

**Files:**

- Create: `skills/engineering/audit-skills/scripts/upstream.py`
- Create: `skills/engineering/audit-skills/scripts/testdata/gh` (executable stub)
- Test: `skills/engineering/audit-skills/scripts/test_upstream.py`

**Interfaces:**

- Produces:
  - `load_ledger(path: Path) -> list[dict]`: entries with `id, repo, path, commit, licence,
checked, files`; `ValueError` on a missing key or a duplicate `id`. Each gets `kind="adapted"`.
  - `load_lock(path: Path) -> list[dict]`: one entry per lock skill, with `kind="installed"`.
    Keys: `id` (skill name), `repo` (`source`), `path` (`dirname(skillPath)`, `""` at the root).
    Also `commit` (may be `None`), `tree` (`skillFolderHash`), `since` (`updatedAt` or
    `installedAt`) and `type` (`sourceType`).
  - `run_gh(args: list[str]) -> tuple[int, str, str]`: `gh api ARGS`, timeout 60 s; a missing
    `gh` returns `(127, "", "gh not found")`.
  - `check(entries: list[dict], accepted: dict, gh=run_gh, jobs: int = 8) -> list[dict]`: each
    result is the entry plus `state`, `head_tree`, `commits` (list of `{sha, date, subject}`,
    newest first, at most 100), `more` (bool), `url`, `reason`.
- Stub `gh`: a Python script (`#!/usr/bin/env python3`). It reads `$STUB_GH`, a JSON map from the
  API path argument to `{"out": TEXT, "code": N, "err": TEXT}`. A missing key exits 1 with
  `gh: Not Found (HTTP 404)` on stderr. It appends each API path to `$STUB_GH_LOG` when set.

**Algorithm** (`check`, per entry, in a `ThreadPoolExecutor(jobs)`):

1. Recorded tree: `adapted` → `repos/R/git/trees/COMMIT:PATH`; `installed` → the lock's `tree`.
   For an `adapted` entry, DATE is `repos/R/commits/COMMIT` → `commit.committer.date`; for
   `installed`, DATE is `commit`'s date when present, else `since`.
2. Head tree: `repos/R/git/trees/HEAD:PATH` (`HEAD` alone when the path is empty). Quote the path
   with `urllib.parse.quote(path, safe="/")`.
3. When `accepted[id]` exists and its `lock_tree` equals the entry's `tree`, the recorded tree is
   `accepted[id]["tree"]` instead.
4. Equal trees: `current`. Different: `changed`, then
   `repos/R/commits?path=PATH&since=DATE&per_page=100`, dropping the recorded `commit`. `more` is
   true when 100 came back. `url` is `https://github.com/R/compare/COMMIT...HEAD`, or
   `https://github.com/R/commits/HEAD/PATH` when there is no commit.
5. Any non-zero `gh` exit: `unreachable`, `reason` = first stderr line.
6. Cache each API path once per run, in a dict guarded by a lock. Skills from one repo then ask
   for a shared commit only once.

- [ ] **Step 1: Write the failing tests** in `test_upstream.py`, each with its own `$STUB_GH` map
      in a temp folder:
  - `test_ledger_rejects_duplicate_id` and `test_ledger_rejects_missing_key`.
  - `test_lock_entry_shape`: a lock with `skillPath: "skills/acme-a/SKILL.md"` gives
    `path == "skills/acme-a"`; `skillPath: "SKILL.md"` gives `path == ""`.
  - `test_equal_trees_are_current`: lock tree `t1`, head tree `t1` → `current`, no commits call
    in `$STUB_GH_LOG`.
  - `test_different_trees_list_commits`: head `t2`, two commits → `changed`, 2 commits newest
    first, the recorded commit dropped, `url` a compare URL.
  - `test_root_skill_uses_head_alone`: empty path asks `repos/acme/x/git/trees/HEAD`.
  - `test_no_commit_uses_since_and_commits_url`: no `commit` → the query carries `since=` the
    lock's `updatedAt`, and `url` ends `/commits/HEAD/skills/acme-a`.
  - `test_gh_failure_is_unreachable`: code 1, `err` `HTTP 403 rate limit` → `unreachable`, reason
    `HTTP 403 rate limit`; other entries still checked.
  - `test_gh_missing_is_unreachable`: `run_gh` with `PATH` holding no `gh` returns code 127.
  - `test_no_folder_hash_and_non_github`: reasons `lock records no folder hash` and
    `not a github source`, no `gh` call.
  - `test_hundred_commits_sets_more`.
  - `test_accepted_tree_counts_as_recorded` and `test_accepted_dropped_when_lock_moves`.
  - `test_adapted_entry_reads_tree_at_commit`.
  - `test_one_call_per_api_path`: two entries sharing a commit ask for it once.
- [ ] **Step 2: Run** `python3 -I test_upstream.py`. Expected: errors, `upstream` not found.
- [ ] **Step 3: Implement** the four functions and the stub, by the algorithm above.
- [ ] **Step 4: Run** the tests. Expected: `OK`.
- [ ] **Step 5: Commit** `feat(feature): add the upstream tree check to audit-skills`.

### Task 2: Source lines

**Files:**

- Modify: `skills/engineering/audit-skills/scripts/upstream.py`
- Test: `skills/engineering/audit-skills/scripts/test_upstream.py`

**Interfaces:**

- Consumes: `load_ledger` entries (Task 1).
- Produces: `source_lines(repo: Path, ledger: list[dict]) -> dict` with `unlisted` and `stale`,
  each a list of `"FILE:LINE"`. Files come from `git -C REPO ls-files -z -- '*.md'`, minus
  anything under `harness/`. A line counts when it starts with `Source:` and holds a 40-hex SHA.
  The file in no entry's `files` → `unlisted`; the SHA differs from that entry's `commit` →
  `stale`.

- [ ] **Step 1: Write the failing tests** in a temp git repo (`git init`, add, commit):
  - `test_listed_matching_line_is_clean`.
  - `test_unlisted_source_line` and `test_stale_source_line`, each giving `"docs/x.md:3"`.
  - `test_line_without_sha_is_ignored` (`Source: written for this repo`).
  - `test_harness_files_are_skipped`.
- [ ] **Step 2: Run** the tests. Expected: `AttributeError`, no `source_lines`.
- [ ] **Step 3: Implement** `source_lines`.
- [ ] **Step 4: Run** the tests. Expected: `OK`.
- [ ] **Step 5: Commit** `feat(feature): report unlisted and stale source lines`.

### Task 3: The `upstream` command, its report, `accept`, and the ledger

**Files:**

- Modify: `skills/engineering/audit-skills/scripts/upstream.py`,
  `skills/engineering/audit-skills/scripts/audit-skills.py` (docstring, parser, `cmd_upstream`)
- Create: `.agents/upstream.json` (5 entries)
- Test: `skills/engineering/audit-skills/scripts/test_upstream.py`,
  `skills/engineering/audit-skills/scripts/test_cli.py`

**Interfaces:**

- Consumes: Tasks 1 and 2.
- Produces:
  - `render_md(report: dict) -> str` and `summary(report: dict, path: Path) -> str`. The report
    has `schema: 1`, `created`, `ledger`, `lock`, `entries`, `sources`. The markdown lists adapted
    entries first, then installed entries grouped by `repo`. Each changed entry shows its commit
    subjects and URL; `more` prints `100+ commits`.
  - `accept_adapted(ledger: Path, id: str, commit: str, today: date) -> None`: sets `commit` and
    `checked`, keeps key order, writes `json.dumps(indent=2) + "\n"` through a temp file.
  - `accept_installed(root: Path, id: str, lock_tree: str, tree: str, today: date) -> None`:
    writes `{id: {lock_tree, tree, date}}` into `ROOT/upstream/accepted.json`.
  - `load_accepted(root: Path) -> dict`: that file, or `{}` when it is missing. `check` passes
    it to Task 1's `check`.
  - CLI: `upstream [check|accept|install-reminder] [ID] [--ledger F] [--lock F] [--jobs N]
[--commit SHA] [--settings F] [--remove] [--yes]`.
  - `check` writes `ROOT/upstream/YYYY-MM-DD.json` and `.md` (a second run that day overwrites),
    prints the summary, and exits 0. No ledger and no lock: exit 2. No ledger alone is a note,
    not an error.
  - `accept ID` reads the newest report. A ledger `id` wins over a skill name. The entry must be
    `changed` there, else exit 2 with `ID is not changed in the newest report`. Adapted: the new
    `commit` is `--commit` or the newest listed commit. Installed: the new tree is its
    `head_tree`.

- [ ] **Step 1: Write the failing tests:**
  - `test_upstream.py`: `test_render_groups_installed_by_repo`, `test_render_prints_more`,
    `test_accept_adapted_changes_only_that_entry` (the other entry's text is unchanged),
    `test_accept_installed_writes_accepted`.
  - `test_cli.py` (fake `HOME`, stub `gh` on `PATH`): `test_upstream_writes_report`,
    `test_upstream_without_inputs_is_usage_error` (exit 2),
    `test_accept_unchanged_id_is_refused`, `test_accept_then_check_is_current` (accept a changed
    installed skill, run again with the same stub: `current`).
- [ ] **Step 2: Run** both test files. Expected: the new tests fail; the old ones pass.
- [ ] **Step 3: Implement** the functions and `cmd_upstream`. Update the module docstring's
      command list.
- [ ] **Step 4: Write** `.agents/upstream.json`: `{"schema": 1, "entries": [...]}` with
      `karpathy-guidelines` (`multica-ai/andrej-karpathy-skills`, `skills/karpathy-guidelines`,
      commit `2c606141936f1eeef17fa3043a72095b4765b9c2`, `MIT`) and the four pstack principles
      (`cursor/plugins`, `pstack/skills/principle-NAME`, commit
      `eb55343ae3a4756eb49fee9367d1e870992414b4`, `MIT`). `checked` is `2026-12-03`. `files` holds
      both copies: `.agents/governance/...` and
      `skills/engineering/initial-project/assets/governance/...`. Confirm `git check-ignore
    .agents/upstream.json` prints nothing.
- [ ] **Step 5: Run** the tests and `python3 -I audit-skills.py upstream --lock /dev/null` from
      the worktree with `--audit-dir` set to a scratch folder. Expected: `OK`; 5 adapted entries,
      no unlisted and no stale source line.
- [ ] **Step 6: Commit** `feat(feature): add the upstream command, accept and the ledger`.

### Task 4: The reminder

**Files:**

- Create: `skills/engineering/audit-skills/scripts/upstream-due.py`
- Modify: `skills/engineering/audit-skills/scripts/upstream.py`,
  `skills/engineering/audit-skills/scripts/audit-skills.py`
- Test: `skills/engineering/audit-skills/scripts/test_upstream.py`, `test_cli.py`

**Interfaces:**

- Produces:
  - `due(root: Path, today: date, days: int = 30) -> str | None`: reads only the file names in
    `ROOT/upstream/`. No `YYYY-MM-DD.json` → `upstream check due — no upstream report yet. Run
audit-skills.py upstream`. Newest older than `days` → `upstream check due — last report DATE
(N days ago). Run audit-skills.py upstream`. Otherwise `None`.
  - `upstream-due.py`: prints `due(...)` when not `None`; always exits 0, even on an exception.
  - `install_reminder(settings: Path, command: str, remove: bool = False) -> str`: returns
    `added`, `present`, `removed` or `absent`. The marker is `upstream-due.py` in a `command`. The
    entry is `{"hooks": [{"type": "command", "command": CMD, "timeout": 10}]}` appended to
    `hooks.SessionStart`. A missing file is created; a file that is not JSON raises `ValueError`
    and nothing is written.
  - CLI `upstream install-reminder [--remove] [--yes] [--settings F]`: default
    `~/.claude/settings.json`. CMD is `python3 -I "SCRIPT" || true`, where SCRIPT is
    `Path(__file__).absolute().parent / "upstream-due.py"` (not resolved, so the installed symlink
    path stays). Without `--yes`: on a terminal, ask `[y/N]`; otherwise exit 2 with `pass --yes`.

- [ ] **Step 1: Write the failing tests:**
  - `test_due_without_report`, `test_due_at_30_days_is_quiet`, `test_due_at_31_days`.
  - `test_due_script_never_fails`: an unreadable root still exits 0.
  - `test_install_keeps_other_hooks`, `test_install_twice_is_present`, `test_remove_takes_only_ours`.
  - `test_install_refuses_bad_json` (file bytes unchanged), `test_install_creates_missing_file`.
  - In `test_cli.py`: `test_install_reminder_needs_yes_without_terminal`.
- [ ] **Step 2: Run** the tests. Expected: the new tests fail.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** all test files in the folder. Expected: every file `OK`.
- [ ] **Step 5: Commit** `feat(feature): add the upstream check reminder`.

### Task 5: Skill text, catalog and glossary

**Files:**

- Modify: `skills/engineering/audit-skills/SKILL.md`, `AGENTS.md` (Skill Index row),
  `skills/README.md`, `skills/engineering/README.md` (if it has the row), `README.md` (the row),
  `CONTEXT.md` (terms "Upstream ledger" and "Upstream watch")

- [ ] **Step 1: Write** a SKILL.md section "Upstream watch (monthly)". It covers:
  - Run `upstream` and read the report.
  - Pull a change with `npx skills update NAME -g`.
  - Adapt a change: edit the x442 copies and their `Source:` lines, then run `accept`.
  - Ignore a change with `accept`.
  - Install the reminder once.
- [ ] **Step 2: Add** "what changed upstream" and "upstream check due" to the description. Keep it
      under 600 characters, with no `:`.
- [ ] **Step 3: Update** the catalog rows and add the glossary terms.
- [ ] **Step 4: Run** `python3 -I skills/engineering/check-skill/scripts/check-skill.py --all`
      and `bash scripts/verify-standalone.sh`. Expected: pass.
- [ ] **Step 5: Commit** `docs(docs): document the upstream watch`.

### Task 6: Live run

This runs on the owner's machine against the real lock and audit folder. It commits nothing.

- [ ] **Step 1: Run** `python3 -I SCRIPTS/audit-skills.py upstream` from the worktree. Expected:
      5 adapted and 88 installed entries, each with a state; no unlisted or stale source line.
      Record the run time and the counts per state.
- [ ] **Step 2: Install the reminder** with `upstream install-reminder --yes`. The owner approved
      the hook with the design on 2026-12-16. Check `~/.claude/settings.json` still parses and keeps its other hooks.
- [ ] **Step 3: Run** `pnpm run ci`. Expected: PASS. GitHub CI on `main` replaces `ci:linux`
      (owner's call, 2026-12-16).
- [ ] **Step 4: Record** the counts and the report path in the handoff's `## Current state`.
