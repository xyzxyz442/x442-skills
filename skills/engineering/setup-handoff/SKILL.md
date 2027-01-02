---
name: x442-setup-handoff
description: >-
  Use immediately after initial-project, or whenever the user wants multi-agent / cross-session /
  cross-repo work coordination — a handoff board, "claim before you work / release when you stop"
  leases, tracking who acts next, or verifying "done" against live code. Installs a tool-generic
  lease-based handoff protocol into .agents/handoff/, wires each tool's enforcement hooks (the
  user picks a primary), injects an AGENTS.md routing block, and can migrate a legacy
  .claude/handoff/ install. Idempotent and safe on any repo. Chains before run-handoff.
---

# setup-handoff

Installs a **lease-based handoff coordination protocol** so multiple agents, sessions, or repos
can work the same codebase without clobbering each other. The rule the protocol enforces is
**"claim before you work, release when you stop."** Runs as a repo-onboarding step after
`initial-project` has created the canonical `AGENTS.md`; the every-session discipline it enables
is documented by [`run-handoff`](../run-handoff/SKILL.md).

Everything is idempotent. The tool-generic payload installs on any repo; only the enforcement
hooks are per-tool, and the user chooses which one tool gets **hard** enforcement.

## Architecture: three layers

1. **Universal payload (tool-agnostic, always installed)** under `.agents/handoff/`: the
   `handoff` lease script, `scripts/hooks.sh`, the generated `INDEX.md`, per-topic docs,
   `templates/` (the doc scaffolds), `.locks/` (gitignored on a board with no remote, committed on
   one that has it — see **A board is a git repo**), a committed `handoff.json` (topology,
   policy, and the tooling-owned `_generated` block), and the `<!-- handoff:begin` routing block
   appended to `AGENTS.md`. Because every tool's
   entry file `@AGENTS.md`-imports (set up by `initial-project`), the routing block reaches all
   tools with no per-tool edit. Machinery sits in `scripts/` + `templates/` so the board root holds
   only the `handoff` entry point and the docs themselves; a flat board from before this layout is
   migrated on the next install (`git mv`, hook commands rewritten), and keeps working until then.
   The `handoff` entry point is a **dispatcher**, not the CLI: the CLI is ~180 KB and changes on
   every fix, so a copy of it on every board made each fix an N-file regeneration. The dispatcher
   resolves `$HANDOFF_BIN` → the board's vendored `scripts/handoff-cli` → a **user-level install**
   (`${XDG_DATA_HOME:-$HOME/.local/share}/handoff/handoff`), for a board carrying no copy of its
   own. The board's own copy outranks the machine's so that a board runs the CLI it was installed
   with: a machine-global rung on top meant a board silently executed a build its own stamp did not
   name, which is the one discrepancy nothing would report. A default install vendors the CLI and
   **writes nothing outside the repo and its board**; the user-level CLI is written **only under
   `--no-vendor-cli`**, which skips the vendored copy — so after an ordinary install that rung is
   empty, and nothing should assume it exists. It is a **symlink** into this skill's payload, with
   `.payload-version` linked beside it, never a copy: a copy goes stale without a word, and `cp`
   onto a link writes through it (ADR 0042). Which board and which CLI answered is always
   reportable with `./handoff --which`, and repointing a repo at another board needs no committed
   edit — export `HANDOFF_BOARD_PATH`.
2. **One enforcement core (`hooks.sh`).** A single dispatcher runs every hook kind
   (`sessionstart` / `pretool-edit` / `pretool-shell` / `posttool-edit` / `stop`). It parses each tool's payload
   with **python3** (this repo standardises on python3, not `jq`) and emits that tool's native
   deny/context shape. Ownership is settled by an **atomic `mkdir` lock**; the gate matches the
   payload's `session_id` against the `session=` the lease records — that equality is the whole
   basis of enforcement.
3. **Per-tool hook config.** For each chosen tool, `merge-hooks.py` writes that tool's native hook
   config, **merging** (it strips only handoff-managed groups, never other keys). Only the
   **primary** tool gets the `pretool-edit` **deny** gate + `stop` nag (hard enforcement);
   the rest get `sessionstart` board-injection + `posttool-edit` index-regen (advisory).
   Every wired Claude Code and Copilot config, primary or not, also gets `pretool-shell`: it asks
   the person before a shell command runs `handoff approve`, and never denies
   ([ADR 0031](../../../docs/adr/0031-an-approval-is-signed-by-a-hardware-key-and-gates-nothing.md)).

### Per-tool support

| Tool                | Config file                  | Pre-tool (deny) | Session        | Post-tool      | End-of-turn   |
| ------------------- | ---------------------------- | --------------- | -------------- | -------------- | ------------- |
| Claude Code         | `.claude/settings.json`      | `PreToolUse`    | `SessionStart` | `PostToolUse`  | `Stop`        |
| Gemini CLI (legacy) | `.gemini/settings.json`      | `BeforeTool`*   | `SessionStart` | `AfterTool`*   | `AfterAgent`* |
| GitHub Copilot      | `.github/hooks/handoff.json` | `preToolUse`*   | `sessionStart` | `postToolUse`* | `agentStop`*  |
| Antigravity         | `.agents/hooks.json`         | `PreToolUse`    | `SessionStart` | `PostToolUse`  | `Stop`        |

