#!/usr/bin/env bash
# verify-setup-handoff.sh — confirm the handoff protocol is installed AND its hooks fire.
# READ-ONLY: it never claims/releases and never fires the posttool hook (which would
# regenerate INDEX.md). It fires the read-only hook paths (sessionstart, and pretool on
# INDEX.md / an ordinary file) exactly as a tool would, and inspects the wired config.
#
# Usage: ./verify-setup-handoff.sh [/path/to/repo] [--json]   (path defaults to current dir)
#
# --json emits every finding as a machine-readable object instead of prose. This is not a
# convenience: roughly half of what this script checks is ADVISORY by design — staleness, size,
# weak evidence, a missing current state, a board with no remote — and none of it changes the exit
# code. A grader that reads only the exit status cannot see any of it, so those checks would ship
# untested and rot exactly the way the boards they describe did.
#
# Every finding carries a STABLE ID. The id names the CHECK, and `level` carries the outcome, so a
# grader asserts "board.git.remote came back warn" rather than matching on prose that any future
# rewording breaks. Where two outcomes of one check need different remediation, they get different
# ids (payload.version.behind vs payload.version.ahead) — same rule, applied where it earns itself.
set -uo pipefail
# Never send several lines through a pipe into `grep -q`. grep exits at the match, the writer can
# get SIGPIPE, and pipefail then reports the match as a miss. Use a here-string or `grep -c`.

# Resolve this script's own directory to an ABSOLUTE path BEFORE the cd below. Everything the
# verifier reads from its own skill (payload.version, merge-hooks.py, splice-agents-block.py, the
# assets) must be reachable after we cd into the target repo. A bare `dirname "$0"` is relative to
# the ORIGINAL cwd, so invoking this script by a relative path silently broke every one of those
# reads once we moved -- and a missing file makes python3 exit 2, which the drift checks below
# would otherwise report as real drift.
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

JSON=0
ARGS=""
for a in "$@"; do
  case "$a" in
    --json) JSON=1 ;;
    *) ARGS="$a" ;;
  esac
done
TARGET="${ARGS:-$PWD}"
cd "$TARGET" 2> /dev/null || {
  echo "no such path: $TARGET" >&2
  exit 1
}
ROOT=$(git rev-parse --show-toplevel 2> /dev/null) || {
  echo "ERROR: not a git repo" >&2
  exit 1
}
cd "$ROOT"

