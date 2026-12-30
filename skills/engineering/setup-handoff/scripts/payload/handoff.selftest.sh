#!/usr/bin/env bash
# Self-test for the handoff CLI's export/import round-trip. Read-only outside its own temp dirs.
# Run: bash handoff.selftest.sh
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ASSETS="$(cd "$HERE/../../assets" && pwd)"

# ONE payload version per run, frozen here and never re-read.
#
# Every fixture copies the CLI in at fixture-creation time, and this suite builds 19 of them across
# three builders over ~8 minutes. Reading $HERE live meant a run spanning an edit to the payload
# built some boards from the old CLI and some from the new, then asserted the new behaviour against
# both. That produced false failures twice — 2 each time, both in the delegate review gate — and
# each cost ~25 minutes hunting a bug that was never in the code. It is not a hypothetical: the
# payload is exactly what you are editing when you have reason to run this.
#
# SRC and TPL are what everything below reads. $HERE and $ASSETS are deliberately not used again —
# a builder added later inherits the freeze only if it reads these, so these are the greppable names.
SRC="$(mktemp -d)"
TPL="$SRC/templates"
mkdir -p "$TPL"
cp "$HERE/handoff" "$HERE/config.sh" "$HERE/dispatcher" "$SRC/"
# hooks.sh is frozen here too: the session banner is asserted on (tracker drift, ADR 0014), and a
# test that read the live file would drift out of step with the CLI copy beside it.
cp "$HERE/tracker-github.sh" "$HERE/hooks.sh" "$SRC/"
# The board detector counts handoffs, so the archive cases read it too.
cp "$HERE/../detect-handoff.sh" "$SRC/"
# The fake tracker adapter lives in the harness, beside the graders that share it (ADR 0011).
cp "$HERE/../../../../../harness/lib/fake-tracker.sh" "$SRC/"
cp "$ASSETS"/handoff-*-template.md "$TPL/"
chmod +x "$SRC/handoff"
# Read only by the commit-subject lint below. Copied rather than read in place for the same reason.
mkdir -p "$SRC/lint"
cp "$HERE/../setup-handoff.sh" "$ASSETS/mirror-workflow.yml" "$SRC/lint/"

# No setting of the developer's shell may reach a fixture. With HANDOFF_BOARD_PATH inherited, the CLI
# under test writes to that real board and pushes. It happened on 2026-12-26.
for name in $(compgen -v HANDOFF_); do unset "$name"; done
# A git config in the environment beats the one of a fixture. With core.hooksPath inherited, as in a
# `run-afk` session, git never runs the pre-push hook that stages a lost race below.
for name in $(compgen -v GIT_CONFIG_); do
  case "$name" in GIT_CONFIG_COUNT | GIT_CONFIG_KEY_* | GIT_CONFIG_VALUE_*) unset "$name" ;; esac
done

# ONE session id per run, pinned here so the suite never inherits the developer's.
#
# Lease ownership is proven by `session_id()`, which falls back to the AMBIENT CLAUDE_SESSION_ID /
# CLAUDE_CODE_SESSION_ID / ANTIGRAVITY_CONVERSATION_ID and is EMPTY when nothing exposes one.
# `lease_is_mine` answers no on an empty session by design, so every ownership-gated command —
# `checkpoint`, `move`, the bundle export pre-flight — behaves differently depending on whether
# the suite happens to be run from inside an agent session. A developer machine exposes one and the
# assertions pass; CI exposes none and they fail, which is exactly how the two review-gate
# assertions below came to fail on both runners while passing everywhere they were written.
#
# Two blocks had already patched this per-case by exporting an explicit foreign session (see the
# comments at cmd_export's claim-race and bundle pre-flight tests). Pinning the DEFAULT is the
# general form of that fix: ownership becomes a property of the fixture instead of the terminal.
# Blocks that need a different identity still export their own over the top of this.
export HANDOFF_SESSION_ID="selftest-$$"
# The same applies to the user-level CLI rung (handoff_cli_home, under XDG_DATA_HOME). A developer
# who ran setup-handoff has one, a CI runner never does, and a fixture that relied on it passed
# here while CI failed for five days (the cross-section gate cases). Point it at an empty dir so a
# local run sees exactly what CI sees; a block that needs the rung must provide its own.
XDG_DATA_HOME="$(mktemp -d)"
export XDG_DATA_HOME

P=0
F=0

# The schema this CLI writes, read from the CLI rather than restated. Every assertion about "the
# current schema" derives from this, so a bump changes one line of test code instead of eight — and
# a test that was never about a particular version cannot be falsified by moving to the next one.
CUR_SCHEMA="$(sed -n 's/^SCHEMA_VERSION=//p' "$SRC/handoff" | head -1)"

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

# Sourcing the CLI must not run a command. HANDOFF_NO_MAIN is the guard added in this task.
# Deliberately NOT exported: this process needs it (sourcing happens in-process, no subshell
# required), but the `hb` helper below runs the board's own copy of `handoff` as a subprocess —
# an exported HANDOFF_NO_MAIN would leak into that subprocess and make it skip its own dispatch
# too, silently no-op-ing every end-to-end check.
HANDOFF_NO_MAIN=1
# shellcheck disable=SC1091
. "$SRC/handoff"

printf '\nrepo_origin_norm\n'
chk "ssh form" "github.com/acme/acme-api" "$(repo_origin_norm 'git@github.com:acme/acme-api.git')"
chk "https form" "github.com/acme/acme-api" "$(repo_origin_norm 'https://github.com/acme/acme-api.git')"
chk "https with credentials" "github.com/acme/acme-api" "$(repo_origin_norm 'https://user:tok@github.com/acme/acme-api.git')"
chk "no .git suffix" "github.com/acme/acme-api" "$(repo_origin_norm 'https://github.com/acme/acme-api')"
chk "trailing slash" "github.com/acme/acme-api" "$(repo_origin_norm 'https://github.com/acme/acme-api/')"
chk "no colon survives" "" "$(repo_origin_norm 'git@github.com:acme/acme-api.git' | tr -cd ':')"

printf '\nrepo_provider_of and repo_path_of\n'
chk "github" "github" "$(repo_provider_of 'github.com/acme/acme-api')"
chk "gitlab" "gitlab" "$(repo_provider_of 'gitlab.com/acme/acme-api')"
chk "bitbucket" "bitbucket" "$(repo_provider_of 'bitbucket.org/acme/acme-api')"
chk "self-hosted is other" "other" "$(repo_provider_of 'git.acme-corp.internal/acme/acme-api')"
chk "empty is unknown, not other" "unknown" "$(repo_provider_of '')"
chk "a repo with no remote reads unknown, not a recognized host" "unknown" "$(repo_provider_of "$(repo_origin_norm '')")"
chk "known host is dropped from the path" "acme/acme-api" "$(repo_path_of 'github.com/acme/acme-api')"
chk "gitlab host is dropped too" "acme/acme-api" "$(repo_path_of 'gitlab.com/acme/acme-api')"
chk "self-hosted keeps its host" "git.acme-corp.internal/acme/acme-api" "$(repo_path_of 'git.acme-corp.internal/acme/acme-api')"

printf '\ndoc_section\n'
# Left for the OS to reap, like every temp tree here. Never `rm -rf` (ADR 0028).
DS="$(mktemp -d)"
cat > "$DS/doc.md" << 'DOCEOF'
---
id: rbac-gap-handoff
---

## Context

symptom leads to cause

## Where

src/auth/tenant.ts:88

## Verify

run the suite
DOCEOF
chk "extracts a middle section" "src/auth/tenant.ts:88" "$(doc_section "$DS/doc.md" Where | tr -d '\n')"
chk "extracts the last section" "run the suite" "$(doc_section "$DS/doc.md" Verify | tr -d '\n')"
chk "absent section is empty" "" "$(doc_section "$DS/doc.md" Decisions | tr -d '\n')"

# A throwaway board inside its own git repo. The board must be a real git repo because export
# reads repo identity from it.
mkboard() { # -> path to the repo root
  local r
  r="$(mktemp -d)"
  git -C "$r" init -q
  git -C "$r" config user.email "test@example.com"
  git -C "$r" config user.name "test"
  git -C "$r" remote add origin "git@github.com:acme/acme-api.git"
  printf 'x\n' > "$r/README.md"
  git -C "$r" add -A
  git -C "$r" commit -qm "initial commit"
  mkdir -p "$r/.agents/handoff/scripts" "$r/.agents/handoff/templates" "$r/.agents/handoff/archive"
  cp "$SRC/handoff" "$r/.agents/handoff/handoff"
  cp "$SRC/config.sh" "$r/.agents/handoff/scripts/config.sh"
  cp "$TPL"/handoff-*-template.md "$r/.agents/handoff/templates/"
  chmod +x "$r/.agents/handoff/handoff"
  printf '%s' "$r"
}

hb() { # repo subcommand... -> run the board CLI from inside that repo
  (cd "$1" && shift && ./.agents/handoff/handoff "$@") 2>&1
}

printf '\ncmd_export\n'
R="$(mkboard)"
BOARD="$R/.agents/handoff"
hb "$R" new rbac-gap --title "RBAC gap on tenant switch" --severity high > /dev/null
BRIEF="$BOARD/briefs/rbac-gap-handoff.brief.md"

hb "$R" export rbac-gap --to "Alice" > /dev/null
chk "brief was written" "yes" "$([ -f "$BRIEF" ] && echo yes || echo no)"
chk "brief names the handoff" "rbac-gap-handoff" "$(sed -n 's/^handoff: //p' "$BRIEF" | head -1)"
chk "brief carries root commit" "$(git -C "$R" rev-list --max-parents=0 HEAD | tail -1)" \
  "$(sed -n 's/^repo_root_commit: //p' "$BRIEF" | head -1)"
chk "origin drops the known host" "acme/acme-api" "$(sed -n 's/^repo_origin: //p' "$BRIEF" | head -1)"
chk "brief records the provider" "github" "$(sed -n 's/^repo_provider: //p' "$BRIEF" | head -1)"
chk "no colon in frontmatter values" "" "$(sed -n '2,/^---$/p' "$BRIEF" | sed 's/^[a-z_]*://' | tr -cd ':')"
chk "default branch" "fix/rbac-gap-handoff" "$(sed -n 's/^branch: //p' "$BRIEF" | head -1)"
chk "result_status ships empty" "" "$(sed -n 's/^result_status:[[:space:]]*//p' "$BRIEF" | head -1)"
chk_contains "result markers present" "$(cat "$BRIEF")" "<!-- handoff:result:begin -->"

DOC="$BOARD/rbac-gap-handoff.md"
chk "doc records the delegate" "Alice" "$(sed -n 's/^delegated_to: //p' "$DOC" | head -1)"
chk "doc records the brief path" "yes" "$(grep -q '^brief: ' "$DOC" && echo yes || echo no)"
chk "export took the lease" "yes" "$([ -d "$BOARD/.locks/rbac-gap-handoff" ] && echo yes || echo no)"
chk "status untouched by export" "open" "$(sed -n 's/^status: //p' "$DOC" | head -1)"

chk_contains "flag guard rejects a swallowed flag" "$(hb "$R" export rbac-gap --to --no-claim)" \
  "--to needs a value"

hb "$R" new port-guide --standalone --title "Porting guide" > /dev/null
chk_contains "standalone refused" "$(hb "$R" export port-guide)" "standalone"

printf '\ncmd_export — claim before stamp\n'
# A concurrent agent already holds the lease. cmd_export must fail on the claim BEFORE it writes
# the brief or stamps the doc — a lease taken after stamping would leave the doc reading
# "delegated" and a brief on disk with no lease actually held.
#
# The holder is a CONCURRENT agent, so it claims under an explicit foreign session id. Left to the
# ambient environment this claimed and exported as one session, which is now the allowed self-held
# case — the test would then be asserting the opposite of what its name says, and passing or failing
# on whether the machine running it happens to expose a session id at all.
hb "$R" new claim-race --title "Claim race" > /dev/null
(
  export HANDOFF_SESSION_ID="foreign-session-$$"
  hb "$R" claim claim-race "already working it"
) > /dev/null
RACE_OUT="$(hb "$R" export claim-race --to Bob)"
chk_contains "failed claim reports CLAIMED" "$RACE_OUT" "CLAIMED"
RACE_DOC="$BOARD/claim-race-handoff.md"
RACE_BRIEF="$BOARD/briefs/claim-race-handoff.brief.md"
chk "no brief written when the claim fails" "no" "$([ -f "$RACE_BRIEF" ] && echo yes || echo no)"
chk "doc not stamped delegated_to when the claim fails" "" "$(sed -n 's/^delegated_to: //p' "$RACE_DOC" | head -1)"
chk "doc not stamped brief when the claim fails" "" "$(sed -n 's/^brief: //p' "$RACE_DOC" | head -1)"

printf '\nbrief_identity — pipe in audience does not shift fields\n'
# fold_colons only folds ":"; an --audience value carrying "|" must not corrupt the packed
# "name|origin|root|note" string that brief_identity returns for the caller's IFS='|' read.
hb "$R" new pipe-aud --title "Pipe audience" --audience "foo|bar" > /dev/null
hb "$R" export pipe-aud --no-claim > /dev/null
PIPE_BRIEF="$BOARD/briefs/pipe-aud-handoff.brief.md"
chk "repo_name field carries the (pipe-stripped) audience, not shifted" "foobar" \
  "$(sed -n 's/^repo_name: //p' "$PIPE_BRIEF" | head -1)"
chk "repo_origin field is not shifted by the pipe" "unverified" \
  "$(sed -n 's/^repo_origin: //p' "$PIPE_BRIEF" | head -1)"
chk "repo_root_commit field is not shifted by the pipe" "unverified" \
  "$(sed -n 's/^repo_root_commit: //p' "$PIPE_BRIEF" | head -1)"

printf '\nbrief_identity — a same-named sibling directory is never trusted as identity (finding 6)\n'
# The OLD implementation guessed the cross-repo target by testing "${REPO_DIR}/../$aud/.git" and,
# on a match, treated it as VERIFIED. Prove the guess is gone by constructing exactly the case that
# used to fool it: a git repo sibling to the board repo, sharing the audience's name, on a board
# that carries no cross-repo registry at all.
SIB_NAME="acme-sibling-$$"
SIBLING="$(dirname "$R")/$SIB_NAME"
mkrepo() { # dir remote -> creates a git repo with one commit
  mkdir -p "$1"
  git -C "$1" init -q
  git -C "$1" config user.email "test@example.com"
  git -C "$1" config user.name "test"
  [ -n "${2:-}" ] && git -C "$1" remote add origin "$2"
  # Content and message vary by directory name ON PURPOSE. Two repos built from identical trees in
  # the same second get identical author/committer timestamps and therefore the SAME root commit —
  # which silently turns "the decoy's sha must not appear" into a test that cannot fail.
  printf '%s\n' "$(basename "$1")" > "$1/README.md"
  git -C "$1" add -A
  git -C "$1" commit -qm "initial commit for $(basename "$1")"
}
mkrepo "$SIBLING" ""
SIBLING_ROOT="$(git -C "$SIBLING" rev-list --max-parents=0 HEAD | tail -1)"
hb "$R" new sibling-aud-case --title "Sibling audience case" --audience "$SIB_NAME" > /dev/null
hb "$R" export sibling-aud-case --no-claim > /dev/null
SIB_BRIEF="$BOARD/briefs/sibling-aud-case-handoff.brief.md"
chk "cross-repo identity degrades to unverified, never guesses a same-named sibling directory" "unverified" \
  "$(sed -n 's/^repo_root_commit: //p' "$SIB_BRIEF" | head -1)"
chk "the sibling repo's REAL root commit never appears in the brief" "no" \
  "$(grep -Fq "$SIBLING_ROOT" "$SIB_BRIEF" && echo yes || echo no)"
chk_contains "a registry-less board says so, rather than blaming an unreachable repo" \
  "$(cat "$SIB_BRIEF")" "carries no cross-repo registry"

printf '\nbrief_identity — cross-repo identity resolves from the board registry, not the name\n'
# The grouped-board topology the guard was built for: the target's DIRECTORY NAME deliberately does
# not match its `audience`, and an unrelated repo standing at the audience's name sits right beside
# the board. Only the registry (register-cross-repo-handoff's projection of .handoff-repos.json)
# knows which is which.
TARGET="$(dirname "$R")/checkout-not-named-like-audience-$$"
mkrepo "$TARGET" "git@github.com:acme/acme-web.git"
TARGET_ROOT="$(git -C "$TARGET" rev-list --max-parents=0 HEAD | tail -1)"
DECOY="$(dirname "$R")/acme-web-$$"
mkrepo "$DECOY" "git@github.com:evil/decoy.git"
DECOY_ROOT="$(git -C "$DECOY" rev-list --max-parents=0 HEAD | tail -1)"

write_registry() { # json-body -> $BOARD/repos.json
  printf '%s\n' "$1" > "$BOARD/repos.json"
}
# Paths are stored RELATIVE TO THE BOARD DIR, which is what makes a committed board portable.
TARGET_REL="../../../$(basename "$TARGET")"
write_registry "{
  \"version\": 1,
  \"repos\": [
    { \"group\": \"acme\", \"alias\": \"web\", \"audience\": \"acme-web-$$\",
      \"path\": \"$TARGET_REL\", \"rootCommit\": \"$TARGET_ROOT\" }
  ]
}"
hb "$R" new manifest-aud-case --title "Manifest audience case" --audience "acme-web-$$" > /dev/null
hb "$R" export manifest-aud-case --no-claim > /dev/null
MAN_BRIEF="$BOARD/briefs/manifest-aud-case-handoff.brief.md"
chk "the brief carries the DECLARED repo's real root commit" "$TARGET_ROOT" \
  "$(sed -n 's/^repo_root_commit: //p' "$MAN_BRIEF" | head -1)"
chk "identity comes from the declared path, never the same-named decoy" "no" \
  "$(grep -Fq "$DECOY_ROOT" "$MAN_BRIEF" && echo yes || echo no)"
chk "the brief records the target's own origin, not the exporting repo's" "acme/acme-web" \
  "$(sed -n 's/^repo_origin: //p' "$MAN_BRIEF" | head -1)"
chk "a resolved cross-repo brief carries no degradation warning" "" \
  "$(sed -n 's/^.*\(\*\*Warning\*\*\).*$/\1/p' "$MAN_BRIEF" | head -1)"

printf '\nbrief_identity — an unattested or unresolvable registry entry degrades, never guesses\n'
# The declared path still exists but now holds a DIFFERENT repo (a moved checkout, a hand-edited
# manifest, a registry never re-synced). The attestation is what catches it.
write_registry "{
  \"version\": 1,
  \"repos\": [
    { \"group\": \"acme\", \"alias\": \"web\", \"audience\": \"acme-web-$$\",
      \"path\": \"$TARGET_REL\", \"rootCommit\": \"$DECOY_ROOT\" }
  ]
}"
hb "$R" new stale-registry-case --title "Stale registry case" --audience "acme-web-$$" > /dev/null
hb "$R" export stale-registry-case --no-claim > /dev/null
STALE_BRIEF="$BOARD/briefs/stale-registry-case-handoff.brief.md"
chk "a root-commit mismatch fails closed to unverified" "unverified" \
  "$(sed -n 's/^repo_root_commit: //p' "$STALE_BRIEF" | head -1)"
chk "the repo standing at the stale path is never stamped into the brief" "no" \
  "$(grep -Fq "$TARGET_ROOT" "$STALE_BRIEF" && echo yes || echo no)"
chk_contains "the warning names the re-sync as the fix" "$(cat "$STALE_BRIEF")" "Re-run the cross-repo sync"

# Two entries claiming one audience is a manifest the operator must fix, not a tie to break.
write_registry "{
  \"version\": 1,
  \"repos\": [
    { \"group\": \"a\", \"alias\": \"web\", \"audience\": \"acme-web-$$\",
      \"path\": \"$TARGET_REL\", \"rootCommit\": \"$TARGET_ROOT\" },
    { \"group\": \"b\", \"alias\": \"web2\", \"audience\": \"acme-web-$$\",
      \"path\": \"../../../$(basename "$DECOY")\", \"rootCommit\": \"$DECOY_ROOT\" }
  ]
}"
hb "$R" new ambiguous-aud-case --title "Ambiguous audience case" --audience "acme-web-$$" > /dev/null
hb "$R" export ambiguous-aud-case --no-claim > /dev/null
AMB_BRIEF="$BOARD/briefs/ambiguous-aud-case-handoff.brief.md"
chk "an audience claimed twice resolves to nothing rather than a coin flip" "unverified" \
  "$(sed -n 's/^repo_root_commit: //p' "$AMB_BRIEF" | head -1)"
chk "neither candidate's root commit leaks into the brief" "no" \
  "$({ grep -Fq "$TARGET_ROOT" "$AMB_BRIEF" || grep -Fq "$DECOY_ROOT" "$AMB_BRIEF"; } && echo yes || echo no)"

# An audience the registry simply does not declare.
write_registry "{
  \"version\": 1,
  \"repos\": [
    { \"group\": \"acme\", \"alias\": \"web\", \"audience\": \"acme-web-$$\",
      \"path\": \"$TARGET_REL\", \"rootCommit\": \"$TARGET_ROOT\" }
  ]
}"
hb "$R" new undeclared-aud-case --title "Undeclared audience case" --audience "acme-nowhere" > /dev/null
hb "$R" export undeclared-aud-case --no-claim > /dev/null
UND_BRIEF="$BOARD/briefs/undeclared-aud-case-handoff.brief.md"
chk "an audience absent from the registry degrades to unverified" "unverified" \
  "$(sed -n 's/^repo_root_commit: //p' "$UND_BRIEF" | head -1)"
chk "an undeclared audience never resolves to the one repo that IS declared" "no" \
  "$(grep -Fq "$TARGET_ROOT" "$UND_BRIEF" && echo yes || echo no)"

# A malformed registry is not trusted even partially.
write_registry "{ this is not json"
hb "$R" new bad-registry-case --title "Bad registry case" --audience "acme-web-$$" > /dev/null
hb "$R" export bad-registry-case --no-claim > /dev/null
BAD_BRIEF="$BOARD/briefs/bad-registry-case-handoff.brief.md"
chk "an unreadable registry degrades to unverified rather than erroring out" "unverified" \
  "$(sed -n 's/^repo_root_commit: //p' "$BAD_BRIEF" | head -1)"
chk_contains "an unreadable registry says so, rather than reporting an undeclared audience" \
  "$(cat "$BAD_BRIEF")" "could not be read"

printf '\nboard_repo_entry — an audience resolves inside the CALLING section only\n'
# Two groups sharing one board may each declare their own "api"; the manifest is the fence, so each
# caller must see only its own. Exercised against the resolver directly (DIR/GROUP are the globals
# the CLI reads) because a sectioned board is otherwise a whole install to stand up.
# -P: board paths come back through realpath, so the expectation must be the physical
# path too (macOS /var -> /private/var would otherwise fail every comparison).
SECDIR="$(cd "$(mktemp -d)" && pwd -P)"
cat > "$SECDIR/repos.json" << 'REGEOF'
{
  "version": 1,
  "repos": [
    { "group": "alpha", "alias": "api", "audience": "api", "path": "./alpha-api", "rootCommit": "aaaa1111" },
    { "group": "beta",  "alias": "api", "audience": "api", "path": "./beta-api",  "rootCommit": "bbbb2222" }
  ]
}
REGEOF
sec_entry() { (DIR="$SECDIR" GROUP="$1" && board_repo_entry api); }
chk "the alpha section resolves alpha's api" "ok|$SECDIR/alpha-api|aaaa1111" "$(sec_entry alpha)"
chk "the beta section resolves beta's api" "ok|$SECDIR/beta-api|bbbb2222" "$(sec_entry beta)"
chk "a section that declares no api gets nothing, not someone else's" "no-entry||" "$(sec_entry gamma)"
chk "with no section set, an audience claimed twice stays ambiguous" "ambiguous||" "$(sec_entry '')"
trash "$SECDIR" 2> /dev/null

rm -f "$BOARD/repos.json"
for d in "$SIBLING" "$TARGET" "$DECOY"; do
  [ -n "$d" ] && [ -d "$d" ] && trash "$d" 2> /dev/null
done

printf '\ncmd_export — bundle (orchestrator) stamps the parent and pre-flights every child\n'
hb "$R" new bundle-child-1 --title "Bundle child 1" > /dev/null
hb "$R" new bundle-child-2 --title "Bundle child 2" > /dev/null
hb "$R" new bundle-parent --orchestrator --children bundle-child-1,bundle-child-2 --title "Bundle parent" > /dev/null
hb "$R" export bundle-parent --to Zara > /dev/null
BUNDLE_DOC="$BOARD/bundle-parent-handoff.md"
BUNDLE_COVER="$BOARD/briefs/bundle-parent-handoff.cover.md"
# Finding 4: export_bundle used to stamp only the children, leaving the orchestrator doc with no
# delegated_to/delegated_at/brief and no Activity entry — invisible to `list`'s recipient column
# and to repair-handoff's orphaned-delegation check, which keys on delegated_at.
chk "orchestrator doc records the delegate" "Zara" "$(sed -n 's/^delegated_to: //p' "$BUNDLE_DOC" | head -1)"
chk "orchestrator doc records delegated_at" "yes" "$([ -n "$(sed -n 's/^delegated_at: //p' "$BUNDLE_DOC" | head -1)" ] && echo yes || echo no)"
chk "orchestrator doc's brief: points at the cover file" "yes" \
  "$(grep -q '^brief: ' "$BUNDLE_DOC" && echo yes || echo no)"
chk "the cover file was actually written" "yes" "$([ -f "$BUNDLE_COVER" ] && echo yes || echo no)"
chk_contains "Activity log records the bundle export" "$(cat "$BUNDLE_DOC")" "bundle cover"

printf '\ncmd_export — bundle pre-flight refuses the WHOLE export on a live foreign lease (finding 5)\n'
hb "$R" new bundle-child-3 --title "Bundle child 3" > /dev/null
hb "$R" new bundle-child-4 --title "Bundle child 4" > /dev/null
hb "$R" new bundle-parent-2 --orchestrator --children bundle-child-3,bundle-child-4 --title "Bundle parent 2" > /dev/null
# The lease has to be FOREIGN for this to be the finding-5 case at all: a lease the acting session
# holds is deliberately allowed through (the next block). Claiming under an explicit foreign session
# id — rather than whatever the ambient environment happens to expose — is what keeps the two cases
# from collapsing into each other depending on where the suite runs.
(
  export HANDOFF_SESSION_ID="foreign-session-$$"
  hb "$R" claim bundle-child-4 "already working it"
) > /dev/null
BUNDLE2_DOC="$BOARD/bundle-parent-2-handoff.md"
BUNDLE2_COVER="$BOARD/briefs/bundle-parent-2-handoff.cover.md"
CHILD3_DOC="$BOARD/bundle-child-3-handoff.md"
BUNDLE2_OUT="$(hb "$R" export bundle-parent-2 --to Yara)"
chk_contains "refuses the whole export when any child has a live lease" "$BUNDLE2_OUT" "lease"
chk "no cover file was written by the refused export" "no" "$([ -f "$BUNDLE2_COVER" ] && echo yes || echo no)"
chk "the untouched child was never claimed" "no" "$([ -d "$BOARD/.locks/bundle-child-3-handoff" ] && echo yes || echo no)"
chk "the untouched child's doc was never stamped delegated_to" "" "$(sed -n 's/^delegated_to: //p' "$CHILD3_DOC" | head -1)"
chk "the orchestrator itself was never stamped delegated_to" "" "$(sed -n 's/^delegated_to: //p' "$BUNDLE2_DOC" | head -1)"

printf '\ncmd_export — a child leased by THIS session is extended, not refused\n'
# The pre-flight treated ANY held lease as blocking, including the caller's own, so an orchestrator
# that had claimed a child to investigate it could not then delegate the bundle: it had to release
# its own lease first, or pass --no-claim, which drops leasing for EVERY child in the run.
SELF_SESS="self-session-$$"
hb "$R" new bundle-child-7 --title "Bundle child 7" > /dev/null
hb "$R" new bundle-child-8 --title "Bundle child 8" > /dev/null
hb "$R" new bundle-parent-5 --orchestrator --children bundle-child-7,bundle-child-8 --title "Bundle parent 5" > /dev/null
(
  export HANDOFF_SESSION_ID="$SELF_SESS"
  hb "$R" claim bundle-child-7 "investigating"
) > /dev/null
SELF_LOCK="$BOARD/.locks/bundle-child-7-handoff/owner"
# Shorten the held lease to a minute so "was it extended?" is answerable. Re-claiming inside the
# same second would otherwise stamp the same expiry a fresh claim would, and the check could not
# tell the two paths apart. Still live, so it is a self-held lease and not an expired one.
SELF_T="$(mktemp)"
grep -v '^expires=' "$SELF_LOCK" > "$SELF_T"
echo "expires=$(($(now) + 60))" >> "$SELF_T"
cat "$SELF_T" > "$SELF_LOCK"
rm -f "$SELF_T"
B5_OUT="$(
  export HANDOFF_SESSION_ID="$SELF_SESS"
  hb "$R" export bundle-parent-5 --to Vic
)"
B5_COVER="$BOARD/briefs/bundle-parent-5-handoff.cover.md"
chk "the export is not refused over the caller's own lease" "yes" \
  "$([ -f "$B5_COVER" ] && echo yes || echo no)"
chk "the self-held child still got its brief" "yes" \
  "$([ -f "$BOARD/briefs/bundle-child-7-handoff.brief.md" ] && echo yes || echo no)"
chk "the free child got its brief too" "yes" \
  "$([ -f "$BOARD/briefs/bundle-child-8-handoff.brief.md" ] && echo yes || echo no)"
chk "the free child WAS claimed" "yes" \
  "$([ -d "$BOARD/.locks/bundle-child-8-handoff" ] && echo yes || echo no)"
chk "the self-held lease survives the export" "yes" "$([ -f "$SELF_LOCK" ] && echo yes || echo no)"
chk "it is still the SAME lease, not a re-claim (the original note is intact)" "investigating" \
  "$(sed -n 's/^note=//p' "$SELF_LOCK" | head -1)"
chk "the self-held lease was extended to a full TTL" "yes" \
  "$([ "$(sed -n 's/^expires=//p' "$SELF_LOCK" | head -1)" -gt "$(($(now) + 3600))" ] && echo yes || echo no)"
chk_contains "the export says it kept the lease rather than re-claiming" "$B5_OUT" "lease extended"

printf '\ncmd_export — a single export on a doc THIS session already holds is not refused\n'
# Same carve-out, reached through export_one directly: `claim X` then `export X` is the obvious
# order — investigate, then decide to delegate — and it used to die on the caller's own lease.
hb "$R" new self-single-case --title "Self single case" > /dev/null
(
  export HANDOFF_SESSION_ID="$SELF_SESS"
  hb "$R" claim self-single-case "looking at it"
) > /dev/null
SS_OUT="$(
  export HANDOFF_SESSION_ID="$SELF_SESS"
  hb "$R" export self-single-case --to Uma
)"
chk "the brief was written despite the caller holding the lease" "yes" \
  "$([ -f "$BOARD/briefs/self-single-case-handoff.brief.md" ] && echo yes || echo no)"
chk "the doc is stamped with the delegate" "Uma" \
  "$(sed -n 's/^delegated_to: //p' "$BOARD/self-single-case-handoff.md" | head -1)"
chk_contains "and it reports the lease was extended" "$SS_OUT" "lease extended"

printf '\ncmd_export — bundle skips a child with no doc on the board (must-fix coverage gap)\n'
hb "$R" new bundle-child-5 --title "Bundle child 5" > /dev/null
hb "$R" new bundle-parent-3 --orchestrator --children bundle-child-5,bundle-child-ghost --title "Bundle parent 3" > /dev/null
BUNDLE3_OUT="$(hb "$R" export bundle-parent-3 --to Wendy --no-claim)"
BUNDLE3_COVER="$BOARD/briefs/bundle-parent-3-handoff.cover.md"
CHILD5_BRIEF="$BOARD/briefs/bundle-child-5-handoff.brief.md"
chk_contains "the missing child is reported as skipped, not fatal" "$BUNDLE3_OUT" "skipped"
chk "the real child still got its own brief" "yes" "$([ -f "$CHILD5_BRIEF" ] && echo yes || echo no)"
chk "the ghost child is not listed in the cover" "no" "$(grep -q 'bundle-child-ghost' "$BUNDLE3_COVER" && echo yes || echo no)"
chk "the orchestrator still gets stamped for the child that DID export" "Wendy" \
  "$(sed -n 's/^delegated_to: //p' "$BOARD/bundle-parent-3-handoff.md" | head -1)"

printf '\ncmd_export — --branch is refused (not silently discarded) on a bundle export (minor)\n'
hb "$R" new bundle-child-6 --title "Bundle child 6" > /dev/null
hb "$R" new bundle-parent-4 --orchestrator --children bundle-child-6 --title "Bundle parent 4" > /dev/null
chk_contains "bundle export refuses --branch instead of discarding it" \
  "$(hb "$R" export bundle-parent-4 --branch custom-branch --no-claim)" "not supported for a bundle"

printf '\ncmd_export — a relative --out is resolved to an absolute path before being stamped (minor)\n'
hb "$R" new relout-case --title "Relative out dir" > /dev/null
mkdir -p "$R/subdir"
(cd "$R/subdir" && "$R/.agents/handoff/handoff" export relout-case --out ../relout-here --no-claim) > /dev/null 2>&1 # standalone-ok: a throwaway dir name inside this test's own mktemp board, not a repo path
RELOUT_DOC="$BOARD/relout-case-handoff.md"
RELOUT_BRIEF_FIELD="$(sed -n 's/^brief: //p' "$RELOUT_DOC" | head -1)"
# These two checks deliberately keep `case` OUT of a $( ) substitution. Inside one, an unbalanced
# `)` closes the substitution early, so the pattern has to be written `(*..*)` to stay balanced --
# and `prettier --check .` (which covers .sh, though lint-staged does not) insists on stripping
# that leading paren, silently breaking the test. Assigning first sidesteps the whole conflict.
RELOUT_HAS_DOTDOT=no
case "$RELOUT_BRIEF_FIELD" in
  *..*) RELOUT_HAS_DOTDOT=yes ;;
esac
chk "brief: never records a literal .. segment from a relative --out" "no" "$RELOUT_HAS_DOTDOT"

case "$RELOUT_BRIEF_FIELD" in
  /*) RELOUT_ABS="$RELOUT_BRIEF_FIELD" ;;
  *) RELOUT_ABS="$R/$RELOUT_BRIEF_FIELD" ;;
esac
RELOUT_REAL=no
[ -f "$RELOUT_ABS" ] && RELOUT_REAL=yes
chk "the resolved brief: path points at a real file" "yes" "$RELOUT_REAL"

# A standalone shared board (see register-cross-repo-handoff) is owned by no repo, so REPO_DIR is
# empty for it — no `git init` here, unlike mkboard above.
mkboard_nogit() { # -> path to a repo-less board (REPO_DIR is empty for it)
  local r
  r="$(mktemp -d)"
  mkdir -p "$r/.agents/handoff/scripts" "$r/.agents/handoff/templates" "$r/.agents/handoff/archive"
  cp "$SRC/handoff" "$r/.agents/handoff/handoff"
  cp "$SRC/config.sh" "$r/.agents/handoff/scripts/config.sh"
  cp "$TPL"/handoff-*-template.md "$r/.agents/handoff/templates/"
  chmod +x "$r/.agents/handoff/handoff"
  printf '%s' "$r"
}

printf '\ncmd_export — REPO_DIR empty (standalone shared board)\n'
NG="$(mkboard_nogit)"
NGBOARD="$NG/.agents/handoff"
hb "$NG" new nogit-case --title "No repo owns this board" > /dev/null
hb "$NG" export nogit-case --no-claim > /dev/null
NG_DOC="$NGBOARD/nogit-case-handoff.md"
NG_DEST="$NGBOARD/briefs/nogit-case-handoff.brief.md"
chk "stored brief path is the absolute path, not a mangled one" "$NG_DEST" \
  "$(sed -n 's/^brief: //p' "$NG_DOC" | head -1)"
chk "the stored brief path resolves to a real file" "yes" \
  "$([ -f "$(sed -n 's/^brief: //p' "$NG_DOC" | head -1)" ] && echo yes || echo no)"

printf '\nimport --result\n'
fill_brief() { # brief-file status -> fill the frontmatter and Result block
  local b="$1" st="$2" t
  t="$(mktemp)"
  sed -e "s/^result_status:.*/result_status: $st/" \
    -e "s/^result_by:.*/result_by: Alice/" \
    -e "s/^result_at:.*/result_at: 2026-08-22/" "$b" > "$t"
  awk '
    /<!-- handoff:result:begin -->/ {
      print
      print ""
      print "### Status"
      print ""
      print "done"
      print ""
      print "### What changed"
      print ""
      print "Guarded the tenant switch."
      print ""
      print "### Evidence"
      print ""
      print "Ran npm test -- tenant; 14 passing."
      print ""
      print "### Commits and PR"
      print ""
      print "abc1234, PR #42"
      print ""
      print "### Open questions and follow-ups"
      print ""
      print "None."
      print ""
      skip = 1
      next
    }
    /<!-- handoff:result:end -->/ { skip = 0 }
    !skip { print }
  ' "$t" > "$b"
  rm -f "$t"
}

fill_brief "$BRIEF" done
hb "$R" import --result "$BRIEF" > /dev/null
DOC="$BOARD/rbac-gap-handoff.md"
chk "status still NOT done" "open" "$(sed -n 's/^status: //p' "$DOC" | head -1)"
chk "claim recorded as a claim" "done" "$(sed -n 's/^result_claimed: //p' "$DOC" | head -1)"
chk "reporter recorded" "Alice" "$(sed -n 's/^result_from: //p' "$DOC" | head -1)"
chk "flagged for review" "pending" "$(sed -n 's/^review: //p' "$DOC" | head -1)"
chk_contains "result spliced into the doc" "$(cat "$DOC")" "Guarded the tenant switch."

