#!/usr/bin/env bash
# x442-payload-version: setup-project-tooling 10
# husky.sh — git-hook dispatcher for a repo wired by setup-project-tooling.
#
# The marker line above is this skill's payload stamp. setup-project-tooling has no single
# payload directory — its assets scatter across scripts/, .husky/, and root configs — so the
# version rides in the one file that is unambiguously the skill's and always present. Keep it
# on line 2, byte-identical to scripts/payload.version, so a one-line read finds it. An ABSENT
# marker means a pre-versioning install, not a corrupt one.
#
# One script owns both halves of the hook lifecycle: `install` writes the .husky/ hook files
# and points core.hooksPath at them, and the per-hook sub-commands are what those files execute.
# Each hook is a single line that calls back into this script with git's own arguments, so
# hook logic lives here in reviewable shell instead of JSON-escaped fragments in package.json.
#
# COMMIT .husky/. The hook files are repo state, not user state: identical for everyone, and
# tracking them is what makes a git worktree work. core.hooksPath lives in .git/config and is
# shared by every worktree of a clone, so an untracked hooks directory leaves a worktree pointing
# at something it does not have — and git then runs NO hook at all, silently.
#
# HOW TO WIRE THE INSTALL. `prepare` is the npm lifecycle script this would normally use, but it
# also runs on install in CI, which can break a CI workflow that does not want git hooks. A repo
# with that problem should use a plain script it calls deliberately instead:
#   "prepare":    "scripts/husky.sh install"   # automatic, fires on every install
#   "install:dev": "<pm> install && scripts/husky.sh install"   # manual, CI-safe
# Pick one. With the manual form, a FRESH CLONE needs it run once; worktrees of that clone then
# inherit core.hooksPath and find the tracked hooks with no further action.
#
# Usage: scripts/husky.sh <command> [args...]
#   install      Point core.hooksPath at .husky/ and (re)generate the hook files
#   commit-msg   Hook body: lint the commit message  (git passes the message file as $1)
#   pre-commit   Hook body: run the staged-file checks (standalone rule, fixture mirrors, then lint-staged)
#   -h, --help   Show usage information

set -euo pipefail

# Hooks to generate. The generated file calls back as `$SELF <hook> "$@"`; git runs hooks
# from the repo root, so a repo-relative path resolves.
HOOKS="commit-msg pre-commit"
SELF="scripts/husky.sh"

print_usage() {
  echo "Usage: $0 <command> [args...]"
  echo "  install      Point core.hooksPath at .husky/ and (re)generate the hook files"
  echo "  commit-msg   Hook body: lint the commit message (git passes the message file as \$1)"
  echo "  pre-commit   Hook body: run the staged-file checks (standalone rule, fixture mirrors, then lint-staged)"
  echo "  -h, --help   Show usage information"
}

fail() {
  echo "Error: $1" >&2
  exit 1
}

command_exists() {
  command -v "$1" > /dev/null 2>&1
}

# section: node package manager (packageManager field, then lockfile)
detect_pm() {
  # The packageManager field (corepack's) names the manager outright, so it wins over lockfiles: a
  # repo that gitignores its lockfile has none, and a yarn 4 repo then fell through to npm.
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

pm_exec() {
  # Resolve a locally installed binary. `npx` cannot see local bins under Yarn PnP or a
  # strict pnpm store, so each manager gets its own exec form.
  case "$(detect_pm)" in
    pnpm) pnpm exec "$@" ;;
    yarn)
      # yarn 1 parses flags after the binary name as its own, so `commitlint --edit <file>`
      # reaches commitlint with no arguments and every commit fails. `--` stops that; yarn 2+
      # forwards them as-is and is left on its original form.
      case "$(yarn --version 2> /dev/null)" in
        1.*) yarn exec -- "$@" ;;
        *) yarn exec "$@" ;;
      esac
      ;;
    bun) bunx "$@" ;;
    *) npx --no -- "$@" ;;
  esac
}

has_script() {
  [ -f package.json ] || return 1
  command_exists node || fail "node is required to run hook steps but was not found on PATH."
  node -e 'const s=require("./package.json").scripts||{};process.exit(s[process.argv[1]]?0:1)' "$1" 2> /dev/null
}

run_step() {
  # Run a package.json script as a hook step, skipping it when the repo does not define it:
  # a Python or base-only repo has no `lint`, and a missing script must not block every
  # commit. Add a step by adding a `run_step` line to the hook function below.
  local script="$1"
  shift
  if ! has_script "$script"; then
    echo "husky: skipping '$script' (no such package.json script)"
    return 0
  fi
  echo "husky: $script"
  "$(detect_pm)" run "$script" -- "$@"
}

# section: install
hook_body() {
  # Single command, with git's hook arguments passed through.
  printf '#!/bin/sh\n\n%s %s "$@"\n' "$SELF" "$1"
}

