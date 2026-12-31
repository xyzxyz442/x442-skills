---
status: accepted
date: 2026-12-31
---

# A vault is set up by one skill, and its tooling is a plan

A knowledge vault is a git repo of notes. Its owner set one up by hand, and each vault came out different. The tools
for a code repo do not fit: they format notes, and Obsidian lists their packages as notes.

## Decision

**`x442-setup-vault` puts the owners in order and does no work of theirs.** `claude-obsidian` creates the notes.
`initial-project` writes the agent rules. `setup-project-tooling` and `setup-secret-guard` do the rest. The owner sees
one preview and gives one yes.

**The tooling of a vault is a script that prints a plan.** The other modules of `setup-project-tooling` are merges that
an agent applies from text. A preview that must match the result needs a script. `verify-project-tooling.sh` reads the
same plan, so the list of what a vault needs lives in one place.

**Commit linting lives in a hidden `.tooling/` folder.** Obsidian indexes every folder that does not start with a dot.

**A repo is a vault only when it says so.** Its `.claude-obsidian.json` must name its own folder. A code repo can hold
the same file, and it then points to a vault elsewhere. An `.obsidian/` folder counts only without a project file of a
language beside it.

**The script stops when git would commit a key.** Plugins keep keys in their settings files, and one yes for a whole
setup must not commit them. It uses the scanner in the home folder only, because a scanner inside a shared vault is code
of someone else.

**The owner writes the vault map, and an agent never does.** The map decides who may read a vault. The skill prints the
command and the answers.

**Automatic backups are never turned on.** In a shared vault, they put unfinished notes in the history of the team.

## Considered

- **Only `initial-project`, with a branch for a vault.** Rejected. It needs a folder that exists, so it cannot create a
  vault.
- **The full base of `setup-project-tooling`.** Rejected. Prettier rewrites tables and embeds that Obsidian wrote, and a
  `node_modules` folder at the root fills the note list.
- **A hook that starts this skill after `/claude-obsidian:wiki`.** Rejected. The suite cannot change that plugin, and a
  hook on every session costs more than the trigger phrase in the description.

## Consequences

- `x442-ground` skips the agent files at the root of a vault, because they hold rules and not knowledge.
- An older hook of a vault is replaced by its version stamp. A hook that is not ours stays, and the plan says so.
- A vault with plugin settings needs the secret scanner. Without it, the script stops.
- A vault inside a code repo is out of scope. The tooling of that repo applies to its notes.
