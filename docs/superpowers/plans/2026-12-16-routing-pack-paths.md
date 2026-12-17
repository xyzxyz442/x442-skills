# Pack Pointers Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `setup-skill-routing` renders one pointer skill per domain pack and repo, with `paths` set, so a pack is listed only after its files are touched.

**Architecture:** `routing.py` parses the new `packs` key and resolves the pointers each repo needs. A new `pointer.py` reads member descriptions and renders the pointer bytes. `skill-routing.py` adds pointer targets to `plan()`, a git guard, and the `check` lines. `owned.py` writes and removes a pointer file.

**Tech Stack:** Python 3 standard library, `unittest` scripts, the harness grader in `harness/setup-skill-routing-workspace`.

**Spec:** `docs/superpowers/specs/2026-12-16-routing-pack-paths-design.md`

## Global Constraints

- Python runs as `python3 -I`, standard library only.
- Tests are `test_*.py` scripts, run as `python3 -I test_X.py` from `skills/engineering/setup-skill-routing/scripts`.
- A file is replaced through `owned._write` (temp file, `os.replace`, mode kept, symlink written through).
- A delete removes one named file the render recorded, then `rmdir` of its empty folder. No `rmtree` (ADR 0028).
- Fixtures and docs use `acme-*` placeholders only. No real project, team or machine name.
- Frontmatter values hold no `:`. The generated description turns each `:` into an em dash.
- Docs pass `check-skill.py --staged`: at most 25 words in a sentence, 20 in a list step.
- Commits are `type(scope): subject`, scope from the commitlint list, ending with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

- A pointer path in a repo that is not a git work tree. The guard must pass it, not refuse it.
- A pack turned on in a place, then turned `false` in the repo's own layer. No pointer, and a recorded one is removed.
- A member description that holds `|`, a line break, or a `>-` block. The table row stays one well-formed row.
- A recorded pointer whose repo folder was deleted. `sync` must not crash on the missing folder.
- A user skills folder that holds a `pack-*` skill. Load refuses it with a message that names the folder.

---

### Task 1: Parse and resolve packs in `routing.py`

**Files:**

- Modify: `skills/engineering/setup-skill-routing/scripts/routing.py`
- Test: `skills/engineering/setup-skill-routing/scripts/test_routing.py`

**Interfaces:**

- Produces:
  - `PackDef(skills: list[str], description: str | None)` dataclass.
  - `Layer.packs` and `Place.packs`, default `{}`. A user layer holds `dict[str, PackDef]`. Every other layer and a place hold `dict[str, list[str] | bool]`, where the only bool is `False`.
  - `Pointer(name: str, globs: list[str], description: str | None, members: list[tuple[str, Path]])` dataclass. `members` is sorted by name; each path is the member's `SKILL.md`.
  - `repo_states(target: Path, home: Path) -> dict[str, str]` — every installed or named skill's resolved state in that repo, before the user diff. `resolve_repo` uses it.
  - `resolve_packs(target: Path, home: Path) -> tuple[list[Pointer], list[tuple[str, str]]]` — pointers sorted by name, and `(check_id, message)` warnings.

- [ ] **Step 1: Write the failing tests** in a new `class PackTests(Base)`. Add `self.skill(name, desc, root=None)` to `Base`: it writes `<root or home/.claude/skills>/<name>/SKILL.md` with frontmatter `name` and `description`.

