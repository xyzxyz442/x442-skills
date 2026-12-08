# Governance block and check-skill tier 0 — design

Status: approved by the owner on 2026-12-08. Handoff: `sdlc-governance-check-skill` (bundle
`sdlc-revision`, step 3). Source: the research report
[2026-12-03-sdlc-skills-comparison.md](../../research/2026-12-03-sdlc-skills-comparison.md),
sections "2. Governance layer (D3)" and "Skill quality checking", and questions Q1, Q3 and Q14.

## Intent

The SDLC revision adds many skills and docs. Each one must follow the same rules: the Karpathy
coding guidelines, the 80% ASD-STE100 writing rules, and the skill authoring rules in `AGENTS.md`.
Today a person or an agent applies these rules from memory. Nothing checks them.

This work does two things:

1. **The governance block.** `initial-project` writes the coding rules and the writing rules into
   `AGENTS.md` as one managed block. Four pstack principles ship as files that an agent reads on
   demand.
2. **`check-skill` tier 0.** A new skill, `x442-check-skill`, lints skills and docs with no LLM
   call. It runs at pre-commit and in CI. Every skill after this step must pass it.

The suite audit (D10), the upstream ledger and the monthly watch (D2) are sibling handoffs. They
add their own tier 0 rows later.

## Goals

- `initial-project` installs one managed governance block in `AGENTS.md`, between markers, and
  copies the governance files into `.agents/governance/` with a version stamp.
- `verify-initial-project.sh` checks the block, the files and the stamp.
- `x442-check-skill` checks the rules in the table under "Rules" on any repo that holds skills.
- A committed baseline records today's counts. A commit fails only when it adds a finding to a
  file or a rule.
- This repo runs the check at pre-commit and in CI, and carries the governance block itself.

## Non-goals

- No rewrite of existing skills or docs. The ratchet allows old findings. A file gets fixed when
  someone works on it.
- No tier 1 or tier 2. The harness extraction and the agent A/B are step 7
  (`sdlc-check-skill-tiers-1-2`).
- No suite audit, no SkillSpector baseline check, no `/skill-doctor` row. They belong to
  `sdlc-suite-audit-skill`.
- No upstream ledger and no ledger check. They belong to `sdlc-upstream-watch`.
- No `claude plugin validate` row. This repo has no plugin manifest, so the row has nothing to
  check.
- No copy of the check into other repos. In this version, other repos run it from the installed
  skill folder. Vendoring comes with tier 1.
- No check of handoff docs. The board is a separate repo.

## Anti-goals

- A gate that blocks a commit for a finding that was already there.
- A check that needs the network, an LLM, or a package install.
- A check that writes files when it runs as a gate.
- A governance block that makes `AGENTS.md` much larger. Memory files are already the largest
  loaded category (20.8k tokens, step 1 snapshot).

## Constraints

- The house rules in `AGENTS.md` apply:
  - no `:` in frontmatter values, the `x442-` prefix, and a description under ~600 chars;
  - no emoji and no destructive shell commands;
  - `python3 -I` for Python run from shell;
  - the standalone rule;
  - no `rm -r` in shipped tooling (ADR 0028).
- A skill that copies files into a target repo owns `scripts/payload.version`. The table in
  [`scripts/verify-payload-version.sh`](../../../scripts/verify-payload-version.sh) must list its
  payload paths. `initial-project` gains a payload with this work.
- CI runs `scripts/ci.sh`. It must pass on macOS bash 3.2 and on Linux bash 5.x.
- Python is stdlib only, run as `python3 -I`. No uv project is needed.
- A new skill gets a harness workspace ([docs/harness-structure.md](../../harness-structure.md)).
- Licenses (report, "Sources surveyed"): the Karpathy guidelines are MIT by metadata, and pstack
  is MIT by `pstack/LICENSE` in `cursor/plugins`. Adapt the text with an attribution line and the
  upstream commit. Read pstack only from the official plugin, never from a community port.
- Vendor facts:
  - Claude Code skill authoring advice keeps a `SKILL.md` body under 500 lines
    (<https://docs.claude.com/en/docs/agents-and-tools/agent-skills/best-practices>, check at build
    time).
  - Claude Code cuts a skill description at 1,536 chars (step 1 snapshot, `routing-check.md`).

## Measured starting point (2026-12-08, `main` at `f13f528`)

- All 15 skills pass the frontmatter rules: the prefix, no `:`, and a description of 585 chars at
  most. The only emoji is `🔒` in quoted CLI output in `run-handoff`.
