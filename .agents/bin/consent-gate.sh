#!/usr/bin/env bash
# consent-gate.sh — PreToolUse gate for delegation and credential exposure.
#
#   consent-gate.sh --tool claude|gemini|copilot
#
# Reads a PreToolUse payload on stdin and emits a permission decision. Four jobs:
#
#   1. deny a dispatch that skipped the consent gate
#   2. deny reaching the backend wrapper directly, which would skip consent, the never-delegate
#      paths, the secret scans, and round accounting
#   3. gate reads of credential-shaped paths
#   4. run the brief checks on a native dispatch (Claude's Agent tool), which never reaches
#      delegate-run and so would otherwise skip all of them
#
# The asymmetry in (3) is deliberate. A read heading into a DISPATCH is denied outright: exposing
# a third party to your credentials is not a call you get to make on their behalf. A read in your
# own session only ASKS, because that is your own informed consent to give — and because a blanket
# deny would block ordinary work like checking whether a credential file has the right keys.
#
# ...but only when nothing better is watching. Where the secret guard is installed it REWRITES an
# own-session read into a masked one, so the value never reaches the transcript and there is
# nothing to consent to. Asking on top of that is friction with no benefit, and worse than that:
# `ask` outranks `allow`, so this gate was downgrading a silent masked read into a prompt. Wiring
# delegation into a repo made the guard measurably worse, which is the opposite of the point. So
# when the engine resolves, own-session reads are left to it and this gate keeps only the dispatch
# rules, which are its own.
#
# Detection converges on `secret-scan` (ADR 0008) wherever it resolves. The path regex below is
# now a FLOOR for when it does not, and it is a weak one -- it required `.env` to be preceded by a
# slash, a space or the start of the string, so `staging.env` and `sample.env` walked straight
# past it, and it never saw content at all.
#
# Honest about its ceiling: this is a cooperative gate, not a sandbox. It cannot stop a command
# that prints a secret without naming a secret path (`env`, a build that echoes a var, a stack
# trace). And nothing can redact a secret after the fact — a tool result enters the transcript
# before any hook runs, and that transcript persists to disk. Prevention is the only lever.
#
# Read-only. Exits 0 (allow) on anything it cannot parse: a gate that failed closed on an
# unrecognised payload would block every unrelated command in the session.
#
# WITHOUT python3 the gate degrades, it does not surrender. It used to `exit 0` here, which threw
# away the never-delegate paths, the credential-path checks and the consent requirement in one
# line -- and none of the rules below actually need an interpreter, only the JSON reading and
# writing around them did. So the degraded lane supplies both in awk and bash and then runs the
# SAME rules against the SAME three fields. Every decision it reaches says it is degraded,
# because a control that quietly weakens is one you trust further than it has earned.
#
# The first attempt at this scanned the whole raw payload instead of extracting the fields, and
# it was worse than useless: `"command":"delegate-run ..."` puts a quote where the boundary
# regexes expect a slash or a space, so every bare dispatch sailed through -- while an ordinary
# Read whose unrelated context mentioned `delegate-agent` was denied outright. A gate that
# fails open on its own subject and closed on everyone else is not a degraded gate.

set -euo pipefail

TOOL="claude"
while [ $# -gt 0 ]; do
  case "$1" in
    --tool)
      TOOL="${2:-claude}"
      shift 2
      ;;
    *) shift ;;
  esac
done

# A delegate must never be gated by the hooks it inherited from the repo it is working in. This
# gate governs the ORCHESTRATOR's decision to delegate; the delegate's own tool use is already
# bounded by its allowlist. Worse, an "ask" inside a headless run has nobody to answer it, so
# leaving this out turns an inherited hook into a hang.
[ "${DELEGATE_DEPTH:-0}" -ge 1 ] && exit 0

HAVE_PY=1
command -v python3 > /dev/null 2>&1 || HAVE_PY=0
PAYLOAD="$(cat 2> /dev/null || true)"
[ -n "$PAYLOAD" ] || exit 0

# Appended to every reason a degraded gate emits. The operator needs to know the decision came
# from a weaker check than the one they installed -- and, since a degraded gate is coarser, why
# they may be seeing a prompt they would not normally get.
DEGRADED_NOTE=""
if [ "$HAVE_PY" -eq 0 ]; then
  DEGRADED_NOTE=" [DEGRADED -- python3 is unavailable, so this decision came from a raw-text scan of the payload rather than its parsed fields. Install python3 to restore the full gate.]"
fi

