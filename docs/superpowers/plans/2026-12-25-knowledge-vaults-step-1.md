# Knowledge vaults, step 1 — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let an agent read the owner's knowledge vaults before a decision, and propose one page after a close. A map says which folder may read which vault.

**Architecture:** The skill `ground` ships a small Python CLI, `knowledge.py`, in four modules: the map, the pages, the draft check and the command line. The skill `promote` has no script. It calls the same CLI and hands the approved draft to `claude-obsidian:save`. A new module in `audit-skills` tracks `claude-obsidian` as a dependency.

**Tech Stack:** Python 3.9 standard library, `unittest`, `git`, the repo's harness library.

**Spec:** [2026-12-25-knowledge-vaults-step-1-design.md](../specs/2026-12-25-knowledge-vaults-step-1-design.md)

Work in the worktree `x442-skills-knowledge` on branch `feature/knowledge-vaults`.

## Global Constraints

- Standard library only, Python 3.9 or later. Every `python3` call in shell carries `-I`.
- Levels, lowest first, exactly: `public`, `internal`, `confidential`, `restricted`. A value is compared without case. An unknown value counts as `restricted`.
- Presets that step 1 builds: `public` and `internal`. `init` refuses `confidential`, `restricted` and `restricted-eyes-only`, and says which step brings each.
- Page ID: `KB-` and six characters from `0-9a-z`. Reference: `VAULT#KB-xxxxxx`, or `VAULT#PATH` for a page with no ID.
- Page kinds: `concept`, `preference`.
- A vault name is a setting in the map. It matches `[A-Za-z0-9][A-Za-z0-9_-]*` and is compared without case. No code, message or skill text treats a name as special: a rule for the reference vault tests the level `public`.
- The map is `~/.agents/knowledge.json`. Session records go to `~/.agents/knowledge/sessions/`. Home comes from `$HOME`, so tests can move it.
- No command writes to a vault. No command prints a `restricted` page, a vault that the folder may not read, or a blocked term.
- Exit codes: `0` done, `1` refused or a failed check, `2` usage or map error. `find` with no match exits `0`.
- Tests use temp folders and `acme` placeholders. No private vault name, path or company name in any committed file.
- Commits follow commitlint and end with `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`. Never `--no-verify`.
- Docs follow 80% ASD-STE100. `check-skill` passes with no new baseline entry.

## Review Focus

- A page with two `kb_level` lines, a level in capitals, no frontmatter, or bytes that are not UTF-8. The page is never more open than its strictest line, and `find` never crashes. Pinned in Task 2.
- A search in Thai or another script, where the file and the terms use different Unicode forms. The page is still found. Pinned in Task 2.
- A session in a linked git worktree. It gets the vaults of the main checkout, not those of a wider parent folder. Pinned in Task 1.
- A mapped vault whose folder is missing, such as a vault not yet cloned. The other vaults still answer, and the output names the missing one. Pinned in Task 2.
- Two subagents of one session that run `show` at the same time. Both pages are recorded. Pinned in Task 3.

## Files

| File                                                         | Responsibility                                 | Task |
| ------------------------------------------------------------ | ---------------------------------------------- | ---- |
| `skills/sdlc/ground/scripts/kmap.py`                         | Levels, presets, map loading, place lookup     | 1    |
| `skills/sdlc/ground/scripts/pages.py`                        | Page parsing, vault scan, find, get            | 2    |
| `skills/sdlc/ground/scripts/draft.py`                        | Session record and draft check                 | 3    |
| `skills/sdlc/ground/scripts/knowledge.py`                    | Command line, `init`, `verify`                 | 4    |
| `skills/sdlc/ground/scripts/test_{kmap,pages,draft,cli}.py`  | Unit tests                                     | 1–4  |
| `skills/sdlc/ground/SKILL.md`, `harness/ground-workspace/`   | The read skill and its eval                    | 5    |
| `skills/sdlc/promote/SKILL.md`, `harness/promote-workspace/` | The write skill and its eval                   | 6    |
| `skills/engineering/audit-skills/scripts/dependencies.py`    | Dependency rows: load, compare, accept, render | 7    |
| `.agents/upstream.json`                                      | The `claude-obsidian` record                   | 7    |
| ADR, `CONTEXT.md`, catalogs                                  | Decision, terms, listings                      | 8    |