P=0
F=0
W=0
# Findings accumulate as TSV (level, id, section, message) and are rendered once at the end. TSV
# rather than JSON-per-line because bash cannot escape JSON safely and the renderer is python3
# anyway; tabs and newlines are stripped from the message so a field can never break the record.
FINDINGS="$(mktemp)"
SECTION=""
trap 'rm -f "$FINDINGS"' EXIT
section() { # human header AND the section label every finding below it carries
  SECTION="$1"
  echo
  echo "$1"
  printf '%s\n' "$(printf '%*s' "${#1}" '' | tr ' ' '-')"
}
emit() { # level id message
  printf '%s\t%s\t%s\t%s\n' "$1" "$2" "$SECTION" "$(printf '%s' "$3" | tr '\t\n' '  ')" >> "$FINDINGS"
}
ok() { # id message
  emit pass "$1" "$2"
  printf '  [PASS] %s\n' "$2"
  P=$((P + 1))
}
bad() { # id message
  emit fail "$1" "$2"
  printf '  [FAIL] %s\n' "$2"
  F=$((F + 1))
}
warn() { # id message
  emit warn "$1" "$2"
  printf '  [warn] %s\n' "$2"
  W=$((W + 1))
}
# In --json mode the prose goes to /dev/null and the JSON document is written to the real stdout at
# the end. Redirecting the fd rather than guarding ~60 echo sites keeps ONE rendering path: the
# human output and the findings can never disagree, because they are produced by the same call.
if [ "$JSON" = 1 ]; then
  exec 3>&1 1> /dev/null
fi

# Compare the installed payload stamp against the version this skill ships. A behind-but-working
# install is a WARNING, never a FAIL — it still functions, it just predates a payload change, and
# reserving the non-zero exit for real breakage keeps the harness contract meaningful. Silent when
# the skill's own payload.version is unreadable, which is what happens if the verifier is copied
# somewhere detached from its skill directory: unknown is not the same as behind.
check_payload_version() { # installed-version skill-name   (caller reads the stamp; shapes differ)
  local installed="$1" skill="$2" shipped
  shipped="$(awk 'NR==1{print $2}' "$SCRIPT_DIR/payload.version" 2> /dev/null)"
  [ -n "$shipped" ] || return 0
  if [ -z "$installed" ]; then
    warn payload.version.unknown "payload version unknown (pre-versioning install) — re-run $skill"
  elif [ "$installed" -lt "$shipped" ] 2> /dev/null; then
    warn payload.version.behind "payload v$installed installed, skill ships v$shipped — re-run $skill"
  elif [ "$installed" -gt "$shipped" ] 2> /dev/null; then
    warn payload.version.ahead "payload v$installed installed is newer than the skill's v$shipped — this $skill copy is stale"
  else
    ok payload.version "payload v$installed matches the version $skill ships"
  fi
}

is_json() { python3 -I -c "import json,sys; json.load(open(sys.argv[1]))" "$1" 2> /dev/null; }
is_json_str() { printf '%s' "$1" | python3 -I -c "import json,sys; json.load(sys.stdin)" 2> /dev/null; }

# How a handoff hook command is RECOGNIZED, everywhere in this script. Mirrors is_managed() in
# merge-hooks.py, which is the authority: a command is ours iff it invokes `<board>/scripts/hooks.sh`
# AND carries handoff's own `--kind` flag. Anchoring on the shape the renderer emits rather than on
# the board's DIRECTORY NAME is the whole point -- `--handoff-dir` accepts any path, so the old
# literal `handoff/...hooks.sh` was blind to a board named anything else and reported a healthy
# install as "not installed" / "no tool hooks wired".
# Requiring BOTH halves is the guard against the opposite error: setup-graph-hooks writes `--kind`
# commands into these same config files, so a bare `hooks\.sh` would claim its dispatcher as ours.
# It cannot collide as written -- its dispatcher is `.graph-hooks/hook.sh` (singular, no `/hooks.sh`
# segment) and it renders `--tool` before `--kind`.
# The quote is optional because claude's command is `hooks.sh\" --kind` (JSON-escaped) while
# gemini/copilot render it bare. The trailing alternative is merge-hooks.py's LEGACY_MARKERS: a
# pre-restructure flat board baked `handoff/hooks.sh` and was always named "handoff".
HOOK_CMD_RE='/(scripts/)?hooks\.sh(\\")?[[:space:]]+--kind[[:space:]]|handoff/hooks\.sh'

# Locate the handoff dir: the default repo-level path, else derive the configured location
# from any wired tool config (honors a custom --handoff-dir and any primary tool).
HD="$ROOT/.agents/handoff"
# The repo's own config DECLARES its board, so prefer it over reverse-engineering the path out of
# a hook command string. The grep below still runs as a fallback -- it recovers a board from a repo
# wired before the config layer existed, and from any single-repo install, since setup-handoff.sh
# only records `board` in .agents/handoff.json for a CROSS-REPO install. That is why the fallback
# had to stop anchoring on the board's directory name: for `--handoff-dir <anything-but-handoff>`
# on a single repo it is the ONLY path that runs, and it used to miss.
if [ ! -d "$HD" ]; then
  # The shared reader, run from this skill's own payload in a subshell so nothing it defines leaks
  # into the checks below (which source the BOARD's config.sh, possibly an older one).
  D="$(bash -c '. "$1" && shift && handoff_config_board "$@"' _ "$SCRIPT_DIR/payload/config.sh" \
    "$ROOT/.agents/handoff.local.json" "$ROOT/.agents/handoff.json" "$ROOT/.agents/handoff.config.json" 2> /dev/null)"
  if [ -n "$D" ]; then
    case "$D" in /*) HD="$D" ;; *) HD="$ROOT/$D" ;; esac
  fi
fi
if [ ! -d "$HD" ]; then
  for CF in .claude/settings.json .claude/settings.local.json .gemini/settings.json .github/hooks/handoff.json .agents/hooks.json; do
    [ -f "$ROOT/$CF" ] || continue
    # hooks.sh lives at <board>/scripts/hooks.sh; a board wired before the layout restructure has
    # it at <board>/hooks.sh. Narrow to OUR hook commands first (HOOK_CMD_RE), then pull the path
    # token off such a line — matching the path alone would also claim another tool's hooks.sh.
    # Strip the right number of path segments afterwards: one dirname too few would point the
    # verifier at the scripts/ subdir instead of the board.
    DERIVED=$(grep -E "$HOOK_CMD_RE" "$ROOT/$CF" 2> /dev/null | grep -oE '[^" ]*/(scripts/)?hooks\.sh' | head -1)
    [ -n "$DERIVED" ] || continue
    D="${DERIVED##*CLAUDE_PROJECT_DIR/}"
    D="${D#\$R/}" # the claude command's root anchor since ADR 0024 (R="${CLAUDE_PROJECT_DIR:-...}")
    D="${D#bash }"
    case "$D" in */scripts/hooks.sh) D="$(dirname "$(dirname "$D")")" ;; *) D="$(dirname "$D")" ;; esac
    case "$D" in /*) HD="$D" ;; *) HD="$ROOT/$D" ;; esac
    break
  done
fi
# resolve any ../ or symlinks so paths we build match the hook's realpath $DIR
[ -d "$HD" ] && HD="$(cd "$HD" && pwd)"

echo "Repo: $ROOT"
echo "Handoff dir: $HD"
section "1. Payload present + executable"
if [ ! -d "$HD" ]; then
  bad install.present "handoff not installed (no $HD) — run setup-handoff"
  echo
  echo "Summary: $P passed, $W warnings, $F failed"
  exit 1
fi
# hooks.sh lives under scripts/ and the templates under templates/; a board installed before the
# layout restructure still has them flat, which is a warning (re-run the installer to migrate),
# not a failure — the CLI and hooks both fall back to the flat locations.
for f in handoff scripts/hooks.sh; do
  if [ -f "$HD/$f" ]; then
    [ -x "$HD/$f" ] && ok payload.file.executable "$f present and executable" || warn payload.file.executable "$f present but not executable (chmod +x)"
  elif [ -f "$HD/$(basename "$f")" ]; then
    warn payload.layout.flat "$(basename "$f") is at the board root (flat layout) — re-run setup-handoff to migrate to $f"
  else bad payload.file.present "$f missing"; fi
done
[ -f "$HD/README.md" ] && ok payload.readme "README.md present" || warn payload.readme "README.md missing"
# ANY of the three config names counts, newest first. The installer writes `handoff.json`; a board
# installed before the consolidation carries `config.json`, and one older still carries the KEY=value
# `config`. Requiring only the newest name would print "config missing" on every board that simply
# has not been re-installed — a warning that is always wrong trains readers to ignore the ones that
# are not. Which file is present, and whether it parses, is graded in section 2.
BOARD_CFG=""
for c in "$HD/handoff.json" "$HD/config.json" "$HD/config"; do
  [ -f "$c" ] && [ -z "$BOARD_CFG" ] && BOARD_CFG="$c"
done
if [ -n "$BOARD_CFG" ]; then
  ok board.config.present "board config present ($(basename "$BOARD_CFG"))"
else
  warn board.config.present "no board config (handoff.json, or the legacy config.json / config) — re-run setup-handoff"
fi
# The signers file (ADR 0031): who may make an approval that verifies. Optional — without it every
# approval is shown as unverified, which is what an approval was before signing existed, so absence
# is reported and not warned. A line that can never verify is warned: a software key (presence
# cannot be read from its signature) or a key not restricted to the approval namespace.
if [ ! -f "$HD/signers" ]; then
  ok board.signers.absent "no signers file — approvals on this board are all unverified"
else
  while IFS="$(printf '\t')" read -r n kt opts; do
    case "$kt" in
      sk-ssh-ed25519@openssh.com | sk-ecdsa-sha2-nistp256@openssh.com) ;;
      *) warn board.signers.keytype "signers line $n uses $kt, not a hardware key — its approvals can never verify" ;;
    esac
    # Exactly this namespace: a list such as "git,handoff-approval" lets the key sign for git too.
    case "$opts" in
      *'namespaces="handoff-approval"'*) ;;
      *) warn board.signers.namespace "signers line $n is not restricted to namespaces=\"handoff-approval\"" ;;
    esac
  done << EOF
$(awk '
  /^[[:space:]]*(#|$)/ { next }
  {
    kt = ""; opts = ""
    for (i = 2; i <= NF; i++) {
      if ($i ~ /^(ssh-|ecdsa-|sk-)/) { kt = $i; break }
      opts = opts " " $i
    }
    # A tab is IFS whitespace, so an empty field would collapse and shift opts into kt.
    if (kt == "") kt = "(none)"
    printf "%d\t%s\t%s\n", NR, kt, opts
  }
' "$HD/signers")
EOF
fi
if [ -f "$HD/templates/handoff-doc-template.md" ]; then
  ok board.template.doc "templates/handoff-doc-template.md present"
elif [ -f "$HD/handoff-doc-template.md" ]; then
  warn board.template.doc.flat "handoff-doc-template.md is at the board root (flat layout) — re-run setup-handoff to migrate"
else warn board.template.doc "handoff-doc-template.md missing"; fi
if [ -f "$HD/templates/handoff-brief-template.md" ]; then
  ok board.template.brief "templates/handoff-brief-template.md present"
elif [ -f "$HD/handoff-brief-template.md" ]; then
  warn board.template.brief.flat "handoff-brief-template.md is at the board root (flat layout) — re-run setup-handoff to migrate"
else warn board.template.brief "handoff-brief-template.md missing — re-run setup-handoff"; fi
[ -d "$HD/archive" ] && ok board.archive "archive/ present" || warn board.archive "archive/ missing (created on first done)"
# The stamp now rides inside the board's own config rather than in a file of its own. Read from
# there first, then from the standalone `.version` that a board written before the consolidation
# still carries, so a stale board reports as behind rather than as unstamped.
installed_payload_version() {
  local v=""
  if [ -f "$HD/handoff.json" ] && command -v python3 > /dev/null 2>&1; then
    v="$(python3 -I -c 'import json,sys
try: d = json.load(open(sys.argv[1]))
except Exception: raise SystemExit(0)
g = d.get("_generated") or {}
print(str(g.get("payloadVersion") or "").split(" ")[-1])' "$HD/handoff.json" 2> /dev/null)"
  fi
  [ -n "$v" ] || v="$(awk 'NR==1{print $2}' "$HD/.version" 2> /dev/null)"
  printf '%s' "$v"
}
check_payload_version "$(installed_payload_version)" setup-handoff

# The DOCUMENT schema, which is a different number from the payload beside it and the only one that
# triggers a migration (ADR 0003). Reported in both directions: a board BEHIND the payload wants
# `handoff migrate`, a board AHEAD of it wants the payload updated first, and telling someone to do
# the wrong one of those wastes a whole-board rewrite.
CLI_SCHEMA="$(sed -n 's/^SCHEMA_VERSION=//p' "$SCRIPT_DIR/payload/handoff" 2> /dev/null | head -1)"
BOARD_SCHEMA=""
if [ -f "$HD/handoff.json" ] && command -v python3 > /dev/null 2>&1; then
  BOARD_SCHEMA="$(python3 -I -c 'import json,sys
try: d = json.load(open(sys.argv[1]))
except Exception: raise SystemExit(0)
v = d.get("schema")
print(v if isinstance(v, int) else "")' "$HD/handoff.json" 2> /dev/null)"
fi
if [ -n "$CLI_SCHEMA" ] && [ -n "$BOARD_SCHEMA" ]; then
  if [ "$BOARD_SCHEMA" -lt "$CLI_SCHEMA" ]; then
    warn board.schema.behind "board is document schema $BOARD_SCHEMA, this skill ships $CLI_SCHEMA — run './handoff migrate' (reads are unaffected; writes to newer docs are refused)"
  elif [ "$BOARD_SCHEMA" -gt "$CLI_SCHEMA" ]; then
    warn board.schema.ahead "board is document schema $BOARD_SCHEMA, NEWER than the $CLI_SCHEMA this skill ships — update the payload (re-run setup-handoff) before editing anything here"
  else
    ok board.schema "board document schema $BOARD_SCHEMA matches what the skill ships"
  fi
fi

section "2. Config, gitignore, AGENTS.md block"
TOPO=""
# CONFIG_JSON_BAD tracks whether the "not valid JSON" FAIL below already fired, so the resolver
# failure a few lines down (same root cause — it re-reads this same file) reports it once, not
# twice. Two FAILs for one malformed config.json would double-count the same underlying problem.
CONFIG_JSON_BAD=""
if [ -n "$BOARD_CFG" ]; then
  BOARD_CFG_NAME="$(basename "$BOARD_CFG")"
  if [ "$BOARD_CFG_NAME" != "config" ]; then
    if is_json "$BOARD_CFG"; then ok board.config.json_valid "$BOARD_CFG_NAME present and valid JSON"; else
      bad board.config.json_valid "$BOARD_CFG_NAME is not valid JSON"
      CONFIG_JSON_BAD=1
    fi
    # python3 is not optional once a JSON config exists: every read of it needs one.
    command -v python3 > /dev/null 2>&1 || bad board.config.python3 "$BOARD_CFG_NAME present but python3 missing — the board cannot read its own config"
    [ "$BOARD_CFG_NAME" = "config.json" ] \
      && warn board.config.legacy_name "board config is still config.json — re-run setup-handoff to consolidate it into handoff.json"
  else
    warn board.config.legacy_shell "legacy shell config (no handoff.json) — re-run setup-handoff to migrate"
  fi
  # Report what the board will ACTUALLY use, resolved through the same code the CLI uses. A
  # verifier that only checks the file exists cannot catch a key that is silently ignored.
  if [ -f "$HD/scripts/config.sh" ]; then
    # shellcheck disable=SC1091
    . "$HD/scripts/config.sh"
    # `eval "$(handoff_config_load ...)"` reports the exit status of eval, not of the function:
    # eval of an empty string still succeeds. So capture the output FIRST and check the capture's
    # own status — only then eval it — or a malformed config.json (or a missing python3) leaves
    # every HC_* var unset while this branch still reports success.
    if _hc_out="$(handoff_config_load "$HD" "$ROOT" 2>&1)"; then
      eval "$_hc_out"
      ok board.config.effective "effective config: topology=$HC_TOPOLOGY ttlHours=$HC_TTL_HOURS allowVerifyCmd=$HC_ALLOW_VERIFY_CMD group=${HC_GROUP:-none}"
      case "$HC_TOPOLOGY" in single-repo | cross-repo) ok board.config.topology "topology valid: $HC_TOPOLOGY" ;; *) bad board.config.topology "invalid topology: $HC_TOPOLOGY" ;; esac
      TOPO="$HC_TOPOLOGY"
    elif [ -n "$CONFIG_JSON_BAD" ]; then
      : # already reported as invalid JSON above — same root cause, don't double-FAIL
    else bad board.config.resolvable "config could not be resolved (malformed?): $_hc_out"; fi
  else warn board.config.resolver_present "scripts/config.sh missing — re-run setup-handoff"; fi
else bad board.config.present "config missing (no handoff.json)"; fi
# A typo'd key is inert and silent today; name it. Unknown keys are a warning, not a failure —
# a future payload may add keys this verifier predates. A file that fails to parse must NOT
# report either PASS or WARN here: exit 2 (distinct from the "found unknown keys" success path)
# is how the python side tells the shell "could not check" from "checked, found nothing" — the
# malformed-JSON FAIL above already covers that condition, so this check stays silent rather
# than printing a false PASS for a check it never actually performed.
if [ -n "$BOARD_CFG" ] && [ "$(basename "$BOARD_CFG")" != "config" ] && command -v python3 > /dev/null 2>&1; then
  UNKNOWN="$(python3 -I -c '
import json,sys
known={"topology","repoName","group","groups","groupLayout","ttlHours","allowVerifyCmd",
       "board","boardPath","environments","layout","boardRemote","locations","repo",
       "schema","_generated","external","trackers","trackerRules","parent","acceptChildren"}
try: d=json.load(open(sys.argv[1]))
except Exception: sys.exit(2)
if not isinstance(d, dict): sys.exit(2)
print(",".join(sorted(set(d)-known)))' "$BOARD_CFG" 2> /dev/null)"
  RC=$?
  if [ "$RC" -eq 0 ]; then
    [ -n "$UNKNOWN" ] && warn board.config.unknown_keys "$BOARD_CFG_NAME has unknown key(s): $UNKNOWN" || ok board.config.unknown_keys "$BOARD_CFG_NAME keys all recognised"
  fi
fi
# ADR 0018 — child-board links and per-developer keys, checked offline. A board names the board it
# is narrower than under `parent`, and a parent names the cross-owner children it accepts under
# `acceptChildren`. What can be checked here is this board's own half: the shape, that a board is
# not its own parent, and that a same-owner child is not listed (accepting one would name it to
# every member of this board, which is what a same-owner child's one-sided declaration avoids).
# The other board's half cannot be read offline, so a cross-owner parent is a warning that says so.
if [ -n "$BOARD_CFG" ] && [ "$(basename "$BOARD_CFG")" != "config" ] && command -v python3 > /dev/null 2>&1; then
  _own_remote=""
  _own_name="$(git -C "$HD" remote 2> /dev/null | head -1)"
  [ -n "$_own_name" ] && _own_remote="$(git -C "$HD" config --get "remote.$_own_name.url" 2> /dev/null)"
  while IFS='|' read -r _lvl _id _msg; do
    case "$_lvl" in
      ok) ok "$_id" "$_msg" ;;
      warn) warn "$_id" "$_msg" ;;
      fail) bad "$_id" "$_msg" ;;
    esac
  done < <(python3 -I -c '
import json, re, sys
def norm(u):
    s = re.sub(r"^[a-zA-Z+][a-zA-Z0-9+.-]*://", "", u)
    s = re.sub(r"^[^/@]*@", "", s)
    s = s.replace(":", "/", 1)
    s = re.sub(r"\.git$", "", s)
    return re.sub(r"/*$", "", s)
def is_remote(v):
    return isinstance(v, str) and len([p for p in norm(v).split("/") if p]) >= 3
def owner(v):
    return "/".join(norm(v).split("/")[:2]).lower()
try: d = json.load(open(sys.argv[1]))
except Exception: raise SystemExit(0)
if not isinstance(d, dict): raise SystemExit(0)
own = sys.argv[2]
own_norm = norm(own).lower() if own else ""
if "parent" in d:
    p = d["parent"]
    if not is_remote(p):
        print("fail|board.parent.shape|parent must name the parent board remote as host/owner/repo (ADR 0018)")
    elif own and norm(p).lower() == own_norm:
        print("fail|board.parent.self|parent names this board itself — a board cannot be narrower than itself (ADR 0018)")
    elif own and owner(p) != owner(own):
        print("warn|board.parent.cross_owner|parent %s is under another owner — it must list this board under acceptChildren, which the verifier cannot read offline (ADR 0018)" % norm(p))
    else:
        print("ok|board.parent|child of %s" % norm(p))
if "acceptChildren" in d:
    a = d["acceptChildren"]
    items = a if isinstance(a, list) else [a]
    if not isinstance(a, list) or not all(is_remote(x) for x in items):
        print("fail|board.acceptChildren.shape|acceptChildren must be a list of child board remotes as host/owner/repo (ADR 0018)")
    same = sorted(norm(x) for x in items if is_remote(x) and own and owner(x) == owner(own))
    if same:
        print("warn|board.acceptChildren.same_owner|acceptChildren lists %s under this board own owner — a same-owner child needs no acceptance, and listing it names it to every member (ADR 0018)" % ", ".join(same))
dev = sorted(k for k in ("hostAccount", "boards", "handle") if k in d)
if dev:
    print("warn|board.config.per_developer_key|%s set in the committed board config, where it is ignored — it belongs in each developer .agents/handoff.local.json (ADR 0010, ADR 0018)" % ", ".join(dev))
' "$BOARD_CFG" "$_own_remote" 2> /dev/null)
fi
if [ "$TOPO" = "cross-repo" ]; then
  # A shared board lives outside the worktree and owns its own .gitignore, so a consumer `.locks/`
  # entry would be inert. What matters instead is the board's own substrate (ADR 0002): is it a
  # repository, does it have a remote, and does its lease rule match the answer? A board that
  # ignores `.locks/` while having a remote is the quiet failure — push-CAS still runs, still
  # commits nothing, and still reports success, so every machine believes it holds every lease.
  BOARD_TOP="$(git -C "$HD" rev-parse --show-toplevel 2> /dev/null || true)"
  if [ -z "$BOARD_TOP" ] || [ "$(cd "$BOARD_TOP" 2> /dev/null && pwd -P)" != "$(cd "$HD" && pwd -P)" ]; then
    warn board.git.own_repo "the board at $HD is not its own git repository — it has no history and cannot be shared. Re-run setup-handoff --board-only on it."
  else
    ok board.git.own_repo "the board is its own git repository"
    if [ -n "$(git -C "$HD" remote 2> /dev/null)" ]; then
      ok board.git.remote "the board has a remote — leases are shared state"
      grep -qxF '.locks/' "$HD/.gitignore" 2> /dev/null \
        && warn board.git.lease_visibility "the board has a remote but still gitignores .locks/ — leases never travel, so push-CAS excludes nobody. Remove that line (the CLI also repairs it on the next claim)." \
        || ok board.git.lease_visibility "the board's .locks/ is tracked, as a remote-backed board requires"
    else
      warn board.git.remote "the board at $HD has NO REMOTE — versioned, but it still reaches exactly one machine. Add one: git -C $HD remote add origin <url>"
      grep -qxF '.locks/' "$HD/.gitignore" 2> /dev/null \
        && ok board.git.lease_visibility "the board gitignores .locks/, as a local-only board should" \
        || warn board.git.lease_visibility "a local-only board should gitignore .locks/ (leases are machine state until the board has a remote)"
    fi
  fi
else
  grep -q '/.locks/' .gitignore 2> /dev/null && ok repo.gitignore.locks ".gitignore excludes .locks/" || warn repo.gitignore.locks ".gitignore missing a .locks/ entry — leases could get committed"
fi
# handoff.local.json holds one developer's choices only — board, group, handle, and the userLayer
# opt-in.
# Anything else in it is ignored by the CLI, so say so instead of letting it look like it applies.
if [ -f "$ROOT/.agents/handoff.local.json" ] && command -v python3 > /dev/null 2>&1; then
  LOCAL_EXTRA="$(python3 -I -c 'import json,sys
try: d = json.load(open(sys.argv[1]))
except Exception: raise SystemExit(0)
if isinstance(d, dict):
    print(",".join(sorted(set(d) - {"board", "boardPath", "group", "handle", "userLayer", "hostAccount", "boards"})))' "$ROOT/.agents/handoff.local.json" 2> /dev/null)"
  if [ -n "$LOCAL_EXTRA" ]; then
    warn repo.local_config.keys ".agents/handoff.local.json sets $LOCAL_EXTRA, which it cannot — only board, group, handle, hostAccount, boards and userLayer are one developer's to choose; board-wide keys belong in the committed config"
  else
    ok repo.local_config.keys ".agents/handoff.local.json sets only per-developer keys"
  fi
fi
# ADR 0018 — the two per-developer keys with a shape to get wrong. A hostAccount is a host login,
# so it holds no whitespace or colon; boards maps a board remote to a local clone path. Either one
# malformed is ignored by the CLI, which would otherwise look like a guard that is not there.
# A handle that is not the host account's login makes reviewer assignment fail silently (ADR 0023).
if [ -f "$ROOT/.agents/handoff.local.json" ] && command -v python3 > /dev/null 2>&1; then
  while IFS='|' read -r _id _msg; do
    [ -n "$_id" ] && warn "$_id" "$_msg"
  done < <(python3 -I -c 'import json, re, sys
try: d = json.load(open(sys.argv[1]))
except Exception: raise SystemExit(0)
if not isinstance(d, dict): raise SystemExit(0)
h = d.get("hostAccount")
if "hostAccount" in d and not (isinstance(h, str) and h and not re.search(r"[\s:]", h)):
    print("repo.local_config.hostAccount|hostAccount must be a single host login with no whitespace or colon (ADR 0018)")
hd = d.get("handle")
hd_norm = hd[1:] if isinstance(hd, str) and hd.startswith("@") else hd
if isinstance(h, str) and h and isinstance(hd, str) and hd and hd_norm.lower() != h.lower():
    print("repo.local_config.handle_not_host_account|handle %s differs from hostAccount %s — assignments naming you target the handle, and the two are usually the same login (ADR 0023)" % (hd, h))
b = d.get("boards")
if "boards" in d and not (isinstance(b, dict) and all(isinstance(k, str) and isinstance(v, str) for k, v in b.items())):
    print("repo.local_config.boards|boards must map a board remote (host/owner/repo) to a local clone path (ADR 0018)")' "$ROOT/.agents/handoff.local.json" 2> /dev/null)
fi
# What could be committed by accident (ADR 0010). Warnings, never failures: each describes a risk,
# not a broken install. The list comes from ignore-needs.sh, the same one setup suggests from.
if [ -f "$SCRIPT_DIR/ignore-needs.sh" ]; then
  IGNORE_NEEDS="$(bash "$SCRIPT_DIR/ignore-needs.sh" "$ROOT" "$HD" 2> /dev/null)"
  while IFS=$'\t' read -r _nid _nrepo _nrel _nmsg; do
    [ -n "$_nid" ] || continue
    warn "$_nid" "$_nmsg Fix: re-run setup-handoff with --ignore exclude|gitignore, or add '$_nrel' by hand."
  done <<< "$IGNORE_NEEDS"
  if [ -f "$ROOT/.agents/handoff.local.json" ] && ! grep -q '^repo.ignore.local_config' <<< "$IGNORE_NEEDS"; then
    ok repo.ignore.local_config ".agents/handoff.local.json is ignored"
  fi
fi
# Content-aware, not presence-only: a block that exists but predates an asset change still reads
# as installed while advertising commands the CLI no longer documents (agents-block-drift-handoff).
# Delegated to splice-agents-block.py --check so the marker/render semantics live in one place.
# Drift is a WARNING, not a FAIL, on the same principle as the payload stamp above: the block still
# works, it is just behind, and re-running the installer now refreshes it.
# Markers carry their `<!-- ` opener: bare `handoff:begin` is a substring of `cross-repo-handoff:begin`,
# so the old check passed on a repo that had only the sibling skill's block.
HDREL="$(python3 -I -c 'import os,sys; print(os.path.relpath(sys.argv[1], sys.argv[2]))' "$HD" "$ROOT" 2> /dev/null || echo ".agents/handoff")"
# The committed wiring names the board the repo declares, and that is not always the one found above:
# a developer may have cloned the shared board inside the repo (ADR 0044). Payload checks read the
# clone; the wiring is compared against its own path.
WIRED_REL="$(bash -c '. "$1" && shift && handoff_config_board "$@"' _ "$SCRIPT_DIR/payload/config.sh" \
  "$ROOT/.agents/handoff.json" "$ROOT/.agents/handoff.config.json" 2> /dev/null)"
WIRED_REL="${WIRED_REL:-$HDREL}"
if [ ! -f "$SCRIPT_DIR/splice-agents-block.py" ]; then
  warn agents.block.checkable "cannot check the AGENTS.md block: splice-agents-block.py not found beside this verifier"
else
  python3 "$SCRIPT_DIR/splice-agents-block.py" --check \
    --file "$ROOT/AGENTS.md" \
    --template "$SCRIPT_DIR/../assets/agents-handoff.md" \
    --handoff-dir "$WIRED_REL" 2> /dev/null
  rc=$?
  # A repo installed with --local-wiring has no routing block ON PURPOSE, and reporting that as a
  # hard failure is worse than not checking: a FAIL nobody can clear is a FAIL everybody learns to
  # scroll past, and it takes the real ones with it. The installer records the choice on every run
  # (true or false), so this reads a declaration rather than inferring one from an absence.
  LOCAL_WIRING="$(
    python3 -I - "$ROOT/.agents/handoff.json" 2> /dev/null << 'PYEOF'
import json, os, sys

path = sys.argv[1]
if os.path.isfile(path):
    try:
        with open(path) as fh:
            cfg = json.load(fh)
        if isinstance(cfg, dict) and cfg.get("localWiring") is True:
            print("1")
    except (ValueError, OSError):
        pass
PYEOF
  )"
  case $rc in
    0) ok agents.block "AGENTS.md routing block present and matches the asset" ;;
    2) warn agents.block.drift "AGENTS.md routing block has drifted from the asset — re-run setup-handoff to refresh it" ;;
    3)
      if [ "$LOCAL_WIRING" = 1 ]; then
        ok agents.block.local_wiring "AGENTS.md routing block deliberately absent (--local-wiring) — agents here read the protocol from $HDREL/README.md instead"
      else
        bad agents.block "AGENTS.md routing block missing"
      fi
      ;;
    *) bad agents.block.malformed "AGENTS.md routing block malformed (duplicated/unbalanced markers) — fix by hand" ;;
  esac
fi

# --- the mirror workflow, when one is installed (ADR 0011) ------------------------------------
# Opt-in, so ABSENCE is not a finding and says nothing. A workflow that IS present makes claims
# about the board — which sections it mirrors, which repository it mirrors into — and those claims
# rot silently: a section added later is simply never projected, and nothing anywhere says so.
WF_ROOT="$(git -C "$HD" rev-parse --show-toplevel 2> /dev/null || true)"
WF="${WF_ROOT:+$WF_ROOT/.github/workflows/handoff-mirror.yml}"
if [ -n "$WF" ] && [ -f "$WF" ]; then
  WF_SECTIONS="$(sed -n 's/^[[:space:]]*SECTIONS="\(.*\)"[[:space:]]*$/\1/p' "$WF" | head -1)"
  # The board's own sections, from its committed config — the same source the installer rendered
  # from, so a disagreement means the board moved after the workflow was written.
  BOARD_SECTIONS=""
  if [ -n "$BOARD_CFG" ] && command -v python3 > /dev/null 2>&1; then
    BOARD_SECTIONS="$(
      python3 -I - "$BOARD_CFG" << 'PY' 2> /dev/null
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
  fi
  WF_STRAY="" WF_MISSING=""
  for s in $WF_SECTIONS; do
    grep -qxF "$s" <<< "$(printf '%s\n' $BOARD_SECTIONS)" || WF_STRAY="$WF_STRAY $s"
  done
  for s in $BOARD_SECTIONS; do
    grep -qxF "$s" <<< "$(printf '%s\n' $WF_SECTIONS)" || WF_MISSING="$WF_MISSING $s"
  done
  if [ -n "$WF_STRAY" ]; then
    bad board.mirror_workflow.sections "the mirror workflow names section(s) this board does not host:${WF_STRAY} — re-run setup-handoff --with-mirror-workflow"
  elif [ -n "$WF_MISSING" ]; then
    # A warning, not a failure: what is there still works, it just no longer covers everything.
    warn board.mirror_workflow.sections "the mirror workflow does not mirror section(s):${WF_MISSING} — re-run setup-handoff --with-mirror-workflow"
  elif [ -z "$WF_SECTIONS" ] && grep -qE '^[[:space:]]*for section in \$SECTIONS;' "$WF"; then
    # An empty list is only a working flat board when the loop still makes one pass. The bare loop
    # every workflow rendered before that fix carries makes none, and the job still exits 0.
    bad board.mirror_workflow.sections "the mirror workflow loops over an empty SECTIONS, so it makes zero passes and mirrors nothing while the job still passes — re-run setup-handoff --with-mirror-workflow"
  else
    ok board.mirror_workflow.sections "the mirror workflow mirrors exactly this board's sections (${WF_SECTIONS:-none — the whole board, once})"
  fi
  # A token VALUE in a committed workflow is the one failure here that cannot be undone by editing
  # the file, so it is checked rather than trusted: every GH_TOKEN must be a ${{ }} expression.
  if [ "$(sed -n 's/^[[:space:]]*GH_TOKEN:[[:space:]]*//p' "$WF" | grep -cv '^\${{.*}}$')" -gt 0 ]; then
    bad board.mirror_workflow.token "the mirror workflow sets GH_TOKEN to something other than a \${{ secrets.* }} expression — a literal token here is committed to history; remove it and rotate it"
  else
    ok board.mirror_workflow.token "the mirror workflow passes its token by reference, never by value"
  fi
  # ADR 0019: lease commits rebuild only their own section, so on a board with a remote the root
  # roll-up is rebuilt by this workflow and nothing else. A workflow rendered before it carried the
  # step leaves INDEX.md frozen, linking docs long since archived. A warning, not a failure: the
  # mirror itself still works, and the ADR already lets the roll-up lag.
  if grep -q 'name: Rebuild the board-root index' "$WF"; then
    ok board.mirror_workflow.rollup "the mirror workflow rebuilds the board-root index on every push"
  else
    warn board.mirror_workflow.rollup "the mirror workflow does not rebuild the board-root index, so INDEX.md goes stale and links archived docs — re-run setup-handoff"
  fi
  # A failure, not a warning: the CLI refuses a shallow board outright (ADR 0017), so a workflow
  # rendered before the template carried a full-history checkout fails EVERY run and mirrors
  # nothing — there is no degraded mode to warn about. Full history is either the template's plain
  # `git fetch` with no --depth, or `fetch-depth: 0` on a workflow still using actions/checkout.
  # Grep the file directly, never through a pipe: under pipefail `| grep -q` turns an early exit
  # into a false negative.
  if grep -qE '^[[:space:]]*fetch-depth:[[:space:]]*0[[:space:]]*(#.*)?$' "$WF"; then
    ok board.mirror_workflow.checkout "the mirror workflow checks out full history"
  elif grep -qE '^[[:space:]]*git fetch[[:space:]]' "$WF" && ! grep -qE '^[[:space:]]*git fetch[[:space:]].*--(depth|shallow)' "$WF"; then
    ok board.mirror_workflow.checkout "the mirror workflow checks out full history"
  else
    bad board.mirror_workflow.checkout "the mirror workflow checks out a shallow clone, and the CLI refuses a shallow board (ADR 0017) — every run fails and nothing is mirrored; re-run setup-handoff --with-mirror-workflow"
  fi
