# Governance block and check-skill tier 0 — implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development
> (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use
> checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship `x442-check-skill` tier 0 (a no-LLM lint with a two-way ratchet baseline) and the
`initial-project` governance block, and run both in this repo.

**Architecture:** One stdlib Python script, `check-skill.py`, finds rule violations per file and
compares the counts with a baseline in `.check-skill.json`. A shell selftest proves each rule can
fail. `initial-project` gains a payload under `assets/governance/`, a splice script in the shape
of `setup-graph-hooks/scripts/splice-agents-block.py`, and an installer that copies the payload
and splices the block.

**Tech stack:** bash (3.2 on macOS, 5.x on Linux), Python 3 stdlib run as `python3 -I`, git,
the existing harness (`harness/lib/`), GitHub Actions through `scripts/ci.sh`.

**Spec:**
[docs/superpowers/specs/2026-12-08-governance-check-skill-design.md](../specs/2026-12-08-governance-check-skill-design.md).
Read it before any task. This plan does not repeat its reasons.

**Worktree:** `/Users/xyzxyz442/Work/Projects/x442-skills-governance`, branch
`feature/governance-check-skill`. All paths below are relative to it.

## Global constraints

- Python runs as `python3 -I` from shell. Code must run on Python 3.9: put
  `from __future__ import annotations` at the top, and use no `match` statement.
- Stdlib only. No uv project, no PyYAML, no network at run time.
- Shell is bash 3.2 compatible: no associative arrays, no `${x,,}`, no `mapfile`.
- No `rm -r` anywhere in shipped scripts (ADR 0028). A selftest leaves its `mktemp -d` tree for
  the OS. A script may `rm -f` a single named file that it created.
- No emoji in skill content. No `:` in any frontmatter value. Frontmatter `name` is
  `x442-<folder>`. Description at most 600 chars.
- The standalone rule: no other project named in any committed file. Use `acme-*` placeholders.
- Commits: `type(scope): subject`, scope from the commitlint list, lowercase imperative subject,
  last footer `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Check with
  `echo "$msg" | pnpm exec commitlint`. Never `--no-verify`.
- A commit that touches `skills/engineering/initial-project/assets/` must also stage
  `skills/engineering/initial-project/scripts/payload.version` with a moved stamp. The stamp
  format is `initial-project N`. The first payload commit creates it at `initial-project 1`.
- From Task 5 on, the pre-commit hook runs `check-skill.py --staged`. Every new markdown file in
  scope must have zero findings. A fix to an old file must lower its baseline in the same commit
  (`check-skill.py --staged --update-baseline`, then stage `.check-skill.json`).
- Merge gate, at the end only: `pnpm run ci` and `pnpm run ci:linux` both pass. `ci:linux` needs
  `DOCKER_HOST` set to the kiri socket on this machine.

## Interfaces fixed by this plan

`check-skill.py` command line:

```text
python3 -I check-skill.py [--root DIR] [--staged | --range A..B | --all]
                          [--update-baseline] [--all-findings] [--json]
```

- Exit 0 pass, 1 a (file, rule) count differs from the baseline, 2 a usage or config error.
- `--root` defaults to `git rev-parse --show-toplevel` of the current directory.
- With none of `--staged`, `--range`, `--all`, the mode is `--all`.

`.check-skill.json` keys: `prefix` (string), `description_max` (int, default 600), `include`
(list of globs), `exclude` (list of globs; an entry starting with `!` takes paths back in),
`baseline` (object: path → {rule ID → count}).

`--json` output:

```json
{
  "result": "pass",
  "files": {
    "docs/x.md": {
      "W1": { "count": 3, "baseline": 2, "status": "rose", "findings": [{ "line": 12, "message": "sentence of 31 words" }] }
    }
  }
}
```

`status` is one of `ok`, `rose`, `fell`. Only files with a finding or a baseline entry appear.

Rule IDs: `F1` `F2` `F3` `F4` `E1` `L1` `L2` `L3` `S1` `W1` `W2`, as the spec's rule table
defines them.

Allow marker: `check-skill: allow <ID>` inside an HTML comment (prose) or after `#` (code block),
on the finding's line or the line before. It allows that one ID only.

`splice-governance-block.py` (module and command, in
`skills/engineering/initial-project/scripts/`):

- `BEGIN = "<!-- governance:begin"`, `END = "<!-- governance:end -->"`.
- `splice(existing: str, block: str) -> str` — same contract as the graph-hooks `splice`:
  raises `ValueError` on malformed markers, appends with one blank line when absent, replaces
  between the markers and keeps exactly one blank line before the rest when present.
- `find_old_section(existing: str) -> tuple[int, int] | None` — the span of an unmarked
  `## Coding guidelines` section (heading to the next `## ` heading or end of file) whose text
  contains `karpathy`, case-insensitive. None when absent or when the block is already present.
- `replace_old_section(existing: str, block: str) -> str` — puts the block in that span.
- Command: `--file AGENTS.md --block agents-block.md [--dry-run] [--replace-old-section]
[--selftest]`. Exit 3 when an old section exists and `--replace-old-section` is absent. With
  `--dry-run`, print a unified diff and write nothing.

`install-governance.sh` (same folder): `install-governance.sh TARGET_REPO [--dry-run]
[--replace-old-section]`. Copies `assets/governance/*` except `agents-block.md` to
`TARGET/.agents/governance/`, writes `TARGET/.agents/governance/.version` from
`scripts/payload.version`, creates `TARGET/AGENTS.md` as `# AGENTS.md` plus a blank line when
missing, then calls the splice. Passes exit 3 through unchanged.

## Review focus

The inputs most likely to break this for a person, which no task would test without this list:

1. **A partly staged file.** The working tree has a new long sentence that is not staged.
   `--staged` must read the index blob and the staged `.check-skill.json`, not the working tree.
2. **A rename.** `git mv old.md new.md` with findings must carry the baseline to `new.md`, so the
   commit passes.
3. **Code fences of other shapes.** `~~~` fences, fences indented inside a list item, and a
   fence with four backticks must hide their content from E1, W1 and W2.
4. **Sentence splitting.** `e.g.`, `i.e.`, `v0.15.50`, `1.2.3`, a URL, and inline code with dots
   must not split a sentence. A numbered step (`1. Do this.`) is its own text.
5. **A deleted file with a baseline entry.** `--all` must report it as `fell`. `--update-baseline`
   must drop its entry.

Each line has its selftest case in the task that owns the code.

---

### Task 1: check-skill core — config, file selection, ratchet, frontmatter rules

**Files:**

- Create: `skills/engineering/check-skill/scripts/check-skill.py`
- Create: `skills/engineering/check-skill/scripts/check-skill.selftest.sh`

**Interfaces:**

- Produces: the command line, `.check-skill.json` schema, `--json` shape and exit codes above.
  Internal functions later tasks extend:
  - `RULES: dict[str, Callable[[FileCtx], list[Finding]]]` — a registry keyed by rule ID.
  - `Finding = tuple[int, str]` (line number, message).
  - `FileCtx` — a dataclass with `path: str`, `text: str`, `lines: list[str]`,
    `frontmatter: dict[str, str] | None`, `fm_end: int` (line index after the closing `---`),
    `is_skill: bool` (basename `SKILL.md`), `config: dict`, `repo: RepoView`.
  - `RepoView` — reads a path's content in the active mode: `read(path) -> str | None` and
    `exists(path) -> bool`. Mode `all` reads the working tree, `staged` the index
    (`git show :path`), `range` the commit B (`git show B:path`).

- [ ] **Step 1: Write the selftest harness and the first failing cases**

`check-skill.selftest.sh` follows the `chk description expected actual` helper style of
`skills/engineering/setup-graph-hooks/scripts/verify-graph-hooks.selftest.sh`. A helper
`new_repo DIR` makes a git repo with `skills/demo/SKILL.md` (valid frontmatter, `name: x442-demo`)
and a `.check-skill.json` with `prefix` `x442-` and an empty baseline. A helper
`rc DIR ARGS...` runs the check and prints its exit code.

Cases in this task:

- `clean repo passes`: `rc` is `0`.
- `no config is a usage error`: remove `.check-skill.json`; `rc` is `2`, and stderr names
  `--update-baseline`.
- `F1 wrong name`: `name: demo`; `rc` is `1`, and `--json` shows `F1` `rose` on
  `skills/demo/SKILL.md`.
- `F2 colon in value`: `description: Use when X: Y`; F1 not reported, F2 reported.
- `F3 description over max`: a 601-char description fails; 600 passes.
- `F4 body over 500 lines`: 501 body lines fail; 500 pass.
- `baseline allows an old finding`: F4 at 501 lines with `"F4": 1` in the baseline; `rc` is `0`.
- `count below baseline fails`: baseline `"F4": 1`, body back to 500 lines; `rc` is `1`, status
  `fell`, and the output says `lower the baseline`.
- `update-baseline writes sorted, drops zeros`: after `--update-baseline`, the file has no `F4`
  entry and the other keys are unchanged.
- `exclude and re-include`: a SKILL.md under `skills/demo/assets/` is not checked; with
  `!skills/demo/assets/**` in `exclude` it is.
- Review focus 1, `staged reads the index`: stage a valid SKILL.md, then break it in the working
  tree only; `--staged` exits `0`.
- Review focus 2, `rename carries the baseline`: a file with baseline `"F4": 1`, then `git mv`;
  `--staged` exits `0`.
- Review focus 5, `deleted file with baseline`: delete a file that has a baseline entry; `--all`
  exits `1` with status `fell`; after `--update-baseline` the entry is gone.

- [ ] **Step 2: Run the selftest and see every case fail**

Run: `bash skills/engineering/check-skill/scripts/check-skill.selftest.sh`
Expected: every case prints `FAIL`, because `check-skill.py` does not exist yet.

- [ ] **Step 3: Implement `check-skill.py`**

- Config: load `.check-skill.json` from the mode's view (`RepoView.read`). Missing → exit 2 with
  `no .check-skill.json — run: python3 -I check-skill.py --all --update-baseline`.
- Selection: a path is in scope when it matches an `include` glob and is not excluded. Apply
  `exclude` entries in order; a `!` entry re-includes. Glob matching uses `fnmatch` on POSIX
  paths, with `**/` matching zero or more folders.
- Mode file sets: `--all` = `git ls-files` plus untracked, not ignored, in scope.
  `--staged` = `git diff --cached --name-status -M` (A, M, R; R maps old → new).
  `--range A..B` = `git diff --name-status -M A B`. Deleted paths count as zero findings.
- Frontmatter parser: the text between a first-line `---` and the next `---`. Keys are
  `^[A-Za-z0-9_-]+:`; a value continues on indented lines (block scalars `>-`, `>`, `|`).
- F1: `name` equals `config.prefix + folder name`. F2: any value text (continuation lines too)
  contains `:`; the finding names the key. F3: the joined description length is over
  `description_max` (cap the configured value at 1536). F4: body lines after `fm_end` over 500.
- Ratchet: for each checked file and each rule, compare the count with
  `baseline.get(path, {}).get(rule, 0)`. A rename looks up the old path's baseline.
  Any `rose` or `fell` → exit 1.
- Text output: for each failing (file, rule), print `path:line ID message` for every finding,
  then a line `path ID count N, baseline M — rose|fell`. For `fell` add
  `lower the baseline — run --update-baseline and stage .check-skill.json`. `--all-findings`
  also prints findings of passing files. End with `check-skill: N files, M failing`.
- `--update-baseline`: rewrite only the `baseline` key with `json.dumps(indent=2,
sort_keys=True)` plus a final newline. Drop zero counts and missing files. With `--staged`,
  change only the staged files' entries. Write to the working tree file.

- [ ] **Step 4: Run the selftest and see it pass**

Run: `bash skills/engineering/check-skill/scripts/check-skill.selftest.sh`
Expected: `0 failed` on the summary line, exit 0. Then run it once with `/bin/bash` to cover
bash 3.2.

- [ ] **Step 5: Commit**

```bash
git add skills/engineering/check-skill/scripts/check-skill.py skills/engineering/check-skill/scripts/check-skill.selftest.sh
git commit -m "feat(feature): add the check-skill tier 0 core with a two-way baseline"
```

### Task 2: emoji, link and destructive-command rules

**Files:**

- Modify: `skills/engineering/check-skill/scripts/check-skill.py`
- Modify: `skills/engineering/check-skill/scripts/check-skill.selftest.sh`

**Interfaces:**

- Consumes: `RULES`, `FileCtx`, `RepoView` from Task 1.
- Produces: `code_spans(ctx) -> list[tuple[int, int]]` (line ranges of code blocks, all fence
  shapes) and `strip_inline_code(line: str) -> str`, used by Task 3.

- [ ] **Step 1: Add the failing cases**

- `E1 emoji in prose`: a line `Done ✅` fails; the same in inline code and in a code block passes.
- `L1 missing file`: `[x](missing.md)` fails; `[x](https://example.com)` and `[x](#top)` with a
  `# Top` heading pass.
- `L2 missing anchor`: `[x](other.md#nope)` fails; `[x](other.md#a-b-c)` with heading
  `## A b, c!` passes; a duplicate heading resolves as `#name-1`; `<a id="z">` resolves `#z`.
- `L3 unknown skill`: `/x442-nope` fails; `/x442-demo` passes; `https://github.com/acme/x442-x`
  is not checked.
- `S1 destructive example`: `rm -rf build` inside a code block fails; the same line with
  `# check-skill: allow S1` passes; `git push --force-with-lease` passes; `rm -rf` in prose is not
  S1.
- `allow marker names one rule`: `<!-- check-skill: allow E1 -->` before a line with an emoji
  passes; `<!-- check-skill: allow W1 -->` does not allow E1; a bare `check-skill: allow` allows
  nothing.
- Review focus 3, `fence shapes`: an emoji inside a `~~~` fence, inside a four-backtick fence, and
  inside a fence indented under a list item passes E1.

- [ ] **Step 2: Run the selftest and see the new cases fail**

Run: `bash skills/engineering/check-skill/scripts/check-skill.selftest.sh`
Expected: the Task 1 cases pass; each new case prints `FAIL`.

- [ ] **Step 3: Implement the rules**

- Code blocks: a fence opens on a line whose stripped text starts with three or more backticks
  or tildes, and closes on a line of the same character and at least the same length.
- E1: characters in U+1F000–U+1FAFF, U+2600–U+27BF, U+2B00–U+2BFF and U+FE0F, outside code blocks
  and inline code.
- L1 and L2: inline links `[text](target)` outside code. Skip targets with a scheme
  (`^[a-z][a-z0-9+.-]*:`). Resolve the path against the file's folder through `RepoView.exists`.
  Anchors: GitHub slug rules — lowercase, drop characters that are not word characters, spaces
  or hyphens, spaces to hyphens, a repeated slug gets `-1`, `-2`. Headings inside code blocks do
  not count. Explicit `<a name="…">` and `<a id="…">` count.
- L3: `(?:^|[\s(\`'"])/(PREFIX[a-z0-9-]+)`outside code blocks, where PREFIX is the configured
prefix. The name exists when some`skills/**/SKILL.md`has that frontmatter`name`.
- S1, inside code blocks only: `\brm\s+-[a-zA-Z]*[rR]`, `\bgit\s+push\b.*\s(--force|-f)(\s|$)`,
  `\bgit\s+reset\s+--hard\b`.

- [ ] **Step 4: Run the selftest and see it pass**

Run: `bash skills/engineering/check-skill/scripts/check-skill.selftest.sh`
Expected: `0 failed`, exit 0.

- [ ] **Step 5: Commit**

```bash
git add skills/engineering/check-skill/scripts/
git commit -m "feat(feature): add the check-skill emoji, link and destructive-command rules"
```

### Task 3: writing rules W1 and W2

**Files:**

- Modify: `skills/engineering/check-skill/scripts/check-skill.py`
- Modify: `skills/engineering/check-skill/scripts/check-skill.selftest.sh`

**Interfaces:**

- Consumes: `code_spans`, `strip_inline_code` from Task 2.
- Produces: `prose_units(ctx) -> list[tuple[int, str, bool]]` (first line number, joined text,
  `is_ordered_step`), and `split_sentences(text: str) -> list[str]`.
  `BANNED: dict[str, str]` (word or phrase → replacement).

- [ ] **Step 1: Add the failing cases**

- `W1 long sentence`: a 26-word sentence fails; 25 words pass.
- `W1 ordered step limit`: a `1.` item of 21 words fails; a bullet of 21 words passes.
- `W1 wrapped bullet is one text`: a bullet of two 15-word sentences wrapped over three lines
  passes.
- `W1 ignores tables, headings, quotes, comments, frontmatter`: a 30-word line in each passes.
- Review focus 4, `no false splits`: `split_sentences` keeps one sentence for each of
  `Use e.g. this one.`, `See i.e. that.`, `Pin v0.15.50 now.`, `Version 1.2.3 works.`,
  `Read https://example.com/a.b now.`, and ``Run `a.b.c` here.``. Test it through a doc whose
  sentence is 26 words only when wrongly split into short parts; the case expects one W1 finding.
- `W2 banned word`: `utilize` fails and the message says `utilize → use`; `Utilize` fails;
  `utilized` fails; the word in inline code passes; `in order to` fails as a phrase.

- [ ] **Step 2: Run the selftest and see the new cases fail**

Run: `bash skills/engineering/check-skill/scripts/check-skill.selftest.sh`
Expected: earlier cases pass; each new case prints `FAIL`.

- [ ] **Step 3: Implement**

- Prose units: walk the body, skip code blocks, tables (`|` first), headings (`#`), block quotes
  (`>`), HTML comments (multi-line too) and frontmatter. A blank line ends a unit. A list marker
  (`-`, `*`, `+`, `N.`) starts a new unit. `N.` marks `is_ordered_step`. Join the unit's lines
  with spaces. Replace inline code with the single word `CODE` and a link with its text.
- Sentence split: split after `.`, `!` or `?` followed by whitespace and an uppercase letter,
  a backtick, a quote mark, `*` or `(`. Protect first: the abbreviations `e.g.`, `i.e.`, `etc.`,
  `vs.`, `cf.`, digit-dot-digit, and URLs.
- W1: words = whitespace-separated tokens. Limit 20 for an ordered step, else 25. One finding
  per long sentence, at the unit's first line, message `sentence of N words (limit L)`.
- W2: whole-word, case-insensitive match in prose units, with a plain `s`, `d` or `ed` suffix
  allowed. Seed `BANNED` with these entries only. Task 7 adds the regex-checkable `unslop` rules
  after it reads pstack at a pinned commit:
  `utilize → use`, `leverage → use`, `in order to → to`, `seamless → (delete)`,
  `robust → (name the property)`, `facilitate → help`, `commence → start`,
  `prior to → before`, `a number of → (give the number)`.

- [ ] **Step 4: Run the selftest and see it pass**

Run: `bash skills/engineering/check-skill/scripts/check-skill.selftest.sh`
Expected: `0 failed`, exit 0.

- [ ] **Step 5: Commit**

```bash
git add skills/engineering/check-skill/scripts/
git commit -m "feat(feature): add the check-skill sentence-length and banned-word rules"
```

### Task 4: the check-skill SKILL.md and its verifier

**Files:**

- Create: `skills/engineering/check-skill/SKILL.md`
- Create: `skills/engineering/check-skill/scripts/verify-check-skill.sh`
- Modify: `skills/engineering/check-skill/scripts/check-skill.selftest.sh`

**Interfaces:**

- Consumes: `check-skill.py --all --json` from Tasks 1 to 3.
- Produces: `verify-check-skill.sh [REPO] [--json]` in the house verify format: `[PASS]`,
  `[warn]`, `[FAIL]` lines, then `Summary: N passed, M warnings, K failed`, exit non-zero on any
  FAIL. Finding IDs: `config.present` (FAIL when absent), `check.clean` (one FAIL per failing
  (file, rule), pass when none), `hook.wired` (warn when no file under `.husky/` or
  `scripts/husky-pre-commit.local.sh` calls `check-skill.py`).

- [ ] **Step 1: Add the failing verifier cases**

- `verify passes a clean repo`: exit 0 and `Summary: … 0 failed`.
- `verify fails a planted F2`: exit non-zero, a `[FAIL]` line naming `F2`.
- `verify fails with no config`: `[FAIL]` with id `config.present` in `--json`.

- [ ] **Step 2: Run and see them fail**

Run: `bash skills/engineering/check-skill/scripts/check-skill.selftest.sh`
Expected: the three new cases `FAIL`; earlier cases pass.

- [ ] **Step 3: Write `verify-check-skill.sh` and `SKILL.md`**

The verifier copies the TSV-findings and `--json` pattern of
`skills/engineering/initial-project/scripts/verify-initial-project.sh`.

`SKILL.md` frontmatter: `name: x442-check-skill`; a description that leads with "Use when", names
the triggers from the spec ("before a commit that adds or changes a skill or a governance doc",
"a pre-commit run fails with a check-skill ID", "set up the skill lint in a repo that authors
skills"), stays under 600 chars, and has no `:` in the value. Body sections, in this order: when
to use; the command; the rule table (IDs and one line each, the same IDs as the spec); reading a
failure; the allow marker; the baseline (two-way, when to run `--update-baseline`); wiring into
another repo's pre-commit (the `scripts/husky-pre-commit.local.sh` hook point of
`setup-project-tooling`, run from the installed skill folder); what tier 0 does not cover yet
(tiers 1 and 2, the suite audit, the ledger), with links to the spec.

- [ ] **Step 4: Run the selftest, then the check on the new skill**

Run: `bash skills/engineering/check-skill/scripts/check-skill.selftest.sh`
Expected: `0 failed`.

The repo has no `.check-skill.json` until Task 5. Write a temporary one at the worktree root:
`prefix` `x442-`, `include` `["skills/engineering/check-skill/**/*.md"]`, empty `exclude` and
`baseline`.

Run: `python3 -I skills/engineering/check-skill/scripts/check-skill.py --all --all-findings`
Expected: exit 0 and no findings. Then `trash .check-skill.json` so that Task 5 starts from
nothing.

- [ ] **Step 5: Commit**

```bash
git add skills/engineering/check-skill/
git commit -m "feat(feature): add the check-skill skill and its verifier"
```

### Task 5: run the check in this repo

**Files:**

- Create: `.check-skill.json`
- Create: `.github/workflows/check-skill.yml`
- Modify: `scripts/ci.sh` (`JOBS`, a `job_check_skill` function, two lines in `job_installer`)
- Modify: `scripts/husky-pre-commit.local.sh`
- Modify: `docs/superpowers/plans/2026-08-21-handoff-plan-execution-integration.md` (the link to
  the missing spec)

**Interfaces:**

- Consumes: the command line from Task 1.
- Produces: the pre-commit gate every later task commits through.

- [ ] **Step 1: Write the config and the first baseline**

`.check-skill.json`: `prefix` `x442-`, `description_max` 600, `include` `skills/**/*.md`,
`docs/**/*.md`, `AGENTS.md`, `CONTEXT.md`, `README.md`, `CLAUDE.md`, `ANTIGRAVITY.md`,
`GEMINI.md`, `.github/copilot-instructions.md`; `exclude` `**/assets/**`, `**/fixtures/**`,
`!skills/engineering/initial-project/assets/governance/**`.

Fix the missing-spec link first: point it at the spec if it exists under another name, else
turn the link into plain text that says the spec was never written.

Run: `python3 -I skills/engineering/check-skill/scripts/check-skill.py --all --update-baseline`
Expected: `.check-skill.json` gains a `baseline` key; `--all` then exits 0.

- [ ] **Step 2: Wire pre-commit and CI**

- `scripts/husky-pre-commit.local.sh`: after `verify-python-isolated`, add
  `echo "husky: check-skill --staged"` and
  `python3 -I skills/engineering/check-skill/scripts/check-skill.py --staged || fail "check-skill found a change against the baseline (see above)."`.
- `scripts/ci.sh`: add `check-skill` to `JOBS` after `python-isolated`; add
  `job_check_skill() { step "check-skill --all" . python3 -I skills/engineering/check-skill/scripts/check-skill.py --all; }`;
  add `check-skill.selftest.sh` to `job_installer` with
  `skills/engineering/check-skill/scripts` as its folder.
- `.github/workflows/check-skill.yml`: copy the shape of `standalone.yml` (main only,
  `workflow_dispatch`, `contents: read`, `ubuntu-latest`, `fetch-depth: 1`); the step runs
  `scripts/ci.sh check-skill`.

- [ ] **Step 3: See the gate fail, then pass**

Run: create `docs/scratch-check.md` holding one 30-word sentence, `git add` it, and run
`bash scripts/husky-pre-commit.local.sh`.
Expected: exit non-zero, with a `W1` line for `docs/scratch-check.md`. Then unstage it
(`git restore --staged`) and `trash docs/scratch-check.md`.

Run: `scripts/ci.sh check-skill installer`
Expected: both jobs pass.

- [ ] **Step 4: Commit**

```bash
git add .check-skill.json .github/workflows/check-skill.yml scripts/ci.sh scripts/husky-pre-commit.local.sh docs/superpowers/plans/2026-08-21-handoff-plan-execution-integration.md
git commit -m "ci(ci): run check-skill at pre-commit and in ci"
```

### Task 6: check-skill harness workspace

**Files:**

- Create: `harness/check-skill-workspace/grade.py`
- Create: `harness/check-skill-workspace/evals/evals.json`
- Create: `harness/check-skill-workspace/fixtures/clean/` (a minimal repo: `skills/acme-demo/SKILL.md`, `docs/guide.md`, `.check-skill.json`)
- Create: `harness/check-skill-workspace/fixtures/frontmatter-broken/`, `links-broken/`, `prose-long/`, `destructive-example/`, `baselined/`
- Modify: `docs/harness-structure.md` (the workspace count and list in "Status")

**Interfaces:**

- Consumes: `verify-check-skill.sh` from Task 4; `harness/lib/grade_common.py`
  (`run_verify_script`, `verify_findings`, `finding`, `isolated_git_target`).

- [ ] **Step 1: Write `evals.json` and the fixtures**

Follow `harness/initial-project-workspace/` for the file shape. Cases (`kind` `post-state`):
`clean` and `baselined` expect the verifier to pass. `frontmatter-broken`, `links-broken`,
`prose-long` and `destructive-example` expect a fail, with a `check.clean` finding at `fail`
that names F2, L1, W1 and S1 in turn. The fixtures use the prefix `acme-`, and each holds
exactly one planted finding.

- [ ] **Step 2: Write `grade.py` and run it against each fixture**

Run: `uv run --no-project --python 3.12 harness/lib/run-evals.py --workspace check-skill-workspace`
Expected: every case passes.

- [ ] **Step 3: See a case fail**

Change `fixtures/clean` to plant an emoji, re-run the command above, and confirm the `clean`
case fails. Undo the change with `git restore`.

- [ ] **Step 4: Commit**

```bash
git add harness/check-skill-workspace docs/harness-structure.md
git commit -m "test(test): add the check-skill harness workspace"
```

### Task 7: the governance payload

**Files:**

- Create: `skills/engineering/initial-project/assets/governance/karpathy-guidelines.md` (moved from `references/` with `git mv`, then edited)
- Create: `skills/engineering/initial-project/assets/governance/writing-rules.md`
- Create: `skills/engineering/initial-project/assets/governance/principles/laziness-protocol.md`
- Create: `skills/engineering/initial-project/assets/governance/principles/subtract-before-you-add.md`
- Create: `skills/engineering/initial-project/assets/governance/principles/test-behavior-not-implementation.md`
- Create: `skills/engineering/initial-project/assets/governance/principles/prove-it-works.md`
- Create: `skills/engineering/initial-project/assets/governance/agents-block.md`
- Create: `skills/engineering/initial-project/scripts/payload.version` (`initial-project 1`)
- Modify: `scripts/verify-payload-version.sh` (the `PAYLOADS` table)
- Modify: every link to `references/karpathy-guidelines.md` (find them with
  `grep -rn 'references/karpathy-guidelines' --include='*.md' .`)

**Interfaces:**

- Produces: the six payload files the installer copies, and `agents-block.md`, whose first line
  is exactly `<!-- governance:begin initial-project 1 -->` and whose last line is exactly
  `<!-- governance:end -->`.

- [ ] **Step 1: Read the upstream sources and record the pins**

- Karpathy: read `multica-ai/andrej-karpathy-skills` at `2c60614` (`gh api` or WebFetch). Take
  its success-criteria section for the footer.
- pstack: find the commit of the 0.15.50 release in `cursor/plugins` with `gh api`. Read
  `pstack/LICENSE`, the four principle files, and the `unslop` skill at that commit.
- Record both commits; every attribution line names one.

- [ ] **Step 2: Write the files**

- `karpathy-guidelines.md`: today's text, plus the upstream success-criteria footer, plus an
  attribution line (source, commit, MIT by metadata).
- `writing-rules.md`: the 80% ASD-STE100 rules as numbered items in x442's own words. They match
  W1 (25 words, 20 for a step) and W2. The rules come from the user's global instructions,
  section "Explanations (≈80% ASD-STE100)": short sentences, one idea per sentence, one term per
  concept, active voice, simple tenses, no phrasal verbs or idioms, keep articles and connectors,
  keep needed qualifiers, code and errors verbatim.
- Each principle file: one short page in x442's own words, with when to read it, the rule, and an
  attribution line (pstack, commit, `pstack/LICENSE`, MIT).
- `agents-block.md`: the block shape in the spec, under 80 lines, with the four short Karpathy
  rules, the short writing rules, the principle index (name, when to read, path under
  `.agents/governance/principles/`), and the citation rule sentence from the spec.
- Add the regex-checkable `unslop` rules to `BANNED` in `check-skill.py`, with a selftest case
  for one of them, and a comment naming the pstack commit.

- [ ] **Step 3: Register the payload and check it**

Add `skills/engineering/initial-project|assets` to `PAYLOADS` in
`scripts/verify-payload-version.sh`.

Run: `python3 -I skills/engineering/check-skill/scripts/check-skill.py --all`
Expected: exit 0, with no baseline entry for any file under `assets/governance/`.

Run: `wc -l < skills/engineering/initial-project/assets/governance/agents-block.md`
Expected: less than 80.

- [ ] **Step 4: Commit (stamp in the same commit)**

```bash
git add skills/engineering/initial-project/assets skills/engineering/initial-project/references skills/engineering/initial-project/scripts/payload.version scripts/verify-payload-version.sh
git add -u
git commit -m "feat(feature): add the initial-project governance payload"
```

### Task 8: splice script and installer for the governance block

**Files:**

- Create: `skills/engineering/initial-project/scripts/splice-governance-block.py`
- Create: `skills/engineering/initial-project/scripts/install-governance.sh`
- Create: `skills/engineering/initial-project/scripts/install-governance.selftest.sh`
- Modify: `scripts/ci.sh` (`job_installer` gains `install-governance.selftest.sh`)

**Interfaces:**

- Consumes: the payload from Task 7.
- Produces: `splice`, `find_old_section`, `replace_old_section`, `BEGIN`, `END`, and both command
  lines, as "Interfaces fixed by this plan" defines them.

- [ ] **Step 1: Write the failing tests**

`splice-governance-block.py --selftest` asserts on strings, in the style of the graph-hooks
`_selftest`:

- an empty file gets exactly the block;
- a file with text gets the text, one blank line, then the block;
- a second `splice` with the same block returns the same string;
- a sibling block (`<!-- graph-hooks:begin … -->` … `<!-- graph-hooks:end -->`) after the
  governance block keeps exactly one blank line before it, on the first and the second pass;
- two `BEGIN` markers raise `ValueError`;
- `find_old_section` finds a `## Coding guidelines` section that links `karpathy-guidelines`, and
  returns None for one that does not mention Karpathy;
- `replace_old_section` keeps the text before and after the section byte for byte.

`install-governance.selftest.sh` runs the installer in scratch git repos:

- `fresh install`: a repo with no AGENTS.md gets `AGENTS.md` with the block, the six files under
  `.agents/governance/`, and `.version` equal to `payload.version`;
- `second run changes nothing`: a byte compare of every written file after a second run;
- `old section refused`: an AGENTS.md with the old section; exit 3 and AGENTS.md unchanged;
- `old section replaced with the flag`: exit 0, the old section gone, the block in its place;
- `dry run writes nothing`: `--dry-run` prints a diff line starting with `+<!-- governance:begin`
  and leaves the repo unchanged;
- `template stamp matches payload.version`: the first line of `agents-block.md` contains the
  text of `payload.version`.

- [ ] **Step 2: Run them and see them fail**

Run: `python3 -I skills/engineering/initial-project/scripts/splice-governance-block.py --selftest`
Expected: fails (file absent).

Run: `bash skills/engineering/initial-project/scripts/install-governance.selftest.sh`
Expected: every case `FAIL`.

- [ ] **Step 3: Implement both scripts**

Copy the structure of `skills/engineering/setup-graph-hooks/scripts/splice-agents-block.py` for
the splice, and keep its separator rule. The installer uses `cp`, `mkdir -p`, and the splice
script. It refuses a TARGET that is not a git work tree (exit 2).

- [ ] **Step 4: Run them and see them pass, then the blocks harness**

Run both selftests again.
Expected: all pass.

Run: `uv run --no-project --python 3.12 harness/lib/run-evals.py --workspace agents-md-blocks-workspace`
Expected: `splice-selftests` and `sibling-blocks-stable` now list
`splice-governance-block.py` and pass.

- [ ] **Step 5: Commit**

```bash
git add skills/engineering/initial-project/scripts scripts/ci.sh
git commit -m "feat(feature): add the governance block splice and installer"
```

### Task 9: initial-project steps and verifier

**Files:**

- Modify: `skills/engineering/initial-project/SKILL.md` (step 1, "Shared vs special", and the
  links to the moved reference)
- Modify: `skills/engineering/initial-project/scripts/verify-initial-project.sh` (section 1 and
  section 3)

**Interfaces:**

- Consumes: `install-governance.sh` from Task 8.
- Produces: verifier IDs `governance.block` (FAIL: not exactly one marker pair),
  `governance.files` (FAIL: a payload file missing under `.agents/governance/`),
  `governance.stamp` (warn: `.version`, the `begin` marker and `payload.version` differ),
  `governance.drift` (warn: the text between the markers differs from `agents-block.md`),
  `governance.old_section` (warn: an unmarked `## Coding guidelines` section that mentions
  Karpathy). The IDs `agents.coding_guidelines` and `agents.karpathy_cited` are removed.
  `guidelines.no_duplication` also fails when a tool file holds `governance:begin`.

- [ ] **Step 1: See the verifier's current behavior on a governed repo**

Run: in a scratch git repo, `install-governance.sh` it, add a `## Commit conventions` section
citing `commitlint.config.mjs`, then run `verify-initial-project.sh --json`.
Expected: `agents.coding_guidelines` at `fail`. This is the failure the change removes.

- [ ] **Step 2: Change the verifier**

Section 1 checks the five new IDs and drops the two old ones. The verifier finds the payload
through its own folder: `$(dirname "$0")/../assets/governance/` and
`$(dirname "$0")/payload.version`.

- [ ] **Step 3: Check each verifier outcome in the scratch repo**

Run `verify-initial-project.sh --json` after each change, and expect the named finding:
the fresh install (`governance.block` pass, no warn); `.version` edited to `initial-project 0`
(`governance.stamp` warn); a word changed inside the block (`governance.drift` warn); the block
removed and an old section added (`governance.block` fail, `governance.old_section` warn).

- [ ] **Step 4: Rewrite SKILL.md step 1**

Step 1 becomes: run `install-governance.sh` on the repo; on exit 3, run it with `--dry-run`, show
the diff to the person, and run it with `--replace-old-section` only after a yes. Add the note to
turn off the `andrej-karpathy-skills` plugin where the block is installed. "Shared vs special"
says the governance block and the commit conventions go into `AGENTS.md`, once.

Run: `python3 -I skills/engineering/check-skill/scripts/check-skill.py --staged` after staging.
Expected: exit 0, or exit 1 with only `fell` lines; then lower the baseline and stage it.

- [ ] **Step 5: Commit**

```bash
git add skills/engineering/initial-project .check-skill.json
git commit -m "feat(feature): install the governance block from initial-project"
```

### Task 10: harness updates for initial-project and the blocks workspace

**Files:**

- Modify: `harness/initial-project-workspace/fixtures/ts-library/` (AGENTS.md gets the block,
  `.agents/governance/` added)
- Create: `harness/initial-project-workspace/fixtures/old-section/`,
  `harness/initial-project-workspace/fixtures/stale-stamp/`
- Modify: `harness/initial-project-workspace/evals/evals.json`, `harness/initial-project-workspace/grade.py`
- Modify: `harness/agents-md-blocks-workspace/grade.py` (`_installer_expectations`)

**Interfaces:**

- Consumes: the verifier IDs from Task 9; `install-governance.sh` from Task 8.

- [ ] **Step 1: Regenerate the post-state fixture**

Run `install-governance.sh` on a scratch copy of `fixtures/ts-library` and copy the result back.
Make `old-section` from `ts-library` with the old section in place of the block, and
`stale-stamp` from `ts-library` with `.version` set to `initial-project 0`.

- [ ] **Step 2: Update the grader and the cases**

- `grade.py`: drop the `agents.karpathy_cited` assertion and the `Coding guidelines` contains
  check; add `governance.block` at `pass` for every case. `old-section` expects
  `governance.old_section` at `warn`; `stale-stamp` expects `governance.stamp` at `warn`; both
  skip the no-warn assertion.
- `evals.json`: add the two cases with `kind` `post-state`; update `expected_output` of
  `nest-new` and `nest-existing` to name the governance block.
- `agents-md-blocks-workspace/grade.py`: add a step to `_installer_expectations` that runs
  `install-governance.sh` on the graded repo, before the second round of installers.

- [ ] **Step 3: Run both workspaces and see a planted break fail**

Run: `uv run --no-project --python 3.12 harness/lib/run-evals.py --workspace initial-project-workspace --workspace agents-md-blocks-workspace`
Expected: all cases pass.

Delete the `governance:end` line in `fixtures/ts-library/AGENTS.md`, re-run, and confirm
`ts-library` fails. Undo it with `git restore`.

- [ ] **Step 4: Commit**

```bash
git add harness/initial-project-workspace harness/agents-md-blocks-workspace
git commit -m "test(test): grade the governance block in the initial-project and blocks harnesses"
```

### Task 11: dogfood and records

**Files:**

- Modify: `AGENTS.md` (the block replaces `## Coding guidelines`; a Skill Index row for
  `check-skill`)
- Create: `.agents/governance/` (installer output)
- Create: `docs/adr/0034-tier-0-ratchets-every-rule-against-a-committed-baseline.md` (take the
  next free number at the time; 0032 is reserved)
- Modify: `CONTEXT.md` (terms "Governance block" and "Baseline")
- Modify: `skills/README.md` (catalog entry for `check-skill`; the `initial-project` entry names
  the governance block)
- Modify: `.check-skill.json` (baseline, if any count fell)

**Interfaces:**

- Consumes: everything above.

- [ ] **Step 1: Install the block in this repo**

Run: `bash skills/engineering/initial-project/scripts/install-governance.sh . --dry-run`
Expected: exit 3 (old section) and a diff. Then run it with `--replace-old-section`.

Run: `bash skills/engineering/initial-project/scripts/verify-initial-project.sh .`
Expected: `0 failed`, and no `governance.*` warning.

- [ ] **Step 2: Write the records**

- The ADR follows the shape of `docs/adr/0033-the-secret-guard-hook-timeout-covers-a-stalled-machine.md`:
  context (1,670 long sentences, a gate on old findings is not possible), decision (every rule is
  a two-way ratchet against `.check-skill.json`), consequences (a fix lowers the baseline in the
  same commit; a new file starts clean).
- `CONTEXT.md`: the two definitions from the spec's Part 3, each with one "Avoid" line
  (Governance block — avoid "rules section"; Baseline — avoid "allowlist", "suppressions").
- `AGENTS.md` Skill Index: category `engineering`, status `beta`, purpose in one line.
- `skills/README.md`: an entry in the shape of its neighbors.

- [ ] **Step 3: Check and commit**

Run: `python3 -I skills/engineering/check-skill/scripts/check-skill.py --all`
Expected: exit 0 after any baseline update.

```bash
git add AGENTS.md .agents/governance docs/adr CONTEXT.md skills/README.md .check-skill.json
git commit -m "docs(docs): install the governance block here and record the ratchet decision"
```

- [ ] **Step 4: Merge gate**

Run: `pnpm run ci`
Expected: every job passes.

Run: `DOCKER_HOST=unix:///Users/xyzxyz442/.kiri/run/docker.sock pnpm run ci:linux`
Expected: every job passes. On a bare exit 137, re-run the failing job alone.

Then report to the owner. The merge into `main` and any push wait for the owner's go.