# bash cannot serialise JSON safely in general; it can serialise THESE strings, which are fixed
# literals in this file. The escaping is belt-and-braces for a future edit that adds one with a
# quote in it.
json_escape() {
  printf '%s' "$1" | sed -e 's/\\/\\\\/g' -e 's/"/\\"/g'
}

decide() { # decide <deny|ask> <reason>
  local msg="$2$DEGRADED_NOTE"
  if [ "$HAVE_PY" -eq 0 ]; then
    local d e ev
    d="$(json_escape "$1")"
    e="$(json_escape "$msg")"
    if [ "$TOOL" = "gemini" ]; then
      printf '{"decision": "%s", "reason": "%s"}\n' "$d" "$e"
    else
      if [ "$TOOL" = "copilot" ]; then ev="preToolUse"; else ev="PreToolUse"; fi
      printf '{"hookSpecificOutput": {"hookEventName": "%s", "permissionDecision": "%s", "permissionDecisionReason": "%s"}}\n' "$ev" "$d" "$e"
    fi
    exit 0
  fi
  python3 -I - "$TOOL" "$1" "$msg" << 'PY'
import json, sys
tool, decision, msg = sys.argv[1], sys.argv[2], sys.argv[3]
if tool == "gemini":
    out = {"decision": decision, "reason": msg}
else:
    ev = "preToolUse" if tool == "copilot" else "PreToolUse"
    out = {"hookSpecificOutput": {"hookEventName": ev,
                                  "permissionDecision": decision,
                                  "permissionDecisionReason": msg}}
print(json.dumps(out))
PY
  exit 0
}

# Field names differ per tool; try the known ones and give up quietly rather than guessing.
EXTRACT='
import json, sys
try:
    d = json.load(sys.stdin)
except Exception:
    sys.exit(0)
ti = d.get("tool_input") or d.get("toolInput") or d.get("input") or {}
name = d.get("tool_name") or d.get("toolName") or ""
cmd = ti.get("command") or ti.get("cmd") or "" if isinstance(ti, dict) else ""
path = ti.get("file_path") or ti.get("path") or "" if isinstance(ti, dict) else ""
# The command goes last because it can hold newlines, and each of its lines counts.
print(name); print(str(path).replace("\n", " ")); print(cmd)
'
# The python-free reader for the same three fields. Character scan, not a regex: a JSON string
# ends at the first unescaped quote, and `--brief "cat foo"` inside a command is exactly the
# case a regex gets wrong.
JEXTRACT='
function unesc(v,   o, i, n, c) {
  o = ""; n = length(v)
  for (i = 1; i <= n; i++) {
    c = substr(v, i, 1)
    if (c == "\\" && i < n) {
      i++
      c = substr(v, i, 1)
      if (c == "n") c = "\n"
      else if (c == "t") c = "\t"
      else if (c == "r") c = "\r"
      else if (c == "u") { o = o "\\u"; continue }
    }
    o = o c
  }
  return o
}
function findval(s, key,   p, i, n, c, out) {
  p = index(s, "\"" key "\"")
  if (p == 0) return ""
  i = p + length(key) + 2
  n = length(s)
  while (i <= n) {
    c = substr(s, i, 1)
    if (c == " " || c == "\t" || c == "\n" || c == ":") { i++ } else { break }
  }
  if (substr(s, i, 1) != "\"") return ""
  i++
  out = ""
  while (i <= n) {
    c = substr(s, i, 1)
    if (c == "\\") { out = out c substr(s, i + 1, 1); i += 2; continue }
    if (c == "\"") break
    out = out c
    i++
  }
  return unesc(out)
}
function pick(s, a, b,   v) { v = findval(s, a); if (v == "") v = findval(s, b); return v }
{ doc = doc $0 "\n" }
END {
  print pick(doc, "tool_name", "toolName")
  path = pick(doc, "file_path", "path")
  gsub(/\n/, " ", path)
  print path
  print pick(doc, "command", "cmd")
}
'
if [ "$HAVE_PY" -eq 1 ]; then
  FIELDS="$(printf '%s' "$PAYLOAD" | python3 -I -c "$EXTRACT" 2> /dev/null || true)"
else
  # No json module, so read the three fields with awk. It walks the payload as characters rather
  # than pattern-matching it, so an escaped quote inside a command value does not end the string
  # early. Weaker than the real parser in one way that matters: it takes the FIRST occurrence of
  # each key wherever it appears, with no notion of `tool_input` nesting. That is the honest
  # limit of the degraded lane -- and it is the same three fields, so every rule below is the
  # rule the parsed lane runs.
  FIELDS="$(printf '%s' "$PAYLOAD" | awk "$JEXTRACT" 2> /dev/null || true)"
