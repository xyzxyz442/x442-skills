#!/usr/bin/env bash
# hook.sh — single dispatcher for the knowledge-graph hooks across AI tools.
#
#   Usage: hook.sh --tool <claude|gemini|copilot|antigravity> \
#                  --kind <pretool-shell|pretool-read|sessionstart|endturn>
#
# Reads the tool's hook JSON on stdin, runs the shared behavior core, and emits that
# tool's hook JSON on stdout. ALL per-tool protocol knowledge lives in core/extract.py
# (stdin field names) and core/emit.py (stdout JSON shape); ALL behavior lives in
# core/. The pre-tool kinds run on every tool call, so hook.py answers them in one
# process (ADR 0051). This wrapper is intentionally thin and stable so its command string never
# changes across versions — Claude Code de-dupes identical command strings, so a home
# install and a repo install collapse to a SINGLE fire instead of double-running.
#
# Every path silently no-ops when a graph or tool is absent, so it is safe on any repo.
set -uo pipefail

TOOL=""
KIND=""
while [ $# -gt 0 ]; do
  case "$1" in
    --tool)
      TOOL="${2:-}"
      shift 2
      ;;
    --kind)
      KIND="${2:-}"
      shift 2
      ;;
    *) shift ;;
  esac
done

DIR="$(cd "$(dirname "$0")" && pwd)"
CORE="$DIR/core"

case "$KIND" in
  pretool-shell | pretool-read)
    # Not exec: a missing python3 would exit 127, and Copilot denies the tool call on any non-zero
    # exit of a preToolUse command.
    python3 -I "$DIR/hook.py" --tool "$TOOL" --kind "$KIND" 2> /dev/null || true
    ;;
  sessionstart)
    cat > /dev/null 2>&1 || true # the payload is not used; drain it so the tool's write succeeds
    bash "$CORE/session-context.sh" \
      | python3 "$CORE/emit.py" --tool "$TOOL" --event session 2> /dev/null || true
    ;;
  endturn)
    cat > /dev/null 2>&1 || true
    # Heavy refresh — wired for the primary tool only (see setup-graph-hooks.sh --primary).
    bash "$CORE/graph-refresh.sh" 2> /dev/null || true
    ;;
  *)
    exit 0
    ;;
esac
exit 0