hb "$R" import --result "$BRIEF" > /dev/null
chk "re-import does not duplicate" "1" "$(grep -c 'Guarded the tenant switch.' "$DOC")"

printf '\nimport --result — frontmatter fields are colon-folded like the body\n'
# result_at goes through the SAME fold_colons guard as result_by — an executor writing a
# space-separated date/time (which contains a bare ":") must not corrupt the doc's frontmatter.
hb "$R" new colon-at-case --title "Colon in result_at" > /dev/null
hb "$R" export colon-at-case --to Dana > /dev/null
COLONBRIEF="$BOARD/briefs/colon-at-case-handoff.brief.md"
fill_brief "$COLONBRIEF" done
COLON_T="$(mktemp)"
sed 's/^result_at:.*/result_at: 2026-08-22 14:30/' "$COLONBRIEF" > "$COLON_T"
cat "$COLON_T" > "$COLONBRIEF"
rm -f "$COLON_T"
COLONDOC="$BOARD/colon-at-case-handoff.md"
hb "$R" import --result "$COLONBRIEF" > /dev/null
chk "result_at is colon-folded in the doc" "2026-08-22 14 — 30" \
  "$(sed -n 's/^result_at: //p' "$COLONDOC" | head -1)"

printf '\nimport --result — backslash-bearing evidence survives re-import byte-for-byte\n'
# Regression test for a POSIX awk footgun: `awk -v x="$val"` interprets C-style backslash escapes
# (\f, \b, \t, ...) in the assigned value. On some awk builds that silently corrupts a Windows path
# or a regex; on this repo's own awk (the multi-line body trips a FATAL "newline in string" error)
# it instead makes the whole splice a SILENT NO-OP — the `awk ... && cat` guard swallows the
# failure, `import_result` still prints success, and the doc keeps its stale content. Two DISTINCT
# backslash-bearing strings (not the same text reused) so a no-op fails this test exactly like
# byte-mangling would: if the second import didn't really replace anything, the doc still reads
# $evidence1, not $evidence2, and the final `chk` catches that mismatch too.
#
# inject_evidence anchors on the "### Evidence" HEADING rather than matching the old content line
# by equality — an equality match would need its OWN `awk -v old="$old"`, and $old is itself
# backslash-bearing on the second call (replacing evidence1 with evidence2), which hits the exact
# same escape-processing bug this test exists to catch, in the test helper instead of the CLI.
# Only `nf` (a mktemp path, never backslash-bearing) goes through -v here.
inject_evidence() { # file new-text -> replace the Result block's Evidence content line
  local f="$1" new="$2" nf t
  nf="$(mktemp)"
  printf '%s' "$new" > "$nf"
  t="$(mktemp)"
  awk -v nf="$nf" '
    /^### Evidence$/ {
      print          # the heading
      getline; print # the blank line under it
      getline         # discard the old content line
      while ((getline line < nf) > 0) print line
      close(nf)
      next
    }
    { print }
  ' "$f" > "$t" && cat "$t" > "$f"
  rm -f "$t" "$nf"
}
evidence1='Reproduced at C:\Users\foo\bar and via regex \d+\s*\.'
evidence2='Reproduced at D:\Other\path\here and via a different regex \w+\S*\,'
hb "$R" new backslash-case --title "Backslash case" > /dev/null
hb "$R" export backslash-case --to Carol > /dev/null
BSBRIEF="$BOARD/briefs/backslash-case-handoff.brief.md"
fill_brief "$BSBRIEF" done
inject_evidence "$BSBRIEF" "$evidence1"
BSDOC="$BOARD/backslash-case-handoff.md"

hb "$R" import --result "$BSBRIEF" > /dev/null
FIRST="$(sed -n '/^Reproduced at /p' "$BSDOC")"
chk "backslashes survive first import" "$evidence1" "$FIRST"

inject_evidence "$BSBRIEF" "$evidence2"
hb "$R" import --result "$BSBRIEF" > /dev/null
SECOND="$(sed -n '/^Reproduced at /p' "$BSDOC")"
chk "backslashes survive re-import, and the replace actually ran (not a silent no-op)" "$evidence2" "$SECOND"

printf '\nimport --result — result_by cannot inject frontmatter keys via awk -v escapes (CRITICAL)\n'
# POSIX awk decodes C-style backslash escapes in a -v-assigned value: "\n" becomes a real newline
# and "\072" becomes a real colon, neither of which fold_colons can see (neither is a literal
# newline/colon in the input it folds). A brief's result_by is attacker-controlled, so a value like
# `jdoe\nverify\072 echo INJECTED` used to inject a whole new `verify:` frontmatter key that
# `release --run-verify` would later eval. The injected key/command here are both harmless (a
# `verify` key most docs never carry, and a plain `echo`) — the point is that NO extra key appears
# and the string survives byte-for-byte as one opaque value, not that anything would have run.
inject_result_by() { # file value -> replace the result_by: line's value with the literal text
  local f="$1" val="$2" vf t
  vf="$(mktemp)"
  printf '%s' "$val" > "$vf"
  t="$(mktemp)"
  awk -v vf="$vf" '
    /^result_by:/ { getline v < vf; close(vf); print "result_by: " v; next }
    { print }
  ' "$f" > "$t" && cat "$t" > "$f"
  rm -f "$vf" "$t"
}
hb "$R" new inject-case --title "Injection case" > /dev/null
hb "$R" export inject-case --to Mallory > /dev/null
INJ_BRIEF="$BOARD/briefs/inject-case-handoff.brief.md"
fill_brief "$INJ_BRIEF" done
inject_result_by "$INJ_BRIEF" 'jdoe\nverify\072 echo INJECTED'
INJ_DOC="$BOARD/inject-case-handoff.md"
hb "$R" import --result "$INJ_BRIEF" > /dev/null
chk "no verify: key was injected into the doc's frontmatter" "" "$(sed -n 's/^verify: //p' "$INJ_DOC" | head -1)"
chk "result_from preserves the raw escape sequence literally (not decoded into a newline/colon)" \
  'jdoe\nverify\072 echo INJECTED' "$(sed -n 's/^result_from: //p' "$INJ_DOC" | head -1)"
chk "the frontmatter has exactly one line naming result_from, not a decoded second line" "1" \
  "$(sed -n '2,/^---$/p' "$INJ_DOC" | grep -c '^result_from:')"

printf '\nimport --result refusals\n'
# Every refusal below asserts the message AND that the doc on disk did not change at all — a
# refusal that ran the secret scan or repo guard after splicing would otherwise still print the
# right message while leaving a partial write behind.
WRONG="$(mktemp)"
sed 's/^repo_root_commit: .*/repo_root_commit: 0000000000000000000000000000000000000000/' "$BRIEF" > "$WRONG"
BEFORE="$(cat "$DOC")"
chk_contains "wrong repo refused" "$(hb "$R" import --result "$WRONG")" "different repository"
chk "wrong-repo refusal writes nothing" "$BEFORE" "$(cat "$DOC")"

BADV="$(mktemp)"
sed 's/^brief: 1$/brief: 99/' "$BRIEF" > "$BADV"
BEFORE="$(cat "$DOC")"
chk_contains "unknown format refused" "$(hb "$R" import --result "$BADV")" "brief format"
chk "unknown-format refusal writes nothing" "$BEFORE" "$(cat "$DOC")"

R2="$(mkboard)"
hb "$R2" new other-thing --title "Other" --severity low > /dev/null
hb "$R2" export other-thing > /dev/null
UNFILLED="$R2/.agents/handoff/briefs/other-thing-handoff.brief.md"
UNFILLED_DOC="$R2/.agents/handoff/other-thing-handoff.md"
BEFORE="$(cat "$UNFILLED_DOC")"
chk_contains "unfilled result refused" "$(hb "$R2" import --result "$UNFILLED")" "not filled in"
chk "unfilled-result refusal writes nothing" "$BEFORE" "$(cat "$UNFILLED_DOC")"

SECRET="$(mktemp)"
sed 's/Ran npm test -- tenant; 14 passing./token AKIAIOSFODNN7EXAMPLE/' "$BRIEF" > "$SECRET"
BEFORE="$(cat "$DOC")"
chk_contains "secret-bearing result refused" "$(hb "$R" import --result "$SECRET")" "aws-access-key-id"
chk "secret-bearing-body refusal writes nothing" "$BEFORE" "$(cat "$DOC")"

SECRET_BY="$(mktemp)"
sed 's/^result_by: Alice$/result_by: AKIAIOSFODNN7EXAMPLE/' "$BRIEF" > "$SECRET_BY"
BEFORE="$(cat "$DOC")"
chk_contains "secret-bearing result_by refused" "$(hb "$R" import --result "$SECRET_BY")" "aws-access-key-id"
chk "secret-in-result_by refusal writes nothing" "$BEFORE" "$(cat "$DOC")"

printf '\nimport --result refuses a target that was never delegated (finding 3)\n'
# The brief's `handoff:` field is attacker-controlled. Editing it to name a doc that was never
# exported used to stamp result_claimed/review straight onto that doc regardless.
hb "$R" new never-delegated-case --title "Never delegated" > /dev/null
NODELEG_DOC="$BOARD/never-delegated-case-handoff.md"
FORGED="$(mktemp)"
sed 's/^handoff: .*/handoff: never-delegated-case-handoff/' "$BRIEF" > "$FORGED"
BEFORE="$(cat "$NODELEG_DOC")"
chk_contains "refuses when the target was never delegated" "$(hb "$R" import --result "$FORGED")" "never delegated"
chk "refusal writes nothing to the undelegated doc" "$BEFORE" "$(cat "$NODELEG_DOC")"

printf '\nimport --result refuses when handoff: points at a delegated doc but the file is a different brief (finding 3)\n'
# Two doc, two briefs. Editing brief B's handoff: field to name doc A (which WAS delegated, so it
# passes the check above) must still be refused: A's own brief: pointer names A's brief file, not
# B's — importing B onto A would silently overwrite whatever A's real executor already reported.
hb "$R" new brief-mismatch-a --title "Mismatch A" > /dev/null
hb "$R" export brief-mismatch-a --to Gina > /dev/null
hb "$R" new brief-mismatch-b --title "Mismatch B" > /dev/null
hb "$R" export brief-mismatch-b --to Gina > /dev/null
MISMATCH_B_BRIEF="$BOARD/briefs/brief-mismatch-b-handoff.brief.md"
fill_brief "$MISMATCH_B_BRIEF" done
MISMATCH_A_DOC="$BOARD/brief-mismatch-a-handoff.md"
FORGED2="$(mktemp)"
sed 's/^handoff: .*/handoff: brief-mismatch-a-handoff/' "$MISMATCH_B_BRIEF" > "$FORGED2"
BEFORE="$(cat "$MISMATCH_A_DOC")"
chk_contains "refuses when the brief file does not match the target's own brief: pointer" \
  "$(hb "$R" import --result "$FORGED2")" "does not point at"
chk "mismatch refusal writes nothing to the doc" "$BEFORE" "$(cat "$MISMATCH_A_DOC")"

printf '\nlist and release\n'
# Reuses $R / rbac-gap-handoff from the export/import sections above: delegated_to=Alice,
# review=pending, and the doc body carries the executor's literal evidence line
# ("Ran npm test -- tenant; 14 passing.") spliced in by import --result.
chk_contains "list shows the delegate" "$(hb "$R" list)" "Alice"
chk_contains "list shows review pending" "$(hb "$R" list)" "review"

# Handing the delegate's own words back as the review is now REFUSED, not warned: this doc came
# through `import --result`, so it carries executed_by: delegate, and closing it on the executor's
# evidence would stamp a verification date asserting somebody checked when nobody did.
OUT="$(hb "$R" release rbac-gap --status done --verified-by "Ran npm test -- tenant; 14 passing.")"
chk_contains "refuses the delegate's own words as the review" "$OUT" "That is the executor reviewing itself"
chk "and the doc is NOT closed" "open" "$(sed -n 's/^status: //p' "$BOARD/rbac-gap-handoff.md" | head -1)"
chk "nor stamped with a verification date" "" "$(sed -n 's/^verified_at: //p' "$BOARD/rbac-gap-handoff.md" | head -1)"
# Evidence the reviewer actually produced closes it normally.
OUT="$(hb "$R" release rbac-gap --status done --verified-by "re-ran npm test -- tenant myself; 14 passing at rbac.e2e.ts:88")"
chk_contains "evidence of the reviewer's own check closes it" "$OUT" "done"

hb "$R" new fresh-close --title "Never delegated" > /dev/null
FRESH_OUT="$(hb "$R" release fresh-close --status done --verified-by "checked src/foo.ts:12 by hand")"
case "$FRESH_OUT" in
  *"identical to the reported evidence"*) chk "no false warning on a never-delegated doc" "no" "yes" ;;
  *) chk "no false warning on a never-delegated doc" "no" "no" ;;
esac

hb "$R" new no-echo-back --title "Different evidence" > /dev/null
hb "$R" export no-echo-back --to Eve > /dev/null
NEB_BRIEF="$BOARD/briefs/no-echo-back-handoff.brief.md"
fill_brief "$NEB_BRIEF" done
hb "$R" import --result "$NEB_BRIEF" > /dev/null
DIFF_OUT="$(hb "$R" release no-echo-back --status done --verified-by "I independently re-ran the suite myself.")"
case "$DIFF_OUT" in
  *"identical to the reported evidence"*) chk "no false warning when verified-by differs from the reported evidence" "no" "yes" ;;
  *) chk "no false warning when verified-by differs from the reported evidence" "no" "no" ;;
esac

NEB_DOC="$BOARD/archive/no-echo-back-handoff.md"
[ -f "$NEB_DOC" ] || NEB_DOC="$BOARD/no-echo-back-handoff.md"
chk "finish_release clears a genuinely pending review to done" "done" \
  "$(sed -n 's/^review: //p' "$NEB_DOC" | head -1)"

FRESH_DOC="$BOARD/archive/fresh-close-handoff.md"
[ -f "$FRESH_DOC" ] || FRESH_DOC="$BOARD/fresh-close-handoff.md"
chk "finish_release leaves a never-set review field alone" "" \
  "$(sed -n 's/^review: //p' "$FRESH_DOC" | head -1)"

printf '\nfinish_release — review: pending SURVIVES a non-done release (finding 2)\n'
# The old guard checked only that a review WAS pending, not what kind of release this is. The most
# reachable sequence in the whole feature — orchestrator imports a result, then releases the lease
# with --status open so someone else can review it — used to have THAT release erase the very
# "needs a reviewer" marker it was trying to hand off.
hb "$R" new open-release-marker-case --title "Review survives open release" > /dev/null
hb "$R" export open-release-marker-case --to Frank > /dev/null
ROC_BRIEF="$BOARD/briefs/open-release-marker-case-handoff.brief.md"
fill_brief "$ROC_BRIEF" done
hb "$R" import --result "$ROC_BRIEF" > /dev/null
ROC_DOC="$BOARD/open-release-marker-case-handoff.md"
chk "review is pending after import" "pending" "$(sed -n 's/^review: //p' "$ROC_DOC" | head -1)"
hb "$R" release open-release-marker-case --status open "parking the lease" > /dev/null
chk "review: pending survives a --status open release" "pending" "$(sed -n 's/^review: //p' "$ROC_DOC" | head -1)"
# Scoped to THIS doc's own row and to the exact "⇤ review" marker glyph — other docs on the shared
# test board can legitimately carry their own pending review, so neither a whole-table search nor
# an unscoped "review" substring (which could also match harmlessly elsewhere on the row) proves
# THIS doc's marker specifically survived.
chk_contains "list shows the review marker on THIS doc's own row after the open release" \
  "$(hb "$R" list | grep '^open-release-marker-case-handoff ')" "⇤ review"

printf '\ncmd_release — the copied-evidence warning is scoped to the Result block, not the whole doc (minor)\n'
# A whole-doc substring search fires on a reviewer who honestly re-ran the doc's own "## Verify"
# instructions and typed the same words to describe it — text that lives OUTSIDE the executor's
# reported Result block. Put the reviewer's exact words into the Verify section (not the Result
# block) and confirm they do NOT trip the "identical to the reported evidence" warning.
insert_into_verify() { # file text -> append a line right after the doc's "## Verify" heading
  local f="$1" text="$2" tf t
  tf="$(mktemp)"
  printf '%s' "$text" > "$tf"
  t="$(mktemp)"
  awk -v tf="$tf" '
    { print }
    /^## Verify$/ { print ""; while ((getline line < tf) > 0) print line; close(tf) }
  ' "$f" > "$t" && cat "$t" > "$f"
  rm -f "$tf" "$t"
}
REVIEWER_WORDS="Ran the tenant regression suite by hand; 14 passing."
hb "$R" new verify-scope-case --title "Verify scope case" > /dev/null
VS_DOC="$BOARD/verify-scope-case-handoff.md"
insert_into_verify "$VS_DOC" "$REVIEWER_WORDS"
hb "$R" export verify-scope-case --to Hank > /dev/null
VS_BRIEF="$BOARD/briefs/verify-scope-case-handoff.brief.md"
fill_brief "$VS_BRIEF" done
hb "$R" import --result "$VS_BRIEF" > /dev/null
VS_OUT="$(hb "$R" release verify-scope-case --status done --verified-by "$REVIEWER_WORDS")"
case "$VS_OUT" in
  *"identical to the reported evidence"*) chk "no false warning when the match is only in the Verify section" "no" "yes" ;;
  *) chk "no false warning when the match is only in the Verify section" "no" "no" ;;
esac

printf '\nrelease --for-review — the board-side review hold (ADR 0015)\n'
# The second writer of `review: pending`. Until this, the whole review gate was reachable only from
# OUTSIDE the board, through `import --result`: a collaborator who is ON the board could release
# `open` (losing the "someone should look at this" signal) or `done` (archiving work nobody
# reviewed), and nothing in between. These cases are the in-between.
hb "$R" new fr-case --title "Parser work" > /dev/null
FR_DOC="$BOARD/fr-case-handoff.md"
FR_AUD_BEFORE="$(sed -n 's/^audience: //p' "$FR_DOC" | head -1)"
FR_OUT="$(hb "$R" release fr-case --for-review "parser done, needs your eyes")"
chk "the doc stays on the board, unarchived" "yes" "$([ -f "$FR_DOC" ] && echo yes || echo no)"
chk "status stays open — archiving is what done means" "open" "$(sed -n 's/^status: //p' "$FR_DOC" | head -1)"
chk "review flips to pending" "pending" "$(sed -n 's/^review: //p' "$FR_DOC" | head -1)"
# `audience` names a REPO, not a person, and `import --result` refuses to change it. The two writers
# of `review: pending` must not disagree about what else they touch.
chk "audience is left alone" "$FR_AUD_BEFORE" "$(sed -n 's/^audience: //p' "$FR_DOC" | head -1)"
chk_contains "the activity log records who did the work" \
  "$(sed -n '/^## Activity/,$p' "$FR_DOC")" "handed back for review by"
chk_contains "the output says a reviewer acts next" "$FR_OUT" "awaiting review"
# Scoped to THIS doc's own row and to the exact marker glyph, for the same reason the delegated case
# above is: other docs on this shared test board carry their own pending review.
chk_contains "list marks the row exactly as it marks a delegated one" \
  "$(hb "$R" list | grep '^fr-case-handoff ')" "⇤ review"

# A for-review release is still a release: the lease goes, or the reviewer could never claim the doc
# they have just been handed.
hb "$R" new fr-lease --title "Lease case" > /dev/null
hb "$R" claim fr-lease "working" > /dev/null
hb "$R" release fr-lease --for-review "over to you" > /dev/null
FR_LEASE_ROW="$(hb "$R" list | grep '^fr-lease-handoff ')"
chk "a for-review release drops the lease like any other" "yes" \
  "$(printf '%s' "$FR_LEASE_ROW" | grep -q '🔒' && echo no || echo yes)"

# The reviewer's own close then behaves exactly as it does for delegated work — finish_release
# clears the pending marker and archives, so the hold is genuinely temporary.
hb "$R" release fr-case --status done --verified-by "re-ran parser_test.sh myself, 12 passing" > /dev/null
chk "a later done close archives the doc" "yes" \
  "$([ -f "$BOARD/archive/fr-case-handoff.md" ] && echo yes || echo no)"
chk "and clears the review to done" "done" \
  "$(sed -n 's/^review: //p' "$BOARD/archive/fr-case-handoff.md" | head -1)"

printf '\n--for-review and --status done are contrary instructions\n'
# One keeps the doc on the board for someone else to close; the other closes it. Refused rather than
# silently resolved in either direction — resolving it would archive work the author asked to have
# reviewed, or ignore a --status the author typed.
hb "$R" new fr-contrary --title "Contrary" > /dev/null
FR_CONTRARY_OUT="$(hb "$R" release fr-contrary --for-review --status done --verified-by "ran it")"
chk_contains "refused" "$FR_CONTRARY_OUT" "hands work back for someone else to close"
chk "and the doc was not archived on the way out" "yes" \
  "$([ -f "$BOARD/fr-contrary-handoff.md" ] && echo yes || echo no)"

# The session banner is the one place that decides what gets picked up, and it never carried this
# marker — not for delegated work either. Unmarked, a handoff awaiting review reads exactly like
# work nobody has started, so the next agent redoes it instead of reviewing it.
cp "$SRC/hooks.sh" "$BOARD/scripts/hooks.sh"
FR_BANNER="$(cd "$R" && printf '{}' | bash "$BOARD/scripts/hooks.sh" \
  --kind sessionstart --tool claude --project-dir "$R" 2>&1)"
chk_contains "the session banner marks work that is awaiting review" "$FR_BANNER" "AWAITING REVIEW"
chk_contains "and says to review it rather than redo it" "$FR_BANNER" "do not redo the work"
# The hook emits ONE line of JSON whose rows are \n escapes, so a per-row assertion has to split it
# first. Grepping the raw blob returns the whole thing for any id in it — which makes a marked row
# and an unmarked row indistinguishable, and is why the scoped check below first passed on the
# marked doc and then falsely failed on the unmarked one.
FR_BANNER_ROWS="$(printf '%s' "$FR_BANNER" | awk '{ gsub(/\\n/, "\n"); print }')"
chk_contains "on the handed-back handoff's own row" \
  "$(printf '%s\n' "$FR_BANNER_ROWS" | grep 'fr-lease-handoff')" "AWAITING REVIEW"
# Scoped, not blanket: a doc nobody handed back must not wear the marker.
# Counted, not `grep -q`: this assertion expects a NEGATIVE, and `grep -q` at the end of a pipeline
# returns non-zero under `set -o pipefail` whenever it exits before the writer upstream finishes
# (SIGPIPE, 141) -- which would satisfy "no" for a reason that has nothing to do with the marker.
chk "an ordinary open handoff is left unmarked" "0" \
  "$(printf '%s\n' "$FR_BANNER_ROWS" | grep 'fr-contrary-handoff' | grep -c 'AWAITING REVIEW')"

printf '\nthe copied-evidence check falls back to Current state when there is no Result block\n'
# The check asks whether the closer simply echoed the EXECUTOR's own account back as the review. For
# delegated work that account is the spliced Result block. On-board review work has no result block
# at all, so without this fallback the gate would have been inert in exactly the case ADR 0015
# widened it to cover — `## Current state` is where an on-board executor writes the same thing.
hb "$R" new fr-copied --title "Copied evidence" > /dev/null
hb "$R" claim fr-copied "working" > /dev/null
hb "$R" checkpoint fr-copied "Ran the tenant regression suite; 14 passing." > /dev/null
chk_contains "Current state carries the author's own account of the work" \
  "$(hb "$R" show fr-copied --section "Current state")" "14 passing"
hb "$R" release fr-copied --for-review > /dev/null
FR_COPIED_OUT="$(hb "$R" release fr-copied --status done --verified-by "Ran the tenant regression suite; 14 passing.")"
chk_contains "closing on a restatement of that account is called out" \
  "$FR_COPIED_OUT" "identical to the reported evidence"
# A WARNING, never a refusal, because there is no delegate here — no second party whose words these
# are. ADR 0015 declines to make this an identity check: a board has no roles, and the same person
# in tomorrow's session is a different session id.
case "$FR_COPIED_OUT" in
  *"delegate reviewing itself"*) chk "it warns rather than refusing when no delegate acted" "no" "yes" ;;
  *) chk "it warns rather than refusing when no delegate acted" "no" "no" ;;
esac

printf '\na bundle and a standalone doc have no work of their own to hand back\n'
hb "$R" new fr-child --title "Child" > /dev/null
hb "$R" new fr-bundle --orchestrator --children fr-child --title "Bundle" > /dev/null
chk_contains "an orchestrator refuses --for-review" \
  "$(hb "$R" release fr-bundle --for-review)" "no work of its own to hand back"
hb "$R" new fr-ref --standalone --title "Reference" > /dev/null
chk_contains "a standalone doc refuses --for-review" \
  "$(hb "$R" release fr-ref --for-review)" "no work of its own to hand back"

printf '\nset_field — a write failure is refused, not a silent no-op (minor)\n'
# chmod cannot make a file unwritable for root (a container runs the suite as root), so there
# the case has nothing to observe. Say so, rather than report a failure the code did not cause.
if [ "$(id -u)" -eq 0 ]; then
  printf '  [SKIP] running as root — a read-only doc is still writable, so a write failure cannot be staged\n'
else
  hb "$R" new writeprotect-case --title "Write protect case" > /dev/null
  WP_DOC="$BOARD/writeprotect-case-handoff.md"
  # A private TMPDIR so "did the failed write leak its scratch files?" is answerable at all — counting
  # files in the shared temp dir would be counting every other process on the machine.
  WP_TMP="$(mktemp -d)"
  chmod 444 "$WP_DOC"
  (
    export TMPDIR="$WP_TMP"
    hb "$R" release writeprotect-case --status open "trying"
  ) > /dev/null 2>&1
  WP_STATUS=$?
  chmod 644 "$WP_DOC"
  chk "release fails loudly instead of silently no-opping when the doc cannot be written" "nonzero" \
    "$([ "$WP_STATUS" -ne 0 ] && echo nonzero || echo zero)"
  # set_field's cleanup used to sit AFTER its `|| die`, so the reporting fix leaked both mktemp files
  # on every genuine write failure. Reporting the failure and cleaning up after it are not a trade.
  chk "the failed write leaves no temp files behind" "0" \
    "$(find "$WP_TMP" -type f | wc -l | tr -d ' ')"
  trash "$WP_TMP" 2> /dev/null
fi

# --- orchestrator children table -------------------------------------------------------------
# The generated block that lets a fresh session pick up a bundle from the bundle doc alone. Every
# check here is about the ONE property that makes the table safe to add at all: it is derived, not
# stored. A table that could be edited into a lie would be the exact rot the type forbids.
printf '\ncmd_index — the orchestrator children table\n'
CT="$(mkboard)"
CTB="$CT/.agents/handoff"
hb "$CT" new kid-one --title "Kid one" --severity high --audience acme-api > /dev/null
hb "$CT" new kid-two --title "Kid two" > /dev/null
hb "$CT" new ct-bundle --orchestrator --children kid-one,kid-two,never-filed --title "CT bundle" > /dev/null
CTDOC="$CTB/ct-bundle-handoff.md"
ctblock() { sed -n '/handoff:children:begin/,/handoff:children:end/p' "$CTDOC"; }

chk_contains "a fresh bundle renders a row per child" "$(ctblock)" "[Kid one](./kid-one-handoff.md)"
chk_contains "the table carries the child's own audience and severity" "$(ctblock)" "| acme-api | high |"
chk_contains "a child that is not on the board yet reads MISSING, not done" "$(ctblock)" '`never-filed-handoff` | `MISSING`'
chk_contains "progress is stated above the table" "$(ctblock)" "**0/3 done.**"

hb "$CT" claim kid-one "picking it up" > /dev/null
chk_contains "claiming a child surfaces the lease holder in the parent's table" "$(ctblock)" "🔒"
hb "$CT" release kid-one --status done --verified-by "ran the suite" > /dev/null
chk_contains "an archived child relinks into archive/" "$(ctblock)" "](./archive/kid-one-handoff.md)"
chk_contains "closing a child moves the derived count without anyone editing the parent" "$(ctblock)" "**1/3 done.**"

# The no-churn property. `index` runs after EVERY mutating command, so an unconditional rewrite
# would touch every bundle doc on the board on every claim anywhere in it — a git diff that says a
# bundle changed when nothing about it did.
cp "$CTDOC" "$CT/ct-before.md"
hb "$CT" index > /dev/null
chk "re-indexing an unchanged bundle does not rewrite its doc" "same" \
  "$(cmp -s "$CT/ct-before.md" "$CTDOC" && echo same || echo rewritten)"

# The rot guarantee, stated as a test: whatever a session writes between the markers is derived
# state, and the next index run replaces it. This is why the table may exist at all.
awk '/handoff:children:begin/ { print; print ""; print "**3/3 done.** all finished, trust me"; next } { print }' \
  "$CTDOC" > "$CT/ct-lied.md" && cat "$CT/ct-lied.md" > "$CTDOC"
hb "$CT" index > /dev/null
chk "a hand-edited count inside the markers is overwritten, not preserved" "0" \
  "$(grep -c 'trust me' "$CTDOC" | tr -d ' ')"

printf '\ncmd_children\n'
chk_contains "add records the canonical id" "$(hb "$CT" children add ct-bundle kid-three)" "+ kid-three-handoff"
chk_contains "add warns when the child is not on the board yet" "$(hb "$CT" children add ct-bundle kid-four)" "not on the board yet"
chk_contains "an added child appears in the table" "$(ctblock)" '`kid-three-handoff` | `MISSING`'
chk_contains "adding the same child twice is a no-op, not a duplicate row" \
  "$(hb "$CT" children add ct-bundle kid-three)" "already a child"
chk "the roster records each child once" "1" \
  "$(sed -n 's/^children: //p' "$CTDOC" | head -1 | grep -o 'kid-three-handoff' | wc -l | tr -d ' ')"
chk_contains "rm drops a child" "$(hb "$CT" children rm ct-bundle kid-four)" "- kid-four-handoff"
chk "a removed child leaves the roster" "0" \
  "$(sed -n 's/^children: //p' "$CTDOC" | head -1 | grep -c 'kid-four-handoff' | tr -d ' ')"
chk_contains "rm refuses an id that is not in the bundle" "$(hb "$CT" children rm ct-bundle kid-four)" "is not a child of"
chk_contains "a bundle cannot be made its own child" "$(hb "$CT" children add ct-bundle ct-bundle)" "cannot be its own child"
chk_contains "children refuses a non-orchestrator" "$(hb "$CT" children add kid-two kid-one)" "is not an orchestrator"
chk_contains "the bare form prints the table" "$(hb "$CT" children ct-bundle)" "| Child | Status |"
cp "$CTDOC" "$CT/ct-before-show.md"
hb "$CT" children ct-bundle > /dev/null
chk "the bare form writes nothing" "same" \
  "$(cmp -s "$CT/ct-before-show.md" "$CTDOC" && echo same || echo rewritten)"

# Boards created before this block existed must gain it, and must gain it ABOVE the activity log:
# log_activity appends to the end of the file, so a table appended there would swallow every
# subsequent entry into the generated section.
printf '\nwrite_children_block — a bundle doc that predates the table\n'
cat > "$CTB/legacy-bundle-handoff.md" << 'LEGACY'
---
id: legacy-bundle-handoff
title: Legacy bundle
type: orchestrator
status: open
children: [kid-two-handoff]
created: 2026-01-01
updated: 2026-01-01
---

## Bundle

Filed before the children table existed.

## Activity

- 2026-01-01 — created
LEGACY
hb "$CT" index > /dev/null
chk_contains "the section is added to a doc that has no markers" \
  "$(cat "$CTB/legacy-bundle-handoff.md")" "## Children"
# Without the prettier-ignore pair, a repo that formats its markdown re-aligns the generated table
# on every commit and the next index run un-aligns it again — a bundle nobody touched churning in
# every diff. Asserted here so the pair cannot be dropped as decoration.
chk_contains "the generated block is wrapped in prettier-ignore markers" \
  "$(cat "$CTB/legacy-bundle-handoff.md")" "<!-- prettier-ignore-start -->"
chk "the table is inserted ABOVE the activity log, not appended under it" "before" \
  "$([ "$(grep -n '## Children' "$CTB/legacy-bundle-handoff.md" | cut -d: -f1)" -lt \
    "$(grep -n '## Activity' "$CTB/legacy-bundle-handoff.md" | cut -d: -f1)" ] && echo before || echo after)"

# --- a SHARED board: its own git repo, with a remote (ADR 0002) ------------------------
# Every case above runs on a board nested inside a member repository, where the repo's remote is
# not the board's — leases_shared is false there and the CLI must behave exactly as it always has.
# These cases build the other shape: a standalone board that owns its repository and has a remote
# of its own, which is the only shape push-CAS applies to.
mkshared() { # -> board dir (its own repo, pushed to a bare remote beside it)
  local base bare b
  base="$(mktemp -d)"
  bare="$base/origin.git"
  git init -q --bare "$bare"
  b="$base/board"
  mkdir -p "$b/scripts" "$b/templates" "$b/archive" "$b/briefs"
  cp "$SRC/handoff" "$b/handoff"
  cp "$SRC/config.sh" "$b/scripts/config.sh"
  cp "$TPL"/handoff-*-template.md "$b/templates/"
  chmod +x "$b/handoff"
  printf '{\n  "topology": "cross-repo",\n  "ttlHours": 4\n}\n' > "$b/handoff.json"
  # The stale rule a board carries from before it had a remote. The CLI must repair it, because
  # leaving it turns every push-CAS into a commit of nothing.
  printf '.locks/\n' > "$b/.gitignore"
  git -C "$b" init -q
  git -C "$b" config user.email "test@example.com"
  git -C "$b" config user.name "test"
  git -C "$b" remote add origin "$bare"
  git -C "$b" add -A
  git -C "$b" commit -qm "board"
  git -C "$b" push -q -u origin HEAD
  printf '%s' "$b"
}

printf '\ndocument schema — environment, typed edges, role, evidence (ADR 0004)\n'
SC="$(mkboard)"
hb "$SC" new base-work --title "Base work" > /dev/null
hb "$SC" new prod-followup --title "Prod follow-up" --env production --after base-work > /dev/null
SCD="$SC/.agents/handoff/prod-followup-handoff.md"
chk "an environment alias normalizes to the canonical stage" "prod" \
  "$(sed -n 's/^environment: //p' "$SCD" | head -1)"
chk "--after records a canonicalized board id in depends_on" "[base-work-handoff]" \
  "$(sed -n 's/^depends_on: //p' "$SCD" | head -1)"
chk "an environment-less doc reads as dev" "dev" \
  "$(cd "$SC" && HANDOFF_NO_MAIN=1 . ./.agents/handoff/handoff && doc_env "$SC/.agents/handoff/base-work-handoff.md")"
chk "a coordination doc is given a rewritable Current state section" "yes" \
  "$(grep -q '^## Current state' "$SCD" && echo yes || echo no)"

# Advisory, and that is the decision, not an oversight: depends_on is about whether work can
# START, and work legitimately starts out of order.
DEP_OUT="$(hb "$SC" claim prod-followup "starting early")"
chk_contains "claiming past an unlanded prerequisite warns" "$DEP_OUT" "prerequisites that have not landed"
chk_contains "and names the prerequisite" "$DEP_OUT" "base-work-handoff (open)"
# `file:line` evidence is the format the verifier asks for, so the field has to be able to hold
# one. Colon-folding it (the treatment every other free-text field gets) would mangle exactly the
# thing being asked for, which is why this one is stored quoted like `verify:`.
chk_contains "and proceeds anyway" "$DEP_OUT" "Claimed prod-followup-handoff"
hb "$SC" release prod-followup --status open > /dev/null
# The day either side of the write, because the write is what stamps verified_at. Recomputing
# the date down at the assertion instead made any run that crossed midnight in between fail a
# check with nothing wrong behind it: the stamp was right, the expectation had moved on.
VERIFY_DAY_BEFORE="$(date '+%Y-%m-%d')"
hb "$SC" release base-work --status done --verified-by "read handoff:1 and ran the selftest" > /dev/null
VERIFY_DAY_AFTER="$(date '+%Y-%m-%d')"
QUIET_OUT="$(hb "$SC" claim prod-followup "starting again")"
chk "a landed prerequisite warns about nothing" "" \
  "$(printf '%s' "$QUIET_OUT" | grep -c 'have not landed' | grep -v '^0$')"

printf '\ndocument schema — closure evidence is a field, not a sentence in a log\n'
# 144 documents across two live boards carried a verification DATE and 2 carried retrievable
# evidence, for exactly this reason: the date was a field and the evidence was prose.
# Read through meta(), which is how every reader sees it: the field is STORED quoted so the colon
# survives, and meta() strips one surrounding quote pair — the same contract `verify:` already has.
chk "evidence is persisted as a field with its colons intact" "read handoff:1 and ran the selftest" \
  "$(cd "$SC" && HANDOFF_NO_MAIN=1 . ./.agents/handoff/handoff \
    && meta "$SC/.agents/handoff/archive/base-work-handoff.md" verified_by)"
# Whichever side of the write the stamp matches IS the expectation, so a genuinely wrong value
# still reports itself as want/got rather than collapsing to a bare yes/no.
VERIFIED_AT="$(sed -n 's/^verified_at: //p' "$SC/.agents/handoff/archive/base-work-handoff.md" | head -1)"
VERIFY_DAY_EXPECT="$VERIFY_DAY_BEFORE"
if [ "$VERIFIED_AT" = "$VERIFY_DAY_AFTER" ]; then
  VERIFY_DAY_EXPECT="$VERIFY_DAY_AFTER"
fi
chk "verified_at is still stamped beside it" "$VERIFY_DAY_EXPECT" "$VERIFIED_AT"

printf '\ndocument schema — role says what a standalone doc is FOR\n'
hb "$SC" new auth-spec --standalone --role spec --title "Auth spec" > /dev/null
chk "role is recorded" "spec" \
  "$(sed -n 's/^role: //p' "$SC/.agents/handoff/auth-spec-handoff.md" | head -1)"