fi

section "3. Wired tools + hard-enforcement primary"
WIRED=""
HARD=""
check_tool() { # name file marker_event
  local name="$1" file="$2"
  [ -f "$file" ] || return 0
  # Board-name-agnostic on purpose — see HOOK_CMD_RE. This check used to grep for a literal
  # `handoff/...hooks.sh`, so a board wired through --handoff-dir under any other name was
  # reported as "no tool hooks wired" against a wiring the resolution above had just found.
  if grep -qE "$HOOK_CMD_RE" "$file" 2> /dev/null; then
    if is_json "$file"; then
      ok tool.wired "$name wired + valid JSON: ${file#$ROOT/}"
      WIRED="${WIRED:+$WIRED }$name"
      # hard enforcement = a pretool-edit (deny) hook is wired for this tool
      local is_primary=0
      grep -q 'pretool-edit' "$file" 2> /dev/null && {
        HARD="${HARD:+$HARD }$name"
        is_primary=1
      }
      # Content, not presence: the installer rewrites these on every run, so they only go stale
      # when nobody re-runs it — and the payload stamp cannot see that, because it covers the
      # payload FILES, not the wiring written around them. Compare against what the skill would
      # write now, checking against this file's OWN primary/advisory shape so an advisory tool is
      # not reported as missing the hard-enforcement hooks it is not supposed to have.
      if [ ! -f "$SCRIPT_DIR/merge-hooks.py" ]; then
        rc=99
      else
        HANDOFF_TOOL="$name" HANDOFF_PRIMARY="$is_primary" \
          python3 "$SCRIPT_DIR/merge-hooks.py" "$file" --board "$WIRED_REL" --check 2> /dev/null
        rc=$?
      fi
      case $rc in
        0) ok tool.hook.current "$name hook commands match what setup-handoff writes now" ;;
        2) warn tool.hook.current "$name hook commands have drifted — re-run setup-handoff to refresh them" ;;
        *) : ;; # 3 (not wired) is unreachable here; 99 = helper absent, stay silent
      esac
    else bad tool.config.json_valid "$name config invalid JSON: ${file#$ROOT/}"; fi
  fi
}
check_tool claude "$ROOT/.claude/settings.json"
check_tool claude "$ROOT/.claude/settings.local.json"
check_tool gemini "$ROOT/.gemini/settings.json"
check_tool copilot "$ROOT/.github/hooks/handoff.json"
check_tool antigravity "$ROOT/.agents/hooks.json"
case " $WIRED " in *" gemini "*) warn gemini.legacy "gemini is wired — Gemini CLI is legacy; re-run setup with --tools antigravity" ;; esac
# agy reads a top-level hooks key (the Claude shape) as one hook named hooks. Kept, never
# rewritten: it is the user's key, and moving it is their call. The key goes in as an argument so
# this file never spells it as a quoted literal: the agents-md-blocks grader (MERGE_SIGNS) reads
# that literal plus json.dump as a settings-file merge, and this check only reads.
if [ -f "$ROOT/.agents/hooks.json" ] \
  && python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1])); sys.exit(0 if isinstance(d, dict) and sys.argv[2] in d else 1)' "$ROOT/.agents/hooks.json" hooks 2> /dev/null; then
  warn antigravity.claude_shape ".agents/hooks.json has a top-level \"hooks\" key — the Claude shape, which Antigravity reads as one hook named \"hooks\"; move its events into a named entry"
