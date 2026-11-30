#!/usr/bin/env bash
# go-tool.sh — the Go tool resolver: run golangci-lint for a repo wired by
# setup-project-tooling.
#
# golangci-lint is the one Go tool: it lints (`run`) and formats (`fmt`, with the gofmt and
# goimports formatters .golangci.yml enables). Its version has ONE source: the `tool` directive in
# golangci-lint.mod at the repo root. That is a dedicated module file, not the application's
# go.mod, as the golangci-lint maintainers advise for `go tool` installs, so the linter's
# dependencies never enter the application's module graph:
#   https://golangci-lint.run/docs/welcome/install/local/
#
# GOWORK=off covers the resolve call only. A go.work file rejects -modfile, so
# `go tool -n -modfile=golangci-lint.mod golangci-lint` runs with GOWORK=off. That call builds the
# linter once (about 25 seconds, then cached) and prints the cached binary's path. The linter then
# runs in the caller's environment, so a workspace repo still loads its packages through go.work.
#
# lint-staged appends the staged paths to every command. `fmt` formats those files. `lint` maps
# them to their package directories, because a linter checks a package, not a file, and reports
# only issues in changed lines (--new-from-rev=HEAD), so old warnings never block a commit. With
# no paths, `lint` is the strict whole-module run the lint script and CI use.
#
# The script never installs Go. It needs Go 1.24 or newer for `go tool`.
#
# Usage: scripts/go-tool.sh fmt [--check] [PATHS...]
#        scripts/go-tool.sh lint [--fix] [PATHS...]
#        scripts/go-tool.sh --tools

set -euo pipefail

MODFILE="golangci-lint.mod"
TOOL="golangci-lint"

print_usage() {
  echo "Usage: $0 fmt [--check] [PATHS...]   format files, or the module"
  echo "       $0 lint [--fix] [PATHS...]    lint the files' packages (new issues only), or the module"
  echo "       $0 --tools                    list the known tools"
}

fail() {
  echo "Error: $1" >&2
  exit 1
}

command_exists() {
  command -v "$1" > /dev/null 2>&1
}

resolve_bin() {
  command_exists go || fail "go is not on PATH. This repo's Go tooling needs Go 1.24 or newer.
  Install Go:  https://go.dev/dl/"
  local version minor
  version="$(go env GOVERSION)"
  minor="$(printf '%s' "$version" | sed -n 's/^go1\.\([0-9][0-9]*\).*/\1/p')"
  if [ -z "$minor" ] || [ "$minor" -lt 24 ]; then
    fail "this repo's Go tooling needs Go 1.24 or newer for \`go tool\`; found ${version:-unknown}.
  Install Go:  https://go.dev/dl/"
  fi
  [ -f "$MODFILE" ] || fail "$MODFILE is missing at the repo root; it pins $TOOL. Re-run setup-project-tooling to create it."
  GOWORK=off go tool -n -modfile="$MODFILE" "$TOOL"
}

package_dirs() { # PATHS... -> one package directory per line, first-seen order
  local p d seen=$'\n'
  for p in "$@"; do
    d="$(dirname -- "$p")"
    # lint-staged passes absolute paths, which are valid package patterns as they are. A relative
    # directory needs "./", or Go reads it as an import path.
    case "$d" in
      . | /*) ;;
      *) d="./$d" ;;
    esac
    case "$seen" in *$'\n'"$d"$'\n'*) continue ;; esac
    seen="$seen$d"$'\n'
    printf '%s\n' "$d"
  done
}

run_fmt() {
  local bin cmd diff=0
  case "${1:-}" in
    --check)
      diff=1
      shift
      ;;
    -*) fail "unknown option for fmt: $1 (expected --check)" ;;
  esac
  bin="$(resolve_bin)"
  cmd=("$bin" fmt)
  if [ "$diff" = 1 ]; then cmd+=(--diff); fi
  exec "${cmd[@]}" "$@"
}

run_lint() {
  local bin fix=() dirs=() d
  case "${1:-}" in
    --fix)
      fix=(--fix)
      shift
      ;;
    -*) fail "unknown option for lint: $1 (expected --fix)" ;;
  esac
  bin="$(resolve_bin)"
  if [ "$#" -eq 0 ]; then
    exec "$bin" run ${fix[@]+"${fix[@]}"} ./...
  fi
  while IFS= read -r d; do dirs+=("$d"); done < <(package_dirs "$@")
  exec "$bin" run --new-from-rev=HEAD ${fix[@]+"${fix[@]}"} "${dirs[@]}"
}

main() {
  if [ "$#" -eq 0 ]; then
    print_usage >&2
    fail "no tool given."
  fi
  local cmd="$1"
  shift
  case "$cmd" in
    -h | --help) print_usage ;;
    --tools) echo "$TOOL" ;;
    fmt) run_fmt "$@" ;;
    lint) run_lint "$@" ;;
    *)
      print_usage >&2
      fail "unknown tool '$cmd' (expected fmt or lint)"
      ;;
  esac
}

main "$@"
