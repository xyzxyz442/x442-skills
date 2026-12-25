---
name: x442-check-skill
description: >-
  Use when committing a change that adds or edits a skill or a governance doc, when a pre-commit
  run fails with a check-skill ID such as W1 or F2, or when you set up the skill lint in a repo
  that authors skills. Runs a no-LLM check of frontmatter, links, emoji, destructive commands and
  sentence length against a two-way baseline. Also grades the harness of a skill and, on request,
  measures what a skill changes — "does this skill help", "a/b this skill". Chains after
  setup-project-tooling.
---

# check-skill

A no-LLM lint for agent skills and docs. One Python script (`check-skill.py`, standard library
only) reads the markdown files that a repo lists in `.check-skill.json`. It applies eleven rules
and compares the finding counts with a committed baseline.

The check is tier 0 of the skill governance design. It is fast, offline and exact, so it can run
at pre-commit. [Tier 1](#tier-1--grade-the-harness) proves the graders of a skill, with no LLM.
[Tier 2](#tier-2--measure-a-skill) measures a skill with real agent sessions, and only on request. See the [design spec](../../../docs/superpowers/specs/2026-12-08-governance-check-skill-design.md)
for the reasons behind each rule.

In this file, `SKILL_DIR` means the folder that holds this `SKILL.md`. The scripts live in
`SKILL_DIR/scripts/`.

## When to use

- Before a commit that adds or changes a skill or a governance doc.
- When a pre-commit run fails with a check-skill ID (`F1` to `W2`) and you must read the failure.
- When you set up the check in a repo that authors skills.
- When a fix lowers a finding count and the check asks you to lower the baseline.
- When you add or change a harness workspace for a skill, and want to know that its graders work.
- When the person asks if a skill helps an agent.

A repo that has no `AGENTS.md` yet starts with [initial-project](../initial-project/SKILL.md).
A repo that has no commit hooks yet starts with
[setup-project-tooling](../setup-project-tooling/SKILL.md).

## The command

```text
python3 -I SKILL_DIR/scripts/check-skill.py [--root DIR] [--staged | --range A..B | --all]
                                            [--update-baseline] [--all-findings] [--json]
```

Always run the script as `python3 -I`, so that a file in the working directory cannot replace a
standard module.

- `--staged` checks the staged version of the staged files. Use it at pre-commit. An edit that
  you did not stage is not checked.
- `--range A..B` checks the files that the range changed, as they are at `B`. Use it in CI on a
  branch.
- `--all` checks every tracked file that the config includes. It is the default mode. It skips an
  untracked file, because CI checks a clean clone that does not have one.
- `--all-findings` also prints the findings of a file that passes.
- `--json` prints one JSON document instead of text. The key `result` is `pass` or `fail`. The key
  `files` maps a path to its rules. Each rule has a `count`, a `baseline`, a `status` (`ok`, `rose`
  or `fell`) and a list of findings. The key `stale_renames` lists each rename whose old
  path still has a baseline entry.
- `--root DIR` names the repo root. It defaults to the git top level of the current folder.

Exit codes: 0 means pass. 1 means a count differs from the baseline. 2 means a usage or
configuration error, such as a missing `.check-skill.json`.

The check never writes a file. Only `--update-baseline` writes. It rewrites `.check-skill.json`
with two-space indent, keeps every key except `baseline`, and replaces `baseline`. It creates the
file with the default settings when the file is missing.

In `--staged` and `--range` mode, a rename or a delete of a file in scope can break links in files
outside the diff. The check then prints a note on stderr and also runs the link rules (L1 to L3)
over every other file in scope. Only those rules count for those files, and `--update-baseline`
does not change their entries. A heading change can also break an anchor in another file, and these
modes do not see it. Run `--all` before you push.

### The config

`.check-skill.json` sits at the repo root. Every key has a default.

| Key               | Meaning                                                                              |
| ----------------- | ------------------------------------------------------------------------------------ |
| `prefix`          | The text before a skill folder name in its `name`. Default is empty.                 |
| `description_max` | The `description` limit in characters. Default 600. The cap never goes above 1,536.  |
| `include`         | Globs of the files to check. Default `skills/**/*.md`, `docs/**/*.md` and root docs. |
| `exclude`         | Globs to leave out. Default `**/assets/**` and `**/fixtures/**`.                     |
| `baseline`        | A map from a path to a map from a rule ID to its allowed count. See the baseline.    |

An `exclude` entry that starts with `!` takes matching paths back in, as in `.gitignore`.
Entries apply in order.

## The rules

Each finding names a rule ID. This table is the lookup for that ID.

| ID  | Rule                                                                        | Applies to                 |
| --- | --------------------------------------------------------------------------- | -------------------------- |
| F1  | `name` is the configured prefix plus the folder name                        | `SKILL.md` frontmatter     |
| F2  | No `:` in any frontmatter value                                             | `SKILL.md` frontmatter     |
| F3  | `description` has at most 600 characters (configurable), never above 1,536  | `SKILL.md` frontmatter     |
| F4  | The `SKILL.md` body has at most 500 lines                                   | `SKILL.md`                 |
| E1  | No emoji outside inline code and code blocks                                | all checked files          |
| L1  | A relative link resolves to a file or folder                                | all checked files          |
| L2  | A `#anchor` resolves to a heading (GitHub slug rules) or an explicit anchor | all checked files          |
| L3  | A skill named in the slash form `/<prefix>name` exists in the repo          | all checked files          |
| S1  | No destructive shell command in a code block                                | all checked files          |
| W1  | A sentence has at most 25 words, and a numbered step at most 20             | prose of all checked files |
| W2  | No word or phrase from the `BANNED` table in `check-skill.py`               | prose of all checked files |

Notes on the rules:

- **Prose** is the text outside frontmatter, code blocks, inline code, tables, headings, HTML
  comments and block quotes. List items are prose.
- **W1 unit.** The check joins a paragraph or a list item into one line, then splits it into
  sentences. A second paragraph inside an ordered list item is ordinary prose, so its limit is 25.
- **W2 list.** Each banned word has a replacement, and the finding message names it. To add a
  word, add one entry to `BANNED` in `check-skill.py`.
- **S1 commands.** The rule flags `rm -r` and `rm -rf`, `git push --force` and `git push -f`,
  and `git reset --hard`. It also flags `git rm -r --cached`, because that line contains `rm -r`.
  The allow marker can permit a line that is safe.
- **L3 form.** The rule checks only the slash form, such as `/x442-check-skill`. The bare name
  also matches the repo name and other IDs, so it would give false findings.

## Read a failure

On a failure, the output lists every finding of the failing file and rule:

```text
skills/acme-tool/SKILL.md:7 W1 sentence of 31 words (limit 25) (changed line)
skills/acme-tool/SKILL.md W1 count 4, baseline 3 — rose
check-skill: 12 files, 1 failing
```

- A finding line has the form `path:line ID message`. The line number is 1-based.
- In a rule that rose, a finding on a line that the diff changed ends with `(changed line)`. The
  diff is against HEAD for `--all` and `--staged`, and against `A` for `--range A..B`. Look there
  first: the new finding is usually one of them.
- A count line says `rose` when the count is above the baseline. Fix a finding, or allow one
  that is a false positive. Do not raise the baseline to hide it.
- A count line says `fell` when the count is below the baseline. The fix is good. Lower the
  baseline to lock it in, as the next section says.
- A finding in a file that did not get worse is not printed, unless you pass `--all-findings`.
- Exit 2 prints one line on stderr. For a missing config it names the command that writes one.

## The allow marker

A false positive is allowed with a marker on the finding's line or on the line before it.

In prose, the marker is an HTML comment:

```text
<!-- check-skill: allow W1 -->
```

In a code block or in frontmatter, the marker follows a `#`:

```bash
git reset --hard HEAD~1 # check-skill: allow S1
```

- A marker names one rule ID and allows that rule only. A bare marker allows nothing.
- A marker two lines above a finding does not reach it.
- Use a marker for a real false positive, such as a destructive command that the text warns
  against. Do not use one to skip a rule.

## The baseline

The baseline is the committed count of findings per file and per rule. A path or rule that is
not in the baseline has a baseline of 0, so a new file must be clean.

The ratchet works in both directions:

- A count above the baseline fails, so a file cannot get worse.
- A count below the baseline also fails. The message tells you to lower the baseline with
  `--update-baseline` and to stage `.check-skill.json`. So a fix lands with its lower baseline,
  and a fixed file cannot get worse again without a failure.

Run `--update-baseline` in these cases only:

1. You fixed findings, and the check says `fell`.
2. You adopt the check in a repo that has old findings, to write the first baseline.
3. You renamed a file that has a baseline entry.

Then stage `.check-skill.json` with the commit.

- `--all --update-baseline` rebuilds the whole baseline from the current counts.
- `--staged --update-baseline` updates only the entries of the staged files.
- `--update-baseline` does not work with `--range`.
- The command writes the `baseline` key sorted and drops entries with a count of 0.
- The command accepts a rise without a refusal. It prints one `accepted rise: PATH RULE OLD -> NEW`
  line for each (file, rule) whose count grew, then a total. Read these lines before you stage.
  A file that you did not mean to change shows here.
- Every failure message prints the exact command for the mode in use, with the script path from
  the repo root.
- Write `.check-skill.json` with your `prefix` first, then run `--all --update-baseline`. With no
  config, the command writes the defaults with an empty prefix. F1 then counts a false finding
  for each skill, so set the prefix and write the baseline again.

A rename of a file that has a baseline entry makes `--staged` fail. The message starts with
`baseline names the old path OLD` and tells you to run `--update-baseline` and stage the config.
The failure stays until `--staged --update-baseline` moves the entry and you stage
`.check-skill.json`.

## Wire it into pre-commit

[setup-project-tooling](../setup-project-tooling/SKILL.md) owns the pre-commit hook point.
`scripts/husky.sh` runs `scripts/husky-pre-commit.local.sh` before lint-staged. A non-zero exit
from that file stops the commit. The file must be executable.

1. Run `/x442-setup-project-tooling` if the repo has no `scripts/husky.sh` yet.
2. Write `.check-skill.json` with `prefix` and any `include` or `exclude` globs, then run `--all --update-baseline`.
3. Add the check to `scripts/husky-pre-commit.local.sh`, and commit both files.

```bash
echo "husky: check-skill"
python3 -I SKILL_DIR/scripts/check-skill.py --staged || exit 1
```

Use the path of the installed skill folder for `SKILL_DIR`. In CI on `main`, run
`python3 -I SKILL_DIR/scripts/check-skill.py --all`. On a branch, run it with `--range BASE..HEAD`.

## Verify the wiring

`verify-check-skill.sh` is read-only. It never writes the baseline and never calls an LLM.

```bash
bash SKILL_DIR/scripts/verify-check-skill.sh [REPO] [--json]
```

It prints `[PASS]`, `[warn]` and `[FAIL]` lines, then `Summary: N passed, M warnings, K failed`.
It exits non-zero on any `[FAIL]`. With `--json` it prints every finding with a stable ID:

| ID               | Result                                                                 |
| ---------------- | ---------------------------------------------------------------------- |
| `config.present` | FAIL when `.check-skill.json` is absent                                |
| `check.clean`    | One FAIL for each failing (file, rule), a pass when the check is clean |
| `check.clean`    | A warning, "check skipped", when `.check-skill.json` is absent         |
| `hook.wired`     | A warning when no hook file calls `check-skill.py`                     |

## Tier 1 — grade the harness

A skill repo keeps one workspace for each skill in `harness/NAME-workspace/`. A workspace holds
`evals/evals.json`, `fixtures/` and `grade.py`. The shared library is in `SKILL_DIR/scripts/harness/`.
Tier 1 starts no LLM.

```bash
python3 -I SKILL_DIR/scripts/harness/run-evals.py [--root DIR] [--workspace NAME] [--out DIR]
```

- A `post-state`, `precondition` or `behavioral` case must pass every expectation.
- A `pre-state` case is an input for an agent. It is graded untouched and must fail at least one
  expectation. A message `passes untouched` means that its label or its grader is wrong.
- A grader that runs the installer itself makes a `behavioral` case, not a `pre-state` case.

| Module            | Purpose                                                                        |
| ----------------- | ------------------------------------------------------------------------------ |
| `grade_common.py` | Assertions, the verifier wrapper, git isolation and the CLI of each `grade.py` |
| `run-evals.py`    | Grades every case of every workspace                                           |
| `aggregate.py`    | Rolls the `grading.json` files of an iteration into `benchmark.json` and `.md` |
| `reorg.py`        | Puts raw run folders into the layout that `aggregate.py` reads                 |
| `ab-eval.py`      | Plans, runs and grades tier 2                                                  |

## Tier 2 — measure a skill

`ab-eval.py` runs the `pre-state` cases of a workspace with and without the skill. It uses
[`claude plugin eval`](https://code.claude.com/docs/en/plugin-evals), so it needs Claude Code. In
another tool, say that tier 2 is not available there.

1. Print the plan. It starts no session.

   ```bash
   python3 -I SKILL_DIR/scripts/harness/ab-eval.py NAME-workspace [--case ID] [--runs N] [--one-arm]
   ```

2. Write the preregistration in the `ab` key of `evals.json`, and commit it.
3. Show the person the number of sessions and the estimate. Wait for a yes.
4. Prove the setup with one session: `--case ID --one-arm --run --max-cost USD`.
5. Ask again, then run the pilot: every case, both arms, one run.
6. Ask again before `--runs 3`. The script refuses more than 3.

The USD figure is the list price of the tokens. On a subscription the sessions count against the plan
limits and no bill follows. State this when you ask.

| Field of `ab`                  | Meaning                                                               |
| ------------------------------ | --------------------------------------------------------------------- |
| `model`                        | The model of every session                                            |
| `session_estimate_usd`         | The measured cost of one session                                      |
| `bars`                         | `with_skill_all` is the lowest rate, `shared_delta` the lowest gain   |
| `decisions`                    | What you do for each outcome: `met`, `with_low`, `delta_low`          |
| `stop`                         | The conditions that end the work early                                |
| `skill_only`                   | The expectations that only a reader of the skill can meet             |
| `copy`                         | Files to place in the workspace, from a repo path to a workspace path |
| `max_turns`, `timeout_seconds` | The limits of a session. The defaults are 60 and 900                  |

A shared check is fair only when the prompt tells both arms where the result goes. Without that, the
delta measures a convention of the skill and not the work.

A `grade.py` that runs code from the workspace runs it on your machine, outside the sandbox of the
session. Read that code first, or let the grader only read files.

Read the result in this order:

- `partial` or a `PROBLEM` line: there is no verdict, and the next arm does not start. Fix the cause
  before another run.
- `skill opened`: when no session opened the skill, the run says nothing about its body. The script
  reports a `PROBLEM`. Fix the `description` first.
- `shared checks`: the delta that the bar applies to. `all checks` favours the skill, because the other
  arm cannot know the conventions of the skill.

Results go to `harness/NAME-workspace/iterations/iteration-N/`. Commit `ab.json`, `benchmark.json`,
`benchmark.md`, each `grading.json` and `timing.json`, and your `analyst_notes.md`. The `outputs/`
folders stay out of git. Read each `grading.json` first, because its evidence can quote a file that the
agent linked to. One run for each arm shows a direction, not a proof.

## What this skill does not cover

- A test that a description fires on the right prompts, a pressure test, and an LLM judge.
- A copy of the check inside another repo. Other repos run it from the installed skill folder.
- A check of handoff docs on a board.

The [tier 0 design](../../../docs/superpowers/specs/2026-12-08-governance-check-skill-design.md) and
the [tier 1 and 2 design](../../../docs/superpowers/specs/2026-12-24-check-skill-tiers-1-2-design.md)
give the reasons.
