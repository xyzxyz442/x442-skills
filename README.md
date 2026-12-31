# x442-skills

My personal collection of agent skills — reusable, model-agnostic capability packs I use to wire
any repo for AI coding assistants (Claude Code, Antigravity, Gemini CLI, GitHub Copilot). This is
a personal-first workshop: I build, dogfood, and iterate on skills here, and may polish a few up
for sharing later.

> **Status:** eighteen skills under `skills/engineering/` — the project-setup chain
> ([`initial-project`](skills/engineering/initial-project/SKILL.md),
> [`setup-project-tooling`](skills/engineering/setup-project-tooling/SKILL.md) _(beta)_,
> [`setup-secret-guard`](skills/engineering/setup-secret-guard/SKILL.md) _(beta)_), the vault setup
> ([`setup-vault`](skills/engineering/setup-vault/SKILL.md) _(beta)_), the skill lint
> ([`check-skill`](skills/engineering/check-skill/SKILL.md) _(beta)_), the skill routing map
> ([`setup-skill-routing`](skills/engineering/setup-skill-routing/SKILL.md) _(beta)_), the skill audit
> ([`audit-skills`](skills/engineering/audit-skills/SKILL.md) _(beta)_), the
> **graph suite** ([`setup-graph-hooks`](skills/engineering/setup-graph-hooks/SKILL.md),
> [`repair-graph-hooks`](skills/engineering/repair-graph-hooks/SKILL.md),
> [`register-cross-repo-graph`](skills/engineering/register-cross-repo-graph/SKILL.md)), and the
> **handoff suite** ([`setup-handoff`](skills/engineering/setup-handoff/SKILL.md),
> [`run-handoff`](skills/engineering/run-handoff/SKILL.md),
> [`delegate-handoff`](skills/engineering/delegate-handoff/SKILL.md),
> [`repair-handoff`](skills/engineering/repair-handoff/SKILL.md),
> [`register-cross-repo-handoff`](skills/engineering/register-cross-repo-handoff/SKILL.md)) — all
> five _beta_. `skills/productivity/` holds
> [`release-announcement`](skills/productivity/release-announcement/SKILL.md) _(beta)_ and
> [`research`](skills/productivity/research/SKILL.md) _(beta)_,
> `skills/sdlc/` holds eight phase skills, [`debug`](skills/sdlc/debug/SKILL.md) _(beta)_,
> [`review-handoff`](skills/sdlc/review-handoff/SKILL.md) _(beta)_,
> [`retro`](skills/sdlc/retro/SKILL.md) _(beta)_,
> [`swarm-handoff`](skills/sdlc/swarm-handoff/SKILL.md) _(experimental)_,
> [`run-afk`](skills/sdlc/run-afk/SKILL.md) _(experimental)_ and its alias
> [`run-rsi`](skills/sdlc/run-rsi/SKILL.md) _(experimental)_,
> [`ground`](skills/sdlc/ground/SKILL.md) _(beta)_ and
> [`promote`](skills/sdlc/promote/SKILL.md) _(beta)_, and `skills/engineering/` also holds the _beta_ **delegate suite**
> ([`register-delegate-agents`](skills/engineering/register-delegate-agents/SKILL.md),
> [`setup-delegate-agent`](skills/engineering/setup-delegate-agent/SKILL.md),
> [`run-delegate-agent`](skills/engineering/run-delegate-agent/SKILL.md)).
> See the [skills catalog](skills/README.md) for the full detail.

## Philosophy

The design these skills share — and what they wire into the repos they touch:

- **One shared `AGENTS.md`.** Cross-tool guidance lives in a single source of truth; each tool's
  own file just loads it. No copy-paste drift across `CLAUDE.md` / `GEMINI.md` / `ANTIGRAVITY.md`.
- **Tool-generic.** A skill targets the behavior, not one vendor — the same skill wires Claude
  Code, Antigravity, Gemini CLI, and GitHub Copilot.
