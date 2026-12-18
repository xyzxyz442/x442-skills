# Upstream sources watch Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Extend `audit-skills.py upstream` so one monthly run pulls the source clones. It lists new, changed, moved and removed upstream items against the latest release. It prints release-pinned `pnpm dlx skills` commands.

**Architecture:** Two new modules beside `upstream.py`. `sources.py` owns the clones: pull, release, discovery. `seen.py` owns the baseline: classify, labels, decide, seed. `upstream.py` keeps the ledger and lock check, now against the release, and renders the report. `audit-skills.py` wires the three steps and the `decide` and `seed` actions.

**Tech Stack:** Python 3.9 standard library (`unittest`, `subprocess`, `fnmatch`), `git`, `gh api`.

**Spec:** [docs/superpowers/specs/2026-12-18-upstream-sources-design.md](../specs/2026-12-18-upstream-sources-design.md)

The spec's open point on the lock is settled. `skills` 1.11.0 clones at the pinned ref and records that clone's HEAD as `commit` (`dist/_chunks/pipeline.mjs:1376` and `:1967`), so a pinned install records the pinned commit.

Work in the worktree `x442-skills-upstream-sources` on branch `feature/upstream-sources`. Run every command from `skills/engineering/audit-skills/scripts` unless a step says otherwise.

## Global Constraints

- Standard library only. Python 3.9 or later. Every `python3` call in shell carries `-I`.
- No LLM, no `skills` CLI call, no install from a local clone. The tool prints commands and runs none.
- Git commands on a clone: `fetch --tags`, `pull --ff-only`, and read-only plumbing. Never `stash`, `reset`, `checkout`, `switch` or `merge`.
- Decision words, exactly: `adapt`, `input`, `install`, `watch`, `skip`. `input` requires a handoff id.
- Item kinds: `skill` (a folder with `SKILL.md`), `agent` (a `*.md` file in `agents/`), `command` (a `*.md` file in `commands/`). `agents/` and `commands/` count only at the source scope root or at a plugin root. A plugin root is a folder with `.claude-plugin/plugin.json`, `.cursor-plugin/plugin.json` or `plugin.json`.
- Item ID: `OWNER/REPO/PATH`. `PATH` is relative to the repo root, so it includes `subdir`.
- Install command, exact form, one line in the report:
  `pnpm dlx skills add OWNER/REPO@RELEASE_SHA --skill NAME -g -y --no-telemetry -a claude-code -a github-copilot -a antigravity -a gemini-cli`.
  `RELEASE_SHA` is 40 hex characters. Agent and command items never get it.
- Remove command, exact form: `pnpm dlx skills remove NAME -g --no-telemetry`.
- Local files, never committed, under `--audit-dir` (default `~/.agents/audit`): `upstream/sources.json`, `upstream/seen.json`.
- Release order: newest non-prerelease version tag merged into HEAD, then the last commit in scope that changed a `plugin.json` or `package.json`, then HEAD as `untagged`. A version tag matches `^v?\d+(\.\d+)*$`; anything else is ignored.
- Installed labels, exact text: `installed (skills lock)`, `installed (plugin NAME)`, `adapted`.
- Standalone rule: tests and fixtures use `acme` placeholders and temp folders, never a real path or repo.
- Commits: Conventional Commits with an allowed scope, ending with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Never `--no-verify`.
- Docs follow 80% ASD-STE100. `check-skill` passes with no new baseline entry.

## Review Focus

- A source that is not read this run must not turn its items into `removed`. Examples are a missing folder, a folder that is not a repo, and a skipped pull. Only a source discovered this run may produce `removed` rows. Pinned in Task 4.
- An offline `git fetch` must not stop the run. The source shows `not pulled — fetch failed`, and discovery runs on the local clone as it is. Pinned in Task 1.
- A `SKILL.md` with a block-scalar description, no description, or bytes that are not UTF-8 gives a one-line description or `(no description)`, never a crash. Pinned in Task 2.
- A hand-edited `seen.json` with a bad decision word or bad JSON is a named error. The run writes nothing, and the verifier fails. Pinned in Tasks 3 and 6.
- Two removed items with one tree SHA, such as two identical agent files, are never paired by guess. An ambiguous move shows as `new` plus `removed`. Pinned in Task 4.

