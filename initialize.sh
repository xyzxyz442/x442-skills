#!/usr/bin/env bash
# initialize.sh — workspace bootstrap for a repo wired by setup-project-tooling.
# Installs missing dependencies and repairs Husky hooks so a freshly cloned or freshly
# opened workspace is ready to commit. Idempotent: it only acts on what is missing or broken.
#
# Package-manager aware (npm/pnpm/yarn/bun, from package.json's packageManager field, else the
# lockfile). Python tooling runs through scripts/py-tool.sh, which uses uv only (uvx, else uv tool
# run): with uv present this pre-fetches the tools, and without uv it stops with the install
# command. A uv project (pyproject.toml + uv.lock) also gets its own environment built with
# `uv sync`, separately from the lint tools. Rust tooling runs through scripts/rs-tool.sh: rustup
# installs the toolchain rust-toolchain.toml names. Go tooling runs through scripts/go-tool.sh: the
# module is downloaded and golangci-lint is built once. Hooks are repaired by re-running the
# package.json hook-install command (`install:dev` by default), which delegates to scripts/husky.sh
# and regenerates the gitignored .husky/ hooks.
#
# Usage: ./initialize.sh [full|folder-open] [-f|--force]
#   full         Full bootstrap (default): deps + hooks (+ Python tools and uv env when applicable)
#   folder-open  Repair only what is missing/broken (used by the VS Code folderOpen task)
#   -f, --force  Proceed without prompting
#   -h, --help   Show usage information

set -euo pipefail

MODE="full"
MODE_SET=false
FORCE_MODE=false # reserved: proceed without prompting

NODE_MODULES_DIR="node_modules"
VENV_DIR=".venv"
HUSKY_SCRIPT="scripts/husky.sh"
PY_TOOL="scripts/py-tool.sh"
RS_TOOL="scripts/rs-tool.sh"
GO_TOOL="scripts/go-tool.sh"

print_usage() {
  echo "Usage: $0 [full|folder-open] [-f|--force]"
  echo "  full         Full bootstrap (default): deps + hooks (+ Python tools and uv env when applicable)"
  echo "  folder-open  Repair only what is missing/broken (VS Code folderOpen task)"
  echo "  -f, --force  Proceed without prompting"
  echo "  -h, --help   Show usage information"
}

fail() {
  echo "Error: $1" >&2
  exit 1
}

command_exists() {
  command -v "$1" > /dev/null 2>&1
}

parse_args() {
  while [ "$#" -gt 0 ]; do
    case "$1" in
      full | folder-open)
        if [ "$MODE_SET" = true ]; then
          print_usage >&2
          fail "Mode already provided: $MODE"
        fi
        MODE="$1"
        MODE_SET=true
        shift
        ;;
      -f | --force)
        FORCE_MODE=true
        shift
        ;;
      -h | --help)
        print_usage
        exit 0
        ;;
      *)
        print_usage >&2
        fail "Unknown option: $1"
        ;;
    esac
  done
}

# section: node package manager (packageManager field, then lockfile)
detect_pm() {
  # The packageManager field (corepack's) names the manager outright, so it wins over lockfiles: a
  # repo that gitignores its lockfile has none, and a yarn 4 repo then fell through to npm, whose
  # install wrote a package-lock.json beside it.
  local declared=""
  [ -f package.json ] && declared="$(sed -n 's/.*"packageManager"[[:space:]]*:[[:space:]]*"\([a-z]*\)@.*/\1/p' package.json | head -1)"
  case "$declared" in
    npm | pnpm | yarn | bun)
      echo "$declared"
      return 0
      ;;
  esac
  if [ -f pnpm-lock.yaml ]; then
    echo "pnpm"
  elif [ -f yarn.lock ]; then
    echo "yarn"
  elif [ -f bun.lockb ]; then
    echo "bun"
  else
    echo "npm"
  fi
}

