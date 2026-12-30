# How the graph tools work during development

This repo carries a **self-updating code knowledge graph** so AI assistants answer code
questions by querying a structural index instead of grepping and re-reading source files.
Two tools back that index, and a layer of hooks keeps them fresh and steers every agent
toward them. This document explains what happens while you (and the assistant) actually
work — what fires, when, and how to get out of the way when you need to.

The graph layer is installed and maintained by a small family of skills; this doc is the
**runtime view** of what they wire up:

| Skill                                                                                   | Role                                                                                                                                                           |
| --------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [`setup-graph-hooks`](../skills/engineering/setup-graph-hooks/SKILL.md)                 | Wire the hooks, routing block, and refresh — first-time setup.                                                                                                 |
| [`repair-graph-hooks`](../skills/engineering/repair-graph-hooks/SKILL.md)               | Diagnose and fix a broken/stale/drifted graph layer after a `verify` `[FAIL]` or misbehaving tools.                                                            |
| [`register-cross-repo-graph`](../skills/engineering/register-cross-repo-graph/SKILL.md) | Declare sibling repos in a committed `.graph-repos.json` cascade, then sync: read-only access to their graphs, with the in-scope list recorded in `AGENTS.md`. |

## The two tools

|                 | **code-review-graph (CRG)**                                     | **graphify**                                                 |
| --------------- | --------------------------------------------------------------- | ------------------------------------------------------------ |
| Surface         | MCP tools (`semantic_search_nodes_tool`, `query_graph_tool`, …) | CLI (`graphify query/path/explain`)                          |
| Artifact        | `.code-review-graph/graph.db` (SQLite + FTS5)                   | `graphify-out/graph.json`                                    |
| Best at         | symbol search, impact/blast-radius, review context              | neighborhood exploration, shortest path A→B, concept explain |
| Refresh trigger | primary tool's end-of-turn hook **+** git `post-commit`         | git `post-commit` (single owner)                             |
| Role in routing | targeted lookup, structure, impact                              | exploration — an intent lane, not a CRG fallback             |

Both are **optional and dormant until built**. Every hook `command -v`-checks its tool and
silently no-ops when the tool or its artifact is absent — the repo is safe with neither
installed. Install with `uv tool install code-review-graph` and `uv tool install graphifyy` (note
the double `y`: the PyPI package is `graphifyy`, the command it installs is `graphify`).

## How it fits together

```mermaid
flowchart TD
    subgraph agent["AI assistant (Claude Code / Gemini / Copilot)"]
        Q["Code question<br/>or search/read"]
    end

    subgraph hooks[".graph-hooks/ (shared cores)"]
        SC["session-context.sh<br/>(cheatsheet on start)"]
        GS["grep steer, steer.py<br/>(before grep/find)"]
        RN["read nudge, steer.py<br/>(before reading source)"]
        GR["graph-refresh.sh<br/>(end of turn)"]
        XS["cross-repo-scope.sh<br/>(which siblings may I read?)"]
    end

    subgraph artifacts["Graph artifacts (this repo — single writer)"]
        CRG[("CRG<br/>.code-review-graph/graph.db")]
        GFY[("graphify<br/>graphify-out/graph.json")]
    end

    subgraph sibling["In-scope sibling repo (read-only here)"]
        SIB[("its own<br/>.code-review-graph/graph.db")]
    end

    Q -->|"routing block in AGENTS.md"| GS
    Q --> RN
    SC -.->|injects cheatsheet| Q
    GS -->|read-only query| CRG
    GS -->|read-only query| GFY
    XS -.->|"in-scope aliases + paths"| GS
    XS -.->|"in-scope aliases + paths"| RN
    XS -.->|"in-scope aliases + paths"| SC
    GS -.->|"read-only query<br/>(never written from here)"| SIB
    RN -.->|nudge: prefer graph| Q

    GR -->|update| CRG
    GR -.->|embed, only if enabled| CRG
    commit(["git commit"]) -->|post-commit| CRG
    commit -->|post-commit| GFY
```

The hooks are the glue: they steer the agent _toward_ the artifacts on the read path and keep
those artifacts _fresh_ on the write path — the agent never has to think about either.

## The routing rule agents follow

The graph-hooks block (between `<!-- graph-hooks:begin` and `<!-- graph-hooks:end -->`) in [AGENTS.md](../AGENTS.md) (reached by every tool via its
`@AGENTS.md` import) tells assistants to prefer the graph **before** grep/find/glob or reading
many files. Routing is **by intent**, not by what just failed — pick the lane for the question
you are asking:

| Intent                                 | Lane                                                        |
| -------------------------------------- | ----------------------------------------------------------- |
| find code by meaning ("what does X")   | `semantic_search_nodes_tool(query=X)`                       |
| who calls / imports a known symbol     | `query_graph_tool(pattern=callers_of\|importers, target=X)` |
| pre-refactor blast radius              | `get_impact_radius_tool(changed_files=[...])`               |
| code review / PR impact                | `get_review_context_tool(changed_files=[...])`              |
| architecture overview                  | `list_communities_tool()`                                   |
| explore / explain / onboard, code↔docs | `graphify query\|explain '<term>' --graph …/graph.json`     |
| shortest path A→B                      | `graphify path '<A>' '<B>' --graph graphify-out/graph.json` |
| exact string, config value, log text   | `grep` (append `--graph-tried` to bypass the gate)          |

