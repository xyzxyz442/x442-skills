#!/usr/bin/env bash
# verify-secret-guard.sh — read-only health check for an installed secret guard.
#
#   verify-secret-guard.sh [--json]
#
# READ-ONLY: never writes to the installed layer, never edits settings, never contacts anything.
# It exercises the guard with synthetic stdin (which only prints a decision) and scans fixtures
# it creates in a temp directory, so running it cannot change what it measures.
#
# It asserts the guard DECIDES CORRECTLY, not that files exist. Checking for a file proves an
# install happened; firing the hook with a tool's own stdin shape proves it works, and those are
# different claims. The harness owns the other half — asserting a planted value never appears in
# output — because that belongs on synthetic data in a sandbox. This runs in a live environment,
# so it never prints a fixture's value, even on failure.
#
# Exits non-zero if any [FAIL]. Warnings never fail: an absent repo layer, a payload one version
# behind, unmanaged duplicate deny rules — information rather than breakage.
#
# --json emits every finding as a machine-readable object instead of prose. Much of what this
# checks is ADVISORY by design and none of it changes the exit code, so a grader reading only the
# exit status is blind to exactly the checks most likely to rot. This is the channel that makes
# them gradeable. Every finding carries a STABLE ID naming the CHECK, with `level` carrying the
# outcome, so a grader asserts "payload.version.behind came back warn" rather than matching prose
# that any rewording breaks.

set -uo pipefail
JSON=0
for a in "$@"; do
  case "$a" in
    --json) JSON=1 ;;
    -h | --help)
      sed -n '2,24p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
      exit 0
      ;;
  esac
done

SKILL="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
HOME_DIR="${SECRET_GUARD_HOME:-$HOME/.claude}"
P=0
F=0
W=0
FINDINGS="$(mktemp)"
TMP="$(mktemp -d)"
SECTION=""
cleanup() {
  rm -f "$FINDINGS"
  # $TMP holds names built at runtime and a subdirectory, so it is left for the OS to reap rather
  # than deleted recursively (ADR 0028).
}
trap cleanup EXIT

section() {
  SECTION="$1"
  if [ "$JSON" -eq 0 ]; then
    echo
    echo "$1"
    printf '%s\n' "$(printf '%*s' "${#1}" '' | tr ' ' '-')"
  fi
}
emit() { printf '%s\t%s\t%s\t%s\n' "$1" "$2" "$SECTION" "$(printf '%s' "$3" | tr '\t\n' '  ')" >> "$FINDINGS"; }
ok() {
  emit pass "$1" "$2"
  P=$((P + 1))
  [ "$JSON" -eq 1 ] || printf '  [PASS] %s\n' "$2"
}
bad() {
  emit fail "$1" "$2"
  F=$((F + 1))
  [ "$JSON" -eq 1 ] || printf '  [FAIL] %s\n' "$2"
}
warn() {
  emit warn "$1" "$2"
  W=$((W + 1))
  [ "$JSON" -eq 1 ] || printf '  [warn] %s\n' "$2"
}

# --------------------------------------------------------------------------- 1. the payload

section "## 1. engine present"
for rel in scripts/secret_redact.py scripts/secret-file-guard.py bin/redact-view bin/secret-scan; do
  if [ -f "${HOME_DIR}/${rel}" ]; then
    ok "engine.${rel##*/}" "${rel} installed"
  else
    bad "engine.${rel##*/}" "${rel} missing — run setup-secret-guard.sh"
  fi
done
for rel in bin/redact-view bin/secret-scan scripts/secret-file-guard.py; do
  if [ -f "${HOME_DIR}/${rel}" ] && [ ! -x "${HOME_DIR}/${rel}" ]; then
    bad "engine.executable" "${rel} is not executable — the guard cannot run it"
  fi
done

INSTALLED="$(awk 'NR==1{print $2}' "${HOME_DIR}/scripts/.secret-guard.version" 2> /dev/null || true)"
SHIPPED="$(awk 'NR==1{print $2}' "${SKILL}/scripts/payload.version" 2> /dev/null || true)"
if [ -z "$SHIPPED" ]; then
  warn "payload.version.unreadable" "cannot read the version this skill ships"
elif [ -z "$INSTALLED" ]; then
  warn "payload.version.unknown" "payload version unknown (pre-versioning install) — re-run setup-secret-guard.sh"
elif [ "$INSTALLED" -lt "$SHIPPED" ] 2> /dev/null; then
  warn "payload.version.behind" "payload v${INSTALLED} installed, skill ships v${SHIPPED} — re-run setup-secret-guard.sh"
elif [ "$INSTALLED" -gt "$SHIPPED" ] 2> /dev/null; then
  warn "payload.version.ahead" "payload v${INSTALLED} installed is newer than the skill's v${SHIPPED} — this skill copy is stale"
else
  ok "payload.version" "payload v${INSTALLED} matches the version the skill ships"
fi

# Content drift is a different question from version drift: the stamp can match while a file
# has been edited underneath it.
DRIFT=0
for pair in "scripts/secret_redact.py:secret_redact.py" "scripts/secret-file-guard.py:secret-file-guard.py" "bin/redact-view:redact-view" "bin/secret-scan:secret-scan"; do
  inst="${HOME_DIR}/${pair%%:*}"
  src="${SKILL}/scripts/payload/${pair##*:}"
  if [ -f "$inst" ] && [ -f "$src" ] && ! cmp -s "$inst" "$src"; then
    DRIFT=$((DRIFT + 1))
  fi
done
if [ "$DRIFT" -gt 0 ]; then
  warn "payload.content.drift" "${DRIFT} installed file(s) differ from the shipped payload — re-run with --adopt to take the skill's copy"
else
  ok "payload.content" "installed files match the shipped payload byte for byte"
fi

# The tools are deliberately NOT on PATH: a generic name like `secret-scan` can resolve to some
# other program first, and for a redactor that failure is silent and prints raw values. So the
# AGENTS.md block documents a full home-layer path. Check the command the block actually shows,
# not a path this script builds for itself -- every other check here calls the tools by full
# path, which is how a documented bare `redact-view` that failed with `command not found` once
# passed this whole script.
DOC_INVOKE="$(awk '/^```bash/{f=1; next} /^```/{f=0} f && /redact-view/{print $1; exit}' "${SKILL}/assets/agents-secret-guard.md" 2> /dev/null)"
case "$DOC_INVOKE" in
  "~/.claude/"*) DOC_RESOLVED="${HOME_DIR}/${DOC_INVOKE#\~/.claude/}" ;;
  *) DOC_RESOLVED="" ;;
