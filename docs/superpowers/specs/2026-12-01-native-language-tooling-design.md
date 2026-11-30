# Native language tooling in setup-project-tooling — design

Date: 2026-12-01. Skill: `skills/engineering/setup-project-tooling` (payload 10 at `b9e4ab2`, v0.22.1).

## Intent

Each language must lint, format and pin its tools with its own ecosystem. Today a Rust or Go repo
gets only the Node-based common base: commitlint, lint-staged, husky and prettier. Nothing lints or
formats `.rs` or `.go` files, and nothing pins a Rust or Go tool.

The user decided where Node stays and where it goes:

| Job                  | Decision                                                                 |
| -------------------- | ------------------------------------------------------------------------ |
| Commit rules         | commitlint, on Node, in every repo                                       |
| Staged-file run      | lint-staged, on Node, in every repo                                      |
| Code lint and format | each language's own tools; a file type with no native tool uses prettier |
| Tool version pinning | each language's own mechanism (uv, the Rust toolchain file, `go.mod`)    |
| Release              | release-it, on Node (confirmed in the conversation, not changed)         |

So Node stays a hard dependency of every repo. The change is that Node no longer holds a language's
code tools or their versions.

## Goals

- Rust and Go become **fully supported** language modules, at the same level as Python.
- Each module follows the contract the Python module already follows (next section).
- The VS Code formatter for a file type and the hook formatter for that file type are the same
  tool. Format-on-save and the commit hook never rewrite each other's output.
- Existing Node/TS, Python and Unity installs keep working unchanged.

## Non-goals

- Removing Node from any repo. That is the future improvement at the end of this doc.
- Replacing commitlint, lint-staged, husky, prettier or release-it in any language.
- Changing the Python module. It already satisfies the contract (ruff and black through
  `py-tool.sh`, pinned by `uv.lock`). Its `format` scripts already run prettier first, then black.
- C# (non-Unity) and Helm. They stay in `## Future (tracked)`.
- An installer script. The skill stays agent-applied (future-improvement item T1).

## Anti-goals

- A hook that formats a file differently from VS Code format-on-save.
- A language tool that is pinned in `package.json`, or pinned in two places that can disagree.
- A Go linter whose dependencies enter the application's module graph.
- A pre-commit step that rewrites files the user did not stage.

## Constraints

- The hook design does not change. `scripts/husky.sh` stays the dispatcher, `.husky/` stays
  committed, and `core.hooksPath` stays the worktree-safe mechanism.
- lint-staged appends the staged paths to every command in `.lintstagedrc.json`. A tool that checks a
  crate or a package, not a file, needs a wrapper that handles those paths.
- Shipped scripts follow the house rules: bash, no `rm -r` (ADR 0028), LF line endings.
- `payload.version` moves on the first commit that touches the payload, and the fixture boards
  stay in step (`scripts/sync-fixture-boards.sh --check`, `scripts/verify-payload-version.sh`).