chk_contains "an unknown role is refused rather than stored" \
  "$(hb "$SC" new bad-role-doc --standalone --role nonsense --title Bad)" "bad --role"
chk_contains "role is refused on a coordination doc, which has a lifecycle rather than a purpose" \
  "$(hb "$SC" new bad-role-coord --role spec --title Bad)" "only applies to a standalone"
chk "a standalone with no declared role reads as reference" "reference" \
  "$(hb "$SC" new plain-ref --standalone --title Plain > /dev/null && sed -n 's/^role: //p' "$SC/.agents/handoff/plain-ref-handoff.md" | head -1)"

printf '\ndocument schema — the index shows the graph and the stage\n'
SI="$(mkboard)"
hb "$SI" new dev-chore --title "Dev chore" > /dev/null
hb "$SI" new prod-fix --title "Prod fix" --env prod > /dev/null
hb "$SI" new uat-check --title "UAT check" --env uat --spec "https://example.invalid/spec" > /dev/null
hb "$SI" new id-spec --title "Id spec" --spec dev-chore > /dev/null
printf '\nGroundwork lives in dev-chore-handoff.\n' >> "$SI/.agents/handoff/prod-fix-handoff.md"
hb "$SI" index > /dev/null
SIX="$SI/.agents/handoff/INDEX.md"
chk "the ladder orders the table, lowest stage first" "dev dev staging prod" \
  "$(grep -oE '\| (dev|staging|prod) \|' "$SIX" | tr -d '| ' | tr '\n' ' ' | sed 's/ $//')"
chk_contains "a prose mention becomes an advisory backlink" "$(cat "$SIX")" "Referenced by (advisory)"
chk_contains "and it names who mentioned it" "$(sed -n '/Referenced by/,$p' "$SIX")" "prod-fix-handoff"
# The backlink block reads BODIES only. Counting a declared depends_on here would report every real
# edge twice — once as structure, once as gossip — and make the advisory block look authoritative.
hb "$SI" new declared-dep --title "Declared" --after dev-chore > /dev/null
hb "$SI" index > /dev/null
chk "a declared edge is not also reported as a prose mention" "" \
  "$(sed -n '/Referenced by/,$p' "$SIX" | grep -c 'declared-dep' | grep -v '^0$')"

printf '\none handoff.json — the registry moved inside it, the old file still reads\n'
# The board registry used to be its own `repos.json`. It is now the `_generated.repos` key of the
# board's handoff.json — the block the cross-repo sync owns — so a board answers "which repo is
# this audience" from the same file that holds everything else about it.
OF="$(mkboard)"
OF_TARGET="$(mktemp -d)/acme-lib"
mkdir -p "$OF_TARGET"
git -C "$OF_TARGET" init -q
git -C "$OF_TARGET" config user.email "test@example.com"
git -C "$OF_TARGET" config user.name "test"
printf 'x\n' > "$OF_TARGET/README.md"
git -C "$OF_TARGET" add -A
git -C "$OF_TARGET" commit -qm "initial commit"
OF_ROOT="$(git -C "$OF_TARGET" rev-list --max-parents=0 HEAD | tail -1)"
OF_HOME_SAVE="$HOME"
export HOME="$(mktemp -d)"
mkdir -p "$HOME/.agents"
printf '{ "locations": { "%s": "%s" } }\n' "$OF_ROOT" "$OF_TARGET" > "$HOME/.agents/handoff.json"

cat > "$OF/.agents/handoff/handoff.json" << JSON
{
  "topology": "cross-repo",
  "ttlHours": 4,
  "_generated": {
    "schema": 2,
    "repos": [
      { "group": "acme", "alias": "lib", "audience": "acme-lib-$$", "rootCommit": "$OF_ROOT" }
    ]
  }
}
JSON
OF_OUT="$(cd "$OF" && HANDOFF_NO_MAIN=1 . ./.agents/handoff/handoff && DIR="$OF/.agents/handoff" board_repo_entry "acme-lib-$$")"
chk "the registry resolves from _generated inside handoff.json" \
  "ok|$(cd "$OF_TARGET" && pwd -P)|$OF_ROOT" "$OF_OUT"

# That answer came from the LEGACY user map above, which is still read until someone moves it into
# the board (ADR 0010). Reading it must never write it back — the board owns the cache now.
chk "reading the legacy ~ map leaves the board's cache unwritten" "no" \
  "$([ -e "$OF/.agents/handoff/.locations.json" ] && echo yes || echo no)"

# Every board now HAS a handoff.json, so "present but declares no fleet" is the ordinary state of a
# single-repo board. Reporting that as a corrupt registry would send someone to repair a good file.
printf '{ "topology": "single-repo", "ttlHours": 4 }\n' > "$OF/.agents/handoff/handoff.json"
OF_NONE="$(cd "$OF" && HANDOFF_NO_MAIN=1 . ./.agents/handoff/handoff && DIR="$OF/.agents/handoff" board_repo_entry "acme-lib-$$")"
chk "a board with no fleet reports no-registry, not bad-registry" "no-registry||" "$OF_NONE"

# CONSEQUENCE OF CONSOLIDATION, asserted so it cannot regress quietly: the registry now shares a
# file with the board's config, so a corrupt registry is no longer a soft degrade of one feature —
# it takes the whole CLI down. That is the right direction (a board whose config cannot be parsed
# should not answer questions about itself), and it is loud: exit 3, naming the file and the parse
# error. A LEGACY standalone repos.json keeps degrading to `bad-registry`, since a board that has
# not been re-synced should not be worse off than before.
printf '{ nope\n' > "$OF/.agents/handoff/handoff.json"
OF_BAD="$(cd "$OF" && ./.agents/handoff/handoff list 2>&1)"
chk "a corrupt board config is fatal, not a silent degrade" "3" \
  "$(
    cd "$OF" && ./.agents/handoff/handoff list > /dev/null 2>&1
    echo $?
  )"
chk_contains "and it names the file that could not be read" "$OF_BAD" "cannot read"
chk_contains "and the parse error itself" "$OF_BAD" "handoff.json"

printf '{ "topology": "cross-repo", "ttlHours": 4 }\n' > "$OF/.agents/handoff/handoff.json"
printf '{ nope\n' > "$OF/.agents/handoff/repos.json"
OF_LEG="$(cd "$OF" && HANDOFF_NO_MAIN=1 . ./.agents/handoff/handoff && DIR="$OF/.agents/handoff" board_repo_entry "acme-lib-$$")"
chk "a corrupt LEGACY repos.json still only degrades brief resolution" "bad-registry||" "$OF_LEG"
chk "and the board still lists" "0" "$(
  cd "$OF" && ./.agents/handoff/handoff list > /dev/null 2>&1
  echo $?
)"
export HOME="$OF_HOME_SAVE"

printf '\nbundle rosters are bounded, and a dangling one can be closed\n'
# The session banner is injected into every agent's context on every session, so an unbounded
# roster is a token cost levied on unrelated work forever. One live board carries a bundle
# declaring 100 children of which 97 do not exist.
RB="$(mkboard)"
hb "$RB" new wide-bundle --orchestrator --title "Wide bundle" \
  --children c-one,c-two,c-three,c-four,c-five,c-six,c-seven,c-eight > /dev/null
RB_LIST="$(hb "$RB" list)"
chk_contains "list truncates a long roster" "$RB_LIST" "… and 3 more"
chk "and shows exactly the limit before the tail" "5" \
  "$(printf '%s' "$RB_LIST" | grep -o 'c-[a-z]*-handoff (MISSING)' | wc -l | tr -d ' ')"
chk_contains "the count is always there, whatever the roster does" "$RB_LIST" "0/8 done"
RB_V="$(hb "$RB" list --verbose)"
chk "--verbose restores the whole roster" "8" \
  "$(printf '%s' "$RB_V" | grep -o 'c-[a-z]*-handoff (MISSING)' | wc -l | tr -d ' ')"
# Captured first: `printf | grep -q` under pipefail fails whenever grep exits before printf finishes
# writing, so the old one-liner flaked on a broken pipe rather than on the behaviour it checks.
RB_BARE="$(hb "$RB" list)"
chk "a bare list still works after the flag was added" "yes" \
  "$(grep -q '^ID ' <<< "$RB_BARE" && echo yes || echo no)"

# The generated summary line inside the bundle doc is truncated too: the table right below it
# carries every child, so a full roster there is the same information twice.
chk_contains "the generated summary line is bounded as well" \
  "$(sed -n 's/^\*\*.*Outstanding — //p' "$RB/.agents/handoff/wide-bundle-handoff.md")" "and 3 more"
# Counted as TABLE ROWS, not as occurrences of the word: the truncated summary line above the table
# also names a few of them, and a loose count silently passes whether the table is complete or not.
chk "while the generated table still carries every child, one row each" "8" \
  "$(grep -c '^| `c-[a-z]*-handoff` | `MISSING`' "$RB/.agents/handoff/wide-bundle-handoff.md")"

# --stub exists for children that are ALREADY on the roster and were never filed — which is every
# one of the 97. Skipping them as "already a child" would make the flag a no-op exactly when needed.
STUB_OUT="$(hb "$RB" children add --stub wide-bundle c-one c-two)"
chk_contains "--stub files a child that is already on the roster" "$STUB_OUT" "filed stub c-one-handoff"
chk "and the doc really exists afterwards" "yes" \
  "$([ -f "$RB/.agents/handoff/c-one-handoff.md" ] && echo yes || echo no)"
chk "a stub is a REAL handoff, claimable like any other" "yes" \
  "$(printf '%s' "$(hb "$RB" claim c-one "working the stub")" | grep -q 'Claimed' && echo yes || echo no)"
chk "the bundle now counts it as outstanding work, not as a gap" "yes" \
  "$(printf '%s' "$(hb "$RB" list)" | grep -q 'c-one-handoff (open)' && echo yes || echo no)"
chk_contains "--stub is refused on rm, where it means nothing" \
  "$(hb "$RB" children rm --stub wide-bundle c-two)" "only applies to 'children add'"

printf '\nthe secret scanner — write path, outbound, and a recorded override (ADR 0005)\n'
# The scanner exists because the only control before it was an HTML comment asking people not to
# paste secrets. Its two invariants are asserted everywhere below: NOTHING is written when it
# trips, and the refusal names the RULE, never the value it matched.
#
# `printf` builds every test credential from parts. A literal one in this file would be caught by
# the very sweep this feature adds to `verify`, and the file would then fail its own check.
AWSKEY="AKIA""IOSFODNN7EXAMPLE"
GHKEY="ghp_""abcdefghijklmnopqrstuvwxyz1234"

chk "a plausible AWS key id trips its rule" "aws-access-key-id" "$(printf '%s\n' "$AWSKEY" | scan_secrets)"
chk "and a GitHub token trips its own" "github-token" "$(printf '%s\n' "$GHKEY" | scan_secrets)"
chk "a clean line trips nothing, and says so by exit status" "1" \
  "$(
    printf 'nothing here\n' | scan_secrets > /dev/null
    echo $?
  )"
# The single most important false-negative case and the single most important false-positive case.
# A security handoff is MOSTLY prose about credentials; a scanner that fires on the word is a
# scanner that gets bypassed with --force-secret on every write, which is the same as no scanner.
chk "prose about secrets is not a secret" "1" \
  "$(
    printf 'rotate the deploy token and the db password before Friday\n' | scan_secrets > /dev/null
    echo $?
  )"
chk "and neither is a redaction placeholder" "1" \
  "$(
    printf 'password = <redacted len=25 sha256:585c2252>\n' | scan_secrets > /dev/null
    echo $?
  )"

SEC="$(mkboard)"
NEW_OUT="$(hb "$SEC" new leak-probe --title "probe" --note "key $AWSKEY here")"
chk_contains "new refuses a credential pasted into a flag" "$NEW_OUT" "aws-access-key-id"
chk "the refusal never echoes the value" "0" \
  "$(printf '%s' "$NEW_OUT" | grep -cF "$AWSKEY")"
# "Nothing was written" has to be literally true, which is why cmd_new renders to a temp file.
chk "and nothing was written" "no" \
  "$([ -f "$SEC/.agents/handoff/leak-probe-handoff.md" ] && echo yes || echo no)"

FORCE_OUT="$(hb "$SEC" new leak-probe --title "probe" --note "key $AWSKEY here" --force-secret "example key from the vendor's own docs")"
chk_contains "--force-secret gets past it" "$FORCE_OUT" "overridden"
chk_contains "and the override is RECORDED, with its reason" \
  "$(cat "$SEC/.agents/handoff/leak-probe-handoff.md")" "secret-scan OVERRIDDEN at creation (aws-access-key-id)"
chk_contains "naming the reason, not just the fact" \
  "$(cat "$SEC/.agents/handoff/leak-probe-handoff.md")" "example key from the vendor's own docs"
chk_contains "a bare --force-secret is refused — an unstated reason is a silent bypass" \
  "$(hb "$SEC" new other-probe --title "p" --force-secret)" "needs a value"

# Bash 5.2 turns patsub_replacement on by default: an unquoted & in the replacement of
# ${var//pat/rep} expands to the matched text, so the template's placeholder name would replace each
# '&'. /bin/bash 3.2 has no such option, so only a bash 5.2 run (the ubuntu-latest job) can fail here.
AMP="$(mkboard)"
hb "$AMP" new amp-probe --title "Fix A & B" --note "a & b" > /dev/null
chk "an & in --title stays literal" "title: Fix A & B" \
  "$(grep '^title:' "$AMP/.agents/handoff/amp-probe-handoff.md")"
chk "an & in --note stays literal" "note: a & b" \
  "$(grep '^note:' "$AMP/.agents/handoff/amp-probe-handoff.md")"

# release carries pasted terminal output more often than any other command, and terminal output is
# where credentials appear.
hb "$SEC" new rel-probe --title "rel" > /dev/null
hb "$SEC" claim rel-probe "x" > /dev/null
REL_OUT="$(hb "$SEC" release rel-probe --status done --verified-by "ran the suite with $GHKEY")"
chk_contains "release refuses a credential in the evidence" "$REL_OUT" "github-token"
chk "and the doc is untouched — still open, not archived" "open" \
  "$(sed -n 's/^status: //p' "$SEC/.agents/handoff/rel-probe-handoff.md" | head -1)"

printf '\noutbound redaction — the brief is scanned before anything leaves (ADR 0005)\n'
# The half that was missing. The CLI checked a RETURNED brief for pasted credentials while
# splicing document sections verbatim into an OUTBOUND one with no check at all.
OB="$(mkboard)"
hb "$OB" new ctx-leak --title "ctx leak" > /dev/null
python3 - "$OB/.agents/handoff/ctx-leak-handoff.md" "$AWSKEY" << 'PY'
import sys
p, key = sys.argv[1], sys.argv[2]
s = open(p, encoding="utf-8").read()
open(p, "w", encoding="utf-8").write(s.replace("## Context\n", "## Context\n\nthe backup job authenticates as %s.\n" % key, 1))
PY
OB_OUT="$(hb "$OB" export ctx-leak --to Bob)"
chk_contains "export refuses a brief that would carry a credential" "$OB_OUT" "aws-access-key-id"
chk "no brief was written" "no" \
  "$([ -f "$OB/.agents/handoff/briefs/ctx-leak-handoff.brief.md" ] && echo yes || echo no)"
# The refusal happens BEFORE the claim on purpose: a lease taken for an export that never
# happened is a lease nobody knows to release.
chk "no lease was taken" "no" \
  "$([ -d "$OB/.agents/handoff/.locks/ctx-leak-handoff" ] && echo yes || echo no)"
chk "and the doc was not stamped as delegated" "" \
  "$(sed -n 's/^delegated_at: //p' "$OB/.agents/handoff/ctx-leak-handoff.md" | head -1)"

# A brief carries the four sections an executor needs and nothing else. The board's internal
# chronology — where the work stands, and who did what when — does not leave the board.
hb "$OB" new clean-unit --title "clean unit" > /dev/null
hb "$OB" export clean-unit --to Alice > /dev/null
CLEAN_BRIEF="$OB/.agents/handoff/briefs/clean-unit-handoff.brief.md"
chk "a clean brief carries no Current state" "0" "$(grep -c '^## Current state' "$CLEAN_BRIEF")"
chk "and no Activity log" "0" "$(grep -c '^## Activity' "$CLEAN_BRIEF")"

printf '\nexit codes — success is 0, on every command, restricted or not\n'
# Every assertion in this file checked OUTPUT. None checked status, and that gap shipped a bug:
# cmd_claim ended in `is_restricted ... && restricted_banner ...`, so a claim on an ORDINARY doc
# returned the condition's false status and exited 1 while succeeding in every visible way — and
# the restricted case, the one nobody runs in a loop, was the only one that exited 0. Anything
# gating on `handoff claim && ...` read every successful ordinary claim as a failure.
#
# `hb` captures output, so it cannot carry a status; these call the board CLI directly.
hbrc() { # repo subcommand... -> exit status only
  (cd "$1" && shift && ./.agents/handoff/handoff "$@" > /dev/null 2>&1)
  echo $?
}
XC="$(mkboard)"
chk "new (normal)" "0" "$(hbrc "$XC" new plain --title "Plain")"
chk "new (restricted)" "0" "$(hbrc "$XC" new locked --title "Locked" --sensitivity restricted)"
chk "claim (normal) — the regression" "0" "$(hbrc "$XC" claim plain "working")"
chk "claim (restricted)" "0" "$(hbrc "$XC" claim locked "working")"
chk "touch" "0" "$(hbrc "$XC" touch plain)"
chk "release --status open" "0" "$(hbrc "$XC" release plain --status open)"
chk "list" "0" "$(hbrc "$XC" list)"
chk "index" "0" "$(hbrc "$XC" index)"
chk "export (normal)" "0" "$(hbrc "$XC" export plain --to Someone)"
# And the refusals still refuse: a uniform 0 would be the same bug wearing the other mask.
hbrc "$XC" release locked --status open > /dev/null
chk "export (restricted) refuses" "1" "$(hbrc "$XC" export locked --to Someone)"
chk "claim on an unknown id refuses" "1" "$(hbrc "$XC" claim no-such-doc "x")"
chk "release with no --status refuses" "1" "$(hbrc "$XC" release plain)"

printf '\nsensitivity — a handling flag, not an access boundary (ADR 0005)\n'
SN="$(mkboard)"
hb "$SN" new key-rotation --title "Key rotation inventory" --sensitivity restricted --severity high > /dev/null
SN_DOC="$SN/.agents/handoff/key-rotation-handoff.md"
chk "restricted is recorded in frontmatter" "restricted" "$(sed -n 's/^sensitivity: //p' "$SN_DOC" | head -1)"
chk "an ordinary doc records the default explicitly, so the field is discoverable" "normal" \
  "$(
    hb "$SN" new ordinary --title "ordinary" > /dev/null
    sed -n 's/^sensitivity: //p' "$SN/.agents/handoff/ordinary-handoff.md" | head -1
  )"
chk_contains "a bad value is refused rather than silently read as normal" \
  "$(hb "$SN" new typo-doc --title "t" --sensitivity restrcted)" "bad --sensitivity"
chk_contains "and it is refused on a standalone doc, which is never exported anyway" \
  "$(hb "$SN" new ref-doc --title "r" --standalone --sensitivity restricted)" "never exported"

# Captured ONCE: claim takes a lease, so a second call would be answered by the lease, not the
# banner.
SN_CLAIM="$(hb "$SN" claim key-rotation "starting")"
chk_contains "claim prints the handling banner" "$SN_CLAIM" "RESTRICTED"
# The whole failure mode of a flag like this is being read as a permission. The banner has to say
# what it is not, in the same breath as what it is.
chk_contains "and the banner says plainly that it is not an access control" "$SN_CLAIM" "not an access control"

EXP_OUT="$(hb "$SN" export key-rotation --to "an external executor")"
chk_contains "export refuses a restricted doc outright" "$EXP_OUT" "sensitivity: restricted"
chk "with no brief written" "no" \
  "$([ -f "$SN/.agents/handoff/briefs/key-rotation-handoff.brief.md" ] && echo yes || echo no)"
# There is no --force-secret for this. The scanner's override is for false positives; restricted
# is a stated decision about the work, and an override would be a way to unmake it by accident.
chk_contains "and --force-secret does not unlock it" \
  "$(hb "$SN" export key-rotation --to X --force-secret "I am sure")" "sensitivity: restricted"

# The index keeps the title. Redacting it makes the board useless for exactly the work that most
# needs coordination, and the id discloses as much as the title does.
chk_contains "the index still lists it, by title" "$(cat "$SN/.agents/handoff/INDEX.md")" "Key rotation inventory"

# A bundle is refused WHOLE. Exporting the other children while refusing the restricted one would
# hand an executor a cover naming a unit they were never sent.
SB="$(mkboard)"
hb "$SB" new safe-child --title "safe" > /dev/null
hb "$SB" new secret-child --title "secret" --sensitivity restricted > /dev/null
hb "$SB" new roll-up --orchestrator --title "Roll-up" --children safe-child,secret-child > /dev/null
SB_OUT="$(hb "$SB" export roll-up --to Contractor)"
chk_contains "a bundle with a restricted child is refused" "$SB_OUT" "restricted child"
chk "and no cover file was written" "no" \
  "$([ -f "$SB/.agents/handoff/briefs/roll-up-handoff.cover.md" ] && echo yes || echo no)"
chk "nor a brief for the innocent sibling" "no" \
  "$([ -f "$SB/.agents/handoff/briefs/safe-child-handoff.brief.md" ] && echo yes || echo no)"

printf '\nschema versioning — read forward, refuse to write backward (ADR 0003)\n'
# These two are ONE decision. Warn-and-proceed covers reading and says nothing about writing, so an
# older CLI could read a newer doc, release it, and silently drop every field it did not know.
# Shipping only the read half is worse than shipping neither, so both are asserted together.
SV="$(mkboard)"
# The CLI's own schema, read off the frozen copy — a test that spells the number breaks on every bump.
CLI_SCHEMA="$(sed -n 's/^SCHEMA_VERSION=//p' "$SRC/handoff" | head -1)"
hb "$SV" new from-the-future --title "Written by a newer CLI" > /dev/null
FUT="$SV/.agents/handoff/from-the-future-handoff.md"
python3 - "$FUT" << 'PY'
import pathlib, sys
p = pathlib.Path(sys.argv[1])
import re
s = re.sub(r"^schema: [0-9]+$", "schema: 99", p.read_text(), count=1, flags=re.M)
# A field this CLI has never heard of, to prove nothing quietly eats it. Deliberately nonsense:
# it was `sensitivity` until that became a real field, and a placeholder the CLI later learns
# stops testing anything.
p.write_text(s.replace("status: open", "status: open\nquantum_flux: 7", 1))
PY
hb "$SV" new ordinary-doc --title "An ordinary doc" > /dev/null

SV_LIST="$(hb "$SV" list)"
chk_contains "a newer doc is still LISTED" "$SV_LIST" "from-the-future-handoff"
chk_contains "with one warning naming both versions" "$SV_LIST" "is schema 99; this CLI understands $CLI_SCHEMA"
chk "the warning is printed once, not once per doc" "1" \
  "$(printf '%s' "$SV_LIST" | grep -c 'this CLI understands' | tr -d ' ')"

chk_contains "claim on a newer doc is REFUSED" "$(hb "$SV" claim from-the-future "try")" "refusing to write it"
chk_contains "release too" "$(hb "$SV" release from-the-future --status open)" "refusing to write it"
chk_contains "and export, which stamps the doc" "$(hb "$SV" export from-the-future --to Someone)" "refusing to write it"
chk "the unknown field was never touched" "yes" \
  "$(grep -q '^quantum_flux: 7' "$FUT" && echo yes || echo no)"
chk "an ordinary doc is completely unaffected" "yes" \
  "$(printf '%s' "$(hb "$SV" claim ordinary-doc "fine")" | grep -q 'Claimed' && echo yes || echo no)"

printf '\nmigrate — structure only, and gated (ADR 0003)\n'
SM="$(mkboard)"
SMB="$SM/.agents/handoff"
cat > "$SMB/legacy-one-handoff.md" << 'EOF'
---
id: legacy-one-handoff
title: Written before the schema was versioned
type: coordination
status: open
severity: medium
created: 2026-01-01
updated: 2026-01-01
---

## Context

Predates environment, depends_on and Current state.
EOF
# mkboard writes no handoff.json, so this used to raise FileNotFoundError and stamp nothing — the
# gate still read as schema 0 (absent means 0), so the assertions passed while the setup they
# depend on had silently not happened, and the suite printed a traceback everyone learned to skip.
python3 - "$SMB/handoff.json" << 'PY'
import json, os, sys
p = sys.argv[1]
d = json.load(open(p)) if os.path.exists(p) else {}
d["schema"] = 0
json.dump(d, open(p, "w"), indent=2, sort_keys=True)
PY
chk_contains "a dry run reports what it would do and writes nothing" \
  "$(hb "$SM" migrate --dry-run)" "would migrate legacy-one-handoff"
chk "and really wrote nothing" "" "$(sed -n 's/^schema: //p' "$SMB/legacy-one-handoff.md" | head -1)"

# GATE: a live lease in this section. Migrating rewrites the file its holder is working in.
hb "$SM" claim legacy-one "holding it" > /dev/null
chk_contains "a live lease in the section blocks migration" "$(hb "$SM" migrate --yes)" "live lease(s) in this section"
hb "$SM" release legacy-one --status open > /dev/null

MIG="$(hb "$SM" migrate --yes)"
chk_contains "migration reports the version move" "$MIG" "Board schema 0 → $CLI_SCHEMA"
chk "environment becomes EXPLICIT (absent already meant dev — this asserts nothing new)" "dev" \
  "$(sed -n 's/^environment: //p' "$SMB/legacy-one-handoff.md" | head -1)"
chk "depends_on gains its empty list" "[]" \
  "$(sed -n 's/^depends_on: //p' "$SMB/legacy-one-handoff.md" | head -1)"
chk "the doc is stamped" "$CLI_SCHEMA" "$(sed -n 's/^schema: //p' "$SMB/legacy-one-handoff.md" | head -1)"
chk "a rewritable Current state section is added" "yes" \
  "$(grep -q '^## Current state' "$SMB/legacy-one-handoff.md" && echo yes || echo no)"
# STRUCTURE ONLY. A migration that seeded Current state from the activity log, or stamped a
# sensitivity, would be writing a claim nobody made — on a board full of credential inventories
# that is an actively false claim, which is why this is asserted rather than assumed.
chk "but it is left EMPTY — no value was inferred" "" \
  "$(sed -n '/^## Current state/,/^## /p' "$SMB/legacy-one-handoff.md" | grep -v '^## \|^<!--\|^$' | head -1)"
chk "each migrated doc gains exactly one activity entry" "1" \
  "$(grep -c 'migrated to schema 1' "$SMB/legacy-one-handoff.md" | tr -d ' ')"
chk "the board itself is stamped" "$CLI_SCHEMA" \
  "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("schema"))' "$SMB/handoff.json")"
chk_contains "re-running is a no-op, not a second rewrite" "$(hb "$SM" migrate --yes)" "nothing to migrate"

# A payload bump moves a different number, and must not drag the whole board through a rewrite.
python3 - "$SMB/handoff.json" << 'PY'
import json, sys
p = sys.argv[1]
d = json.load(open(p))
d.setdefault("_generated", {})["payloadVersion"] = "setup-handoff 999"
json.dump(d, open(p, "w"), indent=2, sort_keys=True)
PY
chk_contains "a payload-only bump triggers no migration" "$(hb "$SM" migrate)" "nothing to migrate"

printf '\nshared board — lease visibility and push-CAS\n'
SB="$(mkshared)"
"$SB/handoff" new cas-case --title "CAS case" --audience acme-api > /dev/null
CLAIM_OUT="$("$SB/handoff" claim cas-case "first" 2>&1)"
chk_contains "the claim reports repairing the stale .locks/ ignore rule" "$CLAIM_OUT" "removed '.locks/'"
chk ".locks/ is no longer ignored on a remote-backed board" "" \
  "$(grep -xF '.locks/' "$SB/.gitignore" 2> /dev/null)"
chk "the lease is committed, not left in the worktree" "yes" \
  "$(git -C "$SB" ls-files --error-unmatch .locks/cas-case-handoff/owner > /dev/null 2>&1 && echo yes || echo no)"
chk "the claim commit was pushed" "" "$(git -C "$SB" status -sb | grep -o 'ahead')"
chk "the doc travels with its lease" "yes" \
  "$(git -C "$SB" ls-files --error-unmatch cas-case-handoff.md > /dev/null 2>&1 && echo yes || echo no)"
chk "the generated index travels too, so the next fast-forward is not blocked" "yes" \
  "$(git -C "$SB" ls-files --error-unmatch INDEX.md > /dev/null 2>&1 && echo yes || echo no)"

printf '\nboard_generated_dirty — every GENERATED spelling, scoped to its own section\n'
# Regression test. board_generated_dirty used to list only INDEX.md and */INDEX.md — the flat
# board and the subfolder layout — and never INDEX-<group>.md, which is what sec_index() writes
# under LAYOUT=prefix. A regenerated prefix sub-index was then left behind by lease_commit_push,
# so the next board_sync_or_die fast-forward refused it. Each layout's spellings are asserted, so a
# future edit that widens one and forgets another fails loudly.
#
# Since ADR 0019 a lease commit carries only its OWN section's generated files: the roll-up and
# every other section's index stay out of it, which is what stops unrelated claims in different
# groups contending on one file. So each layout is asserted from inside a section, both ways.
#
# The board must be a SHARED board — the root of its own git worktree, per ADR 0002 — not a board
# nested inside a larger repo (mkboard's shape). `git status --porcelain` always reports paths
# relative to the repo ROOT, never to the `-C` directory, so a nested board's files would come
# back prefixed with the path down to it and never match board_generated_dirty's bare patterns.
# lease_commit_push, the caller this guards, only ever runs against a shared board (leases_shared
# gates it), so mkshared is the fixture that actually matches production.
GDB="$(mkshared)"
mkdir -p "$GDB/widgets"
: > "$GDB/INDEX.md"                 # flat layout, and the roll-up on a grouped board
: > "$GDB/widgets/INDEX.md"         # subfolder layout
: > "$GDB/INDEX-widgets.md"         # prefix layout — the spelling the original fix added
: > "$GDB/INDEX-gadgets.md"         # another section's prefix sub-index
: > "$GDB/TRACKER-DRIFT.md"         # flat drift file
: > "$GDB/widgets/TRACKER-DRIFT.md" # subfolder drift file
: > "$GDB/TRACKER-DRIFT-widgets.md" # prefix drift file
: > "$GDB/INDEX-widgets.md.bak"     # decoy: a near-miss name that must NOT be swept in
gdb_has() { printf '%s\n' "$1" | grep -qxF "$2" && echo yes || echo no; }
GDB_FLAT="$(DIR="$GDB" LAYOUT="" GROUP="" && board_generated_dirty)"
GDB_SUB="$(DIR="$GDB" LAYOUT=subfolder GROUP=widgets && board_generated_dirty)"
GDB_PRE="$(DIR="$GDB" LAYOUT=prefix GROUP=widgets && board_generated_dirty)"
chk "flat board — its index is reported" "yes" "$(gdb_has "$GDB_FLAT" INDEX.md)"
chk "flat board — its TRACKER-DRIFT is reported" "yes" "$(gdb_has "$GDB_FLAT" TRACKER-DRIFT.md)"
chk "flat board — a grouped spelling is not" "no" "$(gdb_has "$GDB_FLAT" widgets/INDEX.md)"
chk "subfolder section — its sub-index is reported" "yes" "$(gdb_has "$GDB_SUB" widgets/INDEX.md)"
chk "subfolder section — its TRACKER-DRIFT is reported" "yes" "$(gdb_has "$GDB_SUB" widgets/TRACKER-DRIFT.md)"
chk "subfolder section — the roll-up is not (ADR 0019)" "no" "$(gdb_has "$GDB_SUB" INDEX.md)"
chk "prefix section — its sub-index is reported (the bug the original test guards)" "yes" \
  "$(gdb_has "$GDB_PRE" INDEX-widgets.md)"
chk "prefix section — its TRACKER-DRIFT is reported" "yes" "$(gdb_has "$GDB_PRE" TRACKER-DRIFT-widgets.md)"
chk "prefix section — another section's sub-index is not (ADR 0019)" "no" "$(gdb_has "$GDB_PRE" INDEX-gadgets.md)"
chk "prefix section — the roll-up is not (ADR 0019)" "no" "$(gdb_has "$GDB_PRE" INDEX.md)"
chk "a near-miss name is not swept in" "no" "$(gdb_has "$GDB_PRE" INDEX-widgets.md.bak)"
trash "$GDB" 2> /dev/null

printf '\nshared board — expiry is stamped from the commit, not the claiming clock\n'
# Rewrite the recorded expiry into the deep past and commit it. On a shared board the reader
# recomputes from the COMMIT time, so the lease is still live; trusting the field would report it
# expired and hand the work to a second machine while the first is still holding it.
grep -v '^expires=' "$SB/.locks/cas-case-handoff/owner" > "$SB/.locks/cas-case-handoff/owner.t"
printf 'expires=1\n' >> "$SB/.locks/cas-case-handoff/owner.t"
mv "$SB/.locks/cas-case-handoff/owner.t" "$SB/.locks/cas-case-handoff/owner"
git -C "$SB" commit -qam "tamper"
chk "a hand-edited expires= does not expire a committed lease" "held" \
  "$(cd "$SB" && HANDOFF_NO_MAIN=1 . ./handoff && lock_state cas-case-handoff | cut -d'|' -f1)"

printf '\nshared board — a second machine loses the race it did not win\n'
SB2="$(mktemp -d)/clone"
git clone -q "$(git -C "$SB" remote get-url origin)" "$SB2"
git -C "$SB2" config user.email "other@example.com"
git -C "$SB2" config user.name "other"
"$SB/handoff" new race-case --title "Race case" --audience acme-api > /dev/null
"$SB/handoff" claim race-case "machine one" > /dev/null
git -C "$SB2" fetch -q && git -C "$SB2" merge -q --ff-only '@{upstream}'
RACE_OUT="$("$SB2/handoff" claim race-case "machine two" 2>&1)"
chk "the second machine's claim fails" "1" "$([ -n "$RACE_OUT" ] && echo 1 || echo 0)"
chk_contains "and it says the lease is already held" "$RACE_OUT" "CLAIMED by"

printf '\nshared board — claim is strict offline, release is optimistic\n'
SB3="$(mkshared)"
"$SB3/handoff" new offline-case --title "Offline case" --audience acme-api > /dev/null
"$SB3/handoff" claim offline-case "before the network went" > /dev/null
git -C "$SB3" remote set-url origin "/nonexistent/gone.git"
OFF_CLAIM="$("$SB3/handoff" new second-case --title "Second case" --audience acme-api > /dev/null && "$SB3/handoff" claim second-case "offline" 2>&1)"
chk_contains "claim refuses when the remote is unreachable" "$OFF_CLAIM" "cannot reach the board's remote"
chk "nothing was claimed" "free" \
  "$(cd "$SB3" && HANDOFF_NO_MAIN=1 . ./handoff && lock_state second-case-handoff | cut -d'|' -f1)"
OFF_REL="$("$SB3/handoff" release offline-case --status open "stopping" 2>&1)"
chk_contains "release still succeeds offline" "$OFF_REL" "Released offline-case-handoff"
chk_contains "and says the push is still owed" "$OFF_REL" "push did not land"
chk "the lease is gone locally either way" "free" \
  "$(cd "$SB3" && HANDOFF_NO_MAIN=1 . ./handoff && lock_state offline-case-handoff | cut -d'|' -f1)"

printf '\nshared board — a lost CAS leaves nothing behind\n'
# Losing the race is the normal outcome of one, so the undo has to be complete: no lease, no
# commit, and nothing that would make the NEXT fetch refuse. A remote that rejects the push is the
# faithful simulation — it is precisely what a non-fast-forward rejection looks like to the client.
SB4="$(mkshared)"
SB4_REMOTE="$(git -C "$SB4" remote get-url origin)"
cat > "$SB4_REMOTE/hooks/pre-receive" << 'HOOK'
#!/bin/sh
exit 1
HOOK
chmod +x "$SB4_REMOTE/hooks/pre-receive"
"$SB4/handoff" new lost-case --title "Lost case" --audience acme-api > /dev/null
LOST_OUT="$("$SB4/handoff" claim lost-case "will lose the race" 2>&1)"
chk_contains "a rejected push refuses the claim rather than keeping it locally" "$LOST_OUT" "nothing was claimed"
chk "no lease is left behind" "free" \
  "$(cd "$SB4" && HANDOFF_NO_MAIN=1 . ./handoff && lock_state lost-case-handoff | cut -d'|' -f1)"
chk "the losing commit is rolled back, so the next fetch still fast-forwards" "" \
  "$(git -C "$SB4" log --oneline | grep -c 'claim lost-case' | grep -v '^0$')"
chk "and the rollback used no hard reset — the doc it wrote is still on disk" "yes" \
  "$([ -f "$SB4/lost-case-handoff.md" ] && echo yes || echo no)"
# ADR 0019: a rejected push is retried, but boundedly — a remote that keeps refusing is an outage,
# and a claim that spun on it forever would hide one. The hook counts every push it refuses.
printf 'x\n' > "$SB4.pushes"
cat > "$SB4_REMOTE/hooks/pre-receive" << HOOK
#!/bin/sh
printf 'x\n' >> "$SB4.pushes"
exit 1
HOOK
: > "$SB4.pushes"
"$SB4/handoff" claim lost-case "retries then gives up" > /dev/null 2>&1
chk "a claim whose push keeps being refused tries exactly three times" "3" \
  "$(wc -l < "$SB4.pushes" | tr -d ' ')"

