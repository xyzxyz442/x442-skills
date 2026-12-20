# Instruction-file cost Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Cut the instruction text that every x442-skills session loads at start, and keep every needed fact reachable.

**Architecture:** Text edits only. Each fact moves to the lowest level that still reaches the agent. A
repeat of the catalog, a check or another layer is deleted. Two files sit outside the repo
(`~/.claude/CLAUDE.md`, the auto-memory `MEMORY.md`), so their edits are not committed. A backup in
the scratchpad covers rollback.

**Tech Stack:** Markdown, `wc`, `check-skill`, `pnpm run ci`.

**Spec:** `docs/superpowers/specs/2026-12-20-instruction-file-cost-design.md`

## Global Constraints

- Work in the worktree `x442-skills-worktrees/instruction-file-cost`, branch `feature/instruction-file-cost`. Run `pnpm install --frozen-lockfile --prefer-offline` once. Never symlink `node_modules`.
- The handoff `sdlc-instruction-file-cost` is claimed. Record progress with `handoff checkpoint`.
- No rule changes meaning. A rule only gets shorter, and it names its check or its source.
- Out of scope: everything between `graph-hooks`, `secret-guard`, `governance` and `skill-routing` markers.
- `AGENTS.md` keeps a `Commit conventions` heading that links `commitlint.config.mjs` (`verify-initial-project.sh:171-172`).
- Write in 80% ASD-STE100 (AGENTS.md "Writing"). Use no emoji, and keep no `:` in frontmatter values.
- Commits use `type(scope): subject` with an allowed scope, and end with the session's `Co-Authored-By` trailer.
- No LLM calls except the optional probe in Task 5, which runs only after the user says yes.

The measure command, used before and after each task. It is not committed:

```bash
W=~/Work/Projects
for f in $W/x442-skills-worktrees/instruction-file-cost/AGENTS.md \
  $W/x442-skills/CLAUDE.md $W/CLAUDE.md ~/.claude/CLAUDE.md \
  ~/.claude/projects/-Users-xyzxyz442-Work-Projects-x442-skills/memory/MEMORY.md; do
  c=$(wc -c < "$f")
  echo "$c $((c / 4)) $f"
done | awk '{print; s+=$1} END{print s, int(s/4), "TOTAL"}'
```

Baseline on 2026-12-20, in chars and ~tokens:

- AGENTS.md: 32,879 / 8,219
- global CLAUDE.md: 16,796 / 4,199
- MEMORY.md: 12,478 / 3,119
- workspace CLAUDE.md: 1,464 / 366
- repo CLAUDE.md: 392 / 98
- total: about 16.0k tokens

## Review Focus

1. A fact that the Skill Index held and the catalog lacks. The fact must move to `skills/README.md` before the index row goes (Task 1, step 1).
2. A rule cut to one line whose named check does not exist or does not enforce it. Each named script must exist and contain the rule (Task 2, step 3).
3. A broken relative link after the edit. `check-skill` reports it (Tasks 1 and 2).
4. A memory whose only trigger words were in the index line. The new hook must keep the word a later recall would match (Task 4, step 2).
5. A section of global CLAUDE.md that another tool layer reads. `~/.claude/CLAUDE.md` is Claude-only. Confirm that no symlink or copy points at it (Task 3, step 1).

---

### Task 1: AGENTS.md Skill Index to a short list

**Files:**

- Modify: `AGENTS.md` (section `## Skill Index`, about lines 48-80)
- Modify, only if step 1 finds a gap: `skills/README.md`

**Interfaces:**

- Produces: a `## Skill Index` heading that links `skills/README.md`. Task 5 checks the link.

- [ ] **Step 1: Find facts that only the index holds.** For each of the 21 rows, compare the Purpose cell with the row in `skills/README.md`. Add any missing fact to the catalog row. Expected result: a list of moved facts, or "none".
- [ ] **Step 2: Replace the table.** Use one bullet per category. Each bullet lists the unprefixed skill names, and each name gets a purpose of at most 8 words. Mark each `beta` and `experimental` skill with its status. Keep these paragraphs: the usage-guide pointer, the catalog link with the `x442-` prefix rule, and the `personal/` install note. Remove the table header and the long purposes.
- [ ] **Step 3: Check.** Run `python3 -I skills/engineering/check-skill/scripts/check-skill.py --all`. Expected: no new F-finding. A lower `AGENTS.md` W1 count is a pass. Run the measure command. Expected: AGENTS.md is 2.5k or more tokens smaller than baseline.
- [ ] **Step 4: Commit.** `docs(docs): shorten the agents skill index to a list that links the catalog`

### Task 2: AGENTS.md rules that a check enforces, and repeats

**Files:**

- Modify: `AGENTS.md` (`## Skill authoring conventions`, `## Repository structure`, `## House rules`, `## Workflow`)
- Modify: `.check-skill.json` (`baseline.AGENTS.md.W1`, only through `--update-baseline`)

**Interfaces:**

- Consumes: Task 1's `AGENTS.md`.

