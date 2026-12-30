#!/usr/bin/env bash
# Handoff hooks — makes the claim/release protocol self-enforcing.
# Wired into each tool's hook config by setup-handoff (see the skill).
# Usage: hooks.sh --kind sessionstart|pretool-edit|pretool-shell|posttool-edit|stop [--tool claude|gemini|copilot|antigravity] [--repo <name>] [--project-dir <path>]
#
# Every kind reads the hook's JSON payload on stdin. Identity is the payload's
# session_id, which `handoff claim` records verbatim into .locks/<id>/owner as
# `session=` — that equality is the whole basis of the lease gate.
#
# JSON is parsed with python3 (this repo standardises on python3, not jq), with a
# sed fallback. FAIL-SAFE: if the payload cannot be parsed for a handoff-doc edit,
# the edit is DENIED (never silently allowed) — but ordinary repo files are never
# blocked. setup-handoff refuses hard enforcement unless python3 is present, so
# this path is only reached if the toolchain breaks after install.
set -uo pipefail

# A temp file or directory under $TMPDIR. On macOS, `mktemp` with no template ignores $TMPDIR and
# writes to the per-user system temp folder, which a shell sandbox that allows only $TMPDIR refuses.
# A template under $TMPDIR works on macOS and on Linux. Pass `-d` for a directory.
mktemp_tmpdir() { # [-d] -> path of a new temp file, or directory with -d
  local d="${TMPDIR:-/tmp}"
  mktemp "$@" "${d%/}/handoff.XXXXXX"
}

# hooks.sh lives at <board>/scripts/hooks.sh, so the board root is its PARENT — everything below
# (docs, .locks/, config) is resolved from there. The flat fallback covers a board installed before
# the restructure whose settings.json still points at <board>/hooks.sh: there is no sibling
# `handoff` CLI one level up, so DIR stays put and the old layout keeps working until the installer
# is re-run. Probe for the CLI rather than the directory name — a board may be installed anywhere.
SELF_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [ -f "$SELF_DIR/../handoff" ]; then
  DIR="$(cd "$SELF_DIR/.." && pwd)"
else
  DIR="$SELF_DIR"
fi
# The board as the file system knows it. $DIR stays logical for every message and lock path; PDIR is
# what an edited path is matched against after canon_path, so a doc named through a symlinked
# directory (macOS /var against /private/var) or in another letter case still reads as that doc.
# The external pwd, not the builtin: bash's `pwd -P` resolves symlinks but keeps every other
# component as typed, while getcwd() returns the spelling on disk. Absolute, so PATH cannot swap it.
phys_pwd() { /bin/pwd -P 2> /dev/null || pwd -P; }
PDIR="$(cd "$DIR" && phys_pwd)"
LOCKS="$DIR/.locks"
KIND=""
REPO=""
TOOL="claude"
PROJECT_DIR=""
# Each flag shifts 2 (flag + value) when a value is present, but only 1 when it's the last
# argument (`${2:-}` silently reads empty rather than erroring, so `shift 2` on a lone trailing
# flag would try to shift past the end of $@ — a no-op that never advances $#, spinning this loop
# forever and hanging the tool session that invoked the hook). The arithmetic guarantees the loop
# always advances by at least 1, so a missing value degrades to an empty flag value instead of a
# hang — consistent with this file's general rule that a hook must never hard-fail the session.
#
# A value that itself starts with "--" is rejected too — it is the NEXT flag, not this flag's
# value. Without this, a command like `--kind --tool sessionstart` would set KIND="--tool", shift
# past it, and leave "sessionstart" as a stray positional that the `*) shift ;;` arm silently
# drops — the hook then hits no known --kind case and exits 0 with no output, i.e. the request is
# dropped with no trace. Reject-and-warn instead: this file's contract is that a malformed hook
# command is a misconfiguration to surface, never a reason to hard-fail or hang the caller's tool
# session (see the failure mode above), so on rejection we warn to stderr, leave the flag empty,
# and shift only 1 — the rejected token stays in $@ to be read again as the next flag.
while [ $# -gt 0 ]; do
  case "$1" in
    --kind | --repo | --tool | --project-dir)
      flag="$1"
      val=""
      if [ $# -gt 1 ] && [ "${2#--}" = "$2" ]; then
        val="$2"
        shift 2
      else
        [ $# -gt 1 ] && echo "hooks.sh: warning: $flag has no value (next token '$2' looks like a flag); ignoring $flag" >&2
        shift 1
      fi
      case "$flag" in
        --kind) KIND="$val" ;;
        --repo) REPO="$val" ;;
        --tool) TOOL="$val" ;;
        --project-dir) PROJECT_DIR="$val" ;;
      esac
      ;;
    *) shift ;;
  esac
done

# pretool-shell is advice, not a gate (ADR 0031): it asks the person before a shell command runs
# `handoff approve`, and says nothing otherwise. It never denies, and any failure means no answer.
# It runs before the board setup below because it fires on every shell command and needs no board.
# Gemini CLI documents no "ask" decision, so it is never wired there and answers nothing if wired
# by hand.
# Antigravity has one: its run_command sends the command as toolCall.args.CommandLine.
if [ "$KIND" = pretool-shell ]; then
  case "$TOOL" in claude | copilot | antigravity) ;; *) exit 0 ;; esac
  command -v python3 > /dev/null 2>&1 || exit 0
  # The program goes in as argv and the payload stays on stdin. As argv the payload hit the argument
  # cap on a large command, python never ran, and the advice was skipped without a word.
  python3 -I -c '
import json, re, sys
tool, raw = sys.argv[1], sys.stdin.read()
try:
    d = json.loads(raw)
    ti = d.get("tool_input")
    if ti is None:
        ti = d.get("toolArgs")
    if ti is None and isinstance(d.get("toolCall"), dict):
        ti = d["toolCall"].get("args")
    if isinstance(ti, str):
        ti = json.loads(ti)
    cmd = (ti.get("command") or ti.get("CommandLine")) if isinstance(ti, dict) else None
except Exception:
    sys.exit(0)
if isinstance(cmd, str):
    cmd = re.sub(r"\\\r?\n", " ", cmd)  # a backslash-newline joins two lines into one command
if not isinstance(cmd, str) or not re.search(
    r"(?:^|[\s/;&|(`\x27\"])handoff(?:-cli)?[\x27\"]?\s+[\x27\"]?approve(?=$|[\s;&|)`\x27\"])", cmd
):
    sys.exit(0)
reason = ("This command names `handoff approve`, so it may sign an approval. An approval records "
          "that a person reviewed this handoff. Approve it yourself, and touch the key only if you "
          "meant to.")
event = "preToolUse" if tool == "copilot" else "PreToolUse"
out = {"hookSpecificOutput": {"hookEventName": event,
    "permissionDecision": "ask", "permissionDecisionReason": reason}}
if tool == "copilot":  # the hooks reference documents top-level fields
    out = {"permissionDecision": "ask", "permissionDecisionReason": reason, **out}
elif tool == "antigravity":  # agy reads a top-level decision and reason
    out = {"decision": "ask", "reason": reason}
print(json.dumps(out))
' "$TOOL" 2> /dev/null
  exit 0
fi

# Configuration comes from config.sh — see the precedence note there. Identity used to be
# DECLARED in the hook command as a HANDOFF_REPO= prefix; it is now DISCOVERED from the consuming
# repo's own config. Resolution order is deliberate: --project-dir is exact and tool-provided,
# the git toplevel is a cwd-dependent guess, and neither existing is correct for a standalone
# board operated directly.
#
# Two places here used to trust a chained `||` to fail closed, and both are wrong for the same
# underlying reason: command substitution swallows the exit status of what ran INSIDE it, so
# whatever wraps the substitution (a bare `.`, or `eval`) reports its OWN status, never the
# callee's.
#   1. Sourcing config.sh: `. A 2>/dev/null || . B` — if BOTH files are missing, the `.` fails
#      with 127, but that never reaches a `||` check because there's no B being compared against;
#      it just runs on. Fixed with an explicit if/elif/else that checks each candidate itself.
#   2. Loading config: `eval "$(handoff_config_load ...)" || exit 0` — when the function ITSELF
#      fails (malformed board or repo config.json, or python3 missing while a config.json exists)
#      it prints nothing and returns 3, but `eval` reports the status of evaluating that (empty)
#      string, which is 0 — so `|| exit 0` never fires, every HC_* stays unset, and the script
#      dies under `set -u` on the first read, crashing BEFORE any deny/allow decision is emitted.
#      Fixed by capturing the function's own output into a plain variable first (a plain
#      assignment DOES propagate the command substitution's exit status), branching on THAT, and
#      only then evaluating the captured text.
#
# Unlike the `handoff` CLI (which hard-exits on either failure), THIS hook must never hard-fail the
# user's editing session — a pretool hook that dies breaks ordinary edits — and must never silently
# disable the deny gate either. So EITHER failure (config.sh missing, or handoff_config_load itself
# failing) falls back to built-in defaults (the gate only needs to know the board directory, which
# it already has via $DIR; it does not need config to enforce leases). The degradation is recorded
# in CONFIG_MISSING and, sessionstart only (pretool/posttool/stop stay silent and fast), surfaced
# to the user.
CONFIG_MISSING=0
CONFIG_MISSING_WHY=""
# shellcheck disable=SC1091
if [ -f "$DIR/scripts/config.sh" ]; then
  . "$DIR/scripts/config.sh"
