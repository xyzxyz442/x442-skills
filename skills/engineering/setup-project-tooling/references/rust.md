# Rust

Part of [setup-project-tooling](../SKILL.md). Read it when `Cargo.toml` is at the repo root.

Apply when `Cargo.toml` is at the repo root. A Cargo workspace counts.

- **Tool resolver** → copy [`assets/rs-tool.sh`](../assets/rs-tool.sh) to `scripts/rs-tool.sh` and mark
  it executable. Every Rust command goes through it. It never installs a runtime or a tool: without
  cargo it fails with the rustup install command.

  | Command                      | Runs                                                                                                                                         |
  | ---------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------- |
  | `fmt [--check] [PATHS...]`   | with paths, `rustfmt --edition E [--check] PATHS`; without, `cargo fmt --all` (`-- --check`)                                                 |
  | `clippy [--strict \| --fix]` | `cargo clippy --workspace --all-targets`, paths ignored; `--strict` adds `-- -D warnings`; `--fix` adds `--fix --allow-dirty --allow-staged` |
  | `set-version VERSION`        | `cargo set-version --workspace VERSION` (cargo-edit; release only)                                                                           |

  `E` is the edition of the crate each file belongs to. It comes from the nearest `Cargo.toml`
  above the file, in this order:
  1. the crate's own `[package]` edition;
  2. the root's `[workspace.package]` edition, when the crate inherits it
     (`edition.workspace = true` or `edition = { workspace = true }`);
  3. 2015, cargo's default.

  Files of different editions get one rustfmt call per edition. rustfmt run directly defaults to
  edition 2015, so the edition must be passed. rustfmt also formats the out-of-line modules a
  staged file declares (`mod foo;`). lint-staged re-stages only the files it passed, so such a
  rewrite stays an unstaged change. Review it in `git status`.

- **Pinning** → copy [`assets/rust-toolchain.toml`](../assets/rust-toolchain.toml) when the repo has
  no toolchain file. It pins an exact channel with the `rustfmt` and `clippy` components, so
  rustup installs the same rustfmt and clippy for everyone. Writing it needs no rustup. When
  `rust-toolchain.toml` or the legacy extensionless `rust-toolchain` exists, do not change
  `channel`. Add a missing `rustfmt` or `clippy` to `components` and report it. A floating channel
  (`stable`, `beta` or `nightly` with no version or date) is not a pin, and the verifier warns.
- **lint + format scripts:**

  ```json
  {
    "scripts": {
      "lint": "scripts/rs-tool.sh clippy --strict",
      "lint:fix": "scripts/rs-tool.sh clippy --fix",
      "format": "prettier --check . && scripts/rs-tool.sh fmt --check",
      "format:fix": "prettier --write --list-different . && scripts/rs-tool.sh fmt"
    }
  }
  ```

- **lint-staged** → merge [`assets/lintstaged/rust.json`](../assets/lintstaged/rust.json):
  `"*.rs": ["scripts/rs-tool.sh fmt", "scripts/rs-tool.sh clippy"]`. In the hook, clippy prints
  warnings and blocks only on errors (including lints the repo sets to `deny`). clippy has no mode
  for new issues only, so a warning in a file you did not touch must not block your commit. The
  `lint` script and CI keep `-D warnings`.
- **editorconfig** → append [`assets/editorconfig/rust`](../assets/editorconfig/rust) (`*.rs` →
  4-space).
- **vscode** → merge [`assets/vscode/rust.json`](../assets/vscode/rust.json). rust-analyzer formats
  with rustfmt from the pinned toolchain, so format-on-save and the hook give the same output. Its
  check runs clippy.
- **extensions** → `rust-lang.rust-analyzer`, `tamasfe.even-better-toml`.
- **gitignore** → add the toptal `rust` template. Keep `Cargo.lock` tracked: older versions of
  that template ignore it, so remove any `Cargo.lock` line. The verifier fails
  `rust.cargo_lock_tracked` when it is ignored.
- **Bootstrap** → `initialize.sh` runs `rustup toolchain install` when `scripts/rs-tool.sh` exists.
  With no argument, rustup installs the toolchain `rust-toolchain.toml` names.
- **Release** (when release-it is wired) → add a hook to `.release-it.json`:

  ```json
  {
    "hooks": {
      "after:bump": "scripts/rs-tool.sh set-version ${version}"
    }
  }
  ```

  `cargo set-version --workspace` changes all version fields in one command. It moves
  `[workspace.package].version` and every member that inherits it. It moves the `version`
  requirement of a path dependency on a sibling crate. It also moves `Cargo.lock`. Do not use
  `@release-it/bumper` for `Cargo.toml`: it writes one field per file and leaves `Cargo.lock`
  behind. cargo-edit is installed per machine. `rs-tool.sh` prints the install command when it is
  missing.
