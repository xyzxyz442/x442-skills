#!/usr/bin/env bash
# rs-tool.sh — run a Rust code tool for a repo wired by setup-project-tooling.
#
# Each tool's version has ONE source, and it is never this script or package.json:
#   rustfmt, clippy      the toolchain rust-toolchain.toml names (rustup installs its components)
#   cargo-set-version    cargo-edit, a separate crate; CARGO_EDIT_VERSION below is the version the
#                        install hint names, used only at release time
#
# The script never installs a runtime or a tool. Without cargo it stops with the rustup install
# command; without cargo-edit, `set-version` stops with the cargo install command.
#
# lint-staged appends the staged paths to every command. `fmt` formats only those files, with the
# crate's edition: rustfmt run directly defaults to edition 2015, so the edition is read from
# Cargo.toml. rustfmt also formats the out-of-line modules a file declares (`mod foo;`); lint-staged
# re-stages only the files it passed, so such a rewrite stays an unstaged change. `clippy` checks a
# crate, not a file, so it ignores the paths.
#
# Usage: scripts/rs-tool.sh fmt [--check] [PATHS...]
#        scripts/rs-tool.sh clippy [--strict | --fix] [PATHS...]
#        scripts/rs-tool.sh set-version VERSION
#        scripts/rs-tool.sh --tools

set -euo pipefail

CARGO_EDIT_VERSION="0.13.14"

print_usage() {
  echo "Usage: $0 fmt [--check] [PATHS...]          format files, or the workspace"
  echo "       $0 clippy [--strict | --fix] [PATHS...]  lint the workspace (paths are ignored)"
  echo "       $0 set-version VERSION               set the workspace version (cargo-edit)"
  echo "       $0 --tools                           list the known tools"
}

fail() {
  echo "Error: $1" >&2
  exit 1
}

command_exists() {
  command -v "$1" > /dev/null 2>&1
}

require_cargo() {
  command_exists cargo || fail "cargo is not on PATH. This repo's Rust tooling runs through rustup.
  Install rustup:  curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh
  Then re-run; rustup installs the toolchain rust-toolchain.toml names."
}

crate_edition() {
  # The first `edition = "..."` in [package], else in [workspace.package], else 2015 (cargo's
  # default). Only a key at the start of a line counts, so an inline table such as
  # `x = { edition = "2018" }` under [dependencies] is never read as the crate's edition.
  [ -f Cargo.toml ] || {
    echo 2015
    return 0
  }
  awk '
    /^[[:space:]]*\[/ { t = $0; gsub(/[[:space:]]/, "", t); next }
    /^[[:space:]]*edition[[:space:]]*=/ {
      v = $0; sub(/^[^=]*=[[:space:]]*"/, "", v); sub(/".*/, "", v)
      if (t == "[package]" && pkg == "") pkg = v
      if (t == "[workspace.package]" && ws == "") ws = v
    }
    END { if (pkg != "") print pkg; else if (ws != "") print ws; else print "2015" }
  ' Cargo.toml
}

run_fmt() {
  local check=0
  if [ "${1:-}" = "--check" ]; then
    check=1
    shift
  fi
  require_cargo
  if [ "$#" -eq 0 ]; then
    if [ "$check" = 1 ]; then exec cargo fmt --all -- --check; fi
    exec cargo fmt --all
  fi
  local cmd=(rustfmt --edition "$(crate_edition)")
  if [ "$check" = 1 ]; then cmd+=(--check); fi
  exec "${cmd[@]}" "$@"
}

run_clippy() {
  local cmd=(cargo clippy --workspace --all-targets)
  case "${1:-}" in
    --strict) cmd+=(-- -D warnings) ;;
    --fix) cmd+=(--fix --allow-dirty --allow-staged) ;;
  esac
  require_cargo
  exec "${cmd[@]}"
}

run_set_version() {
  [ "$#" -eq 1 ] || fail "set-version takes one VERSION argument."
  require_cargo
  command_exists cargo-set-version || fail "cargo set-version is not installed (it comes from cargo-edit).
  Install it:  cargo install --locked cargo-edit@$CARGO_EDIT_VERSION"
  exec cargo set-version --workspace "$1"
}

main() {
  if [ "$#" -eq 0 ]; then
    print_usage >&2
    fail "no tool given."
  fi
  local tool="$1"
  shift
  case "$tool" in
    -h | --help) print_usage ;;
    --tools) echo "rustfmt clippy cargo-set-version" ;;
    fmt) run_fmt "$@" ;;
    clippy) run_clippy "$@" ;;
    set-version) run_set_version "$@" ;;
    *)
      print_usage >&2
      fail "unknown tool '$tool' (expected fmt, clippy or set-version)"
      ;;
  esac
}

main "$@"
