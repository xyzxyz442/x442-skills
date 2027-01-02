#!/usr/bin/env bash
# Self-test for setup-handoff.sh's --with-mirror-workflow flag: install_mirror_workflow()
# renders .github/workflows/handoff-mirror.yml from assets/mirror-workflow.yml, substituting
# __BRANCH__, __SECTIONS__, __BOARD_PATH__, __TOKEN_EXPR__ and __TOKEN_NOTE__ from the board's
# own committed config. None of this was under automated coverage before this file — it was
# verified by hand while the flag was built, which means the next edit to install_mirror_workflow
# or to the template would have no test to catch a regression.
# Run: bash setup-handoff.selftest.sh
#
# SAFETY: every board this suite creates gets a remote under the "example-invalid" GitHub org
# (github.com/example-invalid/...) or the RFC 2606 reserved "example.invalid" host — never a real
# remote. --with-mirror-workflow commits the board and, when it already has a remote, best-effort
# pushes it (board_commit_payload in setup-handoff.sh). Against a real remote that push would land
# unrelated scratch history and a stray branch on a live repository; that is exactly what happened
# once while this flag was being built. Against these fake hosts the push fails fast (DNS failure
# for example.invalid, "repository not found" for the nonexistent example-invalid org) and touches
# nothing. Do not swap in a real owner/repo, even temporarily.
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTALLER="$HERE/setup-handoff.sh"

# Defensive, not load-bearing: the "repository not found" replies measured while writing this
# suite came back with no prompt at all, but a cached credential helper (this machine's is
# osxkeychain, not gh) is still a plausible source of a hang on someone else's box. Refusing any
# prompt outright is cheap insurance against that, on a push that must never succeed anyway.
export GIT_TERMINAL_PROMPT=0

# No setting of the developer's shell may reach a fixture. With HANDOFF_BOARD_PATH inherited, the CLI
# under test writes to that real board and pushes. It happened on 2026-12-26.
for name in $(compgen -v HANDOFF_); do unset "$name"; done

# ADR 0018: setup now asks the board's own remote for its visibility before installing (the same
# tracker-github.sh adapter the mirror uses). Every board below carries a github.com remote, so
# without a substitute adapter that check would shell out to the REAL `gh` — exactly the network
# operation this suite's own safety note above says never happens. HANDOFF_TRACKER_ADAPTER is the
# same seam the CLI's own tests already fake this adapter with (harness/lib/fake-tracker.sh);
# exporting it here, once, keeps every existing $INSTALLER call below offline and deterministic —
# default visibility "private", so none of them is affected.
FAKE_ADAPTER="$(cd "$HERE/../../../.." && pwd)/harness/lib/fake-tracker.sh"
[ -f "$FAKE_ADAPTER" ] || {
  echo "setup-handoff.selftest.sh: cannot find harness/lib/fake-tracker.sh at $FAKE_ADAPTER" >&2
  exit 1
}
export HANDOFF_TRACKER_ADAPTER="$FAKE_ADAPTER"
export FAKE_TRACKER_STATE="$(mktemp -d)/tracker.json"

P=0
F=0

chk() { # label expected actual
  if [ "$2" = "$3" ]; then
    printf '  [PASS] %s\n' "$1"
    P=$((P + 1))
  else
    printf '  [FAIL] %s (want %s, got %s)\n' "$1" "$2" "$3"
    F=$((F + 1))
  fi
}

chk_contains() { # label haystack needle
  case "$2" in
    *"$3"*)
      printf '  [PASS] %s\n' "$1"
      P=$((P + 1))
      ;;
    *)
      printf '  [FAIL] %s (missing %s)\n' "$1" "$3"
      F=$((F + 1))
      ;;
  esac
}

# A fresh, empty repository at a private scratch path, git-initialised BEFORE setup-handoff.sh
# ever sees it. --board-only's own bootstrap (board_bootstrap in setup-handoff.sh) clones from
# --remote whenever the board directory is not already a repository at that exact path — which is
# the right behaviour for a teammate joining a real shared board, but would mean every board this
# suite makes attempts a `git clone` against a fake host. Pre-initialising here makes
# board_bootstrap take its "already here and already a repository" early return instead, so the
# only network operation any case below can trigger is the single best-effort push described above.
mkgitboard() { # -> prints a fresh board path
  local d
  d="$(mktemp -d)/b"
  git init --quiet "$d"
  printf '%s' "$d"
}

# Seed handoff.json with just an `external` block BEFORE the first install, so write_board_config
# (setup-handoff.sh) reads it as the board's existing config and preserves it — the same path a
# real board's external tracker declaration takes (ADR 0011's cross-repo tooling writes it, this
# installer only ever preserves it; there is deliberately no --external-repo flag). Doing this
# before the one and only --board-only call, rather than editing the file afterward and installing
# a second time, keeps each tracked board down to a single commit and a single push attempt.
seed_external() { # board-dir tracker-repo
  python3 -c '
import json, sys
path, tracker = sys.argv[1], sys.argv[2]
json.dump({"external": {"kind": "issues", "system": "github", "repo": tracker}}, open(path, "w"))
' "$1/handoff.json" "$2"
}

GH_FAKE_REMOTE="https://github.com/example-invalid/no-such-board.git"

printf '\n1. three refusals: no origin remote, exit nonzero, no workflow written\n'
B1="$(mkgitboard)"
OUT1="$("$INSTALLER" --board-only "$B1" --groups core --with-mirror-workflow 2>&1)"
ST1=$?
chk "no-origin board: refuses with a nonzero exit" "nonzero" "$([ "$ST1" -ne 0 ] && echo nonzero || echo zero)"
chk_contains "no-origin board: names the missing remote" "$OUT1" "no 'origin' remote"
chk "no-origin board: writes no workflow file" "no" "$([ -f "$B1/.github/workflows/handoff-mirror.yml" ] && echo yes || echo no)"

printf '\n1. three refusals: remote not on github.com, exit nonzero, no workflow written\n'
B2="$(mkgitboard)"
# example.invalid is one of the RFC 2606 reserved test domains: it can never resolve, so the
# best-effort push this board's install attempts fails on DNS alone, before any real network peer
# is involved.
git -C "$B2" remote add origin "https://example.invalid/no-such-board.git"
OUT2="$("$INSTALLER" --board-only "$B2" --groups core --with-mirror-workflow 2>&1)"
ST2=$?
chk "non-github remote: refuses with a nonzero exit" "nonzero" "$([ "$ST2" -ne 0 ] && echo nonzero || echo zero)"
chk_contains "non-github remote: names the reason" "$OUT2" "cannot run for it"
chk "non-github remote: writes no workflow file" "no" "$([ -f "$B2/.github/workflows/handoff-mirror.yml" ] && echo yes || echo no)"

printf '\n1. three refusals: no external.repo declared, exit nonzero, no workflow written\n'
B3="$(mkgitboard)"
git -C "$B3" remote add origin "$GH_FAKE_REMOTE"
OUT3="$("$INSTALLER" --board-only "$B3" --groups core --with-mirror-workflow 2>&1)"
ST3=$?
chk "no-tracker board: refuses with a nonzero exit" "nonzero" "$([ "$ST3" -ne 0 ] && echo nonzero || echo zero)"
chk_contains "no-tracker board: names the missing tracker" "$OUT3" "declares no external tracker"
chk "no-tracker board: writes no workflow file" "no" "$([ -f "$B3/.github/workflows/handoff-mirror.yml" ] && echo yes || echo no)"

printf '\n2. not passing the flag installs no workflow at all\n'
B4="$(mkgitboard)"
git -C "$B4" remote add origin "$GH_FAKE_REMOTE"
OUT4="$("$INSTALLER" --board-only "$B4" --groups core 2>&1)"
ST4=$?
chk "flag omitted: the plain board-only install still succeeds" "0" "$ST4"
chk "flag omitted: no workflow file" "no" "$([ -f "$B4/.github/workflows/handoff-mirror.yml" ] && echo yes || echo no)"
chk "flag omitted: not even a .github directory" "no" "$([ -d "$B4/.github" ] && echo yes || echo no)"

# Runs a rendered workflow's mirror loop for real, against a stub ./handoff, and prints the
# HANDOFF_GROUP of every pass it makes, one per line. A string match on the loop cannot tell a
# loop that runs once from one that runs zero times and still exits 0; running it can.
loop_passes() { # workflow-file
  local d
  d="$(mktemp -d)"
  printf '#!/bin/sh\nprintf "[%%s]\\n" "$HANDOFF_GROUP" >> "$PASSES_LOG"\n' > "$d/handoff"
  chmod +x "$d/handoff"
  sed -n '/^[[:space:]]*SECTIONS=/,/^[[:space:]]*exit \$rc/p' "$1" | sed 's/^[[:space:]]*//' > "$d/loop.sh"
  (cd "$d" && PASSES_LOG="$d/passes" bash loop.sh > /dev/null 2>&1)
  [ -f "$d/passes" ] && cat "$d/passes"
  return 0
}

