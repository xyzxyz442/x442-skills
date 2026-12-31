#!/usr/bin/env bash
# The steps of every CI job, in one place.
#
# Each workflow under .github/workflows/ prepares its runner and then calls one job here, so a
# local run and a GitHub run execute the same steps and cannot drift. GitHub runs them only on
# main, after a merge. Branch work is verified locally before the merge:
#
#   scripts/ci.sh all             # every job on this host (on macOS, /bin/bash is 3.2)
#   scripts/ci.sh --linux         # the ubuntu jobs in containers through act (bash 5.x)
#   scripts/ci.sh cli fixtures    # named jobs only
#   scripts/ci.sh --list          # the job names
#   CI_TRAPS=off scripts/ci.sh cli                    # a red job without the traps, to find the cause
#   scripts/ci.sh --linux -j cli --env CI_TRAPS=off   # the same in a container
#
# Each step runs with traps in its environment: a board, a git hooks folder and an `agy` that no
# suite may touch, and an empty HOME. A step that touches one fails.
#
# Read-only on the repository. Runs every named job, reports each, and exits non-zero if any
# failed.

set -uo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
JOBS="standalone no-rm python-isolated check-skill fixtures installer cli harness"

# Every board the selftests create points at an unreachable remote. A cached credential helper
# could turn a push that must fail into a prompt that hangs.
export GIT_TERMINAL_PROMPT=0

# A shell that names a handoff board (HANDOFF_BOARD_PATH and its siblings) would send the test
# documents of the suites and the graders to that board, and push them.
for name in $(compgen -v HANDOFF_); do unset "$name"; done

# A suite or a grader must build every setting that it uses. When it takes one from the shell of its
# caller, it can write to a real board or into the hooks folder of another run. So each step starts
# with settings that point at traps, and a step that touches one fails:
#
#   HANDOFF_BOARD_PATH  a scratch board that works, so a leaked write lands there
#   GIT_CONFIG_COUNT    one entry, core.hooksPath, that names a scratch folder
#   PATH                a stub `agy` stands first and records each call
#   HOME                a new empty folder for each step. A write there is not a leak
#
# A suite that needs one of these settings must clear it or set its own.
TRAPS="" # the folder of the traps; empty when they are off
TRAPS_BOARD="harness/run-handoff-workspace/fixtures/board-wired/.agents/handoff"

set_traps() {
  TRAPS="$(mktemp -d)" || return 1
  mkdir "$TRAPS/hooks" "$TRAPS/bin" || return 1
  cp -R "$ROOT/$TRAPS_BOARD" "$TRAPS/board" || return 1
  printf '#!/bin/sh\necho "agy $*" >> "%s/calls"\nexit 1\n' "$TRAPS" > "$TRAPS/bin/agy"
  chmod +x "$TRAPS/bin/agy" || return 1
  # The clock of a file system has ticks. Without the wait, a first write can carry the same time.
  sleep 0.1
  touch "$TRAPS/set"
}

# With an empty HOME, uv would download its cache and its Python again. Name the real folders.
keep_uv() {
  command -v uv > /dev/null 2>&1 || return 0
  UV_CACHE_DIR="$(uv cache dir)" UV_PYTHON_INSTALL_DIR="$(uv python dir)" UV_TOOL_DIR="$(uv tool dir)"
  export UV_CACHE_DIR UV_PYTHON_INSTALL_DIR UV_TOOL_DIR
}

# A folder is newer than the mark when a file in it was added or removed, so a write that the suite
# cleaned up again shows too.
check_traps() { # label
  local name found bad=0
  for name in board hooks; do
    found="$(find "$TRAPS/$name" -newer "$TRAPS/set")"
    [ -n "$found" ] || continue
    echo "TRAP $1 changed the $name folder of its environment:"
    echo "$found"
    bad=1
  done
  if [ -e "$TRAPS/calls" ]; then
    sed "s|^|TRAP $1 called |" "$TRAPS/calls"
    bad=1
  fi
  [ "$bad" -eq 0 ] && return 0
  set_traps # new traps, so that the next step does not get the blame
  return 1
}

