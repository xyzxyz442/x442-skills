#!/usr/bin/env bash
# setup-delegate-agent.sh — wire a repo to dispatch work to the agents its cascade already permits.
#
#   setup-delegate-agent.sh <repo> [--tools claude,gemini,copilot] [--dry-run]
#
# Installs the machinery — dispatcher, wrapper, adapters, resolver, consent hook — and renders the
# AGENTS.md routing block from whatever .agents/delegate.json resolves to. It never invents an
# agent; declaring one is register-delegate-agents' job.
#
# The cli wrapper, adapters and broker serve cli agents only. Every roster gets the worker rules
# file, the AGENTS.md block, and the consent gate with the dispatcher and resolver it calls: the gate
# runs the brief checks on a native dispatch too. The installer checks that each agent file exists.
#
# Idempotent: byte-compares before writing, so a second run leaves `git status` clean. Writes only
# inside <repo>. bash 3.2 compatible, which is what macOS ships.

set -euo pipefail
SKILL="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
ASSETS="${SKILL}/assets"
PAYLOAD="${SKILL}/scripts/payload"
RESOLVER="${SKILL}/scripts/manifest/resolve.py"

die() {
  echo "setup-delegate-agent: $1" >&2
  exit "${2:-1}"
}
install_file() {
  local s="$1" d="$2"
  mkdir -p "$(dirname "$d")"
  if [ ! -f "$d" ] || ! cmp -s "$s" "$d"; then
    cp "$s" "$d"
    echo "  + ${d#"$REPO"/}"
  else
    echo "  = ${d#"$REPO"/} up to date"
  fi
}

REPO="${1:?usage: setup-delegate-agent.sh <repo> [--tools ...] [--dry-run]}"
shift || true
TOOLS="claude"
DRY=0
while [ $# -gt 0 ]; do
  case "$1" in
    --tools)
      TOOLS="$2"
      shift 2
      ;;
    --dry-run)
      DRY=1
      shift
      ;;
    *) die "unknown option $1" ;;
  esac
done

REPO="$(cd "$REPO" 2> /dev/null && git rev-parse --show-toplevel 2> /dev/null)" \
  || die "not a git working tree: refusing to install (run initial-project first)"
[ -f "$REPO/AGENTS.md" ] || die "no AGENTS.md at repo root — run initial-project first; not fabricating it here"
command -v python3 > /dev/null 2>&1 || die "python3 is required" 69
command -v jq > /dev/null 2>&1 || die "jq is required (brew install jq)" 69

# Resolve BEFORE writing anything. A block advertising an agent that does not resolve is worse
# than no block: it tells the assistant a route exists that will fail on first use.
RESOLVED="$(cd "$REPO" && python3 "$RESOLVER" --scope "$REPO" 2> /dev/null)" || {
  echo "setup-delegate-agent: no usable agent resolved in this scope." >&2
  (cd "$REPO" && python3 "$RESOLVER" --scope "$REPO" 2> /dev/null) \
    | jq -r '.errors[]? | "  error: " + .' >&2 || true
  echo "  Declare one with the register-delegate-agents skill, then re-run." >&2
  exit 78
}
NAGENTS="$(printf '%s' "$RESOLVED" | jq '.agents | length')"
[ "$NAGENTS" -gt 0 ] || die "the cascade resolves zero agents in this scope — nothing to wire" 78
NCLI="$(printf '%s' "$RESOLVED" | jq '[.agents[] | select(.backend == "cli")] | length')"

# A native agent runs from a Claude Code agent file. A block that names a file nobody can find is a
# route that fails on first use, so stop before writing. The home layer is the resolver's own.
AGENT_HOME="${DELEGATE_HOME:-$HOME}"
for af in $(printf '%s' "$RESOLVED" | jq -r '.agents[] | select(.backend == "native") | .agent_file'); do
  [ -f "${AGENT_HOME}/.claude/agents/${af}.md" ] || [ -f "${REPO}/.claude/agents/${af}.md" ] \
    || die "agent file ${af}.md not found in ${AGENT_HOME}/.claude/agents/ or ${REPO}/.claude/agents/ — create it, then re-run" 78