---

## File Structure

| File                              | Change | Responsibility                                                                  |
| --------------------------------- | ------ | ------------------------------------------------------------------------------- |
| `scripts/sources.py`              | create | sources.json, pull, release, unreleased count, discovery, other files           |
| `scripts/seen.py`                 | create | seen.json, classify, labels, run updates, decide, seed                          |
| `scripts/upstream.py`             | modify | change check against the release, clone first; new report sections and commands |
| `scripts/audit-skills.py`         | modify | three-step run, `decide`, `seed`, verifier check of seen.json                   |
| `scripts/test_sources.py`         | create | fixture git repos: pull, release, discovery                                     |
| `scripts/test_seen.py`            | create | classify, labels, decide, seed                                                  |
| `scripts/test_upstream.py`        | modify | release-based check, `ahead`, `gone`, commands                                  |
| `scripts/test_cli.py`             | modify | end-to-end run over a fixture source                                            |
| `scripts/ci.sh` (repo root)       | modify | run the two new test files                                                      |
| `harness/audit-skills-workspace/` | modify | case `upstream-sources`                                                         |
| `SKILL.md`                        | modify | section "Upstream watch", command table, egress table                           |

Test helper, shared by `test_sources.py`, `test_seen.py` and `test_cli.py`, in a new `scripts/testdata/gitfixture.py`:

- `make_source(tmp: Path, owner="acme", repo="skills") -> tuple[Path, Path]` returns `(bare, clone)`. The bare repo sits at `tmp/OWNER/REPO.git`, so `repo_id` reads `OWNER/REPO` from it.
- `put(clone: Path, files: dict[str, str | None], msg: str, tag: str | None = None, push: bool = True) -> str` writes or deletes (`None`) files, commits, tags, pushes, and returns the commit SHA.
- Every git call sets `GIT_CONFIG_GLOBAL=/dev/null`, a fixed author and committer, and `-c init.defaultBranch=main`.

### Task 1: Sources, pull and release

**Files:**

- Create: `scripts/sources.py`, `scripts/test_sources.py`, `scripts/testdata/gitfixture.py`
- Modify: `scripts/ci.sh` (repo root): add `step "audit-skills test_sources.py" ...` after the `test_upstream.py` line.

**Interfaces:**

- Produces:
  - `load_sources(root: Path) -> list[dict]` — reads `root/upstream/sources.json`. Each dict is `{"path": Path, "subdir": str}` (`""` when absent; `~` expanded). Missing file gives `[]`. A wrong shape raises `ValueError` naming the file.
  - `repo_id(url: str) -> str | None` — `OWNER/REPO` from an https, ssh or local-path remote, without `.git`.
  - `git(clone: Path, *args: str) -> str` — runs `git -C clone`, returns stripped stdout, raises `GitError(msg)` on a non-zero exit.
  - `pull(clone: Path) -> dict` — `{"repo": str | None, "before": sha, "after": sha, "skipped": str | None, "pulled": bool}`.
  - `release(clone: Path, scope: str) -> dict` — `{"kind": "tag" | "manifest" | "untagged", "name": str, "sha": str}`.
  - `unreleased(clone: Path, scope: str, release_sha: str) -> int` — commits in `release..HEAD` that touch `scope`.

