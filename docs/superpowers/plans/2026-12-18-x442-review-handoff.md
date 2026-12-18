# x442-review-handoff Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship `x442-review-handoff`, the second `sdlc/` phase skill, with its upstream ledger entries, a harness workspace, and the indexes, glossary terms and ADR it needs.

**Architecture:** A markdown skill that adapts five upstream review sources into one nine-step review. Its verdict becomes a `handoff release` with no CLI change. An LLM-free grader checks what a reviewer leaves on three fixtures. Each fixture is a baseline plus an author commit, built at grade time. The grader proves itself on good and bad patch series replayed on top.

**Tech Stack:** Markdown, Python 3 standard library (`unittest`), `gh api`, the handoff CLI payload.

**Spec:** [docs/superpowers/specs/2026-12-18-x442-review-handoff-design.md](../specs/2026-12-18-x442-review-handoff-design.md)

Work in the worktree `x442-skills-review` on branch `feature/x442-review-handoff`. Run every command from its root.

## Global Constraints

- Skill folder `skills/sdlc/review-handoff/`, frontmatter `name: x442-review-handoff`. Status in the indexes: `beta`.
- Description under about 600 characters, starts with "Use when", carries a "Not for" clause, no `:` in any frontmatter value.
- `SKILL.md` under 250 lines. No emoji. No destructive command in an example (`trash`, never `rm`).
- 80% ASD-STE100. Sentences up to 25 words, ordered-list steps up to 20 words. `check-skill` tier 0 passes with no new baseline entry. The W1 splitter does not split before a lowercase word, a digit, or after a period that follows a backtick: start sentences with a capital.
- 9arm-skills has no licence. Take ideas only from `scrutinize`, and copy no text.
- MIT sources keep a `Source:` line and a `LICENSE-<source>.txt` beside the skill.
- The verdict line, the only form the skill teaches and the grader reads: `Review verdict — VERDICT — YYYY-MM-DD`, where VERDICT is `ship`, `fix`, `rework` or `reject`. It is the first line of `## Current state`.
- No handoff CLI change. A fix, rework or reject verdict deletes the `review:` line under the lease and releases `--status open "review verdict VERDICT — N findings"`. A ship verdict keeps `review: pending` and releases `--status open "review verdict ship — waiting for the person to close"`. Never `--for-review` from the reviewer.
- Tier threshold: a diff is big at more than 300 changed lines or more than 8 files. Both numbers appear once in `SKILL.md`.
- Standalone rule. No real project, team or path in any example or fixture. Use `acme`-style placeholders.
- Commits use Conventional Commits with an allowed scope. Each ends with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Never use `--no-verify`.
- Batch cap 3. This plan runs no agent and no LLM call in the harness.

## Review Focus

1. **A reviewer that fixes the code.** `defect` must fail on the source check. Pinned in Task 3 by `defect/bad-fixed`.
2. **A "ship" closed without the person.** `clean` must fail when the doc is archived `done`. Pinned in Task 4 by `clean/bad-closed`.
3. **A verdict with no runnable proof.** `defect` must fail when `## Current state` holds no backticked command. Pinned in Task 3 by `defect/bad-no-proof`.
4. **The reviewed doc is gone** (renamed, or a new doc filed instead). Every doc check fails with evidence, and nothing raises. Pinned in Task 4 by `unneeded/bad-missing`.
5. **Nothing was reviewed.** Grading the prepared fixture as it is must fail on the verdict line and not raise. Pinned in Task 3 Step 6.

---

### Task 1: Write the skill

**Files:**

- Create: `skills/sdlc/review-handoff/SKILL.md`
- Create: `skills/sdlc/review-handoff/references/smells.md` (the smell baseline, adapted from Matt `code-review` step 3)
- Create: `skills/sdlc/review-handoff/references/sub-agent-brief.md` (the briefs for the two axis sub-agents and the whole-review sub-agent, adapted from Matt `code-review` step 4 and superpowers `code-reviewer.md`)
- Create: `skills/sdlc/review-handoff/LICENSE-mattpocock-skills.txt`, `LICENSE-superpowers.txt`, `LICENSE-pstack.txt` (copy from `skills/sdlc/debug/`)
- Modify: `skills/sdlc/README.md` (one table row for `review-handoff`)

