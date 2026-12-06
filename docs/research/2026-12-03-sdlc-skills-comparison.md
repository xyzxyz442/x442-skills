# SDLC skills comparison — external suites and tools vs x442-skills

Date: 2026-12-03. Status: decisions D1–D11 made; questions Q1–Q17 accepted as recommended on
2026-12-06. Each accepted recommendation becomes its own
design and handoff. Version 2, updated the same day with decision D8 (memory and context tools).
The first version is kept as
[2026-12-03-sdlc-skills-comparison-v1.md](2026-12-03-sdlc-skills-comparison-v1.md).

## Why this exists

The goal is to revise the x442 SDLC skills. Three aims judge every candidate:

1. **Reduce token usage** — in the skill listing every session pays for, and in skill bodies.
2. **AI SDLC, quality over quantity** — AI does the routine steps. A person stays in the loop at
   judgment gates, for example when an idea or feature is grilled.
3. **Skills as developer tools** — the "software factory".

Two more topics were added during the work: **skill quality checking**, and **continuous
improvement** of the skills over time.

The SDLC design itself is kept in a separate design workspace. It defines the phases, one owning
suite per phase, the HITL dial, and the governance layer. x442 is the personal implementation of
that design. It is proven here first, then ported to the team suite. This report therefore
measures each candidate against the design's phases, and says what x442 must change to implement
them.

## Decisions already made (2026-12-03)

These are the user's calls. The report builds on them and does not reopen them.

- **D1. Debug is adopted.** x442 builds one debug skill that combines the best parts of the
  surveyed debug skills.
- **D2. Skills improve over time.** A monthly recheck finds upstream changes to the skills x442
  uses or adapted, with a way to pull them in.
- **D3. Explanations use 80% ASD-STE100.** It is part of the governance layer, next to the
  Karpathy guidelines.
- **D4. Delegation is part of the AI SDLC.** It can run through official Claude Code subagents or
  through a CLI. The user and the project setup choose which.
- **D5. A skill routing map controls what loads.** A session loads only the skills its work needs.
  For example, backend work loads no frontend skill.
- **D6. The SDLC skills are agnostic to the kind of work** — frontend, backend, tools, infra,
  devops, test and QA, observability and telemetry.
- **D7. omnigraph belongs to the second brain**, not to the SDLC core. The second brain is an LLM
  wiki and Obsidian knowledge base for everyday use, which can hold a technical reference
  knowledge base.
- **D8. Memory and context tools are per person and per tool.** The user runs claude-mem as
  machine-wide memory and context management. Another person can run another AI tool, another
  memory plugin, or none. The SDLC skills must work for all of them. Claude Code is the first
  target, then Copilot.
- **D9. Three operating scenarios.** The SDLC works for (a) one person with AI, where the person
  swaps hats in separate sessions; (b) a team with a lead, where each member, the lead included,
  works with their own AI; (c) several repositories at once, with one or more sessions per repo.
- **D10. The skill suite gets its own retro, before and after each big change.** A suite audit
  uses snyk/agent-scan, NVIDIA SkillSpector and `/skill-doctor`. It runs after a big skill update
  and before a third-party skill is adopted.
- **D11. Skills load by 3-tier progressive disclosure.** Tier 1 is a small route map that is always
  loaded. Tier 2 is one `SKILL.md`, loaded on demand. Tier 3 is the scripts and references,
  touched only when the active skill names them. The routing map (D5) is how x442 implements it.

## Sources surveyed

| Source                       | Upstream                                                   | Version checked                     | License                         | Local state                     |
| ---------------------------- | ---------------------------------------------------------- | ----------------------------------- | ------------------------------- | ------------------------------- |
| superpowers                  | `claude-plugins-official/superpowers`                      | 7.0.2                               | MIT                             | plugin, in daily use            |
| Matt Pocock                  | `mattpocock/skills`                                        | v1.3.2, HEAD `fe3b143` (2026-11-30) | MIT                             | 37 skills, mostly 2026-11-19    |
| pstack (poteto / Lauren Tan) | `cursor/plugins` → `pstack/`, `harness/pstack/claude-code` | 0.15.50 (2026-11-30)                | MIT (`pstack/LICENSE`)          | not installed                   |
| Karpathy guidelines          | `multica-ai/andrej-karpathy-skills`                        | `2c60614` (2026-04-20)              | MIT (metadata only, no LICENSE) | plugin + x442 copy              |
| 9arm                         | `thananon/9arm-skills`                                     | `a1fc303` (2026-06-14)              | **none** (all rights reserved)  | 6 skills, identical to upstream |
| code-review-graph            | `tirth8205/code-review-graph`                              | 2.4.0                               | MIT                             | 2.4.0 (current)                 |
| graphify                     | `Graphify-Labs/graphify`                                   | 0.9.125                             | Apache-2.0                      | 0.9.119 (6 behind)              |
| archify                      | `tt-a1i/archify`                                           | v3.3.4 (2026-12-01)                 | Apache-2.0                      | 3.3.4                           |
| omnigraph                    | `ModernRelay/omnigraph`                                    | daily edge builds                   | MIT                             | not installed                   |
| Claude Code skill tooling    | `/skill-doctor`, `claude plugin validate`, `eval`          | Claude Code 2.1.331                 | n/a                             | available                       |
| Anthropic skill-creator      | `claude-plugins-official`                                  | cached plugin                       | n/a                             | installed                       |
| claude-mem                   | `thedotmack/claude-mem`                                    | 17.2.0                              | not checked (integrate only)    | plugin, in daily use            |
| Copilot Memory               | GitHub docs, "About GitHub Copilot Memory"                 | GA 2026-10-28                       | n/a (hosted)                    | not checked                     |
| snyk/agent-scan              | `snyk/agent-scan`                                          | not stated (v0.6+ docs)             | Apache-2.0                      | not installed                   |
| NVIDIA SkillSpector          | `NVIDIA/SkillSpector`                                      | not stated (no PyPI release yet)    | Apache-2.0                      | not installed                   |

**License rule for adoption.** MIT and Apache sources may be adapted with an attribution line and
a recorded commit. 9arm has no license: take the idea only, and write every word from scratch.
pstack is MIT inside `cursor/plugins`, which itself reports no repo-level license; cite
`pstack/LICENSE`, and read from the official plugin, never from a community port.

## The baseline

### Brakes and accelerators

x442 is strong on **brakes** and weak on **accelerators**:

- Brakes x442 has: `verify-*.sh` checks, the handoff board (leases, `done` needs evidence, review
  pointer, bundles that close when every child is verified), the secret guard, commit
  conventions, and the delegate suite's consent gate.