- The largest skill bodies: `setup-handoff` 716 lines, `setup-project-tooling` 652,
  `run-handoff` 612, `setup-graph-hooks` 456.
- 1,670 sentences are longer than 25 words, in 109 of 115 markdown files.
- 3 broken links: a placeholder in a template, a regular expression read as a link, and one real
  missing spec in a dated plan.
- 3 destructive commands in code blocks: two `trap 'rm -rf …'` lines in dated plans, and one rule
  quoted in a code block.

## Approaches

### How tier 0 treats findings that already exist

| Approach                | What it does                                                          | Trade-off                                                                   |
| ----------------------- | --------------------------------------------------------------------- | --------------------------------------------------------------------------- |
| **A. Ratchet (picked)** | A committed baseline holds the count per file and rule. A rise fails. | Old findings stay until someone touches the file. One small file to keep.   |
| B. Clean first          | Rewrite every flagged file, then make every rule a hard gate.         | 1,670 long sentences. A large diff on the setup skills before any new work. |
| C. New files only       | Apply the writing rules only to new specs, plans, ADRs and handoffs.  | Simple. Existing findings are never fixed, and old files can get worse.     |

The owner picked A on 2026-12-08.

### Where the principle files live

| Approach                            | Trade-off                                                                                   |
| ----------------------------------- | ------------------------------------------------------------------------------------------- |
| **Copy into `.agents/governance/`** | A teammate's clone has them. Needs a version stamp and a drift check.                       |
| Inline in `AGENTS.md`               | No stamp. About 800 more tokens in every session, which the report's "hidden leaf" rejects. |
| Link to the installed skill folder  | No copy. The path exists only on the machine of the person who installed it.                |

Pick: copy (my call). It matches how `setup-project-tooling` ships its assets.

### Where the check runs

| Approach                           | Trade-off                                                                    |
| ---------------------------------- | ---------------------------------------------------------------------------- |
| **Run from the skill folder (v1)** | Nothing to vendor. Another repo's CI cannot run it until tier 1 vendors it.  |
| Vendor into each repo now          | CI works everywhere. Adds a second payload and its drift check in this step. |

Pick: run from the skill folder (my call). This repo is the only one that authors skills today.

## Design

### Part 1 — the governance block

`initial-project` gains a payload under `skills/engineering/initial-project/assets/governance/`:

| File                                             | Content                                                                                                            |
| ------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------ |
| `karpathy-guidelines.md`                         | The current reference, plus the upstream success-criteria footer and an attribution line with the upstream commit. |
| `writing-rules.md`                               | The 80% ASD-STE100 rules, in x442's own words, numbered so that tier 0 can name them.                              |
| `principles/laziness-protocol.md`                | Adapted from pstack, with attribution.                                                                             |
| `principles/subtract-before-you-add.md`          | Adapted from pstack, with attribution.                                                                             |
| `principles/test-behavior-not-implementation.md` | Adapted from pstack, with attribution.                                                                             |
| `principles/prove-it-works.md`                   | Adapted from pstack, with attribution.                                                                             |
| `agents-block.md`                                | The exact text of the governance block, between its markers. The installer copies it verbatim.                     |

`references/karpathy-guidelines.md` moves into the payload. Links to it are updated.

**The installer.** `initial-project` gains `scripts/install-governance.sh`, because a fixed
template makes the stamp true and lets a test hold the 80-line budget. An agent that composes the
block itself would make the stamp say nothing.

- It copies the payload (all files except `agents-block.md`) to `.agents/governance/`, and writes
  `.agents/governance/.version` from `scripts/payload.version` (start: `initial-project 1`).
- It splices `agents-block.md` into `AGENTS.md`. With the block present, it replaces the text
  between the markers. Without it, it adds the block where today's step 1 puts the
  `## Coding guidelines` section.
- It keeps a blank line after the block, and it never removes text outside the markers. These are
  the invariants of `harness/agents-md-blocks-workspace`.
- With an old unmarked `## Coding guidelines` section, it does nothing and exits non-zero, unless
  `--replace-old-section` is given. `--dry-run` prints the diff. The SKILL.md step shows the diff
  to the person and passes the flag only after a yes.
- It is idempotent: a second run changes nothing.
- It follows the house rules for shipped tooling: no `rm -r`, `python3 -I`, bash 3.2.

The block in `AGENTS.md`:

```markdown
<!-- governance:begin initial-project 1 -->

## Working rules

### Coding — Karpathy guidelines

(The four rules, each as a heading and its key lines. Full text and the success criteria:
.agents/governance/karpathy-guidelines.md.)

### Writing — 80% ASD-STE100

(The numbered writing rules, short form. Full text: .agents/governance/writing-rules.md.)

### Principles — read on demand

- laziness-protocol — (one line: when to read it) — .agents/governance/principles/laziness-protocol.md
- (three more)

Name a principle only if you read its file in this session, and say which decision it changed.

<!-- governance:end -->
```

- **Budget.** The block stays under 80 lines. The exact short forms are the builder's call inside
  that budget.
- **Replaces step 1.** The block replaces today's step 1 ("a `## Coding guidelines` section with
  the Karpathy text"). Step 2 (commit conventions) does not change.
- **Upgrade.** A repo with the old unmarked `## Coding guidelines` section gets the diff shown, and
  the agent asks before it replaces the section. A repo with the block and an older stamp gets the
  block and the files refreshed.
- **The Karpathy plugin.** The SKILL.md says to turn off the `andrej-karpathy-skills` plugin where
  the block is installed, so the same rules do not load twice. This is a note for the person. The
  skill does not change user settings.

`verify-initial-project.sh` gains these checks:

| Check                                                                                                     | Result when it fails                                       |
| --------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------- |
| One `governance:begin` / `governance:end` pair in `AGENTS.md`                                             | FAIL                                                       |
| Every governance file exists                                                                              | FAIL                                                       |
| `.agents/governance/.version` matches `payload.version`, and the stamp in the `begin` marker matches both | warn: "behind — re-run initial-project"                    |
| The text between the markers equals `agents-block.md` at the same stamp                                   | warn: "edited by hand — re-run initial-project to restore" |
| An old unmarked `## Coding guidelines` section with the Karpathy text                                     | warn: "upgrade to the block"                               |
| The no-duplication check                                                                                  | unchanged; it now also looks for the block in tool files   |

`scripts/verify-payload-version.sh` gains the row
`skills/engineering/initial-project|assets`.

**Harness changes for Part 1.**

- `harness/initial-project-workspace`: the fixtures and evals assume the old section, and the new
  verifier fails them. Update the post-state fixtures to carry the block and the files. Add two
  cases: an old unmarked section (verifier warns; the installer refuses without the flag) and a
  stale stamp (verifier warns).
- `harness/agents-md-blocks-workspace`: add `install-governance.sh` as a sixth writer. Its
  selftest gets the same assertion class as the other splice selftests, and the
  `installer-sibling-blocks` case runs it with the other installers into one repo.

### Part 2 — `x442-check-skill` tier 0

Location: `skills/engineering/check-skill/` (Q3: `engineering/` keeps the setup and coordination
layer). Status: `beta`.

```text
skills/engineering/check-skill/
├── SKILL.md
└── scripts/
    ├── check-skill.py            # the check; stdlib only
    ├── check-skill.selftest.sh   # every rule seen to fail on a planted finding
    └── verify-check-skill.sh     # read-only, house verify format, for the harness
```

#### Rules

Every rule has an ID. Output names the ID, so a person can look it up in the SKILL.md.

| ID  | Rule                                                                                                                   | Applies to                 |
| --- | ---------------------------------------------------------------------------------------------------------------------- | -------------------------- |
| F1  | `name` is the configured prefix plus the folder name                                                                   | `SKILL.md` frontmatter     |
| F2  | No `:` in any frontmatter value                                                                                        | `SKILL.md` frontmatter     |
| F3  | `description` at most 600 chars (configurable); never above 1,536                                                      | `SKILL.md` frontmatter     |
| F4  | `SKILL.md` body at most 500 lines                                                                                      | `SKILL.md`                 |
| E1  | No emoji outside inline code and code blocks                                                                           | all checked files          |
| L1  | A relative link resolves to a file                                                                                     | all checked files          |
| L2  | A `#anchor` resolves to a heading (GitHub slug rules) or an explicit anchor                                            | all checked files          |
| L3  | A skill named in the slash form `/<prefix>name` exists in the repo                                                     | all checked files          |
| S1  | No destructive shell command in a code block: `rm -r`, `rm -rf`, `git push --force`, `git push -f`, `git reset --hard` | all checked files          |
| W1  | A sentence has at most 25 words; a numbered step at most 20                                                            | prose of all checked files |
| W2  | No word from the banned list (STE and pstack `unslop` rules that a regular expression can check)                       | prose of all checked files |