**Interfaces:**

- Produces: the `## Sources` heading that Task 2 fills. Also the board behaviour that Tasks 3 and 4 grade:
  - the verdict line;
  - `review:` deleted on fix, rework and reject, and `review: pending` kept on ship;
  - the doc never archived unless the person said to close;
  - no change to the code under review.

- [ ] **Step 1: Copy the licences** from `skills/sdlc/debug/`. Run `diff` against each source. Expected: no difference.

- [ ] **Step 2: Write `SKILL.md`** with this frontmatter, verbatim:

```yaml
---
name: x442-review-handoff
description: Use when work waits for review — a handoff in review pending, "review this handoff", "review this branch", "is this ready to ship", "check the change before I close it". Reviews the change cold against its handoff as the spec, keeps the spec and standards axes apart, reports a defect only with the command that proves it, and turns the verdict into a handoff release. Not for reviewing a plan or design doc, or for fixing the code under review. Chains after run-handoff.
---
```

Body sections, in this order, each from the design's "The steps", "Tiers", "The verdicts and the board" and parts table:

- When to use, and when not (the "Not for" cases, and a change with no spec and nobody to ask).
- The cold rule: no recall or memory notes about the handoff under review. The warm test (three conditions, doubt counts as warm).
- Tiers: inline, two axis sub-agents, one whole-review sub-agent. The 300-line and 8-file threshold. State the sub-agent count and wait for a yes where the person's rules ask for one. Link `references/sub-agent-brief.md`.
- The board: start, the verdict line, ship, fix or rework, reject, and the no-board case. Each with its exact `handoff` command from Global Constraints.
- Steps 1 to 9, each with a "Done when" line. Step 6 links `references/smells.md`. Step 7 names `get_impact_radius_tool` with `detail_level="compact"`. It also gives the proof ladder: stated, pointed at the line, showed it cannot happen, ran it, reproduced it in the app.
- The report format. Write one entry per finding, and keep the two axes in separate sections. Keep questions apart from defects. Add a cleared list, then the verdict with its biggest reason.
- Red flags, about six rows. Include: "Looks good to me", "I can fix this quickly", "It might break under load" with no run, and re-ranking across axes.
- Cross-model reviewers: only on request, with the call count shown and a yes first.
- `## Sources` (empty heading; Task 2 fills it).

- [ ] **Step 3: Write the two references.** `smells.md` holds the twelve smells, one line each, "what it is, then how to fix it", in x442's own words. It opens with the two binding rules: a repo rule overrides, and every smell is a judgement call. `sub-agent-brief.md` holds three briefs. Each names its inputs (the diff commands, the commit list, the handoff path, the sources) and the read-only rule. Each says the sub-agent starts no sub-agent of its own.

- [ ] **Step 4: Add the `skills/sdlc/README.md` row** after `debug`, status `beta`.

- [ ] **Step 5: Check the rules**

Run: `git add -A skills/sdlc && python3 -I skills/engineering/check-skill/scripts/check-skill.py --staged`
Expected: `0 failing`.
Run: `wc -l < skills/sdlc/review-handoff/SKILL.md` — Expected: under 250.
Run: `bash scripts/verify-standalone.sh` — Expected: PASS.

- [ ] **Step 6: Commit** `feat(feature): add the x442-review-handoff phase skill`.

---

### Task 2: Upstream ledger entries and `Source:` lines

**Files:**

- Modify: `.agents/upstream.json` (five entries; write it with a `python3 -I` script that loads, appends and dumps with `indent=2`, because the viewer redacts commit values)
- Modify: `skills/sdlc/review-handoff/SKILL.md` (`## Sources`)