These are lanes, **not a chain**. Graphify is not a CRG fallback — it is where exploratory
questions start. And a meaning-based search that does not answer goes to `grep`, not graphify:
what the vectors cannot find is usually not in the AST graph at all.

`semantic_search_nodes_tool` has **no minimum-score threshold** — it returns its top _k_ whether
or not anything matched, so a weak hit is indistinguishable from a good one unless you look at
the `search_mode` it reports (`semantic` | `fts` | `keyword`). Say which mode answered. Tier is
what the repo _can_ do; `search_mode` is what the query actually did, and degrading below the
live tier means the vectors did not answer — the one case where grep is the right next step.

The graph indexes **code symbols** — functions, classes, imports, call edges. It does _not_
index `.md`, `.json`, `.yml`, `.log`, or config text. For those, grep is correct and the hooks
step out of the way.

`semantic_search_nodes_tool` answers whether or not this repo enabled vector embeddings: with an
empty embeddings table CRG falls back to keyword search over symbol names. That is a quality
difference (worse tolerance for paraphrased queries), not an availability one — see
[Semantic search is optional](#semantic-search-is-optional).

```mermaid
flowchart TD
    start([Code question]) --> q{"what are you<br/>trying to do?"}
    q -->|"find code by meaning"| A["semantic_search_nodes_tool"]
    q -->|"callers / importers of<br/>a known symbol"| B["query_graph_tool"]
    q -->|"blast radius, review impact"| C["get_impact_radius_tool /<br/>get_review_context_tool"]
    q -->|"architecture overview"| D["list_communities_tool"]
    q -->|"explore / explain / onboard"| E["graphify query / explain"]
    q -->|"shortest path A→B"| F["graphify path"]
    q -->|"symbol in an in-scope<br/>sibling repo"| G["cross_repo_search_tool<br/>(keep only in-scope aliases)"]
    q -->|"exact string, config<br/>value, log text"| H["grep / find<br/>(--graph-tried)"]
    A -.->|"search_mode came back<br/>below the live tier —<br/>the vectors did not answer"| H
```

Read that as a fan, not a waterfall: you enter at the lane matching your intent. The one dotted
edge is the _only_ sanctioned fallback — a meaning-based search that degraded below the live tier
goes to `grep`, never sideways into another graph lane.

## What fires while you work

Three hook behaviors run per session, plus a refresh. They are the same protocol-free cores
across Claude Code, Gemini CLI, and Copilot; only the wrapping differs per tool.

### 1. Session start — the cheatsheet

When a session opens, a `SessionStart` hook injects a short query cheatsheet and the current
graph stats (node/edge/file counts, last-updated commit) into context. This is why the
assistant knows the graph exists and how to query it without you saying so.

The same hook carries a second, conditional payload: if `core/embed-health.sh` finds the embedding
setup broken, the session opens with a notice saying what is wrong and what to run. It fires for
the four ways the write path, the index, and the read path can silently disagree — vectors written
by an embedder the config no longer names, an endpoint that stopped answering, an endpoint that
answers but no longer serves the configured model, and an MCP config pointing at a different
endpoint or a different repo. Every one of those degrades semantic search to keyword without
raising an error anywhere, so a session banner is realistically the only place a human finds out.

It reports and stops. Nothing self-repairs, because switching backends re-embeds every node in the
graph — not a thing to do to someone while they are opening a session.

### 2. Before a grep/find — grep steering

When the assistant (or you, through it) runs a search command, `steer.py` applies a
four-tier ladder (first match wins):

1. **Not a search command** (`grep`/`rg`/`find`/`fd`/`ack`/`ag`) → pass silently.
2. **Command contains `--graph-tried`** → pass silently. This is the explicit override.
3. **Target is non-code** (`.md`, `.json`, `.yml`, `.log`, `node_modules`, `dist/`, …) → pass
   silently.
4. **No graph at all** — none local, and no in-scope sibling → pass silently.
5. **A graph can answer** — the local one **and every in-scope sibling** are searched (the sibling
   list comes from the cross-repo ledger; it is empty unless
   [`register-cross-repo-graph`](../skills/engineering/register-cross-repo-graph/SKILL.md) has run).
   graphify's `graph.json` is read only when the code graph has no answer, because parsing it is
   slow. One allowance per repo per hour:
   - first grep + graph **hit** → inject the answer, **allow** the grep (a one-shot lesson);
   - first grep + **miss** → allow, and suggest the right tool for next time;
   - later grep + hit → **deny** with the answer inline (this is what kills the grep-retry loop);
   - later grep + miss → pass silently.

So the graph gets a chance to pre-answer a code-symbol search before the grep runs, but it
never blocks a search it can't answer, and never blocks non-code text.

A sibling's graph is treated exactly like the local one, with one deliberate asymmetry: the **deny**
applies when the command points **into** the sibling that answered. A broad local grep that merely
happens to match a sibling symbol gets the hit as advice and is allowed through — the assistant may
legitimately be after the local call sites, and blocking that would be wrong. Without the sibling
tier, a grep into another checkout missed the local graph, and a miss reads as "the graph can't
help" — so the one path `register-cross-repo-graph` exists to prevent was the one path this hook
waved through.

```mermaid
flowchart TD
    cmd([grep / find command]) --> t1{search<br/>command?}
    t1 -->|no| pass1[pass silently]
    t1 -->|yes| t2{--graph-tried?}
    t2 -->|yes| pass2[pass silently<br/>explicit override]
    t2 -->|no| t3{non-code<br/>target?}
    t3 -->|yes| pass3[pass silently]
    t3 -->|no| t4{"any graph built?<br/>local OR an<br/>in-scope sibling"}
    t4 -->|no| pass4[pass silently]
    t4 -->|yes| q["query the local graph<br/>AND every in-scope sibling"]
    q --> slot{first grep<br/>this hour?}
    slot -->|"first + hit"| a1["inject answer,<br/>ALLOW (one-shot)"]
    slot -->|"first + miss"| a2["ALLOW, suggest<br/>the right tool"]
    slot -->|"later + hit, aimed at<br/>the repo that answered"| a3["DENY with answer<br/>(kills retry loop)"]
    slot -->|"later + sibling hit,<br/>but a local grep"| a5["ALLOW + advise<br/>(agent may want<br/>local call sites)"]
    slot -->|"later + miss"| a4[pass silently]
```

### 3. Before reading source — read nudge

When the assistant is about to `Read`/glob a **source file** (`.py`, `.ts`, `.go`, `.rs`, …),
`steer.py` injects a reminder to prefer the graph tools for _understanding_ code, while
explicitly noting: **read raw files to modify or debug specific code.** It only nudges — it
never blocks a read — and it ignores the graph artifacts themselves.

> You'll see these nudges in this very session as `PreToolUse:Read hook additional context`
> lines. That is the read-nudge doing its job.

### 4. End of turn + git commit — refresh

Keeping the graph current is the whole point, and it's arranged so N wired tools never trigger
N rebuilds:

- **Primary tool, end of turn.** Exactly one tool (chosen at setup as `--primary`) runs
  `graph-refresh.sh` when a turn finishes. It launches `code-review-graph update --skip-flows` in
  the background, then `embed` **only if this repo configured an embedding provider** — the gate
  is `.graph-hooks/core/embed-provider.sh`, which prints nothing in keyword mode.
- **Git `post-commit`, always.** A commit refreshes the graph regardless of which tool — or no
  tool — is driving. graphify refreshes from here as its single owner.

Both paths are guarded against races by a **repo-global `mkdir` lock** (portable — macOS has no
`flock`) plus a PID file: a second concurrent refresh no-ops instead of racing the update. You
do not need to rebuild the graph by hand after editing.

```mermaid
sequenceDiagram
    participant Turn as End of turn / git commit
    participant Lock as mkdir lock (repo-global)
    participant PID as PID file
    participant CRG as code-review-graph

    Turn->>Lock: try mkdir lock
    alt lock held by another refresh
        Lock-->>Turn: fail → no-op (skip)
    else lock acquired
        Turn->>PID: refresh already running?
        alt PID alive
            PID-->>Turn: yes → no-op (skip)
        else free
            Turn->>CRG: update --skip-flows
            opt embedding provider configured
                Turn->>CRG: embed (background)
            end
            Turn->>PID: record new PID
            Turn->>Lock: release on exit
        end
    end
```

## Scenarios: token cost and efficiency

The payoff is measured in **context tokens the assistant burns to answer** — the graph returns
a few compact rows (`kind  name  -> file:line`) where grep-and-read pulls whole files into
context. The numbers below are **order-of-magnitude estimates** for a mid-size repo
(~40 files; for scale, this repo's own graph is 811 nodes / 9,178 edges over 104 files); they
scale with repo size and the
model, but the _ratio_ holds. A graph query result is typically 200–1,000 tokens regardless of
repo size; the grep/read path grows with the codebase.

| Scenario                                                  | Without graph (grep + read)                                      | With graph                                                        | Approx. saving |
| --------------------------------------------------------- | ---------------------------------------------------------------- | ----------------------------------------------------------------- | -------------- |
| **Locate a symbol** — "where is `foo` defined?"           | grep, then read 2–3 candidate files to confirm → **3k–8k**       | `semantic_search_nodes_tool(query=foo)` → **~0.3k–0.6k**          | ~90%           |
| **Find callers** — "who calls `foo`?" before changing it  | grep the name repo-wide, read each caller file → **10k–25k**     | `query_graph_tool(pattern=callers_of, target=foo)` → **~0.5k–1k** | ~95%           |
| **Blast radius** — pre-refactor impact of touching a file | trace imports by hand, read the dependency fan-out → **20k–50k** | `get_impact_radius_tool(changed_files=[…])` → **~1k–2k**          | ~95%           |
| **Review a changeset / PR**                               | read every changed file + its dependents → **15k–40k**           | `detect_changes_tool` + `get_review_context_tool` → **~2k–4k**    | ~85%           |
| **Get oriented** — "what are the main modules?"           | read README, walk dirs, sample many files → **30k–80k**          | `list_communities_tool()` → **~1.5k–3k**                          | ~95%           |
| **Trace a path** — "how does A reach B?"                  | grep + follow the call chain across files → **8k–15k**           | `graphify path 'A' 'B'` → **~0.5k–1k**                            | ~90%           |

### Worked example: "who calls `graph-refresh.sh` and what breaks if I change it?"

```mermaid
flowchart LR
    subgraph without["Without graph"]
        direction TB
        w1["grep 'graph-refresh' repo-wide"] --> w2["read hook.sh"]
        w2 --> w3["read setup-graph-hooks.sh"]
        w3 --> w4["read render.py / merge.py"]
        w4 --> w5["~18k tokens in context"]
    end
    subgraph with["With graph"]
        direction TB
        g1["query_graph_tool(callers_of)"] --> g2["get_impact_radius_tool"]
        g2 --> g3["~1.5k tokens in context"]
    end
```

Same answer, ~12× less context consumed — and the graph also surfaces the _test_ coverage and
transitive dependents that a first-pass grep would miss.

### Performance & efficiency characteristics

- **Query latency is near-zero.** Reads hit a local SQLite DB (CRG, with an FTS5 index) or a
  local JSON file (graphify) — sub-second, no network. Contrast with grep-then-read, whose cost
  is dominated by the model re-ingesting file contents.
- **Refresh is background and non-blocking.** `graph-refresh.sh` launches
  `update --skip-flows` detached (`nohup … &`); your turn doesn't wait on it.
- **Refresh is incremental, not a full rebuild.** `update` re-parses only what changed via
  Tree-sitter (AST parsing — no LLM/API cost), and `embed` is incremental too: `embed_nodes()`
  hashes each node's text and skips rows whose hash and provider are unchanged.
- **The embed's recurring cost is the import, not the inference.** CRG decides whether the local
  provider is usable by `import sentence_transformers`, which pulls in torch — and it does that
  _before_ the hash check can discover there is nothing to re-embed. So a no-op embed still costs
  a torch import. That is exactly why the refresh skips `embed` entirely when no provider is
  configured, instead of firing one and discarding the error.
- **No redundant builds — _within this layer_.** The single-owner rule (one `--primary` tool) plus
  the repo-global `mkdir` lock and PID file collapse N tools / concurrent sessions to **one**
  refresh. The invariant is enforced by a shared lock path, so it only binds refreshers that use
  it: a refresh hook installed **outside** `.graph-hooks` — most likely a predecessor generation
  still wired in your user-level config — takes its own lock, keeps its own PID file, and is
  invisible to this lock and to the verifier's owner count. Only the verifier's
  `user_hooks.predecessor` check sees it. See
  [Two generations of hooks](#two-generations-of-hooks-the-failure-outside-the-repo).
- **Read-path throttle.** The grep-steerer's "one allowance per repo per hour" means it
  pre-answers or denies at most once per hour per repo, so it never turns into nagging — the
  first grep teaches, later duplicate greps get the cached answer inline.
- **Freshness is the one trade-off.** Between an edit and the next refresh the graph can lag by a
  turn (or until the next commit). For code you just wrote and are actively debugging, read the
  raw file — the read-nudge explicitly tells the assistant to do exactly that.

> These are estimates for reasoning about _relative_ cost, not a benchmark. Actual savings
> depend on repo size, question type, and how many files a naive grep would pull in — the win
> grows as the codebase grows, because the graph answer stays flat while the grep/read answer
> does not.

## Your escape hatches

- **Bypass the grep gate for one command:** append `--graph-tried` to it. The steerer passes it
  through untouched. Use this when you genuinely want to grep code text (a string literal, a log
  line inside source) that the symbol graph won't have.
- **Non-code searches never need a bypass** — `.md`/`.json`/`.yml`/`.log`/config paths are
  already exempt.
- **Reading to edit or debug is fine** — the read-nudge is advisory. Open the file.
- **No graph installed?** Everything above no-ops. Nothing breaks; you just don't get the
  pre-answers.

## Building and checking the graph

One-time build (only if you've installed the tools):

```bash
# CRG (recommended): MCP tools + graph search.
# Register the MCP server once per wired tool, MCP config only — a bare
# `code-review-graph install` is --platform all: it configures every platform it can detect or
# create a file for, injects competing instruction blocks, and merges its own hooks (a second
# refresh owner). Platform values: claude-code | gemini-cli | copilot | antigravity.
for p in claude-code copilot; do
  code-review-graph install --platform "$p" --no-hooks --no-instructions --no-skills
done
# install writes this machine's absolute repo root as the server's cwd into committed MCP
# configs (.mcp.json, .gemini/settings.json, .vscode/mcp.json); make them portable again.
python3 .graph-hooks/portable-mcp.py
code-review-graph build
# graphify (optional): CLI exploration. The post-commit hook already refreshes it, so do NOT add
# `graphify hook install` — that would be a second refresh owner.
graphify update .
```

Verify the hooks are wired and firing:

```bash
bash skills/engineering/setup-graph-hooks/scripts/verify-graph-hooks.sh .
```

A healthy result is **0 failed** — warnings only mean a tool or graph isn't built yet.

## Semantic search is optional

A built graph answers every MCP tool, including `semantic_search_nodes_tool`. Vector embeddings
are a separate, opt-in tier: without them CRG's `semantic_search` falls back to keyword search
over symbol names. Nothing errors, and no hook fires an `embed`.

Enable it when you want the tool to tolerate paraphrased queries ("where do we handle auth
retries") rather than name-shaped ones. Pick a route with:

```bash
bash skills/engineering/setup-graph-hooks/scripts/setup-embeddings.sh --list # what can this machine do?
bash skills/engineering/setup-graph-hooks/scripts/setup-embeddings.sh        # choose
```

**1. Local provider — the default, and the only one that works transparently.** Model
`all-MiniLM-L6-v2`, offline after the first run.

```bash
uv tool install --with sentence-transformers code-review-graph # pulls PyTorch, roughly 2 GB
code-review-graph embed
```

Install it with uv only. The setup script does not accept a pip or pipx copy of
`code-review-graph`, even when that copy already has `sentence-transformers`.

Nothing else to configure: CRG's default provider _is_ `local`, so both the refresh hooks and
the MCP server pick these vectors up on their own.

**2. A local model server — Ollama, LM Studio, or anything OpenAI-compatible.** Each serves a
`/v1/embeddings` endpoint, so CRG's `openai` provider drives them all the same way. The setup
script probes `:11434` and `:1234`, works out which flavor answered, and lists only the models that
can actually embed — asking each server the question it can answer, because the portable
`/v1/models` returns bare ids with no type:

| Flavor     | Listing call              | Embedding models are                |
| ---------- | ------------------------- | ----------------------------------- |
| `ollama`   | `/api/tags` + `/api/show` | `capabilities` contains `embedding` |
| `lmstudio` | `/api/v0/models`          | `type == "embeddings"`              |
| `openai`   | `/v1/models`              | untyped — you pick                  |

```bash
bash .graph-hooks/setup-embeddings.sh --list # what is reachable right now
bash .graph-hooks/setup-embeddings.sh        # pick a server and model together
bash .graph-hooks/setup-embeddings.sh --provider lmstudio
bash .graph-hooks/setup-embeddings.sh --provider openai --base-url http://host:port
```

Detection order is load-bearing and reads backwards: `/api/v0/models` (LM Studio only) is probed
**before** `/api/tags`, because LM Studio also answers `/api/tags` — an Ollama-compatibility shim
that returns an empty model list. Ask `/api/tags` first and LM Studio is identified as an Ollama
that has no models, which is both wrong and plausible.

CRG treats a `localhost` base URL as non-cloud, so this path prints no egress warning and needs
no `CRG_ACCEPT_CLOUD_EMBEDDINGS=1`. Nothing leaves the machine.

The catch is the **read path**. Writing vectors and reading them are different processes:

- The MCP server needs `CRG_OPENAI_*` in **its own** environment — the refresh hooks' `embed.env`
  is invisible to it, and CRG's OpenAI provider raises `ValueError` without those vars, which
  `semantic_search` swallows into a keyword-mode answer. `setup-embeddings.sh` writes them into
  `.mcp.json`'s `env` block for a localhost endpoint; **restart the server** afterwards.
- The tool's `provider` argument defaults to `local` and never consults the environment, so a
  default call ignores `openai:` vectors even with the env set. Pin it explicitly:

  ```text
  semantic_search_nodes_tool(query=…, provider="openai", model="qwen3-embedding")
  ```

Skip either wire and you get a graph full of embeddings that nothing reads —
`verify-graph-hooks.sh` warns when it sees exactly that.

Neither route is uniformly lighter — they move the cost. The local model is 22M parameters and
embeds a short synthetic identifier string per node (the dotted `Parent.name`, the name split
into words, the module directory, the language — never source bodies), so per-node compute is
negligible on any machine that can run an editor. What you pay for is a ~2 GB install and a
one-time model fetch. Ollama skips both, but keeps a multi-GB model resident in its daemon and
serves wider vectors (`qwen3-embedding` returns 4,096 dimensions against MiniLM's 384), so the
`embeddings` table grows accordingly.

Your choice is written to `.code-review-graph/embed.env` — repo-local, not shell-local, because a
commit made from a GUI git client inherits no shell rc and would otherwise stop refreshing your
vectors. That directory's `.gitignore` is `*`, so the file is never committed. Once set, the
hooks keep the vectors fresh with the provider recorded in the graph. Turn it back off with
`setup-embeddings.sh --provider off`.

## When the graph misbehaves

If the graph returns empty/stale results, the MCP tools error, a hook never fires, or
`verify-graph-hooks.sh` reports a `[FAIL]`/`[warn]`, don't hand-patch it —
run [`repair-graph-hooks`](../skills/engineering/repair-graph-hooks/SKILL.md).
It goes further than the read-only verifier: it **smoke-tests that the tools actually run**
(a present-but-broken `code-review-graph` binary fails every downstream fix silently), then adds
graph-state probes the verifier lacks — staleness vs `HEAD`, DB integrity / zero-node, partial or
unrefreshable embeddings, ignore-file drift, exec-bit/CRLF breakage, and stale refresh locks — before applying
safe, idempotent wiring repairs and _offering_ (never auto-running) the heavy rebuild. On a
healthy repo it is a clean no-op.

Common cases it fixes:

- A tool was dropped from a later setup, leaving a stale end-of-turn refresh owner → **duplicate
  graph builds**.
- A new-machine or Windows checkout where the exec bit or CRLF broke a hook.
- `code-review-graph` / `graphify` was reinstalled, upgraded, or moved and is now broken.

### Two generations of hooks: the failure outside the repo

Almost everything `verify-graph-hooks.sh` and `repair-graph-hooks` check is **this repo's** wiring —
`.graph-hooks/`, the per-tool config files, the git hook. A hook installed in your **user-level**
config (`~/.claude/settings.json`) is outside that, so the owner count still reports
`exactly 1 end-of-turn refresh owner — no duplication` while a second owner fires on every turn.
One check exists for exactly this: `user_hooks.predecessor`, described below.

This is not hypothetical: it is what an **earlier generation of this same layer** leaves behind. The
predecessor installed standalone scripts (`~/.claude/scripts/graph-cheatsheet.py`,
`smart-grep-hook.sh`, `read-glob-nudge.sh`, `stop-graph-update.sh`, `session-status.sh`,
`session-setup-nudge.sh`) into the user-level config, where
they survive every later repo-local install. Both generations then run, and they do not coordinate:

| Behavior           | `.graph-hooks` (current)     | Predecessor (user-level) | Result when both fire                                   |
| ------------------ | ---------------------------- | ------------------------ | ------------------------------------------------------- |
| Session cheatsheet | `session-context.sh`         | `graph-cheatsheet.py`    | Two cheatsheets, the old one teaching stale routing     |
| Read nudge         | `steer.py`                   | `read-glob-nudge.sh`     | The nudge is injected twice per read                    |
| Grep steer         | `steer.py`                   | `smart-grep-hook.sh`     | Two independent hourly allowances                       |
| End-of-turn        | `graph-refresh.sh`           | `stop-graph-update.sh`   | Two concurrent refreshes — neither sees the other's PID |
| `embed`            | gated on `embed-provider.sh` | bare `embed` (`local`)   | Provider flip-flop — see below                          |

The refresh collision is the expensive one. The two refreshers key their PID files differently
(`$TMPDIR/crg-graph-…` versus `/tmp/crg-claude-…`, and on macOS `$TMPDIR` is not `/tmp`), so the
mutual-exclusion the lock was written to provide never engages, and two `code-review-graph update`
processes contend on one SQLite file.

The embedding consequence is worse, because it is **recurring work, not a one-time race**. The
current layer runs `embed` through `embed-provider.sh`, which honours `.code-review-graph/embed.env`;
the predecessor runs a bare `code-review-graph embed`, which takes CRG's default provider (`local`).
When `embed.env` selects anything else, the two write vectors under different provider tags — and
since `embed_nodes()` skips only rows whose hash **and provider** are unchanged, each run re-embeds
every node the other just wrote. The graph settles into whichever fired last, and pays a full
re-embed of the repo every single turn, forever.

That is also why a persistent `embedder drift` warning from `verify-graph-hooks.sh` is worth reading
as a **symptom rather than a misconfiguration**. The warning describes the state accurately —
"N vectors were written by X but embed.env resolves Y" — but if re-running the embed never settles
it, the cause is a second writer, not a wrong setting.

The verifier reports it. `user_hooks.predecessor` reads `~/.claude/settings.json` and
`~/.claude/scripts/` (read-only) and sorts each predecessor script it finds wired:

| State                               | Level  | Meaning                                                  |
| ----------------------------------- | ------ | -------------------------------------------------------- |
| wired **and** the script is present | `warn` | live — it fires beside `.graph-hooks` in every repo      |
| wired, the script is gone           | `pass` | dead — the entry exits silently; removing it is cosmetic |
| not wired                           | `pass` | nothing to do                                            |

`GRAPH_HOOKS_USER_DIR` points the check at another directory; the harness passes an empty one so a
grade never depends on the grading machine. To look by hand, or for a Gemini install the check does
not cover:

```bash
# any graph hook wired outside this repo's .graph-hooks layer?
grep -l 'graph\|crg' ~/.claude/settings.json ~/.gemini/settings.json 2> /dev/null
ls ~/.claude/scripts/ 2> /dev/null | grep -E 'graph|grep-hook|nudge|session-s'
```

Two live tells need no commands at all: **two graph cheatsheets** at session start, or the read
nudge appearing **twice** for a single `Read`. Either one means two generations are installed.

The fix is to retire the predecessor, not to rewire this repo — this repo is already correct. Do it
by hand: it is your global config, it affects every repo on the machine, and `repair-graph-hooks`
only _reports_ it, printing the `trash` command for each live script. It never edits outside the
project it was pointed at.

**Deleting the payload is enough, and is the safer half.** The predecessor wires its hooks as
`S="…"; [ -f "$S" ] && bash "$S" || true`, so once `~/.claude/scripts/` no longer holds the scripts,
each entry exits 0 with no output — the duplication stops without editing a single line of global
JSON. Removing the now-dead entries is then cosmetic, and can wait for a moment when you actually
want to touch that file. Clear any orphaned `/tmp/crg-claude-*.pid` at the same time; nothing writes
them once the predecessor is gone.

The confirmation to look for is the embedding warning **clearing on its own**. With one writer left,
the next `verify-graph-hooks.sh` should report the provider in `embed.env` and the provider recorded
in the graph as the same thing — no re-embed, no drift. If the warning survives a single writer, it
really is a misconfiguration this time.

## Cross-repo lookups

Each repo owns and refreshes **its own** graph (single-writer), so nothing is shared across
folders until you declare it. To let a session in one repo _read_ another repo's graph — instead of
grepping across the folder boundary — use
[`register-cross-repo-graph`](../skills/engineering/register-cross-repo-graph/SKILL.md).

You do not register repos by hand. **Scope is declared in a `.graph-repos.json` manifest** that
cascades exactly like `AGENTS.md` — user (`~/.code-review-graph/graph-repos.json`) → repo root →
subdirectory, nearest wins. The project layer is committed, so the sibling list is team-shared. A
relative `path` resolves against _the manifest that declared it_, which is what lets a committed
`"../acme-api"` mean the same checkout on every teammate's machine.

```mermaid
flowchart TD
    subgraph layers["Manifest cascade (nearest wins)"]
        U["user<br/>~/.code-review-graph/graph-repos.json<br/>(not committed)"]
        P["project<br/>&lt;repo-root&gt;/.graph-repos.json<br/>(committed — the team's scope)"]
        S["subdir<br/>&lt;package&gt;/.graph-repos.json<br/>(committed — narrows a monorepo package)"]
    end

    U --> R{{"resolve.py<br/>overlay by alias<br/>tombstones un-inherit"}}
    P --> R
    S --> R
    R --> E["one effective set<br/>alias → path → tools"]

    E -->|"register (additive)"| REG[("CRG registry<br/>~/.code-review-graph/registry.json<br/>machine-global")]
    E -->|"merge-graphs"| MG[("merged graphify graph<br/>graphify-out/merged-graph.json<br/>per-project")]
    E -->|"render from what was CONFIRMED"| BLK["&lt;!-- cross-repo --&gt; block<br/>in AGENTS.md"]

    BLK -.->|"tells the agent which hits to keep"| AG(["Agent in this repo"])
```

Read the fan-out at the bottom as three writes with three different scopes. The registry is
machine-global and only ever grows; the merged graph belongs to this project alone; and the block is
rendered from the aliases sync **confirmed** after the fact — read back out of the registry and
actually folded into the merged graph — never from what it merely intended to register. That is why
the block can never advertise a repo that will not answer.

```bash
# 1. declare the scope (committed; a monorepo package may narrow it with its own manifest)
cp "$SKILL/assets/graph-repos.example.json" .graph-repos.json

# 2. preview, then apply — one script does both backends
bash "$SKILL/scripts/sync-cross-repo-graph.sh" . --dry-run
bash "$SKILL/scripts/sync-cross-repo-graph.sh" .
bash "$SKILL/scripts/verify-cross-repo-graph.sh" .   # healthy = 0 failed

# query it
cross_repo_search_tool(query=…)                            # CRG; spans repos
graphify query '<term>' --graph graphify-out/merged-graph.json   # per-project merged graph
```

Sync registers each in-scope repo with CRG, rebuilds a **per-project**
`graphify-out/merged-graph.json` (not graphify's global graph), and rewrites the `<!-- cross-repo -->`
block in `AGENTS.md` from what it _confirmed_ afterwards — so the block can never advertise a repo
that will not answer.

**The block is the fence — read this before you trust the scope.** CRG's registry
(`~/.code-review-graph/registry.json`) is **machine-global and cannot be scoped per repo**. Sync only
ever _adds_ to it, so `cross_repo_search_tool` **will** return hits from repos belonging to your other
projects. Scope is enforced **in context, not in the registry**: the in-scope alias table in the
`AGENTS.md` block is what tells the agent which hits to keep. It is a soft boundary — right for
read-only lookup, **not a security control**. (graphify sidesteps this entirely; its merged graph is
per-project.) A committed manifest is therefore a **scope grant** — review a PR that adds an entry
like any other config change.

Concretely, here is one lookup from a session in `acme-web`, whose block declares exactly one
in-scope alias (`acme-api`), on a machine where an unrelated project long ago registered `pet-shop`:

```mermaid
sequenceDiagram
    participant A as Agent (in acme-web)
    participant H as grep-steer hook
    participant B as AGENTS.md block
    participant CRG as cross_repo_search_tool
    participant REG as registry.json (machine-global)

    Note over A,H: Path 1 — the agent reaches for grep anyway
    A->>H: grep -rn "createInvoice" ../acme-api
    H->>H: query the in-scope sibling's graph
    H-->>A: DENY + the answer inline, tagged [acme-api]

    Note over A,B: Path 2 — the agent asks the graph directly
    A->>B: read in-scope aliases
    B-->>A: acme-api
    A->>CRG: search "createInvoice"
    CRG->>REG: query every registered repo
    REG-->>CRG: acme-api hit + pet-shop hit
    CRG-->>A: both hits (a superset)
    Note over A: filter on the in-scope set
    A->>A: keep acme-api hit
    A--xREG: discard pet-shop hit (out of scope)
```

Two things are worth separating here. **Reaching the sibling's graph is enforced** — path 1 — because
the grep steer searches every in-scope sibling and denies a repeat grep aimed into one, so the
assistant cannot quietly fall back to grepping across the folder boundary. **Staying inside the
scope is not enforced** — path 2. The tool cannot narrow the search (the registry has no per-project
view), so the **agent** narrows the result, and nothing but the instruction in the block stops it
from opening the `pet-shop` path. That is why the block matters as much as the registration, and why
the scope is a soft boundary rather than a security control.

Other caveats: you read a snapshot the _other_ repo maintains (it must exist and be current — a
**same-machine** assumption); the merged graph is refreshed by nothing, so it goes stale on this
repo's next commit (`--merge-only` rebuilds it, AST-only, no LLM cost); and cross-repo
**blast-radius** (`get_impact_radius`, `get_affected_flows`) stays single-repo. See the skill for the
full rules and the removal path (tombstone the alias, then re-sync).

### Scenarios: what a cross-repo lookup costs

The single-repo table above measures grep-and-read against a graph query. Crossing a repo boundary
makes the ungraphed path _worse_, because the assistant no longer knows the other repo's layout: it
has to orient before it can even search, and every file it opens is one it has never seen. Same
order-of-magnitude framing as before — the ratio holds, the absolute numbers scale with repo size.

| Scenario                                                                                | Without graph (cd + grep + read)                                           | With graph                                                          | Approx. saving |
| --------------------------------------------------------------------------------------- | -------------------------------------------------------------------------- | ------------------------------------------------------------------- | -------------- |
| **Resolve a backend symbol** — a frontend session hits `createInvoice`                  | `cd ../api`, grep, read the handler + its types + its caller → **15k–30k** | `cross_repo_search_tool(query=createInvoice)` → **~0.5k–1k**        | ~95%           |
| **Callers of a shared-library export** — who consumes `parseToken` across the two repos | grep both checkouts, read each caller → **20k–40k**                        | `graphify query 'parseToken' --graph …/merged-graph.json` → **~1k** | ~95%           |
| **Did the sibling's API shape change?**                                                 | diff the sibling's files by hand, read the changed handlers → **10k–25k**  | `cross_repo_search_tool` on the symbol, compare the node → **~1k**  | ~90%           |
| **Orient in a repo you have never opened**                                              | read its README, walk its dirs, sample files → **30k–80k**                 | query the merged graph for its communities → **~2k–3k**             | ~95%           |

#### Worked example: "where does the invoice total actually get computed?"

The session is in `acme-web`; the answer lives in `acme-api`, a repo the assistant has never read.

```mermaid
flowchart LR
    subgraph without["Without a registered graph"]
        direction TB
        w1["cd ../acme-api"] --> w2["grep 'invoiceTotal' — 40 hits"]
        w2 --> w3["read 3 candidate files<br/>to find the real one"]
        w3 --> w4["read its imports<br/>to resolve the type"]
        w4 --> w5["~22k tokens in context<br/>(and a folder boundary crossed by hand)"]
    end
    subgraph with["With the sibling registered"]
        direction TB
        g1["cross_repo_search_tool<br/>(query=invoiceTotal)"] --> g2["hit: acme-api — in scope, keep it<br/>hit: pet-shop — out of scope, drop it"]
        g2 --> g3["~1k tokens in context"]
    end
```

The saving is not only the tokens. The graph answers with `file:line` and the surrounding structure,
so the assistant never guesses which of the forty grep hits was the real definition — and the
in-scope filter is what keeps the unrelated `pet-shop` hit from being read at all.

## Sources

- [Claude Code hooks](https://code.claude.com/docs/en/hooks.md)
- [Gemini CLI hooks reference](https://github.com/google-gemini/gemini-cli/blob/main/docs/hooks/reference.md)
- [GitHub Copilot hooks reference](https://docs.github.com/en/copilot/reference/hooks-reference)
- Skill internals: [`setup-graph-hooks/SKILL.md`](../skills/engineering/setup-graph-hooks/SKILL.md)
  and the shared cores under `scripts/graph-hooks/core/`.
