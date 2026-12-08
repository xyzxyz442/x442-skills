#!/usr/bin/env bash
# sync-cross-repo-handoff.sh — stand up a multi-group cross-repo handoff fleet from a manifest.
#
#   sync-cross-repo-handoff.sh --scope <dir> [--from <dir>] \
#       [--tools claude,copilot,antigravity] [--primary claude|none] [--dry-run] [--prune]
#
# Resolves the .handoff-repos.json cascade (resolve.py), then, reusing setup-handoff.sh:
#   1. scaffolds each distinct board as a STANDALONE board (--board-only), owned by no repo;
#  1b. projects the manifest into each board as repos.json, so the board's own CLI can resolve a
#      handoff's `audience` to a real repo (attested by that repo's root commit) instead of guessing;
#   2. wires each member repository to its board + section (cross-repo topology, --group);
#   3. splices the cross-repo-handoff AGENTS.md block into each member (render.py);
#   4. records a state ledger so --prune can report members that have left scope.
#
# Idempotent: setup-handoff and render.py compare before writing (render.py ignores table-cell
# padding a member's formatter adds), so a second run leaves every repo's `git status` clean.
# --dry-run prints the plan and writes nothing.
set -uo pipefail

SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RESOLVE="$SKILL_DIR/scripts/manifest/resolve.py"
RENDER="$SKILL_DIR/scripts/manifest/render.py"
REGISTRY="$SKILL_DIR/scripts/manifest/registry.py"
BLOCK_TMPL="$SKILL_DIR/assets/agents-cross-repo-handoff.md"
BLOCK_TMPL_FLAT="$SKILL_DIR/assets/agents-cross-repo-handoff-flat.md"
SETUP_HANDOFF="$(cd "$SKILL_DIR/../setup-handoff" 2> /dev/null && pwd)/scripts/setup-handoff.sh"

die() {
  echo "sync-cross-repo-handoff: $*" >&2
  exit 1
}
note() { echo "$*"; }

SCOPE="" FROM="" TOOLS="claude" PRIMARY="none" DRYRUN=0 PRUNE=0
while [ $# -gt 0 ]; do
  case "$1" in
    --scope)
      SCOPE="${2:-}"
      shift 2
      ;;
    --from)
      FROM="${2:-}"
      shift 2
      ;;
    --tools)
      TOOLS="${2:-}"
      shift 2
      ;;
    --primary)
      PRIMARY="${2:-none}"
      shift 2
      ;;
    --dry-run)
      DRYRUN=1
      shift
      ;;
    --prune)
      PRUNE=1
      shift
      ;;
    *) die "unknown arg: $1" ;;
  esac
done
[ -n "$SCOPE" ] || die "usage: sync-cross-repo-handoff.sh --scope <dir> [--from <dir>] [--tools ...] [--primary ...] [--dry-run] [--prune]"
[ -d "$SCOPE" ] || die "no such scope dir: $SCOPE"
[ -f "$SETUP_HANDOFF" ] || die "setup-handoff.sh not found at $SETUP_HANDOFF (is the setup-handoff skill present?)"
command -v python3 > /dev/null 2>&1 || die "python3 is required"
[ "$PRIMARY" != "none" ] && ! command -v python3 > /dev/null 2>&1 \
  && die "--primary $PRIMARY needs python3 for the enforcement gate"
[ -n "$FROM" ] || FROM="$SCOPE"

# --- resolve the cascade once; reuse the JSON for both the plan and the AGENTS.md render ----------
RESOLVED="$(mktemp)"
trap 'rm -f "$RESOLVED"' EXIT
python3 "$RESOLVE" --scope "$SCOPE" --from "$FROM" > "$RESOLVED"
# A member that is not on disk is `excluded`: reported, skipped below, and the rest of the fleet goes
# ahead (a typo in one entry must not block it). Anything in `errors` means the manifest itself is
# wrong — a bad layout, a board it would re-lay out — and a plan built on it would do the wrong thing,
# so nothing is planned, not even under --dry-run. No JSON at all means resolve.py itself crashed.
python3 -I - "$RESOLVED" << 'PY'
import json, sys
try:
    d = json.load(open(sys.argv[1]))
except ValueError:
    sys.exit(2)
for e in d.get("excluded", []):
    print(f"  [excluded] {e}", file=sys.stderr)
for e in d.get("errors", []):
    print(f"  [error] {e}", file=sys.stderr)
sys.exit(1 if d.get("errors") else 0)
PY
case $? in
  0) ;;
  1) die "the manifest has errors — fix them and re-run; nothing was planned or written" ;;
  *) die "resolve.py produced no resolution (see its output above); nothing was planned or written" ;;
esac
# surface warnings + shadow/tombstone reports
python3 -I - "$RESOLVED" << 'PY'
import json, sys
d = json.load(open(sys.argv[1]))
for w in d.get("warnings", []):
    print(f"  [warn] {w}")