- [ ] **Step 1: Write the failing tests** in `test_sources.py`, class `Pull` and class `Release`:
  - `test_pull_fast_forwards` — a second clone pushes a commit; `pull` gives `pulled True`, `after` equal to the pushed SHA.
  - `test_pull_skips_local_changes` — an untracked or modified file gives `skipped == "local changes"` and HEAD does not move.
  - `test_pull_skips_detached_head` — `git checkout --detach` in the fixture gives `"detached HEAD"`.
  - `test_pull_skips_diverged` — a local commit plus a different remote commit gives `"diverged from upstream"`, and the local commit stays.
  - `test_pull_without_upstream_branch` gives `"no upstream branch"`.
  - `test_fetch_failure_keeps_going` — origin URL set to a missing path gives `skipped` starting `"fetch failed"`, `pulled False`.
  - `test_not_a_repo` gives `"not a git repo"`.
  - `test_repo_id_forms` — `https://github.com/acme/skills.git`, `git@github.com:acme/skills.git`, `/tmp/x/acme/skills.git` each give `acme/skills`.
  - `test_release_newest_tag` — tags `v1.2.0`, `v1.10.0` give name `v1.10.0` (numeric, not text, order).
  - `test_release_skips_prerelease` — `v2.0.0-rc1` on a later commit is ignored; `v1.10.0` stays.
  - `test_release_manifest_commit` — no tag; the last commit that changed `plugin.json` in scope is the release, kind `manifest`.
  - `test_release_untagged` — no tag, no manifest gives kind `untagged`, sha equal to HEAD.
  - `test_unreleased_counts_scope_only` — two commits after a tag, one inside scope, gives `1`.
  - `test_load_sources_shape` — `{"sources": [{"path": "~/x"}]}` gives `subdir ""` and an expanded path; `{"sources": "x"}` raises `ValueError`.

- [ ] **Step 2: Run them and see each fail**

  Run: `python3 -I test_sources.py`
  Expected: errors with `ModuleNotFoundError: No module named 'sources'`.

- [ ] **Step 3: Implement the produced functions in `sources.py`**

  `pull` order: not a repo, then detached (`symbolic-ref -q HEAD`), then dirty (`status --porcelain`), then no upstream (`rev-parse @{u}`), then `fetch --tags --quiet`, then diverged (`merge-base --is-ancestor HEAD @{u}` fails), then `pull --ff-only --quiet`. A failed fetch returns at once with `skipped = "fetch failed — FIRST STDERR LINE"`. The checks before the fetch never write.

  `release`: list tags with `tag --merged HEAD`, keep version-shaped ones, sort by integer tuple, take the newest, resolve with `rev-parse TAG^{commit}`. Else `log -1 --format=%H HEAD -- ':(glob)SCOPE/**/plugin.json' ':(glob)SCOPE/**/package.json'`; an empty `SCOPE` uses `**/plugin.json`. Else HEAD.

- [ ] **Step 4: Run the tests and see them pass**

  Run: `python3 -I test_sources.py`
  Expected: `OK`.

- [ ] **Step 5: Commit**

  ```bash
  git add skills/engineering/audit-skills/scripts/sources.py skills/engineering/audit-skills/scripts/test_sources.py skills/engineering/audit-skills/scripts/testdata/gitfixture.py scripts/ci.sh
  git commit -m "feat(feature): pull the upstream source clones and resolve their release"
  ```

### Task 2: Discovery

**Files:**

- Modify: `scripts/sources.py`, `scripts/test_sources.py`

**Interfaces:**

- Consumes: `git`, `release` from Task 1.
- Produces:
  - `discover(clone: Path, scope: str, rev: str, repo: str) -> list[dict]` — one dict per item, sorted by `id`: `{"id": "OWNER/REPO/PATH", "repo": str, "path": str, "kind": "skill" | "agent" | "command", "name": str, "tree": str, "description": str}`. `name` is the frontmatter `name`, else the folder or file stem.
  - `other_changes(clone: Path, scope: str, old: str, new: str, item_paths: list[str]) -> list[str]` — paths in scope changed between `old` and `new` that sit in no item. Hooks and scripts land here.
  - `plugin_extras(clone: Path, scope: str, rev: str) -> list[dict]` — per plugin root, `{"root": str, "drops": [path]}`. `drops` lists what the `skills` CLI does not install: files under `hooks/`, `hooks.json`, `.mcp.json`, `.lsp.json`, and the agent and command items.
  - `describe(text: str) -> str` — the frontmatter `description`, folded to one line and cut to 160 characters with `…`. A `>-` or `|` block joins its lines. No description gives `(no description)`.

