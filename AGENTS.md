# AGENTS.md

A personal collection of reusable, model-agnostic agent skills that wire any repo for AI coding assistants (Claude Code, Antigravity, Gemini CLI, GitHub Copilot).

This repository is the **single source of truth** for AI assistants working in this project. Tool-specific overrides live in:

- [CLAUDE.md](CLAUDE.md) — Claude Code
- [ANTIGRAVITY.md](ANTIGRAVITY.md) — Antigravity
- [GEMINI.md](GEMINI.md) — Gemini CLI (transitioning to Antigravity, see migration link in GEMINI.md)
- [.github/copilot-instructions.md](.github/copilot-instructions.md) — GitHub Copilot

Read this file first, then your tool-specific file for any overrides.

## Project overview

`x442-skills` is a collection of agent skills — reusable, model-agnostic capability packs written in markdown. Skills extend an AI assistant's behavior in a discoverable, on-demand way: the assistant reads a skill's frontmatter to decide _when_ to invoke it, then loads the body for the _how_.

The repo contains **no application code**. Everything ships as markdown plus the occasional supporting reference file.

## Repository structure

```text
.
├── AGENTS.md                       # shared rules (this file)
├── CLAUDE.md                       # Claude-only overrides
├── ANTIGRAVITY.md                  # Antigravity-only overrides
├── GEMINI.md                       # Gemini-only overrides (deprecating — see GEMINI.md)
├── .github/copilot-instructions.md # Copilot-only overrides
├── README.md                       # human-facing project docs
├── CONTEXT.md                      # domain glossary (terms only, no implementation)
├── docs/adr/                       # architecture decision records
└── skills/
    └── <skill-name>/
        ├── SKILL.md                # frontmatter + body
        ├── references/             # optional supporting files (samples, data, docs)
        ├── scripts/                # optional executables for setup/automation skills
        └── assets/                 # optional bundled payloads (configs, templates)
```

## Skill authoring conventions

Every skill is a directory under `skills/` containing a `SKILL.md` with YAML frontmatter:

```markdown
---
name: x442-kebab-case-skill-name
description: Use when … — the triggers that tell the assistant WHEN to use this skill. Be specific.
---

Skill body — instructions, examples, checklists, references.
```

Rules:

- **`name`**: lowercase kebab-case, **`x442-`-prefixed**, matching the directory name's
  unprefixed part (folder `initial-project` → `name: x442-initial-project`). The directory stays
  **unprefixed**; the prefix lives in the frontmatter so the installed slash-command is
  unambiguous across environments (a skill from this repo never collides with a same-named
  personal or built-in skill) and shows on every install path — `npx skills add` and the Claude
  plugin marketplace read the frontmatter `name`, while the dev-loop link scripts also prefix the
  symlink directory.
- **`description`**: the only thing the assistant sees at discovery time. Lead with trigger conditions ("Use when…"), then the concrete phrases a user would say, then one line on what it does, and, where it chains, end with it ("Chains after X."). Keep under ~600 chars: the trigger phrases are what make a skill fire, so do not trim them to hit a shorter target.
- **No `:` in any frontmatter value** (`name`, `description`, `argument-hint`, …): a colon breaks how the frontmatter renders in markdown previews and naive parsers, even inside a `>-` block scalar where YAML itself would allow it. Use an em dash instead. Same rule as handoff titles.
- **Markdown-first**: most skills ship markdown only, with supporting samples/data under `references/`. Setup and automation skills _may_ ship executables (shell, Python) and config payloads — put runnable scripts under `scripts/` and bundled payloads (templates, config) under `assets/`. The no-destructive-shell-commands house rule still applies to every shipped file.
- **One skill, one purpose**: if a skill describes two unrelated workflows, split it.
- **Link, don't duplicate**: cross-reference other skills with relative links instead of copying their content.
- **When a `setup-*` skill owes a `repair-*` sibling**: only when it manages state **outside the files it wrote** — a database, leases, a daemon, an external tool install. That state is what re-running an installer cannot fix. Otherwise upgrade belongs inside the setup skill, repair is "re-run it", and drift detection belongs in `verify-*.sh`. `setup-graph-hooks` (a graph DB, embeddings, locks) and `setup-handoff` (a live board of leases and a generated index) qualify; `setup-project-tooling`, `setup-secret-guard` (files it wrote plus a marked block in a shared settings file — nothing else) and the `register-cross-repo-*` sync skills do not.
- **When a skill owes a payload version stamp**: only when it **copies artifacts into the target repo** that can then drift from what the skill ships. Such a skill owns `scripts/payload.version` and writes it on install. The stamp is a `.version` file at the payload root, or a marker comment when the assets have no root. The comparison belongs in `verify-*.sh`, because a session hook runs in the target repo and cannot reach the skill directory. Two gates run at pre-commit and in CI. `scripts/sync-fixture-boards.sh --check` keeps the harness fixture boards in step with the payload. [`scripts/verify-payload-version.sh`](scripts/verify-payload-version.sh) refuses a payload edit that does not move `payload.version`. It skips `*.selftest.sh`.