- The golangci-lint maintainers advise against `go tool` installs. If a project uses `go tool`
  anyway, they advise a dedicated module file, so the linter's dependencies stay out of the
  application ([golangci-lint local install](https://golangci-lint.run/docs/welcome/install/local/)).

## Approaches considered

1. **Shared bash hook dispatcher, native tools, Node run on demand.** No `package.json` in a
   non-Node repo; prettier runs through a pinned `npx` wrapper. Dropped when the user decided to
   keep commitlint and lint-staged on Node in every repo.
2. **Each ecosystem's own hook manager** (pre-commit, lefthook, cargo-husky). Rejected: three hook
   shapes, three verify paths, and pre-commit writes into `.git/hooks`, which breaks the committed
   `.husky/` + `core.hooksPath` worktree design.
3. **Node-free hooks** (native commit linters, dprint with its prettier plugin, shfmt). Deferred to
   future improvement by the user.
4. **Chosen: Node keeps the shared jobs, each language owns its code tools and their pins.** This is
   the shape the Python module already has. Rust and Go copy it.

## The language module contract

The Python module defines it. Each fully supported language provides:

| Part                    | Python (exists)                                              | Rust (new)                                            | Go (new)                                       |
| ----------------------- | ------------------------------------------------------------ | ----------------------------------------------------- | ---------------------------------------------- |
| Tool resolver script    | `scripts/py-tool.sh`                                         | `scripts/rs-tool.sh`                                  | `scripts/go-tool.sh`                           |
| Runner and pin source   | uvx, `uv.lock`, else script pins                             | rustup, `rust-toolchain.toml`                         | `go tool -modfile=golangci-lint.mod`           |
| Formatter               | black                                                        | rustfmt                                               | `golangci-lint fmt` (gofmt + goimports)        |
| Linter                  | ruff                                                         | clippy                                                | `golangci-lint run`                            |
| lint-staged fragment    | `assets/lintstaged/python.json`                              | `assets/lintstaged/rust.json`                         | `assets/lintstaged/go.json`                    |
| `package.json` scripts  | `lint`, `lint:fix`, `format`, `format:fix` (same four names) | same                                                  | same                                           |
| editorconfig block      | `assets/editorconfig/python`                                 | `assets/editorconfig/rust`                            | `assets/editorconfig/go`                       |
| VS Code fragment        | `assets/vscode/python.json`                                  | `assets/vscode/rust.json`                             | `assets/vscode/go.json`                        |
| Extensions              | python, black-formatter                                      | `rust-lang.rust-analyzer`, `tamasfe.even-better-toml` | `golang.go`                                    |
| gitignore templates     | `python,virtualenv`                                          | `rust`                                                | `go`                                           |
| `initialize.sh` step    | pre-fetch tools through uv                                   | install the pinned toolchain through rustup           | pre-build golangci-lint                        |
| Missing-runtime failure | uv install command                                           | rustup install command                                | Go install command, and Go 1.24+ for `go tool` |
| Selftest                | `scripts/py-tool.selftest.sh`                                | `scripts/rs-tool.selftest.sh`                         | `scripts/go-tool.selftest.sh`                  |
| Verify checks           | `python.*`                                                   | `rust.*`                                              | `go.*`                                         |

Every resolver keeps the Python resolver's rules. The tool name is the first argument. The version
has one source. A missing runtime fails with the install command, not "command not found" inside a
git hook. The script never installs a runtime.

Prettier keeps JSON, YAML, Markdown and shell in every repo (the base lint-staged glob and the
`*.sh` override). That is the "no native tool" case from the user's decision.

## Mixed-language repos — compose (user decision)

A repo can hold several languages: Rust or Go plus a TypeScript frontend, Rust plus Python, and so
on. The skill applies **every** detected module:

- **lint-staged** composes by itself. The globs never collide (`*.rs`, `*.go`, `*.ts`, `*.py`), so
  each module's fragment is a shallow key merge, as today.
- **The four `package.json` scripts chain** each language's command with `&&`. prettier runs once,
  first, in `format` and `format:fix`. Example for Rust plus Python:
  `"lint": "scripts/rs-tool.sh clippy --strict && scripts/py-tool.sh ruff check ."`.
- **The verifier checks every detected language.** `rust.*` and `go.*` run beside `nodejs` and
  `python` checks, not instead of them.
- **Existing keys win.** When `.lintstagedrc.json` already has a `*.rs` or `*.go` key (the older
  SKILL.md told users to hand-add `"*.go": ["gofmt -w", "golangci-lint run"]`), skip it and report
  it. Do not overwrite. This follows the skill's "never overwrite an existing config" rule.

Unity keeps its own `unity.mixed` rule. This section does not change it.

## Old warnings — only new issues block (user decision)

A linter in the commit hook must not block a commit on warnings in code the user did not touch:

- **Go.** The hook runs `golangci-lint run --new-from-rev=HEAD` on the staged packages. Only issues
  in changed lines block.
- **Rust.** clippy has no "new issues only" mode. The hook runs clippy **without** `-D warnings`:
  warnings print, and only errors (including lints the repo sets to `deny`) block.
- **The `lint` script and CI are strict** for both: `-D warnings` for clippy, a full `./...` run
  with no `--new-from-rev` for golangci-lint.

## Rust module

**Detection.** `Cargo.toml` at the repo root. A Cargo workspace counts.

**Pinning — `rust-toolchain.toml`.** rustfmt and clippy ship as rustup components, so the
toolchain file is their pin:

```toml
[toolchain]
channel = "<x.y.z>"
components = ["rustfmt", "clippy"]
```

Create it when absent, from `assets/rust-toolchain.toml`, which carries the stable version this
skill ships. Writing the file needs no rustup, so the apply step works on a machine without Rust.
When a toolchain file exists (`rust-toolchain.toml`, or the legacy extensionless
`rust-toolchain`), do not change `channel`. Add a missing `rustfmt` or `clippy` to `components`
and report it. A floating channel (`stable`, `beta`, `nightly` with no version or date) is not a
pin: the verifier gives `[warn] rust.toolchain_pinned`, not `[FAIL]`.

**`scripts/rs-tool.sh`.**

- `fmt <paths>` formats only the given files, with the crate's edition. rustfmt run directly
  defaults to edition 2015 unless `rustfmt.toml` sets one, so the wrapper must pass the edition from
  `Cargo.toml` or use `cargo fmt` scoped to those files.
  rustfmt also formats the out-of-line modules a given file declares (`mod foo;`), and skipping them
  needs an unstable option. Accept this: lint-staged re-stages only the files it passed, so a
  rewritten child module stays an unstaged change and is not committed. The user sees it in
  `git status`. Document this in the module.
- `clippy [paths]` ignores the paths and runs `cargo clippy --workspace --all-targets`. clippy
  checks a crate, not a file. Warnings print; errors block (see "Old warnings").
- `clippy --strict` adds `-- -D warnings`. The `lint` script and CI use it.
- `set-version <version>` runs `cargo set-version --workspace <version>` (release only; see
  Release below).
- `--tools` lists the known tools, as in `py-tool.sh`.
- Without `cargo` or `rustup`, it fails with the rustup install command.

**lint-staged** (`assets/lintstaged/rust.json`):

```json
{ "*.rs": ["scripts/rs-tool.sh fmt", "scripts/rs-tool.sh clippy"] }
```

**`package.json` scripts:**

```json
{
  "lint": "scripts/rs-tool.sh clippy --strict",
  "lint:fix": "scripts/rs-tool.sh clippy --fix",
  "format": "prettier --check . && scripts/rs-tool.sh fmt --check",
  "format:fix": "prettier --write --list-different . && scripts/rs-tool.sh fmt"
}
```

With no paths, `fmt` formats the whole workspace (`cargo fmt --all`).

**Editor.** `assets/vscode/rust.json` sets `"[rust]": { "editor.defaultFormatter":
"rust-lang.rust-analyzer" }` and `"rust-analyzer.check.command": "clippy"`. rust-analyzer formats
with rustfmt from the pinned toolchain, so the editor and the hook use the same rustfmt.
`assets/editorconfig/rust` sets `[*.rs]` to 4-space indent.

**gitignore.** Add the toptal `rust` template. `Cargo.lock` must stay tracked. Older versions of
that template ignore it, so remove or comment out any `Cargo.lock` line, as with the existing
`[Ss]cripts` fix-up.

**Bootstrap.** When `scripts/rs-tool.sh` exists, `initialize.sh` makes rustup install the toolchain
the file names (with its components). Without rustup it stops with the install command.

**Release.** release-it stays and owns the changelog and the tag. The Rust version bump uses Rust's
own tool, not `@release-it/bumper`: an `after:bump` hook in `.release-it.json` runs
`scripts/rs-tool.sh set-version ${version}`, which calls `cargo set-version --workspace <version>`
(from the cargo-edit crate). Verified on 2026-12-01 with cargo 1.100.1 and cargo-edit's
`set-version`:

- a single crate: `Cargo.toml` and the crate's `Cargo.lock` entry move together;
- a workspace with `version.workspace = true`: `[workspace.package].version`, every inheriting
  member, the `version` requirement of a path dependency on a sibling crate, and `Cargo.lock` all
  move together.

The bumper plugin would need one entry per manifest, would miss the sibling requirements unless
each is listed, and would still need a separate `Cargo.lock` refresh, so it is not used. cargo-edit is a third-party crate, not part of cargo, and has no
ephemeral runner like uvx. `rs-tool.sh` pins its version and, when `cargo-set-version` is missing,
fails with `cargo install --locked cargo-edit@<pin>`. A release is a manual step, so the hint is
enough; the commit hook never needs cargo-edit.

## Go module

**Detection.** `go.mod` at the repo root. A repo with a `go.work` beside the root `go.mod` is
supported. A repo with nested modules and **no** root `go.mod` is out of scope: report it, and the
verifier gives `[warn] go.root_module`.

**Pinning — a dedicated module file.** golangci-lint is the one Go tool. It is pinned with the
`tool` directive in `golangci-lint.mod` at the repo root, not in the application's `go.mod`, as the
golangci-lint maintainers advise:

```bash
go get -tool -modfile=golangci-lint.mod github.com/golangci/golangci-lint/v2/cmd/golangci-lint@vX.Y.Z
```

SKILL.md names the version to pin. `golangci-lint.sum` sits beside the file and is committed. This
step needs Go and the network at apply time. Without Go, stop and report it: a Go repo whose
developer has no Go is not a target. The Go toolchain itself is pinned by the `toolchain`
directive in `go.mod`, which the project owns; the skill does not change it.

**`GOWORK=off` covers the build only.** A `go.work` file rejects `-modfile`, so the step that
resolves the tool sets `GOWORK=off`. The lint run itself must **not** inherit it, or a workspace
repo loads packages outside its workspace. `go-tool.sh` resolves the cached binary path with
`GOWORK=off go tool -n -modfile=golangci-lint.mod golangci-lint`, then runs that binary in the
normal environment.

**Existing golangci-lint setup → detect, then ask.** Any of `.golangci.yml`, `.golangci.yaml`,
`.golangci.toml` or `.golangci.json` counts as an existing config. A config without
`version: "2"` is a v1 config, and a pinned v2 would fail every commit on it: ask whether to run
`golangci-lint migrate`, and do not pin until it is migrated or the user declines (then report that
the Go lint step stays unwired). An existing pin elsewhere (a `tool` line in `go.mod`, a
`tools.go`, a version in a `golangci-lint-action` CI step) is a second source: ask whether to move
it to `golangci-lint.mod`, and report a CI action version that the user keeps.

**Formatter choice.** golangci-lint v2 also formats (`golangci-lint fmt`). The shipped
`.golangci.yml` enables the **gofmt** and **goimports** formatters only. VS Code's Go extension
formats with gopls, which applies gofmt and organizes imports on save. The editor and the hook
therefore produce the same output. gofumpt is not enabled, because gopls does not apply it by
default and the two would disagree.

**`.golangci.yml`.** Ship `assets/golangci.yml` with `version: "2"`, the formatters above, and the
default linters. Copy it only when the repo has no golangci-lint config.

**`scripts/go-tool.sh`.**

- `fmt <paths>` runs `golangci-lint fmt` on the given files. With no paths, the whole module.
- `lint <paths>` maps the files to their package directories and runs
  `golangci-lint run --new-from-rev=HEAD` on those packages (hook mode; see "Old warnings"). A
  linter checks a package, not a file. With no paths, a full strict run on `./...`. `lint --fix`
  passes `--fix`.
- Without `go`, or with Go older than 1.24, it fails with the install command.

**lint-staged** (`assets/lintstaged/go.json`):

```json
{ "*.go": ["scripts/go-tool.sh fmt", "scripts/go-tool.sh lint"] }
```

**`package.json` scripts:** the same four names, through `scripts/go-tool.sh`, with prettier first
in `format` and `format:fix`.

**Editor.** `assets/vscode/go.json` sets `"[go]": { "editor.defaultFormatter": "golang.go",
"editor.codeActionsOnSave": { "source.organizeImports": "explicit" } }`. It does **not** set
`go.lintTool`: that needs a golangci-lint binary on `PATH`, and this design runs golangci-lint
through `go tool` only. The hook and CI own linting. `assets/editorconfig/go` sets `[*.go]` to tab
indent.

**gitignore.** Add the toptal `go` template.

**Bootstrap.** When `scripts/go-tool.sh` exists, `initialize.sh` runs `go mod download` and builds
golangci-lint once through `go tool -modfile=golangci-lint.mod`, so the first commit does not pay
the build inside a git hook.

**Release.** release-it stays, with no bumper. A Go module's version is its git tag only.

## Changes outside the modules

- **Step 1 detection table.** Rust and Go move from "common base only" to "fully supported".
- **Frontmatter `description` and status note.** Name Rust and Go. Keep it under ~600 characters,
  with no `:` in the value.
- **Prerequisites.** Rust repos need rustup. Go repos need Go 1.24 or newer.
- **`## Everything else`.** Its `"*.go"` example moves out; use a C# or Helm example.
- **`## Future (tracked)`.** Add "Node-free hooks" (below).
- **Verification section** and `scripts/verify-project-tooling.sh`: add `rust.*` and `go.*`
  checks. At minimum: the resolver exists and is executable; the pin file exists and names the
  tool (`rust-toolchain.toml` with both components; `golangci-lint.mod` with a `tool` line);
  `.lintstagedrc.json` has the language glob; `Cargo.lock` is not ignored; `.golangci.yml` exists.
  The existing Node-rooted sections stay as they are.
- **Payload.** Bump `scripts/payload.version` and the `husky.sh` line-2 marker to 11 in the first
  payload commit.
- **Harness.** Add post-state fixtures `rust-scaffolded` and `go-scaffolded` under
  `harness/setup-project-tooling-workspace/fixtures/`, with eval cases that grade green through the
  verifier. The fixtures hold **no** `.rs` or `.go` source files: detection keys on `Cargo.toml`
  and `go.mod`, and the verifier does not need source. This repo's own lint-staged discovers the
  fixtures' nested `.lintstagedrc.json`, so a committed `.rs` or `.go` file would run the
  resolvers at this repo's commit time and fail on a machine without cargo or go. The selftests use stub `cargo`, `rustup` and `go` binaries, like the stub `uvx` in
  `py-tool.selftest.sh`, so they run without the real toolchains.
- **Docs.** `skills/README.md` and the `AGENTS.md` Skill Index row name Rust and Go. A new ADR
  records the decision table at the top of this doc. Update the usage guide for this skill if one
  exists under `docs/usage/`. Add a `CONTEXT.md` term only if a new concept needs one ("language
  module" may already be covered).

## Future improvement — Node-free hooks

Recorded on the user's request, not in scope:

- Commit rules with a native linter (cocogitto or committed for Rust, the Go commitlint port).
- JSON, YAML and Markdown formatting with dprint and its prettier plugin. It runs prettier inside an
  embedded Deno runtime, so the output matches the VS Code prettier extension with no Node
  ([dsherret.dev](https://dsherret.dev/posts/faster-prettier-with-dprint/),
  [dprint config](https://dprint.dev/config/)).
- Shell formatting with shfmt, the same engine prettier-plugin-sh wraps
  ([mvdan/sh](https://github.com/mvdan/sh/blob/master/README.md)).
- Known costs: dprint is a standalone binary outside each ecosystem, the prettier version in dprint
  and in the VS Code extension can drift, and the editor needs a shfmt extension for shell files.

The same item goes into `## Future (tracked)` in the skill and into the board's
future-improvement doc.

## To verify before building

- `${version}` is available in release-it's `after:bump` hook (the docs say so; it is not available
  in `init` hooks).
- `golangci-lint fmt` accepts file paths and has a check mode for `format` (`--diff` or similar).
- The current golangci-lint v2 release to pin, and its minimum Go version.
- `go tool -n` prints the cached tool binary path (Go 1.24+), and `-modfile` works with it.
- `--new-from-rev=HEAD` works with `golangci-lint run` on package paths in v2.
- lint-staged re-stages only the files it passed, so rustfmt's child-module rewrites stay unstaged.
- The current toptal `rust` template's handling of `Cargo.lock`.

## Left to the builder

- How `rs-tool.sh fmt` gets the crate edition (read `Cargo.toml`, or scope `cargo fmt`).
- File-to-package mapping in `go-tool.sh lint`, including files in the module root.
- Exact verify check names and their `[FAIL]`/`[warn]` levels, following the existing sections.
- Whether `rs-tool.sh clippy` runs once per lint-staged chunk; accept it if the cost is small.
