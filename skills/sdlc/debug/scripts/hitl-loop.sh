#!/usr/bin/env bash
# A person-in-the-loop reproduction loop for x442-debug, Phase 1, way 10.
# Copy this file next to the work, edit the steps between the markers, and run it.
# The agent runs the script. The person follows the prompts in their terminal.
#
#   step "INSTRUCTION"         shows an instruction and waits for Enter
#   capture VAR "QUESTION"     shows a question and reads the answer into VAR
#
# At the end the script prints each captured value as KEY=VALUE, for the agent to read.
# `capture` echoes the answer back to the terminal, where the agent reads it. Capture
# observations only. Leave a sign-in or any secret to the person, as a `step`.
#
# Adapted from scripts/hitl-loop.template.sh of the diagnosing-bugs skill in
# mattpocock/skills, MIT. The licence text is LICENSE-mattpocock-skills.txt in the skill folder.

set -euo pipefail

step() {
  printf '\n>>> %s\n' "$1"
  read -r -p "    [Enter when done] " _
}

capture() {
  local var="$1" question="$2" answer
  printf '\n>>> %s\n' "$question"
  read -r -p "    > " answer
  printf -v "$var" '%s' "$answer"
}

# --- edit below ---------------------------------------------------------

step "Open the app at http://localhost:3000 and sign in."

capture ERRORED "Click the 'Export' button. Did it show an error? (y/n)"

capture ERROR_MSG "Paste the error message, or 'none':"

# --- edit above ---------------------------------------------------------

printf '\n--- Captured ---\n'
printf 'ERRORED=%s\n' "$ERRORED"
printf 'ERROR_MSG=%s\n' "$ERROR_MSG"