fi
TOOL_NAME="$(printf '%s\n' "$FIELDS" | sed -n 1p)"
FILE_PATH="$(printf '%s\n' "$FIELDS" | sed -n 2p)"
CMD="$(printf '%s\n' "$FIELDS" | sed -n '3,$p')"

# The shared engine, resolved the way every other consumer resolves it: project layer, then home
# layer, then an explicit override. Empty when nothing is installed, which is a supported state --
# a board or a wired repo on a machine that never ran setup-secret-guard still has to work.
SCAN=""
for cand in \
  "${CLAUDE_PROJECT_DIR:-}/.claude/bin/secret-scan" \
  "${HOME:-}/.claude/bin/secret-scan" \
  "${SECRET_GUARD_HOME:-}/bin/secret-scan"; do
  case "$cand" in /*/.claude/bin/secret-scan | /*/bin/secret-scan) ;; *) continue ;; esac
  if [ -x "$cand" ]; then
    SCAN="$cand"
    break
  fi
done

DEGRADED_NOTE=""
if [ -z "$SCAN" ]; then
  DEGRADED_NOTE=" [DEGRADED -- the shared credential engine is not installed, so this decision came from a path-name regex that cannot see file contents. Install it with the setup-secret-guard skill.]"
fi

# matches <text> <regex> -- true when a line of the text matches. It counts and does not use
# `grep -q`, which exits at the first match: a command larger than the pipe then gives the writer a
# SIGPIPE, pipefail reports a miss, and the rule below does not fire.
matches() {
  [ "$(printf '%s' "$1" | grep -cE -- "$2")" -gt 0 ]
}

# is_credential <path> -- true when this file holds a credential. Content-aware where the engine
# resolves, path-shaped where it does not. Never prints anything: the caller names the rule.
is_credential() {
  [ -n "${1:-}" ] || return 1
  if [ -n "$SCAN" ] && [ -f "$1" ]; then
    "$SCAN" --quiet "$1" > /dev/null 2>&1 && return 0
  fi
  matches "$1" "$SECRET_RE"
}

# Credential-shaped paths. Deliberately short: a floor, matched against the intersection of what
# is gitignored and what looks like a secret. Content scanning at the dispatch boundary is the
# real check; this only catches the obvious reach for a known credential file.
# Boundary is start-of-string, a slash, whitespace, '=', or a quote — a path arrives as
# `cat .env` or `--task .env` just as often as `/etc/.env`, and anchoring only on ^ or / misses
# both. Quotes earn their place twice: `cat ".env"` is an ordinary command the unquoted form
# missed, and in degraded mode the haystack is raw JSON, where every value ends at a `"`.
Q="\"'"
B="(^|[[:space:]/=${Q}])"
E="(\$|[./[:space:]${Q}])"
SECRET_RE="${B}\.env${E}|\.pem($|[^a-z])|\.key($|[^a-z])|${B}secrets?/|id_rsa|${B}\.ssh/|credentials?\.json"