## Skill Index

One line per skill, by category. A skill is `beta` unless marked. The
[skills catalog](skills/README.md) holds each skill's full purpose, requirements and harness.

- `engineering`
  - `initial-project` (`stable`) — wire each AI tool to one shared `AGENTS.md`.
  - `setup-project-tooling` — commit, lint, release and editor tooling per language.
  - `setup-graph-hooks` (`stable`) — a self-updating code knowledge graph and its hooks.
  - `repair-graph-hooks` (`stable`) — smoke-test and repair the graph wiring and state.
  - `register-cross-repo-graph` (`stable`) — read-only graph access to sibling repos.
  - `setup-secret-guard` — redact credential values on the read path.
  - `setup-vault` — create or finish a knowledge vault in one run.
  - `setup-handoff` — install the lease-based handoff board and its hooks.
  - `run-handoff` — claim, work and release on the board.
  - `delegate-handoff` — hand a handoff to someone off the board.
  - `repair-handoff` — smoke-test and repair the board and its wiring.
  - `register-cross-repo-handoff` — one dedicated board for a group of peer repos.
  - `check-skill` — lint skills and docs, grade a harness, and measure a skill on request.
  - `setup-skill-routing` — render the skills routing map for each repo.
  - `audit-skills` — snapshot, diff and gate installed skills, plus the upstream watch.
  - `register-delegate-agents` — declare which agents a repo may delegate to.
  - `setup-delegate-agent` — install the dispatcher, consent gate and routing block.
  - `run-delegate-agent` — assess, ask, brief, dispatch, verify and report.
- `sdlc`
  - `debug` — find a bug's cause and prove the fix.
  - `review-handoff` — review a change against its handoff as the spec.
  - `retro` — group repeated mistakes and propose a fix for each.
  - `swarm-handoff` (`experimental`) — build the ready slices of a bundle in parallel.
  - `run-afk` (`experimental`) — build approved handoffs while the owner is away.
  - `run-rsi` (`experimental`) — alias that the owner types for a run that is a retro alone.
  - `ground` — read the knowledge vaults before a decision, and cite the pages.
  - `promote` — propose one page for a vault from finished work.
- `productivity`
  - `release-announcement` — turn a release into an announcement for its channel.
  - `research` — send one question to a second search engine and check each claim.

**New to a suite?** The [usage guides](docs/usage/README.md) are the layer above `SKILL.md` — what
a suite is for, what a real run looks like, and which situations it answers. The
[index](docs/usage/README.md) lists every guide written so far.

Folders stay unprefixed; the `x442-` prefix lives in each skill's frontmatter `name` (e.g.
`initial-project/` → `name: x442-initial-project`).

`personal/` skills depend on one machine's setup and are **not installed by default** — the link
scripts skip them unless you pass `--personal` (e.g. `scripts/link-claude-skills.sh --personal`),
so the default install stays safe to run on any checkout.

## House rules

- **Formatting**: defer to [.editorconfig](.editorconfig) — UTF-8, LF, 2-space indent, final newline. Markdown files keep trailing whitespace (line-break semantics).
- **No emojis** in skill content — `SKILL.md`, references, and docs — unless a skill is explicitly about emoji usage. Runtime output printed by a shipped script is not skill content.
- **No destructive shell commands** in examples. Use `trash` instead of `rm`; never demonstrate `rm -rf`, `git push --force`, or `git reset --hard` without an explicit safety rail.
  - **Exception — shipped tooling:** a script under `scripts/` or `skills/*/*/scripts/` may `rm -f` one named file it created, then `rmdir` the empty directory. Never `rm -r`, and never a literal path. [`scripts/verify-no-rm.sh`](scripts/verify-no-rm.sh) enforces the shape at pre-commit and in CI ([ADR 0028](docs/adr/0028-shipped-tooling-deletes-only-a-named-file-it-created.md)).
- **Python one-liners run isolated.** In shell under `scripts/` or `skills/*/*/scripts/`, `python3 -c`, `python3 -` and a script in a `mktemp` file carry `-I`, so a planted `json.py` cannot replace a module. Selftests are exempt. [`scripts/verify-python-isolated.sh`](scripts/verify-python-isolated.sh) enforces it at pre-commit and in CI.
- **Cite sources** when a skill encodes external API behavior or a vendor convention — link to the upstream doc so future-you can verify it still holds.
- **Voice**: imperative, second person ("Do X", "Avoid Y"). No marketing language.
- **Standalone repo — never reference another project.** Nothing committed here, commit messages included, may name, path to, or run code in another project. No real repo, team, service, group or product names, no `../<other-repo>/...` paths in config, hooks or scripts, and no paths on your machine (`/Users/NAME/...`). Install into a board, graph or workspace owned elsewhere _from_ here, and never commit the result here. Examples use neutral placeholders (`acme-api`, `acme-lib`, `svc-a`, `../workspace/src`). [`scripts/verify-standalone.sh`](scripts/verify-standalone.sh) enforces it; [docs/standalone-rule.md](docs/standalone-rule.md) says where its denylist lives and gives the escape hatch.