ensure_pm_launcher() {
  local pm="$1"
  if command_exists "$pm"; then
    echo "Using $pm from PATH"
    return 0
  fi
  # yarn/pnpm can be provisioned by corepack; npm ships with Node; bun must be installed.
  case "$pm" in
    yarn | pnpm)
      if command_exists corepack; then
        echo "Enabling corepack to provide $pm"
        corepack enable "$pm"
        return 0
      fi
      fail "$pm or corepack is required. Install Node.js and retry."
      ;;
    *)
      fail "$pm is required but was not found on PATH."
      ;;
  esac
}

pm_install() {
  echo "Installing Node dependencies with $1..."
  "$1" install
}

detect_hook_install_cmd() {
  # The skill installs hooks under `install:dev`, deliberately not `prepare` — that npm
  # lifecycle script fires on every plain install (CI and Docker builds included) and is
  # frequently owned by a DevOps pipeline. Prefer install:dev, fall back to prepare for repos
  # wired by an earlier version, then to whichever script invokes husky.
  if command_exists node && [ -f package.json ]; then
    node -e '
      const s = require("./package.json").scripts || {};
      for (const name of ["install:dev", "prepare"]) {
        if (s[name]) { console.log(name); process.exit(0); }
      }
      const found = Object.keys(s).find((k) => /husky/.test(s[k]));
      if (!found) process.exit(1);
      console.log(found);
    ' 2> /dev/null && return 0
  fi
  echo "install:dev"
}

pm_prepare() {
  # The skill gitignores .husky/ and regenerates hooks from a single package.json command
  # that delegates to scripts/husky.sh, so repairing hooks == re-running that command.
  local cmd
  cmd="$(detect_hook_install_cmd)"
  # The command invokes the dispatcher directly, so it has to be executable first.
  if [ -f "$HUSKY_SCRIPT" ] && [ ! -x "$HUSKY_SCRIPT" ]; then
    echo "Restoring the executable bit on $HUSKY_SCRIPT"
    chmod +x "$HUSKY_SCRIPT"
  fi
  echo "Regenerating Husky hooks ($1 run $cmd)..."
  "$1" run "$cmd"
}

has_broken_dev_hooks() {
  local hook_path
  # The generated hooks are one-line wrappers around the dispatcher, so a dispatcher that is
  # present but not executable is just as broken as a missing hook.
  if [ -f "$HUSKY_SCRIPT" ] && [ ! -x "$HUSKY_SCRIPT" ]; then
    return 0
  fi
  for hook_path in .husky/commit-msg .husky/pre-commit; do
    if [ ! -f "$hook_path" ] || [ ! -x "$hook_path" ]; then
      return 0
    fi
  done
  return 1
}

# section: python (uvx — no project .venv)
# The .venv excludes below are literal: this script no longer creates one, but a repo may keep
# its own for application dependencies and neither scan should descend into it.
is_python_project() {
  [ -f pyproject.toml ] && return 0
  find . -name '*.py' -not -path './node_modules/*' -not -path './.venv/*' -print -quit 2> /dev/null | grep -q .
}

has_sql() {
  find . -name '*.sql' -not -path './node_modules/*' -not -path './.venv/*' -print -quit 2> /dev/null | grep -q .
}

python_module_wired() {
  # Python FILES are not the same as Python TOOLING. A base-only repo (test graders, a one-off
  # script) has .py content and no toolchain, and must not be dragged through a bootstrap it never
  # wired — that path would otherwise hard-fail on a missing py-tool.sh and take
  # the whole folder-open task down with it. scripts/py-tool.sh is the marker that the Python
  # module was actually applied.
  [ -f "$PY_TOOL" ]
}

python_tools() {
  # ruff + black are always needed; sqlfluff only when the repo has SQL (python-stream flavor).
  local tools="ruff black"
  if has_sql; then
    tools="$tools sqlfluff"
  fi
  echo "$tools"
}

