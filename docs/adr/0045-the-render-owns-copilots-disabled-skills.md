---
status: accepted
date: 2026-12-24
---

# The render owns Copilot's disabled skills

GitHub Copilot CLI reads the skills in `~/.agents/skills`, as other tools do. The routing map did not
reach it, so Copilot listed every skill in every repo. On one machine that was about 10,100 tokens
of descriptions, estimated from their length.

Copilot has a native switch. The `disabledSkills` key of a settings file hides each skill that it
names ([settings reference](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-config-dir-reference)).
Probes on 2026-12-24 with Copilot CLI 1.0.122 showed how it behaves:

- The user, repo and local lists are a union. A repo cannot show a skill that the user file hides.
- An entry matches the `name` in the frontmatter, not the folder. A pattern matches nothing.
- A repo or local list has no effect in a folder that Copilot does not trust, or outside a git repo.

## Decision

**The render owns `disabledSkills` in two files.** They are `~/.copilot/settings.json` and each routed
repo's `.github/copilot/settings.local.json`. Every other key stays. A user opts in with
`"tools": ["claude", "copilot"]` in the user layer. This amends the ownership list of
[ADR 0035](0035-the-routing-map-owns-skilloverrides.md).

**The union decides which file gets a name.** The user file gets only the names that are hidden at
home and in every routed folder. Each repo's local file gets the other names hidden there.

**Only the state `off` hides a skill in Copilot.** Copilot has no name-only state. A disabled skill
also loses its slash command, so `user-invocable-only` and `name-only` skills stay listed.

**A name that the render cannot recognize stays.** A person can turn off a built-in or plugin skill in
Copilot. The map cannot name such a skill, so drift there had no way out that kept the choice. The
render keeps a name that it did not write and that no installed skill declares. To know its own names,
it records the Copilot names themselves, not a fingerprint.

**Trust stays with the person.** The render reads the trusted folders and warns. It never writes
`~/.copilot/config.json`.

## Consequences

- A skill that one place turns on is listed in every folder that the map does not route. To hide it
  in such a folder, add the folder to a place entry.
- The local file names skills on one machine, so it must never be committed. `sync` refuses to write
  it when git tracks it or does not ignore it.
- A hand edit is drift only for a skill that the map rules. The person added the name of an installed
  skill that the map shows, or removed a name that the map hides.
- A skill that is uninstalled leaves the list at the next `sync`, because the record holds its name.
- `sync --discard` also keeps an unrecognized name. The person removes it in Copilot.
- `import` does not read Copilot files. A declared name does not always equal its folder, and the map
  uses folders.
- A later Copilot version can change these rules. The two harness cases do not run Copilot, so they
  cannot find such a change.