---

### Task 1: The map

**Files:**

- Create: `skills/sdlc/ground/scripts/kmap.py`, `skills/sdlc/ground/scripts/test_kmap.py`
- Modify: `scripts/ci.sh` (one `step` line after the `audit-skills test_cli.py` line)

**Interfaces:**

- Produces:
  - `LEVELS: tuple[str, ...]`, `PRESETS: dict[str, str]` (preset name to default level, the two built presets only)
  - `class MapError(Exception)`
  - `home() -> Path`, `map_path() -> Path`
  - `rank(level: object) -> int` — index in `LEVELS`. Unknown gives the index of `restricted`
  - `load(path: Path) -> dict` — validated map with every path expanded and resolved
  - `resolve(data: dict, name: str) -> str | None` — the vault name of the map for a name or an alias, without case
  - `place(data: dict, cwd: Path) -> dict | None` — the entry `{"read": {...}, "write": str | None}`

- [ ] **Step 1: Write the failing tests** in `test_kmap.py`. `BASE` is the sample map of the spec with temp folders as paths.

```python
def test_rank_is_strict_on_unknown(self):
    self.assertEqual([kmap.rank(x) for x in ("public", "Internal", "restrcted", None)], [0, 1, 3, 3])

def test_longest_path_wins_and_entries_do_not_merge(self):
    data = self.map(places=[
        {"paths": [str(self.tmp / "work")], "read": {"reference": "public", "personal": "internal"}, "write": "personal"},
        {"paths": [str(self.tmp / "work/acme-app")], "read": {"reference": "public"}, "write": "reference"}])
    got = kmap.place(data, self.tmp / "work/acme-app/src")
    self.assertEqual(got, {"read": {"reference": "public"}, "write": "reference"})

def test_sibling_prefix_is_not_a_match(self):   # work/acme-app must not cover work/acme-app-old
    self.assertIsNone(kmap.place(self.map(), self.tmp / "work/acme-app-old"))

def test_unmapped_folder_has_no_place(self):
    self.assertIsNone(kmap.place(self.map(), self.tmp / "elsewhere"))

def test_linked_worktree_takes_the_main_checkout(self):
    # git init work/acme-app, one commit, `git worktree add work/acme-app-fix`;
    # the map also holds a wider entry for work/ that reads the personal vault
    self.assertEqual(kmap.place(data, self.tmp / "work/acme-app-fix")["read"], {"reference": "public"})

def test_names_are_free_and_an_alias_resolves(self):
    data = self.map(vaults={"acme-notes": {"path": str(self.tmp / "v"), "level": "public", "aliases": ["reference"]}},
                    places=[{"paths": [str(self.tmp / "work")], "read": {"acme-notes": "public"}, "write": "acme-notes"}])
    self.assertEqual([kmap.resolve(data, n) for n in ("Acme-Notes", "reference", "ghost")], ["acme-notes", "acme-notes", None])

def test_load_names_each_error(self):
    # one subTest per bad map, each raises MapError whose text holds the quoted word
    # not JSON -> "JSON" · read names an unknown vault -> "ghost" · write not in read -> "write"
    # vault level "restricted" -> "sealed" · read level "restricted" -> "restricted" · unknown level word -> "secretish"
    # the same folder in two places -> "twice" · an unknown top-level key -> "blocked_term"
    # a name with a space or `#` -> "letters" · an alias equal to another name -> "used twice"