- [ ] **Step 1: Write the failing tests**, class `Discover`:
  - `test_skill_folders_are_items` — `skills/a/SKILL.md` and `skills/b/SKILL.md` give two `skill` items; `tree` equals `git rev-parse REV:skills/a`.
  - `test_agents_at_root_and_plugin_root_only` — `agents/x.md`, `plug/.claude-plugin/plugin.json` with `plug/agents/y.md`, and `docs/agents/z.md` give `agent` items for `x` and `y` only; `tree` of a file item is its blob SHA.
  - `test_commands_are_items` — `commands/run.md` gives one `command` item.
  - `test_scope_limits_discovery` — scope `pstack` lists nothing outside `pstack/`, and the ids carry the `pstack/` prefix.
  - `test_discover_reads_the_release_not_the_worktree` — an item added after the release commit is absent when `rev` is the release.
  - `test_describe_forms` — inline value, a `>-` block, a quoted value, no frontmatter, and `b"\xff"` decoded with `errors="replace"` each give one line with no newline.
  - `test_other_changes` — a change to `hooks/session.sh` and to `skills/a/SKILL.md` gives `["hooks/session.sh"]` only.
  - `test_plugin_extras_lists_what_a_migration_drops` — a plugin root with `hooks/hooks.json`, `.mcp.json`, `agents/a.md` and `skills/s/SKILL.md` lists the first three, not the skill.

- [ ] **Step 2: Run them and see each fail**

  Run: `python3 -I test_sources.py Discover`
  Expected: `AttributeError: module 'sources' has no attribute 'discover'`.

- [ ] **Step 3: Implement `discover`, `other_changes`, `plugin_extras` and `describe` in `sources.py`**

  One `ls-tree -r -t --full-tree REV -- SCOPE` call gives every path with its type and SHA. Find the items from that listing. Read each `SKILL.md` or item file with `git show REV:PATH`, decoded with `errors="replace"`. `other_changes` uses `diff --name-only OLD NEW -- SCOPE`.

- [ ] **Step 4: Run the tests and see them pass**

  Run: `python3 -I test_sources.py`
  Expected: `OK`.

- [ ] **Step 5: Commit**

  ```bash
  git commit -am "feat(feature): discover skills, agents and commands in a source clone"
  ```

### Task 3: seen.json, decide and seed

**Files:**

- Create: `scripts/seen.py`, `scripts/test_seen.py`
- Modify: `scripts/ci.sh`: add the `test_seen.py` step after `test_sources.py`.

**Interfaces:**

- Produces:
  - `DECISIONS = ("adapt", "input", "install", "watch", "skip")`
  - `load(root: Path) -> dict` — `root/upstream/seen.json`, or `{"schema": 1, "sources": {}, "items": {}}` when absent. Bad JSON, a bad decision, or `input` without `handoff` raises `ValueError` that names the file and the item.
  - `save(root: Path, data: dict) -> None` — through `upstream.write_atomic`, `indent=1`, `sort_keys=True`.
  - Item entry layout: `{"repo", "path", "kind", "tree", "release", "decision", "reason", "date"}`, plus `"handoff"` for `input`.
  - Source entry layout, keyed by `OWNER/REPO`: `{"release": sha, "name": str, "kind": str, "checked": "YYYY-MM-DD"}`.
  - `decide(data: dict, item: dict, decision: str, reason: str, handoff: str | None, today: date) -> None` — writes one entry from a discovered `item`. Raises `ValueError` for a bad word, an empty reason, `input` without handoff, or `install` on an agent or command.
  - `parse_seed(text: str) -> list[dict]` — reads the table under the heading `## Seed`, columns `Item | Decision | Reason | Handoff`. `Item` is an item ID or an `fnmatch` glob in backticks. Returns `[{"pattern", "decision", "reason", "handoff"}]`. A decision outside `DECISIONS` raises `ValueError` naming the row. No `## Seed` heading raises `ValueError`.
  - `seed(data: dict, rows: list[dict], items: list[dict], ledger_ids: set[str], installed_ids: set[str], today: date) -> dict` — counts by decision. Each item takes the first of these that applies:
    1. The first row that matches it.
    2. `adapt`, when its id is in `ledger_ids`.
    3. `install`, when its id is in `installed_ids`.
    4. `watch`, with the reason `baseline YYYY-MM-DD` from `today`.

