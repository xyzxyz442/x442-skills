# Skill routing map v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development
> (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use
> checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship `x442-setup-skill-routing`. It renders an `.agents/skills.json` cascade into Claude
Code's `skillOverrides`, per-repo `enabledPlugins` and a memory block, and a read-only verifier
fails on drift.

**Architecture:** A pure resolver (`routing.py`) turns layers plus installed skill folders into
the values each target must hold. A small I/O module (`owned.py`) reads and writes only the owned
keys and the marked block, and keeps a fingerprint record. A CLI (`skill-routing.py`) offers
`sync`, `import` and a read-only `check`. `verify-skill-routing.sh` wraps `check`.

**Tech Stack:** Python 3 standard library only (`json`, `fnmatch`, `hashlib`, `argparse`,
`unittest`), bash for the verifier, the existing `harness/lib` grader helpers.

**Spec:** [docs/superpowers/specs/2026-12-14-skill-routing-map-v1-design.md](../specs/2026-12-14-skill-routing-map-v1-design.md)

## Global Constraints

- Skill folder `skills/engineering/setup-skill-routing/`, frontmatter `name: x442-setup-skill-routing`.
- States are exactly `on`, `off`, `name-only`, `user-invocable-only`.
- Python standard library only. Every `python3` call in shell carries `-I`.
- No `rm` in shipped scripts. Tests clean up only through `tempfile.TemporaryDirectory`.
- No real team-suite, repo, board or person name in any committed file. Use `acme-*`.
- Every test and harness case runs under a fake `$HOME`. Nothing touches the real settings.
- The render runs only from `sync`. Nothing runs it from a hook.
- Markdown passes `check-skill` at baseline 0: sentences of at most 25 words, no emoji, no `:` in
  frontmatter values.
- Commits: `type(scope): subject`, scope from the commitlint list, trailer
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Marker strings: `<!-- x442-skill-routing:begin -->` and `<!-- x442-skill-routing:end -->`.
- Drift record: `~/.agents/skills.rendered.json`.

## Review Focus

1. **A malformed layer or settings file.** Sync names the file and the problem, exits 1, and
   writes nothing anywhere. Test: `test_sync_bad_layer_writes_nothing` (Task 4).
2. **Drift in one target of many.** Sync checks every target before it writes any. One drifted
   target blocks all writes. Test: `test_sync_drift_in_place_blocks_user_write` (Task 4).
3. **A tracked `settings.local.json`.** The render would put skill names into a committed file.
   Check warns `repo.local_ignored` when git does not ignore it. Test:
   `test_check_warns_when_local_settings_not_ignored` (Task 4).
4. **Symlinked skill folders.** The x442 skills are installed as symlinks. A symlink to a folder
   counts as installed, and a broken one does not. Test: `test_installed_follows_symlinks` (Task 2).
5. **The same repo reached twice.** A place path that is also the current repo, written with `~`
   or a trailing slash, renders once. Test: `test_repo_targets_dedupe` (Task 2).

---

### Task 1: Precedence probe (hard gate)

No code. This proves the two facts the default depends on. No later task starts until it passes.

**Files:** none in the repo. Record the result under `~/.agents/audit/2026-12-14/precedence-probe.md`.

- [ ] **Step 1: Ask the owner who runs the probe.** The owner runs it in a fresh session, or
      approves one `claude -p` call. Do not run `claude -p` without that approval.
- [ ] **Step 2: Set up the probe repo** `~/.agents/audit/2026-12-08/routing-check-repo/`. Keep a
      copy of its `.claude/settings.local.json` first. Then set
      `"skillOverrides": {"agents-sdk": "on"}` and
      `"enabledPlugins": {"claude-obsidian@claude-obsidian-marketplace": false}`. The user level holds
      `agents-sdk: off` and that plugin `true` today.
- [ ] **Step 3: Run one fresh session** in the probe repo with the prompt below.
      "List agents-sdk and every claude-obsidian skill as your skill listing shows them.
      Say 'absent' for each one that is not listed."
      Expected: `agents-sdk` listed, every `claude-obsidian:*` skill absent.
- [ ] **Step 4: Restore the probe repo's settings and record the result.** If either fact fails,
      stop and bring it to the owner. The team-port default needs a new shape.

### Task 2: Resolver

**Files:**

- Create: `skills/engineering/setup-skill-routing/scripts/routing.py`
- Test: `skills/engineering/setup-skill-routing/scripts/test_routing.py`

**Interfaces:**

- Produces:
  - `STATES: tuple[str, ...]`, `class LayerError(ValueError)` whose message starts with the file path.
  - `@dataclass Place(paths: list[Path], skills: dict[str, str], plugins: dict[str, bool])`
  - `@dataclass Layer(path: Path, kind: str, skills: dict[str, str], plugins: dict[str, bool], memory: dict[str, str] | None, places: list[Place])`.
    `kind` is `"user"`, `"workspace"`, `"place"` or `"repo"`.
  - `load_layer(path: Path, kind: str, home: Path) -> Layer`
  - `installed_skills(*dirs: Path) -> set[str]`
  - `expand(skills: dict[str, str], installed: set[str]) -> dict[str, str]`
  - `cascade(target: Path, home: Path) -> list[Layer]`, ordered far to near.
  - `resolve_user(home: Path) -> dict[str, str]`
  - `resolve_repo(target: Path, home: Path) -> tuple[dict[str, str], dict[str, bool]]`
  - `repo_targets(home: Path, current: Path | None) -> list[Path]`

Rules the tests pin (from the spec):

- `load_layer`: `memory` and `places` are valid only in `kind == "user"`. `plugins` is invalid in
  `kind == "user"`. A `plugins` value other than `false` is an error. A `skills` key that holds
  `:` is an error ("plugin skill; use plugins"). An unknown state is an error. A place path must
  start with `~` or `/`, and `~` expands against `home`.
- `expand`: within one layer an exact name beats a pattern, and the longer pattern beats the
  shorter. An exact name that is not installed stays in the result as written.
- `cascade`: the order is far to near. The user layer comes first. Next come the ancestors'
  `.agents/skills.json` files, far to near, without `home` and `target`. Next come the place
  entries whose paths hold `target`. Last comes `target/.agents/skills.json`.
- `resolve_user`: expand the user layer against `home/.claude/skills`, then drop `on`.
- `resolve_repo`: expand every layer against `home/.claude/skills` plus `target/.claude/skills`.
  Merge far to near, so the nearest layer wins for each concrete name. Return only the names whose
  value differs from `resolve_user(home).get(name, "on")`. Plugins merge the same way.
- `repo_targets`: every existing place path, plus `current` when any non-user layer applies to it.
  Paths are resolved, so duplicates collapse. A missing place path is skipped; the CLI warns.

- [ ] **Step 1: Write the failing tests** in `test_routing.py` (`unittest`, a temp `home` per test):
  - `test_exact_beats_pattern`: `{"x442-*": "off", "x442-a": "on"}` over `{"x442-a","x442-b"}` gives `{"x442-a": "on", "x442-b": "off"}`.
  - `test_longer_pattern_wins`: `{"x442-*": "off", "x442-repair-*": "user-invocable-only"}` gives `x442-repair-b` `user-invocable-only`.
  - `test_uninstalled_exact_kept`: `{"gone": "off"}` over `set()` gives `{"gone": "off"}`.
  - `test_installed_follows_symlinks`: a symlink to a folder counts, a broken symlink does not.
  - `test_layer_rejects_plugin_skill_key`, `test_layer_rejects_unknown_state`, `test_memory_only_in_user`, `test_plugins_not_in_user`, `test_plugins_only_false`: each raises `LayerError`.
  - `test_resolve_user_drops_on`: user `{"x442-*": "off", "acme-*": "on"}` gives only the x442 names.
  - `test_place_turns_x442_on`: user `x442-*: off`, place `x442-*: on, acme-*: off` gives repo `{"x442-a": "on", "acme-c": "off"}`.
  - `test_nearest_wins_on_concrete_name`: user `x442-repair-*: user-invocable-only`, place `x442-*: on` gives `x442-repair-b` `on`.
  - `test_repo_file_beats_place`: place `acme-c: off`, repo file `acme-c: on` gives no `acme-c` key.
  - `test_workspace_layer_applies`: a layer at `home/work` reaches `home/work/repo`.
  - `test_repo_plugins_merge`: place and repo `plugins` merge, nearest wins.
  - `test_repo_targets_dedupe`: place `~/work/repo/` and current `home/work/repo` give one target.
- [ ] **Step 2: Run and see them fail.** Run: `python3 -I skills/engineering/setup-skill-routing/scripts/test_routing.py`. Expected: `ModuleNotFoundError: No module named 'routing'`.
- [ ] **Step 3: Implement `routing.py`** with the interfaces above. Use `fnmatch.fnmatchcase`. The test file puts its own folder on `sys.path`.
- [ ] **Step 4: Run and see them pass.** Same command. Expected: `OK`.
- [ ] **Step 5: Commit.** `feat(feature): add the skill routing resolver`.

### Task 3: Owned keys, memory block and drift record

**Files:**

- Create: `skills/engineering/setup-skill-routing/scripts/owned.py`
- Test: `skills/engineering/setup-skill-routing/scripts/test_owned.py`

**Interfaces:**

- Consumes: nothing from Task 2.
- Produces:
  - `BEGIN`, `END` (the Global Constraints markers), `RECORD = Path(".agents/skills.rendered.json")` (relative to home).
  - `read_key(settings: Path, key: str) -> dict` (empty when the file or key is absent; raises `ValueError` naming the file on bad JSON).
  - `write_key(settings: Path, key: str, value: dict, dry_run: bool) -> bool` (`True` when the file changes).
  - `memory_line(memory: dict[str, str] | None) -> str | None`
  - `read_block(md: Path) -> str | None`, `write_block(md: Path, line: str | None, dry_run: bool) -> bool`
  - `fingerprint(value: object) -> str` (sha256 of `json.dumps(value, sort_keys=True, separators=(",", ":"))`, first 16 hex).
  - `load_record(home: Path) -> dict[str, str]`, `save_record(home: Path, record: dict[str, str]) -> None`. Record keys are `"<absolute file>#<key>"`; the block uses `"#memory"`.

Rules: `write_key` keeps every other key and their order. It writes `indent=2` and a final
newline, creates parent folders, and removes the key when `value` is empty. `memory_line` sorts the keys
and writes one sentence for each: `<key> uses <tool>.`, or `<key> uses no tool.` for `none`. The
line starts with `Memory: `. The first sentence follows it in lowercase, and each later sentence
starts with a capital. `write_block` with `None` removes the markers and the line between them.
It appends a new block after one blank line, and keeps all text outside the markers byte for byte.

- [ ] **Step 1: Write the failing tests:**
  - `test_write_key_keeps_other_keys`: a file with `model`, `hooks`, `enabledPlugins` keeps them equal and in order after `write_key(..., "skillOverrides", {"a": "off"})`.
  - `test_write_key_empty_removes_key` and `test_write_key_no_change_returns_false`.
  - `test_write_key_dry_run_writes_nothing`: file bytes unchanged, return `True`.
  - `test_read_key_bad_json_names_file`: the `ValueError` text holds the path.
  - `test_memory_line_text`: `{"recall": "claude-mem", "continuity": "none"}` gives `"Memory: continuity uses no tool. Recall uses claude-mem."`.
  - `test_block_append_replace_remove`: text before and after the block survives each of the three operations byte for byte.
  - `test_fingerprint_stable_across_key_order`.
- [ ] **Step 2: Run and see them fail.** Run: `python3 -I skills/engineering/setup-skill-routing/scripts/test_owned.py`. Expected: `ModuleNotFoundError: No module named 'owned'`.
- [ ] **Step 3: Implement `owned.py`.**
- [ ] **Step 4: Run and see them pass.** Expected: `OK`.
- [ ] **Step 5: Commit.** `feat(feature): add owned-key and memory-block writers`.

### Task 4: CLI — sync, import, check

**Files:**

- Create: `skills/engineering/setup-skill-routing/scripts/skill-routing.py`
- Test: `skills/engineering/setup-skill-routing/scripts/test_cli.py`

**Interfaces:**

- Consumes: everything Task 2 and Task 3 produce.
- Produces the command line the harness and the verifier call. `$HOME` is read from the
  environment. `--repo PATH` defaults to `git rev-parse --show-toplevel`, else the current folder.
  - `skill-routing.py sync [--repo PATH] [--dry-run] [--discard]`. Exit 0 done, 1 layer or file
    error, 2 drift.
  - `skill-routing.py import [--repo PATH [--place]]`. Exit 0 or 1.
  - `skill-routing.py check [--repo PATH]`. Prints `[PASS] id msg`, `[warn] id msg`,
    `[FAIL] id msg`, `[skip] id msg`, then `Summary: N passed, N warnings, N failed`. Exit 1 on any FAIL.

Behavior:

- **sync** resolves every target first. The targets are the user key, the memory block, and the
  local `skillOverrides` and `enabledPlugins` of each repo target. A target has drift in two cases:
  - A record entry exists, and the fingerprint of the current value differs from it.
  - No record entry exists, and the current value differs from the new value.

  Any drift prints every drifted target and key, then exits 2 with no write. `--discard` skips
  this stop. Then it writes all targets and saves the record. With no user
  layer it prints `no ~/.agents/skills.json; run import first` and exits 1. It warns for each
  missing place path. A second run prints `no change` and writes nothing.

- **import** without `--repo` reads the user `skillOverrides` into the user layer `skills`. It
  creates the layer when absent and keeps keys the layer already has. It drops every key that
  holds `:`, and prints each dropped key. With `--repo`, it reads that repo's local
  `skillOverrides` into `<repo>/.agents/skills.json`. With `--place` too, it reads them into the
  user place entry that lists the repo, and creates that entry when none lists it. Each import records the fingerprint of the
  value it read, so the next sync sees no drift.
- **check** is read-only. Its IDs:
  - `layer.none`: skip, exit 0, when there is no user layer.
  - `layer.valid`: FAIL on a layer error.
  - `user.skillOverrides`, `memory.block`, `repo.skillOverrides`, `repo.enabledPlugins`: FAIL when
    the live value differs from the resolved value. The message says "hand edit" when the
    fingerprint differs from the record. Otherwise it says "stale, run sync".
  - `skill.not_installed` and `place.missing`: warn.
  - `repo.local_ignored`: warn when git does not ignore the local settings file of a repo target.

- [ ] **Step 1: Write the failing tests** (subprocess calls with `env={**os.environ, "HOME": tmp_home}`):
  - `test_sync_without_layer_exits_1`.
  - `test_sync_fresh_then_check_passes`: expected user key, expected local key, then check exits 0.
  - `test_sync_twice_no_change`: second run prints `no change`, file bytes equal.
  - `test_sync_keeps_unowned`: `model`, `hooks`, `enabledPlugins` in the user settings and the text outside the block in `CLAUDE.md` survive.
  - `test_hand_edit_fails_check_and_blocks_sync`: edit the user key; check exits 1 with `[FAIL] user.skillOverrides` and "hand edit"; sync exits 2; `sync --discard` exits 0.
  - `test_layer_edit_is_stale_not_hand_edit`: edit the layer only; check FAIL says "stale, run sync".
  - `test_sync_bad_layer_writes_nothing`: a bad place entry, exit 1, every target's bytes unchanged.
  - `test_sync_drift_in_place_blocks_user_write`: drift only in the place's local file, user file unchanged, exit 2.
  - `test_import_drops_plugin_keys`: `{"a": "off", "design:x": "off"}` gives layer `{"a": "off"}`, stdout names `design:x`, then sync exits 0.
  - `test_import_repo_into_place`: the repo's local entries land in the place entry that lists the repo.
  - `test_check_warns_when_local_settings_not_ignored`: a git repo target with no ignore rule gives `[warn] repo.local_ignored`.
  - `test_check_without_layer_skips`: `[skip] layer.none`, exit 0.
- [ ] **Step 2: Run and see them fail.** Run: `python3 -I skills/engineering/setup-skill-routing/scripts/test_cli.py`. Expected: failures on a missing `skill-routing.py`.
- [ ] **Step 3: Implement `skill-routing.py`** with `argparse` subcommands. Compute and check every target before the first write.
- [ ] **Step 4: Run all three test files and see them pass.** Expected: `OK` each.
- [ ] **Step 5: Commit.** `feat(feature): add the skill routing sync, import and check commands`.

### Task 5: Verifier and harness workspace

**Files:**

- Create: `skills/engineering/setup-skill-routing/scripts/verify-skill-routing.sh`
- Create: `harness/setup-skill-routing-workspace/evals/evals.json`, `grade.py`, `fixtures/routed/`, `fixtures/not-configured/`
- Modify: `scripts/ci.sh` (the job that runs `merge.py --selftest`)

**Interfaces:**

- Consumes: the Task 4 command line.
- Produces: `verify-skill-routing.sh [--repo PATH]`, which runs `python3 -I "$DIR/skill-routing.py" check "$@"` and passes its exit code through.

Fixture `routed/` is a fake home. It holds these files:

- `home/.agents/skills.json`: the user layer. It sets `x442-*: off`,
  `x442-repair-*: user-invocable-only` and `memory`. It has one place, `~/work/repo`, with
  `x442-*: on`, `x442-repair-*: user-invocable-only`, `acme-*: off` and
  `plugins: {"acme-plugin@acme": false}`.
- `home/.claude/settings.json` with `model`, `hooks` and `enabledPlugins`.
- `home/.claude/CLAUDE.md` with two lines of text.
- `home/.claude/skills/{x442-a,x442-repair-b,acme-c}/SKILL.md`.
- `home/work/repo/.gitignore`, which ignores `.claude/settings.local.json`.

Fixture `not-configured/` is an empty fake home.

`grade.py` follows `harness/register-cross-repo-graph-workspace/grade.py`: it sets `HOME` to the
copied `home/`, runs the skill's own scripts, and grades the verifier summary through
`grade_common`. Cases:

| id               | kind         | asserts                                                                   |
| ---------------- | ------------ | ------------------------------------------------------------------------- |
| `not-configured` | precondition | verifier `[skip] layer.none`, exit 0                                      |
| `fresh-render`   | post-state   | after sync, verifier passes; unowned keys and outside text unchanged      |
| `idempotent`     | post-state   | a second sync prints `no change`; every file's bytes equal                |
| `hand-edit`      | behavioral   | after an edit to the user key, verifier exit 1 with `user.skillOverrides` |

- [ ] **Step 1: Write the fixtures, `evals.json` and `grade.py`.**
- [ ] **Step 2: Run the grader before the verifier exists and see it fail.** Run: `uv run --no-project --python 3.12 harness/lib/run-evals.py`. Expected: the four `setup-skill-routing` cases fail on the missing verifier.
- [ ] **Step 3: Write `verify-skill-routing.sh`** (`set -euo pipefail`, executable).
- [ ] **Step 4: Run the harness and see it pass.** Same command. Expected: every case passes, the other workspaces unchanged.
- [ ] **Step 5: Add the three unit test files to `job_installer` in `scripts/ci.sh`,** beside `merge.py --selftest`, in the same form: `step "test_routing.py" skills/engineering/setup-skill-routing/scripts python3 -I test_routing.py || rc=1`. Run `bash scripts/ci.sh installer`. Expected: every step passes.
- [ ] **Step 6: Commit.** `test(test): add the skill routing verifier and harness workspace`.

### Task 6: SKILL.md, ADR and catalog

**Files:**

- Create: `skills/engineering/setup-skill-routing/SKILL.md`
- Create: `docs/adr/0035-the-routing-map-owns-skilloverrides.md`
- Modify: `AGENTS.md` (Skill Index row), `skills/README.md` (catalog entry), `CONTEXT.md` (a "routing map" term when absent).
- Modify: `.check-skill.json`, only when the gate asks for a new zero entry.

Content the spec fixes:

- **Frontmatter.** `name: x442-setup-skill-routing`. The description leads with "Use when". It
  ends "Chains after initial-project.", stays under 600 characters and holds no `:`. It names
  these triggers:
  - "hide skills in this repo", "too many skills listed"
  - "turn the team suite off here", "skillOverrides", "per-repo plugins"
  - "record which memory tool I use"
- **Body**, in this order:
  - when to use, the cascade table, and the user layer sketch from the spec
  - the resolution rule, then `import`, `sync --dry-run` and `sync`
  - `verify-skill-routing.sh`, what the skill owns, and what it never touches
  - the prompt-cache rule (run sync only between sessions), and the non-goals
- **ADR 0035** has `status: accepted` and the commit's `date`. Its decision has three parts:
  - The routing map is the only source of `skillOverrides`.
  - The render owns that key, the local `enabledPlugins` key and the marked block, and nothing else.
  - It runs only from `sync`.

  Consequence: a hand edit is drift. Sync refuses it until an import or `--discard`.

- **Index row** in `AGENTS.md`: category `engineering`, status `beta`.
- [ ] **Step 1: Write the four files.**
- [ ] **Step 2: Run the gates.** Run: `python3 -I skills/engineering/check-skill/scripts/check-skill.py --all` and `bash scripts/verify-standalone.sh`. Expected: no finding, `[PASS]`.
- [ ] **Step 3: Commit.** `docs(docs): add the setup-skill-routing skill, ADR 0035 and catalog rows`.

### Task 7: Live run (owner's go-ahead)

**Files:** none in the repo. Real names go only into `~/.agents/skills.json`.

- [ ] **Step 1: Ask the owner for the go-ahead.** Show the commands below first.
- [ ] **Step 2: Back up** `~/.claude/settings.json`, `~/.claude/CLAUDE.md` and the x442-skills
      `.claude/settings.local.json` into `~/.agents/audit/2026-12-14/backup/`.
- [ ] **Step 3: Measure before.** Owner runs `/context` in x442-skills and in one team repo, and records the Skills row.
- [ ] **Step 4: Import.** `skill-routing.py import`, then `skill-routing.py import --repo <x442-skills> --place`. Expected: 22 dropped plugin keys listed.
- [ ] **Step 5: Fill the layer.** User `skills` gets `x442-*: off` and the person-started skills
      `name-only` or `user-invocable-only`. The place entry lists x442-skills, the workspace board
      and the two other personal boards, with `x442-*: on` and the team suite off. Add the `memory` key.
- [ ] **Step 6: Preview and sync.** `sync --dry-run`, owner reads it, then `sync`, then `verify-skill-routing.sh`. Expected: `0 failed`.
- [ ] **Step 7: Measure after.** Owner opens fresh sessions: x442-skills lists `x442-*` and no
      team-suite skill; the team repo lists the reverse. Record `/context` again and the
      characters/4 estimate against `~/.agents/audit/2026-12-08/tokens.md`. Expected: 30-60 tokens for each routed skill.
- [ ] **Step 8: Record the numbers** in the handoff's Current state.

### Task 8: Merge gate

- [ ] **Step 1:** Run `pnpm run ci`. Expected: every job passes.
- [ ] **Step 2:** Run `pnpm run ci:linux` (Docker running; set `DOCKER_HOST` when the context is not the default). Expected: every job passes.
- [ ] **Step 3:** Run a code review of the branch against `main`, fix findings, rerun Steps 1-2.
- [ ] **Step 4:** Merge into `main` with the owner's go-ahead. Release the handoff with
      `--status done` and `--verified-by` naming the verifier run, the harness run and the CI runs.
