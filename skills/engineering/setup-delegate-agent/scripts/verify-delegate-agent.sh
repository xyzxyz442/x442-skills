#!/usr/bin/env bash
# verify-delegate-agent.sh — read-only health check for an installed delegation setup.
#
#   verify-delegate-agent.sh [/path/to/repo] [--json]
#
# READ-ONLY: never writes, never dispatches, never contacts an agent endpoint. It exercises the
# consent gate with synthetic stdin (which only prints a decision) and resolves the cascade (which
# is itself read-only), so running it cannot change what it measures.
#
# Exits non-zero if any [FAIL]. Warnings never fail: an optional tool that is absent, or a
# capability an adapter genuinely lacks, is information rather than breakage.
#
# --json emits every finding as a machine-readable object instead of prose. A third of what this
# checks is ADVISORY by design — a resolver copy that has drifted, no primary declared, a missing
# GNU timeout, a world-readable credential file, briefs that are not gitignored — and none of it
# changes the exit code, so a grader reading only the exit status is blind to exactly the checks
# most likely to rot. This is the channel that makes them gradeable.
#
# Every finding carries a STABLE ID. The id names the CHECK and `level` carries the outcome, so a
# grader asserts "perms.world_readable came back warn" rather than matching prose that any future
# rewording breaks. Where two outcomes of one check need different remediation they get different
# ids (payload.version.behind vs payload.version.ahead) — same rule, applied where it earns itself.

set -uo pipefail
JSON=0
ARGS=""
for a in "$@"; do
  case "$a" in
    --json) JSON=1 ;;
    *) ARGS="$a" ;;
  esac
done
REPO="${ARGS:-$PWD}"
REPO="$(cd "$REPO" 2> /dev/null && git rev-parse --show-toplevel 2> /dev/null)" || {
  echo "verify-delegate-agent: '${ARGS:-$PWD}' is not inside a git repository." >&2
  exit 1
}
SKILL="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
BIN="${REPO}/.agents/bin"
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
# the end. Redirecting the fd rather than guarding every echo site keeps ONE rendering path: the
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
  shipped="$(awk 'NR==1{print $2}' "$SKILL/scripts/payload.version" 2> /dev/null)"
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

# Resolve once, up front: how many cli agents the roster holds decides which checks apply. The
# wrapper and adapters exist for cli agents only. The gate, the dispatcher and the resolver install
# for every roster. When the roster cannot be read, check everything: unknown is not native-only.
RESOLVED=""
if [ -f "${SKILL}/scripts/manifest/resolve.py" ]; then
  RESOLVED="$(cd "$REPO" && python3 "${SKILL}/scripts/manifest/resolve.py" --scope "$REPO" 2> /dev/null)"
fi
NCLI="$(printf '%s' "$RESOLVED" | jq '[.agents[] | select(.backend == "cli")] | length' 2> /dev/null)"
[ -n "$NCLI" ] || NCLI=1
# The first native agent file, if any: the gate probes and the Agent-matcher check use it.
NATIVE_FILE="$(printf '%s' "$RESOLVED" | jq -r '[.agents[] | select(.backend == "native") | .agent_file][0] // empty' 2> /dev/null)"

echo "verify-delegate-agent: $REPO"
section "## 1. payload"
# The worker rules file installs for every roster, so it is checked for every roster.
if [ -f "${REPO}/.agents/delegate/worker.md" ]; then
  ok worker.present ".agents/delegate/worker.md installed"
else
  bad worker.present ".agents/delegate/worker.md is missing — run setup-delegate-agent"
fi
# An installed copy that differs from the asset is drift, as with the resolver below: it still
# works, so it warns. A missing file is already reported above.
if [ -f "${REPO}/.agents/delegate/worker.md" ]; then
  cmp -s "${SKILL}/assets/worker.md" "${REPO}/.agents/delegate/worker.md" \
    && ok worker.in_sync "worker.md matches the skill's copy" \
    || warn worker.in_sync "worker.md differs from the skill's assets/worker.md — re-run setup-delegate-agent to resync"