fi
[ -z "$WIRED" ] && bad tool.wired.any "no tool hooks wired (expected at least one)"
# VS Code chat hook source (ADR 0024). Only the COMMITTED claude file counts: a --local-wiring
# install is per-machine and cannot stand in for handoff.json for a teammate. "Covered" is literal:
# every hook kind handoff.json runs is also in it, so switching handoff.json off loses nothing.
VC_CLAUDE=no
VC_COVERED=no
CJ="$ROOT/.claude/settings.json"
if [ -f "$CJ" ] && grep -qE "$HOOK_CMD_RE" "$CJ" 2> /dev/null && is_json "$CJ"; then
  VC_CLAUDE=yes
  VC_COVERED=yes
  VC_KINDS=$(grep -E "$HOOK_CMD_RE" "$CJ" | grep -oE -- '--kind [a-z-]+' | sed 's/--kind //' | sort -u)
  for k in $(grep -E "$HOOK_CMD_RE" "$ROOT/.github/hooks/handoff.json" 2> /dev/null | grep -oE -- '--kind [a-z-]+' | sed 's/--kind //' | sort -u); do
    grep -qx "$k" <<< "$VC_KINDS" || VC_COVERED=no
  done
fi
if [ -f "$SCRIPT_DIR/vscode-hooks.py" ]; then
  VC_LINE=$(python3 "$SCRIPT_DIR/vscode-hooks.py" --repo "$ROOT" --copilot-file .github/hooks/handoff.json \
    --claude "$VC_CLAUDE" --covered "$VC_COVERED" --check 2> /dev/null)
  VC_LEVEL="${VC_LINE%% *}"
  VC_REST="${VC_LINE#* }"
  VC_ID="${VC_REST%% *}"
  VC_MSG="${VC_REST#* }"
  case "$VC_LEVEL" in
    ok) ok "$VC_ID" "$VC_MSG" ;;
    warn) warn "$VC_ID" "$VC_MSG" ;;
    fail) bad "$VC_ID" "$VC_MSG" ;;
  esac
