---
name: x442-setup-project-tooling
description: >-
  Use after initial-project, or whenever setting up project dev tooling — commit conventions
  (commitlint + husky), staged-file lint/format (lint-staged), a VS Code workspace, or release
  automation (release-it), including migrating off commitizen and standard-version, or a Python
  project and its CI from pip, Poetry or Pipenv to uv. Detects the
  language and recommends a category for you to confirm, then applies a common base plus
  per-language config. Fully supports Python, Node/TypeScript (strict), Rust, Go, Unity and
  Obsidian vaults; other languages get the common base to customize.
---

# setup-project-tooling

> **Status: beta.** Usable on Node/TypeScript, Python, Rust, Go and Unity repos, with one rough edge
> — there is no installer script, so every merge below is applied by the agent from this body.
> Review the diff before committing it. A knowledge vault is the exception: it has a script.

Scaffold a project's dev tooling to match what it actually is. Detect the language(s), **recommend a
category for the user to confirm** (frontend / backend / library / other), then wire tooling in two
layers: a **common base** every repo gets, plus **per-language config** layered on top. Everything is
Node-rooted: husky, commitlint, lint-staged, and release-it live in `package.json`, so a
`package.json` must exist (the skill creates a minimal one for a greenfield repo) even when the code
itself is Python, Rust, Go or SQL. A language's own code tools and their version pins are the
exception: they stay in that language's ecosystem (ruff and black through uv, rustfmt and clippy
through rustup, golangci-lint through `go tool`), never in `package.json`. Prettier formats only
the file types no language tool covers (JSON, YAML, Markdown, shell).

