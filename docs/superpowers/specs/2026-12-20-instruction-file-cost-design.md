# Instruction-file cost at session start — design

Handoff: `sdlc-instruction-file-cost` (SDLC revision bundle). Size: a small change.

## Intent

Every session in x442-skills loads about 16.0k tokens of instruction files before the first
prompt (chars / 4, measured 2026-12-20). The step-1 snapshot on 2026-12-08 measured 14.9k. The
text grows with each release, and much of it repeats a catalog, a check or another layer. The goal
is to cut that cost while every fact an agent needs at session start stays reachable.

| File                    | 2026-12-08 | 2026-12-20 |
| ----------------------- | ---------- | ---------- |
| x442-skills `AGENTS.md` | 6.8k       | 8.2k       |
| `~/.claude/CLAUDE.md`   | 3.7k       | 4.2k       |
| auto-memory `MEMORY.md` | 2.6k       | 3.1k       |
| workspace `CLAUDE.md`   | 1.0k       | 0.4k       |
| `~/CLAUDE.md`           | 0.6k       | removed    |

## Goals

- Lower the session-start total, with the before and after numbers recorded on the handoff.
- Keep `AGENTS.md` the single source of truth for every tool (Claude Code, Copilot, Gemini,
  Antigravity).

## Non-goals

- The blocks that skills install (`graph-hooks`, `secret-guard`, `governance`). A change there
  reaches every installed repo and needs payload bumps. It is a follow-up handoff.
- Session-start hook injections (claude-mem, superpowers). superpowers already has its own
  handoff. claude-mem gets a follow-up handoff.
- The skill listing. The routing map owns it.

## Anti-goals

- A fact that an agent needs before its first action moves to a file that nothing points to.
- A rule is deleted because a check enforces it, but no check enforces it.
- A Claude-only mechanism replaces text that the other tools read.

## Approaches

- **A — move each fact to the lowest level that still reaches the agent, and delete repeats.**
  The idea comes from gstack `write-skill` (levels) and pstack `no-prose` steps 1–2 (delete prose
  that a check enforces). No LLM calls. Estimate: 16k down to 9–10k. **Picked.**
- **B — A, plus a blinded ablation of each remaining line** (`no-prose` step 3). It needs 9–18
  agent runs and a judge model, far above the batch cap of 3. Rejected for now.
- **C — path-scoped Claude rules** (`.claude/rules/` with `paths:`). This saves more tokens for
  Claude, but the other tools never read these files, so the single source of truth splits. Rejected.

## The cut (approach A)

1. **`AGENTS.md` Skill Index.** Replace the table with one short line per skill, grouped by
   category, and a link to the catalog in `skills/README.md`. The catalog keeps the full purpose
   text.
2. **`AGENTS.md` rules that a script enforces.** These are the payload-version stamp, standalone,
   no-rm and python `-I`. Each keeps one rule line that names its check. The history and
   reasoning stay in the ADRs and docs that the line links to. The rule does not change.
3. **`AGENTS.md` other hand-written sections.** Remove text that repeats another section or the
   catalog. The `Commit conventions` heading and its ruleset link stay, because
   `verify-initial-project.sh` checks for them.
4. **`~/.claude/CLAUDE.md` (outside the repo).** Shorten "Code Knowledge Graphs" to a pointer: a
   repo with a graph carries its own routing block. Keep the `code-review-graph install`
   warning. Remove the tool-file table. Keep the user's preferences as written: deletion,
   guardrails, model selection, coding, explanations and the commit format.
5. **`MEMORY.md` (outside the repo).** Shorten each index line to a hook of about 90 characters.
   The memory file keeps the detail. Remove a RESOLVED entry from the index only when its file
   holds no lesson that is still in use. Delete a memory file only when it is wrong.

## Verify

- `measure` — a script prints chars and chars / 4 for each file in the table, before and after.
  The total falls, and the handoff records both numbers.
- `reachable` — every fact that leaves an always-loaded file has a link to its new place from
  an always-loaded file. Every rule cut to one line names a check that exists.
- `checks` — `pnpm run ci` passes in the worktree, including `verify-initial-project.sh` and
  check-skill.
- `probe` — optional, with the user's yes: one fresh session asks three questions whose answers
  moved, one run each.

## Left to the builder

- The exact wording of each shortened line.
- Which RESOLVED memory entries still hold a lesson in use.