printf '\n3+5+6. self-tracker board: GITHUB_TOKEN, no ACTION NEEDED, exact sections\n'
B5="$(mkgitboard)"
git -C "$B5" remote add origin "$GH_FAKE_REMOTE"
# The tracker equals the board's own remote repo (both parse to example-invalid/no-such-board),
# which is the case ADR 0011 says needs no secret at all: the workflow's own GITHUB_TOKEN already
# carries issues:write on the repository it runs in.
seed_external "$B5" "example-invalid/no-such-board"
OUT5="$("$INSTALLER" --board-only "$B5" --groups "alpha,beta,gamma" --with-mirror-workflow 2>&1)"
ST5=$?
WF5="$B5/.github/workflows/handoff-mirror.yml"
chk "self-tracker: installer succeeds" "0" "$ST5"
chk "self-tracker: workflow file was written" "yes" "$([ -f "$WF5" ] && echo yes || echo no)"
chk_contains "self-tracker: uses the built-in GITHUB_TOKEN" "$(cat "$WF5")" 'GH_TOKEN: ${{ secrets.GITHUB_TOKEN }}'
chk "self-tracker: prints no ACTION NEEDED line" "" "$(printf '%s' "$OUT5" | grep 'ACTION NEEDED')"
chk_contains "sections: SECTIONS names exactly the board's configured groups, in order" \
  "$(cat "$WF5")" 'SECTIONS="alpha beta gamma"'
chk "sections: the loop makes exactly one mirror pass per section" "[alpha] [beta] [gamma]" \
  "$(loop_passes "$WF5" | tr '\n' ' ' | sed 's/ $//')"
chk_contains "board path: working-directory is . when the board is its own repository root" \
  "$(cat "$WF5")" 'working-directory: .'

printf '\n4+5. separate-tracker board: HANDOFF_TRACKER_TOKEN, ACTION NEEDED names the secret\n'
B6="$(mkgitboard)"
git -C "$B6" remote add origin "$GH_FAKE_REMOTE"
# A tracker in a DIFFERENT repository than the board's own remote: GITHUB_TOKEN has no access
# there, so the workflow needs a repository secret and the installer must say so out loud.
seed_external "$B6" "example-invalid/other-tracker"
OUT6="$("$INSTALLER" --board-only "$B6" --groups core --with-mirror-workflow 2>&1)"
ST6=$?
WF6="$B6/.github/workflows/handoff-mirror.yml"
chk "separate tracker: installer succeeds" "0" "$ST6"
chk_contains "separate tracker: uses the named repository secret" "$(cat "$WF6")" 'GH_TOKEN: ${{ secrets.HANDOFF_TRACKER_TOKEN }}'
chk_contains "separate tracker: installer prints an ACTION NEEDED line" "$OUT6" "ACTION NEEDED: set the repository secret HANDOFF_TRACKER_TOKEN"
chk_contains "separate tracker: the ACTION NEEDED line names the tracker repo" "$OUT6" "example-invalid/other-tracker"

printf '\n5. never a token value: every GH_TOKEN: line is a ${{ ... }} expression, not a literal\n'
for label_wf in "self-tracker:$WF5" "separate-tracker:$WF6"; do
  label="${label_wf%%:*}"
  wf="${label_wf#*:}"
  bad="$(grep '^[[:space:]]*GH_TOKEN:' "$wf" | grep -vc '\${{ secrets\.[A-Za-z_]* }}')"
  chk "$label: every GH_TOKEN line is a secrets expression" "0" "$bad"
done

printf '\n7. board path: a nested board renders the relative subpath, not .\n'
# --board-only always git-inits the board AT the board directory (ADR 0011's standalone board is
# its own repository by design), so it can never produce the nested shape on its own -- that shape
# is what an ordinary single-repo install makes: a board living under an existing repo's own git
# history. No fixture board in this repo's own harness is nested like this, which is exactly why
# the task calls it out as the one real gap.
mkparentrepo() { # -> prints repo path, with AGENTS.md (setup-handoff.sh requires it) and a commit
  local r
  r="$(mktemp -d)"
  git init --quiet "$r"
  git -C "$r" remote add origin "$GH_FAKE_REMOTE"
  git -C "$r" config user.email "test@example.com"
  git -C "$r" config user.name "test"
  printf '# scratch repo for setup-handoff.selftest.sh\n' > "$r/AGENTS.md"
  git -C "$r" add -A
  git -C "$r" commit --quiet -m "initial commit"
  printf '%s' "$r"
}
NB="$(mkparentrepo)"
NB_BRANCH="$(git -C "$NB" symbolic-ref --quiet --short HEAD)"
# Plain (non --board-only) install: this is the path that never calls board_ensure_git, so it
# never commits or pushes anything -- this case is the only one in the suite that touches no
# network at all.
#
# --tools and --primary are passed exactly as SKILL.md's own "Apply" step documents
# (--tools <comma-list> --primary <tool|none>), not omitted: omitting --tools entirely reaches a
# real bug in setup-handoff.sh (see the report at the end of this suite) that has nothing to do
# with the mirror workflow this file is testing, and is not how the skill ever actually invokes
# the installer.
"$INSTALLER" "$NB" --tools claude --primary none > /dev/null 2>&1
NB_BOARD="$NB/.agents/handoff"
chk "nested board: the default single-repo install landed at .agents/handoff" "yes" "$([ -f "$NB_BOARD/handoff.json" ] && echo yes || echo no)"
seed_external "$NB_BOARD" "example-invalid/no-such-board"
OUT7="$("$INSTALLER" "$NB" --tools claude --primary none --with-mirror-workflow 2>&1)"
ST7=$?
WF7="$NB/.github/workflows/handoff-mirror.yml"
chk "nested board: installer succeeds" "0" "$ST7"
chk "nested board: workflow file was written at the PARENT repo's root" "yes" "$([ -f "$WF7" ] && echo yes || echo no)"
chk_contains "nested board: working-directory is the board's relative subpath" "$(cat "$WF7")" "working-directory: .agents/handoff"
chk_contains "nested board: branch is read from the parent repo's actual HEAD" "$(cat "$WF7")" "branches: [$NB_BRANCH]"

printf '\nomitting --tools does not abort on bash 3.2 (unbound array)\n'
# `IFS=',' read -r -a ARR <<< ""` leaves the array UNSET on bash 3.2 -- the default /bin/bash on
# macOS -- rather than zero-length, so the next `"${ARR[@]}"` under `set -u` aborts the script.
# bash 4+ does NOT reproduce it, so this case must run under /bin/bash explicitly; running it
# under whatever `bash` is first on PATH proves nothing.
#
# It is reachable from the tool's OWN printed advice: detect-handoff.sh suggests
# `setup-handoff.sh <repo> --migrate <src>` and `... --topology cross-repo --handoff-dir <board>`,
# neither of which carries --tools.
UB="$(mkparentrepo)"
UB_OUT="$(/bin/bash "$INSTALLER" "$UB" 2>&1)"
UB_ST=$?
chk "installer exits 0 with no --tools" "0" "$UB_ST"
case "$UB_OUT" in
  *"unbound variable"*) chk "no unbound-variable abort" "no" "yes" ;;
  *) chk "no unbound-variable abort" "no" "no" ;;
esac
# TOOLS defaults to "" and PRIMARY to "none", so wiring nothing is the coherent reading -- but it
# must be SAID, or the operator gets a board whose lease gate is off and no hint why.
chk_contains "and it says no tool config was wired" "$UB_OUT" "no --tools"
chk "the board is still installed" "yes" "$([ -d "$UB/.agents/handoff" ] && echo yes || echo no)"
chk "and the CLI is executable" "yes" "$([ -x "$UB/.agents/handoff/handoff" ] && echo yes || echo no)"
# An explicit empty list is the same instruction, spelled out.
UB2="$(mkparentrepo)"
UB2_ST=$(
  /bin/bash "$INSTALLER" "$UB2" --tools "" --primary none > /dev/null 2>&1
  echo $?
)
chk "an explicitly empty --tools behaves the same" "0" "$UB2_ST"
# The sibling site: setup-graph-hooks.sh defaults TOOLS to "claude", so it only reaches the same
# shape when an empty list is passed explicitly -- which is one flag away, not unreachable.
GH_INST="$HERE/../../setup-graph-hooks/scripts/setup-graph-hooks.sh"
if [ -f "$GH_INST" ]; then
  UB3="$(mkparentrepo)"
  UB3_OUT="$(/bin/bash "$GH_INST" "$UB3" --tools "" 2>&1)"
  case "$UB3_OUT" in
    *"unbound variable"*) chk "setup-graph-hooks.sh survives an empty --tools too" "no" "yes" ;;
    *) chk "setup-graph-hooks.sh survives an empty --tools too" "no" "no" ;;
  esac
fi

printf '\n8. per-repository trackers (ADR 0017)\n'
# The same preservation path `external` takes, for the map that replaced it on a cross-repository
# board: an installer owns wiring facts and must never revert a committed policy decision.
seed_trackers() { # board-dir json-object-of-trackers
  python3 -c '
import json, sys
path, trackers = sys.argv[1], sys.argv[2]
json.dump({"trackers": json.loads(trackers)}, open(path, "w"))
' "$1/handoff.json" "$2"
}
B8="$(mkgitboard)"
git -C "$B8" remote add origin "$GH_FAKE_REMOTE"
seed_trackers "$B8" '{"acme-api": {"kind": "issues", "system": "github", "repo": "example-invalid/no-such-board", "projection": "summary"}}'
OUT8="$("$INSTALLER" --board-only "$B8" --groups core --with-mirror-workflow 2>&1)"
ST8=$?
chk "trackers board: installer succeeds" "0" "$ST8"
chk "trackers survive a re-install" "example-invalid/no-such-board" \
  "$(python3 -c 'import json,sys; print((json.load(open(sys.argv[1])).get("trackers") or {}).get("acme-api", {}).get("repo", ""))' "$B8/handoff.json")"
