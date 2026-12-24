# Copilot Render Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `setup-skill-routing` also renders the routing map into GitHub Copilot CLI's `disabledSkills`. A user opts in with `tools`.

**Architecture:** `routing.py` parses the `tools` key and lets a caller pass the installed skill folders. A new `copilot.py` finds the skills Copilot reads and maps folders to declared names. It splits the hidden names between the user file and the repo files. `skill-routing.py` adds Copilot targets to `plan()`, the git guard and the `check` lines. `owned.py` reads and writes a list-valued key.

**Tech Stack:** Python 3.9 or later, standard library only; `unittest` scripts; the grader in `harness/setup-skill-routing-workspace`.

**Spec:** `docs/superpowers/specs/2026-12-24-skill-routing-map-v2-design.md`, part 1. The task router (part 2) gets its own plan, after the live Copilot check that the spec asks for.

## Global Constraints

- Python runs as `python3 -I`, standard library only.
- Without `tools` in the user layer, `sync` and `check` behave as they do today, byte for byte.
- The render owns only the `disabledSkills` key of `~/.copilot/settings.json` and `<repo>/.github/copilot/settings.local.json`. It never writes `~/.copilot/config.json`.
- In this slice, only the state `off` disables a skill in Copilot. `name-only` and `user-invocable-only` stay listed.
- Copilot matches the frontmatter `name`, not the folder. It takes no pattern.
- Copilot's lists are a union. A name that any target leaves visible never goes into the user file.
- Files are replaced through `owned._write`. No file is deleted in this slice.
- Tests set a fake `$HOME`. No test reads or writes the real `~/.copilot`.
- Fixtures and docs use `acme-*` placeholders only.
- Docs pass `check-skill.py --staged`: at most 25 words in a sentence, 20 in a list step.
- Commits are `type(scope): subject`, scope from the commitlint list, ending with `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`.

## Review Focus

- Two folders that declare the same `name`, one `off` and one visible. The name must stay visible. (Task 2)
- A Copilot settings file with `//` comments. `sync` stops, names the file and writes nothing. (Task 3)
- A first `sync` when `disabledSkills` already holds a name. It passes when the map hides that name, and it is drift when the map does not. (Task 3)
- `copilot` removed from `tools` after a render. The next `sync` clears every key that it wrote. (Task 3)
- A map with 200 untrusted places. `check` prints one line, not 200. (Task 4)

---

### Task 1: Parse `tools`, and resolve states for a given set of skills

**Files:**

- Modify: `skills/engineering/setup-skill-routing/scripts/routing.py`
- Test: `skills/engineering/setup-skill-routing/scripts/test_routing.py`

**Interfaces:**

- Produces:
  - `TOOLS = ("claude", "copilot")`.
  - `Layer.tools: tuple[str, ...]`, default `("claude",)`. Valid in the user layer only.
  - `repo_states(target: Path, home: Path, installed: set[str] | None = None) -> dict[str, str]`. `None` keeps today's Claude Code folders. With `target == home`, it gives the user layer's states.

- [ ] **Step 1: Write the failing tests** in a new `class ToolsTests(Base)`

```python
def test_tools_default_is_claude(self):
    self.user({"skills": {}})
    self.assertEqual(routing.user_layer(self.home).tools, ("claude",))

def test_tools_reads_copilot(self):
    self.user({"tools": ["claude", "copilot"]})
    self.assertEqual(routing.user_layer(self.home).tools, ("claude", "copilot"))

def test_tools_shape_refused(self):
    for bad in ("copilot", [], ["copilot"], ["claude", "acme"], ["claude", 1], {"claude": True}):
        with self.subTest(bad=bad), self.assertRaisesRegex(routing.LayerError, "tools"):
            self.user({"tools": bad})
            routing.user_layer(self.home)

def test_tools_only_in_user(self):
    write_json(self.repo / ".agents" / "skills.json", {"tools": ["claude"]})
    with self.assertRaisesRegex(routing.LayerError, "not allowed in a repo layer"):
        routing.cascade(self.repo, self.home)

def test_repo_states_takes_installed(self):
    self.user({"skills": {"acme-*": "off"}})
    states = routing.repo_states(self.home, self.home, {"acme-only-copilot"})
    self.assertEqual(states, {"acme-only-copilot": "off"})
```

- [ ] **Step 2: Run them and see them fail**

Run: `python3 -I test_routing.py ToolsTests` from the scripts folder.
Expected: errors that name `tools` and the unexpected `installed` argument.