```

- [ ] **Step 2: Run** `python3 -I skills/sdlc/ground/scripts/test_kmap.py`. Expected: `ModuleNotFoundError: No module named 'kmap'`.
- [ ] **Step 3: Implement `kmap.py`.** `place` resolves `cwd` first. When `git rev-parse --path-format=absolute --git-dir --git-common-dir` gives two different folders, the lookup uses the parent of the common dir in place of `cwd`. A missing `git` or a folder outside a repo uses `cwd`. A path matches when it equals `cwd` or is one of its parents.
- [ ] **Step 4: Run the tests again.** Expected: `OK`.
- [ ] **Step 5: Add the CI step** `step "ground test_kmap.py" skills/sdlc/ground/scripts python3 -I test_kmap.py || rc=1`, then commit: `feat(feature): add the knowledge vault map`.

### Task 2: Pages, find and get

**Files:**

- Create: `skills/sdlc/ground/scripts/pages.py`, `skills/sdlc/ground/scripts/test_pages.py`
- Modify: `scripts/ci.sh`

**Interfaces:**

- Consumes: `kmap.rank`, `kmap.LEVELS`, the map from `kmap.load`, the entry from `kmap.place`
- Produces:
  - `class Refused(Exception)` — its text is shown to the user
  - `@dataclass Page`: `vault, id, rel, title, kind, level, updated, tags, links, body, text`. All are `str` except `tags` and `links` (`list[str]`) and `id` (`str | None`)
  - `Page.ref -> str` (property)
  - `parse(text: str) -> tuple[dict[str, list[str]], str]` — flat frontmatter, every value of a repeated key kept, and the body
  - `scan(name: str, data: dict) -> list[Page]` — raises `FileNotFoundError` when the vault folder is missing
  - `find(data: dict, entry: dict, terms: list[str]) -> tuple[list[Page], int, list[str]]` — hits, withheld count, missing vaults
  - `get(data: dict, entry: dict, ref: str) -> Page`

- [ ] **Step 1: Write the failing tests** in `test_pages.py`, over two temp vaults:

```python
def test_find_reads_every_allowed_vault(self):
    hits, withheld, missing = pages.find(self.data, self.both, ["event", "streaming"])
    self.assertEqual({p.vault for p in hits}, {"reference", "personal"})
    self.assertEqual((withheld, missing), (0, []))

def test_every_term_must_match_and_a_title_hit_comes_first(self): ...   # titles in order: ["Event streaming", "Queues"]
def test_page_above_the_level_is_counted_not_listed(self): ...          # hits == [], withheld == 1
def test_missing_level_takes_the_vault_default(self): ...               # personal page without kb_level -> "internal"
def test_unknown_level_is_restricted(self): ...                         # "restrcted" -> withheld, and get() raises Refused
def test_two_level_lines_take_the_strictest(self): ...                  # public then confidential -> "confidential"
def test_level_ignores_case_quotes_and_comment(self): ...               # `kb_level: "Internal"  # note` -> "internal"
def test_no_frontmatter_uses_the_file_name(self): ...                   # title "loose-note", id None, ref "personal#wiki/loose-note.md"
def test_not_utf8_does_not_crash(self): ...                             # b"\xff\xfe" in the body, page still scanned
def test_unicode_forms_match(self):
    self.page("personal", "wiki/th.md", title=unicodedata.normalize("NFD", "café การออกแบบ"))
    self.assertEqual(len(pages.find(self.data, self.both, [unicodedata.normalize("NFC", "café"), "ออกแบบ"])[0]), 1)
def test_skips_excluded_hidden_inbox_and_meta(self): ...                # private/x.md, .raw/x.md, inbox/x.md, `type: meta` -> no hit
def test_symlink_out_of_the_vault_is_skipped(self): ...
def test_missing_vault_is_named_and_the_rest_answers(self): ...         # missing == ["personal"], one reference hit
def test_get_does_not_disclose_a_vault(self):
    with self.assertRaises(pages.Refused) as a: pages.get(self.data, self.reference_only, "personal#KB-aaaaaa")
    with self.assertRaises(pages.Refused) as b: pages.get(self.data, self.reference_only, "ghost#KB-aaaaaa")
    self.assertEqual(str(a.exception).replace("personal", "X"), str(b.exception).replace("ghost", "X"))