adopt_default_hooks() {
  # A hook in git's own hooks directory stops running the moment core.hooksPath moves to .husky/.
  # setup-graph-hooks' post-commit landed there whenever that skill ran before this install, and
  # then went dark without a word. Its hook is moved across (it is written to run from either
  # place); any other hook is named, never touched. Nothing to do once a hooksPath is already set:
  # git was not reading its own directory before this install either.
  [ -z "$(git config core.hooksPath 2> /dev/null || true)" ] || return 0
  local dir hook name
  dir="$(git rev-parse --git-common-dir)/hooks"
  for hook in "$dir"/*; do
    [ -f "$hook" ] && [ -x "$hook" ] || continue
    name="$(basename "$hook")"
    case "$name" in *.sample) continue ;; esac
    if [ ! -e ".husky/$name" ] && grep -q 'graph-hooks-managed' "$hook" 2> /dev/null; then
      mv "$hook" ".husky/$name"
      echo "Moved $hook to .husky/$name so it keeps running"
    elif [ ! -e ".husky/$name" ]; then
      echo "WARNING: $hook will stop running now that core.hooksPath is .husky — move it to .husky/$name to keep it." >&2
    fi
  done
}

install_hooks() {
  [ -f package.json ] || fail "no package.json in $(pwd); run this from the repo root."

  # core.hooksPath points at .husky ITSELF, not husky's generated .husky/_ helper directory.
  #
  # The hooks this script writes are complete shell scripts that call back into it directly —
  # they never source husky's `_/husky.sh` — so the `_` layer only ever supplied the hooksPath
  # value. Owning that value here buys the thing husky cannot give us: `.husky/` can be TRACKED,
  # and a tracked hooks directory exists in every git worktree with no install step at all.
  #
  # That is not a nicety. core.hooksPath lives in .git/config and is shared by every worktree of
  # a clone, while `.husky/_` was generated and gitignored — so a linked worktree inherited a
  # hooksPath naming a directory it did not have, and git ran NO hook at all. Not commitlint, not
  # lint-staged, not verify-standalone.sh, and not setup-graph-hooks' post-commit refresh. It
  # failed silently, which is the worst way for a guardrail to fail.
  #
  # `husky` the package is deliberately no longer invoked: calling it would reset core.hooksPath
  # back to .husky/_ and undo this on the next install.
  git rev-parse --git-dir > /dev/null 2>&1 || fail "not a git repository; cannot set core.hooksPath."
  mkdir -p .husky
  adopt_default_hooks
  git config core.hooksPath .husky
  echo "Set core.hooksPath to .husky"

  local hook
  for hook in $HOOKS; do
    hook_body "$hook" > ".husky/$hook"
    chmod +x ".husky/$hook"
    echo "Wrote .husky/$hook"
  done
  [ -f "$SELF" ] && chmod +x "$SELF"

  # A gitignored .husky/ reintroduces the exact defect this layout exists to remove, so say so.
  # Probe a hook FILE with --no-index, not the directory: `.husky/*` ignores every hook while
  # leaving the directory itself unmatched, and without --no-index an already-tracked hook is
  # never reported as ignored even though the next hook added beside it would be.
  if git check-ignore -q --no-index .husky/commit-msg 2> /dev/null; then
    echo "WARNING: .gitignore hides the hooks in .husky/ — ignore only .husky/_, or worktrees will silently run no hooks." >&2
  fi
  echo "Git hooks installed in .husky/. Commit them."
}

# section: hook bodies
run_commit_msg() {
  [ "$#" -ge 1 ] || fail "commit-msg expects the commit message file (git passes it as \$1)."
  pm_exec commitlint --edit "$1"
}

run_pre_commit() {
  # The standalone rule is a hard gate, not a lint: a foreign-project reference that reaches
  # main is a path that breaks on every other machine. Staged files only, so the hook stays fast.
  if [ -x scripts/verify-standalone.sh ]; then
    echo "husky: verify-standalone"
    scripts/verify-standalone.sh --staged
  fi
  # Shipped tooling may only `rm -f` a named file it created; never a recursive delete (ADR 0028).
  if [ -x scripts/verify-no-rm.sh ]; then
    echo "husky: verify-no-rm"
    scripts/verify-no-rm.sh --staged
  fi
  # A payload edit must move that skill's payload.version. Nothing else catches this: the fixture
  # check below compares fixtures against the payload, and no fixture carries the CLI, so a
  # CLI-only edit drifts nothing and passes every other gate. Staged set, because the bump has to
  # be staged with the change that needs it — the same discipline the fixture check already forces.
  if [ -x scripts/verify-payload-version.sh ]; then
    echo "husky: verify-payload-version --staged"
    scripts/verify-payload-version.sh --staged \
      || fail "a payload changed without its payload.version bump (see above)."
  fi
  # Harness fixture boards mirror setup-handoff's payload. Three payload bumps in a row shipped
  # without the mirrors, and the graders were the first thing to notice. Whole tree, not staged
  # files: a bump to payload.version is what makes every fixture stale, and the fixtures are not
  # what is staged. Quiet on pass; the full drift list only when it refuses.
  if [ -x scripts/sync-fixture-boards.sh ]; then
    echo "husky: sync-fixture-boards --check"
    local drift
    if ! drift="$(bash scripts/sync-fixture-boards.sh --check 2>&1)"; then
      printf '%s\n' "$drift"
      fail "fixture boards have drifted from the payload — run: bash scripts/sync-fixture-boards.sh"
    fi
    printf '%s\n' "$drift" | tail -1
  fi
  run_step lint-staged --concurrent false
}

# section: execution
main() {
  if [ "$#" -eq 0 ]; then
    print_usage >&2
    fail "no command given."
  fi
  local command="$1"
  shift
  case "$command" in
    install)
      install_hooks
      ;;
    commit-msg)
      run_commit_msg "$@"
      ;;
    pre-commit)
      run_pre_commit "$@"
      ;;
    -h | --help)
      print_usage
      ;;
    *)
      print_usage >&2
      fail "Unknown command: $command"
      ;;
  esac
}

main "$@"
