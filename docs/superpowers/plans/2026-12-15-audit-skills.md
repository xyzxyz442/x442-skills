# Suite audit skill Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development
> (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use
> checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship `x442-audit-skills`, a no-LLM script that snapshots the installed skill set, diffs
two snapshots, and gates a third-party source before install.

**Architecture:** One CLI, `audit-skills.py`, over small standard-library modules, one per snapshot
part, plus a store, a compare and a gate module. Each module has a `test_*.py` (unittest) beside
it, as `setup-skill-routing` does. SkillSpector is called as a subprocess; tests put a stub
`skillspector` on `PATH`.

**Tech Stack:** Python 3.9+ standard library only, run as `python3 -I`; bash 3.2 for the verifier
wrapper; the x442 harness (`harness/lib/`).

**Spec:** [docs/superpowers/specs/2026-12-15-audit-skills-design.md](../specs/2026-12-15-audit-skills-design.md)

## Global Constraints

- Skill folder `skills/engineering/audit-skills/`, frontmatter `name: x442-audit-skills`.
- Standard library only, Python 3.9 or later: every module starts with
  `from __future__ import annotations`. Every script runs as `python3 -I`. `-I` drops the script folder from
  `sys.path`, so the CLI and each test insert `Path(__file__).resolve().parent` first, as
  `skill-routing.py:19` does.
- No `rm -r` anywhere (ADR 0028). Temporary trees are left for the OS.
- Nothing calls an LLM, a hosted scanner, or the network, except SkillSpector static (OSV.dev) and
  `git clone` in `gate` on a URL.
- Never start an MCP server, never pass `--dangerously-run-mcp-servers`.
- An MCP entry in a snapshot has exactly the keys `name`, `scope`, `transport`.
- SkillSpector call: `skillspector scan DIR --no-llm --format json --output FILE`.
- Defaults: `--jobs 4`, `--scan-timeout 120` (0 = no limit), `--reuse-days 30`.
- Listing cut 1,536 characters; tokens = characters // 4; a `/context` row under 20 tokens is
  "name only".
- Audit root default `~/.agents/audit` (from `$HOME`), overridden by `--audit-dir`.
- Fixtures, tests and docs use placeholders (`acme-*`) only (standalone rule,
  `scripts/verify-standalone.sh`).
- One addition to the spec: the inventory lists every installed plugin with `enabled` (Task 2).
  A plugin with no skills, such as an LSP plugin, is otherwise invisible to the diff.
- Every new `.md` passes `check-skill` (W1: 25 words a sentence, 20 in an ordered-list item).
- Commit messages: `type(scope): subject`, scope from `commitlint.config.mjs`, with the
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` trailer.

## Review Focus

1. **A skill name with `:` or spaces** (plugin skills, `Debug Issue`): report file names and keys
   must not collide or break. Task 4 tests `acme-plugin:do-thing` and `Acme Tool`.
2. **A snapshot folder from another tool** (`~/.agents/audit/2026-12-14/` has no
   `snapshot.json`): listing and `diff` defaults must skip it. Task 6 tests it.
3. **A scan that writes invalid JSON or nothing and exits 0**: it must be `failed`, never a
   verdict. Task 4 tests it.
4. **Two snapshots of different projects**: the diff must say so at the top, not report every
   override as a change. Task 7 tests it.
5. **`gate` on a source with no `SKILL.md` at all**: the root scan still runs and decides the
   verdict. Task 8 tests it.

## The snapshot shape

Every task reads or writes this shape. Field names are fixed here.

```text
snapshot.json
  schema: 1
  created: ISO 8601 UTC string
  origin: "snapshot" | "import"
  project: string | null
  tools: {skillspector: string | null, python: string}
  inventory: {status, skills: [ROW], plugins: [PLUGIN] | null, mcp: [MCP] | null,
              copilot: {LABEL: {skills, description_chars}} | null, install_hash: string | null}
  cost: {status, totals: {"SOURCE/LISTED": {skills, chars, tokens}}}
  use: {context: {status, skills_row, rows, name_only_rows},
        skill_doctor: {status, skills: {NAME: {uses, last_used}}},
        notes: string | null}
  security: {status, reason?, skills: {NAME: SCAN}}
  quality: {status, tried: [path], skills: {NAME: {state, count}}}

ROW    = {source, skill, folder, real_path, override, disable_model_invocation, paths, context,
          listed, description_chars, listing_chars, body_chars, hash: string | null,
          plugin: {key, version, git_commit} | null}
PLUGIN = {key, version, git_commit, enabled}
MCP    = {name, scope, transport}
SCAN   = {state: "scanned"|"reused"|"timed out"|"failed", verdict, score, folder_bytes,
          findings: {IDENTITY: count}}
status = "ok" | "not available" | "not provided" | "not parsed" | "skipped"
```

`NAME` is the row's `skill` (full name, for example `acme-plugin:do-thing`). A raw report is
stored at `skillspector/SOURCE/SAFE.json`, where `SAFE` replaces `:` with `__` and a space with
`_`, as step 1 did.

`accepted.json` is `{"entries": [{skill, identity, count, reason, date}]}`.

---

### Task 1: Finding identity and content hash

**Files:**

- Create: `skills/engineering/audit-skills/scripts/fingerprint.py`
- Test: `skills/engineering/audit-skills/scripts/test_fingerprint.py`

**Interfaces:**

- Produces: `identity(issue: dict) -> str`; `findings(report: dict) -> dict[str, int]` (counts
  over `report["issues"]`); `folder_hash(path: Path) -> str`;
  `install_hash(rows: list[dict], plugins: list[dict]) -> str`.

- [ ] **Step 1: Write the failing tests**
  - `test_identity_prefers_match_fingerprint`: issue with `id="AE1"`, `location.file="SKILL.md"`,
    `match_fingerprint="abc"` gives `"AE1|SKILL.md|abc"`.
  - `test_identity_falls_back_to_snippet`: no fingerprint, `code_snippet="a  b\n c"` gives
    `"AE1|SKILL.md|" + sha256("a b c")[:12]`.
  - `test_identity_falls_back_to_line`: neither gives `"AE1|SKILL.md|line:12"`.
  - `test_findings_counts_duplicates`: three equal issues give `{id: 3}`.
  - `test_folder_hash_ignores_line_noise`: a folder hash is equal after adding `__pycache__/x.pyc`,
    `.git/HEAD` and `.DS_Store`; it differs after one byte changes in `SKILL.md`.
  - `test_folder_hash_symlink_not_followed`: a symlink to a file outside the folder hashes by its
    target text; changing the outside file leaves the hash equal.
  - `test_install_hash_order_independent`: shuffled rows give the same hash.
- [ ] **Step 2: Run** `python3 -I test_fingerprint.py` from the scripts folder. Expected: errors,
      `fingerprint` not found.
- [ ] **Step 3: Implement** the four functions, by the spec's "The finding identity" and "The content hash". The hash walks files in sorted relative-path order. It adds `relpath + "\0" + bytes` per file, and `relpath + "\0" + readlink` per symlink. The install
      hash is SHA-256 over sorted `"NAME|HASH"` and `"KEY|VERSION|COMMIT"` lines joined by `\n`.
- [ ] **Step 4: Run** the tests. Expected: `OK`.
- [ ] **Step 5: Commit** `feat(feature): add the audit finding identity and content hash`.

### Task 2: Inventory and cost

**Files:**

- Create: `skills/engineering/audit-skills/scripts/inventory.py`
- Test: `skills/engineering/audit-skills/scripts/test_inventory.py`
- Reference (read, do not copy blindly): `~/.agents/audit/2026-12-08/inventory.py`

**Interfaces:**

- Consumes: `fingerprint.folder_hash`, `fingerprint.install_hash`.
- Produces: `inventory_part(home: Path, project: Path) -> dict` (the `inventory` part);
  `cost_part(rows: list[dict]) -> dict` (the `cost` part).

- [ ] **Step 1: Write the failing tests** against a fake home built in `setUp` (tempdir). It holds:
  - user skill `acme-a` (on) and `acme-b` (`off` in user `skillOverrides`);
  - user skill `acme-c`, `name-only` in the project's `.claude/settings.local.json`;
  - plugin `acme-plugin@acme` with skill `do-thing`, enabled, version `1.0.0`, commit `c0ffee`;
  - plugin `acme-lsp@acme` with no skills, disabled.
  - `test_listed_states`: `acme-a` full, `acme-b` hidden, `acme-c` name-only, `acme-plugin:do-thing`
    full (plugins ignore `skillOverrides`).
  - `test_listing_chars_cut`: a 2,000-character description gives
    `listing_chars == len(name) + 1536`.
  - `test_plugins_listed`: `plugins` holds both keys with `enabled` true and false.
  - `test_mcp_keys_only`: `~/.claude.json` has `mcpServers.acme-mcp` with `command`, `args`,
    `env: {"ACME_TOKEN": "placeholder"}`; a project `.mcp.json` has an `http` server with a URL
    query. Every MCP entry has exactly `{name, scope, transport}`, and the serialized part does
    not contain `placeholder` or the query.
  - `test_install_hash_moves`: changing one byte in `acme-a/SKILL.md` changes `install_hash`.
  - `test_copilot_sources`: `copilot` holds the five labels of step 1 (`~/.agents/skills`,
    `~/.copilot/skills`, `.agents/skills`, `.github/skills`, `.claude/skills`) with counts.
  - `test_cost_totals`: totals key `user/full` has `skills == 1` and `tokens == chars // 4`.
- [ ] **Step 2: Run** `python3 -I test_inventory.py`. Expected: errors, module not found.
- [ ] **Step 3: Implement** `inventory_part` and `cost_part`. Listed-state, override precedence
      (user, project, local; later wins; plugin skills ignore overrides) and the frontmatter
      reader follow step 1's `inventory.py`. MCP sources: `~/.claude.json` top-level
      `mcpServers` (scope `user`) and `projects[PROJECT].mcpServers` (scope `local`),
      `PROJECT/.mcp.json` (scope `project`), each enabled plugin's `.mcp.json` (scope
      `plugin:KEY`). `transport` is the entry's `type`, else `stdio` when it has `command`.