- **Prose** means text outside frontmatter, code blocks, inline code, tables, headings, HTML
  comments and block quotes. List items are prose.
- **The W1 unit.** A paragraph or a list item is joined into one line first, so a wrapped bullet
  is one text. It is then split into sentences. An item of an ordered list has the 20-word limit;
  all other prose has 25. The counter must be consistent and its cases must be in the selftest.
  It does not have to reproduce the 1,670 measured here.
- **L3 checks the slash form only.** The bare form `x442-name` also matches the repo name
  (`x442-skills`) and handoff IDs. So most of its findings would be false. L1 already covers a
  link to a skill folder.
- **W2 starts small.** The builder reads pstack `unslop` at a pinned commit and keeps only the
  rules that a regular expression can check. Each banned word names its replacement
  ("utilize → use").
- **The allow marker.** A false positive is allowed with `<!-- check-skill: allow W1 -->` on the
  same line or the line before. In a code block the marker is `# check-skill: allow S1`. The
  marker names one rule ID. A bare marker allows nothing.

#### Checked files

The defaults, from `.check-skill.json`:

- include: `skills/**/*.md`, `docs/**/*.md`, `AGENTS.md`, `CONTEXT.md`, `README.md`, and the
  per-tool instruction files.
- exclude: `**/assets/**` and `**/fixtures/**`. These are templates and test data, and they hold
  placeholders and planted findings on purpose.
- An exclude entry that starts with `!` takes a path back in, as in `.gitignore`. This repo's
  config uses `!skills/engineering/initial-project/assets/governance/**`, because the governance
  files are read by agents and must follow the writing rules.

#### The ratchet

`.check-skill.json` at the repo root holds the configuration and the baseline:

```json
{
  "prefix": "x442-",
  "description_max": 600,
  "include": ["skills/**/*.md", "docs/**/*.md", "AGENTS.md", "CONTEXT.md", "README.md"],
  "exclude": ["**/assets/**", "**/fixtures/**", "!skills/engineering/initial-project/assets/governance/**"],
  "baseline": {
    "skills/engineering/setup-handoff/SKILL.md": { "F4": 1, "W1": 105 }
  }
}
```

- The check counts findings per file and per rule. A count above the baseline fails. A file or
  rule absent from the baseline has a baseline of 0. So a new file must be clean.
- **The ratchet works in both directions.** A count below the baseline also fails, with the
  message "lower the baseline — run --update-baseline and stage .check-skill.json". So a fix
  lands together with its lower baseline, and a fixed file cannot get worse again without a
  failure. The check itself never writes the baseline.
- `--update-baseline` rewrites only the `baseline` key, sorted, and drops zero entries. With
  `--staged` it updates only the staged files' entries. The check never writes in any other mode.
- A rename carries its baseline to the new path. `--staged` and `--range` read the renames from
  `git diff -M`.
- On a failure, the output lists every finding of the failing file and rule, as
  `path:line ID message`. A finding in a file that did not get worse is not printed, unless
  `--all-findings` is given.

#### Command

```text
python3 -I check-skill.py [--root DIR] [--staged | --range A..B | --all]
                          [--update-baseline] [--all-findings] [--json]
```

- `--staged` checks the staged version of the staged files (pre-commit). `--range` checks the
  files that the range changed (CI on a branch). `--all` checks every included file.
- Exit codes: 0 pass, 1 a count differs from the baseline, 2 a usage or configuration error.
- With no `.check-skill.json`, the check stops with exit 2 and prints the command that writes a
  first baseline.

#### Wiring in this repo

- `.check-skill.json` with a baseline written from `main` by `--update-baseline`.
- `scripts/husky-pre-commit.local.sh` runs `check-skill.py --staged`.
- `scripts/ci.sh` gains a `check-skill` job that runs `--all`. A new workflow file,
  `.github/workflows/check-skill.yml`, calls it, in the same shape as `standalone.yml`: one file
  per job, `main` only, `ubuntu-latest`.
- The `selftests` job runs `check-skill.selftest.sh`.
- The one real broken link (the missing spec in a dated plan) is fixed, or removed, in this work.

#### Harness

`harness/check-skill-workspace/` follows [docs/harness-structure.md](../../harness-structure.md).
It holds fixture repos, eval cases, and a grader that wraps `verify-check-skill.sh`. The fixtures:

- one clean repo;
- one repo per rule family, each with a planted finding;
- one repo whose baseline allows a finding.