- [ ] **Step 3: Implement.** `tools` must be a list of known names that holds `claude`, because `sync` always renders Claude Code. The error text starts with the file path and names `'tools'`.
- [ ] **Step 4: Run `python3 -I test_routing.py`.** Expected: OK.
- [ ] **Step 5: Commit** as `feat(feature): parse the tools key of the routing map`

### Task 2: Resolve Copilot's hidden names in `copilot.py`

**Files:**

- Create: `skills/engineering/setup-skill-routing/scripts/copilot.py`
- Create: `skills/engineering/setup-skill-routing/scripts/test_copilot.py`
- Modify: `skills/engineering/setup-skill-routing/scripts/pointer.py` (split `read_field(skill_md: Path, key: str) -> str | None` out of `read_description`, which then calls it)
- Modify: `scripts/ci.sh` (a `test_copilot.py` step after `test_pointer.py`)

**Interfaces:**

- Consumes: `routing.repo_states(target, home, installed)`.
- Produces:
  - `KEY = "disabledSkills"` and `IGNORE = ".github/copilot/settings.local.json"`.
  - `user_file(home: Path) -> Path` and `local_file(repo: Path) -> Path`.
  - `installed(home: Path, repo: Path | None) -> dict[str, set[str]]` — folder name to declared names. It reads `~/.copilot/skills`, `~/.agents/skills`, then the repo's `.github/skills`, `.agents/skills` and `.claude/skills`. A folder with no `SKILL.md` is skipped. A `SKILL.md` with no `name` counts as its folder name. A folder that starts with `routing.POINTER_PREFIX` is skipped.
  - `resolve(home: Path, targets: list[Path]) -> tuple[list[str], dict[Path, list[str]]]` — the user list, and one list for each target. All lists are sorted.
  - `trusted(home: Path) -> list[Path]` — `trustedFolders` of `~/.copilot/config.json`, resolved. Lines that start with `//` are dropped in memory before the parse. A missing or unreadable file gives `[]`.
  - `is_trusted(folder: Path, folders: list[Path]) -> bool` — true for a listed folder and for any folder below one.

`resolve` works in three steps:

1. `hidden(T)` is every declared name whose folders are all `off` in `T`.
2. The user list is the names hidden at home and in every target.
3. A target's list is its hidden names without the user list.

- [ ] **Step 1: Write the failing tests.** `Base` makes a temporary home, `self.repo`, and `self.skill(root: Path, folder: str, name: str | None)`.

```python
def test_union_never_hides_a_name_that_one_target_shows(self):
    # user: acme-* off; the place turns acme-a on
    user, local = copilot.resolve(self.home, [self.repo])
    self.assertEqual(user, ["acme-b"])
    self.assertEqual(local, {self.repo: []})

def test_target_hides_more_than_the_user_layer(self):
    # user: nothing; the place turns acme-a off
    self.assertEqual(copilot.resolve(self.home, [self.repo]), ([], {self.repo: ["acme-a"]}))

def test_name_left_out_of_the_user_list_returns_in_the_other_targets(self):
    # user: acme-* off; place one turns acme-a on; place two has only paths
    user, local = copilot.resolve(self.home, [self.repo, self.other])
    self.assertEqual((user, local[self.repo], local[self.other]), (["acme-b"], [], ["acme-a"]))

def test_declared_name_beats_the_folder(self):
    # folder debug-issue declares "Debug Issue"; the map says debug-issue: off
    self.assertEqual(copilot.resolve(self.home, [])[0], ["Debug Issue"])

def test_same_declared_name_stays_visible_when_one_folder_is_on(self):
    # folders acme-a (off) and other-a (no entry) both declare "acme-shared"
    self.assertEqual(copilot.resolve(self.home, [])[0], [])

def test_only_off_disables(self):
    # acme-a: name-only, acme-b: user-invocable-only, acme-c: off
    self.assertEqual(copilot.resolve(self.home, [])[0], ["acme-c"])

def test_uninstalled_exact_name_is_not_written(self):
    # the map says acme-gone: off and no folder has it
    self.assertEqual(copilot.resolve(self.home, [])[0], [])

def test_repo_skill_goes_to_the_repo_list(self):
    # acme-local exists only in <repo>/.github/skills; the user layer says acme-*: off
    user, local = copilot.resolve(self.home, [self.repo])
    self.assertNotIn("acme-local", user)
    self.assertEqual(local[self.repo], ["acme-local"])

def test_trust_covers_folders_below(self):
    # config.json starts with a // comment line and trusts ~/work
    folders = copilot.trusted(self.home)
    self.assertTrue(copilot.is_trusted(self.home / "work" / "repo", folders))
    self.assertFalse(copilot.is_trusted(self.home / "workshop", folders))

def test_trusted_without_a_file_is_empty(self):
    self.assertEqual(copilot.trusted(self.home), [])
```