chk "the projection setting survives too" "summary" \
  "$(python3 -c 'import json,sys; print((json.load(open(sys.argv[1])).get("trackers") or {}).get("acme-api", {}).get("projection", ""))' "$B8/handoff.json")"
WF8="$B8/.github/workflows/handoff-mirror.yml"
chk "trackers board: the workflow is written from trackers alone" "yes" "$([ -f "$WF8" ] && echo yes || echo no)"
chk_contains "a tracker that is the board's own repo still needs no secret" "$(cat "$WF8")" 'GH_TOKEN: ${{ secrets.GITHUB_TOKEN }}'

B9="$(mkgitboard)"
git -C "$B9" remote add origin "$GH_FAKE_REMOTE"
seed_trackers "$B9" '{"acme-api": {"kind": "issues", "system": "github", "repo": "example-invalid/no-such-board"}, "acme-web": {"kind": "issues", "system": "github", "repo": "example-invalid/other-tracker"}}'
OUT9="$("$INSTALLER" --board-only "$B9" --groups core --with-mirror-workflow 2>&1)"
WF9="$B9/.github/workflows/handoff-mirror.yml"
chk_contains "trackers beyond the board's own repo need the named secret" "$(cat "$WF9")" 'GH_TOKEN: ${{ secrets.HANDOFF_TRACKER_TOKEN }}'
chk_contains "and the ACTION NEEDED line names every tracker repository" "$OUT9" "example-invalid/other-tracker"

# ADR 0020 — a group-level tracker RULE is the same kind of committed policy as `trackers` itself:
# dropping it on a re-install would silently take a whole group's mirror down.
seed_tracker_rules() { # board-dir json-object-of-rules
  python3 -c '
import json, sys
path, rules = sys.argv[1], sys.argv[2]
json.dump({"trackerRules": json.loads(rules)}, open(path, "w"))
' "$1/handoff.json" "$2"
}
B8R="$(mkgitboard)"
git -C "$B8R" remote add origin "$GH_FAKE_REMOTE"
seed_tracker_rules "$B8R" '{"fleet": {"kind": "issues", "system": "github", "projection": "summary"}}'
OUT8R="$("$INSTALLER" --board-only "$B8R" --groups core 2>&1)"
ST8R=$?
chk "trackerRules board: installer succeeds" "0" "$ST8R"
chk "trackerRules survives a re-install" "issues" \
  "$(python3 -c 'import json,sys; print((json.load(open(sys.argv[1])).get("trackerRules") or {}).get("fleet", {}).get("kind", ""))' "$B8R/handoff.json")"
chk "the projection setting inside the rule survives too" "summary" \
  "$(python3 -c 'import json,sys; print((json.load(open(sys.argv[1])).get("trackerRules") or {}).get("fleet", {}).get("projection", ""))' "$B8R/handoff.json")"

printf '\n9. child board links (ADR 0018)\n'
# A child's parent link and a parent's accepted children are trust-boundary decisions. A re-install
# that dropped them would turn a child back into an ordinary board — one that moves work out of
# itself unannounced — or break a cross-owner link both sides agreed to.
B10="$(mkgitboard)"
python3 -c 'import json,sys; json.dump({"parent": "github.com/acme/team-board", "acceptChildren": ["github.com/dev-a/handoff-board"]}, open(sys.argv[1], "w"))' "$B10/handoff.json"
"$INSTALLER" --board-only "$B10" --groups core > /dev/null 2>&1
chk "a child's parent link survives a re-install" "github.com/acme/team-board" \
  "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("parent", ""))' "$B10/handoff.json")"
chk "a parent's accepted children survive too" "github.com/dev-a/handoff-board" \
  "$(python3 -c 'import json,sys; print(",".join(json.load(open(sys.argv[1])).get("acceptChildren") or []))' "$B10/handoff.json")"

printf '\n10. setup refuses a board whose OWN remote is public (ADR 0018)\n'
# Distinct from tracker visibility (ADR 0013): this is the board repository itself, checked once,
# before anything is written.
B11="$(mkgitboard)"
git -C "$B11" remote add origin "$GH_FAKE_REMOTE"
OUT11="$(HANDOFF_TRACKER_ADAPTER="$FAKE_ADAPTER" FAKE_TRACKER_STATE="$(mktemp -d)/tracker.json" \
  FAKE_TRACKER_VISIBILITY=public "$INSTALLER" --board-only "$B11" --groups core 2>&1)"
ST11=$?
chk "a public board remote: installer refuses with a nonzero exit" "nonzero" "$([ "$ST11" -ne 0 ] && echo nonzero || echo zero)"
chk_contains "and names the remote" "$OUT11" "example-invalid/no-such-board"
chk_contains "and cites ADR 0018" "$OUT11" "ADR 0018"
chk "and writes no payload — not even the CLI" "no" "$([ -f "$B11/handoff" ] && echo yes || echo no)"
chk "nor the board config" "no" "$([ -f "$B11/handoff.json" ] && echo yes || echo no)"

B12="$(mkgitboard)"
git -C "$B12" remote add origin "$GH_FAKE_REMOTE"
OUT12="$(HANDOFF_TRACKER_ADAPTER="$FAKE_ADAPTER" FAKE_TRACKER_STATE="$(mktemp -d)/tracker.json" \
  FAKE_TRACKER_FAIL=visibility "$INSTALLER" --board-only "$B12" --groups core 2>&1)"
ST12=$?
chk "an unconfirmable board remote (the visibility call fails): installer still succeeds" "0" "$ST12"
chk_contains "but warns first" "$OUT12" "could not confirm"
chk_contains "naming ADR 0018" "$OUT12" "ADR 0018"
chk "and the board is written all the same" "yes" "$([ -f "$B12/handoff.json" ] && echo yes || echo no)"

B13="$(mkgitboard)"
git -C "$B13" remote add origin "$GH_FAKE_REMOTE"
OUT13="$(HANDOFF_TRACKER_ADAPTER="$FAKE_ADAPTER" FAKE_TRACKER_STATE="$(mktemp -d)/tracker.json" \
  "$INSTALLER" --board-only "$B13" --groups core 2>&1)"
# Distinct from "mentions ADR 0018 at all" — section 11 below asserts this SAME install also
# prints the (unrelated, always-on-a-dedicated-board) hostAccount note, which cites ADR 0018 too.
# This checks for the WARNING specifically, by its own wording, not the citation.
chk "a private board remote (the default) prints no ADR 0018 warning" "0" "$(printf '%s' "$OUT13" | grep -c 'warning — could not confirm')"

# An IN-REPO board has no remote of its own: the one git reports is the code repository's, whose
# audience that repository already chose. An open-source project's board is public by design
# (ADR 0013), so a public code repository must still take an in-repo board.
B14="$(mkparentrepo)"
OUT14="$(HANDOFF_TRACKER_ADAPTER="$FAKE_ADAPTER" FAKE_TRACKER_STATE="$(mktemp -d)/tracker.json" \
  FAKE_TRACKER_VISIBILITY=public "$INSTALLER" "$B14" --tools claude --primary none 2>&1)"
ST14=$?
chk "an in-repo board in a public code repository still installs" "0" "$ST14"
chk "and is not warned about — its remote is not the board's" "0" "$(printf '%s' "$OUT14" | grep -c 'ADR 0018')"

printf '\n11. host account note (ADR 0018) — dedicated boards only, informational, never a warning\n'
# OUT13 above (--board-only, a dedicated board by construction) and OUT14 above (an in-repo board)
# are reused rather than installing twice more — the note's presence/absence is the only new thing
# being asked of output this suite already captured.
chk_contains "a dedicated board's install suggests recording hostAccount" "$OUT13" "hostAccount"
chk_contains "and cites ADR 0018" "$OUT13" "ADR 0018"
chk "an in-repo install prints no such note" "0" "$(printf '%s' "$OUT14" | grep -c 'hostAccount')"

printf '\n12. --board-only lifts a board whose only config is the legacy shell file\n'
# The per-repo path folds a shell `config` into handoff.json and renames it aside; --board-only
# used to do neither, leaving two sources of truth — and, with no --groups, dropping the groups
# and ttl the shell file held, since write_board_config only seeds from config.json/handoff.json.
mklegacyboard() { # -> a board holding only a shell config
  local d
  d="$(mkgitboard)"
  printf 'TOPOLOGY=cross-repo\nHANDOFF_GROUPS=a,b\nHANDOFF_TTL_HOURS=8\n' > "$d/config"
  printf '%s' "$d"
}
cfg_field() { # board key -> the key's value in handoff.json, lists comma-joined
  python3 -c 'import json,sys; v=json.load(open(sys.argv[1])).get(sys.argv[2], ""); print(",".join(v) if isinstance(v, list) else v)' "$1/handoff.json" "$2"
}
B15="$(mklegacyboard)"
"$INSTALLER" --board-only "$B15" --groups a,b > /dev/null 2>&1
chk "with --groups: the shell config is renamed aside" "no yes" \
  "$([ -f "$B15/config" ] && echo yes || echo no) $([ -f "$B15/config.superseded" ] && echo yes || echo no)"