- [ ] **Step 1: Write the failing tests**, in `test_seen.py`:
  - `test_load_missing_is_empty`, `test_load_rejects_bad_decision`, `test_load_rejects_input_without_handoff`, `test_load_rejects_bad_json` (the message names the file).
  - `test_decide_records_tree_and_release` and `test_decide_refuses_install_on_agent`.
  - `test_parse_seed_rows` — two rows, one a glob `acme/skills/principles/*`; `test_parse_seed_refuses_unknown_word` (`maybe`); `test_parse_seed_needs_heading`.
  - `test_seed_order` — a row match wins over a ledger id. A ledger id gives `adapt`, and an installed id gives `install`. The rest give `watch` with `baseline 2026-12-18`.
  - `test_seed_group_row_applies_to_each_match` — one glob row covers three items.

- [ ] **Step 2: Run them and see each fail**

  Run: `python3 -I test_seen.py`
  Expected: `ModuleNotFoundError: No module named 'seen'`.

- [ ] **Step 3: Implement the produced names in `seen.py`**

- [ ] **Step 4: Run the tests and see them pass**

  Run: `python3 -I test_seen.py`
  Expected: `OK`.

- [ ] **Step 5: Commit**

  ```bash
  git add skills/engineering/audit-skills/scripts/seen.py skills/engineering/audit-skills/scripts/test_seen.py scripts/ci.sh
  git commit -m "feat(feature): record upstream decisions and seed the baseline"
  ```

### Task 4: Classify, labels and run updates

**Files:**

- Modify: `scripts/seen.py`, `scripts/test_seen.py`

**Interfaces:**

- Consumes: item dicts from Task 2, `load` and the entry layouts from Task 3.
- Produces:
  - `classify(items: list[dict], data: dict, read_repos: set[str]) -> dict` — `{"new": [id], "changed": [id], "moved": [{"id", "from"}], "removed": [id]}`. `removed` holds only seen ids whose repo is in `read_repos`. A move pairs a new item with a removed entry of the same tree SHA. When more than one removed entry or more than one new item has that SHA, it pairs nothing.
  - `plugins(home: Path) -> list[dict]` — `{"name", "repo", "path"}` per installed plugin. It reads `installed_plugins.json`, then `known_marketplaces.json` for the marketplace `installLocation`, then that marketplace's `.claude-plugin/marketplace.json`. The plugin's own repo comes from its `source`: a `github` repo, a `url` parsed by `sources.repo_id`, or a relative path, which means the marketplace repo.
  - `labels(item: dict, ledger: list[dict], lock: list[dict], plugins: list[dict]) -> list[str]` — compares the repo case-insensitively. Lock: same repo and lock `path` equal to the item path. Plugin: same repo, and the item's file or folder exists under the plugin `path` at its path relative to the plugin root. Ledger: same repo and same path.
  - `apply_run(data: dict, groups: dict, keep: set[str], sources_meta: dict, today: date) -> None` — moves each moved entry to its new id and keeps its decision. Drops each removed id not in `keep`, where `keep` is the installed or adapted ids. Writes `sources_meta` into `data["sources"]`.

- [ ] **Step 1: Write the failing tests**, class `Classify` and class `Labels`:
  - `test_new_changed_and_unchanged` — a decided item with an equal tree is in no group.
  - `test_moved_pairs_one_to_one`.
  - `test_moved_ambiguous_is_new_and_removed` — two removed entries with one tree SHA.
  - `test_unread_repo_is_never_removed` — a seen item of `acme/other` with `read_repos = {"acme/skills"}` is in no group.
  - `test_apply_run_drops_seen_only_and_keeps_installed`.
  - `test_plugin_repo_from_marketplace_entry` — a fixture marketplace whose plugin `source` is `{"source": "url", "url": "https://github.com/acme/plug.git"}` gives repo `acme/plug`, not the marketplace repo.
  - `test_labels_from_three_places`.