Claude Code's contract is wired precisely and verified. Gemini/Copilot event names (`*`) follow
their documented hook references but are wired best-effort; for those, the AGENTS.md routing block
is the behavioral guarantee. Sources: [Claude Code hooks](https://code.claude.com/docs/en/hooks.md),
[Gemini CLI hooks](https://github.com/google-gemini/gemini-cli/blob/main/docs/hooks/reference.md),
[Copilot hooks](https://docs.github.com/en/copilot/reference/hooks-reference),
[Antigravity hooks](https://antigravity.google/docs/hooks). The Antigravity contract was checked
against `agy` 1.4.7 (its embedded hooks reference and a live run, 2026-12-08). The live run did not reach every part of it; [ADR 0032](../../../docs/adr/0032-antigravity-replaces-gemini-cli-as-the-third-tool.md) lists
the gaps (`ask` with nobody to answer, `injectSteps` reaching the model, the `edit_file` argument
names).

**Gemini CLI is legacy** ([ADR 0032](../../../docs/adr/0032-antigravity-replaces-gemini-cli-as-the-third-tool.md)).
Consumer Gemini CLI no longer serves requests, and Antigravity replaces it. The Gemini wiring stays
and still works for the tiers that run it, but the installer warns whenever a run wires gemini or
finds a `.gemini/` folder, and the verifier reports `gemini.legacy` when gemini is wired. To switch,
re-run with `--tools antigravity` in place of `gemini`; remove the Gemini wiring when you are ready.

**The approve advice (`pretool-shell`) is wired on Claude Code, Copilot and Antigravity.** It
answers "ask" on the shell tool (`Bash` / `bash` / `run_command`). The Gemini CLI
[hooks reference](https://github.com/google-gemini/gemini-cli/blob/v0.73.0/docs/hooks/reference.md)
documents only allow and deny for `BeforeTool`, so Gemini CLI gets no shell hook. There the key
touch is the only prompt. Gemini CLI 0.72 and 0.73 also accept an undocumented "ask". What it does
with nobody to answer is unknown, so the setup does not use it. Sometimes nobody can answer a
prompt: `claude -p` with no permission host, the Copilot cloud agent, or Copilot autopilot. There
the tool turns "ask" into a deny, and the agent reads the reason.

**Context after compaction is restored on Claude Code only** (ADR 0012). Claude Code re-runs
`SessionStart` with `source: "compact"` after compacting, and `sessionstart` then re-injects, for
each live lease the session holds, that handoff's Current state, Verify, Decisions, and Ruled out —
about 2,000 characters per doc and 6,000 in total, with anything cut pointing at
`handoff show <id> --section <name>`. It reports lease expiry and never extends the lease. **On
Gemini CLI, Copilot CLI and Antigravity held-lease context is not restored after compaction:** Gemini's
`PreCompress` is advisory and cannot inject, its `SessionStart` has no compaction trigger, and
Copilot and Antigravity have no compaction event. The `run-handoff` skill tells agents there to re-read their held
handoffs with `handoff show` when they notice a compaction.

### VS Code chat and the Copilot surfaces

Each surface reads a different set of hook files. This is what each one runs once this skill has
wired Claude and Copilot
([ADR 0024](../../../docs/adr/0024-vs-code-runs-the-claude-format-hooks-when-a-repo-wires-claude.md)):

| Surface             | Runs                                                                                                                       |
| ------------------- | -------------------------------------------------------------------------------------------------------------------------- |
| Claude Code         | `.claude/settings.json`                                                                                                    |
| VS Code chat        | The same Claude-format file. The installer sets `chat.useClaudeHooks` and switches `.github/hooks/handoff.json` off there. |
| Copilot CLI         | Both files. It merges them, so each hook fires twice. A deny still blocks.                                                 |
| Copilot cloud agent | `.github/hooks/handoff.json`, the only file it reads                                                                       |
| Copilot code review | No hooks. It reads `AGENTS.md` and `CLAUDE.md`, which carry the routing block.                                             |

- **The switch is written to `.vscode/settings.json` and touches only `.github/hooks/handoff.json`'s own entry**, so
  another skill's Copilot file is never switched off. It is switched off only while Copilot is not the primary. With Copilot as primary, `handoff.json` alone carries the hard-enforcement hooks and stays on. Under `--local-wiring` nothing tracked changes, so the installer prints the setting for your user settings instead.
- **`.vscode/settings.json` with comments is never rewritten.** The installer prints the two
  settings to add by hand, and the verifier warns `vscode.unreadable`.
- **In VS Code chat the edit gate sees every tool call**, because VS Code ignores matchers. It
  lets reads and terminal commands through, refuses an edit of a board doc you have not claimed,
  and keeps gating any tool it does not recognize.
- **Copilot's own file matches Copilot's own tool names.** In `.github/hooks/handoff.json` the edit
  hooks match `edit|create|apply_patch|str_replace_editor`. Copilot tests a camelCase event's
  matcher against the whole runtime tool name, case-sensitively, so the Claude names
  (`Edit|Write|MultiEdit`) never fire there. Which edit tool runs depends on the model: some models
  edit with `apply_patch`, whose input is patch text that can name several files. The gate reads
  every file the edit names (`toolArgs.path`, or each `*** Update File:`, `Add File`, `Delete File`
  and `Move to` line of a patch, relative to the session's `cwd`) and refuses the edit if any one
  of them is a doc you do not hold. It writes its decision as top-level `permissionDecision`, the
  form the hooks reference documents.
- **Gemini's file matches Gemini's own tool names too.** In `.gemini/settings.json` the edit hooks
  match `write_file|replace`. Gemini tests a matcher as a case-sensitive regular expression against
  its own tool names, so the Claude names never fire there. The gate reads `tool_input.file_path`,
  relative to the session's `cwd`, and refuses with a top-level `decision`.
- **Antigravity's file holds named hooks, and this skill owns the one named `handoff`.**
  `.agents/hooks.json` is an object of named hooks; setup-graph-hooks owns `graph-hooks` in the same
  file, and every other key is yours and is kept as it is. A top-level `"hooks"` key is the Claude
  shape, which Antigravity reads as one hook named `hooks`: it is kept, and the verifier warns
  `antigravity.claude_shape`. A hook runs with `.agents/` as its working directory, so each command
  starts with `cd ..`. The edit hooks match the CLI tools `write_file|edit_file|create_file` and the
  IDE tools `write_to_file|replace_file_content|multi_replace_file_content`; the gate reads
  `toolCall.args.Path`, `TargetFile` or `AbsolutePath`, relative to the payload `cwd`, and refuses
  with a top-level `decision`. An edit whose path it cannot read is refused when the payload names
  the board. The session is the payload `conversationId`. Antigravity also exports the
  `conversationId` to the agent's shell as `ANTIGRAVITY_CONVERSATION_ID`. `handoff claim` records
  it when no `HANDOFF_SESSION_ID` or Claude session id is set. The lease then belongs to that
  conversation: the gate refuses an edit from every other conversation, and only the holder can
  release it. This was checked with `agy -p` only, not in the IDE agent. The stop nag continues the agent **once** per conversation with the
  release reminder, then lets it stop: Antigravity's `continuationActive`, or a marker file in
  `$TMPDIR`, keeps it from looping. The nag fires for a lease whose claim recorded that
  `conversationId`.
- **The verifier fails `vscode.copilot_off_uncovered`** when `.github/hooks/handoff.json` is switched off in VS Code but
  the committed Claude-format file does not cover it. That combination silently removes these hooks
  for every teammate in VS Code chat.
- **`chat.useClaudeHooks` also runs each developer's own `~/.claude/settings.json` hooks in VS
  Code**, with matchers ignored. To opt out, set `"~/.claude/settings.json": false` under
  `chat.hookFilesLocations` in your VS Code user settings. The installer never sets this key,
  because a committed value would switch it off for the whole team.

Sources: [VS Code hooks](https://code.visualstudio.com/docs/copilot/customization/hooks),
[Copilot hooks reference](https://docs.github.com/en/copilot/reference/hooks-reference),
[Copilot code review](https://docs.github.com/en/copilot/how-tos/use-copilot-agents/request-a-code-review/use-code-review).

## Preconditions

1. **`AGENTS.md` exists at the repo root.** This skill chains after `initial-project`. If it is
   missing, stop and tell the user to run `initial-project` first — do not create it here.
2. The repo is a git working tree.

If either fails, report it and stop. Do not partially apply.

## Prerequisites & platform support

- **Hard runtime:** `bash`, `git`, and — for a hard-enforcement **primary** — `python3` (stdlib
  only). The installer's preflight **refuses to designate a primary unless python3 is present**,
  so a broken deny gate is caught at install time, not silently at runtime. An advisory-only
  install (`--primary none`) needs no python3.
- **Platform:** macOS and Linux are first-class — the scripts are portable (temp-file `sed`
  instead of GNU `sed -i`, `date -r || date -d`, `awk` for frontmatter edits, `mkdir`-based
  locks). Windows via WSL: keep the repo on the Linux filesystem (a `/mnt/c` mount can drop the
  hook exec bit) and check the `.sh` files out with LF (the repo `.gitattributes` enforces this).
- No `node`, no `jq`.

## Procedure

`$SKILL_DIR` is this skill's folder; `$REPO` is the target repo root.

### 1. Resolve the repo root

```bash
REPO="$(git rev-parse --show-toplevel)"
```

### 2. Detect tools, and ask which to wire

Mirror `initial-project`. Detect by marker — Claude (`.claude/`, `CLAUDE.md`), Gemini (`.gemini/`,
`GEMINI.md`), Copilot (`.github/copilot-instructions.md`), Antigravity (`ANTIGRAVITY.md`,
`.antigravity/`, `.agents/hooks.json`). Present them with `AskUserQuestion`
(`multiSelect: true`), pre-selecting the detected ones. The universal payload installs regardless.

### 3. Pick the primary (hard-enforcement) tool — REQUIRED

Ask (`AskUserQuestion`, single-select) which **one** tool owns **hard enforcement** (the
`pretool-edit` deny gate). Pre-select the most-used / first-detected tool. Include a
_"None — advisory only"_ option. Only the primary can deny an edit by a non-lease-holder; the
others still inject the board and regenerate the index. **If a primary is chosen, python3 must be
present** (the installer enforces this); if it is not, either install python3 or fall back to
`--primary none`.

### 4. Pick the topology

Ask (`AskUserQuestion`, single-select), default **single-repo**:

- **single-repo** (repo-level) — the board lives **in-repo**; no `audience` routing. Best for
  multi-agent / multi-session work in one repo. Defaults to `.agents/handoff/`; pass
  `--handoff-dir <relative-path>` to place it elsewhere in the repo (e.g. `.claude/handoff`,
  `.handoff`). The path must stay inside the repo — a shared parent dir is what cross-repo is for.
- **cross-repo** — the board is a **shared** folder referenced by sibling repos; `audience` routes
  which repo acts next. Choose this only for a multi-repo setup, and pass `--topology cross-repo`
  (optionally `--handoff-dir <shared path>`); re-run the installer in each sibling repo.

### 5. Detect an existing install and offer to upgrade + migrate

Always run the detector first — it scans repo-level (`.agents/handoff`, `.claude/handoff`,
`.gemini/handoff`, `.github/handoff`, `.handoff`) locations and **two parent levels**
(`../.agents/handoff`, `../../.agents/handoff`, and the `.claude/handoff` and `handoff` spellings
at each) and classifies each install. Two levels cover both common layouts, `workspace/src/<repo>`
and `workspace/<repo>`, and stop before a workspace that merely contains another one (ADR 0010):

```bash
bash "$SKILL_DIR/scripts/detect-handoff.sh" "$REPO" # --parents 3 for a deeper scan
# FOUND <path> | scope=repo|parent | kind=generic|legacy-toolpath|shared | version=current|legacy | docs=<n> | level=<n>
# CANDIDATES <n>   (+ AMBIGUOUS <n> when n >= 2)
# ... + a Suggestion + `Detected: N install(s)`
```

Detection never picks. Act on the candidate count:

- **`CANDIDATES 0`** → **stop and ask (`AskUserQuestion`)**: a new in-repo board, a deeper scan
  (`--parents 3`), or an explicit path to an existing board (`--topology cross-repo
--handoff-dir <path>`).
- **`CANDIDATES 1`, outside the repo** (`scope=parent`) → **propose it and confirm** before wiring
  with `--topology cross-repo --handoff-dir <path>`. Never wire it on detection alone.
- **`CANDIDATES 1`, a generic current `.agents/handoff/`** in the repo → no migration needed (re-run
  is a no-op).
- **`CANDIDATES 1`, a legacy or tool-path install** (e.g. `.claude/handoff`, or `version=legacy`)
  → **ask the user (`AskUserQuestion`)** whether to upgrade + migrate it, and to **where**:
  - **current repo-level** — `--migrate <found>` (moves to `.agents/handoff/`, the default).
  - **parent-level shared** — `--topology cross-repo --migrate <found>` (for a board siblings share).
  - **specific location** — `--handoff-dir <path> --migrate <found>`.
- **`AMBIGUOUS`** → **stop and ask** which board this repo uses, listing every FOUND path. Do not
  proceed without an answer.

Where the answer is written follows who it belongs to: a team decision goes to the committed
`.agents/handoff.json`; one developer's choice goes to `.agents/handoff.local.json`.

Migration `git mv`s the docs and `archive/` (history preserved), drops the machine-local
`.locks/`, installs the fixed scripts, and re-points every wired config. It is the "enhancing"
path and is a no-op when the install is already generic and current.

### 6. Apply

```text
bash "$SKILL_DIR/scripts/setup-handoff.sh" "$REPO" \
  --tools <comma-list> --primary <tool|none> \
  [--topology single-repo|cross-repo] [--handoff-dir <path>] \
  [--migrate <legacy-dir>] [--allow-verify-cmd] [--local-wiring] [--no-vendor-cli] \
  [--ignore exclude|gitignore] [--repo-id <audience>]
```

`--repo-id` is for a cross-repo member: it names the audience this repo files and filters under,
and the session banner shows only open docs addressed to it.
[`register-cross-repo-handoff`](../register-cross-repo-handoff/SKILL.md) passes it on every sync.
By hand, leave it off. The installer then keeps the identity already recorded in the repo's
`.agents/handoff.json` and falls back to the folder's name only on a first install.

`--no-vendor-cli` skips the board's vendored CLI and links the user-level CLI instead — the
one flag that makes the installer write outside the repo and its board. Do not offer it on an
ordinary install, and do not prompt for it: a board has to work for a teammate who clones it cold
on a machine with no copy of this skill, and only the vendored copy guarantees that. Offer it only
when the user says the board is never cloned cold (a throwaway or test-fixture board) and wants to
avoid committing a ~180 KB byte-copy of the CLI. On a board that already vendors, it leaves the
existing `scripts/handoff-cli` in place and says so; removing it is the user's call.

**Ignore rules are suggested, never written silently** (ADR 0010). After installing, setup lists
anything that could be committed by accident — a `.agents/handoff.local.json`, a board one
developer keeps inside the repo, a board that is its own repository inside this worktree, a board
inside a workspace repository that is not its own — and writes nothing. **Ask the user
(`AskUserQuestion`)** where each rule belongs, then re-run with `--ignore exclude` (`.git/info/exclude`,
this clone only — recommend it for a per-user choice, since `.gitignore` is committed and publishes
one person's preference) or `--ignore gitignore` (the whole team). For a board inside a workspace
repository, also offer making it a repository (`--board-only`) instead. `verify-setup-handoff.sh`
reports each case as a warning until it is resolved.

**A teammate without the shared board is asked where to clone it**
([ADR 0044](../../../docs/adr/0044-a-missing-shared-board-asks-where-to-clone-it.md)). The session-start
banner offers the wired path, `.agents/handoff/` inside the repo, or not now. For the in-repo choice,
a cross-repo install writes both ignore rules to the member repo's `.gitignore`, and records the
clone URL as `boardRemote` in `.agents/handoff.json`.

**A git worktree uses the board of its main checkout.** When neither place exists from the worktree,
as in `.claude/worktrees/TOPIC`, the hooks try both places again from the main checkout. Each hook
message prints a path that exists from where the session runs.

**A developer's own board is a choice, not a role** (ADR 0011). Nothing in config marks a board
personal. When the user wants a board of their own for this repo — drafts, private notes, work not
ready for the team — offer the layouts and let them pick; never assume one:

- an ignored folder inside the repo (e.g. `.agents/mine`),
- a folder beside the team board (e.g. `../.agents/mine`),
- any path they name.

Whichever layout, the path must not be one detection finds first — not `.agents/handoff` (or the
other detected spellings) in the repo or its two parents — or setup proposes it in place of the team
board ([ADR 0022](../../../docs/adr/0022-the-team-board-is-the-one-setup-finds-and-a-developers-own-board-is-reached-by-name.md)).
`.agents/handoff-<handle>` beside the team board is safe.

**When the checkout belongs to a team board, record the own board in the `boards` map, not with
`--local-board`.** `--local-board` makes it this checkout's board, and every claim then lands where
the team does not look; setup warns before it does that when this repo's committed `.agents/handoff.json` (or an in-repo
`.agents/handoff/`) names a different board — the normal state of a member repository once setup has run. Reach the own board through its own CLI
and promote a draft with `handoff move --to`.

Create it with `--board-only <path>` if it does not exist. When it is
the only board this checkout uses, record it for this checkout:

```text
bash "$SKILL_DIR/scripts/setup-handoff.sh" "$REPO" --local-board PATH [--group SECTION]
```

That writes `.agents/handoff.local.json` (merging any keys already there), never the committed
`handoff.json`, and exits without rewiring hooks. It then suggests the ignore rules the choice needs
— `handoff.local.json` itself, and the board if it sits in the repo — which follow the
`--ignore` rule below. To move a draft onto the team board later, use `handoff move`.

`--allow-verify-cmd` records the opt-in that lets `release --status done --run-verify` execute a
doc's `verify:` command (off by default — see the safety note). Re-running with a different
`--primary` moves hard enforcement idempotently (strips the old deny/stop hooks).

`--local-wiring` writes nothing the repo would commit. Claude's hooks go to
`.claude/settings.local.json` and the `AGENTS.md` routing block is skipped; the choice is recorded
in the repo's own `.agents/handoff.json` so the verifier reports the absent block as deliberate
rather than as a broken install.

Reach for it when a repo is a member of a board it does not own **and** its own rules forbid
committing a path outside itself. Without it such a repo gets two tracked files pointing at
`../`, which have to be reverted by hand after every install — a step that gets skipped once and
committed forever. The cost is real and worth stating: with no routing block, an agent in that
repo does not learn the protocol from `AGENTS.md`, so the board's own `README.md` becomes the
only place it is written down. Gemini, Copilot and Antigravity have no uncommitted config location, so
`--local-wiring` skips them with a notice instead of writing a file it promised not to touch.

### 7. Verify it fires

```bash
bash "$SKILL_DIR/scripts/verify-setup-handoff.sh" "$REPO"
```

Healthy result is **0 failed**. The verifier confirms the payload, the config/gitignore/AGENTS.md
block, each wired tool's JSON, that a hard-enforcement primary has a `pretool-edit` deny gate, the
python3 preflight, and fires the read-only hook paths (sessionstart; pretool denies `INDEX.md`
and allows ordinary files). If anything `[FAIL]`s, surface it and stop.

### 8. Report

Summarize: tools wired, primary (hard) vs advisory, topology, whether a legacy install was
migrated, and the verifier summary line. Point the user at `run-handoff` for the day-to-day
discipline.

## Cross-repo read-only access (optional)

In cross-repo topology the dedicated board lives outside each repo. The installer wires Claude's
`additionalDirectories` so the current repo can read/execute the board's `handoff` script; run the
installer in each sibling so every one is wired. `audience` (which repo acts next) is what keeps a
backend and a frontend agent apart — the lock only settles the genuine both-repos race.

For a whole fleet — several repos, or several **groups** of repos sub-indexed on one dedicated
board — drive this installer from a manifest with
[`register-cross-repo-handoff`](../register-cross-repo-handoff/SKILL.md) instead of running it by
hand per repo; a worked install is recorded in
[docs/cross-repo-handoff-usage-record.md](../../../docs/cross-repo-handoff-usage-record.md).

**Per-repo identity (dedicated board).** The dedicated board's config is repo-neutral — it carries
no repo name, so no sibling's install clobbers another's identity. Each consuming repo records its
own identity in its own `.agents/handoff.json` (`repo`, `group`, `board`), written by
`merge-hooks.py` at install time. It is deliberately **not** baked into the hook command: a command
string goes stale on a rename and nothing on the board can see that it has. `hooks.sh`/`handoff`
prefer `$HANDOFF_REPO` over that config when it is set, and the `AGENTS.md` routing block is
path-substituted to the real board location. On a
dedicated board `handoff new` requires an explicit `--audience`. Single-repo installs are unchanged.

## Per-repository trackers

A board projects each handoff into the issue tracker of the repository that handoff belongs to — its
**home** — so a team reads its own repository's issues rather than a board nobody outside the board
watches (ADR 0017). The board itself keeps no tracker.

Declare one entry per registered repository alias in the board's committed `handoff.json`:

```json
"trackers": {
  "acme-api": { "kind": "issues", "system": "github", "repo": "acme/acme-api",
                "refPattern": "#[0-9]+", "projection": "summary" },
  "acme-web": { "kind": "issues", "system": "github", "repo": "acme/acme-web",
                "refPattern": "#[0-9]+", "projection": "full", "allowPublic": true }
}
```

- **`projection`** decides how much of a handoff its issue carries. `summary`, the default, sends the
  title, the labels and `## Current state`. `full` adds `## Context` and `## Verify`. **`complete`**
  further adds Decisions, Ruled out and Evidence — never Activity, which would rewrite the issue
  body and notify every watcher on each checkpoint — and it is refused outright on any tracker the
  board cannot confirm is private, and can never carry a `restricted` document
  ([ADR 0020](../../../docs/adr/0020-trackers-are-declared-by-group-rule-and-a-complete-projection-stays-private.md)).
  Short of `complete`, `## Ruled out`, notes and evidence are never sent and stay on the board.
- **One owner per board.** Every `repo` here shares one host and owner, and a board with a remote
  shares it too. Anything else refuses and names both owners — the trust boundary is read from a
  board's remote host and owner, never declared
  ([ADR 0018](../../../docs/adr/0018-a-trust-boundary-is-its-remote-owner-and-a-child-board-narrows-it.md)),
  and another organization's work belongs on its own board.
- **`allowPublic` is per tracker**, and it is still only half of what a public repository needs: each
  document also carries `share: public` (ADR 0013). Visibility is asked on every run, for every
  tracker, before any of them is sent anything.
- **An alias with no entry is never mirrored**, and `handoff mirror` names each document it skipped
  for that reason.
- A `sprints` entry stays reference-only: `handoff new --ref` validates against it and no mirror ever
  writes to it.
- **A host account is recorded per developer**, in `.agents/handoff.local.json`, and never defines or
  merges a trust boundary — it only says which credential a `mirror` or `export --to-issue` run may
  use. Both refuse when the account currently signed in to `gh` differs from the one recorded,
  rather than writing under whichever account happens to be active. Setup can suggest a git
  `includeIf` credential rule so the right account is picked up automatically per directory
  (ADR 0018).

### A tracker rule, for a group instead of a repository

A team registering over a hundred repos in project groups does not want a hundred hand-written
`trackers` entries that all say the same thing. Declare a **tracker rule** once, in the board's
committed `handoff.json`, keyed by group name, and every repository registered in that group
mirrors into its own origin repository under it:

```json
"trackerRules": {
  "app": { "kind": "issues", "system": "github", "projection": "summary" }
}
```

- **The target is resolved from the origin recorded when the repository was registered**, never read
  at run time — a CI mirror needs no member checkouts. A rule applies only to a member whose
  recorded origin is on the host the rule's `system` names.
- **A per-repository `trackers` entry still overrides the rule** for the one repository that needs to
  differ.
- **`allowPublic` is never accepted inside a rule** — only on a per-repository entry — so one rule
  cannot opt a whole group's public repositories into publishing
  ([ADR 0020](../../../docs/adr/0020-trackers-are-declared-by-group-rule-and-a-complete-projection-stays-private.md)).

**Upgrading a board that still declares `external`:**

- A **single-repository** board keeps `external` as it is. Only the projection default changes, and a
  re-install says so; set `"projection": "full"` there to keep the issue bodies it sends today.
- A **cross-repository** board routes nothing through `external` any more. Convert it with the user,
  one confirmation at a time: offer each registered repository an entry pre-filled from that
  repository's `origin`, write `trackers`, then remove `external`. Issues already sitting in the
  retired board-level tracker are **listed for the user to close by hand** — closing an issue hides
  nothing, so that call is theirs (ADR 0013's stance for a repository that turned public).
- Routing by home needs document schema 4, so run `./handoff migrate` before the first mirror. It
  backfills each handoff's `home` with the registry alias its audience names, and names anything it
  could not resolve.

**One board mirrors into a tracker.** Each issue records the identity of the board that wrote it, so
a second board mirroring into the same repository refuses and names the first — ownership follows
board identity, not who the board belongs to; "a developer's own board never mirrors" is withdrawn
([ADR 0020](../../../docs/adr/0020-trackers-are-declared-by-group-rule-and-a-complete-projection-stays-private.md)).
Several maintainers therefore typically still keep one team board — each keeping a personal board of
their own, declared as its child — and move work onto it with `handoff move ID --to BOARD` when it
is ready.

## Mirroring in CI (optional)

A board whose own repository is on GitHub can run its mirror in CI instead of by hand:

```text
setup-handoff.sh --board-only <board> --with-mirror-workflow
```

**Installed on request, never by default.** It writes `.github/workflows/handoff-mirror.yml` at the
board's _repository_ root — which is not always the board directory, since a board at
`.agents/handoff` inside a project has its root two levels up — and the job cds into the board from
there. The workflow runs `handoff mirror` once per section the board hosts — once, for the whole
board, when it hosts none — on every push to the board's default branch and on demand. It then
rebuilds the board-root `INDEX.md` and commits it on its own when it changed: a lease commit rebuilds
only its own section (ADR 0019), so on a board with a remote this step is what keeps the roll-up's
links current. On a board with no sections, that commit also carries the month files that `INDEX.md`
links (ADR 0052). A board without the workflow keeps its roll-up current by hand, with a board-level
`handoff index` and a commit. It checks the
board out with plain `git` at full history and runs no JavaScript action, so the job needs no Node
runtime at all.

**Once installed, every re-run keeps it in step.** A later `setup-handoff.sh` run re-renders an
existing `handoff-mirror.yml` from the template, flag or not, so a template fix reaches every board
on its next payload upgrade and a hand edit to the file is overwritten. A board that never had the
workflow never gets one unasked. The installer commits only the board's own files, so review and
commit the re-rendered workflow yourself.

Every value in it is read from the board's own committed config, never guessed and never taken from
a flag, so the file cannot claim a section the board does not host. The flag **refuses** — writing
nothing — when the board has no `origin`, when that remote is not on github.com, or when the board
declares no issue tracker at all (`trackers`, or `external` on a single-repository board). When the
trackers are repositories other than the board's own, the job needs a token with issue write access
on each of them: the workflow names the secret `HANDOFF_TRACKER_TOKEN` and never carries a value. A workflow committed to a board that cannot run it is worse than none:
it reads as working automation, and nobody looks again until the drift it was meant to surface has
gone stale.

**No token value is ever written.** When the tracker _is_ the board's own repository the built-in
`GITHUB_TOKEN` already carries `issues: write`, so no secret is needed at all. Any other tracker
renders a secret **name** (`HANDOFF_TRACKER_TOKEN`) for you to set on the repository, and the
installer says so. `verify-setup-handoff.sh` re-checks the rendered file: that the workflow's
sections still match the board's (and that a sectionless board's loop still makes its one pass),
that every `GH_TOKEN` is a `${{ }}` expression rather than a literal, and that the checkout fetches
full history.

Two behaviours are deliberate and look odd otherwise. The job **retries a failed section up to
three times** — a mirror run can die part-way on a transient GitHub error, and because issues are
matched by a hidden marker rather than a stored number, a re-run resumes where it stopped and opens
no duplicates. And it **commits only when something changed**: `TRACKER-DRIFT.md` is created when a
divergence appears, left alone while it stands, and deleted when it clears, so an unconditional
commit would append an empty commit to the board on every push forever.

## Two version numbers — payload and schema

A board carries **`payload`** (the CLI, templates, hooks) and **`schema`** (the document format).
Payload drift stays a verifier warning saying re-run the installer; **`schema` is the only thing
that triggers a migration.** One number would mean a routine CLI bugfix prompting a whole-board
rewrite for every member of every group (ADR 0003).

The compatibility rule is asymmetric on purpose: an older CLI **reads** a newer document with one
warning, and **refuses to write** it, naming both versions. Refusing to write is what makes reading
safe — warn-and-proceed says nothing about writing, so an older CLI could read a newer doc, release
it, and silently drop every field it did not understand. The two ship together; the read half alone
is worse than neither.

`./handoff migrate [--dry-run] [--yes]` moves documents forward. It moves **structure only** —
never an inferred environment, sensitivity, or a current state seeded from an activity log — and it
is gated on version control, no live lease in the section, a clean worktree, and a push that rolls
back rather than half-applying. Interactive callers are asked, hooks print one line and do nothing,
`--yes` is for CI. A write command on a board that is behind **offers** the migration rather than
waiting to be typed unprompted — from a terminal only, never while a lease in the section would
make `migrate` refuse, and never as a gate: the write proceeds whatever the answer.

## `verify-setup-handoff.sh --json`

The verifier speaks two ways. Without a flag it prints prose for a human; with `--json` it emits
every finding as an object, each carrying a **stable id**:

```json
{
  "tool": "verify-setup-handoff",
  "schema": 1,
  "summary": { "pass": 24, "warn": 2, "fail": 0 },
  "findings": [
    {
      "id": "bundle.children.dangling",
      "level": "warn",
      "section": "7. Document schema",
      "message": "…"
    }
  ]
}
```

This is not a convenience. Roughly half of what the verifier checks is **advisory by design** —
staleness, document size, weak closure evidence, a missing current state, a board with no remote, a
bundle whose roster names documents that were never filed. None of it changes the exit code, so a
grader or a repair skill reading only the exit status is blind to exactly the checks most likely to
rot. Both consume the findings instead.

The **id is the contract**: it names the check, `level` carries the outcome, and prose is reworded
freely. Assert on `board.git.remote` coming back `warn`, never on the sentence. Where two outcomes
of one check need different remediation they get their own ids (`payload.version.behind` vs
`payload.version.ahead`). `schema` is bumped only when the document SHAPE changes — new ids appear
over time by design, and a consumer that broke on each one would be abandoned within a release.

Section 7 also carries the sensitivity/secret-scan trio from ADR 0005: `board.sensitivity.restricted`
(always a `pass`, reporting the count — holding restricted work is the field doing its job, not a
defect), `doc.sensitivity.invalid` (`warn` — the CLI handles a typo'd value as
`restricted`), and `doc.secret.detected` (the section's one `fail` — a credential pattern already in
git history, which needs redacting AND rotating, not just editing). A match on a doc whose activity
log records a `--force-secret` override for that same rule reports as `doc.secret.overridden`
(`warn`) instead: the decision is signed and auditable, so it stays visible without leaving a board
that can never come back clean.

## Configuration

**Everything about handoff is configured in one filename: `handoff.json`.** Which layer a file is
depends on _where_ it sits, not on what it is called — the same shape `AGENTS.md` already uses.
Nearest wins:

```text
env  >  <repo>/.agents/handoff.local.json  >  <repo>/.agents/handoff.json  >  <board>/handoff.json  >  built-in default
```

`<repo>/.agents/handoff.local.json` is the same scope for **one developer** — a board or section
someone keeps for themselves. It is never committed, and it carries only `board`, `group`, `handle`
and the `userLayer` opt-in: any other key is ignored, and the verifier names it
(`repo.local_config.keys`). `handle` is your own tracker login — the one piece of _identity_ this
layer may set, because it is per-machine by nature and authorises nothing: it is read only to decide
whether a handoff's `reviewer` is pointing at the person reading the session banner (ADR 0016). The CLI never searches above the repo for a
board: a board outside it is detected at setup and written into config (ADR 0010).

Environment carries **overrides** for a single run; committed files carry normal operation. The two
never collide by accident, because env names keep the `HANDOFF_` prefix (`HANDOFF_TTL_HOURS`) while
file keys are camelCase (`ttlHours`). Two overrides resolve the board and the CLI themselves and so
sit above every config layer: `HANDOFF_BOARD_PATH` (which board) and `HANDOFF_BIN` (which CLI). A
board named by either and not found is a hard error, never a silent fallback to a different board.

**`<board>/handoff.json`** is board-global — `topology`, `groups`, `groupLayout`, `ttlHours`,
`allowVerifyCmd`, `environments`, `trackers`, `trackerRules`, `parent` (the board this one is a
child of), `acceptChildren` (the cross-owner children this board accepts back), plus `repoName` on a
single-repo board only, and the tooling-owned `_generated` block (the projected repo registry and
the payload version stamp).
**`<repo>/.agents/handoff.json`** is per-consumer and written only for cross-repo installs — `repo`,
`group`, `board`. A dedicated board is read by every member repository, so no member's identity may live in
the board file; the last installer would clobber the rest. The full key table ships in the board's
own [`README.md`](scripts/payload/README.md) — JSON has no comments, so that table is the
documentation.

This used to be **five files with five names** — a board `config.json`, a generated `repos.json`, a
`.version` stamp, a repo `handoff.config.json`, and a KEY=value `config` — and nobody could answer
"where is handoff configured" without listing all of them. Every one of those is still **read**, at
lower precedence than the file that replaced it in the same directory, so an install that has never
been re-run keeps working. Re-running the installer folds each into `handoff.json` and renames the
old file to `*.superseded`: renamed, never deleted, because nothing here removes a file somebody may
have hand-edited.

Three behaviours worth knowing before you re-run the installer:

- **`ttlHours`, `environments`, `external`, `trackers`, `trackerRules`, `parent` and
  `acceptChildren` survive a re-install.** Lease policy and trust-boundary declarations are
  committed team decisions; an install must not quietly revert them. The installer owns wiring
  facts (`topology`, `groups`, `groupLayout`, `repoName`) and rewrites those every time; it leaves
  policy alone.
- **`allowVerifyCmd` does not survive.** It follows `--allow-verify-cmd` on each run, because it
  permits `release --run-verify` to execute a command from a doc — a security opt-in nobody
  re-affirmed is not one to inherit.
- **The `AGENTS.md` routing block is rewritten, not just injected.** The block declares itself
  `managed by setup-handoff — do not edit between markers`, so every run splices the current
  `assets/agents-handoff.md` over the span between the markers. Hand edits inside the markers are
  discarded, which is what the marker promises; edit the asset instead. Before payload v9 the
  installer only injected the block when it was absent, so an installed block drifted from the
  asset forever and re-running fixed nothing. Duplicated or unbalanced markers are refused rather
  than clobbered — fix those by hand.

The config is **parsed, never sourced.** A dedicated board's config file is written by every
member's installer and read by every member's hooks, so sourcing it would let one repo execute
shell in its siblings' sessions. Reading it needs `python3`; a board still on the pre-JSON shell
`config` keeps working and migrates on its next install.

## Notes

- **Fail-safe, not fail-open.** If the deny gate cannot parse a payload (python3 missing/broken),
  it **denies handoff-doc edits** with an actionable reason and never blocks ordinary files — the
  opposite of the reference's silent no-op. Combined with the install-time preflight, a broken
  enforcement surfaces instead of vanishing.
- **A board is a git repo (ADR 0002).** `--board-only` git-initialises the board it
  scaffolds — non-optionally, because the board of record holds documents that exist nowhere else,
  and one that was never a repository has no history, no blame, and no recovery. `--remote <url>`
  gives it a remote; without one it says plainly that it is versioned but still reaches one
  machine. A board with a remote commits its `.locks/` and `claim` becomes a compare-and-swap over
  `git push` — real mutual exclusion across machines, no server. A board without one keeps
  ignoring `.locks/` and touches the network on no path at all. A nested (in-repo) board is left
  alone: its history belongs to the repo containing it.
- **A dedicated board's own remote must be private (ADR 0018).** Setup refuses to scaffold or
  `--board-only` a board whose `--remote` is already public, and every `mirror` run checks the
  board's own remote alongside its trackers; a host with no visibility API warns rather than
  refuses. An in-repo board is not checked — its code repository already chose that repository's
  audience, and an open-source project's board is public by design (ADR 0013).
- **A child board narrows its parent without a role (ADR 0018).** Declare `parent` (the parent
  board's remote) by hand in the child's own committed `handoff.json` — there is no installer flag
  for it, the same as `ttlHours` or `trackers`. Work moves into a declared child freely; moving it
  back out refuses unless the target is named explicitly, even under the same owner — the one
  exception is a target with no remote, since staying on this machine widens nothing. A
  **same-owner child** needs nothing from the parent, so the parent's members never learn its name.
  A **cross-owner child** additionally needs the parent's opt-in: the parent's own `handoff.json`
  lists the child under `acceptChildren`, and a `restricted` document still never crosses even
  then. `move` enforces both halves; the verifier checks this board's own half offline.
- **A host account is recorded per developer (ADR 0018).** `handoff.local.json` may set
  `hostAccount`; `mirror` and `export --to-issue` refuse when the `gh` account currently active
  differs from it, rather than writing under whichever account happens to be signed in. It never
  defines or merges a trust boundary — that is read from the remote alone. Setup can suggest a git
  `includeIf` credential rule so the right account is picked up per directory.
- **A developer's own boards are recorded too.** `handoff.local.json` may carry a `boards` map
  (remote → local clone path) so `list` can show a cross-board wait's live status — see
  [`run-handoff`](../run-handoff/SKILL.md#the-fields-that-carry-the-graph-the-stage-and-the-evidence).
- **Self-maintaining leases.** `sessionstart` auto-reaps expired leases; `posttool-edit`
  auto-touches the current session's leases so active work never expires mid-flight. `touch`/`reap`
  remain manual escape hatches.
- **`done` is evidence-gated.** `release --status done` requires `--verified-by "<how>"` and
  refuses to trust-close. An optional `verify:` command is **never auto-run** (a cross-repo doc is
  untrusted); it runs only with `--run-verify` + the install opt-in, and only for a local doc.
- **Two invariants, ported intact.** Ownership lives only in `.locks/`; durable state only in
  frontmatter — they cannot desync. `INDEX.md` is generated and never hand-edited.
  If the repo formats markdown (prettier, dprint, a markdown linter), exclude every board doc from
  it with `.agents/handoff/**/*.md` — `**` reaches `archive/` and section subfolders, which a plain
  `*.md` misses. The CLI owns their layout: `INDEX.md`'s generated tables are unaligned, so a
  formatter rewrites them and the next `claim`/`release` regenerates them, churning the file on every
  command; and a formatter wraps a long `children:` roster onto several lines. The CLI reads a
  wrapped roster correctly, but the excluded docs stay byte-for-byte what it wrote.
- **Naming: `<id>-handoff.md`, id always lowercase kebab-case.** Every board doc file ends
  `-handoff.md` and the id is the filename stem; `handoff new`/`import` auto-append the suffix
  (idempotent) and `claim`/`release` accept the short or full id. `norm_id` is the single
  canonicalizer: it lowercases, folds every non-alphanumeric run to one `-`, trims, then appends the
  suffix — so `new "RBAC Gap"`, `new RBAC_Gap`, and `new rbac-gap` all land `rbac-gap-handoff.md`,
  and an id with nothing alphanumeric is rejected. Enforced because ids are literal-compared as
  `.locks/` directory names, as `blocked_on` references, and by the hooks' case-sensitive glob;
  unfolded casing would mean two leases on one doc. Pre-existing docs are **not** renamed —
  resolution falls back to the old spelling when only that file exists. A file is a handoff doc
  **iff** it matches `*-handoff.md` — a whitelist that replaces the old blacklist and structurally
  prevents templates/README/INDEX from leaking into the board listing.
- **Docs are committed — redaction is authored in.** Unlike a throwaway temp-dir handoff, these
  docs land in git history. The template and `handoff new`/`release` output carry a redact-secrets
  reminder (keys, passwords, PII → request via a safe channel, never paste), a `Suggested skills`
  section, and a link-don't-duplicate note. It is guidance, not a hard gate — redaction can't be
  mechanically verified.
- **Sensitivity is a handling flag, not an access control (ADR 0005).**
  `handoff new --sensitivity normal|restricted` marks a `coordination`/`orchestrator` doc that
  must never leave the board; absent reads as `normal`, and `migrate` never backfills it. `restricted` refuses `export`
  outright — a bundle refuses the whole export if the parent or any child carries it — prints a
  handling banner on `claim`, marks the session-start row, and is refused by a delegated agent's
  dispatcher. Board membership is the access boundary; the flag only changes what the tooling does
  with the document.
- **A secret scanner sits on the CLI write path, not in a pre-commit hook (ADR 0005)** — a
  pre-commit hook has nothing to attach to on a board with no repository, which is the board most
  likely to need it. `new`, `import`, `claim`, `checkpoint`, `release`, `approve`, `move`, and
  `export` all scan before writing (`export` scans the RENDERED brief and the cover of a bundle)
  and die naming the matched rule, never the value. `--force-secret "<reason>"` overrides it; the
  reason is required and recorded on the doc's Activity log. `claim`, `approve`, and the `--to` of
  `export` have no override, so reword the text there.
- **Three handoff types.** Each doc carries a `type:` — `coordination` (default; the lease-gated work
  item) or `standalone` (a self-contained reference/knowledge doc: porting guide, eval report,
  compaction brief). A **standalone** doc is **gate-exempt** — the `pretool-edit` hook allows editing
  it with no lease, `claim` refuses it, and it is listed apart from open work; retire it via `release
--status done` (no `--verified-by`). Absent `type:` means `coordination`, so legacy docs and
  existing boards are unaffected. Create with `handoff new --standalone`; bring an existing file onto
  the board with `handoff import <file>`. An **orchestrator** (`handoff new --orchestrator
--children a,b,c`) is the third type: an index over a bundle of related handoffs, also gate-exempt
  and never claimed. Its progress is **derived** from the children's own frontmatter at read time
  and never stored — a written count is stale the moment a child closes — a child naming no doc
  reads as `MISSING` rather than done, and `release --status done` refuses while any child is
  outstanding. When the last child closes `done` with its evidence, the bundle closes itself in the
  same release (ADR 0029). The bundle doc carries that derivation as a **generated `## Children` table** (one
  row per child: status, acts-next, severity, blocked-on, lease) so a fresh session can continue a
  bundle from the doc alone; it is rebuilt between `handoff:children` markers on every `index` run,
  and an existing bundle doc gains the section on the next run. `handoff children add|rm <parent>
<child>` changes the roster — the canonicalizing path, so a child cannot be recorded under a
  spelling that names no file.
- **Bundled files:** `scripts/setup-handoff.sh` (installer), `scripts/detect-handoff.sh`
  (read-only existing-install detector), `scripts/merge-hooks.py` (per-tool JSON merge,
  plus `--check` to compare a wired config against what the installer would write now),
  `scripts/splice-agents-block.py` (AGENTS.md block render + splice, shared by the installer and
  the verifier's drift check),
  `scripts/verify-setup-handoff.sh` (verifier), `scripts/payload/` (the
  `.agents/handoff/` payload: `handoff` → board root, `hooks.sh` → board `scripts/`, `README.md`),
  `assets/handoff-doc-template.md`
  - `assets/handoff-standalone-template.md` (scaffolds for `handoff new` / `new --standalone`), and
    `assets/agents-handoff.md` (the AGENTS.md routing block).
