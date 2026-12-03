---
status: accepted
date: 2026-12-01
---

# Each language owns its code tools and their pins

setup-project-tooling gave a Rust or Go repo only the Node-based common base. Nothing linted or
formatted `.rs` or `.go` files, and nothing pinned a Rust or Go tool. We decided that each
language lints, formats and pins its code tools with its own ecosystem, while Node keeps the jobs
every repo shares: commit rules, the staged-file run, formatting for file types no language tool
covers, and releases.

## Context

- Node is the only runtime every supported repo already needs: husky, commitlint, lint-staged,
  prettier and release-it are npm packages.
- The Python module already put its code tools outside Node. ruff and black run through uv, and
  `uv.lock` pins them. That shape worked and had a selftest.
- No single non-Node tool replaces prettier for JSON, YAML, Markdown and shell in every language,
  and the VS Code workspace formats those types with the prettier extension.
- golangci-lint's maintainers advise against `go tool` installs and, for a project that uses one,
  advise a dedicated module file, so the linter's dependencies stay out of the application.

## Decision

| Job                  | Owner                                                                                |
| -------------------- | ------------------------------------------------------------------------------------ |
| Commit rules         | commitlint, on Node, in every repo                                                   |
| Staged-file run      | lint-staged, on Node, in every repo                                                  |
| Code lint and format | each language's own tools; a file type with no native tool uses prettier             |
| Tool version pinning | each language's own mechanism: `uv.lock`, `rust-toolchain.toml`, `golangci-lint.mod` |
| Release              | release-it, on Node; Rust bumps its version with `cargo set-version`                 |

- Each fully supported language has a tool resolver (`py-tool.sh`, `rs-tool.sh`, `go-tool.sh`).
  The hooks and the `package.json` scripts name the tool only; the version comes from the
  language's pin file.
- For each file type, the VS Code formatter and the hook formatter are the same tool, so
  format-on-save and the commit hook never rewrite each other's output.
- A repo with several languages gets every module. In the commit hook, a linter blocks only on new
  issues (`--new-from-rev=HEAD` for Go; errors only for clippy). The `lint` script and CI stay
  strict.

## Considered options

- **Node only for shared jobs, with prettier run on demand through `npx`.** No `package.json` in a
  non-Node repo. Dropped: the user kept commitlint and lint-staged on Node in every repo.
- **Each ecosystem's own hook manager** (pre-commit, lefthook, cargo-husky). Rejected: three hook
  shapes and three verify paths, and pre-commit writes into `.git/hooks`, which breaks the
  committed `.husky/` plus `core.hooksPath` design that keeps worktrees running hooks.
- **Node-free hooks** (native commit linters, dprint with its prettier plugin, shfmt). Deferred:
  recorded under the skill's `## Future (tracked)`.
- **`@release-it/bumper` for `Cargo.toml`.** Rejected: it writes one field per file and leaves
  `Cargo.lock` and sibling version requirements behind, which `cargo set-version --workspace`
  moves in one command.

## Consequences

- Node stays a hard dependency of every repo, including Rust and Go repos.
- A Rust repo needs rustup, and cargo-edit at release time. A Go repo needs Go 1.24 or newer;
  golangci-lint v2.15.0 needs Go 1.26, which Go 1.24 and 1.25 fetch under `GOTOOLCHAIN=auto`.
- A floating Rust channel and a golangci-lint v1 config are reported, not silently accepted.
- Repos with only nested Go modules are out of scope for now.
- `py-tool.sh`, `rs-tool.sh` and `go-tool.sh` stay self-contained and share no sourced helper.
  They have only about 8 lines in common (`fail` and `command_exists`), and each one is copied
  into a repo on its own, so a shared file would have to ship with every one of them.