- Accelerators x442 lacks: it owns no phase skill. Shape, spec, plan, build, test, debug and
  review all come from other suites today.

Matt Pocock's in-progress `software-factory` skill names the risk: _"Every trigger is an
accelerator. Accelerators without brakes make a slop cannon."_ Its brakes are automated checks,
automated review, and human review. It adds one trigger at a time and caps every loop at a few
tries before a human. The design's own rule says the same: **move humans out by moving sensors
in**. x442 owns the brakes, so its accelerators should run on them.

### Token cost (measured 2026-12-03)

- **Skill listing.** 132 skills sit in the user-level skills folder. 22 are hidden by
  `disable-model-invocation: true`. The other 110 load their descriptions into every session:
  about 38.8k chars, or ~9.7k tokens, before any work starts. Plugins add more.
- **Duplicates.** x442 (6.8k chars) and its team port (6.3k chars) are both installed at user
  level. They are near-copies. A personal repo pays for the team port, and a team repo pays for
  x442.
- **Packs in the wrong repo.** Auth, scraping, deploy-platform, framework and UI-kit skills
  (about 11k chars) load in every repo, including repos that do not use them.
- **x442 descriptions are not the problem.** `AGENTS.md` sets the budget at ~600 chars, and all
  15 x442 skills are under it. (An older backlog item said ~200; `AGENTS.md` superseded it.)
- **Bodies.** `setup-project-tooling` is ~10.5k words (~14k tokens per load), `setup-handoff` ~7k
  and `run-handoff` ~6.3k. Only 2 of 15 skills use `references/`.

The lever is **which skills are visible**, not how long each description is. That is decision D5.

## The recommended shape

Six parts. Each one is a separate piece of work. Section 7 lists the scenarios they must serve.

```text
governance (always loaded, small)     Karpathy guidelines + 80% ASD-STE100 rules
skill routing map (D5)                which packs and which phase owners a repo loads
phase skills (D6, domain-agnostic)    shape -> spec/plan -> slice -> build -> test -> verify
                                      -> debug -> review -> close -> ship -> learn
domain packs                          backend, frontend, infra, QA, observability, ...
improvement loops (D2)                internal: retro / correct   external: upstream watch
memory (D8, per person, optional)     claude-mem, Claude Code auto-memory, Copilot Memory
```

Delegation (D4), the knowledge store (D7) and memory (D8) plug into the phases through one
interface each.

### 1. Skill routing map (D5)

The design workspace already keeps a phase routing table: one owner per phase, and the skills each
phase suppresses. Today it is a document. The routing map makes it a machine-readable file, and
renders it into what each tool actually loads.

**Two levels of routing:**

- **Repo level (install time).** A repo declares its domain packs. A backend repo never links a
  frontend skill, and a personal repo never links the team port. Skills that are not linked cost
  zero tokens.
- **Task level (run time).** One small visible router skill maps the current phase to its owner.
  The phase skills and principle leaves stay hidden until the router or the person calls them.
  pstack proves the pattern: 58 of its 59 skills are hidden, so its visible cost is about 200
  tokens, and a typical run loads 7–8k tokens instead of ~46k.

**Proposed file.** An `.agents/skills.json` cascade (user → workspace → repo → subdirectory). x442
already uses this cascade shape three times: `.agents/delegate.json`, `.agents/handoff.json` and
`.graph-repos.json`. A sketch:

```json
{
  "governance": ["karpathy-guidelines", "ste-writing"],
  "packs": {
    "backend": ["..."],
    "frontend": ["web-design-guidelines", "shadcn"],
    "qa": ["qa-*", "e2e-*"]
  },
  "use_packs": ["backend", "qa"],
  "phases": { "shape": "grill-with-docs", "spec": "brainstorming", "debug": "x442-debug" },
  "suppress": ["to-spec", "to-tickets", "test-driven-development"]
}
```

A setup skill (working name `setup-skill-routing`) renders the resolved map: per-repo skill links,
per-repo plugin enablement, hidden flags, and an `AGENTS.md` routing block. A `verify-*.sh` checks
for drift. This is the same install / sync / verify shape as the graph and handoff suites.

**Three tiers (D11).** Claude Code already loads skills in three tiers. The work is to make tier 1
small and to keep tier 2 and 3 honest. Checked against the Claude Code and GitHub docs on
2026-12-04:

| Tier                       | Claude Code today                                                                                                                                                    | Copilot today                                                                                                                        | x442 today                                                                  | Gap                                                                                             |
| -------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------ | --------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------- |
| 1 · Route map (always)     | Every visible description is listed (each cut at 1,536 chars). `skillOverrides` sets a skill to `on`, `name-only`, `user-invocable-only` or `off` per settings scope | Skills from `.github/skills`, `.claude/skills`, `.agents/skills` and `~/.copilot/skills`, `~/.agents/skills`; no per-repo hide found | ~353 chars (~88 tokens) per visible skill, 110 visible                      | The target is 30–60 tokens per routed skill, and zero for a skill the repo never uses           |
| 2 · `SKILL.md` (on demand) | Loaded "as a single message" when invoked; stays for later turns; docs say keep it under 500 lines                                                                   | Loaded when relevant                                                                                                                 | `setup-project-tooling` ~14k tokens, `setup-handoff` and `run-handoff` 6–7k | After compaction only the first 5,000 tokens of a skill come back, so a big body loses its tail |
| 3 · Scripts and references | Read or run only when `SKILL.md` names them                                                                                                                          | Loaded when relevant                                                                                                                 | Only 2 of 15 skills use `references/`                                       | T6                                                                                              |

**Four routing patterns, and the verdict for x442:**

| Pattern                               | What it is                                                         | Native support                                                                                              | Verdict                                                                                                                                                                                   |
| ------------------------------------- | ------------------------------------------------------------------ | ----------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1. Master route map                   | A generated table (trigger, "not for", path) read before any skill | `AGENTS.md` block; a hidden skill can still be read by path                                                 | **adopt** as the task-level router (T3), generated from frontmatter by `setup-skill-routing`. The main tier 1 for tools with no `skillOverrides`, Copilot first                           |
| 2. Path and rule triggers             | File globs mount a skill or rule                                   | Claude Code: `paths` on skills and on `.claude/rules/`; nested `<dir>/.claude/skills/` load on first touch  | **adopt** for domain packs (D6): a `*.tf` file mounts the infra pack, a `*.tsx` file the frontend pack. Deterministic, no LLM, and it answers "backend work loads no frontend skill" (D5) |
| 3. Semantic / embedding router        | Local vectors match the prompt to trigger samples                  | none; it would need a per-prompt hook and an embedding model                                                | **skip for now.** It adds a per-turn hook and a second place where triggers live. Revisit only if the tier 2 trigger eval shows misfires that descriptions cannot fix                     |
| 4. Deferred catalog (`search_skills`) | A hidden registry, searched when the agent enters a domain         | Claude Code already does this for MCP tools (deferred tools); `name-only` is the near equivalent for skills | **later.** Use `name-only` first. Build a search tool only if the name-only list is still long after T1                                                                                   |