- [ ] **Step 4: Run** the tests. Expected: `OK`.
- [ ] **Step 5: Commit** `feat(feature): add the audit inventory and cost parts`.

### Task 3: Use part (pasted output)

**Files:**

- Create: `skills/engineering/audit-skills/scripts/use.py`
- Test: `skills/engineering/audit-skills/scripts/test_use.py`

**Interfaces:**

- Produces: `parse_context(text: str) -> dict`; `parse_skill_doctor(text: str) -> dict`;
  `use_part(context: Path | None, doctor: Path | None, dest: Path) -> dict` (copies each file to
  `dest/use-context.txt` and `dest/use-skill-doctor.txt`).

- [ ] **Step 1: Write the failing tests.** The `/context` sample is a markdown table: a category row
      `| Skills | 10k | 2.5% |`, then a `### Skills` section of rows `| NAME | SOURCE | ~90 |`
      or `| NAME | SOURCE | < 20 |`, ending at the next `###`.
  - `test_context_parsed`: sample with 3 skill rows, one `< 20`, gives
    `{status: "ok", skills_row: "10k", rows: 3, name_only_rows: 1}`.
  - `test_context_first_of_two`: a paste holding two `/context` outputs parses the first.
  - `test_context_not_parsed`: free text gives `status == "not parsed"`, and the raw file is still
    copied.
  - `test_doctor_parsed`: a table with header columns `Skill` and `Uses` (and optional `Last used`)
    gives `skills["acme-a"] == {uses: 4, last_used: "today"}`.
  - `test_no_paste`: both `None` give `status == "not provided"` for both.