- [ ] **Step 1: Shorten the payload-version-stamp bullet.** Keep the rule. It applies only to a skill that copies artifacts into the target repo. Such a skill owns `scripts/payload.version`, writes it on install, and compares it in `verify-*.sh`. Name the two gates `scripts/sync-fixture-boards.sh --check` and `scripts/verify-payload-version.sh`. Keep the `*.selftest.sh` exclusion. Remove the incident story, because the commit history holds it. Leave the `setup-*`/`repair-*` bullet as it is, because it is a judgment rule.
- [ ] **Step 2: Shorten the enforced house rules.** No-rm, python `-I` and standalone each become at most two sentences. Each keeps its rule and links its script. No-rm also links ADR 0028, and standalone also links `docs/standalone-rule.md`. Keep the placeholder names (`acme-api`, `acme-lib`, `svc-a`), because a writer needs them before the check runs.
- [ ] **Step 3: Confirm that each named check exists and enforces its rule.** Run `ls scripts/verify-no-rm.sh scripts/verify-python-isolated.sh scripts/verify-standalone.sh scripts/verify-payload-version.sh scripts/sync-fixture-boards.sh`, then `grep -l -- '-I' scripts/verify-python-isolated.sh`. Expected: every file exists.
- [ ] **Step 4: Remove repeats.** In `## Repository structure`, keep the tree and remove sentences that `## Skill authoring conventions` already says. In `## Workflow`, keep the four steps and the CI merge gate. Leave `## Commit conventions` unchanged.
- [ ] **Step 5: Check and update the baseline.** Run `check-skill --all`. Expected: no F-finding, and only a W1 count change for AGENTS.md. Run `check-skill --all --update-baseline`, then `git diff .check-skill.json`. Expected: only `AGENTS.md` W1 goes down. Run `bash skills/engineering/initial-project/scripts/verify-initial-project.sh`. Expected: `agents.commit_conventions` and `agents.commit_ruleset_cited` pass.
- [ ] **Step 6: Commit.** `docs(docs): shorten enforced rules in agents.md to the rule and its check`

### Task 3: Global CLAUDE.md (outside the repo, not committed)

**Files:**

- Modify: `~/.claude/CLAUDE.md`. Change only `## Code Knowledge Graphs` and the `### Tool files these rules refer to` table.
- Create: a backup at `SCRATCHPAD/global-CLAUDE.md.before`.

- [ ] **Step 1: Back up the file and check for other readers.** `cp ~/.claude/CLAUDE.md SCRATCHPAD/global-CLAUDE.md.before`. Then run `find ~ -maxdepth 3 -lname '*/.claude/CLAUDE.md' 2>/dev/null`. Expected: no output, or a link that the user knows about.
- [ ] **Step 2: Shorten `## Code Knowledge Graphs` to at most 8 lines.** Keep these facts:
  - A repo with a graph carries its routing in the `AGENTS.md` graph-hooks block, and that block wins.
  - Query the graph before grep for exploration, impact and review.
  - State `search_mode` when a search backs an answer.
  - Never rebuild by hand.
  - Never run bare `code-review-graph install`. Keep the flag list and `portable-mcp.py`.
  - Use `cross_repo_search_tool` only for repos in `.graph-repos.json`.
  - `/x442-setup-graph-hooks` and `/x442-repair-graph-hooks` exist. `/graphify` uses the graphify skill.

  Remove the lane table and the search-tier paragraph, because each wired repo carries them.

- [ ] **Step 3: Remove the tool-file table.** Keep the commit rules above it unchanged.
- [ ] **Step 4: Check.** Run `diff SCRATCHPAD/global-CLAUDE.md.before ~/.claude/CLAUDE.md`. Expected: changes only in those two places. Run the measure command, and record the number.

### Task 4: MEMORY.md index lines (outside the repo, not committed)

**Files:**

- Modify: `~/.claude/projects/-Users-xyzxyz442-Work-Projects-x442-skills/memory/MEMORY.md`
- Create: a backup at `SCRATCHPAD/MEMORY.md.before`.

- [ ] **Step 1: Back up the file.** `cp` it to the scratchpad.
- [ ] **Step 2: Rewrite each line as `- [Title](file.md) — hook`, with a hook of at most 90 characters.** The hook keeps the words that a later recall would match, such as a command, an error text or a skill name. Leave the memory files unchanged.
- [ ] **Step 3: Handle each RESOLVED entry.** Read its file. Keep the line if the file still holds a lesson in use, such as a repro command or a "do not reopen". Remove the line only when the file holds nothing more. Delete no file. Report each removed line.
- [ ] **Step 4: Check.** Every `(file.md)` link resolves: `grep -oE '\(([^)]+\.md)\)' MEMORY.md | tr -d '()' | while read f; do test -f "$DIR/$f" || echo MISSING $f; done`. Expected: no output. Run the measure command.

### Task 5: Verify, record and file follow-ups

**Files:**

- Commit: the design and plan docs (already in the worktree).

- [ ] **Step 1: measure.** Run the measure command. Expected: the total is below the 16.0k baseline. Record both numbers.
- [ ] **Step 2: reachable.** Run `check-skill --all`. Expected: no broken link. For each fact removed in Tasks 1-3, name the file and line where it now lives. Expected: one line per fact. Keep the list for the handoff Evidence.
- [ ] **Step 3: checks.** Run `pnpm run ci` in the worktree. Expected: pass.
- [ ] **Step 4: probe, only after the user says yes.** Run one fresh session, one run, with three questions whose answers moved. Expected: each answer names the right file or rule.
- [ ] **Step 5: Commit the docs.** `docs(docs): add the instruction-file cost design and plan`
- [ ] **Step 6: File the follow-ups.** File two handoffs. The first is `instruction-file-cost-shipped-blocks` (the graph-hooks, secret-guard and governance blocks, with payload bumps). The second is `claude-mem-session-start-size` (the size of the injected timeline). Each gets Context, Where and Verify.
- [ ] **Step 7: Hand back.** Record the before and after numbers with `handoff checkpoint`. Run `pnpm run ci:linux` before any merge. Ask the user before merging or pushing.