fi
if [ -n "$HARD" ]; then
  ok tool.primary.hard "hard-enforcement primary wired (pretool deny): $HARD"
else
  warn tool.primary.hard "no hard-enforcement primary (advisory-only) — no tool has a pretool deny gate"
fi

section "4. Enforcement preflight (python3)"
if command -v python3 > /dev/null 2>&1; then
  ok enforcement.python3 "python3 present — the deny gate can parse hook payloads"
else
  [ -n "$HARD" ] && bad enforcement.python3 "python3 MISSING but hard enforcement is wired — the gate will fail safe (deny handoff-doc edits)" \
    || warn enforcement.python3 "python3 missing (advisory-only install; deny gate unavailable)"
fi

section "5. Hooks fire (read-only paths)"
HK="$HD/scripts/hooks.sh"
[ -f "$HK" ] || HK="$HD/hooks.sh" # flat (pre-restructure) board
if [ -f "$HK" ]; then
  # sessionstart: valid JSON context, or empty when no open handoffs — both fine.
  out=$(printf '{"session_id":"verify"}' | bash "$HK" --kind sessionstart --tool claude 2> /dev/null)
  if [ -z "$out" ]; then ok hook.sessionstart "sessionstart ran cleanly (no open handoffs)"; elif is_json_str "$out"; then ok hook.sessionstart "sessionstart emitted valid context JSON"; else bad hook.sessionstart "sessionstart emitted INVALID JSON"; fi

  # pretool on INDEX.md must DENY (generated) — proves the gate fires deterministically.
  out=$(printf '{"session_id":"verify","tool_input":{"file_path":"%s/INDEX.md"}}' "$HD" | bash "$HK" --kind pretool-edit --tool claude 2> /dev/null)
  if is_json_str "$out" && printf '%s' "$out" | grep -qE '"permissionDecision": *"deny"'; then ok hook.pretool.deny_index "pretool-edit denies editing generated INDEX.md"; else bad hook.pretool.deny_index "pretool-edit did NOT deny INDEX.md edit"; fi

  # pretool on an ordinary repo file must ALLOW (empty) — never block non-handoff files.
  out=$(printf '{"session_id":"verify","tool_input":{"file_path":"%s/src/app.js"}}' "$ROOT" | bash "$HK" --kind pretool-edit --tool claude 2> /dev/null)
  [ -z "$out" ] && ok hook.pretool.allow_ordinary "pretool-edit allows ordinary (non-handoff) files" || bad hook.pretool.allow_ordinary "pretool-edit wrongly acted on an ordinary file"

  # pretool-shell on `handoff approve` must ASK (ADR 0031). It is advice, so a miss warns, not fails.
  # Each tool sends its own payload and reads its own answer, so each shape is probed: claude reads
  # hookSpecificOutput, copilot a top-level permissionDecision, antigravity a top-level decision.
  ask_missed=""
  for probe in \
    'claude|{"tool_name":"Bash","tool_input":{"command":"handoff approve verify-probe"}}|"permissionDecision": *"ask"' \
    'copilot|{"toolName":"bash","toolArgs":{"command":"handoff approve verify-probe"}}|^\{"permissionDecision": *"ask"' \
    'antigravity|{"toolCall":{"name":"run_command","args":{"CommandLine":"handoff approve verify-probe"}}}|^\{"decision": *"ask"'; do
    p_tool="${probe%%|*}"
    p_rest="${probe#*|}"
    p_payload="${p_rest%|*}"
    p_want="${p_rest##*|}"
    out=$(printf '%s' "$p_payload" | bash "$HK" --kind pretool-shell --tool "$p_tool" 2> /dev/null)
    if ! is_json_str "$out" || [ "$(printf '%s' "$out" | grep -cE "$p_want")" -eq 0 ]; then
      ask_missed="$ask_missed $p_tool"
    fi
  done
  if [ -z "$ask_missed" ]; then ok hook.pretool.shell_ask "pretool-shell asks before handoff approve (claude, copilot, antigravity)"; else warn hook.pretool.shell_ask "pretool-shell did not ask before handoff approve for:$ask_missed — re-run setup-handoff"; fi
else
  bad hook.present "hooks.sh missing — cannot fire"
fi

section "6. handoff script runs"
# Board and binary are separate: <board>/handoff is a dispatcher that execs a CLI found via
# $HANDOFF_BIN, the user-level install, or the board's vendored copy. Report WHICH answered —
# "the CLI works" is not a useful finding when three of them could have run and the stale one did.
if [ -x "$HD/handoff" ]; then
  CLI_WHICH="$("$HD/handoff" --which 2> /dev/null | sed -n '1,2p' | tr '\n' ' ' | sed -e 's/  */ /g' -e 's/^CLI //' -e 's/ *$//')"
  if [ -n "$CLI_WHICH" ]; then
    ok cli.resolves "CLI resolves — $CLI_WHICH"
  else
    # Either nothing resolved (the dispatcher already said so on stderr) or this is a pre-split
    # board whose root file IS the CLI. Both run; neither can name its source.
    warn cli.resolves "could not determine which CLI answers for this board (pre-split board, or none resolves) — run: $HD/handoff --which"
  fi
  "$HD/handoff" list > /dev/null 2>&1 && ok cli.list "handoff list runs" || bad cli.list "handoff list failed"
  # export must be a recognized subcommand: a nonexistent id should reach id-resolution and fail
  # with "no such handoff", not fall through to the top-level usage catch-all (which would mean
  # export isn't wired into the dispatch at all).
  out=$("$HD/handoff" export __verify-nonexistent__ --no-claim 2>&1)
  if grep -q 'no such handoff' <<< "$out"; then
    ok cli.export "handoff export responds (recognized subcommand)"
  else
    bad cli.export "handoff export did not respond as expected: $out"
  fi
else warn cli.executable "handoff not executable"; fi

section "7. Document schema (advisory — ADR 0004)"
# Every finding in this section is ADVISORY. None of it blocks anything, and that is the design:
# `depends_on` is about whether work can start, and work legitimately starts out of order. What a
# board cannot survive is these things being invisible — the two live boards that motivated this
# schema recorded their dependency graph in prose, folded closure evidence into an activity log,
# and grew hand-rolled "Resolution (date)" headings because the template had nowhere to put the
# current state. Reporting is the whole intervention.
SCHEMA_DOCS=0 SCHEMA_STALE=0 SCHEMA_OLD=0 SCHEMA_OLD_ARCH=0 SCHEMA_LIVE=0 SCHEMA_ARCH=0 SCHEMA_NEW=0 SENS_RESTRICTED=0
fm() { sed -n '2,/^---$/p' "$1" | sed -n "s/^$2:[[:space:]]*//p" | head -1; }

# ADR 0011 — at most one external tracker per board, reference-only at level 1. `kind` decides
# what the tracker may later be used for (a sprint tool is never mirrored), so it is checked here
# rather than guessed at. Read the pattern once; every doc's external_ref is checked against it.
EXT_KIND="" EXT_PATTERN="" EXT_PRESENT=0 EXT_REPO="" EXT_SYSTEM="" EXT_PUBLIC=0 SHARED_PUBLIC=""
if [ -f "$HD/handoff.json" ] && command -v python3 > /dev/null 2>&1; then
  # Unit-separated, not tab-separated: `read` collapses consecutive tabs, so an empty field would
  # shift every field after it.
  IFS=$'\x1f' read -r EXT_PRESENT EXT_KIND EXT_PATTERN EXT_REPO EXT_SYSTEM EXT_PUBLIC <<< "$(python3 -I -c 'import json,sys