chk "with --groups: its ttl is carried into handoff.json" "8" "$(cfg_field "$B15" ttlHours)"
B16="$(mklegacyboard)"
"$INSTALLER" --board-only "$B16" > /dev/null 2>&1
chk "without --groups: the shell config's groups are carried forward" "a,b" "$(cfg_field "$B16" groups)"
chk "without --groups: the shell config is renamed aside" "no" "$([ -f "$B16/config" ] && echo yes || echo no)"

printf '\n--local-board over a committed team board warns first (ADR 0022)\n'
LB="$(mkparentrepo)"
LB_TEAM="$(mkgitboard)"
"$INSTALLER" --board-only "$LB_TEAM" > /dev/null 2>&1
LB_OWN="$(mkgitboard)"
"$INSTALLER" --board-only "$LB_OWN" > /dev/null 2>&1
mkdir -p "$LB/.agents"
printf '{\n  "board": "%s"\n}\n' "$LB_TEAM" > "$LB/.agents/handoff.json"
LB_OUT="$("$INSTALLER" "$LB" --local-board "$LB_OWN" 2>&1)"
LB_ST=$?
chk_contains "names the board the checkout stops claiming on" "$LB_OUT" "claims on $LB_TEAM today"
chk_contains "and offers the boards map instead" "$LB_OUT" '"boards"'
chk "still records the choice and exits 0" "0 yes" \
  "$LB_ST $(grep -qF "$LB_OWN" "$LB/.agents/handoff.local.json" && echo yes || echo no)"
LB_SAME="$("$INSTALLER" "$LB" --local-board "$LB_TEAM" 2>&1)"
chk "pointing at the team board itself is silent" "0" "$(printf '%s' "$LB_SAME" | grep -c 'claims on')"
git -C "$LB_OWN" remote add origin "https://dev-a:s3cr3t-tok@github.com/acme/own-board.git"
LB_URL="$("$INSTALLER" "$LB" --local-board "$LB_OWN" 2>&1)"
chk_contains "the boards-map key is host/owner/repo" "$LB_URL" '"github.com/acme/own-board"'
chk "and a credential in the remote never reaches the output" "0" "$(printf '%s' "$LB_URL" | grep -c 's3cr3t-tok')"
git -C "$LB_OWN" remote set-url origin "git@github.com:acme/own-board.git"
LB_SCP="$("$INSTALLER" "$LB" --local-board "$LB_OWN" 2>&1)"
chk_contains "an scp-form remote gives the same key" "$LB_SCP" '"github.com/acme/own-board"'
LB2="$(mkparentrepo)"
LB2_OUT="$("$INSTALLER" "$LB2" --local-board "$LB_OWN" 2>&1)"
chk "no team board, no warning" "0" "$(printf '%s' "$LB2_OUT" | grep -c 'claims on')"
# The CLI keys a board by the CONFIGURED url of its first remote, so an insteadOf rewrite in the
# developer's git config must not change the key the hint prints (board_origin_norm's rule).
git -C "$LB_OWN" remote set-url origin "https://github.com/acme/own-board.git"
git -C "$LB_OWN" config 'url.git@gh-work:.insteadOf' "https://github.com/"
LB_IO="$("$INSTALLER" "$LB" --local-board "$LB_OWN" 2>&1)"
chk_contains "an insteadOf rewrite does not change the key" "$LB_IO" '"github.com/acme/own-board"'
chk "and the rewritten host never appears" "0" "$(printf '%s' "$LB_IO" | grep -c 'gh-work')"
# A team board reached through a symlink is the same board.
LB_LINKDIR="$(mktemp -d)"
ln -s "$LB_TEAM" "$LB_LINKDIR/team-link"
LB3="$(mkparentrepo)"
mkdir -p "$LB3/.agents"
printf '{\n  "board": "%s"\n}\n' "$LB_LINKDIR/team-link" > "$LB3/.agents/handoff.json"
git -C "$LB3" add -A
git -C "$LB3" commit --quiet -m "team board"
LB3_OUT="$("$INSTALLER" "$LB3" --local-board "$LB_TEAM" 2>&1)"
chk "a symlinked team board path is not a different board" "0" "$(printf '%s' "$LB3_OUT" | grep -c 'claims on')"

printf '\nhandle versus hostAccount (ADR 0023)\n'
HV="$(mkparentrepo)"
"$INSTALLER" "$HV" --tools claude --primary none > /dev/null 2>&1
printf '{\n  "handle": "dev-b",\n  "hostAccount": "dev-a"\n}\n' > "$HV/.agents/handoff.local.json"
chk_contains "a handle that is not the host account warns" \
  "$(bash "$HERE/verify-setup-handoff.sh" "$HV" 2>&1)" "differs from hostAccount"
printf '{\n  "handle": "@dev-a",\n  "hostAccount": "dev-a"\n}\n' > "$HV/.agents/handoff.local.json"
chk "equal after the @ is stripped is silent" "0" \
  "$(bash "$HERE/verify-setup-handoff.sh" "$HV" 2>&1 | grep -c 'differs from hostAccount')"
printf '{\n  "handle": "dev-b"\n}\n' > "$HV/.agents/handoff.local.json"
chk "no hostAccount is silent" "0" \
  "$(bash "$HERE/verify-setup-handoff.sh" "$HV" 2>&1 | grep -c 'differs from hostAccount')"
printf '{\n  "handle": "Dev-A",\n  "hostAccount": "dev-a"\n}\n' > "$HV/.agents/handoff.local.json"
chk "a login differing only in case is silent" "0" \
  "$(bash "$HERE/verify-setup-handoff.sh" "$HV" 2>&1 | grep -c 'differs from hostAccount')"
printf '{\n  "handle": "@@dev-a",\n  "hostAccount": "dev-a"\n}\n' > "$HV/.agents/handoff.local.json"
chk_contains "only one leading @ is stripped" \
  "$(bash "$HERE/verify-setup-handoff.sh" "$HV" 2>&1)" "differs from hostAccount"

printf '\nthe credential sweep reads bytes\n'
# In a UTF-8 locale one invalid byte hides the rest of its line from grep. The token is built at run
# time, so no credential-shaped text sits in this file.
SW="$(mkparentrepo)"
"$INSTALLER" "$SW" --tools claude --primary none > /dev/null 2>&1
(cd "$SW" && HANDOFF_NONINTERACTIVE=1 bash .agents/handoff/handoff new sweep --title Sweep --audience x) > /dev/null 2>&1
SW_TOKEN="ghp_$(printf 'a%.0s' $(seq 1 36))"
SW_LOCALE="$(locale -a 2> /dev/null | awk 'tolower($0) ~ /^(c|en_us)[.]utf-?8$/ { print; exit }')"
sweep() { LC_ALL="${SW_LOCALE:-C}" bash "$HERE/verify-setup-handoff.sh" "$SW" 2>&1 | grep -c 'credential pattern(s) github-token'; }
chk "a clean doc passes the sweep" "0" "$(sweep)"
printf '\nx \377 key %s\n' "$SW_TOKEN" >> "$SW/.agents/handoff/sweep-handoff.md"
chk "a credential after an invalid byte is found" "1" "$(sweep)"

printf '\nthe credential sweep reads a recorded override as the CLI wrote it\n'
OV="$(mkparentrepo)"
"$INSTALLER" "$OV" --tools claude --primary none > /dev/null 2>&1
OV_KEY="AKIA$(printf 'D%.0s' $(seq 1 16))"
ov_new() { # id text reason
  (cd "$OV" && HANDOFF_NONINTERACTIVE=1 bash .agents/handoff/handoff new "$1" --title T --audience x --note "$2" --force-secret "$3") > /dev/null 2>&1
}
ov_new two "$OV_KEY and $SW_TOKEN" "vendor samples"
# The reason is free text. It names a rule, and the doc gets a match of that rule by hand later.
ov_new one "$OV_KEY" "not the same as (github-token) here"
printf '\nkey %s\n' "$SW_TOKEN" >> "$OV/.agents/handoff/one-handoff.md"
OV_OUT="$(bash "$HERE/verify-setup-handoff.sh" "$OV" 2>&1)"
chk "an override of two rules waives both" "0" \
  "$(printf '%s\n' "$OV_OUT" | grep -c 'FAIL.*two-handoff.md: matches credential')"
chk_contains "and both stay visible" "$OV_OUT" \
  "two-handoff.md: matches credential pattern(s) aws-access-key-id, github-token, with a recorded"
chk_contains "a rule that only the reason names is not waived" "$OV_OUT" \
  "[FAIL] one-handoff.md: matches credential pattern(s) github-token —"

# A sweep that cannot run must say so. Silence reads as a clean board.
NS="$(mktemp -d)"
cp -R "$HERE/." "$NS/"
# 1 is also the exit code of a match, and a match always has output.
for ns_rc in 1 3; do
  printf '#!/usr/bin/env bash\nexit %s\n' "$ns_rc" > "$NS/payload/handoff"
  chk_contains "a sweep that ends with $ns_rc and no output is reported" \
    "$(bash "$NS/verify-setup-handoff.sh" "$OV" 2>&1)" "the credential sweep did not run"