**What this settles.** The feasibility spike shrinks to a test of facts the docs now state:
`skillOverrides` in a project's `.claude/settings.local.json` hides a user-level skill in that repo
only (it does not cover plugin skills, which per-project `enabledPlugins` handles); `paths` mounts
a pack skill. Copilot has no per-repo hide that this check found, so for Copilot the route map in
the user-level instructions does the work, and its personal skill folders hold only the router and
governance (Q17).

**Guardrails from the same concept, applied:**

- **Negative boundaries.** Each routed entry carries a "Not for …" clause where two skills share a
  word ("review", "deploy", "handoff"). This does not break Matt's "write the positive target"
  rule: that rule governs instructions in a body; a "not for" clause in a description separates
  two skills. `check-skill` tier 0 flags two descriptions that share a trigger with no "not for"
  clause on either.
- **Keep the prompt cache.** Claude Code already appends a loaded skill as a message, so the
  cached prefix stays. x442 must not undo that: the routing map renders at install time, never
  mid-session; hooks add context as a turn message, never by editing a settings or rules file
  during a session. A plugin that updates itself changes the listing only at the next session.
- **One or two skills per phase, then drop them.** The design's one owner per phase already caps
  this. Agents cannot unload a skill, so "evict" means a fresh session per hat (D9) or a forked
  subagent.
- **Subagent isolation for heavy skills.** `context: fork` with `agent:` runs a skill in a subagent
  that does not see the conversation and returns a summary. Use it for the suite audit (D10) and
  for `review-handoff` on big diffs, with `sonnet-high` as the agent where the work is mechanical.

### 2. Governance layer (D3)

- Ship the 80% ASD-STE100 rules as a reference next to `karpathy-guidelines.md` in
  `initial-project`, and inject both into `AGENTS.md` as one managed block. The design workspace
  already has the rule text; it applies to specs, plans, handoffs, briefs, ADRs and explanations.
- Add the Karpathy upstream success-criteria footer and an attribution line to the x442 copy. Stop
  loading the Karpathy plugin skill and the `AGENTS.md` copy at the same time.
- Four pstack principles extend the set without overlap: `laziness-protocol`,
  `subtract-before-you-add`, `test-behavior-not-implementation`, `prove-it-works`. Keep them as
  hidden leaves, and keep pstack's citation guard: an agent names a principle only if it read
  that principle in this session, and says which decision it changed.
- A writing check belongs in `check-skill` tier 0: sentence length and the pstack `unslop` style of
  numbered, lint-able rules. Matt's `wait-what` (re-pitch the last answer in STE) is a useful
  on-demand helper.

### 3. Phase skills (D6)

A phase skill carries no domain content. Where a phase needs domain detail, it asks the routing
map for the repo's packs and **sensors** (the repo's declared checks), instead of naming a tool.
"Test" is unit tests in a backend repo, browser or visual checks in a frontend repo, plan and
policy checks in an infra repo, and the `qa-*` pipeline for QA.

The lifecycle map below shows the design's current owner per phase, and the recommended change.

### 4. Improvement loops (D2)

- **Internal loop — `retro`.** See phase 10.
- **External loop — upstream watch.** Keep a ledger of every upstream x442 adapts or installs:
  source repo, path, commit, license, date. A deterministic script compares the ledger with each
  upstream (`gh api repos/OWNER/REPO/commits?path=PATH&since=DATE`) and with the installed skill
  lock. It lists
  what changed, with no LLM call. Run it monthly in two places:
  - **CI in x442** (scheduled workflow) for the adaptation ledger. It opens an issue or files a
    handoff.
  - **A session-start reminder** for the installed skills, which live on one machine. The hook
    prints "upstream check due" when the last check is older than 30 days.

  A person then starts a review session that decides, per change: pull, adapt, or ignore. That
  session is the only LLM step, and a person starts it.

### 5. Delegation (D4)

The design already separates three boundaries: the plan engine (a fresh subagent, a context
boundary), the delegate suite (another CLI process), and the handoff board (time, session, repo
and person). Recommendation for the delegate suite:

- **Two backends, one discipline.** `native` = the tool's own subagents (in Claude Code, a
  `.claude/agents/*.md` agent such as `sonnet-high`). `cli` = the current dispatcher and adapters
  (another CLI, a local model). The `.agents/delegate.json` cascade declares which backends a repo
  permits and the default. The assess → ask → brief → dispatch → verify → report discipline stays
  the same for both.
- **Gates follow the user's rules.** One scoped native subagent needs no confirmation. A fan-out,
  any CLI dispatch, and any escalation to a stronger model show the call count and wait for a yes.
  A `sensitivity: restricted` handoff is never delegated.
- **Out of `personal/`.** With a `native` backend the suite no longer depends on one machine's
  setup, so it can move to `engineering/` and become portable to the team suite, which today has
  no delegation at all.
- From 9arm `qwen-agent`: add one "do not use for…" clause to the description. Reject its blanket
  allow rule, because it removes the human gate. From pstack: one small `worker.md`-style file
  that every delegated agent reads first, instead of repeating the rules in each brief.

### 6. Memory and context (D8)

Memory is a personal accelerator, never a dependency. The user runs claude-mem; a teammate can run
another tool, another memory plugin, or none.

**Three layers, split by who can read them:**

| Layer             | Holds                                                 | Who reads it                          | Examples                                            |
| ----------------- | ----------------------------------------------------- | ------------------------------------- | --------------------------------------------------- |
| Repo knowledge    | decisions, terms, shared work and its evidence        | every person and every tool           | `AGENTS.md`, `CONTEXT.md`, ADRs, the handoff board  |
| Personal memory   | solo continuity, recall of past sessions, preferences | one person, and the tools wired to it | claude-mem, Claude Code auto-memory, Copilot Memory |
| Second brain (D7) | everyday and reference knowledge                      | one person                            | Obsidian wiki, omnigraph (candidate)                |

Copilot Memory repository facts sit between the first two layers. GitHub shares them with
collaborators, but it hosts them, expires them after 90 days by default (7–180 configurable), and
checks them by Copilot's judgment, not by a test. Treat them as recall, never as the record.

**Rules for the phase skills:**