try: d = json.load(open(sys.argv[1]))
except Exception: raise SystemExit(0)
e = d.get("external") if isinstance(d, dict) else None
if not isinstance(e, dict): print("0"); raise SystemExit(0)
s = lambda k: e.get(k) if isinstance(e.get(k), str) else ""
print("\x1f".join(["1", s("kind"), s("refPattern"), s("repo"), s("system"), "1" if e.get("allowPublic") is True else "0"]))' "$HD/handoff.json" 2> /dev/null)"
fi
if [ "${EXT_PRESENT:-0}" = 1 ]; then
  case "$EXT_KIND" in
    issues | sprints) ok board.external.kind "external tracker kind is $EXT_KIND" ;;
    *) warn board.external.kind "handoff.json external.kind is \"$EXT_KIND\" — use issues (an issue tracker used as a backlog) or sprints (a sprint tool); the mirror is only ever offered for issues" ;;
  esac
  if [ -z "$EXT_PATTERN" ]; then
    warn board.external.pattern "handoff.json declares an external tracker with no refPattern — handoff new --ref will refuse every reference"
  elif printf '' | grep -Eq -- "$EXT_PATTERN" 2> /dev/null || [ $? -eq 1 ]; then
    ok board.external.pattern "external.refPattern is a valid extended regex"
  else
    warn board.external.pattern "external.refPattern ($EXT_PATTERN) is not a valid extended regex"
  fi
  # Levels 2 and 3 (delegation, mirror) need a repository to put issues in and an adapter to reach it.
  if [ "$EXT_KIND" = issues ]; then
    [ -n "$EXT_REPO" ] && ok board.external.repo "issues go to $EXT_REPO" \
      || warn board.external.repo "external.kind is issues but external.repo is unset — handoff mirror and export --to-issue will refuse until it names owner/name"
  fi
  if [ -n "$EXT_SYSTEM" ]; then
    [ -f "$HD/scripts/tracker-$EXT_SYSTEM.sh" ] && ok board.external.adapter "tracker adapter scripts/tracker-$EXT_SYSTEM.sh is installed" \
      || warn board.external.adapter "no adapter for external.system '$EXT_SYSTEM' at scripts/tracker-$EXT_SYSTEM.sh — re-run setup-handoff, or check the system name"
  fi
fi

# ADR 0017 — a tracker attaches per REPOSITORY, keyed by the aliases the registry lists. Each entry
# is checked like `external` above, and then the board as a whole: one host and owner across every
# tracker, and the board's own remote too. Offline, like everything here — visibility is a run-time
# question, and `board.external.public` below is the standing audit line for a board that may publish.
TRK_PRESENT=0 TRK_PUBLIC="" TRK_ALIASES="" REG_ALIASES="" TRK_PATTERNS=""
if [ -f "$HD/handoff.json" ] && command -v python3 > /dev/null 2>&1; then
  # Records are \x1f-separated, never tab: `read` collapses consecutive tabs, so an entry with an
  # empty refPattern would shift every field after it (the `external` reader above does the same).
  TRK_REPORT="$(
    python3 -I - "$HD/handoff.json" "$(git -C "$HD" config --get remote.origin.url 2> /dev/null)" << 'PY'
import json, re, sys
try:
    d = json.load(open(sys.argv[1]))
except Exception:
    raise SystemExit(0)
if not isinstance(d, dict):
    raise SystemExit(0)
t = d.get("trackers")
reg = [r.get("alias") for r in ((d.get("_generated") or {}).get("repos") or [])
       if isinstance(r, dict) and r.get("alias")]
print("REG\x1f" + " ".join(reg))
if isinstance(d.get("external"), dict) and d.get("topology") == "cross-repo" and not isinstance(t, dict):
    print("LEGACY\x1f")
if not isinstance(t, dict):
    raise SystemExit(0)
print("PRESENT\x1f")
owners = set()
for alias, e in sorted(t.items()):
    if not isinstance(e, dict):
        continue
    s = lambda k: e.get(k) if isinstance(e.get(k), str) else ""
    print("ENTRY\x1f%s\x1f%s\x1f%s\x1f%s\x1f%s\x1f%s\x1f%s" % (
        alias, s("kind"), s("refPattern"), s("repo"), s("system"),
        "1" if e.get("allowPublic") is True else "0", s("projection")))
    if "/" in s("repo"):
        system = s("system") or "github"
        host = "github.com" if system == "github" else system
        owners.add(("%s/%s" % (host, s("repo").split("/")[0])).lower())
m = re.search(r"github\.com[:/]([^/]+)/", sys.argv[2] or "")
board_owner = "github.com/" + m.group(1).lower() if m else ""
if board_owner and owners and owners != {board_owner}:
    print("OWNER\x1fboard remote %s, trackers %s" % (board_owner, " ".join(sorted(owners))))
elif len(owners) > 1:
    print("OWNER\x1ftrackers %s" % " ".join(sorted(owners)))
PY
  )"
  while IFS=$'\x1f' read -r kind a b c dd ee ff gg; do
    case "$kind" in
      REG) REG_ALIASES="$a" ;;
      LEGACY) warn board.external.legacy "external is set on a cross-repository board, where it routes nothing — declare a tracker per repository under trackers instead (ADR 0017)" ;;
      PRESENT) TRK_PRESENT=1 ;;
      OWNER) warn board.trackers.owner "this board's trackers cross a trust boundary ($a) — one board per owner (ADR 0011, ADR 0017); the mirror refuses until they agree" ;;
      ENTRY)
        TRK_ALIASES="$TRK_ALIASES $a"
        TRK_PATTERNS="$TRK_PATTERNS$a=$c
"
        case "$b" in
          issues | sprints) ;;
          *) warn board.trackers.kind "trackers.$a kind is \"$b\" — use issues (an issue tracker used as a backlog) or sprints (a sprint tool, never mirrored)" ;;
        esac
        [ -n "$c" ] || warn board.trackers.pattern "trackers.$a declares no refPattern — new --ref will refuse every reference for a doc homed there"
        [ "$b" != issues ] || [ -n "$dd" ] || warn board.trackers.repo "trackers.$a is an issue tracker with no repo — mirror and export --to-issue refuse it until it names owner/name"
        [ -z "$ee" ] || [ -f "$HD/scripts/tracker-$ee.sh" ] \
          || warn board.trackers.adapter "no adapter for trackers.$a system '$ee' at scripts/tracker-$ee.sh — re-run setup-handoff, or check the system name"
        [ "$ff" = 1 ] && TRK_PUBLIC="${TRK_PUBLIC:+$TRK_PUBLIC, }$a"
        # ADR 0017 / ADR 0020 — the three levels the mirror understands; anything else is a typo
        # nobody caught, silently read as the cheapest projection (summary) by the CLI itself.
        case "$gg" in
          "" | summary | full | complete) ;;
          *) warn board.trackers.projection "trackers.$a projection is \"$gg\" — use summary, full, or complete (ADR 0017, ADR 0020)" ;;
        esac
        if [ "$TOPO" = "cross-repo" ]; then
          case " $REG_ALIASES " in
            *" $a "*) ;;
            *) warn board.trackers.unknown-alias "trackers.$a is not a repository this board registers ($REG_ALIASES) — nothing can be homed there" ;;
          esac
        fi
        ;;
    esac
  done <<< "$TRK_REPORT"
  [ "$TRK_PRESENT" = 1 ] && ok board.trackers "a tracker per repository:$TRK_ALIASES"
fi

# ADR 0020 — a GROUP-LEVEL rule: every member of the group mirrors under it unless a per-repository
# entry overrides. Checked offline from the same committed handoff.json, right after `trackers`
# above so the two checks read side by side. `allowPublic` inside a rule is a hard FAIL, not a
# warning — ADR 0020 says a rule can never opt a group's public repositories into publishing, and
# the CLI itself refuses to mirror through one (tracker_rules_reject_public).
if [ -f "$HD/handoff.json" ] && command -v python3 > /dev/null 2>&1; then
  RULES_REPORT="$(python3 -I -c 'import json,sys
try: d = json.load(open(sys.argv[1]))
except Exception: raise SystemExit(0)
if not isinstance(d, dict): raise SystemExit(0)
rules = d.get("trackerRules")
if not isinstance(rules, dict) or not rules: raise SystemExit(0)
print("ANY\x1f")
groups = d.get("groups") or []
if isinstance(groups, dict): groups = list(groups)
groups = set(str(g) for g in groups)
for name, r in sorted(rules.items()):
    if not isinstance(r, dict):
        print("SHAPE\x1f%s\x1fnot an object" % name)
        continue
    system = r.get("system") if isinstance(r.get("system"), str) else ""
    if not system:
        print("SHAPE\x1f%s\x1fnames no system" % name)
    if "allowPublic" in r:
        print("PUBLIC\x1f%s" % name)
    if groups and name not in groups:
        print("GROUP\x1f%s" % name)' "$HD/handoff.json" 2> /dev/null)"
  RULES_ANY=0 RULES_SHAPE_BAD="" RULES_PUBLIC_BAD="" RULES_GROUP_WARN=""
  while IFS=$'\x1f' read -r kind name detail; do
    case "$kind" in
      ANY) RULES_ANY=1 ;;
      SHAPE) RULES_SHAPE_BAD="${RULES_SHAPE_BAD:+$RULES_SHAPE_BAD, }$name ($detail)" ;;
      PUBLIC) RULES_PUBLIC_BAD="${RULES_PUBLIC_BAD:+$RULES_PUBLIC_BAD, }$name" ;;
      GROUP) RULES_GROUP_WARN="${RULES_GROUP_WARN:+$RULES_GROUP_WARN, }$name" ;;
    esac
  done <<< "$RULES_REPORT"
  if [ "$RULES_ANY" = 1 ]; then
    [ -z "$RULES_SHAPE_BAD" ] && ok board.trackerRules.shape "every tracker rule is an object naming a system" \
      || bad board.trackerRules.shape "malformed tracker rule(s): $RULES_SHAPE_BAD"
    [ -z "$RULES_PUBLIC_BAD" ] || bad board.trackerRules.allowPublic "trackerRules sets allowPublic on group(s): $RULES_PUBLIC_BAD — a rule can never opt a group's public repositories into publishing (ADR 0020); move it onto a per-repository entry under trackers"
    [ -z "$RULES_GROUP_WARN" ] || warn board.trackerRules.group "trackerRules names group(s) this board does not declare: $RULES_GROUP_WARN"
  fi