elif [ -f "$DIR/config.sh" ]; then
  . "$DIR/config.sh"
else
  CONFIG_MISSING=1
  CONFIG_MISSING_WHY="scripts/config.sh is missing"
fi

if [ "$CONFIG_MISSING" != "1" ]; then
  REPO_DIR="$PROJECT_DIR"
  [ -z "$REPO_DIR" ] && REPO_DIR="$(git rev-parse --show-toplevel 2> /dev/null || true)"
  _hc_out=""
  if _hc_out="$(handoff_config_load "$DIR" "$REPO_DIR")"; then
    eval "$_hc_out"
  else
    # config.sh loaded fine; the failure is the config it read — a malformed board or repo
    # config.json, or python3 going missing between install and now. Distinct from the
    # "config.sh itself is absent" case above, and the message must say which one happened.
    CONFIG_MISSING=1
    CONFIG_MISSING_WHY="config.json could not be read (malformed JSON, or python3 is missing) — see: $DIR/scripts/config.sh handoff_config_load"
  fi
fi

if [ "$CONFIG_MISSING" = "1" ]; then
  HC_TOPOLOGY="single-repo"
  HC_REPO_NAME=""
  HC_GROUP=""
  HC_GROUPS=""
  HC_GROUP_LAYOUT=""
  HC_TTL_HOURS=4
  HC_ALLOW_VERIFY_CMD=0
  HC_BOARD_PATH=""
  HC_HANDLE=""
fi

TOPOLOGY="$HC_TOPOLOGY"
# Overridable by env for the same reason every other setting is: a test, and a developer with two
# logins. Empty is the normal state and simply means "no reviewer pointer is about me".
ME_HANDLE="${HANDOFF_HANDLE:-$HC_HANDLE}"
TTL_HOURS="${HANDOFF_TTL_HOURS:-$HC_TTL_HOURS}"
[ -z "$REPO" ] && REPO="${HANDOFF_REPO:-$HC_REPO_NAME}"