## Domain language

[CONTEXT.md](CONTEXT.md) is the glossary — the canonical term for each concept these skills
install into other repos, with the near-synonyms to avoid. Use its terms in skill content,
commit messages, and handoff docs; when a term is missing or wrong, fix the glossary rather
than inventing a local synonym. It is a glossary and nothing else — no schema listings, no
implementation detail. Decisions live in [docs/adr/](docs/adr/).

<!-- governance:begin initial-project 3 -->

## Working rules

### Coding — Karpathy guidelines

Bias toward caution over speed. For trivial tasks, use judgment.

1. **Think before coding.** State your assumptions. If several readings exist, present them. If something is unclear, stop and ask.
2. **Simplicity first.** Write the minimum code that solves the problem. Add no feature, abstraction, or flexibility that nobody asked for.
3. **Surgical changes.** Touch only what the request needs. Match the existing style. Remove only the orphans that your own change created.
4. **Goal-driven execution.** Turn the task into a check that can fail. Make a short plan with one verify step for each item. Loop until the check passes.

Full text and the success criteria: `.agents/governance/karpathy-guidelines.md`.

### Writing — 80% ASD-STE100

1. Use at most 25 words in a sentence, and at most 20 in an ordered-list step.
2. Write one idea in each sentence.
3. Use one term for one concept. Do not swap in a synonym.
4. Use the active voice and simple tenses.
5. Use plain words. Do not use phrasal verbs or idioms.
6. Keep articles, connectors, and needed qualifiers.
7. Leave code, identifiers, and quoted errors as they are.

Full text: `.agents/governance/writing-rules.md`.

### Principles — read on demand

Read the file under `.agents/governance/principles/` when its trigger applies:

- `laziness-protocol.md` — you refactor, size a diff, or want to add a layer.
- `subtract-before-you-add.md` — you plan an addition, a refactor, or a rewrite.
- `test-behavior-not-implementation.md` — you write, change, or keep a test.
- `prove-it-works.md` — you are about to say that a task is done.

Name a principle only if you read its file in this session, and say which decision it changed.

<!-- governance:end -->

## Commit conventions

Follow the [commit guidelines](skills/engineering/initial-project/references/commit-guidelines.md): Conventional Commits `type(scope): subject` (lowercase imperative subject, no trailing period). The enforced ruleset is [`commitlint.config.mjs`](commitlint.config.mjs) — the single source of truth; `setup-project-tooling` wires the husky `commit-msg` hook that enforces it locally.

**`.husky/` is committed on purpose — do not add it back to `.gitignore`.** `core.hooksPath` points at `.husky/` itself, and that setting lives in `.git/config`, which every git worktree of a clone shares. Track the hook files and a worktree gets them for free; ignore them and a worktree inherits a hooks path naming a directory it does not have, so git runs **no** hook at all — not commitlint, not lint-staged, not [`verify-standalone.sh`](scripts/verify-standalone.sh), not the graph post-commit refresh — and says nothing. Only `.husky/_`, husky's generated helper directory, stays ignored. `verify-project-tooling.sh` fails on both broken shapes.

A **fresh clone** still needs `pnpm run install:dev` once, to set `core.hooksPath`. Worktrees of that clone need nothing. (`install:dev` rather than a `prepare` script because `prepare` also runs on install in CI.)

## Workflow

To add a new skill:

1. Create `skills/<skill-name>/SKILL.md` with the frontmatter shape above.
2. Write the body — start with _when to use_, then _how_, then _examples_.
3. Give the skill an eval: add a `harness/<skill-name>-workspace/` with fixtures, cases, and a grader that wraps the skill's read-only `verify-*.sh`. See [docs/harness-structure.md](docs/harness-structure.md).
4. Commit. One skill per commit keeps history reviewable.