done

if [ "$DRY" -eq 1 ]; then
  printf '%s' "$RESOLVED" | jq -c '{primary, default, agents:[.agents[]|{name,backend,adapter,party}], never:(.never_delegate|length)}'
  echo "would wire tools: $TOOLS"
  exit 0
fi

echo "wiring $REPO ($NAGENTS agent(s), default: $(printf '%s' "$RESOLVED" | jq -r '.default // "none"'))"

# The worker rules file and its stamp install for every roster: each brief names it as the first
# file to read, native or cli. The stamp sits next to it so a native-only install carries one too.
install_file "${ASSETS}/worker.md" "${REPO}/.agents/delegate/worker.md"
install_file "${SKILL}/scripts/payload.version" "${REPO}/.agents/delegate/.version"

# The gate checks every dispatch, native or cli, so it installs for every roster. It calls the
# resolver to read the roster and delegate-run --check to run the brief checks.
BIN="${REPO}/.agents/bin"
install_file "${PAYLOAD}/delegate-run" "${BIN}/delegate-run"
install_file "${PAYLOAD}/consent-gate.sh" "${BIN}/consent-gate.sh"
# One source of truth: the verifier reads the skill's copy, the runtime reads this one, and the
# byte-compare is what keeps them from drifting apart.
install_file "$RESOLVER" "${BIN}/resolve-backends.py"
# Payload stamp: what version of the .agents/bin machinery this install carries. Committed with
# the payload so a teammate's checkout carries it too, and readable with `cat` — a reader with
# nothing but bash can still tell an installed payload from what the skill now ships.
install_file "${SKILL}/scripts/payload.version" "${BIN}/.version"
chmod +x "${BIN}/delegate-run" "${BIN}/consent-gate.sh"
if [ "$NCLI" -gt 0 ]; then
  install_file "${PAYLOAD}/delegate-agent" "${BIN}/delegate-agent"
  for a in "${PAYLOAD}"/adapters/*.sh; do
    install_file "$a" "${BIN}/adapters/$(basename "$a")"
  done
  chmod +x "${BIN}/delegate-agent" "${BIN}"/adapters/*.sh
  # The broker serves a cli dispatch, so it installs with the cli machinery and no earlier.
  install_file "${ASSETS}/delegate-to-agent.md" "${REPO}/.claude/agents/delegate-to-agent.md"
fi

python3 -I - "$REPO/AGENTS.md" "$ASSETS/agents-delegate.md" "$RESOLVED" "${SKILL}/scripts/manifest" << 'PY'
import json, pathlib, re, sys

# The splice itself lives in manifest/splice.py so it can carry a --selftest: it used to
# be eight lines here and silently dropped the blank line between this block and a
# sibling skill's. Rendering stays here, where the resolved cascade is.
sys.path.insert(0, sys.argv[4])
from splice import same_but_for_tables, splice  # noqa: E402

agents_md = pathlib.Path(sys.argv[1])
block = pathlib.Path(sys.argv[2]).read_text()
r = json.loads(sys.argv[3])
agents = r["agents"]

order = {n: i for i, n in enumerate(r.get("prefer", []))}
agents = sorted(agents, key=lambda a: order.get(a["name"], 999))
rows = ["| # | Agent | Backend | Adapter | Model | Context | Party | Good for |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |"]
for i, a in enumerate(agents, 1):
    ctx = f"{round(a['context'] / 1000)}k" if a.get("context") else "—"
    kinds = ", ".join(f"`{k}`" for k in a.get("kinds", [])) or "—"
    # A native agent has no adapter, and its model may be unset: the agent file decides.
    adapter = f"`{a['adapter']}`" if a.get("adapter") else "—"
    model = f"`{a['model']}`" if a.get("model") else "—"
    # The agent file is the dispatch handle of a native agent, so the roster names it.
    backend = f"native (`{a['agent_file']}`)" if a.get("backend") == "native" else "cli"
    rows.append(f"| {i} | `{a['name']}` | {backend} | {adapter} | {model} | {ctx} "
                f"| **{a['party']}** | {kinds} |")
roster = "\n".join(rows)

mode = r.get("mode", "manual")
if mode == "auto":
    auto_kinds = sorted({k for a in agents for k in a.get("auto_approve", [])})
    listed = ", ".join(f"`{k}`" for k in auto_kinds) or "nothing yet"
    mode_note = (f"Auto mode dispatches **without asking** only for pre-approved kinds ({listed}), "
                 f"and only when the dispatch is read-only or worktree-isolated. Everything else "
                 f"still prompts.")
    if any(a.get("backend") == "native" for a in agents):
        mode_note += (" Only the cli dispatcher enforces the read-only or worktree rule. For a "
                      "native agent, you apply it yourself before you dispatch.")
elif mode == "off":
    mode_note = "**Delegation is disabled in this scope.** Do the work here."
else:
    mode_note = "Manual mode — every dispatch prompts before it runs."

# The predicate is not cosmetic. Whether sensitivity is a reason to delegate or a reason not to
# depends entirely on who else ends up seeing the code, so render the half that is true here.
if any(a["party"] == "third-party" for a in agents):
    note = ("**At least one agent here is third-party — code sent to it reaches someone who cannot "
            "already see it.** Delegate to those on cost and volume only; anything confidential "
            "stays with the orchestrator, however mechanical it looks.")
    decision = ("may_escalate = complexity(task) > CEILING\n"
                "delegate     = not may_escalate\n"
                "               # sensitivity NEVER routes to a third-party agent")
elif all(a["party"] == "local" for a in agents):
    note = ("Every agent here runs on this machine, so delegated work does not leave. Sensitivity "
            "is a reason to prefer them, not to avoid them.")
    decision = ("must_stay_local = sensitivity(task) >= CONFIDENTIAL\n"
                "may_escalate    = complexity(task)  >  LOCAL_CEILING\n"
                "delegate        = must_stay_local or not may_escalate")
else:
    note = ("Every agent here is either on this machine or already sees this code as your primary "
            "assistant, so delegating adds no new observer.")
    decision = ("may_escalate = complexity(task) > CEILING\n"
                "delegate     = not may_escalate")

never = r.get("never_delegate", [])
never_txt = ", ".join(f"`{n}`" for n in never[:4]) + (", …" if len(never) > 4 else "")

block = (block
         .replace("PLACEHOLDER_PRIMARY", f"`{r.get('primary') or 'unset'}`")
         .replace("PLACEHOLDER_MODE_NOTE", mode_note)
         .replace("PLACEHOLDER_MODE", f"`{mode}`")
         .replace("PLACEHOLDER_ROSTER", roster)
         .replace("PLACEHOLDER_PARTY_NOTE", note)
         .replace("PLACEHOLDER_DECISION", decision)
         .replace("PLACEHOLDER_NEVER", never_txt))

# The cli dispatch example, and the sentences that explain it, exist for the dispatcher. A roster
# with no cli agent has no dispatcher to describe, so those spans are cut out whole.
if any(a.get("backend") == "cli" for a in agents):
    block = re.sub(r"<!-- cli:(begin|end) -->\n\n", "", block)
else:
    block = re.sub(r"<!-- cli:begin -->\n\n.*?<!-- cli:end -->\n\n", "", block, flags=re.S)

text = agents_md.read_text() if agents_md.exists() else ""
try:
    new = splice(text, block, same=same_but_for_tables)
except ValueError as e:
    sys.exit(str(e))
if new != text:
    agents_md.write_text(new)
    print("  + AGENTS.md delegate block")
else:
    print("  = AGENTS.md delegate block up to date")
PY

# The consent gate guards delegate-run and, on Claude, the Agent tool a native dispatch uses.
OLDIFS="$IFS"
IFS=','
for t in $TOOLS; do
  IFS="$OLDIFS"
  [ -n "$t" ] || continue
  # The merge itself lives in merge-consent-hook.py so it can carry a --selftest: it decides
  # what this installer is allowed to delete from a settings file setup-handoff also writes,
  # and inline in a heredoc no assertion could reach it. See hook-config-merge-clobber-handoff.
  python3 "${SKILL}/scripts/merge-consent-hook.py" "$REPO" "$t"
  IFS=','
done
IFS="$OLDIFS"

GI="${REPO}/.gitignore"
touch "$GI"
# worker.md and its stamp live in .agents/delegate/ and are committed, while briefs and results
# there are not. Git cannot re-include a file under an excluded directory, so the entry ignores the
# directory's contents and re-includes the two files. An older install wrote the plain directory
# line; rewrite it in place, because left behind it would still exclude the whole directory.
# The old line may carry a CRLF ending or a leading slash, and git still reads both as the whole
# directory, so the match strips a trailing carriage return and accepts the slash form.
gi_has() { # a whole line, ignoring a trailing carriage return
  awk -v want="$1" '{ sub(/\r$/, "") } $0 == want { found = 1 } END { exit !found }' "$GI"
}
if gi_has ".agents/delegate/" || gi_has "/.agents/delegate/"; then
  GI_TMP="$(mktemp "${GI}.XXXXXX")"
  awk '{ line = $0; cr = ""; if (sub(/\r$/, "", line)) cr = "\r" }
    line == ".agents/delegate/" || line == "/.agents/delegate/" {
      print ".agents/delegate/*" cr; print "!.agents/delegate/worker.md" cr; print "!.agents/delegate/.version" cr; next }
    { print }' "$GI" > "$GI_TMP"
  chmod 644 "$GI_TMP"
  mv "$GI_TMP" "$GI"
  echo "  ~ .gitignore .agents/delegate/ now re-includes worker.md and .version"
fi
# An entry appended to a file with no final newline would join the last line and break both.
[ ! -s "$GI" ] || [ -z "$(tail -c 1 "$GI")" ] || echo >> "$GI"
for entry in ".agents/delegate/*" "!.agents/delegate/worker.md" "!.agents/delegate/.version" ".delegate-agent/"; do
  gi_has "$entry" || {
    printf '%s\n' "$entry" >> "$GI"
    echo "  + .gitignore $entry"
  }
done
# The hook is committed, so the gate it calls must be too. The common Python and Visual Studio
# templates ignore every bin folder, and then a clone has the hook and no gate: the hook exits 127,
# which the tool treats as a non-blocking error.
if git -C "$REPO" check-ignore -q .agents/bin/consent-gate.sh; then
  # The last rule wins, so the line works only at the end, and once is enough there.
  [ "$(tail -n 1 "$GI")" = "!.agents/bin/" ] || {
    printf '%s\n' "!.agents/bin/" >> "$GI"
    echo "  + .gitignore !.agents/bin/"
  }
  git -C "$REPO" check-ignore -q .agents/bin/consent-gate.sh \
    && echo "WARNING: git still ignores .agents/bin/consent-gate.sh, so a clone gets no gate. Fix the ignore rule, then commit the folder."
fi

echo
THIRD="$(printf '%s' "$RESOLVED" | jq -r '[.agents[]|select(.party=="third-party")|.name]|join(", ")')"
[ -n "$THIRD" ] && echo "NOTE: third-party agent(s) permitted here: ${THIRD} — code sent to them leaves this machine."
command -v trivy > /dev/null 2>&1 \
  || echo "WARNING: trivy is not installed. Dispatches fail closed without it, native ones included (brew install trivy)."
exit 0
