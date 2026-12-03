#!/usr/bin/env bash
# rs-tool.sh — the Rust tool resolver: run a Rust code tool for a repo wired by
# setup-project-tooling.
#
# Each tool's version has ONE source, and it is never this script or package.json:
#   rustfmt, clippy      the toolchain rust-toolchain.toml names (rustup installs its components)
#   cargo-set-version    cargo-edit, a separate crate; CARGO_EDIT_VERSION below is the version the
#                        install hint names, used only at release time
#
# The script never installs a runtime or a tool. Without cargo it stops with the rustup install
# command; without cargo-edit, `set-version` stops with the cargo install command.
#
# lint-staged appends the staged paths to every command. `fmt` formats only those files, each with
# its own crate's edition: rustfmt run directly defaults to edition 2015, so the edition is read
# from the nearest Cargo.toml above the file. Files of different editions get one rustfmt call per
# edition. rustfmt also formats the out-of-line modules a file declares (`mod foo;`); lint-staged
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

table_edition() { # MANIFEST TABLE -> the literal `edition = "..."` in that table, or nothing
  # Only a key at the start of a line counts, so an inline table such as
  # `x = { edition = "2018" }` under [dependencies] is never read as the crate's edition. A header
  # may carry a trailing comment, and the value may be a basic ("...") or literal ('...') string;
  # any other value (an inherit form) prints nothing.
  awk -v want="$2" -v sq="'" '
    /^[[:space:]]*\[/ { t = $0; sub(/#.*/, "", t); gsub(/[[:space:]]/, "", t); next }
    t == want && /^[[:space:]]*edition[[:space:]]*=/ {
      v = $0; sub(/^[^=]*=[[:space:]]*/, "", v); q = substr(v, 1, 1)
      if (q == "\"" || q == sq) { v = substr(v, 2); print substr(v, 1, index(v, q) - 1) }
      exit
    }
  ' "$1"
}

manifest_edition() { # MANIFEST -> its crate's edition
  # [package] edition, else the root's [workspace.package] edition when the crate inherits it
  # (`edition.workspace = true` or `edition = { workspace = true }`), else — for a virtual manifest
  # only — its own [workspace.package] edition, else 2015, cargo's default. A [package] never
  # inherits [workspace.package] implicitly, even in the same file.
  local v=""
  v="$(table_edition "$1" "[package]")"
  if [ -z "$v" ] && [ -f Cargo.toml ] && grep -qE '^[[:space:]]*edition(\.workspace[[:space:]]*=[[:space:]]*true|[[:space:]]*=[[:space:]]*\{[^}]*workspace[[:space:]]*=[[:space:]]*true)' "$1"; then
    v="$(table_edition Cargo.toml "[workspace.package]")"
  fi
  if [ -z "$v" ] && ! grep -qE '^[[:space:]]*\[package\][[:space:]]*(#.*)?$' "$1"; then
    v="$(table_edition "$1" "[workspace.package]")"
  fi
  echo "${v:-2015}"
}

file_edition() { # PATH -> the edition of the crate the file belongs to
  local d
  d="$(dirname -- "$1")"
  while [ "$d" != "." ] && [ "$d" != "/" ]; do
    if [ -f "$d/Cargo.toml" ]; then
      manifest_edition "$d/Cargo.toml"
      return 0
    fi
    d="$(dirname -- "$d")"
  done
  if [ -f Cargo.toml ]; then manifest_edition Cargo.toml; else echo 2015; fi
}

run_fmt() {
  local check=0
  case "${1:-}" in
    --check)
      check=1
      shift
      ;;
    -*) fail "unknown option for fmt: $1 (expected --check)" ;;
  esac
  require_cargo
  if [ "$#" -eq 0 ]; then
    if [ "$check" = 1 ]; then exec cargo fmt --all -- --check; fi
    exec cargo fmt --all
  fi
  # One rustfmt call per edition, in first-seen order, each with that edition's files.
  local editions=() file_eds=() p e i rc=0 group cmd
  for p in "$@"; do
    e="$(file_edition "$p")"
    file_eds+=("$e")
    case " ${editions[*]-} " in
      *" $e "*) ;;
      *) editions+=("$e") ;;
    esac
  done
  for e in "${editions[@]}"; do
    group=()
    i=0
    for p in "$@"; do
      if [ "${file_eds[$i]}" = "$e" ]; then group+=("$p"); fi
      i=$((i + 1))
    done
    cmd=(rustfmt --edition "$e")
    if [ "$check" = 1 ]; then cmd+=(--check); fi
    "${cmd[@]}" "${group[@]}" || rc=$?
  done
  exit "$rc"
}

run_clippy() {
  local cmd=(cargo clippy --workspace --all-targets)
  case "${1:-}" in
    --strict) cmd+=(-- -D warnings) ;;
    --fix) cmd+=(--fix --allow-dirty --allow-staged) ;;
    -*) fail "unknown option for clippy: $1 (expected --strict or --fix)" ;;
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