**CI runs on `main` only, after a merge.** Do not push a branch to make CI run. Before you merge a
branch into `main`, run both `pnpm run ci` (every job on the host; on macOS that is bash 3.2) and
`pnpm run ci:linux` (the ubuntu jobs in containers through [act](https://nektosact.com); bash 5.x),
and merge only when both pass. `ci:linux` needs the Docker daemon. It runs one at a time per
clone: a run from a second worktree waits for the first to end. Every workflow job calls
[`scripts/ci.sh`](scripts/ci.sh), so the local and the GitHub runs execute the same steps. A red
`main` is fixed with a new commit, not a revert.

Each step of `scripts/ci.sh` runs with traps in its environment: a scratch board, a git hooks folder,
a stub `agy` and an empty `HOME`. A `TRAP` line means that a suite took a setting from its caller. Fix
the suite: clear the setting there, or set its own. To find the cause of a red job, run it once with
`CI_TRAPS=off`.

To edit an existing skill: change `SKILL.md` in place; don't fork into a `v2/` directory.

## References

- Tool-specific overrides live in the per-AI files listed at the top.
- <!-- TODO: link to upstream skill-format spec once a canonical URL exists. -->

<!-- graph-hooks:begin (managed by setup-graph-hooks — do not edit between markers) -->

## Knowledge Graph (code navigation)

This repo has a self-updating code knowledge graph. **Before** you grep, find, glob, or read
several source files to answer a code question, query the graph. The session-start cheatsheet
lists the lanes and the live search tier. Route by **intent**:

| Intent                                 | Lane                                                               |
| -------------------------------------- | ------------------------------------------------------------------ |
| find code by meaning ("what does X")   | `semantic_search_nodes_tool(query=X)`                              |
| who calls / imports a known symbol     | `query_graph_tool(pattern=callers_of\|importers, target=X)`        |
| pre-refactor blast radius              | `get_impact_radius_tool(changed_files=[...])`                      |
| code review / PR impact                | `get_review_context_tool(changed_files=[...])`                     |
| architecture overview                  | `list_communities_tool()` — never `get_architecture_overview_tool` |
| explore / explain / onboard, code↔docs | `graphify query\|explain '<term>' --graph graphify-out/graph.json` |
| shortest path A→B                      | `graphify path '<A>' '<B>' --graph graphify-out/graph.json`        |
| exact string, config value, log text   | `grep` (append `--graph-tried` to bypass the graph gate)           |

- The lanes are **not a chain**. Use graphify for an exploratory question, up front. When a
  meaning-based search does not answer, go to `grep`: string literals, config values, comments
  and generated files are not in the AST graph.
- The search tier is what the repo can do: custom, local, or keyword. Custom vectors are read only
  when pinned: `semantic_search_nodes_tool(query=X, provider="openai", model="<model>")`. A
  keyword-tier result is still valid, and a shallow result is not a reason to grep.
- **State the `search_mode` when a search backs an answer.** The tool has no score threshold, so a
  weak result looks like a good one. If the live tier is vector but `search_mode` is `fts` or
  `keyword`, the vectors did not answer. Pin the model and retry; if it still degrades, `grep`.
- If no graph exists yet, ask to run `code-review-graph build`. Hooks refresh the graph after each
  turn and each commit, so do not rebuild it by hand.

<!-- graph-hooks:end -->

<!-- delegate:begin (managed by setup-delegate-agent — do not edit between markers) -->

## Delegation to a cheaper agent

Mechanical work can be handed to a cheaper agent, so this session's context and quota go on
judgment instead of bulk. An agent is either native, which the primary assistant runs from an agent
file, or cli, which runs as a separate CLI process.

Primary assistant here is **`claude`**. Delegation mode is **`manual`**.

Agents in this scope, **tried in this order** —

| #   | Agent         | Backend                | Adapter | Model | Context | Party          | Good for |
| --- | ------------- | ---------------------- | ------- | ----- | ------- | -------------- | -------- |
| 1   | `sonnet-high` | native (`sonnet-high`) | —       | —     | —       | **same-party** | `*`      |

A native agent is dispatched with the `Agent` tool and the agent file named in its roster row.

Every brief names `.agents/delegate/worker.md` as the first file to read.

Every agent here is either on this machine or already sees this code as your primary assistant, so delegating adds no new observer.

Manual mode — every dispatch prompts before it runs.

**Assess, ask, then dispatch — never dispatch first.**

```text
may_escalate = complexity(task) > CEILING
delegate     = not may_escalate
```

Route by what the work _is_, not by how big it feels:

| Signal                                                                  | Route              |
| ----------------------------------------------------------------------- | ------------------ |
| Mechanical bulk — codemods, renames, formatting, docstrings, log triage | delegate           |
| Long batch where wall-clock does not matter                             | delegate           |
| Needs this conversation's accumulated context                           | **keep it here**   |
| Novel architecture, ambiguous requirements, security review             | **keep it here**   |
| Touches `.env`, `.env.*`, `secrets/**`, `*.pem`, …                      | **never delegate** |

Say **"don't delegate"** (or "do it yourself", "keep this here") to suppress delegation entirely
for a request. That overrides everything below, including auto mode.

Full discipline — the assessment rubric, how to write a brief, and the failure-mode table — lives
in the `run-delegate-agent` skill. Load it before your first dispatch.

<!-- delegate:end -->