- [ ] **Step 2: Run** `python3 -I test_use.py`. Expected: errors.
- [ ] **Step 3: Implement** the three functions. Column positions come from the header row, so
      column order does not matter.
- [ ] **Step 4: Run** the tests. Expected: `OK`.
- [ ] **Step 5: Commit** `feat(feature): add the audit use part`.

### Task 4: Security part (scan, reuse, parallel, time limit)

**Files:**

- Create: `skills/engineering/audit-skills/scripts/security.py`
- Create: `skills/engineering/audit-skills/scripts/testdata/skillspector` (executable Python stub)
- Test: `skills/engineering/audit-skills/scripts/test_security.py`

**Interfaces:**

- Consumes: `fingerprint.findings`.
- Produces: `safe_name(skill: str) -> str`; `skillspector_version() -> str | None`;
  `scan_dir(folder: Path, out: Path, timeout: int) -> dict` (one `SCAN`; `findings` is filled
  for `scanned` and empty for `timed out` and `failed`); `security_part(rows: list[dict], dest: Path, previous: dict |
None, previous_dir: Path | None, jobs: int, timeout: int, reuse_days: int, rescan: bool,
progress: Callable[[str], None]) -> dict`.

The stub prints `SkillSpector v0.0.0-stub` for `--version`. For `scan DIR ... --output FILE` it
appends `DIR` to `$STUB_LOG` (when set), then acts on files in `DIR`:

- `.stub-sleep`: sleep that many seconds.
- `.stub-garbage`: write `not json`, exit 0.
- `.stub-report.json`: copy it to FILE. Exit 1 when its verdict is `DO_NOT_INSTALL`.
- none of these: write a SAFE report with no issues.

- [ ] **Step 1: Write the failing tests** (stub on `PATH` via `os.environ` in `setUp`).
  - `test_safe_name`: `acme-plugin:do-thing` → `acme-plugin__do-thing`; `Acme Tool` → `Acme_Tool`.
  - `test_not_available`: `PATH` without the stub gives `status == "not available"` and a
    `reason` naming `uv tool install`.
  - `test_nonzero_with_report_is_verdict`: a `DO_NOT_INSTALL` report gives `state == "scanned"`,
    `verdict == "DO_NOT_INSTALL"`.
  - `test_garbage_is_failed`: `.stub-garbage` gives `state == "failed"`.
  - `test_timeout`: `.stub-sleep` 5 with `timeout=1` gives `state == "timed out"` and
    `folder_bytes > 0`.
  - `test_reuse`: a previous snapshot with equal `hash`, equal tool version, created 1 day ago, and
    `state == "scanned"` gives `state == "reused"`, and `$STUB_LOG` does not list the folder.
  - `test_no_reuse_cases`: each of — hash differs, version differs, created 31 days ago, previous
    state `timed out`, `rescan=True` — gives `state == "scanned"`.
  - `test_parallel_all_scanned`: 6 skills with `jobs=3` give 6 `scanned` rows and 6 log lines.
- [ ] **Step 2: Run** `python3 -I test_security.py`. Expected: errors.
- [ ] **Step 3: Implement.** Use `concurrent.futures.ThreadPoolExecutor(max_workers=jobs)` and
      `subprocess.run(..., timeout=timeout or None)`. Reports go to
      `dest/skillspector/SOURCE/SAFE.json`; a reused report is copied from `previous_dir`.
      `progress` gets one line per finished skill.
- [ ] **Step 4: Run** the tests. Expected: `OK`.
- [ ] **Step 5: Commit** `feat(feature): add the audit security part with reuse and time limits`.

### Task 5: Quality part

