# Pack pointers — paths for domain packs (SDLC step 2b, T7)

Status: draft, 2026-12-16. Handoff `sdlc-routing-pack-paths`. Approach A, picked by the owner.

## Intent

A domain pack is a group of third-party skills for one technology, such as the clerk or cloudflare
skills. Today every pack is `off` in every repo, so no session can use one. Turning a pack `on`
lists all its members in every session of that repo, whatever the work is.

This step makes a pack reachable in the repos that use its technology. The pack shows in the skill
listing only after the session touches one of its files. The pack's own files stay unedited.

## Goals

- A repo lists a pack only after a session reads, edits or writes a file that matches the pack's
  globs.
- A listed pack costs one listing row, whatever the number of members.
- The real member skills stay `off` in that repo. Their frontmatter stays as the upstream ships it.
- The routing map stays the only source. `sync` renders the pointers, and `check` finds drift.

## Non-goals

- No automatic detection of which repo uses which technology. The owner names the packs per repo.
- No packs triggered by a task instead of a file, such as the firecrawl skills. They stay as they
  are.
- No GitHub Copilot render. Copilot documents no `paths` for skills.
- No change to plugin skills.

## Anti-goals

- A pointer that a repo commits. It holds machine paths and names skills that a teammate may not
  have.
- A pointer that hides or replaces a real skill of the same name.
- A pack that is listed before any of its files is touched.

## Constraints

- Claude Code reads `paths` from a skill's frontmatter. It takes a comma-separated string or a YAML
  list of globs. The globs are relative to the primary working directory.
- A `paths` match adds the skill to the listing. It does not run the skill. The 2026-12-08 probe
  showed this.
- A personal skill wins over a project skill of the same name. So a pointer never uses a member's
  name.
- The combined description is cut at 1,536 characters in the listing.
- Frontmatter values hold no `:`. This is a house rule.
- A script deletes only a named file that it created, then the empty folder (ADR 0028).
- Python runs with `-I`, standard library only, as in the rest of the skill.

Source for the first four: the Claude Code skills docs (code.claude.com/docs/en/skills, read
2026-12-16) and `~/.agents/audit/2026-12-08/routing-check.md`.

## Approaches

- **A. One pointer per pack — picked.** The map defines each pack and its members. A repo layer
  turns a pack on with its globs. `sync` writes one pointer skill per pack and repo. The pointer
  lists every member, with its description and the path to its `SKILL.md`. One listing row per
  pack, and member descriptions load only when the pointer is invoked. The cost is a generated
  pointer description.
- **B. One pointer per member.** Each member's own description is copied into its own pointer. The
  trigger text is the author's, but a pack such as clerk adds 10 rows after a match.
- **C. A pack table in the always-loaded instructions.** It costs tokens in every session, and the
  task router of step 6 owns that block. Dropped.

## The design

### The map

The user layer defines the packs. A definition names members, and can carry a description.

```json
{
  "packs": {
    "cloudflare": {
      "skills": ["cloudflare", "wrangler", "workers-best-practices", "durable-objects"],
      "description": "Cloudflare Workers, Durable Objects and wrangler"
    },
    "clerk": { "skills": ["clerk", "clerk-*"] }
  }
}
```

- `skills` lists member names or `*` patterns. A pattern expands against the installed skills,
  with the same rule as the `skills` key.
- `description` is optional text about what the pack covers.

A place entry, a workspace layer or a repo layer turns a pack on with its globs:

```json
{ "packs": { "cloudflare": ["wrangler.*", "src/workers/**"] } }
```

- The value is a list of globs, or `false` to turn off a pack that a farther layer turned on.
- The nearest layer wins for each pack name, as for `skills`.
- In the user layer, `packs` holds definitions. In every other layer and in a place entry, it holds
  globs. The two shapes differ (an object against a list), so a wrong one is refused by name.
- An empty list and `true` are refused when the layer loads. A pointer with no globs would be
  listed in every session, which is an anti-goal.
- `false` for a pack that no farther layer turned on does nothing.
- A glob that holds a `:` is refused when the layer loads, as the house rule bans `:` in
  frontmatter values.
- A definition member, or an installed skill, whose name starts with `pack-` is refused when the
  layer loads.

### The pointer

For each repo target and each pack that resolves to a glob list, `sync` writes one file:
`<repo>/.claude/skills/pack-<name>/SKILL.md`.

```markdown
---
name: pack-cloudflare
description: Pointer to the cloudflare pack — Cloudflare Workers, Durable Objects and wrangler. 4 skills — cloudflare, wrangler, workers-best-practices, durable-objects. Read the one that fits before you act.
paths:
  - 'wrangler.*'
  - 'src/workers/**'
---

<!-- Generated by x442-setup-skill-routing from ~/.agents/skills.json. Do not edit. -->

# cloudflare pack

These skills are off in this repo. Pick the one that fits the task, read its file with the Read
tool, and follow it. Its relative links resolve against its own folder.

| Skill    | File                                         | Use when                       |
| -------- | -------------------------------------------- | ------------------------------ |
| wrangler | /Users/NAME/.claude/skills/wrangler/SKILL.md | (the member's own description) |
```

- The name is `pack-<name>`. No member may start with `pack-`, so a pointer never shares a name
  with a real skill.
- With no `description` in the definition, the description is
  `Pointer to the <name> pack — N skills — a, b, c. Read the one that fits before you act.`
- `paths` is always a YAML list, one double-quoted glob on each line. The quotes keep a leading
  `*` and a comma inside braces intact. The probe checks that Claude Code loads this form.