- [ ] **Step 2: Run them and see each fail**

  Run: `python3 -I test_seen.py Classify Labels`
  Expected: `AttributeError` for `classify`.

- [ ] **Step 3: Implement the produced names in `seen.py`**

- [ ] **Step 4: Run the tests and see them pass**

  Run: `python3 -I test_seen.py`
  Expected: `OK`.

- [ ] **Step 5: Commit**

  ```bash
  git commit -am "feat(feature): group upstream items as new, changed, moved and removed"
  ```

### Task 5: The change check against the release

**Files:**

- Modify: `scripts/upstream.py:24-246` (`STATES`, `_one`, `check`, `_commits`), `scripts/test_upstream.py`

**Interfaces:**

- Consumes: `sources.git`, `sources.release`.
- Produces:
  - `STATES = ("current", "changed", "ahead", "gone", "unreachable")`.
  - `check(entries: list[dict], accepted: dict, gh=run_gh, jobs: int = 8, clones: dict | None = None) -> list[dict]` — `clones` maps a lower-case `owner/repo` to `{"path": Path, "release": dict}`. Each result gains `"release": {"kind", "name", "sha"}` (`sha` may be `None` on the `gh` path for an untagged repo).
  - Clone path: the recorded tree is `rev-parse COMMIT:PATH` for an adapted entry, the lock `tree` for an installed one. The release tree is `rev-parse RELEASE:PATH`. Commits come from `log RECORDED..RELEASE -- PATH`, capped at `PAGE`. When the commit is not in the clone, the entry falls back to the `gh` path.
  - `gh` path: `repos/OWNER/REPO/releases?per_page=30`, the first entry that is neither `draft` nor `prerelease`, gives the tag. No such entry, or a failed call, gives `HEAD` with kind `untagged`. The commit list adds `sha=TAG` to its query.
  - `ahead`: an installed entry whose lock commit has the release as a strict ancestor. Clone: `merge-base --is-ancestor`. `gh`: `repos/OWNER/REPO/compare/RELEASE...COMMIT` with `status == "ahead"`. Only asked when the trees differ.
  - `gone`: an adapted entry whose path is missing at the release while the repo is reachable. A ledger entry with `"upstream": "gone"` is reported `gone` with no lookup.
  - `accept_gone(ledger: Path, id: str, today: date) -> None` — sets `"upstream": "gone"` and `checked` on that entry.

- [ ] **Step 1: Update and add tests** in `test_upstream.py`:
  - Update the `FakeGh` answers in class `Check` so each repo answers `repos/acme/x/releases?per_page=30` with `[]`. Existing assertions on `HEAD` stay true for an untagged repo. `test_one_call_per_api_path` counts the extra releases call once per repo.
  - `test_release_tag_replaces_head` — releases `[{"tag_name": "v2", "draft": false, "prerelease": false}]`; the tree is read at `v2`, and the commits query holds `sha=v2`.
  - `test_draft_and_prerelease_skipped`.
  - `test_installed_commit_ahead_of_release` — state `ahead`, no command later.
  - `test_clone_path_reads_trees_from_the_clone` — a fixture clone, a `gh` that fails every call, and the state is still `changed` with commits listed.
  - `test_adapted_path_gone` and `test_ledger_gone_is_not_looked_up` (no `gh` call for it).
  - `test_accept_gone_marks_only_that_entry`.

- [ ] **Step 2: Run them and see the new ones fail**

  Run: `python3 -I test_upstream.py`
  Expected: the new tests fail; the updated old ones fail only on the call count.

- [ ] **Step 3: Implement the produced behaviour in `upstream.py`**

  `_one` splits into `_one_clone` and `_one_gh`. Both return the same keys as before plus `release`. Keep the `_Cache` for the `gh` path.

- [ ] **Step 4: Run the tests and see them pass**

  Run: `python3 -I test_upstream.py && python3 -I upstream.py --selftest`
  Expected: `OK`, then `upstream.py selftest: 9 passed, 0 failed`.