esac
if [ -z "$DOC_INVOKE" ]; then
  bad "docs.invocation" "the AGENTS.md block shows no redact-view command to check"
elif [ -z "$DOC_RESOLVED" ]; then
  bad "docs.invocation" "the AGENTS.md block invokes '${DOC_INVOKE}', which depends on PATH — document the home-layer path"
elif [ -x "$DOC_RESOLVED" ]; then
  ok "docs.invocation" "the documented invocation '${DOC_INVOKE}' resolves to the installed viewer"
else
  bad "docs.invocation" "the documented invocation '${DOC_INVOKE}' does not resolve to an executable"
fi

if grep -rqnI --exclude-dir=__pycache__ '/Users/\|/home/[a-z]' "${SKILL}/scripts/payload" 2> /dev/null; then
  bad "payload.depersonalised" "the shipped payload contains an absolute user path — it is bound to one machine"
else
  ok "payload.depersonalised" "no absolute user paths in the shipped payload"
fi

# ------------------------------------------------------------------------ 2. the engine works

section "## 2. engine decides correctly"
SCAN="${HOME_DIR}/bin/secret-scan"
VIEW="${HOME_DIR}/bin/redact-view"
printf 'SERVICE=billing\nDB_PASSWORD=not-a-real-password-000\n' > "${TMP}/sample-config"
printf '{ "name": "acme", "port": 8080 }\n' > "${TMP}/clean.json"
# The Helm shapes a line-local reader printed raw: a value on the lines AFTER its key, and a
# credential-shaped word in a SIBLING key. Each needs structure to see.
printf 'image:\n  tag: 1.2.3\nenv:\n  - name: DB_PASSWORD\n    value: not-a-real-password-001\nextra:\n  dbPassword: |\n    not-a-real-password-002\n' > "${TMP}/values.yaml"
# A Kubernetes Secret: arbitrary key names, base64 values -- secret by kind, not by look.
printf 'apiVersion: v1\nkind: Secret\ndata:\n  DB_URL: bm90LWEtcmVhbC0wMDM=\n' > "${TMP}/manifest.yaml"
if [ -x "$SCAN" ] && [ -x "$VIEW" ]; then

  if "$SCAN" --quiet "${TMP}/sample-config" > /dev/null 2>&1; then
    ok "engine.detects" "a credential-bearing config is detected"
  else
    bad "engine.detects" "a credential-bearing config was reported clean"
  fi
  if "$SCAN" --quiet "${TMP}/clean.json" > /dev/null 2>&1; then
    bad "engine.no_false_positive" "an ordinary config was reported as holding a credential"
  else
    ok "engine.no_false_positive" "an ordinary config passes clean"
  fi
  # The value must never survive into the output of a tool. `leaks` takes the output as text: under
  # pipefail a tool that prints the value and exits non-zero would read as no match in a pipeline.
  leaks() { grep -q "$2" <<< "$1"; } # output pattern
  if leaks "$("$VIEW" "${TMP}/sample-config" 2> /dev/null || true)" 'not-a-real-password-000'; then
    bad "engine.masks" "the viewer printed a value it should have redacted"
  else
    ok "engine.masks" "the viewer redacts the value"
  fi
  if "$VIEW" "${TMP}/clean.json" 2> /dev/null | cmp -s - "${TMP}/clean.json"; then
    ok "engine.passthrough" "a clean file passes through byte-identical"
  else
    bad "engine.passthrough" "the viewer rewrote a file with nothing to redact"
  fi
  # Findings name the rule, never the value.
  if leaks "$("$SCAN" "${TMP}/sample-config" 2> /dev/null || true)" 'not-a-real-password-000'; then
    bad "engine.findings_quiet" "a finding echoed the value it matched"
  else
    ok "engine.findings_quiet" "findings name the rule, not the value"
  fi
  # The scanner and the viewer must agree. They once did not: the scanner flagged a Helm
  # block scalar that the viewer then printed verbatim, because nothing in it was redacted.
  if ! "$SCAN" --quiet "${TMP}/values.yaml" > /dev/null 2>&1; then
    bad "engine.masks_helm" "a Helm values file holding credentials was reported clean"
  elif leaks "$("$VIEW" "${TMP}/values.yaml" 2> /dev/null || true)" 'not-a-real-password-00[12]'; then
    bad "engine.masks_helm" "the viewer printed a Helm env value or block scalar it should have redacted"
  else
    ok "engine.masks_helm" "Helm env name/value pairs and block scalars are detected and redacted"
  fi
  if leaks "$("$VIEW" "${TMP}/manifest.yaml" 2> /dev/null || true)" 'bm90LWEtcmVhbC0wMDM='; then
    bad "engine.masks_k8s_secret" "the viewer printed a Kubernetes Secret's data value"
  else
    ok "engine.masks_k8s_secret" "a Kubernetes Secret's data values are redacted"
  fi
  # Cluster-API output arrives on stdin with no name to choose a grammar by. `helm get values`
  # carries no manifest signature, so without the --yaml hint the guard now passes it was read
  # as dotenv and its nested values printed raw.
  # Capture first: under pipefail a viewer that exits non-zero fails the pipeline even when grep
  # matched, and this negative check would pass without having tested anything.
  OUT="$(printf 'USER-SUPPLIED VALUES:\napp:\n  auth0:\n    clientSecret: not-a-real-secret-004\n' \
    | "$VIEW" --yaml - 2> /dev/null || true)"
  if [ -z "$OUT" ] || printf '%s' "$OUT" | grep -q 'not-a-real-secret-004'; then
    bad "engine.masks_stdin_yaml" "the viewer printed a nested value from YAML on stdin"
  else
    ok "engine.masks_stdin_yaml" "YAML on stdin is redacted when the producer is named as YAML"
  fi
  # `kubectl get secrets -o yaml` returns a List: `kind: Secret` is indented inside each item.
  OUT="$(printf 'apiVersion: v1\nitems:\n- apiVersion: v1\n  data:\n    DB_URL: bm90LWEtcmVhbC0wMDU=\n  kind: Secret\nkind: List\n' \
    | "$VIEW" --yaml - 2> /dev/null || true)"
  if [ -z "$OUT" ] || printf '%s' "$OUT" | grep -q 'bm90LWEtcmVhbC0wMDU='; then
    bad "engine.masks_k8s_secret_list" "the viewer printed a data value from a Secret inside a List"
  else
    ok "engine.masks_k8s_secret_list" "a Secret's data values are redacted inside a List"
  fi