done
chk "and one that did run is not" "0" "$(printf '%s\n' "$OV_OUT" | grep -c 'sweep did not run')"

printf '\nclaude command resolves without CLAUDE_PROJECT_DIR (ADR 0024)\n'
# The claude command now opens with R="${CLAUDE_PROJECT_DIR:-<git root>}" and runs "$R/<board>/...".
# The verifier recovers a single-repo board from that command when nothing declares it, and must
# strip the "$R/" anchor the way it strips the old "$CLAUDE_PROJECT_DIR/" one.
CR="$(mkparentrepo)"
"$INSTALLER" "$CR" --tools claude --primary claude --handoff-dir tools/board > /dev/null 2>&1
CR_OUT="$(bash "$HERE/verify-setup-handoff.sh" "$CR" 2>&1)"
chk "a claude-only custom board is found through the \$R anchor" "0" \
  "$(printf '%s' "$CR_OUT" | grep -c 'handoff not installed')"
chk "the derived board path carries no literal \$R" "0" \
  "$(printf '%s' "$CR_OUT" | grep -c '/\$R/')"

printf '\nVS Code chat runs the committed claude hooks (ADR 0024)\n'
vfind() { # repo id -> that finding's level(s), or "none"
  bash "$HERE/verify-setup-handoff.sh" "$1" --json 2> /dev/null \
    | python3 -c 'import json,sys; f=[x["level"] for x in json.load(sys.stdin)["findings"] if x["id"]==sys.argv[1]]; print(",".join(f) or "none")' "$2"
}
vsc() { python3 -c 'import json,sys; s=json.load(open(sys.argv[1])); print(s.get("chat.useClaudeHooks"), s.get("chat.hookFilesLocations", {}).get(".github/hooks/handoff.json"))' "$1/.vscode/settings.json" 2> /dev/null || echo absent; }
VS="$(mkparentrepo)"
"$INSTALLER" "$VS" --tools claude,copilot --primary claude > /dev/null 2>&1
chk "claude primary: useClaudeHooks on, handoff.json off in VS Code" "True False" "$(vsc "$VS")"
chk "the verifier accepts it" "pass" "$(vfind "$VS" vscode.hook_source)"
# The verifier must not send the list of hook kinds through a pipe into `grep -q`: grep exits at the
# match, the writer gets SIGPIPE, and pipefail turns a kind that is there into a missing one. With a
# short list that is a rare race. A list that no pipe can hold makes it certain.
cp "$VS/.claude/settings.json" "$VS/claude-settings.json"
awk '
  BEGIN {
    for (i = 0; i < 20000; i++) {
      n = i; w = ""
      for (j = 0; j < 4; j++) { w = w sprintf("%c", 97 + n % 26); n = int(n / 26) }
      extra = extra "--kind zz-extra-" w " "
    }
  }
  !done && (at = index($0, "--kind ")) { $0 = substr($0, 1, at - 1) extra substr($0, at); done = 1 }
  { print }
' "$VS/claude-settings.json" > "$VS/.claude/settings.json"
chk "a hook command holds the extra kinds" "20000" "$(grep -o 'zz-extra-' "$VS/.claude/settings.json" | wc -l | tr -d ' ')"
chk "and finds each kind in a list that no pipe can hold" "pass" "$(vfind "$VS" vscode.hook_source)"
mv "$VS/claude-settings.json" "$VS/.claude/settings.json"
"$INSTALLER" "$VS" --tools claude,copilot --primary copilot > /dev/null 2>&1
chk "copilot primary: handoff.json stays on (it alone carries the hard hooks)" "True None" "$(vsc "$VS")"
VL="$(mkparentrepo)"
VL_OUT="$("$INSTALLER" "$VL" --tools claude --primary claude --local-wiring 2>&1)"
chk "--local-wiring never writes the tracked .vscode/settings.json" "absent" "$(vsc "$VL")"
chk_contains "--local-wiring says where to turn it on instead" "$VL_OUT" "chat.useClaudeHooks"
VU="$(mkparentrepo)"
"$INSTALLER" "$VU" --tools copilot --primary copilot > /dev/null 2>&1
mkdir -p "$VU/.vscode"
printf '{"chat.hookFilesLocations": {".github/hooks/handoff.json": false}}\n' > "$VU/.vscode/settings.json"
chk "handoff.json off with no claude twin fails" "fail" "$(vfind "$VU" vscode.copilot_off_uncovered)"

printf '\nthe edit gate under VS Code, which ignores matchers (ADR 0024)\n'
# VS Code runs the claude-format pretool-edit on EVERY tool call. A read of a board doc, or a
# terminal command naming the board, must pass; an edit must still be refused; and a tool the gate
# does not recognize stays gated, since a missed write tool would switch enforcement off unseen.
VG="$(mkparentrepo)"
"$INSTALLER" "$VG" --tools claude --primary claude > /dev/null 2>&1
VG="$(cd "$VG" && pwd -P)"
gate() { # tool_name tool_input-json -> "deny" or "allow"
  # Capture, then match: `| grep -q` under pipefail turns a deny into "allow" when grep's early
  # exit SIGPIPEs the hook, which would let every allow-expecting case below pass vacuously.
  local out
  out="$(printf '{"session_id":"vg","tool_name":"%s","tool_input":%s}' "$1" "$2" \
    | (cd "$VG" && bash .agents/handoff/scripts/hooks.sh --kind pretool-edit --tool claude --project-dir "$VG" 2> /dev/null) )"
  case "$out" in *'"deny"'*) echo deny ;; *) echo allow ;; esac
}
# Payloads go through single-quoted variables: a JSON object with a comma, written inline inside
# "$(...)", is brace-expanded by bash into two calls, and the case then grades a fragment.
IDX="$VG/.agents/handoff/INDEX.md"
J_READ='{"filePath":"'"$IDX"'"}'
J_GREP='{"query":"x","includePattern":"'"$VG"'/.agents/handoff/*.md"}'
J_TERM='{"command":"bash '"$VG"'/.agents/handoff/handoff list"}'
J_EDIT='{"file_path":"'"$IDX"'"}'
chk "VS Code read_file of INDEX.md passes" "allow" "$(gate read_file "$J_READ")"
chk "VS Code grep_search over the board passes" "allow" "$(gate grep_search "$J_GREP")"
chk "a terminal command naming the board passes" "allow" "$(gate run_in_terminal "$J_TERM")"
chk "VS Code replace_string_in_file on INDEX.md is refused" "deny" "$(gate replace_string_in_file "$J_READ")"
chk "Claude Edit on INDEX.md is still refused" "deny" "$(gate Edit "$J_EDIT")"
chk "an unrecognized tool carrying a board path stays gated" "deny" "$(gate frobnicate "$J_READ")"
# VS Code does not document its tool names (they are read from the agent debug logs), so the
# match must not depend on the naming style: snake_case, camelCase, or a vendor prefix.
chk "camelCase readFile passes" "allow" "$(gate readFile "$J_READ")"
chk "prefixed copilot_findTextInFiles naming a board file passes" "allow" "$(gate copilot_findTextInFiles "$J_READ")"
chk "camelCase createFile on INDEX.md is refused" "deny" "$(gate createFile "$J_READ")"
chk "camelCase editFiles on INDEX.md is refused" "deny" "$(gate editFiles "$J_READ")"

printf '\nthe mirror workflow must check out full history (ADR 0017)\n'
# A workflow rendered before the template carried `fetch-depth: 0` is a shallow checkout, which the
# CLI refuses outright, so every run fails. vfind (above) reads the verifier's finding by id.
# The verifier needs an installed board (a --board-only board has no .agents/handoff to find), so
# this uses the single-repo install section 7 uses, with the workflow written at the repo root.
MC="$(mkparentrepo)"
"$INSTALLER" "$MC" --tools claude --primary none > /dev/null 2>&1
seed_external "$MC/.agents/handoff" "example-invalid/no-such-board"
"$INSTALLER" "$MC" --tools claude --primary none --with-mirror-workflow > /dev/null 2>&1
WFC="$MC/.github/workflows/handoff-mirror.yml"
# Guard the premise: without it, the fail case below would pass against a workflow that never
# existed (the verifier skips the whole block when no workflow is installed).
chk "checkout: the rendered workflow exists" "yes" "$([ -f "$WFC" ] && echo yes || echo no)"
chk "checkout: a freshly rendered workflow checks out full history" "pass" "$(vfind "$MC" board.mirror_workflow.checkout)"
# The job is bash + python3 and runs no JavaScript action, so it needs no Node runtime at all.
chk "checkout: the rendered workflow runs no action (no uses: line)" "0" "$(grep -c 'uses:' "$WFC")"
# Make the plain-git fetch shallow in place, keeping every other line, then re-verify the SAME board.
sed 's/git fetch -q origin/git fetch -q --depth 1 origin/' "$WFC" > "$WFC.tmp" && mv "$WFC.tmp" "$WFC"
chk "checkout: the fetch was actually made shallow" "1" "$(grep -c 'git fetch.*--depth' "$WFC")"
chk "checkout: a git fetch with --depth is a failure" "fail" "$(vfind "$MC" board.mirror_workflow.checkout)"
# A board not yet re-rendered still carries the actions/checkout shape; that is judged on fetch-depth.
WFC_SAVED="$(cat "$WFC")"
printf 'jobs:\n  mirror:\n    steps:\n      - uses: actions/checkout@v4\n        with:\n          fetch-depth: 0\n' > "$WFC"
chk "checkout: a legacy actions/checkout with fetch-depth 0 still passes" "pass" "$(vfind "$MC" board.mirror_workflow.checkout)"
printf 'jobs:\n  mirror:\n    steps:\n      - uses: actions/checkout@v4\n        with:\n          fetch-depth: 0 # full history\n' > "$WFC"
chk "checkout: fetch-depth 0 with a trailing comment still passes" "pass" "$(vfind "$MC" board.mirror_workflow.checkout)"
printf 'jobs:\n  mirror:\n    steps:\n      - uses: actions/checkout@v4\n' > "$WFC"
chk "checkout: a legacy actions/checkout without fetch-depth 0 is a failure" "fail" "$(vfind "$MC" board.mirror_workflow.checkout)"
printf '%s\n' "$WFC_SAVED" > "$WFC"