step() { # label dir command...
  local label="$1" dir="$2" rc=0
  shift 2
  echo "--- $label"
  if [ -z "$TRAPS" ]; then
    (cd "$ROOT/$dir" && "$@")
    return
  fi
  (
    cd "$ROOT/$dir" || exit 1
    HOME="$(mktemp -d "$TRAPS/home.XXXXXX")" || exit 1
    # These name folders in the real HOME.
    unset XDG_CONFIG_HOME XDG_DATA_HOME XDG_STATE_HOME XDG_CACHE_HOME
    export HOME PATH="$TRAPS/bin:$PATH" HANDOFF_BOARD_PATH="$TRAPS/board"
    export GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=core.hooksPath GIT_CONFIG_VALUE_0="$TRAPS/hooks"
    "$@"
  ) || rc=$?
  check_traps "$label" || rc=1
  return $rc
}

job_standalone() {
  step "verify-standalone.selftest" . bash scripts/verify-standalone.selftest.sh || return 1
  step "verify-standalone" . bash scripts/verify-standalone.sh || return 1
  step "verify-standalone --messages" . bash scripts/verify-standalone.sh --messages
}

job_no_rm() { step "verify-no-rm" . bash scripts/verify-no-rm.sh; }

job_python_isolated() { step "verify-python-isolated" . bash scripts/verify-python-isolated.sh; }

job_check_skill() { step "check-skill --all" . python3 -I skills/engineering/check-skill/scripts/check-skill.py --all; }

# The payload-version half compares a range. CI_BASE names its base: the workflow passes the
# commit before the push; locally it defaults to the merge-base with origin/main, which is the
# branch's own commits (or, on main, the commits not yet pushed). That merge-base is the default
# base. A CI_BASE that names no commit in this clone gets the default base instead.
job_fixtures() {
  step "fixture boards match the payload" . bash scripts/sync-fixture-boards.sh --check || return 1
  step "governance install matches the payload" . bash scripts/sync-governance.sh --check || return 1
  local base="${CI_BASE:-}"
  case "$base" in *[!0]*) ;; *) base="" ;; esac # empty, or the all-zero sha of a new ref
  # A force-push leaves the commit before the push out of the fetched history.
  if [ -n "$base" ] && ! git -C "$ROOT" cat-file -e "$base^{commit}" 2> /dev/null; then
    echo "--- CI_BASE ${base:0:12} is not in this clone (force-push?) — using the default base"
    base=""
  fi
  [ -n "$base" ] || base="$(git -C "$ROOT" merge-base HEAD origin/main 2> /dev/null || true)"
  if [ -z "$base" ] || [ "$base" = "$(git -C "$ROOT" rev-parse HEAD)" ]; then
    echo "--- payload edits carry their version bump: no range to compare — skipped"
    return 0
  fi
  step "payload edits carry their version bump (against ${base:0:12})" . \
    bash scripts/verify-payload-version.sh --against "$base"
}