- [ ] **Step 2: Run `python3 -I test_copilot.py`.** Expected: `ModuleNotFoundError: copilot`.
- [ ] **Step 3: Implement** the module and `pointer.read_field`. `copilot.py` reads only.
- [ ] **Step 4: Run `test_copilot.py` and `test_pointer.py`.** Expected: both OK.
- [ ] **Step 5: Commit** as `feat(feature): resolve the skills that copilot hides`

### Task 3: Write the lists in `sync`

**Files:**

- Modify: `skills/engineering/setup-skill-routing/scripts/owned.py`, `skill-routing.py`
- Test: `skills/engineering/setup-skill-routing/scripts/test_owned.py`, `test_cli.py`

**Interfaces:**

- Consumes: everything Task 2 produces.
- Produces:
  - `owned.read_list(settings: Path, key: str) -> list[str]` — sorted; `[]` when the key is absent or is not a list of text.
  - `owned.write_key` also takes a list. An empty list removes the key, and an absent key equals an empty value.
  - `Target` kind `"copilot"`, with `key == copilot.KEY`.
  - `plan()` adds the user target, and one target for each repo target whose `.git` exists. Other targets give the warning `copilot.no_repo`.

Rules that the tests pin:

- The user target exists only when `tools` holds `copilot`. A recorded `disabledSkills` target that is no longer planned gets the new value `[]`.
- With no record, a Copilot target is a hand edit only when it holds a name that the new list does not. With a record, the fingerprint rule of today applies.
- The guard refuses a Copilot local file that the render would change and that `git check-ignore` does not pass. The message names the file and the line `**/.github/copilot/settings.local.json`.
- The drift message for a Copilot target says to add the name to `skills` in `~/.agents/skills.json`, or to run again with `--discard`. `import` does not read Copilot files.

- [ ] **Step 1: Write the failing tests.** `test_owned.py`: `test_write_key_list_round_trip`, `test_write_key_empty_list_removes_key`, `test_write_key_empty_list_on_missing_key_is_no_change`, `test_read_list_wrong_shape_is_empty`. `test_cli.py` gets a new `class CopilotSyncTests(Base)`. Its `setUp` copies the three skills to `~/.agents/skills`, each with a `SKILL.md`. It also runs `git init` in the repo and ignores both local files.

```python
def test_without_tools_no_copilot_file(self):
    self.synced()
    self.assertFalse((self.home / ".copilot").exists())
    self.assertFalse((self.repo / ".github").exists())

def test_sync_writes_user_and_local_lists(self):
    # USER_LAYER plus tools; x442-a is off at home and on in the place, acme-c only off in the place
    self.copilot_synced()
    self.assertEqual(self.user_list(), [])
    self.assertEqual(self.local_list(), ["acme-c"])

def test_sync_keeps_other_copilot_keys(self): ...      # "theme" and "model" survive, same order
def test_sync_twice_no_change_with_copilot(self): ...  # stdout holds "no change", bytes equal
def test_existing_name_that_the_map_hides_is_not_drift(self): ...   # exit 0
def test_existing_name_that_the_map_shows_is_drift(self): ...       # exit 2, names the file, nothing written
def test_discard_replaces_a_hand_edit(self): ...       # exit 0, the list equals the render
def test_commented_settings_stop_sync(self): ...       # exit 1, names the file, snapshot equal
def test_guard_refuses_unignored_copilot_file(self): ...  # exit 1, prints the ignore line, snapshot equal
def test_guard_refuses_tracked_copilot_file(self): ...    # git add -f, then exit 1
def test_target_without_git_is_skipped_with_a_warning(self): ...  # copilot.no_repo, no .github folder
def test_tools_removed_clears_the_keys(self): ...      # both files lose disabledSkills, keep the rest
def test_dry_run_writes_no_copilot_file(self): ...
```

Each `...` above is one arrangement and the assertions its comment names.

- [ ] **Step 2: Run both files.** Expected: the new tests fail, and every old test passes.
- [ ] **Step 3: Implement.** Keep the write loop: a `"copilot"` target goes through `owned.write_key`.
- [ ] **Step 4: Run all five test files.** Expected: OK.
- [ ] **Step 5: Commit** as `feat(feature): render copilot's disabled skills in sync`

### Task 4: Report Copilot in `check`, and grade it in the harness

**Files:**

