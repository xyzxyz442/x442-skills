# SDLC skills comparison — external suites and tools vs x442-skills

Date: 2026-12-03. Status: research, not a decision. Each recommendation becomes its own handoff
when it is accepted.

> **First version, kept for the record.** Superseded by
> [the current version](2026-12-03-sdlc-skills-comparison.md), which adds the user's decisions
> D1–D7, aligns the phases with the SDLC design, and corrects the token baseline.

## Why this exists

The goal is to revise the x442 SDLC skills. Three aims judge every candidate:

1. **Reduce token usage** — in the skill listing every session pays for, and in skill bodies.
2. **AI SDLC, quality over quantity** — AI does the routine steps. A person stays in the loop at
   judgment gates, for example when an idea or feature is grilled.
3. **Skills as developer tools** — the "software factory".

A fourth topic was added during the work: **skill quality checking** (a skill-doctor style check,
and the x442 eval harness extracted as a skill).

## Sources surveyed

| Source                       | Upstream                                                   | Version checked                     | License                         | Local state                     |
| ---------------------------- | ---------------------------------------------------------- | ----------------------------------- | ------------------------------- | ------------------------------- |
| Matt Pocock                  | `mattpocock/skills`                                        | v1.3.2, HEAD `fe3b143` (2026-11-30) | MIT                             | 37 skills, mostly 2026-11-19    |
| pstack (poteto / Lauren Tan) | `cursor/plugins` → `pstack/`, `harness/pstack/claude-code` | 0.15.50 (2026-11-30)                | MIT (`pstack/LICENSE`)          | not installed                   |
| Karpathy guidelines          | `multica-ai/andrej-karpathy-skills`                        | `2c60614` (2026-04-20)              | MIT (metadata only, no LICENSE) | plugin + x442 copy              |
| 9arm                         | `thananon/9arm-skills`                                     | `a1fc303` (2026-06-14)              | **none** (all rights reserved)  | 6 skills, identical to upstream |
| code-review-graph            | `tirth8205/code-review-graph`                              | 2.4.0                               | MIT                             | 2.4.0 (current)                 |
| graphify                     | `Graphify-Labs/graphify`                                   | 0.9.125                             | Apache-2.0                      | 0.9.119 (6 behind)              |
| archify                      | `tt-a1i/archify`                                           | v3.3.4 (2026-12-01)                 | Apache-2.0                      | 3.2.0                           |
| omnigraph                    | `ModernRelay/omnigraph` (best match)                       | daily edge builds                   | MIT                             | not installed                   |
| Claude Code skill tooling    | `/skill-doctor`, `claude plugin validate`, `eval`          | Claude Code 2.1.331                 | n/a                             | available                       |
| Anthropic skill-creator      | `claude-plugins-official`                                  | cached plugin                       | n/a                             | installed                       |
| superpowers `writing-skills` | `claude-plugins-official/superpowers`                      | 7.0.2                               | n/a                             | installed                       |

**License rule for adoption.** MIT and Apache sources may be adapted with an attribution line.
9arm has no license: take the idea only, write every word from scratch. pstack is MIT inside
`cursor/plugins`, which itself reports no repo-level license; cite `pstack/LICENSE`.