# /bin/bash on purpose: it is 3.2 on macOS and 5.x on Linux, and both must pass.
job_installer() {
  local rc=0
  step "setup-handoff.selftest.sh" skills/engineering/setup-handoff/scripts /bin/bash setup-handoff.selftest.sh || rc=1
  step "py-tool.selftest.sh" skills/engineering/setup-project-tooling/scripts /bin/bash py-tool.selftest.sh || rc=1
  step "rs-tool.selftest.sh" skills/engineering/setup-project-tooling/scripts /bin/bash rs-tool.selftest.sh || rc=1
  step "go-tool.selftest.sh" skills/engineering/setup-project-tooling/scripts /bin/bash go-tool.selftest.sh || rc=1
  step "husky.selftest.sh" skills/engineering/setup-project-tooling/scripts /bin/bash husky.selftest.sh || rc=1
  step "test_vault_tooling.py" skills/engineering/setup-project-tooling/scripts python3 -I test_vault_tooling.py || rc=1
  step "setup-embeddings.selftest.sh" skills/engineering/setup-graph-hooks/scripts /bin/bash setup-embeddings.selftest.sh || rc=1
  step "verify-graph-hooks.selftest.sh" skills/engineering/setup-graph-hooks/scripts /bin/bash verify-graph-hooks.selftest.sh || rc=1
  step "check-skill.selftest.sh" skills/engineering/check-skill/scripts /bin/bash check-skill.selftest.sh || rc=1
  step "retro-evidence.selftest.sh" skills/sdlc/retro/scripts /bin/bash retro-evidence.selftest.sh || rc=1
  step "install-governance.selftest.sh" skills/engineering/initial-project/scripts /bin/bash install-governance.selftest.sh || rc=1
  step "ci.selftest.sh" . /bin/bash scripts/ci.selftest.sh || rc=1
  step "render.py --selftest" skills/engineering/setup-graph-hooks/scripts/config python3 -I render.py --selftest || rc=1
  step "merge.py --selftest" skills/engineering/setup-graph-hooks/scripts/config python3 -I merge.py --selftest || rc=1
  step "emit.py --selftest" skills/engineering/setup-graph-hooks/scripts/graph-hooks/core python3 -I emit.py --selftest || rc=1
  step "extract.py --selftest" skills/engineering/setup-graph-hooks/scripts/graph-hooks/core python3 -I extract.py --selftest || rc=1
  step "test_hook.py" skills/engineering/setup-graph-hooks/scripts python3 -I test_hook.py || rc=1
  step "merge-hooks.py --selftest" skills/engineering/setup-handoff/scripts python3 -I merge-hooks.py --selftest || rc=1
  step "merge-consent-hook.py --selftest" skills/engineering/setup-delegate-agent/scripts python3 -I merge-consent-hook.py --selftest || rc=1
  step "splice.py --selftest (delegate)" skills/engineering/setup-delegate-agent/scripts/manifest python3 -I splice.py --selftest || rc=1
  step "resolve.py --selftest" skills/engineering/setup-delegate-agent/scripts/manifest python3 -I resolve.py --selftest || rc=1
  step "test_routing.py" skills/engineering/setup-skill-routing/scripts python3 -I test_routing.py || rc=1
  step "test_owned.py" skills/engineering/setup-skill-routing/scripts python3 -I test_owned.py || rc=1
  step "test_cli.py" skills/engineering/setup-skill-routing/scripts python3 -I test_cli.py || rc=1
  step "test_pointer.py" skills/engineering/setup-skill-routing/scripts python3 -I test_pointer.py || rc=1
  step "test_copilot.py" skills/engineering/setup-skill-routing/scripts python3 -I test_copilot.py || rc=1
  step "audit-skills test_fingerprint.py" skills/engineering/audit-skills/scripts python3 -I test_fingerprint.py || rc=1
  step "audit-skills test_inventory.py" skills/engineering/audit-skills/scripts python3 -I test_inventory.py || rc=1
  step "audit-skills test_use.py" skills/engineering/audit-skills/scripts python3 -I test_use.py || rc=1
  step "audit-skills test_security.py" skills/engineering/audit-skills/scripts python3 -I test_security.py || rc=1
  step "audit-skills test_quality.py" skills/engineering/audit-skills/scripts python3 -I test_quality.py || rc=1
  step "audit-skills test_store.py" skills/engineering/audit-skills/scripts python3 -I test_store.py || rc=1
  step "audit-skills test_upstream.py" skills/engineering/audit-skills/scripts python3 -I test_upstream.py || rc=1
  step "audit-skills test_sources.py" skills/engineering/audit-skills/scripts python3 -I test_sources.py || rc=1
  step "audit-skills test_seen.py" skills/engineering/audit-skills/scripts python3 -I test_seen.py || rc=1
  step "audit-skills test_compare.py" skills/engineering/audit-skills/scripts python3 -I test_compare.py || rc=1
  step "audit-skills test_gate.py" skills/engineering/audit-skills/scripts python3 -I test_gate.py || rc=1
  step "audit-skills test_dependencies.py" skills/engineering/audit-skills/scripts python3 -I test_dependencies.py || rc=1
  step "audit-skills test_cli.py" skills/engineering/audit-skills/scripts python3 -I test_cli.py || rc=1
  step "run-afk test_afkconfig.py" skills/sdlc/run-afk/scripts python3 -I test_afkconfig.py || rc=1
  step "run-afk test_usage.py" skills/sdlc/run-afk/scripts python3 -I test_usage.py || rc=1
  step "run-afk test_guard.py" skills/sdlc/run-afk/scripts python3 -I test_guard.py || rc=1
  step "run-afk test_session.py" skills/sdlc/run-afk/scripts python3 -I test_session.py || rc=1
  step "run-afk test_board.py" skills/sdlc/run-afk/scripts python3 -I test_board.py || rc=1
  step "run-afk test_report.py" skills/sdlc/run-afk/scripts python3 -I test_report.py || rc=1
  step "run-afk test_review.py" skills/sdlc/run-afk/scripts python3 -I test_review.py || rc=1
  step "run-afk test_chain.py" skills/sdlc/run-afk/scripts python3 -I test_chain.py || rc=1
  step "run-afk test_retro.py" skills/sdlc/run-afk/scripts python3 -I test_retro.py || rc=1
  step "run-afk test_run_afk.py" skills/sdlc/run-afk/scripts python3 -I test_run_afk.py || rc=1
  step "ground test_kmap.py" skills/sdlc/ground/scripts python3 -I test_kmap.py || rc=1
  step "ground test_pages.py" skills/sdlc/ground/scripts python3 -I test_pages.py || rc=1
  step "ground test_draft.py" skills/sdlc/ground/scripts python3 -I test_draft.py || rc=1
  step "ground test_cli.py" skills/sdlc/ground/scripts python3 -I test_cli.py || rc=1
  step "research test_research.py" skills/productivity/research/scripts python3 -I test_research.py || rc=1
  return $rc
}