- **Work with no memory tool.** Every phase skill passes its harness with no memory tool
  installed. When a recall tool exists, the skill may ask it first. The repo layer still decides.
- **Name the capability, not the product.** A skill says "recall earlier sessions" or "your
  session-continuity tool", the same way it asks for the repo's sensors instead of a test runner.
  `run-handoff` already does this for solo continuity.
- **Promote what others need.** A fact that another person or tool needs moves into the repo layer
  at close or in `retro` (the promote call, see Knowledge below). A lesson that lives only in
  claude-mem is invisible to a Copilot user.
- **One record per kind of state.** The board is the record for a handoff. Personal memory may hold
  a pointer to it (the handoff id), never a copy of its status. claude-mem `work_state` lists fill
  the solo-continuity slot that `run-handoff` keeps off the board.

**Tool support, checked 2026-12-03 (claude-mem 17.2.0):**

| Tool               | What claude-mem gives it                                                                                          | Gap                                                                                                                 |
| ------------------ | ----------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------- |
| Claude Code        | Full: hooks record each session; session start injects a timeline and the open work-state lists; MCP search       | none                                                                                                                |
| Copilot CLI        | MCP only: search tools, plus a context block written into `.github/copilot-instructions.md` of the current folder | Copilot sessions are not recorded ("transcript capture is not available"); the block lands in a committed file (Q9) |
| Copilot in VS Code | MCP only: search tools                                                                                            | Copilot sessions are not recorded                                                                                   |
| Other tools        | hooks for Cursor, Gemini CLI and Devin; a transcript watcher for Codex; MCP only for several more                 | outside the Claude-then-Copilot priority                                                                            |

So a Copilot session can read claude-mem but adds nothing to it. Recall is one-way. Promotion into
the repo layer is the only path that both tools share.

**Routing map line.** The `.agents/skills.json` sketch gains one key per capability, and `none` is
a valid value:

```json
{ "memory": { "recall": "claude-mem", "continuity": "claude-mem" } }
```

It belongs in the personal, uncommitted layer of the cascade, like the agents in
`.agents/delegate.json`. It renders into each tool's user-level instruction file, never into the
committed `AGENTS.md`, so a teammate's repo never names a tool they do not have.

**Overlaps to route.** claude-mem ships about 30 skills, and only 2 show a description
(`mem-search`, `build`). Its listing cost is already small: it uses the hidden-skill pattern of T3.
Its `make-plan`, `do`, `build` and `babysit` overlap the superpowers plan engine, and its `handoff`
overlaps the board. The routing map suppresses them in repos that use the board. `handoff` is also
a glossary clash: in x442 a handoff is a board document.

**Token cost.** claude-mem adds a fixed block to every Claude Code session: the session-start
timeline, the open work-state lists, and its server instructions. This report did not measure it;
T0 measures it next to the skill listing.

**Copilot Dreaming** (public preview) proposes updates to skills and instruction files from
repository memories. It is a candidate input for the improvement loops (D2), not a replacement:
its proposals still go to a person.

### 7. Operating scenarios (D9)