- Modify: `skills/engineering/setup-skill-routing/scripts/skill-routing.py`, `test_cli.py`
- Modify: `harness/setup-skill-routing-workspace/grade.py`, `evals/evals.json`
- Create: `harness/setup-skill-routing-workspace/fixtures/copilot/home/…` (a copy of `routed`, plus `tools`, `.agents/skills/*/SKILL.md`, and both ignore lines in the repo's `.gitignore`)

**Interfaces:**

- Produces these lines:

| Tag       | Check id                | When                                                        |
| --------- | ----------------------- | ----------------------------------------------------------- |
| PASS/FAIL | `copilot.user`          | the user file matches, or `hand edit` / `stale, run sync`   |
| PASS/FAIL | `copilot.repo`          | the same for each repo file                                 |
| FAIL      | `copilot.local_ignored` | git does not ignore a repo file that the render writes      |
| warn      | `copilot.untrusted`     | one line for all untrusted targets with a non-empty list    |
| warn      | `copilot.no_repo`       | one line for all targets that are not the top of a git repo |

The two one-line warnings hold the count, then at most three paths, then `and N more`.

- [ ] **Step 1: Write the failing tests** in `class CopilotCheckTests`:
  - `test_check_passes_after_copilot_sync` — exit 0 with the repo trusted, and no `copilot.untrusted`.
  - `test_check_names_copilot_hand_edit`
  - `test_check_names_stale_copilot_list`
  - `test_check_fails_unignored_copilot_file`
  - `test_check_counts_untrusted_targets_in_one_line` — five places give `5`, three paths and `and 2 more`.
  - `test_check_quiet_without_tools` — no `copilot.` in the output.
- [ ] **Step 2: Run `python3 -I test_cli.py CopilotCheckTests`.** Expected: FAIL.
- [ ] **Step 3: Implement** the lines.
- [ ] **Step 4: Add two harness cases.** `copilot-render`: sync, the verifier passes, both lists hold the expected names, other keys stay, and a second sync prints `no change`. `copilot-guard`: without the ignore line, sync exits 1, prints the line and writes nothing.
- [ ] **Step 5: Run `test_cli.py` and the workspace's grader for all nine cases.** Expected: OK, and 9 of 9 cases pass.
- [ ] **Step 6: Commit** as `feat(feature): check the copilot render`, then `test(test): add harness cases for the copilot render`

### Task 5: Document it

**Files:**

- Create: `docs/adr/0045-the-render-owns-copilots-disabled-skills.md`
- Modify: `docs/adr/0035-the-routing-map-owns-skilloverrides.md` (an amendment that links ADR 0045)
- Modify: `skills/engineering/setup-skill-routing/SKILL.md`, `skills/README.md`, `README.md`, `CONTEXT.md` (**Routing map**: name both tools)

- [ ] **Step 1: Write ADR 0045.** It records four decisions: the render owns `disabledSkills` in two files; the union rule decides which file; only `off` hides; trust stays with the person. It cites the [Copilot settings reference](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-config-dir-reference) and the probe date.
- [ ] **Step 2: Add a `## GitHub Copilot` section to `SKILL.md`.** It covers `tools`, the state table, the ignore line, trust of one parent folder, and the folder that the map does not list. It says that VS Code is not confirmed and that `COPILOT_HOME` is not read. Update "What it owns", "Not in this version" and the frontmatter description, which stays under 600 characters.
- [ ] **Step 3: Run** `python3 -I skills/engineering/check-skill/scripts/check-skill.py --staged`. Expected: exit 0.
- [ ] **Step 4: Commit** as `docs(docs): document the copilot render`

### Task 6: Prove it live, then merge

- [ ] **Step 1: Run** `pnpm run ci` and `pnpm run ci:linux`. Expected: every job passes.
- [ ] **Step 2: Whole-branch review** by a fresh reviewer. Fix what it proves.
- [ ] **Step 3: Ask the owner** before this step. It changes three personal files: `tools` and a place for the personal repos in `~/.agents/skills.json`, and one line in the global ignore file. Run `sync --dry-run`, show the output, then `sync`.
- [ ] **Step 4: Check with no LLM call.** Run `copilot skill list` in this repo, after the owner trusts the workspace folder. Expected: each name in the two lists shows `(disabled)`. Record the description tokens before and after in `~/.agents/audit/`.
- [ ] **Step 5: The owner checks VS Code.** Record in `SKILL.md` whether its Copilot skill list obeys the setting.
- [ ] **Step 6: Merge** into `main` after the owner's yes.
- [ ] **Step 7: Ask the owner for one live Copilot run.** It answers the router's open question: can Copilot read a phase skill's file outside the repo without a prompt? Then write the plan for part 2.