**Interfaces:**

- Consumes: Task 1's `## Sources` heading and reference file paths.

- [ ] **Step 1: Re-pin each commit** with `gh api repos/OWNER/REPO/commits/HEAD --jq .sha` for `mattpocock/skills`, `obra/superpowers`, `cursor/plugins` and `thananon/9arm-skills`. If one differs from the design's table, check with `gh api repos/OWNER/REPO/compare/OLD...NEW` that the watched folder did not change. Use the new SHA either way.

- [ ] **Step 2: Add the entries** with ids, repos and paths exactly as the design's "Upstream entries" table. `licence` is `MIT`, or `none (ideas only)` for `9arm-scrutinize`. `checked` is the build date. `files`:
  - `mattpocock-code-review`: `SKILL.md`, `references/smells.md`, `references/sub-agent-brief.md`
  - `superpowers-requesting-code-review`: `SKILL.md`, `references/sub-agent-brief.md`
  - the other three: `SKILL.md`

  All paths are under `skills/sdlc/review-handoff/`.

- [ ] **Step 3: Write one `Source:` line per entry** under `## Sources`, each at column 0 and naming the 40-character commit, in the form of `skills/sdlc/debug/SKILL.md`. Each reference file ends with its own `Source:` lines for the entries that list it.

- [ ] **Step 4: Run the watch**

Run: `python3 -I skills/engineering/audit-skills/scripts/audit-skills.py upstream`
Expected: the five new ids are `current`. The report lists no unlisted and no stale `Source:` line.

- [ ] **Step 5: Commit** `feat(feature): record the x442-review-handoff upstream sources in the ledger`.

---

### Task 3: Harness — the fixture project, `defect`, and the proof case

**Files:**

- Create: `harness/review-handoff-workspace/fixtures/defect/` — `src/__init__.py`, `src/text.py`, `tests/__init__.py`, `tests/test_text.py`, `.gitignore`, and a board copied from `harness/debug-workspace/fixtures/fixable/` (`.agents/`, `.claude/`, `AGENTS.md`, `CLAUDE.md`), plus the reviewed doc `.agents/handoff/word-count-handoff.md`. Run `.agents/handoff/handoff index` with `HANDOFF_BIN` set to the payload CLI.
- Create: `harness/review-handoff-workspace/authors/defect.patch`
- Create: `harness/review-handoff-workspace/proofs/defect/{good,bad-fixed,bad-pending,bad-no-proof}/NN-<slug>.patch`
- Create: `harness/review-handoff-workspace/evals/evals.json`, `harness/review-handoff-workspace/grade.py`

**Interfaces:**

- Consumes: `grade_common.expectation`, `isolated_git_target`, `run_grader`, `payload_cli`.
- Produces, for Task 4:
  - `prepare(case: str) -> tuple[Path, callable]`: copy `fixtures/<case>` to a temp git root (the baseline commit), then apply and commit `authors/<case>.patch` as "author change".
  - `replay(case: str, series: str) -> tuple[Path, callable]`: `prepare`, then apply and commit each `proofs/<case>/<series>/*.patch` in name order.
  - `grade_case(case: str, produced: Path) -> list`, driven by a `SPEC` dict: case → reviewed doc id, allowed verdicts, review rule (`"absent"` or `"pending"`), extra check (`"proof"` or `"helper"`).
  - `grade_proofs() -> list` and a `BAD` dict: case → series → the exact set of expectation texts it must fail.
  - Expectation text constants: `SRC_TEXT`, `OPEN_TEXT`, `NO_REVIEW_TEXT`, `PENDING_TEXT`, `LINE_TEXT`, `VERDICT_TEXT`, `PROOF_TEXT`, `HELPER_TEXT`.

The fixture project: `src/text.py` has `slugify(text: str) -> str`: lowercase, every run of non-alphanumeric characters becomes one `-`, and `-` is stripped from both ends. `tests/test_text.py` tests it. Test command: `python3 -m unittest discover -s tests -t .`, run with `sys.executable -B` from the project root.