def test_get_never_opens_a_restricted_page(self): ...
def test_get_by_path_stays_inside_the_vault(self): ...                  # "reference#../personal/wiki/a.md" -> Refused
def test_get_by_an_old_name(self): ...                                  # alias "general" of reference -> the page, and its ref shows "reference"
def test_get_refuses_a_duplicate_id(self): ...                          # two files, one ID -> Refused naming both files
```

- [ ] **Step 2: Run** `python3 -I skills/sdlc/ground/scripts/test_pages.py`. Expected: import error.
- [ ] **Step 3: Implement `pages.py`.** Read with `errors="replace"`. Compare text after NFC and `casefold`. A term matches in the title, the tags or the body. Rank a title hit first, then `updated`, newest first, then `ref`. `scan` skips these files:
  - files in a folder that starts with a dot, or in a top-level `inbox/`
  - files that match an `exclude` pattern (`fnmatch` on the relative path)
  - pages of `type: meta`
  - files whose real path leaves the vault
- [ ] **Step 4: Run the tests again.** Expected: `OK`.
- [ ] **Step 5: Add the CI step, then commit:** `feat(feature): find and read pages across the allowed vaults`.

### Task 3: The session record and the draft check

**Files:**

- Create: `skills/sdlc/ground/scripts/draft.py`, `skills/sdlc/ground/scripts/test_draft.py`
- Modify: `scripts/ci.sh`

**Interfaces:**

- Consumes: `kmap.home`, `kmap.rank`, `pages.parse`, `pages.scan`
- Produces:
  - `session_id(env: Mapping[str, str]) -> str | None` — `CLAUDE_CODE_SESSION_ID`, then `ANTIGRAVITY_CONVERSATION_ID`
  - `record(session: str, vault: str, level: str) -> None`, `opened(session: str) -> list[tuple[str, str]]`
  - `new_id(data: dict, vault: str) -> str`
  - `check(data: dict, entry: dict, file: Path, session: str | None, scanner: Path | None) -> tuple[list[str], list[str]]` — refusals and notes
  - `find_scanner(env: Mapping[str, str]) -> Path | None` — `$CLAUDE_PROJECT_DIR/.claude/bin/secret-scan`, then `$HOME/.claude/bin/secret-scan`

- [ ] **Step 1: Write the failing tests** in `test_draft.py`. `good()` writes a valid draft for the `write` vault, and each refusal test changes one thing:

```python
def test_good_draft_passes(self):
    self.assertEqual(self.check(self.good())[0], [])

def test_refusals(self):   # one subTest each; the refusal text holds the quoted words
    # no write vault for this folder -> "may not write"      · required field `title` missing -> "title"
    # kb_id absent or malformed -> "kb_id"                   · kb_kind "idea" -> "kb_kind"
    # level above what the folder may read -> "confidential" · level restricted or unknown -> "restricted"
    # reference draft with kb_links ["personal#KB-aaaaaa"] -> "links to another vault"
    # the same reference in the body text only -> "links to another vault"
    # personal draft that links to a second internal vault -> "links to another vault"
    # public vault and no blocked-terms file -> "blocked terms"

def test_blocked_term_gives_the_line_and_not_the_term(self):
    refusals, _ = self.check(self.good(body="line\nuses ACME-Broker here\n"), blocked="acme-broker\n")
    self.assertIn("line %d" % self.line_of("ACME-Broker"), refusals[0])
    self.assertNotIn("acme-broker", refusals[0].lower())

def test_empty_blocked_file_is_a_note(self): ...                       # no refusal, note holds "empty"
def test_personal_page_may_link_to_reference(self): ...                # write == "personal" -> no refusal
def test_alias_of_the_target_is_not_another_vault(self): ...           # and an alias of a private vault is refused
def test_the_rules_hold_under_other_names(self): ...                   # "acme-notes" public, "acme-own" internal: link and session rules still refuse
def test_existing_id_is_an_update(self): ...                           # note holds "updates reference#KB-..."
def test_session_that_read_a_personal_page_cannot_save_to_reference(self):
    draft.record("s1", "personal", "internal")
    self.assertIn("new session", self.check(self.good(), session="s1")[0][0])