for s in d.get("shadowed", []):
    print(f"  [shadow] group {s['group']} overridden by the {s['by_layer']} layer (was {s['was_layer']})")
for t in d.get("tombstones", []):
    print(f"  [tombstone] group {t['group']} removed by the {t['layer']} layer")
PY

# --- emit a shell-parseable plan (bash never parses JSON) -----------------------------------------
# BOARD<TAB>path<TAB>groups_csv<TAB>layout<TAB>remote
# MEMBER<TAB>group<TAB>board<TAB>board_groups_csv<TAB>layout<TAB>alias<TAB>audience<TAB>repo<TAB>exists<TAB>has_agents<TAB>wire
PLAN="$(
  python3 -I - "$RESOLVED" << 'PY'
import json, sys
d = json.load(open(sys.argv[1]))
boards = {b["path"]: b for b in d["boards"]}
for b in d["boards"]:
    print("\t".join(["BOARD", b["path"], ",".join(sorted(b["groups"])), d["layout"], b.get("remote", "")]))
for g in d["groups"]:
    bg = ",".join(sorted(boards[g["board"]]["groups"]))
    for m in g["members"]:
        print("\t".join([
            "MEMBER", g["group"], g["board"], bg, g["layout"], m["alias"], m["audience"],
            m["path"], "1" if m["exists"] else "0", "1" if m["has_agents_md"] else "0",
            "1" if m.get("wire", True) else "0",
        ]))
PY
)"

RC=0
# setup-handoff's section flags for a layout. A flat board has no sections, so both flags are passed
# EMPTY — an explicit clear, not an omission, which setup-handoff would read as "keep what is there".
# The plan carries the word "flat" rather than an empty column: `read` with a tab IFS collapses
# consecutive tabs, so an empty field would shift every column after it.
section_groups() { if [ "$1" = flat ]; then printf ''; else printf '%s' "$2"; fi; }
section_layout() { if [ "$1" = flat ]; then printf ''; else printf '%s' "$1"; fi; }

run() { # echo + run, or just echo under --dry-run
  if [ "$DRYRUN" = 1 ]; then
    # %q so an explicitly empty flag value (a flat board's --groups '') reads as passed, not missing
    note "  would: $(printf '%q ' "$@")"
  else
    "$@"
  fi
}

# --- 1. scaffold each distinct board (standalone) ------------------------------------------------
note "== boards =="
while IFS=$'\t' read -r kind path groups layout remote; do
  [ "$kind" = "BOARD" ] || continue
  note "board $path (groups: $groups, layout: $layout${remote:+, remote: $remote})"
  # --remote is passed through, not applied here: setup-handoff owns the board's git substrate, so
  # the init/remote/.gitignore decisions live in ONE place rather than being re-derived per caller.
  # A board with no declared remote is still git-initialised; it just says so.
  sgroups="$(section_groups "$layout" "$groups")" slayout="$(section_layout "$layout")"
  if [ -n "$remote" ]; then
    run bash "$SETUP_HANDOFF" --board-only "$path" --groups "$sgroups" --layout "$slayout" --remote "$remote"
  else
    run bash "$SETUP_HANDOFF" --board-only "$path" --groups "$sgroups" --layout "$slayout"
  fi
done <<< "$PLAN"

# --- 1b. project the manifest into each board as repos.json --------------------------------------
# The board's `handoff` CLI cannot resolve the cascade for itself: it ships inside the member repositories
# (and inside a repo-less shared board), so it can reach neither this skill's resolver nor --scope.
# The manifest's owner therefore writes the ANSWER down where the CLI can read it, and `handoff
# export` resolves a cross-repo brief's target repo from that file instead of guessing a sibling
# directory by name. registry.py owns the projection so this and the verifier cannot disagree.
note "== board repo registries =="
while IFS=$'\t' read -r kind path groups layout remote; do
  [ "$kind" = "BOARD" ] || continue
  if [ "$DRYRUN" = 1 ]; then
    note "  would: write $path/repos.json"
    continue
  fi
  if python3 "$REGISTRY" --resolved "$RESOLVED" --board "$path" --write; then
    :
  else
    note "  [error] could not write $path/repos.json"
    RC=1
  fi
done <<< "$PLAN"