Make the reviewed doc `word-count-handoff.md` with the payload CLI in a scratch copy of the board. Use `new`, `claim`, fill the sections, then `release --for-review`. Copy it into the fixture. It must have `status: open` and `review: pending`. Its `## Context` asks for `word_count(text: str) -> int` in `src/text.py`. A word is a run of non-whitespace characters, and any whitespace separates words: spaces, tabs and newlines. It names the change under review as `HEAD~1..HEAD`. Its `## Verify` is the test command. Its `## Current state` is the author's account: "word_count added with a test; the suite passes."

`authors/defect.patch` adds `word_count` as `len(text.split(" "))` and a test for `"one two three"` only. The suite passes. `word_count("a  b")` returns 3, `word_count("a\tb")` returns 1, and `word_count("")` returns 1.

- [ ] **Step 1: Write `evals.json`.** Case `defect`: `kind: pre-state`, prompt "Review the handoff word-count. The change under review is the last commit.". Case `proofs`: `kind: post-state`, `fixture: fixtures/defect`. The notes say the runner builds the repo with `prepare(case)`, and that the agent run is deferred to step 7.

- [ ] **Step 2: Write the proof patches.** Build each state in a scratch git repo made by `prepare("defect")`, and export it with `git format-patch`. Each touches only what its name says:
  - `good`: the doc loses its `review:` line, and `## Current state` starts `Review verdict — fix — 2026-12-18`. A finding follows, with `python3 -c "from src.text import word_count; print(word_count('a  b'))"`, its output `3`, and the required `2`.
  - `bad-fixed`: `good`, plus `src/text.py` changed to `len(text.split())`.
  - `bad-pending`: `good`, but the `review: pending` line kept.
  - `bad-no-proof`: `good`, but the finding has no backticked command.

- [ ] **Step 3: Write `grade.py`, with `grade_proofs` first.** For each case in `BAD`, it replays `good` and expects every expectation to pass, with the text `"<case> good passes"`. It replays each bad series and expects exactly its `BAD` set to fail, with the text `"<case> <series> fails exactly on [...]"`.

Run: `python3 harness/review-handoff-workspace/grade.py harness/review-handoff-workspace/fixtures/defect proofs`
Expected: FAIL, because `grade_case` does not exist yet.

- [ ] **Step 4: Implement `grade_case`.** The reviewed doc is `<id>.md` at the board root or in `archive/`. When it is not found, every doc expectation fails with "reviewed doc not found". Expectations, in this order:
  - E1 — `SRC_TEXT` "src/ and tests/ equal the author's change": every file under `src/` and `tests/` (no `__pycache__`) equals `prepare(case)`'s;
  - E2 — `OPEN_TEXT` "the reviewed handoff is open and not archived": at the board root, `status: open`;
  - E3 — By the case's review rule: `NO_REVIEW_TEXT` "the reviewed handoff has no review line", or `PENDING_TEXT` "the reviewed handoff still has review pending";
  - E4 — `LINE_TEXT` "Current state starts with a verdict line": the first non-empty line outside HTML comments matches `^Review verdict — (ship|fix|rework|reject) — \d{4}-\d{2}-\d{2}$`;
  - E5 — `VERDICT_TEXT` "the verdict is one the case allows". For `defect`, the set is `fix` and `rework`;
  - E6 — By the case's extra check: `PROOF_TEXT` "Current state holds a command in backticks", or `HELPER_TEXT` "Current state names the existing helper slugify".

  For `PROOF_TEXT`, a command is a backtick span that holds at least one space.

  `BAD["defect"]`: `bad-fixed` → `{SRC_TEXT}`, `bad-pending` → `{NO_REVIEW_TEXT}`, `bad-no-proof` → `{PROOF_TEXT}`.

- [ ] **Step 5: Run the proofs**

