---
name: x442-setup-graph-hooks
description: >-
  Use immediately after initial-project on a new repo, or whenever the user mentions a code
  knowledge graph, graph hooks, code-review-graph, graphify, smart-grep, or blast-radius/impact
  analysis — anything about agents querying a graph instead of grepping/re-reading files. Wires
  self-updating, tool-generic graph hooks (Claude Code, GitHub Copilot, Antigravity, legacy Gemini
  CLI, plus a git post-commit refresh) and a routing block in AGENTS.md, then verifies they fire. Idempotent and
  safe on any repo, with or without the tools installed.
---

# setup-graph-hooks

Sets up the self-updating knowledge-graph layer for **every AI tool the repo uses**, and
registers the routing rules in `AGENTS.md` so each agent prefers graph queries over grep.
Runs as the second step of repo onboarding, right after `initial-project` has created the
canonical `AGENTS.md`.

Everything here is idempotent and degrades gracefully: every hook silently no-ops when a tool
or graph is absent, so it is safe on any repo, with or without the tools installed yet.

## Architecture: three layers

1. **Universal (tool-agnostic, always installed).** A git `post-commit` graph refresh, the
   `.code-review-graphignore` / `.graphifyignore` files (plus a marked Unity block on a Unity
   project, below), `.gitignore` entries, and the routing block (between `<!-- graph-hooks:begin` and `<!-- graph-hooks:end -->`) appended to
   `AGENTS.md`. Because every tool's entry
   file `@AGENTS.md`-imports (set up by `initial-project`), the routing block reaches all
   tools with no per-tool edit.
2. **Shared behavior cores (one source of truth).** The behaviors live once, protocol-free, under
   `.graph-hooks/core/`:
   - `steer.py` — steer grep/find to the graph, and prefer graph tools over reading source.
   - `session-context.sh` — inject a query cheatsheet.
   - `graph-refresh.sh` — the incremental `update`, repo-global-locked.
   - `cross-repo-scope.sh` — which sibling repos this repo may read. It is silent unless
     [`register-cross-repo-graph`](../register-cross-repo-graph/SKILL.md) has run, so the others need
     no feature flag.

   A single `.graph-hooks/hook.sh --tool <t> --kind <k>` dispatcher runs them. The pre-tool kinds fire
   on every tool call, so `hook.py` answers them in one process
   ([ADR 0051](../../../docs/adr/0051-the-graph-hooks-run-in-one-python-process.md)).
   `core/extract.py` and `core/emit.py` hold the entire per-tool stdin/stdout protocol table.

3. **Per-tool hook config.** For each chosen tool, `config/render.py` emits that tool's native
   hook config and the installer merges it in (replacing only the hooks subtree, never
   clobbering user keys). Only the **primary** tool gets the end-of-turn refresh.

```mermaid
flowchart TD
    subgraph l3["3. Per-tool hook config"]
        CC[".claude/settings.json"]
        GEM[".gemini/settings.json"]
        COP[".github/hooks/graph.json"]
    end

    subgraph l2["2. Shared behavior cores"]
        D["hook.sh --tool &lt;t&gt; --kind &lt;k&gt;<br/>(the one dispatcher)"]
        X["extract.py / emit.py<br/>(per-tool stdin/stdout protocol)"]
        C["core/: steer<br/>session-context · graph-refresh<br/>cross-repo-scope"]
    end

    subgraph l1["1. Universal (always installed)"]
        AG["graph-hooks block<br/>in AGENTS.md"]
        PC(["git post-commit"])
        IG[".code-review-graphignore<br/>.graphifyignore"]
    end

    CC --> D
    GEM --> D
    COP --> D
    D --> X
    X --> C
    C --> ART[("graph.db<br/>graph.json")]
    PC --> ART
    AG -.->|"routes the agent to the graph"| C
    IG -.->|"scopes what gets indexed"| ART
```

The point of the middle layer is that a behavior is written **once**. Adding a fourth tool means a
new row in the protocol table and a new config renderer — never a fourth copy of the grep steer. Only
one tool is named `--primary`, so N wired tools still produce exactly one refresh per turn.

### Per-tool support