else
  bad "engine.runnable" "secret-scan or redact-view is missing or not executable"
fi

# ------------------------------------------------------------------------- 3. the hook fires

section "## 3. read-path guard fires"
GUARD="${HOME_DIR}/scripts/secret-file-guard.py"
if [ -f "$GUARD" ]; then
  probe() { # probe <json-payload> -> allow|ask|deny
    printf '%s' "$1" | python3 "$GUARD" 2> /dev/null | python3 -I -c '
import json, sys
raw = sys.stdin.read().strip()
if not raw:
    print("allow"); raise SystemExit
try:
    d = json.loads(raw)
except Exception:
    print("badjson"); raise SystemExit
o = d.get("hookSpecificOutput", {})
print(o.get("permissionDecision", "allow"))' 2> /dev/null || echo allow
  }
  rewritten() { # true when the guard substituted a redact-view command
    printf '%s' "$1" | python3 "$GUARD" 2> /dev/null | grep -q 'redact-view'
  }

  # Assembled indirectly so this script never carries a literal credential path on a line
  # that another tool might scan.
  DOTENV=".$(printf 'env')"
  payload_for() { # payload_for <command-string> -> a PreToolUse envelope
    # Built with a real JSON encoder, not printf. A probe command containing a quote used to
    # produce malformed JSON, the guard bailed out of parsing it and returned allow, and the
    # probe passed without exercising anything -- a test that cannot fail is worse than none.
    python3 -I -c 'import json, sys
print(json.dumps({"tool_name": "Bash", "tool_input": {"command": sys.argv[1]}}))' "$1"
  }

  PL="$(payload_for "cat ${DOTENV}")"
  if rewritten "$PL"; then
    ok "guard.rewrites_read" "a plain credential read is routed through the viewer"
  else
    bad "guard.rewrites_read" "a plain credential read was NOT routed through the viewer"
  fi

  # The rewrite is only as good as the command it produces. Asserting that the output
  # mentions redact-view proves the guard INTENDED something; running what it emitted proves
  # the intention was right. A resolver that picks a path which does not exist would turn a
  # plain read into a broken command -- worse than allowing or denying it.
  printf 'SERVICE=billing\nDB_PASSWORD=not-a-real-password-000\n' > "${TMP}/probe${DOTENV}"
  PL="$(payload_for "cat ${TMP}/probe${DOTENV}")"
  REWRITE="$(printf '%s' "$PL" | python3 "$GUARD" 2> /dev/null | python3 -I -c '