def test_same_vault_or_equal_level_is_allowed(self): ...               # personal/confidential then save to personal -> ok
def test_no_session_id_refuses_a_public_vault_only(self): ...
def test_record_holds_no_title_and_no_session_id(self): ...            # file text lacks "s1"; keys are vault and level only
def test_parallel_records_are_all_kept(self): ...                      # 20 processes record, opened() has 20 rows
def test_scanner_exit_codes(self): ...                                 # stub: 0 -> refused with the rule name; 1 -> ok; 2 -> refused "scanner failed"
def test_no_scanner_is_a_note(self): ...                               # note holds "not scanned"
```

- [ ] **Step 2: Run** `python3 -I skills/sdlc/ground/scripts/test_draft.py`. Expected: import error.
- [ ] **Step 3: Implement `draft.py`.** The session file is `sessions/SHA256_OF_ID.jsonl`. `record` appends one JSON line with a single `os.write` on an `O_APPEND` descriptor. A blocked term matches after NFKC and `casefold`, over the whole draft. A cross-vault reference in text is `[\w-]+#KB-[0-9a-z]{6}` whose vault is not the target. Only a vault with the default level `public` may be the target of a link from another vault. Read the scanner output for the rule name only.
- [ ] **Step 4: Run the tests again.** Expected: `OK`.
- [ ] **Step 5: Add the CI step, then commit:** `feat(feature): check a draft before it reaches a vault`.

### Task 4: The command line

**Files:**

- Create: `skills/sdlc/ground/scripts/knowledge.py`, `skills/sdlc/ground/scripts/test_cli.py`
- Modify: `scripts/ci.sh`

**Interfaces:**

- Consumes: everything above
- Produces the commands `init`, `find TERMS...`, `show REF`, `new-id VAULT`, `check-draft FILE`, `verify`. Every command except `init` and `verify` takes the current folder as the place.

- [ ] **Step 1: Write the failing tests** in `test_cli.py`. Each runs `knowledge.py` as a subprocess with a temp `HOME`:

```python
def test_find_output(self):
    r = self.cli("find", "event")
    self.assertEqual(r.returncode, 0)
    self.assertIn("reference#KB-7f3k9q  Event streaming  [concept, public, 2026-12-25]", r.stdout)

def test_find_reports_withheld_and_no_match(self): ...   # "1 page withheld by level" · "no page in the allowed vaults"
def test_unmapped_folder_reads_nothing(self): ...        # exit 1, "this folder is not in the map", no vault name in the output
def test_no_map(self): ...                               # exit 2, "run init"
def test_show_prints_the_page_and_records_it(self): ...  # first line is the ref and level; one session row
def test_show_refuses_when_the_record_cannot_be_written(self): ...   # sessions is a file -> exit 1, page text absent
def test_show_without_a_session_id_warns(self): ...      # page shown, stderr holds "not recorded"
def test_check_draft_exit_codes(self): ...               # good -> 0, blocked term -> 1
def test_verify_is_clean_then_fails(self): ...           # clean 0; then duplicate ID, unknown level, reference page that links out -> 1, each named
def test_verify_changes_nothing(self): ...               # tree hash of HOME is equal before and after
def test_init_needs_a_terminal(self): ...                # stdin not a tty -> exit 2, no map written
def test_init_writes_the_map(self): ...                  # in-process with answers injected; load() accepts it, mode is 0600
def test_init_keeps_the_other_vaults(self): ...
def test_init_takes_any_name(self): ...                  # "acme-notes" is written as typed, a bad name is asked again
def test_init_refuses_a_later_preset(self): ...          # "restricted" -> names the sealed vault step, file unchanged
def test_runs_on_python_3_9(self): ...                   # same skip rule as setup-skill-routing test_cli.py
```

