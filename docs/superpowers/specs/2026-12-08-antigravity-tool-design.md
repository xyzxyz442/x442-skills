# Antigravity as a supported tool, Gemini CLI as legacy — design

Status: draft, awaiting owner approval. Decision record: a new ADR (0032), written in slice 4.

## Intent

Consumer Gemini CLI no longer serves requests: on this machine Gemini CLI 0.72.0 stops with "This
client is no longer supported for Gemini Code Assist for individuals". Google points those users
to Antigravity. The skills must treat Antigravity as the supported third tool beside Claude Code
and GitHub Copilot, with real hooks, not an inert example. Gemini CLI still serves enterprise
tiers, so its wiring stays, but as legacy: no skill offers it by default, and every install or
verify that meets it tells the user to switch to Antigravity.

## Goals

- `setup-graph-hooks --tools antigravity` writes an active `.agents/hooks.json`: the shell grep
  steer and the read steer before a tool runs, the session context, and the end-of-turn refresh
  when Antigravity is primary.
- `setup-handoff --tools antigravity` wires the same handoff hooks the other tools get: session
  board, edit gate (primary only), post-edit index refresh, stop nag (primary only, continue once: see Decided), and the
  approve advice (`pretool-shell`, ADR 0031), because Antigravity has an `ask` decision.
- Both skills share one `.agents/hooks.json` without fighting over it.
- Wiring Gemini, or finding a `.gemini/` folder, prints a legacy warning at install time, and each
  verifier reports `[warn] gemini.legacy`. The warning names the replacement command.
- The skill docs, the skills catalog and `initial-project` list Antigravity as the supported tool
  and Gemini CLI as legacy.
- Every Antigravity matcher and payload field the hooks depend on is seen in one live `agy -p`
  run before it ships, or the gap is written down where the next reader meets it.

## Non-goals

- No removal of Gemini wiring. Existing `.gemini/settings.json` installs keep working unchanged.
- No automatic migration of `.gemini/settings.json` to `.agents/hooks.json`. A re-run with
  `--tools antigravity` wires Antigravity; the user removes Gemini when ready.
- No session-time warning inside Gemini sessions (rejected in Approaches).
- No `agy` adapter in `setup-delegate-agent` (personal suite). That is a later, separate slice.
- No port to the team suite in this work. The porting guide gets an entry when it lands.

## Anti-goals

- An Antigravity matcher that never fires, with nothing to show it. That happened with the Claude
  names on Copilot and on Gemini; a selftest with invented payloads does not catch it.
- A warning that repeats on every session, or that blocks an install.
- One skill rewriting or deleting the other skill's hooks in the shared file.

## Constraints

Antigravity CLI `agy` 1.4.7, the hooks reference embedded in the binary (`# Lifecycle Hooks
(hooks.json)`), read 2026-12-08. Public page: <https://antigravity.google/docs/hooks>.

- **File.** `hooks.json` in the customization root, for example `.agents/hooks.json`. The top
  level is an object of **named hooks**: `{"<name>": {"enabled": true, "<Event>": [...]}}`.
  Named hooks for the same event are merged and run in sequence. A top-level `"hooks"` key is
  treated as one hook named `hooks` (the binary warns about this Claude Code shape).
- **Events.** `SessionStart`, `PreToolUse`, `PostToolUse`, `PreInvocation`, `PostInvocation`,
  `Stop`. `PreToolUse` and `PostToolUse` are grouped: `[{"matcher": "<regex>", "hooks": [...]}]`.
  The others are flat lists of handlers.
- **Matcher.** A regex on the tool name. `"*"` or `""` matches all. The tool name is the step
  type, lowercased, without the `CORTEX_STEP_TYPE_` prefix (`run_command`, `view_file`, ...).
- **Handler.** `{"type": "command", "command": "...", "timeout": 30}`, run by `sh -c`. The
  working directory is **the directory that holds `hooks.json`** (`.agents/`), not the repo root.
- **Input** (stdin, camelCase): common fields `conversationId`, `workspacePaths`,
  `transcriptPath`, `artifactDirectoryPath`, `modelName`, `lastUserInput`. `PreToolUse` and
  `PostToolUse` add `toolCall: {"name", "args"}` and `stepIdx`; `PostToolUse` adds `error`.
- **Output** (stdout, JSON). `PreToolUse`: `{"decision": "allow"|"deny"|"ask"|"force_ask",
"reason": "..."}`, optional `permissionOverrides`, `overwrite`. `PostToolUse`: `{}`.
  `SessionStart`: `{"injectSteps": [{"systemMessage": {"systemMessage": "..."}}]}`. `Stop`:
  `{"decision": "continue", "reason": "..."}` re-enters the loop; any other value lets it stop.
- **Unverified until the probe.** The edit tools' names: the binary holds `write_to_file`,
  `replace_file_content` and `multi_replace_file_content` as tool names, and `TargetFile` as their
  path argument, but the matcher reads the step-type name, which may differ (there is a
  `file_change` step type). Also unverified: whether `agy` reads a repo's `.agents/hooks.json`
  without a trust step, and what `ask` does in `-p` mode with nobody to answer.
- `agy -p` is a model call. Each live run needs the owner's yes, per the batch rules.

## Approaches

**A. Where the Gemini warning appears.** Chosen: at install and verify time. The installer prints
it when `--tools` names gemini or a `.gemini/` folder exists, and each `verify-*.sh` reports
`[warn] gemini.legacy`. It reaches the person who maintains the wiring, when they can act.
Rejected: a SessionStart message in every Gemini session (it reaches enterprise users every
session, and the reader is rarely the person who can rewire the repo); both (most noise).