has_py_runner() {
  # scripts/py-tool.sh runs tools through uvx, or `uv tool run` when only the uv binary is on PATH.
  command_exists uvx || command_exists uv
}

py_tools_ready() {
  # With uv present the tools resolve on demand, so nothing has to be on disk before a commit.
  has_py_runner
}

bootstrap_python() {
  local tool

  [ -f "$PY_TOOL" ] || fail "$PY_TOOL is missing; re-run setup-project-tooling to install it."
  # The lint-staged commands invoke it directly, so it has to be executable.
  if [ ! -x "$PY_TOOL" ]; then
    echo "Restoring the executable bit on $PY_TOOL"
    chmod +x "$PY_TOOL"
  fi

  if has_py_runner; then
    # Pre-fetch through the same resolver the hooks use, so the first commit does not pay a
    # download inside a git hook. Versions come from py-tool.sh, never from this file.
    echo "Pre-fetching Python tools via $PY_TOOL..."
    for tool in $(python_tools); do
      echo "  $tool"
      "$PY_TOOL" "$tool" --version > /dev/null
    done
    return 0
  fi

  # No uv: stop with the install command. There is no pip or virtualenv fallback, because a
  # hand-built venv would run a version nothing pins and need an interpreter uv would fetch itself.
  fail "this repo's Python tooling runs through uv, and uv is not on PATH.
  Install uv:  curl -LsSf https://astral.sh/uv/install.sh | sh
  Other methods: https://docs.astral.sh/uv/getting-started/installation/
  Then re-run this script."
}

# section: python project environment (uv)
# The lint tools above are the skill's; the project's own dependencies are the repo's. A uv project
# declares them in uv.lock, and without this nothing built the .venv that pytest and the app's
# imports need — users had to know to run `uv sync` by hand. Keyed on uv.lock, not pyproject.toml
# alone, which may equally be poetry, hatch or pip.
is_uv_project() {
  [ -f pyproject.toml ] && [ -f uv.lock ]
}

sync_python_env() {
  if ! command_exists uv; then
    echo "uv.lock present but uv is not on PATH; skipping the project environment."
    echo "  Install uv, then run: uv sync   (https://docs.astral.sh/uv/getting-started/installation/)"
    return 0
  fi
  echo "Syncing the project environment with uv sync..."
  uv sync
}

# section: rust (rustup, rust-toolchain.toml)
# rustfmt and clippy are components of the toolchain rust-toolchain.toml names, so installing that
# toolchain is the whole bootstrap. As with Python, the marker is the resolver, not the language:
# a repo with Cargo.toml but no scripts/rs-tool.sh has the common base only.
is_rust_project() {
  [ -f Cargo.toml ]
}

rust_module_wired() {
  [ -f "$RS_TOOL" ]
}

rust_tools_ready() {
  command_exists rustup && rustup which rustfmt > /dev/null 2>&1 && rustup which cargo-clippy > /dev/null 2>&1
}

bootstrap_rust() {
  if [ ! -x "$RS_TOOL" ]; then
    echo "Restoring the executable bit on $RS_TOOL"
    chmod +x "$RS_TOOL"
  fi
  command_exists rustup || fail "this repo's Rust tooling runs through rustup, and rustup is not on PATH.
  Install rustup:  curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh
  Then re-run this script."
  # With no argument, rustup installs the active toolchain: the one rust-toolchain.toml names,
  # with its components.
  echo "Installing the Rust toolchain rust-toolchain.toml names..."
  rustup toolchain install
}

# section: go (go tool, golangci-lint.mod)
# golangci-lint is pinned in golangci-lint.mod and built by `go tool` on first use. Building it here
# means the first commit does not pay that build inside a git hook. GOWORK=off covers this call
# only, because a go.work file rejects -modfile.
is_go_project() {
  [ -f go.mod ]
}

go_module_wired() {
  [ -f "$GO_TOOL" ]
}

go_tools_ready() {
  command_exists go && GOWORK=off go tool -n -modfile=golangci-lint.mod golangci-lint > /dev/null 2>&1
}

