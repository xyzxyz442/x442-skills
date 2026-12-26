#!/usr/bin/env bash
# setup-handoff.sh — install the lease-based handoff coordination protocol into a repo.
#
# Idempotent. Copies the tool-generic payload into <repo>/.agents/handoff/, writes the
# per-tool hook config for each chosen tool (merging, never clobbering), injects the
# AGENTS.md routing block, and (optionally) migrates a legacy .claude/handoff/ install.
#
# Usage:
#   setup-handoff.sh <repo> --tools claude,copilot,antigravity --primary claude \
#       [--topology single-repo|cross-repo] [--handoff-dir <path>] \
#       [--group <section>] [--groups <csv>] [--layout subfolder|prefix] \
#       [--repo-id <audience>] [--migrate <legacy-dir>] [--allow-verify-cmd] [--local-wiring]
#
#   --repo-id <audience> (cross-repo) names the identity this repo files and filters under -- the
#   member's registered audience. The cross-repo sync always passes it. Without it, an identity
#   already recorded in the repo's .agents/handoff.json is kept, and only a first install falls
#   back to the folder's basename.
#
#   --local-wiring writes NOTHING the repo would commit: claude's hooks go to
#   .claude/settings.local.json and the AGENTS.md routing block is skipped. For a repo that is a
#   member of a board it does not own, and whose own rules forbid committing a path outside
#   itself, the ordinary install is not a supported configuration -- it writes two tracked files
#   that then have to be reverted by hand after every run, which is a step that gets skipped once
#   and committed forever. gemini, copilot and antigravity have no uncommitted config location, so they are
#   skipped with a notice rather than written to a file the flag promised not to touch.
#
#   --local-board <path> [--group G] records a board ONE developer keeps for this checkout in
#   .agents/handoff.local.json (ADR 0011) and exits: no role, nothing committed, no rewiring.
#
#   --ignore exclude|gitignore writes the ignore rules setup would otherwise only SUGGEST (ADR 0010):
#   handoff.local.json, a personal in-repo board, a board repo nested in this worktree, a board in a
#   workspace repo. `exclude` is .git/info/exclude (this clone only); `gitignore` is committed.
#
#   --with-mirror-workflow installs a GitHub Actions workflow that runs `handoff mirror` for the
#       board on every push to its default branch (ADR 0011). ON REQUEST ONLY, never by default, and
#       refused unless the board's own repository has a GitHub remote. No token value is ever
#       written: it renders GITHUB_TOKEN when the tracker IS the board's repo, else a secret NAME.
#       Once installed, every later run re-renders it, flag or not, so template fixes reach it.
#
#   setup-handoff.sh --board-only <path> [--groups <csv>] [--layout subfolder|prefix] [--remote <url>]
#       Scaffold a STANDALONE shared board (payload + config) at <path>, owned by no repo:
#       no per-tool wiring, no AGENTS.md edit, no git/AGENTS.md precondition. This is what
#       lets the cross-repo sync stand up a board without seeding it from a member project.
#
# The SKILL (single-repo) or the register-cross-repo-handoff sync (multi-repo) drives the
# choices; this script is the non-interactive apply step.
set -uo pipefail

SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PAYLOAD="$SKILL_DIR/scripts/payload"
ASSETS="$SKILL_DIR/assets"
# Sourced for handoff_cli_home() alone — where the user-level CLI goes. The installer writes that
# path and the dispatcher, the CLI and hooks.sh all read it, so it is defined once, in the file
# they already share. config.sh defines functions and nothing else; sourcing it runs no code.
# shellcheck disable=SC1091
. "$PAYLOAD/config.sh"

die() {
  echo "setup-handoff: $*" >&2
  exit 1
}

# Guard for every value-taking flag in the arg loop below: a value that is missing (the flag was
# the last argument) or that itself looks like another flag (starts with "--") is never accepted
# silently. Unlike payload/hooks.sh's identically-shaped guard — which warns and keeps going
# because a hook must never break the caller's tool session — this is an installer, so it fails
# hard: a half-configured board is worse than a refused install. $1 is the flag being parsed, $2
# is the caller's remaining arg count ("$#" from before this flag's own shift), $3 is "${2:-}"
# (the candidate value, or empty when absent). Naming the flag explicitly is the point: the old
# unguarded code let a swallowed flag get misattributed to some later, unrelated arg.
require_value() {
  local flag="$1" argcount="$2" val="$3"
  if [ "$argcount" -lt 2 ]; then
    die "$flag needs a value (got nothing — it was the last argument)"
  fi
  case "$val" in
    --*) die "$flag needs a value (got the flag \"$val\")" ;;
  esac
}

# Copy a payload file only when changed, keeping the exec bit (defined early so --board-only can use it).
install_file() {
  local s="$1" d="$2"
  if [ ! -f "$d" ] || ! cmp -s "$s" "$d"; then cp "$s" "$d"; fi
}

# --- ADR 0018: refuse to install into a board whose own remote is already public ------------
# Mirrors the CLI's board_visibility (payload/handoff): only a github.com remote can be asked, via
# the same tracker-github.sh adapter the mirror uses, and never cached. Any other host, no remote,
# or a failed call reads "unknown" and only warns — most hosts have no visibility API for setup to
# ask, and setup must still work for them.
#
# HANDOFF_TRACKER_ADAPTER, the same env var the CLI's own tests already fake this adapter with
# (harness/lib/fake-tracker.sh), lets setup-handoff.selftest.sh substitute it here too, so this
# check never makes a network call in a test run.
setup_board_visibility() { # remote-url -> public|private|unknown
  local url="$1" repo adapter vis
  case "$url" in
    *github.com[:/]*) ;;
    *)
      printf 'unknown'
      return 0
      ;;
  esac
  repo="$(printf '%s' "$url" | sed -e 's#.*github\.com[:/]##' -e 's#\.git$##' -e 's#/*$##')"
  if [ -n "${HANDOFF_TRACKER_ADAPTER:-}" ] && [ -f "$HANDOFF_TRACKER_ADAPTER" ]; then
    adapter="$HANDOFF_TRACKER_ADAPTER"
  else
    adapter="$PAYLOAD/tracker-github.sh"
  fi
  [ -f "$adapter" ] || {
    printf 'unknown'
    return 0
  }
  vis="$(printf '{"repo": "%s"}' "$repo" | bash "$adapter" visibility 2> /dev/null \
    | python3 -I -c 'import json, sys
try: print(str(json.load(sys.stdin).get("visibility", "")).lower())
except Exception: print("")' 2> /dev/null)"
  case "$vis" in
    public) printf 'public' ;;
    private | internal) printf 'private' ;;
    *) printf 'unknown' ;;
  esac
}

# The remote a board OWNS: its origin when the board directory is the root of its own repository,
# and nothing otherwise. `git -C` inside an in-repo board answers for the ENCLOSING repository, whose
# audience that repository already decided — an open-source project's in-repo board is public by
# design (ADR 0013), so only a dedicated board's own remote is checked here.
setup_own_remote() { # board-dir -> its own origin url, or nothing
  local d="$1" top
  [ -d "$d" ] || return 0
  top="$(git -C "$d" rev-parse --show-toplevel 2> /dev/null)" || return 0
  [ "$(cd "$top" && pwd -P)" = "$(cd "$d" && pwd -P)" ] || return 0
  git -C "$d" remote get-url origin 2> /dev/null || true
}

# The same remote as it is written in the board's config. `remote get-url` applies this developer's
# url.*.insteadOf rules, and a teammate cannot clone from a private SSH alias.
setup_written_remote() { # board-dir -> its own origin url, not rewritten, or nothing
  [ -n "$(setup_own_remote "$1")" ] || return 0
  git -C "$1" config --get remote.origin.url 2> /dev/null || true
}

# Mirrors repo_origin_norm in payload/handoff (bare host/owner/repo, userinfo never survives).
setup_origin_norm() { # url -> host/owner/repo
  printf '%s' "$1" | sed \
    -e 's#^[a-zA-Z+][a-zA-Z0-9+.-]*://##' \
    -e 's#^[^/@]*@##' \
    -e 's#:#/#' \
    -e 's#\.git$##' \
    -e 's#/*$##'
}

# The URL a teammate clones the board from, safe to commit in .agents/handoff.json (ADR 0044). Any
# login or token in an https URL is dropped, and a local path names nothing on another machine.
setup_clone_url() { # remote-url -> url, or nothing
  case "$1" in
    https://*) printf '%s' "$1" | sed 's#^https://[^/@]*@#https://#' ;;
    ssh://* | git@*) printf '%s' "$1" ;;
  esac
}

# Run BEFORE anything this install would write, so a refusal leaves nothing new behind. A board
# with no remote (empty $1) is skipped silently.
setup_board_visibility_gate() { # remote-url
  local url="${1:-}" vis
  [ -n "$url" ] || return 0
  vis="$(setup_board_visibility "$url")"
  case "$vis" in
    public) die "this board's remote ($url) is public, and setup refuses to install into a public board — a board must be private (ADR 0018). Nothing was written. Make the repository private, then re-run." ;;
    unknown) echo "setup-handoff: warning — could not confirm $url (this board's remote) is private; continuing (ADR 0018)." ;;
  esac
  return 0
}

# Informational only, never a warning and never a failure: a DEDICATED board (its own repository,
# `remote-url` non-empty) is exactly where the host account recorded per developer matters (ADR
# 0018) — mirror and export --to-issue refuse when the active account differs from it. Printed once
# per install that touches such a board; no file is written for it, and an in-repo board (whose
# remote is its code repository's, not the board's) never sees this note.
note_host_account() { # remote-url
  [ -n "${1:-}" ] || return 0
  echo "setup-handoff: this is a dedicated board. Each developer should record their own hostAccount in .agents/handoff.local.json (ADR 0018) — mirror and export --to-issue refuse when the active account differs. Consider a git 'includeIf' rule too, so pushes from this board use that account."
}

