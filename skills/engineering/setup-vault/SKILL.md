---
name: x442-setup-vault
description: >-
  Use when a knowledge vault must be created or finished — "set up a vault", "initialize my second
  brain", "make this Obsidian vault like the others", "lint the commits of my vault", or right after
  the wiki skill of claude-obsidian created or adopted one. Calls claude-obsidian for the notes, then adds the
  agent rules, commit linting, ignore rules and secret rules, with one preview and one yes. Not for a
  sealed vault, or for notes inside a code repo. Chains initial-project, setup-project-tooling and
  setup-secret-guard, and before ground.
---

# setup-vault

> **Status: beta.** Read the preview before you say yes. The skill adds files and removes none.

A **vault** is one git repo of Markdown notes with one audience. This skill takes a folder from nothing,
or from a vault with notes only, to a vault that people and agents can share.

Each part has one owner. This skill only puts them in order:

| Part                                               | Owner                                                                                     |
| -------------------------------------------------- | ----------------------------------------------------------------------------------------- |
| Folders, notes, index and log                      | the `claude-obsidian` plugin, skill `claude-obsidian:wiki`                                |
| `AGENTS.md` and the file of each AI tool           | [`initial-project`](../initial-project/SKILL.md)                                          |
| Commit linting, ignore rules, settings of Obsidian | [the vault mode](../setup-project-tooling/references/vault.md) of `setup-project-tooling` |
| Secret rules                                       | [`setup-secret-guard`](../setup-secret-guard/SKILL.md)                                    |
| Which folder may read the vault                    | the owner, with [`ground`](../../sdlc/ground/SKILL.md)                                    |

A vault gets no code graph, no handoff board of its own, no formatter and no release tool.

## Prerequisites

- `git`, `bash`, `python3` 3.9 or later, Node, and `pnpm` for commit linting.
- The `claude-obsidian` plugin, to create or adopt a vault. Without it, stop and give the user its
  [install page](https://github.com/AgriciDaniel/claude-obsidian). Do not build the folders by hand.
  A vault that already holds `.claude-obsidian.json` does not need the plugin here.

`SKILL_DIR` is the folder that holds this `SKILL.md`, and `TOOLING_DIR` is the folder of
`setup-project-tooling`.

## Before you start

Stop when one of these is true, and say which one:

- **The vault is sealed.** This skill does not support it. Do not ask for its name, its folder or a secret.
- **The folder is inside another repo.** The tooling of that repo applies to those notes.
- **The folder is a code repo** that people also open in Obsidian. Use `initial-project` there.
- **A file that the preview changes has changes with no commit.** Ask the owner to commit them first.

Ask the owner to close Obsidian for this vault. An open Obsidian can write its old settings back, and a
backup plugin can commit in the middle of the run.

## Steps

1. **Ask two things at most:** the folder, and which AI tools the vault gets. Preselect the tools whose files exist.
   Take a purpose from what the user said.
2. **Preview the notes.** When the folder has no `.claude-obsidian.json`, invoke `claude-obsidian:wiki` for its
   dry run. Use `init` for a new folder, and `adopt` for a vault that has notes. Give the current UTC time.
3. **Preview the rest.** This command writes nothing, and it also works on a folder that does not exist yet:

   ```bash
   python3 -I TOOLING_DIR/scripts/vault-tooling.py VAULT
   ```

4. **Show one list, and ask for one yes.** The list holds the folder, the paths of both previews and the agent
   files. It also names the download of commitlint from the npm registry, and one local commit. Say that nothing
   is pushed.
5. **Create the vault.** Apply the reviewed plan of `claude-obsidian` with its hash. Then run `git init` when the
   folder is not a repo.
6. **Write the rules of the vault.** Add the sections of
   [agents-vault-section.md](references/agents-vault-section.md) that `AGENTS.md` lacks. A vault that describes its
   folders in its own words keeps that text, under any heading. Correct the folder table to the folders that exist.
   The owner owns this text from now on.
7. **Run `initial-project`** for the chosen tools. Its chain runs the vault mode and the secret rules. The yes of
   step 4 covers its questions, so do not ask them again.
8. **Turn the commit check on:** `pnpm --dir .tooling run install:dev`.
9. **Check:** `bash SKILL_DIR/scripts/verify-vault.sh VAULT`. Correct each failure before the commit.
10. **Commit** only the paths that this run wrote, with `chore(setup): initialize the vault`. For a vault that had
    commits, use `chore(setup): finish the vault setup`. Add no remote, and do not push.
    Leave notes that the owner has not committed to the owner.
11. **Give the owner the map command** from the next section, with the answers filled in.

These need a yes of their own, because the preview does not cover them:

- Replacing a file that `claude-obsidian` reports as a conflict.
- Moving the tools for code that the plan lists as `extra` to the trash. Show each one first. Use `trash`.
- Installing the secret guard in the home folder, when `~/.claude/bin/redact-view` is absent.
- Any `stop` line about a key. The owner decides, because a key in the history must be replaced. Never print
  the value.

## The vault map

Until the owner adds the vault to the map, no folder may read it through `ground`. Print the command below and
the answers to give. **Never run it, and never edit the map.** An agent that writes the map could give itself a
vault.

```bash
python3 -I GROUND_DIR/scripts/knowledge.py init
```

| Question                        | Answer to propose                                                     |
| ------------------------------- | --------------------------------------------------------------------- |
| Name                            | the name that the owner uses                                          |
| Preset                          | `public` for general concepts, and `internal` for everything else     |
| Folder of the vault             | the folder of this run                                                |
| Folders that may read it        | the workspaces that need it, and the vault folder itself              |
| Highest level, and saving to it | the level of the preset, and yes only where work should save pages    |
| Paths to exclude                | folders that are private in this vault. The agent files need no entry |

## A vault that a team shares

A teammate who clones a finished vault runs one command, and needs no plugin and no skill for it:

```bash
pnpm --dir .tooling run install:dev
```

Until then, the hook refuses each commit and prints that command. GitHub Copilot reads
`.github/copilot-instructions.md`, which points to the same `AGENTS.md`.

This skill never turns automatic backups on. In a shared vault, they put unfinished notes in the history of
the team. When the plugin is there, only a message that commitlint refuses changes.

## Run it again

A second run changes nothing in a finished vault. Use it after an update of these skills, or to finish a vault
that someone started by hand.