job_cli() {
  local rc=0
  step "handoff.selftest.sh" skills/engineering/setup-handoff/scripts/payload /bin/bash handoff.selftest.sh || rc=1
  step "trackers.selftest.sh" skills/engineering/setup-handoff/scripts/payload /bin/bash trackers.selftest.sh || rc=1
  return $rc
}

# Every scripted harness eval, graded on a scratch copy of its fixture. Python runs through uv
# only; the graders use the standard library, so no project file or lock is needed. The graph
# graders need code-review-graph and graphify on PATH (the workflow installs them).
job_harness() {
  step "grade_common.py --selftest" . uv run --no-project --python 3.12 skills/engineering/check-skill/scripts/harness/grade_common.py --selftest || return 1
  step "test_run_evals.py" . python3 -I skills/engineering/check-skill/scripts/harness/test_run_evals.py || return 1
  step "test_ab_eval.py" . python3 -I skills/engineering/check-skill/scripts/harness/test_ab_eval.py || return 1
  step "run-evals.py" . uv run --no-project --python 3.12 skills/engineering/check-skill/scripts/harness/run-evals.py
}

# act names a job container from the workflow and job names only, and force-removes a container
# with that name before it starts its own. Two worktrees that run the same job on one Docker daemon
# therefore kill each other's container, and the first run ends with a bare exit 137. All worktrees
# of a clone share the git common dir, so one lock there makes a second run wait for the first.
LINUX_LOCK=""

linux_lock_alive() { # pid -> true when that process is still a ci.sh run
  local cmd
  cmd="$(ps -p "$1" -o command= 2> /dev/null || true)"
  case "$cmd" in *ci.sh*) return 0 ;; *) return 1 ;; esac
}