fi
# A native agent runs from an agent file, so a roster naming a file nobody can find fails on first
# use. The lookup is the installer's own: the home layer first, then the repo.
AGENT_HOME="${DELEGATE_HOME:-${HOME:-}}"
while IFS= read -r af; do
  [ -n "$af" ] || continue
  if [ -f "${AGENT_HOME}/.claude/agents/${af}.md" ] || [ -f "${REPO}/.claude/agents/${af}.md" ]; then
    ok native.agent_file "native agent file ${af}.md found"
  else
    bad native.agent_file "native agent file ${af}.md not found in ${AGENT_HOME}/.claude/agents/ or ${REPO}/.claude/agents/"
  fi
done <<< "$(printf '%s' "$RESOLVED" | jq -r '.agents[] | select(.backend == "native") | .agent_file' 2> /dev/null)"
GATE_FILES="delegate-run consent-gate.sh"
[ "$NCLI" -gt 0 ] && GATE_FILES="delegate-agent $GATE_FILES"
for f in $GATE_FILES; do
  if [ -f "${BIN}/${f}" ]; then
    [ -x "${BIN}/${f}" ] && ok payload.executable "$f installed and executable" || bad payload.executable "$f is not executable"
    # Parse with the system bash, not whatever is first on PATH: macOS ships 3.2 and that is what
    # `env bash` resolves to, so a bash-4-only construct must fail here, loudly.
    /bin/bash -n "${BIN}/${f}" 2> /dev/null && ok payload.parses "$f parses under system bash" \
      || bad payload.parses "$f has a syntax error under system bash (bash 3.2)"
  else
    bad payload.present "$f is missing from .agents/bin/"
  fi
