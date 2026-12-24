---
status: accepted
date: 2026-12-14
---

# The routing map owns skillOverrides

Claude Code reads `skillOverrides` from the user, project and local settings. Before this
decision, one machine held 113 hand-written user entries. 22 of them named plugin skills and did
nothing, because `skillOverrides` cannot reach plugin skills. Nothing recorded why an entry
existed, and nothing checked that the entries still matched the installed skills.

`setup-skill-routing` renders an `.agents/skills.json` cascade into those settings. A render and a
person who edits the same key will undo each other's work, so one of them must own it.

## Decision

**The routing map is the only source of `skillOverrides`.** The render owns three things and
nothing else:

- the `skillOverrides` key of `~/.claude/settings.json`,
- the `skillOverrides` and `enabledPlugins` keys of each routed repo's
  `.claude/settings.local.json`,
- the `skill-routing` marked block in `~/.claude/CLAUDE.md`.

**The render runs only from the `sync` command.** No hook runs it. A session reads its settings when it starts. So a render during a session would change only the next one. A hook that edits settings mid-session also works against the prompt cache.

## Consequences

- A hand edit to an owned key is drift. `sync` names it and stops before it writes anything. The
  person runs `import` to keep the entries, or `sync --discard` to drop them.
- A fingerprint of each render lives in `~/.agents/skills.rendered.json`. It is how a hand edit is
  told apart from a stale render.
- The user `enabledPlugins` stays with `/plugin`. The map can turn a plugin off only per repo.
- No `repair-*` sibling is owed, since the skill writes only keys it owns. No payload version stamp
  is owed either, because every run regenerates the output.

## Amendment — 2026-12-16, ADR 0037

[ADR 0037](0037-the-render-owns-pack-pointers.md) adds a fourth owned thing: each pack pointer file,
`<repo>/.claude/skills/pack-<name>/SKILL.md`. The render owns that file whole. A hand edit to it is
drift, as for the keys above.

## Amendment — 2026-12-24, ADR 0045

[ADR 0045](0045-the-render-owns-copilots-disabled-skills.md) adds a fifth owned thing, for a user who
opts in. It is GitHub Copilot's `disabledSkills` key, in the user file and in each routed repo's local
file.
