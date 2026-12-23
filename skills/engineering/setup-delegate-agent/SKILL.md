---
name: x442-setup-delegate-agent
description: >-
  Use when a repo should be able to hand mechanical work to a cheaper agent, native or a separate
  CLI process — "set up delegation here", "wire up the local LLM for this project", or any mention
  of dispatching bulk work to a sub-agent. Detects the .agents/delegate.json cascade, installs the
  worker rules file, and only for a cli agent a bounded dispatcher with a consent gate and
  credential scanning. Renders an AGENTS.md routing block from the agents that repo permits.
  Idempotent. Chains after register-delegate-agents and before run-delegate-agent.
---

# setup-delegate-agent

Wires a repo so mechanical work can be dispatched to a cheaper agent, while this session stays on
the model you are talking to. An agent has one of two backends:

- **`native`** — an agent file the primary assistant runs itself. It needs no machine setup, so the
  suite installs on any machine that has the agent file.
- **`cli`** — a **separate CLI process**. This is the default when an agent declares no backend.

For a `cli` agent the separate process is the mechanism, not an implementation detail. An agent CLI
resolves one endpoint per process — subagent frontmatter, model pickers, and env overrides all
resolve _within_ it — so a second tier needs a second process with a different environment.

This skill installs machinery and reacts to configuration. It never invents an agent; declaring one
is [register-delegate-agents](../register-delegate-agents/SKILL.md)' job.

## Architecture

1. **The cascade** — `.agents/delegate.json` at every ancestor directory decides which agents this
   repo may use. Managed by `register-delegate-agents`.
2. **The worker rules file** (`.agents/delegate/worker.md`) and its stamp
   (`.agents/delegate/.version`) — installed for every roster and committed. Every brief names
   the file as the first file a worker reads.
3. **The routing block** in `AGENTS.md` — tells every agent in the repo what is worth delegating,
   which agents exist, and which of them are third-party. It shows a native dispatch line always.
   It shows the `delegate-run` example only when a `cli` agent resolves.

The next two parts install for every roster, with the resolver (`.agents/bin/resolve-backends.py`)
and the stamp `.agents/bin/.version`.

4. **The dispatcher** (`.agents/bin/delegate-run`) — records consent, scans for credentials, runs
   the agent headless under hard caps, and prints one line of JSON. Everything verbose stays on
   disk. It refuses a native agent with exit 77 `misrouted`, because the primary assistant runs
   that agent, not the dispatcher. Its failover ladder skips native agents. Its check mode,
   `delegate-run --check --agent NAME --task FILE`, runs only the brief checks — the
   never-delegate paths, the `sensitivity: restricted` stop and the credential scan — and
   dispatches nothing.
5. **The consent gate** — a `PreToolUse` hook. It refuses a dispatch that skipped the gate, and
   it gates reads of credential-shaped paths. On Claude Code it also watches the `Agent` tool. For
   a call to a native agent from the roster, it runs `delegate-run --check`. The check covers the
   prompt and the first four files that the prompt names. A failed check denies the call. A
   subagent outside the roster is not gated.

The last two parts install **only when a `cli` agent resolves**.

6. **The adapters** (`.agents/bin/adapters/`) and the wrapper `.agents/bin/delegate-agent` — one
   adapter per agent CLI, translating dispatch intent into that CLI's flags.
7. **The `delegate-to-agent` broker agent** (`.claude/agents/delegate-to-agent.md`) — the agent
   that runs `delegate-run` for a `cli` dispatch.

### Per-tool support

| Tool           | Consent gate wired into       | Event        |
| -------------- | ----------------------------- | ------------ |
| Claude Code    | `.claude/settings.json`       | `PreToolUse` |
| Gemini CLI     | `.gemini/settings.json`       | `BeforeTool` |
| GitHub Copilot | `.github/hooks/delegate.json` | `preToolUse` |

## Preconditions

1. The target is a git working tree.
2. `AGENTS.md` exists at its root — if not, run `initial-project` first; this skill will not
   fabricate one.