# The command as the rules below read it: one simple command on each line of PIECES. The scan cuts at
# a separator or a newline outside quotes, and it takes a substitution or a subshell out as pieces of
# its own. It drops what does not run: a comment, and the body of a here-document unless a shell
# reads it. A blank inside quotes becomes \037, so a quoted text stays one word. Awk, so that the
# degraded lane runs the same rules. This is not a shell parser: a name held in a variable passes.
PIECES_AWK='
function cut() { if (part ~ /[^[:space:]]/) { print part; if (part ~ shell) fed = 1 } part = "" }
function push(kind) { sp++; held[sp] = part; quote[sp] = q; type[sp] = kind; part = q = "" }
function pop() { cut(); part = held[sp]; q = quote[sp]; sp-- }
BEGIN { shell = "(^|[/[:space:]])(ba|z|da|k)?sh([[:space:]]|$)|^[[:space:]]*(ssh|eval)[[:space:]]" }
heredocs > 0 {
  line = $0
  if (tabs[first]) sub(/^\t+/, "", line)
  if (line == ends[first]) { first++; heredocs--; next }
  if (!fed) next
}
{
  n = length($0); seen = 0
  if (heredocs == 0) { fed = 0; first = 1; last = 0 }
  for (i = 1; i <= n; i++) {
    c = substr($0, i, 1); before = substr($0, i - 1, 1); if (i == 1) before = ""
    if (c == "\\" && (q != "\047" || ansi)) {
      if (i == n) { seen = 1; break }
      part = part c substr($0, ++i, 1)
      continue
    }
    if (q == "\047") { if (c == q) q = ""; part = part (c ~ /[[:space:]]/ ? "\037" : c); continue }
    if (c == "\"") { q = (q == c ? "" : c); part = part c; continue }
    if (c == "\140") { if (sp && type[sp] == c) pop(); else push(c); continue }
    if (c == "(" && (q == "" || before == "$")) {
      push(before == "(" ? "((" : c)
      continue
    }
    if (q != "") { part = part (c ~ /[[:space:]]/ ? "\037" : c); continue }
    if (c == "\047") { q = c; ansi = (before == "$"); part = part c; continue }
    if (c == ")") { if (sp && type[sp] != "\140") pop(); else cut(); continue }
    if (c == "#" && (before == "" || before ~ /[[:space:];|&(]/)) break
    if (c == "<" && before != "<" && (sp == 0 || type[sp] != "((")) {
      rest = substr($0, i)
      if (match(rest, /^<<-?[[:space:]]*["\047\\]?[A-Za-z_][A-Za-z0-9_.-]*/)) {
        word = substr(rest, 1, RLENGTH)
        heredocs++; last++
        tabs[last] = (word ~ /^<<-/)
        sub(/^<<-?[[:space:]]*["\047\\]?/, "", word)
        ends[last] = word
      }
    }
    if (index(";|&", c)) { cut(); continue }
    part = part c
  }
  # A quote or a trailing backslash carries the piece on to the next line.
  if (q != "") part = part "\037"; else if (seen) part = part " "; else cut()
}
END { while (sp > 0) pop(); cut() }
'
PIECES=""
[ -z "$CMD" ] || PIECES="$(printf '%s\n' "$CMD" | LC_ALL=C awk "$PIECES_AWK" 2> /dev/null)" || PIECES="$CMD"
# The same text for the rules that look for a path or a flag anywhere in the command.
CMD="$(printf '%s\n' "$PIECES" | LC_ALL=C sed $'s/\037/ /g')"

# runs NAME — true when a piece runs the script NAME, false when it only names the file. Reading,
# linting or committing the wrapper is ordinary work, and denying it stopped people from fixing the
# wrapper. A piece runs NAME when its first word is NAME, or when that word is a command that runs
# another one and NAME is in the piece.
RUNS='
function word(w) { gsub(/["\047\\]/, "", w); sub(/^.*\//, "", w); return w }
BEGIN {
  runner = "^([.]|source|eval|exec|command|env|sudo|doas|nohup|nice|setsid|stdbuf|timeout|gtimeout"
  runner = runner "|xargs|parallel|watch|ssh|docker|(ba|z|da|k)?sh|python[0-9.]*|perl|ruby|node)$"
}
$0 ~ ("(^|[/[:space:]\037\"\047=])" name "([[:space:]\037\"\047)]|$)") {
  b = ""
  n = split($0, w, /[[:space:]]+/)
  for (i = 1; i <= n; i++) {
    b = word(w[i])
    if (b == "" || w[i] ~ /^[A-Za-z_][A-Za-z0-9_]*=/) continue
    if (b !~ /^(if|then|elif|else|do|while|until|time|!|[{])$/) break
  }
  if (i > n) next # assignments only
  if (b == "command" && w[i + 1] ~ /^-[vV]$/) next # a lookup
  if (b ~ /^(ba|z|da|k)?sh$/ && w[i + 1] == "-n") next # a syntax check
  if (b == name || b ~ runner || (b == "find" && $0 ~ /[[:space:]]-(exec|ok)/)) hit = 1
}
END { exit !hit }
'
runs() {
  case "$PIECES" in *"$1"*) ;; *) return 1 ;; esac
  # Only exit 1 clears the command. An awk that fails has judged nothing, so NAME counts as run.
  local rc=0
  printf '%s\n' "$PIECES" | LC_ALL=C awk -v name="$1" "$RUNS" 2> /dev/null || rc=$?
  [ "$rc" -ne 1 ]
}

# (4) A native dispatch is an Agent tool call: the prompt is the brief, and subagent_type names the
# agent file. Only an agent file the cascade lists as a native agent is gated. Any other subagent
# is ordinary Claude Code work, not delegation, and passes untouched. The checks themselves are
# delegate-run's own (--check), so a native brief meets exactly the rules a cli brief meets.
if [ "$TOOL" = "claude" ] && { [ "$TOOL_NAME" = "Agent" ] || [ "$TOOL_NAME" = "Task" ]; }; then
  # Without python3 neither the roster nor the checks can run, so nothing tells a native agent
  # from any other. Ask rather than allow: the person can still dispatch, knowingly.
  [ "$HAVE_PY" -eq 1 ] || decide ask "The delegation gate cannot check this subagent dispatch, so its brief has not been checked for never-delegate paths, restricted work or credentials."
  GATE_HERE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
  # The roster is the project's, wherever the session's shell has moved to. File paths in the prompt
  # are read from the current directory, because that is where the subagent starts.
  SCOPE_DIR="${CLAUDE_PROJECT_DIR:-$PWD}"
  # An agent the cascade does not resolve here is not gated: one the policy narrowed away, or one
  # whose layer does not load. A cascade with errors still prints what it did resolve, and when that
  # lists the agent, delegate-run --check refuses on the same errors.
  ROSTER="$(python3 "${GATE_HERE}/resolve-backends.py" --scope "$SCOPE_DIR" 2> /dev/null || true)"
  [ -n "$ROSTER" ] || exit 0
  # The checked text goes to files delegate-run can scan. This script made the directory and the
  # two files in it, so it deletes them by name and then the empty directory (ADR 0028).
  BRIEF_DIR="$(mktemp -d)" || decide deny "The delegation gate could not make a temp directory, so it cannot check this subagent dispatch."
  trap 'rm -f "${BRIEF_DIR}/brief.txt" "${BRIEF_DIR}/never.txt"; rmdir "$BRIEF_DIR" 2> /dev/null || true' EXIT
  # A native prompt usually passes the brief by path ("read the brief at BRIEF_PATH"), so the prompt
  # alone is one sentence and checking it would check nothing. Up to four files the prompt names
  # are read, each up to 1 MB. A path with a space in it is not seen.
  #   brief.txt  the prompt and every named file: the credential scan and the restricted stop.
  #   never.txt  the prompt, the named paths, and the named .md files: the never-delegate floor.
  #              A brief is markdown. A source file that reads process.env is not a brief, and
  #              neither is AGENTS.md, whose delegation block lists the never-delegate paths.
  # The agent name prints before the files are built and "built" after, so a failure part way
  # through is a match without "built", which denies instead of passing.
  MATCH="$(printf '%s' "$PAYLOAD" | python3 -I -c '
import json, os, re, sys
try:
    d = json.load(sys.stdin)
    r = json.loads(sys.argv[1])
except Exception:
    sys.exit(0)
ti = d.get("tool_input") or d.get("toolInput") or {}
if not isinstance(ti, dict):
    sys.exit(0)
sub = ti.get("subagent_type") or ""
names = [a.get("name") for a in r.get("agents", [])
         if a.get("backend") == "native" and sub and a.get("agent_file") == sub]
if not names:
    sys.exit(0)
print(names[0], flush=True)
prompt = str(ti.get("prompt") or "")
brief, never, seen = [prompt], [prompt], set()
for tok in re.findall(r"[A-Za-z0-9_./~-]+", prompt):
    path = os.path.expanduser(tok.rstrip("."))
    if len(seen) >= 4 or not os.path.isfile(path):
        continue
    real = os.path.realpath(path)
    if real in seen:
        continue
    seen.add(real)
    never.append(path)
    try:
        with open(real, "rb") as fh:
            text = fh.read(1 << 20).decode("utf-8", "replace")
    except OSError:
        continue  # this user cannot read it, so neither can the subagent
    brief.append(text)
    if real.endswith(".md") and os.path.basename(real) != "AGENTS.md":
        never.append(text)
for name, parts in (("brief.txt", brief), ("never.txt", never)):
    with open(os.path.join(sys.argv[2], name), "w", encoding="utf-8", errors="replace") as fh:
        fh.write("\n".join(parts))
print("built")
' "$ROSTER" "$BRIEF_DIR" 2> /dev/null || true)"
  NATIVE_AGENT="$(printf '%s\n' "$MATCH" | sed -n 1p)"
  [ -n "$NATIVE_AGENT" ] || exit 0
  [ "$(printf '%s\n' "$MATCH" | sed -n 2p)" = "built" ] \
    || decide deny "The delegation gate could not read the brief of this native dispatch to ${NATIVE_AGENT}, so it cannot check it. Do the work in this session, or simplify the prompt."
  CHECK_RC=0
  CHECK_OUT="$(cd "$SCOPE_DIR" && bash "${GATE_HERE}/delegate-run" --check --agent "$NATIVE_AGENT" \
    --task "${BRIEF_DIR}/brief.txt" --never-from "${BRIEF_DIR}/never.txt" 2>&1)" || CHECK_RC=$?
  [ "$CHECK_RC" -eq 0 ] && exit 0
  # The refusal names a pattern or a rule id, never a matched value: delegate-run reports only
  # those. A message that is not JSON is a usage or config error, passed on as it came.
  WHY="$(printf '%s\n' "$CHECK_OUT" | tail -n 1 | python3 -I -c '
import json, sys
line = sys.stdin.read().strip()
try:
    d = json.loads(line)
    msg = d.get("reason") or d.get("status") or line
    if d.get("rules"):
        msg += " (rules: " + str(d["rules"]) + ")"
except Exception:
    msg = line
print(msg[:400])
' 2> /dev/null || true)"
  decide deny "This native dispatch to ${NATIVE_AGENT} failed the delegation brief checks: ${WHY:-exit $CHECK_RC}. Remove it from the brief, or do the work in this session."
fi

if [ -n "$CMD" ]; then
  # (2) direct backend invocation
  if runs delegate-agent; then
    decide deny "Do not invoke delegate-agent directly — it skips the consent gate, the never-delegate paths, the secret scans, and round accounting. Dispatch through delegate-run, which the run-delegate-agent skill drives."
  fi

  if runs delegate-run; then
    # Recording consent and dry runs never reach a backend.
    matches "$CMD" '--(approve|dry-run)([[:space:]]|=|$)' && exit 0
    # (3, dispatch-bound) a dispatch that names a credential is refused outright. The path
    # regex catches a path that is not on this machine at all; the engine catches a file that
    # is here and holds a credential under an innocuous name. A dispatch is rare and
    # irreversible, so it is worth spawning the scanner for the files it actually names.
    if matches "$CMD" "$SECRET_RE"; then
      decide deny "This dispatch names a credential-shaped path. Secrets are never sent to a delegated agent — that exposure is not yours to consent to on its behalf. Remove the path from the brief."
    fi
    if [ -n "$SCAN" ]; then
      scanned=0
      for tok in $CMD; do
        [ "$scanned" -lt 4 ] || break
        case "$tok" in -*) continue ;; esac
        [ -f "$tok" ] || continue
        scanned=$((scanned + 1))
        if "$SCAN" --quiet "$tok" > /dev/null 2>&1; then
          decide deny "This dispatch names a file that holds a credential, even though its name does not look like one. Secrets are never sent to a delegated agent — that exposure is not yours to consent to on its behalf. Remove it from the brief."
        fi
      done
    fi
    # (1) consent
    matches "$CMD" '--approved([[:space:]]|=)' || decide deny \
      "This dispatch has no recorded consent. Assess the task first (fit, size, party, risk), ask the user, then record it: delegate-run --approve TASK_ID --class CLASS --allow '<tools>'. See the run-delegate-agent skill."
    exit 0
  fi

  # (3, main session) Left to the secret guard where it is installed: it rewrites the read
  # into a masked one, so nothing reaches the transcript and there is nothing to ask about.
  # Prompting anyway would turn a silent, safe read into an interruption -- and since `ask`
  # outranks the guard's `allow`, it would actively undo the better outcome.
  # Installed is not the same as runnable. The secret guard is a python script too, so when
  # python3 is missing the thing this rule was standing down for cannot mask anything either,
  # and yielding to it would leave the read unguarded by anyone. Yield only to a guard that
  # can actually run.
  if { [ -z "$SCAN" ] || [ "$HAVE_PY" -eq 0 ]; } && matches "$CMD" "$SECRET_RE"; then
    decide ask "This command reads a credential-shaped path. Anything it prints enters this transcript, which persists to disk and cannot be redacted afterwards. Allow only if you meant to."
  fi
fi

# The Read tool's output cannot be rewritten by any hook, so unlike a shell read there is no
# masked version to fall back on. This one still asks, and the engine makes it see files whose
# names give nothing away.
if [ -n "$FILE_PATH" ] && [ "$TOOL_NAME" = "Read" ]; then
  if is_credential "$FILE_PATH"; then
    decide ask "Reading this file puts a credential into this transcript, which persists to disk and cannot be redacted afterwards. Allow only if you meant to."
  fi
fi

exit 0