import json, sys
raw = sys.stdin.read().strip()
if not raw:
    print(""); raise SystemExit
try:
    d = json.loads(raw)
except Exception:
    print(""); raise SystemExit
u = d.get("hookSpecificOutput", {}).get("updatedInput") or d.get("updatedInput") or {}
print(u.get("command", ""))' 2> /dev/null || true)"
  if [ -n "$REWRITE" ]; then
    RESULT="$(eval "$REWRITE" 2> /dev/null || true)"
    if printf '%s' "$RESULT" | grep -q 'not-a-real-password-000'; then
      bad "guard.rewrite_runs" "the command the guard substituted printed the value it was meant to redact"
    elif printf '%s' "$RESULT" | grep -q 'redacted'; then
      ok "guard.rewrite_runs" "the substituted command actually runs and redacts"
    else
      bad "guard.rewrite_runs" "the substituted command did not produce a redacted view — the viewer it names may not resolve"
    fi
  else
    bad "guard.rewrite_runs" "the guard produced no rewritten command for a plain credential read"
  fi

  # A path behind a shell variable cannot be opened here, so the guard routes it by extension
  # alone. A backup copy keeps its credentials but buries the extension under suffixes, and
  # that path once let `app.yaml.pre-rotation.20260913` print raw.
  if rewritten "$(payload_for 'cat "$DIR/app.yaml.pre-rotation.20260913"')"; then
    ok "guard.rewrites_backup_unresolved" "an unresolvable read of a backup-suffixed config is routed through the viewer"
  else
    bad "guard.rewrites_backup_unresolved" "an unresolvable read of a backup-suffixed config was NOT routed through the viewer"
  fi

  if rewritten "$(payload_for "cat ${DOTENV}rc")"; then
    ok "guard.rewrites_envrc" "a read of a direnv file is routed through the viewer"
  else
    bad "guard.rewrites_envrc" "a read of a direnv file was NOT routed through the viewer"
  fi

  # The Read tool returns a file raw and no hook can filter that output, so a file whose
  # CONTENT holds a credential -- invisible to a filename deny rule -- must prompt. A clean
  # one must not, or every config read becomes a prompt people learn to dismiss.
  read_payload_for() { # read_payload_for <path> -> a Read-tool PreToolUse envelope
    python3 -I -c 'import json, sys
print(json.dumps({"tool_name": "Read", "tool_input": {"file_path": sys.argv[1]}}))' "$1"
  }
  D="$(probe "$(read_payload_for "${TMP}/values.yaml")")"
  if [ "$D" = "ask" ]; then
    ok "guard.read_tool_asks" "the Read tool prompts before opening a credential-bearing Helm values file"
  else
    bad "guard.read_tool_asks" "the Read tool opened a credential-bearing Helm values file without asking (decided ${D})"
  fi
  D="$(probe "$(read_payload_for "${TMP}/clean.json")")"
  if [ "$D" = "allow" ]; then
    ok "guard.read_tool_clean_allowed" "the Read tool opens a clean config without a prompt"
  else
    bad "guard.read_tool_clean_allowed" "the Read tool prompted on a clean config (decided ${D})"
  fi

  PL="$(payload_for "base64 ${DOTENV}")"
  D="$(probe "$PL")"
  if [ "$D" = "deny" ]; then
    ok "guard.denies_extraction" "an extraction verb on a credential file is denied"
  else
    bad "guard.denies_extraction" "an extraction verb on a credential file was not denied (decided ${D})"
  fi

  PL="$(payload_for "ls -la")"
  D="$(probe "$PL")"
  if [ "$D" = "allow" ]; then
    ok "guard.passthrough" "an unrelated command passes through"
  else
    bad "guard.passthrough" "the guard blocked an unrelated command — it is wedging the session"
  fi

  # A filter aimed at the credential file is the reason this rule exists, and it stays denied.
  PL="$(payload_for "grep TOKEN ${DOTENV}")"
  D="$(probe "$PL")"
  if [ "$D" = "deny" ]; then
    ok "guard.filter_denied" "a filter aimed at a credential file is denied"
  else
    bad "guard.filter_denied" "a filter aimed at a credential file was not denied (decided ${D})"
  fi

  # ...but only when it is aimed at the file. A filter downstream of some other command is
  # reading that command's output, not the file, and refusing it taught people to rewrite
  # honest commands until the guard stopped objecting.
  PL="$(payload_for "somecmd --note \"fixed the staging${DOTENV} case\" | grep -v Wrote")"
  D="$(probe "$PL")"
  if [ "$D" = "allow" ]; then
    ok "guard.no_false_deny_downstream" "a filter downstream of an unrelated command is allowed"
  else
    bad "guard.no_false_deny_downstream" "credential-shaped text in an argument was refused (decided ${D}) — the filter never touched the file"
  fi

  # The worse half of the same confusion: rewriting a read that is quoted DATA changes what
  # the caller's command does, rather than merely refusing it.
  PL="$(payload_for "printf '%s' '{\"command\":\"cat ${DOTENV}\"}' | parse.py")"
  RW="$(printf '%s' "$PL" | python3 "$GUARD" 2> /dev/null | grep -c 'updatedInput' || true)"
  if [ "$RW" = "0" ]; then
    ok "guard.no_rewrite_of_quoted_data" "a read quoted inside an argument is left alone"
  else
    bad "guard.no_rewrite_of_quoted_data" "the guard rewrote a read that was quoted data — it altered the caller's argument"
  fi

  PL="$(payload_for "kubectl --kubeconfig=/tmp/kc get pods")"
  D="$(probe "$PL")"
  if [ "$D" = "allow" ]; then
    ok "guard.consumer_allowed" "a process that merely consumes a credential is allowed"
  else
    bad "guard.consumer_allowed" "a process consuming a credential was blocked — it never needed the value"
  fi

  # --- reads from a cluster API -----------------------------------------------------------
  # These name no file, so a guard routed by path never saw them: `argocd app get APP -o json`
  # printed an Application's inline Helm values raw. Asserting the rewrite is not enough; run
  # what the guard substituted against a stub producer that prints a synthetic value, and check
  # the value is gone while the filter downstream still parses the output.
  mkdir -p "${TMP}/stubbin"
  cat > "${TMP}/stubbin/argocd" << 'STUB'