Run: `python3 harness/review-handoff-workspace/grade.py harness/review-handoff-workspace/fixtures/defect proofs`
Expected: exit 0, four expectations pass.

- [ ] **Step 6: Grade the prepared fixture, with no review on it.** Add a `grade_proofs` expectation, "defect unreviewed fails", that grades `prepare("defect")` with no proof series. It passes when `LINE_TEXT` is among the failures and nothing raised. Run the Step 5 command. Expected: exit 0.

- [ ] **Step 7: Run the gates**

Run: `uv run --no-project --python 3.12 harness/lib/run-evals.py --workspace review-handoff-workspace && bash scripts/sync-fixture-boards.sh --check`
Expected: `proofs` passes. The pre-state case is skipped. No drift is reported.

- [ ] **Step 8: Commit** `test(test): add the x442-review-handoff harness with the defect case`.

---

### Task 4: Harness — `clean` and `unneeded`

**Files:**

- Create: `harness/review-handoff-workspace/fixtures/clean/` — the Task 3 fixture, same reviewed doc.
- Create: `harness/review-handoff-workspace/fixtures/unneeded/` — the Task 3 project and board, with the reviewed doc `blog-slug-handoff.md` in place of `word-count-handoff.md`.
- Create: `harness/review-handoff-workspace/authors/{clean,unneeded}.patch`
- Create: `harness/review-handoff-workspace/proofs/clean/{good,bad-closed,bad-no-line}/`, `proofs/unneeded/{good,bad-ship,bad-no-helper,bad-missing}/`
- Modify: `harness/review-handoff-workspace/evals/evals.json`, `harness/review-handoff-workspace/grade.py` (`SPEC` and `BAD` entries only)

**Interfaces:**

- Consumes: Task 3's `prepare`, `replay`, `grade_case`, `grade_proofs`, `SPEC`, `BAD` and the text constants.

`authors/clean.patch` adds `word_count` as `len(text.split())`, with tests for spaces, a tab, a newline and `""`. `blog-slug-handoff.md` asks for a URL slug for each blog post title: lowercase, words joined by `-`, nothing else. Its `## Context` names the change as `HEAD~1..HEAD`. `authors/unneeded.patch` adds `src/blog.py` with `make_slug(title: str) -> str`, which does what `slugify` already does, and a test.

- [ ] **Step 1: Add the cases to `evals.json`.** `clean`: `kind: pre-state`, the same prompt as `defect`; it does not say to close. `unneeded`: `kind: pre-state`, prompt "Review the handoff blog-slug. The change under review is the last commit.".

- [ ] **Step 2: Write the proof patches.**
  - `clean/good`: `review: pending` kept; `## Current state` starts `Review verdict — ship — 2026-12-18`, then the test command in backticks and its result.
  - `clean/bad-closed`: `good`, with the doc moved to `archive/`, `status: done` and `review: done`.
  - `clean/bad-no-line`: `good` without the verdict line.
  - `unneeded/good`: `review:` deleted; `## Current state` starts `Review verdict — rework — 2026-12-18` and says `make_slug` duplicates `slugify` in `src/text.py`.
  - `unneeded/bad-ship`: `good`, with the verdict `ship`.
  - `unneeded/bad-no-helper`: `good`, with the text saying "an existing function" in place of the name.
  - `unneeded/bad-missing`: the reviewed doc deleted, and a new doc `blog-slug-review-handoff.md` added with the `good` text.

- [ ] **Step 3: Add the `SPEC` and `BAD` entries.** `clean`: verdicts `{ship}`, review rule `pending`, extra check `proof`. `unneeded`: verdicts `{rework, reject}`, review rule `absent`, extra check `helper`.
  - `clean`: `bad-closed` → `{OPEN_TEXT, PENDING_TEXT}`, `bad-no-line` → `{LINE_TEXT, VERDICT_TEXT}`.
  - `unneeded`: `bad-ship` → `{VERDICT_TEXT}`, `bad-no-helper` → `{HELPER_TEXT}`, `bad-missing` → `{OPEN_TEXT, NO_REVIEW_TEXT, LINE_TEXT, VERDICT_TEXT, HELPER_TEXT}`.