take_linux_lock() { # lock-dir
  local lock="$1" holder said=""
  until mkdir "$lock" 2> /dev/null; do
    holder="$(cat "$lock/pid" 2> /dev/null || true)"
    # A run killed with SIGKILL skips its exit trap and leaves its lock behind. Take it over by
    # renaming a new pid file onto the old one; when two runs race for it, the last rename wins.
    if [ -n "$holder" ] && ! linux_lock_alive "$holder"; then
      echo "$$" > "$lock/pid.$$" && mv -f "$lock/pid.$$" "$lock/pid"
      sleep 1
      if [ "$(cat "$lock/pid" 2> /dev/null)" = "$$" ]; then
        echo "--- took over the ci:linux lock of process $holder, which is no longer running"
        break
      fi
      continue
    fi
    if [ -z "$said" ]; then
      echo "--- another ci:linux run (process ${holder:-starting}) holds $lock — waiting for it to end"
      said=1
    fi
    sleep 5
  done
  echo "$$" > "$lock/pid"
  LINUX_LOCK="$lock"
  trap drop_linux_lock EXIT
}

drop_linux_lock() {
  [ -n "$LINUX_LOCK" ] || return 0
  rm -f "$LINUX_LOCK/pid"
  rmdir "$LINUX_LOCK" 2> /dev/null
  LINUX_LOCK=""
}

# act runs each workflow's ubuntu jobs in a container, from this working tree. The macOS matrix
# legs have no container image, so they are filtered out; `scripts/ci.sh all` on a Mac covers them.
run_linux() {
  command -v act > /dev/null 2>&1 || {
    echo "act is not installed — https://nektosact.com" >&2
    return 1
  }
  docker info > /dev/null 2>&1 || {
    echo "the Docker daemon is not running — start it, then re-run" >&2
    return 1
  }
  cd "$ROOT" || return 1
  # --init: act keeps its container alive with `tail -f /dev/null` as PID 1, which never reaps an
  # orphaned process. The handoff CLI suite leaves many short-lived ones behind, so without an init
  # the zombies fill the process table, every fork fails, and the job stalls until Docker gives up.
  # A GitHub runner has a real init, so this is a container-only fix.
  local opts="--init"
  # act copies the working tree into the container. In a git worktree, .git is a file naming a
  # directory in the main clone, outside the copy, so mount that directory read-only at the same
  # path. A plain clone carries its .git inside the copy and needs nothing.
  local common
  common="$(cd "$(git rev-parse --git-common-dir)" && pwd)"
  case "$common" in
    "$ROOT"/*) ;;
    *) opts="$opts -v $common:$common:ro" ;;
  esac
  take_linux_lock "$common/ci-linux.lock"
  # One job at a time: the CLI suite and the harness graders together can exhaust a small Docker VM.
  act workflow_dispatch --matrix os:ubuntu-latest --concurrent-jobs 1 \
    -P ubuntu-latest=catthehacker/ubuntu:act-latest --container-options "$opts" "$@"
}

case "${1:-}" in
  "" | -h | --help)
    sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'
    exit 0
    ;;
  --list)
    echo "$JOBS"
    exit 0
    ;;
  --linux)
    shift
    run_linux "$@"
    exit
    ;;
  all) set -- $JOBS ;;
esac

case "${CI_TRAPS:-on}" in
  on)
    keep_uv
    set_traps || {
      echo "cannot set the traps" >&2
      exit 1
    }
    ;;
  off) echo "--- the traps are off (CI_TRAPS=off): this run finds no leak" ;;
  *)
    echo "CI_TRAPS is on or off, not: $CI_TRAPS" >&2
    exit 2
    ;;
esac

failed=""
for job in "$@"; do
  case " $JOBS " in
    *" $job "*) ;;
    *)
      echo "unknown job: $job (jobs: $JOBS)" >&2
      exit 2
      ;;
  esac
  echo "=== $job"
  if "job_${job//-/_}"; then
    echo "=== $job: ok"
  else
    echo "=== $job: FAILED"
    failed="$failed $job"
  fi
done

if [ -n "$failed" ]; then
  echo "FAILED:$failed"
  exit 1
fi
echo "all passed: $*"