# Relative board path used in every hint/deny message. HANDOFF_HDPATH is LEGACY and nothing sets
# it any more: payloads before 22 baked it into each tool's hook command, and those installs are
# still out there, so it wins where it is present. Otherwise the consumer's own
# .agents/handoff.json `board`, which is what a cross-repo install records. Falls back to the
# in-repo default for single-repo boards. This is a hint path, not a board override — the board
# override is HANDOFF_BOARD_PATH and it is read by the CLI, not by this gate.
hd="${HANDOFF_HDPATH:-${HC_BOARD_PATH:-.agents/handoff}}"
# The configured path can name another place than the board that is running: a board cloned inside the
# repo with no handoff.local.json, or a linked worktree, where a relative path starts from the wrong
# folder. Every message ends in a command, so print a path that exists.
_hroot="${REPO_DIR:-${PROJECT_DIR:-$PWD}}"
case "$hd" in /*) _hboard="$hd" ;; *) _hboard="$_hroot/$hd" ;; esac
if ! [ "$_hboard" -ef "$DIR" ]; then
  if [ "$_hroot/.agents/handoff" -ef "$DIR" ]; then hd=".agents/handoff"; else hd="$DIR"; fi
fi

# --- is there a CLI at all? ------------------------------------------------------------
# Two failures used to look identical to this gate, and treating them the same way was wrong in
# opposite directions:
#
#   * The hook PAYLOAD cannot be parsed. We cannot tell who is editing, so we cannot tell whether
#     they hold the lease. That stays fail-CLOSED: refusing one edit is recoverable, admitting an
#     unverified one silently is not.
#   * No `handoff` CLI resolves for this board. Nothing is ambiguous here — we simply cannot offer
#     the fix. Every deny message this gate emits ends in "claim it first: <board>/handoff claim
#     …", and that command does not exist. Denying anyway locks someone out of their own repo with
#     an instruction they cannot follow, and the rational response is to delete the hook. So this
#     one fails OPEN: edits proceed, and the session banner says loudly that the gate is off.
#
# Pure file tests, no subprocess — this runs on every single edit.
CLI_OK=0
if command -v handoff_cli_resolve > /dev/null 2>&1; then
  handoff_cli_resolve "$DIR" > /dev/null 2>&1 && CLI_OK=1
elif [ -f "$DIR/handoff" ]; then
  # config.sh is missing or predates the resolver, so the ladder is unknowable from here. A file at
  # the board root is the only signal left, and on such a board it IS the CLI.
  CLI_OK=1
fi

# group sections — mirror the handoff CLI so the gate, session board, and lease lookups act inside
# this repo's own section. LAYOUT is board-global (config); GROUP is this repo's section, wired into
# the hook command as $HANDOFF_GROUP. Both empty on a flat board => every path is exactly as before.
LAYOUT="${HANDOFF_GROUP_LAYOUT:-$HC_GROUP_LAYOUT}"
slug() { printf '%s' "$1" | tr '[:upper:]' '[:lower:]' | tr -c 'a-z0-9' '-' | sed -e 's/--*/-/g' -e 's/^-//' -e 's/-$//'; }
GROUP="${HANDOFF_GROUP:-$HC_GROUP}"
[ -n "$GROUP" ] && GROUP="$(slug "$GROUP")"
sec_dir() { if [ "$LAYOUT" = "subfolder" ] && [ -n "$GROUP" ]; then printf '%s' "$DIR/$GROUP"; else printf '%s' "$DIR"; fi; }
arch_file() { # id -> archived doc path in this section
  case "$LAYOUT" in
    subfolder) [ -n "$GROUP" ] && {
      printf '%s' "$DIR/$GROUP/archive/$1.md"
      return
    } ;;
    prefix) [ -n "$GROUP" ] && {
      printf '%s' "$DIR/archive/$GROUP--$1.md"
      return
    } ;;
  esac
  printf '%s' "$DIR/archive/$1.md"
}
drift_file() { # -> this section's generated tracker-drift report (ADR 0014)
  case "$LAYOUT" in
    subfolder) [ -n "$GROUP" ] && {
      printf '%s' "$DIR/$GROUP/TRACKER-DRIFT.md"
      return
    } ;;
    prefix) [ -n "$GROUP" ] && {
      printf '%s' "$DIR/TRACKER-DRIFT-$GROUP.md"
      return
    } ;;
  esac
  printf '%s' "$DIR/TRACKER-DRIFT.md"
}
# The drift report's table rows, read with sed alone: this runs on every session start and must not
# be the reason one is slow. Absent file — the normal, quiet state — means no drift and no cost.
drift_rows() { # -> id<TAB>number<TAB>board-status<TAB>tracker-state
  local out
  out="$(drift_file)"
  [ -f "$out" ] || return 0
  sed -n 's/^| \([^ |][^|]*\) | #\([0-9]*\) | \([^|]*\) | \([^|]*\) |$/\1\t\2\t\3\t\4/p' "$out" \
    | sed 's/[[:space:]]*\t/\t/g; s/[[:space:]]*$//'
}
each_doc() { # this section's active docs, one per line (space-safe)
  local f
  case "$LAYOUT" in
    subfolder) if [ -n "$GROUP" ]; then
      for f in "$DIR/$GROUP"/*-handoff.md; do [ -f "$f" ] && printf '%s\n' "$f"; done
      return
    fi ;;
    prefix) if [ -n "$GROUP" ]; then
      for f in "$DIR/$GROUP"--*-handoff.md; do [ -f "$f" ] && printf '%s\n' "$f"; done
      return
    fi ;;
  esac
  for f in "$DIR"/*-handoff.md; do [ -f "$f" ] && printf '%s\n' "$f"; done
}
# Locks live in the section dir, keyed on the doc's file stem (the id doc_id_of returns) — so a repo
# only reaps/touches/nags its own section's leases, and the key matches what the CLI wrote.
LOCKS="$(sec_dir)/.locks"

# open-calls-awk:begin
open_calls() { # path -> one unanswered call line per line
  # Level B. A call is any list line under "## Open calls"; it is answered when it holds the exact
  # marker " — answered — ". Fenced blocks (``` or ~~~, indented up to three spaces) and <!-- -->
  # comment blocks are text, never calls, and a doc may carry the heading more than once. A fence
  # line inside a comment is text too, and a comment that never closes ends at the next "## "
  # heading. A comment that opens and closes on one line is cut out of the line, and the rest of
  # the line is read. A heading may end in spaces or a CR. The em dash is matched with index() on
  # the whole line, never by byte offset, so BSD awk, mawk and gawk (UTF-8) count the same lines.
  # A list line that starts with a date ("- YYYY-MM-DD ") is an Activity log line, not a call:
  # log_activity appends to the end of the file, so a doc whose Open calls section follows Activity
  # has log lines under it.
  # handoff and hooks.sh each carry a byte-identical copy of this block, and the selftest compares them.
  awk '
    incomment && /^## / { incomment = 0 }
    incomment { if (index($0, "-->")) incomment = 0; next }
    match($0, /^ ? ? ?(```|~~~)/) {
      c = substr($0, RLENGTH, 1)
      if (fence == "") fence = c; else if (fence == c) fence = ""
      next
    }
    fence != "" { next }
    {
      cut = 0
      while ((s = index($0, "<!--")) > 0) {
        t = substr($0, s + 2)
        e = index(t, "-->")
        if (!e) { incomment = 1; $0 = ""; break }
        $0 = substr($0, 1, s - 1) substr(t, e + 3)
        cut = 1
      }
      if (cut) sub(/[ \t]+$/, "")
    }
    { h = $0; sub(/[ \t\r]+$/, "", h) }
    h == "## Open calls" { inside = 1; next }
    /^## / { inside = 0; next }
    inside && /^- [0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9] / { next }
    inside && /^- / && !index($0, " — answered — ") { print }
  ' "$1"
}
# open-calls-awk:end

# Progress for a bundle, as a count. hooks.sh deliberately does NOT reuse the CLI's child_progress:
# it must run with nothing but bash, and it must never be the reason a session-start hook is slow.
# Reading each child's status line is enough to say "2/6 done"; the CLI owns the detail.
# Schema drift, as ONE line on the session banner. Never a block and never a prompt: a hook has
# nobody listening, and taking a session down over a board upgrade is how a hook gets deleted.
# Reported in both directions, because they need opposite actions — an older board wants
# `handoff migrate`, a newer one wants the payload updated first.
#
# This RESTATES the CLI's `SCHEMA_VERSION` rather than reading it, because schema_note must work with
# nothing but bash and must not pay to resolve the CLI just to print one banner line. The cost of that
# choice is a constant in two files, and it has already been paid once- schema 3 shipped with this
# copy left at 2, so every session on a migrated board was told "this payload understands 2 — re-run
# setup-handoff", which was false and the remedy pointless. The selftest now asserts the two agree;
# bump both or neither.
SCHEMA_VERSION=4
schema_note() { # -> one line, or nothing
  local board=0 ahead=0 f v
  if [ -f "$DIR/handoff.json" ] && command -v python3 > /dev/null 2>&1; then
    board="$(python3 -I -c 'import json,sys
try: d = json.load(open(sys.argv[1]))
except Exception: raise SystemExit(0)
v = d.get("schema")
print(v if isinstance(v, int) else 0)' "$DIR/handoff.json" 2> /dev/null)"
  fi
  case "$board" in '' | *[!0-9]*) board=0 ;; esac
  if [ "$board" -gt "$SCHEMA_VERSION" ]; then
    printf 'Board is schema %s; this payload understands %s. Reads work; WRITES to newer docs are refused. Re-run setup-handoff to update the payload.' "$board" "$SCHEMA_VERSION"
    return 0
  fi
  for f in $(each_doc); do
    [ -f "$f" ] || continue
    v="$(meta "$f" schema)"
    case "$v" in '' | *[!0-9]*) v=0 ;; esac
    [ "$v" -lt "$SCHEMA_VERSION" ] && ahead=$((ahead + 1))
  done
  [ "$ahead" -gt 0 ] \
    && printf '%s document(s) predate schema %s. Run `%s/handoff migrate` when convenient — reads are unaffected.' "$ahead" "$SCHEMA_VERSION" "$hd"
  return 0
}

bundle_progress() { # orchestrator-path -> " (2/6 done)" or ""
  local f="$1" raw total=0 done=0 c cf seen=","
  raw="$(meta "$f" children)"
  raw="${raw#"["}"
  raw="${raw%"]"}"
  [ -n "$raw" ] || return 0
  local IFS=,
  for c in $raw; do
    c="$(printf '%s' "$c" | tr -d '[:space:]')"
    [ -n "$c" ] || continue
    c="${c%-handoff}-handoff"                  # a hand-edited roster may use the short id
    case "$seen" in *",$c,"*) continue ;; esac # listed twice is one child, as children_of counts it
    seen="$seen$c,"
    total=$((total + 1))
    cf="$(sec_dir)/$c.md"
    [ -f "$cf" ] || cf="$(sec_dir)/archive/$c.md"
    [ -f "$cf" ] || continue
    [ "$(meta "$cf" status)" = "done" ] && done=$((done + 1))
  done
  [ "$total" -gt 0 ] && printf ' (%s/%s done)' "$done" "$total"
}

PAYLOAD="$(cat)"

# Strips one surrounding quote pair, matching the CLI's meta() — a quoted value (see the `verify:`
# field, which must be quoted to stay valid YAML) has to read the same in the hooks as in the tool.
meta() {
  sed -n '2,/^---$/p' "$1" | sed -n "s/^$2:[[:space:]]*//p" | head -1 \
    | sed -e 's/^"\(.*\)"$/\1/;t' -e "s/^'\(.*\)'\$/\1/"
}
# sensitivity-read:begin
sensitivity_read() { # doc-path -> "normal", or "restricted|VALUE" with the first value that is not normal
  # The field is written by hand, so a near miss must not send work out that its author tried to
  # keep in. EVERY frontmatter line whose key is `sensitivity` counts, in any case, indented, quoted
  # or with a space before the colon: `new` writes `normal`, so a line added by hand is a duplicate.
  # A value may continue on the next lines. Case, quotes, spaces and a trailing ` # comment` do not
  # change a value. Empty is normal, and any other value is restricted. Too strict costs one
  # corrected line, and too loose cannot be undone. No output means the doc could not be read, and a
  # caller must take that as restricted. `handoff` and `hooks.sh` each carry a byte-identical copy
  # of this block, and the selftest compares them: a shared copy in config.sh would be absent on a
  # board with an older one, and an absent check fails open.
  awk '
    function value(l) { sub(/(^|[ \t])#.*$/, "", l); gsub(/^[ \t]+|[ \t]+$/, "", l); return l }
    function judge(v) {
      if (!have) return
      have = 0
      v = tolower(raw)
      gsub(/[ \t"\047]/, "", v)
      if (v != "" && v != "normal") { print "restricted|" raw; found = 1; exit }
    }
    { sub(/\r$/, "") }
    !open && /^[ \t]*$/ { next }
    !open { open = 1; next } # the opening ---, whatever is stuck to it, as meta reads it
    /^---[ \t]*$/ { exit }
    tolower($0) ~ /^[ \t]*["\047]?sensitivity["\047]?[ \t]*:/ {
      judge()
      raw = $0
      sub(/^[^:]*:/, "", raw)
      raw = value(raw)
      have = 1
      next
    }
    have && (/^[ \t]+[^ \t]/ || /^-[ \t]/) { more = value($0); raw = raw (raw != "" && more != "" ? " " : "") more; next }
    /^[ \t]*(#|$)/ { next }
    { judge() }
    END { if (!found) judge(); if (!found && NR) print "normal" }
  ' "$1"
}
# sensitivity-read:end
lock_session() { sed -n 's/^session=//p' "$LOCKS/$1/owner" 2> /dev/null; }
lock_owner() { sed -n 's/^owner=//p' "$LOCKS/$1/owner" 2> /dev/null; }
# Expiry goes through config.sh's shared rule, exactly as the CLI's does. On a board with a remote
# the deadline comes from the lease's COMMIT time rather than the writing machine's clock — and if
# the gate applied a different rule than the CLI, it would deny edits to the rightful holder or
# admit them to everyone else, with neither side reporting anything wrong.
LEASES_SHARED=""
leases_shared() {
  if [ -z "$LEASES_SHARED" ]; then
    if handoff_leases_shared "$DIR"; then LEASES_SHARED=1; else LEASES_SHARED=0; fi
  fi
  [ "$LEASES_SHARED" = 1 ]
}
lock_expires() {
  local raw
  raw="$(sed -n 's/^expires=//p' "$LOCKS/$1/owner" 2> /dev/null)"
  handoff_lease_expiry "$DIR" "$LOCKS/$1/owner" "${raw:-0}" "$TTL_HOURS"
}
lock_live() { [ -d "$LOCKS/$1" ] && [ "$(date +%s)" -lt "$(lock_expires "$1")" ]; }
is_archived() { [ -f "$(arch_file "$1")" ]; }

# --- payload field extraction: python3 first (repo standard), sed fallback ------------
py_field() { # $1 = session|path|paths|source|tool|parses|continuation
  printf '%s' "$PAYLOAD" | python3 -I -c '
import json, os, re, sys
try:
    d = json.load(sys.stdin)
except Exception:
    sys.exit(0)
w = sys.argv[1]
if w == "parses":
    print("1" if isinstance(d, dict) else "")
elif w == "tool":
    tc = d.get("toolCall") if isinstance(d.get("toolCall"), dict) else {}
    print(d.get("tool_name") or d.get("toolName") or tc.get("name") or "")
elif w == "session":
    print(d.get("session_id") or d.get("sessionId") or d.get("conversationId") or "")
elif w == "source":
    print(d.get("source") or "")
elif w == "continuation":  # 0, not empty, when it parsed: field() must not fall back to sed
    print("1" if isinstance(d, dict) and d.get("continuationActive") is True else "0")
else:
    tc = d.get("toolCall") if isinstance(d.get("toolCall"), dict) else {}
    ti = d.get("tool_input") or d.get("toolArgs") or tc.get("args") or {}
    if isinstance(ti, str):  # Copilot can send toolArgs as a JSON string, or as raw patch text
        try:
            ti = json.loads(ti)
        except Exception:
            pass
    tr = d.get("tool_response") or {}
    if not isinstance(tr, dict):
        tr = {}
    found, texts = [], []
    if isinstance(ti, dict):
        # The Copilot edit and create tools name the file `path`. The Antigravity write_file and
        # edit_file send Path, the IDE edit tools TargetFile, and view_file AbsolutePath.
        for k in ("Path", "TargetFile", "AbsolutePath", "file_path", "filePath", "path"):
            v = ti.get(k)
            if isinstance(v, str) and v:
                found.append(v)
                break
        texts = [v for v in ti.values() if isinstance(v, str)]
    elif isinstance(ti, str):
        texts = [ti]
    # apply_patch names every target on a line of its own, relative to the session cwd.
    for t in texts:
        if "*** Begin Patch" in t:
            found += re.findall(r"(?m)^\*\*\* (?:Add File|Delete File|Update File|Move to): (.+?)[ \t]*$", t)
    v = tr.get("filePath")
    if not found and isinstance(v, str) and v:
        found.append(v)
    cwd = d.get("cwd") if isinstance(d.get("cwd"), str) else ""
    out = []
    for p in found:
        if cwd and not os.path.isabs(p):
            p = os.path.join(cwd, p)
        if p not in out:
            out.append(p)
    print("\n".join(out) if w == "paths" else (out[0] if out else ""))
' "$1" 2> /dev/null
}
sed_field() { # $1 = session|path|source|tool|continuation  (best-effort, no python3)
  case "$1" in
    continuation) case "$PAYLOAD" in *'"continuationActive":true'* | *'"continuationActive": true'*) echo 1 ;; *) echo 0 ;; esac ;;
    tool) printf '%s' "$PAYLOAD" | sed -n 's/.*"tool_\{0,1\}[nN]ame"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' | head -1 ;;
    source) printf '%s' "$PAYLOAD" | sed -n 's/.*"source"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' | head -1 ;;
    session) printf '%s' "$PAYLOAD" | sed -n -e 's/.*"session_id"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' -e 's/.*"conversationId"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' | head -1 ;;
    path | paths) printf '%s' "$PAYLOAD" | sed -n 's/.*"file_path"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' | head -1 ;;
  esac
}
# VS Code chat runs Claude-format hooks with matchers IGNORED (ADR 0024), so the edit gate sees every
# tool call, reads included. A tool whose name says it only reads is waved through, so reading a
# board doc is never refused. Anything else -- an unknown or missing name too -- stays gated: a
# missed write tool would switch enforcement off unseen, while a missed read tool only over-asks.
read_only_tool() { # $1 = tool name
  # Naming-style blind: lowercased with _ and - stripped, so read_file, readFile and
  # copilot_readFile all match. VS Code does not document its tool names. Write stems are checked
  # first, so createFile or editFiles never reach the read stems.
  local t
  t="$(printf '%s' "$1" | tr '[:upper:]' '[:lower:]' | tr -d '_-')"
  case "$t" in
    "") return 1 ;;
    *edit* | *write* | *replace* | *create* | *insert* | *apply* | *patch* | *delete* | *remove* | *rename* | *move* | *update*) return 1 ;;
    *read* | *list* | *search* | *find* | *grep* | *glob* | *view* | *fetch* | ls | get*) return 0 ;;
  esac
  return 1
}
field() {
  local v=""
  command -v python3 > /dev/null 2>&1 && v="$(py_field "$1")"
  [ -z "$v" ] && v="$(sed_field "$1")"
  printf '%s' "$v"
}

