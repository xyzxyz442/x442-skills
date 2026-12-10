---
status: accepted
date: 2026-12-08
---

# Antigravity replaces Gemini CLI as the third tool

Consumer Gemini CLI no longer serves requests. On 2026-12-08, Gemini CLI 0.72.0 stopped with "This
client is no longer supported for Gemini Code Assist for individuals", and Google points those users
to Antigravity. The skills treated Gemini CLI as the third tool beside Claude Code and GitHub
Copilot, and Antigravity only as an inert `.agents/hooks.json.example` that the installer never
activated, because its hook contract could not be confirmed.

A live `agy -p` run on 2026-12-08 (Antigravity CLI 1.4.7, a scratch repo whose hooks logged every
payload) confirmed the contract the skills now depend on:

- `.agents/hooks.json` is an object of named hooks. Named hooks for one event run in sequence, and a
  deny from one of them holds.
- A hook runs with `.agents/` as its working directory. The payload carries `cwd` (the repo root),
  `conversationId`, and, for tool events, `toolCall {name, args}` with PascalCase argument keys.
- Empty output is accepted on every event.

Gemini CLI still serves enterprise tiers, so its wiring cannot simply go.

## Decision

**Antigravity is a supported tool with active hooks.** `setup-graph-hooks --tools antigravity` and
`setup-handoff --tools antigravity` write `.agents/hooks.json`, and both verifiers check it like the
other tools' files.

**Each skill owns one named entry in the shared file.** setup-graph-hooks writes `graph-hooks`;
setup-handoff writes `handoff`. Each replaces only its own key and carries every other key through
as data, the user's included. This replaces the ordering negotiation the two skills need in
`.gemini/settings.json`. A top-level `"hooks"` key (the Claude shape, which Antigravity reads as one
hook named `hooks`) is kept, and the verifiers warn about it.

**The handoff stop nag continues once on Antigravity.** The first stop with a held lease returns
`{"decision": "continue", "reason": ...}`, which re-enters the agent loop with the release reminder.
Antigravity's own `continuationActive` flag, or a marker file keyed by `conversationId`, lets every
later stop in that conversation through, so the nag cannot loop even when a release fails. The
other tools keep their non-blocking message.

**Gemini CLI is legacy.** Its wiring stays and still works. Both installers print a warning when a
run wires gemini or finds a `.gemini/` folder, and both verifiers report `gemini.legacy` when gemini
is wired. The warning names the replacement: re-run with `--tools antigravity` in place of `gemini`.

## Considered options

- **Remove the Gemini wiring.** Rejected: enterprise Gemini CLI users would lose their hooks, and
  every install would need a migration.
- **Warn inside every Gemini session.** Rejected: it reaches enterprise users on every session, and
  the reader is rarely the person who can rewire the repo. The install and verify warnings reach
  the maintainer when they can act.
- **Build the Antigravity wiring from the embedded docs alone.** Rejected: matchers written from
  documentation without a live payload already failed silently on Copilot and on Gemini.
- **One merged hook list in `.agents/hooks.json`, as in `.gemini/settings.json`.** Rejected: named
  hooks let each skill own a key outright, so neither has to recognize or reorder the other's groups.

## Consequences

- Existing `.gemini/settings.json` installs keep working unchanged. Nothing migrates them; a re-run
  with `--tools antigravity` wires Antigravity, and the user removes Gemini when ready.
- The approve advice (ADR 0031) is wired on Antigravity, because it has an `ask` decision.
- A claim made from Antigravity's own shell records the `conversationId`, which agy exports to the
  shell as `ANTIGRAVITY_CONVERSATION_ID`. Two live `agy -p` runs (agy 1.5.25, 2026-12-09) showed
  this. In the second run, the shell variable, the `PreToolUse` and `Stop` hook payloads'
  `conversationId`, and the CLI's `conversation_id` were the same value. `HANDOFF_SESSION_ID` and
  the Claude session ids still win when set. So the lease belongs to that conversation: the edit
  gate refuses other conversations, only the holder can release, `checkpoint` and `move` recognize
  the holder, and the continue-once stop nag fires for it. A conversation that comes back with a
  new `conversationId` is a new session, as with Claude Code: it waits for the lease to expire.
  Before this, the claim recorded no session, as on Copilot and Gemini, and the nag stayed silent
  for it.
- The edit matcher also names `create_file`, which the binary carries, and the edit gate refuses an
  Antigravity edit whose path it cannot read when the payload names the board. An extra tool name
  only over-matches; a missed one, or an unread path key, would leave the gate open.
- Antigravity has no compaction event, so held-lease context is not restored after compaction there.
- `.agents/hooks.json.example` from an older install is stale; the graph-hooks verifier warns, and
  the file can be removed.
- `gemini-ask-decision` (Gemini CLI's newer `ask` decision) stays open at low priority: it concerns
  legacy Gemini only. Removing the Gemini wiring altogether is a later decision.
- Gaps the live run did not reach: what `ask` does in `-p` mode with nobody to answer, whether
  `SessionStart` output reaches the model, and the `edit_file` argument names. The shell variable was
  checked in `-p` mode only, not in the IDE agent. The edit matcher and
  the path reader cover the CLI and IDE tool names the binary carries.
- Sources: the hooks reference embedded in `agy` 1.4.7 (`# Lifecycle Hooks (hooks.json)`), and
  <https://antigravity.google/docs/hooks>.
