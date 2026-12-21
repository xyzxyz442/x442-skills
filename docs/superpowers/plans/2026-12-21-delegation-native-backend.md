# Delegation native backend Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`)
> syntax for tracking.

**Goal:** A delegate agent can declare `backend: "native"`, and the suite installs with native
agents only. Every worker reads one shared rules file. The suite lives in `skills/engineering/`.

**Architecture:** `resolve.py` learns a second agent shape and marks every resolved agent with
`backend`. `setup-delegate-agent.sh` and `verify-delegate-agent.sh` install and check the `cli`
machinery only when a `cli` agent resolves. `delegate-run` refuses a native agent. A new
`assets/worker.md` installs at `.agents/delegate/worker.md`.

**Tech Stack:** bash 3.2+, Python 3 standard library (run with `-I`), jq, the harness in
`harness/setup-delegate-agent-workspace/`.

**Spec:** `docs/superpowers/specs/2026-12-21-delegation-swarm-design.md` (sections 1, 2, 5, Risks,
Verify). Handoff: `delegation-native-backend` in the x442 section of the workspace board.

## Global Constraints

- An agent entry with no `backend` key is `cli`. Every existing roster keeps its meaning.
- A `native` agent has `agentFile` (matches `NAME_RE`) and no `adapter`, `command`, `configDir`,
  `baseUrl` or `localProvider`. Its party is always `same-party`.
- A layer inside a git work tree still may not define any agent, native included.
- Python in shipped shell runs with `-I`. No `rm -r`; a script removes only a named file it made.
- No emojis in skill content. No `:` in frontmatter values. Sentences at most 25 words (20 in an
  ordered-list step); `check-skill --staged` runs at pre-commit.
- The first payload commit bumps `skills/<new path>/setup-delegate-agent/scripts/payload.version`
  from `setup-delegate-agent 6` to `setup-delegate-agent 7`.
- Standalone rule: no machine paths, no other project names. Examples use `sonnet-high` only as
  an agent-file name.

## Review Focus

- A roster with one native and one cli agent: the cli path keeps working unchanged. Task 4, the
  `mixed` eval: a dispatch to the cli agent is still `ok`.
- A native agent named in `delegate-run --agent`: exit 77 `misrouted`, and no adapter runs
  (Task 4).
- A native agent whose agent file is in neither `~/.claude/agents/` nor `REPO/.claude/agents/`.
  Setup stops with exit 78 and names the file (Task 5).
- A repo layer that narrows with `allow` to only the native agent. No dispatcher is installed, and
  verify reports 0 failed (Task 5, `native-only` eval).
- A re-run on a native-only install leaves the tree clean. The existing re-run check does the same
  for cli installs (Task 5).

---

### Task 1: Nesting spike (the orchestrator runs this, not a subagent)

**Files:**

- Modify: `docs/superpowers/specs/2026-12-21-delegation-swarm-design.md` (Risks: record the result)

**Interfaces:**

- Produces: one line of evidence, `spike — PASS|FAIL — <what ran>`, used in the slice's release.

- [ ] **Step 1: Run the spike from the main session.** Start one background `Agent` call with
      `isolation: "worktree"`. Brief: "Start one nested subagent. Ask it to write the text
      `nested-ok` to `spike.txt` at the root of your current working directory. Then report the
      output of `pwd` and `cat spike.txt`, and whether the Agent tool was available to you."
- [ ] **Step 2: Read the result.** PASS when the report shows the nested subagent ran and
      `spike.txt` holds `nested-ok` inside the worker's worktree. FAIL otherwise, with the reason.
- [ ] **Step 3: Record it.** Replace the Risks bullet's "is not proven" wording with the result
      and the date. On FAIL, add a line to the handoff's `## Ruled out`.
- [ ] **Step 4: Commit** the spec change: `docs(docs): record the native nesting spike result`.

### Task 2: Move the suite to `skills/engineering/`

**Files:**

- Move: `skills/personal/{register-delegate-agents,setup-delegate-agent,run-delegate-agent}` to
  `skills/engineering/` (`git mv`)
- Modify: `skills/personal/README.md`, `skills/README.md`, `AGENTS.md` (Skill Index),
  `README.md`, `docs/usage/delegate.md`, `docs/execution-approaches-comparison.md`,
  `harness/setup-delegate-agent-workspace/grade.py` (`SKILL` constant),
  `harness/setup-delegate-agent-workspace/evals/evals.json` (`skill_path`, `verify_script`),
  `scripts/verify-payload-version.sh`, `.check-skill.json`

**Interfaces:**

- Produces: the new base path `skills/engineering/setup-delegate-agent/` used by Tasks 3 to 6.

- [ ] **Step 1: Prove the old path is referenced.** Run
      `grep -rln "skills/personal/\(register\|setup\|run\)-delegate" --exclude-dir=.git --exclude-dir=node_modules --exclude-dir=graphify-out --exclude-dir=.code-review-graph . --graph-tried`.
      Expected: the files listed above. Leave `docs/research/` and `CHANGELOG.md` as they are,
      because they are history.