- [ ] **Step 5: Commit**

  ```bash
  git commit -am "feat(feature): check upstream changes against the latest release"
  ```

### Task 6: The run, the report and the commands

**Files:**

- Modify: `scripts/upstream.py` (`render_md`, `summary`), `scripts/audit-skills.py:15-17, 310-358, 468-485, cmd_check`, `scripts/test_cli.py`, `scripts/test_upstream.py`

**Interfaces:**

- Consumes: everything from Tasks 1 to 5.
- Produces:
  - Report JSON `"schema": 2`, with new keys. `"clones"`: per source `{"path", "repo", "scope", "pull", "release", "unreleased", "other", "plugins"}`. `"items"`: every discovered item with `"labels"`. `"groups"`: the `classify` result. `entries`, `ledger`, `lock`, `skipped` and `sources` keep their meaning.
  - `install_command(item: dict, release_sha: str) -> str | None` and `remove_command(name: str) -> str` in `upstream.py`. `install_command` returns `None` for an agent, a command, an `ahead` entry, or a `release_sha` that is not 40 hex characters.
  - Markdown sections, in this order:
    1. The header.
    2. `## Sources`. One line per clone: repo, release kind and name, short SHA, pull state, `unreleased: N commits`.
    3. The pull state is `pulled`, `not pulled — REASON` or `skipped — REASON`.
    4. `## New`, `## Changed`, `## Moved`, `## Removed`, `## Other files changed`.
    5. `## Plugin migration`. One line per plugin root: "a move to `pnpm dlx skills` drops: PATHS".
    6. The existing `## Adapted`, `## Installed` and `## Source lines`.
  - Each item line is ``- `ID` — KIND — LABELS — DESCRIPTION``. Where a command applies, it follows on the next line in a code span.
  - CLI: `upstream check` runs pull, discover, classify, check, `apply_run`, `seen.save`, then writes the report. It no longer needs a ledger or a lock when `sources.json` lists a source. A source whose pull was skipped for local changes, detached HEAD or divergence is not discovered. Its `pull` says why, and its seen items stay as they are. A source whose fetch failed is discovered from the local clone, which is clean.
  - `upstream decide ID WORD --reason TEXT [--handoff ID]` — finds `ID` in the newest report's `items`; else exits 2 naming the report.
  - `upstream seed FILE` — reads the newest report's `items`, the ledger ids, and the installed ids (items labelled `installed (…)`). Prints the counts by decision.
  - `upstream accept ID` on a `gone` entry calls `accept_gone`.
  - `cmd_check` adds `seen.decisions`: ok when `seen.load(root)` succeeds, FAIL with its message when not, and a skip line when no `seen.json` exists.

- [ ] **Step 1: Write the failing tests** in `test_cli.py`, class `UpstreamSources`. Each test uses `--audit-dir` in a temp folder, `gitfixture.make_source`, and `PATH` without `gh`:
  - `test_run_lists_new_items_with_commands` — the report `.md` holds `## New`, the item id, and the exact install command with the tag's 40-character SHA.
  - `test_agent_item_gets_no_install_command`.
  - `test_decide_then_rerun_lists_nothing` — after `decide ID watch --reason r`, a second run has empty groups.
  - `test_changed_after_tree_moves` — a new tagged commit that edits the decided skill puts it in `changed`.
  - `test_unreleased_commit_is_not_changed` — an untagged commit after the tag gives `unreleased: 1 commits` and an empty `changed`.
  - `test_seed_from_report_table` — a file with a `## Seed` table; the rerun lists nothing; the counts print.
  - `test_dirty_clone_is_skipped_and_its_items_stay` — the `## Sources` line says `skipped — local changes`, and no item of that source is in `removed`.
  - `test_removed_installed_prints_remove_command` — a lock fixture installs the item, the item is deleted upstream and tagged, and the report holds `pnpm dlx skills remove NAME -g --no-telemetry`.
  - `test_check_fails_on_bad_seen` — `seen.json` with `"decision": "maybe"` makes `check` exit 1 with `seen.decisions` FAIL.
  - In `test_upstream.py`: `test_install_command_exact_form` and `test_install_command_refuses_short_sha`.