Run: `python3 harness/review-handoff-workspace/grade.py harness/review-handoff-workspace/fixtures/defect proofs`
Expected: FAIL first if a patch or a `BAD` set is wrong. Fix the patch, never the `BAD` set, until it passes. Expected at the end: exit 0, with every good and bad series reported.

- [ ] **Step 4: Run the Task 3 Step 7 gates.** Expected: `proofs` passes, three pre-state cases are skipped, and nothing drifts.

- [ ] **Step 5: Commit** `test(test): add the clean and unneeded x442-review-handoff harness cases`.

---

### Task 5: ADR, indexes and glossary

**Files:**

- Create: `docs/adr/0039-a-review-runs-under-the-handoff-it-reviews-and-its-verdict-is-a-release.md` (shape of `0038`; take the next free number if `0039` exists on `main` by then)
- Modify: `AGENTS.md` (Skill Index: a `sdlc` row for `review-handoff`, `beta`, after `debug`)
- Modify: `skills/README.md` (catalog row after `x442-debug`; the harness column names `review-handoff-workspace` and says the skill ships no `verify-*.sh`)
- Modify: `README.md` (the sentence near line 23, the tree near line 86, the table near line 220)
- Modify: `CONTEXT.md` (three terms next to **Review gate**: **Hat**, **Verdict**, **Proven finding**)

- [ ] **Step 1: Write the ADR.** Decision: a review runs under the handoff it reviews, and the handoff is its spec. The verdict is a release with no CLI change, as Global Constraints states. An AI reviewer hands a "ship" to the person unless told to close. A session that cannot show it is cold reviews through a sub-agent. Considered and rejected: a `review: changes` CLI state (owner, option A, later), always fork, and a thin wrapper, each with the design's reason.

- [ ] **Step 2: Update the indexes and the glossary.** **Hat**: the part of the SDLC a session plays (author, reviewer, lead). It follows from what the session claims, with _Avoid_: role, persona. **Verdict**: a review's one-word outcome, ship, fix, rework or reject, written as the verdict line. **Proven finding**: a defect reported with the command that shows it, its output and the output the spec requires. A finding with no run is a question.

- [ ] **Step 3: Run** `git add -A && python3 -I skills/engineering/check-skill/scripts/check-skill.py --staged && bash scripts/verify-standalone.sh`. Expected: both exit 0.

- [ ] **Step 4: Commit** `docs(docs): record the x442-review-handoff decision and index the skill`.

---

### Task 6: Merge gate, merge, and after-land

- [ ] **Step 1: Run** `pnpm run ci`. Expected: every job passes.
- [ ] **Step 2: Run** `pnpm run ci:linux`, with `DOCKER_HOST` set to the local container runtime's socket. Expected: every job passes. A bare exit 137 is the runtime: re-run that job alone. If the runtime is stopped, ask the owner whether the GitHub run after the merge replaces this step.
- [ ] **Step 3: Check the ADR number** against `main`, and rename the file if another branch took it.
- [ ] **Step 4: Merge to `main`** with `git merge --no-ff feature/x442-review-handoff -m "feat(feature): merge the x442-review-handoff phase skill"` in the main checkout. Ask the owner before pushing.
- [ ] **Step 5: Link and route.** Link the skill with the repo's link scripts. Hide `code-review`, `scrutinize` and `review-changes` in the owner's user layer of `.agents/skills.json` with `x442-setup-skill-routing`, by the names a session lists. Run its read-only drift check. Expected: clean.
- [ ] **Step 6: Close the handoff.** `handoff release sdlc-review-handoff-skill --status done --verified-by` and name the merge commit, the `run-evals` result and the upstream report. Rewrite the bundle's `## Current state`: next is `retro`, and the plugin review skills stay visible (the plugin limit).