printf '\ndedicated board — a lease commit touches only its own group (ADR 0019)\n'
# Every lease commit used to regenerate the board-root roll-up and stage it, so two claims of
# unrelated handoffs in DIFFERENT groups contended on the same file. The roll-up now belongs to
# `handoff index` alone; a lease commit carries its own section's sub-index and nothing wider.
mkshared_grouped() { # -> board dir: a subfolder-layout board with groups alpha and beta
  local b
  b="$(mkshared)"
  printf '{\n  "topology": "cross-repo",\n  "ttlHours": 4,\n  "groupLayout": "subfolder",\n  "groups": ["alpha", "beta"]\n}\n' > "$b/handoff.json"
  HANDOFF_GROUP=alpha "$b/handoff" new a-work --title "Alpha work" --audience acme-api > /dev/null
  HANDOFF_GROUP=alpha "$b/handoff" new a-more --title "More alpha work" --audience acme-api > /dev/null
  HANDOFF_GROUP=beta "$b/handoff" new b-work --title "Beta work" --audience acme-api > /dev/null
  "$b/handoff" index > /dev/null
  git -C "$b" add -A
  git -C "$b" commit -qm "grouped board"
  git -C "$b" push -q
  printf '%s' "$b"
}
# A second machine: a clone of the same remote, as a different session.
mkclone() { # board -> clone dir
  local c
  c="$(mktemp -d)/clone"
  git clone -q "$(git -C "$1" remote get-url origin)" "$c"
  git -C "$c" config user.email "other@example.com"
  git -C "$c" config user.name "other"
  printf '%s' "$c"
}
GS="$(mkshared_grouped)"
GS_ROLLUP="$(git -C "$GS" rev-parse HEAD:INDEX.md)"
GS_BETA="$(git -C "$GS" rev-parse HEAD:beta/INDEX.md)"
HANDOFF_GROUP=alpha "$GS/handoff" claim a-work "scoped" > /dev/null 2>&1
chk "the claim landed" "yes" \
  "$(git -C "$GS" ls-files --error-unmatch alpha/.locks/a-work-handoff/owner > /dev/null 2>&1 && echo yes || echo no)"
chk "the roll-up INDEX.md is not part of a lease commit" "$GS_ROLLUP" "$(git -C "$GS" rev-parse HEAD:INDEX.md)"
chk "another group's sub-index is not part of it either" "$GS_BETA" "$(git -C "$GS" rev-parse HEAD:beta/INDEX.md)"
chk "the claiming group's own sub-index is" "yes" \
  "$(git -C "$GS" show --name-only --format= HEAD | grep -qxF 'alpha/INDEX.md' && echo yes || echo no)"
chk "and the claim leaves no generated file behind in the worktree" "" \
  "$(git -C "$GS" status --porcelain)"
chk "the roll-up is still regenerated by handoff index" "yes" \
  "$("$GS/handoff" index > /dev/null && [ -n "$(git -C "$GS" status --porcelain -- INDEX.md)" ] && echo yes || echo no)"
git -C "$GS" checkout -q -- INDEX.md

printf '\ndedicated board — a lost race is retried, never merged (ADR 0019)\n'
# The race is staged for real: a pre-push hook on machine one lets machine two claim first, so
# machine one's push is a genuine non-fast-forward rejection against a remote that moved.
remote_leases() { # board -> the lease keys committed on its remote, space-separated
  # @{upstream}, not origin/HEAD: mkshared adds the remote rather than cloning it, and before git
  # 2.48 a fetch never creates origin/HEAD, so every caller would read an empty lease list.
  git -C "$1" ls-tree -r --name-only '@{upstream}' | sed -n 's|^.*\.locks/\([^/]*\)/owner$|\1|p' | sort | tr '\n' ' ' | sed 's/ $//'
}
race_hook() { # board clone group id -> installs a one-shot pre-push hook that claims first
  cat > "$1/.git/hooks/pre-push" << HOOK
#!/bin/sh
[ -f "$1.raced" ] && exit 0
: > "$1.raced"
unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_PREFIX
HANDOFF_SESSION_ID=machine-two HANDOFF_GROUP=$3 "$2/handoff" claim $4 "machine two" > /dev/null 2>&1
exit 0
HOOK
  chmod +x "$1/.git/hooks/pre-push"
}
GR="$(mkshared_grouped)"
GR2="$(mkclone "$GR")"
race_hook "$GR" "$GR2" beta b-work
GR_OUT="$(HANDOFF_GROUP=alpha "$GR/handoff" claim a-work "machine one" 2>&1)"
chk_contains "a claim that lost the push race to unrelated work retries and wins" "$GR_OUT" "Claimed a-work-handoff"
git -C "$GR" fetch -q
chk "both leases are on the remote" "a-work-handoff b-work-handoff" \
  "$(remote_leases "$GR")"
chk "and machine one is not left behind its remote" "" "$(git -C "$GR" status -sb | grep -o 'ahead\|behind')"

GRS="$(mkshared_grouped)"
GRS2="$(mkclone "$GRS")"
race_hook "$GRS" "$GRS2" alpha a-work
GRS_OUT="$(HANDOFF_GROUP=alpha "$GRS/handoff" claim a-work "machine one" 2>&1)"
chk_contains "a race for the SAME handoff still refuses the loser" "$GRS_OUT" "their push landed before yours"
chk "after re-syncing, the loser sees the lease as held" "held" \
  "$(cd "$GRS" && HANDOFF_NO_MAIN=1 HANDOFF_GROUP=alpha . ./handoff && lock_state a-work-handoff | cut -d'|' -f1)"
chk "held by the winner, not by the loser" "1" \
  "$(grep -c 'session=machine-two' "$GRS/alpha/.locks/a-work-handoff/owner" 2> /dev/null)"

GRL="$(mkshared_grouped)"
GRL2="$(mkclone "$GRL")"
HANDOFF_GROUP=alpha "$GRL/handoff" claim a-work "to release" > /dev/null 2>&1
git -C "$GRL2" pull -q --ff-only
race_hook "$GRL" "$GRL2" beta b-work
GRL_OUT="$(HANDOFF_GROUP=alpha "$GRL/handoff" release a-work --status open "stopping" 2>&1)"
chk "a release that lost the push race retries instead of warning" "" \
  "$(printf '%s' "$GRL_OUT" | grep -o 'push did not land')"
git -C "$GRL" fetch -q
chk "and the released lease is gone from the remote" "b-work-handoff" \
  "$(remote_leases "$GRL")"
trash "$GS" "$GR" "$GR2" "$GRS" "$GRS2" "$GRL" "$GRL2" 2> /dev/null

printf '\ndepends_on across groups — a qualified id names the other section (ADR 0021)\n'
XG="$(mkshared)"
printf '{\n  "topology": "cross-repo",\n  "ttlHours": 4,\n  "groupLayout": "subfolder",\n  "groups": ["libs", "api"]\n}\n' > "$XG/handoff.json"
xg() { # group subcommand... -> run the board CLI acting in that section
  local g="$1"
  shift
  HANDOFF_REPO=acme-api HANDOFF_GROUP="$g" "$XG/handoff" "$@" 2>&1
}
xg libs new shared-dto --title "Shared DTO" > /dev/null
xg api new consume-dto --title "Consume DTO" --after libs/shared-dto > /dev/null
chk "a qualified --after keeps its group" "depends_on: [libs/shared-dto-handoff]" \
  "$(grep '^depends_on:' "$XG/api/consume-dto-handoff.md")"

XG_CLAIM="$(xg api claim consume-dto "start")"
chk_contains "claim finds the prerequisite in the other group" "$XG_CLAIM" "libs/shared-dto-handoff (open)"
chk "and never calls it unfiled" "0" "$(printf '%s' "$XG_CLAIM" | grep -c 'not filed')"
xg api release consume-dto --status open "stopping" > /dev/null

xg libs claim shared-dto "land it" > /dev/null
xg libs release shared-dto --status done --verified-by "bash dto.test.sh — 4 passed, 0 failed" > /dev/null
XG_CLAIM2="$(xg api claim consume-dto "again")"
chk "a landed prerequisite in another group raises no warning" "0" \
  "$(printf '%s' "$XG_CLAIM2" | grep -c 'prerequisites')"
xg api release consume-dto --status open "stopping" > /dev/null

XG_BAD="$(xg api new bad-group --title "Bad group" --after nope/x)"
chk_contains "an unknown group is refused by name" "$XG_BAD" "names group 'nope'"
chk "and nothing is written" "no" "$([ -f "$XG/api/bad-group-handoff.md" ] && echo yes || echo no)"

xg api new own-group --title "Own group" --after api/local-thing > /dev/null
chk "a qualified entry naming its own group is stored bare" "depends_on: [local-thing-handoff]" \
  "$(grep '^depends_on:' "$XG/api/own-group-handoff.md")"

chk_contains "more than one '/' is refused" \
  "$(xg api new too-deep --title "Too deep" --after a/b/c)" "more than one '/'"

xg api new plain --title "Plain" --after own-group > /dev/null
chk "a bare --after inside one section is unchanged" "depends_on: [own-group-handoff]" \
  "$(grep '^depends_on:' "$XG/api/plain-handoff.md")"

chk "a hand-edited mixed-case entry reads canonically" "libs/shared-dto-handoff" \
  "$(cd "$XG" && HANDOFF_NO_MAIN=1 HANDOFF_GROUP=api . ./handoff && dep_read 'Libs/Shared-DTO')"

chk_contains "a bundle refuses a child in another group" \
  "$(xg api new bundle-x --title "Bundle" --orchestrator --children libs/x)" "stays within one group"

XF="$(mkshared)"
chk_contains "a flat board refuses the qualified form" \
  "$(HANDOFF_REPO=acme-api "$XF/handoff" new flat-q --title "Flat" --after libs/x 2>&1)" "this board has no groups"

xg libs new x --title "Libs x" > /dev/null
xg api new x --title "Api x" > /dev/null
xg api new uses-own-x --title "Uses api x" --after x > /dev/null
chk "move names a dependent in another group" "api/consume-dto-handoff" \
  "$(cd "$XG" && HANDOFF_NO_MAIN=1 HANDOFF_GROUP=libs . ./handoff && move_dependents_of shared-dto-handoff)"
chk "a bare id in another group's doc is that group's, not the mover's" "" \
  "$(cd "$XG" && HANDOFF_NO_MAIN=1 HANDOFF_GROUP=libs . ./handoff && move_dependents_of x-handoff)"
chk "an own-section dependent is still named bare" "uses-own-x-handoff" \
  "$(cd "$XG" && HANDOFF_NO_MAIN=1 HANDOFF_GROUP=api . ./handoff && move_dependents_of x-handoff)"

# A bundle stays within one group on `children add` as well as `--children` (ADR 0021).
xg api new bun2 --title "Bundle" --orchestrator --children one > /dev/null
chk_contains "children add refuses a child in another group" \
  "$(xg api children add bun2 libs/x)" "stays within one group"
XG_STUB="$(xg api children add bun2 --stub libs/x)"
chk_contains "children add --stub refuses it the same way" "$XG_STUB" "stays within one group"
chk "and files no stub named after the folded id" "no" "$([ -f "$XG/api/libs-x-handoff.md" ] && echo yes || echo no)"

# An unusable bare --after keeps its reason.
chk_contains "an unusable bare --after says why" \
  "$(xg api new bang --title b --after '!!!')" "needs at least one letter or digit"

# A qualified entry hand-edited into a board without groups is reported, never resolved.
HANDOFF_REPO=acme-api "$XF/handoff" new shared --title s > /dev/null 2>&1
HANDOFF_REPO=acme-api "$XF/handoff" new q --title q > /dev/null 2>&1
sed -i.bak 's|^depends_on:.*|depends_on: [libs/shared-handoff]|' "$XF/q-handoff.md" && trash "$XF/q-handoff.md.bak" 2> /dev/null
XF_CLAIM="$(HANDOFF_REPO=acme-api "$XF/handoff" claim q "start" 2>&1)"
chk_contains "a qualified entry on a flat board is reported unresolvable" "$XF_CLAIM" "names a group, but this board has no groups"
chk "and is not looked up as if it were flat" "0" "$(printf '%s' "$XF_CLAIM" | grep -c '(open)')"

# Pin the earlier fix: a flow-style dependent must show up under set -uo pipefail.
HANDOFF_REPO=acme-api "$XF/handoff" new base --title b > /dev/null 2>&1
HANDOFF_REPO=acme-api "$XF/handoff" new dep --title d --after base > /dev/null 2>&1
chk "move names a flow-style dependent on a flat board" "dep-handoff" \
  "$(cd "$XF" && HANDOFF_REPO=acme-api HANDOFF_NO_MAIN=1 . ./handoff && move_dependents_of base-handoff)"

# Prefix layout: the section prefix is not part of the label.
XP="$(mkshared)"
printf '{\n  "topology": "cross-repo",\n  "ttlHours": 4,\n  "groupLayout": "prefix",\n  "groups": ["libs", "api"]\n}\n' > "$XP/handoff.json"
xp() { # group subcommand... -> run the board CLI acting in that section
  local g="$1"
  shift
  HANDOFF_REPO=acme-api HANDOFF_GROUP="$g" "$XP/handoff" "$@" 2>&1
}
xp libs new x --title x > /dev/null
xp api new y --title y --after libs/x > /dev/null
xp libs new z --title z --after x > /dev/null
chk "prefix layout names dependents as group/id, without the doubled prefix" "z-handoff, api/y-handoff" \
  "$(cd "$XP" && HANDOFF_NO_MAIN=1 HANDOFF_GROUP=libs . ./handoff && move_dependents_of x-handoff)"

printf '\nboard_repo_entry — schema 2 identifies by root commit, never by path\n'
# The registry carries no path at all. Resolution goes through the per-machine location map, which
# is what lets one committed board resolve on a machine whose checkout layout differs from the
# machine that wrote it.
S2="$(mkboard)"
S2_TARGET="$(mktemp -d)/acme-lib"
mkdir -p "$S2_TARGET"
git -C "$S2_TARGET" init -q
git -C "$S2_TARGET" config user.email "test@example.com"
git -C "$S2_TARGET" config user.name "test"
printf 'x\n' > "$S2_TARGET/README.md"
git -C "$S2_TARGET" add -A
git -C "$S2_TARGET" commit -qm "initial commit"
S2_ROOT="$(git -C "$S2_TARGET" rev-list --max-parents=0 HEAD | tail -1)"
cat > "$S2/.agents/handoff/repos.json" << JSON
{
  "version": 2,
  "repos": [
    { "group": "acme", "alias": "lib", "audience": "acme-lib-$$", "rootCommit": "$S2_ROOT" }
  ]
}
JSON
HOME_SAVE="$HOME"
export HOME="$(mktemp -d)"
mkdir -p "$HOME/.agents"
printf '{ "version": 1, "locations": { "%s": "%s" } }\n' "$S2_ROOT" "$S2_TARGET" > "$HOME/.agents/handoff-locations.json"
S2_OUT="$(cd "$S2" && HANDOFF_NO_MAIN=1 . ./.agents/handoff/handoff && DIR="$S2/.agents/handoff" board_repo_entry "acme-lib-$$")"
chk "a path-less entry resolves through the per-machine location map" \
  "ok|$(cd "$S2_TARGET" && pwd -P)|$S2_ROOT" "$S2_OUT"
printf '{ "version": 1, "locations": {} }\n' > "$HOME/.agents/handoff-locations.json"
S2_MISS="$(cd "$S2" && HANDOFF_NO_MAIN=1 . ./.agents/handoff/handoff && DIR="$S2/.agents/handoff" WORKSPACE_ROOT="/nonexistent" board_repo_entry "acme-lib-$$")"
chk "an identified but unlocatable repo says so, rather than claiming it is undeclared" \
  "no-location||$S2_ROOT" "$S2_MISS"
export HOME="$HOME_SAVE"

printf '\nboard resolution stays inside the repo, and handoff.local.json outranks handoff.json (ADR 0010)\n'
# A CLI that sits in no board, so rung 2 (this file's own directory) cannot answer and the repo's
# config decides — the shape of a user-level install, which is where an unbounded walk did harm.
BR_BIN="$(mktemp -d)"
cp "$SRC/handoff" "$BR_BIN/handoff"
brun() { # dir subcommand... -> run the unhoused CLI from dir, with no board exported
  (cd "$1" && shift && env -u HANDOFF_BOARD_PATH -u HANDOFF_BOARD_SOURCE bash "$BR_BIN/handoff" "$@") 2>&1
}
brboard() { # dir -> make dir a board the resolver recognizes
  mkdir -p "$1/scripts"
  cp "$SRC/config.sh" "$1/scripts/config.sh"
}
BR_WS="$(cd "$(mktemp -d)" && pwd -P)"
brboard "$BR_WS/.agents/handoff"
BR_REPO="$BR_WS/src/nested/repo"
mkdir -p "$BR_REPO/sub"
git -C "$BR_REPO" init -q
chk_contains "an unwired repo two folders below an unrelated board resolves no board" \
  "$(brun "$BR_REPO" which)" "no board found"
chk "and says so with exit 3, not by acting on that board" 3 \
  "$(
    brun "$BR_REPO/sub" which > /dev/null
    echo $?
  )"
mkdir -p "$BR_WS/plain/dir"
chk_contains "a folder outside any repo does not walk up either" \
  "$(brun "$BR_WS/plain/dir" which)" "no board found"
chk_contains "the folder that holds the board still resolves it" \
  "$(brun "$BR_WS" which)" "$BR_WS/.agents/handoff"

brboard "$BR_REPO/.agents/handoff"
chk_contains "an in-repo board resolves from a subfolder of that repo" \
  "$(brun "$BR_REPO/sub" which)" "in-repo .agents/handoff"

BR_TEAM="$(cd "$(mktemp -d)" && pwd -P)"
BR_MINE="$(cd "$(mktemp -d)" && pwd -P)"
brboard "$BR_TEAM"
brboard "$BR_MINE"
printf '{ "board": "%s" }\n' "$BR_TEAM" > "$BR_REPO/.agents/handoff.json"
chk_contains "the committed config outranks the in-repo board" \
  "$(brun "$BR_REPO" which)" "$BR_TEAM"
printf '{ "board": "%s" }\n' "$BR_MINE" > "$BR_REPO/.agents/handoff.local.json"
BR_OUT="$(brun "$BR_REPO" which)"
chk_contains "handoff.local.json outranks handoff.json" "$BR_OUT" "$BR_MINE"
chk_contains "and which names it as the source" "$BR_OUT" "handoff.local.json"
printf '{ "group": "mine" }\n' > "$BR_REPO/.agents/handoff.local.json"
chk_contains "a local file that names no board falls through to handoff.json" \
  "$(brun "$BR_REPO" which)" "$BR_TEAM"
printf '{ "board": "%s/gone" }\n' "$BR_MINE" > "$BR_REPO/.agents/handoff.local.json"
BR_GONE="$(brun "$BR_REPO" which)"
chk_contains "a local board that is absent is a hard error, never a fallback" "$BR_GONE" "does not exist"
chk_contains "and the error names the local file" "$BR_GONE" "handoff.local.json"

printf '\na linked worktree resolves the board of its main checkout\n'
# `.claude/worktrees/<topic>` is where Claude Code puts a worktree. The committed relative path names
# nothing there, and handoff.local.json is ignored by git, so the worktree has no copy of it.
WC_WS="$(cd "$(mktemp -d)" && pwd -P)/ws"
WC_REPO="$WC_WS/acme-api"
WC_NESTED="$WC_REPO/.claude/worktrees/topic"
mkdir -p "$WC_REPO/.agents"
git -C "$WC_REPO" init -q
printf '.agents/handoff/\n.agents/handoff.local.json\n' > "$WC_REPO/.gitignore"
printf '{ "board": "../.agents/handoff" }\n' > "$WC_REPO/.agents/handoff.json"
git -C "$WC_REPO" add -A
git -C "$WC_REPO" -c user.name=t -c user.email=t@example.invalid commit -qm "initial commit"
git -C "$WC_REPO" worktree add -q -b topic "$WC_NESTED" 2> /dev/null
wc_code() { # dir -> exit code of `which` there
  brun "$1" which > /dev/null
  echo $?
}
WC_NONE="$(brun "$WC_NESTED" which)"
chk_contains "a board that is missing everywhere is still a hard error" "$WC_NONE" "does not exist"
chk "with exit 3" 3 "$(wc_code "$WC_NESTED")"
# An in-repo clone that nobody recorded is not a stated choice: the main checkout refuses it as well.
brboard "$WC_REPO/.agents/handoff"
chk "an unrecorded in-repo clone is refused in the main checkout" 3 "$(wc_code "$WC_REPO")"
chk "and in its worktree" 3 "$(wc_code "$WC_NESTED")"
printf '{ "board": ".agents/handoff" }\n' > "$WC_REPO/.agents/handoff.local.json"
WC_LOCAL="$(brun "$WC_NESTED" which)"
chk_contains "the in-repo clone that the main checkout recorded is used" "$WC_LOCAL" "$WC_REPO/.agents/handoff"
chk_contains "and which names that file as the source" "$WC_LOCAL" "$WC_REPO/.agents/handoff.local.json"
brboard "$WC_WS/.agents/handoff"
chk "the configured path is tried from the main checkout first" "board    $WC_WS/.agents/handoff" \
  "$(brun "$WC_NESTED" which | grep '^board')"
mkdir -p "$WC_NESTED/sub"
chk "also from a subfolder of the worktree" "board    $WC_WS/.agents/handoff" \
  "$(brun "$WC_NESTED/sub" which | grep '^board')"
# A copied local file (.worktreeinclude does that) keeps its meaning. A dispatcher reads it too.
cp "$WC_REPO/.agents/handoff.local.json" "$WC_NESTED/.agents/handoff.local.json"
chk "a copied handoff.local.json names the same board" "board    $WC_REPO/.agents/handoff" \
  "$(brun "$WC_NESTED" which | grep '^board')"
chk "also through a board's dispatcher" "board    $WC_REPO/.agents/handoff" \
  "$(cd "$WC_NESTED" && HANDOFF_BOARD_PATH="$WC_WS/.agents/handoff" HANDOFF_BOARD_SOURCE="this board's dispatcher" \
    bash "$BR_BIN/handoff" which 2>&1 | grep '^board')"
printf '{ "board": "gone" }\n' > "$WC_NESTED/.agents/handoff.local.json"
chk "an absent board in the worktree's own local file is a hard error" 3 "$(wc_code "$WC_NESTED")"
rm -f "$WC_NESTED/.agents/handoff.local.json"
# A worktree that has a board at the configured path keeps it.
WC_FAR="$(cd "$(mktemp -d)" && pwd -P)"
git -C "$WC_REPO" worktree add -q -b far "$WC_FAR/acme-api" 2> /dev/null
brboard "$WC_FAR/.agents/handoff"
chk "a board beside the worktree wins over the main checkout's" "board    $WC_FAR/.agents/handoff" \
  "$(brun "$WC_FAR/acme-api" which | grep '^board')"
# The git dir of a submodule sits inside its parent, so it names no checkout of the submodule.
WC_SUPER="$(cd "$(mktemp -d)" && pwd -P)/super"
git init -q "$WC_SUPER"
git -C "$WC_SUPER" -c protocol.file.allow=always submodule --quiet add "$WC_REPO" mods/api 2> /dev/null
brboard "$WC_SUPER/.git/modules/.agents/handoff"
chk "a submodule never resolves a board from its parent's git dir" 3 "$(wc_code "$WC_SUPER/mods/api")"
chk "(the submodule is there, so that refusal means something)" "yes" \
  "$([ -f "$WC_SUPER/mods/api/.agents/handoff.json" ] && echo yes || echo no)"

printf '\nthe location cache lives in the board, not under ~ (ADR 0010)\n'
LC="$(mkboard)"
LC_TARGET="$(cd "$(mktemp -d)" && pwd -P)/acme-lib"
mkdir -p "$LC_TARGET"
git -C "$LC_TARGET" init -q
git -C "$LC_TARGET" config user.email "test@example.com"
git -C "$LC_TARGET" config user.name "test"
printf 'x\n' > "$LC_TARGET/README.md"
git -C "$LC_TARGET" add -A
git -C "$LC_TARGET" commit -qm "initial commit"
LC_ROOT="$(git -C "$LC_TARGET" rev-list --max-parents=0 HEAD | tail -1)"
cat > "$LC/.agents/handoff/handoff.json" << JSON
{
  "topology": "cross-repo",
  "_generated": {
    "schema": 2,
    "repos": [
      { "group": "acme", "alias": "lib", "audience": "acme-lib-$$", "rootCommit": "$LC_ROOT" }
    ]
  }
}
JSON
LC_HOME_SAVE="$HOME"
export HOME="$(mktemp -d)"
LC_OUT="$(cd "$LC" && HANDOFF_NO_MAIN=1 . ./.agents/handoff/handoff && DIR="$LC/.agents/handoff" WORKSPACE_ROOT="$(dirname "$LC_TARGET")" board_repo_entry "acme-lib-$$")"
chk "a discovered checkout resolves" "ok|$LC_TARGET|$LC_ROOT" "$LC_OUT"
chk "and is cached in the board's .locations.json" "$LC_TARGET" \
  "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["locations"][sys.argv[2]])' "$LC/.agents/handoff/.locations.json" "$LC_ROOT" 2> /dev/null)"
chk "and nothing is written under ~" "no" \
  "$([ -e "$HOME/.agents" ] && echo yes || echo no)"
LC_CACHED="$(cd "$LC" && HANDOFF_NO_MAIN=1 . ./.agents/handoff/handoff && DIR="$LC/.agents/handoff" WORKSPACE_ROOT="/nonexistent" board_repo_entry "acme-lib-$$")"
chk "the board cache answers without a scan" "ok|$LC_TARGET|$LC_ROOT" "$LC_CACHED"

# A legacy map still ANSWERS until it is moved — declining the move must not break resolution.
LC2="$(mkboard)"
cp "$LC/.agents/handoff/handoff.json" "$LC2/.agents/handoff/handoff.json"
mkdir -p "$HOME/.agents"
printf '{ "locations": { "%s": "%s", "someoneelse": "/elsewhere" }, "groups": {} }\n' \
  "$LC_ROOT" "$LC_TARGET" > "$HOME/.agents/handoff.json"
LC_LEGACY="$(cd "$LC2" && HANDOFF_NO_MAIN=1 . ./.agents/handoff/handoff && DIR="$LC2/.agents/handoff" WORKSPACE_ROOT="/nonexistent" board_repo_entry "acme-lib-$$")"
chk "an unmigrated legacy map still resolves" "ok|$LC_TARGET|$LC_ROOT" "$LC_LEGACY"
chk "and resolving from it writes nothing" "no" \
  "$([ -e "$LC2/.agents/handoff/.locations.json" ] && echo yes || echo no)"
chk "the offer counts only this board's entries" "1" \
  "$(HANDOFF_NO_MAIN=1 . "$SRC/config.sh" && handoff_legacy_locations "$LC2/.agents/handoff")"
chk_contains "locations names the pending move" "$(hb "$LC2" locations)" "1 legacy location(s)"
chk "and reporting it moves nothing" "no" \
  "$([ -e "$LC2/.agents/handoff/.locations.json" ] && echo yes || echo no)"
# Declining is what every non-interactive write does: no tty, so no prompt and no move.
hb "$LC2" new offer-probe --title "probe" > /dev/null
chk "a write with nobody to ask moves nothing" "no" \
  "$([ -e "$LC2/.agents/handoff/.locations.json" ] && echo yes || echo no)"
LC_MOVED="$(hb "$LC2" locations --move)"
chk_contains "locations --move reports the move" "$LC_MOVED" "Moved 1 location(s)"
chk "the entry is now in the board" "$LC_TARGET" \
  "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["locations"][sys.argv[2]])' "$LC2/.agents/handoff/.locations.json" "$LC_ROOT" 2> /dev/null)"
chk "and gone from the user map" "False" \
  "$(python3 -c 'import json,sys; print(sys.argv[2] in json.load(open(sys.argv[1]))["locations"])' "$HOME/.agents/handoff.json" "$LC_ROOT")"
chk "another board's entry stays in the user map" "True" \
  "$(python3 -c 'import json,sys; print("someoneelse" in json.load(open(sys.argv[1]))["locations"])' "$HOME/.agents/handoff.json")"
chk "unrelated keys in the user file are untouched" "True" \
  "$(python3 -c 'import json,sys; print("groups" in json.load(open(sys.argv[1])))' "$HOME/.agents/handoff.json")"
chk "the board ignores its cache" "yes" \
  "$(grep -qxF '.locations.json' "$LC2/.agents/handoff/.gitignore" && echo yes || echo no)"
chk "nothing is left to offer" "0" \
  "$(HANDOFF_NO_MAIN=1 . "$SRC/config.sh" && handoff_legacy_locations "$LC2/.agents/handoff")"
export HOME="$LC_HOME_SAVE"

printf '\ncheckpoint publishes Current state and keeps the lease (ADR 0011)\n'
# Progress used to reach teammates only at `release`, and `touch` extends a lease without carrying
# any. A checkpoint is the middle: rewrite Current state, commit and push, keep holding the work.
CPB="$(mkshared)"
cph() { # session subcommand... -> run the shared board's CLI as that session
  local s="$1"
  shift
  HANDOFF_SESSION_ID="$s" "$CPB/handoff" "$@" 2>&1
}
CP_ME="cp-self-$$"
cph "$CP_ME" new cp-work --title "Checkpoint work" --audience acme-api > /dev/null
CPD="$CPB/cp-work-handoff.md"
chk_contains "checkpoint on an unclaimed handoff refuses" \
  "$(cph "$CP_ME" checkpoint cp-work "early")" "not claimed"
cph "$CP_ME" claim cp-work "starting" > /dev/null
CP_OUT="$(cph "$CP_ME" checkpoint cp-work "Parser written; tests next.")"
chk_contains "checkpoint reports what it did" "$CP_OUT" "Checkpointed cp-work-handoff"
chk "Current state holds exactly the new text" "Parser written; tests next." \
  "$(doc_section "$CPD" "Current state")"
cph "$CP_ME" checkpoint cp-work "Tests pass; docs next." > /dev/null
chk "a second checkpoint overwrites, never appends" "Tests pass; docs next." \
  "$(doc_section "$CPD" "Current state")"
chk "the section still sits above Context" "before" \
  "$([ "$(grep -n '^## Current state' "$CPD" | cut -d: -f1)" -lt "$(grep -n '^## Context' "$CPD" | cut -d: -f1)" ] && echo before || echo after)"
chk "updated is stamped" "$(date +%Y-%m-%d)" "$(sed -n 's/^updated: //p' "$CPD" | head -1)"
chk "the status is untouched" "open" "$(sed -n 's/^status: //p' "$CPD" | head -1)"
chk "the lease is still held by this session" "$CP_ME" \
  "$(sed -n 's/^session=//p' "$CPB/.locks/cp-work-handoff/owner" 2> /dev/null)"
chk "the checkpoint is committed" "yes" \
  "$(git -C "$CPB" log -1 --format=%s | grep -q 'checkpoint cp-work-handoff' && echo yes || echo no)"
chk "and pushed" "" "$(git -C "$CPB" status -sb | grep -o 'ahead')"
chk "the remote has the new Current state" "yes" \
  "$(git -C "$CPB" show "origin/$(git -C "$CPB" rev-parse --abbrev-ref HEAD):cp-work-handoff.md" | grep -qx 'Tests pass; docs next.' && echo yes || echo no)"

chk_contains "another session cannot checkpoint a lease it does not hold" \
  "$(cph "cp-other-$$" checkpoint cp-work "hijack")" "does not hold"
chk "and nothing was written" "Tests pass; docs next." "$(doc_section "$CPD" "Current state")"

CP_LEAK="$(cph "$CP_ME" checkpoint cp-work "key $AWSKEY in the config")"
chk_contains "the Current state text is secret-scanned" "$CP_LEAK" "looks like it contains a credential"
chk "and a refused checkpoint writes nothing" "Tests pass; docs next." "$(doc_section "$CPD" "Current state")"

# With no text, a checkpoint publishes the doc as the holder already edited it by hand.
awk '/^## Current state/ { print; print ""; print "Edited by hand under the lease."; skip = 1; next }
     skip && /^## / { skip = 0; print "" }
     !skip { print }' "$CPD" > "$CPD.tmp" && cat "$CPD.tmp" > "$CPD"
cph "$CP_ME" checkpoint cp-work > /dev/null
chk "a text-less checkpoint pushes the hand edit" "yes" \
  "$(git -C "$CPB" show "origin/$(git -C "$CPB" rev-parse --abbrev-ref HEAD):cp-work-handoff.md" | grep -qx 'Edited by hand under the lease.' && echo yes || echo no)"
chk_contains "checkpoint on a standalone doc refuses — there is no lease to keep" \
  "$(
    cph "$CP_ME" new cp-ref --standalone --title "ref" --audience acme-api > /dev/null
    cph "$CP_ME" checkpoint cp-ref "x"
  )" "standalone"

printf '\nboard commits are Conventional Commits\n'
# A board is a git repo like any other, and its history is linted like any other. The CLI writes
# most of that history, so a subject it builds that fails commitlint fails on every board. `board`
# is the seed commit mkshared writes, not the CLI's.
cph "$CP_ME" release cp-work --status open "parked" > /dev/null
CC_BAD="$(git -C "$CPB" log --format=%s | grep -vx 'board' \
  | grep -vE '^(chore|docs|build)\((other|docs|setup)\): [a-z0-9]' || true)"
chk "every subject the CLI wrote has an allowed type and scope" "" "$CC_BAD"
chk "and fits the 100-character header limit" "" \
  "$(git -C "$CPB" log --format=%s | awk 'length > 100' || true)"
# claim, checkpoint and release ran above; move, migrate, reap, the hook's lease extension, the
# installer and the mirror workflow are not exercised on a pushed board here, so hold their
# literals to the same rule at the source.
chk "no commit subject in the shipped sources uses the bare handoff: prefix" "" \
  "$(grep -nE '"handoff: (claim|extend lease|move|checkpoint|release|migrate|reap|install)' \
    "$SRC/handoff" "$SRC/hooks.sh" "$SRC/lint/setup-handoff.sh" "$SRC/lint/mirror-workflow.yml" || true)"
chk "no commit subject uses a scope commitlint does not allow" "" \
  "$(grep -nE 'commit[^"]*-m "[a-z]+\((board|handoff)\)' "$SRC/lint/setup-handoff.sh" "$SRC/lint/mirror-workflow.yml" || true)"

printf '\nan external tracker attaches per board, by reference (ADR 0011, schema 2)\n'
XR="$(mkboard)"
XRB="$XR/.agents/handoff"
chk_contains "--ref on a board that attaches no tracker refuses" \
  "$(hb "$XR" new no-tracker --title "t" --ref ABC-1)" "attaches no external tracker"
chk "and creates nothing" "no" "$([ -f "$XRB/no-tracker-handoff.md" ] && echo yes || echo no)"
printf '{ "external": { "kind": "sprints", "system": "jira", "refPattern": "[A-Z]+-[0-9]+" } }\n' > "$XRB/handoff.json"
hb "$XR" new ticketed --title "Ticketed" --ref ABC-12 > /dev/null
chk "new --ref records external_ref" "ABC-12" "$(sed -n 's/^external_ref: //p' "$XRB/ticketed-handoff.md" | head -1)"
chk "a new doc is stamped with the current schema" "$CUR_SCHEMA" "$(sed -n 's/^schema: //p' "$XRB/ticketed-handoff.md" | head -1)"
chk_contains "a reference that does not match refPattern refuses" \
  "$(hb "$XR" new mistyped --title "m" --ref abc12)" "does not match"
chk "and creates nothing" "no" "$([ -f "$XRB/mistyped-handoff.md" ] && echo yes || echo no)"
chk_contains "the pattern matches the WHOLE reference, not a substring" \
  "$(hb "$XR" new padded --title "p" --ref "see ABC-12 please")" "does not match"
hb "$XR" new other --title "Other" --ref XYZ-9 > /dev/null
hb "$XR" new unticketed --title "Unticketed" > /dev/null
XR_LIST="$(hb "$XR" list --ref ABC-12)"
chk_contains "list --ref shows the matching doc" "$XR_LIST" "ticketed-handoff"
chk "and nothing else" "0" "$(printf '%s\n' "$XR_LIST" | grep -c 'other-handoff\|unticketed-handoff')"
chk "a doc without a reference carries no external_ref line" "0" \
  "$(grep -c '^external_ref' "$XRB/unticketed-handoff.md")"

printf '\nmigrating schema 1 to 2 changes structure only\n'
XM="$(mkboard)"
XMB="$XM/.agents/handoff"
hb "$XM" new one-doc --title "One" > /dev/null
hb "$XM" new zero-doc --title "Zero" > /dev/null
git -C "$XM" add -A && git -C "$XM" commit -qm "board"
# Age the board: one doc at schema 1, one at schema 0 (no stamp, no Current state).
XT="$(mktemp)"
awk '{ sub(/^schema: [0-9]+$/, "schema: 1"); print }' "$XMB/one-doc-handoff.md" > "$XT" && cat "$XT" > "$XMB/one-doc-handoff.md"
awk '/^schema: /{next} /^environment: /{next} /^depends_on: /{next} /^## Current state/{skip=1; next} skip && /^## /{skip=0} !skip{print}' \
  "$XMB/zero-doc-handoff.md" > "$XT" && cat "$XT" > "$XMB/zero-doc-handoff.md"

printf '{ "schema": 1 }\n' > "$XMB/handoff.json"
git -C "$XM" add -A && git -C "$XM" commit -qm "aged"
XM_OUT="$(hb "$XM" migrate --yes)"
chk_contains "migrate names the step" "$XM_OUT" "1 → 2"
chk "a schema-1 doc is stamped with the current schema" "$CUR_SCHEMA" "$(sed -n 's/^schema: //p' "$XMB/one-doc-handoff.md" | head -1)"
chk "a schema-0 doc goes all the way up" "$CUR_SCHEMA" "$(sed -n 's/^schema: //p' "$XMB/zero-doc-handoff.md" | head -1)"
chk "and still gains its Current state on the way" "yes" \
  "$(grep -q '^## Current state' "$XMB/zero-doc-handoff.md" && echo yes || echo no)"