**Files:**

- Create: `skills/engineering/audit-skills/scripts/quality.py`
- Test: `skills/engineering/audit-skills/scripts/test_quality.py`

**Interfaces:**

- Produces: `find_check_skill(skill_dir: Path, home: Path) -> tuple[Path | None, list[str]]`;
  `quality_part(rows: list[dict], skill_dir: Path, home: Path) -> dict`.

- [ ] **Step 1: Write the failing tests.**
  - `test_counts_per_skill`: a scratch git repo with `.check-skill.json` and
    `skills/acme-a/SKILL.md` holding one planted W1 finding; a row whose `real_path` is that folder
    gives `skills["acme-a"] == {state: "checked", count: 1}`. Run the real
    `../check-skill/scripts/check-skill.py` (the sibling in this repo).
  - `test_outside_repo_not_checked`: a row outside any git repo gives `state == "not checked"`.
  - `test_not_available`: `skill_dir` with no sibling and a home with no installed copy gives
    `status == "not available"` and `tried` lists both paths.
- [ ] **Step 2: Run** `python3 -I test_quality.py`. Expected: errors.
- [ ] **Step 3: Implement.** Group rows by `git -C REAL_PATH rev-parse --show-toplevel`; run
      `check-skill.py --root REPO --all --json` once per repo that has `.check-skill.json`; sum
      each skill's `count` over `files` whose path is under the skill folder.
- [ ] **Step 4: Run** the tests. Expected: `OK`.
- [ ] **Step 5: Commit** `feat(feature): add the audit quality part`.

### Task 6: Store and step-1 import

**Files:**

- Create: `skills/engineering/audit-skills/scripts/store.py`
- Test: `skills/engineering/audit-skills/scripts/test_store.py`

**Interfaces:**

- Consumes: `fingerprint.findings`, `security.safe_name`, `inventory.cost_part`.
- Produces: `new_snapshot_dir(root: Path, today: date) -> Path`;
  `list_snapshots(root: Path) -> list[Path]` (folders holding `snapshot.json`, oldest first by
  `created`); `read(folder: Path) -> dict`; `write(folder: Path, snap: dict) -> None`;
  `import_step1(folder: Path) -> dict`.

- [ ] **Step 1: Write the failing tests.**
  - `test_suffix`: a second dir on one day is `YYYY-MM-DD-2`, a third `-3`.
  - `test_list_skips_foreign`: a dated folder without `snapshot.json` is not listed.
  - `test_import_mini_step1`: a scratch folder shaped like step 1: `inventory.json` with 2 user rows and 1 plugin row, `skillspector/user/*.json`, `skillspector/plugin/*.json` and `skill-doctor.md`. The import gives `origin == "import"`, 3 rows with `hash is None`, `plugins is None`, `install_hash is None`. Verdict counts match the reports, `use.notes`
    holding the notes text, and no other file in the folder changes (compare mtimes and the file
    list).
  - `test_import_project_rows_map`: a step-1 row with `source: "project"` whose report sits under
    `skillspector/user/` is matched.
- [ ] **Step 2: Run** `python3 -I test_store.py`. Expected: errors.
- [ ] **Step 3: Implement.** `import_step1` reuses `cost_part` from Task 2 on the imported rows,
      and maps each report file stem to the row whose `safe_name(skill)` equals it.
- [ ] **Step 4: Run** the tests. Expected: `OK`.
- [ ] **Step 5: Commit** `feat(feature): add the audit store and step-1 import`.

### Task 7: Compare and accept

**Files:**

- Create: `skills/engineering/audit-skills/scripts/compare.py`
- Create: `skills/engineering/audit-skills/scripts/accepted.py`
- Test: `skills/engineering/audit-skills/scripts/test_compare.py`

**Interfaces:**