bootstrap_go() {
  if [ ! -x "$GO_TOOL" ]; then
    echo "Restoring the executable bit on $GO_TOOL"
    chmod +x "$GO_TOOL"
  fi
  command_exists go || fail "this repo's Go tooling needs Go 1.24 or newer, and go is not on PATH.
  Install Go:  https://go.dev/dl/
  Then re-run this script."
  echo "Downloading Go modules..."
  go mod download
  echo "Building golangci-lint from golangci-lint.mod (once, then cached)..."
  GOWORK=off go tool -n -modfile=golangci-lint.mod golangci-lint > /dev/null
}

# section: execution
run_full_bootstrap() {
  if [ -f package.json ]; then
    local pm
    pm="$(detect_pm)"
    ensure_pm_launcher "$pm"
    pm_install "$pm"
    pm_prepare "$pm"
  fi

  if is_python_project; then
    if python_module_wired; then
      bootstrap_python
    else
      echo "Python files present but $PY_TOOL is absent; this repo has the common base only. Skipping Python bootstrap."
    fi
  fi
  if is_uv_project; then
    sync_python_env
  fi
  if is_rust_project; then
    if rust_module_wired; then
      bootstrap_rust
    else
      echo "Cargo.toml present but $RS_TOOL is absent; this repo has the common base only. Skipping Rust bootstrap."
    fi
  fi
  if is_go_project; then
    if go_module_wired; then
      bootstrap_go
    else
      echo "go.mod present but $GO_TOOL is absent; this repo has the common base only. Skipping Go bootstrap."
    fi
  fi

  echo "Project bootstrap completed successfully."
}

run_folder_open_bootstrap() {
  local acted=false

  if [ -f package.json ]; then
    local pm need_install=false need_hooks=false
    pm="$(detect_pm)"

    if [ ! -d "$NODE_MODULES_DIR" ]; then
      echo "$NODE_MODULES_DIR is missing; will install dependencies"
      need_install=true
    fi
    if has_broken_dev_hooks; then
      echo "Husky hooks are missing or not executable; will repair"
      need_hooks=true
    fi

    if [ "$need_install" = true ] || [ "$need_hooks" = true ]; then
      ensure_pm_launcher "$pm"
    fi
    if [ "$need_install" = true ]; then
      # `install:dev` is deliberately not an npm lifecycle script, so a plain install does
      # NOT regenerate the hooks — they still have to be installed explicitly below.
      pm_install "$pm"
      need_hooks=true
      acted=true
    fi
    if [ "$need_hooks" = true ]; then
      pm_prepare "$pm"
      acted=true
    fi
  fi

  if is_python_project && python_module_wired && ! py_tools_ready; then
    echo "Python tooling is not runnable yet; bootstrapping"
    bootstrap_python
    acted=true
  fi
  if is_uv_project && [ ! -d "$VENV_DIR" ]; then
    echo "$VENV_DIR is missing; will sync the uv project environment"
    sync_python_env
    # Without uv nothing was built, and saying "completed" would be false.
    if command_exists uv; then acted=true; fi
  fi
  if is_rust_project && rust_module_wired && ! rust_tools_ready; then
    echo "Rust toolchain is not installed yet; bootstrapping"
    bootstrap_rust
    acted=true
  fi
  if is_go_project && go_module_wired && ! go_tools_ready; then
    echo "golangci-lint is not built yet; bootstrapping"
    bootstrap_go
    acted=true
  fi

  if [ "$acted" = true ]; then
    echo "Folder-open bootstrap completed successfully."
  else
    echo "Project bootstrap is already healthy. No issues detected."
  fi
}

# code-review-graph / graphify setup is owned by the setup-graph-hooks skill, not this script.

parse_args "$@"

case "$MODE" in
  full)
    run_full_bootstrap
    ;;
  folder-open)
    run_folder_open_bootstrap
    ;;
esac