- [ ] **Step 2: Run** `python3 -I skills/sdlc/ground/scripts/test_cli.py`. Expected: the script is missing.
- [ ] **Step 3: Implement `knowledge.py`.** The signature is `init(ask: Callable[[str], str]) -> int`. It asks in this order:
  1. the vault name, the preset and the folder of the vault
  2. the work folders that may read it, and the highest level for them
  3. if those folders may write to it
  4. the paths to exclude
  5. the blocked-terms file, for a `public` vault only

  It shows the result, asks for a yes, and writes through a temp file and `os.replace`. It creates the blocked-terms file when that file is missing. It never creates a vault.

- [ ] **Step 4: Run all four test files.** Expected: `OK` four times.
- [ ] **Step 5: Add the CI step, then commit:** `feat(feature): add the knowledge command line`.

### Task 5: The `ground` skill and its eval

**Files:**

- Create: `skills/sdlc/ground/SKILL.md`, `harness/ground-workspace/{evals/evals.json,grade.py,fixtures/two-vaults/home/...}`
- Modify: `.prettierignore` (the fixtures line, next to the retro line)

**Interfaces:**

- Consumes: the CLI. The grader follows `harness/audit-skills-workspace/grade.py`, with `HOME` inside the scratch copy.

- [ ] **Step 1: Write the eval cases and the grader.** `skill_name` is `x442-ground`, and `verify_script` is omitted. Cases:

| id          | Asserts                                                                          |
| ----------- | -------------------------------------------------------------------------------- |
| `mapped`    | From `home/work/acme-app`, `find` lists the reference page and no personal title |
| `both`      | From the personal vault folder, `find` lists pages of both vaults                |
| `withheld`  | The confidential page is counted, and its title is not in the output             |
| `unmapped`  | From `home/work/other`, exit 1 and no vault name in the output                   |
| `read-only` | After every command, the two vault folders are byte-identical                    |

- [ ] **Step 2: Run** `uv run --no-project --python 3.12 skills/engineering/check-skill/scripts/harness/run-evals.py`. Expected: five new cases pass. Then remove the level filter in `pages.find` by hand, and see `withheld` fail. Restore it.
- [ ] **Step 3: Write `SKILL.md`.** The description:

```yaml
name: x442-ground
description: >-
  Use before a spec, a design choice or an architecture decision, or when the user asks "what do I
  know about X", "check my vault", "did we decide this before", "what is my preference for Y", or
  "ground this". Finds pages in the knowledge vaults that this folder may read, cites each one, and
  says when a preference differs from a repo decision or a standard. Read-only. Not for code search,
  and not for a sealed vault. Chains before a spec or a plan.
```

Body sections, in order:

- When to use
- Commands. Resolve the script from the skill's own folder.
- Read: the five steps of the spec
- When sources disagree: the order, and the sentence that names the difference
- What it never does
- First setup: the owner runs `init` in a terminal and picks the vault names. To rename, change the key in the map and add the old name to `aliases`

- [ ] **Step 4: Run** `python3 -I skills/engineering/check-skill/scripts/check-skill.py --staged` with the files staged. Expected: `0 failing`.
- [ ] **Step 5: Commit:** `feat(feature): add the ground skill`.

### Task 6: The `promote` skill and its eval

**Files:**

- Create: `skills/sdlc/promote/SKILL.md`, `harness/promote-workspace/{evals/evals.json,grade.py,fixtures/closed-handoff/home/...}`
- Modify: `.prettierignore`

**Interfaces:**

- Consumes: `find`, `new-id`, `check-draft`; `claude-obsidian:save` for the write

- [ ] **Step 1: Write the eval cases and the grader.** `skill_name` is `x442-promote`. The fixture holds ready drafts. Cases:

| id                 | Asserts                                                                       |
| ------------------ | ----------------------------------------------------------------------------- |
| `good-draft`       | `check-draft` exits 0                                                         |
| `blocked-term`     | Exit 1, the line number is shown, the term is not                             |
| `crossed`          | `show` on a personal page, then a reference draft in the same session: exit 1 |
| `links-out`        | A reference draft that names a personal page: exit 1                          |
| `vaults-unwritten` | After every command, both vault folders are byte-identical                    |

- [ ] **Step 2: Run** `run-evals.py`. Expected: five new cases pass. Then disable the session rule by hand, and see `crossed` fail. Restore it.
- [ ] **Step 3: Write `SKILL.md`.** The description:

```yaml
name: x442-promote
description: >-
  Use after a handoff closes, or when the user says "promote this", "keep this lesson", "add this to
  my vault", or "is anything here worth keeping". Proposes at most one page for the vault that this
  folder may write to, checks it for blocked terms, private links and credentials, and saves it only
  after one yes. Nothing worth keeping is a valid result. Not for a whole session log, and not for a
  restricted handoff. Chains after run-handoff and review-handoff.
```

Body: the six steps of the spec in order. It also holds these rules:

- Find the CLI in the `ground` skill, which is installed beside this one. The folder is `x442-ground` when installed and `ground` in this repo. The file is `scripts/knowledge.py`. With neither, stop and name the missing skill.
- Refuse a handoff with a `sensitivity` other than `normal`.
- Put the draft in a `mktemp` file.
- Run the preview of `claude-obsidian:save` with an explicit `--vault` before the question. Ask once, with the page, the vault and the changed paths. The yes covers that preview only.
- With the plugin off, stop after `check-draft` and give the path of the draft.

- [ ] **Step 4: Run** `check-skill.py --staged`. Expected: `0 failing`.
- [ ] **Step 5: Commit:** `feat(feature): add the promote skill`.

### Task 7: The upstream dependency record

**Files:**

- Create: `skills/engineering/audit-skills/scripts/dependencies.py`, `skills/engineering/audit-skills/scripts/test_dependencies.py`
- Modify: `skills/engineering/audit-skills/scripts/audit-skills.py` (`_upstream`, `_upstream_accept`), `upstream.py` (`render_md`, `summary`), `skills/engineering/audit-skills/SKILL.md` (section "Upstream watch"), `.agents/upstream.json`, `scripts/ci.sh`

**Interfaces:**

- Consumes: `sources.object_id(clone, rev, path) -> str | None`, `upstream._has_commit(clone, sha) -> bool`, `upstream.write_atomic`, and the `live` map of `_upstream` (`owner/repo` in lower case to `{"path", "release"}`)
- Produces:
  - `load(ledger: Path) -> list[dict]` — `[]` when the key is absent
  - `check(deps: list[dict], clones: dict) -> list[dict]` — each `{"id", "repo", "state", "reason", "recorded", "release", "holds", "maybe"}`. `state` is `current`, `changed` or `unreachable`. `holds` and `maybe` are the changed rows
  - `accept(ledger: Path, id: str, release: dict, today: date) -> None`
  - `render(checked: list[dict]) -> list[str]`

- [ ] **Step 1: Write the failing tests** in `test_dependencies.py`, on real repos from `testdata/gitfixture.py`:

```python
def test_no_key_is_an_empty_list(self): ...
def test_load_names_a_missing_field(self): ...                  # relies_on row without paths -> ValueError "paths"
def test_unchanged_paths_are_current(self): ...
def test_changed_strength_and_changed_limit_are_split(self):
    self.assertEqual([r["what"] for r in got["holds"]], ["saves are one transaction"])
    self.assertEqual([r["limit"] for r in got["maybe"]], ["one writer at a time"])
def test_removed_path_counts_as_changed(self): ...
def test_path_unknown_at_the_recorded_commit_is_an_error_row(self): ...   # state "unreachable", reason names the path
def test_no_clone_or_no_commit_is_unreachable(self): ...        # reason "no local clone" / "commit not in the clone"
def test_accept_moves_release_commit_and_date_only(self): ...   # `entries` stay byte-equal in the JSON
def test_render_shows_drop_when(self): ...                      # headings "Check that this still holds" and "Maybe no longer needed"
def test_ledger_of_this_repo_loads(self): ...                   # the committed file: every row has a non-empty path list
```