- [ ] **Step 2: `git mv` the three directories**, then replace the old paths in each listed file.
      In `AGENTS.md`, move the three index lines from `personal` to `engineering` and drop
      `(experimental)` from them. Keep the `personal` category line if other skills remain.
- [ ] **Step 3: Run the grep again.** Expected: no match outside `docs/research/` and
      `CHANGELOG.md`.
- [ ] **Step 4: Run the harness and the gates.**
      `pnpm run ci` (or the harness job for `setup-delegate-agent-workspace`) and
      `bash scripts/verify-standalone.sh`. Expected: the 8 existing evals pass; standalone PASS.
- [ ] **Step 5: Check the default install.** `bash scripts/link-generic-skills.sh --dry-run` if it
      has one; else read its `FILTER` and confirm `engineering/` is not filtered.
- [ ] **Step 6: Commit** `refactor(refactor): move the delegate suite to engineering`.

### Task 3: Native agents in the resolver

**Files:**

- Modify: `skills/engineering/setup-delegate-agent/scripts/manifest/resolve.py`
- Test: the same file's `_selftest()` (`python3 -I resolve.py --selftest`)

**Interfaces:**

- Produces: every resolved agent carries `"backend": "native" | "cli"` and
  `"agent_file": str | None`. A native agent has `"adapter": None`, `"model": a.get("model")`
  (may be `None`), `"capabilities": {}`, `"party": "same-party"`. Tasks 4 and 5 read these keys.

- [ ] **Step 1: Write the failing selftest cases** in `_selftest()`, calling
      `load_agents(path, data, True, errors, warnings)` directly:
  - `{"agents": {"w": {"backend": "native", "agentFile": "sonnet-high"}}}` gives no error, and
    `out["w"]["backend"] == "native"`, `out["w"]["agent_file"] == "sonnet-high"`.
  - the same entry plus `"adapter": "claude"` gives one error naming `adapter`, and no `w`.
  - `{"backend": "native"}` with no `agentFile` gives one error naming `agentFile`.
  - `{"backend": "remote", ...}` gives one error naming `backend`.
  - an existing cli entry with no `backend` key gives `out[...]["backend"] == "cli"`.
- [ ] **Step 2: Run** `python3 -I skills/engineering/setup-delegate-agent/scripts/manifest/resolve.py --selftest`.
      Expected: AssertionError on the first native case.
- [ ] **Step 3: Implement** a `backend` branch at the top of the loop in `load_agents`. A native
      entry skips the adapter, model, configDir and localProvider checks, and keeps the `rank`,
      `kinds`, `allowTools`, `autoApprove`, `alwaysAsk` and budget fields. In `main()`, set
      `a["party"] = "same-party"` for a native agent instead of calling `classify_party`.
- [ ] **Step 4: Run the selftest again.** Expected: `setup-delegate-agent resolve selftest OK`.
- [ ] **Step 5: Commit** `feat(feature): accept native agents in the delegate cascade` with the
      payload bump to `setup-delegate-agent 7` in the same commit.

### Task 4: `delegate-run` refuses a native agent

**Files:**

- Modify: `skills/engineering/setup-delegate-agent/scripts/payload/delegate-run`
- Create: `harness/setup-delegate-agent-workspace/evals/homes/mixed/.agents/delegate.json`
- Modify: `harness/setup-delegate-agent-workspace/evals/evals.json` (new eval `mixed`),
  `harness/setup-delegate-agent-workspace/grade.py` (`HOME_FOR["mixed"] = "mixed"`, a
  `_grade_mixed`)

**Interfaces:**

- Consumes: `backend` from Task 3.
- Produces: exit 77 and `{"status":"misrouted", "agent":NAME, "reason":"native agent — dispatch it with the Agent tool, not delegate-run"}`.

- [ ] **Step 1: Write the `mixed` home**: the `stub-agent` cli agent of the `tiered` home at rank 2,
      plus `"w": {"backend": "native", "agentFile": "delegate-to-agent", "rank": 1}`.
- [ ] **Step 2: Write `_grade_mixed`** with three assertions:
  - `delegate-run --agent w ...` exits 77 with `status == "misrouted"`;
  - a dispatch with no `--agent` goes to the cli stub and returns `ok`, because the fallback loop
    skips native agents;
  - `--approve` for `w` is refused the same way.
- [ ] **Step 3: Run** `python3 -I harness/setup-delegate-agent-workspace/grade.py <produced> mixed`.
      Expected: FAIL on the first assertion.
- [ ] **Step 4: Implement** the refusal right after the agent is selected (`delegate-run:207`), and
      skip native agents in the `.prefer[]` fallback loop (`delegate-run:226-228`).
- [ ] **Step 5: Run** the `mixed` eval and the existing `dispatch-discipline` and `tier-routing`
      evals. Expected: all PASS.
- [ ] **Step 6: Commit** `feat(feature): refuse a native agent in delegate-run`.

### Task 5: Install by backend, plus the worker rules file

**Files:**

