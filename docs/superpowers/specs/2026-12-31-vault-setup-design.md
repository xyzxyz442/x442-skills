# Vault setup — design

**Status:** approved by the owner on 2026-12-31 (approach A with its three defaults).

## Why

A knowledge vault is a git repo of notes. Today the owner sets one up by hand. `claude-obsidian` creates the
folders. Commit linting, agent files and secret rules then go in one by one. The four vaults that exist
already differ. The suite must do this in one run, as it does for a code repo.

The model is a vault that the owner tuned by hand. It holds commit linting in a hidden `.tooling/` folder, one
`commit-msg` hook, ignore and line-ending rules, the shared `AGENTS.md`, and nothing that formats notes.

## Goals

- One request sets up a new vault or finishes an existing one, with one preview and one yes.
- `x442-setup-project-tooling` knows a vault, and its verifier grades one.
- A second run changes nothing.
- `x442-ground` never returns an agent file as a page.

## Not goals

- A sealed vault. It has its own design.
- A vault in a subfolder of a code repo. The tooling of that repo applies there.
- Any change to the vaults that exist. That needs a separate yes from the owner.

## Approaches

| Approach                                                           | For                                              | Against                                    |
| ------------------------------------------------------------------ | ------------------------------------------------ | ------------------------------------------ |
| **A. A new skill `x442-setup-vault`, and a vault mode in tooling** | One command from nothing. One job for each skill | One more skill                             |
| B. `x442-initial-project` detects a vault and does it all          | Fewer skills                                     | It needs a folder, so it cannot create one |
| C. Only the vault mode                                             | Smallest                                         | The owner still chains four skills by hand |

The owner picked A.

## The parts

### 1. The vault mode of `setup-project-tooling`

A repo is a vault when its root holds `.claude-obsidian.json`. It is also a vault when its root holds
`.obsidian/` and no project file of a language (`package.json`, `pyproject.toml`, `Cargo.toml`, `go.mod`,
`tsconfig.json`). The test runs before the language tests.

`scripts/vault-tooling.py VAULT` prints the plan and writes nothing. `--apply` writes it:

| Path                                        | Rule                                                                                      |
| ------------------------------------------- | ----------------------------------------------------------------------------------------- |
| `.tooling/package.json`                     | Create it, or add only the missing script and dependencies                                |
| `.tooling/commitlint.config.mjs`            | Create it from the shared asset. Keep one that exists                                     |
| `.husky/commit-msg`                         | Create it, or replace one that carries our stamp. Keep a hook of someone else, and say so |
| `.gitignore`                                | Add the missing lines only                                                                |
| `.gitattributes`                            | Create it from the shared asset, or add the missing vault lines only                      |
| `.obsidian/app.json`                        | Add the agent files that exist at the root to `userIgnoreFilters`                         |
| `.obsidian/snippets/hide-project-files.css` | The same list, for the file explorer                                                      |
| `.obsidian/appearance.json`                 | Turn the snippet on                                                                       |
| `.obsidian/plugins/obsidian-git/data.json`  | Only when it exists: replace a backup message that commitlint would refuse                |

- **Automatic backups stay as they are.** The script never installs the plugin and never changes an interval.
- **Keys.** A plugin settings file that git would commit and that holds a credential stops `--apply` before the
  first write. The script names the file and never the value. The settings file of the Local REST API plugin
  always holds a key, so the ignore rules name it. A file that git already tracks needs the owner.
- **Extra tools.** The plan lists tools for code that a vault does not need, such as Prettier files at the root.
  The script never removes one. The agent moves them to the trash after a separate yes.

The verifier grades a vault with its own section instead of the sections for `package.json`, lint-staged, the
editor and releases.

### 2. The skill `x442-setup-vault`

1. Choose the folder, and check that it is not sealed and not inside another repo.
2. Preview: the dry run of `claude-obsidian`, the plan of the vault mode, and a list of the agent files.
3. Ask for one yes, which covers the whole preview, the download of commitlint and one local commit.
4. Create or adopt the vault with `claude-obsidian`, then `git init` when there is no repo.
5. Write the `## Vault` section of `AGENTS.md` from a template. The owner owns that text afterwards.
6. Run `x442-initial-project`. Its chain runs the vault mode and `x442-setup-secret-guard`.
7. Run `scripts/verify-vault.sh`, then commit. It never adds a remote and never pushes.
8. Print the map command with the answers to give. The owner runs it, because an agent that writes the map
   could give itself a vault.

`claude-obsidian` is needed to create or adopt a vault. Without it, the skill stops and says how to install it.
A teammate who clones a finished vault needs only the hook install command.

### 3. Changes to the skills around it

- `x442-initial-project` skips the code graph and the handoff board in a vault. In a vault, its marker for the
  tooling skill is `.tooling/commitlint.config.mjs`.
- `x442-ground` skips `AGENTS.md`, `CLAUDE.md`, `ANTIGRAVITY.md` and `GEMINI.md` at the root of a vault.

## Starting on its own

The new skill calls `claude-obsidian`, so that direction always works. In the other direction, its description
names `/claude-obsidian:wiki`, so an agent should offer it afterwards. That is not certain, because the suite
cannot change that plugin.

## Checks

- Unit tests for each row of the table, for the key stop, and for a second run that changes nothing.
- A finished vault as a harness fixture, graded with no failure and no warning.
- A vault that `claude-obsidian` creates in a scratch folder, set up end to end, with one good and one bad commit.

## Calls made while writing

- The vault mode is a script. The rest of that skill has none, but a preview that must match the result needs one.
- pnpm is fixed for `.tooling/`, because a vault has no package manager of its own to detect.
- In a vault, Copilot loads the rules from `.github/copilot-instructions.md`. No `.vscode/` folder is added.