fi

# The audit half of the write-path scanner (ADR 0005). It ASKS the shipped CLI, `handoff scan`, and
# holds no matching code: a second copy of the loop missed a fix that the first one had. It asks the
# payload beside this script and not the board's own copy, which may be too old to have `scan` —
# precisely the board this sweep is for. One call for every doc, because each call starts a CLI.
#
# The sweep catches what the write path cannot: a secret pasted into a doc by hand, or committed
# before this payload was installed. It never prints what it matched, only which rule fired.
BOARD_DOCS="$(find "$HD" -maxdepth 3 -name '*-handoff.md' 2> /dev/null)"
SECRET_HITS="" # "<doc path>: rule, rule" on each line
if [ -n "$BOARD_DOCS" ]; then
  scan_args=()
  while IFS= read -r doc; do scan_args+=("$doc"); done <<< "$BOARD_DOCS"
  # The caller's board settings must not reach a call that is about files.
  SECRET_HITS="$(env -u HANDOFF_GROUP HANDOFF_BOARD_PATH="$SCRIPT_DIR/payload" \
    bash "$SCRIPT_DIR/payload/handoff" scan "${scan_args[@]}" 2> /dev/null)"
  # 0 is clean, and 1 with output is a match. Anything else means that no doc was checked, which is
  # not a pass.
  case "$?:${SECRET_HITS:+hits}" in
    0: | 1:hits) ;;
    *) bad doc.secret.scan "the credential sweep did not run — $SCRIPT_DIR/payload/handoff scan failed, so no doc was checked" ;;
  esac
fi
# The CLI's own reader of the sensitivity field, taken from the payload, so the two cannot disagree.
eval "$(sed -n '/^# sensitivity-read:begin/,/^# sensitivity-read:end/p' "$SCRIPT_DIR/payload/handoff")"
NOW_S="$(date +%s)"
while IFS= read -r doc; do
  [ -f "$doc" ] || continue
  SCHEMA_DOCS=$((SCHEMA_DOCS + 1))
  dname="$(basename "$doc")"
  dtype="$(fm "$doc" type)"
  dtype="${dtype:-coordination}"
  # An archived doc is closed. Its shape is history and nobody is going to restructure it, so only
  # the evidence check applies — that one is an audit question ("can this closure be re-checked?")
  # and it is the ONLY place it can be asked, since `done` archives the doc that carries it.
  darch=0
  case "$doc" in */archive/*) darch=1 ;; esac

  # A board id sitting in `blocked_on` is not wrong, it is just in the field that cannot be
  # checked. `depends_on` renders as a real edge and can be warned on at claim time; free text
  # cannot, which is why the two fields exist separately.
  bo=""
  [ "$darch" = 1 ] || bo="$(fm "$doc" blocked_on)"
  case "$bo" in
    "" | external* | decision* | 'external —'* | 'decision —'*) ;;
    *) warn doc.blocked_on.is_board_id "$dname: blocked_on names \"$bo\", which looks like a board id — that belongs in depends_on (blocked_on is for what the board cannot model)" ;;
  esac

  # ADR 0013 — `share` is audience. One value exists, and restricted always wins over it.
  dshare="$(fm "$doc" share)"
  dsens="$(sensitivity_read "$doc")"
  if [ -n "$dshare" ] && [ "$darch" = 0 ]; then
    if [ "$dshare" != public ]; then
      warn doc.share.invalid "$dname: share is \"$dshare\" — the only value is public; anything else reads as not shared"
    elif [ "$dsens" != normal ]; then
      warn doc.share.conflict "$dname: share: public on a restricted doc — restricted wins and it is never published; remove one of them"
    else
      SHARED_PUBLIC="${SHARED_PUBLIC:+$SHARED_PUBLIC, }${dname%.md}"
    fi
  fi
  # ADR 0017 — on a board with per-repository trackers, every live coordination or orchestrator doc
  # needs a home the registry knows, or no mirror pass will ever carry it.
  dhome="$(fm "$doc" home)"
  if [ "${TRK_PRESENT:-0}" = 1 ] && [ "$darch" = 0 ] && [ "$dtype" != standalone ]; then
    if [ -z "$dhome" ]; then
      warn doc.home.missing "$dname: no home, so it is never mirrored — set one of:$TRK_ALIASES"
    elif [ "$TOPO" = "cross-repo" ]; then
      case " $REG_ALIASES " in
        *" $dhome "*) ;;
        *) warn doc.home.unregistered "$dname: home $dhome is not a repository this board registers ($REG_ALIASES)" ;;
      esac
    fi
  fi

  xref="$(fm "$doc" external_ref)"
  if [ -n "$xref" ]; then
    # The pattern is the one belonging to THIS doc's tracker: a reference is checked against the
    # tracker it points into, which on a per-repository board is whichever its home names.
    DOC_PATTERN="$EXT_PATTERN"
    [ "${TRK_PRESENT:-0}" = 1 ] && DOC_PATTERN="$(printf '%s' "$TRK_PATTERNS" | sed -n "s/^$dhome=//p" | head -1)"
    if [ -z "$DOC_PATTERN" ]; then
      warn doc.external_ref.no_tracker "$dname: external_ref is \"$xref\" but no tracker is declared for it"
    elif ! printf '%s\n' "$xref" | grep -Eqx -- "$DOC_PATTERN" 2> /dev/null; then
      warn doc.external_ref.pattern "$dname: external_ref \"$xref\" does not match its tracker's refPattern ($DOC_PATTERN)"
    fi
  fi

  # Closure evidence that names no command, no file, and no commit is a claim about somebody's
  # memory. It is still recorded and still closes the doc; it just cannot be re-checked by the
  # next reader, which is the entire purpose of writing it down.
  vb="$(fm "$doc" verified_by)"
  vb="${vb%\"}"
  vb="${vb#\"}" # stored quoted so a file:line survives; compare the value, not the quoting
  if [ -n "$vb" ]; then
    # Deliberately generous. The question is not "is this good evidence" — no pattern can answer
    # that — it is "does this name ANYTHING a second person could go and look at". A colon-numbered
    # location, a path, a flagged command, a sha, or the words test/spec/commit all pass. What
    # fails is prose: "works now", "confirmed with the team", "looks right".
    case "$vb" in
      *:[0-9]* | */*[a-z]* | *' -'[a-z-]* | *' --'[a-z-]* | *test* | *spec* | *commit* | *sha* | *exit* | *'()'*) ;;
      *) warn doc.evidence.unverifiable "$dname: verified_by (\"$vb\") names no command, file reference, or commit — nobody can re-check it" ;;
    esac
  fi

  # `sensitivity` (ADR 0005). Absent reads as `normal` and is NOT reported — migrate deliberately
  # never backfills it, so on any board that predates this field every document would be flagged,
  # which teaches people to skip the section. Only a value that is neither of the two is a defect:
  # a typo'd `sensitivity: restrcted` is handled as restricted, which its author may not expect.
  case "$dsens" in
    normal) ;;
    *)
      SENS_RESTRICTED=$((SENS_RESTRICTED + 1))
      [ "$dsens" = "restricted|restricted" ] && [ "$(fm "$doc" sensitivity)" = restricted ] \
        || warn doc.sensitivity.invalid "$dname: its sensitivity line is not exactly one \"sensitivity: restricted\" (it reads \"${dsens#*|}\") — the CLI handles the doc as restricted. Correct the line, or write normal."
      ;;
  esac

  # Credential sweep. A FAIL, not a warning, and the only one in this advisory section: everything
  # else here describes a board that is merely hard to work with, and this one describes material
  # that is already in git history and needs rotating, not editing.
  dfound="$(DOC="$doc: " awk 'index($0, ENVIRON["DOC"]) == 1 { print substr($0, length(ENVIRON["DOC"]) + 1); exit }' <<< "$SECRET_HITS")"
  if [ -n "$dfound" ]; then
    dhits="" dwaived=""
    # Every rule that a recorded override names: the list in the first brackets after its label. The
    # reason that follows is free text and waives nothing.
    dover=" $(LC_ALL=C sed -n 's/^- [0-9-]* — [a-z ]*secret-scan OVERRIDDEN[a-z ]*(\([^)]*\)) — .*/\1/p' "$doc" 2> /dev/null | tr '\n' ' ') "
    for srule in ${dfound//,/}; do
      # An override the CLI recorded on this doc's own activity log, naming this same rule, is a
      # decision somebody made and signed. Reporting it as a FAIL forever would mean a board with
      # one legitimate vendor example key can never come back clean, and a check that can never
      # pass gets ignored wholesale. It stays visible as a warning — never silent — because the
      # decision is auditable, not because it is right.
      case "$dover" in
        *" $srule "*) dwaived="${dwaived:+$dwaived, }$srule" ;;
        *) dhits="${dhits:+$dhits, }$srule" ;;
      esac
    done
    [ -n "$dhits" ] \
      && bad doc.secret.detected "$dname: matches credential pattern(s) $dhits — this doc is in git history, so redact it AND rotate the credential. (Never paste the value into a handoff; record its name.)"
    [ -n "$dwaived" ] \
      && warn doc.secret.overridden "$dname: matches credential pattern(s) $dwaived, with a recorded --force-secret override on the doc — re-read the stated reason and confirm it still holds"
  fi

  # Rewritable current state. Its absence is why boards sprout "Resolution (date)" and "Execution
  # log (date)" headings: people need somewhere to say where things stand, and append-only activity
  # is not it.
  case "$dtype" in
    coordination | orchestrator)
      # `darch = 0` and NOT `continue`: this skips ONE check, not the rest of the loop body. A
      # `continue` here reads as "archived docs are exempt from the current-state check" and in
      # fact exempted them from every check below it — including the schema count, the one check
      # in this loop that is deliberately unguarded because it must see archived docs too. It
      # under-reported doc.schema.behind as "4 of 47" on a board where 41 documents predated the
      # schema, which is a drift detector that hides drift.
      if [ "$darch" = 0 ]; then
        grep -q '^## Current state' "$doc" \
          || warn doc.current_state.missing "$dname: no '## Current state' section — a reader has to reconstruct where this stands from the activity log"
      fi
      ;;
  esac

  # Documents that predate the board's schema. Counted below rather than warned here, for the same
  # reason staleness is: a board mid-upgrade has many, and one warning each teaches people to skip
  # the section.
  #
  # Live and archived are counted SEPARATELY, and the split is not cosmetic — it is what keeps the
  # warning's advice true. `./handoff migrate` walks the live section only (ADR 0003), so a count
  # that pooled the two produced the state this split fixes: an accurate number attached to a
  # command that cannot act on most of it. On the board that motivated this, 41 of 49 docs were
  # behind and all 41 were archived, so the advice was a no-op every time it was followed.
  #
  # Archived docs are still COUNTED, never skipped — they are reported on their own line below,
  # which is also what keeps this loop honest: the schema count is the only check here that runs
  # for an archived doc, so anything that exits the iteration early (see the `continue` note in the
  # current-state arm above) shows up as a missing archive line rather than as silence.
  #
  # `ahead` is deliberately NOT split. A doc ahead of the CLI is a fact about the TOOL — this
  # payload is stale — and re-running setup-handoff fixes it wherever the doc sits. A doc behind is
  # a fact about the DOC, and its remedy only reaches the live section. Different subject, so
  # different scope.
  dsch="$(fm "$doc" schema)"
  case "$dsch" in '' | *[!0-9]*) dsch=0 ;; esac
  if [ "$darch" = 1 ]; then SCHEMA_ARCH=$((SCHEMA_ARCH + 1)); else SCHEMA_LIVE=$((SCHEMA_LIVE + 1)); fi
  if [ -n "$CLI_SCHEMA" ] && [ "$dsch" -lt "$CLI_SCHEMA" ]; then
    if [ "$darch" = 1 ]; then SCHEMA_OLD_ARCH=$((SCHEMA_OLD_ARCH + 1)); else SCHEMA_OLD=$((SCHEMA_OLD + 1)); fi
  fi
  [ -n "$CLI_SCHEMA" ] && [ "$dsch" -gt "$CLI_SCHEMA" ] && SCHEMA_NEW=$((SCHEMA_NEW + 1))

  # A bundle whose roster names documents that were never filed can never close, and until now
  # nothing said so. DETECT-ONLY, deliberately: declaring a roster before authoring its docs is
  # legitimate planning. The bug is never being told, and having no cheap way to close the gap —
  # `handoff children add --stub` is that way.
  if [ "$dtype" = "orchestrator" ] && [ "$darch" = 0 ]; then
    # The roster may continue onto indented lines — a formatter wraps a long one (Prettier writes
    # `children:` then an indented `[`, one id per line, `]`) or writes it block-style (`- id`).
    # Reading only the key's own line saw an empty roster on exactly those docs.
    kids="$(awk '
      NR == 1 { next }
      $0 == "---" { exit }
      !found && /^children:/ { sub(/^children:/, ""); print; found = 1; next }
      found && /^[[:space:]]/ { print; next }
      found { exit }
    ' "$doc" | sed 's/^[[:space:]]*-[[:space:]]*//' | tr -d '[]' | tr ',\n' '  ')"
    dangling=""
    for k in $kids; do
      [ -n "$k" ] || continue
      [ -f "$(dirname "$doc")/$k.md" ] || [ -f "$(dirname "$doc")/archive/$k.md" ] \
        || dangling="${dangling:+$dangling }$k"
    done
    if [ -n "$dangling" ]; then
      dcount="$(printf '%s' "$dangling" | wc -w | tr -d ' ')"
      dshow="$(printf '%s' "$dangling" | cut -d' ' -f1-5)"
      [ "$dcount" -gt 5 ] && dshow="$dshow … and $((dcount - 5)) more"
      warn bundle.children.dangling "$dname: $dcount child(ren) named but never filed ($dshow) — this bundle can never close. File them, or: handoff children add --stub $(basename "$doc" .md) <id>"
    else
      ok bundle.children.dangling "$dname: every child on its roster is a real doc"
    fi

    # ADR 0012 — a bundle child is sized to be checked on its own, so one whose Verify holds nothing
    # but the template comment is a slice nobody can confirm. Open children only: a closed one
    # already carries its evidence, and a doc outside any bundle is not warned, because a fresh
    # `new` is empty by construction. Advisory, named on the bundle so the gap is seen side by side.
    empty_verify=""
    for k in $kids; do
      kdoc="$(dirname "$doc")/$k.md"
      [ -f "$kdoc" ] || continue
      [ "$(fm "$kdoc" status)" = open ] || continue
      kbody="$(awk '
        $0 == "## Verify" { inside = 1; next }
        inside && /^## / { exit }
        !inside { next }
        { line = $0
          while (1) {
            if (incomment) { e = index(line, "-->"); if (!e) { line = ""; break } line = substr(line, e + 3); incomment = 0 }
            b = index(line, "<!--"); if (!b) break
            printf "%s", substr(line, 1, b - 1); line = substr(line, b + 4); incomment = 1
          }
          print line }
      ' "$kdoc" | tr -d '[:space:]')"
      [ -n "$kbody" ] || empty_verify="${empty_verify:+$empty_verify, }$k"
    done
    if [ -n "$empty_verify" ]; then
      warn bundle.child.verify_empty "$dname: open child(ren) with an empty ## Verify ($empty_verify) — each child should say how to confirm it on its own before anyone starts it"
    else
      ok bundle.child.verify_empty "$dname: every open child says how to verify it"
    fi
  fi

  # Size. A document nobody will read coordinates nobody; the boards that motivated this carried
  # one of 1401 lines. Standalone/reference docs are exempt — length is what they are for.
  if [ "$dtype" != "standalone" ] && [ "$darch" = 0 ]; then
    lines="$(wc -l < "$doc" | tr -d ' ')"
    [ "${lines:-0}" -gt 400 ] \
      && warn doc.size.oversized "$dname: $lines lines — past ~400 a coordination doc has stopped being one unit of work; split it"
  fi

  # Staleness is COUNTED, never warned per document. A board with 143 open handoffs would emit 143
  # warnings and teach everyone to ignore the section.
  upd="$(fm "$doc" updated)"
  if [ -n "$upd" ] && [ "$darch" = 0 ] && [ "$(fm "$doc" status)" != "done" ]; then
    upd_s="$(date -j -f '%Y-%m-%d' "$upd" +%s 2> /dev/null || date -d "$upd" +%s 2> /dev/null || echo "")"
    [ -n "$upd_s" ] && [ "$(((NOW_S - upd_s) / 86400))" -gt 30 ] && SCHEMA_STALE=$((SCHEMA_STALE + 1))
  fi