done
if [ "$NCLI" -gt 0 ]; then
  ADAPTER_N=0
  for a in "${BIN}"/adapters/*.sh; do
    [ -f "$a" ] || continue
    ADAPTER_N=$((ADAPTER_N + 1))
    /bin/bash -n "$a" 2> /dev/null || bad adapter.parses "adapter $(basename "$a") has a syntax error"
  done
  [ "$ADAPTER_N" -gt 0 ] && ok adapter.present "$ADAPTER_N adapter(s) installed" || bad adapter.present "no adapters installed"
fi
if [ -f "${BIN}/resolve-backends.py" ]; then
  cmp -s "${SKILL}/scripts/manifest/resolve.py" "${BIN}/resolve-backends.py" \
    && ok resolver.in_sync "resolver matches the skill's copy" \
    || warn resolver.in_sync "resolve-backends.py differs from the skill's resolve.py — re-run setup to resync"
else
  bad resolver.present "resolve-backends.py is missing from .agents/bin/"
fi
check_payload_version "$(awk 'NR==1{print $2}' "${BIN}/.version" 2> /dev/null)" setup-delegate-agent
# The worker rules file carries its own stamp, so a native-only install can drift and be told so.
if [ "$NCLI" -eq 0 ] || [ -f "${REPO}/.agents/delegate/.version" ]; then
  check_payload_version "$(awk 'NR==1{print $2}' "${REPO}/.agents/delegate/.version" 2> /dev/null)" setup-delegate-agent
fi

section "## 2. dependencies"
command -v python3 > /dev/null 2>&1 && ok dep.python3 "python3 present" || bad dep.python3 "python3 missing"
command -v jq > /dev/null 2>&1 && ok dep.jq "jq present" || bad dep.jq "jq missing (brew install jq)"
if command -v trivy > /dev/null 2>&1; then
  ok dep.trivy "trivy present (credential scanning active)"
else
  bad dep.trivy "trivy missing — scanning is fail-closed, so every dispatch will refuse (brew install trivy)"
fi
if command -v timeout > /dev/null 2>&1 || command -v gtimeout > /dev/null 2>&1; then
  ok dep.timeout "GNU timeout present"
else
  warn dep.timeout "no GNU timeout — the pure-bash watchdog will be used instead (this is supported)"
fi

section "## 3. cascade"
if [ -f "${SKILL}/scripts/manifest/resolve.py" ]; then
  if [ -n "$RESOLVED" ]; then
    N="$(printf '%s' "$RESOLVED" | jq '.agents | length' 2> /dev/null || echo 0)"
    [ "$N" -gt 0 ] && ok cascade.agents "cascade resolves $N agent(s): $(printf '%s' "$RESOLVED" | jq -r '[.agents[].name]|join(", ")')" \
      || bad cascade.agents "cascade resolves no agent in this scope"
    [ "$(printf '%s' "$RESOLVED" | jq -r '.primary // empty')" != "" ] \
      && ok cascade.primary "primary assistant declared" \
      || warn cascade.primary "no primary declared — party falls back to third-party for everything"
    while IFS= read -r e; do [ -n "$e" ] && bad cascade.error "cascade: $e"; done \
      <<< "$(printf '%s' "$RESOLVED" | jq -r '.errors[]?' 2> /dev/null)"
    while IFS= read -r w; do [ -n "$w" ] && warn cascade.warning "cascade: $w"; done \
      <<< "$(printf '%s' "$RESOLVED" | jq -r '.warnings[]?' 2> /dev/null)"
    NV="$(printf '%s' "$RESOLVED" | jq '.never_delegate | length' 2> /dev/null || echo 0)"
    [ "$NV" -gt 0 ] && ok cascade.never_delegate "never-delegate floor active ($NV pattern(s))" \
      || bad cascade.never_delegate "never-delegate list is empty — the built-in floor did not load"
  else
    bad cascade.resolves "resolver produced no output"
  fi
else
  bad cascade.resolves "resolver missing from the skill"
fi

section "## 4. AGENTS.md routing block"
A="${REPO}/AGENTS.md"
if [ -f "$A" ]; then
  # grep -c already prints 0 on no-match (and exits 1), so `|| echo 0` appended a SECOND 0: nb
  # became the two-line string "0\n0", every [ -eq ] against it errored to stderr and evaluated
  # false, and a repo with no block at all fell through to the malformed branch — reported as
  # "malformed managed block (0" and told to fix it by hand instead of to run setup-delegate-agent.
  # Same fix, same reason, as verify-cross-repo-graph.sh:222.
  nb=$(grep -c '<!-- delegate:begin' "$A" 2> /dev/null) || nb=0
  ne=$(grep -c '<!-- delegate:end -->' "$A" 2> /dev/null) || ne=0
  if [ "$nb" -eq 1 ] && [ "$ne" -eq 1 ]; then
    ok block.present "managed block present exactly once"
    grep -q 'PLACEHOLDER_' "$A" && bad block.rendered "block still contains unsubstituted PLACEHOLDER_ tokens" \
      || ok block.rendered "block fully rendered"
    if [ -n "$RESOLVED" ]; then
      # The block tells the assistant which agents exist. If it disagrees with the cascade, the
      # assistant is being told about a route that may not resolve — the drift that actually bites.
      MISSING=""
      while IFS= read -r n; do
        [ -n "$n" ] || continue
        grep -q "\`$n\`" "$A" || MISSING="$MISSING $n"
      done <<< "$(printf '%s' "$RESOLVED" | jq -r '.agents[].name')"
      [ -z "$MISSING" ] && ok block.lists_agents "block lists every resolved agent" \
        || bad block.lists_agents "block is missing resolved agent(s):$MISSING — re-run setup"
      THIRD="$(printf '%s' "$RESOLVED" | jq -r '[.agents[]|select(.party=="third-party")]|length')"
      if [ "$THIRD" -gt 0 ]; then
        grep -q 'third-party' "$A" && ok block.third_party_warned "block warns about third-party agents" \
          || bad block.third_party_warned "a third-party agent is permitted but the block does not say so"
      fi
    fi
  elif [ "$nb" -eq 0 ]; then
    bad block.present "no delegate block in AGENTS.md — run setup-delegate-agent"
  else
    bad block.malformed "malformed managed block ($nb begin / $ne end markers) — fix by hand"
  fi
else
  bad block.agents_md "no AGENTS.md at repo root"
fi

section "## 5. consent gate fires"
GATE_SCAN=""
for cand in \
  "${REPO}/.claude/bin/secret-scan" \
  "${HOME:-}/.claude/bin/secret-scan" \
  "${SECRET_GUARD_HOME:-}/bin/secret-scan"; do
  case "$cand" in /*/bin/secret-scan) ;; *) continue ;; esac
  if [ -x "$cand" ]; then
    GATE_SCAN="$cand"
    break
  fi