#!/bin/sh
printf '%s\n' '{"spec":{"source":{"targetRevision":"main","helm":{"values":"app:\n  clientSecret: not-a-real-secret-006\n"}}}}'
STUB
  chmod +x "${TMP}/stubbin/argocd"
  PL="$(payload_for "argocd app get acme-api -o json | jq -c .spec.source")"
  REWRITE="$(printf '%s' "$PL" | python3 "$GUARD" 2> /dev/null | python3 -I -c '
import json, sys
raw = sys.stdin.read().strip()
d = json.loads(raw) if raw else {}
print((d.get("hookSpecificOutput", {}).get("updatedInput") or {}).get("command", ""))' 2> /dev/null || true)"
  if [ -z "$REWRITE" ]; then
    bad "guard.cluster_api_routed" "a cluster-API read (argocd app get -o json) was not routed through the viewer"
  elif ! command -v jq > /dev/null 2>&1; then
    warn "guard.cluster_api_routed" "a cluster-API read is routed, but jq is absent so the substituted command was not run"
  else
    RESULT="$(PATH="${TMP}/stubbin:${PATH}" bash -c "$REWRITE" 2> /dev/null || true)"
    if printf '%s' "$RESULT" | grep -q 'not-a-real-secret-006'; then
      bad "guard.cluster_api_routed" "the substituted cluster-API command printed the value it was meant to redact"
    elif printf '%s' "$RESULT" | grep -q '"targetRevision":"main"'; then
      ok "guard.cluster_api_routed" "a cluster-API read is routed through the viewer and stays usable by jq"
    else
      bad "guard.cluster_api_routed" "the substituted cluster-API command broke the filter downstream"
    fi
  fi

  D="$(probe "$(payload_for "kubectl get secret acme -o jsonpath='{.data.password}'")")"
  if [ "$D" = "deny" ]; then
    ok "guard.cluster_api_scalar_denied" "a template output on a Secret (one raw value) is denied"
  else
    bad "guard.cluster_api_scalar_denied" "a template output on a Secret was not denied (decided ${D})"
  fi
  # Matching reads the command as the shell does. A quoted format and a line continuation once
  # let a Secret print with no decision at all.
  if rewritten "$(payload_for "kubectl get secret acme \\
  -o 'yaml'")"; then
    ok "guard.cluster_api_shell_spelling" "a continued, quoted cluster-API read is still routed"
  else
    bad "guard.cluster_api_shell_spelling" "a cluster-API read split by a continuation or a quoted format ran unrouted"
  fi
  # An ask after routing must carry the routed command, or approving runs the producer raw.
  # Read updatedInput itself: an ask's reason also names redact-view, so a grep of the whole
  # hook output passes whether or not the routing survived.
  if printf '%s' "$(payload_for "helm template acme ./chart -f values-uat.yaml | yq .kind")" \
    | python3 "$GUARD" 2> /dev/null | python3 -I -c '