# --- downgrade guard -------------------------------------------------------------------
# install_file is deliberately version-blind: byte-compare, then copy. That is correct for one
# writer and wrong for a SHARED board, where the writer may be on a stale checkout. Nothing looks
# broken afterwards either — write_board_config rewrites the stamp to match what was just
# installed, so the only reader that could notice is verify-setup-handoff.sh, and it blames the
# wrong side ("this copy is stale"). Everyone else is silently rolled back.
#
# Since the CLI moved out of the board, this got wider, not narrower: a stale run also overwrites
# the machine-wide user-level copy that every OTHER board on this machine resolves through.
#
# So compare before writing. Behind-or-equal installs freely — re-running an older skill against a
# newer board is only a problem when it WRITES backwards. Strictly newer refuses, naming both
# versions and the flag. The two stamps are checked independently because they have different
# blast radii and different right answers:
#
#   the board    — shared with other people through git. Refuse the whole run.
#   the user CLI — machine-local, shared by every board here. Skip that copy alone and say so.
#                  Aborting an otherwise legitimate board install over a machine-local convenience
#                  would train people to pass --force-downgrade by reflex, disarming both checks.
shipped_payload_version() { # -> integer, or empty when unreadable
  awk 'NR==1{print $2}' "$SKILL_DIR/scripts/payload.version" 2> /dev/null
}

# An absent stamp is EMPTY, never zero: a pre-versioning install reads as "behind" and installs
# freely, which is what lets this skill upgrade the boards that predate the stamp.
read_payload_stamp() { # file-holding-"setup-handoff N" -> integer or empty
  local v
  v="$(awk 'NR==1{print $2}' "$1" 2> /dev/null)"
  case "$v" in '' | *[!0-9]*) printf '' ;; *) printf '%s' "$v" ;; esac
}

# The board's stamp lives in handoff.json's _generated.payloadVersion, falling back to the legacy
# .version file it replaced — a board still on the old layout is exactly the kind of stale install
# this guard protects, so it must be read, not skipped.
board_payload_version() { # board-dir -> integer or empty
  local b="$1" v=""
  if [ -f "$b/handoff.json" ] && command -v python3 > /dev/null 2>&1; then
    v="$(python3 -I -c 'import json, sys
try:
    d = json.load(open(sys.argv[1]))
except Exception:
    raise SystemExit(0)
g = d.get("_generated")
s = g.get("payloadVersion", "") if isinstance(g, dict) else ""
s = str(s).split()
print(s[-1] if s else "")' "$b/handoff.json" 2> /dev/null)"
  fi
  case "$v" in '' | *[!0-9]*) read_payload_stamp "$b/.version" ;; *) printf '%s' "$v" ;; esac
}

# True only when both numbers are known AND the installed one is strictly newer. Unknown on either
# side is not a downgrade — refusing on missing information would block every pre-versioning board.
is_downgrade() { # installed shipped
  [ -n "$1" ] && [ -n "$2" ] || return 1
  [ "$1" -gt "$2" ] 2> /dev/null
}

# The CLI, in its three possible homes. Board and binary are separate (see payload/dispatcher):
# what every board gets is the small dispatcher at <board>/handoff, which is what all the wired
# hook commands and every README already point at. The CLI it execs comes from $HANDOFF_BIN, the
# user-level install this function writes, or the board's vendored copy — in that order.
install_cli() { # board-dir
  local b="$1" home shipped installed
  shipped="$(shipped_payload_version)"
  installed="$(board_payload_version "$b")"
  if is_downgrade "$installed" "$shipped" && [ "$FORCE_DOWNGRADE" != 1 ]; then
    die "$b is on payload v$installed and this checkout ships v$shipped — refusing to install.
       This would overwrite a newer board with older machinery and rewrite its stamp to match, so
       nobody downstream would be told it happened. Update this checkout (git pull), or pass
       --force-downgrade if rolling the board back is what you actually mean."
  fi
  install_file "$PAYLOAD/dispatcher" "$b/handoff"
  chmod +x "$b/handoff"
  if [ "$VENDOR_CLI" = "1" ]; then
    install_file "$PAYLOAD/handoff" "$b/scripts/handoff-cli"
    chmod +x "$b/scripts/handoff-cli"
  elif [ -f "$b/scripts/handoff-cli" ]; then
    # Never deleted by this installer — removing a working CLI out from under a board is not a
    # side effect an install should have. Say it is there and leave the choice to the operator.
    echo "setup-handoff: --no-vendor-cli, but $b/scripts/handoff-cli already exists — left in place; remove it yourself to finish de-vendoring."
  fi
  # User-level install: the LAST rung, and since payload 30 it is written only for a board that
  # carries no CLI of its own. Writing it unconditionally is a leftover from when it outranked the
  # vendored copy: it put a machine-global binary on every machine that installed anything, which
  # is the thing that silently answered for boards that never asked for it. A board that vendors
  # has no use for it, so not writing it is not a missing feature — it is the rung staying empty
  # until something needs it.
  if [ "$VENDOR_CLI" = "1" ]; then
    return 0
  fi
  # Best-effort — a read-only or unset HOME is not a reason to fail an install whose board half
  # just succeeded, and the vendored copy (or $HANDOFF_BIN) still answers.
  home="$(handoff_cli_home)"
  installed="$(read_payload_stamp "$home/.payload-version")"
  if is_downgrade "$installed" "$shipped" && [ "$FORCE_DOWNGRADE" != 1 ]; then
    # Not fatal: the board half above already succeeded, and every board on this machine resolving
    # through a NEWER user-level CLI is the good outcome, not the broken one.
    echo "setup-handoff: $home/handoff is on payload v$installed and this checkout ships v$shipped — left alone (--force-downgrade overrides). The board install is unaffected."
  elif mkdir -p "$home" 2> /dev/null; then
    # A symlink into this skill, never a copy (ADR 0042). A copy goes stale without a word; a link
    # always runs the CLI the skill ships. `ln -sfn` replaces a link ITSELF, where `cp` onto a link
    # follows it and overwrites the file it points at: another checkout's payload, or another
    # suite's. The stamp is a link for the same reason, so it never names a build that is not there.
    if ln -sfn "$PAYLOAD/handoff" "$home/handoff" 2> /dev/null; then
      ln -sfn "$SKILL_DIR/scripts/payload.version" "$home/.payload-version" 2> /dev/null || true
    else
      echo "setup-handoff: could not write the user-level CLI to $home/handoff — boards will use their vendored copy."
    fi
  else
    echo "setup-handoff: could not create $home — skipping the user-level CLI install."
  fi
}