- Every `:` in the generated description becomes an em dash, as the house rule asks.
- The member table holds each member's description, read from its frontmatter at render time. A
  pipe in it is escaped, and a line break becomes a space. A member that is not installed is left
  out, with a warning.
- The frontmatter reader handles a plain value, a single- or double-quoted value, and a `>`, `>-`,
  `|` or `|-` block. When it cannot read a description, the row says `(no description)`, and
  `sync` warns `pack.member_description`.
- The File column holds the absolute path of the member's `SKILL.md`. It is looked up in the user
  skills folder first, since a personal skill wins, then in the repo's own. The
  pointer is never committed, so an absolute path is safe, and it needs no `~` expansion.
- Members are sorted by name, and the file is byte-stable for the same input.

### Ownership and drift

The render now owns one more thing: the whole of each pointer file. A new ADR, 0037, records
this, and it amends the ownership list of ADR 0035.

- `~/.agents/skills.rendered.json` records a fingerprint of each pointer. The key is
  `<repo>/.claude/settings.local.json#pack-<name>`, so the existing record loop finds a pointer of
  a repo that is no longer a target.
- A pointer whose content differs from its recorded fingerprint is a hand edit. `sync` names it and
  writes nothing, as for an owned key. `sync --discard` replaces it.
- A file at a pointer path with no record is a hand edit too, as an unrecorded key is today.
- A pointer that is recorded but no longer resolved is removed. `sync` deletes that `SKILL.md` by
  name, then removes `pack-<name>/` when it is empty. It deletes nothing that it did not record.
- A pointer that is no longer resolved and was edited by hand is drift, not removed. `sync
--discard` removes it.
- `check` compares each pointer with a fresh render. It reports `PASS`, `FAIL hand edit` or
  `FAIL stale, run sync`, under the check id `repo.pack`.

### The git guard

Before it writes anything, `sync` asks git whether it ignores each pointer path. A pointer path is
`<repo>/.claude/skills/pack-<name>/SKILL.md`.

- The guard applies when the repo is a git work tree and git does not ignore the path.
- Then `sync` names the path, prints the line to add, and writes nothing to any target. It exits 1.
- The guard runs in the same pre-flight pass as the drift check, so the record stays unchanged.
- `--dry-run` reports the same refusal and the same exit code.
- `git check-ignore` answers for a path that does not exist yet, so the guard runs before the first
  write.
- The line is `.claude/skills/pack-*/`, for the repo's `.gitignore` or the global ignore file.
- `check` reports the same case as `FAIL repo.pack_ignored`.

### Checks that keep a pack honest

- A member whose resolved state in that repo is not `off` is listed twice. That covers `on`,
  `name-only` and `user-invocable-only`, and a member that no layer names. `check` warns
  `pack.member_on`. `sync` never changes a member's state; the owner sets it in the map.
- A pack that a layer turns on but that the user layer does not define is skipped. `sync` and
  `check` warn `pack.undefined`.
- A pack whose members are all missing gets no pointer, and a `pack.empty` warning.
- A pattern in a `skills` key never expands to a `pack-*` name. So `"*": "off"` cannot hide a
  pointer. An exact `pack-<name>` entry still applies.

### Docs and tests

- The skill's `SKILL.md` gets a "Packs" section, and "What it owns" gets the pointer files.
- "Not in this version" loses its line about `paths` for domain packs.
- `CONTEXT.md`: the terms **Pack** and **Pack pointer**.
- Unit tests in `test_routing.py` and `test_cli.py`: resolution, render bytes, drift, removal, the
  git guard and the warnings.
- A harness case in `harness/setup-skill-routing-workspace`, with a routed fixture that has one
  pack. The decision "new pattern, so it ships with its own harness case" asks for it.

## Verification

1. Unit tests and the harness case pass. `pnpm run ci` passes.
2. A probe in a fresh session, run by the owner, as on 2026-12-08:
   - Before a match, `pack-<name>` is absent from the listing.
   - After a read of a matching file, it is listed.
   - Invoking it leads the session to read the member's `SKILL.md`, though the member is `off`.
   - Two globs in the quoted YAML list form both match.
3. A second `sync` prints `no change`. A hand edit to a pointer makes `check` fail with
   `hand edit`.
4. Measure one repo that uses `next` and `wrangler` (`acme-web` here). Turn on its two packs.
   Compare with the v1 result. The
   measure is the count of name-cut rows, and whether each pack is listed only after a match. A
   token drop is not expected while the listing is at its budget. It is recorded only if it
   occurs.

## Decided by the owner

- Approach A: one pointer per pack, generated by `sync`, members kept `off`.
- Third-party pack skills keep their frontmatter unedited.
- The pattern ships with its own harness case before any repo uses it.

## Calls made by the author (open to correction)

- The `pack-` prefix for pointer names.
- `packs` as one key with two shapes: definitions in the user layer, globs everywhere else.
- `false` turns off a pack that a farther layer turned on.
- The git guard refuses, not warns, because a committed pointer leaks machine paths.
- Firecrawl stays out of this step.
- The member table carries each member's full description. It loads only when the pointer is
  invoked.

## Left to the builder

- Where the pointer render and the git guard live between `routing.py`, `owned.py` and the CLI.
- The test names and the fixture layout of the harness case. Unit tests cover both branches of the
  git guard. The harness grader may run `git init` in its copy of a fixture to cover one refusal.
- The size of the frontmatter reader, within the forms named above.
- The exact warning wording, within the check ids named above.