# --- per-tool JSON emit (shapes per setup-graph-hooks' documented table) ---------------
# All emit helpers pass their strings as argv into json.dumps — no eval, and json.dumps
# handles every escaping concern. `mode` selects the JSON shape, `$TOOL` the per-tool keys.
_emit() { # $1 = mode (deny|context|stop)  $2 = payload string  ($TOOL from env)
  python3 -I - "$TOOL" "$1" "$2" << 'PY' 2> /dev/null
import json, sys
tool, mode, s = sys.argv[1], sys.argv[2], sys.argv[3]
if mode == "deny":
    if tool in ("gemini", "antigravity"):
        o = {"decision": "deny", "reason": s}
    elif tool == "copilot":
        # The hooks reference documents top-level fields; the wrapper is kept for older runtimes.
        o = {"permissionDecision": "deny", "permissionDecisionReason": s,
             "hookSpecificOutput": {"hookEventName": "preToolUse",
             "permissionDecision": "deny", "permissionDecisionReason": s}}
    else:
        o = {"hookSpecificOutput": {"hookEventName": "PreToolUse",
             "permissionDecision": "deny", "permissionDecisionReason": s}}
elif mode == "context":
    if tool == "antigravity":
        o = {"injectSteps": [{"systemMessage": {"systemMessage": s}}]}
    else:
        ev = "sessionStart" if tool == "copilot" else "SessionStart"
        o = {"hookSpecificOutput": {"hookEventName": ev, "additionalContext": s}}
elif tool == "antigravity":  # stop: "continue" re-enters the agent loop with the reason
    o = {"decision": "continue", "reason": s}
else:  # stop
    o = {"systemMessage": s}
print(json.dumps(o))
PY
}
deny() { # reason -> emit this tool's deny decision and stop the edit
  _emit deny "$1"
  # sed-free fallback if python3 is gone: emit a minimal valid Claude deny.
  command -v python3 > /dev/null 2>&1 \
    || printf '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny","permissionDecisionReason":"%s"}}' "handoff lease not verifiable — install python3"
  exit 0
}
emit_context() { _emit context "$1"; }