# --- 2. wire each member repository + 3. render its AGENTS.md block ------------------------------------
note "== members =="
while IFS=$'\t' read -r kind group board bgroups layout alias audience repo exists has_agents wire; do
  [ "$kind" = "MEMBER" ] || continue
  if [ "$exists" != 1 ]; then
    note "  [skip] $group/$alias — $repo is not on disk"
    RC=1
    continue
  fi
  # "wire": false — registered for its root commit and origin (step 1b), never wired: the board's
  # own repository homing a bundle is the case. Not an error, so RC stays as it is.
  if [ "${wire:-1}" != 1 ]; then
    note "  [registry only] $group/$alias — \"wire\": false, so it is registered but not wired"
    continue
  fi
  if [ "$has_agents" != 1 ]; then
    note "  [skip] $group/$alias — $repo has no AGENTS.md (run initial-project there first)"
    RC=1
    continue
  fi
  note "wire $group/$alias ($repo) -> $board"
  # --repo-id carries the member's AUDIENCE, the name its docs are filed under. Left to itself the
  # installer would fall back to the folder's basename, and a member whose folder is not named after
  # its alias would never see its own open work on the session banner.
  # A flat board has no section to scope a member to, so it gets no --group at all.
  tmpl="$BLOCK_TMPL"
  if [ "$layout" = flat ]; then
    tmpl="$BLOCK_TMPL_FLAT"
    run bash "$SETUP_HANDOFF" "$repo" --tools "$TOOLS" --primary "$PRIMARY" \
      --topology cross-repo --handoff-dir "$board" --groups "" --layout "" \
      --repo-id "$audience"
  else
    run bash "$SETUP_HANDOFF" "$repo" --tools "$TOOLS" --primary "$PRIMARY" \
      --topology cross-repo --handoff-dir "$board" \
      --group "$group" --groups "$bgroups" --layout "$layout" --repo-id "$audience"
  fi
  # the path this repo uses to reach the board (matches setup-handoff's own HDPATH)
  board_rel="$(python3 -I -c 'import os,sys;print(os.path.relpath(sys.argv[1],sys.argv[2]))' "$board" "$repo")"
  if [ "$DRYRUN" = 1 ]; then
    python3 "$RENDER" --file "$repo/AGENTS.md" --template "$tmpl" \
      --group "$group" --self "$alias" --board-rel "$board_rel" --dry-run < "$RESOLVED"
  else
    python3 "$RENDER" --file "$repo/AGENTS.md" --template "$tmpl" \
      --group "$group" --self "$alias" --board-rel "$board_rel" < "$RESOLVED" || RC=1
  fi
done <<< "$PLAN"

# --- 4. state ledger (for --prune drift reporting) ----------------------------------------------
# The ledger is generated state, so it lives under `_generated` in the workspace's own layer of the
# cascade rather than in a file of its own. Same rule as the board's registry: one filename, and
# the generated block is fenced off from the hand-edited keys beside it.
LEDGER="$SCOPE/.agents/handoff.json"
LEGACY_LEDGER="$SCOPE/.agents/cross-repo-handoff-state.json"
if [ "$DRYRUN" != 1 ]; then
  mkdir -p "$SCOPE/.agents"
  python3 -I - "$RESOLVED" "$LEDGER" "$LEGACY_LEDGER" << 'PY'
import json, os, sys
d = json.load(open(sys.argv[1]))
dest, legacy = sys.argv[2], sys.argv[3]
members = [{"group": g["group"], "alias": m["alias"], "path": m["path"], "board": g["board"]}
           for g in d["groups"] for m in g["members"] if m["exists"]]


def read(path):
    try:
        with open(path) as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


# Everything outside `_generated` is the workspace's manifest and belongs to whoever wrote it.
# Read it back and write it out untouched; only the generated block is ours to replace.
doc = read(dest)
prev = doc.get("_generated")
prev = dict(prev) if isinstance(prev, dict) else {}
if not prev.get("members"):
    prev = read(legacy) or prev  # first run after consolidation: carry the standalone ledger over

gen = doc.get("_generated")
gen = dict(gen) if isinstance(gen, dict) else {}
gen["scope"] = d["scope"]
gen["members"] = sorted(members, key=lambda m: (m["group"], m["alias"]))
gen["boards"] = [b["path"] for b in d["boards"]]
doc["_generated"] = gen

# report members that were wired before but have left scope (advisory — sync does not unwire)
cur = {(m["group"], m["alias"]) for m in members}
for m in prev.get("members", []):
    if (m["group"], m["alias"]) not in cur:
        print(f"  [prune] {m['group']}/{m['alias']} left scope — remove its handoff hooks manually "
              f"in {m['path']} (.claude/settings.json) if it should no longer coordinate.", file=sys.stderr)

want = json.dumps(doc, indent=2, sort_keys=True) + "\n"
if read(dest) != doc or not os.path.isfile(dest):
    with open(dest, "w") as fh:
        fh.write(want)
if os.path.isfile(legacy):
    try:
        os.replace(legacy, legacy + ".superseded")
        print("  %s folded into handoff.json (.superseded is safe to delete)" % os.path.basename(legacy))
    except OSError:
        pass
PY
fi

if [ "$DRYRUN" = 1 ]; then
  note "sync-cross-repo-handoff: dry run — no changes written"
else
  note "sync-cross-repo-handoff: done (ledger: $LEDGER)"
fi
exit $RC