- Produces: `accepted.load(root: Path) -> list[dict]`;
  `accepted.add(root: Path, skill: str, identity: str, count: int, reason: str, today: date) -> None`
  (raises `ValueError` on an empty reason; never removes an entry);
  `compare.diff(old: dict, new: dict, accepted: list[dict]) -> dict`;
  `compare.render_md(d: dict) -> str`; `compare.summary(d: dict, report: Path) -> str` (at most 40
  lines, last line names `report`).

The diff dict has these keys:

- `notes`, `cost`, `use`;
- `inventory`: `added`, `removed`, `listed_changed`;
- `plugins`: `added`, `removed`, `enabled_changed`, `moved`;
- `sources`: `hash_changed`, `unknown`;
- `security`: `new`, `accepted`, `verdict_changed`, `incomplete`;
- `quality`: `rose`, `fell`.

- [ ] **Step 1: Write the failing tests** on hand-built snapshot dicts.
  - `test_planted_finding`: `acme-a` findings `{X: 3}` → `{X: 4}` gives `security.new ==
[{skill: "acme-a", identity: X, count: 1}]`.
  - `test_accepted_covers_count`: an accept entry with `count: 3` and new `{X: 3}` gives no new
    finding and `accepted == 3`; new `{X: 4}` gives one new.
  - `test_null_is_unknown`: old rows with `hash: None` give `sources.unknown == N`, an empty
    `hash_changed`, and a note naming the import.
  - `test_incomplete_own_line`: a `timed out` row lands in `security.incomplete`, never in
    `verdict_changed`.
  - `test_project_mismatch_note`: different `project` values give a note at the top.
  - `test_listed_changed`: `full` → `hidden` lands in `inventory.listed_changed`.
  - `test_plugin_disabled`: `enabled` true → false lands in `plugins.enabled_changed`.
  - `test_summary_cap`: 200 added skills give a summary of at most 40 lines.
  - `test_accept_empty_reason`: `accepted.add(..., reason="  ")` raises `ValueError`.
- [ ] **Step 2: Run** `python3 -I test_compare.py`. Expected: errors.
- [ ] **Step 3: Implement** both modules. `use` reports skills whose `uses` went from above zero
      to zero only when both `skill_doctor.status == "ok"`, else `"not available"`.
- [ ] **Step 4: Run** the tests. Expected: `OK`.
- [ ] **Step 5: Commit** `feat(feature): add the audit compare and accept`.

### Task 8: Gate

**Files:**

- Create: `skills/engineering/audit-skills/scripts/gate.py`
- Test: `skills/engineering/audit-skills/scripts/test_gate.py`

**Interfaces:**

- Consumes: `security.scan_dir`.
- Produces: `gate(source: str, root: Path, timeout: int, today: date) -> tuple[int, str]`
  (exit code, report text).

- [ ] **Step 1: Write the failing tests** (stub on `PATH`).
  - `test_folder_safe`: a local folder with one clean skill gives exit 0 and `SAFE`, and the copy
    exists under `root/gate/NAME-YYYY-MM-DD/`.
  - `test_worst_wins`: two skills, one `CAUTION`, give exit 1 and `CAUTION`.
  - `test_root_only`: a source with no `SKILL.md` and a root `.stub-report.json` of
    `DO_NOT_INSTALL` gives exit 1 and `DO_NOT_INSTALL`.
  - `test_timeout_is_2`: a skill with `.stub-sleep` 5 and `timeout=1` gives exit 2.
  - `test_zip`: a zip of the clean folder gives exit 0.
  - `test_git_url`: a `file://` URL of a scratch bare repo gives exit 0 (shallow clone).
  - `test_never_runs_source`: a source holding an executable `install.sh` that writes a marker
    file leaves no marker.
- [ ] **Step 2: Run** `python3 -I test_gate.py`. Expected: errors.
- [ ] **Step 3: Implement.** URL: `git clone --depth 1 SOURCE DEST`. Zip: `zipfile` with members
      whose resolved path is outside `DEST` refused (exit 2). `NAME` is the basename without
      `.git` or `.zip`. `accepted.json` is not read.