- **Model-agnostic markdown.** A skill is frontmatter (_when_ to use) plus a body (_how_). Setup
  skills may also ship `scripts/` and `assets/`; everything else is plain markdown.
- **Query, don't grep.** Repos get a self-updating code knowledge graph so agents ask the graph
  for structure instead of re-reading files.

## Roadmap

- [x] **Iteration 0** — bootstrap: AI context files ([AGENTS.md](AGENTS.md), [CLAUDE.md](CLAUDE.md), [ANTIGRAVITY.md](ANTIGRAVITY.md), [GEMINI.md](GEMINI.md), [.github/copilot-instructions.md](.github/copilot-instructions.md)), license, editor config, dev-loop scripts under `scripts/`.
- [x] **Iteration 1** — first skills land under `skills/engineering/`: [`initial-project`](skills/engineering/initial-project/SKILL.md), [`setup-project-tooling`](skills/engineering/setup-project-tooling/SKILL.md) _(experimental at the time; now beta)_, and [`setup-graph-hooks`](skills/engineering/setup-graph-hooks/SKILL.md) (both of which `initial-project` offers to run on completion).
- [ ] **Iteration 2** — the eval harness — fixtures, graders, and A/B benchmarks that score what a skill actually produces — lands in [`harness/`](harness/README.md), specced by [docs/harness-structure.md](docs/harness-structure.md) and built on the per-skill read-only `verify-*.sh` checkers. Shipped so far: the shared graders (in `check-skill`) plus **twenty-six** workspaces — twenty-five grading the shipped skills (including a behavioral `setup-graph-hooks` fixture that proves the wired hooks actually steer a search), plus `agents-md-blocks-workspace` for the cross-skill `AGENTS.md` managed-block invariant no single-skill workspace can catch, and the first committed benchmark iterations — deterministic `+1.00` A/B runs for [`setup-graph-hooks`](harness/setup-graph-hooks-workspace/iterations/iteration-1) and [`setup-project-tooling`](harness/setup-project-tooling-workspace/iterations/iteration-1) that exercise the grade → aggregate → benchmark pipeline end-to-end. All three tiers of [`check-skill`](skills/engineering/check-skill/SKILL.md) have shipped, and the first **agent** A/B (LLM-driven, to measure whether a skill helps a model) is committed for [`review-handoff`](harness/review-handoff-workspace/iterations/iteration-1). Still open: an agent A/B for the other skills.
- [ ] **Iteration 3** — TBD. <!-- TODO -->

## Layout