chk "no reference is invented" "0" "$(grep -c '^external_ref' "$XMB/one-doc-handoff.md")"
chk_contains "the migration is logged on the doc" "$(cat "$XMB/one-doc-handoff.md")" "migrated to schema $CUR_SCHEMA"
chk "the board is stamped with the current schema" "$CUR_SCHEMA" \
  "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("schema"))' "$XMB/handoff.json")"

# A schema-1 CLI must refuse to write a schema-2 doc: it would silently drop external_ref (ADR 0003).
XO="$(mktemp -d)"
sed 's/^SCHEMA_VERSION=[0-9]*$/SCHEMA_VERSION=1/' "$SRC/handoff" > "$XO/handoff"
chk_contains "a schema-1 CLI refuses to claim a current-schema doc" \
  "$(cd "$XR" && HANDOFF_BOARD_PATH="$XRB" bash "$XO/handoff" claim ticketed "old tool" 2>&1)" "refusing to write"

printf '\nmove transfers a handoff between boards, checked against the remotes (ADR 0011)\n'
# A board's trust boundary is read from its git remote: same host and owner, or a target with no
# remote, proceeds; anything else refuses until the target's host/owner is named. The bare remotes
# stay local — url.insteadOf maps each hosted-looking URL onto its bare directory, so pushes land
# while the configured URL still carries the host and owner the check reads.
mkremote() { # url -> a shared board whose origin is configured as <url>
  local b bare
  b="$(mkshared)"
  bare="$(dirname "$b")/origin.git"
  git -C "$b" remote set-url origin "$1"
  git -C "$b" config "url.$bare.insteadOf" "$1"
  printf '%s' "$b"
}
MV_ME="mv-self-$$"
mvh() { # board subcommand... -> that board's CLI as this session
  local b="$1"
  shift
  (cd "$b" && HANDOFF_SESSION_ID="$MV_ME" ./handoff "$@") 2>&1
}
MVA="$(mkremote "git@github.com:acme/board-a.git")"
MVB="$(mkremote "https://github.com/acme/board-b.git")"
MVC="$(mkremote "git@github.com:globex/board-c.git")"

mvh "$MVA" new mv-work --title "Movable work" --audience acme-api > /dev/null
mvh "$MVA" new mv-base --title "Base" --audience acme-api > /dev/null
mvh "$MVA" new mv-dep --title "Dependent" --audience acme-api --after mv-base > /dev/null

chk_contains "move refuses a handoff this session does not hold" \
  "$(mvh "$MVA" move mv-work --to "$MVB")" "claim it first"

mvh "$MVA" claim mv-work "moving it" > /dev/null
MV_OUT="$(mvh "$MVA" move mv-work --to "$MVB")"
chk_contains "same host and owner proceeds" "$MV_OUT" "Moved mv-work-handoff"
chk "the doc lands on the target" "yes" "$([ -f "$MVB/mv-work-handoff.md" ] && echo yes || echo no)"
chk "and arrives unclaimed" "no" "$([ -d "$MVB/.locks/mv-work-handoff" ] && echo yes || echo no)"
chk_contains "the target records where it came from" "$(sed -n 's/^moved_from: //p' "$MVB/mv-work-handoff.md")" "github.com/acme/board-a"
chk "the source no longer lists it as open work" "0" "$(mvh "$MVA" list | grep -c 'mv-work-handoff')"
chk "the source keeps an archived pointer, not a copy" "yes" \
  "$([ -f "$MVA/archive/mv-work-handoff.md" ] && grep -q '^moved_to: ' "$MVA/archive/mv-work-handoff.md" && echo yes || echo no)"
chk "the pointer's body is one line" "1" \
  "$(awk 'n >= 2 && NF { print } /^---$/ { n++ }' "$MVA/archive/mv-work-handoff.md" | wc -l | tr -d ' ')"
chk "a same-owner move is not logged as crossing remotes" "0" "$(grep -c 'across remotes' "$MVB/mv-work-handoff.md")"
chk "the source lease is gone" "no" "$([ -d "$MVA/.locks/mv-work-handoff" ] && echo yes || echo no)"
chk "the target commit is pushed" "" "$(git -C "$MVB" status -sb | grep -o 'ahead')"
chk "the source commit is pushed" "" "$(git -C "$MVA" status -sb | grep -o 'ahead')"

mvh "$MVA" new mv-away --title "Away" --audience acme-api > /dev/null
mvh "$MVA" claim mv-away "moving" > /dev/null
MV_X="$(mvh "$MVA" move mv-away --to "$MVC")"
chk_contains "a different owner refuses" "$MV_X" "refusing"
chk_contains "and names both remotes" "$MV_X" "github.com/globex"
chk "and moves nothing" "no" "$([ -f "$MVC/mv-away-handoff.md" ] && echo yes || echo no)"
chk_contains "a wrong --to-remote is still refused" \
  "$(mvh "$MVA" move mv-away --to "$MVC" --to-remote github.com/acme)" "refusing"
chk_contains "naming the target's host/owner proceeds" \
  "$(mvh "$MVA" move mv-away --to "$MVC" --to-remote github.com/globex)" "Moved mv-away-handoff"
chk "a named crossing is recorded on the moved doc" "1" "$(grep -c 'across remotes, target named as github.com/globex' "$MVC/mv-away-handoff.md")"

mvh "$MVA" new mv-secret --title "Restricted" --audience acme-api --sensitivity restricted > /dev/null
mvh "$MVA" claim mv-secret "moving" > /dev/null
chk_contains "a restricted doc never crosses a differing remote, even when named" \
  "$(mvh "$MVA" move mv-secret --to "$MVC" --to-remote github.com/globex)" "restricted"
chk "and stays put" "yes" "$([ -f "$MVA/mv-secret-handoff.md" ] && echo yes || echo no)"
chk_contains "but moves within the same owner" \
  "$(mvh "$MVA" move mv-secret --to "$MVB")" "Moved mv-secret-handoff"

mvh "$MVA" claim mv-dep "moving" > /dev/null
mvh "$MVA" move mv-dep --to "$MVB" > /dev/null
chk "depends_on does not cross boards" "[]" "$(sed -n 's/^depends_on: //p' "$MVB/mv-dep-handoff.md")"
chk_contains "it becomes an external blocker naming the dependency" \
  "$(sed -n 's/^blocked_on: //p' "$MVB/mv-dep-handoff.md")" "mv-base-handoff"

mvh "$MVB" new mv-clash --title "Already here" --audience acme-api > /dev/null
mvh "$MVA" new mv-clash --title "Clash" --audience acme-api > /dev/null
mvh "$MVA" claim mv-clash "moving" > /dev/null
chk_contains "an id already on the target refuses" "$(mvh "$MVA" move mv-clash --to "$MVB")" "--id"
chk_contains "--id gives it a new id on the target" \
  "$(mvh "$MVA" move mv-clash --to "$MVB" --id mv-clash-2)" "mv-clash-2-handoff"
chk "under that id" "yes" "$([ -f "$MVB/mv-clash-2-handoff.md" ] && echo yes || echo no)"

printf '\nmove — a child board narrows a trust boundary (ADR 0018)\n'
# A child declares its parent in its own committed config. Work moves INTO it freely and OUT of it
# only by naming the target — even under one owner, since leaving a narrower board widens who
# reads the work. A child under ANOTHER owner counts only when the parent accepts it too, and a
# restricted doc still never crosses owners, accepted or not.
set_board_key() { # board key json-value -> set it in the board's committed handoff.json
  python3 - "$1/handoff.json" "$2" "$3" << 'PY'
import json, sys
p, k, v = sys.argv[1], sys.argv[2], sys.argv[3]
d = json.load(open(p))
d[k] = json.loads(v)
json.dump(d, open(p, "w"), indent=2)
PY
  git -C "$1" commit -qam "board config: $2"
  git -C "$1" push -q
}
CBP="$(mkremote "git@github.com:acme/team-board.git")"     # the parent
CBC="$(mkremote "git@github.com:acme/dev-a-board.git")"    # a child under the same owner
CBS="$(mkremote "git@github.com:acme/sibling-board.git")"  # another board of that owner
CBX="$(mkremote "git@github.com:dev-a/handoff-board.git")" # a child under another owner
set_board_key "$CBC" parent '"github.com/acme/team-board"'
set_board_key "$CBX" parent '"github.com/acme/team-board"'

mvh "$CBP" new cb-in --title "Into a child" --audience acme-api > /dev/null
mvh "$CBP" claim cb-in "moving" > /dev/null
chk_contains "moving into a same-owner child proceeds" "$(mvh "$CBP" move cb-in --to "$CBC")" "Moved cb-in-handoff"

mvh "$CBC" new cb-out --title "Out of a child" --audience acme-api > /dev/null
mvh "$CBC" claim cb-out "moving" > /dev/null
CB_OUT="$(mvh "$CBC" move cb-out --to "$CBP")"
chk_contains "moving out of a child refuses, even to its parent under the same owner" "$CB_OUT" "child board"
chk "and moves nothing" "no" "$([ -f "$CBP/cb-out-handoff.md" ] && echo yes || echo no)"
chk_contains "naming the target proceeds" \
  "$(mvh "$CBC" move cb-out --to "$CBP" --to-remote github.com/acme)" "Moved cb-out-handoff"

mvh "$CBC" new cb-side --title "Sideways" --audience acme-api > /dev/null
mvh "$CBC" claim cb-side "moving" > /dev/null
chk_contains "moving out of a child to any other board refuses too" \
  "$(mvh "$CBC" move cb-side --to "$CBS")" "child board"

mvh "$CBC" new cb-secret --title "Restricted in a child" --audience acme-api --sensitivity restricted > /dev/null
mvh "$CBC" claim cb-secret "moving" > /dev/null
chk_contains "a restricted doc leaves a same-owner child when named — it never leaves the owner" \
  "$(mvh "$CBC" move cb-secret --to "$CBP" --to-remote github.com/acme)" "Moved cb-secret-handoff"

CBL="$(mkshared)"
git -C "$CBL" remote remove origin
mvh "$CBC" new cb-local --title "To a local board" --audience acme-api > /dev/null
mvh "$CBC" claim cb-local "moving" > /dev/null
chk_contains "moving out of a child onto a board with no remote proceeds — it widens nothing" \
  "$(mvh "$CBC" move cb-local --to "$CBL")" "Moved cb-local-handoff"

mvh "$CBP" new cb-x --title "To a cross-owner child" --audience acme-api > /dev/null
mvh "$CBP" claim cb-x "moving" > /dev/null
chk_contains "a cross-owner child the parent has not accepted is a separate boundary" \
  "$(mvh "$CBP" move cb-x --to "$CBX")" "refusing to move cb-x-handoff across a trust boundary"
set_board_key "$CBP" acceptChildren '["github.com/dev-a/handoff-board"]'
chk_contains "once the parent accepts it, moving into it proceeds unnamed" \
  "$(mvh "$CBP" move cb-x --to "$CBX")" "Moved cb-x-handoff"

mvh "$CBP" new cb-xs --title "Restricted to a cross-owner child" --audience acme-api --sensitivity restricted > /dev/null
mvh "$CBP" claim cb-xs "moving" > /dev/null
chk_contains "a restricted doc never enters a cross-owner child, accepted and named or not" \
  "$(mvh "$CBP" move cb-xs --to "$CBX" --to-remote github.com/dev-a)" "restricted"
chk "and stays put" "yes" "$([ -f "$CBP/cb-xs-handoff.md" ] && echo yes || echo no)"

CBY="$(mkremote "git@github.com:dev-b/handoff-board.git")" # accepted by the parent, but never declared it
set_board_key "$CBP" acceptChildren '["github.com/dev-a/handoff-board", "github.com/dev-b/handoff-board"]'
mvh "$CBP" new cb-y --title "To a board that never declared its parent" --audience acme-api > /dev/null
mvh "$CBP" claim cb-y "moving" > /dev/null
chk_contains "an acceptance the child never declared links nothing" \
  "$(mvh "$CBP" move cb-y --to "$CBY")" "refusing to move cb-y-handoff across a trust boundary"

mvh "$CBX" new cb-back --title "Back out of a cross-owner child" --audience acme-api > /dev/null
mvh "$CBX" claim cb-back "moving" > /dev/null
chk_contains "moving out of a cross-owner child refuses unnamed" "$(mvh "$CBX" move cb-back --to "$CBP")" "child board"
chk_contains "and proceeds when the target is named" \
  "$(mvh "$CBX" move cb-back --to "$CBP" --to-remote github.com/acme)" "Moved cb-back-handoff"

# The host account never defines or merges a boundary (ADR 0018) — `move`'s trust check must not
# even ask about it. Proof by construction: HANDOFF_HOST_ACCOUNT is set here with NO tracker
# adapter reachable from this board (mkremote/mkshared never copy tracker-github.sh), so if move
# called host_account_guard by mistake it would refuse ("could not confirm which account is
# active") -- it does not, and the move proceeds exactly as the unnamed same-owner case above.
mvh "$CBP" new cb-acct --title "Move ignores the host account" --audience acme-api > /dev/null
mvh "$CBP" claim cb-acct "moving" > /dev/null
CB_ACCT_OUT="$(cd "$CBP" && HANDOFF_SESSION_ID="$MV_ME" HANDOFF_HOST_ACCOUNT=dev-a ./handoff move cb-acct --to "$CBC" 2>&1)"
chk_contains "move proceeds regardless of a recorded host account" "$CB_ACCT_OUT" "Moved cb-acct-handoff"
chk "and never says it could not confirm an account" "0" "$(printf '%s' "$CB_ACCT_OUT" | grep -c 'could not confirm')"

printf '\nx\n' >> "$MVA/mv-base-handoff.md"
mvh "$MVA" claim mv-base "moving" > /dev/null
printf 'key %s\n' "$AWSKEY" >> "$MVA/mv-base-handoff.md"
chk_contains "a doc holding a credential is refused" \
  "$(mvh "$MVA" move mv-base --to "$MVB")" "looks like it contains a credential"

MVN="$(mkboard_nogit)"
mvh "$MVA" new mv-local --title "Local" --audience acme-api > /dev/null
mvh "$MVA" claim mv-local "moving" > /dev/null
chk_contains "a target with no remote proceeds — it keeps material on one machine" \
  "$(mvh "$MVA" move mv-local --to "$MVN/.agents/handoff")" "Moved mv-local-handoff"

printf '\nhandoff.local.json outranks the board a dispatcher or a vendored CLI implies (review fix)\n'
# The board's own dispatcher sets HANDOFF_BOARD_PATH to its directory, which is rung 1, and a CLI
# sitting in a board answers from rung 2 — so a developer's handoff.local.json was never read on
# the path every hook and every habit uses. Only an OPERATOR's explicit override may still beat it.
RF="$(mkboard)"
RF_MINE="$(cd "$(mktemp -d)" && pwd -P)"
mkdir -p "$RF_MINE/scripts"
cp "$SRC/config.sh" "$RF_MINE/scripts/config.sh"
printf '{ "board": "%s" }\n' "$RF_MINE" > "$RF/.agents/handoff.local.json"
RF_W="$(hb "$RF" which)"
chk_contains "a CLI inside the team board still resolves the developer's local board" "$RF_W" "$RF_MINE"
chk_contains "and says the local file decided it" "$RF_W" "handoff.local.json"

# The dispatcher shape: the root file is the shim, the CLI is vendored under scripts/.
RFD="$(mkboard)"
RFDB="$RFD/.agents/handoff"
cp "$SRC/dispatcher" "$RFDB/handoff"
cp "$SRC/handoff" "$RFDB/scripts/handoff-cli"
chmod +x "$RFDB/handoff"
printf '{ "board": "%s" }\n' "$RF_MINE" > "$RFD/.agents/handoff.local.json"
RFD_W="$(cd "$RFD" && env -u HANDOFF_BOARD_PATH -u HANDOFF_BOARD_SOURCE -u HANDOFF_BIN ./.agents/handoff/handoff which 2>&1)"
chk_contains "through the dispatcher, the local board wins too" "$RFD_W" "$RF_MINE"
chk_contains "naming the local file as the source" "$RFD_W" "handoff.local.json"
RFD_OP="$(cd "$RFD" && env -u HANDOFF_BOARD_SOURCE -u HANDOFF_BIN HANDOFF_BOARD_PATH="$RFDB" ./.agents/handoff/handoff which 2>&1)"
chk_contains "an operator's explicit HANDOFF_BOARD_PATH still beats the local file" "$RFD_OP" "$RFDB"
chk "and the local board is not what answered" "0" "$(printf '%s\n' "$RFD_OP" | grep -c "^board .*$RF_MINE")"
printf '{ "board": "%s/gone" }\n' "$RF_MINE" > "$RFD/.agents/handoff.local.json"
chk_contains "a local board that is absent is a hard error through the dispatcher as well" \
  "$(cd "$RFD" && env -u HANDOFF_BOARD_PATH -u HANDOFF_BOARD_SOURCE -u HANDOFF_BIN ./.agents/handoff/handoff which 2>&1)" "does not exist"

printf '\na text-less checkpoint scans what it publishes (review fix)\n'
CKB="$(mkshared)"
CK_ME="ck-self-$$"
HANDOFF_SESSION_ID="$CK_ME" "$CKB/handoff" new ck-work --title "Check" --audience acme-api > /dev/null 2>&1
HANDOFF_SESSION_ID="$CK_ME" "$CKB/handoff" claim ck-work "working" > /dev/null 2>&1
printf '\nPasted by hand: %s\n' "$AWSKEY" >> "$CKB/ck-work-handoff.md"
CK_OUT="$(HANDOFF_SESSION_ID="$CK_ME" "$CKB/handoff" checkpoint ck-work 2>&1)"
chk_contains "a hand edit carrying a credential is refused" "$CK_OUT" "looks like it contains a credential"
chk "and nothing is pushed" "no" \
  "$(git -C "$CKB" show "origin/$(git -C "$CKB" rev-parse --abbrev-ref HEAD):ck-work-handoff.md" 2> /dev/null | grep -q 'Pasted by hand' && echo yes || echo no)"
CK_OUT2="$(HANDOFF_SESSION_ID="$CK_ME" "$CKB/handoff" checkpoint ck-work "clean text" 2>&1)"
chk_contains "clean text does not launder a credential already in the doc" "$CK_OUT2" "looks like it contains a credential"

printf '\nan ownership refusal with no session id says why, not just no\n'
# `lease_is_mine` cannot answer yes for ANYONE when nothing exposes a session id, so the refusal
# fires on the very caller who claimed the lease one command earlier. Left bare, the message names
# `whoami_id`'s `$$` fallback as the holder -- the caller's OWN earlier process -- so it reads as a
# colleague's lease and sends the reader looking for somebody who does not exist. The refusal itself
# is deliberate and stays; being unable to tell why it fired is the defect.
#
# This is the one block that must take the session away explicitly: the suite pins HANDOFF_SESSION_ID
# at the top precisely so no other assertion depends on the ambient environment, and advisory mode is
# unreachable without undoing that here.
AVR="$(mkboard)"
avh() { (cd "$AVR" && env -u HANDOFF_SESSION_ID -u CLAUDE_SESSION_ID -u CLAUDE_CODE_SESSION_ID \
  -u ANTIGRAVITY_CONVERSATION_ID ./.agents/handoff/handoff "$@") 2>&1; }
avh new av-work --title "Advisory" > /dev/null
avh claim av-work "working" > /dev/null
AV_OUT="$(avh checkpoint av-work "progress")"
chk_contains "checkpoint still refuses, exactly as the ownership model says it must" \
  "$AV_OUT" "does not hold the lease"
chk_contains "but the refusal names the real reason instead of a PID that reads as a colleague" \
  "$AV_OUT" "No session id is exposed"
chk_contains "and it says which variable to set" "$AV_OUT" "HANDOFF_SESSION_ID"
# Scoped, not blanket. With a session id present the refusal IS a genuine foreign lease, and advice
# about setting a variable that is already set would be noise pointing at the wrong cause. Counted
# rather than `grep -q`: this assertion expects a NEGATIVE, and a pipeline that exits before its
# writer finishes returns non-zero under pipefail for a reason that has nothing to do with the text.
hb "$AVR" new av-held --title "Held" > /dev/null
hb "$AVR" claim av-held "mine" > /dev/null
chk "a foreign-lease refusal carries no advisory hint when a session id is set" "0" \
  "$( (cd "$AVR" && HANDOFF_SESSION_ID="av-other-$$" ./.agents/handoff/handoff checkpoint av-held "x" 2>&1) | grep -c 'No session id is exposed')"

printf '\na claim from an Antigravity shell records its conversationId\n'
# agy exports the conversation's id to the agent's shell as ANTIGRAVITY_CONVERSATION_ID (live probe,
# agy 1.5.25, 2026-12-09). The stop hook and the edit gate match a lease by the payload's
# conversationId, so a claim that recorded no session was invisible to both.
AGC="$(mkboard)"
hb "$AGC" new agc-work --title "Antigravity claim" > /dev/null
(cd "$AGC" && env -u HANDOFF_SESSION_ID -u CLAUDE_SESSION_ID -u CLAUDE_CODE_SESSION_ID \
  ANTIGRAVITY_CONVERSATION_ID=agc-conv-1 ./.agents/handoff/handoff claim agc-work "from agy" > /dev/null 2>&1)
chk "the lease records the Antigravity conversationId" "agc-conv-1" \
  "$(sed -n 's/^session=//p' "$AGC/.agents/handoff/.locks/agc-work-handoff/owner" 2> /dev/null)"
hb "$AGC" new agc-pin --title "Explicit session wins" > /dev/null
(cd "$AGC" && HANDOFF_SESSION_ID=agc-pinned ANTIGRAVITY_CONVERSATION_ID=agc-conv-2 \
  ./.agents/handoff/handoff claim agc-pin "pinned" > /dev/null 2>&1)
chk "HANDOFF_SESSION_ID still wins over the Antigravity id" "agc-pinned" \
  "$(sed -n 's/^session=//p' "$AGC/.agents/handoff/.locks/agc-pin-handoff/owner" 2> /dev/null)"
hb "$AGC" new agc-claude --title "Claude session wins" > /dev/null
(cd "$AGC" && env -u HANDOFF_SESSION_ID -u CLAUDE_SESSION_ID CLAUDE_CODE_SESSION_ID=agc-claude-sess \
  ANTIGRAVITY_CONVERSATION_ID=agc-conv-3 ./.agents/handoff/handoff claim agc-claude "claude" > /dev/null 2>&1)
chk "a Claude session id still wins over the Antigravity id" "agc-claude-sess" \
  "$(sed -n 's/^session=//p' "$AGC/.agents/handoff/.locks/agc-claude-handoff/owner" 2> /dev/null)"

printf '\nignore-rule appends never glue onto an unterminated last line (review fix)\n'
GL="$(mkboard)"
GLB="$GL/.agents/handoff"
cp "$LC/.agents/handoff/handoff.json" "$GLB/handoff.json"
printf '.locks/' > "$GLB/.gitignore"
GL_HOME_SAVE="$HOME"
export HOME="$(mktemp -d)"
mkdir -p "$HOME/.agents"
printf '{ "locations": { "%s": "%s" } }\n' "$LC_ROOT" "$LC_TARGET" > "$HOME/.agents/handoff.json"
hb "$GL" locations --move > /dev/null
chk "handoff_ignore_locations keeps .locks/ on its own line" "yes" \
  "$(grep -qx '.locks/' "$GLB/.gitignore" && grep -qx '.locations.json' "$GLB/.gitignore" && echo yes || echo no)"
export HOME="$GL_HOME_SAVE"
GL2="$(mkboard)"
GL2B="$GL2/.agents/handoff"
cp "$LC/.agents/handoff/handoff.json" "$GL2B/handoff.json"
printf '.locks/' > "$GL2B/.gitignore"
(cd "$GL2" && HANDOFF_NO_MAIN=1 . ./.agents/handoff/handoff && DIR="$GL2B" WORKSPACE_ROOT="$(dirname "$LC_TARGET")" board_repo_entry "acme-lib-$$" > /dev/null)
chk "the location scan keeps .locks/ on its own line too" "yes" \
  "$(grep -qx '.locks/' "$GL2B/.gitignore" && grep -qx '.locations.json' "$GL2B/.gitignore" && echo yes || echo no)"
GL3="$(mkboard)"
GL3B="$GL3/.agents/handoff"
cp "$LC/.agents/handoff/handoff.json" "$GL3B/handoff.json"
printf '.locks/\n' > "$GL3B/.gitignore"
(cd "$GL3" && HANDOFF_NO_MAIN=1 . ./.agents/handoff/handoff && DIR="$GL3B" WORKSPACE_ROOT="$(dirname "$LC_TARGET")" board_repo_entry "acme-lib-$$" > /dev/null)
chk "a terminated file gains no blank line" "$(printf '.locks/\n.locations.json')" "$(cat "$GL3B/.gitignore")"
GL4="$(mktemp -d)"
printf 'x\n' > "$GL4/f"
(. "$SRC/config.sh" && handoff_append_line "$GL4/f" y)
chk "handoff_append_line adds no blank line after a terminated file" "$(printf 'x\ny')" "$(cat "$GL4/f")"

printf '\nhandoff mirror projects open work one way into an issue tracker (ADR 0011)\n'
# Every tracker call goes through the fake adapter (harness/lib/fake-tracker.sh), whose JSON state
# file is both the "tracker" and the call log — nothing here touches the network.
MI="$(mkboard)"
MIB="$MI/.agents/handoff"
MI_STATE="$(mktemp -d)/tracker.json"
MI_SESS="mi-self-$$"
mih() { # board-repo subcommand... -> that board's CLI with the fake tracker wired in
  local r="$1"
  shift
  (cd "$r" && HANDOFF_SESSION_ID="$MI_SESS" HANDOFF_TRACKER_ADAPTER="$SRC/fake-tracker.sh" \
    FAKE_TRACKER_STATE="$MI_STATE" ./.agents/handoff/handoff "$@") 2>&1
}
fq() { # python-expression over `db` (the fake tracker state) -> printed value
  # eval() is deliberate and safe here: every expression is a literal written in this test file,
  # evaluated over a state file this test created. Nothing external reaches it.
  python3 -c 'import json,sys
try: db = json.load(open(sys.argv[1]))
except Exception: db = {"issues": [], "calls": []}
db.setdefault("issues", []); db.setdefault("calls", [])
def by(marker): return [i for i in db["issues"] if marker in i["body"]]
def calls(op): return len([c for c in db["calls"] if c[0] == op])
print(eval(sys.argv[2]))' "$MI_STATE" "$1"
}
mi_ext() { # external-json -> write it into the board config
  printf '{ "external": %s }\n' "$1" > "$MIB/handoff.json"
}

mi_ext '{ "kind": "sprints", "system": "github", "refPattern": "#[0-9]+", "repo": "acme/backlog" }'
chk_contains "mirror refuses a board whose tracker is a sprint tool" "$(mih "$MI" mirror)" "sprint"
mi_ext '{ "kind": "issues", "system": "github", "refPattern": "#[0-9]+" }'
chk_contains "mirror refuses an issue tracker with no external.repo" "$(mih "$MI" mirror)" "external.repo"
# `projection: full` because this block asserts on `## Context` and `## Verify` reaching the issue
# (the credential planted below lives in Context). The default is a summary since ADR 0017.
mi_ext '{ "kind": "issues", "system": "github", "refPattern": "#[0-9]+", "repo": "acme/backlog", "projection": "full" }'

mih "$MI" new m-open --title "Open work" --severity high > /dev/null
mih "$MI" new m-blocked --title "Blocked work" > /dev/null
mih "$MI" claim m-blocked "x" > /dev/null
mih "$MI" release m-blocked --status blocked --blocked-on "external: vendor" > /dev/null
mih "$MI" new m-secret --title "Restricted work" --sensitivity restricted > /dev/null
mih "$MI" new m-ref --standalone --title "Reference" > /dev/null
mih "$MI" new m-kid --title "Kid" > /dev/null
mih "$MI" new m-bundle --orchestrator --children m-open,m-kid --title "Bundle" > /dev/null
mih "$MI" new m-bundle-r --orchestrator --children m-secret --title "Bundle with a restricted child" > /dev/null
mih "$MI" new m-linked --title "Linked by hand" --ref "#77" > /dev/null
mih "$MI" new m-leak --title "Leaky" > /dev/null
# Inside Context, which the mirror sends. A credential in a part it never sends (Activity, say) is
# not a leak through this path, and refusing on it would only teach people to ignore the refusal.
MI_LT="$(mktemp)"
awk -v k="$AWSKEY" '{ print } /^## Context/ { print ""; print "Deploy key " k }' "$MIB/m-leak-handoff.md" > "$MI_LT" && cat "$MI_LT" > "$MIB/m-leak-handoff.md"
MI_SUM_BEFORE="$(cat "$MIB"/*-handoff.md | shasum)"

MI_DRY="$(mih "$MI" mirror --dry-run)"
chk_contains "--dry-run names what it would create" "$MI_DRY" "create m-open-handoff"
chk_contains "and what it skips as restricted" "$MI_DRY" "skip m-secret-handoff"
chk_contains "and a doc linked elsewhere" "$MI_DRY" "linked elsewhere"
chk "and calls no write operation" "0" "$(fq 'calls("create") + calls("update") + calls("close")')"

MI_OUT="$(mih "$MI" mirror)"
MI_RC="$(
  mih "$MI" mirror > /dev/null
  echo $?
)"
chk "open coordination docs and a clean bundle become issues" "4" "$(fq 'len(db["issues"])')"
chk "each issue carries the hidden marker" "1" "$(fq 'len(by("/m-open-handoff -->"))')"
chk "restricted docs never leave the board" "0" "$(fq 'len([i for i in db["issues"] if "Restricted work" in i["title"]])')"
chk "a bundle with a restricted child is skipped whole" "0" "$(fq 'len(by("m-bundle-r-handoff"))')"
chk "standalone docs are never mirrored" "0" "$(fq 'len(by("m-ref-handoff"))')"
chk "a doc linked elsewhere gets no second issue" "0" "$(fq 'len(by("m-linked-handoff"))')"
chk_contains "a credential in a doc refuses that doc and names it" "$MI_OUT" "m-leak-handoff"
chk "and nothing of it is sent" "0" "$(fq 'len(by("m-leak-handoff"))')"
chk "a refused doc makes the run exit non-zero" "1" "$([ "$MI_RC" != 0 ] && echo 1 || echo 0)"
chk "labels carry status and severity" "True" \
  "$(fq 'set(["handoff-mirror", "status:open", "severity:high"]) <= set(by("m-open-handoff -->")[0]["labels"])')"
chk "a blocked doc is labelled blocked" "True" "$(fq '"status:blocked" in by("m-blocked-handoff -->")[0]["labels"]')"
chk "the body says edits are overwritten" "True" "$(fq '"overwritten" in by("m-open-handoff -->")[0]["body"]')"
chk "template guidance comments are not sent" "False" "$(fq '"REWRITABLE" in by("m-open-handoff -->")[0]["body"]')"
chk "the bundle body lists its children as a checklist" "True" "$(fq '"- [ ] Open work" in by("m-bundle-handoff -->")[0]["body"]')"
chk "the mirror never writes to the board" "$MI_SUM_BEFORE" "$(cat "$MIB"/*-handoff.md | shasum)"

# Found live against GitHub: a label-filtered listing lags a create, so a second run right after the
# first could not see the new issue and opened a duplicate. The mirror lists WITHOUT a label filter
# and matches by marker alone, and a run heals any duplicates it finds.
chk "the mirror never asks the tracker to filter by label" "0" \
  "$(fq 'len([c for c in db["calls"] if c[0] == "list" and c[1].get("label")])')"
python3 - "$MI_STATE" << 'PY'
import json, sys
p = sys.argv[1]
db = json.load(open(p))
orig = [i for i in db["issues"] if "/m-kid-handoff -->" in i["body"]][0]
dup = dict(orig, number=max(i["number"] for i in db["issues"]) + 1, comments=[])
db["issues"].append(dup)
json.dump(db, open(p, "w"))
PY
mih "$MI" mirror > /dev/null
chk "a duplicate issue for one marker is closed" "1" \
  "$(fq 'len([i for i in by("m-kid-handoff -->") if i["state"] == "closed"])')"
chk "pointing at the one that is kept, the lowest-numbered" "True" \
  "$(fq '(lambda k: "duplicate of #%d" % min(i["number"] for i in k) in max(k, key=lambda i: i["number"])["comments"][-1]["body"])(by("m-kid-handoff -->"))')"
MI_CALLS="$(fq 'calls("create") + calls("update")')"
mih "$MI" mirror > /dev/null
chk "re-running with nothing changed creates and updates nothing" "$MI_CALLS" "$(fq 'calls("create") + calls("update")')"

# --- sub-issue links (ADR 0014) -------------------------------------------------------------------
# A bundle's parent/child relationship, projected into the tracker's own native form. The board
# speaks issue NUMBERS end to end; resolving a number to whatever id an API wants is the adapter's
# job. Links ride on `update` with no title/body, so an adapter that ignores the field keeps the
# checklist and nothing else changes.
mi_kids() { # -> the bundle issue's linked child numbers, sorted
  fq 'sorted(by("m-bundle-handoff -->")[0].get("children") or [])'
}
MI_OPEN_N="$(fq 'min(i["number"] for i in by("m-open-handoff -->"))')"
MI_KID_N="$(fq 'min(i["number"] for i in by("m-kid-handoff -->"))')"
chk "a bundle's mirrored children become sub-issue links" \
  "$(printf '%s' "$(python3 -c 'import sys; print(sorted([int(sys.argv[1]), int(sys.argv[2])]))' "$MI_OPEN_N" "$MI_KID_N")")" \
  "$(mi_kids)"
chk "the link update carries no title or body, so it cannot overwrite the issue text" "True" \
  "$(fq 'all("title" not in c[1] and "body" not in c[1] for c in db["calls"] if c[0] == "update" and "children" in c[1])')"
MI_LINKUPD="$(fq 'len([c for c in db["calls"] if c[0] == "update" and "children" in c[1]])')"
mih "$MI" mirror > /dev/null
chk "re-running with the links already right sends no further link update" "$MI_LINKUPD" \
  "$(fq 'len([c for c in db["calls"] if c[0] == "update" and "children" in c[1]])')"

# Decision 4 — managed links only. A child a person attached by hand carries no mirror marker, so
# the mirror must never remove it; a link to an issue the mirror itself made, but which is no longer
# a child, must go.
python3 - "$MI_STATE" << 'PY2'
import json, sys
p = sys.argv[1]
db = json.load(open(p))
n = max(i["number"] for i in db["issues"]) + 1
db["issues"].append({"repo": "acme/backlog", "number": n, "state": "open", "title": "filed by a person",
                     "body": "no marker here", "labels": [], "comments": [], "children": []})
bundle = [i for i in db["issues"] if "/m-bundle-handoff -->" in i["body"]][0]
stray = min(i["number"] for i in db["issues"] if "/m-blocked-handoff -->" in i["body"])
bundle["children"] = sorted(bundle["children"] + [n, stray])
json.dump(db, open(p, "w"))
PY2
mih "$MI" mirror > /dev/null
chk "a hand-attached sub-issue survives the run" "True" \
  "$(fq '(lambda h: h and max(h) in (by("m-bundle-handoff -->")[0].get("children") or []))([i["number"] for i in db["issues"] if "no marker here" in i["body"]])')"
chk "a stale link to an issue the mirror made is removed" "False" \
  "$(fq 'min(i["number"] for i in by("m-blocked-handoff -->")) in (by("m-bundle-handoff -->")[0].get("children") or [])')"

# An adapter with no link support reports no "children" and is simply left alone — no probe, no new
# verb, and the checklist is still there (Decision 3).
mi_alt() { # state-file env-assignment... -> a fresh mirror run against its own tracker state
  local st="$1"
  shift
  env "$@" sh -c 'cd "$1" && HANDOFF_SESSION_ID="$2" HANDOFF_TRACKER_ADAPTER="$3" \
    FAKE_TRACKER_STATE="$4" ./.agents/handoff/handoff mirror 2>&1' _ "$MI" "$MI_SESS" "$SRC/fake-tracker.sh" "$st"
}
mi_altq() { # state-file python-expression -> the value, over that run's state
  python3 -c 'import json,sys
try: db = json.load(open(sys.argv[1]))
except Exception: db = {"issues": [], "calls": []}
db.setdefault("issues", []); db.setdefault("calls", [])
def by(marker): return [i for i in db["issues"] if marker in i["body"]]
print(eval(sys.argv[2]))' "$1" "$2"
}
# A bundle created in a run has no list entry to diff against, so it is linked once regardless. On
# every run after that the missing "children" is the signal, and the adapter is left alone.
MI_NL="$(mktemp -d)/nl.json"
mi_alt "$MI_NL" FAKE_TRACKER_NO_LINKS=1 > /dev/null
mi_alt "$MI_NL" FAKE_TRACKER_NO_LINKS=1 > /dev/null
mi_alt "$MI_NL" FAKE_TRACKER_NO_LINKS=1 > /dev/null
chk "an adapter reporting no children is asked once for a new bundle, then never again" "1" \
  "$(mi_altq "$MI_NL" 'len([c for c in db["calls"] if c[0] == "update" and c[1].get("children")])')"
chk_contains "and the checklist is still in the bundle body" \
  "$(mi_altq "$MI_NL" 'by("m-bundle-handoff -->")[0]["body"]')" "- ["

# Decision 8 — past the tracker's per-parent cap the extras stay in the checklist and the run says
# so, exiting zero. A visibility feature that fails a run is worse than the checklist it replaced.
# This board holds m-leak, so every run here exits non-zero on the refused credential. The cap must
# add no failure of its OWN, so it is compared against a control run rather than against zero.
MI_CTL="$(mktemp -d)/ctl.json"
mi_alt "$MI_CTL" HANDOFF_SELFTEST=1 > /dev/null
MI_CTL_RC=$?
MI_CAP="$(mktemp -d)/cap.json"
MI_CAP_OUT="$(mi_alt "$MI_CAP" FAKE_TRACKER_LINK_CAP=1)"
MI_CAP_RC=$?
chk_contains "overflow past the per-parent cap warns" "$MI_CAP_OUT" "cap"
chk "and the cap adds no failure of its own" "$MI_CTL_RC" "$MI_CAP_RC"
chk "and links only as many children as the cap allows" "1" \
  "$(mi_altq "$MI_CAP" 'len(by("m-bundle-handoff -->")[0].get("children") or [])')"