Fully supported languages today: **Python** (plus a **Python-stream** Flink-SQL flavor),
**Node/TypeScript strict** (NestJS / Next.js), **Rust**, **Go**, and **Unity** projects (see
[Unity](references/unity.md)). Any other language (C#, Helm, …) gets the **common base only** — the user adds
their own language-specific config from there.

Runs as a repo-onboarding step, typically right after [`initial-project`](../initial-project/SKILL.md)
has created `AGENTS.md`. It is separate from `initial-project` on purpose: that skill owns
AI-assistant configuration; this one owns dev tooling.

## When to use

Use when the user wants to set up or standardize commit messages, pre-commit lint/format, editor
settings, or releases — e.g. "set up commitlint", "add lint-staged", "wire prettier/husky",
"configure the VS Code workspace", "set up release-it". Run from the target project's root.

Everything here is idempotent: detect each piece and skip what is already present. Never overwrite a
config the repo already has unless the user asks; merge into `package.json`, `.vscode/settings.json`,
and `.lintstagedrc.json` round-trip (parse → mutate → write), never splice with `sed`.

## Prerequisites & platform support

The skill's own steps are agent-driven — there is no installer script, so the assistant applies
every merge from this body. The host needs little beyond a shell at the project root. The
dependencies below are for the hooks the skill wires, the bundled bootstrap, and the verifier.

- **Node — hard, in every category.** husky, commitlint, lint-staged, and release-it are npm
  packages declared in `package.json`, so a Python or SQL repo needs Node too. The skill creates a
  minimal `package.json` for a greenfield repo; it does not install Node.
- **Package manager — `packageManager`, then the lockfile.** A `packageManager` field in
  `package.json` (`"yarn@4.5.0"`) names it outright and wins, so a repo that gitignores its lockfile
  is not mistaken for npm. Otherwise `pnpm-lock.yaml` → pnpm, `yarn.lock` → yarn, `bun.lockb` → bun,
  anything else → npm. `initialize.sh` provisions pnpm and yarn through
  `corepack`, and stops with an "install Node.js and retry" message when corepack is absent. npm
  ships with Node; bun must already be installed.
- **Runtime:** `bash` and `git`. `scripts/husky.sh install` sets `core.hooksPath` and refuses to
  run outside a git working tree.
- **Python repos only:** [uv](https://docs.astral.sh/uv/getting-started/installation/) on `PATH`.
  `scripts/py-tool.sh` runs every tool through `uvx`, or `uv tool run` when only the `uv` binary is
  present. There is no pip, pipx or virtualenv fallback. Without uv, `py-tool.sh` and
  `initialize.sh` stop with the install command.
- **Rust repos only:** [rustup](https://rustup.rs) on `PATH`. rustup installs the toolchain
  `rust-toolchain.toml` names, with rustfmt and clippy. A release also needs cargo-edit for
  `cargo set-version`, at the version `rs-tool.sh` pins (`CARGO_EDIT_VERSION`). Without them,
  `scripts/rs-tool.sh` stops with the install command.
- **Go repos only:** Go 1.24 or newer, for `go tool`. The golangci-lint version the Go module pins
  can need a newer Go; `golangci-lint.mod` names it on its `go` line. Under the default
  `GOTOOLCHAIN=auto`, Go downloads that toolchain by itself. With `GOTOOLCHAIN=local`, install it.
  Pinning golangci-lint needs Go and the network when the skill is applied.
- **Network:** `curl` fetches the `.gitignore` baseline from toptal.com.
- **Verifier:** `scripts/verify-project-tooling.sh` needs `python3` to validate JSON and to render
  `--json` output.
- **Platform:** macOS and Linux are first-class. **Windows is supported via WSL only** — every
  shipped script is bash with POSIX paths (`.venv/bin/<tool>`) and there is no PowerShell/cmd path.
  The [`.gitattributes` baseline](#gitattributes) forces LF on `*.sh`, so the shipped hooks survive
  a Windows checkout instead of failing on a `bash\r` shebang.

## Step 1 — Detect the language, recommend the category, confirm

Read the repo first. **Detect** the package manager and language from filesystem signals;
**recommend** the category and let the user pick.

| Dimension       | Detect from                                                                                                                                     | Support          |
| --------------- | ----------------------------------------------------------------------------------------------------------------------------------------------- | ---------------- |
| Package manager | `packageManager` field first; then `pnpm-lock.yaml`→pnpm, `yarn.lock`→yarn, `package-lock.json`→npm, `bun.lockb`→bun; neither → default **npm** | —                |
| Language        | `tsconfig.json`/`*.ts`→**Node/TypeScript**; `pyproject.toml`/`*.py`→**Python**; `*.sql` alongside Python→**Python-stream**                      | fully supported  |
| Language        | `Cargo.toml` at the root→**Rust**; `go.mod` at the root→**Go**                                                                                  | fully supported  |
| Language        | `ProjectSettings/ProjectVersion.txt` + `Assets/`→**Unity** (checked **before** C#)                                                              | fully supported  |
| Not code        | `.claude-obsidian.json` with `"vault": "."`, or `.obsidian/` with no project file→**Knowledge vault** (checked **first**)                       | fully supported  |
| Language        | `*.csproj`/`*.sln`→C#; `Chart.yaml`→Helm; anything else                                                                                         | common base only |
| Framework       | `next` dep→Next.js, `@nestjs/*` dep→NestJS, `react` dep→React                                                                                   | Node/TS touches  |

- **Knowledge vault → stop here.** Follow [references/vault.md](references/vault.md), and skip every other step
  of this file.
- **Category → always confirm.** Present the detected category as a recommendation and let the user
  choose. In Claude Code, use `AskUserQuestion` with options **frontend / backend / library / other**,
  the detected one first and marked "(Recommended)". Inference hint: Next/React→frontend,
  NestJS→backend, `"private": false` or a `bin`/`exports` field→library, else other (ETL/data).
- **Language → report, don't prompt,** when it is unambiguous (a lockfile, `pyproject.toml`, or a
  project file is factual). Prompt only when the repo is empty. A repo with several languages gets
  every detected module (see [Mixed-language repos](#mixed-language-repos)).
- **Python-stream** is plain Python plus the SQL add-on — trigger it when `*.sql` files are present.
- **Unity → check before C#, and never from the C# files.** Unity writes its `*.csproj`, `*.sln`,
  and `*.slnx` itself and gitignores them, so a fresh clone may hold none and an opened one holds
  files that are not the project's source of truth. Match on `ProjectSettings/ProjectVersion.txt`
  plus an `Assets/` directory; `Packages/manifest.json` corroborates it but is not required, since
  projects created before the package manager lack it. Unity wins over the C# row whenever both
  match. Report it as **Unity** and apply the [Unity](references/unity.md) module.
- **Legacy commit and release tooling → detect, then always prompt.** Look for commitizen,
  standard-version, and their helpers (signals under
  [Migrating off commitizen and standard-version](references/migrate-commitizen.md)).
  When any is present, ask whether to migrate to release-it **whatever the category** — the table
  below does not apply to that question.
- **Python not on uv → detect, then always prompt.** Look for three things: a project still managed
  by pip, pip-tools, Pipenv or Poetry; a CI workflow that installs Python with pip or pipx; and a
  `py-tool.sh` from payload 9 or earlier. The signals are under
  [Migrating a Python project to uv](references/migrate-python-to-uv.md). When any is present, ask
  whether to migrate to uv, whatever the category.

Category is **lightweight**: it only sets the release-it default and framework expectation. The
**language** drives which lint/format fragments get applied.

| Category           | release-it default                  |
| ------------------ | ----------------------------------- |
| Frontend / Backend | optional (ask)                      |
| Library            | **on**                              |
| Other (ETL/data)   | off                                 |
| Legacy tooling     | **always ask**, overrides the above |
| Python not on uv   | **always ask**, overrides the above |

## Common / base tooling (every repo)

Apply these to every repo regardless of language.

### package.json + the hook-install command

If `package.json` is absent, create a minimal one (`name`, `version`, `"private": true` unless this
is a public library). Copy [`assets/husky.sh`](assets/husky.sh) to `scripts/husky.sh` and mark it
executable (`chmod +x scripts/husky.sh`). Then merge in a **single** command that installs the
hooks, plus the scripts the hooks and CI call:

```json
{
  "scripts": {
    "install:dev": "pnpm install && scripts/husky.sh install",
    "format": "prettier --check .",
    "format:fix": "prettier --write --list-different .",
    "lint-staged": "lint-staged"
  }
}
```

Adapt `pnpm`/`npm`/`yarn`/`bun` to the detected manager.

`scripts/husky.sh` is a sub-command dispatcher, the same shape as `initialize.sh`:

| Sub-command  | Role                                                                                                                   |
| ------------ | ---------------------------------------------------------------------------------------------------------------------- |
| `install`    | Points `core.hooksPath` at `.husky/`, then writes `.husky/commit-msg` + `.husky/pre-commit` and marks them executable. |
| `commit-msg` | Hook body — `commitlint --edit "$1"`.                                                                                  |
| `pre-commit` | Hook body — the repo's local hook (below), then the staged-file checks (`lint-staged`).                                |

Each generated hook is one command that hands git's own arguments to the dispatcher:

```sh
#!/bin/sh

scripts/husky.sh pre-commit "$@"
```

**Repo-owned pre-commit gates go in `scripts/husky-pre-commit.local.sh`, never in `husky.sh`.**
`scripts/husky.sh` is this skill's file and a re-run overwrites it. When the local file exists and
is executable, `pre-commit` runs it before lint-staged, and a non-zero exit stops the commit. A
missing file is skipped. A file that is not executable is skipped with a warning, because its gates
would otherwise switch off without notice; `verify-project-tooling.sh` reports the same as a
warning. Repo-owned message gates go in `scripts/husky-commit-msg.local.sh` the same way: `commit-msg`
runs it before commitlint, with the message file as `$1`.

**Commit `.husky/`.** The hook files are repo state, not user state — identical for everyone —
and tracking them is what makes a git worktree work. `core.hooksPath` lives in `.git/config`, which
every worktree of a clone shares, so an untracked hooks directory leaves a worktree pointing at
something it does not have, and git then runs **no** hook at all, silently. Only `.husky/_`, husky's
generated helper directory, stays ignored. The logic that runs on every commit stays in one
committed, reviewable, prettier-formatted script instead of JSON-escaped shell fragments. Binaries
are resolved through the detected package manager's exec form (`pnpm exec` / `yarn exec` / `bunx` /
`npx --no --`), because `npx` cannot see local binaries under Yarn PnP or a strict pnpm store.
Yarn 1 gets `yarn exec --`: without the separator it parses the binary's flags as its own, so
`commitlint --edit <file>` runs with no arguments and rejects every commit.

Add a step by adding a `run_step` line to the relevant hook function. `run_step` skips a script the
repo does not define, so a Python or base-only repo with no `lint` is never blocked from committing.

**The command is named `install:dev`, never `prepare`.** `prepare` is an npm **lifecycle** script: it
runs automatically on any plain install, including CI jobs and Docker image builds. Two things follow.
Hook installation fires where it has no business firing, and — more importantly — `prepare` is
frequently already owned by a project's DevOps pipeline, so writing to it collides with theirs. Leave
that lifecycle free and use a name nothing runs implicitly.

The cost is explicit and worth stating to the user: **a plain `install` no longer installs the
hooks.** The command therefore installs dependencies itself, so it works from a bare clone, and it
has to be run once by hand. `initialize.sh` runs it on folder-open, so anyone who opens the workspace
is covered.

If the repo already owns a differently named install-time script (`setup`, `bootstrap`), adopt that
one rather than adding a competitor — report the choice, do not prompt. `initialize.sh` resolves the
name at runtime (`install:dev` → `prepare` → whichever script invokes husky), so any of these is
repaired on folder-open.

**Migrating a repo wired by an earlier version.** The previous shape fanned hook bodies out across
`<cmd>:commit-msg`, `<cmd>:pre-commit`, and `<cmd>:pre-commit:*` scripts that echoed shell fragments
into `.husky/`. Remove those scripts, replace them with the single command above, and add
`scripts/husky.sh`. A repo whose hook-install command is `prepare` moves to `install:dev` and the
`prepare` entry is deleted. The bundled verifier accepts either shape and any command name, so a repo
that has not been re-run does not fail CI in the meantime.

Committed hooks are the only mode as of payload 2; the older layout regenerated them into a
gitignored `.husky/` and is what broke worktrees. [`assets/commit-msg`](assets/commit-msg) is the
standalone hook body for a repo that wants neither the dispatcher nor install-time generation.

### Base .gitignore and .gitattributes

Both are repo-hygiene files this skill owns end to end: what git must not track, and how git must
store what it does.

#### .gitignore

The file is a **generated body plus a constant tail**. The body comes from
[toptal](https://www.toptal.com/developers/gitignore); the tail is the same on every project.

**Body — regenerate from the API.** Always request this base:

```text
linux,macos,dotenv,windows,sonarqube,visualstudiocode
```

then add the templates for each stack the repo actually uses:

| Detected  | Append              |
| --------- | ------------------- |
| Node / TS | `node,yarn`         |
| Python    | `python,virtualenv` |

Concatenate in that order (base, then Node, then Python) and fetch:

```bash
curl -sS "https://www.toptal.com/developers/gitignore/api/linux,macos,dotenv,windows,sonarqube,visualstudiocode,node,yarn,python,virtualenv"
```

Only add a stack's templates when that stack is present — a Python-only repo should not carry
`node_modules/` and the whole yarn Zero-installs block.

> **Unity repo.** Do not regenerate the body from the base above: it carries no `unity` template,
> and a wholesale regeneration would drop `Library/`, `Temp/`, and the rest of the Unity rules. See
> [`.gitignore` under the Unity module](references/unity.md).

**Two patches to re-apply after every regeneration.** Both correct upstream rules that over-match
in a real repo; a wholesale regeneration silently drops them, so re-apply them before committing:

| Upstream     | Replace with   | Why                                                                                                                                                            |
| ------------ | -------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `MANIFEST`   | `/MANIFEST`    | setuptools writes `MANIFEST` at the project root. Unanchored — and with `core.ignorecase=true` on macOS — it also swallows any directory named `manifest/`.    |
| `[Ss]cripts` | `# [Ss]cripts` | The virtualenv template means a venv's `Scripts/` dir, but unanchored it swallows a repo's own `scripts/` — including the `scripts/husky.sh` this skill ships. |

The macOS `Icon` rule ships with trailing `\r`s (the filename genuinely ends in `\r`). Strip them
when regenerating — `prettier-plugin-sh` parses `.gitignore` and rewrites `Icon\r\r\n` to `Icon\n`,
so leaving them in makes `prettier --check` fail. Do not expect git to do it for you: the
`* text=auto eol=lf` in [`assets/gitattributes`](assets/gitattributes) leaves these bytes alone,
because a lone `\r` makes git treat the line as unconvertible and store it verbatim. Strip the
`\r`s and nothing else — the blank line that follows is upstream's own, and prettier does not
collapse it. After that step the file is byte-identical to what the repo's own toolchain produces.

**Tail — identical on every project**, appended after the generated body:

```gitignore
# AI
.code-review-graph/
graphify-out/
.claude/settings.local.json
.claude/handoff/.locks/
.agents/handoff/.locks/

# user-specific
.husky/_
.tmp
```

The AI block must sit **above** any `!`-negation a repo adds for its own fixtures or test data,
since a negation only takes effect after the rule it re-includes from.

Greenfield (no `.gitignore`): copy the asset wholesale. Existing `.gitignore`: append any missing
entries — at minimum the tail — line-merged; never duplicate a line, never drop existing entries,
with two exceptions:

- **A rule that ignores the hooks directory is replaced in place by `.husky/_`.** That covers
  `.husky`, `.husky/`, `/.husky`, `/.husky/`, `.husky/*`, and `.husky/**` — any of them stops the
  hook files from being committed, which is the worktree defect described under
  [package.json + the hook-install command](#packagejson--the-hook-install-command). Older husky
  setups put the bare `.husky` line under a "user-specific" heading, so it reads like intent; it is
  not. Replace it on the same line rather than appending `.husky/_` beside it, or the broad rule
  still wins. Check the result with `git check-ignore --no-index -v .husky/commit-msg` — it must
  print nothing — and report the change to the user, since a hook file that was never tracked now
  shows up as untracked and needs committing.
- **An ignore line for a file the migration removes goes with it** — for example
  `scripts/prepare-commit-msg.sh` once the commitizen hook is gone.

The tail already carries the sibling skills' paths, so `setup-graph-hooks` (graph output
directories) and `setup-handoff` (its board's `.locks/`) are a no-op here when they run after this
skill. They still append their own paths rather than routing through this asset, because a
non-default install location is theirs to know, not this asset's.

#### .gitattributes

[`assets/gitattributes`](assets/gitattributes) is the line-ending and diff baseline. It matters
most for the **shell payloads this repo's skills ship** — `scripts/husky.sh`, `initialize.sh`,
`scripts/py-tool.sh`, and the generated `.husky/` hooks. A CRLF checkout turns `#!/usr/bin/env bash`
into `bash\r`, and every one of them dies inside a git hook with a "no such file or directory" that
names a file that plainly exists. `setup-graph-hooks` and `setup-handoff` both assume this file is
in place for exactly that reason.

```gitattributes
# LF in the index, LF on checkout, every platform
* text=auto eol=lf
# Explicit, so relaxing the default above cannot break a hook
*.sh text eol=lf
# cmd.exe mis-parses a batch file stored with LF
*.bat text eol=crlf
# Never converted, never diffed as text
*.png binary
# Collapsed in GitHub PR diffs and skipped by `git diff`
package-lock.json linguist-generated=true -diff
```

A `#` only starts a comment at the **start of a line** here — git reads a trailing `# ...` as more
attribute names, so keep comments on their own lines.

> **Unity repo.** The baseline above lacks Unity's LFS and `unityyamlmerge` macros. Do not
> copy it over a Unity repo; see [`.gitattributes` under the Unity module](references/unity.md).

Greenfield (no `.gitattributes`): copy the asset wholesale. Existing `.gitattributes`: append only
the missing patterns, and **never rewrite a pattern the repo already declares** — an existing
`* text=auto` without `eol=lf`, or a per-extension `eol=crlf`, is a deliberate choice on a team that
has Windows developers editing those files.

One consequence to state to the user rather than absorb silently: on a repo that already holds CRLF
content, adding `eol=lf` rewrites those files at the next checkout. Size it first with
`git ls-files --eol | grep -v 'i/lf'` (index-side CRLF entries; binaries read as `i/-text` and are
left alone). If that comes back empty the new attributes change nothing today. If it does not, do
not fold the rewrite into the tooling commit — recommend `git add --renormalize .` as a separate,
reviewable commit and let the user decide when to run it.

### Commit conventions (commitlint)

Conventional Commits: `type(scope): subject` — lowercase imperative subject, no trailing period,
header ≤100 chars. Scope is optional but, when present, must be in the config enum. The scope-enum is
**universal** (not tailored per category).

1. **Config** → copy [`assets/commitlint.config.mjs`](assets/commitlint.config.mjs) to the repo root
   as `commitlint.config.mjs`.
2. **Local hook** → written by `scripts/husky.sh install` and executed by its `commit-msg`
   sub-command (or the committed-hook fallback). Enforcement is **local-only**; this skill does not
   wire a CI workflow.

### Base staged-file formatting (lint-staged)

Author `.lintstagedrc.json` starting from the base glob — always present in every repo — then stack
the detected language's globs on top:

- Base: [`assets/lintstaged/base.json`](assets/lintstaged/base.json) →
  `"*.{json,yml,yaml,md}": "prettier --write"`.

Merge each fragment as a shallow JSON key-merge into `.lintstagedrc.json`.

### Prettier config

Copy [`assets/prettierrc`](assets/prettierrc) to `.prettierrc` and
[`assets/prettierignore`](assets/prettierignore) to `.prettierignore` (skip if the repo already has a
Prettier config; do not overwrite unless the user asks). These back the base `prettier --write`
glob; the `*.sh` override lets `prettier-plugin-sh` format shell scripts, including
`scripts/husky.sh` and `initialize.sh`.

`format` and `format:fix` run prettier over the whole tree in **every** repo, language-independent.
Scope is `.prettierignore`'s job, not the script's — no globs in `package.json` to drift out of sync
with the directory layout.

Prettier 3 defaults `--ignore-path` to `[.gitignore, .prettierignore]`, so everything git ignores
(`node_modules`, `dist`, `coverage`, `.venv`, `.husky`, and the graph output directories) is already
skipped. `.prettierignore` then only has to name **committed** files that must not be reformatted —
lockfiles, and `CHANGELOG.md`, which release-it regenerates and prettier would otherwise fight on
every release. The asset keeps the dependency and build entries anyway, as a safety net for repos
whose `.gitignore` is thinner than this skill's base.

Both are manual and CI entry points, **not** hook steps: `lint-staged` already formats staged files,
so running them again on commit would add no coverage while silently rewriting files you never
staged.

### Editor + workspace

1. `.editorconfig` → concatenate [`assets/editorconfig/base`](assets/editorconfig/base) with the
   detected language block(s) (text append). The base covers the global rules, markdown, JSON/YAML,
   and shell.
2. `.vscode/settings.json` → round-trip **deep JSON merge** of
   [`assets/vscode/base.json`](assets/vscode/base.json) plus the language fragment(s). Preserve any
   existing keys (e.g. `chat.agentFilesLocations` set by `initial-project`). VS Code reads its
   `.vscode/*.json` files as JSONC, so an existing file can hold comments and trailing commas — parse
   it tolerantly. A strict JSON parser rejects the `settings.json` that Unity's URP template ships.
   Plain JSON is valid output, but carry any existing comments over rather than dropping them.
3. `.vscode/extensions.json` → union the recommendations for the detected stack (table under each
   language module). Merge into an existing file; never drop entries.
4. `.vscode/tasks.json` → merge [`assets/tasks.json`](assets/tasks.json) (union the `tasks` array by
   `label`; never drop existing tasks). This registers the workspace-bootstrap task below.

### Workspace bootstrap (auto-init on open)

Copy [`assets/initialize.sh`](assets/initialize.sh) to `initialize.sh` at the repo root and mark it
executable (`chmod +x initialize.sh`). It is committed (not gitignored) and idempotent — it installs
missing dependencies and repairs Husky hooks so a freshly cloned or freshly opened workspace is ready
to commit:

- **Package-manager aware** — detects npm/pnpm/yarn/bun from `packageManager`, else the lockfile, and runs `<pm> install`
  (provisioning yarn/pnpm via corepack when needed).
- **Hook repair = re-run the hook-install command** — resolves the command name
  (`install:dev` → `prepare` → whichever script runs the installer), restores the executable bit
  on `scripts/husky.sh`, and
  regenerates the tracked `.husky/commit-msg` + `.husky/pre-commit`. A dispatcher that is present
  but not executable counts as broken, since the hooks are one-line wrappers around it.
- **Python** — makes the toolchain runnable through `scripts/py-tool.sh`. With uv present it
  pre-fetches the tools so the first commit does not pay a download inside a git hook. Without uv
  it stops with the uv install command; it never installs uv and never builds a pip `.venv`. The trigger
  is `scripts/py-tool.sh` existing, **not** the presence of `*.py` files: a base-only repo can hold
  Python (test graders, a one-off script) without ever wiring the Python module, and bootstrapping
  it there would fail on the missing resolver and take the whole folder-open task down with it.
- **uv project environment** — a repo with `pyproject.toml` **and** `uv.lock` also gets its own
  dependencies: `full` runs `uv sync`, and `folder-open` runs it when `.venv` is missing. This is
  separate from the lint tools above and keyed on `uv.lock`, because a `pyproject.toml` alone may be
  poetry, hatch or pip. Without uv on `PATH` it says so and skips; it never installs uv.

The `.vscode/tasks.json` task **Bootstrap Workspace** runs `bash ./initialize.sh folder-open --force`
on `folderOpen`, so opening the workspace repairs only what is missing. `full` mode
(`./initialize.sh full`) runs the complete bootstrap on demand.

### Release automation (release-it)

Wire by default for the **library** category; for frontend/backend, ask first; skip for other/ETL —
unless legacy release tooling is present, in which case always ask (next section). When wiring:

1. Copy [`assets/release-it.json`](assets/release-it.json) to `.release-it.json`
   (`@release-it/conventional-changelog`, `npm.publish: false` by default — flip for a public library
   the user wants to publish).
2. Add the release scripts to `package.json`:

```json
{
  "scripts": {
    "release": "release-it",
    "release:dry-run": "release-it --dry-run",
    "release:changelog": "release-it --no-git --no-github"
  }
}
```

### Migrating off commitizen and standard-version

Applies when the repo carries commitizen (or a `cz-*` adapter), standard-version (or
`commit-and-tag-version`), or a `conventional-changelog` helper. **Always prompt** to migrate to
release-it — never migrate silently, and never skip the question because of the category.

Full procedure: [references/migrate-commitizen.md](references/migrate-commitizen.md).

### Migrating a Python project to uv

Applies when a Python project is still managed by pip, pip-tools, Pipenv or Poetry, when its CI
installs with pip or pipx, or when `scripts/py-tool.sh` is from payload 9 or earlier. **Always
prompt** to migrate — never migrate silently.

Full procedure: [references/migrate-python-to-uv.md](references/migrate-python-to-uv.md).

### Base dev dependencies

Merge into `package.json` (round-trip; preserve all other keys), pinned to the versions this repo
runs. Base (always): `@commitlint/cli ^21.1.0`, `@commitlint/config-conventional ^21.1.0`,
`@commitlint/types ^21.1.0`, `lint-staged ^17.0.8`, `prettier ^3.8.4`,
`prettier-plugin-sh ^0.18.1`. Release-only (when release-it is wired): `release-it ^20.2.0`,
`@release-it/conventional-changelog ^11.0.1`, `conventional-changelog ^7.2.1`. Language toolchains
add their own (see each module).

### Install and activate

Tell the user to run the hook-install command once with the detected manager (do **not** run it
automatically): `pnpm run install:dev` / `npm run install:dev` / `yarn install:dev` /
`bun run install:dev`. It installs dependencies and then calls `scripts/husky.sh install`, which points
`core.hooksPath` at `.husky/` and writes `.husky/commit-msg` + `.husky/pre-commit` — commit those.
After that, a bad message is rejected and staged files are linted on commit.

Only a **fresh clone** needs this. Worktrees of that clone inherit `core.hooksPath` and find the
tracked hooks with no further action.

Because the command is deliberately **not** the `prepare` lifecycle script, a plain
`pnpm install` will _not_ wire the hooks — this run is required, and so is one per fresh clone.
Opening the workspace covers it: the folderOpen task runs `initialize.sh`, which resolves the command
name and runs it.

**Ordering with `setup-graph-hooks`:** husky points git at `.husky/`, so the graph `post-commit`
refresh installs to `.husky/post-commit`. `setup-graph-hooks` already detects husky and handles this
— run or re-run it **after** husky exists.

## Language modules (layered on the base)

### Mixed-language repos

A repo can hold several languages: Rust or Go plus a TypeScript frontend, Rust plus Python, and so
on. Apply **every** detected module:

- **lint-staged** composes by itself. The globs never collide (`*.rs`, `*.go`, `*.ts`, `*.py`), so
  each module's fragment is a shallow key merge, as for one language.
- **The four `package.json` scripts chain** each language's command with `&&`. Prettier runs once,
  first, in `format` and `format:fix`. Example for Rust plus Python:

  ```json
  {
    "scripts": {
      "lint": "scripts/rs-tool.sh clippy --strict && scripts/py-tool.sh ruff check .",
      "format": "prettier --check . && scripts/rs-tool.sh fmt --check && scripts/py-tool.sh black --check ."
    }
  }
  ```

- **The verifier checks every detected language.** Its `rust.*` and `go.*` sections run beside the
  Python and Node checks, not instead of them.
- **Existing keys win.** When `.lintstagedrc.json` already has a key for a module's glob (for
  example a hand-added `"*.go": ["gofmt -w", "golangci-lint run"]`), keep it and report it. Do not
  overwrite it.

Unity keeps its own rule (`unity.mixed`); this section does not change it.

### Node / TypeScript (strict)

Apply when Step 1 detects Node/TypeScript (`tsconfig.json` or `*.ts`). Keep `--fix` out of the
check-only `lint` script, and put it in the separate mutating `lint:fix`.

Full procedure: [references/node.md](references/node.md).

### Python

Apply when Step 1 detects Python (`pyproject.toml` or `*.py`). Every Python command goes through
`scripts/py-tool.sh`, which runs the tools through uv only.

Full procedure: [references/python.md](references/python.md).

### Python (stream)

An **add-on, not a flavour of Python**: apply it in addition to the Python module, and only when
`*.sql` files are present. A Flink project with no SQL files is plain Python.

Full procedure: [references/python.md](references/python.md#python-stream).

### Rust

Apply when `Cargo.toml` is at the repo root; a Cargo workspace counts. Every Rust command goes
through `scripts/rs-tool.sh`, which never installs a runtime or a tool.

Full procedure: [references/rust.md](references/rust.md).

### Go

Apply when `go.mod` is at the repo root; a repo with nested modules and no root `go.mod` is out of
scope. golangci-lint is the only Go tool, pinned in a dedicated `golangci-lint.mod` and not in the
application's `go.mod`.

Full procedure: [references/go.md](references/go.md).

### Unity

Apply when Step 1 detects Unity (`ProjectSettings/ProjectVersion.txt` plus `Assets/`, checked
before C#). Never regenerate the `.gitignore` body from the base templates, and never replace an
existing `.gitattributes`.

Full procedure: [references/unity.md](references/unity.md).

### Knowledge vault

Apply when Step 1 detects a git repo of notes. It replaces the common base, and it is not an addition to it.
Commit linting goes in a hidden `.tooling/` folder, and nothing formats a note.

Full procedure: [references/vault.md](references/vault.md).

### Everything else → common base only

For a recognized-but-unsupported language (C#, Helm, …), apply the **common base** only,
then tell the user to add their own language-specific config from there. A Unity repo is **not**
plain C#: it gets the [Unity](references/unity.md) module above, with its guards.

- Add a lint-staged `glob → command` pair to `.lintstagedrc.json` following the same shape as the
  supported modules (e.g. `"*.cs": "dotnet format --include"`, which takes the file paths
  lint-staged passes).
- Add editor-format blocks to `.editorconfig` and any language extensions to
  `.vscode/extensions.json`.

Do not invent a full toolchain the user did not ask for — scaffold the base, name the gap, and let
them fill it.

## Future (tracked)

Not yet supported as first-class modules; they currently get the common base only.

- **C#** (non-Unity) → likely `dotnet format` / csharpier via lint-staged (or Husky.Net if going
  native), plus `.editorconfig` Roslyn analyzer rules. The Unity module's decision against a C#
  formatter in the hooks (see [Decided](references/unity.md#decided-unity)) overlaps this one.
- **Helm** → likely `helm lint` + `yamllint` + `kubeconform` + `helm-docs`.
- **Node-free hooks** for Python, Rust and Go. Today Node stays in every repo for commitlint,
  lint-staged, prettier and release-it. A Node-free hook would need a native commit linter
  (cocogitto or committed for Rust, the Go commitlint port), dprint with its prettier plugin for
  JSON, YAML and Markdown, and shfmt for shell. dprint runs prettier inside an embedded Deno
  runtime, so its output matches the VS Code prettier extension with no Node
  ([dprint](https://dprint.dev/config/)); shfmt is the engine prettier-plugin-sh wraps. The costs:
  dprint is outside every ecosystem, its prettier version can drift from the one bundled in the
  VS Code extension, and the editor needs a shfmt extension for shell files.

## Verification

Run the bundled checker for a fast pass/fail:
[`scripts/verify-project-tooling.sh`](scripts/verify-project-tooling.sh) — `bash
scripts/verify-project-tooling.sh [repo-root]` (read-only; no network/LLM; exits non-zero on
failure). Then spot-check:

1. **Commitlint:** `commitlint.config.mjs` exists and local enforcement is present (committed
   `.husky/commit-msg` **or** a hook-install command plus a `scripts/husky.sh` carrying
   `commitlint --edit`). After install, `git commit -m "bad message"` fails and
   `git commit -m "chore: ok"` passes; confirm with `npx commitlint --from HEAD~1 --to HEAD`.
2. **Hooks:** `scripts/husky.sh` is present and executable; `.husky/commit-msg` and
   `.husky/pre-commit` are one-line wrappers calling it and are executable. `scripts/husky.sh -h`
   prints usage. Re-running the hook-install command rewrites both hooks identically. When the repo
   has `scripts/husky-pre-commit.local.sh`, it is executable and the verifier passes
   `husky.local_pre_commit`.
3. **lint-staged:** `.lintstagedrc.json` resolves with the base `*.{json,yml,yaml,md}` glob plus the
   detected language's globs.
4. **Format and lint:** `<pm> run format` is the unscoped prettier pair, and `prettier --check .`
   skips build output and lockfiles through `.gitignore` + `.prettierignore`. For Node/TS, `lint`
   names only directories that exist and carries no `--fix`. For Python, `scripts/py-tool.sh` is
   executable, `scripts/py-tool.sh ruff --version` prints the `uv.lock` version when the lock holds
   ruff (else the pin), and each tool runs. With `uv` removed from `PATH` it must fail with the uv
   install command, not fall back to pip, pipx or a `.venv`. After a uv migration the verifier
   passes `python.uv_project`, `python.uv_runner` and `ci.python_uv`; when the user kept the old
   setup they warn. For Rust, `scripts/rs-tool.sh --tools` prints
   `rustfmt clippy cargo-set-version`, and the verifier passes `rust.module`,
   `rust.toolchain_pinned`, `rust.components`, `rust.lintstaged` and `rust.cargo_lock_tracked`. For
   Go, `scripts/go-tool.sh --tools` prints `golangci-lint`, and the verifier passes `go.module`,
   `go.tool_pinned`, `go.config` and `go.lintstaged`.
5. **Editor:** `.editorconfig`, `.prettierrc`, `.prettierignore`, and `.vscode/settings.json`
   present; `.vscode/extensions.json` lists the stack's extensions; `.vscode/tasks.json` has the
   **Bootstrap Workspace** task and `initialize.sh` is present and executable.
6. **Git hygiene:** `.gitignore` ignores `.husky/_` but **not** `.husky/` itself (the hook files
   are tracked; see above) — `git check-ignore --no-index .husky/commit-msg` prints nothing — ignores
   the base AI paths, and does **not** ignore `scripts/`. `.gitattributes` is present and forces LF on `*.sh`, so the shipped hook payloads
   survive a Windows checkout; `git check-attr text eol -- scripts/husky.sh` reports
   `text: set` / `eol: lf`, and `git ls-files --eol scripts/husky.sh` shows `i/lf`. To size a
   renormalize before committing one, list the index-side CRLF files with
   `git ls-files --eol | grep -v 'i/lf'` — **not** `git add --renormalize --dry-run`, which prints
   every tracked path it would re-add whether or not the content changes.
7. **Release (when wired):** `.release-it.json` present and `release` scripts in `package.json`;
   `npm run release:dry-run` produces a changelog preview. After a migration, no legacy package,
   `config.commitizen`, `.czrc`, or `.versionrc*` remains, and the dry run picks up the latest
   existing tag.
8. **Common-only repos:** an unsupported-language repo still passes the base checks (commitlint,
   `.editorconfig`, a `.lintstagedrc.json` with the base glob), and its `pre-commit` skips any step
   it does not define rather than failing the commit.
9. **Idempotency:** re-running the skill is a no-op for every piece already present, including on a
   repo migrated from the older `<cmd>:commit-msg` / `<cmd>:pre-commit` chain.
