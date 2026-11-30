# Native Language Tooling Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development
> (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use
> checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make Rust and Go fully supported modules of `setup-project-tooling`, each linting,
formatting and pinning its tools with its own ecosystem, while Node keeps commitlint, lint-staged,
prettier and release-it.

**Architecture:** Each language gets a bash tool resolver (`rs-tool.sh`, `go-tool.sh`) on the
pattern of `py-tool.sh`, static assets (lint-staged, editorconfig, VS Code fragments, pin files),
an `initialize.sh` bootstrap section, verifier checks and a post-state harness fixture. The
resolvers are tested offline with stub binaries, as `py-tool.selftest.sh` does.

**Tech Stack:** bash, rustup/cargo/rustfmt/clippy, cargo-edit (`cargo set-version`), Go 1.24+
`go tool`, golangci-lint v2, Python 3 (verifier JSON, harness grader), lint-staged, prettier.

**Spec:** `docs/superpowers/specs/2026-12-01-native-language-tooling-design.md`

All paths below are relative to the repo root of the worktree
`/Users/xyzxyz442/Work/Projects/x442-skills-native-tooling` (branch
`feature/native-language-tooling`). `SKILL` means `skills/engineering/setup-project-tooling`.

## Global Constraints

- Payload: `SKILL/scripts/payload.version` goes from `setup-project-tooling 10` to
  `setup-project-tooling 11` in the **first** commit that touches a payload file (Task 1). The
  `# x442-payload-version: setup-project-tooling 11` marker on line 2 of `SKILL/assets/husky.sh`
  moves with it. The pre-commit gate `scripts/verify-payload-version.sh` refuses the commit
  otherwise.
- Fixture copies stay byte-identical to the assets: `harness/setup-project-tooling-workspace/fixtures/{scaffolded,unity-scaffolded}/scripts/husky.sh`
  and `.../initialize.sh` equal `SKILL/assets/husky.sh` and `SKILL/assets/initialize.sh`
  (check with `cmp`). The repo-root `initialize.sh` and `scripts/husky.sh` are this repo's own and
  are **not** synced.
- Shipped scripts: `#!/usr/bin/env bash`, `set -euo pipefail`, LF. No `rm -r` and no literal
  paths in deletes (ADR 0028, `scripts/verify-no-rm.sh`). Selftests remove only files they
  created by name; case directories are left for the OS.
- A resolver never installs a runtime or a tool. A missing runtime or tool fails with exit 1 and
  the install command on stderr.
- Pins: Rust toolchain `1.100.1`; cargo-edit `0.13.14`; golangci-lint `v2.15.0`; Go floor `1.24`.
- Install hints, verbatim: rustup `curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh`;
  cargo-edit `cargo install --locked cargo-edit@0.13.14`; Go `https://go.dev/dl/`.
- Skill content: no emojis; frontmatter values contain no `:`; `description` under ~600
  characters; imperative voice; simplified technical English. In ```bash fences use UPPERCASE
  placeholders (`VERSION`), never `<name>` — prettier-plugin-sh rewrites `<name>` into redirects.
- Standalone rule: no real repo, team or product names; examples use `acme-*` placeholders
  (`scripts/verify-standalone.sh`).
- Commits: `type(scope): subject`, scope from `setup config deps feature bug docs style refactor
test build ci release other`, lowercase imperative subject, body wrapped at 100, trailer
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Never `--no-verify`.
- Run `pnpm install --frozen-lockfile` once in the worktree before the first commit if
  `node_modules/` is missing (the hooks need it).

## Review Focus

1. **A staged path with a space** (`my dir/a.go`, `src/my mod.rs`) must reach rustfmt and
   golangci-lint as one argument. Tests: `rs fmt keeps a spaced path whole` (Task 1),
   `go lint maps a spaced path to one package` (Task 2).
2. **A Go file in the module root** maps to package `.`, not `./.` or an empty argument. Test:
   `go lint maps a root file to .` (Task 2).
3. **A caller that already sets `GOWORK`** to a `go.work` path keeps it for the lint run; only the
   tool-resolve call gets `GOWORK=off`. Test: `go lint keeps the caller's GOWORK` (Task 2).
4. **A root `Cargo.toml` with both `[package]` and `[workspace.package]`** takes the `[package]`
   edition; an edition under `[dependencies]` or another table is ignored. Test:
   `rs fmt prefers the package edition` (Task 1).
5. **A floating Rust channel or the legacy extensionless `rust-toolchain` file** is graded, not
   missed. Tests: `verify warns on a floating channel`, `verify accepts the legacy toolchain file`
   (Task 4).

---

### Task 1: Rust resolver, Rust assets, payload bump

**Files:**

- Create: `SKILL/assets/rs-tool.sh` (executable)
- Create: `SKILL/scripts/rs-tool.selftest.sh`
- Create: `SKILL/assets/lintstaged/rust.json`, `SKILL/assets/editorconfig/rust`,
  `SKILL/assets/vscode/rust.json`, `SKILL/assets/rust-toolchain.toml`
- Modify: `SKILL/scripts/payload.version`, `SKILL/assets/husky.sh` (line 2),
  `harness/setup-project-tooling-workspace/fixtures/{scaffolded,unity-scaffolded}/scripts/husky.sh`
- Modify: `.github/workflows/selftests.yml` (installer job, after the py-tool step)

**Interfaces:**

- Produces: `scripts/rs-tool.sh <command> [options] [PATHS...]`, commands:
  - `fmt [--check] [PATHS...]` — with paths: `rustfmt --edition E [--check] PATHS...`; without:
    `cargo fmt --all` (`--check` → `cargo fmt --all -- --check`).
  - `clippy [--strict | --fix] [PATHS...]` — paths ignored; `cargo clippy --workspace --all-targets`;
    `--fix` appends `--fix --allow-dirty --allow-staged`; `--strict` appends `-- -D warnings`.
  - `set-version VERSION` — `cargo set-version --workspace VERSION`; needs `cargo-set-version` on
    `PATH`.
  - `--tools` — prints `rustfmt clippy cargo-set-version` on one line.
  - `-h|--help` — usage. Unknown command → exit 1, `unknown tool` on stderr.
  - Edition `E`: first `edition = "..."` in `[package]` of `./Cargo.toml`, else in
    `[workspace.package]`, else `2015` (cargo's default).
  - Variable `CARGO_EDIT_VERSION="0.13.14"` near the top.

- [ ] **Step 1: Write the failing selftest** `SKILL/scripts/rs-tool.selftest.sh`, in the shape of
      `py-tool.selftest.sh` (same `chk` helper, `mktemp -d` scratch, `trap cleanup`). Stubs
      `cargo`, `rustfmt`, `cargo-set-version` each write `"${0##*/} $*"` to `$RUNNER_LOG`; the
      `cargo` stub for `set-version` logs too. Each case runs `RS_TOOL` from a case dir with
      `PATH` = stub dir + a dir of symlinks to `awk sed grep dirname`. Cases and expected log line
      (or exit/stderr):

  | Case name                          | Setup / call                                                                                                                            | Expected                                                                    |
  | ---------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------- |
  | rs fmt uses the package edition    | `[package] edition = "2021"`; `fmt src/lib.rs src/main.rs`                                                                              | `rustfmt --edition 2021 src/lib.rs src/main.rs`                             |
  | rs fmt uses the workspace edition  | only `[workspace.package] edition = "2024"`; `fmt a/src/lib.rs`                                                                         | `rustfmt --edition 2024 a/src/lib.rs`                                       |
  | rs fmt prefers the package edition | `[package] edition = "2021"`, `[workspace.package] edition = "2024"`, a `[dependencies]` line `x = { version = "1", edition = "2018" }` | `--edition 2021`                                                            |
  | rs fmt defaults to 2015            | `[package]` with no edition                                                                                                             | `rustfmt --edition 2015 x.rs`                                               |
  | rs fmt keeps a spaced path whole   | `fmt "src/my mod.rs"`; stub logs `$#` too                                                                                               | rustfmt stub logs argc 3: `--edition`, `2021`, `src/my mod.rs`              |
  | rs fmt whole workspace             | `fmt`                                                                                                                                   | `cargo fmt --all`                                                           |
  | rs fmt check whole workspace       | `fmt --check`                                                                                                                           | `cargo fmt --all -- --check`                                                |
  | rs fmt check files                 | `fmt --check x.rs`                                                                                                                      | `rustfmt --edition 2021 --check x.rs`                                       |
  | rs clippy drops paths              | `clippy src/lib.rs`                                                                                                                     | `cargo clippy --workspace --all-targets`                                    |
  | rs clippy strict                   | `clippy --strict`                                                                                                                       | `cargo clippy --workspace --all-targets -- -D warnings`                     |
  | rs clippy fix                      | `clippy --fix`                                                                                                                          | `cargo clippy --workspace --all-targets --fix --allow-dirty --allow-staged` |
  | rs set-version                     | `set-version 1.2.3`                                                                                                                     | `cargo set-version --workspace 1.2.3`                                       |
  | rs set-version without cargo-edit  | no `cargo-set-version` stub                                                                                                             | exit 1; stderr has `cargo install --locked cargo-edit@0.13.14`              |
  | rs no cargo                        | no `cargo` stub; `clippy`                                                                                                               | exit 1; stderr has `https://sh.rustup.rs`                                   |
  | rs tools list                      | `--tools`                                                                                                                               | stdout `rustfmt clippy cargo-set-version`                                   |
  | rs unknown tool                    | `nope`                                                                                                                                  | exit 1; stderr has `unknown tool`                                           |

- [ ] **Step 2: Run it to see it fail**
      Run: `bash SKILL/scripts/rs-tool.selftest.sh`
      Expected: FAIL lines for every case (`rs-tool.sh` does not exist), non-zero exit.

- [ ] **Step 3: Write `SKILL/assets/rs-tool.sh`** to the interface above. Header comment in the
      style of `py-tool.sh` (purpose, one version source per tool, never installs a runtime).
      Read the edition with one `awk` pass that tracks the current `[table]` header, so an
      `edition` key in any other table is ignored. Build the command in a bash array so spaced
      paths stay whole. `chmod +x`.

- [ ] **Step 4: Run the selftest to see it pass**
      Run: `bash SKILL/scripts/rs-tool.selftest.sh`
      Expected: every line `ok`, exit 0.

- [ ] **Step 5: Write the static Rust assets**
  - `lintstaged/rust.json`: `{ "*.rs": ["scripts/rs-tool.sh fmt", "scripts/rs-tool.sh clippy"] }`
  - `editorconfig/rust`: a `[*.rs]` block, `indent_style = space`, `indent_size = 4` (match the
    shape of `editorconfig/python`).
  - `vscode/rust.json`: `"[rust]": { "editor.defaultFormatter": "rust-lang.rust-analyzer" }`,
    `"rust-analyzer.check.command": "clippy"`.
  - `rust-toolchain.toml`: `[toolchain]`, `channel = "1.100.1"`,
    `components = ["rustfmt", "clippy"]`.

- [ ] **Step 6: Bump the payload and sync the fixture copies**
      Set `SKILL/scripts/payload.version` to `setup-project-tooling 11` and line 2 of
      `SKILL/assets/husky.sh` to `# x442-payload-version: setup-project-tooling 11`. Copy
      `SKILL/assets/husky.sh` over both fixture `scripts/husky.sh` files.
      Run: `for f in harness/setup-project-tooling-workspace/fixtures/*/scripts/husky.sh; do cmp "$f" SKILL/assets/husky.sh; done`
      Expected: no output.

- [ ] **Step 7: Add the CI step.** In `.github/workflows/selftests.yml`, installer job, after
      `Run py-tool.selftest.sh`, add `Run rs-tool.selftest.sh` with the same
      `working-directory` and `run: /bin/bash rs-tool.selftest.sh`.

- [ ] **Step 8: Run the gates**
      Run: `bash SKILL/scripts/py-tool.selftest.sh && bash scripts/verify-no-rm.sh && pnpm exec prettier --check SKILL .github`
      Expected: all pass. Then
      `python3 harness/setup-project-tooling-workspace/grade.py harness/setup-project-tooling-workspace/fixtures/scaffolded scaffolded`
      exits 0 (the payload stamp still matches).

- [ ] **Step 9: Commit**
      `git add SKILL .github/workflows/selftests.yml harness/setup-project-tooling-workspace/fixtures`
      Message: `feat(feature): add the rust tool resolver and assets to setup-project-tooling`

### Task 2: Go resolver and Go assets

**Files:**

- Create: `SKILL/assets/go-tool.sh` (executable), `SKILL/scripts/go-tool.selftest.sh`
- Create: `SKILL/assets/lintstaged/go.json`, `SKILL/assets/editorconfig/go`,
  `SKILL/assets/vscode/go.json`, `SKILL/assets/golangci.yml`
- Modify: `.github/workflows/selftests.yml` (after the rs-tool step)

**Interfaces:**

- Produces: `scripts/go-tool.sh <command> [options] [PATHS...]`, commands:
  - `fmt [--check] [PATHS...]` — `BIN fmt [--diff] [PATHS...]`.
  - `lint [--fix] [PATHS...]` — with paths: `BIN run --new-from-rev=HEAD [--fix] DIRS...`;
    without: `BIN run [--fix] ./...`. `DIRS`: each path's directory, de-duplicated in first-seen
    order, written `./DIR`, and `.` for the module root.
  - `--tools` — prints `golangci-lint`. `-h|--help` — usage. Unknown → exit 1, `unknown tool`.
  - `BIN` = stdout of `GOWORK=off go tool -n -modfile=golangci-lint.mod golangci-lint`. Only that
    call gets `GOWORK=off`; `BIN` runs in the caller's environment.
  - Preconditions in order: `go` on `PATH` (else stderr `https://go.dev/dl/`); `go env GOVERSION`
    is `go1.24` or newer (else stderr `Go 1.24`); `./golangci-lint.mod` exists (else stderr names
    `golangci-lint.mod` and `setup-project-tooling`).

- [ ] **Step 1: Write the failing selftest** `SKILL/scripts/go-tool.selftest.sh`, same shape as
      Task 1. The `go` stub answers `env GOVERSION` with `${STUB_GOVERSION:-go1.27.4}`, and for
      `tool -n ...` logs `go-tool-n GOWORK=${GOWORK-unset}` and prints the path of a
      `golangci-lint` stub. The `golangci-lint` stub logs
      `golangci-lint ARGS GOWORK=${GOWORK-unset}` and its argument count. Each case dir holds a
      `golangci-lint.mod` unless the case says otherwise. Cases:

  | Case name                                 | Call                                    | Expected log / result                                              |
  | ----------------------------------------- | --------------------------------------- | ------------------------------------------------------------------ |
  | go fmt files                              | `fmt pkg/a/a.go main.go`                | `golangci-lint fmt pkg/a/a.go main.go`                             |
  | go fmt whole module                       | `fmt`                                   | `golangci-lint fmt`                                                |
  | go fmt check                              | `fmt --check x.go`                      | `golangci-lint fmt --diff x.go`                                    |
  | go lint maps files to packages            | `lint pkg/a/a.go pkg/a/b.go cmd/x/m.go` | `golangci-lint run --new-from-rev=HEAD ./pkg/a ./cmd/x`            |
  | go lint maps a root file to .             | `lint main.go`                          | `golangci-lint run --new-from-rev=HEAD .`                          |
  | go lint maps a spaced path to one package | `lint "my dir/a.go"`                    | 3 args: `run`, `--new-from-rev=HEAD`, `./my dir`                   |
  | go lint whole module                      | `lint`                                  | `golangci-lint run ./...`                                          |
  | go lint fix files                         | `lint --fix x.go`                       | `golangci-lint run --new-from-rev=HEAD --fix .`                    |
  | go lint fix whole module                  | `lint --fix`                            | `golangci-lint run --fix ./...`                                    |
  | go resolve runs with GOWORK=off           | `lint`                                  | log has `go-tool-n GOWORK=off`                                     |
  | go lint does not inherit GOWORK=off       | `lint` (caller GOWORK unset)            | linter line ends `GOWORK=unset`                                    |
  | go lint keeps the caller's GOWORK         | `GOWORK=/w/go.work lint`                | linter line ends `GOWORK=/w/go.work`                               |
  | go no modfile                             | no `golangci-lint.mod`; `lint`          | exit 1; stderr has `golangci-lint.mod` and `setup-project-tooling` |
  | go no go                                  | no `go` stub                            | exit 1; stderr has `https://go.dev/dl/`                            |
  | go too old                                | `STUB_GOVERSION=go1.23.5`               | exit 1; stderr has `Go 1.24`                                       |
  | go tools list                             | `--tools`                               | stdout `golangci-lint`                                             |

- [ ] **Step 2: Run it to see it fail**
      Run: `bash SKILL/scripts/go-tool.selftest.sh` — Expected: FAIL lines, non-zero exit.

- [ ] **Step 3: Write `SKILL/assets/go-tool.sh`** to the interface. Header comment explains the
      dedicated module file (link https://golangci-lint.run/docs/welcome/install/local/), why
      `GOWORK=off` covers only the resolve call, and that the first resolve builds golangci-lint
      (about 25 s, then cached). Compare the Go version numerically on the minor part. Use bash
      arrays for paths. `chmod +x`.

- [ ] **Step 4: Run the selftest to see it pass** — every line `ok`, exit 0.

- [ ] **Step 5: Write the static Go assets**
  - `lintstaged/go.json`: `{ "*.go": ["scripts/go-tool.sh fmt", "scripts/go-tool.sh lint"] }`
  - `editorconfig/go`: `[*.go]` with `indent_style = tab`.
  - `vscode/go.json`: `"[go]": { "editor.defaultFormatter": "golang.go",
"editor.codeActionsOnSave": { "source.organizeImports": "explicit" } }`. No `go.lintTool`.
  - `golangci.yml`: `version: "2"`, `formatters: { enable: [gofmt, goimports] }`, no linter
    overrides (the default set).

- [ ] **Step 6: Add the CI step** `Run go-tool.selftest.sh` after the rs-tool step, same shape.

- [ ] **Step 7: Run the gates** — `bash SKILL/scripts/go-tool.selftest.sh && bash scripts/verify-no-rm.sh && pnpm exec prettier --check SKILL .github`.
      Expected: all pass.

- [ ] **Step 8: Commit** — `feat(feature): add the go tool resolver and assets to setup-project-tooling`

### Task 3: Rust and Go bootstrap in initialize.sh

**Files:**

- Modify: `SKILL/assets/initialize.sh` (new sections after `# section: python project environment (uv)`; calls in `run_full_bootstrap` and `run_folder_open_bootstrap`)
- Modify: `SKILL/scripts/rs-tool.selftest.sh`, `SKILL/scripts/go-tool.selftest.sh` (add cases)
- Modify: both fixture `initialize.sh` copies

**Interfaces:**

- Consumes: `scripts/rs-tool.sh`, `scripts/go-tool.sh` (Tasks 1–2) as the "module wired" markers.
- Produces in `initialize.sh`: `RS_TOOL="scripts/rs-tool.sh"`, `GO_TOOL="scripts/go-tool.sh"`,
  `rust_module_wired`, `bootstrap_rust`, `rust_tools_ready`, `go_module_wired`, `bootstrap_go`,
  `go_tools_ready`.
  - `bootstrap_rust`: restore `+x` on `RS_TOOL`; without `rustup` → `fail` with the rustup hint;
    else `rustup toolchain install` (no argument: installs the toolchain `rust-toolchain.toml`
    names, with its components).
  - `rust_tools_ready`: `rustup which rustfmt` and `rustup which cargo-clippy` both succeed.
  - `bootstrap_go`: restore `+x` on `GO_TOOL`; without `go` → `fail` with the Go hint; else
    `go mod download`, then `GOWORK=off go tool -n -modfile=golangci-lint.mod golangci-lint > /dev/null`
    (builds and caches the linter).
  - `go_tools_ready`: `go` is on `PATH` and the same `go tool -n` call succeeds with output
    discarded. It is fast once cached; the first call builds, which is the bootstrap's goal anyway.
  - `full` runs each bootstrap when its module is wired; `folder-open` runs it when wired and not
    ready. A Rust or Go repo **without** the resolver prints the "common base only" skip line, as
    the Python section does.

- [ ] **Step 1: Write the failing cases.** Add to `rs-tool.selftest.sh`: run
      `bash SKILL/assets/initialize.sh full` in a scratch git repo holding `Cargo.toml`,
      `rust-toolchain.toml` and `scripts/rs-tool.sh` (not executable), with a `rustup` stub that
      logs and fails `which` until `toolchain install` ran. Cases: `init rust installs the pinned
toolchain` (log has `rustup toolchain install`), `init rust restores +x`, `init rust without
rustup` (exit non-zero, stderr `https://sh.rustup.rs`), `init rust skips an unwired repo` (no
      `scripts/rs-tool.sh` → no rustup call, exit 0). Add the Go equivalents to
      `go-tool.selftest.sh`: `init go downloads and builds the linter` (log has `mod download`
      then `go-tool-n GOWORK=off`), `init go without go`, `init go skips an unwired repo`. No
      `package.json` in these scratch repos, so the Node section stays silent.

- [ ] **Step 2: Run both selftests to see the new cases fail.**

- [ ] **Step 3: Implement the sections in `SKILL/assets/initialize.sh`** to the interface, with
      section comments in the style of the Python section.

- [ ] **Step 4: Run both selftests and `py-tool.selftest.sh` to see them pass.**

- [ ] **Step 5: Sync the fixture copies.** Copy `SKILL/assets/initialize.sh` over both fixture
      `initialize.sh` files; `cmp` shows no difference.

- [ ] **Step 6: Commit** — `feat(feature): bootstrap the rust and go toolchains in initialize.sh`

### Task 4: Verifier checks and harness fixtures

**Files:**

- Modify: `SKILL/scripts/verify-project-tooling.sh` (new sections `5e. Rust` and `5f. Go`, after
  `5d. uv migration`, before `6.`)
- Modify: `SKILL/scripts/rs-tool.selftest.sh`, `SKILL/scripts/go-tool.selftest.sh` (verifier cases)
- Create: `harness/setup-project-tooling-workspace/fixtures/rust-scaffolded/`,
  `harness/setup-project-tooling-workspace/fixtures/go-scaffolded/`
- Modify: `harness/setup-project-tooling-workspace/evals/evals.json`,
  `harness/setup-project-tooling-workspace/grade.py`

**Interfaces:**

- Produces finding ids (level per condition):

  | Id                        | Section runs when                           | pass                                                                                                                          | warn                                          | fail                                         |
  | ------------------------- | ------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------- | -------------------------------------------- |
  | `rust.module`             | `Cargo.toml` at root                        | `scripts/rs-tool.sh` present and executable                                                                                   | absent (common base only; rest of 5e skipped) | present, not executable                      |
  | `rust.toolchain_pinned`   | module present                              | `channel` is `X.Y`, `X.Y.Z` or `nightly-YYYY-MM-DD`                                                                           | channel `stable`/`beta`/`nightly` (floating)  | no `rust-toolchain.toml` or `rust-toolchain` |
  | `rust.components`         | toolchain file present                      | lists `rustfmt` and `clippy`                                                                                                  | —                                             | either missing                               |
  | `rust.lintstaged`         | module present                              | `.lintstagedrc.json` has a key whose glob covers `*.rs`                                                                       | —                                             | none                                         |
  | `rust.cargo_lock_tracked` | module present, git work tree               | `git check-ignore -q --no-index Cargo.lock` fails                                                                             | —                                             | Cargo.lock is ignored                        |
  | `go.root_module`          | no root `go.mod`, a `go.mod` within depth 3 | —                                                                                                                             | nested modules only, out of scope             | —                                            |
  | `go.module`               | `go.mod` at root                            | `scripts/go-tool.sh` present and executable                                                                                   | absent (rest of 5f skipped)                   | present, not executable                      |
  | `go.tool_pinned`          | module present                              | `golangci-lint.mod` has the line `tool github.com/golangci/golangci-lint/v2/cmd/golangci-lint` and `golangci-lint.sum` exists | —                                             | otherwise                                    |
  | `go.config`               | module present                              | a `.golangci.{yml,yaml,toml,json}` declares version 2                                                                         | config without version 2 (`go.config_v1` id)  | no config                                    |
  | `go.lintstaged`           | module present                              | a key covering `*.go`                                                                                                         | —                                             | none                                         |

  The v1 case emits id `go.config_v1` at `warn`; the other rows emit the row id.

- [ ] **Step 1: Write the failing verifier cases.** In `rs-tool.selftest.sh`, build scratch git
      repos and read `verify-project-tooling.sh --json` findings (as `py-tool.selftest.sh` does
      for `python.lint_pins_follow_lock`). Cases: `verify passes a pinned rust module`,
      `verify warns on a floating channel` (`channel = "stable"` → `rust.toolchain_pinned` warn),
      `verify accepts the legacy toolchain file` (`rust-toolchain` with `channel = "1.100.1"` →
      pass), `verify fails a missing component`, `verify fails an ignored Cargo.lock`,
      `verify warns an unwired rust repo`. In `go-tool.selftest.sh`: `verify passes a pinned go
module`, `verify warns a v1 golangci config`, `verify fails a missing tool line`,
      `verify warns nested go modules`, `verify warns an unwired go repo`.

- [ ] **Step 2: Run both selftests to see the verifier cases fail.**

- [ ] **Step 3: Implement sections `5e. Rust` and `5f. Go`** in the verifier to the table, using
      the existing `section`, `ok`, `warn`, `bad` helpers. Read `.lintstagedrc.json` keys with
      `python3` (as the existing lint-staged check does).

- [ ] **Step 4: Run both selftests and `py-tool.selftest.sh` to see them pass.**

- [ ] **Step 5: Build the fixtures.** Each starts as a copy of `fixtures/scaffolded` minus
      `src/` and `tsconfig.json`, then:
  - `rust-scaffolded`: add `Cargo.toml` (`[package] name = "acme-rs"`, `version = "0.1.0"`,
    `edition = "2021"`), the asset `rust-toolchain.toml`, `scripts/rs-tool.sh` (asset copy, `+x`),
    `.lintstagedrc.json` = base + `lintstaged/rust.json`, `.editorconfig` += `editorconfig/rust`,
    `.vscode/settings.json` merged with `vscode/rust.json`, extensions
    `rust-lang.rust-analyzer` and `tamasfe.even-better-toml`, `package.json` scripts per the
    spec's Rust module. **No `.rs` files.**
  - `go-scaffolded`: add `go.mod` (`module example.com/acme-go`, `go 1.24`), `.golangci.yml`
    (asset), `scripts/go-tool.sh` (`+x`), lint-staged/editorconfig/VS Code from the Go assets,
    extension `golang.go`, `package.json` scripts per the spec's Go module, and a real `golangci-lint.mod` + `golangci-lint.sum` generated with:
    `GOWORK=off go mod init -modfile=golangci-lint.mod example.com/acme-go/tools`, then
    `GOWORK=off go mod edit -modfile=golangci-lint.mod -go=1.24`, then
    `GOWORK=off go get -tool -modfile=golangci-lint.mod github.com/golangci/golangci-lint/v2/cmd/golangci-lint@v2.15.0`.
    Record the resulting `go` line of `golangci-lint.mod` in the commit body (golangci-lint's
    dependencies may raise it above 1.24; that value becomes the documented Go floor in Task 5).
    **No `.go` files.**

- [ ] **Step 6: Add the eval cases and grader branches.** `evals.json`: ids `rust-scaffolded` and
      `go-scaffolded`, `kind: post-state`, `fixture` paths, prompts in the style of
      `unity-scaffolded`. `grade.py`: for each, `git_diff_empty`, `finding(... "pass")` for every
      pass-level id of that language in the table above, `gitattributes.eol_lf`, `gitignore.husky`,
      `payload.version` pass, and `no_findings_at(findings, "warn", ignore={"releaseit.present"})`.
      Update the docstring's `eval_id` list.

- [ ] **Step 7: Grade all post-state fixtures**
      Run: `for e in scaffolded unity-scaffolded rust-scaffolded go-scaffolded; do python3 harness/setup-project-tooling-workspace/grade.py harness/setup-project-tooling-workspace/fixtures/$e $e || echo "FAILED $e"; done`
      Expected: no `FAILED` line.

- [ ] **Step 8: Commit** — `feat(feature): verify the rust and go modules and add their fixtures`

### Task 5: SKILL.md, catalog, ADR

**Files:**

- Modify: `SKILL/SKILL.md`, `skills/README.md` (the setup-project-tooling row and any
  "Python, Node/TS, or Unity" wording), `AGENTS.md` (Skill Index row, line 75)
- Create: `docs/adr/0030-each-language-owns-its-code-tools-and-their-pins.md`
- Modify: `CONTEXT.md` only to add **Tool resolver** if absent (definition: the per-language
  script a repo's hooks and scripts call to run a pinned code tool — `py-tool.sh`, `rs-tool.sh`,
  `go-tool.sh`).

- [ ] **Step 1: Edit SKILL.md** — each item is a section the spec names under "Changes outside
      the modules" and the two module sections:
  - Frontmatter `description` and the status note name Rust and Go.
  - Prerequisites: Rust repos need rustup (hint from Global Constraints) and, for releases,
    cargo-edit `0.13.14`; Go repos need Go at the floor recorded in Task 4 Step 5 (at least 1.24).
  - Step 1 detection table: `Cargo.toml`→**Rust**, `go.mod`→**Go** in the "fully supported" rows.
  - New subsection under Step 1 or Language modules: **Mixed-language repos** (spec section of
    the same name, verbatim rules).
  - New `### Rust` and `### Go` modules after `### Python (stream)`, in the Python module's
    bullet shape: Toolchain/resolver, pinning, lint + format scripts (the spec's four scripts),
    lint-staged, editorconfig, vscode, extensions, gitignore (`rust` keeps `Cargo.lock`
    tracked; `go`), bootstrap, release. Rust release: `.release-it.json` gains
    `"hooks": { "after:bump": "scripts/rs-tool.sh set-version ${version}" }`. Go release: tag
    only. Go pinning recipe: the three commands from Task 4 Step 5 with `MODULE` and `VERSION`
    placeholders. Existing-setup rules (v1 config → ask about `golangci-lint migrate`; a second
    pin → ask to move it; existing `*.rs`/`*.go` lint-staged keys kept and reported). The "Old
    warnings" rule. rustfmt's child-module behavior.
  - `### Everything else`: drop Go and Rust from the list; the example becomes
    `"*.cs": "dotnet format --include"` (it takes file paths, as lint-staged passes them).
  - `## Future (tracked)`: add **Node-free hooks** (spec section of that name, condensed).
  - `## Verification`: items for `rust.*` and `go.*`, and `rs-tool.sh --tools` / `go-tool.sh --tools`.

- [ ] **Step 2: Write ADR 0030** in the format of `docs/adr/0029-*.md`: context (Rust and Go got
      only the Node base), decision (the spec's decision table), consequences (Node stays a hard
      dependency; Node-free hooks deferred), alternatives (the spec's Approaches 1–3).

- [ ] **Step 3: Update `skills/README.md`, `AGENTS.md` row 75, and `CONTEXT.md` if needed.**

- [ ] **Step 4: Check the docs**
      Run: `pnpm exec prettier --check skills/engineering/setup-project-tooling docs AGENTS.md CONTEXT.md skills/README.md && bash scripts/verify-standalone.sh`
      Expected: both pass. Then confirm the frontmatter `description`, joined into one line, has
      no `:` and is at most 600 characters.

- [ ] **Step 5: Commit** — `docs(docs): document the rust and go modules of setup-project-tooling`

### Task 6: Whole-branch gate

- [ ] **Step 1: Run every gate from a clean tree**
      Run: `bash SKILL/scripts/py-tool.selftest.sh && bash SKILL/scripts/rs-tool.selftest.sh && bash SKILL/scripts/go-tool.selftest.sh && bash scripts/verify-no-rm.sh && bash scripts/verify-standalone.sh && bash scripts/verify-payload-version.sh && bash scripts/sync-fixture-boards.sh --check && pnpm run format`
      Expected: every command passes. `pnpm run format` may show the three known pre-existing
      failures recorded in memory ("Format check is red on main"); nothing new.
- [ ] **Step 2: Grade all four post-state fixtures** (Task 4 Step 7 command). Expected: no
      `FAILED`.
- [ ] **Step 3: Real-tool smoke test (not in CI).** In a scratch `cargo new` crate wired with
      the Rust assets, stage a badly formatted `.rs` file and run `scripts/rs-tool.sh fmt FILE`
      and `scripts/rs-tool.sh clippy`; in a scratch Go module wired with the Go assets, run
      `scripts/go-tool.sh fmt --check FILE` (exit 1 on a bad file) and `scripts/go-tool.sh lint FILE`.
      Expected: the real tools run, and the formatted output matches what rust-analyzer and the
      Go extension produce (rustfmt and gofmt+goimports).
- [ ] **Step 4: Report** the gate output. Do not merge or push; the user decides.