- Create: `skills/engineering/setup-delegate-agent/assets/worker.md`
- Modify: `skills/engineering/setup-delegate-agent/scripts/setup-delegate-agent.sh`,
  `.../scripts/verify-delegate-agent.sh`, `.../assets/agents-delegate.md`
- Create: `harness/setup-delegate-agent-workspace/evals/homes/native/.agents/delegate.json`
- Modify: `evals.json` (new eval `native-only`), `grade.py` (`HOME_FOR`, `_grade_native`)

**Interfaces:**

- Consumes: `backend`, `agent_file` from Task 3.
- Produces: `.agents/delegate/worker.md` in the target repo (the swarm briefs in slice 3 name this
  path); the roster table gains a `Backend` column.

- [ ] **Step 1: Write the `native` home** (`w` as in Task 4, alone) and `_grade_native`:
  - after install, `.agents/bin/delegate-run` and `.agents/bin/adapters/` do not exist;
  - `.agents/delegate/worker.md` exists and byte-matches the asset;
  - the AGENTS.md delegate block has a roster row with `native` and `w`;
  - `verify-delegate-agent.sh` reports `0 failed`;
  - a second install leaves `git status --porcelain` empty;
  - with the agent file missing from both agent directories, install exits 78 and names it.
- [ ] **Step 2: Run** the `native-only` eval. Expected: FAIL (the dispatcher is installed).
- [ ] **Step 3: Write `assets/worker.md`** with the four rules of design section 2, in this order:
  - branch first;
  - write only in the worktree;
  - open calls instead of questions;
  - the filled brief at `.agents/swarm/ID.brief.md`, with `result_status` of `done`, `partial` or
    `blocked`.

  Add the
  general worker rules from the user-level `sonnet-high` agent body, restated without naming
  any machine path.

- [ ] **Step 4: Implement the install split.** In `setup-delegate-agent.sh`, compute
      `NCLI` from `[.agents[] | select(.backend == "cli")] | length`. Install the `.agents/bin`
      files, the adapters, the payload stamp and the consent hook only when `NCLI > 0`. Always
      install `worker.md` and the AGENTS.md block. For each native agent, look for
      `$HOME/.claude/agents/NAME.md` then `$REPO/.claude/agents/NAME.md`; when neither exists,
      die with exit 78. In `verify-delegate-agent.sh`, run the dispatcher, adapter, payload and
      consent-gate checks only when the resolved roster has a cli agent, and add one
      `worker.present` check.
- [ ] **Step 5: Update the block and roster.** Add a `Backend` column to the rendered roster (`—`
      for a native agent's Adapter and Model when absent). In `agents-delegate.md`, add two lines.
      A native agent is dispatched with the `Agent` tool and the agent file in the roster. A cli
      agent is dispatched with `delegate-run`. Every brief names `.agents/delegate/worker.md` as the first
      file to read.
- [ ] **Step 6: Run all 10 evals** of the workspace (8 old, `mixed`, `native-only`). Expected:
      all PASS.
- [ ] **Step 7: Commit** `feat(feature): install the delegate suite by backend`.

### Task 6: Skill text and the register command

**Files:**

- Modify: `skills/engineering/register-delegate-agents/scripts/register-delegate-agents.py`
  (`add` gains `--backend native --agent-file NAME`; `--adapter` is then not required)
- Modify: `skills/engineering/register-delegate-agents/SKILL.md`,
  `skills/engineering/setup-delegate-agent/SKILL.md`,
  `skills/engineering/run-delegate-agent/SKILL.md`, `docs/usage/delegate.md`

**Interfaces:**

- Consumes: the native entry shape from Task 3.

- [ ] **Step 1: Write the failing check.** In a temp HOME outside any git tree, run
      `python3 -I register-delegate-agents.py add --layer "$TMP" --name w --backend native --agent-file sonnet-high`.
      Expected now: an argparse error, because `--adapter` is required.
- [ ] **Step 2: Implement** the two flags. `add` with `--backend native` writes
      `{"backend": "native", "agentFile": NAME}` plus `rank` and `kinds` when given, and refuses
      `--adapter`, `--config-dir` and `--local-provider` with it.
- [ ] **Step 3: Run Step 1 again**, then `python3 -I resolve.py --scope "$TMP"`. Expected: one
      agent `w`, `backend: native`, `party: same-party`.
- [ ] **Step 4: Update the skill text.** `register-delegate-agents` gets a "Backends" section. It gives
      the native entry shape, and says that a native agent needs no machine setup.
      `setup-delegate-agent`: the description and Architecture say the dispatcher installs only for
      a cli agent. In `run-delegate-agent`, step 3 shows the native dispatch: an `Agent`
      call with the roster's agent file, and worktree isolation for writes. Its description ends
      with "Not for a bundle of handoffs; that goes to swarm-handoff." Keep each description under 600 characters.
- [ ] **Step 5: Run** `pnpm run ci` and `pnpm run ci:linux`. Expected: both exit 0.
- [ ] **Step 6: Commit** `feat(feature): register native agents and document the two backends`.