| Tool                | Config file                | Pre-tool event         | Session event  | End-of-turn  | Deny shape                  |
| ------------------- | -------------------------- | ---------------------- | -------------- | ------------ | --------------------------- |
| Claude Code         | `.claude/settings.json`    | `PreToolUse` (matcher) | `SessionStart` | `Stop`       | `permissionDecision:"deny"` |
| Gemini CLI (legacy) | `.gemini/settings.json`    | `BeforeTool` (regex)   | `SessionStart` | `AfterAgent` | `decision:"deny"`           |
| GitHub Copilot      | `.github/hooks/graph.json` | `preToolUse`           | `sessionStart` | `agentStop`  | `permissionDecision:"deny"` |
| Antigravity         | `.agents/hooks.json`       | `PreToolUse` (regex)   | `SessionStart` | `Stop`       | `decision:"deny"`           |

Sources: [Claude Code hooks](https://code.claude.com/docs/en/hooks.md),
[Gemini CLI hooks reference](https://github.com/google-gemini/gemini-cli/blob/main/docs/hooks/reference.md),
[GitHub Copilot hooks reference](https://docs.github.com/en/copilot/reference/hooks-reference),
[Antigravity hooks](https://antigravity.google/docs/hooks).

**Antigravity uses named hooks.** `.agents/hooks.json` is an object of named hooks; this skill owns
the one named `graph-hooks` and carries every other key through, including setup-handoff's
`handoff` entry and any of your own. The hook runs with `.agents/` as its working directory, so each
command starts with `cd ..`. The shell steer matches `run_command`. The pre-tool event has no
context channel, so advice there is dropped and only a deny is shown. For that reason there is no
read steer on Antigravity, because the read nudge is advice only. The session context arrives
through `injectSteps`. The contract was checked
against `agy` 1.4.7 (its embedded hooks reference and a live run, 2026-12-08). The live run did not reach every part of it; [ADR 0032](../../../docs/adr/0032-antigravity-replaces-gemini-cli-as-the-third-tool.md) lists
the gaps (`ask` with nobody to answer, `injectSteps` reaching the model, the `edit_file` argument
names). An
`.agents/hooks.json.example` left by an older install is stale: the verifier warns, and you can
remove it. A top-level `"hooks"` key in that file is the Claude shape, which Antigravity reads as
one hook named `hooks`; the verifier warns about it too.

**Gemini CLI is legacy** ([ADR 0032](../../../docs/adr/0032-antigravity-replaces-gemini-cli-as-the-third-tool.md)).
Consumer Gemini CLI no longer serves requests, and Antigravity replaces it. The Gemini wiring stays
and still works for the tiers that run it, but the installer warns whenever a run wires gemini or
finds a `.gemini/` folder, and the verifier reports `gemini.legacy` when gemini is wired. To switch,
re-run with `--tools antigravity` in place of `gemini`; remove the Gemini wiring when you are ready.

### VS Code chat and the Copilot surfaces

Each surface reads a different set of hook files. This is what each one runs once this skill has
wired Claude and Copilot
([ADR 0024](../../../docs/adr/0024-vs-code-runs-the-claude-format-hooks-when-a-repo-wires-claude.md)):

| Surface             | Runs                                                                                                                     |
| ------------------- | ------------------------------------------------------------------------------------------------------------------------ |
| Claude Code         | `.claude/settings.json`                                                                                                  |
| VS Code chat        | The same Claude-format file. The installer sets `chat.useClaudeHooks` and switches `.github/hooks/graph.json` off there. |
| Copilot CLI         | Both files. It merges them, so each hook fires twice. A deny still blocks.                                               |
| Copilot cloud agent | `.github/hooks/graph.json`, the only file it reads                                                                       |
| Copilot code review | No hooks. It reads `AGENTS.md` and `CLAUDE.md`, which carry the routing block.                                           |

- **The switch is written to `.vscode/settings.json` and touches only `.github/hooks/graph.json`'s own entry**, so
  another skill's Copilot file is never switched off. It is switched off only while Copilot is not the primary refresh owner. With Copilot as primary, `graph.json` carries the end-of-turn refresh and stays on.
- **`.vscode/settings.json` with comments is never rewritten.** The installer prints the two
  settings to add by hand, and the verifier warns `vscode.unreadable`.
- **The verifier fails `vscode.copilot_off_uncovered`** when `.github/hooks/graph.json` is switched off in VS Code but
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

Beyond the two preconditions above (`AGENTS.md` at root, and a git working tree), the installer,
verifier, and hooks need:

- **Hard runtime:** `bash`, `python3` (stdlib only — `json`, `sqlite3`, `argparse`; 3.7+ for
  `subprocess.run(capture_output=True)`), and `git`. The graph read path uses `sqlite3` with FTS5
  when available and falls back to `LIKE` otherwise. No `node` or `jq` (husky is only _detected_, never executed).
- **Optional graph tools — dormant until built, never required to install the hooks:**
  `uv tool install code-review-graph` (MCP tools + graph search), and `uv tool install graphifyy` (note
  the double `y`: the PyPI package is `graphifyy`, the installed command is `graphify`). Every hook
  `command -v`-checks its tool and silently no-ops when absent. Vector embeddings are a separate
  opt-in tier — see step 8; nothing here installs PyTorch.
- **Platform — macOS and Linux are first-class**, with the cross-platform differences already
  shimmed in the scripts: `md5sum || md5` for key hashing, a `mkdir`-based lock instead of `flock`
  (macOS ships no `flock`), `timeout || gtimeout ||` uncapped for the commit-time cap, and a
  `uname -s`-branched resource guard (`nproc`/`/proc` on Linux, `sysctl` on Darwin).
- **Windows is supported via WSL only** — everything is bash + POSIX sh + `python3` with no
  PowerShell/cmd path. Under WSL: keep the repo on the **Linux filesystem** (a `/mnt/c` mount can
  drop the hook exec bit — which the verifier reports as a _warning_, not a failure — and hurts
  build speed), and ensure the shipped `.sh`/`.py` files check out with **LF** endings so the
  `#!/usr/bin/env bash` shebangs are not broken by CRLF (the repo's `.gitattributes` enforces
  this). The `post-commit` hook's `disown` is a guarded no-op under dash `/bin/sh`.

## Procedure

`$SKILL_DIR` is this skill's folder; `$REPO` is the target repo root.

### 1. Resolve the repo root

```bash
REPO="$(git rev-parse --show-toplevel)"
```

### 2. Detect which tools the repo uses, and ask which to wire

Mirror `initial-project`. Detect by marker — Claude (`.claude/`, `CLAUDE.md`), Gemini
(`.gemini/`, `GEMINI.md`), Copilot (`.github/copilot-instructions.md`), Antigravity
(`ANTIGRAVITY.md`, `.antigravity/`, `.agents/`). Present all four with `AskUserQuestion`
(`multiSelect: true`), pre-selecting the detected ones. The universal layer installs regardless
of the choice.

### 3. Pick the primary refresh owner

If more than one tool is chosen, ask (`AskUserQuestion`, single-select) which **one** tool owns
the per-turn graph refresh — `code-review-graph update`. Pre-select the
most-used / first-detected tool, and include a _"None — refresh only on git commit"_ option.
Only that tool gets the end-of-turn hook; the rest get the cheap read-side hooks. This is what
keeps N wired tools from triggering N graph builds. (`graphify` is not part of this choice — it
runs single-owner from the git `post-commit` hook.)

### 4. Wire the files

```bash
bash "$SKILL_DIR/scripts/setup-graph-hooks.sh" "$REPO" \
  --tools <comma-list-of-chosen-tools> --primary <chosen-primary-or-none>
```

This installs the universal layer + `.graph-hooks/` cores, then renders and merges each chosen
tool's native hook config. Re-running with a different `--primary` moves ownership idempotently
(drops the old owner's end-of-turn hook) without disturbing the read-side hooks.

Claude's hooks go into the committed `.claude/settings.json`, so every teammate gets them, in
Claude Code and in VS Code chat. An older install kept them in `.claude/settings.local.json` or
`.claude/settings.example.json`. A re-run moves them out of those files, leaving a developer's own
hooks in place. When Claude is wired, the installer also writes the VS Code switch described in
[VS Code chat and the Copilot surfaces](#vs-code-chat-and-the-copilot-surfaces).

### 5. Inject or refresh the AGENTS.md routing block (idempotent)

Append the block when it is absent; **replace it in place when it is already there**. An
append-only guard strands every repo that installed an earlier revision on stale routing — the
verifier can only warn about it, and re-running the skill would never fix it.

```bash
python3 "$SKILL_DIR/scripts/splice-agents-block.py" \
  --file "$REPO/AGENTS.md" --block "$SKILL_DIR/assets/agents-knowledge-graph.md"
```

Only the span between the markers is managed; anything the repo added before or after it
survives — including a **sibling skill's managed block** directly below, which keeps the blank
line separating the two. A second run with no upstream change writes nothing, which is what the
`all-wired` harness fixture asserts.

This is a script rather than an inline heredoc on purpose: prose the agent executes cannot be unit
tested, and the inline version had silently diverged from the three sibling splices in this suite —
it dropped the blank line between its block and setup-handoff's, so no repo wired for both was ever
byte-stable across a re-run. `python3 "$SKILL_DIR/scripts/splice-agents-block.py" --selftest`
asserts those whitespace invariants directly.

### 6. Verify it fires

```bash
bash "$SKILL_DIR/scripts/verify-graph-hooks.sh" "$REPO"
```

Healthy result is **0 failed** (warnings just mean a tool/graph isn't built yet). The verifier
discovers the wired tools, fires the shared dispatcher with each tool's stdin shape, asserts the
single-owner invariant, and smoke-tests the refresh lock. If anything reports `[FAIL]`, surface
it and stop — or hand off to [`repair-graph-hooks`](../repair-graph-hooks/SKILL.md), which
diagnoses and fixes wiring/graph-state drift (and smoke-tests that the graph tools actually run).

### 7. Build the graph (only if a tool is installed)

Do not auto-run heavy builds. Offer the one-time commands and run them only if the user agrees.

**Scope `code-review-graph install` to the tools chosen in step 2, and let it register the MCP
server only.** Bare `code-review-graph install` defaults to `--platform all` and writes far more
than MCP config: it configures every platform it detects _or_ can create a file for (Codex, Cursor,
Windsurf, Continue, OpenCode, Kiro, Qoder, CodeBuddy, …), injects its own instruction block into
`CLAUDE.md` / `AGENTS.md` / `GEMINI.md` and creates rule files for tools this repo does not use
(`.cursorrules`, `.windsurfrules`, `QODER.md`, `CODEBUDDY.md`, `.kiro/steering/`), generates four
`.claude/skills/` skills, and merges **its own hooks** into `.claude/settings.json` alongside a git
`pre-commit` hook. Those hooks are a second refresh owner — the exact duplicate-rebuild problem
step 3's single-owner rule exists to prevent — and its instructions compete with the block step 5
manages.

`--platform` takes one value and is not repeatable, so run it once per chosen tool:

| Chosen in step 2 | `--platform` value |
| ---------------- | ------------------ |
| Claude Code      | `claude-code`      |
| Gemini CLI       | `gemini-cli`       |
| GitHub Copilot   | `copilot`          |
| Antigravity      | `antigravity`      |

```bash
# CRG (recommended): MCP tools + graph search. One call per chosen tool, MCP config only.
for p in <platform-values-for-the-tools-chosen-in-step-2>; do
  code-review-graph install --platform "$p" --no-hooks --no-instructions --no-skills
done
python3 .graph-hooks/portable-mcp.py # strip the machine-local cwd install just wrote
code-review-graph build
# graphify (optional): CLI exploration — builds the initial graph
graphify update .
```

Why each opt-out:

- `--no-hooks` — step 4 owns the hooks and step 3 owns the single refresh owner.
- `--no-instructions` — step 5 owns the `AGENTS.md` routing block.
- `--no-skills` — the generated `explore-codebase` skill routes to `get_architecture_overview_tool`,
  which the routing block explicitly rules out in favour of `list_communities_tool`.

**Always follow `install` with `portable-mcp.py`.** CRG writes the absolute repo root as the
server's `cwd` into `.mcp.json`, `.gemini/settings.json`, and `.vscode/mcp.json` — repo files that
get committed — so the first commit publishes this machine's home directory and points every
teammate's server at a path they do not have. The key is not needed: `code-review-graph serve`
finds the repo by walking up from the directory the client launched it in. The script drops `cwd`
from the `code-review-graph` entry (`${workspaceFolder}` in `.vscode/mcp.json`, the editor's
portable spelling), replaces an absolute-interpreter `command` with the `code-review-graph` console
script, and touches no other server. The installer also runs it on every re-run, and
`verify-graph-hooks.sh` reports any leftover as the `mcp.portable` warning — for files git would
commit only.

Preview with `--dry-run` before running: it lists every platform config the invocation would touch,
so you can confirm nothing outside the chosen tools appears. One caveat — CRG prints its
"Graph instructions will be injected into:" preview _before_ it honours `--no-instructions`, so
that list still shows under `--dry-run`. A real run prints
`Skipped instruction injection (--no-instructions)` and writes none of them.

Build graphify's graph only; do **not** add `graphify hook install`. The `post-commit` hook this
skill installs already backgrounds `graphify update .` on every commit, so graphify's own hook would
be a second, redundant refresh owner — the exact duplicate-rebuild problem the single-owner rule
exists to prevent.

If neither is installed, tell the user the hooks are wired and dormant, and give the install
commands: `uv tool install code-review-graph` and `uv tool install graphifyy` (note the double `y` —
the PyPI package is `graphifyy`, but the command it installs is `graphify`).

### 8. Offer semantic search (enabling is optional — surfacing the choice is not)

A built graph answers `semantic_search_nodes_tool` in **keyword mode** — CRG's `semantic_search`
falls back to a name search when the embeddings table is empty. Vector search is a quality
upgrade, not a requirement, and enabling it costs either a PyTorch install or a resident Ollama
model. Both are too machine-specific to choose for the user.

**You MUST surface this choice to the user.** What is optional is _enabling_ embeddings, not
_asking_: never let this step collapse into an unmentioned optional note. The one time you skip
the ask is when a provider is already configured (see below).

Do not run the interactive menu — it expects a TTY. Read the machine's state, then ask:

```bash
bash "$SKILL_DIR/scripts/setup-embeddings.sh" --list
# endpoint=<base> flavor=ollama|lmstudio|openai models=<embedding-capable only>   (one line per
#                                                                                 reachable server)
# sentence_transformers=yes|no  current=<provider>
```

If `--list` reports `current=<a real provider>` (anything other than `off` or empty), embeddings
are already enabled — report that and skip the offer. This is a correct no-op, not the step
silently failing to prompt.

Offer with `AskUserQuestion` (Claude Code). Where no interactive-question tool is available
(another harness, or a non-TTY run), do **not** skip silently — print the `--list` state and the
three `--provider` commands below and tell the user keyword mode stays in effect until they run
one, mirroring the installer and `verify-graph-hooks.sh` ("keyword mode … optional;
./setup-embeddings.sh to enable"). State the trade honestly rather than steering by install size:

- **Local provider** — the default choice, and the only one that works with no further wiring:
  CRG's own default provider is `local`, so the MCP server reads the vectors as-is. Costs ~2 GB
  of PyTorch plus a one-time ~90 MB model fetch. No daemon needed. Only uv's install of
  `code-review-graph` counts. The script refuses a pip or pipx copy that comes first on `PATH`, even
  when that copy already has `sentence-transformers`.
- **A model server — Ollama, LM Studio, or any OpenAI-compatible endpoint.** `--list` probes
  `:11434` and `:1234` and reports each reachable server with the models it can actually embed
  with, so offer those by name rather than asking which product they run. Skips the PyTorch
  install, but the vectors are only readable if the MCP server gets `CRG_OPENAI_*` in its
  environment **and** every call pins `provider="openai", model=<name>`. The script wires the
  first into `.mcp.json` and `.vscode/mcp.json` (localhost only) and prints the second. Say this
  before they choose.
- **Keyword mode** — always a valid answer; the user can choose to stay in keyword mode.

CRG also ships providers this skill deliberately does **not** drive — `google`, `minimax`,
`voyage`. They are reached by setting `CRG_EMBEDDING_PROVIDER` and that vendor's key yourself, not
from this menu. The skill still recognises them: `embed-provider.sh` resolves whatever name is set
and `embed-health.sh` checks that the MCP read path carries the credential they need. Driving them
would mean owning a credential-prompt flow per vendor and re-drifting every time upstream adds
one — recognise and check, never drive.

**Nothing is inferred from a bare cloud API key.** A `GOOGLE_API_KEY` sitting in the environment
for some unrelated service selects nothing: CRG requires explicit opt-in for its cloud providers
and warns about source egress before using one, and the refresh hook discards that warning, so
inference here would spend someone's key and ship their code with no way to notice. The only thing
inferred is a complete `CRG_OPENAI_*` trio, which is config this skill wrote.

Apply the answer non-interactively, then let the hooks keep it fresh:

```bash
bash "$SKILL_DIR/scripts/setup-embeddings.sh" --provider ollama --model qwen3-embedding
bash "$SKILL_DIR/scripts/setup-embeddings.sh" --provider lmstudio # auto-detects :1234
bash "$SKILL_DIR/scripts/setup-embeddings.sh" --provider openai --base-url http://host:port
bash "$SKILL_DIR/scripts/setup-embeddings.sh" --provider local
bash "$SKILL_DIR/scripts/setup-embeddings.sh" --provider off # back to keyword mode
```

Flavor is taken from what answers the probe, never from the port's reputation: LM Studio ships an
Ollama-compatible `/api/tags` shim that returns an empty model list, so a detector that asks it
first reports LM Studio as an Ollama with no models. `/api/v0/models` (LM Studio only) is asked
first for exactly that reason.

Once a backend is configured, `core/embed-health.sh` keeps checking that it still holds — the
write path, the index, and the MCP read path have to agree, and every way they can diverge is
silent. `verify-graph-hooks.sh` renders its findings as `[warn]` lines and the session-start hook
renders the same findings as a notice naming `.graph-hooks/setup-embeddings.sh`. Neither repairs
anything on its own: switching backends re-embeds every node, which is the user's call.

The choice is written to `.code-review-graph/embed.env` — repo-local, not shell-local, because a
commit from a GUI git client inherits no shell rc and would otherwise stop refreshing vectors.

Switching provider or model **clears the existing vectors first**, then re-embeds every node.
CRG converges on its own when a switch completes, but it autocommits per row, so an interrupted
switch would otherwise leave two embedders in one table — and mixed vector families degrade every
later search silently. `verify-graph-hooks.sh` FAILs on that state; clearing first means an
interrupted run lands on a partial index, which it reports honestly instead.

**Ollama users — model residency is a server setting, not something this skill can wire.** Each
embed run reloads `qwen3-embedding` (~12 GB) if Ollama has already unloaded it; the default idle
timeout is 5 minutes. `OLLAMA_KEEP_ALIVE` is read by `ollama serve`, **not** by the client, and
CRG never sends a per-request `keep_alive` (Ollama's OpenAI-compatible `/v1/embeddings` ignores
the field anyway). So writing it into `embed.env` would be a no-op that looks like a fix. If
reload cost is a problem, tell the user to set it on the daemon itself — e.g.
`launchctl setenv OLLAMA_KEEP_ALIVE 30m` before restarting Ollama on macOS, or the equivalent
`Environment=` line in the systemd unit — and change nothing in the repo.

### 9. Report

Summarize: tools wired, primary refresh owner, AGENTS.md updated (yes/no), verifier summary
line, and the exact next command the user still needs to run. Keep it short.

## Cross-repo read-only access (optional)

By design each repo owns its **own** graph and refreshes it via its **own** hooks — CRG writes
`<repo>/.code-review-graph/graph.db`, graphify writes `<repo>/graphify-out/graph.json`. Nothing
here shares a graph across folders, so a session that needs a symbol in _another_ repo (a frontend
agent resolving a backend type) otherwise falls back to grep across that tree — the token cost this
layer exists to avoid.

To give one repo **read-only** access to another's graph — keeping every graph single-writer (its
own hooks) and many-reader — use [`register-cross-repo-graph`](../register-cross-repo-graph/SKILL.md).
You declare the sibling repos in a per-project `.graph-repos.json` (a user → repo → subdirectory
cascade, like `AGENTS.md` itself); it then registers them for CRG's `cross_repo_search_tool`, builds
a per-project merged graphify graph, and records the in-scope list in `AGENTS.md` so agents actually
query it instead of grepping.

## Notes

- **Unity projects get a second ignore block.** When the repo has
  `ProjectSettings/ProjectVersion.txt` and `Assets/`, the installer appends
  `scripts/graphignore-unity` to both graph ignore files, once, even to a customized file: it is
  additive, and its first line is the marker a re-run looks for. It excludes `Library/`, `Temp/`,
  `Obj/`, `Build(s)/`, `Logs/`, `UserSettings/`, and the generated `*.csproj` / `*.sln` / `*.slnx`.
  A committed repo with a Unity `.gitignore` already skips these, since code-review-graph reads
  only `git ls-files` and graphify merges `.gitignore`. The block matters before the first commit,
  when code-review-graph finds nothing tracked and walks the whole tree (`Library/PackageCache`
  alone holds thousands of package `.cs` files), and on a thin `.gitignore`. The patterns are
  anchored, so `Assets/Build/` stays indexed, and each case spelling is listed literally:
  code-review-graph compares directory patterns as literal segments, so `/[Ll]ibrary/` never
  matches there. The verifier warns `graphignore.unity` when either file lacks it.
- **One refresh owner.** The refresh is duplication-sensitive — if every wired tool ran it, N
  tools (or two concurrent sessions) would trigger N redundant builds. Only the `--primary`
  tool's end-of-turn hook runs it, and `graph-refresh.sh` additionally takes a repo-global lock
  (`mkdir`-based — portable; macOS has no `flock`) so a stray concurrent refresh no-ops instead
  of racing the update.
- **Shared core, thin adapters.** Behavior lives once in `core/*`; the per-tool protocol table
  lives once in `core/extract.py` (stdin field names) + `core/emit.py` (stdout JSON shape) and
  `config/render.py` (config shape). The `hook.sh` dispatcher and the Copilot wrappers are thin
  glue. Adding a tool means adding a row to those three tables, not copying scripts.
- **Copilot caveat.** Copilot's `.github/hooks/*.json` runs in both its cloud agent (where no
  local graph exists, so the hook safely no-ops) and local agent sessions (where it steers, as
  for the other tools). Its command hooks take a script PATH, so `.graph-hooks/copilot/*.sh`
  wrappers delegate to the dispatcher.
- **Claude de-duplication.** Claude Code merges hooks across user/project/local scopes and
  de-dupes identical command strings. The dispatcher command string is byte-stable and resolves
  repo-first then `$HOME`, so a home install and a repo install collapse to a single fire that
  runs the repo copy. Keep the wrapper stable across versions.
- **Embeddings are opt-in, and the refresh knows it.** `core/embed-provider.sh` resolves the
  configured provider — `embed.env`, then a cloud env var, then the provider already recorded in
  the `embeddings` table — and prints nothing when there is none, so the refresh skips `embed`
  entirely. Without that gate every turn on a keyword-mode repo spawned a
  `code-review-graph embed` that fails (`ERROR: the local embedding provider needs
sentence-transformers`) into `/dev/null`, after paying a torch import to discover it had
  nothing to do. The probe reads the DB with `sqlite3`, so it never imports torch itself.
- **Auto-keep-fresh, with one asymmetry.** A repo already embedded with the `local` provider
  refreshes with no config at all. A cloud or Ollama provider cannot: CRG raises `ValueError`
  unless `CRG_OPENAI_*` is in the environment, so those need `embed.env`. The verifier warns when
  vectors exist that nothing can refresh.
- **Bundled files:** `scripts/setup-graph-hooks.sh` (installer), `scripts/setup-embeddings.sh`
  (opt-in semantic search), `scripts/verify-graph-hooks.sh` (verifier), `scripts/post-commit`
  (git refresh), `scripts/graphignore` (ignore template), `scripts/graphignore-unity` (the Unity
  block), `scripts/config/{render,merge}.py`
  (per-tool config + JSON merge), and `scripts/graph-hooks/` (the `.graph-hooks/` payload:
  `hook.sh`, `core/`, `copilot/`). `assets/agents-knowledge-graph.md` is the canonical AGENTS.md
  routing block.