```text
.
├── AGENTS.md                       # shared rules for all AI assistants (source)
├── CLAUDE.md                       # Claude Code overrides (imports AGENTS.md)
├── ANTIGRAVITY.md                  # Antigravity overrides
├── GEMINI.md                       # Gemini CLI overrides (deprecating)
├── .github/copilot-instructions.md # GitHub Copilot overrides
├── .vscode/settings.json           # wires Copilot to AGENTS.md
├── .mcp.json                       # code-review-graph MCP server (repo dogfoods setup-graph-hooks)
├── .claude/                        # Claude Code config: settings.json (committed hooks); settings.local.json is gitignored
├── .editorconfig                   # UTF-8, LF, 2-space indent, final newline
├── LICENSE                         # MIT
├── scripts/
│   ├── link-generic-skills.sh      # symlinks skills/**/ into ~/.agents/skills/ (generic default)
│   ├── link-claude-skills.sh       # symlinks skills/**/ into ~/.claude/skills/ (Claude Code)
│   └── list-skills.sh              # lists every SKILL.md in the repo
├── harness/                        # skill eval harness: fixtures, graders, A/B benchmarks
│   ├── lib/                        # selftest helpers (the grading library is in check-skill)
│   └── <skill>-workspace/          # evals/ + fixtures/ + grade.py + iterations/
└── skills/
    ├── README.md                   # skills catalog: categories, status, per-skill detail
    ├── engineering/                # category README + skills
    │   ├── initial-project/        # SKILL.md + references/ + scripts/
    │   ├── setup-project-tooling/  # SKILL.md + assets/ + scripts/  (beta)
    │   ├── setup-graph-hooks/      # SKILL.md + scripts/ + assets/
    │   ├── repair-graph-hooks/     # SKILL.md only  (reuses setup-graph-hooks scripts)
    │   ├── register-cross-repo-graph/  # SKILL.md + scripts/ + assets/
    │   ├── setup-secret-guard/     # SKILL.md + scripts/ + assets/  (beta)
    │   ├── setup-vault/            # SKILL.md + scripts/ + references/  (beta)
    │   ├── setup-handoff/          # SKILL.md + scripts/ + assets/  (beta)
    │   ├── run-handoff/            # SKILL.md only  (beta)
    │   ├── delegate-handoff/       # SKILL.md only  (beta)
    │   ├── repair-handoff/         # SKILL.md only  (beta; reuses setup-handoff scripts)
    │   ├── register-cross-repo-handoff/  # SKILL.md + scripts/ + assets/  (beta)
    │   ├── register-delegate-agents/  # SKILL.md + scripts/  (beta)
    │   ├── setup-delegate-agent/   # SKILL.md + scripts/ + assets/ + references/  (beta)
    │   └── run-delegate-agent/     # SKILL.md only  (beta)
    ├── sdlc/                       # category README + phase skills
    │   ├── debug/                  # SKILL.md + scripts/  (beta)
    │   ├── review-handoff/         # SKILL.md + references/  (beta)
    │   ├── retro/                  # SKILL.md + scripts/  (beta)
    │   ├── swarm-handoff/          # SKILL.md + references/  (experimental)
    │   ├── run-afk/                # SKILL.md + references/ + scripts/  (experimental)
    │   ├── run-rsi/                # SKILL.md only, an alias of run-afk  (experimental)
    │   ├── ground/                 # SKILL.md + scripts/  (beta)
    │   └── promote/                # SKILL.md  (beta)
    ├── productivity/               # category README + skills
    │   ├── release-announcement/   # SKILL.md only  (beta)
    │   └── research/               # SKILL.md + scripts/  (beta)
    └── personal/                   # category README  (not promoted — --personal)
```

Skills are grouped by category under `skills/`; the [skills catalog](skills/README.md)
documents the full set of categories (`engineering/`, `sdlc/`, `productivity/`, `misc/`, `personal/`,
`in-progress/`, `deprecated/`) and which are promoted.

## Install

Pick one of three paths depending on your situation.

### 1. Quickstart via the `skills` CLI (recommended general path)