- [ ] **Step 4: Run** the tests. Expected: `OK`.
- [ ] **Step 5: Commit** `feat(feature): add the audit gate`.

### Task 9: CLI, check command and verifier

**Files:**

- Create: `skills/engineering/audit-skills/scripts/audit-skills.py`
- Create: `skills/engineering/audit-skills/scripts/verify-audit-skills.sh`
- Test: `skills/engineering/audit-skills/scripts/test_cli.py`
- Modify: `scripts/ci.sh` (the `cli` job, beside the `test_routing.py` steps at lines 85-87)

**Interfaces:**

- Consumes: every module above.
- Produces: subcommands `snapshot`, `import DIR`, `diff [OLD] [NEW]`, `gate SOURCE`,
  `accept IDENTITY --skill NAME --reason TEXT`, `check`; global `--audit-dir DIR`. `snapshot`
  takes `--project DIR` (default: the current folder), `--context FILE`, `--skill-doctor FILE`,
  `--skip-security`, `--jobs N`, `--rescan`, `--reuse-days N` and `--scan-timeout S`. `gate` takes
  `--scan-timeout S`. Before its first scan, `snapshot` prints one line saying that SkillSpector
  static sends dependency names and versions to OSV.dev. Exit codes: 0
  ok, 1 check failed or gate not SAFE, 2 usage error or incomplete gate.

`check` is read-only. It checks the newest snapshot:

- `schema == 1`;
- all five parts are present, each with a `status`;
- every MCP entry has exactly `name`, `scope`, `transport`;
- every `accepted.json` entry has a non-empty `reason`.

It prints `[ok]`/`[FAIL]` lines and ends with
`Summary: N passed, 0 warnings, F failed`. No snapshot is `[skip] snapshot.none`, exit 0.
`verify-audit-skills.sh` execs `python3 -I "$DIR/audit-skills.py" check "$@"`, as
`verify-skill-routing.sh` does.

- [ ] **Step 1: Write the failing tests** (subprocess, fake `HOME`, stub on `PATH`).
  - `test_snapshot_then_check`: `snapshot --project P` exits 0, prints the folder, and `check`
    exits 0.
  - `test_snapshot_skip_security`: `security.status == "skipped"` and no stub call.
  - `test_second_snapshot_reuses`: a second `snapshot` marks unchanged rows `reused`.
  - `test_diff_writes_reports`: `diff` writes `diff.md` and `diff.json` into the newer folder.
  - `test_check_fails_on_mcp_extra_key`: a hand-edited snapshot with `env` on an MCP entry gives
    exit 1 and `[FAIL]`.
  - `test_accept_then_diff`: `accept` then `diff` counts the finding as accepted.
  - `test_usage_error`: an unknown subcommand exits 2.
- [ ] **Step 2: Run** `python3 -I test_cli.py`. Expected: errors.
- [ ] **Step 3: Implement** the CLI with `argparse`, and the verifier wrapper.
- [ ] **Step 4: Add** one `step "test_*.py"` line per test module to the `cli` job of
      `scripts/ci.sh`, in the form of line 85.
