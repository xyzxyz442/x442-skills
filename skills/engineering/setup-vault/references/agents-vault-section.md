# The vault sections of AGENTS.md

Part of [setup-vault](../SKILL.md). Copy the text below the line to `AGENTS.md`, and leave out a section that
the file already has. The text is a start, and the owner of the vault changes it freely.

---8<---

# AGENTS.md

## Vault

This repo is an Obsidian vault. It holds notes, not source code.

| Folder            | Content                                         |
| ----------------- | ----------------------------------------------- |
| `.raw/`           | Source documents. Never change them             |
| `inbox/`          | New sources that wait for ingest                |
| `wiki/concepts/`  | Ideas, patterns and decisions, one on each page |
| `wiki/sources/`   | One summary page for each source                |
| `wiki/entities/`  | People, organizations, products and tools       |
| `wiki/questions/` | Answers to past questions                       |
| `wiki/meta/`      | Ledgers and reports                             |

- **Read order:** `wiki/hot.md`, then `wiki/index.md`, then single pages.
- **Frontmatter:** each note has at least `type`, `status`, `created`, `updated` and `tags`.
- **Links:** use `[[Note Name]]`. Each file name is unique in the vault, so a link needs no path.
- **`wiki/index.md`** is the catalog. Update it when a page is added or removed.
- **`wiki/log.md`** only grows. Add new entries at the top, and never edit a past entry.
- **`wiki/hot.md`** is the summary of recent work. Keep it under 500 words.
- **Writing:** when the `claude-obsidian` plugin is there, change notes through its skills only.

## Commit conventions

Write each commit message as `type(scope): subject`. The rules are in `.tooling/commitlint.config.mjs`. If this
section and that file differ, the file wins.

- **Subject:** lowercase, imperative mood ("add", not "added"), no period at the end.
- **Types:** `feat` `fix` `docs` `style` `refactor` `perf` `test` `build` `ci` `chore` `revert`.
- **Scope:** optional. Allowed: `setup` `config` `deps` `feature` `bug` `docs` `style` `refactor` `test`
  `build` `ci` `release` `other`. Use `docs` for notes.
- **Check:** `.husky/commit-msg` runs commitlint on each commit. Correct the message. Do not use `--no-verify`.
- **Fresh clone:** run `pnpm --dir .tooling run install:dev` once to turn the check on.