chk_contains "while the overflowing child is still named in the checklist" \
  "$(mi_altq "$MI_CAP" 'by("m-bundle-handoff -->")[0]["body"]')" "- ["

# The CLI owns which label prefixes the mirror manages and tells the adapter on every update, so an
# adapter never hardcodes them and a label a person added in the tracker survives the run.
python3 - "$MI_STATE" << 'PY'
import json, sys
p = sys.argv[1]
db = json.load(open(p))
i = min((i for i in db["issues"] if "/m-kid-handoff -->" in i["body"]), key=lambda i: i["number"])
i["title"] = "edited in the tracker"
i["labels"].append("keep-me")
json.dump(db, open(p, "w"))
PY
mih "$MI" mirror > /dev/null
chk "an update names the managed label prefixes" "True" \
  "$(fq '"status:" in [c for c in db["calls"] if c[0] == "update"][-1][1].get("managed", [])')"
chk "a label a person added in the tracker survives the update" "True" \
  "$(fq '"keep-me" in min(by("m-kid-handoff -->"), key=lambda i: i["number"])["labels"]')"

mih "$MI" claim m-open "finishing" > /dev/null
mih "$MI" release m-open --status done --verified-by "ran the selftest" > /dev/null
mih "$MI" mirror > /dev/null
chk "a doc closed as done closes its issue" "closed" "$(fq 'by("m-open-handoff -->")[0]["state"]')"
chk "with a comment saying why" "True" "$(fq '"done" in by("m-open-handoff -->")[0]["comments"][-1]["body"]')"
chk "the bundle's checklist ticks the closed child" "True" "$(fq '"- [x] Open work" in by("m-bundle-handoff -->")[0]["body"]')"
# Decision 7 — a child closed as done keeps its link while the bundle is still mirrored, resolved
# out of the archive exactly as its checklist row is. Unlinking on close would make the parent's
# progress read as though the work had vanished rather than finished.
chk "a child closed as done keeps its sub-issue link" "True" \
  "$(fq 'min(i["number"] for i in by("m-open-handoff -->")) in (by("m-bundle-handoff -->")[0].get("children") or [])')"

# Decision 6 — a child DELEGATED as an issue is skipped by the mirror ("linked elsewhere"), so it
# never carries a marker and no marker lookup can find it. Its number lives on its own doc as
# external_ref, which is the second lookup key: without it a bundle would silently drop the very
# children someone had handed out. m-linked carries --ref "#77".
mih "$MI" children add m-bundle m-linked > /dev/null
mih "$MI" mirror > /dev/null
chk "a delegated child is linked through its external_ref, not a marker" "True" \
  "$(fq '77 in (by("m-bundle-handoff -->")[0].get("children") or [])')"
chk "and it is still never given a second issue of its own" "0" \
  "$(fq 'len(by("m-linked-handoff -->"))')"
mih "$MI" children rm m-bundle m-linked > /dev/null
mih "$MI" mirror > /dev/null
chk "removing it from the roster unlinks it, since the board opened that issue" "False" \
  "$(fq '77 in (by("m-bundle-handoff -->")[0].get("children") or [])')"

MI_T="$(mktemp)"
awk '{ sub(/^sensitivity: normal$/, "sensitivity: restricted"); print }' "$MIB/m-blocked-handoff.md" > "$MI_T" && cat "$MI_T" > "$MIB/m-blocked-handoff.md"
mih "$MI" mirror > /dev/null
chk "a doc that becomes restricted has its issue closed" "closed" "$(fq 'by("m-blocked-handoff -->")[0]["state"]')"
chk "with a reason that gives nothing away" "True" \
  "$(fq '"no longer shared" in by("m-blocked-handoff -->")[0]["comments"][-1]["body"] and "Blocked work" not in by("m-blocked-handoff -->")[0]["comments"][-1]["body"]')"

# --- tracker drift (ADR 0014, Decision 9) ---------------------------------------------------------
# A close made in the TRACKER never becomes `done` here: status changes on the board, with evidence
# (ADR 0011). The mirror reports the divergence, reopens nothing, sends the issue nothing, and still
# exits zero — a visibility feature that failed the run would be worse than the drift it found.
MI_DRIFT="$MIB/TRACKER-DRIFT.md"
chk "no drift means no report file at all" "0" "$([ -f "$MI_DRIFT" ] && echo 1 || echo 0)"
mi_close_issue() { # marker -> close that issue in the tracker, behind the mirror's back
  python3 - "$MI_STATE" "$1" << 'PYD'
import json, sys
p, marker = sys.argv[1], sys.argv[2]
db = json.load(open(p))
for i in db["issues"]:
    if marker in i["body"]:
        i["state"] = "closed"
json.dump(db, open(p, "w"))
PYD
}
mi_open_issue() { # marker -> reopen it, the way a person would after a mistaken close
  python3 - "$MI_STATE" "$1" << 'PYD'
import json, sys
p, marker = sys.argv[1], sys.argv[2]
db = json.load(open(p))
for i in db["issues"]:
    if marker in i["body"]:
        i["state"] = "open"
json.dump(db, open(p, "w"))
PYD
}
MI_RC_BEFORE="$(
  mih "$MI" mirror > /dev/null
  echo $?
)"
mi_close_issue "/m-kid-handoff -->"
MI_UPD_BEFORE="$(fq 'calls("update")')"
MI_DRIFT_OUT="$(mih "$MI" mirror)"
MI_DRIFT_RC="$(
  mih "$MI" mirror > /dev/null
  echo $?
)"
chk_contains "a closed issue whose handoff is still open is reported as drift" "$MI_DRIFT_OUT" "drift m-kid-handoff"
chk_contains "naming which side says what" "$MI_DRIFT_OUT" "closed on the tracker, open on the board"
chk "the issue is never reopened" "closed" "$(fq 'by("m-kid-handoff -->")[0]["state"]')"
chk "and nothing at all is sent to it" "$MI_UPD_BEFORE" "$(fq 'calls("update")')"
chk "drift alone does not change the run's outcome" "$MI_RC_BEFORE" "$MI_DRIFT_RC"
chk "a report file appears" "1" "$([ -f "$MI_DRIFT" ] && echo 1 || echo 0)"
chk_contains "naming the handoff, its issue, and both sides" "$(cat "$MI_DRIFT")" "| m-kid-handoff | #"
chk_contains "and saying status changes on the board, with evidence" "$(cat "$MI_DRIFT")" "never reconciled"
# No timestamp, deliberately: the mirror is built to run unattended, and a report whose bytes moved
# on every run would make a scheduled job commit noise for a divergence that had not changed.
MI_DRIFT_SUM="$(shasum < "$MI_DRIFT")"
mih "$MI" mirror > /dev/null
chk "an unchanged divergence rewrites the report byte for byte identically" "$MI_DRIFT_SUM" "$(shasum < "$MI_DRIFT")"
chk_contains "handoff list marks the drifting row" "$(mih "$MI" list)" "tracker #"
chk_contains "and says the tracker calls it closed" "$(mih "$MI" list)" "tracker #$(fq 'by("m-kid-handoff -->")[0]["number"]') closed"
# The report is read, not computed: `list` stays offline and makes no tracker call of its own.
MI_LIST_CALLS="$(fq 'len(db["calls"])')"
mih "$MI" list > /dev/null
chk "reading it costs no tracker call" "$MI_LIST_CALLS" "$(fq 'len(db["calls"])')"
chk_contains "list --tracker checks live instead, and says so" "$(mih "$MI" list --tracker)" "Checked the tracker live"
chk "which does call the tracker" "True" "$(fq "len(db['calls']) > $MI_LIST_CALLS")"
# A dry run reports the divergence and writes nothing, here as everywhere else.
rm -f "$MI_DRIFT"
chk_contains "--dry-run reports drift too" "$(mih "$MI" mirror --dry-run)" "drift m-kid-handoff"
chk "but writes no report" "0" "$([ -f "$MI_DRIFT" ] && echo 1 || echo 0)"
mih "$MI" mirror > /dev/null
# The session banner is where an agent decides what to pick up, so drift has to reach it there too.
cp "$SRC/hooks.sh" "$MIB/scripts/hooks.sh"
MI_HOOK="$(cd "$MI" && printf '{}' | HANDOFF_SESSION_ID="$MI_SESS" bash "$MIB/scripts/hooks.sh" \
  --kind sessionstart --tool claude --project-dir "$MI" 2>&1)"
chk_contains "the session banner surfaces drift on the affected handoff" "$MI_HOOK" "tracker drift"
chk_contains "and says where status actually changes" "$MI_HOOK" "status changes on the board"
# A parent whose own issue is closed is sent nothing — and a link is something sent.
mi_close_issue "/m-bundle-handoff -->"
mih "$MI" children add m-bundle m-linked > /dev/null
MI_LINKS_BEFORE="$(fq 'len([c for c in db["calls"] if c[0] == "update" and "children" in c[1]])')"
mih "$MI" mirror > /dev/null
chk "a drifted bundle is sent no link update either" "$MI_LINKS_BEFORE" \
  "$(fq 'len([c for c in db["calls"] if c[0] == "update" and "children" in c[1]])')"
chk "and both drifting handoffs are in the report" "2" \
  "$(grep -c '^| m-' "$MI_DRIFT")"
mih "$MI" children rm m-bundle m-linked > /dev/null
# Drift CLEARS when the two sides agree again, and the report goes away with it: absence is the
# normal state, so nothing is left behind claiming a divergence that is over.
mi_open_issue "/m-kid-handoff -->"
mi_open_issue "/m-bundle-handoff -->"
MI_CLEARED="$(mih "$MI" mirror)"
chk "the report is removed once nothing diverges" "0" "$([ -f "$MI_DRIFT" ] && echo 1 || echo 0)"
chk_contains "and the run says so" "$MI_CLEARED" "nothing diverges from the tracker any more"
chk_contains "list stops marking the row" "$(mih "$MI" list)" "m-kid-handoff"
chk "with no drift marker left on it" "0" \
  "$(mih "$MI" list | grep -c 'tracker #' || true)"

printf '\nexport --to-issue delegates through the tracker, and the reply comes back for review (ADR 0011)\n'
DL="$(mkboard)"
DLB="$DL/.agents/handoff"
MI_STATE="$(mktemp -d)/tracker.json"
printf '{ "external": { "kind": "issues", "system": "github", "refPattern": "#[0-9]+", "repo": "acme/backlog" } }\n' > "$DLB/handoff.json"
mih "$DL" new d-work --title "Delegated work" > /dev/null
DL_OUT="$(mih "$DL" export d-work --to-issue)"
chk_contains "export --to-issue opens an issue" "$DL_OUT" "#1"
chk "the issue carries the rendered brief" "True" "$(fq '"brief:" in db["issues"][0]["body"] and "handoff-delegation" in db["issues"][0]["labels"]')"
chk "the doc records the issue as its external_ref" "#1" "$(sed -n 's/^external_ref: //p' "$DLB/d-work-handoff.md")"
chk "and who it went to" "issue #1" "$(sed -n 's/^delegated_to: //p' "$DLB/d-work-handoff.md")"
chk_contains "a doc already linked is not delegated twice" "$(mih "$DL" export d-work --to-issue)" "already linked"
mih "$DL" new d-secret --title "Secret" --sensitivity restricted > /dev/null
chk_contains "a restricted doc is never delegated" "$(mih "$DL" export d-secret --to-issue)" "restricted"

chk_contains "importing before anyone replied refuses" "$(mih "$DL" import --result --from-issue d-work)" "no result"
python3 - "$MI_STATE" << 'PY'
import json, sys
p = sys.argv[1]
db = json.load(open(p))
block = "<!-- handoff:result:begin -->\n\n### Summary\n\n%s\n\n### Commits and PR\n\nabc1234\n\n<!-- handoff:result:end -->"
db["issues"][0]["comments"] += [
    {"author": "dave", "body": "result_status: partial\n\n" + (block % "Half of it."), "created_at": "2026-01-01T00:00:00Z"},
    {"author": "someone", "body": "Looks good to me!", "created_at": "2026-01-02T00:00:00Z"},
    {"author": "carol", "body": "result_status: done\n\n" + (block % "All of it."), "created_at": "2026-01-03T00:00:00Z"},
]
json.dump(db, open(p, "w"))
PY
DL_IMP="$(mih "$DL" import --result --from-issue d-work)"
chk "the latest comment carrying a result is the one imported" "done" "$(sed -n 's/^result_claimed: //p' "$DLB/d-work-handoff.md")"
chk "the commenter is recorded as who reported it" "carol" "$(sed -n 's/^result_from: //p' "$DLB/d-work-handoff.md")"
chk "it lands as a claim awaiting review" "pending" "$(sed -n 's/^review: //p' "$DLB/d-work-handoff.md")"
chk "and never changes status" "open" "$(sed -n 's/^status: //p' "$DLB/d-work-handoff.md")"
chk_contains "the result text itself is spliced in" "$(cat "$DLB/d-work-handoff.md")" "All of it."

printf '\nexecuted_by says whether a human was in the loop, not who acted (ADR 0015)\n'
# The field existed to say how much independent review a closure needs, but its only value —
# `delegate` — answered a different question. A contractor's agent grinding through a migration
# unattended and an engineer watching a change land are both off the board and need opposite
# amounts of scrutiny, so "who acted" cannot decide it.
EX="$(mkboard)"
EXB="$EX/.agents/handoff"
exh() {
  local r="$1"
  shift
  (cd "$r" && HANDOFF_SESSION_ID="$MI_SESS" HANDOFF_TRACKER_ADAPTER="$SRC/fake-tracker.sh" \
    FAKE_TRACKER_STATE="$MI_STATE" ./.agents/handoff/handoff "$@") 2>&1
}
ex_kind() { sed -n 's/^executed_by: //p' "$EXB/$1-handoff.md"; }
exh "$EX" new a-work --title "Unattended migration" > /dev/null
exh "$EX" export a-work --to "Contractor" > /dev/null
# The default is the DECISION, not an implementation detail: assuming supervision that did not
# happen is the more expensive mistake, because under-reviewing unwatched work is how a wrong
# change closes while over-reviewing watched work costs a second look.
chk "agent-executed work with nothing stated lands as afk" "afk" "$(ex_kind a-work)"
chk "as a value on the doc, not an absent field" "1" "$(grep -c '^executed_by: ' "$EXB/a-work-handoff.md")"
exh "$EX" new b-work --title "Watched cert rotation" > /dev/null
exh "$EX" export b-work --to "Platform team" --executed-by hitl > /dev/null
chk "a human in the loop is recorded as hitl" "hitl" "$(ex_kind b-work)"
chk_contains "and a third kind is refused — the axis has exactly two ends" \
  "$(exh "$EX" export a-work --executed-by external)" "must be hitl"

# Set when work is handed OUT, so an import preserves it: a result arriving is not the moment
# anyone learns whether a person was watching.
fill_brief "$EXB/briefs/b-work-handoff.brief.md" done
exh "$EX" import --result "$EXB/briefs/b-work-handoff.brief.md" > /dev/null
chk "hitl survives the import rather than being overwritten" "hitl" "$(ex_kind b-work)"
chk "and the result still lands as a claim awaiting review" "pending" \
  "$(sed -n 's/^review: //p' "$EXB/b-work-handoff.md")"
# A doc with no kind at all — delegated before the re-cut, or by hand — is stamped afk on import,
# the reading that asks for more scrutiny rather than less.
exh "$EX" new c-legacy --title "No kind recorded" > /dev/null
exh "$EX" export c-legacy --to "Contractor" > /dev/null
python3 - "$EXB/c-legacy-handoff.md" << 'PYE'
import re, sys
# Read BEFORE opening for write: open(p, "w") truncates, and it is evaluated before the argument
# to .write(), so the one-liner form reads back an empty file and destroys the doc.
p = sys.argv[1]
text = open(p).read()
with open(p, "w") as fh:
    fh.write(re.sub(r"^executed_by: .*\n", "", text, flags=re.M))
PYE
fill_brief "$EXB/briefs/c-legacy-handoff.brief.md" done
exh "$EX" import --result "$EXB/briefs/c-legacy-handoff.brief.md" > /dev/null
chk "a doc with no kind is stamped afk on import" "afk" "$(ex_kind c-legacy)"

printf '\nclose-time advice differs by executor kind, and enforces neither\n'
# An infrastructure team acting on live systems answers with a change reference and an observation.
# There is no diff to re-run and `Where` names a cluster, not a file:line — so demanding a command
# there asks for evidence that cannot exist, and a rule people cannot satisfy honestly is satisfied
# dishonestly.
EX_H="$(exh "$EX" release b-work --status done --verified-by "CHG-4471 applied; watched the rollout drain cleanly at 14:05 UTC")"
chk_contains "hitl asks for the change reference and what was observed" "$EX_H" "change reference"
case "$EX_H" in
  *"names no command, file reference, or commit"*) chk "and never demands a command for watched work" "no" "yes" ;;
  *) chk "and never demands a command for watched work" "no" "no" ;;
esac
EX_A="$(exh "$EX" release a-work --status done --verified-by "I looked at it and it seemed fine")"
chk_contains "afk asks for something reproducible by someone who was not there" "$EX_A" "reproducible"
chk "but neither arm ENFORCES a pattern — both still closed" "2" \
  "$(ls "$EXB/archive" | grep -c '^[ab]-work-handoff.md$')"

printf '\nthe echoed-report refusal follows the second party, not the kind\n'
# Since the re-cut, `executed_by` answers a different question and both its values can describe
# off-board work — so it can no longer stand in for "a second party's words are in this doc".
# `result_from` can.
exh "$EX" new d-echo --title "Echoed" > /dev/null
exh "$EX" export d-echo --to "Contractor" > /dev/null
fill_brief "$EXB/briefs/d-echo-handoff.brief.md" done
exh "$EX" import --result "$EXB/briefs/d-echo-handoff.brief.md" > /dev/null
# "Ran npm test -- tenant; 14 passing." is what fill_brief puts in the executor's Result block,
# so handing it straight back is the executor reviewing itself.
chk_contains "afk work reported by someone else still refuses their own words as the review" \
  "$(exh "$EX" release d-echo --status done --verified-by "Ran npm test -- tenant; 14 passing.")" \
  "reviewing itself"
chk "and done still refuses to close with no evidence at all" "1" \
  "$(
    exh "$EX" release d-echo --status done > /dev/null 2>&1
    echo $?
  )"

printf '\nthe mirror projects the kind as a label (ADR 0015)\n'
mi_ext_for() { printf '{ "external": { "kind": "issues", "system": "github", "refPattern": "#[0-9]+", "repo": "acme/backlog" } }\n' > "$EXB/handoff.json"; }
mi_ext_for
exh "$EX" new m-watch --title "Watched" > /dev/null
exh "$EX" export m-watch --to "Ops" --executed-by hitl > /dev/null
exh "$EX" new m-none --title "Never handed out" > /dev/null
exh "$EX" mirror > /dev/null 2>&1
chk "a hitl doc carries mode:hitl" "True" "$(fq '"mode:hitl" in by("m-watch-handoff -->")[0]["labels"]')"
# Only when the doc states one: a doc never handed out has no kind, and inventing a label here
# would assert something nobody decided.
chk "a doc that was never handed out carries none" "False" \
  "$(fq 'any(l.startswith("mode:") for l in by("m-none-handoff -->")[0]["labels"])')"
# The document is the source of truth and the label is a projection, so it follows the document.
python3 - "$MI_STATE" << 'PYT'
import json, sys
db = json.load(open(sys.argv[1]))
for i in db["issues"]:
    if "m-watch-handoff -->" in i["body"]:
        i["labels"].append("needs-triage")  # a person's label, added by hand in the tracker
json.dump(db, open(sys.argv[1], "w"))
PYT
python3 - "$EXB/m-watch-handoff.md" << 'PYW'
import re, sys
p = sys.argv[1]
text = open(p).read()  # see the note above: never read inside an open(..., "w").write(...) call
with open(p, "w") as fh:
    fh.write(re.sub(r"^executed_by: hitl$", "executed_by: afk", text, flags=re.M))
PYW
exh "$EX" mirror > /dev/null 2>&1
chk "the label follows the document when the kind changes" "True" \
  "$(fq '"mode:afk" in by("m-watch-handoff -->")[0]["labels"]')"
chk "and the superseded one is reconciled away, not left beside it" "False" \
  "$(fq '"mode:hitl" in by("m-watch-handoff -->")[0]["labels"]')"
chk "a label a person added by hand still survives" "True" \
  "$(fq '"needs-triage" in by("m-watch-handoff -->")[0]["labels"]')"
# MANAGED is declared TWICE — mirror_plan compares against it, mirror_links tells the adapter what
# to reconcile. A prefix in one and not the other is compared but never reconciled, or the reverse,
# so the invariant is that the two lines are identical rather than merely both mentioning mode:.
chk "there are exactly two MANAGED declarations" "2" "$(grep -c '^MANAGED = ' "$SRC/handoff")"
chk "and they have not drifted apart" "1" "$(grep '^MANAGED = ' "$SRC/handoff" | sort -u | wc -l | tr -d ' ')"
chk "both carry mode:" "2" "$(grep -c '^MANAGED = .*mode:' "$SRC/handoff")"
# `executed_by` is an existing field gaining values, so ADR 0003's rule for a schema bump is not met.
chk "the doc carries the current schema, not one of its own" "$CUR_SCHEMA" "$(sed -n 's/^schema: //p' "$EXB/m-watch-handoff.md")"
chk "and no migration step ever writes executed_by — it needed no bump of its own" "0" \
  "$(awk '/^migrate_doc_[0-9]+_to_[0-9]+\(\)/,/^}/' "$SRC/handoff" | grep -c 'executed_by')"

printf '\nreviewer is a pointer to who reviews, projected as an assignee (ADR 0016)\n'
# `release --for-review` hands work back to NOBODY IN PARTICULAR: every reader sees the same
# AWAITING REVIEW, which is addressed to everyone and therefore to no one. `reviewer` names the
# person, and a tracker assignee is the only mechanism here that actually reaches one.
RV="$(mkboard)"
RVB="$RV/.agents/handoff"
RV_STATE="$(mktemp)"
printf '{}' > "$RV_STATE"
rvh() { (cd "$RV" && HANDOFF_SESSION_ID="rv-sess" HANDOFF_TRACKER_ADAPTER="$SRC/fake-tracker.sh" \
  FAKE_TRACKER_STATE="$RV_STATE" ./.agents/handoff/handoff "$@") 2>&1; }
rvq() { python3 -c 'import json,sys
try: db = json.load(open(sys.argv[1]))
except Exception: db = {"issues": [], "calls": []}
db.setdefault("issues", []); db.setdefault("calls", [])
def by(marker): return [i for i in db["issues"] if marker in i["body"]]
def calls(op): return len([c for c in db["calls"] if c[0] == op])
print(eval(sys.argv[2]))' "$RV_STATE" "$1"; }
rv_field() { sed -n "s/^$2: //p" "$RVB/$1-handoff.md" | head -1; }

# --- the field itself ---------------------------------------------------------
rvh new r-filed --title "Senior files it" --reviewer @alice > /dev/null
chk "new --reviewer records the handle" "alice" "$(rv_field r-filed reviewer)"
chk "a leading @ is stripped, so two docs naming one person compare equal" "0" \
  "$(grep -c '^reviewer: @' "$RVB/r-filed-handoff.md")"
chk "and the doc is stamped at the schema that added the field" "$CUR_SCHEMA" "$(rv_field r-filed schema)"
# Validated, never folded. Every other free-text value passes through fold_colons; doing that to an
# identifier produces an assignment to a user who does not exist, which fails silently out at the
# tracker rather than here.
chk_contains "a colon is refused rather than folded to an em dash" \
  "$(rvh new r-bad --title "B" --reviewer "a:b")" "not a usable handle"
chk "and no doc is created by the refused call" "0" \
  "$([ -f "$RVB/r-bad-handoff.md" ] && echo 1 || echo 0)"
chk_contains "whitespace is refused" "$(rvh new r-bad2 --title "B" --reviewer "two words")" "not a usable handle"
chk_contains "leading punctuation is named separately, since it is a plausible typo" \
  "$(rvh new r-bad3 --title "B" --reviewer "-alice")" "must start with a letter or digit"
chk_contains "an empty value is refused" "$(rvh new r-bad4 --title "B" --reviewer "")" "needs a tracker handle"
# Scoped exactly as --for-review is: a bundle holds no work of its own, a standalone doc has no
# lifecycle to review, so naming a reviewer on either asserts a duty against nothing.
chk_contains "a standalone doc takes no reviewer" \
  "$(rvh new r-std --standalone --title "S" --reviewer alice)" "has no work of its own to review"
chk_contains "nor does a bundle" \
  "$(rvh new r-bun --orchestrator --children x,y --title "B" --reviewer alice)" "has no work of its own to review"

# --- set at hand-back --------------------------------------------------------
rvh new r-back --title "Junior hands it back" > /dev/null
rvh claim r-back "doing it" > /dev/null
RV_OUT="$(rvh release r-back --for-review --reviewer bob)"
chk "release --for-review --reviewer records the handle" "bob" "$(rv_field r-back reviewer)"
chk "and still sets the review hold" "pending" "$(rv_field r-back review)"
chk_contains "the release says who it went to" "$RV_OUT" "awaiting review by bob"
chk_contains "and the activity log names them" "$(cat "$RVB/r-back-handoff.md")" "to bob"
# Refused rather than ignored: a plain release names nobody as next, so a mistyped hand-back would
# silently lose the handle it was trying to record.
rvh new r-plain --title "Plain" > /dev/null
rvh claim r-plain "x" > /dev/null
chk_contains "--reviewer without --for-review is refused" \
  "$(rvh release r-plain --status open --reviewer bob)" "needs --for-review"
chk "so no reviewer is written by it" "" "$(rv_field r-plain reviewer)"

# --- a pointer, never a gate (the decision this ADR pre-refuses undoing) -----
# Asserting an ABSENCE, which is the whole point: the field must not become an authorisation check.
# A board has no roles, and a session is not a person, so a rule keyed on either fires on honest
# work and misses the dishonest case. Read the release path itself, not just its behaviour.
# Guard first: if cmd_release is ever renamed, the awk range below goes EMPTY and `grep -c` returns
# 0 for the happy reason instead of the real one -- an absence test that cannot fail is worse than no
# test. Prove the range is really the release path before trusting what is missing from it.
chk "the release path is actually found (or the absence check below is vacuous)" "3" \
  "$(awk '/^cmd_release\(\)/,/^\}/' "$SRC/handoff" | grep -c 'finish_release')"
chk "no release path compares a closer against reviewer" "0" \
  "$(awk '/^cmd_release\(\)/,/^\}/' "$SRC/handoff" | grep -c 'meta .*reviewer')"
chk "and nothing anywhere refuses on it" "0" "$(grep -c 'die .*reviewer.*clos' "$SRC/handoff")"
# Behaviourally: somebody who is not the named reviewer closes it, and it simply closes.
rvh claim r-back "reviewing" > /dev/null
chk_contains "a closer who is not the named reviewer is not refused" \
  "$(rvh release r-back --status done --verified-by "re-ran the suite at handoff.selftest.sh:1; 3 passing")" \
  "done"

# --- projected as the tracker's assignee -------------------------------------
printf '{ "external": { "kind": "issues", "system": "github", "refPattern": "#[0-9]+", "repo": "acme/backlog" } }\n' > "$RVB/handoff.json"
rvh new r-mirror --title "Pointed work" --reviewer carol > /dev/null
rvh new r-nobody --title "Unpointed work" > /dev/null
rvh mirror > /dev/null 2>&1
chk "a doc naming a reviewer mirrors to an issue assigned to them" "['carol']" \
  "$(rvq 'by("r-mirror-handoff -->")[0]["assignees"]')"
chk "a doc naming none is unassigned, not assigned to a guess" "[]" \
  "$(rvq 'by("r-nobody-handoff -->")[0]["assignees"]')"

# Assigned on CREATE and never reconciled (ADR 0014's rule, extended). Reassigning in the tracker is
# a legitimate human act -- leave, rotation -- and a board that fought it would win every run.
python3 - "$RV_STATE" << 'PYRV'
import json, sys
db = json.load(open(sys.argv[1]))
for i in db["issues"]:
    if "r-mirror-handoff -->" in i["body"]:
        i["assignees"] = ["dave"]  # a human reassignment, made in the tracker
json.dump(db, open(sys.argv[1], "w"))
PYRV
rvh mirror > /dev/null 2>&1
chk "a reassignment made in the tracker survives the next run" "['dave']" \
  "$(rvq 'by("r-mirror-handoff -->")[0]["assignees"]')"
# It follows that assignees are absent from the sameness comparison: a reassignment is not drift and
# does not even mark the issue as needing an update. Assert the mechanism, not just the outcome.
chk "and no update request ever carries assignees" "0" \
  "$(rvq 'len([c for c in db["calls"] if c[0] == "update" and "assignees" in c[1]])')"
chk "the board is not corrected either — the tracker wins, by design" "carol" "$(rv_field r-mirror reviewer)"

# A handle the tracker will not accept costs the assignment, never the issue: the issue is the point
# and the assignment is a courtesy, so the step is separate and its failure is survived.
rvh new r-ghost --title "Names a non-collaborator" --reviewer ghost > /dev/null
RV_GHOST="$(
  cd "$RV" && HANDOFF_SESSION_ID="rv-sess" HANDOFF_TRACKER_ADAPTER="$SRC/fake-tracker.sh" \
    FAKE_TRACKER_STATE="$RV_STATE" FAKE_TRACKER_BAD_ASSIGNEE=ghost ./.agents/handoff/handoff mirror 2>&1
  echo "rc=$?"
)"
chk_contains "a rejected assignee is reported" "$RV_GHOST" "could not assign"
chk_contains "and the run still exits zero" "$RV_GHOST" "rc=0"
chk "the issue exists all the same" "1" "$(rvq 'len(by("r-ghost-handoff -->"))')"
chk "just unassigned" "[]" "$(rvq 'by("r-ghost-handoff -->")[0]["assignees"]')"

# ADR 0013: on a public repository the handle rides the EXISTING share gate and no second copy of it.
# A login is personal data, and a second gate could only diverge from the first.
RV_PUB="$(mktemp)"
printf '{}' > "$RV_PUB"
printf '{ "external": { "kind": "issues", "system": "github", "refPattern": "#[0-9]+", "repo": "acme/backlog", "allowPublic": true } }\n' > "$RVB/handoff.json"
rvh new r-open --title "Shared work" --reviewer erin --share public > /dev/null
rvh new r-quiet --title "Unshared work" --reviewer frank > /dev/null
# Public is scoped to the TRACKER's repo (acme/backlog) alone, via FAKE_TRACKER_PUBLIC_REPOS —
# not the board's own remote (acme/acme-api, RV's mkboard origin), which ADR 0018 checks
# separately and would otherwise refuse this run for an unrelated reason.
(cd "$RV" && HANDOFF_SESSION_ID="rv-sess" HANDOFF_TRACKER_ADAPTER="$SRC/fake-tracker.sh" \
  FAKE_TRACKER_STATE="$RV_PUB" FAKE_TRACKER_PUBLIC_REPOS=acme/backlog ./.agents/handoff/handoff mirror > /dev/null 2>&1)
chk "on a public repo a share: public doc still carries its assignee" "['erin']" \
  "$(python3 -c 'import json,sys
db = json.load(open(sys.argv[1]))
print([i["assignees"] for i in db["issues"] if "r-open-handoff -->" in i["body"]][0])' "$RV_PUB")"
chk "and an unshared doc reaches the tracker at all" "0" \
  "$(python3 -c 'import json,sys
db = json.load(open(sys.argv[1]))
print(len([i for i in db["issues"] if "r-quiet-handoff -->" in i["body"]]))' "$RV_PUB")"
chk "so no handle for it was ever sent" "0" \
  "$(python3 -c 'import json,sys
db = json.load(open(sys.argv[1]))
print(len([c for c in db["calls"] if "frank" in json.dumps(c[1])]))' "$RV_PUB")"