```python
def test_user_layer_defines_packs(self):
    self.user({"packs": {"acme": {"skills": ["acme-*"], "description": "Acme tools"}}})
    layer = routing.user_layer(self.home)
    self.assertEqual(layer.packs["acme"], routing.PackDef(["acme-*"], "Acme tools"))

def test_pack_definition_shape_refused(self):
    for bad in ({"acme": ["x"]}, {"acme": {"skills": []}}, {"acme": {"skills": ["pack-x"]}},
                {"acme": {"skills": ["a"], "extra": 1}}, {"Acme Pack": {"skills": ["a"]}}):
        with self.subTest(bad=bad), self.assertRaises(routing.LayerError):
            self.user({"packs": bad}); routing.user_layer(self.home)

def test_pack_globs_shape_refused(self):
    for bad in ([], True, ["a:b"], [""], {"g": 1}):
        with self.subTest(bad=bad), self.assertRaises(routing.LayerError):
            write_json(self.repo / ".agents" / "skills.json", {"packs": {"acme": bad}})
            routing.cascade(self.repo, self.home)

def test_resolve_packs_from_place(self):
    self.skill("acme-b", "Use for b"); self.skill("acme-a", "Use for a")
    self.user({"packs": {"acme": {"skills": ["acme-*"]}},
               "places": [{"paths": ["~/work/repo"], "packs": {"acme": ["src/**/*.acme"]}}]})
    pointers, warnings = routing.resolve_packs(self.repo, self.home)
    sk = self.home / ".claude" / "skills"
    self.assertEqual(pointers, [routing.Pointer("acme", ["src/**/*.acme"], None,
        [("acme-a", sk / "acme-a" / "SKILL.md"), ("acme-b", sk / "acme-b" / "SKILL.md")])])
    self.assertEqual(warnings, [])

def test_repo_false_turns_place_pack_off(self):
    # place turns acme on, the repo's own layer sets "acme": false -> no pointers

def test_undefined_pack_warns(self):
    # repo layer {"packs": {"nope": ["*.x"]}} -> ([], [("pack.undefined", <names nope>)])

def test_member_missing_and_empty(self):
    # definition {"skills": ["gone"]} -> no pointer; warnings hold pack.member_missing and pack.empty

def test_repo_local_member_used_when_no_user_copy(self):
    # member only under <repo>/.claude/skills -> its path is the repo one

def test_user_copy_wins_over_repo_copy(self):
    # same member in both folders -> the home path

def test_installed_user_pack_skill_refused(self):
    # home/.claude/skills/pack-x exists -> resolve_packs raises LayerError naming that folder

def test_pattern_never_expands_to_pointer(self):
    got = routing.expand({"*": "off", "pack-acme": "on"}, {"pack-acme", "pack-b", "x"})
    self.assertEqual(got, {"pack-acme": "on", "x": "off"})

def test_repo_states_include_unnamed_as_on(self):
    # user {"skills": {"acme-*": "off"}} with acme-a installed and x442-a unnamed:
    # repo_states -> acme-a "off"; "x442-a" absent from the dict (callers read .get(name, "on"))
```

Write the commented tests in full, with the assertions their comments state.

- [ ] **Step 2: Run the tests to see them fail**

Run: `python3 -I test_routing.py`
Expected: FAIL — `AttributeError` for `PackDef`, `Pointer`, `resolve_packs`, `repo_states`.

- [ ] **Step 3: Implement in `routing.py`**

- Add `"packs"` to all three `_KEYS` sets and to `_PLACE_KEYS`.
- A pack name matches `^[a-z0-9][a-z0-9-]*$`. A definition takes only `skills` and `description`. `skills` is a non-empty list of strings, none starting with `pack-`.
- A glob value is a non-empty list of non-empty strings with no `:`, or `False`.
- `expand` skips names that start with `pack-` when it matches a pattern. Exact keys still apply.
- `repo_states` holds the merge loop from `resolve_repo`. `resolve_repo` keeps its signature and result.
- `resolve_packs`:
  - Refuse when `home/.claude/skills` holds a `pack-*` folder.
  - Merge glob values over the non-user layers of `cascade()`, nearest last. `False` removes the name.
  - Expand members against the user and repo skills, without `pack-*` names.
  - Find each member's `SKILL.md` in the user folder first, then the repo's.

- [ ] **Step 4: Run the tests to see them pass**

Run: `python3 -I test_routing.py`
Expected: OK, every earlier test still passing.

- [ ] **Step 5: Commit**

```bash
git add skills/engineering/setup-skill-routing/scripts/routing.py skills/engineering/setup-skill-routing/scripts/test_routing.py
git commit -m "feat(feature): resolve domain packs in the routing map"
```

### Task 2: Render a pointer in `pointer.py`

**Files:**

