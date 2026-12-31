# Knowledge vault

Part of [setup-project-tooling](../SKILL.md). Read it when Step 1 detects a vault.

A knowledge vault is a git repo of notes that people open in Obsidian. It needs commit linting and git hygiene.
It has no code, so nothing here formats, lints or releases it.
[`x442-setup-vault`](../../setup-vault/SKILL.md) creates a vault and then runs this mode.

- **Detect** → `.claude-obsidian.json` at the root with `"vault": "."`. Also a vault: `.obsidian/` at the root, with
  no project file of a language beside it. Test for a vault before any language.
- **Not a vault** → a `.claude-obsidian.json` that points to another folder, or a code repo that people also open in
  Obsidian. Set those up as code.
- **Do not ask for a category**, and apply nothing of the common base by hand. The script below does it all.

## Apply

```bash
python3 -I SKILL_DIR/scripts/vault-tooling.py VAULT         # print the plan, and write nothing
python3 -I SKILL_DIR/scripts/vault-tooling.py VAULT --apply # write the plan
```

1. Ask the owner to close Obsidian. An open Obsidian can write its old settings back.
2. Print the plan, show it, and wait for a yes.
3. Run it with `--apply`. A second run says that the vault has all of its tooling.
4. Run `pnpm --dir .tooling run install:dev` in the vault. It downloads commitlint, and it sets `core.hooksPath`.
   Until then, the hook refuses each commit and prints this command.
5. Commit `.tooling/pnpm-lock.yaml` with the rest.

| Path                                       | What the script does                                                                    |
| ------------------------------------------ | --------------------------------------------------------------------------------------- |
| `.tooling/package.json`                    | Creates it, or adds the script and the dependencies that it lacks                       |
| `.tooling/commitlint.config.mjs`           | Creates it from the shared rules. Keeps one that exists                                 |
| `.husky/commit-msg`                        | Creates it, or replaces an older one of ours. Keeps a hook of someone else, and says so |
| `.gitignore`, `.gitattributes`             | Adds the missing lines                                                                  |
| `.obsidian/app.json`, `appearance.json`    | Hides the agent files that exist at the root, together with one CSS snippet             |
| `.obsidian/plugins/obsidian-git/data.json` | Only when it exists: replaces a backup message that commitlint refuses                  |

## Why it differs from a code repo

- **Commit linting lives in `.tooling/`.** Obsidian indexes every folder that does not start with a dot. A
  `node_modules` folder at the root fills the note list.
- **The hook adds the folders of Homebrew to `PATH`.** Obsidian starts git without the `PATH` of a terminal.
- **Nothing formats a note.** Prettier rewrites tables, lists and embeds that Obsidian wrote.
- **`.raw/` is stored byte for byte.** A source never changes, and its hash is in the ledger.

## Lines that need you

- `keep` → the file stays. For a hook that is not ours, tell the owner that commitlint may not run.
- `extra` → a tool for code at the root. Show the list. Move a file to the trash only after a yes of its own, and
  leave one that the vault uses.
- `stop` → nothing is written. Correct the file that it names, and run the plan again.

**A `stop` about a key.** Git would commit the settings of a plugin that hold a credential. Never open the file with
the Read tool, and never print the value. Add the path to `.gitignore`. When git already tracks the file, the key is
in the history. The owner then stops tracking it and replaces the key.

The script needs the scanner that [`setup-secret-guard`](../../setup-secret-guard/SKILL.md) installs in the home
folder. Without it, a vault with plugin settings stops.

## Verify

`verify-project-tooling.sh` reads the same plan, so an empty plan is a finished vault. The section for a vault
replaces the sections for `package.json`, lint-staged, the editor and releases. `vault.installed` warns in a clone
where the commit check is not active yet.
