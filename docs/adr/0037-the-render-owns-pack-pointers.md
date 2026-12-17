---
status: accepted
date: 2026-12-16
---

# The render owns pack pointers

A domain pack is a group of third-party skills for one technology. Before this decision every pack
was `off` in every repo, so no session could use one. Turning a pack `on` lists every member in
every session of that repo, whatever the work is.

Claude Code lists a skill with `paths` only after a session touches a matching file. Adding `paths`
to the third-party skills would edit files that the upstream watch compares, and the same files
would then differ in every repo. So the members stay unedited, and a generated skill carries the
`paths` instead.

## Decision

**The routing map renders one pack pointer for each pack and repo.** The pointer is
`<repo>/.claude/skills/pack-<name>/SKILL.md`. Its `paths` come from the map, and its body lists each
member with the path to its `SKILL.md`. The members stay `off`.

**The render owns each pointer file whole.** This amends the ownership list of
[ADR 0035](0035-the-routing-map-owns-skilloverrides.md), which now has a fourth entry.

- A fingerprint of each pointer is recorded in `~/.agents/skills.rendered.json`.
- A pointer that differs from its record, or has no record, is a hand edit. `sync` names it and
  writes nothing.
- `sync` deletes only a pointer it recorded, then the folder when it is empty (ADR 0028). An edited
  pointer is never deleted without `--discard`.

**A pointer is never committed.** It holds paths on one machine and names skills that a teammate
may not have. `sync` asks git before it writes, and refuses a pointer that git would track.

## Consequences

- A repo that uses a pack lists one row for it, and only after a match. Member descriptions load
  only when the pointer is used.
- A match does not run the pointer. The model still chooses whether to use the pack.
- A repo needs the ignore line `.claude/skills/pack-*/` before its first pointer, in its own
  `.gitignore` or in the global ignore file.
- The name prefix `pack-` is kept for pointers. A user skill with that prefix is refused while
  the map defines a pack.
- No payload version stamp is owed, because every `sync` regenerates each pointer.
