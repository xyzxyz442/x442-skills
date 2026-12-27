#!/usr/bin/env bash
# The board path that hooks.sh prints in its messages.
# Not run on its own — handoff.selftest.sh sources it, so it uses that suite's frozen payload
# ($SRC), its helpers (chk, chk_contains) and its pass/fail counters.
# Run: bash handoff.selftest.sh
#
# WHY: a message such as "claim it first: <board>/handoff claim …" is an instruction. The path came
# from the configured `board` alone, so it named a missing file when the running board was somewhere
# else: cloned inside the repo with no handoff.local.json, or reached from a nested worktree.
[ -n "${SRC:-}" ] && declare -F chk > /dev/null || {
  echo "boardpath.selftest.sh is sourced by handoff.selftest.sh — run that instead." >&2
  exit 2
}

printf '\nhook messages name the board that is running\n'

bp_board() { # board-dir -> a flat cross-repo board that holds one open handoff
  mkdir -p "$1/scripts" "$1/.locks"
  cp "$SRC/dispatcher" "$1/handoff"
  cp "$SRC/handoff" "$1/scripts/handoff-cli"
  cp "$SRC/hooks.sh" "$SRC/config.sh" "$1/scripts/"
  chmod +x "$1/handoff" "$1/scripts/handoff-cli"
  printf '{"topology": "cross-repo"}\n' > "$1/handoff.json"
  printf -- '---\nid: bp-handoff\ntitle: Board path\ntype: coordination\nstatus: open\naudience: acme-api\nseverity: low\n---\n' \
    > "$1/bp-handoff.md"
}
bp_hook() { # board-dir repo-dir kind -> the hook's output, one line per banner row
  printf '{"session_id":"bp","tool_name":"Edit","tool_input":{"file_path":"%s"}}' "$1/bp-handoff.md" \
    | (cd "$2" && bash "$1/scripts/hooks.sh" --kind "$3" --tool claude --project-dir "$2" 2>&1) \
    | awk '{ gsub(/\\n/, "\n"); print }'
}
bp_claim() { # text -> the path of the claim command in it
  printf '%s\n' "$1" | sed -n 's|.*[ `]\([^ `]*/handoff\) claim .*|\1|p' | head -1
}
bp_check() { # label board-dir repo-dir expected-path
  local kind got
  for kind in sessionstart pretool-edit; do
    got="$(bp_claim "$(bp_hook "$2" "$3" "$kind")")"
    chk "$1, $kind: the path" "$4" "$got"
    chk "$1, $kind: that file exists" "yes" \
      "$([ -n "$got" ] && (cd "$3" && [ -x "$got" ]) && echo yes || echo no)"
  done
}

BPW="$(cd "$(mktemp -d "${TMPDIR:-/tmp}/boardpath.XXXXXX")" && pwd)"
BPR="$BPW/ws/acme-api"
mkdir -p "$BPR/.agents"
git init -q "$BPR"
printf '{"repo": "acme-api", "board": "../.agents/handoff"}\n' > "$BPR/.agents/handoff.json"

bp_board "$BPR/.agents/handoff"
bp_check "in-repo clone, no handoff.local.json" "$BPR/.agents/handoff" "$BPR" ".agents/handoff/handoff"
printf '{"board": ".agents/handoff"}\n' > "$BPR/.agents/handoff.local.json"
bp_check "in-repo clone, recorded" "$BPR/.agents/handoff" "$BPR" ".agents/handoff/handoff"
mv "$BPR/.agents/handoff.local.json" "$BPW/unused.json"

bp_board "$BPW/ws/.agents/handoff"
bp_check "the configured board" "$BPW/ws/.agents/handoff" "$BPR" "../.agents/handoff/handoff"

# A nested worktree carries the committed config, whose relative path is true only at the main checkout.
BPN="$BPR/.claude/worktrees/topic"
mkdir -p "$BPN/.agents"
cp "$BPR/.agents/handoff.json" "$BPN/.agents/"
bp_check "nested worktree" "$BPW/ws/.agents/handoff" "$BPN" "$BPW/ws/.agents/handoff/handoff"
chk_contains "the banner names a board outside the repo once" \
  "$(bp_hook "$BPW/ws/.agents/handoff" "$BPN" sessionstart)" "(from $BPW/ws/.agents/handoff/):"
