# AGENTS.md

Shared rules for AI assistants working in this project. Read this file first.

## Project overview

`demo-service` is a small TypeScript service.

## Coding guidelines

- Prefer small, well-named functions.
- Add tests for new behavior.
- No secrets in source; use environment variables.

<!-- graph-hooks:begin (managed by setup-graph-hooks — do not edit between markers) -->

## Knowledge Graph (code navigation)

This repo has a self-updating code knowledge graph. **Before** you grep, find, glob, or read
several source files to answer a code question, query the graph. The session-start cheatsheet
lists the lanes and the live search tier. Route by **intent**:

| Intent                                 | Lane                                                               |
| -------------------------------------- | ------------------------------------------------------------------ |
| find code by meaning ("what does X")   | `semantic_search_nodes_tool(query=X)`                              |
| who calls / imports a known symbol     | `query_graph_tool(pattern=callers_of\|importers, target=X)`        |
| pre-refactor blast radius              | `get_impact_radius_tool(changed_files=[...])`                      |
| code review / PR impact                | `get_review_context_tool(changed_files=[...])`                     |
| architecture overview                  | `list_communities_tool()` — never `get_architecture_overview_tool` |
| explore / explain / onboard, code↔docs | `graphify query\|explain '<term>' --graph graphify-out/graph.json` |
| shortest path A→B                      | `graphify path '<A>' '<B>' --graph graphify-out/graph.json`        |
| exact string, config value, log text   | `grep` (append `--graph-tried` to bypass the graph gate)           |

- The lanes are **not a chain**. Use graphify for an exploratory question, up front. When a
  meaning-based search does not answer, go to `grep`: string literals, config values, comments
  and generated files are not in the AST graph.
- The search tier is what the repo can do: custom, local, or keyword. Custom vectors are read only
  when pinned: `semantic_search_nodes_tool(query=X, provider="openai", model="<model>")`. A
  keyword-tier result is still valid, and a shallow result is not a reason to grep.
- **State the `search_mode` when a search backs an answer.** The tool has no score threshold, so a
  weak result looks like a good one. If the live tier is vector but `search_mode` is `fts` or
  `keyword`, the vectors did not answer. Pin the model and retry; if it still degrades, `grep`.
- If no graph exists yet, ask to run `code-review-graph build`. Hooks refresh the graph after each
  turn and each commit, so do not rebuild it by hand.

<!-- graph-hooks:end -->
