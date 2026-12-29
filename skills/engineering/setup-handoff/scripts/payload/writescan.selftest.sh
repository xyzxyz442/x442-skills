#!/usr/bin/env bash
# Every value that a command writes to the board, or sends off it, goes through the one credential
# scanner. One synthetic credential goes through each write path, and each path must refuse it.
# Not run on its own — handoff.selftest.sh sources it, so it uses that suite's frozen payload
# ($SRC), its helpers (mkboard, chk, chk_contains) and its pass/fail counters.
# Run: bash handoff.selftest.sh
[ -n "${SRC:-}" ] && declare -F mkboard > /dev/null || {
  echo "writescan.selftest.sh is sourced by handoff.selftest.sh — run that instead." >&2
  exit 2
}

printf '\nevery write path refuses a credential\n'
# Built at run time, so this file holds nothing that looks like a credential.
WSK="AKIA$(printf 'C%.0s' {1..16})"
WS="$(mkboard)"
WSB="$WS/.agents/handoff"
WST="$(mktemp -d)"
printf '{ "external": { "kind": "issues", "system": "github", "refPattern": "[A-Z0-9#]+", "repo": "acme/acme-api" } }\n' \
  > "$WSB/handoff.json"
ws() { # subcommand... -> the board's CLI, with a tracker that only this file uses
  (cd "$WS" && HANDOFF_TRACKER_ADAPTER="$SRC/fake-tracker.sh" FAKE_TRACKER_STATE="$WST/tracker.json" \
    ./.agents/handoff/handoff "$@") 2>&1
}
ws_state() { # every byte of the board, its leases included, and the issues of the tracker
  {
    find "$WSB" -type f -exec cksum {} + | sort
    # Not the call log beside them, which also grows when the CLI only asks if the repo is public.
    python3 -c 'import json, sys; [print(i) for i in json.load(open(sys.argv[1]))["issues"]]' "$WST/tracker.json" 2> /dev/null
  } | cksum
}
ws_refuses() { # label subcommand... -> refused, nothing written, the rule named and the value not
  local label="$1" before out rc
  shift
  before="$(ws_state)"
  out="$(ws "$@")"
  rc=$?
  chk "$label: refused" "yes" "$([ "$rc" -ne 0 ] && echo yes || echo no)"
  chk_contains "$label: the rule is named" "$out" "aws-access-key-id"
  chk "$label: the value is not printed" "0" "$(printf '%s\n' "$out" | grep -c -- "$WSK")"
  chk "$label: nothing is written" "$before" "$(ws_state)"
}

for WSF in --title --audience --severity --env --note --reviewer --home --ref --spec --plan; do
  ws_refuses "new $WSF" new ws-new --title Plain "$WSF" "$WSK"
done
# The same fields with a plain value, so a refusal above is about the credential.
ws new ws-work --title Work --audience acme-api --reviewer alice --home acme-api --ref ABC1 --note plain > /dev/null
chk "a plain value in the same fields is written" "alice acme-api ABC1" \
  "$(sed -n -e 's/^reviewer: //p' "$WSB/ws-work-handoff.md") $(sed -n 's/^home: //p' "$WSB/ws-work-handoff.md") $(sed -n 's/^external_ref: //p' "$WSB/ws-work-handoff.md")"

printf '# Doc\n\nkey %s\n' "$WSK" > "$WST/in.md"
ws_refuses "import" import "$WST/in.md" --id ws-in

# The lease file is committed and pushed on a shared board, so a claim note reaches git history.
ws_refuses "claim note" claim ws-work "using $WSK"
WSO="$(ws claim ws-work "plain note")"
chk_contains "a plain claim note is taken" "$WSO" "Claimed ws-work-handoff"
chk "and it is in the lease" "note=plain note" "$(grep '^note=' "$WSB/.locks/ws-work-handoff/owner")"
ws_refuses "checkpoint" checkpoint ws-work "state $WSK"
ws_refuses "release note" release ws-work --status open "note $WSK"
ws_refuses "release --verified-by" release ws-work --status done --verified-by "ran it with $WSK"
ws_refuses "release --blocked-on" release ws-work --status blocked --blocked-on "external: $WSK"
ws_refuses "release --ruled-out" release ws-work --status open --ruled-out "used $WSK"
ws_refuses "release --reviewer" release ws-work --for-review --reviewer "$WSK" "finished"
# A value that the handle check refuses too: its message prints what it was given.
ws_refuses "release --reviewer with a bad shape" release ws-work --for-review --reviewer "a:$WSK" "finished"
ws_refuses "new --reviewer with a bad shape" new ws-new --title Plain --reviewer "a:$WSK"
ws release ws-work --for-review --reviewer "$WSK" --force-secret "a fake key" "finished" > /dev/null
chk_contains "a forced reviewer is recorded with its reason" "$(cat "$WSB/ws-work-handoff.md")" \
  "release secret-scan OVERRIDDEN (aws-access-key-id) — a fake key"

printf '\nnothing leaves the board with a credential\n'
ws new ws-out --title Out > /dev/null
ws_refuses "export --to" export ws-out --to "$WSK"
ws new ws-kid --title Kid > /dev/null
ws new ws-bundle --orchestrator --title Bundle --children ws-kid > /dev/null
ws_sequence() { # text -> it becomes the first line of the Sequencing section of the bundle
  WS_TEXT="$1" awk '{ print } /^## Sequencing$/ { print ""; print ENVIRON["WS_TEXT"] }' "$WSB/ws-bundle-handoff.md" > "$WST/new"
  cat "$WST/new" > "$WSB/ws-bundle-handoff.md"
}
ws_sequence "ws-kid first, with $WSK"
ws_refuses "a bundle cover" export ws-bundle --to worker
ws_refuses "a bundle cover sent as an issue" export ws-bundle --to-issue
ws export ws-bundle --to worker --force-secret "a fake key" > /dev/null
chk_contains "a forced cover is written" "$(cat "$WSB/briefs/ws-bundle-handoff.cover.md" 2>&1)" "ws-kid first"
chk_contains "and its bundle records the reason" "$(cat "$WSB/ws-bundle-handoff.md")" \
  "outbound secret-scan OVERRIDDEN on export (aws-access-key-id) — a fake key"
chk "and its child records none, because its brief is clean" "0" "$(grep -c OVERRIDDEN "$WSB/ws-kid-handoff.md")"

printf '\na refusal offers the override only where there is one\n'
chk_contains "release has one" "$(ws release ws-out --status open "note $WSK")" "--force-secret"
chk "claim has none" "0" "$(ws claim ws-out "note $WSK" | grep -c -- '--force-secret')"
