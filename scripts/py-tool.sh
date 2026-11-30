#!/usr/bin/env bash
# py-tool.sh — run a pinned Python tool through uv.
#
# uv is the only runner: `uvx`, or `uv tool run` when only the uv binary is on PATH. Both give
# ephemeral, cached tools at an exact version. Without uv the script stops with the install command;
# there is no pip, pipx or virtualenv fallback.
#
# Each tool's version has ONE source. When uv.lock locks the tool (a uv project that lists it in a
# dependency group, for the .venv and the editor), the locked version wins, so the hooks and the
# .venv run the same version and Renovate's lockfile maintenance moves both at once. Otherwise the
# pins below apply. uv.lock is read from the current directory: the hooks, the package.json
# scripts and initialize.sh all run from the repo root. package.json and .lintstagedrc.json name
# the tool only, so neither source is ever repeated in a config file that could silently disagree.
#
# Usage: scripts/py-tool.sh <tool> [args...]     run the tool
#        scripts/py-tool.sh --tools              list the tools this script knows
#   <tool> is ruff, black or sqlfluff.

set -euo pipefail

RUFF_VERSION="0.15.22"
BLACK_VERSION="26.5.1"
SQLFLUFF_VERSION="4.2.2"

LOCK_FILE="uv.lock"

print_usage() {
  echo "Usage: $0 <tool> [args...]   run a pinned Python tool (ruff | black | sqlfluff)"
  echo "       $0 --tools            list the known tools"
}

fail() {
  echo "Error: $1" >&2
  exit 1
}

command_exists() {
  command -v "$1" > /dev/null 2>&1
}

locked_version() {
  # Print the version uv.lock locks for package $1, or nothing. uv writes one [[package]] table per
  # package with `name` before `version`, so the first version line after a matching name is it.
  # A tool locked only as a transitive dependency counts too: the .venv holds that version, so the
  # hooks follow it. verify-project-tooling.sh greps for this function's name to tell a lock-aware
  # py-tool.sh from an older one, so rename both together.
  [ -f "$LOCK_FILE" ] || return 0
  awk -v want="$1" '
    /^\[\[package\]\]/ { inpkg = 1; name = ""; next }
    /^\[/ { inpkg = 0 }
    inpkg && /^name = / { name = $3; gsub(/"/, "", name) }
    inpkg && /^version = / && name == want { v = $3; gsub(/"/, "", v); print v; exit }
  ' "$LOCK_FILE"
}

tool_version() {
  local pin locked
  case "$1" in
    ruff) pin="$RUFF_VERSION" ;;
    black) pin="$BLACK_VERSION" ;;
    sqlfluff) pin="$SQLFLUFF_VERSION" ;;
    *) fail "unknown tool '$1' (expected ruff, black or sqlfluff)" ;;
  esac
  locked="$(locked_version "$1")"
  echo "${locked:-$pin}"
}

run_tool() {
  local tool="$1"
  shift
  local version
  version="$(tool_version "$tool")"

  if command_exists uvx; then
    exec uvx "$tool@$version" "$@"
  elif command_exists uv; then
    exec uv tool run "$tool@$version" "$@"
  fi

  fail "cannot run '$tool': uv is not on PATH.
  Install uv:  curl -LsSf https://astral.sh/uv/install.sh | sh
  Other methods: https://docs.astral.sh/uv/getting-started/installation/"
}

main() {
  if [ "$#" -eq 0 ]; then
    print_usage >&2
    fail "no tool given."
  fi

  case "$1" in
    -h | --help)
      print_usage
      ;;
    --tools)
      echo "ruff black sqlfluff"
      ;;
    -*)
      print_usage >&2
      fail "unknown option: $1"
      ;;
    *)
      run_tool "$@"
      ;;
  esac
}

main "$@"