# Writes the board's config as JSON, MERGING with whatever config.json is already there rather
# than blindly overwriting it: the installer owns WIRING facts (topology, groups, groupLayout,
# repoName). groups/groupLayout are section-routing facts a SHARED board depends on: when
# --groups/--layout are PASSED (register-cross-repo-handoff's sync always passes both), this run's
# values OVERRIDE — that is what keeps the sync authoritative. When they are ABSENT (e.g. a
# hand-typed re-run of setup-handoff.sh against an already-sectioned board), the existing values
# are PRESERVED rather than wiped, with a warning on stderr — wiping them silently would reroute
# every member repository's handoffs to the board root and break the sub-indexes. Passing an explicit
# empty value (--groups "") is a deliberate CLEAR, distinct from not passing the flag at all; see
# GROUP_LIST_SET/LAYOUT_SET below for how "flag absent" is told apart from "flag passed empty".
# ttlHours is a POLICY knob the user owns: there is no installer flag for it, so an existing value
# is preserved across every re-install and the default (4) applies only when the file doesn't
# exist yet or can't be read. allowVerifyCmd is the deliberate exception to that preservation
# rule: it is security-relevant (it lets `release --run-verify` execute a command straight out of
# a doc), so it tracks ONLY this run's --allow-verify-cmd flag — true when passed, false when
# not — and is never carried forward from a previous install. Do not "fix" this into symmetric
# preservation; the asymmetry is intentional, not an oversight.
# REPO_NAME is written ONLY for a single-repo board — a shared board must not bake one repo's
# name in, or the last installer clobbers every sibling's identity.
write_board_config() { # dest topology repo_name
  local dest="$1" topo="$2" rn="$3"
  TOPO="$topo" RN="$rn" GRPS="$GROUP_LIST" GRPS_SET="$GROUP_LIST_SET" LAY="$LAYOUT" LAY_SET="$LAYOUT_SET" ALLOW="$ALLOW_VERIFY" \
    PAYLOAD_VERSION="$(cat "$SKILL_DIR/scripts/payload.version" 2> /dev/null | head -1)" \
    SCHEMA_VERSION="$(sed -n 's/^SCHEMA_VERSION=//p' "$PAYLOAD/handoff" | head -1)" \
    python3 -I - "$dest" << 'PY'
import json, os, sys

dest = sys.argv[1]
existing = {}
# Seed from the file this one REPLACES before reading the destination itself, oldest name first.
# On the run that MIGRATES a board, `dest` does not exist yet — reading only `dest` meant every
# preserved-by-design value (ttlHours, groups, groupLayout) was silently reset to its default at
# the exact moment the operator was being told the config was carried forward.
for src in (os.path.join(os.path.dirname(dest), "config.json"), dest):
    if not os.path.exists(src):
        continue
    try:
        with open(src) as fh:
            loaded = json.load(fh)
        if isinstance(loaded, dict):
            existing.update(loaded)
        else:
            print(f"setup-handoff: warning: {src} is not a JSON object; discarding its contents", file=sys.stderr)
    except (json.JSONDecodeError, OSError) as exc:
        print(f"setup-handoff: warning: {src} is not valid JSON ({exc}); discarding its contents", file=sys.stderr)

# ttlHours: policy, preserved from an existing (parseable) config; allowVerifyCmd: security,
# NEVER preserved — see the comment on write_board_config above for why these differ.
ttl = existing.get("ttlHours", 4)
if not isinstance(ttl, int) or isinstance(ttl, bool):
    ttl = 4

# groups/groupLayout: flags OVERRIDE when passed (even as an explicit empty value, which CLEARS
# them); when the flag is ABSENT, preserve whatever was already in a parseable existing config
# and say so on stderr, so wiping a shared board's section routing is never silent.
def existing_str_list(key):
    val = existing.get(key)
    if isinstance(val, list) and all(isinstance(v, str) for v in val):
        return val
    return []

if os.environ.get("GRPS_SET") == "1":
    groups = [g for g in os.environ.get("GRPS", "").split(",") if g]
else:
    groups = existing_str_list("groups")
    if groups:
        print(f"setup-handoff: --groups not passed; preserved existing groups: {groups}", file=sys.stderr)

if os.environ.get("LAY_SET") == "1":
    group_layout = os.environ.get("LAY", "")
else:
    group_layout = existing.get("groupLayout", "")
    if not isinstance(group_layout, str):
        group_layout = ""
    if group_layout:
        print(f"setup-handoff: --layout not passed; preserved existing groupLayout: {group_layout!r}", file=sys.stderr)

cfg = {
    "topology": os.environ["TOPO"],
    "groups": groups,
    "groupLayout": group_layout,
    "ttlHours": ttl,
    "allowVerifyCmd": os.environ.get("ALLOW") == "1",
}

# More board POLICY, preserved for the same reason as ttlHours: it is a committed team decision no
# flag of this installer expresses, so a re-install has no business reverting it. Both used to be
# dropped on every run — the environment ladder, and the external tracker declaration (ADR 0011),
# which took `handoff mirror` and `new --ref` down with it until someone noticed and re-typed it.
envs = existing.get("environments")
if isinstance(envs, list) and envs and all(isinstance(v, str) for v in envs):
    cfg["environments"] = envs
ext = existing.get("external")
if isinstance(ext, dict):
    cfg["external"] = ext
# ADR 0017 — a tracker per repository is the same kind of committed decision, and `allowPublic`
# inside it is publishing policy (ADR 0013): an install that reverted either would silently take a
# board's mirror down, or take its consent to publish away.
trk = existing.get("trackers")
if isinstance(trk, dict):
    cfg["trackers"] = trk
# ADR 0020 — a GROUP-level tracker rule is the same kind of committed policy as `trackers` itself:
# dropping it on a re-install would silently take a whole group's mirror down.
rules = existing.get("trackerRules")
if isinstance(rules, dict):
    cfg["trackerRules"] = rules
# ADR 0018 — a child board's parent link, and the cross-owner children a parent accepts, are trust
# boundary decisions. Dropping them would turn a child back into an ordinary board that moves work
# out of itself unannounced, or break a cross-owner link both sides agreed to.
par = existing.get("parent")
if isinstance(par, str) and par:
    cfg["parent"] = par
acc = existing.get("acceptChildren")
if isinstance(acc, list) and all(isinstance(v, str) for v in acc):
    cfg["acceptChildren"] = acc
if isinstance(ext, dict) and not isinstance(trk, dict):
    if existing.get("topology") == "cross-repo":
        sys.stderr.write(
            "note: `external` is set on a cross-repository board, where it now routes nothing.\n"
            "      Declare a tracker per repository under `trackers` (ADR 0017) — see setup-handoff\n"
            "      SKILL.md, 'Per-repository trackers', and confirm each entry before writing it.\n")
    elif "projection" not in ext:
        sys.stderr.write(
            "note: the mirror now sends a summary (title, labels, Current state) by default.\n"
            "      Set external.projection to \"full\" to keep sending Context and Verify.\n")

# The DOCUMENT schema, which is the only thing that triggers a migration — distinct from the
# payload version beside it, which moves on every CLI bugfix (ADR 0003). Preserved when already
# set: an installer must never claim a board's documents were migrated when they were not. A board
# with no stamp at all is schema 0, and a FRESH board is stamped current because it has no legacy
# documents to migrate.
existing_schema = existing.get("schema")
if isinstance(existing_schema, int) and not isinstance(existing_schema, bool):
    cfg["schema"] = existing_schema
elif not any(os.scandir(os.path.dirname(dest))) or not [
    f for f in os.listdir(os.path.dirname(dest)) if f.endswith("-handoff.md")
]:
    cfg["schema"] = int(os.environ.get("SCHEMA_VERSION", "1"))

# `_generated` belongs to the cross-repo sync (the repo registry) and to this installer (the
# payload stamp). It is preserved wholesale rather than rebuilt, because this installer does not
# know the fleet — clobbering it here would silently un-resolve every cross-repo brief on the
# board until somebody happened to re-run the sync.
gen = existing.get("_generated")
gen = dict(gen) if isinstance(gen, dict) else {}
pv = os.environ.get("PAYLOAD_VERSION", "").strip()
if pv:
    gen["payloadVersion"] = pv
if gen:
    cfg["_generated"] = gen
if os.environ["TOPO"] != "cross-repo":
    cfg["repoName"] = os.environ.get("RN", "")
with open(dest, "w") as fh:
    json.dump(cfg, fh, indent=2, sort_keys=True)
    fh.write("\n")
PY
}

REPO="" TOOLS="" PRIMARY="none" TOPOLOGY="single-repo" BOARD_ARG="" MIGRATE="" ALLOW_VERIFY=0 IGNORE_TO="" LOCAL_BOARD=""
LOCAL_WIRING=0
# Vendor a full copy of the CLI onto the board (default) so a cold clone with nothing but bash
# works. --no-vendor-cli is for boards that are never cloned cold — chiefly this repo's own test
# fixtures, where a committed byte-copy of a 180 KB script is 15 files to re-sync on every bugfix
# and the exact drift the split was made to end.
VENDOR_CLI=1
# Roll a board (or the user-level CLI) BACKWARDS to what this checkout ships. Off by default: the
# guard exists because the rollback is otherwise silent, so the override has to be typed.
FORCE_DOWNGRADE=0
# GROUP_LIST, not GROUPS: `GROUPS` is a bash built-in (the user's gids), and assigning it here aborts
# the whole assignment line, leaving later vars unset under `set -u`.
GROUP="" GROUP_LIST="" LAYOUT="" BOARD_ONLY="" BOARD_REMOTE="" MIRROR_WORKFLOW=0
REPO_ID=""
# GROUP_LIST_SET/LAYOUT_SET: whether --groups/--layout were PASSED at all (any value, including
# an explicit empty string), as distinct from not passed. write_board_config needs this to tell
# "override with empty" (flag passed as "") apart from "leave alone" (flag absent) — a plain
# ${VAR:-} check on GROUP_LIST/LAYOUT can't make that distinction since both collapse to "".
GROUP_LIST_SET="" LAYOUT_SET=""
[ $# -gt 0 ] || die "usage: setup-handoff.sh <repo> --tools <list> --primary <tool|none> [--force-downgrade] [opts] | --board-only <path> [--groups <csv>] [--layout ...] [--remote <url>]"
# --board-only is a distinct mode (no <repo> positional): scaffold a standalone board and exit.
if [ "$1" = "--board-only" ]; then
  BOARD_ONLY="${2:-}"
  [ -n "$BOARD_ONLY" ] || die "--board-only needs a path"
  shift 2
else
  REPO="$1"
  shift
fi
while [ $# -gt 0 ]; do
  case "$1" in
    --tools)
      require_value --tools "$#" "${2:-}"
      TOOLS="${2:-}"
      shift 2
      ;;
    --primary)
      require_value --primary "$#" "${2:-}"
      PRIMARY="${2:-none}"
      shift 2
      ;;
    --topology)
      require_value --topology "$#" "${2:-}"
      TOPOLOGY="${2:-single-repo}"
      shift 2
      ;;
    --handoff-dir)
      require_value --handoff-dir "$#" "${2:-}"
      BOARD_ARG="${2:-}"
      shift 2
      ;;
    --no-vendor-cli)
      VENDOR_CLI=0
      shift
      ;;
    --local-wiring)
      LOCAL_WIRING=1
      shift
      ;;
    --local-board)
      require_value --local-board "$#" "${2:-}"
      LOCAL_BOARD="${2:-}"
      shift 2
      ;;
    --ignore)
      require_value --ignore "$#" "${2:-}"
      IGNORE_TO="${2:-}"
      case "$IGNORE_TO" in exclude | gitignore) ;; *) die "--ignore takes exclude or gitignore, got: $IGNORE_TO" ;; esac
      shift 2
      ;;
    --force-downgrade)
      FORCE_DOWNGRADE=1
      shift
      ;;
    --group)
      require_value --group "$#" "${2:-}"
      GROUP="${2:-}"
      shift 2
      ;;
    --repo-id)
      require_value --repo-id "$#" "${2:-}"
      REPO_ID="${2:-}"
      shift 2
      ;;
    --groups)
      require_value --groups "$#" "${2:-}"
      GROUP_LIST="${2:-}"
      GROUP_LIST_SET=1
      shift 2
      ;;
    --layout)
      require_value --layout "$#" "${2:-}"
      LAYOUT="${2:-}"
      LAYOUT_SET=1
      shift 2
      ;;
    --migrate)
      require_value --migrate "$#" "${2:-}"
      MIGRATE="${2:-}"
      shift 2
      ;;
    --remote)
      require_value --remote "$#" "${2:-}"
      BOARD_REMOTE="${2:-}"
      shift 2
      ;;
    --allow-verify-cmd)
      ALLOW_VERIFY=1
      shift
      ;;
    --with-mirror-workflow)
      MIRROR_WORKFLOW=1
      shift
      ;;
    *) die "unknown arg: $1" ;;
  esac