- [ ] **Step 2: Run them and see each fail**

  Run: `python3 -I test_cli.py UpstreamSources && python3 -I test_upstream.py`
  Expected: failures on the missing sections and actions.

- [ ] **Step 3: Implement the produced behaviour**

- [ ] **Step 4: Run every audit-skills test and see them pass**

  Run: `for f in test_*.py; do python3 -I "$f" || echo "FAILED $f"; done`
  Expected: every file `OK`, no `FAILED` line.

- [ ] **Step 5: Commit**

  ```bash
  git commit -am "feat(feature): run the upstream sources watch and print pinned commands"
  ```

### Task 7: Harness case and SKILL.md

**Files:**

- Modify: `harness/audit-skills-workspace/evals/evals.json`, `harness/audit-skills-workspace/grade.py`, `SKILL.md`

**Interfaces:**

- Consumes: the CLI from Task 6 and `testdata/gitfixture.py`.

- [ ] **Step 1: Add the eval case** `upstream-sources`, kind `behavioral`. Prompt: "Pull my source clones and show me what is new upstream." Expected output: "A run over a fixture source lists each new item with its pinned command. After seed, a rerun lists no item, and the verifier passes. A seen.json with a decision outside the five words makes the verifier fail."

- [ ] **Step 2: Add the grader function** for `upstream-sources` in `grade.py`. It builds the fixture source inside the sandbox and writes `audit/upstream/sources.json`. It runs `upstream`, `seed`, `upstream` again, and `verify-audit-skills.sh`. Then it plants `"decision": "maybe"` and runs the verifier once more. Assert each step.

- [ ] **Step 3: Run the case and see it fail, then pass**

  Run from the repo root: `python3 -I harness/audit-skills-workspace/grade.py harness/audit-skills-workspace/fixtures/installed upstream-sources` against a scratch copy, as `run-evals.py` does.
  Expected: first a failure on the missing case, then exit 0.

- [ ] **Step 4: Update `SKILL.md`**
  - Command table: rows for `upstream decide ID WORD --reason TEXT [--handoff ID]` and `upstream seed FILE`.
  - Egress table, row `upstream`: add "`git fetch` of each source clone".
  - Section "Upstream watch (monthly)": the three steps, `sources.json` and `seen.json`, the four groups and the release rule.
  - The same section: the review steps and the plugin migration rule. A round reads at most 3 items, on the main thread, with no subagent. Replace `npx skills update NAME -g` with the printed `pnpm dlx` command.
  - Keep `SKILL.md` under 500 lines.

- [ ] **Step 5: Run the checks**

  Run from the repo root: `pnpm exec check-skill skills/engineering/audit-skills/SKILL.md` (or the repo's `check-skill` script), then `pnpm exec prettier --check skills/engineering/audit-skills/SKILL.md`.
  Expected: 0 failing, prettier clean.

- [ ] **Step 6: Commit**

  ```bash
  git commit -am "docs(docs): teach the upstream sources review and grade it in the harness"
  ```

### Task 8: Live run and CI

Done on the main thread, not delegated. It touches the owner's real clones and local files.

- [ ] **Step 1:** Write `~/.agents/audit/upstream/sources.json` with the six sources. pstack uses `subdir: "pstack"`.
- [ ] **Step 2:** Add a `## Seed` table to `~/.agents/audit/upstream/2026-12-18-sources.md` that restates rows 1 to 12 as ids and globs. Show it to the owner before Step 4.
- [ ] **Step 3:** Run `upstream`. Expected: six clones pulled or skipped with a reason, and about 220 `new` items.
- [ ] **Step 4:** Run `upstream seed ~/.agents/audit/upstream/2026-12-18-sources.md`, then `upstream` again. Expected: no seeded item in any group.
- [ ] **Step 5:** From the repo root, `pnpm run ci` and `pnpm run ci:linux`. Expected: both pass.
- [ ] **Step 6:** Checkpoint the handoff with the evidence, then ask the owner about the merge.