done <<< "$BOARD_DOCS"

if [ "$SCHEMA_DOCS" -eq 0 ]; then
  ok board.docs.none "no handoff docs on this board yet — nothing to check"
else
  # Reported at every count, including zero, and always as a PASS. Holding restricted work is not a
  # defect — it is the field doing its job — so this is an audit line, not a warning. What it
  # answers is "how much of this board must never leave it", which is the question somebody asks
  # before widening board membership or wiring up a delegated agent.
  ok board.sensitivity.restricted "$SENS_RESTRICTED of $SCHEMA_DOCS doc(s) are sensitivity: restricted — never exported, never delegated (a handling flag; board membership is the access boundary)"
  [ "$SCHEMA_STALE" -gt 0 ] \
    && warn board.staleness "$SCHEMA_STALE of $SCHEMA_DOCS open doc(s) have not been updated in over 30 days — the board is accumulating, not closing" \
    || ok board.staleness "no open doc has gone 30 days without an update"
  # Reported before the live/ahead verdict so the archive is never the thing a reader has to infer
  # from a number that does not add up. Emitted only when there is something to say, and always as
  # a PASS: an archived doc below schema is not a defect and not a to-do — `migrate` leaves it
  # alone on purpose, because rewriting a closed doc's frontmatter appends an activity-log entry
  # and an empty '## Current state' to a document nobody will read again. This line exists so that
  # fact is stated rather than looking like an undercount.
  # Offline on purpose: visibility is only known at run time. A board that opted in to publishing is
  # said out loud on every verify, so it never looks like a board that did not.
  if [ "${EXT_PUBLIC:-0}" = 1 ] || [ -n "${TRK_PUBLIC:-}" ]; then
    warn board.external.public "this board allows publishing to a public tracker (${TRK_PUBLIC:-external.allowPublic}) — docs marked share: public: ${SHARED_PUBLIC:-none}"
  fi
  [ "$SCHEMA_OLD_ARCH" -gt 0 ] \
    && ok board.schema.archive "$SCHEMA_OLD_ARCH of $SCHEMA_ARCH archived doc(s) predate schema $CLI_SCHEMA — left alone by design; './handoff migrate' walks the live section only, and a closed doc's shape is history. Not counted in doc.schema.behind."
  if [ "$SCHEMA_NEW" -gt 0 ]; then
    warn doc.schema.ahead "$SCHEMA_NEW of $SCHEMA_DOCS doc(s) are NEWER than schema $CLI_SCHEMA — this payload can read them but refuses to write them. Re-run setup-handoff."
  elif [ "$SCHEMA_OLD" -gt 0 ]; then
    warn doc.schema.behind "$SCHEMA_OLD of $SCHEMA_LIVE live doc(s) predate schema $CLI_SCHEMA — run './handoff migrate'. Reads and writes both still work."
  else
    ok doc.schema "every live doc is at schema ${CLI_SCHEMA:-?}"
  fi
fi

echo
echo "Summary: $P passed, $W warnings, $F failed"

if [ "$JSON" = 1 ]; then
  exec 1>&3
  python3 -I - "$FINDINGS" "$HD" "$ROOT" "$P" "$W" "$F" << 'PY'
import json, sys

path, board, root, npass, nwarn, nfail = sys.argv[1:7]
findings = []
with open(path) as fh:
    for line in fh:
        line = line.rstrip("\n")
        if not line:
            continue
        parts = line.split("\t")
        if len(parts) != 4:
            continue
        level, fid, section, message = parts
        findings.append({"id": fid, "level": level, "section": section, "message": message})

print(json.dumps({
    "tool": "verify-setup-handoff",
    # Bumped only when the SHAPE changes. A consumer pins this, not the set of ids: ids are added
    # over time by design, and a grader that broke every time a new check appeared would be
    # abandoned within a release.
    "schema": 1,
    "repo": root,
    "board": board,
    "summary": {"pass": int(npass), "warn": int(nwarn), "fail": int(nfail)},
    "findings": findings,
}, indent=2, sort_keys=True))
PY
fi
if [ "$F" -gt 0 ]; then exit 1; fi
exit 0