- Create: `skills/engineering/setup-skill-routing/scripts/pointer.py`
- Create: `skills/engineering/setup-skill-routing/scripts/test_pointer.py`
- Modify: `scripts/ci.sh` (one `step "test_pointer.py"` line after `test_cli.py`)

**Interfaces:**

- Consumes: `routing.Pointer` (Task 1).
- Produces:
  - `read_description(skill_md: Path) -> str | None` — the `description` value as one line, or `None`.
  - `render(p: routing.Pointer) -> tuple[str, list[str]]` — the file text, and the members whose description was unreadable.

The exact output, for the test `test_render_bytes`:

```text
---
name: pack-acme
description: Pointer to the acme pack — Acme tools — and more. 2 skills — acme-a, acme-b. Read the one that fits before you act.
paths:
  - "src/**/*.acme"
  - "*.acme.ts"
---

<!-- Generated by x442-setup-skill-routing from ~/.agents/skills.json. Do not edit. -->

# acme pack

These skills are off in this repo. Pick the one that fits the task, read its file with the Read
tool, and follow it. Its relative links resolve against its own folder.

| Skill | File | Use when |
| ----- | ---- | -------- |
| acme-a | <abs>/acme-a/SKILL.md | Use for a \| or b |
| acme-b | <abs>/acme-b/SKILL.md | (no description) |
```

- The definition description there is `Acme tools: and more`. Each `\s*:\s*` becomes `—`.
- With no definition description, the line is `Pointer to the acme pack — 2 skills — acme-a, acme-b. Read the one that fits before you act.`
- One member gives `1 skill`.
- Each glob is written as `json.dumps(glob)`.
- A cell collapses whitespace to one space and escapes `|` as `\|`.

- [ ] **Step 1: Write the failing tests**

```python
def test_plain_value(self):            # description: Use for a       -> "Use for a"
def test_quoted_values(self):          # 'it''s' -> "it's"; "a \"b\"" -> 'a "b"'
def test_folded_block(self):           # description: >-\n  one\n  two\nname: x -> "one two"
def test_literal_block(self):          # description: |\n  one\n  two -> "one two"
def test_no_frontmatter_is_none(self): # file without a leading '---' -> None
def test_missing_file_is_none(self):   # path that does not exist -> None
def test_render_bytes(self):           # the exact text above; unreadable == ["acme-b"]
def test_render_default_description_and_singular(self):
def test_render_is_stable(self):       # render(p) == render(p), and members keep sorted order
```

Write each test in full, with the input and the result its comment states.

- [ ] **Step 2: Run the tests to see them fail**

Run: `python3 -I test_pointer.py`
Expected: FAIL — `ModuleNotFoundError: No module named 'pointer'`.

- [ ] **Step 3: Implement `pointer.py`** with the two functions above. The reader scans the lines between the first two `---` lines. It takes a plain, a single-quoted, or a double-quoted value. For a block (`>`, `>-`, `|`, `|-`), it joins the indented lines that follow with one space. It returns `None` on any `OSError` or `UnicodeDecodeError`.

- [ ] **Step 4: Run the tests to see them pass**

Run: `python3 -I test_pointer.py`
Expected: OK.

- [ ] **Step 5: Commit**

```bash
git add skills/engineering/setup-skill-routing/scripts/pointer.py skills/engineering/setup-skill-routing/scripts/test_pointer.py scripts/ci.sh
git commit -m "feat(feature): render pack pointer skills"
```

### Task 3: Write, guard and remove pointers in `sync`

**Files:**

- Modify: `skills/engineering/setup-skill-routing/scripts/owned.py`
- Modify: `skills/engineering/setup-skill-routing/scripts/skill-routing.py`
- Test: `skills/engineering/setup-skill-routing/scripts/test_owned.py`
- Test: `skills/engineering/setup-skill-routing/scripts/test_cli.py`

**Interfaces:**