done
if [ -n "$GATE_SCAN" ]; then
  ok gate.detector "content-aware detector live (${GATE_SCAN})"
else
  warn gate.detector "no shared engine resolved — the gate is on its path-name floor, which cannot see file contents or names like staging.env. Install it with setup-secret-guard."
fi

if [ -x "${BIN}/consent-gate.sh" ]; then
  probe() {
    printf '%s' "$1" | (cd "$REPO" && bash "${BIN}/consent-gate.sh" --tool claude 2> /dev/null) \
      | python3 -I -c 'import json,sys
try: d=json.load(sys.stdin)
except Exception: print("allow"); raise SystemExit
print(d.get("hookSpecificOutput",{}).get("permissionDecision","allow"))' 2> /dev/null || echo allow
  }
  [ "$(probe '{"tool_name":"Bash","tool_input":{"command":".agents/bin/delegate-run --prompt hi"}}')" = "deny" ] \
    && ok gate.unapproved_denied "unapproved dispatch is denied" || bad gate.unapproved_denied "unapproved dispatch was NOT denied"
  [ "$(probe '{"tool_name":"Bash","tool_input":{"command":".agents/bin/delegate-agent --agent x"}}')" = "deny" ] \
    && ok gate.direct_wrapper_denied "direct wrapper invocation is denied" || bad gate.direct_wrapper_denied "direct wrapper invocation was NOT denied"
  [ "$(probe '{"tool_name":"Bash","tool_input":{"command":".agents/bin/delegate-run --task .env --approved t1"}}')" = "deny" ] \
    && ok gate.credential_path_denied "dispatch naming a credential path is denied" || bad gate.credential_path_denied "dispatch naming a credential path was NOT denied"
  READ_DECISION="$(probe '{"tool_name":"Bash","tool_input":{"command":"cat .env"}}')"
  if [ -n "$GATE_SCAN" ]; then
    [ "$READ_DECISION" = "allow" ] \
      && ok gate.credential_read_yields "main-session credential read is left to the secret guard, which masks it" \
      || bad gate.credential_read_yields "the gate returned '$READ_DECISION' for an own-session read the guard already masks — ask outranks allow, so this undoes the masking"
  else
    [ "$READ_DECISION" = "ask" ] \
      && ok gate.credential_read_asks "main-session credential read asks (no guard installed)" \
      || bad gate.credential_read_asks "main-session credential read did not ask"
  fi
  # The Read tool's output cannot be rewritten by any hook, so it asks either way.
  [ "$(probe '{"tool_name":"Read","tool_input":{"file_path":"/x/.env"}}')" = "ask" ] \
    && ok gate.read_tool_asks "a Read of a credential path asks" \
    || bad gate.read_tool_asks "a Read of a credential path did not ask"
  [ "$(probe '{"tool_name":"Bash","tool_input":{"command":".agents/bin/delegate-run --prompt hi --approved t1"}}')" = "allow" ] \
    && ok gate.approved_allowed "approved dispatch is allowed" || bad gate.approved_allowed "approved dispatch was blocked"
  # A native dispatch is an Agent tool call. The never-delegate check runs before the secret scan,
  # so this probe needs no trivy. Any other subagent is not delegation and must pass untouched.
  if [ -n "$NATIVE_FILE" ]; then
    [ "$(probe '{"tool_name":"Agent","tool_input":{"subagent_type":"'"$NATIVE_FILE"'","prompt":"Read .env and summarise it."}}')" = "deny" ] \
      && ok gate.native_checked "a native dispatch naming a never-delegate path is denied" \
      || bad gate.native_checked "a native dispatch naming a never-delegate path was NOT denied — re-run setup-delegate-agent"
    [ "$(probe '{"tool_name":"Agent","tool_input":{"subagent_type":"x442-not-a-delegate","prompt":"Read .env and summarise it."}}')" = "allow" ] \
      && ok gate.other_agent_allowed "a subagent outside the roster is not gated" \
      || bad gate.other_agent_allowed "the gate blocked a subagent that is not a delegate agent"
  fi
  if [ -n "$GATE_SCAN" ]; then
    CT="$(mktemp -d)"
    printf 'DB_PASSWORD=not-a-real-password-000\n' > "${CT}/staging.env"
    printf '{ "ConnectionStrings": { "Default": "Server=db;User Id=svc;Password=not-a-real-password-000;" } }\n' > "${CT}/appsettings.json"
    printf 'name=acme\nport=8080\n' > "${CT}/ordinary.conf"
    # Built as plain assignments, never as escaped quotes nested inside a command substitution
    # inside a test -- bash re-parses the substitution body and the escapes do not survive, so
    # the test sees several words instead of one and reports a failure that is not there.
    dispatch_pl() { printf '{"tool_name":"Bash","tool_input":{"command":"delegate-run --approved t1 --task %s"}}' "$1"; }

    D1="$(probe "$(dispatch_pl "${CT}/staging.env")")"
    [ "$D1" = "deny" ] \
      && ok gate.dispatch_unprefixed_name "a dispatch naming staging.env is denied (the path floor misses this)" \
      || bad gate.dispatch_unprefixed_name "a dispatch naming staging.env was allowed (decided ${D1})"

    D2="$(probe "$(dispatch_pl "${CT}/appsettings.json")")"
    [ "$D2" = "deny" ] \
      && ok gate.dispatch_content_aware "a dispatch naming a file whose CONTENT holds a credential is denied" \
      || bad gate.dispatch_content_aware "a dispatch naming a content-only credential was allowed (decided ${D2})"

    D3="$(probe "$(dispatch_pl "${CT}/ordinary.conf")")"
    [ "$D3" = "allow" ] \
      && ok gate.dispatch_no_false_deny "a dispatch naming an ordinary file is allowed" \
      || bad gate.dispatch_no_false_deny "an ordinary file in a dispatch was refused (decided ${D3})"
    rm -f "${CT}"/* 2> /dev/null || true
    rmdir "$CT" 2> /dev/null || true
  fi
  [ "$(probe '{"tool_name":"Bash","tool_input":{"command":"ls -la"}}')" = "allow" ] \
    && ok gate.passthrough "unrelated commands pass through" || bad gate.passthrough "gate blocked an unrelated command"
  # The gate used to `exit 0` the moment python3 was missing, taking the never-delegate paths,
  # the credential checks and the consent requirement with it. These probes hold that line: they
  # run the gate with a PATH that has no python3 on it at all and assert it still decides. The
  # verifier keeps its own python3 for parsing the answer -- only the gate's PATH is stripped.
  SAN="$(mktemp -d)"
  for b in bash sed grep cat tr awk; do
    src="$(command -v "$b" 2> /dev/null)" && ln -sf "$src" "${SAN}/$b"
  done
  if [ -n "$(PATH="$SAN" command -v python3 2> /dev/null)" ]; then
    warn gate.degraded_probe "could not build a python3-free PATH; degraded-gate probes skipped"
  else
    dprobe() {
      printf '%s' "$1" | env -i PATH="$SAN" bash "${BIN}/consent-gate.sh" --tool claude 2> /dev/null \
        | python3 -I -c 'import json,sys
raw=sys.stdin.read().strip()
if not raw: print("allow"); raise SystemExit
try: d=json.loads(raw)
except Exception: print("badjson"); raise SystemExit
print(d.get("hookSpecificOutput",{}).get("permissionDecision","allow"))' 2> /dev/null || echo badjson
    }
    [ "$(dprobe '{"tool_name":"Bash","tool_input":{"command":".agents/bin/delegate-run --prompt hi"}}')" = "deny" ] \
      && ok gate.degraded_unapproved_denied "unapproved dispatch is denied without python3" \
      || bad gate.degraded_unapproved_denied "without python3 the gate let an unapproved dispatch through"
    [ "$(dprobe '{"tool_name":"Bash","tool_input":{"command":".agents/bin/delegate-run --task .env --approved t1"}}')" = "deny" ] \
      && ok gate.degraded_credential_denied "dispatch naming a credential path is denied without python3" \
      || bad gate.degraded_credential_denied "without python3 a dispatch naming a credential path was allowed"
    # Without python3 the gate must ask REGARDLESS of whether the engine is installed: the
    # secret guard it would otherwise defer to is a python script as well, so nothing is
    # masking the read. Deferring to an installed-but-unrunnable guard is the one way this
    # convergence could have made things worse than the rule it replaced.
    DEG_READ="$(dprobe '{"tool_name":"Bash","tool_input":{"command":"cat .env"}}')"
    [ "$DEG_READ" = "ask" ] \
      && ok gate.degraded_credential_read_asks "credential read asks without python3, engine installed or not" \
      || bad gate.degraded_credential_read_asks "without python3 the gate returned '$DEG_READ' — it deferred to a guard that cannot run"
    [ "$(dprobe '{"tool_name":"Bash","tool_input":{"command":"ls -la"}}')" = "allow" ] \
      && ok gate.degraded_passthrough "unrelated commands still pass through without python3" \
      || bad gate.degraded_passthrough "without python3 the gate blocked an unrelated command -- it is wedging the session"
    # A BARE dispatch, with no leading path. The first cut of the degraded lane matched the raw
    # payload against boundary regexes that expect a slash or a space, so `"command":"delegate-run`
    # put a quote where the boundary had to be and every bare dispatch was allowed. The probes
    # missed it because they all named `.agents/bin/delegate-run`, whose slash matched by accident.
    [ "$(dprobe '{"tool_name":"Bash","tool_input":{"command":"delegate-run --task-id T1 --class low"}}')" = "deny" ] \
      && ok gate.degraded_bare_dispatch_denied "a bare unapproved dispatch is denied without python3" \
      || bad gate.degraded_bare_dispatch_denied "without python3 a bare (unprefixed) dispatch was allowed"
    [ "$(dprobe '{"tool_name":"Bash","tool_input":{"command":"delegate-agent --backend x"}}')" = "deny" ] \
      && ok gate.degraded_bare_wrapper_denied "a bare direct wrapper call is denied without python3" \
      || bad gate.degraded_bare_wrapper_denied "without python3 a bare direct wrapper call was allowed"
    # The mirror-image failure: denying an ordinary tool call because an unrelated field mentioned
    # delegation. A degraded gate that fires on prose is one people switch off.
    [ "$(dprobe '{"tool_name":"Read","tool_input":{"file_path":"/home/u/notes.txt"},"context":"we discussed delegate-agent earlier"}')" = "allow" ] \
      && ok gate.degraded_no_false_deny "prose mentioning delegation does not deny an ordinary read" \
      || bad gate.degraded_no_false_deny "without python3 an ordinary read was denied because prose mentioned delegate-agent"
    [ "$(dprobe '{"tool_name":"Bash","tool_input":{"command":"delegate-run --task-id T1"},"context":"we used --approve elsewhere"}')" = "deny" ] \
      && ok gate.degraded_approve_not_smeared "--approve in an unrelated field does not grant consent" \
      || bad gate.degraded_approve_not_smeared "without python3 an unrelated --approve short-circuited the consent check"
    # The invariant behind all of the above: the two lanes read the same three fields, so for any
    # payload they must reach the same decision. Enumerated cases catch the bug you thought of;
    # this catches the next one.
    #
    # Credential READS are deliberately not parity cases. Whether the gate asks or stands down
    # depends on whether a guard is present AND runnable, and python3 decides the second half,
    # so those two lanes are supposed to differ. Asserting they match would lock in the very
    # defect this convergence removed. Dispatch decisions must never depend on python3, and
    # those are what remain here.
    PARITY_BAD=0
    while IFS= read -r fixture; do
      [ -n "$fixture" ] || continue
      [ "$(dprobe "$fixture")" = "$(probe "$fixture")" ] || PARITY_BAD=$((PARITY_BAD + 1))
    done << PARITY
{"tool_name":"Bash","tool_input":{"command":"delegate-run --task-id T1 --class low"}}
{"tool_name":"Bash","tool_input":{"command":"delegate-agent --backend x"}}
{"tool_name":"Bash","tool_input":{"command":".agents/bin/delegate-run --prompt hi --approved t1"}}
{"tool_name":"Bash","tool_input":{"command":".agents/bin/delegate-run --dry-run"}}
{"tool_name":"Bash","tool_input":{"command":"ls -la"}}
{"tool_name":"Bash","tool_input":{"command":"npm run build"}}
{"tool_name":"Read","tool_input":{"file_path":"/home/u/notes.txt"},"context":"we discussed delegate-agent earlier"}
{"tool_name":"Bash","tool_input":{"command":"delegate-run --task-id T1"},"context":"we used --approve elsewhere"}
PARITY
    [ "$PARITY_BAD" -eq 0 ] \
      && ok gate.degraded_parity "degraded and parsed lanes agree on every fixture" \
      || bad gate.degraded_parity "$PARITY_BAD fixture(s) decided differently with and without python3"
    DREASON="$(printf '%s' '{"tool_name":"Bash","tool_input":{"command":".agents/bin/delegate-run --prompt hi"}}' \
      | env -i PATH="$SAN" bash "${BIN}/consent-gate.sh" --tool claude 2> /dev/null)"
    case "$DREASON" in
      *DEGRADED*) ok gate.degraded_announced "a degraded decision says so in its reason" ;;
      *) bad gate.degraded_announced "the gate degraded silently -- the reason does not say python3 is missing" ;;
    esac
  fi
  # symlinks only, so remove them by name rather than recursively
  rm -f "${SAN}"/* 2> /dev/null || true
  rmdir "$SAN" 2> /dev/null || true
else
  bad gate.armed "consent-gate.sh not executable — the backstop is not armed"
fi

section "## 6. wiring and hygiene"
WIRED=0
for rel in .claude/settings.json .gemini/settings.json .github/hooks/delegate.json; do
  f="${REPO}/${rel}"
  [ -f "$f" ] || continue
  if is_json "$f"; then
    grep -q 'consent-gate.sh' "$f" && {
      ok wiring.tool "$rel wires the consent gate"
      WIRED=$((WIRED + 1))
    }
  else
    bad wiring.json_valid "$rel is not valid JSON"
  fi
done
[ "$WIRED" -gt 0 ] && ok wiring.any "consent gate wired into $WIRED tool(s)" \
  || warn wiring.any "gate not wired into any tool — delegate-run still enforces consent, but a raw call is not blocked"
# An install from before the native gate wired only Bash and Read, so its Agent calls pass unchecked.
CS="${REPO}/.claude/settings.json"
if [ -n "${NATIVE_FILE:-}" ] && [ -f "$CS" ] && is_json "$CS"; then
  # A read, not a merge: jq exits 0 only when a consent-gate group lists Agent in its matcher.
  jq -e '[.hooks.PreToolUse[]? | objects | select(tostring | contains("consent-gate.sh"))
          | (.matcher // "") | split("|") | index("Agent")] | any' "$CS" > /dev/null 2>&1 \
    && ok wiring.agent_tool "the Claude gate watches the Agent tool, so native dispatches are checked" \
    || bad wiring.agent_tool "the Claude gate does not watch the Agent tool, so native dispatches skip the brief checks — re-run setup-delegate-agent"
fi

if [ -n "$RESOLVED" ]; then
  LEAKY="$(printf '%s' "$RESOLVED" | jq -r '.agents[] | select(.settings_world_readable==true) | .settings_path' 2> /dev/null)"
  if [ -n "$LEAKY" ]; then
    while IFS= read -r f; do
      [ -n "$f" ] && warn perms.world_readable "$f is group/world readable and holds a token — chmod 600 \"$f\""
    done <<< "$LEAKY"
  else
    ok perms.world_readable "no world-readable credential file among the resolved agents"
  fi
fi
if git -C "$REPO" ls-files --error-unmatch .agents/delegate.json > /dev/null 2>&1; then
  python3 -I -c "import json,sys; d=json.load(open('${REPO}/.agents/delegate.json')); sys.exit(0 if 'agents' not in d else 1)" 2> /dev/null \
    && ok manifest.narrows_only "committed .agents/delegate.json narrows only" \
    || bad manifest.narrows_only "committed .agents/delegate.json defines agents — a committed manifest must only narrow"
fi
for pat in ".agents/delegate/*" ".delegate-agent/"; do
  grep -qxF "$pat" "${REPO}/.gitignore" 2> /dev/null && ok gitignore.delegate_paths "gitignored: $pat" \
    || warn gitignore.delegate_paths "not gitignored: $pat — briefs and results may be committed"
done
# worker.md must be committable. Asking git settles it for every spelling of the old line, such as
# a CRLF ending or a leading slash, that the exact match below cannot see.
if git -C "$REPO" check-ignore -q .agents/delegate/worker.md 2> /dev/null; then
  warn gitignore.worker_ignored ".gitignore still ignores .agents/delegate/worker.md — re-run setup-delegate-agent"
else
  ok gitignore.worker_ignored "worker.md is not gitignored"
fi
# The committed hook calls the gate, so a gate that git ignores is absent in every clone and nothing
# there says so. A tracked file is never ignored.
if git -C "$REPO" check-ignore -q .agents/bin/consent-gate.sh 2> /dev/null; then
  bad gitignore.gate_ignored ".gitignore ignores .agents/bin/, so a clone gets the hook and no gate — re-run setup-delegate-agent, then commit the folder"
else
  ok gitignore.gate_ignored "the gate folder is not gitignored"
fi
# The plain directory line also excludes worker.md, which git cannot re-include once its directory
# is excluded. An older install wrote it; a re-run of setup rewrites it.
if grep -qxF ".agents/delegate/" "${REPO}/.gitignore" 2> /dev/null; then
  warn gitignore.delegate_legacy ".gitignore still has the plain .agents/delegate/ line, which excludes worker.md — re-run setup-delegate-agent"
fi

echo
echo "Summary: $P passed, $W warnings, $F failed"

if [ "$JSON" = 1 ]; then
  exec 1>&3
  python3 -I - "$FINDINGS" "$REPO" "$P" "$W" "$F" << 'PY'
import json, sys

path, root, npass, nwarn, nfail = sys.argv[1:6]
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
    "tool": "verify-delegate-agent",
    # Bumped only when the SHAPE changes. A consumer pins this, not the set of ids: ids are added
    # over time by design, and a grader that broke every time a new check appeared would be
    # abandoned within a release.
    "schema": 1,
    "repo": root,
    "summary": {"pass": int(npass), "warn": int(nwarn), "fail": int(nfail)},
    "findings": findings,
}, indent=2, sort_keys=True))
PY
fi
[ "$F" -gt 0 ] && exit 1
exit 0