# --- self-maintaining lease lifecycle -------------------------------------------------
reap_expired() { # auto-reap: clear leases whose TTL has passed (self-heal crashed sessions)
  for d in "$LOCKS"/*/; do
    [ -d "$d" ] || continue
    local exp
    exp="$(handoff_lease_expiry "$DIR" "$d/owner" "$(sed -n 's/^expires=//p' "$d/owner" 2> /dev/null || echo 0)" "$TTL_HOURS")"
    if [ "$(date +%s)" -ge "${exp:-0}" ]; then
      # remove the lease files then the now-empty dir (rmdir only removes empty dirs — no `rm -rf`)
      rm -f "$d"/owner 2> /dev/null
      rmdir "$d" 2> /dev/null || true
    fi
  done
  return 0
}
doc_section_dir() { # doc path -> the board dir whose .locks holds that doc's lease
  local d
  # Found physically, returned under the logical $DIR the rest of the hook uses.
  d="$(dirname "$(canon_path "$1")")"
  [ "$(basename "$d")" = archive ] && d="$(dirname "$d")"
  case "$d" in
    "$PDIR" | "$PDIR"/*) d="$DIR${d#"$PDIR"}" ;;
    *)
      d="$(cd "$(dirname "$1")" 2> /dev/null && pwd)"
      [ "$(basename "$d")" = archive ] && d="$(dirname "$d")"
      case "$d" in "$DIR" | "$DIR"/*) ;; *) d="$(sec_dir)" ;; esac
      ;;
  esac
  printf '%s' "$d"
}
touch_my_leases() { # auto-touch: extend every lease held by THIS session so active work never expires
  local sess="$1" committed=0 exp d
  [ -n "$sess" ] || return 0
  for d in "$LOCKS"/*/; do
    [ -d "$d" ] || continue
    [ "$(sed -n 's/^session=//p' "$d/owner" 2> /dev/null)" = "$sess" ] || continue
    local t
    t="$(mktemp_tmpdir)" || continue
    grep -v '^expires=' "$d/owner" > "$t"
    echo "expires=$(($(date +%s) + TTL_HOURS * 3600))" >> "$t"
    cat "$t" > "$d/owner"
    rm -f "$t"
    committed=1
  done
  # On a shared board the deadline every other machine reads is the lease's COMMIT time, so the
  # rewrite above extends nothing outside this checkout. Committing on every edit is not an option
  # either — this is the post-edit hook, and a push per keystroke-sized change would make the board
  # the slowest thing in the session. So the touch becomes a commit only in the last quarter of the
  # TTL: one commit per lease per stretch of work, and an active session still never lapses
  # mid-flight. Best effort throughout — a hook must never fail the session it runs in.
  if [ "$committed" = 1 ] && leases_shared; then
    for d in "$LOCKS"/*/; do
      [ -d "$d" ] || continue
      [ "$(sed -n 's/^session=//p' "$d/owner" 2> /dev/null)" = "$sess" ] || continue
      exp="$(handoff_lease_expiry "$DIR" "$d/owner" 0 "$TTL_HOURS")"
      [ "$(($(date +%s) + TTL_HOURS * 3600 / 4))" -lt "${exp:-0}" ] && continue
      handoff_board_git "$DIR" add -- "$d/owner" \
        && handoff_board_git "$DIR" commit --quiet -m "chore(other): extend lease on $(basename "$d")" \
        && handoff_board_git "$DIR" push --quiet "$(handoff_board_remote "$DIR")" HEAD
    done
  fi
  return 0
}

# The physical form of a path: a symlink to the file followed, the directory part through phys_pwd,
# and, inside the board, the file name spelled as it is on disk. A case-insensitive file system opens
# a doc under any spelling of its name, so the gate must see the one the lock is keyed on. Only an
# entry that IS the same file (-ef) is taken, so a case-sensitive file system never folds a name.
# The file itself may not exist yet (a new doc); when its directory does not either, the path comes
# back as given and the call fails.
canon_path() { # path -> physical path
  local p="$1" t d e hit="" n=0
  while [ -L "$p" ] && [ "$n" -lt 40 ]; do
    t="$(readlink "$p")" || break
    case "$t" in /*) p="$t" ;; *) p="$(dirname "$p")/$t" ;; esac
    n=$((n + 1))
  done
  d="$(cd "$(dirname "$p")" 2> /dev/null && phys_pwd)" || {
    printf '%s' "$1"
    return 1
  }
  p="$d/$(basename "$p")"
  case "$d" in
    "$PDIR" | "$PDIR"/*)
      if [ -e "$p" ]; then
        for e in "$d"/*; do
          [ "$e" = "$p" ] && hit="" && break
          [ -z "$hit" ] && [ "$e" -ef "$p" ] && hit="$e"
        done
        [ -n "$hit" ] && p="$hit"
      fi
      ;;
  esac
  printf '%s' "$p"
}

# id of the handoff doc a path refers to, or empty if the path isn't a gated doc.
doc_id_of() {
  doc_id_under "$(canon_path "$1")" "$PDIR" && return 0
  # The logical match the gate always made, kept so no path it refused before is now allowed:
  # `repo/../.agents/handoff/x.md` still reads as x.md.
  local d p="$1"
  d="$(cd "$(dirname "$p")" 2> /dev/null && pwd)" && p="$d/$(basename "$p")"
  doc_id_under "$p" "$DIR"
}
doc_id_under() { # path board-root -> the id, INDEX, TRACKER-DRIFT, or fail
  local p="$1" root="$2"
  # Handoff docs are exactly the files named <id>-handoff.md (whitelist — templates, README, and
  # config never match, so they need no blacklist). A grouped board adds a subfolder level
  # ($DIR/<group>/<id>-handoff.md) or a prefixed flat name ($DIR/<group>--<id>-handoff.md, already
  # covered by the flat pattern). The generated indexes — board roll-up ($DIR/INDEX.md), prefix
  # sub-index ($DIR/INDEX-<group>.md), subfolder sub-index ($DIR/<group>/INDEX.md), month file (archive/INDEX-*.md,
  # ADR 0052) — are gated so the pretool handler can deny hand-edits of any generated index. The tracker-drift report (ADR 0014)
  # is generated the same way and gated for the same reason.
  case "$p" in
    "$root"/INDEX.md | "$root"/INDEX-*.md | "$root"/*/INDEX.md | "$root"/archive/INDEX-*.md | "$root"/*/archive/INDEX-*.md)
      printf 'INDEX'
      return 0
      ;;
    "$root"/TRACKER-DRIFT.md | "$root"/TRACKER-DRIFT-*.md | "$root"/*/TRACKER-DRIFT.md)
      printf 'TRACKER-DRIFT'
      return 0
      ;;
    "$root"/*-handoff.md | "$root"/archive/*-handoff.md | "$root"/*/*-handoff.md | "$root"/*/archive/*-handoff.md) ;;
    *) return 1 ;;
  esac
  printf '%s' "$(basename "$p" .md)"
}

# Board conditions that do NOT self-heal. reap_expired (above, run first) already clears any lease
# whose owner lacks a future expires= — including a lock directory with no owner file at all — so
# only a lease that is still VALID can be broken in a way worth reporting. Both checks below are
# answerable from this repo alone, with no reference to the skill that installed the board; that
# skill directory is unreachable from a consuming repo, which is why a stale-PAYLOAD check cannot
# live here at all and belongs in verify-setup-handoff.sh instead. Reports and stops: a session
# hook names the repair skill, it never repairs.
board_health() {
  local d id
  for d in "$LOCKS"/*; do
    [ -d "$d" ] || continue
    id="$(basename "$d")"
    # Checked across every layout's doc location rather than via arch_file, whose prefix-layout
    # path re-adds a group prefix the lock id already carries.
    [ -f "$(sec_dir)/$id.md" ] || [ -f "$(sec_dir)/archive/$id.md" ] || [ -f "$DIR/archive/$id.md" ] \
      || printf 'lease .locks/%s has no handoff doc — orphaned by a rename or delete\n' "$id"
  done
  if [ ! -f "$DIR/INDEX.md" ] && [ -n "$(each_doc)" ]; then
    printf 'INDEX.md is missing while handoff docs exist — the generated index is gone\n'
  fi
}

# --- context that returns after compaction (ADR 0012) ----------------------------------
# Compaction drops what a session knew about the work it holds a lease on: how to verify it, what
# was settled, what already failed. Claude Code re-runs SessionStart with source "compact" after
# compacting, and that is the only hook on any wired tool that can put text back, so this is where
# the working set returns. Gemini CLI and Copilot CLI have no such event; the gap is documented in
# setup-handoff rather than faked here.
#
# Capped, because compaction happened for want of room: re-injecting whole docs would undo it. Every
# pointer names an id and a CLI command, never a doc path — a path goes stale on archive or move.
HELD_DOC_CAP="${HANDOFF_COMPACT_DOC_CHARS:-2000}"
HELD_TOTAL_CAP="${HANDOFF_COMPACT_TOTAL_CHARS:-6000}"
HELD_SECTIONS="Current state|Verify|Decisions|Ruled out"

section_text() { # path heading -> the section body, template comments stripped, blank edges trimmed
  awk -v h="## $2" '
    $0 == h { inside = 1; next }
    inside && /^## / { exit }
    !inside { next }
    {
      line = $0; out = ""
      while (1) {
        if (incomment) { e = index(line, "-->"); if (!e) { line = ""; break } line = substr(line, e + 3); incomment = 0 }
        b = index(line, "<!--"); if (!b) break
        out = out substr(line, 1, b - 1); line = substr(line, b + 4); incomment = 1
      }
      out = out line
      if (out ~ /^[[:space:]]*$/ && (incomment || $0 ~ /-->[[:space:]]*$/)) next
      buf[++n] = out
    }
    END {
      first = 1; last = n
      while (first <= n && buf[first] ~ /^[[:space:]]*$/) first++
      while (last >= first && buf[last] ~ /^[[:space:]]*$/) last--
      for (i = first; i <= last; i++) print buf[i]
    }
  ' "$1"
}

held_context() { # session -> the re-injected working set for every live lease it holds, or nothing
  local sess="$1" f key id exp now left total=0 out="" block used sec body cut name mins
  [ -n "$sess" ] || return 0
  now="$(date +%s)"
  while IFS= read -r f; do
    [ -n "$f" ] || continue
    key="$(basename "$f" .md)"
    [ "$(lock_session "$key")" = "$sess" ] && lock_live "$key" || continue
    # The CLI takes the unprefixed id; a prefix-layout stem carries the section in front of it.
    id="$key"
    [ "$LAYOUT" = "prefix" ] && [ -n "$GROUP" ] && id="${key#"$GROUP"--}"
    exp="$(lock_expires "$key")"
    left=$((exp - now))
    if [ "$left" -lt 1800 ]; then
      mins=$((left / 60))
      name="lease expires in ${mins} min, at $(date -r "$exp" '+%H:%M' 2> /dev/null || date -d "@$exp" '+%H:%M' 2> /dev/null) — touch it if you are still working: ${hd}/handoff touch ${id}"
    else
      name="lease expires $(date -r "$exp" '+%Y-%m-%d %H:%M' 2> /dev/null || date -d "@$exp" '+%Y-%m-%d %H:%M' 2> /dev/null)"
    fi
    if [ "$total" -ge "$HELD_TOTAL_CAP" ]; then
      out="${out}- ${id} — ${name} — run: ${hd}/handoff show ${id}"$'\n'
      continue
    fi
    block="### ${id} — $(meta "$f" title)"$'\n'"${name}"$'\n'
    used=0
    while IFS= read -r sec; do
      body="$(section_text "$f" "$sec")"
      [ -n "$body" ] || continue
      if [ "$used" -ge "$HELD_DOC_CAP" ]; then
        block="${block}"$'\n'"#### ${sec}"$'\n'"… (truncated — run: ${hd}/handoff show ${id} --section \"${sec}\")"$'\n'
        continue
      fi
      if [ $((used + ${#body})) -gt "$HELD_DOC_CAP" ]; then
        cut="$(printf '%s' "$body" | awk -v max=$((HELD_DOC_CAP - used)) '{ if (len + length($0) + 1 > max) exit; len += length($0) + 1; print }')"
        body="${cut:+$cut
}… (truncated — run: ${hd}/handoff show ${id} --section \"${sec}\")"
        used="$HELD_DOC_CAP"
      else
        used=$((used + ${#body}))
      fi
      block="${block}"$'\n'"#### ${sec}"$'\n'"${body}"$'\n'
    done < <(printf '%s\n' "$HELD_SECTIONS" | tr '|' '\n')
    if [ $((total + ${#block})) -gt "$HELD_TOTAL_CAP" ] && [ "$total" -gt 0 ]; then
      total="$HELD_TOTAL_CAP"
      out="${out}- ${id} — ${name} — run: ${hd}/handoff show ${id}"$'\n'
      continue
    fi
    total=$((total + ${#block}))
    out="${out}${block}"$'\n'
  done < <(each_doc)
  [ -n "$out" ] || return 0
  printf 'Context compacted — the handoffs you hold, restored (read the rest with %s/handoff show <id>):\n\n%s' "$hd" "$out"
}

# The edit gate for one file: returns when the edit may go ahead, and denies (and exits) when not.
# Reads $session. Sets LOCKS to the section the doc lives in.
gate_path() { # $1 = path
  local path="$1" id cpath ddir claim_env
  id="$(doc_id_of "$path")" || return 0

  [ "$id" = "INDEX" ] && deny "INDEX.md is generated — never hand-edit it. Change the handoff doc's frontmatter, then run: ${hd}/handoff index"
  [ "$id" = "TRACKER-DRIFT" ] && deny "TRACKER-DRIFT.md is generated by \`handoff mirror\` — never hand-edit it. Drift clears when the board and the tracker agree: close the handoff with evidence (\`${hd}/handoff release <id> --status done --verified-by \"…\"\`), or reopen the issue in the tracker. The next mirror run rewrites the file."

  # Read the doc by its canonical path (the id alone can't be turned back into a path on a grouped
  # board — the stem may carry a group prefix, or the file may sit in a group subdir).
  cpath="$(cd "$(dirname "$path")" 2> /dev/null && pwd)/$(basename "$path")"
  # Standalone/reference docs are gate-exempt: they carry no lease and are freely editable.
  # An absent type means coordination (gated), so legacy docs behave exactly as before. Only an
  # existing doc can be standalone — a brand-new (not-yet-written) doc stays gated. Orchestrators
  # are exempt for the same reason: they carry no lease, only an index of the children that do.
  if [ -f "$cpath" ]; then
    case "$(meta "$cpath" type)" in standalone | orchestrator) return 0 ;; esac
  fi

  # The lease lives in the section the DOC sits in: a subfolder board keeps one .locks per section,
  # and a doc's path names its section. The session's own section is only the default for a path
  # that names none. Flat and prefix boards keep every lock in $DIR/.locks, so nothing changes there.
  ddir="$(doc_section_dir "$path")"
  LOCKS="$ddir/.locks"
  claim_env=""
  [ "$ddir" != "$DIR" ] && [ "$ddir" != "$(sec_dir)" ] && claim_env="HANDOFF_GROUP=$(basename "$ddir") "

  if lock_live "$id"; then
    # A legacy lease with no recorded session can't be matched; allow rather than
    # lock out the rightful holder. New leases always carry session=, so the gate is exact.
    [ -z "$(lock_session "$id")" ] && return 0
    [ "$(lock_session "$id")" = "$session" ] && return 0
    deny "'$id' is CLAIMED by $(lock_owner "$id"). Do not work on it and do not edit its doc — pick another handoff, or tell the user who holds it."
  fi
  if [ -d "$LOCKS/$id" ]; then
    deny "'$id' has a STALE lease from $(lock_owner "$id"). Take it over first: ${claim_env}${hd}/handoff claim $id \"note\" — the takeover gets logged."
  fi
  deny "You do not hold the lease on '$id'. Claim it before editing: ${claim_env}${hd}/handoff claim $id \"what you're doing\" — then re-try this edit."
}

case "$KIND" in

  sessionstart)
    reap_expired # stale leases self-heal at the start of every session
    health="$(board_health)"
    held=""
    # Reported, never extended: an automatic touch here would hide a session that has stalled.
    [ "$(field source)" = "compact" ] && [ "$CLI_OK" = "1" ] && held="$(held_context "$(field session)")"
    out=""
    refs=""
    # Read once for the whole banner: the report is one small generated file and every doc consults it.
    DRIFT="$(drift_rows)"
    # Signed approvals (ADR 0031). Checking one runs ssh-keygen through the CLI, so the CLI is
    # resolved once per banner, here and never on the per-edit path; a doc without an `## Approval`
    # section costs nothing. No CLI means every approval reads as unverified, never as verified.
    # The resolver names the CLI file itself, which need not be executable and, run outside the
    # board's dispatcher, does not know its board: so it runs through bash with the board named.
    # When no rung resolves, the board's own `handoff` (the dispatcher, or the CLI on an old board)
    # is the last candidate.
    # The heading may end in spaces, a tab or a CR, as the CLI reads it (doc_section trims the same).
    AP_HEADING=$'^## Approval[ \t\r]*$'
    AP_CLI=""
    if command -v handoff_cli_resolve > /dev/null 2>&1; then
      AP_CLI="$(handoff_cli_resolve "$DIR" 2> /dev/null | cut -d' ' -f2-)"
    fi
    [ -z "$AP_CLI" ] && [ -f "$DIR/handoff" ] && AP_CLI="$DIR/handoff"
    # Every approval is checked in ONE CLI call: one process each cost about 0.2 s, past a second at
    # five approvals. An older CLI that takes one id refuses the batch, and every row reads
    # unverified, never verified.
    AP_IDS=""
    AP_RESULTS=""
    if [ -n "$AP_CLI" ]; then
      while IFS= read -r f; do
        [ -n "$f" ] && grep -q "$AP_HEADING" "$f" 2> /dev/null || continue
        ap_id="$(basename "$f" .md)"
        [ "$LAYOUT" = "prefix" ] && [ -n "$GROUP" ] && ap_id="${ap_id#"$GROUP"--}"
        AP_IDS="$AP_IDS $ap_id"
      done < <(each_doc)
      # shellcheck disable=SC2086 # ids are kebab-case stems, split on purpose
      [ -n "$AP_IDS" ] && AP_RESULTS="$(HANDOFF_BOARD_PATH="$DIR" bash "$AP_CLI" verify-approval $AP_IDS 2> /dev/null)"
    fi
    while IFS= read -r f; do
      [ -n "$f" ] || continue
      id="$(basename "$f" .md)"
      # Tracker drift (ADR 0014) — the issue says finished and the board does not. Surfaced HERE
      # because this banner is where an agent decides what to pick up, and picking up work a
      # teammate has already closed out there is exactly the waste the report exists to prevent.
      # It is a note, never a status: `done` still needs evidence on the board.
      drift_n=""
      [ -n "$DRIFT" ] && drift_n="$(printf '%s\n' "$DRIFT" | awk -F'\t' -v i="$(meta "$f" id)" -v b="$id" \
        '$1 == i || $1 == b { printf " [⚠️ tracker drift — issue #%s is %s out there; status changes on the board, with evidence]", $2, $4; exit }')"
      # Standalone/reference docs and orchestrators are not claimable work — list them apart,
      # no lease nag. An orchestrator holds no work of its own; its children are the work.
      case "$(meta "$f" type)" in
        orchestrator)
          # A COUNT, never the roster. This line is injected into every agent's context on every
          # session; an unbounded list of child ids here is a token cost levied on unrelated work
          # forever. `handoff list` shows a bounded sample, and `list --verbose` the full roster.
          refs="${refs}- ${id} — $(meta "$f" title)$(bundle_progress "$f")${drift_n}"$'\n'
          continue
          ;;
        standalone)
          refs="${refs}- ${id} — $(meta "$f" title)"$'\n'
          continue
          ;;
      esac
      aud="$(meta "$f" audience)"
      # cross-repo: only surface what THIS repo must act on next.
      [ "$TOPOLOGY" = "cross-repo" ] && [ -n "$REPO" ] && [ -n "$aud" ] && [ "$aud" != "$REPO" ] && continue
      line="- ${id} — $(meta "$f" status) · $(meta "$f" severity) · $(meta "$f" title)${drift_n}"
      # Unanswered calls the slice handed back, as a count in step with `handoff list`.
      oc_n="$(open_calls "$f" | awk 'END { print NR }')"
      [ "$oc_n" = 1 ] && line="$line · 1 open call"
      [ "$oc_n" -gt 1 ] && line="$line · $oc_n open calls"
      # The session banner is where an agent decides what to pick up and, crucially, what to hand
      # to a cheaper or external agent. A restricted unit that reads as ordinary work here has
      # already lost — `export` would refuse it, but only after the agent has planned around it.
      # The title is NOT redacted (ADR 0005): the index is what makes the work coordinable, and
      # the id discloses as much as the title does.
      [ "$(sensitivity_read "$f")" != "normal" ] \
        && line="$line [🔴 RESTRICTED — never export or delegate; do it in this session]"
      # Finished, not closed (ADR 0015). Both writers of `review: pending` land here — `import
      # --result` for work done off the board, `release --for-review` for a collaborator on it — and
      # the banner is the one place that decides what gets picked up. Unmarked, a handoff awaiting
      # review reads as `open · medium · Title`, exactly like work nobody has started, and the next
      # agent redoes it instead of reviewing it. `handoff list` has carried this marker all along;
      # the banner never did.
      if [ "$(meta "$f" review)" = "pending" ]; then
        # Schema 3's reviewer pointer, read here and nowhere that decides anything. "Somebody should
        # look at this" and "YOU should look at this" are different instructions to the agent reading
        # the banner, and before this field there was no way to say the second one: every reader saw
        # the same AWAITING REVIEW, which is addressed to everyone and therefore to no one.
        #
        # The match is against `handle` in handoff.local.json — this developer's own tracker login,
        # uncommitted and per-machine. Unset, or set to someone else, and the generic marker stands:
        # a pointer is never a gate (ADR 0016), so nothing here refuses, hides, or reassigns work.
        rvw="$(meta "$f" reviewer)"
        if [ -n "$rvw" ] && [ -n "$ME_HANDLE" ] && [ "$rvw" = "$ME_HANDLE" ]; then
          line="$line [⇤ AWAITING YOUR REVIEW ($rvw) — reproduce the evidence and close it, do not redo the work]"
        elif [ -n "$rvw" ]; then
          line="$line [⇤ AWAITING REVIEW by $rvw — reproduce the evidence and close it, do not redo the work]"
        else
          line="$line [⇤ AWAITING REVIEW — reproduce the evidence and close it, do not redo the work]"
        fi
      fi
      if grep -q "$AP_HEADING" "$f" 2> /dev/null; then
        ap_dec="$(sed -n "/$AP_HEADING/,/^## /s/^decision: //p" "$f" | head -1)"
        ap_by="$(sed -n "/$AP_HEADING/,/^## /s/^signer: //p" "$f" | head -1)"
        ap_state=unverified
        # The CLI takes the unprefixed id; a prefix-layout stem carries the section in front of it.
        ap_id="$id"
        [ "$LAYOUT" = "prefix" ] && [ -n "$GROUP" ] && ap_id="${id#"$GROUP"--}"
        printf '%s\n' "$AP_RESULTS" | awk -v want="$ap_id: approval verified" \
          'index($0, want) == 1 { found = 1 } END { exit !found }' && ap_state=verified
        # The doc's own text never reaches the banner: only a decision value and a handle-shaped
        # signer do. The CLI's approval_display holds the same rule; keep the two in step.
        case "$ap_dec" in approve | approve-with-changes | reject) ;; *) ap_dec="(malformed)" ;; esac
        case "$ap_by" in "" | *[!A-Za-z0-9._@-]*) ap_by="(malformed)" ;; esac
        line="$line [APPROVAL: $ap_dec by $ap_by ($ap_state)]"
      fi
      if lock_live "$id" && [ -n "$(field session)" ] && [ "$(lock_session "$id")" = "$(field session)" ]; then
        # This session's own lease — a resumed or compacted session reads the banner too, and
        # "do not work on it" would tell it to abandon its own work.
        line="$line [🔒 held by this session — keep working, release when you stop]"
      elif lock_live "$id"; then
        line="$line [🔒 HELD by $(lock_owner "$id") — do not work on it]"
      elif [ -d "$LOCKS/$id" ]; then
        line="$line [⚠️ stale lease from $(lock_owner "$id") — reclaimable]"
      fi
      if [ "$(meta "$f" status)" = "blocked" ]; then
        bo="$(meta "$f" blocked_on)"
        [ -n "$bo" ] && is_archived "${bo%% *}" && line="$line [✅ UNBLOCKED — ${bo%% *} is done]"
      fi
      out="${out}${line}"$'\n'
    done < <(each_doc)
    # CLI_OK is part of this guard: a board with nothing open still has to report a dead gate,
    # and an empty board is exactly where a broken install goes unnoticed longest.
    [ -z "$out" ] && [ -z "$refs" ] && [ -z "$held" ] && [ -z "$health" ] && [ "$CONFIG_MISSING" != "1" ] && [ "$CLI_OK" = "1" ] && exit 0
    # Name the board. `hd` is the RELATIVE path this repo was wired with, which reads as
    # ".agents/handoff" whether the board is in this repo or three directories up in a shared
    # workspace — the two cases where acting on the wrong one costs the most. When the resolved
    # board is not this repo's own, print where it actually is.
    board_note="${hd}/"
    [ "$DIR" = "${PROJECT_DIR:-$PWD}/.agents/handoff" ] || [ "$hd" = "$DIR" ] || board_note="${hd}/ → ${DIR}"
    # ADR 0011: a developer may point this checkout's CLI at a board of their own. The hooks stay
    # wired to THIS board — its gate still guards its leases — so the split has to be visible, or
    # `claim` acting on one board while this banner lists another reads as a bug.
    LOCAL_NOTE=""
    _lroot="${REPO_DIR:-${PROJECT_DIR:-}}"
    if [ -n "$_lroot" ] && [ -f "$_lroot/.agents/handoff.local.json" ] && command -v handoff_config_board > /dev/null 2>&1; then
      _lboard="$(handoff_config_board "$_lroot/.agents/handoff.local.json")"
      if [ -n "$_lboard" ]; then
        case "$_lboard" in /*) _labs="$_lboard" ;; *) _labs="$_lroot/$_lboard" ;; esac
        [ "$(cd "$_labs" 2> /dev/null && pwd -P)" = "$(cd "$DIR" && pwd -P)" ] || LOCAL_NOTE="$_lboard"
      fi
    fi
    ctx="Handoffs for \`${REPO:-this repo}\` (from ${board_note}):"
    [ -n "$LOCAL_NOTE" ] && ctx="${ctx}
Note: this checkout's handoff CLI uses ${LOCAL_NOTE} (set in .agents/handoff.local.json); this banner and the edit gate follow ${hd}/."
    # The parenthetical is a promise about enforcement, so it tracks whether enforcement is
    # actually running. Telling an agent its edits are gated while the gate is off is worse than
    # saying nothing: it is the sentence that stops them from coordinating by hand.
    if [ "$CLI_OK" = "1" ]; then claim_note="claim before working — editing a doc without its lease is blocked"; else claim_note="claim before working — BUT the lease gate is off this session, see below"; fi
    [ -n "$held" ] && ctx="${ctx}

${held}"
    [ -n "$out" ] && ctx="${ctx}

Open (${claim_note}):
${out}"
    [ -n "$refs" ] && ctx="${ctx}

Standalone / reference (no claim needed — edit freely):
${refs}"
    ctx="${ctx}
Claim: \`${hd}/handoff claim <id> \"note\"\`. Release when you stop."
    # One line, informational, never a block. Placed with the board's own state rather than under
    # "needs attention": schema drift is a scheduled upgrade, not damage.
    SCHEMA_NOTE="$(schema_note)"
    [ -n "$SCHEMA_NOTE" ] && ctx="${ctx}

Schema: ${SCHEMA_NOTE}"
    # ADR 0010 — a legacy location cache under ~ is reported, never moved: the move is the CLI's
    # prompt or an explicit `handoff locations --move`. One line, same rules as the schema note.
    LOC_N=0
    command -v handoff_legacy_locations > /dev/null 2>&1 && LOC_N="$(handoff_legacy_locations "$DIR" 2> /dev/null)"
    case "$LOC_N" in
      '' | 0 | *[!0-9]*) ;;
      *) ctx="${ctx}

Locations: ~/.agents caches ${LOC_N} checkout location(s) for this board. Run \`${hd}/handoff locations --move\` to move them into the board (recommended)." ;;
    esac
    [ -n "$health" ] && ctx="${ctx}

Board needs attention:
$(printf '%s\n' "$health" | sed 's/^/  - /')
  Repair: use the repair-handoff skill (re-running setup-handoff does not fix board state)."
    [ "$CLI_OK" = "1" ] || ctx="${ctx}

LEASE GATE IS OFF for this session. No handoff CLI resolves for the board at ${DIR}:
  \$HANDOFF_BIN is unset or missing, there is no user-level install, and this board vendors no copy.
  Edits to handoff docs are NOT being checked against their leases — coordinate by hand until this
  is fixed. Fix: re-run the setup-handoff skill in this repo, or export \$HANDOFF_BIN."
    [ "$CONFIG_MISSING" = "1" ] && ctx="${ctx}

This board's configuration could not be loaded (${CONFIG_MISSING_WHY:-scripts/config.sh is missing}) — identity and settings are running on built-in defaults.
Re-run setup-handoff to update it, or fix config.json if it exists but is malformed."
    emit_context "$ctx"
    ;;

  pretool-edit)
    # No CLI => no way to claim => nothing this gate says is actionable. Allow, silently; the
    # session banner already told the user the gate is off (see CLI_OK above).
    [ "$CLI_OK" = "1" ] || exit 0
    read_only_tool "$(field tool)" && exit 0
    paths="$(field paths)"
    if [ -z "$paths" ]; then
      # A payload python3 parsed but that names no file is not a file edit -- a terminal call
      # reaching this gate under VS Code, say, whose command may well name the board (ADR 0024).
      # Not on Antigravity: its matcher sends only edit tools, so a parsed payload with no path
      # key this hook knows is an edit it cannot read, and it falls through to the fail-safe.
      if [ "$TOOL" != antigravity ] && command -v python3 > /dev/null 2>&1 && [ "$(py_field parses)" = 1 ]; then
        exit 0
      fi
      # FAIL-SAFE: couldn't parse the path. Only refuse if the payload clearly targets
      # the handoff dir — never block ordinary files over a broken parser.
      why="could not parse the hook payload — is python3 present?"
      [ "$TOOL" = antigravity ] && why="could not read a file path from this edit"
      # A repo-relative path reads `".agents/handoff/...` in the payload: a quote, not a slash.
      case "$PAYLOAD" in
        *"$DIR"* | */.agents/handoff/* | *'".agents/handoff/'*)
          deny "Cannot verify handoff-lease ownership (${why}). Refusing this edit to fail safe. Fix the toolchain, or claim the handoff first."
          ;;
        *) exit 0 ;;
      esac
    fi
    session="$(field session)"
    # One edit can name several files (an apply_patch); every one of them must pass.
    while IFS= read -r path; do
      [ -n "$path" ] && gate_path "$path"
    done << EOF
$paths
EOF
    ;;

  posttool-edit)
    session="$(field session)"
    touch_my_leases "$session"               # active work keeps its lease alive
    read_only_tool "$(field tool)" && exit 0 # a read changed no doc (matchers ignored, ADR 0024)
    paths="$(field paths)"
    [ -n "$paths" ] || exit 0
    hit=""
    while IFS= read -r path; do
      [ -n "$path" ] || continue
      doc_id_of "$path" > /dev/null || continue
      hit=1
      # A doc claimed in another section keeps its lease in that section's .locks (the rule the
      # pretool-edit gate reads by), which the touch above never reaches.
      ddir="$(doc_section_dir "$path")"
      [ "$ddir/.locks" != "$LOCKS" ] && LOCKS="$ddir/.locks" && touch_my_leases "$session"
    done << EOF
$paths
EOF
    [ -n "$hit" ] || exit 0
    "$DIR/handoff" index > /dev/null 2>&1 || true # index can never drift from the docs
    ;;

  stop)
    session="$(field session)"
    held=""
    for d in "$LOCKS"/*/; do
      [ -d "$d" ] || continue
      id="$(basename "$d")"
      [ "$(lock_session "$id")" = "$session" ] && held="${held}${id} "
    done
    [ -z "$held" ] && exit 0
    held="${held% }"
    # Antigravity's stop nag continues the agent ONCE per conversation (owner's call, 2026-12-08):
    # agy's own continuationActive, or a marker this hook leaves, lets every later stop through,
    # so the nag cannot loop even when a release fails. The marker is never deleted here.
    if [ "$TOOL" = antigravity ]; then
      [ "$(field continuation)" = 1 ] && exit 0
      case "$session" in "" | */* | *..*) exit 0 ;; esac
      marker="${TMPDIR:-/tmp}/handoff-stop-nag-$session"
      # The temp dir can be a shared /tmp: a link planted at the marker's name, dangling or not,
      # is never written through. noclobber creates with O_EXCL, which refuses any existing name.
      { [ -e "$marker" ] || [ -L "$marker" ]; } && exit 0
      (set -C && : > "$marker") 2> /dev/null || exit 0
    fi
    _emit stop "⚠️  You still hold handoff lease(s): ${held}
Release so others are not blocked: ${hd}/handoff release <id> --status open|blocked|done"
    ;;
esac
exit 0