- Consumes: `routing.resolve_packs`, `pointer.render`.
- Produces:
  - `owned.read_pointer(path: Path) -> str | None`.
  - `owned.write_pointer(path: Path, text: str | None, dry_run: bool) -> bool` — `None` removes the file if present, then the folder if empty. It returns `True` when it changed, or would change, something.
  - A pack `Target`: `file=<repo>/.claude/settings.local.json`, `key="pack-<name>"`, `kind="pack"`, `new=<text or None>`, `current=owned.read_pointer(...)`. Its `rkey` is the record key.
  - `Target.pointer -> Path`: `file.parent / "skills" / key / "SKILL.md"`.
  - `plan(home, repo, user) -> tuple[list[Target], list[tuple[str, str]]]`; `_load` returns `(user, targets, warnings)`.
  - `_unignored(targets: list[Target]) -> list[Path]` — pointer paths to write that git would track.

- [ ] **Step 1: Write the failing tests**

In `test_owned.py`:

```python
def test_write_pointer_creates_and_removes(self):
    # write text -> file holds it; write None -> file gone and pack-x/ folder gone; True both times
def test_remove_keeps_folder_with_other_files(self):
    # pack-x/ holds SKILL.md and notes.md -> None removes SKILL.md only, the folder stays
def test_write_pointer_dry_run_writes_nothing(self):
```

In `test_cli.py`, add `PACK_LAYER`, which is `USER_LAYER` plus `"packs": {"acme": {"skills": ["acme-*"]}}`. Its place also gets `"packs": {"acme": ["src/**/*.acme"]}`. Give `acme-c` a `SKILL.md`. Add `self.pointer = self.repo / ".claude" / "skills" / "pack-acme" / "SKILL.md"`.

```python
def test_sync_writes_pointer_outside_git(self):      # no .git -> exit 0, pointer holds 'name: pack-acme'
def test_sync_twice_no_change_with_pointer(self):    # second run prints 'no change'; bytes equal
def test_guard_refuses_unignored_pointer(self):
    # git init repo, .gitignore holds only settings.local.json -> exit 1,
    # stdout names the pointer path and '.claude/skills/pack-*/', snapshot() and record unchanged
def test_guard_dry_run_refuses_too(self):           # same, with --dry-run -> exit 1
def test_guard_passes_ignored_pointer(self):        # .gitignore adds '.claude/skills/pack-*/' -> exit 0
def test_pack_turned_off_removes_pointer(self):     # sync, then place packs {"acme": False} -> file and folder gone
def test_pointer_hand_edit_blocks_sync(self):       # sync, edit pointer, change layer -> exit 2, 'drift:' line
def test_unrecorded_pointer_is_drift(self):         # a pointer file before the first sync -> exit 2
def test_edited_unresolved_pointer_is_drift_until_discard(self):
    # sync, edit pointer, turn pack off -> exit 2, file kept; sync --discard -> file gone
def test_removed_repo_folder_does_not_crash(self):  # sync, move repo away, remove place -> exit 0
def test_sync_prints_pack_warnings(self):           # undefined pack -> '[warn] pack.undefined'
```

Write each test in full, with the result its comment states.

- [ ] **Step 2: Run the tests to see them fail**

Run: `python3 -I test_owned.py; python3 -I test_cli.py`
Expected: FAIL — `AttributeError: module 'owned' has no attribute 'write_pointer'`, and the CLI tests find no pointer.

- [ ] **Step 3: Implement**

- `owned.write_pointer` uses `_write` for text, and `Path.unlink` then `rmdir` for `None`. A non-empty folder is left in place.
- `plan()`: for each repo target, call `routing.resolve_packs`, then `pointer.render`. Add one pack `Target` per pointer. Each unreadable member adds a `pack.member_description` warning.
- The record loop also takes keys that start with `pack-`, as `Target(new=None)`.
- `_unignored`: take pack targets whose `new` is not `None`. If `git -C <repo> rev-parse --is-inside-work-tree` succeeds but `check-ignore -q <pointer>` fails, list the path. Reuse `_git_ok`.
- `cmd_sync`, in this order:
  1. Print each warning as `[warn] <id> <message>`.
  2. If the guard lists paths, print `refused: <path> is not ignored by git. Add .claude/skills/pack-*/ to .gitignore or the global ignore file.` for each, then `Nothing written.`, and return 1. This applies with `--dry-run` too.
  3. Run the drift check as today.
  4. Write pack targets through `write_pointer`, and print the pointer path.