done
[ -n "$LAYOUT" ] && { case "$LAYOUT" in subfolder | prefix) ;; *) die "bad --layout: $LAYOUT (use subfolder|prefix)" ;; esac; }

# --- what needs ignoring (ADR 0010) ------------------------------------------------------
# Suggest, never write silently. Whether a board or a local config is private is the developer's
# call, and .gitignore is committed — so a rule is written only where --ignore says: `exclude`
# (.git/info/exclude, this clone only — preferred for a per-user choice) or `gitignore` (the team).
# ignore-needs.sh is the one list verify-setup-handoff.sh reports from too.
# Appends LINE on a line of its own: a file whose last line lacks a newline would fuse the two into
# one rule that matches nothing. Mirrors handoff_append_line in the payload's config.sh, which this
# installer does not source.
append_line() { # file line
  if [ -s "$1" ] && [ "$(tail -c 1 "$1" | wc -l | tr -d ' ')" = 0 ]; then
    printf '\n' >> "$1"
  fi
  printf '%s\n' "$2" >> "$1"
}

apply_ignore_needs() { # repo board
  local _nid _nrepo _nrel _nmsg _nfile
  while IFS=$'\t' read -r _nid _nrepo _nrel _nmsg; do
    [ -n "$_nid" ] || continue
    if [ -z "$IGNORE_TO" ]; then
      echo "setup-handoff: $_nmsg"
      echo "  Nothing written. Re-run with --ignore exclude (only this clone) or --ignore gitignore (the whole team) to add '$_nrel' in $_nrepo."
      continue
    fi
    if [ "$IGNORE_TO" = exclude ]; then
      _nfile="$(git -C "$_nrepo" rev-parse --git-path info/exclude 2> /dev/null)"
      case "$_nfile" in /*) ;; *) _nfile="$_nrepo/$_nfile" ;; esac
      mkdir -p "$(dirname "$_nfile")"
    else
      _nfile="$_nrepo/.gitignore"
    fi
    if ! grep -qxF "$_nrel" "$_nfile" 2> /dev/null; then
      append_line "$_nfile" "$_nrel"
      echo "setup-handoff: ignored '$_nrel' in $_nfile (--ignore $IGNORE_TO)"
    fi
  done < <(bash "$SKILL_DIR/scripts/ignore-needs.sh" "$1" "$2" 2> /dev/null)
}

# Legacy config names are READ (see config.sh) but no longer WRITTEN. Once the consolidated file
# exists, the old one is renamed aside rather than deleted: nothing here removes a file a user may
# have hand-edited, and a `.superseded` suffix is both obvious and reversible. Readers ignore it.
supersede_legacy() { # path reason
  local f="$1" why="$2"
  [ -f "$f" ] || return 0
  mv "$f" "$f.superseded" 2> /dev/null || return 0
  echo "setup-handoff: $why — renamed $(basename "$f") to $(basename "$f").superseded (safe to delete)"
}

# Fold a legacy shell `config` into handoff.json. Both install paths call it before
# write_board_config, which seeds only from config.json/handoff.json — skipping it drops the
# groups, layout and ttl the shell file held. The caller renames the old file aside with
# supersede_legacy only after handoff.json is written, so a half-finished install cannot strand a
# board with no config at all.
migrate_legacy_shell_config() { # board-dir
  if [ -f "$1/config" ] && [ ! -f "$1/handoff.json" ] && [ ! -f "$1/config.json" ]; then
    echo "Migrating legacy shell config -> handoff.json in $1"
    python3 -I - "$1/config" "$1/handoff.json" << 'PY'
import json, sys
MAP = {"TOPOLOGY": "topology", "REPO_NAME": "repoName", "HANDOFF_GROUPS": "groups",
       "HANDOFF_GROUP_LAYOUT": "groupLayout", "HANDOFF_TTL_HOURS": "ttlHours",
       "HANDOFF_ALLOW_VERIFY_CMD": "allowVerifyCmd"}
cfg = {}
with open(sys.argv[1]) as fh:
    for line in fh:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        key = key.strip()
        if key in MAP:
            cfg[MAP[key]] = val.strip().strip('"').strip("'")
cfg["groups"] = [g for g in str(cfg.get("groups", "")).split(",") if g]
cfg["ttlHours"] = int(cfg.get("ttlHours") or 4)
cfg["allowVerifyCmd"] = str(cfg.get("allowVerifyCmd", "0")) == "1"
cfg.setdefault("topology", "single-repo")
cfg.setdefault("groupLayout", "")
with open(sys.argv[2], "w") as fh:
    json.dump(cfg, fh, indent=2, sort_keys=True)
    fh.write("\n")
PY
  fi
}

# --- the board's own git substrate (ADR 0002) -------------------------------------------
# A STANDALONE shared board is git-initialised non-optionally. It is the board of record: it holds
# documents that exist nowhere else, and one that was never a repository has no history, no blame,
# and no recovery — a board in exactly that state was found holding 193 irreplaceable documents.
# A nested board is left alone; its history belongs to the repo that contains it.
#
# The remote is what makes it SHARED rather than merely versioned, and the two are worth telling
# apart out loud: a versioned board still coordinates exactly one machine.
board_write_gitignore() { # board-dir
  local b="$1" gi="$b/.gitignore" t
  t="$(mktemp)" || return 0
  # `.locks/` is ephemeral machine state on a local-only board and shared state of record on a
  # remote-backed one, so the rule is derived from the remote rather than assumed. Rewritten on
  # every run, because a board that gains a remote later must stop ignoring its leases — the CLI
  # repairs the same file on the claim path for a board that gains one between installs.
  [ -f "$gi" ] && grep -vxF -e '.locks/' -e '.locations.json' "$gi" > "$t"
  if [ -z "$(git -C "$b" remote 2> /dev/null)" ]; then
    printf '.locks/\n' >> "$t"
  fi
  # The repo-location cache (ADR 0010) is one disk's truth on every board, remote or not.
  printf '.locations.json\n' >> "$t"
  if [ -s "$t" ] || [ -f "$gi" ]; then
    cmp -s "$t" "$gi" 2> /dev/null || cat "$t" > "$gi"
  fi
  rm -f "$t"
}

# Clone-if-absent, so a teammate who runs the sync ends up on the SAME board rather than a fresh
# empty one. That second board is not merely redundant: its history is unrelated to the real one, so
# its first push is rejected as a non-fast-forward, and the obvious "fix" — forcing it — erases the
# board everyone else is using. Bootstrapping is what stops that from ever being the situation.
board_bootstrap() { # board-dir remote-url
  local b="$1" url="$2" top
  [ -n "$url" ] || return 0
  top="$(git -C "$b" rev-parse --show-toplevel 2> /dev/null || true)"
  if [ -n "$top" ] && [ "$(cd "$top" 2> /dev/null && pwd -P)" = "$(cd "$b" 2> /dev/null && pwd -P)" ]; then
    return 0 # the board is already here and already a repository
  fi
  # Only into an absent or empty directory. Cloning over an existing board is a merge decision, and
  # a merge decision is a repair job — not something an installer gets to make on its own.
  if [ -d "$b" ] && [ -n "$(ls -A "$b" 2> /dev/null)" ]; then
    echo "setup-handoff: $b already holds files but is not a git repository — not cloning $url over it."
    echo "  Move it aside, or clone the board yourself and re-run."
    return 0
  fi
  mkdir -p "$(dirname "$b")"
  if git clone --quiet "$url" "$b" 2> /dev/null; then
    echo "setup-handoff: cloned the board from $url into $b"
  else
    echo "setup-handoff: could not clone $url — scaffolding a new board at $b instead."
    echo "  If that remote already holds a board, sort this out BEFORE pushing: two unrelated"
    echo "  histories cannot merge, and forcing one over the other erases the board."
  fi
}

# The board's own machinery has to be IN the board's history, or it is not really there. A board
# scaffolded and left uncommitted looks fine locally and is empty to everyone who clones it; worse,
# it has no commits at all, so its branch is unborn and the first `claim` reports something
# confusing about HEAD instead of doing its job.
#
# Only the files this installer just wrote. Documents are not swept in: someone may have one open,
# and committing it under an install's message would be both a lie and a surprise. That includes
# anything already STAGED on the board, so the guard and the commit both name our paths — a bare
# `git commit` takes the whole index, and once committed a stale workflow someone had staged under
# this message. Their staged work is left staged.
board_commit_payload() { # board-dir
  local b="$1" f
  local ours=()
  for f in handoff README.md handoff.json .gitignore scripts templates; do
    [ -e "$b/$f" ] && git -C "$b" add -- "$b/$f" 2> /dev/null && ours+=("$f")
  done
  [ ${#ours[@]} -gt 0 ] || return 0
  git -C "$b" diff --cached --quiet -- "${ours[@]}" 2> /dev/null && return 0 # nothing of ours changed
  git -C "$b" commit --quiet -m "build(setup): install board machinery" -- "${ours[@]}" 2> /dev/null || {
    echo "setup-handoff: could not commit the board machinery in $b (is git identity configured?)"
    return 0
  }
  echo "setup-handoff: committed the board machinery"
  [ -n "$(git -C "$b" remote 2> /dev/null)" ] || return 0
  # Best effort. An unreachable remote at install time is normal (offline, or the remote is not
  # created yet); the board is committed either way and the next claim pushes.
  git -C "$b" push --quiet -u "$(git -C "$b" remote | head -1)" HEAD 2> /dev/null \
    && echo "setup-handoff: pushed the board to its remote" \
    || echo "setup-handoff: the board is committed but not pushed — push it when the remote is reachable."
}

board_ensure_git() { # board-dir [remote-url]
  local b="$1" url="${2:-}" top
  top="$(git -C "$b" rev-parse --show-toplevel 2> /dev/null || true)"
  # Physical paths on both sides: git reports the physical toplevel (see the CLI's board_is_repo).
  if [ -z "$top" ] || [ "$(cd "$top" 2> /dev/null && pwd -P)" != "$(cd "$b" && pwd -P)" ]; then
    # Either nothing above it is a repository, or the repository above it is somebody else's —
    # a board owned by no repo must own itself, not borrow a parent's history and remote.
    git -C "$b" init --quiet || die "could not git init the board at $b"
    echo "setup-handoff: git-initialised the board at $b (the board of record needs history)"
  fi
  if [ -n "$url" ] && [ -z "$(git -C "$b" remote 2> /dev/null)" ]; then
    git -C "$b" remote add origin "$url" \
      && echo "setup-handoff: added remote origin $url"
  fi
  board_write_gitignore "$b"
  board_commit_payload "$b"
  if [ -z "$(git -C "$b" remote 2> /dev/null)" ]; then
    echo "setup-handoff: this board has NO REMOTE — it is versioned, but still reaches one machine."
    echo "  Leases stay machine-local until it has one:"
    echo "    git -C $b remote add origin <url> && git -C $b push -u origin HEAD"
  fi
}

# --- the mirror workflow (ADR 0011, ADR 0014) --------------------------------------------
# On request only. A workflow committed to a board that cannot run it is worse than none: it reads
# as working automation, and nobody looks again until the drift it was meant to surface is stale.
# So every precondition is checked and a failure REFUSES rather than writing a file that cannot work.
#
# The workflow lives at the board's REPOSITORY root, which is not always the board directory: a
# board at .agents/handoff inside a project has its repo root two levels up, and .github/workflows
# is only read there. The rendered job cds into the board from wherever that is.
install_mirror_workflow() { # board-dir
  local b="$1" top rel branch sections repo tracker token_expr token_note dest tmp
  command -v python3 > /dev/null 2>&1 || die "--with-mirror-workflow needs python3 to read the board's config"
  top="$(git -C "$b" rev-parse --show-toplevel 2> /dev/null)" \
    || die "--with-mirror-workflow: $b is not in a git repository, so no workflow could ever run for it"
  # A GitHub remote specifically: the workflow is GitHub Actions, and a board on another host would
  # get a file its forge never reads.
  local url
  url="$(git -C "$b" remote get-url origin 2> /dev/null || true)"
  case "$url" in
    *github.com[:/]*) ;;
    "") die "--with-mirror-workflow: the board at $b has no 'origin' remote. Give it a GitHub home first, then re-run." ;;
    *) die "--with-mirror-workflow: the board's remote is not on github.com ($url), so a GitHub Actions workflow cannot run for it." ;;
  esac
  branch="$(git -C "$b" symbolic-ref --quiet --short HEAD 2> /dev/null || true)"
  [ -n "$branch" ] || die "--with-mirror-workflow: the board is in detached HEAD; check out its branch first"
  # Sections, and the tracker, read from the board's own committed config — never guessed, and never
  # taken from flags, so the file cannot claim a section the board does not host.
  sections="$(
    python3 -I - "$b/handoff.json" << 'PY'
import json, sys
try:
    cfg = json.load(open(sys.argv[1]))
except Exception:
    sys.exit(0)
g = cfg.get("groups") or []
if isinstance(g, dict):
    g = sorted(g)
print(" ".join(str(x) for x in g))
PY
  )"
  # Every issue tracker the board declares (ADR 0017), or its single pre-0017 `external` one. The
  # workflow itself needs no list — `./handoff mirror` walks the trackers on its own — but the token
  # decision below does: a job may only rely on GITHUB_TOKEN when every tracker is this repository.
  tracker="$(
    python3 -I - "$b/handoff.json" << 'PY'
import json, sys
try:
    cfg = json.load(open(sys.argv[1]))
except Exception:
    sys.exit(0)
repos = [e.get("repo") for e in (cfg.get("trackers") or {}).values()
         if isinstance(e, dict) and e.get("kind") == "issues" and e.get("repo")]
if not repos and isinstance(cfg.get("external"), dict) and cfg["external"].get("repo"):
    repos = [cfg["external"]["repo"]]
print(" ".join(sorted(set(repos))))
PY
  )"
  [ -n "$tracker" ] || die "--with-mirror-workflow: this board declares no external tracker (no trackers with a repo, and no external.repo, in handoff.json), so there is nothing for the workflow to mirror into."
  # A flat board hosts exactly one unnamed section. The loop still runs once, so the rendered file
  # is the same shape either way and there is no second code path to keep correct.
  [ -n "$sections" ] || sections=""
  repo="$(printf '%s' "$url" | sed -e 's#.*github\.com[:/]##' -e 's#\.git$##')"
  # ADR 0011: GITHUB_TOKEN already carries issues:write for the repository the workflow runs in, so
  # a board that mirrors into ITSELF needs no secret at all. Any other tracker needs one, and only
  # its NAME is written here — never a value, in this file or any other.
  if [ "$tracker" = "$repo" ]; then
    token_expr='${{ secrets.GITHUB_TOKEN }}'
    token_note="The tracker is this workflow's own repository, so the built-in GITHUB_TOKEN suffices."
  else
    token_expr='${{ secrets.HANDOFF_TRACKER_TOKEN }}'
    token_note="The tracker(s) — $tracker — are not only this workflow's own repository, so set a repository secret named HANDOFF_TRACKER_TOKEN with issues:write on each of them. Only the name appears here."
  fi
  rel="$(python3 -I -c 'import os,sys; print(os.path.relpath(sys.argv[1], sys.argv[2]) or ".")' "$(cd "$b" && pwd -P)" "$(cd "$top" && pwd -P)")"
  dest="$top/.github/workflows/handoff-mirror.yml"
  mkdir -p "$(dirname "$dest")"
  tmp="$(mktemp)" || die "mktemp failed"
  # Substitution by python, not sed: the token expression contains ${{ }} and the note contains
  # arbitrary text, both of which sed would happily mangle into something that still parses as YAML.
  python3 -I - "$ASSETS/mirror-workflow.yml" "$tmp" "$branch" "$sections" "$rel" "$token_expr" "$token_note" << 'PY'
import io, sys
src, dst, branch, sections, rel, token_expr, token_note = sys.argv[1:8]
t = io.open(src, encoding="utf-8").read()
for k, v in (("__BRANCH__", branch), ("__SECTIONS__", sections), ("__BOARD_PATH__", rel),
             ("__TOKEN_EXPR__", token_expr), ("__TOKEN_NOTE__", token_note)):
    t = t.replace(k, v)
io.open(dst, "w", encoding="utf-8").write(t)
PY
  install_file "$tmp" "$dest"
  rm -f "$tmp"
  echo "setup-handoff: installed the mirror workflow at ${dest#"$top"/}"
  echo "  runs on push to '$branch' and on demand, once per section: ${sections:-(the flat board)}"
  echo "  mirrors into $tracker using ${token_expr##*secrets.}" | sed 's/ }}$//'
  [ "$tracker" = "$repo" ] || echo "  ACTION NEEDED: set the repository secret HANDOFF_TRACKER_TOKEN (issues:write on $tracker) — the workflow cannot run without it."
}

# The workflow's own header says "re-run it to update this file", so a re-run must: a workflow an
# earlier run installed IS the opt-in, and re-rendering it is how a board picks up a template fix.
# Without this, a payload upgrade lifts the CLI and leaves the workflow behind — the CLI began
# refusing shallow boards while every installed workflow still checked out shallow, and each mirror
# run failed for two weeks. Only an explicit request may fail the run: a refresh the board no
# longer supports (its tracker or remote gone since) keeps the old file and says so.
mirror_workflow_step() { # board-dir
  local b="$1" top
  if [ "$MIRROR_WORKFLOW" = 1 ]; then
    install_mirror_workflow "$b"
    return
  fi
  top="$(git -C "$b" rev-parse --show-toplevel 2> /dev/null)" || return 0
  [ -f "$top/.github/workflows/handoff-mirror.yml" ] || return 0
  (install_mirror_workflow "$b") \
    || echo "setup-handoff: warning — could not refresh the existing mirror workflow (above); left it as it was" >&2
}

# --- --board-only: scaffold a standalone shared board, owned by no repo -----------------
# Copies the payload + writes a cross-repo config (with any group facts), then exits. No per-tool
# wiring, no AGENTS.md edit, no git/AGENTS.md precondition — the board is a plain directory the
# cross-repo sync stands up before it wires the member repositories that point at it. Idempotent.
if [ -n "$BOARD_ONLY" ]; then
  case "$BOARD_ONLY" in /*) HDEST="$BOARD_ONLY" ;; *) HDEST="$(pwd)/$BOARD_ONLY" ;; esac
  # ADR 0018, before anything is written: --remote names the board's home, or a re-run finds one
  # already configured at $HDEST (joining/re-installing an existing board).
  setup_board_visibility_gate "${BOARD_REMOTE:-$(setup_own_remote "$HDEST")}"
  # --board-only always scaffolds a dedicated board (its own repository) — every install through
  # this branch qualifies for the note; the argument only needs to be non-empty.
  note_host_account "dedicated"
  # Before anything is written: if a remote is declared and no board is here yet, this machine is
  # JOINING an existing board, not creating one. The payload install below is byte-comparing and
  # idempotent, so it lands cleanly on top of whatever the clone brought.
  board_bootstrap "$HDEST" "$BOARD_REMOTE"
  mkdir -p "$HDEST/scripts" "$HDEST/templates" "$HDEST/archive" "$HDEST/briefs"
  install_cli "$HDEST"
  install_file "$PAYLOAD/hooks.sh" "$HDEST/scripts/hooks.sh"
  install_file "$PAYLOAD/tracker-github.sh" "$HDEST/scripts/tracker-github.sh" # ADR 0011 adapter
  install_file "$PAYLOAD/config.sh" "$HDEST/scripts/config.sh"
  install_file "$PAYLOAD/README.md" "$HDEST/README.md"
  install_file "$ASSETS/handoff-doc-template.md" "$HDEST/templates/handoff-doc-template.md"
  install_file "$ASSETS/handoff-standalone-template.md" "$HDEST/templates/handoff-standalone-template.md"
  install_file "$ASSETS/handoff-orchestrator-template.md" "$HDEST/templates/handoff-orchestrator-template.md"
  install_file "$ASSETS/handoff-brief-template.md" "$HDEST/templates/handoff-brief-template.md"
  chmod +x "$HDEST/scripts/hooks.sh"
  migrate_legacy_shell_config "$HDEST"
  write_board_config "$HDEST/handoff.json" cross-repo ""
  supersede_legacy "$HDEST/config.json" "board config now lives in handoff.json"
  supersede_legacy "$HDEST/.version" "the payload stamp now lives in handoff.json"
  supersede_legacy "$HDEST/config" "the legacy shell config was folded into handoff.json"
  board_ensure_git "$HDEST" "$BOARD_REMOTE"
  # After the board exists and has its remote: the workflow's every precondition is read from that
  # finished state, so it cannot be rendered against a board that is still half-written.
  mirror_workflow_step "$HDEST"
  echo "setup-handoff: scaffolded standalone board at $HDEST (topology=cross-repo${GROUP_LIST:+, groups=$GROUP_LIST}${LAYOUT:+, layout=$LAYOUT})"
  exit 0
fi

# --- preconditions --------------------------------------------------------------------
REPO="$(cd "$REPO" 2> /dev/null && git rev-parse --show-toplevel 2> /dev/null)" \
  || die "not a git working tree: refusing to install (run initial-project first)"

# --- a developer's own board (ADR 0011) ---------------------------------------------------
# There is no board role in config. A board someone keeps for themselves is an ordinary board, and
# choosing it for this checkout is recorded in .agents/handoff.local.json — never in the committed
# handoff.json, where it would become the whole team's board. A distinct mode: it records the
# choice, suggests the ignore rules it needs, and exits without rewiring anything. The board must
# already exist; creating one is --board-only's job, and guessing a location here would be exactly
# the silent pick ADR 0010 rules out.
if [ -n "$LOCAL_BOARD" ]; then
  case "$LOCAL_BOARD" in /*) _lb_abs="$LOCAL_BOARD" ;; *) _lb_abs="$REPO/$LOCAL_BOARD" ;; esac
  [ -f "$_lb_abs/scripts/config.sh" ] || [ -f "$_lb_abs/config.sh" ] \
    || die "--local-board: $_lb_abs is not a handoff board. Create it first: setup-handoff.sh --board-only $_lb_abs"
  # ADR 0022 — handoff.local.json's board outranks the committed one, so recording a developer's own
  # board here moves every claim in this checkout onto it, where the team does not look. Say so
  # before writing. A warning, not a refusal: taking one checkout off the team board can be meant.
  _team=""
  if [ -f "$REPO/.agents/handoff.json" ]; then
    _team="$(python3 -I -c 'import json, sys
try:
    d = json.load(open(sys.argv[1]))
except Exception:
    sys.exit(0)
v = (d.get("board") or d.get("boardPath") or "") if isinstance(d, dict) else ""
sys.stdout.write(v if isinstance(v, str) else "")' "$REPO/.agents/handoff.json")"
  fi
  [ -z "$_team" ] && [ -d "$REPO/.agents/handoff" ] && _team=".agents/handoff"
  if [ -n "$_team" ]; then
    case "$_team" in /*) _team_abs="$_team" ;; *) _team_abs="$REPO/$_team" ;; esac
    # Compare physical paths (a symlinked path is the same board); print the path as written.
    _team_real="$(cd "$_team_abs" 2> /dev/null && pwd -P || printf '%s' "$_team_abs")"
    _lb_real="$(cd "$_lb_abs" && pwd -P)"
    _team_abs="$(cd "$_team_abs" 2> /dev/null && pwd || printf '%s' "$_team_abs")"
    if [ "$_team_real" != "$_lb_real" ]; then
      # Mirrors board_origin_norm in the payload CLI: the CONFIGURED url of the FIRST remote, not
      # `remote get-url`, which applies url.*.insteadOf and would print a key the CLI never uses.
      _lb_name="$(git -C "$_lb_abs" remote 2> /dev/null | head -1)"
      _lb_url=""
      [ -n "$_lb_name" ] && _lb_url="$(git -C "$_lb_abs" config --get "remote.$_lb_name.url" 2> /dev/null || true)"
      _lb_remote="$(setup_origin_norm "$_lb_url")"
      # A key that is not exactly host/owner/repo would never match, so name the shape instead.
      case "$_lb_remote" in */*/*/*) _lb_remote="" ;; */*/*) ;; *) _lb_remote="" ;; esac
      echo "setup-handoff: this checkout claims on $_team_abs today. Recording $LOCAL_BOARD as its board"
      echo "  moves every claim, list and hook here onto it, where the rest of the team does not look."
      echo "  To keep claiming on the team board and still reach $LOCAL_BOARD, record your own board in the boards map instead —"
      echo "  in .agents/handoff.local.json, \"boards\": { \"${_lb_remote:-<its host/owner/repo>}\": \"$_lb_abs\" } (ADR 0022)."
    fi
  fi
  python3 -I -c 'import json, os, sys
path, board, group = sys.argv[1], sys.argv[2], sys.argv[3]
cfg = {}
if os.path.isfile(path):
    try:
        loaded = json.load(open(path))
    except (ValueError, OSError):
        sys.exit("setup-handoff: %s is not valid JSON — fix or remove it, then re-run" % path)
    if isinstance(loaded, dict):
        cfg = loaded
cfg["board"] = board
if group:
    cfg["group"] = group
os.makedirs(os.path.dirname(path), exist_ok=True)
with open(path, "w") as fh:
    json.dump(dict(sorted(cfg.items())), fh, indent=2)
    fh.write("\n")' "$REPO/.agents/handoff.local.json" "$LOCAL_BOARD" "$GROUP" || exit 1
  echo "setup-handoff: recorded board '$LOCAL_BOARD'${GROUP:+ (section $GROUP)} for this checkout in .agents/handoff.local.json — nothing committed changed."
  apply_ignore_needs "$REPO" "$_lb_abs"
  exit 0
fi
[ -f "$REPO/AGENTS.md" ] || die "no AGENTS.md at repo root — run initial-project first; not fabricating it here"
case "$TOPOLOGY" in single-repo | cross-repo) ;; *) die "bad --topology: $TOPOLOGY" ;; esac

# --- preflight: hard enforcement needs python3 ----------------------------------------
# The primary tool's deny gate parses the hook payload with python3. Refuse to designate
# a hard-enforcement primary unless python3 is present, so breakage is caught NOW, not
# silently at runtime. (Non-primary/advisory wiring has no deny, so it is exempt.)
if [ "$PRIMARY" != "none" ]; then
  command -v python3 > /dev/null 2>&1 \
    || die "primary tool '$PRIMARY' needs python3 for the enforcement gate, and python3 is not on PATH. Install python3, or re-run with --primary none for advisory-only wiring."
fi

# --- resolve the handoff dir + the path tools use to reach hooks.sh --------------------
if [ "$TOPOLOGY" = "cross-repo" ]; then
  [ -n "$BOARD_ARG" ] || BOARD_ARG="$(cd "$REPO/.." && pwd)/.agents/handoff"
  case "$BOARD_ARG" in /*) ;; *) BOARD_ARG="$(cd "$REPO/$BOARD_ARG" 2> /dev/null && pwd || echo "$REPO/$BOARD_ARG")" ;; esac
  HDEST="$BOARD_ARG"
  # path recorded in tool configs, relative to the repo when possible
  HDPATH="$(python3 -I -c 'import os,sys; print(os.path.relpath(sys.argv[1], sys.argv[2]))' "$HDEST" "$REPO" 2> /dev/null || echo "$HDEST")"
else
  # single-repo (repo-level board). Location is configurable via --handoff-dir, but must live
  # INSIDE the repo (a shared parent dir is what --topology cross-repo is for).
  if [ -n "$BOARD_ARG" ]; then
    HDPATH="${BOARD_ARG#./}"
    HDPATH="${HDPATH%/}"
    case "$HDPATH" in
      /*) die "single-repo --handoff-dir must be a path inside the repo (e.g. .claude/handoff), got absolute: $BOARD_ARG — use --topology cross-repo for a shared parent dir" ;;
      "" | ../* | */../*) die "single-repo --handoff-dir must be inside the repo, got: $BOARD_ARG" ;;
    esac
    HDEST="$REPO/$HDPATH"
  else
    HDEST="$REPO/.agents/handoff"
    HDPATH=".agents/handoff"
  fi
fi

# --- optional migration from a legacy install -----------------------------------------
# Preserve docs, archive/, and history (git mv when possible), then re-point config below.
if [ -n "$MIGRATE" ]; then
  LEGACY="$MIGRATE"
  case "$LEGACY" in /*) ;; *) LEGACY="$REPO/$LEGACY" ;; esac
  [ -d "$LEGACY" ] || die "--migrate: no such legacy dir: $LEGACY"
  [ "$(cd "$LEGACY" && pwd)" = "$HDEST" ] && MIGRATE="" # already at the generic path
fi
if [ -n "$MIGRATE" ]; then
  echo "Migrating legacy handoff install: $LEGACY -> $HDEST"
  mkdir -p "$HDEST/archive"
  LEGREL="${LEGACY#$REPO/}"
  case "$HDEST" in "$REPO"/*) DEST_IN_REPO=1 ;; *) DEST_IN_REPO=0 ;; esac
  move_doc() { # src destdir — git mv (history) when both sides are in-repo, else copy
    local src="$1" dd="$2"
    [ -e "$src" ] || return 0
    if [ "$DEST_IN_REPO" = 1 ] && [ -n "$(git -C "$REPO" ls-files "$src" 2> /dev/null)" ]; then
      git -C "$REPO" mv "$src" "$dd/" 2> /dev/null || cp "$src" "$dd/"
    else
      cp "$src" "$dd/"
    fi
  }
  # durable docs + archive only — NEVER the ephemeral, machine-local .locks
  for f in "$LEGACY"/*.md; do move_doc "$f" "$HDEST"; done
  for a in "$LEGACY"/archive/*.md; do move_doc "$a" "$HDEST/archive"; done
  # de-register the legacy dir from the repo (removes tracked files from index + worktree)
  [ -n "$(git -C "$REPO" ls-files "$LEGREL" 2> /dev/null)" ] \
    && git -C "$REPO" rm -r -q --ignore-unmatch "$LEGREL" > /dev/null 2>&1 || true
  # relocate any leftover (untracked .locks, stray files) OUT of the repo — recoverable, not deleted
  [ -d "$LEGACY" ] && mv "$LEGACY" "${TMPDIR:-/tmp}/handoff-migrated-$$-$(basename "$LEGACY")" 2> /dev/null || true
fi

# --- migrate a FLAT board to the scripts/ + templates/ layout --------------------------
# Boards installed before the restructure keep machinery next to the docs. Move it into place
# before installing, so the payload copy below lands in one location instead of two. Docs, README,
# INDEX, config, archive/ and .locks/ all stay at the board root — only machinery moves. Uses git mv
# when the file is tracked so history follows the rename; the hook commands in each tool's settings
# are rewritten by merge-hooks.py further down (it recognizes both the old and new marker).
migrate_file() { # src dest
  [ -f "$1" ] || return 0
  [ -f "$2" ] && return 0 # already migrated; the payload install below refreshes it
  git -C "$REPO" mv -f "$1" "$2" > /dev/null 2>&1 || mv -f "$1" "$2"
}
if [ -f "$HDEST/hooks.sh" ] || [ -f "$HDEST/handoff-doc-template.md" ]; then
  echo "Migrating flat handoff layout -> scripts/ + templates/ in $HDEST"
  mkdir -p "$HDEST/scripts" "$HDEST/templates"
  migrate_file "$HDEST/hooks.sh" "$HDEST/scripts/hooks.sh"
  migrate_file "$HDEST/handoff-doc-template.md" "$HDEST/templates/handoff-doc-template.md"
  migrate_file "$HDEST/handoff-standalone-template.md" "$HDEST/templates/handoff-standalone-template.md"
  migrate_file "$HDEST/handoff-orchestrator-template.md" "$HDEST/templates/handoff-orchestrator-template.md"
  migrate_file "$HDEST/handoff-brief-template.md" "$HDEST/templates/handoff-brief-template.md"
fi

# --- migrate a legacy shell config to JSON ---------------------------------------------
migrate_legacy_shell_config "$HDEST"

# --- ADR 0018: the board's own remote, before any of the payload below is written ------
# Only when $HDEST is already its own repository (a dedicated board on a re-run). The common
# single-repo case nests the board inside $REPO, whose remote is not the board's to judge.
setup_board_visibility_gate "$(setup_own_remote "$HDEST")"
# Dedicated here means either signal: an existing board that already has its own remote (a
# re-run/join), or --remote naming one this install is about to give it.
note_host_account "${BOARD_REMOTE:-$(setup_own_remote "$HDEST")}"

# --- install the payload --------------------------------------------------------------
mkdir -p "$HDEST/archive" "$HDEST/scripts" "$HDEST/templates" "$HDEST/briefs"
install_cli "$HDEST"
install_file "$PAYLOAD/hooks.sh" "$HDEST/scripts/hooks.sh"
install_file "$PAYLOAD/tracker-github.sh" "$HDEST/scripts/tracker-github.sh" # ADR 0011 adapter
install_file "$PAYLOAD/config.sh" "$HDEST/scripts/config.sh"
install_file "$PAYLOAD/README.md" "$HDEST/README.md"
install_file "$ASSETS/handoff-doc-template.md" "$HDEST/templates/handoff-doc-template.md"
install_file "$ASSETS/handoff-standalone-template.md" "$HDEST/templates/handoff-standalone-template.md"
install_file "$ASSETS/handoff-orchestrator-template.md" "$HDEST/templates/handoff-orchestrator-template.md"
install_file "$ASSETS/handoff-brief-template.md" "$HDEST/templates/handoff-brief-template.md"
# Payload stamp: what version of the board machinery this install carries. Committed with the
# payload so a teammate's checkout carries it too, and readable with `cat` — the hooks that read
# it may run on a machine with nothing but bash. An ABSENT .version means a pre-versioning
# install, not a corrupt one; readers treat the two the same and report "behind".

chmod +x "$HDEST/scripts/hooks.sh"

# config (committed): board-global facts only. See write_board_config (top) for why REPO_NAME is
# single-repo-only and how the group facts are recorded, and allowVerifyCmd is written as a JSON key.
REPO_NAME="$(basename "$REPO")"
write_board_config "$HDEST/handoff.json" "$TOPOLOGY" "$REPO_NAME"
supersede_legacy "$HDEST/config.json" "board config now lives in handoff.json"
supersede_legacy "$HDEST/.version" "the payload stamp now lives in handoff.json"
supersede_legacy "$HDEST/config" "the legacy shell config was folded into handoff.json"

# .locks is machine-local — never commit it. Only meaningful for a single-repo (in-repo) board;
# a cross-repo board is a SHARED dir outside the worktree (git ignore can't act on a ../ path) that
# owns its own .gitignore, so the consumer entry would be inert. Key on TOPOLOGY, not a path prefix:
# on the first install the shared board does not exist yet, so HDEST resolves to the non-canonical
# "$REPO/../handoff" — which would spuriously match a "$REPO"/* test.
if [ "$TOPOLOGY" != "cross-repo" ]; then
  GI="$REPO/.gitignore"
  LOCK_IGNORE="$HDPATH/.locks/"
  if ! grep -qxF "$LOCK_IGNORE" "$GI" 2> /dev/null; then
    append_line "$GI" "$LOCK_IGNORE"
  fi
elif [ "$LOCAL_WIRING" != 1 ] && [[ "$HDPATH" == ../* || "$HDPATH" == /* ]] \
  && [ -z "$(git -C "$REPO" ls-files -- .agents/handoff 2> /dev/null | head -1)" ]; then
  # ADR 0044: a teammate may clone the shared board inside this repo. The rule is the team's, not one
  # person's preference: the board is its own repository, so no member repo may ever commit it.
  # Read .gitignore itself: `git check-ignore` also accepts a rule that only this machine has.
  for _rule in .agents/handoff/ .agents/handoff.local.json; do
    grep -qxF "$_rule" "$REPO/.gitignore" 2> /dev/null || append_line "$REPO/.gitignore" "$_rule"
  done
fi

# --- per-tool hook wiring (python3 merge, non-clobbering) -----------------------------
render_and_merge() { # $1 = tool  $2 = is_primary(1|0)
  local tool="$1" primary="$2" cfg=""
  case "$tool" in
    claude)
      # --local-wiring: settings.local.json is claude's per-machine file and is gitignored by
      # convention, so hooks land there and nothing tracked changes.
      if [ "$LOCAL_WIRING" = 1 ]; then
        cfg="$REPO/.claude/settings.local.json"
      else
        cfg="$REPO/.claude/settings.json"
      fi
      mkdir -p "$REPO/.claude"
      ;;
    gemini | copilot | antigravity)
      # None of these tools has an uncommitted settings location. Writing their normal file would break
      # the promise the flag makes, and silently writing it is worse than not wiring them -- the
      # operator asked for nothing committed and would get two committed files.
      if [ "$LOCAL_WIRING" = 1 ]; then
        echo "  (skipping $tool: --local-wiring, and $tool has no uncommitted config location)" >&2
        return 0
      fi
      case "$tool" in
        gemini)
          cfg="$REPO/.gemini/settings.json"
          mkdir -p "$REPO/.gemini"
          ;;
        copilot)
          cfg="$REPO/.github/hooks/handoff.json"
          mkdir -p "$REPO/.github/hooks"
          ;;
        antigravity)
          # Named hooks: merge-hooks.py writes only the "handoff" entry; setup-graph-hooks owns
          # "graph-hooks" in the same file, and every other key is the user's.
          cfg="$REPO/.agents/hooks.json"
          mkdir -p "$REPO/.agents"
          ;;
      esac
      ;;
    *)
      echo "  (skipping unknown tool: $tool)" >&2
      return 0
      ;;
  esac
  # Cross-repo: these no longer get baked into the hook command itself (that would go stale on a
  # rename, invisible to anyone reading the board). Instead merge-hooks.py reads them as its live
  # source of truth for THIS repo's identity and writes it to .agents/handoff.config.json --
  # both for a fresh install (nothing to migrate yet) and to override a migrated legacy prefix
  # with what this run actually knows. Single-repo leaves HANDOFF_REPO empty, so merge-hooks.py
  # writes no repo config there and the command stays byte-identical to a pre-existing one.
  #
  # The identity is the member's AUDIENCE: the session banner keeps an open doc only when its
  # `audience` equals it. The folder's basename agrees with that only when a fleet named the folder
  # after its alias -- a repo registered as `acme-web` at ../workspace/web-client came out as
  # `web-client`, every doc filed to `acme-web` vanished from its banner, and nothing warned.
  # So: the sync's --repo-id, else the identity this repo already records (a manual re-run must not
  # undo what the sync wrote), else the basename on a first install with nothing better to go on.
  # "Records" means either file merge-hooks.py reads, in its precedence: .agents/handoff.json, then
  # the pre-consolidation .agents/handoff.config.json. Reading only the first fell through to the
  # basename on an old member repository, and that live value overwrote the one being carried over.
  local repo_id=""
  if [ "$TOPOLOGY" = "cross-repo" ]; then
    repo_id="$REPO_ID"
    [ -n "$repo_id" ] || repo_id="$(python3 -I -c 'import json,sys
for p in sys.argv[1:]:
    try: d = json.load(open(p))
    except Exception: continue
    r = d.get("repo") if isinstance(d, dict) else None
    if isinstance(r, str) and r:
        print(r)
        break' "$REPO/.agents/handoff.json" "$REPO/.agents/handoff.config.json" 2> /dev/null || true)"
    [ -n "$repo_id" ] || repo_id="$(basename "$REPO")"
  fi
  HANDOFF_TOOL="$tool" HANDOFF_PRIMARY="$primary" HANDOFF_REPO="$repo_id" HANDOFF_GROUP="$GROUP" \
    _HANDOFF_BOARD_REMOTE="$(setup_clone_url "${BOARD_REMOTE:-$(setup_written_remote "$HDEST")}")" \
    python3 "$SKILL_DIR/scripts/merge-hooks.py" "$cfg" --board "$HDPATH" --repo-root "$REPO" \
    && echo "  wired $tool ($([ "$primary" = 1 ] && echo 'hard enforcement' || echo advisory)): $cfg" \
    || echo "  WARN: could not wire $tool config: $cfg" >&2
}

# `read -r -a` into an EMPTY string leaves the array unset on bash 3.2 -- the default /bin/bash on
# macOS -- rather than zero-length, so a bare `"${TOOL_ARR[@]}"` under `set -u` aborts the whole
# install. Pre-initialising with `TOOL_ARR=()` does NOT help: the `read` runs afterwards and unsets
# it again. `${ARR[@]+"${ARR[@]}"}` expands to nothing when unset and to the quoted elements
# otherwise -- the same idiom tracker-github.sh already uses for its optional label array.
#
# Wiring NOTHING is the coherent reading of an empty list, not an error: TOOLS defaults to "" and
# PRIMARY to "none", and detect-handoff.sh prints `--migrate` and `--topology cross-repo` commands
# that carry no --tools at all. But it has to be said out loud, or the operator gets a board whose
# lease gate is off with no hint why.
IFS=',' read -r -a TOOL_ARR <<< "$TOOLS"
if [ -z "$TOOLS" ]; then
  echo "setup-handoff: no --tools given — wiring no tool configs. The board is installed, but"
  echo "  nothing enforces its leases in this repo yet. Re-run with --tools <list> --primary <tool|none>"
  echo "  to wire them (see the skill's Apply step for the list)."
fi
for t in ${TOOL_ARR[@]+"${TOOL_ARR[@]}"}; do
  [ -n "$t" ] || continue
  if [ "$t" = "$PRIMARY" ]; then render_and_merge "$t" 1; else render_and_merge "$t" 0; fi
done
# Gemini CLI is legacy (ADR 0032): consumer Gemini CLI no longer serves requests. Its wiring is kept
# for the tiers that still run it, but whoever maintains it is told to switch, once per run.
GEMINI_SEEN=no
for t in ${TOOL_ARR[@]+"${TOOL_ARR[@]}"}; do [ "$t" = gemini ] && GEMINI_SEEN=yes; done
[ -d "$REPO/.gemini" ] && GEMINI_SEEN=yes
[ "$GEMINI_SEEN" = yes ] && echo "! Gemini CLI is legacy — consumer Gemini CLI no longer serves requests. Switch to Antigravity: re-run with --tools antigravity in place of gemini." >&2

# --- VS Code chat hook source (ADR 0024) -----------------------------------------------
# VS Code chat runs the committed Claude-format hooks when claude is wired, and stops reading
# handoff.json there only while those cover it: every tool gets the soft hooks, but only the
# primary gets the hard ones, so a copilot primary keeps handoff.json on. Copilot CLI and the
# cloud agent keep handoff.json either way. Only handoff.json's own entry is touched.
VC_CLAUDE=no
VC_COPILOT=no
for t in ${TOOL_ARR[@]+"${TOOL_ARR[@]}"}; do
  [ "$t" = claude ] && VC_CLAUDE=yes
  [ "$t" = copilot ] && VC_COPILOT=yes
done
if [ "$LOCAL_WIRING" = 1 ]; then
  # Promised: nothing tracked changes. .vscode/settings.json usually is tracked.
  [ "$VC_CLAUDE" = yes ] \
    && echo "  VS Code chat: set \"chat.useClaudeHooks\": true in your user settings to run these hooks there"
else
  VC_COVERED=no
  [ "$VC_CLAUDE" = yes ] && [ "$VC_COPILOT" = yes ] && [ "$PRIMARY" != copilot ] && VC_COVERED=yes
  if ! python3 "$SKILL_DIR/scripts/vscode-hooks.py" --repo "$REPO" --copilot-file .github/hooks/handoff.json \
    --claude "$VC_CLAUDE" --covered "$VC_COVERED" --apply; then
    echo "  WARN: .vscode/settings.json is not plain JSON -- add the settings printed above by hand" >&2
  elif [ "$VC_CLAUDE" = yes ]; then
    echo "  VS Code chat: runs the Claude-format hooks$([ "$VC_COVERED" = yes ] && echo ', handoff.json off there' || true)"
  fi
fi

# cross-repo: grant the current repo read/exec access to the shared handoff dir via
# Claude's additionalDirectories (best-effort; only when claude is wired).
if [ "$TOPOLOGY" = "cross-repo" ] && printf '%s' "$TOOLS" | grep -q claude; then
  ADD_DIR_CFG="$REPO/.claude/settings.json"
  [ "$LOCAL_WIRING" = 1 ] && ADD_DIR_CFG="$REPO/.claude/settings.local.json"
  python3 "$SKILL_DIR/scripts/merge-hooks.py" "$ADD_DIR_CFG" --board "$HDPATH" --add-dir || true
fi

# --- AGENTS.md routing block (idempotent) ---------------------------------------------
# The asset carries a PLACEHOLDER_HANDOFF_DIR token (prettier-safe, unlike a __x__ markdown token);
# substitute the real board path so the block advertises the correct commands (e.g. ../.claude/handoff
# for a shared board, not .agents/handoff).
# The block declares itself "managed by setup-handoff", so refresh it on every run rather than
# only injecting when absent — an insert-only guard let the block drift from the asset forever
# (agents-block-drift-handoff). The splice replaces only the span between the markers and refuses
# on duplicated/unbalanced ones instead of clobbering the file.
if [ "$LOCAL_WIRING" = 1 ]; then
  echo "  (skipping the AGENTS.md routing block: --local-wiring)"
  echo "  agents in this repo learn the protocol from $HDPATH/README.md instead."
else
  python3 "$SKILL_DIR/scripts/splice-agents-block.py" \
    --file "$REPO/AGENTS.md" \
    --template "$ASSETS/agents-handoff.md" \
    --handoff-dir "$HDPATH" || exit 1
fi

# Record the choice where the verifier can read it, so a deliberately absent routing block is not
# reported as a broken install. Written on EVERY run, true or false: a stale `true` left behind by
# one run with the flag would keep excusing a genuinely missing block on every run without it.
python3 -I - "$REPO/.agents/handoff.json" "$LOCAL_WIRING" << 'PYEOF'
import json, os, sys

path, local = sys.argv[1], sys.argv[2] == "1"
cfg = {}
if os.path.isfile(path):
    try:
        with open(path) as fh:
            loaded = json.load(fh)
        if isinstance(loaded, dict):
            cfg = loaded
    except (ValueError, OSError):
        pass  # a hand-broken file must not fail the install
cfg["localWiring"] = local
os.makedirs(os.path.dirname(path), exist_ok=True)
with open(path, "w") as fh:
    json.dump(dict(sorted(cfg.items())), fh, indent=2)
    fh.write("\n")
PYEOF

# --- what needs ignoring (ADR 0010) ------------------------------------------------------
apply_ignore_needs "$REPO" "$HDEST"

# Last, on request or to refresh one already installed: every precondition it checks is read from
# the finished board.
mirror_workflow_step "$HDEST"

echo "setup-handoff: installed at $HDEST (topology=$TOPOLOGY, tools=${TOOLS:-none}, primary=$PRIMARY)"