3. `python3` and `jq` are available.
4. The cascade resolves at least one agent in this scope. If it resolves none, run
   `register-delegate-agents` first — wiring a block that advertises no route, or a route that
   fails on first use, is worse than not wiring one.
5. Each native agent's agent file exists as `NAME.md` in `~/.claude/agents/` or in
   `REPO/.claude/agents/`. If one is missing, setup stops with exit 78 and names the file. Create
   the file, then run setup again.

If any fails, report it and stop. Do not partially apply.

## Prerequisites & platform support

**`trivy` is required at dispatch time, for every agent.** Credential scanning is fail-closed: a
scanner that cannot run is indistinguishable from a clean scan, and that is exactly the case that
leaks. Without it every `delegate-run` dispatch refuses, and the gate denies every native dispatch.

```bash
brew install trivy
```

GNU `timeout` is used when present and a pure-bash watchdog otherwise, so coreutils is **not**
required. Everything targets bash 3.2, which is what macOS ships.

## Procedure

`$SKILL` is this skill's directory; `$REPO` is the target repo root.

### 1. Resolve the repo root

```bash
REPO="$(git rev-parse --show-toplevel)"
```

### 2. See what this repo may use

```bash
python3 "$SKILL/scripts/manifest/resolve.py" --scope "$REPO" \
  | jq '{primary, default, agents: [.agents[] | {name, backend, adapter, agent_file, party}], errors}'
```

If it resolves nothing, stop and run `register-delegate-agents`.

### 3. Tell the user the party classes before applying

**Name every third-party agent and wait.** A third-party agent means source code reaches someone
who cannot already see it. That single fact inverts what the routing block says about sensitive
work, so it is not a detail to apply silently. A native agent is always same-party, because the
primary assistant runs it.

### 4. Apply

```bash
bash "$SKILL/scripts/setup-delegate-agent.sh" "$REPO" --tools claude
```

`--tools` takes a comma-separated list (`claude,gemini,copilot`). Add `--dry-run` first to see what
would be wired without touching anything. A native agent is a Claude Code agent file, so only the
Claude gate watches the `Agent` tool.

Setup also writes `.agents/delegate/*` to `.gitignore`, with the two committed files
(`worker.md` and `.version`) re-included. An older install wrote the line `.agents/delegate/`.
Setup rewrites that line, because it would still exclude both files.

When git ignores `.agents/bin/`, as the common `[Bb]in` rule does, setup adds `!.agents/bin/`.
Commit that folder. The hook is committed, so a clone without the folder has a hook and no gate.

### 5. Verify it fires

```bash
bash "$SKILL/scripts/verify-delegate-agent.sh" "$REPO"
```

Healthy result is **0 failed**. The verifier is read-only: it exercises the consent gate with
synthetic input and resolves the cascade, but never dispatches and never contacts a backend. If
anything reports `[FAIL]`, surface it and stop.

### 6. Report

Say plainly which agents are permitted, with the backend of each, **which are third-party**, whether
`trivy` is present (when a `cli` agent resolves), and which tools got the consent hook.

## The credential rule, and its honest limits

Two boundaries are enforced, and they are not equally strong:

- **Into a sub-agent — enforced.** The brief is scanned before dispatch, credential-shaped
  variables are stripped from the child environment, and never-delegate paths are refused
  regardless of approval.
- **Back from a sub-agent — enforced.** The raw result is scanned before any of it reaches the
  orchestrator's context.
- **Inside your own session — prevention only.** A tool result enters the transcript _before_ any
  hook runs, and that transcript persists to disk. Nothing can redact it afterwards, so the gate
  asks before a credential read rather than cleaning up after one.

What this delivers, stated exactly: _secrets are never passed to a sub-agent, sub-agent output is
scanned before it enters context, and known-secret-path reads are gated in the main session. A
command can still print one by accident — and if it does, it is on disk permanently._

## Notes