#### The SKILL.md

- When to use:
  - before a commit that adds or changes a skill or a governance doc;
  - when a pre-commit run fails with a check-skill ID;
  - when you set up the check in a repo that authors skills.
- How:
  - the command and the rule table;
  - how to read a failure, and the allow marker;
  - when to update the baseline;
  - how to wire the check into the pre-commit hook of another repo.
- Under the 500-line budget, and clean under its own rules.

### Upstream pins

The builder has network access. Read the Karpathy guidelines at `2c60614`
(`multica-ai/andrej-karpathy-skills`). For pstack, find the commit of the 0.15.50 release in
`cursor/plugins` with `gh api`. Read `pstack/` at that commit, and record the commit in each
attribution line. Use the version tag only if no commit can be found, and say so in the line.

### Part 3 — records

- **An ADR**: tier 0 ratchets every rule against a committed baseline, in both directions. So a
  new rule can start on a repo with existing findings. It takes the next free number at merge
  time. Today that is 0034, because the Gemini legacy work reserves 0032.
- **`CONTEXT.md`**: two terms. "Governance block" is the managed block of coding and writing rules
  in `AGENTS.md`. "Baseline" is the committed count of tier 0 findings per file and per rule.
- **`AGENTS.md`**: a Skill Index row for `check-skill`, and its own governance block in place of
  the `## Coding guidelines` section.
- **`skills/README.md`**: a catalog entry for `check-skill`. The `initial-project` entry mentions
  the governance block.

## Slices

Each slice ends with a check that can fail.

1. **check-skill core.** `check-skill.py` with every rule, the ratchet and the command.
   `check-skill.selftest.sh` plants one finding per rule and sees each one fail. It also checks
   that a baseline allows an old finding and blocks a new one.
2. **Wiring here.** The first baseline, the pre-commit line, the CI job and the workflow job.
   Fix the real broken link. Verify: a staged long sentence in a new doc fails the commit.
3. **Harness.** The workspace, fixtures, cases and grader. Verify: the harness runs green and a
   broken fixture makes its case fail.
4. **Governance payload.** The seven files, `payload.version`, and the row in
   `verify-payload-version.sh`. Verify: `check-skill.py --all` passes with no baseline entry for
   the governance files. (The `!` entry puts them in scope.) A test holds `agents-block.md` under
   80 lines.
5. **initial-project installer, steps and verifier.** `install-governance.sh` and its selftest,
   the new step 1, the upgrade path and the verifier checks. Verify these cases:
   - a fresh install;
   - an upgrade from the old section, refused without the flag;
   - a stale stamp, and a hand-edited block;
   - a second run that changes nothing.
6. **Harness updates.** `initial-project-workspace` fixtures and the two new cases;
   `agents-md-blocks-workspace` with the sixth writer. Verify: both graders pass, and a fixture
   with a broken block makes its case fail.
7. **Dogfood and records.** This repo's `AGENTS.md` gets the block. ADR 0034, `CONTEXT.md`,
   the Skill Index and the catalog.

Merge gate: `pnpm run ci` and `pnpm run ci:linux` pass.

## Left to the builder

- The exact short forms in the governance block, inside the 80-line budget.
- The words of the four principle files and the writing rules, adapted with attribution.
- The W2 word list, from STE and pstack `unslop`, limited to what a regular expression can check.
- The sentence splitter. It must handle abbreviations ("e.g.", "i.e."), version numbers and
  inline code without false splits. The selftest holds the cases.
- The harness case list.

## Calls I made (for the owner to check)

- The writing rules (W1, W2) cover plans and specs too, because D3 names them. A new plan from the
  plan skill must have no sentence over 25 words. If that costs too much, the fix is an `exclude`
  entry in `.check-skill.json`, not a code change.
- The principle files are copied into each repo, not inlined.
- The check runs from the skill folder in this version. Other repos' CI waits for tier 1.
- Every rule uses the ratchet. There is no separate "hard" rule. The frontmatter rules start at a
  baseline of 0 on every skill, so in practice they are hard.
- `check-skill` starts as `beta`.
- The ratchet works in both directions: a fix must lower the baseline in the same commit. This
  adds one step to every fix, and it is the only way to keep a fixed file fixed without a gate
  that writes files.
- `initial-project` gains an installer script for the block. It is no longer markdown-only. The
  reason: a fixed template is what makes the version stamp and the drift warning true.
- L3 checks only the `/x442-name` form.