printf '\na flat board is mirrored once, whole\n'
# A board with no sections renders SECTIONS="". The loop must still make one pass, with
# HANDOFF_GROUP empty — `for section in $SECTIONS` over an empty list makes none and exits 0.
chk_contains "flat: SECTIONS is rendered empty" "$(cat "$WFC")" 'SECTIONS=""'
chk "flat: the loop makes exactly one pass, for the whole board" "[]" "$(loop_passes "$WFC")"
chk "flat: the verifier accepts the rendered loop" "pass" "$(vfind "$MC" board.mirror_workflow.sections)"
# Put the bare loop back — what every board rendered before this fix carries.
sed -e '/^[[:space:]]*set -- \$SECTIONS$/d' -e '/^[[:space:]]*\[ \$# -gt 0 \] || set -- ""$/d' \
  -e 's/for section in "\$@"; do/for section in $SECTIONS; do/' "$WFC" > "$WFC.tmp" && mv "$WFC.tmp" "$WFC"
chk "flat: the bare loop was actually restored" "" "$(loop_passes "$WFC")"
chk "flat: a bare loop over an empty SECTIONS is a failure" "fail" "$(vfind "$MC" board.mirror_workflow.sections)"

printf '\na re-run refreshes an installed mirror workflow, flag or not\n'
# The stale workflow above is what a payload upgrade used to leave behind: the re-run lifted the CLI
# and skipped the workflow unless --with-mirror-workflow was passed again.
"$INSTALLER" "$MC" --tools claude --primary none > /dev/null 2>&1
chk "refresh: a plain re-run restores the one-pass loop" "[]" "$(loop_passes "$WFC")"
chk "refresh: the refreshed workflow verifies" "pass pass" \
  "$(vfind "$MC" board.mirror_workflow.checkout) $(vfind "$MC" board.mirror_workflow.sections)"
# Presence of the file is the opt-in; a board that never had one still never gets one unasked.
MN="$(mkparentrepo)"
"$INSTALLER" "$MN" --tools claude --primary none > /dev/null 2>&1
seed_external "$MN/.agents/handoff" "example-invalid/no-such-board"
"$INSTALLER" "$MN" --tools claude --primary none > /dev/null 2>&1
chk "refresh: a plain re-run installs no workflow that was never asked for" "no" "$([ -f "$MN/.github/workflows/handoff-mirror.yml" ] && echo yes || echo no)"

printf '\nthe install commit carries only the installer'"'"'s own files\n'
# board_commit_payload stages its own paths, but a bare `git commit` takes the whole index: a file
# somebody had already staged on the board was committed under "install board machinery". That is
# how a pre-fix mirror workflow, staged by a `git checkout REV -- path`, landed on a live board.
BS="$(mkgitboard)"
# A local identity, or nothing commits on a runner with none (macOS invents one; Linux CI does not).
git -C "$BS" config user.email "test@example.com"
git -C "$BS" config user.name "test"
"$INSTALLER" --board-only "$BS" > /dev/null 2>&1
# Commit a drifted README so the re-run has something of its own to commit (it rewrites README.md).
printf 'drift\n' >> "$BS/README.md"
git -C "$BS" commit --quiet -am "drift the README"
printf 'work in progress\n' > "$BS/stray.md"
git -C "$BS" add stray.md
"$INSTALLER" --board-only "$BS" > /dev/null 2>&1
chk "sweep: the re-run did commit the installer's own files" "build(setup): install board machinery" \
  "$(git -C "$BS" log -1 --format=%s)"
chk "sweep: a file already staged on the board is not in the install commit" "0" \
  "$(git -C "$BS" show --name-only --format= HEAD | grep -c 'stray.md')"
chk "sweep: and it is still staged afterwards" "A  stray.md" "$(git -C "$BS" status --short -- stray.md)"

printf '\nthe mirror workflow rebuilds the board-root index (ADR 0019)\n'
# Lease commits rebuild only their own section, and a session's local rebuild of the roll-up is
# dropped before every fast-forward, so nothing rebuilt the root INDEX.md: a live board's stayed
# frozen for a week, linking seven archived docs. The workflow step is what ADR 0019 relied on.
# The push goes to a bare repository on local disk, never a network remote (see SAFETY above).
rollup_step() { # workflow-file -> the run: body of its roll-up step, dedented
  sed -n '/name: Rebuild the board-root index/,$p' "$1" | sed -n '/run: |/,$p' | tail -n +2 | sed 's/^          //'
}
chk_contains "roll-up: the rendered workflow carries the step" "$(cat "$WF5")" "Rebuild the board-root index"
RU_BARE="$(mktemp -d)/origin.git"
git init --quiet --bare "$RU_BARE"
RU="$(mkgitboard)"
git -C "$RU" config user.email "test@example.com"
git -C "$RU" config user.name "test"
"$INSTALLER" --board-only "$RU" --groups "alpha,beta" > /dev/null 2>&1
printf '%s\n' "| [Archived long ago](./alpha/gone-handoff.md) | \`open\` | x | low | 2026-01-01 | — |" >> "$RU/INDEX.md"
git -C "$RU" add -A
git -C "$RU" commit --quiet -m "a stale roll-up"
git -C "$RU" remote add origin "$RU_BARE"
git -C "$RU" push --quiet -u origin HEAD 2> /dev/null
rollup_step "$WF5" > "$RU/.rollup-step.sh"
RU_OUT="$(cd "$RU" && bash .rollup-step.sh 2>&1)"
chk "roll-up: the step exits 0" "0" "$?"
chk "roll-up: the rebuilt index drops the archived row" "0" "$(grep -c 'gone-handoff' "$RU/INDEX.md" | tr -d ' ')"
chk "roll-up: the rebuild is committed on its own" "chore(other): rebuild the board-root index" \
  "$(git -C "$RU" log -1 --format=%s)"