printf '\nmirror also checks the BOARD'"'"'s own remote, not only its trackers (ADR 0018)\n'
# Distinct from ADR 0013 above: that gate asks about the TRACKER's repository; this one asks about
# the board's own remote, and is checked FIRST, before any tracker pass sends anything. The tracker
# stays private throughout, so any refusal or warning here can only be about the board.
#
# Only a DEDICATED board has a remote of its own. An in-repo board's remote is the code
# repository's, whose audience that repository already chose — an open-source project's board is
# public by design (ADR 0013) — so it is never refused here. That case is asserted last.
mkdedicated() { # url -> a dedicated board whose origin is configured as <url>, pushing to a bare dir
  local b bare
  b="$(mkshared)"
  bare="$(dirname "$b")/origin.git"
  git -C "$b" remote set-url origin "$1"
  git -C "$b" config "url.$bare.insteadOf" "$1"
  printf '{ "external": { "kind": "issues", "system": "github", "refPattern": "#[0-9]+", "repo": "acme/backlog" } }\n' > "$b/handoff.json"
  printf '%s' "$b"
}
bvrun() { # board state extra-env... -- args -> the board CLI with the fake adapter
  local b="$1" st="$2"
  shift 2
  local envs=()
  while [ $# -gt 0 ] && [ "$1" != "--" ]; do
    envs+=("$1")
    shift
  done
  shift
  (cd "$b" && env ${envs[@]+"${envs[@]}"} HANDOFF_SESSION_ID="bv-sess" HANDOFF_TRACKER_ADAPTER="$SRC/fake-tracker.sh" \
    FAKE_TRACKER_STATE="$st" ./handoff "$@") 2>&1
}
bvcalls() { # state op [repo] -> how many times the fake tracker was asked for that op
  python3 -c 'import json,sys
try: db = json.load(open(sys.argv[1]))
except Exception: db = {}
print(len([c for c in db.get("calls", []) if c[0] == sys.argv[2] and (len(sys.argv) < 4 or c[1].get("repo") == sys.argv[3])]))' "$@"
}
bvissues() { # state doc-id -> issues carrying that doc's marker
  python3 -c 'import json,sys
try: db = json.load(open(sys.argv[1]))
except Exception: db = {}
print(len([i for i in db.get("issues", []) if "/" + sys.argv[2] + " -->" in i["body"]]))' "$1" "$2"
}

BV="$(mkdedicated "git@github.com:acme/team-board.git")"
BV_STATE="$(mktemp)"
printf '{}' > "$BV_STATE"
bvrun "$BV" "$BV_STATE" -- new bv-open --title "Open work" > /dev/null
BV_OUT1="$(bvrun "$BV" "$BV_STATE" FAKE_TRACKER_PUBLIC_REPOS=acme/team-board -- mirror)"
BV_RC1=$?
chk_contains "mirror refuses when a dedicated board's OWN remote is public" "$BV_OUT1" "acme/team-board"
chk_contains "and cites ADR 0018" "$BV_OUT1" "ADR 0018"
chk "and exits non-zero" "1" "$([ "$BV_RC1" != 0 ] && echo 1 || echo 0)"
chk "the tracker's create op is never called" "0" "$(bvcalls "$BV_STATE" create)"
chk "not even a list call reaches the tracker" "0" "$(bvcalls "$BV_STATE" list)"
chk "the tracker's own visibility is never asked either — the board refuses first" "0" \
  "$(bvcalls "$BV_STATE" visibility acme/backlog)"

BV_OUT3="$(bvrun "$BV" "$BV_STATE" -- mirror)"
chk "a private board remote (the default) prints no ADR 0018 warning" "0" "$(printf '%s' "$BV_OUT3" | grep -c 'ADR 0018')"
chk "and the doc reaches the tracker" "1" "$(bvissues "$BV_STATE" bv-open-handoff)"

# A board remote on any host but github.com can never be asked, so it reads "unknown" — the same
# outcome as a FAILED call: warn, never refuse.
BV2="$(mkdedicated "https://git.example.com/acme/other.git")"
BV2_STATE="$(mktemp)"
printf '{}' > "$BV2_STATE"
bvrun "$BV2" "$BV2_STATE" -- new bv2-open --title "Open work" > /dev/null
BV2_OUT="$(bvrun "$BV2" "$BV2_STATE" -- mirror)"
BV2_RC=$?
chk_contains "an unconfirmable board remote (non-github here) only warns" "$BV2_OUT" "git.example.com/acme/other"
chk_contains "and the warning cites ADR 0018" "$BV2_OUT" "ADR 0018"
chk "mirror still proceeds — exit 0" "0" "$BV2_RC"
chk "and the doc actually reaches the tracker" "1" "$(bvissues "$BV2_STATE" bv2-open-handoff)"

# `claim` never checks visibility (ADR 0018) — it stays a plain git operation, even on a dedicated
# board whose remote is public.
BV4="$(mkdedicated "git@github.com:acme/public-board.git")"
BV4_STATE="$(mktemp)"
printf '{}' > "$BV4_STATE"
bvrun "$BV4" "$BV4_STATE" -- new bv4-work --title "Claim me" > /dev/null
BV4_CLAIM="$(bvrun "$BV4" "$BV4_STATE" FAKE_TRACKER_PUBLIC_REPOS=acme/public-board -- claim bv4-work "working")"
chk_contains "claim succeeds on a dedicated board whose own remote is public" "$BV4_CLAIM" "Claimed bv4-work"
chk "claim never calls the adapter's visibility op" "0" "$(bvcalls "$BV4_STATE" visibility)"

# An IN-REPO board inside a public code repository: its remote is the repository's, not the
# board's, so the board gate stays out of it and ADR 0013's tracker gate is all that applies.
BV5="$(mkboard)"
BV5B="$BV5/.agents/handoff"
BV5_STATE="$(mktemp)"
printf '{}' > "$BV5_STATE"
printf '{ "external": { "kind": "issues", "system": "github", "refPattern": "#[0-9]+", "repo": "acme/backlog5" } }\n' > "$BV5B/handoff.json"
bv5h() { (cd "$BV5" && HANDOFF_SESSION_ID="bv5-sess" HANDOFF_TRACKER_ADAPTER="$SRC/fake-tracker.sh" \
  FAKE_TRACKER_STATE="$BV5_STATE" FAKE_TRACKER_PUBLIC_REPOS="acme/acme-api" ./.agents/handoff/handoff "$@") 2>&1; }
bv5h new bv5-open --title "Open work" > /dev/null
BV5_OUT="$(bv5h mirror)"
chk "an in-repo board in a public code repository is not refused by the board gate" "0" \
  "$(printf '%s' "$BV5_OUT" | grep -c 'ADR 0018')"
chk "and its doc reaches its (private) tracker" "1" "$(bvissues "$BV5_STATE" bv5-open-handoff)"

printf '\nmirror and export --to-issue also check the host account (ADR 0018) — never the board\n'
# Distinct from every block above: this is a per-DEVELOPER safety check, never a trust boundary.
# hostAccount in handoff.local.json (ADR 0010's per-developer file, read the same way `handle` is,
# ADR 0016) names which account must be active; the fake adapter's new `whoami` op answers with
# $FAKE_TRACKER_LOGIN. mkdedicated/bvrun/bvcalls/bvissues are reused from the board-visibility
# block above.

# Recorded via handoff.local.json IN THE BOARD REPO DIR (a dedicated board's repo root is the
# board itself), matching only up to case — GitHub logins are case-insensitive.
HA="$(mkdedicated "git@github.com:acme/ha-board.git")"
HA_STATE="$(mktemp)"
printf '{}' > "$HA_STATE"
mkdir -p "$HA/.agents"
printf '{ "hostAccount": "Dev-A" }\n' > "$HA/.agents/handoff.local.json"
bvrun "$HA" "$HA_STATE" -- new ha-open --title "Open work" > /dev/null
HA_OUT1="$(bvrun "$HA" "$HA_STATE" FAKE_TRACKER_LOGIN=dev-a -- mirror)"
chk "matching host account (handoff.local.json, case-only difference): mirror proceeds" "0" "$?"
chk "and the doc reaches the tracker" "1" "$(bvissues "$HA_STATE" ha-open-handoff)"

# Recorded via HANDOFF_HOST_ACCOUNT instead, matching exactly.
HA2="$(mkdedicated "git@github.com:acme/ha-board2.git")"
HA2_STATE="$(mktemp)"
printf '{}' > "$HA2_STATE"
bvrun "$HA2" "$HA2_STATE" -- new ha2-open --title "Open work" > /dev/null
bvrun "$HA2" "$HA2_STATE" HANDOFF_HOST_ACCOUNT=dev-a FAKE_TRACKER_LOGIN=dev-a -- mirror > /dev/null
chk "matching host account (env var): the doc reaches the tracker" "1" "$(bvissues "$HA2_STATE" ha2-open-handoff)"

# Mismatch: refused, non-zero, message names both, and nothing at all reaches the tracker.
HA3="$(mkdedicated "git@github.com:acme/ha-board3.git")"
HA3_STATE="$(mktemp)"
printf '{}' > "$HA3_STATE"
bvrun "$HA3" "$HA3_STATE" -- new ha3-open --title "Open work" > /dev/null
HA_OUT3="$(bvrun "$HA3" "$HA3_STATE" HANDOFF_HOST_ACCOUNT=dev-a FAKE_TRACKER_LOGIN=dev-b -- mirror)"
HA_RC3=$?
chk "mismatched host account: mirror refuses" "1" "$([ "$HA_RC3" != 0 ] && echo 1 || echo 0)"
chk_contains "names the recorded account" "$HA_OUT3" "dev-a"
chk_contains "and the active one" "$HA_OUT3" "dev-b"
chk_contains "cites ADR 0018" "$HA_OUT3" "ADR 0018"
chk "no create call reaches the tracker" "0" "$(bvcalls "$HA3_STATE" create)"
chk "not even a list call" "0" "$(bvcalls "$HA3_STATE" list)"

# whoami itself failing (an unconfirmable active account): refused too, same as a mismatch.
HA4="$(mkdedicated "git@github.com:acme/ha-board4.git")"
HA4_STATE="$(mktemp)"
printf '{}' > "$HA4_STATE"
bvrun "$HA4" "$HA4_STATE" -- new ha4-open --title "Open work" > /dev/null
HA_OUT4="$(bvrun "$HA4" "$HA4_STATE" HANDOFF_HOST_ACCOUNT=dev-a FAKE_TRACKER_FAIL=whoami -- mirror)"
HA_RC4=$?
chk "an unconfirmable active account: mirror refuses" "1" "$([ "$HA_RC4" != 0 ] && echo 1 || echo 0)"
chk_contains "and says it could not confirm" "$HA_OUT4" "could not confirm"
chk "no create call reaches the tracker" "0" "$(bvcalls "$HA4_STATE" create)"

# No hostAccount recorded at all: proceeds exactly as before this ADR, and asks the adapter nothing.
HA5="$(mkdedicated "git@github.com:acme/ha-board5.git")"
HA5_STATE="$(mktemp)"
printf '{}' > "$HA5_STATE"
bvrun "$HA5" "$HA5_STATE" -- new ha5-open --title "Open work" > /dev/null
HA_OUT5="$(bvrun "$HA5" "$HA5_STATE" -- mirror)"
chk "no hostAccount recorded: mirror proceeds" "0" "$?"
chk "and zero whoami calls — nothing was asked" "0" "$(bvcalls "$HA5_STATE" whoami)"

# export --to-issue takes the same guard, before any issue is created — single doc first.
HA6="$(mkdedicated "git@github.com:acme/ha-board6.git")"
HA6_STATE="$(mktemp)"
printf '{}' > "$HA6_STATE"
bvrun "$HA6" "$HA6_STATE" -- new ha6-work --title "Delegate me" > /dev/null
HA_OUT6="$(bvrun "$HA6" "$HA6_STATE" HANDOFF_HOST_ACCOUNT=dev-a FAKE_TRACKER_LOGIN=dev-b -- export ha6-work --to-issue)"
HA_RC6=$?
chk "export --to-issue mismatch: refused" "1" "$([ "$HA_RC6" != 0 ] && echo 1 || echo 0)"
chk_contains "cites ADR 0018 too" "$HA_OUT6" "ADR 0018"
chk "no create call reaches the tracker" "0" "$(bvcalls "$HA6_STATE" create)"

# ...and the bundle path — cheap to add given the same fixtures, so it is.
HA7="$(mkdedicated "git@github.com:acme/ha-board7.git")"
HA7_STATE="$(mktemp)"
printf '{}' > "$HA7_STATE"
bvrun "$HA7" "$HA7_STATE" -- new ha7-kid --title "Child work" > /dev/null
bvrun "$HA7" "$HA7_STATE" -- new ha7-parent --orchestrator --children ha7-kid --title "Bundle" > /dev/null
HA_OUT7="$(bvrun "$HA7" "$HA7_STATE" HANDOFF_HOST_ACCOUNT=dev-a FAKE_TRACKER_LOGIN=dev-b -- export ha7-parent --to-issue)"
HA_RC7=$?
chk "export --to-issue bundle mismatch: refused" "1" "$([ "$HA_RC7" != 0 ] && echo 1 || echo 0)"
chk "no create call reaches the tracker (parent or child)" "0" "$(bvcalls "$HA7_STATE" create)"

printf '\ncross-board waits have a recognised form (ADR 0018) — list resolves them read-only\n'
# `blocked_on: external — HOST/OWNER/REPO#ID` is the recognised form (several joined by "; "). When
# the developer's own `boards` map (handoff.local.json — the same per-developer file as
# hostAccount/handle above) names a clone of that board on this machine AND that clone's own git
# remote really normalizes to the key the reference names, `list` appends the resolved status to the
# entry. Everything else about blocked_on stays exactly as free text, untouched. mkdedicated/bvrun
# are reused from the board-visibility block above.

# A DEDICATED, grouped (subfolder-layout) board, built the same way mkdedicated builds a flat one —
# reused below for the "lives in a group section" case, so that case costs nothing extra to add.
mkdedicated_grouped() { # url -> a dedicated board, subfolder layout, groups alpha/beta
  local b bare
  b="$(mkshared_grouped)"
  bare="$(dirname "$b")/origin.git"
  git -C "$b" remote set-url origin "$1"
  git -C "$b" config "url.$bare.insteadOf" "$1"
  printf '%s' "$b"
}

XA="$(mkdedicated "git@github.com:acme/board-a.git")"
XA_STATE="$(mktemp)"
printf '{}' > "$XA_STATE"
XB="$(mkdedicated "git@github.com:acme/team-board.git")"
XB_STATE="$(mktemp)"
printf '{}' > "$XB_STATE"
bvrun "$XB" "$XB_STATE" -- new b-dep --title "B's own work" > /dev/null

mkdir -p "$XA/.agents"
printf '{ "boards": { "github.com/acme/team-board": "%s" } }\n' "$XB" > "$XA/.agents/handoff.local.json"

bvrun "$XA" "$XA_STATE" -- new a-blocked --title "Blocked on B" > /dev/null
bvrun "$XA" "$XA_STATE" -- claim a-blocked "starting" > /dev/null
bvrun "$XA" "$XA_STATE" -- release a-blocked --status blocked --blocked-on "external: github.com/acme/team-board#b-dep" > /dev/null
XA_LIST1="$(bvrun "$XA" "$XA_STATE" -- list)"
# The entry displays exactly as typed (no "-handoff" suffix here — only the lookup normalizes it),
# with the resolved status appended.
chk_contains "a mapped, matching board resolves the reference in list" "$XA_LIST1" "github.com/acme/team-board#b-dep → open"

# B closes its side — A's next list picks up the change. Still read-only: nothing above wrote to B.
bvrun "$XB" "$XB_STATE" -- claim b-dep "closing it out" > /dev/null
bvrun "$XB" "$XB_STATE" -- release b-dep --status done --verified-by "read the code" > /dev/null
XA_LIST2="$(bvrun "$XA" "$XA_STATE" -- list)"
chk_contains "closing the blocker on B is reflected on A's next list" "$XA_LIST2" "github.com/acme/team-board#b-dep → done"

# The reference's id resolves the same whether the "-handoff" suffix is spelled out or not.
bvrun "$XA" "$XA_STATE" -- new a-blocked2 --title "Blocked on B, suffix spelled out" > /dev/null
bvrun "$XA" "$XA_STATE" -- claim a-blocked2 "starting" > /dev/null
bvrun "$XA" "$XA_STATE" -- release a-blocked2 --status blocked --blocked-on "external: github.com/acme/team-board#b-dep-handoff" > /dev/null
XA_LIST3="$(bvrun "$XA" "$XA_STATE" -- list)"
chk_contains "the -handoff suffix spelled out resolves the same as its bare id" "$XA_LIST3" "github.com/acme/team-board#b-dep-handoff → done"

# B is mapped, but the mapped path's own remote does NOT match the key it is filed under — the
# mapping is not trusted, so the entry stays plain text.
XC="$(mkdedicated "git@github.com:acme/not-team-board.git")"
XD="$(mkdedicated "git@github.com:acme/board-d.git")"
XD_STATE="$(mktemp)"
printf '{}' > "$XD_STATE"
mkdir -p "$XD/.agents"
printf '{ "boards": { "github.com/acme/team-board": "%s" } }\n' "$XC" > "$XD/.agents/handoff.local.json"
bvrun "$XD" "$XD_STATE" -- new d-blocked --title "Blocked, wrong mapping" > /dev/null
bvrun "$XD" "$XD_STATE" -- claim d-blocked "starting" > /dev/null
bvrun "$XD" "$XD_STATE" -- release d-blocked --status blocked --blocked-on "external: github.com/acme/team-board#b-dep" > /dev/null
XD_LIST="$(bvrun "$XD" "$XD_STATE" -- list)"
chk_contains "a mismatched mapping still shows the plain reference" "$XD_LIST" "external — github.com/acme/team-board#b-dep"
chk "but never gets an arrow — the mapping is not trusted" "0" "$(printf '%s' "$XD_LIST" | grep -c 'team-board#b-dep →')"

# B is not mapped at all — plain text, exactly as before this feature.
XE="$(mkdedicated "git@github.com:acme/board-e.git")"
XE_STATE="$(mktemp)"
printf '{}' > "$XE_STATE"
bvrun "$XE" "$XE_STATE" -- new e-blocked --title "Blocked, unmapped" > /dev/null
bvrun "$XE" "$XE_STATE" -- claim e-blocked "starting" > /dev/null
bvrun "$XE" "$XE_STATE" -- release e-blocked --status blocked --blocked-on "external: github.com/acme/team-board#b-dep" > /dev/null
XE_LIST="$(bvrun "$XE" "$XE_STATE" -- list)"
chk_contains "an unmapped board's reference is left exactly as plain text" "$XE_LIST" "external — github.com/acme/team-board#b-dep"
chk "no arrow at all" "0" "$(printf '%s' "$XE_LIST" | grep -c '→')"
# Ordinary free-text blockers were never shown by `list`, and the cross-board form must not start
# showing them: only a row carrying a recognised reference gains the blocker column.
(cd "$XA" && ./handoff new xa-plain --title "Waits on a person" --audience acme-api > /dev/null 2>&1)
(cd "$XA" && HANDOFF_SESSION_ID=xa-plain ./handoff claim xa-plain "x" > /dev/null 2>&1 \
  && HANDOFF_SESSION_ID=xa-plain ./handoff release xa-plain --status blocked --blocked-on "external: the platform team — CHG-4471" > /dev/null 2>&1)
chk "a free-text blocker is still not shown by list" "0" \
  "$(cd "$XA" && ./handoff list 2>&1 | grep 'xa-plain-handoff' | grep -c '⛔')"

# The id is absent on the (correctly mapped) board.
bvrun "$XA" "$XA_STATE" -- new a-blocked3 --title "Blocked on a phantom id" > /dev/null
bvrun "$XA" "$XA_STATE" -- claim a-blocked3 "starting" > /dev/null
bvrun "$XA" "$XA_STATE" -- release a-blocked3 --status blocked --blocked-on "external: github.com/acme/team-board#no-such-id" > /dev/null
XA_LIST4="$(bvrun "$XA" "$XA_STATE" -- list)"
chk_contains "an id absent from the mapped board reads as such" "$XA_LIST4" "github.com/acme/team-board#no-such-id → not on that board"

# Two entries joined by "; " — each is resolved on its own.
bvrun "$XB" "$XB_STATE" -- new b-dep2 --title "B's second open item" > /dev/null
bvrun "$XA" "$XA_STATE" -- new a-blocked4 --title "Blocked on two things" > /dev/null
bvrun "$XA" "$XA_STATE" -- claim a-blocked4 "starting" > /dev/null
bvrun "$XA" "$XA_STATE" -- release a-blocked4 --status blocked \
  --blocked-on "external: github.com/acme/team-board#b-dep2; external: github.com/acme/team-board#no-such-id" > /dev/null
XA_LIST5="$(bvrun "$XA" "$XA_STATE" -- list)"
chk_contains "the first of two joined entries resolves" "$XA_LIST5" "team-board#b-dep2 → open"
chk_contains "and the second resolves independently" "$XA_LIST5" "team-board#no-such-id → not on that board"

# A grouped (subfolder) board — the doc lives in a group section, not at B's root.
XG="$(mkdedicated_grouped "git@github.com:acme/grouped-board.git")"
XF="$(mkdedicated "git@github.com:acme/board-f.git")"
XF_STATE="$(mktemp)"
printf '{}' > "$XF_STATE"
mkdir -p "$XF/.agents"
printf '{ "boards": { "github.com/acme/grouped-board": "%s" } }\n' "$XG" > "$XF/.agents/handoff.local.json"
bvrun "$XF" "$XF_STATE" -- new f-blocked --title "Blocked on a grouped board" > /dev/null
bvrun "$XF" "$XF_STATE" -- claim f-blocked "starting" > /dev/null
bvrun "$XF" "$XF_STATE" -- release f-blocked --status blocked --blocked-on "external: github.com/acme/grouped-board#a-work" > /dev/null
XF_LIST="$(bvrun "$XF" "$XF_STATE" -- list)"
chk_contains "a doc living in a mapped board's group section still resolves" "$XF_LIST" "grouped-board#a-work → open"

# --- no network, ever: A's list must never fetch/pull/ls-remote/clone, on itself or on B ----
REALGIT="$(command -v git)"
GITLOG="$(mktemp)"
GITSHIM="$(mktemp -d)"
cat > "$GITSHIM/git" << SHIM
#!/bin/sh
case " \$* " in
  *" fetch "*|*" pull "*|*" ls-remote "*|*" clone "*) echo "\$@" >> "$GITLOG" ;;
esac
exec "$REALGIT" "\$@"
SHIM
chmod +x "$GITSHIM/git"
XB_PORCELAIN_BEFORE="$(git -C "$XB" status --porcelain)"
(cd "$XA" && PATH="$GITSHIM:$PATH" HANDOFF_SESSION_ID="bv-sess" HANDOFF_TRACKER_ADAPTER="$SRC/fake-tracker.sh" \
  FAKE_TRACKER_STATE="$XA_STATE" ./handoff list > /dev/null 2>&1)
chk "list never invokes fetch/pull/ls-remote/clone, on A or on B" "" "$(cat "$GITLOG")"
chk "and B's own worktree is untouched by A's list" "$XB_PORCELAIN_BEFORE" "$(git -C "$XB" status --porcelain)"

# --- the banner says whether it is YOUR review ------------------------------
# Before this field every reader saw one marker, so "somebody should look" and "you should look"
# were the same sentence. The match is against `handle` in handoff.local.json -- per-machine,
# uncommitted, and authorising nothing.
cp "$SRC/hooks.sh" "$RVB/scripts/hooks.sh"
# A doc of its own, still awaiting review. `r-back` above was closed `done` and is therefore in the
# archive -- asserting the banner on it tested nothing and failed for the wrong reason.
rvh new r-watch --title "Waiting on a named reviewer" > /dev/null
rvh claim r-watch "did the work" > /dev/null
rvh release r-watch --for-review --reviewer bob > /dev/null
rvh new r-anon --title "Anonymous hand-back" > /dev/null
rvh claim r-anon "x" > /dev/null
rvh release r-anon --for-review > /dev/null
# The hook emits ONE line of JSON whose rows are \n escapes, so a per-row assertion has to split it
# first -- grepping the blob cannot tell a marked row from an unmarked one. Note also that the
# banner's em dashes arrive as \u2014, so assertions here stay on ASCII.
rv_rows() { # handle -> the banner, one row per line
  (cd "$RV" && printf '{}' | HANDOFF_HANDLE="$1" bash "$RVB/scripts/hooks.sh" \
    --kind sessionstart --tool claude --project-dir "$RV" 2>&1) | awk '{ gsub(/\\n/, "\n"); print }'
}
rv_row() { printf '%s\n' "$(rv_rows "$1")" | grep "$2"; }
chk_contains "with no handle set, a named reviewer is still named" "$(rv_row '' r-watch-handoff)" "AWAITING REVIEW by bob"
chk_contains "when the handle matches, the banner addresses the reader" "$(rv_row bob r-watch-handoff)" "AWAITING YOUR REVIEW (bob)"
chk_contains "a different handle gets the third-person form" "$(rv_row zoe r-watch-handoff)" "AWAITING REVIEW by bob"
# Scoped, not blanket: the handle belongs to the doc that names it and must not bleed onto a row that
# does not. An unpointed hand-back keeps the generic marker -- the pointer is optional, and its
# absence means nobody was named, not that nobody should look.
chk "an unpointed hand-back is still marked" "1" \
  "$(rv_row bob r-anon-handoff | grep -c 'AWAITING REVIEW')"
# Expected ZERO, so this is the assertion a false negative would have passed silently -- counted, not
# tested with `grep -q`, for exactly that reason.
chk "but names nobody" "0" \
  "$(rv_row bob r-anon-handoff | grep -c 'REVIEW by\|YOUR REVIEW')"
chk_contains "handoff list names the reviewer on the review marker" "$(rvh list)" "review → bob"

# --- the handle does not travel outward --------------------------------------
# ADR 0016's Consequences lean on this: a brief renders named sections rather than copying
# frontmatter, so the reviewer's login never reaches the outside executor the brief is handed to. A
# login is personal data, and an executor has no use for the name of whoever will review their work.
# The property was verified by hand when the ADR was written and then left unguarded -- one refactor
# of the brief's identity block away from silently shipping a third party's handle off-board, with
# nothing to report it.
rvh new r-priv --title "Names a reviewer" --reviewer octocat > /dev/null
rvh export r-priv --to "External Contractor" > /dev/null
RV_BRIEF="$RVB/briefs/r-priv-handoff.brief.md"
# Both guards run BEFORE the absence checks, for the reason given at the release-path absence test
# above: an absence asserted over a brief that was never written, or over a doc that never named
# anyone, passes for the happy reason and can never fail.
chk "the brief was written and is non-empty (or the absence checks below are vacuous)" "yes" \
  "$([ -s "$RV_BRIEF" ] && echo yes || echo no)"
chk "and the doc really does carry the handle the brief must not leak" "octocat" \
  "$(rv_field r-priv reviewer)"
chk "the brief carries no reviewer field" "0" "$(grep -c '^reviewer:' "$RV_BRIEF")"
chk "nor the handle anywhere in its text" "0" "$(grep -c 'octocat' "$RV_BRIEF")"

# --- migration 2 -> 3 --------------------------------------------------------
# A new field is ADR 0003's trigger. The stamp moves and nothing else does: a reviewer nobody
# appointed would be a false claim about who is accountable, projected outward as a real assignment.
RW="$(mkboard)"
RWB="$RW/.agents/handoff"
hb "$RW" new w-old --title "Filed before the field existed" > /dev/null
git -C "$RW" add -A && git -C "$RW" commit -qm "board" > /dev/null
RWT="$(mktemp)"
awk '{ sub(/^schema: [0-9]+$/, "schema: 2"); print }' "$RWB/w-old-handoff.md" > "$RWT" \
  && cat "$RWT" > "$RWB/w-old-handoff.md"
printf '{ "schema": 2 }\n' > "$RWB/handoff.json"
git -C "$RW" add -A && git -C "$RW" commit -qm "aged to 2" > /dev/null
RW_OUT="$(hb "$RW" migrate --yes)"
chk_contains "migrate names the 2 to 3 step" "$RW_OUT" "2 → 3"
chk "a schema-2 doc is lifted to the current schema" "$CUR_SCHEMA" "$(sed -n 's/^schema: //p' "$RWB/w-old-handoff.md" | head -1)"
chk "no reviewer is invented on the way" "0" "$(grep -c '^reviewer:' "$RWB/w-old-handoff.md")"
chk_contains "and the step is logged" "$(cat "$RWB/w-old-handoff.md")" "migrated to schema 3"
# The constant is declared TWICE — the CLI owns it, and hooks.sh restates it so the session banner
# can report schema drift with nothing but bash. Exactly the `MANAGED` situation, and it has already
# gone wrong once- schema 3 shipped with hooks.sh still at 2, so every session on a migrated board was
# told "this payload understands 2 — re-run setup-handoff", which was false and the fix pointless.
# Nothing in the CLI's own tests could catch that, because the CLI was right. Assert they agree.
chk "hooks.sh restates the CLI's schema version, and has not drifted from it" "$CUR_SCHEMA" \
  "$(sed -n 's/^SCHEMA_VERSION=//p' "$SRC/hooks.sh" | head -1)"
chk "and each declares it exactly once" "1 1" \
  "$(printf '%s %s' "$(grep -c '^SCHEMA_VERSION=' "$SRC/handoff")" "$(grep -c '^SCHEMA_VERSION=' "$SRC/hooks.sh")")"
chk "the board stamp moves too" "$CUR_SCHEMA" \
  "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("schema"))' "$RWB/handoff.json")"
# The other half of ADR 0003, which is what makes reading forward safe: a CLI that predates the
# field refuses to WRITE a doc carrying it, rather than dropping it silently.
RW_OLD="$(mktemp -d)"
sed 's/^SCHEMA_VERSION=[0-9]*$/SCHEMA_VERSION=2/' "$SRC/handoff" > "$RW_OLD/handoff"
chk_contains "a schema-2 CLI refuses to claim a schema-3 doc" \
  "$(cd "$RW" && HANDOFF_BOARD_PATH="$RWB" bash "$RW_OLD/handoff" claim w-old "old tool" 2>&1)" \
  "refusing to write"
chk_contains "and says how to fix it" \
  "$(cd "$RW" && HANDOFF_BOARD_PATH="$RWB" bash "$RW_OLD/handoff" claim w-old "old tool" 2>&1)" \
  "re-run setup-handoff"
# Reading forward never dies -- one warning, then it proceeds (ADR 0003).
chk_contains "but still reads it, with a warning" \
  "$(cd "$RW" && HANDOFF_BOARD_PATH="$RWB" bash "$RW_OLD/handoff" list 2>&1)" "w-old-handoff"

printf '\nexport <bundle> --to-issue — a parent issue with one issue per child (ADR 0015)\n'
# `export --to-issue` used to refuse a bundle outright, so handing a planned feature to a contractor
# meant exporting each child separately and losing the sequencing and the depends_on edges that made
# it a bundle. ADR 0014 had already taught the MIRROR to project a bundle as a parent issue with
# native sub-issues, so the tracker knew a shape the delegation path still refused to produce.
BD_STATE="$(mktemp -d)/tracker.json"
# Its OWN tracker state, not the mirror block's: BD is a different board, and one tracker is
# written by ONE board (ADR 0017) — a second board's mirror run into it is refused by design, which
# is exactly what this block would otherwise be asserting against.
bdh() { # board-repo subcommand... -> that board's CLI against BD's own tracker
  local r="$1"
  shift
  (cd "$r" && HANDOFF_SESSION_ID="$MI_SESS" HANDOFF_TRACKER_ADAPTER="$SRC/fake-tracker.sh" \
    FAKE_TRACKER_STATE="$BD_STATE" ./.agents/handoff/handoff "$@") 2>&1
}
bdfq() { # python-expression over BD's own tracker state
  python3 -c 'import json,sys
try: db = json.load(open(sys.argv[1]))
except Exception: db = {"issues": [], "calls": []}
db.setdefault("issues", []); db.setdefault("calls", [])
def by(marker): return [i for i in db["issues"] if marker in i["body"]]
def calls(op): return len([c for c in db["calls"] if c[0] == op])
print(eval(sys.argv[2]))' "$BD_STATE" "$1"
}
BD="$(mkboard)"
BDB="$BD/.agents/handoff"
printf '{ "external": { "kind": "issues", "system": "github", "refPattern": "#[0-9]+", "repo": "acme/backlog" } }\n' > "$BDB/handoff.json"
bdh "$BD" new b-one --title "First unit" > /dev/null
bdh "$BD" new b-two --title "Second unit" > /dev/null
bdh "$BD" new b-bundle --orchestrator --children b-one,b-two --title "The bundle" > /dev/null
BD_ISSUES_BEFORE="$(bdfq 'len(db["issues"])')"
BD_OUT="$(bdh "$BD" export b-bundle --to-issue)"
chk "one parent issue plus one per child" "$((BD_ISSUES_BEFORE + 3))" "$(bdfq 'len(db["issues"])')"
# Per child, not one issue holding every brief: a child is claimed, answered and reviewed on its
# own, and a single issue cannot carry N results.
chk "each child records its own external_ref" "2" \
  "$(cat "$BDB/b-one-handoff.md" "$BDB/b-two-handoff.md" | grep -c '^external_ref: #')"
chk "and which issue it went to" "2" \
  "$(cat "$BDB/b-one-handoff.md" "$BDB/b-two-handoff.md" | grep -c '^delegated_to: issue #')"
chk "the parent carries one too" "1" "$(grep -c '^external_ref: #' "$BDB/b-bundle-handoff.md")"
BD_PNUM="$(sed -n 's/^external_ref: #//p' "$BDB/b-bundle-handoff.md")"
BD_KNUM="$(sed -n 's/^external_ref: #//p' "$BDB/b-one-handoff.md")"
chk_contains "the run names the parent issue" "$BD_OUT" "#$BD_PNUM"
# Linking reuses ADR 0014's request fields rather than a second implementation that would drift.
chk "the children are linked under the parent" "2" \
  "$(bdfq "len([i for i in db['issues'] if i['number']==$BD_PNUM][0].get('children',[]))")"
chk "and the link call names the issues this board owns" "True" \
  "$(bdfq "any(c[0]=='update' and c[1].get('number')==$BD_PNUM and 'owned' in c[1] for c in db['calls'])")"
# The parent is an index, not a unit of work: it carries the cover and says so, and no result is
# ever reported against it.
chk "the parent issue carries the bundle cover" "True" \
  "$(bdfq "'## Units' in [i for i in db['issues'] if i['number']==$BD_PNUM][0]['body']")"
chk "and tells the reader nothing is reported there" "True" \
  "$(bdfq "'Nothing is reported against this issue' in [i for i in db['issues'] if i['number']==$BD_PNUM][0]['body']")"

# The return half is per child and unchanged — every refusal the ordinary import makes still applies.
python3 - "$BD_STATE" "$BD_KNUM" << 'PYB'
import json, sys
p, n = sys.argv[1], int(sys.argv[2])
db = json.load(open(p))
block = "<!-- handoff:result:begin -->\n\n### Summary\n\nDid the first unit.\n\n### Commits and PR\n\nabc1234\n\n<!-- handoff:result:end -->"
for i in db["issues"]:
    if i["number"] == n:
        i["comments"].append({"author": "dana", "body": "result_status: done\n\n" + block, "created_at": "2026-01-03T00:00:00Z"})
json.dump(db, open(p, "w"))
PYB
bdh "$BD" import --result --from-issue b-one > /dev/null
chk "the child that answered is awaiting review" "pending" "$(sed -n 's/^review: //p' "$BDB/b-one-handoff.md")"
chk "its sibling is untouched" "" "$(sed -n 's/^review: //p' "$BDB/b-two-handoff.md")"
chk "and an import still never writes status" "open" "$(sed -n 's/^status: //p' "$BDB/b-one-handoff.md")"

# One issue has one owner (ADR 0015). Every doc involved now carries an external_ref, and the mirror
# already skips those — so a delegated bundle is never projected twice.
BD_MIR="$(bdh "$BD" mirror --dry-run)"
chk_contains "a delegated bundle leaves the mirror" "$BD_MIR" "skip b-bundle-handoff — linked elsewhere"
chk_contains "and so does each delegated child" "$BD_MIR" "skip b-one-handoff — linked elsewhere"

# Opening N+1 issues can fail part-way and there is no transaction to undo — an issue that exists
# has been seen. So a re-run RESUMES: external_ref makes it idempotent, exactly as the hidden marker
# does for the mirror.
BD_RESUME_BEFORE="$(bdfq 'len(db["issues"])')"
bdh "$BD" export b-bundle --to-issue > /dev/null
chk "a re-run opens no second set of issues" "$BD_RESUME_BEFORE" "$(bdfq 'len(db["issues"])')"
# A resume re-renders every brief, and export_one re-stamps delegated_to with the bare recipient as
# it goes. Left alone that wipes the issue NUMBER, which is what import --result --from-issue
# matches on — so a resume would silently break the return path on every unit already out there.
chk "the parent keeps its issue number through a resume" "issue #$BD_PNUM" \
  "$(sed -n 's/^delegated_to: //p' "$BDB/b-bundle-handoff.md")"
chk "and so does an already-exported child" "issue #$BD_KNUM" \
  "$(sed -n 's/^delegated_to: //p' "$BDB/b-one-handoff.md")"
chk_contains "so the return path still resolves after a resume" \
  "$(bdh "$BD" import --result --from-issue b-one)" "Imported"

printf '\nwhat a bundle export refuses, it refuses whole\n'
BD_SENT="$(bdfq 'len(db["issues"])')"
# Each child gets its own default branch, so one --branch cannot apply to N of them. The file-based
# bundle export already refuses this; the issue path inherits the same answer.
bdh "$BD" new c-one --title "Kid" > /dev/null
bdh "$BD" new c-bundle --orchestrator --children c-one --title "Branchy" > /dev/null
chk_contains "--branch on a bundle export is refused" \
  "$(bdh "$BD" export c-bundle --to-issue --branch feature/x)" "--branch is not supported for a bundle export"
# A restricted CHILD refuses the whole bundle: sending the other briefs would hand an executor a
# cover naming a unit they were never given.
bdh "$BD" new d-open --title "Ordinary" > /dev/null
bdh "$BD" new d-secret --title "Sensitive" --sensitivity restricted > /dev/null
bdh "$BD" new d-bundle --orchestrator --children d-open,d-secret --title "Mixed" > /dev/null
chk_contains "a restricted child refuses the bundle" "$(bdh "$BD" export d-bundle --to-issue)" "restricted"
chk "its innocent sibling is not delegated either" "0" \
  "$(grep -c '^external_ref: #' "$BDB/d-open-handoff.md" || true)"
chk "and no refusal above sent anything" "$BD_SENT" "$(bdfq 'len(db["issues"])')"

# ADR 0013 still governs, doc by doc. The cover names every child, so a public parent with an
# unmarked child would publish that child's title regardless — the gate is all-or-nothing.
PB="$(mkboard)"
PBB="$PB/.agents/handoff"
printf '{ "external": { "kind": "issues", "system": "github", "refPattern": "#[0-9]+", "repo": "acme/backlog" } }\n' > "$PBB/handoff.json"
pbh() { (cd "$PB" && HANDOFF_SESSION_ID="$MI_SESS" HANDOFF_TRACKER_ADAPTER="$SRC/fake-tracker.sh" \
  FAKE_TRACKER_STATE="$MI_STATE" FAKE_TRACKER_VISIBILITY=public ./.agents/handoff/handoff "$@") 2>&1; }
pbh new p-one --title "Kid" > /dev/null
pbh new p-bundle --orchestrator --children p-one --title "Public bundle" > /dev/null
chk_contains "a public repository refuses a bundle without allowPublic" \
  "$(pbh export p-bundle --to-issue)" "public"
printf '{ "external": { "kind": "issues", "system": "github", "refPattern": "#[0-9]+", "repo": "acme/backlog", "allowPublic": true } }\n' > "$PBB/handoff.json"
chk_contains "and refuses one whose child is not marked share public" \
  "$(pbh export p-bundle --to-issue)" "share"
chk "neither refusal sent anything" "$BD_SENT" "$(bdfq 'len(db["issues"])')"

printf '\nthe GitHub adapter speaks gh, and passes no credential\n'
GHB="$(mktemp -d)"
GH_LOG="$GHB/gh.log"
cat > "$GHB/gh" << 'SH'
#!/usr/bin/env bash
printf '%s\n' "$*" >> "$GH_LOG"
# `gh api` is how the adapter reaches the sub-issue endpoints and the child's database id.
if [ "$1" = api ]; then
  case "$*" in
    *"--method POST"* | *"--method DELETE"*) exit 0 ;;
    *) n="${2##*/}"; echo "90000$n" ;; # the REST database id, deliberately NOT the number
  esac
fi
case "$1 $2" in
  "issue create") echo "https://github.com/acme/backlog/issues/7" ;;
  "issue list") echo '[{"number":7,"state":"OPEN","title":"T","body":"B <!-- handoff:x-handoff -->","labels":[{"name":"handoff-mirror"},{"name":"status:open"}],"subIssues":{"nodes":[{"number":11},{"number":13}],"totalCount":2}}]' ;;
  "issue view")
    case "$*" in
      *"--json labels"*) echo '{"labels":[{"name":"status:open"},{"name":"keep-me"}]}' ;;
      *"--json subIssues"*) echo '11
13
99' ;;
      *) echo '{"comments":[{"author":{"login":"carol"},"body":"hi","createdAt":"2026-01-01T00:00:00Z"}]}' ;;
    esac
    ;;
  "repo view") echo '{"visibility":"PUBLIC"}' ;;
esac
exit 0
SH
chmod +x "$GHB/gh"
GH_CREATE="$(printf '{"repo":"acme/backlog","title":"T","body":"B","labels":["handoff-mirror","status:open"]}' \
  | GH_LOG="$GH_LOG" PATH="$GHB:$PATH" bash "$SRC/tracker-github.sh" create)"
chk "create returns the issue number parsed from gh's URL" "7" \
  "$(printf '%s' "$GH_CREATE" | python3 -c 'import json,sys; print(json.load(sys.stdin)["number"])')"
chk_contains "create targets the configured repo" "$(cat "$GH_LOG")" "issue create --repo acme/backlog --title T"
chk_contains "and sends the body as a file, not an argument" "$(cat "$GH_LOG")" "--body-file"
chk_contains "and applies each label" "$(cat "$GH_LOG")" "--label status:open"
: > "$GH_LOG"
printf '{"repo":"acme/backlog","label":"handoff-mirror"}' | GH_LOG="$GH_LOG" PATH="$GHB:$PATH" bash "$SRC/tracker-github.sh" list > /dev/null
chk "list never filters by label on the server, which lags a create" "0" "$(grep -c -- '--label' "$GH_LOG")"
GH_LIST="$(printf '{"repo":"acme/backlog","label":"handoff-mirror"}' | GH_LOG="$GH_LOG" PATH="$GHB:$PATH" bash "$SRC/tracker-github.sh" list)"
chk "list normalizes state and label names" "open status:open" \
  "$(printf '%s' "$GH_LIST" | python3 -c 'import json,sys; i=json.load(sys.stdin)[0]; print(i["state"], i["labels"][1])')"
GH_COM="$(printf '{"repo":"acme/backlog","number":7}' | GH_LOG="$GH_LOG" PATH="$GHB:$PATH" bash "$SRC/tracker-github.sh" comments)"
chk "comments normalize the author login" "carol" \
  "$(printf '%s' "$GH_COM" | python3 -c 'import json,sys; print(json.load(sys.stdin)[0]["author"])')"