**B. How the Antigravity contract is confirmed.** Chosen: one live `agy -p` run first, in a
scratch repo whose `.agents/hooks.json` logs every payload with a `"*"` matcher. The matchers come
from what the run shows. If the account refuses the call, fall back to the embedded docs and mark
each unconfirmed field in the code and in SKILL.md. Rejected: build from the embedded docs alone
(the defect class this work exists to avoid).

**C. Gemini: remove or keep.** Chosen by the owner: keep as legacy, warn to switch. Rejected:
remove the wiring (breaks enterprise Gemini users; every install needs a migration).

## Decided

- Hook names in `.agents/hooks.json`: `graph-hooks` and `handoff`. Each skill rewrites only its
  own named entry and preserves every other key, user entries included. This replaces the
  ordering negotiation the two skills need in `.gemini/settings.json`.
- Every command starts with `cd ..` (to the repo root), then runs the same core the other tools
  use, with `--tool antigravity`. Each core reads Antigravity's input through the existing
  per-tool extract step (`toolCall.name`, `toolCall.args`, `workspacePaths[0]` as the cwd).
- Deny and ask are written as top-level `decision` and `reason`.
- The approve advice is wired on Antigravity, because it has `ask`.
- **Stop nag on Antigravity (owner, 2026-12-08): continue once, then let it stop.** The first
  stop with a held lease returns `{"decision": "continue", "reason": "<release instruction>"}`. A
  marker keyed by `conversationId` lets every later stop in that conversation through, so the nag
  can never loop, even when a release fails. Other tools keep their non-blocking message.
- The Gemini legacy warning text names the command: re-run the same installer with
  `--tools antigravity` in place of `gemini`.
- Payload stamps move: `setup-handoff 97` and the graph-hooks stamp after its current one, each in
  the first commit that changes its payload.
- `gemini-ask-decision` (open handoff) stays open, at low priority: it concerns legacy Gemini only.

### Builder-check calls (author's calls, not the owner's)

- **Session identity.** The gate matches the payload's session id against the `session=` the
  lease records, and `handoff claim` reads it only from `HANDOFF_SESSION_ID` or the Claude
  variables. Copilot and Gemini already live with this: a claim from their agent's shell records
  no session, so the gate lets the claimant through and still blocks unclaimed docs. Antigravity
  inherits that behaviour, with `conversationId` as the payload's session id. The probe records
  whether `conversationId` reaches the agent's shell environment; wiring it into `claim` is a
  follow-up, not part of this work.
- **Context-only steer on `PreToolUse`.** Antigravity documents no context channel there, the
  same as Copilot. Follow the Copilot precedent: context-only advice before a tool is dropped
  (silent allow); a deny carries its text in `reason`. `SessionStart` carries the routing context.
- **Probe scope.** The probe prompt makes the model run a shell command, view a file, search, and
  edit a file, so the argument keys of `run_command`, `view_file`, the search tool and the edit
  tools are all logged. The logging hook prints nothing, to show whether `agy` accepts an empty
  stdout. A second named hook denies one specific shell command, to show that a deny holds when
  another named hook on the same event says nothing.
- **Empty output.** If the probe shows `agy` rejects empty stdout, every core prints `{}` on pass.
  Never print an explicit `allow`: it could override another named hook's `ask` or `deny`.
- **An existing `.agents/hooks.json.example`** (written by the old installer) is left in place;
  the verifier warns that it is stale and can be removed. **A user's `.agents/hooks.json`** keeps
  every key the skills do not own; the verifier warns when it has a top-level `"hooks"` key (the
  Claude shape `agy` reads as one hook named `hooks`).
- **`--local-wiring`** skips Antigravity, as it skips Gemini and Copilot, unless the probe finds a
  documented uncommitted hooks location.

## Slices (a handoff bundle; confirmed with the owner before filing)

1. **antigravity-contract-probe** — one `agy -p` run (owner's yes first) in a scratch repo with a
   logging hook. Records: edit tool names in `toolCall.name`, their path argument, the
   `SessionStart` and `Stop` payloads, whether the repo hooks load without a trust step, and
   `ask` in `-p` mode. Verify: the logged payloads, saved under the scratch directory and quoted
   in the handoff. No repo change.
2. **graph-hooks-antigravity** (depends on 1) — the renderer writes the named `graph-hooks` entry;
   the installer writes `.agents/hooks.json`; emit/extract use the confirmed contract; the
   verifier checks it like the other tools and drops the inert-example checks. Verify:
   selftests pin the rendered file and the emit/extract tables; `pnpm run ci` and `ci:linux`.
3. **handoff-antigravity** (depends on 1) — `merge-hooks.py` gets an `antigravity` schema with the
   confirmed edit matcher; `hooks.sh` reads and emits the Antigravity shapes; the installer and
   verifier accept `--tools antigravity`; fixtures synced. Verify: selftest cases for gate deny,
   holder allow, ask advice, index refresh, session board; one scratch repo wired by the
   installer where simulated payloads give the right answers; CI on both platforms. A live run
   only with the owner's yes.
4. **gemini-legacy** (depends on 2 and 3) — the install and verify warnings in both skills; the
   docs (`SKILL.md` tables, `skills/README.md`, `initial-project`, root `GEMINI.md` and
   `ANTIGRAVITY.md`); ADR 0032; a porting-guide entry for the team suite. Verify: installer
   selftests assert the warning text; verifier fixtures assert `[warn] gemini.legacy`; CI.

## Left to the builder

- The exact warning wording, within the rule above.
- How the shared-file merge is factored between the two skills (one helper each, or shared code),
  as long as each skill touches only its own named entry.
- Whether the read steer on Antigravity matches `view_file` alone or more read tools, from what
  the probe shows.