import json, sys
raw = sys.stdin.read().strip()
u = (json.loads(raw).get("hookSpecificOutput", {}).get("updatedInput") or {}) if raw else {}
sys.exit(0 if "redact-view" in u.get("command", "") else 1)' 2> /dev/null; then
    ok "guard.cluster_api_routing_kept" "a values-file mention elsewhere in the pipeline keeps the routing"
  else
    bad "guard.cluster_api_routing_kept" "a later rule discarded the cluster-API routing"
  fi
  # A runner on the allowlist runs its quoted argument (ADR 0026), so a producer or a credential
  # read inside it asks. Both halves, because they are matched by different code paths.
  D1="$(probe "$(payload_for "su -c 'kubectl get secret acme -o yaml'")")"
  D2="$(probe "$(payload_for "bash -c 'cat ${DOTENV}'")")"
  if [ "$D1" = "ask" ] && [ "$D2" = "ask" ]; then
    ok "guard.quoted_script_asks" "a producer or credential read inside a runner's quoted script asks"
  else
    bad "guard.quoted_script_asks" "a quoted script ran unguarded (producer ${D1}, read ${D2})"
  fi
  # A template output on `kubectl config view --raw` prints one bare token; plain config view
  # is redacted by kubectl itself and must stay untouched.
  D1="$(probe "$(payload_for "kubectl config view --raw -o jsonpath='{.users[0].user.token}'")")"
  PL="$(payload_for "kubectl config view -o jsonpath='{.current-context}'")"
  D2="$(probe "$PL")"
  if [ "$D1" = "deny" ] && [ "$D2" = "allow" ] && ! rewritten "$PL"; then
    ok "guard.config_view_template_denied" "a template output on config view --raw is denied; plain config view is untouched"
  else
    bad "guard.config_view_template_denied" "config view template parity is off (raw template ${D1}, plain view ${D2})"
  fi
  # A read through a variable cannot be resolved here, so it goes through the viewer; a variable
  # in a flag value (`head -n $N`) is not a path and must be left alone.
  PL2="$(payload_for 'ps aux | head -n $N')"
  if rewritten "$(payload_for 'cat "$CFG"')" && ! rewritten "$PL2" && [ "$(probe "$PL2")" = "allow" ]; then
    ok "guard.unresolved_read_routed" "a read through a variable is routed; a flag value is left alone"
  else
    bad "guard.unresolved_read_routed" "an unresolvable read ran unrouted, or a flag value was treated as a path"
  fi
  # kubectl ignores --template under a document format and prints the whole kubeconfig, so the
  # format decides, not the flag; and `-Ao yaml` is `-A -o yaml`. kyaml is a document like yaml.
  if rewritten "$(payload_for "kubectl config view -o yaml --template='{{.current-context}}'")" \
    && rewritten "$(payload_for "kubectl get secrets -Ao yaml")" \
    && rewritten "$(payload_for "kubectl get secret acme -o kyaml")"; then
    ok "guard.kube_output_precedence" "a document format beats --template, -Ao yaml is read as -o yaml, and -o kyaml is routed"
  else
    bad "guard.kube_output_precedence" "a full kubeconfig, an -Ao read or a kyaml Secret ran unrouted"
  fi
  if rewritten "$(payload_for "kubecolor get secret acme -o yaml")"; then
    ok "guard.kubecolor_routed" "kubecolor, kubectl's colouring wrapper, is routed like kubectl"
  else
    bad "guard.kubecolor_routed" "a kubecolor read of a Secret ran unrouted"
  fi
  PL="$(payload_for "kubectl get pods -n acme")"
  D="$(probe "$PL")"
  if [ "$D" = "allow" ] && ! rewritten "$PL"; then
    ok "guard.cluster_api_table_untouched" "a table-format kubectl get passes through untouched"
  else
    bad "guard.cluster_api_table_untouched" "a table-format kubectl get was interfered with (decided ${D})"
  fi

  # --- reads inside an embedded shell ---------------------------------------------------
  # A launcher like `docker run`, `docker exec`, `ssh` or `kubectl exec` moves the rest of the
  # line into another filesystem namespace, where the host's redact-view does not exist. The
  # guard used to rewrite there anyway, producing `sh: 2: .../redact-view: not found` -- a guard
  # that breaks the command instead of guarding it. Worse, a shell quote is not line-local, so
  # `sh -c '` on line 1 left line 2 looking like a bare host command.
  #
  # The two halves below only work TOGETHER, and each is the other's safety rail. Passing guest
  # reads through fixes the breakage but would silently print a credential; asking on the
  # credential-named ones closes that, but asking on ALL of them would train the habit of
  # dismissing the prompt. Assert both or neither is meaningful.
  embedded_ask() { # embedded_ask <id> <command> <prose>
    D="$(probe "$(payload_for "$2")")"
    if [ "$D" = "ask" ]; then
      ok "guard.embedded.$1" "$3 prompts"
    else
      bad "guard.embedded.$1" "$3 decided ${D} — a credential read in a guest must ask, never pass silently"
    fi
  }
  embedded_untouched() { # embedded_untouched <id> <command> <prose>
    PL="$(payload_for "$2")"
    D="$(probe "$PL")"
    if [ "$D" = "allow" ] && ! rewritten "$PL"; then
      ok "guard.embedded.$1" "$3 is left untouched"
    else
      bad "guard.embedded.$1" "$3 was interfered with (decided ${D}) — a rewrite here names a host path the guest cannot resolve"
    fi
  }

  # A multi-line `-c` script: the case that regressed. The quote opens on line 1 and the read
  # sits on line 2, so this only passes if quote state survives the line break.
  embedded_untouched multiline_config \
    "docker run --rm --entrypoint sh img -c '