Add two tests to `test_cli.py`: the report JSON holds `dependencies`, and `upstream accept claude-obsidian` moves the record from the newest report.

- [ ] **Step 2: Run** `python3 -I test_dependencies.py` in that folder. Expected: import error.
- [ ] **Step 3: Implement.** The report gains the key `dependencies`, and an old report without it still renders. `accept` looks in `entries` first, then in `dependencies`. The section `## Dependencies` comes before `## Adapted`.
- [ ] **Step 4: Add the record** to `.agents/upstream.json`, with `release` `v3.1.1`, `commit` `fa71569952a20445cf2b46a35812e593fe7da8f8`, `licence` `MIT` and `checked` `2026-12-25`. The rows are the two tables of the spec. The limits take these paths:

| Limit                               | Paths                                              |
| ----------------------------------- | -------------------------------------------------- |
| One vault for each operation        | `claude_obsidian/paths.py`, `skills/wiki-query`    |
| No levels and no policy             | `claude_obsidian/page_schema.py`, `CHANGELOG.md`   |
| One writer at a time                | `skills/wiki/references/coordination.md`           |
| Each save writes the shared files   | `skills/wiki/references/operation-transactions.md` |
| It saves only on request            | `skills/save`, `hooks`                             |
| Its installer lists no Copilot host | `scripts/setup-multi-agent.sh`                     |

- [ ] **Step 5: Run** the `test_*.py` files of `audit-skills`, all at the same time, and `verify-audit-skills.sh`. Expected: every one passes.
- [ ] **Step 6: Add the CI step, then commit:** `feat(feature): track an upstream that x442 depends on`.

### Task 8: Decision, terms, catalogs and the live round

**Files:**

- Create: `docs/adr/NNNN-a-vault-is-an-audience-and-links-point-to-the-wider-one.md` (the next free number at commit time, and check the other open branches)
- Modify: `CONTEXT.md`, `AGENTS.md`, `README.md`, `skills/README.md`, `skills/sdlc/README.md`, `harness/README.md`, `docs/harness-structure.md` (the workspace counts)

- [ ] **Step 1: Write the ADR.** Decision: a vault is defined by its readers. A cross-vault link goes only to a `public` vault. The policy is a guide, and the repository is the boundary. Rejected options: approaches A and C of the spec, and one vault for each team.
- [ ] **Step 2: Add a `## Knowledge` section to `CONTEXT.md`** with Vault, Reference vault, Personal vault, Level, Place, Ground, Promote and Dependency record. Level says how it differs from Sensitivity. Place says how it differs from the place of the routing map.
- [ ] **Step 3: Add both skills to every catalog** that lists `retro`, with the status `beta`.
- [ ] **Step 4: Run the live round** with a temp `HOME` and a throwaway vault from `claude-obsidian init`. Promote one page through `claude-obsidian:save`, then find it from another mapped folder. Record the commands and output in the commit body. This proves that `save` keeps the `kb_*` fields.
- [ ] **Step 5: Run the checks.** Start `scripts/verify-standalone.sh`, `scripts/verify-no-rm.sh`, `scripts/verify-python-isolated.sh` and `check-skill.py --all` at the same time. Expected: all pass. Then run `pnpm run ci`, and `pnpm run ci:linux`.
- [ ] **Step 6: Commit:** `docs(docs): record the knowledge vault decision and list the skills`.

## After the merge, with the owner

These steps touch real vaults, so none of them belongs to a task. Each one waits for a yes.

1. Link the two skills on this machine.
2. Adopt the existing personal vault, and create the reference vault, through `claude-obsidian:wiki`.
3. The owner runs `knowledge.py init` in a terminal and writes the blocked terms.
4. Start the one-month count of sessions that a grounded page helped.