**pstack in one paragraph.** 59 skills (24 `principle-*` leaves, 35 others), 22 playbooks, and 2
agents. `/poteto-mode` is a router: it restates the goal, picks one playbook, and copies its steps
into a todo list. Principles load on demand, and the agent may cite only a principle whose leaf it
read in this session. 58 of 59 skills set `disable-model-invocation: true`, so the always-visible
cost is about 200 tokens. Its design runs AFK by default (see
[pstack and the human gate](#pstack-and-the-human-gate)). Use it as a source of ideas, not an
install.

**omnigraph is not a code knowledge graph.** The best match is a branchable graph database for
agent memory (vector + BM25 + graph retrieval). It indexes no source code. It is compared below as
a possible board store, not as a rival to code-review-graph or graphify. Confirm this is the
omnigraph you meant.

## The x442 baseline

x442 is strong on **brakes** and weak on **accelerators**:

- Brakes x442 already has: `verify-*.sh` post-condition checks, the handoff board (leases, `done`
  needs evidence, review pointer, bundles that close when every child is verified), the secret
  guard, commit conventions, and the delegate suite's consent gate.
- Accelerators x442 lacks: no skill to grill an idea, write a spec, cut tickets, drive TDD,
  review a change, or learn from a session.

Token cost today (measured 2026-12-03):

- Descriptions: 13 of 15 skills exceed the ~200-char guideline, 9 exceed 500 chars. Together
  about 6.8k chars (~1.7k tokens) load in every session.
- Bodies: `setup-project-tooling` ~10.5k words (~14k tokens per load), `setup-handoff` ~7k,
  `run-handoff` ~6.3k. Only 2 of 15 skills use `references/`.

The key idea from Matt Pocock's in-progress `software-factory` skill frames the rest of this
report: _"Every trigger is an accelerator. Accelerators without brakes make a slop cannon."_ Its
brakes are automated checks, automated review, and human review. It adds one trigger at a time and
caps every loop at a few tries before a human. x442 already owns the brakes. The work is to add
accelerators that run **on** those brakes.

## Lifecycle map

Legend: **HITL** = a person decides at this step. **AFK** = the agent runs alone. Verdicts:
**adopt** = build as a new x442 skill, **adapt** = fold the idea into an existing x442 skill,
**use** = install upstream as-is, **skip**.

### 0. Orient — understand the code before changing it (AFK)

| Today in x442                                                     | Candidates                                                     | Verdict |
| ----------------------------------------------------------------- | -------------------------------------------------------------- | ------- |
| `setup-graph-hooks` routing: CRG + graphify lanes instead of grep | CRG 2.4.0 `detail_level="compact"`, `include_source` on search | adapt   |
|                                                                   | graphify `query --budget N`, `graphify section "X"`            | adapt   |
|                                                                   | CRG `post-checkout` / `post-merge` / `post-rewrite` refresh    | adapt   |
|                                                                   | pstack `how` (explorer agent)                                  | skip    |
|                                                                   | pstack `why` (history from commits and PRs)                    | adapt   |
|                                                                   | omnigraph                                                      | skip    |

`how` spawns an explorer, which the graph lanes already replace at lower cost. `why` answers "why
is this code like this" from git history, which no graph lane covers; it fits the code↔docs lane
as a routing line. When docs cite CRG savings, use the realistic 6.65x median (grep then read 3
files), not the 63x headline.

### 1. Idea — grill it (HITL)

| Today in x442 | Candidates                                                                                         | Verdict |
| ------------- | -------------------------------------------------------------------------------------------------- | ------- |
| nothing       | Matt `grilling` (+ `grill-me`, `grill-with-docs` wrappers)                                         | use     |
|               | Matt `domain-modeling` (glossary + ADR "hard to reverse, surprising, real trade-off" test)         | use     |
|               | pstack `sharpen`: 4 questions (expert method, raw material, tools, outside check) before the grill | adapt   |
|               | pstack `in-your-own-words`, `reframe`                                                              | skip    |

`grilling` is standalone, MIT, active upstream, and has no tracker dependency. Rebuilding it gains
nothing. Its gate is explicit: ask the whole frontier in one numbered round with a recommended
answer each, and do not act until the user confirms. Facts are the agent's job (a sub-agent fetches
them); decisions are the user's.

### 2. Spec — write down what was agreed (HITL at the seams)

| Today in x442 | Candidates                                                                                                                           | Verdict |
| ------------- | ------------------------------------------------------------------------------------------------------------------------------------ | ------- |
| nothing       | Matt `to-spec` (synthesise, do not re-interview, confirm seams)                                                                      | adopt   |
|               | pstack `multi-phase-plan`: PR-by-PR plan with a verification box list (unit, live, perf), waits for an explicit go, never implements | adapt   |

pstack has no grill, spec or ticket-slicing skill, so Matt stays the pick for steps 1–3.
`multi-phase-plan` adds one thing: each slice carries the boxes that prove it done, and those
boxes become the evidence its handoff release must show.

`to-spec` publishes to an issue tracker that `setup-matt-pocock-skills` configures. x442 has its
own tracker model (per-board trackers, ADRs 0011, 0017, 0020). Two tracker models in one repo is
the conflict, so this one is rebuilt: the spec becomes a handoff doc with `role: spec`.

### 3. Tickets — cut the work into slices (HITL: approve the breakdown)

| Today in x442                                                       | Candidates                                                                                                                      | Verdict      |
| ------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------- | ------------ |
| handoff bundles (ADR 0029), `run-handoff` "size children as slices" | Matt `to-tickets`: tracer-bullet vertical slices, blocking edges, "fits one fresh context window", quiz the user until approved | adopt        |
|                                                                     | Matt `wayfinder` (HITL/AFK-labelled decision map for large efforts)                                                             | skip (later) |

A ticket is a handoff child. The slicing rules and the approval gate are the parts to take; the
output is a bundle on the board. Steps 2 and 3 form one x442 skill (working name
`plan-handoff`): conversation → spec doc → approved bundle.

### 4. Triage — sort work you did not create (HITL)

| Today in x442                    | Candidates                                                             | Verdict      |
| -------------------------------- | ---------------------------------------------------------------------- | ------------ |
| `delegate-handoff` writes briefs | Matt `triage` state machine, AGENT-BRIEF.md, AI disclaimer on comments | skip (later) |

Useful once the board has an inbound tracker flow. Not needed for the first pipeline.

### 5. Implement — build one slice (AFK, inside a lease)

| Today in x442                                      | Candidates                                                                                                              | Verdict      |
| -------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------- | ------------ |
| `run-handoff` claim → work → release with evidence | Matt `implement` (tdd → checks → commit → code-review)                                                                  | adapt        |
| `initial-project` ships Karpathy guidelines        | Matt `tdd` (red-green at seams confirmed with the user)                                                                 | use          |
| delegate suite for mechanical work                 | Karpathy upstream success-criteria footer                                                                               | adapt        |
|                                                    | 9arm `qwenchance` loop signals (re-reading unchanged files, same args twice)                                            | adapt        |
|                                                    | Matt `implement-spec` (subagent task graph)                                                                             | skip (later) |
|                                                    | pstack principles: `laziness-protocol`, `subtract-before-you-add`, `test-behavior-not-implementation`, `prove-it-works` | adapt        |
|                                                    | pstack `worker.md`: one small file every sub-agent reads first                                                          | adapt        |
|                                                    | pstack `tdd` ("prefer no new test over a bad test")                                                                     | skip         |

- `run-handoff` gains a short "implement a slice" section: claim, `tdd`, run the repo checks,
  commit, review (step 6), release with evidence. It links `tdd`; it does not copy it.
- Upstream `implement` now commits **before** review and commits fixes on top. Follow that order.
- Add the Karpathy footer ("fewer unnecessary changes in diffs, fewer rewrites, questions before
  implementation") and an attribution line to the x442 copy. Stop loading the Karpathy plugin
  skill and the `AGENTS.md` copy at the same time.
- Loop signals belong in one place that every long task reads. 9arm's thresholds (2 of 4 signals)
  are too aggressive; the delegate suite's "2 failures means misrouted" rule is already stricter.
- Four pstack principles extend the Karpathy set without overlap. Keep pstack's citation guard:
  the agent names a principle only if it read that principle in this session, and says which
  decision it changed.
- pstack's `worker.md` (1.35 KB) carries the operator rules to every spawned agent, instead of
  repeating them in each brief. The delegate suite's brief template can point at one such file.
- `implement-spec` waits for the delegate suite to leave experimental.

### 6. Review — check the slice before it merges (AFK; HITL at merge)

| Today in x442 | Candidates                                                                                                                | Verdict                       |
| ------------- | ------------------------------------------------------------------------------------------------------------------------- | ----------------------------- |
| nothing       | Matt `code-review`: two fresh-context axes, Standards and Spec, reported side by side                                     | adopt                         |
|               | 9arm `scrutinize`: first ask "is this change needed at all, is there a simpler one", verdict ship / fix / rework / reject | adapt (idea only, no license) |
|               | pstack `interrogate`: a finding survives only if a run proves it                                                          | adapt                         |
|               | pstack `blast-radius`: prove by running code the one fact the change is safe because of; 1–5 "how sure" ladder            | adapt                         |
|               | pstack `shipping`: only an agent that did not write the code verifies it                                                  | adapt                         |
|               | pstack `no-comments` + `comment-sicko` agent                                                                              | skip                          |

One x442 skill (working name `review-handoff`) merges these:

1. **Necessity pass** — is the change needed, is there a simpler one.
2. **Spec axis** — the handoff doc is the spec. This is where x442 beats a generic reviewer: the
   spec is already on the board.
3. **Standards axis** — `AGENTS.md`, `CONTEXT.md`, the repo's lint config.
4. **Safety pass** — the graph lane finds the callers (`get_impact_radius`); `blast-radius` proves
   the change safe for them by running something.
5. **Proven findings only** — each finding carries the command or test that shows it. A finding
   with no proof is reported as a question, not a defect. This is pstack's strongest idea and
   beats a prose review.
6. **Size scaling** — small diffs reviewed inline, big ones in a fresh-context sub-agent that did
   not write the code.
7. **Cross-model reviewers** only on request, with the call count shown and a yes first.
8. **Verdict** (ship / fix / rework / reject) feeds the handoff release: `--for-review` hands it to
   a person; `done` needs the evidence the review produced.

### 7. Debug — when something breaks (soft HITL)

| Today in x442 | Candidates                                                                                      | Verdict |
| ------------- | ----------------------------------------------------------------------------------------------- | ------- |
| nothing       | Matt `diagnosing-bugs` (red-capable loop first, prove the red with a forced mutation)           | use     |
|               | pstack `principle-attack-the-premise`: when 2+ fixes share a premise, write it down and test it | adapt   |
|               | 9arm `debug-mantra`, superpowers `systematic-debugging`, pstack `bug-fix` playbook              | skip    |

Three debug skills are installed today and all three descriptions load every session. Keep one.
`diagnosing-bugs` is the most rigorous and MIT. Uninstall the others. Do not build an x442 debug
skill. "Attack the premise" is the one gap in `diagnosing-bugs`; it fits as a line in the
loop-signals section of step 5.

### 8. PR and release (HITL at merge)

| Today in x442                        | Candidates                                                 | Verdict |
| ------------------------------------ | ---------------------------------------------------------- | ------- |
| `release-announcement`               | Matt `pr` (one-way vs two-way door, before/after evidence) | use     |
| `setup-project-tooling` (release-it) | 9arm `management-talk`                                     | skip    |
|                                      | pstack `opening-a-pr`: fixed headings, about 40 lines      | skip    |
|                                      | archify `archify-pr` (diagram in the PR)                   | skip    |

### 9. Learn — turn a session into a better environment (HITL: pick what to apply)

| Today in x442                        | Candidates                                                                                                                    | Verdict |
| ------------------------------------ | ----------------------------------------------------------------------------------------------------------------------------- | ------- |
| handoff `## Ruled out`, memory files | Matt `retro`: suggest environment changes, not code; mechanical failures become checks                                        | adopt   |
|                                      | pstack `correct`: fix a repeated mistake at architecture, then types, lint, test, docs last; keep a rule-to-enforcement table | adapt   |
|                                      | pstack `reflect`: mine the transcript, wait for approval before editing a skill; drop SHAs, versions, counts                  | adapt   |
|                                      | Matt `SCOPE.md` bar: an idea stays open only with an observed failure                                                         | adapt   |
|                                      | pstack `show-me-your-work`: TSV decision log + transcript audit                                                               | skip    |

This is the step that makes the factory improve itself. An x442 `retro` reads the session's
handoffs and proposes, in severity order: a change in structure or types, a new check in a
`verify-*.sh`, a hook or lint rule, a test, or (last) a line in `AGENTS.md`. The person picks.
pstack's `correct` adds the rule that makes this a brake and not a note: **each new check must be
seen to fail on the real past mistake** before it lands. The handoff board already is the decision
log, so `show-me-your-work` adds nothing x442 needs.

## Cross-cutting: token reduction

Ranked by saving per effort:

| #   | Action                                                                                           | Saves                         | Effort |
| --- | ------------------------------------------------------------------------------------------------ | ----------------------------- | ------ |
| T1  | Uninstall overlapping third-party skills (3 debug, duplicate review/handoff skills)              | listing tokens, every session | S      |
| T2  | Trim x442 descriptions (backlog X2); lint the budget (see Q1)                                    | ~1k tokens, every session     | M      |
| T3  | Graph routing defaults: CRG `detail_level="compact"`, `include_source=True`; graphify `--budget` | per graph query               | S      |
| T4  | Split big bodies into `references/` (backlog X3); `setup-project-tooling` first                  | ~10k tokens per load          | M      |
| T5  | `disable-model-invocation: true` on skills only a person starts (`repair-*`, `register-*`)       | listing tokens, every session | S      |
| T6  | One router skill or usage guide instead of many always-visible triggers                          | listing tokens                | M      |
| T7  | Measure: `/skill-doctor` before and after; `CRG_CONTEXT_HISTORY=1` for graph savings             | proves the rest               | S      |

T5 is a Claude Code frontmatter field. Check how Gemini CLI, Copilot and Antigravity treat an
unknown key before x442 ships it. T7 comes first in practice: measure, then cut.

pstack is the evidence for T5 and T6. Its 59 descriptions total 12.1k chars, but 58 are hidden,
so the always-visible cost is about 200 tokens, against about 1.7k for x442's 15. A typical run
loads the router, one playbook and a few 230-token principles, about 7–8k tokens, instead of the
~46k that loading every skill would cost. Two costs to avoid when copying the pattern: pstack's
Claude Code port makes 22 skills read a 6 KB adapter first, and its setup writes a rules file that
loads in every session.

Matt's `writing-for-agents` rules apply to every new x442 skill: end each step with a checkable
completion criterion, write the positive target instead of a negation, delete any sentence whose
removal changes no behaviour, and do not restate what `--help` or a manifest already says.

## Cross-cutting: skill quality checking

Three tiers, split by cost:

| Tier | What                                                                                                                        | LLM calls       | Source                                                           |
| ---- | --------------------------------------------------------------------------------------------------------------------------- | --------------- | ---------------------------------------------------------------- |
| 0    | Lint: `x442-` prefix, no `:` in frontmatter, description and body budgets, relative links, no emoji, no `rm`, payload stamp | none            | x442 rules + `verify-no-rm.sh`, `verify-standalone.sh`           |
| 0    | `claude plugin validate --strict` (manifest, paths, frontmatter parse)                                                      | none            | Claude Code                                                      |
| 0    | `/skill-doctor`: context cost and use count per skill, unused skills                                                        | none (inferred) | Claude Code                                                      |
| 1    | Harness grade: run the skill's `verify-*.sh` on fixtures, idempotency, precondition refusal, aggregate                      | none            | x442 `harness/lib/`                                              |
| 2    | Agent A/B: same prompt with and without the skill, graded by tier 1 or by `claude plugin eval` graders                      | yes             | x442 harness gap, `claude plugin eval`, skill-creator            |
| 2    | Trigger eval: does the description fire on the right prompts and not on others                                              | yes             | skill-creator description loop, `plugin eval` `tool_used: Skill` |
| 2    | Pressure test for discipline skills: baseline run, record rationalisations, close loopholes                                 | yes             | superpowers `writing-skills`                                     |

Recommendation — adopt one x442 skill (working name `check-skill`):

- **Tier 0 is the default** and runs at pre-commit and in CI. It also closes backlog X5 (skill
  lint). This is free and catches most drift.
- **Tier 1 extracts the harness.** `harness/lib/` (`grade_common`, `aggregate`, `reorg`) and the
  two-layer contract (`verify-*.sh` + `grade.py`) become the skill's payload, so any repo can
  grade its own skills the same way. Fixtures and iterations stay in each repo.
- **Tier 2 is opt-in.** It prints the call count (cases × runs × 2 arms, plus judge calls) and
  waits for a yes, capped at 3 runs per arm. Prefer `claude plugin eval` with its no-LLM graders
  (`regex`, `tool_used`, `file_exists`) over writing a runner; it already isolates each run and
  reports the with/without delta. Keep the x442 `grading.json` shape so tier 1 and tier 2 results
  aggregate together.
- `plugin eval` is early access and Claude-only. Tier 2 must degrade to "not available here", not
  fail, on other tools.

pstack has no skill linter, but its docs check (`scripts/check-pstack-docs.mjs` in
`cursor/plugins`) gives tier 0 four more rules:

- every `/skill-name` the docs mention resolves to a real skill;
- every relative link **and its `#anchor`** resolves;
- a count the prose claims ("twenty-two playbooks") matches the tree;
- the README lists every skill.

For tier 1, take pstack's "able to fail" rule: a harness case records that its check was seen to
fail before it counts. That is the same falsification step the x442 subagent briefs already ask
for, made part of the contract. For tier 2, take pstack's blinded-eval rules: no `eval`, `judge`
or `rubric` in anything the candidate sees, grade which skill files the transcript actually opened
instead of asking the candidate, and use a judge from a different model family that sees only
sanitized labels.

## Cross-cutting: delegation

The x442 delegate suite is already a superset of 9arm `qwen-agent`: standalone briefs, size checks,
own verification, a narrow allowlist, and a consent gate. Take two small things:

- Add one "do not use for…" clause to `run-delegate-agent`'s description.
- Shrink `run-delegate-agent` (~2.4k tokens); `qwen-agent` does the core job in ~1.5k.

Reject 9arm's blanket allow rule for the delegate alias. It removes the human gate.

## pstack and the human gate

pstack's design is the opposite of this report's on one point. `principle-never-block-on-the-human`
says to proceed and then present on reversible work, and `worker.md` says to call no tool that
asks a person a question. pstack keeps the person at irreversible writes, product direction, and
an explicit go on a plan, not at the grill or the spec. It also breaks four of the user's rules
without a prompt: `arena` (3 runners + 1 judge), `interrogate` (3-model panel), `swarm`, and
`eval` fan out with no call count; `autonomous-run`, `autopilot-*` and `hillclimb` loop; and
`poteto-mode` escalates to a stronger model after two failures without asking.

The two models fit together if each owns its part of the line. The person owns the judgment
gates: grill, seams, bundle approval, and merge. Inside one claimed slice, pstack's rule applies:
do not stop to ask about reversible steps; collect the open calls and present them at release.
pstack's `ketchup` format suits that hand-back: list every call that waits on the person, each
with a recommended pick and its risk. That becomes the shape of a `--for-review` release note in
`run-handoff`.

## Cross-cutting: graph tools

Upgrade graphify to 0.9.125 and refresh its stale Copilot skill (`graphify install --platform
copilot`). Then, in `setup-graph-hooks` / `repair-graph-hooks`:

| Change                                                                                | Why                                               | Verdict |
| ------------------------------------------------------------------------------------- | ------------------------------------------------- | ------- |
| Routing block: compact impact radius, `include_source` on search, graphify `--budget` | token cost per query                              | adopt   |
| `graphify section "X"` in the code↔docs lane                                          | read one section, not a whole file                | adopt   |
| Refresh on `post-checkout`, `post-merge`, `post-rewrite` (mind worktrees)             | graph is stale after a branch switch or pull      | adapt   |
| `repair-graph-hooks` rebuilds once when the CRG schema version changes (13 → 15)      | schema changes are silent                         | adapt   |
| Opt-in `CRG_CONTEXT_HISTORY=1` in setup                                               | measure real savings                              | adopt   |
| `serve --http --multi-repo` for `register-cross-repo-graph`                           | load the embedding model once                     | later   |
| CRG `--steering`, Jedi enrichment, graphify `label` / `cluster-only`                  | add context per call, slow builds, or call an LLM | skip    |
| Investigate `get_minimal_context_tool`, `get_knowledge_gaps`, `find_large_functions`  | possible orientation lane                         | later   |

## Recommended order

Each phase ends with something measurable before the next one starts.

1. **Measure and cut (S).** T7 baseline with `/skill-doctor`; T1 uninstall overlaps; T3 graph
   routing defaults; graphify upgrade. Measure again.
2. **`check-skill` tier 0 (M).** The lint gates every skill that follows, including the new SDLC
   ones. Then T2 and T5, enforced by the lint.
3. **The SDLC accelerators, one trigger at a time (L).**
   1. `plan-handoff` — spec + approved bundle (steps 2–3), after `grilling`.
   2. `run-handoff` "implement a slice" section (step 5).
   3. `review-handoff` (step 6).
   4. `retro` (step 9).
      Each ships with a harness workspace, so tier 1 grades it from day one.
4. **`check-skill` tiers 1–2 (M).** Extract the harness; add the opt-in agent A/B. Run the first
   real A/B on `review-handoff` or `run-handoff` claim discipline (backlog X6).
5. **Later.** T4 body splits, `triage`, `implement-spec` through the delegate suite, cross-model
   review, multi-repo CRG serve, a router skill on pstack's `poteto-mode` pattern (T6).

The resulting flow, with the person's gates marked:

```text
grilling (HITL) -> plan-handoff: spec (HITL seams) -> bundle (HITL approve)
  -> per slice: claim -> tdd -> checks -> commit -> review-handoff (proven findings)
     -> release (evidence; open calls listed with a pick each)
  -> PR merge (HITL) -> retro (HITL picks environment changes)
```

## Open questions

- **Q1.** The description budget: keep ~200 chars and trim hard, or set the number the repo can
  keep (for example 400) and lint it? Claude Code itself caps an entry at 1,536 chars.
- **Q2.** "use" vs "adopt" for `grilling` and `tdd`. This report says use upstream as-is, because
  they need no x442 state. The cost is a dependency on an upstream that changes weekly and has
  closed contributions. Pinning through the skill lock is the mitigation.
- **Q3.** Do the new SDLC skills go in `engineering/` or a new `sdlc/` category?
- **Q4.** omnigraph — is `ModernRelay/omnigraph` the one you meant?