echo hi
cat /app/pyvenv.cfg'" \
    "a config read inside a multi-line -c script"
  embedded_ask multiline_credential \
    "docker run --rm --entrypoint sh img -c '
echo hi
cat /app/${DOTENV}'" \
    "a credential read inside a multi-line -c script"

  embedded_ask docker_exec "docker exec c1 cat /app/${DOTENV}" \
    "a credential read behind docker exec"
  embedded_untouched docker_exec_config "docker exec c1 cat /app/pyvenv.cfg" \
    "a config read behind docker exec"
  embedded_ask ssh "ssh prod cat /etc/app/${DOTENV}" \
    "a credential read behind ssh"
  embedded_ask kubectl_exec "kubectl exec pod -- cat /var/run/${DOTENV}" \
    "a credential read behind kubectl exec"

  # `ssh` is matched only as a bare word. Were it a substring match, ssh-keygen and every
  # ~/.ssh/... path would read as remote execution and stop being guarded at all -- the widened
  # pass-through is the security cost of every launcher added to that pattern.
  embedded_untouched ssh_prefix_not_remote "ssh-keygen -f /home/u/.ssh/id_rsa -y" \
    "an ssh-prefixed command that is not remote execution"

  # `compose` puts a subcommand between the binary and `exec`, so it does not match the
  # plain `docker\s+exec` branch and was still being rewritten to a host path. It is the
  # most common of these launchers in day-to-day work, so it gets both halves pinned.
  embedded_ask compose_exec "docker compose exec svc cat /app/${DOTENV}" \
    "a credential read behind docker compose exec"
  embedded_untouched compose_exec_config "docker compose exec svc cat /app/pyvenv.cfg" \
    "a config read behind docker compose exec"
  embedded_ask vm_shell "lxc exec c1 -- cat /app/${DOTENV}" \
    "a credential read behind a container/VM shell"

  # The cloud wrappers end in a bare `ssh` word, so the bare-ssh branch already covers them.
  # Pinned so nobody adds a redundant alternation for them, and so a future tightening of
  # that branch cannot silently drop them.
  embedded_ask cloud_ssh_wrapper "gcloud compute ssh vm --command \"cat /app/${DOTENV}\"" \
    "a credential read behind a cloud ssh wrapper"

  # The host side of the same boundary must keep being rewritten. If widening the launcher
  # pattern ever swallowed an ordinary local read, these are what catch it.
  if rewritten "$(payload_for "head -5 /srv/app/${DOTENV}")"; then
    ok "guard.host_read_still_rewritten" "a host read with a flag is still routed through the viewer"
  else
    bad "guard.host_read_still_rewritten" "a host read with a flag stopped being routed through the viewer"
  fi
  if rewritten "$(payload_for "cat /home/u/.ssh/config")"; then
    ok "guard.host_ssh_config_rewritten" "a host read of an ssh config is still routed through the viewer"
  else
    bad "guard.host_ssh_config_rewritten" "a host read of an ssh config stopped being routed through the viewer"
  fi
else
  bad "guard.present" "secret-file-guard.py missing — the read path is unguarded"
fi

# ------------------------------------------------------------------------------ 4. wiring

section "## 4. wiring"
SETTINGS="${HOME_DIR}/settings.json"
if [ -f "$SETTINGS" ]; then
  if python3 -I -c "import json,sys; json.load(open('$SETTINGS'))" 2> /dev/null; then
    ok "wiring.json_valid" "settings.json is valid JSON"
    HOOKED="$(python3 -I -c "
import json
d = json.load(open('$SETTINGS'))
print(sum(1 for g in d.get('hooks', {}).get('PreToolUse', [])
          for h in g.get('hooks', [])
          if 'secret-file-guard' in str(h.get('command', ''))))" 2> /dev/null || echo 0)"
    if [ "$HOOKED" = "1" ]; then
      ok "wiring.hook" "the guard is wired as a PreToolUse hook exactly once"
    elif [ "$HOOKED" = "0" ]; then
      bad "wiring.hook" "the guard is not wired into settings.json — nothing intercepts a read"
    else
      warn "wiring.hook.duplicated" "the guard is wired ${HOOKED} times — it will run more than once per call"
    fi
    if [ "$HOOKED" != "0" ]; then
      MATCHES_READ="$(python3 -I -c "