- **Idempotent.** Every file is byte-compared before writing, so a second run leaves `git status`
  clean. Re-running after the roster changes rewrites the managed block in place. The block and the
  settings file are compared by content, so a formatter that aligns the table causes no rewrite.
- **Path rules are a pre-filter, not a classifier.** `neverDelegate` catches the obvious reach for
  a known credential file. A pattern is matched anywhere in the text. Two things do not count: code
  such as `process.env`, and a folder name such as `secrets` as a plain word. A path character, a
  quote or a command such as `cd` beside the word makes it count. Another command, such as
  `tar czf x.tgz secrets`, still passes. Content scanning is the real check, and even that has gaps —
  trivy's default ruleset does not flag bare AWS access-key pairs.
- **Detection converges on the shared engine.** Where `secret-scan` resolves through the
  `.claude` cascade, the gate uses it and sees file contents; where it does not, the gate falls
  back to its own path regex and says so in every decision. That regex is a floor, not a
  classifier — it required a credential extension to be preceded by a slash or a space, so
  `staging.env` walked past it, and it never opened a file at all.
- **Own-session reads belong to the secret guard, when one can run.** The guard rewrites a
  credential read into a masked one, so nothing reaches the transcript and there is nothing to
  consent to; asking on top would outrank its `allow` and undo the masking. The gate stands down
  only when the engine is present **and** `python3` is available — the guard is a Python script
  too, and deferring to one that cannot run would leave the read guarded by nobody.
- **The consent gate is cooperative, not a sandbox.** It raises skipping the assessment from an
  omission to a deliberate act. The real boundary is the tool allowlist and the worktree. It denies
  a command that runs the wrapper, not one that only names the file, such as `grep` or `git add`.
  It reads every line of a command. It skips a comment, and the body of a here-document that no
  shell reads.
- **Without `python3` the gate degrades; it does not surrender.** It falls back to a raw-text scan
  of the payload — coarser, because nothing separates a command from a description without a JSON
  parser — and every decision it reaches says it is degraded. It used to `exit 0` on a missing
  interpreter, dropping the never-delegate paths, the credential checks and the consent
  requirement in one line, for a check that is a pure-bash path regex and never needed one.
- **Adapters never read a credential.** Whatever the CLI already uses is that CLI's business.
- **A native-only install has no cli machinery.** It carries `.agents/delegate/worker.md`, its
  `.version` stamp, the `AGENTS.md` block, the consent gate, `delegate-run` and the resolver. It
  has no adapters, no wrapper and no broker. A second run leaves `git status` clean, as it does for
  a `cli` install.
- **The native gate checks text, not intent.** It reads the prompt and the first four files the
  prompt names, up to 1 MB each. The credential scan and the restricted stop read all of that
  text. The never-delegate floor reads only the prompt, the named paths and the named `.md` files.
  A source file that reads `process.env` is not a brief. `AGENTS.md` is not a brief either: its
  delegation block lists the never-delegate paths. Write a brief passed by path as `.md`: a
  `.txt` or `.yaml` brief gets the credential scan but not the never-delegate floor.
- **What the native gate does not see.** A fifth named file, a path with a space, and a file named
  only inside another file are not read. A follow-up message to a running agent is not checked. An
  agent the cascade does not resolve in this scope is not gated. Without `python3` the gate cannot
  tell agents apart, so it asks on every `Agent` call. It cannot enforce an allowlist either: the
  agent file's tool list is the allowlist.
- Bundled files: `scripts/setup-delegate-agent.sh`, `scripts/verify-delegate-agent.sh`,
  `scripts/merge-consent-hook.py` (the settings-file merge, `--selftest`-able),
  `scripts/manifest/{resolve.py,splice.py}`,
  `scripts/payload/{delegate-agent,delegate-run,consent-gate.sh}`,
  `scripts/payload/adapters/{claude,codex,copilot,gemini}.sh`,
  `assets/{agents-delegate.md,delegate-to-agent.md,worker.md}`, `references/backend-shims.md`.

Day-to-day discipline lives in [run-delegate-agent](../run-delegate-agent/SKILL.md).