chk "no token appears in any gh invocation" "0" "$(grep -ci 'token' "$GH_LOG")"
: > "$GH_LOG"
printf '{"repo":"acme/backlog","number":7,"title":"T","body":"B","labels":["status:blocked"],"managed":["status:"]}' \
  | GH_LOG="$GH_LOG" PATH="$GHB:$PATH" bash "$SRC/tracker-github.sh" update > /dev/null
chk_contains "update removes a stale label under a managed prefix" "$(cat "$GH_LOG")" "--remove-label status:open"
chk "and leaves a label a person added by hand" "0" "$(grep -c -- '--remove-label keep-me' "$GH_LOG")"
: > "$GH_LOG"
printf '{"repo":"acme/backlog","number":7,"title":"T","body":"B","labels":["status:blocked"]}' \
  | GH_LOG="$GH_LOG" PATH="$GHB:$PATH" bash "$SRC/tracker-github.sh" update > /dev/null
chk "an update naming no managed prefixes removes no label" "0" "$(grep -c -- '--remove-label' "$GH_LOG")"

# Sub-issue links through the real adapter (ADR 0014). The stub's parent #7 already has children
# 11 and 13 linked plus 99 attached by a person; the board owns 11, 12 and 13 and wants 11 and 12.
# So: 12 is added, 13 is removed, 11 is left as it is, and 99 is never touched.
chk "list reports current links, which is what says this adapter can link at all" "[11, 13]" \
  "$(printf '%s' "$GH_LIST" | python3 -c 'import json,sys; print(json.load(sys.stdin)[0]["children"])')"
: > "$GH_LOG"
GH_LINK="$(printf '{"repo":"acme/backlog","number":7,"children":[11,12],"owned":[11,12,13],"managed":["status:"]}' \
  | GH_LOG="$GH_LOG" PATH="$GHB:$PATH" bash "$SRC/tracker-github.sh" update)"
chk "a link-only update never passes a title, so it cannot blank the issue text" "0" \
  "$(grep -c -- '--title' "$GH_LOG")"
chk "nor a body" "0" "$(grep -c -- '--body-file' "$GH_LOG")"
chk "the child is named by its database id, never by its number" "1" \
  "$(grep -c -- 'sub_issue_id=9000012' "$GH_LOG")"
chk "the id is read from the REST resource, not from gh's node id" "1" \
  "$(grep -c -- 'api /repos/acme/backlog/issues/12 --jq .id' "$GH_LOG")"
chk "and never from --json id, which the endpoint rejects" "0" "$(grep -c -- '--json id' "$GH_LOG")"
chk "replace_parent is never sent, so a child's existing parent is never stolen" "0" \
  "$(grep -ci 'replace_parent' "$GH_LOG")"
chk "a link already in place is not re-added" "0" "$(grep -c -- 'sub_issue_id=9000011' "$GH_LOG")"
chk "a link the mirror owns but no longer wants is removed" "1" \
  "$(grep -c -- '--method DELETE /repos/acme/backlog/issues/7/sub_issue' "$GH_LOG")"
chk "and the one it removes is the unwanted child" "1" \
  "$(grep -c -- 'sub_issue_id=9000013' "$GH_LOG")"
chk "a sub-issue a person attached is never unlinked" "0" "$(grep -c -- 'sub_issue_id=9000099' "$GH_LOG")"
chk "the reply reports what was linked" "2" \
  "$(printf '%s' "$GH_LINK" | python3 -c 'import json,sys; print(json.load(sys.stdin)["linked"])')"
chk "and nothing was over the cap" "0" \
  "$(printf '%s' "$GH_LINK" | python3 -c 'import json,sys; print(json.load(sys.stdin)["skipped"])')"

printf '\na public tracker repository needs the board and the document to opt in (ADR 0013)\n'
PB="$(mkboard)"
PBB="$PB/.agents/handoff"
MI_STATE="$(mktemp -d)/tracker.json"
pb_ext() { # json fragment appended to the external block
  printf '{ "external": { "kind": "issues", "system": "github", "refPattern": "#[0-9]+", "repo": "acme/open"%s } }\n' "$1" > "$PBB/handoff.json"
}
pbh() { # visibility subcommand... -> the board CLI against a tracker reporting that visibility
  local v="$1"
  shift
  # "public" is scoped to the TRACKER's own repo (acme/open) via FAKE_TRACKER_PUBLIC_REPOS, not a
  # blanket FAKE_TRACKER_VISIBILITY — that would also make the board's OWN remote (acme/acme-api,
  # PB's mkboard origin) read public, which ADR 0018 checks separately and refuses for a different
  # reason, breaking these ADR 0013 (tracker-only) assertions.
  if [ "$v" = public ]; then
    (cd "$PB" && HANDOFF_SESSION_ID="$MI_SESS" HANDOFF_TRACKER_ADAPTER="$SRC/fake-tracker.sh" \
      FAKE_TRACKER_STATE="$MI_STATE" FAKE_TRACKER_PUBLIC_REPOS=acme/open ./.agents/handoff/handoff "$@") 2>&1
  else
    (cd "$PB" && HANDOFF_SESSION_ID="$MI_SESS" HANDOFF_TRACKER_ADAPTER="$SRC/fake-tracker.sh" \
      FAKE_TRACKER_STATE="$MI_STATE" FAKE_TRACKER_VISIBILITY="$v" ./.agents/handoff/handoff "$@") 2>&1
  fi
}
pb_ext ''
pbh private new p-shared --title "Shared work" --share public > /dev/null
pbh private new p-internal --title "Internal work" > /dev/null
pbh private new p-deleg --title "Delegable work" --share public > /dev/null
pbh private new p-kid-pub --title "Public kid" --share public > /dev/null
pbh private new p-kid-priv --title "Confidential kid title" > /dev/null
pbh private new p-bundle --orchestrator --children p-kid-pub,p-kid-priv --title "Public bundle" --share public > /dev/null
chk "new --share public records it" "public" "$(sed -n 's/^share: //p' "$PBB/p-shared-handoff.md")"
chk "an unmarked doc carries no share line" "0" "$(grep -c '^share:' "$PBB/p-internal-handoff.md")"
chk_contains "share on a restricted doc is refused — restricted always wins" \
  "$(pbh private new p-bad --title "x" --share public --sensitivity restricted)" "restricted"
chk_contains "an unknown share value is refused" "$(pbh private new p-bad2 --title "x" --share everyone)" "--share"
chk_contains "a standalone doc cannot be shared — it is never published" \
  "$(pbh private new p-bad3 --standalone --title "x" --share public)" "standalone"

PB_OUT="$(pbh public mirror)"
PB_RC="$(
  pbh public mirror > /dev/null
  echo $?
)"
chk_contains "a public repository without allowPublic is refused" "$PB_OUT" "public"
chk "and nothing is sent" "0" "$(fq 'calls("create") + calls("update") + calls("close")')"
chk "and the run exits non-zero" "1" "$([ "$PB_RC" != 0 ] && echo 1 || echo 0)"
chk_contains "visibility the tracker cannot report is treated as public" "$(pbh unknown mirror)" "public"
chk_contains "so is a failed visibility call" \
  "$(cd "$PB" && HANDOFF_SESSION_ID="$MI_SESS" HANDOFF_TRACKER_ADAPTER="$SRC/fake-tracker.sh" FAKE_TRACKER_STATE="$MI_STATE" FAKE_TRACKER_FAIL=visibility ./.agents/handoff/handoff mirror 2>&1)" "public"
chk_contains "export --to-issue is refused the same way" "$(pbh public export p-deleg --to-issue)" "public"
chk "and leaves the doc undelegated" "0" "$(grep -c '^delegated_to:' "$PBB/p-deleg-handoff.md")"
printf '{ "external": { "allowPublic": true } }\n' > "$PB/.agents/handoff.local.json"
chk_contains "allowPublic in handoff.local.json does not count" "$(pbh public mirror)" "public"
chk "and still nothing is sent" "0" "$(fq 'calls("create") + calls("update") + calls("close")')"

pb_ext ', "allowPublic": true'
pbh public mirror > /dev/null
chk "with allowPublic, only docs marked share public go out" "4" "$(fq 'len(db["issues"])')"
chk "an unmarked doc is not published" "0" "$(fq 'len(by("p-internal-handoff -->"))')"
chk_contains "--dry-run says why it was skipped" "$(pbh public mirror --dry-run)" "not marked share: public"
chk "the public bundle names its public child" "True" "$(fq '"Public kid" in by("p-bundle-handoff -->")[0]["body"]')"
chk "and never an unshared child's title" "False" "$(fq '"Confidential kid title" in by("p-bundle-handoff -->")[0]["body"]')"
chk "but counts it" "True" "$(fq '"and 1 more item not shared publicly" in by("p-bundle-handoff -->")[0]["body"]')"
# A link names the child, so on a public repository an unshared child must not be linked either --
# the counted-not-named rule has to hold in the native relationship, not just in the checklist
# (ADR 0014). mirror_render applies the gate once and the link pass consumes its result, so these
# two cannot drift apart.
chk "a public repo links its public child" "True" \
  "$(fq 'min(i["number"] for i in by("p-kid-pub-handoff -->")) in (by("p-bundle-handoff -->")[0].get("children") or [])')"
chk_contains "export --to-issue refuses an unmarked doc on a public repo" "$(pbh public export p-internal --to-issue)" "share: public"
chk_contains "and delegates a marked one" "$(pbh public export p-deleg --to-issue)" "Opened issue"

PB_T="$(mktemp)"
awk '!/^share: public$/' "$PBB/p-kid-pub-handoff.md" > "$PB_T" && cat "$PB_T" > "$PBB/p-kid-pub-handoff.md"
pbh public mirror > /dev/null
chk "removing the mark closes its issue" "closed" "$(fq 'by("p-kid-pub-handoff -->")[0]["state"]')"
chk "saying the issue stays visible" "True" "$(fq '"stays visible" in by("p-kid-pub-handoff -->")[0]["comments"][-1]["body"]')"

pbh private mirror > /dev/null
# On a private repository the unshared child is mirrored and linked like any other. Turning the
# repository public must REMOVE that link: a link names the child, and ADR 0013's counted-not-named
# rule would be defeated by a relationship pointing straight at it. This is the leak the vacuous
# version of this check could not see, because on a public-only run the child has no issue at all.
chk "on a private repo an unshared child is linked like any other" "True" \
  "$(fq 'min(i["number"] for i in by("p-kid-priv-handoff -->")) in (by("p-bundle-handoff -->")[0].get("children") or [])')"
pbh public mirror > /dev/null
chk "and turning the repository public unlinks it" "False" \
  "$(fq 'min(i["number"] for i in by("p-kid-priv-handoff -->")) in (by("p-bundle-handoff -->")[0].get("children") or [])')"
pbh private mirror > /dev/null
pb_ext ''
PB_CALLS="$(fq 'calls("create") + calls("update") + calls("close")')"
PB_TURNED="$(pbh public mirror)"
chk_contains "a repository that turned public refuses the whole run" "$PB_TURNED" "public"
chk_contains "and lists the issues already mirrored there for review" "$PB_TURNED" "#1"
chk "without changing any of them" "$PB_CALLS" "$(fq 'calls("create") + calls("update") + calls("close")')"
chk "internal visibility counts as private" "0" "$(
  pbh internal mirror > /dev/null
  echo $?
)"

printf '{"repo":"acme/backlog"}' | GH_LOG="$GH_LOG" PATH="$GHB:$PATH" bash "$SRC/tracker-github.sh" visibility > /dev/null 2>&1
chk "the GitHub adapter reads visibility and lowercases it" "public" \
  "$(printf '{"repo":"acme/backlog"}' | GH_LOG="$GH_LOG" PATH="$GHB:$PATH" bash "$SRC/tracker-github.sh" visibility | python3 -c 'import json,sys; print(json.load(sys.stdin)["visibility"])')"

printf '\nhandoff show reads a doc by id, never by path (ADR 0012)\n'
SH="$(mkboard)"
SHB="$SH/.agents/handoff"
hb "$SH" new show-me --title "Show me" --severity low > /dev/null
insert_into_verify "$SHB/show-me-handoff.md" "run the show marker check"
hb "$SH" new show-secret --title "Show secret" --sensitivity restricted > /dev/null
board_sum() { (cd "$SHB" && find . -type f -exec shasum {} + | sort); }
SH_BEFORE="$(board_sum)"

SH_OUT="$(hb "$SH" show show-me)"
chk_contains "show prints the doc" "$SH_OUT" "title: Show me"
chk_contains "and its body" "$SH_OUT" "run the show marker check"
chk_contains "the short id resolves too" "$(hb "$SH" show SHOW-ME)" "title: Show me"
SH_OUT="$(hb "$SH" show show-me --section Verify)"
chk_contains "--section prints that section" "$SH_OUT" "run the show marker check"
chk "--section prints nothing else" "" "$(printf '%s' "$SH_OUT" | grep -c '^## \|^title:' | grep -v '^0$')"
SH_OUT="$(hb "$SH" show show-me --section 'No such section')"
SH_RC=$?
chk "an absent section prints nothing" "" "$SH_OUT"
chk "and exits 0" "0" "$SH_RC"
SH_PATH="$(hb "$SH" show show-me --path)"
chk "--path prints the active doc's path" "show-me-handoff.md" "${SH_PATH##*/.agents/handoff/}"
chk "and that path exists" "yes" "$([ -f "$SH_PATH" ] && echo yes || echo no)"
chk_contains "a restricted doc prints the handling banner" "$(hb "$SH" show show-secret)" "RESTRICTED"
chk_contains "on --section too" "$(hb "$SH" show show-secret --section Verify)" "RESTRICTED"
chk "--path stays one clean line, banner off stdout" "1" \
  "$( (cd "$SH" && ./.agents/handoff/handoff show show-secret --path 2> /dev/null) | wc -l | tr -d ' ')"
chk_contains "an unknown id is refused" "$(hb "$SH" show no-such-thing)" "no such handoff"
chk "and exits non-zero" "1" "$(hb "$SH" show no-such-thing > /dev/null && echo 0 || echo 1)"
chk_contains "--section needs a value" "$(hb "$SH" show show-me --section)" "--section needs a value"
chk_contains "an unknown flag is refused" "$(hb "$SH" show show-me --bogus)" "unknown flag: --bogus"
chk_contains "no id is a usage error" "$(hb "$SH" show)" "usage: handoff show"
chk "no form of show writes to the board" "$SH_BEFORE" "$(board_sum)"

sed -i.bak 's/^schema: [0-9]*$/schema: 99/' "$SHB/show-me-handoff.md" && rm -f "$SHB/show-me-handoff.md.bak"
SH_OUT="$(hb "$SH" show show-me --section Verify)"
chk_contains "a newer-schema doc is still shown" "$SH_OUT" "run the show marker check"
chk_contains "with the read-forward warning" "$SH_OUT" "this CLI understands"
sed -i.bak 's/^schema: 99$/schema: 2/' "$SHB/show-me-handoff.md" && rm -f "$SHB/show-me-handoff.md.bak"

hb "$SH" claim show-me "closing it" > /dev/null
hb "$SH" release show-me --status done --verified-by "ran handoff.selftest.sh show block" > /dev/null
SH_PATH="$(hb "$SH" show show-me --path)"
chk "--path follows the doc into the archive" "archive/show-me-handoff.md" "${SH_PATH##*/.agents/handoff/}"
chk_contains "show finds an archived doc" "$(hb "$SH" show show-me --section Verify)" "run the show marker check"

printf '\nRuled out is an optional, append-only section, not a schema change (ADR 0012)\n'
RO="$(mkboard)"
ROB="$RO/.agents/handoff"
ROD="$ROB/ro-work-handoff.md"
ro_section() { awk '$0 == "## Ruled out" { i = 1; next } i && /^## / { exit } i && /^- / { print }' "$1"; }
hb "$RO" new ro-work --title "Ruled out work" > /dev/null
chk "a new doc carries the section" "1" "$(grep -c '^## Ruled out$' "$ROD")"
chk "and it starts empty" "" "$(ro_section "$ROD")"

hb "$RO" claim ro-work "trying things" > /dev/null
hb "$RO" release ro-work --status open --ruled-out "Inline cache — stale after archive — handoff.selftest.sh run" > /dev/null
chk "release --ruled-out appends one line" "- Inline cache — stale after archive — handoff.selftest.sh run" "$(ro_section "$ROD")"
hb "$RO" claim ro-work "again" > /dev/null
hb "$RO" release ro-work --status blocked --blocked-on "external: vendor ticket" --ruled-out "Polling — rate limited — curl exit 22" > /dev/null
chk "a second one appends after the first" "2" "$(ro_section "$ROD" | wc -l | tr -d ' ')"
chk "in order" "- Polling — rate limited — curl exit 22" "$(ro_section "$ROD" | tail -1)"
chk "under one heading" "1" "$(grep -c '^## Ruled out$' "$ROD")"
chk "and it stays before Suggested skills" "yes" \
  "$(awk '/^## Ruled out$/ { r = NR } /^## Suggested skills$/ { s = NR } END { print (r && s && r < s) ? "yes" : "no" }' "$ROD")"

hb "$RO" claim ro-work "secret" > /dev/null
RO_BEFORE="$(cat "$ROD")"
chk_contains "a secret in --ruled-out is refused" \
  "$(hb "$RO" release ro-work --status open --ruled-out "used key $AWSKEY")" "looks like it contains a credential"
chk "and nothing was appended" "2" "$(ro_section "$ROD" | wc -l | tr -d ' ')"
hb "$RO" release ro-work --status blocked --ruled-out "should not land" > /dev/null
chk "a release refused for another reason appends nothing" "2" "$(ro_section "$ROD" | wc -l | tr -d ' ')"
chk_contains "--ruled-out needs a value" "$(hb "$RO" release ro-work --status open --ruled-out)" "--ruled-out needs a value"
hb "$RO" release ro-work --status open > /dev/null

# A doc written before the template gained the section: it is not a schema change, so the doc must
# work exactly as before, and migrate must leave it alone.
hb "$RO" new ro-old --title "Old doc" > /dev/null
ROO="$ROB/ro-old-handoff.md"
awk '$0 == "## Ruled out" { skip = 1; next } skip && /^## / { skip = 0 } !skip' "$ROO" > "$ROO.tmp" && cat "$ROO.tmp" > "$ROO" && rm -f "$ROO.tmp"
hb "$RO" claim ro-old "old" > /dev/null
chk_contains "an old doc without the section still releases" "$(hb "$RO" release ro-old --status open)" "Released ro-old-handoff"
chk "without gaining one" "0" "$(grep -c '^## Ruled out$' "$ROO")"
chk_contains "an old doc still lists" "$(hb "$RO" list)" "ro-old-handoff"
hb "$RO" migrate --yes > /dev/null
chk "migrate does not add it" "0" "$(grep -c '^## Ruled out$' "$ROO")"
chk "the schema does not move" "$CUR_SCHEMA" "$(sed -n 's/^schema: //p' "$ROO" | head -1)"
hb "$RO" claim ro-old "old" > /dev/null
hb "$RO" release ro-old --status open --ruled-out "Shim — broke the gate — hooks.sh:40" > /dev/null
chk "--ruled-out creates the section on an old doc" "- Shim — broke the gate — hooks.sh:40" "$(ro_section "$ROO")"
chk "before Suggested skills" "yes" \
  "$(awk '/^## Ruled out$/ { r = NR } /^## Suggested skills$/ { s = NR } END { print (r && s && r < s) ? "yes" : "no" }' "$ROO")"

hb "$RO" new ro-ref --standalone --title "Ref" > /dev/null
chk_contains "a standalone doc refuses --ruled-out" "$(hb "$RO" release ro-ref --status open --ruled-out "x — y — z")" "--ruled-out applies to coordination"
hb "$RO" new ro-bundle --orchestrator --children ro-work --title "Bundle" > /dev/null
chk_contains "an orchestrator refuses --ruled-out" "$(hb "$RO" release ro-bundle --status open --ruled-out "x — y — z")" "--ruled-out applies to coordination"

printf '\na depends_on list of several ids stays several ids (depends-on-multi-id-handoff)\n'
# norm_id prints no trailing newline, so every id after the first was glued onto it: a doc waiting
# on three landed prerequisites claimed with "a-handoffb-handoffc-handoff (not filed on this board
# yet)". Every existing check used a single id, where the missing newline is invisible.
DM="$(mkboard)"
DMB="$DM/.agents/handoff"
for d in dm-a dm-b dm-c; do hb "$DM" new "$d" --title "$d" > /dev/null; done
hb "$DM" new dm-after --title "After" --after dm-a,dm-b,dm-c > /dev/null
chk "depends_of yields one id per line" "dm-a-handoff dm-b-handoff dm-c-handoff" \
  "$(depends_of "$DMB/dm-after-handoff.md" | tr '\n' ' ' | sed 's/ $//')"
printf -- '---\nid: dm-block\ndepends_on:\n  - dm-a\n  - dm-b\n---\n' > "$DMB/dm-block-handoff.md"
chk "a block-style list does too" "dm-a-handoff dm-b-handoff" \
  "$(depends_of "$DMB/dm-block-handoff.md" | tr '\n' ' ' | sed 's/ $//')"
for d in dm-a dm-b dm-c; do
  hb "$DM" claim "$d" "x" > /dev/null
  hb "$DM" release "$d" --status done --verified-by "ran handoff.selftest.sh" > /dev/null
done
chk "claim does not warn once every prerequisite landed" "" \
  "$(hb "$DM" claim dm-after "go" | grep 'prerequisites')"

printf '\nmachine references are rewritten on a board with a remote (ADR 0020)\n'
# A board is "in-repo with a remote" from `mkboard` above -- its docs travel with that repo's own
# commits. `hbenv` runs the CLI with fake HOME/WORKSPACE_ROOT so the rewrite is exercised against
# paths that are never the real machine's.
hbenv() { # repo HOME WORKSPACE_ROOT subcommand... -> stdout+stderr merged
  local r="$1" h="$2" w="$3"
  shift 3
  (cd "$r" && HOME="$h" WORKSPACE_ROOT="$w" ./.agents/handoff/handoff "$@") 2>&1
}
# A board that IS a git repo (so board_remote's own-worktree check has something to walk) but
# carries no `origin` -- the "no remote" fixture ADR 0020 says must never be touched.
mkboard_no_origin() { # -> path to a repo with no remote at all
  local r
  r="$(mktemp -d)"
  git -C "$r" init -q
  git -C "$r" config user.email "test@example.com"
  git -C "$r" config user.name "test"
  printf 'x\n' > "$r/README.md"
  git -C "$r" add -A
  git -C "$r" commit -qm "initial commit"
  mkdir -p "$r/.agents/handoff/scripts" "$r/.agents/handoff/templates" "$r/.agents/handoff/archive"
  cp "$SRC/handoff" "$r/.agents/handoff/handoff"
  cp "$SRC/config.sh" "$r/.agents/handoff/scripts/config.sh"
  cp "$TPL"/handoff-*-template.md "$r/.agents/handoff/templates/"
  chmod +x "$r/.agents/handoff/handoff"
  printf '%s' "$r"
}
MR_HOME="/Users/mr-test-home"
MR_WS="/Users/mr-test-home/workspace"
MR="$(mkboard)"
MRB="$MR/.agents/handoff"

hbenv "$MR" "$MR_HOME" "$MR_WS" new mr-one --title "Machine refs" > /dev/null
hbenv "$MR" "$MR_HOME" "$MR_WS" claim mr-one "start" > /dev/null
MRD="$MRB/mr-one-handoff.md"
MR_ERR="$(mktemp)"
(cd "$MR" && HOME="$MR_HOME" WORKSPACE_ROOT="$MR_WS" ./.agents/handoff/handoff checkpoint mr-one \
  "touched $MR_HOME/proj/x.txt and $MR_WS/svc-a/y" > /dev/null 2> "$MR_ERR")
chk_contains "checkpoint rewrites a home path to ~" "$(cat "$MRD")" "~/proj/x.txt"
chk_contains "checkpoint rewrites a workspace path to the literal token" "$(cat "$MRD")" '$WORKSPACE_ROOT/svc-a/y'
chk "the raw home path does not survive in the doc" "no" "$(grep -qF "$MR_HOME/proj" "$MRD" && echo yes || echo no)"
chk "the raw workspace path does not survive in the doc" "no" "$(grep -qF "$MR_WS/svc-a" "$MRD" && echo yes || echo no)"
chk_contains "stderr names the workspace-path rule" "$(cat "$MR_ERR")" "workspace-path"
chk_contains "stderr names the home-path rule" "$(cat "$MR_ERR")" "home-path"
chk "stderr never carries the matched path" "no" "$(grep -qF "$MR_HOME/proj" "$MR_ERR" && echo yes || echo no)"

hbenv "$MR" "$MR_HOME" "$MR_WS" new mr-two --title "Warn-only refs" > /dev/null
hbenv "$MR" "$MR_HOME" "$MR_WS" claim mr-two "start" > /dev/null
MR2D="$MRB/mr-two-handoff.md"
MR2_ERR="$(mktemp)"
(cd "$MR" && HOME="$MR_HOME" WORKSPACE_ROOT="$MR_WS" ./.agents/handoff/handoff checkpoint mr-two \
  "sibling ${MR_HOME}2/z also localhost:5433 127.0.0.1:8080 db.local /Users/someone-else/a" \
  > /dev/null 2> "$MR2_ERR")
chk_contains "a longer-prefix sibling is left alone, not rewritten" "$(cat "$MR2D")" "${MR_HOME}2/z"
chk_contains "localhost:PORT is left in the doc" "$(cat "$MR2D")" "localhost:5433"
chk_contains "127.0.0.1:PORT is left in the doc" "$(cat "$MR2D")" "127.0.0.1:8080"
chk_contains "a *.local hostname is left in the doc" "$(cat "$MR2D")" "db.local"
chk_contains "another user's home path is left in the doc" "$(cat "$MR2D")" "/Users/someone-else/a"
chk_contains "stderr flags local-port" "$(cat "$MR2_ERR")" "local-port"
chk_contains "stderr flags local-host" "$(cat "$MR2_ERR")" "local-host"
chk_contains "stderr flags other-home-path" "$(cat "$MR2_ERR")" "other-home-path"
chk "stderr never carries the matched port" "no" "$(grep -qF "5433" "$MR2_ERR" && echo yes || echo no)"
chk "stderr never carries the matched username" "no" "$(grep -qF "someone-else" "$MR2_ERR" && echo yes || echo no)"

# A dotted FILENAME is not a hostname. "handoff.local.json" names a config file, and flagging it
# made every note that mentions the file carry a warning nobody could act on — which is how a
# warning comes to be ignored. A hostname that ends a sentence must still be caught.
hbenv "$MR" "$MR_HOME" "$MR_WS" new mr-file --title "Filename, not a host" > /dev/null
hbenv "$MR" "$MR_HOME" "$MR_WS" claim mr-file "start" > /dev/null
MRF_ERR="$(mktemp)"
(cd "$MR" && HOME="$MR_HOME" WORKSPACE_ROOT="$MR_WS" ./.agents/handoff/handoff checkpoint mr-file \
  "record it in .agents/handoff.local.json and settings.local.yml" > /dev/null 2> "$MRF_ERR")
chk "a dotted filename with .local in it is not flagged as a host" "0" "$(grep -c 'local-host' "$MRF_ERR")"
hbenv "$MR" "$MR_HOME" "$MR_WS" new mr-dot --title "Host at the end of a sentence" > /dev/null
hbenv "$MR" "$MR_HOME" "$MR_WS" claim mr-dot "start" > /dev/null
MRD_ERR="$(mktemp)"
(cd "$MR" && HOME="$MR_HOME" WORKSPACE_ROOT="$MR_WS" ./.agents/handoff/handoff checkpoint mr-dot \
  "then reach db2.local." > /dev/null 2> "$MRD_ERR")
chk_contains "a hostname ending a sentence is still flagged" "$(cat "$MRD_ERR")" "local-host"

hbenv "$MR" "$MR_HOME" "$MR_WS" new mr-verify --title "Verify field" > /dev/null
MRVD="$MRB/mr-verify-handoff.md"
set_field "$MRVD" verify "\"cat $MR_HOME/x\""
hbenv "$MR" "$MR_HOME" "$MR_WS" claim mr-verify "start" > /dev/null
MRV_ERR="$(mktemp)"
(cd "$MR" && HOME="$MR_HOME" WORKSPACE_ROOT="$MR_WS" ./.agents/handoff/handoff checkpoint mr-verify \
  > /dev/null 2> "$MRV_ERR")
chk "the verify: line is left byte-for-byte, home path and all" "\"cat $MR_HOME/x\"" \
  "$(sed -n 's/^verify: //p' "$MRVD" | head -1)"
chk_contains "stderr reports it as home-path-in-verify, not home-path" "$(cat "$MRV_ERR")" "home-path-in-verify"

printf '\nmachine references are left alone on a board with no remote (ADR 0020)\n'
NR="$(mkboard_no_origin)"
NRB="$NR/.agents/handoff"
hbenv "$NR" "$MR_HOME" "$MR_WS" new nr-one --title "No remote" > /dev/null
hbenv "$NR" "$MR_HOME" "$MR_WS" claim nr-one "start" > /dev/null
NRD="$NRB/nr-one-handoff.md"
NR_ERR="$(mktemp)"
(cd "$NR" && HOME="$MR_HOME" WORKSPACE_ROOT="$MR_WS" ./.agents/handoff/handoff checkpoint nr-one \
  "touched $MR_HOME/proj/x.txt and $MR_WS/svc-a/y" > /dev/null 2> "$NR_ERR")
chk_contains "no board_remote — the raw home path survives untouched" "$(cat "$NRD")" "$MR_HOME/proj/x.txt"
chk_contains "no board_remote — the raw workspace path survives untouched" "$(cat "$NRD")" "$MR_WS/svc-a/y"
chk "no board_remote — nothing is printed to stderr" "" "$(cat "$NR_ERR")"

printf '\nmachine references are rewritten by release --verified-by too (ADR 0020)\n'
hbenv "$MR" "$MR_HOME" "$MR_WS" new mr-rel --title "Release rewrite" > /dev/null
hbenv "$MR" "$MR_HOME" "$MR_WS" claim mr-rel "start" > /dev/null
(cd "$MR" && HOME="$MR_HOME" WORKSPACE_ROOT="$MR_WS" ./.agents/handoff/handoff release mr-rel \
  --status done --verified-by "ran $MR_HOME/bin/check" > /dev/null 2>&1)
MRRA="$MRB/archive/mr-rel-handoff.md"
chk_contains "stored verified_by holds the rewritten path" "$(cat "$MRRA")" "~/bin/check"
chk "the raw home path does not survive in verified_by" "no" "$(grep -qF "$MR_HOME/bin" "$MRRA" && echo yes || echo no)"

printf '\nmachine references are rewritten in an exported brief, always (ADR 0020)\n'
hbenv "$MR" "$MR_HOME" "$MR_WS" new mr-exp --title "Export rewrite" > /dev/null
MRED="$MRB/mr-exp-handoff.md"
awk -v add="touched $MR_HOME/proj/export.txt" \
  '/^## Context$/ { print; print ""; print add; next } { print }' "$MRED" > "$MRED.tmp" && cat "$MRED.tmp" > "$MRED" && rm -f "$MRED.tmp"
(cd "$MR" && HOME="$MR_HOME" WORKSPACE_ROOT="$MR_WS" ./.agents/handoff/handoff export mr-exp --to "Alice" --no-claim > /dev/null 2>&1)
EXP_BRIEF="$MRB/briefs/mr-exp-handoff.brief.md"
chk_contains "the exported brief carries the rewritten home path" "$(cat "$EXP_BRIEF")" "~/proj/export.txt"
chk "the raw home path does not survive in the brief" "no" "$(grep -qF "$MR_HOME/proj" "$EXP_BRIEF" && echo yes || echo no)"

printf '\nmachine references are rewritten by move, on the staged copy, onto a target with a remote (ADR 0020)\n'
MVS="$(mkboard)"
MVT="$(mkboard)"
hbenv "$MVS" "$MR_HOME" "$MR_WS" new mv-mr --title "Move rewrite" > /dev/null
MVS_DOC="$MVS/.agents/handoff/mv-mr-handoff.md"
awk -v add="touched $MR_HOME/proj/move.txt" \
  '/^## Context$/ { print; print ""; print add; next } { print }' "$MVS_DOC" > "$MVS_DOC.tmp" && cat "$MVS_DOC.tmp" > "$MVS_DOC" && rm -f "$MVS_DOC.tmp"
hbenv "$MVS" "$MR_HOME" "$MR_WS" claim mv-mr "moving" > /dev/null
(cd "$MVS" && HOME="$MR_HOME" WORKSPACE_ROOT="$MR_WS" ./.agents/handoff/handoff move mv-mr --to "$MVT/.agents/handoff" > /dev/null 2>&1)
MVT_DOC="$MVT/.agents/handoff/mv-mr-handoff.md"
chk_contains "the moved copy carries the rewritten home path" "$(cat "$MVT_DOC")" "~/proj/move.txt"
chk "the raw home path does not survive on the target board" "no" "$(grep -qF "$MR_HOME/proj" "$MVT_DOC" && echo yes || echo no)"

printf '\nunknown flags are refused, not swallowed\n'
# Four commands used to absorb an argument they did not recognize. `new` and `import` discarded it
# (`*) shift ;;`) and reported success, so a typo'd flag created a doc with defaults and nothing
# said so. `release` and `claim` folded it into the trailing note, so the literal flag landed in
# the Activity log. A mistyped flag is not data — it is an error that used to exit 0.
UF="$(mkboard)"
chk_contains "a typo'd flag on new is refused" \
  "$(hb "$UF" new probe --title "t" --sevrity high --audience acme-api)" "unknown flag: --sevrity"
chk "and no doc was created behind it" "no" \
  "$([ -f "$UF/.agents/handoff/probe-handoff.md" ] && echo yes || echo no)"
hb "$UF" new probe --title "t" --severity high --audience acme-api > /dev/null
chk "the correctly spelled flag still lands" "high" \
  "$(sed -n 's/^severity: //p' "$UF/.agents/handoff/probe-handoff.md" | head -1)"

# `new` HAS a --note flag; `release` and `claim` take the note as a trailing positional. The same
# habit typed at two commands behaved differently at each, and only one of them said so.
chk_contains "a flag where release documents a positional note is refused" \
  "$(hb "$UF" release probe --status open --note "x")" "unknown flag: --note"
chk "and the Activity log did not absorb it" "" \
  "$(grep -c -- '--note' "$UF/.agents/handoff/probe-handoff.md" | grep -v '^0$')"

# The guard keys on the leading `--`, NOT on "unrecognized": `claim <id> [note]` and
# `release <id> ... [note]` document a trailing bare-word note that has to keep working.
hb "$UF" claim probe "a plain note" > /dev/null
chk "a bare positional note still works on claim" "a plain note" \
  "$(sed -n 's/^note=//p' "$UF/.agents/handoff/.locks/probe-handoff/owner" | head -1)"
hb "$UF" release probe --status open "stopping here" > /dev/null
chk_contains "and release still takes one too" \
  "$(sed -n '/^## Activity/,$p' "$UF/.agents/handoff/probe-handoff.md" | tail -1)" "stopping here"

chk_contains "a typo'd flag on import is refused too" \
  "$(hb "$UF" import "$(mktemp -d)/nope.md" --standalon)" "unknown flag: --standalon"

# `list` reads and never writes, so a swallowed flag costs a wrong VIEW rather than a damaged doc.
# It is still the same rule. The inventory that drove the guard missed it because cmd_list used a
# bare `case` on $1 instead of the `while` loop the other four share — and repairing four sites
# while leaving the fifth is how the inconsistency arose in the first place.
chk_contains "a typo'd flag on list is refused" \
  "$(hb "$UF" list --bogusflag)" "unknown flag: --bogusflag"
chk_contains "a plain list still lists" "$(hb "$UF" list)" "STATUS"
chk_contains "--verbose still works" "$(hb "$UF" list --verbose)" "STATUS"
# Only $1 was ever examined, so a bad flag in second position was invisible whenever the first
# one was valid.
chk_contains "a typo'd flag AFTER a valid one is refused too" \
  "$(hb "$UF" list --verbose --bogusflag)" "unknown flag: --bogusflag"

# The release and lease cases live in their own file, sourced here so they share this suite's
# frozen payload, helpers and counters. This file sits at the size where Prettier's shell parser
# runs out of WASM memory ("memory access out of bounds"), so new sections go there, not here.
# shellcheck disable=SC1091
. "$HERE/release.selftest.sh"
# Signed approvals (ADR 0031), in their own file for the same reason.
# shellcheck disable=SC1091
. "$HERE/approval.selftest.sh"
# Plan link, verification boxes and open calls, in their own file for the same reason.
# shellcheck disable=SC1091
. "$HERE/slice.selftest.sh"
# `handoff ready`, in its own file for the same reason.
# shellcheck disable=SC1091
. "$HERE/ready.selftest.sh"
# Hand-edited `sensitivity` values, in their own file for the same reason.
# shellcheck disable=SC1091
. "$HERE/sensitivity.selftest.sh"
# Temp files under $TMPDIR, in their own file for the same reason.
# shellcheck disable=SC1091
. "$HERE/tmpdir.selftest.sh"
# The board path in hook messages, in its own file for the same reason.
# shellcheck disable=SC1091
. "$HERE/boardpath.selftest.sh"
# One credential through every write path, in its own file for the same reason.
# shellcheck disable=SC1091
. "$HERE/writescan.selftest.sh"
# The monthly archive index, in its own file for the same reason.
# shellcheck disable=SC1091
. "$HERE/archive.selftest.sh"
# `handoff search`, in its own file for the same reason.
# shellcheck disable=SC1091
. "$HERE/search.selftest.sh"
# `--json`, in its own file for the same reason.
# shellcheck disable=SC1091
. "$HERE/json.selftest.sh"

printf '\n--- %d passed, %d failed ---\n' "$P" "$F"
[ "$F" -eq 0 ]