import json
d = json.load(open('$SETTINGS'))
ms = [g.get('matcher', '') for g in d.get('hooks', {}).get('PreToolUse', [])
      for h in g.get('hooks', []) if 'secret-file-guard' in str(h.get('command', ''))]
print('yes' if ms and all('Read' in m.split('|') for m in ms) else 'no')" 2> /dev/null || echo no)"
      if [ "$MATCHES_READ" = "yes" ]; then
        ok "wiring.hook_matcher" "the guard's matcher covers Read, so content-bearing config prompts"
      else
        warn "wiring.hook_matcher.stale" "the guard's matcher does not cover Read — a Helm values file opens raw; re-run setup-secret-guard.sh"
      fi
    fi
    DENY="$(python3 -I -c "
import json
d = json.load(open('$SETTINGS'))
print(len(d.get('permissions', {}).get('deny', [])))" 2> /dev/null || echo 0)"
    if [ "$DENY" -gt 0 ]; then
      ok "wiring.deny" "${DENY} deny rules present for the tools a hook cannot filter"
    else
      bad "wiring.deny" "no deny rules — Read and Edit are unguarded"
    fi
    ALLOWED="$(python3 -I -c "
import json, os
d = json.load(open('$SETTINGS'))
rule = 'Bash(%s/bin/redact-view:*)' % os.path.abspath('${HOME_DIR}')
print('yes' if rule in d.get('permissions', {}).get('allow', []) else 'no')" 2> /dev/null || echo no)"
    if [ "$ALLOWED" = "yes" ]; then
      ok "wiring.allow" "the viewer is allowed by full path, so a direct viewer call does not prompt"
    else
      warn "wiring.allow" "no allow rule for ${HOME_DIR}/bin/redact-view — every direct viewer call prompts; the hook still guards. Re-run setup-secret-guard.sh"
    fi
    DUPES="$(python3 -I -c "
import json
d = json.load(open('$SETTINGS'))
r = d.get('permissions', {}).get('deny', [])
print(len(r) - len(set(r)))" 2> /dev/null || echo 0)"
    if [ "$DUPES" -gt 0 ]; then
      warn "wiring.deny.duplicates" "${DUPES} EXACT duplicate deny rule(s) — harmless. Note a '//' twin of a '**/' rule is NOT a duplicate: one anchors at the working directory, the other at the filesystem root, and both are needed."
    fi
  else
    bad "wiring.json_valid" "settings.json is not valid JSON — the hook cannot load"
  fi
else
  bad "wiring.settings" "no settings.json at ${HOME_DIR} — run setup-secret-guard.sh"
fi

# ------------------------------------------------------------------------- 5. selftestable

section "## 5. helpers self-test"
for h in splice-agents-block merge-settings; do
  if [ -f "${SKILL}/scripts/${h}.py" ]; then
    if python3 "${SKILL}/scripts/${h}.py" --selftest > /dev/null 2>&1; then
      ok "selftest.${h}" "${h}.py selftest passes"
    else
      bad "selftest.${h}" "${h}.py selftest FAILS — its own assertions do not hold"
    fi
  else
    bad "selftest.${h}" "${h}.py missing"
  fi
done

# The read-rewrite regression suite. Slower than the helper selftests above (it spawns the guard
# once per case) and it tests the payload this skill SHIPS, not the copy installed at HOME_DIR --
# so it is not a health check of this machine. It runs here anyway because this verifier is the
# only gate that would ever run it: CI checks the standalone rule and the fixture boards, nothing
# else, and the harness grader wraps this script. A regression test nothing runs is a regression
# test that rots, and the defect it covers is one the guard fails SILENTLY.
if [ -f "${SKILL}/scripts/test-secret-file-guard.py" ]; then
  if python3 "${SKILL}/scripts/test-secret-file-guard.py" > /dev/null 2>&1; then
    ok "selftest.read-rewrite" "read-rewrite regression suite passes"
  else
    bad "selftest.read-rewrite" \
      "read-rewrite regression suite FAILS — a credential read is not being rewritten"
  fi
else
  bad "selftest.read-rewrite" "test-secret-file-guard.py missing"
fi

# ---------------------------------------------------------------------------------- output

if [ "$JSON" -eq 1 ]; then
  python3 -I - "$FINDINGS" << 'PY'
import json, sys
out = []
with open(sys.argv[1], encoding="utf-8") as fh:
    for line in fh:
        parts = line.rstrip("\n").split("\t")
        if len(parts) == 4:
            out.append({"level": parts[0], "id": parts[1], "section": parts[2], "message": parts[3]})
print(json.dumps({"findings": out,
                  "passed": sum(1 for f in out if f["level"] == "pass"),
                  "warnings": sum(1 for f in out if f["level"] == "warn"),
                  "failed": sum(1 for f in out if f["level"] == "fail")}, indent=2))
PY
else
  echo
  echo "Summary: ${P} passed, ${W} warnings, ${F} failed"
fi

[ "$F" -eq 0 ] || exit 1
exit 0