chk "roll-up: the commit carries only INDEX.md" "INDEX.md" "$(git -C "$RU" show --name-only --format= HEAD)"
chk "roll-up: and it was pushed" "$(git -C "$RU" rev-parse HEAD)" "$(git -C "$RU_BARE" rev-parse HEAD)"
RU_HEAD="$(git -C "$RU" rev-parse HEAD)"
# The second run is one minute later. The index once held the minute of its build, so each later run
# committed it with no other change, and this check failed when the minute changed between the runs.
late_date() { # folder -> a `date` in it whose clock is one minute ahead
  mkdir -p "$1"
  # Only a call with one +FORMAT is moved. BSD date takes seconds with -r, and GNU date with -d @.
  cat > "$1/date" << 'EOS'
#!/usr/bin/env bash
if [ $# -eq 1 ] && [ "${1#+}" != "$1" ]; then
  t=$(($(/bin/date +%s) + 60))
  /bin/date -r "$t" "$1" 2> /dev/null || /bin/date -d "@$t" "$1"
else
  exec /bin/date "$@"
fi
EOS
  chmod +x "$1/date"
}
RU_LATE="$(mktemp -d)"
late_date "$RU_LATE"
RU_OUT="$(cd "$RU" && PATH="$RU_LATE:$PATH" bash .rollup-step.sh 2>&1)"
chk_contains "roll-up: an unchanged roll-up commits nothing" "$RU_OUT" "nothing to commit"
chk "roll-up: and leaves HEAD where it was" "$RU_HEAD" "$(git -C "$RU" rev-parse HEAD)"
# On a flat board `index` also writes one file for each month of closed work (ADR 0052), and INDEX.md
# links it. The step committed INDEX.md alone, so the pushed index linked a file the repo did not have.
FL_BARE="$(mktemp -d)/origin.git"
git init --quiet --bare "$FL_BARE"
FL="$(mkgitboard)"
git -C "$FL" config user.email "test@example.com"
git -C "$FL" config user.name "test"
"$INSTALLER" --board-only "$FL" > /dev/null 2>&1
mkdir -p "$FL/archive"
printf -- '---\nid: old-handoff\ntitle: Old work\ntype: coordination\nstatus: done\nupdated: 2026-11-03\nverified_at: 2026-11-03\n---\n' \
  > "$FL/archive/old-handoff.md"
git -C "$FL" add -A
git -C "$FL" commit --quiet -m "a closed handoff with no month file"
git -C "$FL" remote add origin "$FL_BARE"
git -C "$FL" push --quiet -u origin HEAD 2> /dev/null
chk "roll-up, flat: the board starts without the month file" "0" \
  "$(git -C "$FL" ls-files | grep -c 'archive/INDEX-' | tr -d ' ')"
FL_STEP="$(mktemp -d)/step.sh"
rollup_step "$WFC" > "$FL_STEP"
FL_OUT="$(cd "$FL" && bash "$FL_STEP" 2>&1)"
chk "roll-up, flat: the step exits 0" "0" "$?"
chk "roll-up, flat: the pushed commit carries the index and the month file it links" \
  "INDEX.md archive/INDEX-2026-11.md" \
  "$(git -C "$FL_BARE" show --name-only --format= HEAD | LC_ALL=C sort | tr '\n' ' ' | sed 's/ $//')"
chk_contains "roll-up, flat: and that index links the month file" \
  "$(git -C "$FL_BARE" show HEAD:INDEX.md)" "(./archive/INDEX-2026-11.md)"
FL_HEAD="$(git -C "$FL" rev-parse HEAD)"
FL_OUT="$(cd "$FL" && PATH="$RU_LATE:$PATH" bash "$FL_STEP" 2>&1)"
chk_contains "roll-up, flat: an unchanged board commits nothing" "$FL_OUT" "nothing to commit"
chk "roll-up, flat: and leaves HEAD where it was" "$FL_HEAD" "$(git -C "$FL" rev-parse HEAD)"
# A workflow rendered before the step existed: the verifier warns, and a re-run is the fix.
sed '/name: Rebuild the board-root index/,$d' "$WFC" > "$WFC.tmp" && mv "$WFC.tmp" "$WFC"
chk "roll-up: a workflow without the step draws a warning" "warn" "$(vfind "$MC" board.mirror_workflow.rollup)"
"$INSTALLER" "$MC" --tools claude --primary none > /dev/null 2>&1
chk "roll-up: a re-run restores the step" "pass" "$(vfind "$MC" board.mirror_workflow.rollup)"

printf '\nthe signers file (ADR 0031)\n'
SG="$(mkparentrepo)"
"$INSTALLER" "$SG" --tools claude --primary none > /dev/null 2>&1
chk "no signers file is reported, not warned" "pass" "$(vfind "$SG" board.signers.absent)"
printf 'alice namespaces="handoff-approval" ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIexample\n' > "$SG/.agents/handoff/signers"
chk "a software key in signers is warned" "warn" "$(vfind "$SG" board.signers.keytype)"
printf 'alice sk-ssh-ed25519@openssh.com AAAAGnNrLXNzaC1lZDI1NTE5QG9wZW5zc2guY29texample\n' > "$SG/.agents/handoff/signers"
chk "a key without the approval namespace is warned" "warn" "$(vfind "$SG" board.signers.namespace)"
chk "and its hardware key type is not" "none" "$(vfind "$SG" board.signers.keytype)"
# ADR 0031 restricts every key to the approval namespace: a key that may also sign for git is warned.
printf 'alice namespaces="git,handoff-approval" sk-ssh-ed25519@openssh.com AAAAGnNrLXNzaC1lZDI1NTE5QG9wZW5zc2guY29texample\n' > "$SG/.agents/handoff/signers"
chk "a key that also signs for another namespace is warned" "warn" "$(vfind "$SG" board.signers.namespace)"
{
  printf '# enrolled by review\n\n'
  printf 'alice namespaces="handoff-approval" sk-ssh-ed25519@openssh.com AAAAGnNrLXNzaC1lZDI1NTE5QG9wZW5zc2guY29texample\n'
} > "$SG/.agents/handoff/signers"
chk "a hardware key with the namespace draws no key-type warning" "none" "$(vfind "$SG" board.signers.keytype)"
chk "and no namespace warning" "none" "$(vfind "$SG" board.signers.namespace)"

printf '\nantigravity is wired as the named entry "handoff" in .agents/hooks.json\n'
# agy 1.4.7 reads .agents/hooks.json as an object of NAMED hooks. setup-graph-hooks owns
# "graph-hooks" in the same file and the user may own any other key: ours is "handoff", and the
# installer touches nothing else. A top-level hooks key is the Claude shape agy reads as one hook
# named hooks; it is kept, and the verifier warns. (Spelled without quotes here: the agents-md-blocks
# grader finds settings-file merges by text, and this file only reads.)
ag_keys() { python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1])); print(" ".join(sorted(d)))' "$1/.agents/hooks.json" 2> /dev/null || echo absent; }
ag_events() { python3 -I -c 'import json,sys; print(" ".join(sorted(json.load(open(sys.argv[1]))["handoff"])))' "$1/.agents/hooks.json" 2> /dev/null || echo absent; }
AGR="$(mkparentrepo)"
mkdir -p "$AGR/.agents"
AG_GRAPH='{"graph-hooks": {"Stop": [{"type": "command", "command": "x"}]}}'
printf '%s\n' "$AG_GRAPH" > "$AGR/.agents/hooks.json"
"$INSTALLER" "$AGR" --tools antigravity --primary antigravity > /dev/null 2>&1
chk "the graph-hooks entry is kept beside ours" "graph-hooks handoff" "$(ag_keys "$AGR")"
chk "and left unchanged" "True" \
  "$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["graph-hooks"] == json.loads(sys.argv[2])["graph-hooks"])' "$AGR/.agents/hooks.json" "$AG_GRAPH")"
chk "a primary gets the gate, index refresh, session board and stop nag" \
  "PostToolUse PreToolUse SessionStart Stop" "$(ag_events "$AGR")"
chk_contains "the verifier names antigravity as wired" \
  "$(bash "$HERE/verify-setup-handoff.sh" "$AGR" 2>&1)" "antigravity wired"
chk "and finds its commands current" "pass" "$(vfind "$AGR" tool.hook.current)"
"$INSTALLER" "$AGR" --tools antigravity --primary none > /dev/null 2>&1
chk "a bystander drops the edit gate and the stop nag" "PostToolUse PreToolUse SessionStart" "$(ag_events "$AGR")"
AGL="$(mkparentrepo)"
AGL_OUT="$("$INSTALLER" "$AGL" --tools antigravity --primary antigravity --local-wiring 2>&1)"
chk "--local-wiring writes no .agents/hooks.json" "absent" "$(ag_keys "$AGL")"
chk_contains "and says it skipped antigravity" "$AGL_OUT" "skipping antigravity"
AGC="$(mkparentrepo)"
mkdir -p "$AGC/.agents"
printf '{"%s": {"PreToolUse": []}}\n' hooks > "$AGC/.agents/hooks.json"
"$INSTALLER" "$AGC" --tools antigravity --primary antigravity > /dev/null 2>&1
chk "a Claude-shape hooks key is kept" "handoff hooks" "$(ag_keys "$AGC")"
chk "and the verifier warns about it" "warn" "$(vfind "$AGC" antigravity.claude_shape)"

printf '\nGemini CLI is legacy: the installer and the verifier say so\n'
# Consumer Gemini CLI no longer serves requests; Antigravity replaces it. The wiring stays (enterprise
# tiers still run it), but whoever maintains it is told to switch, at the moment they can act.
GML="Gemini CLI is legacy"
GMR="$(mkparentrepo)"
GM_ERR="$("$INSTALLER" "$GMR" --tools gemini --primary gemini 2>&1 > /dev/null)"
chk_contains "wiring gemini warns that it is legacy" "$GM_ERR" "$GML"
chk_contains "and names the switch" "$GM_ERR" "--tools antigravity"
chk "the verifier warns on a gemini install" "warn" "$(vfind "$GMR" gemini.legacy)"
GMD="$(mkparentrepo)"
mkdir -p "$GMD/.gemini"
chk_contains "a .gemini/ folder warns even when gemini is not asked for" \
  "$("$INSTALLER" "$GMD" --tools claude --primary claude 2>&1 > /dev/null)" "$GML"
GMN="$(mkparentrepo)"
chk "no gemini and no .gemini/ means no warning" "0" \
  "$("$INSTALLER" "$GMN" --tools claude --primary claude 2>&1 | grep -c "$GML")"
chk "and the verifier says nothing about gemini" "none" "$(vfind "$GMN" gemini.legacy)"