- [ ] **Step 5: Run** every `test_*.py` and `bash scripts/ci.sh cli` (or the job's steps by hand).
      Expected: all `OK`.
- [ ] **Step 6: Commit** `feat(feature): add the audit-skills command line and verifier`.

### Task 10: Harness workspace

**Files:**

- Create: `harness/audit-skills-workspace/evals/evals.json`
- Create: `harness/audit-skills-workspace/fixtures/installed/home/...` (a fake home). It holds user skills `acme-a` and `acme-b`, and plugin `acme-plugin@acme`. Its `~/.claude.json` has one MCP server with a placeholder `env` value. The project is `work/repo`.
- Create: `harness/audit-skills-workspace/grade.py`

**Interfaces:**

- Consumes: the CLI and `verify-audit-skills.sh`; `harness/lib/grade_common.py`
  (`run_verify_script`, `expectation`, `repo_root`), as
  `harness/setup-skill-routing-workspace/grade.py` uses them.

Cases (`kind`): `snapshot-fresh` (post-state), `planted-finding` (behavioral), `reuse`
(behavioral), `gate-incomplete` (behavioral), `no-skillspector` (precondition).

- [ ] **Step 1: Write** `evals.json` and `grade.py`. The grader puts
      `skills/engineering/audit-skills/scripts/testdata` on `PATH` (except `no-skillspector`) and
      runs the CLI with `HOME=<copy>/home --audit-dir <copy>/audit`.
  - `planted-finding`: snapshot, then add one issue to `acme-a/.stub-report.json`, snapshot,
    diff; expect exactly one entry in `security.new`.
- [ ] **Step 2: See it fail.** Temporarily make `compare.diff` return an empty `security.new`, run
      `python3 harness/lib/run-evals.py --workspace audit-skills-workspace`, and confirm
      `planted-finding` fails. Restore the code. Expected now: every case passes.
- [ ] **Step 3: Commit** `test(test): add the audit-skills harness workspace`.

### Task 11: Skill, ADR and catalog

**Files:**

- Create: `skills/engineering/audit-skills/SKILL.md`
- Create: `docs/adr/0036-<title>.md` (finding identity, content hash, audit folder layout; format
  of `docs/adr/0035-the-routing-map-owns-skilloverrides.md`)
- Modify: `AGENTS.md` (Skill Index row), `skills/README.md` (catalog row),
  `skills/engineering/README.md`, `README.md` (the row the routing skill added), `CONTEXT.md`
  (terms "suite audit" and "snapshot", if missing)

- [ ] **Step 1: Write** `SKILL.md`: frontmatter `name: x442-audit-skills` and a "Use when …" description. The description has no `:`, stays under 600 characters, and ends "Chains after check-skill." Then write the five sections of the spec's "The skill", in that order, with the command lines.
- [ ] **Step 2: Write** the ADR and the catalog rows. Status `beta`.
- [ ] **Step 3: Run** `python3 -I skills/engineering/check-skill/scripts/check-skill.py --all` and
      `bash scripts/verify-standalone.sh`. Expected: pass.
- [ ] **Step 4: Commit** `docs(docs): add the audit-skills skill, ADR 0036 and catalog rows`.

### Task 12: Live run against the step-1 baseline

This task runs on the owner's machine, against the real `~/.agents/audit/`. It commits nothing to
x442. Link the skill first with the repo's link script (`scripts/link-claude-skills.sh`).

- [ ] **Step 1: Import.** `python3 -I SCRIPTS/audit-skills.py import ~/.agents/audit/2026-12-08`.
      Expected: 200 skills (132 user, 68 plugin); verdicts 134 SAFE, 27 CAUTION, 39 DO_NOT_INSTALL.
- [ ] **Step 2: Snapshot.** Ask the owner for fresh `/context` and `/skill-doctor` pastes, then run
      `snapshot --project X442 --context FILE --skill-doctor FILE`. Record
      the run time. `X442` is the main x442-skills checkout, the project step 1 measured.
- [ ] **Step 3: Diff** the import with the snapshot. Expected in `diff.md`: `x442-check-skill` and
      `x442-setup-skill-routing` added; 12 team-suite skills `full` → `hidden`; the three user-level
      skills turned off on 2026-12-08 `full` → `hidden`. `csharp-lsp` cannot show: step 1 kept no
      plugin list, so `plugins` reads "unknown" for this diff.
- [ ] **Step 4: Run** `pnpm run ci` and `pnpm run ci:linux`. Expected: both pass.
- [ ] **Step 5: Record** the counts, the run time and the diff path in the handoff's
      `## Current state`, then hand back for review.