**Hat.** A hat is the part of the SDLC that one session plays: for example _author_ (shape to
build), _reviewer_ (review), or _lead_ (the person's gates and the close). A hat belongs to a
session, not to a person, and not to the board: the board has no roles by design (ADR 0011), and
its review gate checks evidence, not identity (ADR 0015). The word "role" is taken: in
`CONTEXT.md` it is what a standalone document is for (Q11).

A hat does two things and nothing more. It selects which phase skills the task-level router loads
(T3), and it selects which gates the session stops at. It changes no board state.

| Scenario                 | Who holds the gates                                                                                                            | Board                                                                                                                                                 | Isolation                                                       | Memory (D8)                                                    |
| ------------------------ | ------------------------------------------------------------------------------------------------------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------- | -------------------------------------------------------------- |
| (a) One person + AI      | The same person at every gate, wearing a different hat in a separate session                                                   | A personal board; `release --for-review` hands the work to the reviewer hat; closing your own review is a warning, not a refusal (ADR 0015)           | A fresh session per hat; a worktree per session (see below)     | One store; the reviewer hat does not recall the author's notes |
| (b) Team + lead + AI     | The lead: grill, spec gatekeep, slice approval, review tier. A peer or the lead: review. The implementer: close, with evidence | The team board for claims; each developer's own board for drafts (ADR 0022); the tracker says who works, the board names only the reviewer (ADR 0023) | Each member's sessions are their own; leases keep them apart    | Each member's own tool, or none; promotion is the shared path  |
| (c) Many repos, sessions | Per repo, as in (a) or (b)                                                                                                     | A dedicated board with one group per set of peer repos; a dependency across groups names its group (ADR 0021)                                         | A session works one repo; cross-repo reads go through the graph | Scoped per project; cross-project recall is an explicit search |

**Rules that make the scenarios work:**

- **A reviewer hat starts cold.** It reads the handoff, the diff and the evidence, and nothing the
  author session wrote for itself. In scenario (a) this is the only thing that separates the two
  hats, because the person is the same. claude-mem injects recent notes at session start, so the
  reviewer hat must not use recall for the handoff under review (Q12). The same rule gives
  `review-handoff` its fresh-context sub-agent for big diffs.
- **One session, one worktree.** Two sessions in one checkout can switch each other's branch and
  leave each other's edits. A lease protects the handoff document, not the working tree. Each
  session that edits code works in its own worktree. This holds in every scenario: a solo person
  with an author hat and a reviewer hat open at the same time is two sessions.
- **AI is a member, not a person.** An AI session claims, works and releases like any session. It
  never holds a person's gate. Work given to an AI outside the board goes through the delegate
  suite, and `--executed-by hitl|afk` records whether a person watched.
- **A person's gate can carry a signed approval.** `handoff approve` signs the decision with the
  person's hardware key, and `handoff verify-approval` checks the signature, the touch, and that
  the approved sections did not change since (ADR 0031). Use it at the gates that sit on a handoff:
  spec gatekeep and slice approval, in scenario (a) and (b). It gates nothing, by design; it is
  evidence a reader checks. Two guards keep an agent session from approving its own draft: the
  hardware-key touch, and an advice hook that asks the person before an agent session runs
  `handoff approve` (v0.25.0).
- **The lead sees the whole group.** The lead's view is the board index across the group plus the
  tracker projection, not a new dashboard.
- **A session reads only its repo's board section.** The session-start banner shows the section
  of the repo the session runs in. Cross-repo work is a handoff with a dependency, never an edit in
  the sibling repo from this session.

## Lifecycle map

Phase numbers follow the design. **Owner today** is the design's current owner. Verdicts:
**keep** (the incumbent stays), **adopt** (x442 builds the skill), **adapt** (fold an idea into an
x442 skill), **use** (install upstream, pinned), **skip**.

| #   | Phase        | Owner today                                              | Recommendation                                                                                             |
| --- | ------------ | -------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------- |
| 0   | Set up repo  | x442 setup chain                                         | adapt: add `setup-skill-routing`; governance block in `initial-project`                                    |
| 1   | Pick up work | x442 `run-handoff`                                       | keep                                                                                                       |
| 2   | Shape        | Matt `grill-with-docs`, `domain-modeling`                | use (pinned); add pstack `sharpen` questions as an optional pre-grill                                      |
| 3   | Spec, plan   | superpowers `brainstorming` → `writing-plans`            | keep; `run-handoff` sets the `plan:` field (today the link is prose only)                                  |
| 4   | Slice        | x442 handoff orchestrator + slices                       | adapt: Matt `to-tickets` slicing rules and pstack `multi-phase-plan` verification boxes into `run-handoff` |
| 5   | Build        | superpowers plan engine + worktrees                      | keep; add the loop signals (section 5 notes)                                                               |
| 5a  | Delegate     | x442 delegate suite (personal)                           | adapt: `native` + `cli` backends; move to `engineering/`                                                   |
| 5b  | Test         | Matt `tdd` + `e2e-*`                                     | use (pinned); test pack chosen by the routing map                                                          |
| 6   | Verify       | superpowers `verification-before-completion`             | keep                                                                                                       |
| 6a  | Debug        | 9arm `debug-mantra` → superpowers `systematic-debugging` | **adopt** `x442-debug` (D1); suppress the others                                                           |
| 7   | Review       | Matt `code-review` + 9arm `scrutinize`                   | adopt `review-handoff`; needs an ADR in the design workspace to change the owner                           |
| 8   | Close        | x442 `run-handoff` release                               | adapt: the `ketchup`-style hand-back (every open call, a pick each, its risk)                              |
| 9   | Ship         | x442 tooling                                             | keep                                                                                                       |
| 10  | Learn        | Matt `domain-modeling` + 9arm `post-mortem`              | adopt `retro`; add the upstream watch (D2)                                                                 |
| X   | Orient       | graph hooks                                              | adapt: graph routing upgrades; pstack `why` as a routing line                                              |
| X   | Knowledge    | `CONTEXT.md` + ADRs                                      | interface only: ground and promote (D7)                                                                    |
| X   | Memory       | claude-mem (this user only)                              | interface only: recall and continuity (D8); every skill passes with no memory tool                         |

### Notes per phase

**0 · Set up.** `setup-skill-routing` (section 1) and the governance block (section 2).

**2 · Shape.** `grilling` is standalone, MIT, and active upstream, and it keeps no x442 state, so
rebuilding it gains nothing. Its gate is explicit: ask the whole frontier in one numbered round
with a recommended answer each, and do not act until the user confirms. Facts are the agent's job;
decisions are the user's.

**3 · Spec and plan.** The earlier draft of this report proposed an x442 `plan-handoff` built from
Matt's `to-spec` and `to-tickets`. Withdrawn. superpowers already owns this phase in daily use,
and the design suppresses the tracker skills because the board is the tracker of record. The gap
is smaller: no handoff sets `plan:` yet. `run-handoff` should set it when a plan exists.

**4 · Slice.** Take Matt's slicing rules (tracer-bullet vertical slices, blocking edges, "fits one
fresh context window", quiz the user until the breakdown is approved) and pstack's verification
boxes (unit, live, perf per slice). The boxes become the evidence the slice's release must show.

**5 · Build — loop signals.** One short section that every long task reads: re-reading an
unchanged file, the same command with the same arguments twice, and two failed fixes that share a
premise (pstack `attack-the-premise`: write the premise down and test it). 9arm `qwenchance`
thresholds are too aggressive; the delegate suite's "2 failures means misrouted" rule stays.
Inside one claimed slice, pstack's rule applies: do not stop for reversible steps; collect the
open calls for the close.

**6a · Debug (D1).** One x442 skill, `x442-debug`, built from the best parts:

| Part                                                       | Taken from                                             | How                    |
| ---------------------------------------------------------- | ------------------------------------------------------ | ---------------------- |
| Recite four steps first: reproduce, trace, falsify, ledger | 9arm `debug-mantra`                                    | idea only (no license) |
| Build a loop that can go red before any theory             | Matt `diagnosing-bugs`                                 | adapt (MIT)            |
| Prove the red is real with a forced mutation and a diff    | Matt `diagnosing-bugs`                                 | adapt (MIT)            |
| Root-cause phases; no fix before the cause                 | superpowers `systematic-debugging`                     | adapt (MIT)            |
| Binary-search the cause; ship only what evidence supports  | pstack `bug-fix` playbook, `principle-fix-root-causes` | adapt (MIT)            |
| Two fixes share a premise: write it down, test it          | pstack `principle-attack-the-premise`                  | adapt (MIT)            |
| Stop and ask when there is no reproduction                 | 9arm `debug-mantra`                                    | idea only              |
| Refuse a write-up without repro, cause and validated fix   | 9arm `post-mortem`                                     | idea only              |

The x442 part is the board: the breadcrumb ledger **is** the handoff's `## Ruled out` section, so a
debug session survives compaction and a new session does not repeat a disproved theory. The exit
artifact stays the design's: a root cause plus a test that failed before the fix. After it lands,
the routing map suppresses `debug-mantra`, `systematic-debugging` and `diagnosing-bugs`.

**7 · Review.** `review-handoff` merges:

1. **Necessity pass** — is the change needed, is there a simpler one (9arm `scrutinize`, idea only).
2. **Spec axis** (validate: right thing built?) — the handoff doc and its plan are the spec.
3. **Standards axis** (verify: built right?) — `AGENTS.md`, `CONTEXT.md`, the repo's sensors.
4. **Safety pass** — the graph finds the callers (`get_impact_radius`, compact); pstack
   `blast-radius` proves the change safe for them by running something.
5. **Proven findings only** (pstack `interrogate`) — each finding carries the command or test
   that shows it. A finding with no proof is a question, not a defect.
6. **Tier by blast radius** — the design's per-repo PR tier rule. Small diffs inline; big ones in
   a fresh-context sub-agent that did not write the code.
7. **Cross-model reviewers** only on request, with the call count shown and a yes first.
8. **Verdict** (ship / fix / rework / reject) feeds the release: `--for-review` hands it to a
   person; `done` needs the evidence the review produced.

**10 · Learn.** `retro` reads the session's handoffs and proposes, in order: a change in structure
or types, a check in a `verify-*.sh`, a hook or lint rule, a test, and last a line in `AGENTS.md`
(pstack `correct`, Matt `retro`). Two filters: **each new check must be seen to fail on the real
past mistake** before it lands (pstack `correct`), and an idea stays open only with an observed
failure (Matt `SCOPE.md`). pstack `reflect` adds: wait for approval before editing a skill, and
drop SHAs, versions and counts from lessons. The person picks what to apply.

**Knowledge (D7).** The design's LLM Wiki is the durable store: Shape grounds on it, Close
promotes the validated spec into it. omnigraph (a branchable graph database for agent memory,
with vector, BM25 and graph retrieval and no code indexing) is a candidate backend for the second
brain, next to the Obsidian wiki skills. That is a separate project. The SDLC skills need only two
calls: **ground** (read before writing a spec) and **promote** (write after a close). Today both
map to `CONTEXT.md` + ADRs, so the store can change later without touching a phase skill.

## Token reduction, ranked

| #   | Action                                                                                                                                  | Saves                          | Effort |
| --- | --------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------ | ------ |
| T0  | Measure: `/skill-doctor` before and after; `CRG_CONTEXT_HISTORY=1`; claude-mem session-start block                                      | proves the rest                | S      |
| T1  | Routing map, repo level: stop linking the team port, and packs a repo does not use                                                      | most of ~9.7k tokens / session | M      |
| T2  | `skillOverrides`: `name-only` or `user-invocable-only` for skills only a person starts (`repair-*`, `register-*`), no edit to the skill | listing tokens                 | S      |
| T3  | Routing map, task level: one visible router, hidden phase skills and principle leaves                                                   | listing + body tokens          | M      |
| T4  | Graph routing defaults: CRG `detail_level="compact"`, `include_source=True`; graphify `--budget`                                        | per graph query                | S      |
| T5  | Uninstall overlaps the routing map cannot hide (three debug skills, duplicate handoff skills)                                           | listing tokens                 | S      |
| T6  | Split big bodies into `references/` (under 500 lines, and under the 5k-token re-attach after compaction); `setup-project-tooling` first | ~10k tokens per load           | M      |
| T7  | `paths` triggers for domain packs (pattern 2)                                                                                           | packs load only on their files | S      |

T2 now uses a setting, not a frontmatter field, so third-party skills stay unedited and the
upstream watch diff stays clean. T3 and T7 still add frontmatter: check how Copilot, Gemini CLI and
Antigravity treat an unknown key before x442 ships it. Two costs to avoid when copying pstack's router: its Claude
Code port makes 22 skills read a 6 KB adapter first, and its setup writes a rules file that loads
in every session.

Matt's `writing-for-agents` rules apply to every new x442 skill: end each step with a checkable
completion criterion, write the positive target instead of a negation, delete any sentence whose
removal changes no behaviour, and do not restate what `--help` or a manifest already says.

## Skill quality checking

Three tiers, split by cost. Recommendation: one x442 skill, working name `check-skill`.

| Tier | What                                                                                                      | LLM calls       | Source                                               |
| ---- | --------------------------------------------------------------------------------------------------------- | --------------- | ---------------------------------------------------- |
| 0    | Lint: `x442-` prefix, no `:` in frontmatter, ~600-char description cap, body budget, no emoji, no `rm`    | none            | x442 `AGENTS.md` rules, `verify-no-rm.sh`            |
| 0    | Links **and `#anchors`** resolve; every `/skill-name` named in docs exists; claimed counts match the tree | none            | pstack `check-pstack-docs.mjs`                       |
| 0    | Writing rules (sentence length, numbered style rules) for the governance layer                            | none            | 80% ASD-STE100, pstack `unslop`                      |
| 0    | Upstream ledger complete: every adapted idea records source, path, commit, license                        | none            | D2                                                   |
| 0    | `claude plugin validate --strict` (manifest, paths, frontmatter parse)                                    | none            | Claude Code                                          |
| 0    | `/skill-doctor`: context cost and use count per skill, unused skills                                      | none (inferred) | Claude Code                                          |
| 1    | Harness grade: `verify-*.sh` on fixtures, idempotency, precondition refusal, aggregate                    | none            | x442 `harness/lib/`                                  |
| 1    | "Able to fail": a case counts only after its check was seen to fail                                       | none            | pstack `correct`, `create-formal-verification-skill` |
| 0    | Security scan: SkillSpector static, against a committed baseline; SARIF to code scanning                  | none            | NVIDIA SkillSpector (`--no-llm`)                     |
| 2    | Agent A/B: same prompt with and without the skill                                                         | yes             | `claude plugin eval`, skill-creator                  |
| 2    | Trigger eval: the description fires on the right prompts and not on others                                | yes             | skill-creator, `plugin eval` `tool_used: Skill`      |
| 2    | Pressure test for discipline skills: baseline run, record rationalisations, close loopholes               | yes             | superpowers `writing-skills`                         |

- **Tier 0 is the default** and runs at pre-commit and in CI. It closes backlog X5 (skill lint).
- **Tier 1 extracts the harness.** `harness/lib/` (`grade_common`, `aggregate`, `reorg`) and the
  two-layer contract (`verify-*.sh` + `grade.py`) become the skill's payload, so any repo grades
  its own skills the same way. Fixtures and iterations stay in each repo.
- **Tier 2 is opt-in.** It prints the call count (cases × runs × 2 arms, plus judge calls) and
  waits for a yes, capped at 3 runs per arm. Prefer `claude plugin eval` with its no-LLM graders
  (`regex`, `tool_used`, `file_exists`) over a new runner. Keep the x442 `grading.json` shape so
  tier 1 and tier 2 results aggregate together. Apply pstack's blinded-eval rules: no `eval`,
  `judge` or `rubric` in anything the candidate sees; grade which skill files the transcript
  opened instead of asking the candidate; use a judge from another model family that sees only
  sanitized labels.
- `plugin eval` is early access and Claude-only. Tier 2 degrades to "not available here" on other
  tools.

### Suite audit — the retro for the skill suite itself (D10)

`check-skill` grades one skill in its repo, at commit time. The suite audit looks at **everything
installed** on the machine — x442, the team port, third-party skills, plugins and MCP servers —
and compares it with the last audit. It is `retro` (phase 10) for the tools themselves.

**When it runs:**

| Trigger                                              | Mode                                                                 |
| ---------------------------------------------------- | -------------------------------------------------------------------- |
| Before a third-party skill or plugin is adopted      | **Gate.** Scan the source (Git URL or zip) before install            |
| After a big x442 change or release                   | **Before/after.** Snapshot before the branch, again after, then diff |
| After the monthly upstream watch pulls changes (D2)  | Before/after, over the pulled skills only                            |
| The installed skill set changed since the last audit | A session-start reminder: "suite audit due" (no LLM)                 |

The reminder compares a hash of the installed skill folders and plugin versions with the hash the
last audit recorded. Plugins update themselves (the claude-mem plugin cache already holds four versions), so a
change can arrive with no action by the person.

**The snapshot.** One JSON file per audit, kept in a local audit folder outside x442:

1. **Inventory** — every skill per tool, visible or hidden, with source and commit from the
   upstream ledger.
2. **Cost** — description chars of the visible listing (the ~9.7k-token measure), body size per
   skill. Deterministic, so it runs anywhere.
3. **Use** — `/skill-doctor`: context cost and use count per skill, unused skills. It runs inside a
   Claude Code session, so a person starts it; on other tools this part says "not available".
4. **Security** — SkillSpector static scan (`--no-llm`, JSON and SARIF) over every skill folder,
   with a `skillspector baseline` file. agent-scan only on request (see below).
5. **Quality** — `check-skill` tier 0 results.

**The diff is the report.** New security findings only (SkillSpector `--baseline` shows only what
is new), cost delta, skills that became visible, skills that stopped being used, sources whose
commit moved. Each finding goes through the `retro` order: a structural change, a check, a hook, a
test, and last a line in `AGENTS.md`. A person picks what to apply. A finding that stays is
accepted into the baseline with a reason, never deleted.

**What each tool sends out, and the default:**

| Tool                    | What leaves the machine                                                                                                    | LLM                | Default                                                               |
| ----------------------- | -------------------------------------------------------------------------------------------------------------------------- | ------------------ | --------------------------------------------------------------------- |
| `/skill-doctor`         | nothing beyond the Claude session                                                                                          | inside the session | person-started                                                        |
| SkillSpector, static    | dependency names and versions to OSV.dev; none with a local OSV database (`SKILLSPECTOR_OSV_DB_PATH`)                      | no                 | **on**                                                                |
| SkillSpector, LLM stage | the scanned file contents, to the chosen provider                                                                          | yes                | off; show the call count and wait for a yes; at most 3 skills per run |
| agent-scan `scan`       | skill content, MCP configs and tool descriptions to the Snyk API (secrets redacted first); needs `SNYK_TOKEN`; daily limit | not stated         | off; per run, x442's public skills only                               |
| agent-scan `inspect`    | nothing (no analysis)                                                                                                      | no                 | on, for the MCP inventory                                             |

Three rules follow from the table:

- **The team port never goes to a hosted scanner without the owner's permission.** That covers
  agent-scan and the SkillSpector LLM stage with a hosted provider. The static scan is safe for
  every suite.
- **Never pass `--dangerously-run-mcp-servers`.** agent-scan can start each configured stdio MCP
  server to read its tools. The audit reads configs, not live servers.
- **Record the token's name, `SNYK_TOKEN`, never its value**, as for every credential.

**What each tool adds that x442 lacks.** SkillSpector: 71 patterns over 17 categories (prompt
injection, data exfiltration, supply chain, AST taint tracking, YARA), dependency CVEs, and a
`SAFE | CAUTION | DO_NOT_INSTALL` verdict that maps straight onto the adoption gate. agent-scan:
MCP tool poisoning, tool shadowing and toxic flows across servers, which no file scanner sees.
`/skill-doctor`: real use counts, the only evidence that a skill can be removed. The secret guard
stays: agent-scan's hardcoded-secret check (W008) overlaps `secret-scan` but runs off the machine.

**x442's own skills in CI.** The SkillSpector static scan also fits `check-skill` tier 0: run it on
changed skill folders at pre-commit and in CI, `--fail-on-findings` against the committed
baseline, and upload the SARIF next to the CodeQL results.

## Graph tools

Upgrade graphify to 0.9.125 and refresh its stale Copilot skill (`graphify install --platform
copilot`). Then, in `setup-graph-hooks` / `repair-graph-hooks`:

| Change                                                                                | Why                                               | Verdict |
| ------------------------------------------------------------------------------------- | ------------------------------------------------- | ------- |
| Routing block: compact impact radius, `include_source` on search, graphify `--budget` | token cost per query                              | adopt   |
| `graphify section "X"` in the code↔docs lane                                          | read one section, not a whole file                | adopt   |
| pstack `why` (history from commits and PRs) as a routing line                         | no graph lane answers "why is it like this"       | adapt   |
| Refresh on `post-checkout`, `post-merge`, `post-rewrite` (mind worktrees)             | graph is stale after a branch switch or pull      | adapt   |
| `repair-graph-hooks` rebuilds once when the CRG schema version changes (13 → 15)      | schema changes are silent                         | adapt   |
| Opt-in `CRG_CONTEXT_HISTORY=1` in setup                                               | measure real savings                              | adopt   |
| `serve --http --multi-repo` for `register-cross-repo-graph`                           | load the embedding model once                     | later   |
| CRG `--steering`, Jedi enrichment, graphify `label` / `cluster-only`                  | add context per call, slow builds, or call an LLM | skip    |

When docs cite CRG savings, use the realistic 6.65x median (grep then read 3 files), not the 63x
headline.

## pstack and the human gate

pstack's design differs from this report's on one point. `principle-never-block-on-the-human`
says to proceed and then present on reversible work, and `worker.md` says to call no tool that
asks a person a question. pstack keeps the person at irreversible writes, product direction, and
an explicit go on a plan, not at the grill or the spec. It also breaks four of the user's rules
without a prompt: `arena`, `interrogate`, `swarm` and `eval` fan out with no call count;
`autonomous-run`, `autopilot-*` and `hillclimb` loop; and `poteto-mode` escalates to a stronger
model after two failures without asking.

The design's HITL dial already resolves this. HITL is heaviest at the two ends (design, close),
present at each seam, and thin through the build and test middle: one on-the-loop watcher plus a
circuit-breaker for sensitive actions. So the person owns grill, spec gatekeep, slice approval,
review tier and close. Inside one claimed slice, pstack's rule applies: no stop for reversible
steps; the open calls come back at close, each with a recommended pick and its risk.

## Recommended order

Each step ends with something measurable before the next one starts.

1. **Measure and probe (S).** The first suite audit snapshot — the "before" for everything that
   follows: `/skill-doctor`, the claude-mem session-start block (T0), and a SkillSpector static
   scan of every installed skill. Routing check: confirm `skillOverrides` and `paths` per repo in Claude Code, then find Copilot's equivalent. Graph
   routing defaults and graphify upgrade (T4).
2. **Routing map v1 (M).** Claude Code first. Repo-level packs and the team-port split (T1),
   `skillOverrides` for person-started skills (T2), `paths` for packs (T7), the personal memory line
   (D8). Measure again: tier 1 should fall from ~88 to 30–60 tokens per routed skill.
3. **Governance block and `check-skill` tier 0 (M).** The lint gates every skill that follows.
   Add the upstream ledger, the monthly watch (D2) and the suite audit skill (D10) here: their
   default modes are deterministic.
4. **Phase skills, one trigger at a time (L).** `x442-debug` → `review-handoff` → `retro`, plus the
   `run-handoff` additions (`plan:`, slicing rules, verification boxes, hand-back format). Each
   ships with a harness workspace, so tier 1 grades it from day one.
5. **Delegation backends (M).** `native` + `cli`; move the suite to `engineering/`.
6. **Routing map v2 (M).** Task-level router (T3) with hats (D9), then the other tools: Copilot
   first.
7. **`check-skill` tiers 1–2 (M).** Extract the harness; first real A/B on `review-handoff`.
8. **Team port.** Only what step 1–7 proved on personal repos.

The second brain (D7) runs as its own project. It meets the SDLC at ground and promote only.

The resulting flow, with the person's gates marked:

```text
grill (HITL) -> spec + plan (HITL gatekeep) -> slices (HITL approve)
  -> per slice: claim -> build -> test -> verify -> review-handoff (proven findings, tiered)
     -> close (evidence; open calls listed with a pick each; HITL by tier)
  -> ship -> retro (HITL picks environment changes) -> promote to the knowledge store
```

## Questions, accepted as recommended (2026-12-06)

The user accepted every recommendation below as written.

- **Q1. Description budget.** _Accepted:_ two budgets. A skill that stays visible keeps the
  ~600-char cap that `AGENTS.md` sets (Claude Code cuts at 1,536), because its description is its
  trigger. A routed entry in the route map aims at 30–60 tokens: trigger, "not for", path. Enforce
  both in tier 0. The saving comes from routing (T1–T3, T7), not from trimming triggers.
- **Q2. "use" or "adopt" for upstream skills (`grilling`, `tdd`, the superpowers plan engine).**
  _Accepted:_ use them pinned, with an entry in the upstream ledger and the monthly watch.
  Adopt only when a skill must read or write x442 state (board, routing map, sensors), or when the
  user decides to (debug, D1). This keeps the maintenance cost where x442 adds value.
- **Q3. Where the new skills go.** _Accepted:_ a new `sdlc/` category for phase skills
  (`x442-debug`, `review-handoff`, `retro`). `engineering/` keeps the setup and coordination layer
  (`setup-skill-routing`, `check-skill`) and gains the delegate suite once it has a `native`
  backend.
- **Q4. omnigraph.** _Answered (D7):_ second brain. _Accepted:_ a separate project. Compare
  omnigraph (needs a server; typed, branchable, hybrid retrieval) with a plain Obsidian markdown
  vault (no server, the wiki skills already installed) on one month of real notes before choosing.
- **Q5. The human-gate split.** _Accepted:_ the split stands. It is the design's HITL dial, applied
  to pstack's autonomy rule.
- **Q6. `plan-handoff`.** _Accepted:_ withdraw it. superpowers keeps spec and plan;
  `run-handoff` gains the `plan:` link and the slicing rules.
- **Q7. Where the routing map lives.** _Accepted:_ an `.agents/skills.json` cascade, the same
  shape as the other three x442 cascades. It renders into each tool's own switch: for Claude Code,
  `skillOverrides` and `enabledPlugins` — personal choices into `.claude/settings.local.json`
  (uncommitted), team packs into `.claude/settings.json` (committed) — and `paths` for packs.
- **Q8. Where design decisions are recorded.** _Accepted:_ a change of phase owner (for
  example, review moving to `review-handoff`) is an ADR in the design workspace. How x442
  implements it is an ADR in x442. The design names x442 skills; x442 never names the design
  workspace (standalone rule).
- **Q9. claude-mem's Copilot CLI context block.** Its Copilot CLI install writes a
  `<claude-mem-context>` block into `.github/copilot-instructions.md` of the folder it runs in.
  That is a committed file, and `initial-project` manages it. _Accepted:_ wire Copilot to
  claude-mem through the user-level MCP config only (add the entry by hand, or run the install
  outside any repo). The `initial-project` verifier warns when a committed instruction file carries
  a `claude-mem-context` block.
- **Q10. Copilot Memory repository facts.** They are shared with collaborators, but hosted,
  expiring and checked only by Copilot's judgment. _Accepted:_ leave them on and treat them
  as recall. A fact that matters lands in `CONTEXT.md` or an ADR. Revisit during the team port.
- **Q11. The word for a hat.** "Role" already names a standalone document's purpose in
  `CONTEXT.md`. _Accepted:_ add **Hat** to the glossary, defined as the part of the SDLC a
  session plays, with _Avoid: role, persona_.
- **Q12. Keeping the reviewer hat cold with claude-mem on.** The session-start injection cannot be
  scoped to one handoff today, as far as this report checked. _Accepted:_ a rule in
  `review-handoff` (no recall about the handoff under review), plus a spike on whether claude-mem
  can skip the injection for one session. If it can, the reviewer hat turns it off.
- **Q13. Where a session's hat is chosen.** _Accepted:_ at session start, from the claim. The
  author claims a handoff; the reviewer hat picks up a `review: pending` handoff; the lead hat
  opens the gates list. No new board field: the hat follows from what the session claims.
- **Q14. One skill or two for quality.** _Accepted:_ two. `check-skill` grades one skill in
  its repo at commit time and blocks. The suite audit (working name `audit-skills`) looks at the
  whole installed environment, compares snapshots, and proposes. Different scope, cadence and
  output. Both share the tier 0 checks. Do not name it `retro`: that is the project phase skill.
- **Q15. agent-scan sends skill content to Snyk.** _Accepted:_ keep it opt-in per run, for
  x442's public skills and for MCP servers you add, with `inspect` as the local default. Revisit if
  Snyk documents an offline mode.
- **Q16. SkillSpector's LLM provider.** _Accepted:_ `claude_cli`, which uses the Claude Code
  login already on the machine, so no new key. Run it only on findings the static stage marked
  `CAUTION`, with the call count shown first.
- **Q17. Tier 1 on Copilot.** Copilot reads personal skills from `~/.copilot/skills` and
  `~/.agents/skills` in every repo, and this check found no per-repo hide. _Accepted:_ keep
  only the router and governance there, and put the generated route map in Copilot's user-level
  instructions. Check Copilot's path-scoped instruction files as its pattern 2 in the routing check.