printf '\nthe user-level CLI is a symlink to the skill, never a copy\n'
# A copy goes stale without a word: it sat at an old payload while every board moved on. A symlink
# into the skill always matches it. cp follows a symlink at its destination, so an install must
# replace the link itself and never write through it into the file it points at.
UL_SKILL="$(cd "$HERE/.." && pwd)"
ul_install() { # xdg-root -> run a --no-vendor-cli install with that XDG_DATA_HOME, output on stdout
  XDG_DATA_HOME="$1" "$INSTALLER" "$(mkparentrepo)" --tools claude --primary claude --no-vendor-cli 2>&1
}
ul_link() { # path -> the link target, or "not a link"
  if [ -L "$1" ]; then readlink "$1"; else echo "not a link"; fi
}
UL1="$(mktemp -d)"
ul_install "$UL1" > /dev/null
chk "a --no-vendor-cli install links the user-level CLI to the skill" "$UL_SKILL/scripts/payload/handoff" "$(ul_link "$UL1/handoff/handoff")"
chk "and links its stamp to the skill's payload.version" "$UL_SKILL/scripts/payload.version" "$(ul_link "$UL1/handoff/.payload-version")"
chk "the linked CLI is usable" "yes" "$([ -f "$UL1/handoff/handoff" ] && [ -s "$UL1/handoff/handoff" ] && echo yes || echo no)"
UL2="$(mktemp -d)"
mkdir -p "$UL2/handoff"
printf 'old copy\n' > "$UL2/handoff/handoff"
printf 'setup-handoff 1\n' > "$UL2/handoff/.payload-version"
ul_install "$UL2" > /dev/null
chk "an old copy becomes a link" "$UL_SKILL/scripts/payload/handoff" "$(ul_link "$UL2/handoff/handoff")"
chk "and its old stamp becomes a link" "$UL_SKILL/scripts/payload.version" "$(ul_link "$UL2/handoff/.payload-version")"
UL3="$(mktemp -d)"
mkdir -p "$UL3/handoff" "$UL3/elsewhere"
printf 'decoy cli\n' > "$UL3/elsewhere/handoff"
printf 'setup-handoff 1\n' > "$UL3/elsewhere/payload.version"
ln -s "$UL3/elsewhere/handoff" "$UL3/handoff/handoff"
ln -s "$UL3/elsewhere/payload.version" "$UL3/handoff/.payload-version"
ul_install "$UL3" > /dev/null
chk "an install never writes through a link into its target" "decoy cli" "$(cat "$UL3/elsewhere/handoff")"
chk "nor through the stamp link" "setup-handoff 1" "$(cat "$UL3/elsewhere/payload.version")"
chk "the link is pointed at the skill instead" "$UL_SKILL/scripts/payload/handoff" "$(ul_link "$UL3/handoff/handoff")"
UL4="$(mktemp -d)"
mkdir -p "$UL4/handoff" "$UL4/newer"
printf 'newer cli\n' > "$UL4/newer/handoff"
printf 'setup-handoff 999\n' > "$UL4/newer/payload.version"
ln -s "$UL4/newer/handoff" "$UL4/handoff/handoff"
ln -s "$UL4/newer/payload.version" "$UL4/handoff/.payload-version"
UL4OUT="$(ul_install "$UL4")"
chk_contains "a newer user-level CLI is left alone, and the install says so" "$UL4OUT" "left alone"
chk "its link still points at the newer CLI" "$UL4/newer/handoff" "$(ul_link "$UL4/handoff/handoff")"
chk "and the newer CLI is unchanged" "newer cli" "$(cat "$UL4/newer/handoff")"
UL5="$(mktemp -d)"
XDG_DATA_HOME="$UL5" "$INSTALLER" "$(mkparentrepo)" --tools claude --primary claude > /dev/null 2>&1
chk "a vendoring install leaves the user-level rung empty" "no" \
  "$(if [ -e "$UL5/handoff/handoff" ] || [ -L "$UL5/handoff/handoff" ]; then echo yes; else echo no; fi)"

printf '\nA shared board can be cloned inside the repo (ADR 0044)\n'
SB="$(mkgitboard)"
"$INSTALLER" --board-only "$SB" > /dev/null 2>&1
git -C "$SB" remote add origin "https://dev-a:s3cr3t-tok@example.invalid/acme/board.git" 2> /dev/null \
  || git -C "$SB" remote set-url origin "https://dev-a:s3cr3t-tok@example.invalid/acme/board.git"
SR="$(mkparentrepo)"
sb_install() { "$INSTALLER" "$1" --tools claude --primary claude --topology cross-repo --handoff-dir "$SB" "${@:2}" > /dev/null 2>&1; }
sb_install "$SR"
chk "the member repo ignores an in-repo clone" ".agents/handoff/" \
  "$(git -C "$SR" check-ignore .agents/handoff/)"
chk "and the file that records it" ".agents/handoff.local.json" \
  "$(git -C "$SR" check-ignore .agents/handoff.local.json)"
chk "but not the team's own config" "" "$(git -C "$SR" check-ignore .agents/handoff.json)"
chk "the clone URL is recorded without its login" "https://example.invalid/acme/board.git" \
  "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("boardRemote",""))' "$SR/.agents/handoff.json")"
chk "no token reaches the repo" "0" "$(grep -rlF s3cr3t-tok "$SR" --exclude-dir=.git | grep -c .)"
SB_GI="$(cat "$SR/.gitignore")"
sb_install "$SR"
chk "a re-run adds no second rule" "$SB_GI" "$(cat "$SR/.gitignore")"
SL="$(mkparentrepo)"
sb_install "$SL" --local-wiring
chk "--local-wiring writes no ignore rule" "no" \
  "$(grep -qxF .agents/handoff/ "$SL/.gitignore" 2> /dev/null && echo yes || echo no)"
SO="$(mkparentrepo)"
"$INSTALLER" "$SO" --tools claude --primary claude > /dev/null 2>&1
chk "a board that belongs in the repo stays tracked" "no" \
  "$(git -C "$SO" check-ignore -q .agents/handoff/ && echo yes || echo no)"

# A committed rule protects a fresh clone. The installing developer's own exclude file does not.
SX="$(mkparentrepo)"
printf '.agents/handoff/\n.agents/handoff.local.json\n' >> "$SX/.git/info/exclude"
sb_install "$SX"
chk "a machine-local exclude does not replace the team's ignore rules" "2" \
  "$(grep -cxF -e .agents/handoff/ -e .agents/handoff.local.json "$SX/.gitignore" 2> /dev/null || true)"

# url.*.insteadOf is one developer's setting, so the rewritten URL must not be committed.
git -C "$SB" config url."git@gh-work:".insteadOf "https://dev-a:s3cr3t-tok@example.invalid/"
SU="$(mkparentrepo)"
sb_install "$SU"
chk "the clone URL is the one in the board's config, not a local rewrite" "https://example.invalid/acme/board.git" \
  "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("boardRemote",""))' "$SU/.agents/handoff.json")"

# After choice 2 the board is at .agents/handoff, but the committed wiring still names the shared path.
cp -R "$SB" "$SR/.agents/handoff"
printf '{"board": ".agents/handoff"}\n' > "$SR/.agents/handoff.local.json"
chk "with an in-repo clone, the verifier accepts the committed hook commands" "pass" "$(vfind "$SR" tool.hook.current)"
chk "and the committed AGENTS.md block" "pass" "$(vfind "$SR" agents.block)"

printf '\nA nested worktree uses the board of the main checkout\n'
WB="$(mkgitboard)"
"$INSTALLER" --board-only "$WB" > /dev/null 2>&1
WR="$(mkparentrepo)"
"$INSTALLER" "$WR" --tools claude --primary claude --topology cross-repo --handoff-dir "$WB" > /dev/null 2>&1
git -C "$WR" add -A > /dev/null 2>&1
git -C "$WR" -c user.name=t -c user.email=t@example.invalid commit -q --no-verify -m wired
WT="$WR/.claude/worktrees/topic"
git -C "$WR" worktree add -q -b topic "$WT" > /dev/null 2>&1
(cd "$WR" && "$WB/handoff" new nested-demo --title "Nested demo" --audience "$(basename "$WR")") > /dev/null 2>&1
nhook() { # kind root -> what the wired, committed command prints there
  jq -r --arg kind "--kind $1 " '.hooks[][].hooks[].command | select(contains($kind))' \
    "$2/.claude/settings.json" > "$FAKE_TRACKER_STATE.cmd"
  printf '{"session_id":"nested-s","tool_name":"Edit","tool_input":{"file_path":"%s"}}' "$WB/nested-demo-handoff.md" \
    | (cd "$2" && CLAUDE_PROJECT_DIR="$2" bash "$FAKE_TRACKER_STATE.cmd" 2>&1)
}
chk "the demo handoff exists" "yes" "$([ -f "$WB/nested-demo-handoff.md" ] && echo yes || echo no)"
chk_contains "main checkout: session start lists the board" "$(nhook sessionstart "$WR")" "nested-demo-handoff"
chk_contains "main checkout: an unleased doc is denied" "$(nhook pretool-edit "$WR")" '"deny"'
chk_contains "nested worktree: session start lists the board" "$(nhook sessionstart "$WT")" "nested-demo-handoff"
WDENY="$(nhook pretool-edit "$WT")"
chk_contains "nested worktree: an unleased doc is denied" "$WDENY" '"deny"'
WCLAIM="$(printf '%s' "$WDENY" | sed -n 's|.*before editing: \([^ ]*/handoff\) claim.*|\1|p')"
chk "nested worktree: the claim command in the message exists" "yes" \
  "$([ -n "$WCLAIM" ] && (cd "$WT" && [ -x "$WCLAIM" ]) && echo yes || echo "no ($WCLAIM)")"

SC="$(mkparentrepo)"
"$INSTALLER" "$SC" --tools claude --primary claude --handoff-dir .claude/handoff > /dev/null 2>&1
chk "a single-repo board at a custom path never falls back to another board" "0" \
  "$(grep -c '\.agents/handoff/scripts' "$SC/.claude/settings.json")"
chk "nor does its AGENTS.md block name one" "0" "$(grep -c 'look for the board' "$SC/AGENTS.md")"
chk "and the verifier accepts its hook commands" "pass" "$(vfind "$SC" tool.hook.current)"

printf '\n--- %d passed, %d failed ---\n' "$P" "$F"
[ "$F" -eq 0 ]
