# GEMINI.md

@AGENTS.md

> [!IMPORTANT]
> **Gemini CLI is transitioning to [Antigravity CLI](ANTIGRAVITY.md).**
> Consumer Gemini CLI and Gemini Code Assist IDE extensions stop serving
> requests on **2026-06-18** for AI Pro, Ultra, and free-tier users.
> Enterprise / Standard / GitHub-based tiers are unaffected.
> Migration guide: <https://goo.gle/gemini-cli-migration>.
> For new setups, prefer Antigravity.

The hook skills (`setup-graph-hooks`, `setup-handoff`) treat Gemini CLI as legacy: they still wire
it, warn when they do, and point to `--tools antigravity`
([ADR 0032](docs/adr/0032-antigravity-replaces-gemini-cli-as-the-third-tool.md)).

## Gemini CLI–specific instructions

<!-- Placeholder. Add behavior here that should ONLY apply when Gemini CLI is the runtime. -->
<!-- Examples: -->
<!--   - Tool-name mapping (Gemini uses activate_skill instead of Claude's Skill tool) -->
<!--   - Gemini-only context-loading conventions -->
<!--   - Extensions/MCP servers expected under Gemini CLI -->