The [`skills`](https://github.com/vercel-labs/skills) CLI installs this repo's skills into every supported agent in one shot:

```bash
npx skills add git@github.com:xyzxyz442/x442-skills.git
```

### 2. Tool-specific install

Prefer your tool's native install path. The `npx skills add … -a <agent>` form is listed underneath each as an optional fallback (see [supported agents](https://github.com/vercel-labs/skills#supported-agents)).

#### Claude Code

```bash
claude plugin marketplace add xyzxyz442/x442-skills
```

Then, inside a Claude Code session:

```text
/plugin install <skill-name>@x442-skills
```

Optional fallback: `npx skills add git@github.com:xyzxyz442/x442-skills.git -a claude-code`. Overrides live in [CLAUDE.md](CLAUDE.md).

#### GitHub Copilot (VS Code)

Open the repo in VS Code. [.vscode/settings.json](.vscode/settings.json) sets `chat.agentFilesLocations` so [AGENTS.md](AGENTS.md) loads automatically into Copilot Chat.

Optional fallback: `npx skills add git@github.com:xyzxyz442/x442-skills.git -a github-copilot`. Overrides live in [.github/copilot-instructions.md](.github/copilot-instructions.md).

#### Antigravity CLI

```bash
antigravity install xyzxyz442/x442-skills
```

Optional fallback: `npx skills add git@github.com:xyzxyz442/x442-skills.git -a antigravity`. Overrides live in [ANTIGRAVITY.md](ANTIGRAVITY.md).

#### Gemini CLI

> [!WARNING]
> Gemini CLI is transitioning to Antigravity CLI (sunset **2026-06-18** for consumer tiers). For new setups, prefer Antigravity. Details: <https://goo.gle/gemini-cli-migration>.

```bash
gemini extensions install xyzxyz442/x442-skills
```

Optional fallback: `npx skills add git@github.com:xyzxyz442/x442-skills.git -a gemini-cli`. Overrides live in [GEMINI.md](GEMINI.md).

### 3. From source (dev loop / dogfooding)

For working on a skill in this repo and having your AI pick it up immediately:

```bash
git clone git@github.com:xyzxyz442/x442-skills.git
cd x442-skills
./scripts/link-generic-skills.sh # generic install: symlinks each skills/**/ into ~/.agents/skills/
./scripts/link-claude-skills.sh  # Claude Code: symlinks ~/.agents/skills/ entries into ~/.claude/skills/
```

Skills install once into the generic `~/.agents/skills/` location (read by any AGENTS.md-aware CLI);
tool-specific scripts then symlink from there into the tool's own directory rather than back to the
repo. `link-claude-skills.sh` runs the generic install for you first, so the chain is
`repo → ~/.agents/skills → ~/.claude/skills`. Each linked skill is prefixed with `x442-`
(e.g. `x442-initial-project`) so it can't collide with a same-named built-in skill. Dedicated
scripts for Antigravity / Gemini / Copilot land in a later iteration.

## Skills overview

Twenty-seven skills: eighteen under [`engineering`](skills/engineering/), seven under
[`sdlc`](skills/sdlc/), and two under [`productivity`](skills/productivity/). The
[`personal`](skills/personal/) category holds none now (not
promoted — install with `--personal`). The [skills catalog](skills/README.md) has the full detail
(status, prerequisites, verification harness, conventions).

### Project setup

| Skill                                                                        | Status   | What it does                                                                                                                                                                                                                                                                                                                        |
| ---------------------------------------------------------------------------- | -------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [`initial-project`](skills/engineering/initial-project/SKILL.md)             | `stable` | Sets up a project's AI assistant config around a shared `AGENTS.md`, then offers to run `setup-project-tooling`, `setup-graph-hooks`, `setup-handoff`, and `setup-secret-guard`.                                                                                                                                                    |
| [`setup-project-tooling`](skills/engineering/setup-project-tooling/SKILL.md) | `beta`   | Detects the project profile and scaffolds matching dev tooling: commitlint + husky, lint-staged/prettier/ruff/black/sqlfluff, a VS Code workspace, and release-it (offered as a migration off commitizen and standard-version).                                                                                                     |
| [`check-skill`](skills/engineering/check-skill/SKILL.md)                     | `beta`   | A no-LLM lint for skills and docs — frontmatter, links, emoji, destructive commands, sentence length and plain words. Every rule is a two-way ratchet against a committed baseline, so a repo with old findings can adopt it. Also grades every harness workspace with no LLM, and measures a skill with and without it on request. |
| [`setup-skill-routing`](skills/engineering/setup-skill-routing/SKILL.md)     | `beta`   | Keep one `.agents/skills.json` cascade as the routing map and render it into Claude Code `skillOverrides`, per-repo `enabledPlugins`, pack pointers, a memory line and GitHub Copilot `disabledSkills`, so a session lists only the skills its repo uses.                                                                           |
| [`audit-skills`](skills/engineering/audit-skills/SKILL.md)                   | `beta`   | Snapshot every installed skill, plugin and MCP server, diff two snapshots, gate a third-party source before install, and watch upstream monthly. No LLM; it proposes and never blocks.                                                                                                                                              |
| [`setup-secret-guard`](skills/engineering/setup-secret-guard/SKILL.md)       | `beta`   | Installs the secret guard so credential values never reach a transcript — a read-path guard that masks each value as a stable fingerprint, plus the shared `secret-scan` / `redact-view` engine. One home-layer install covers every repo.                                                                                          |
| [`setup-vault`](skills/engineering/setup-vault/SKILL.md)                     | `beta`   | Creates or finishes a knowledge vault in one run: `claude-obsidian` for the notes, then the agent rules, commit linting, ignore rules and secret rules, with one preview and one yes.                                                                                                                                               |

### Graph suite — query, don't grep

| Skill                                                                                | Status   | What it does                                                                                                                        |
| ------------------------------------------------------------------------------------ | -------- | ----------------------------------------------------------------------------------------------------------------------------------- |
| [`setup-graph-hooks`](skills/engineering/setup-graph-hooks/SKILL.md)                 | `stable` | Wires a repo for a self-updating code knowledge graph (code-review-graph + graphify) so agents query the graph instead of grepping. |
| [`repair-graph-hooks`](skills/engineering/repair-graph-hooks/SKILL.md)               | `stable` | Smoke-tests graph-tool integrity, then re-checks, validates, and repairs the graph-hooks wiring and graph state.                    |
| [`register-cross-repo-graph`](skills/engineering/register-cross-repo-graph/SKILL.md) | `stable` | Declares sibling repos in a `.graph-repos.json` cascade, then registers/merges their graphs for read-only cross-repo access.        |

### Handoff suite — claim before you work, release when you stop

| Skill                                                                                    | Status | What it does                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| ---------------------------------------------------------------------------------------- | ------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [`setup-handoff`](skills/engineering/setup-handoff/SKILL.md)                             | `beta` | Installs the lease-based board (`.agents/handoff/`) so multiple agents/sessions/repos share code without clobbering — atomic claim/release, per-tool enforcement hooks (one primary gets the deny gate), legacy-install migration. Detects an existing board in the repo and two parent levels and asks when that is ambiguous; records one developer's board in `handoff.local.json`; suggests, never writes, the ignore rules a board needs. On Claude Code, restores held handoffs' context after compaction (not possible on Gemini CLI or Copilot CLI); `handoff show` reads a doc by id. |
| [`run-handoff`](skills/engineering/run-handoff/SKILL.md)                                 | `beta` | The claim → work → release discipline over an installed board: check it, claim before editing, release with an honest status (`done` requires evidence). `checkpoint` publishes progress without releasing; `move` transfers a handoff to another board, gated by its git remote; `--ref` points a handoff at its ticket in the board's external tracker. Bundle children are sized as slices and confirmed before filing; failed approaches go in `## Ruled out`; solo session continuity stays off the board.                                                                                |
| [`delegate-handoff`](skills/engineering/delegate-handoff/SKILL.md)                       | `beta` | Judgment for handing a handoff to someone outside the board — is it brief-able, and how to review what comes back. Drives `export` / `import --result`; import never sets `status`.                                                                                                                                                                                                                                                                                                                                                                                                            |
| [`repair-handoff`](skills/engineering/repair-handoff/SKILL.md)                           | `beta` | Smoke-tests the `handoff` CLI, then repairs the board state a re-install cannot touch — index drift, orphaned leases, doc frontmatter, section resolution, orphaned delegations.                                                                                                                                                                                                                                                                                                                                                                                                               |
| [`register-cross-repo-handoff`](skills/engineering/register-cross-repo-handoff/SKILL.md) | `beta` | Stands up a multi-group fleet from a `.agents/handoff.json` cascade: a dedicated board owned by no repo, each member wired to its own sub-indexed section. The user layer of the cascade is opt-in.                                                                                                                                                                                                                                                                                                                                                                                            |

### Delegate suite — hand mechanical work to a cheaper agent (`engineering/`)

| Skill                                                                              | Status | What it does                                                                                                                                                 |
| ---------------------------------------------------------------------------------- | ------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| [`register-delegate-agents`](skills/engineering/register-delegate-agents/SKILL.md) | `beta` | Manages the `.agents/delegate.json` cascade — declare agents in an uncommittable layer, narrow per repo, set the primary assistant.                          |
| [`setup-delegate-agent`](skills/engineering/setup-delegate-agent/SKILL.md)         | `beta` | Installs the dispatcher, per-vendor adapters, consent gate and credential scanning, and renders an `AGENTS.md` routing block from the agents a repo permits. |
| [`run-delegate-agent`](skills/engineering/run-delegate-agent/SKILL.md)             | `beta` | The assess → ask → brief → dispatch → verify → report discipline; the user approves before anything is dispatched.                                           |

### SDLC — phase skills

| Skill                                                   | Status         | What it does                                                                                                                                                                                                       |
| ------------------------------------------------------- | -------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| [`debug`](skills/sdlc/debug/SKILL.md)                   | `beta`         | Finds a bug's cause and proves the fix: a loop that goes red before any theory, ruled-out theories kept on the handoff board, and a regression test that failed before the fix.                                    |
| [`review-handoff`](skills/sdlc/review-handoff/SKILL.md) | `beta`         | Reviews a change cold against its handoff as the spec: spec and standards kept apart, a defect reported only with the command that proves it, and the verdict written as a handoff release.                        |
| [`retro`](skills/sdlc/retro/SKILL.md)                   | `beta`         | Reads the handoff board and git history since the last retro, groups repeated mistakes into classes, and proposes the highest fix for each. The person picks.                                                      |
| [`swarm-handoff`](skills/sdlc/swarm-handoff/SKILL.md)   | `experimental` | Builds the ready slices of a bundle in parallel, one worker for each, after the person approves the call count. Every slice goes back for review.                                                                  |
| [`run-afk`](skills/sdlc/run-afk/SKILL.md)               | `experimental` | Builds approved handoffs while the owner is away, with a build session and a cold review for each one, and leaves a report on the board. The owner types one yes, and the run merges only into its own run branch. |
| [`run-rsi`](skills/sdlc/run-rsi/SKILL.md)               | `experimental` | An alias that the owner types for a `run-afk` run with a retro and no handoffs. The retro scores the last fixes, picks new ones, and the run builds them. No session lists it.                                     |
| [`ground`](skills/sdlc/ground/SKILL.md)                 | `beta`         | Finds pages in the knowledge vaults that a folder may read, and cites each one before a decision. A map outside every repo holds the vault names and the policy.                                                   |
| [`promote`](skills/sdlc/promote/SKILL.md)               | `beta`         | Proposes at most one page for a vault from finished work, checks it for blocked terms and private links, and saves it after one yes.                                                                               |

### Productivity

| Skill                                                                       | Status | What it does                                                                                                                                                |
| --------------------------------------------------------------------------- | ------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [`release-announcement`](skills/productivity/release-announcement/SKILL.md) | `beta` | Turns a tagged version and its changelog into a user-facing announcement shaped for its channel (GitHub release, Slack, email). Can emit a second language. |
| [`research`](skills/productivity/research/SKILL.md)                         | `beta` | Sends one approved question to the Antigravity CLI as a second search engine, opens the page behind each claim that matters, and recommends one next step.  |

This repo dogfoods `setup-graph-hooks` on itself — see [`.claude/`](.claude/) and [`.mcp.json`](.mcp.json).

## References

Some skills in this repo build on external prior art:

- [`setup-graph-hooks`](skills/engineering/setup-graph-hooks/SKILL.md) adapts setup steps from
  [_Graphify + code-review-graph: Build a Self-Updating Knowledge Graph for Claude Code and Other AI_](https://dev.to/mir_mursalin_ankur/graphify-code-review-graph-build-a-self-updating-knowledge-graph-for-claude-code-and-other-ai-j1m)
  by Mir Mursalin Ankur.
- [`initial-project`](skills/engineering/initial-project/SKILL.md) incorporates concepts from
  [multica-ai/andrej-karpathy-skills](https://github.com/multica-ai/andrej-karpathy-skills) — the
  Karpathy coding guidelines it wires into `AGENTS.md`.

## License

MIT — see [LICENSE](LICENSE).