- `_hand_edit` and `_drift` need no change. `fingerprint` takes a string, and `_empty(None)` is true.

- [ ] **Step 4: Run the tests to see them pass**

Run: `python3 -I test_owned.py && python3 -I test_cli.py && python3 -I test_routing.py`
Expected: OK for all three.

- [ ] **Step 5: Commit**

```bash
git add skills/engineering/setup-skill-routing/scripts/owned.py skills/engineering/setup-skill-routing/scripts/skill-routing.py skills/engineering/setup-skill-routing/scripts/test_owned.py skills/engineering/setup-skill-routing/scripts/test_cli.py
git commit -m "feat(feature): write and remove pack pointers in sync"
```

### Task 4: Report pointers in `check`

**Files:**

- Modify: `skills/engineering/setup-skill-routing/scripts/skill-routing.py`
- Test: `skills/engineering/setup-skill-routing/scripts/test_cli.py`

**Interfaces:**

- Consumes: the pack `Target`, `_unignored`, `routing.repo_states`, `routing.resolve_packs`.
- Produces these check lines:
  - `[PASS] repo.pack <pointer>`.
  - `[FAIL] repo.pack <pointer>: hand edit`.
  - `[FAIL] repo.pack <pointer>: stale, run sync`.
  - `[FAIL] repo.pack_ignored <pointer>: git does not ignore it`.
  - `[warn] pack.member_on <repo>: <member> is <state>, so pack-<name> lists it twice`.
  - Each `plan()` warning, as `[warn] <id> <message>`.

- [ ] **Step 1: Write the failing tests**

```python
def test_check_passes_after_pack_sync(self):    # '[PASS] repo.pack' in stdout, exit 0
def test_check_names_pointer_hand_edit(self):   # edit pointer -> exit 1, '[FAIL] repo.pack', 'hand edit'
def test_check_names_stale_pointer(self):       # change place globs -> exit 1, 'stale, run sync'
def test_check_fails_unignored_pointer(self):   # git init without the pack line -> '[FAIL] repo.pack_ignored'
def test_check_warns_member_on(self):           # place sets acme-c "name-only" -> '[warn] pack.member_on'
```

Write each test in full, with the result its comment states.

- [ ] **Step 2: Run the tests to see them fail**

Run: `python3 -I test_cli.py`
Expected: FAIL in the five new tests. The check prints `pack.skillOverrides`-style ids, or no pack lines at all.

- [ ] **Step 3: Implement in `cmd_check`**

- A pack target uses the id `repo.pack` and prints its pointer path.
- The guard lines come from `_unignored`.
- For `pack.member_on`, read `routing.repo_states(target, home)` for each repo target. A member whose `.get(name, "on")` is not `off` warns.

- [ ] **Step 4: Run the tests to see them pass**

Run: `python3 -I test_cli.py && bash verify-skill-routing.sh --repo "$PWD" >/dev/null; echo $?`
Expected: OK, then the verifier exit code of this machine's real map (0 or 1), with no traceback.

- [ ] **Step 5: Commit**

```bash
git add skills/engineering/setup-skill-routing/scripts/skill-routing.py skills/engineering/setup-skill-routing/scripts/test_cli.py
git commit -m "feat(feature): report pack pointers in the routing check"
```

### Task 5: Harness case for packs

**Files:**

- Create: `harness/setup-skill-routing-workspace/fixtures/packed/` (a copy of `fixtures/routed`, plus the files below)
- Modify: `harness/setup-skill-routing-workspace/evals/evals.json`
- Modify: `harness/setup-skill-routing-workspace/grade.py`

**Interfaces:**

- Consumes: the CLI from Tasks 3 and 4.
- Produces: three evals on `fixtures/packed`: `pack-render`, `pack-removal` and `pack-guard`.

The fixture differs from `routed` in three places:

- `home/.agents/skills.json` adds `"packs": {"acme": {"skills": ["acme-*"]}}`. Its place adds `"packs": {"acme": ["src/**/*.acme"]}`.
- `home/.claude/skills/acme-c/SKILL.md` holds `name: acme-c` and `description: Use for acme files`.
- `home/work/repo/.gitignore` adds `.claude/skills/pack-*/`.

- [ ] **Step 1: Write the failing grader cases**

- `grade_pack_render`: `git init` the repo, then sync.
  - The verifier passes.
  - The pointer holds `name: pack-acme`, `  - "src/**/*.acme"` and the absolute path of `acme-c/SKILL.md`.
  - A second sync prints `no change`.
- `grade_pack_removal`: sync, then set the place's pack to `false` and sync again.
  - The pointer file and its `pack-acme/` folder are gone.
  - The verifier passes.
- `grade_pack_guard`: `git init` the repo and drop the pack line from `.gitignore`, then sync.
  - `sync` exits 1, and its output holds `.claude/skills/pack-*/`.
  - No pointer exists.

Add the three evals to `evals.json` with `kind` `post-state`, `post-state` and `behavioral`, and a prompt and `expected_output` each.

- [ ] **Step 2: Run the harness to see the new cases fail**

Run: `uv run --no-project --python 3.12 harness/lib/run-evals.py --workspace setup-skill-routing-workspace`
Expected: the three new cases FAIL until the fixture is in place, and the four old cases still pass.

- [ ] **Step 3: Add the fixture files** listed above.

- [ ] **Step 4: Run the harness to see every case pass**

Run: `uv run --no-project --python 3.12 harness/lib/run-evals.py --workspace setup-skill-routing-workspace`
Expected: 7 of 7 cases pass.

- [ ] **Step 5: Commit**

```bash
git add harness/setup-skill-routing-workspace
git commit -m "test(test): add a harness case for pack pointers"
```

### Task 6: Docs, ADR and catalog

**Files:**

- Modify: `skills/engineering/setup-skill-routing/SKILL.md`
- Create: `docs/adr/0037-the-render-owns-pack-pointers.md`
- Modify: `CONTEXT.md`
- Modify: `AGENTS.md`, `README.md`, `skills/README.md` (the setup-skill-routing row)

**Interfaces:**

- Consumes: the behavior of Tasks 1 to 4.

- [ ] **Step 1: Update `SKILL.md`**
  - Frontmatter `description`: add the trigger "show a pack only when its files are touched" and "pack pointers". Keep it under 600 characters with no `:`.
  - Status line: add the pointer files to what the skill writes.
  - The cascade table: `packs` in all three layers.
  - A new section "Packs": the definition, the glob value, `false`, and the pointer file. Also the git guard line, and that members stay `off` and are set in the map.
  - "What it owns": a row for `<repo>/.claude/skills/pack-*/SKILL.md`, the whole file.
  - "Not in this version": drop the line about `paths` for domain packs. Keep the rest.
- [ ] **Step 2: Write ADR 0037** (`status: accepted`, `date: 2026-12-16`). It records that the render owns each pointer file whole. It also covers the guard that refuses a tracked pointer, and the delete of a recorded pointer only. It amends ADR 0035's ownership list.
- [ ] **Step 3: Add the terms to `CONTEXT.md`**
  - **Pack:** a group of third-party skills for one technology, defined in the routing map.
  - **Pack pointer:** the generated skill that lists a pack after its files are touched.
- [ ] **Step 4: Update the catalog rows** in `AGENTS.md`, `README.md` and `skills/README.md`, so that they name pack pointers.
- [ ] **Step 5: Lint and run every test**

Run: `git add -A && python3 -I skills/engineering/check-skill/scripts/check-skill.py --staged && pnpm run ci`
Expected: `check-skill: … 0 failing`, and every CI job passes.

- [ ] **Step 6: Commit**

```bash
git commit -m "docs(docs): document pack pointers"
```

## After the plan

These steps are outside the branch, and each needs the owner:

1. The fresh-session probe (spec Verification 2), which the owner runs.
2. The measurement in the `next` + `wrangler` repo (spec Verification 4), after the global ignore line is added.
3. Merge and push, after the owner approves.
