# Approval advice hook — design

Status: draft, awaiting owner approval. Handoff: `approval-advice-hook`. Decision record:
[ADR 0031](../../adr/0031-an-approval-is-signed-by-a-hardware-key-and-gates-nothing.md), the
paragraph "The agent hook is advice."

## Intent

An agent session that is about to run `handoff approve` must stop and ask the person first. The
hardware-key touch is the control. The hook is only a prompt, so the person notices that an
agent, not they, started the approval.

## Goals

- Claude Code and GitHub Copilot ask the person before a shell command runs `handoff approve`.
- The person sees one plain reason in the permission prompt.
- An unattended session (`claude -p` with no permission host, the Copilot cloud agent, Copilot
  autopilot) gets a deny from its own tool, and the agent reads the reason. That outcome is
  accepted: an unattended agent must not sign an approval.

## Non-goals

- No gate. The hook never denies. `handoff approve` and `handoff verify-approval` do not change.
- No Gemini CLI wiring. Gemini has no "ask" decision, and a note to the agent is not a prompt to
  a person. On Gemini, the key touch is the only prompt.
- No change to the edit gates or to the primary-tool rule for them.

## Anti-goals

- A hook that blocks work, or that a person cannot answer "yes" to.
- A hook that runs a noticeable cost on every shell command.
- A hook that fails closed. Any error means "no decision".

## Constraints

- Vendor behavior, checked on 2026-12-06:
  - Claude Code `PreToolUse` takes `permissionDecision: "ask"`. The reason shows in the
    permission prompt. In `-p` with no permission host, the call is denied and the reason goes to
    the agent. <https://code.claude.com/docs/en/hooks.md>
  - Copilot `preToolUse` takes `ask`. The cloud agent and autopilot treat `ask` as `deny`. The
    shell tool is `bash` (`powershell` on Windows). A `matcher` is an anchored regex on
    `toolName`. `toolArgs` is typed `unknown`.
    <https://docs.github.com/en/copilot/reference/hooks-reference>
  - Gemini CLI `BeforeTool` takes only `allow` or `deny`.
    <https://github.com/google-gemini/gemini-cli/blob/main/docs/hooks/reference.md>
  - VS Code runs the Claude-format hooks with matchers ignored (ADR 0024), and documents `ask`.
    <https://code.visualstudio.com/docs/copilot/customization/hooks>
- Payload rules: a payload change bumps `scripts/payload.version` (`setup-handoff N`) in its
  first commit, and the fixture boards are re-synced (`scripts/sync-fixture-boards.sh`).
- House rules: `python3 -I` on every one-liner; no `rm`; no emojis in skill content.

## Approaches

1. **A new shell hook kind in setup-handoff (picked).** `hooks.sh` gets `pretool-shell`;
   `merge-hooks.py` wires it. It catches the command in any form (an environment prefix, a
   relative path, a `bash -c` string) and keeps the rule with the skill that owns approvals.
   It costs the most code.
2. **A permission "ask" rule.** Claude Code `permissions.ask` with
   `Bash(./.agents/handoff/handoff approve:*)`. Least code, but it matches only the start of the
   command, so `HANDOFF_GROUP=x ../.agents/handoff/handoff approve …` gets past it, and Copilot
   has no such rule. Rejected.
3. **Reuse setup-graph-hooks' shell hook.** Reuses working code, but a repo with a board and no
   graph hooks gets nothing, and one skill would carry another skill's rule. Rejected.

## Design

- **`hooks.sh --kind pretool-shell`.** Reads the command from `tool_input.command` or
  `toolArgs.command`. `toolArgs` can be an object or a JSON string; the hook reads both. It does
  not look at the tool name, because VS Code ignores matchers, and its terminal tool also sends
  `command`.
- **Match rule.** The command text contains the word `handoff` (bare, or as the last part of a
  path) followed by whitespace and the word `approve`. A regex over the raw text, so a quoted
  `bash -c '…'` string also matches. A match returns "ask" with the reason below. No match,
  no command field, a parse error, or no `python3` returns nothing (exit 0, no output).
- **Reason text** (my call, open to change): "This runs `handoff approve`. An approval records
  that a person reviewed this handoff. Approve it yourself, and touch the key only if you meant
  to." The exact wording is the builder's, but it must name the command and say that a person
  decides.
- **Speed.** The `pretool-shell` branch exits before any board work (no reap, no index, no
  config load beyond what the match needs). Target: one `python3` call per shell command.
- **Gemini.** `hooks.sh --tool gemini --kind pretool-shell` returns nothing, as a guard in case
  someone wires it by hand.
- **`_emit ask`.** A new mode beside `deny`:
  - claude: `{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"ask","permissionDecisionReason":s}}`
  - copilot: the same with `"hookEventName":"preToolUse"`.
- **Wiring (`merge-hooks.py` `SCHEMAS`).** In the **soft** list, so every wired tool gets it,
  primary or not:
  - claude: `("PreToolUse", "pretool-shell", "Bash")`
  - copilot: `("preToolUse", "pretool-shell", "bash")`
  - gemini: none.
    When claude is primary, `PreToolUse` then holds two managed groups (edit gate and shell
    advice). The managed-group merge must keep both, in a stable order, and re-runs must not
    duplicate them.
- **Verification.** `verify-setup-handoff.sh` checks that the shell group is wired for claude
  and copilot and absent for gemini. Selftests cover: an env-prefixed command asks; a relative
  path asks; `bash -c` asks; `handoff verify-approval` does not ask; `handoff list` does not
  ask; a Copilot payload with `toolArgs` as a string asks; a garbage payload returns nothing;
  gemini returns nothing; a re-run of `merge-hooks.py` leaves one shell group per tool.
- **Docs.** setup-handoff `SKILL.md` hook table; run-handoff's approval section (Gemini has no
  prompt, unattended sessions get a deny); ADR 0031's hook sentence gains one clause naming the
  tools that have the prompt.
- **Release.** Payload bump to `setup-handoff 93`; fixture boards re-synced. Existing boards get
  the hook on the next setup-handoff run. The team port stays in `approval-team-port`.

## Left to the builder

- The exact regex and reason wording, inside the rules above.
- Where the `pretool-shell` branch sits in `hooks.sh` so it skips the board setup.
- How the selftests feed payloads (follow the existing `pretool-edit` tests).

## Out of scope, noted

- The Copilot edit gate uses the matcher `Edit|Write|MultiEdit` under the camelCase
  `preToolUse` event. The docs say that matcher is an anchored regex on Copilot's own tool
  names, which are lowercase. That gate may never fire on Copilot. Not part of this change; a
  separate handoff should check it.
