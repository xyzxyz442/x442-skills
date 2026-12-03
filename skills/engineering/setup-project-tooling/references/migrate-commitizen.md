# Migrating off commitizen and standard-version

Part of [setup-project-tooling](../SKILL.md). Read it when the repo carries commitizen, standard-version, or conventional-changelog helper packages.

Many repos predate this skill and carry an older stack: commitizen for an interactive commit prompt,
standard-version to bump, tag, and write the changelog, and a handful of conventional-changelog
helpers. standard-version is
[deprecated upstream](https://github.com/conventional-changelog/standard-version#readme), and
release-it covers its job. Detect the stack, then **always prompt** to migrate — never migrate
silently, and never skip the question because of the category.

**Detect** — any one of these is enough:

| Signal                 | Where                                                                                                                                                                                                                                                      |
| ---------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| commitizen             | `commitizen` or a `cz-*` adapter (`cz-conventional-changelog`, `cz-git`, `cz-customizable`, `@commitlint/cz-commitlint`) in `devDependencies`                                                                                                              |
| commitizen config      | `config.commitizen` in `package.json`, or a `.czrc` / `.cz.json` file                                                                                                                                                                                      |
| commitizen hook        | `.husky/prepare-commit-msg` or `scripts/prepare-commit-msg.sh` calling `cz`, or a script whose value is `cz` / `git-cz`                                                                                                                                    |
| standard-version       | `standard-version` (or its fork `commit-and-tag-version`) in `devDependencies`, a `.versionrc*` file, or a script calling it                                                                                                                               |
| conventional-changelog | `conventional-changelog-cli` or a preset package `conventional-changelog-<preset>` (`-atom`, `-angular`, …) — **not** plain `conventional-changelog` (a release-it dependency) and **not** `-conventionalcommits` (the preset the release-it config names) |

**Prompt.** In Claude Code use `AskUserQuestion`, listing what was found and what would be removed:

- **Migrate to release-it (Recommended)** — wire release-it as in [Release automation](../SKILL.md#release-automation-release-it), then remove
  the legacy stack.
- **Keep the legacy tooling** — leave it untouched; the rest of the skill still runs.

State the one behaviour change plainly in the question: commitizen's interactive prompt goes away
and release-it has no equivalent. Commit messages are still enforced by commitlint on
`commit-msg`, so a malformed message is rejected rather than guided.

**Migrate.** Wire release-it first, then remove:

1. `config.commitizen` from `package.json`, and `.czrc` / `.cz.json`.
2. Scripts that call `cz`, `git-cz`, `standard-version`, or `conventional-changelog` — typically
   `commit` and the old `release`, which the release-it scripts replace.
3. The commitizen hook — `.husky/prepare-commit-msg` and `scripts/prepare-commit-msg.sh` — plus any
   `.gitignore` line naming them.
4. `.versionrc*`, after carrying its settings over. A `tagPrefix` other than `v` becomes
   `git.tagName` in `.release-it.json`; release-it already reuses a `v` prefix it finds on the latest
   tag, so the default needs nothing. Custom `types` map to the preset `types` in the release-it
   config. `bumpFiles` (bumping a version outside `package.json`) has no built-in release-it
   equivalent — name it to the user and leave it for them rather than dropping it.
5. The orphaned dev dependencies (below).

Keep `CHANGELOG.md` and the existing tags. The release-it asset already writes to `CHANGELOG.md`,
so new releases are prepended to the history standard-version wrote.

**Orphaned dev dependencies.** Remove a package only when both hold:

- It is in the legacy set: `commitizen`, any `cz-*` adapter, `@commitlint/cz-commitlint`,
  `standard-version`, `commit-and-tag-version`, `conventional-changelog-cli`, and
  `conventional-changelog-<preset>` other than `-conventionalcommits`.
- Nothing references it once steps 1–4 are done. Search the tracked files for the package name,
  excluding the lockfile, `node_modules/`, and `CHANGELOG.md`:

  ```bash
  git grep -l -F PACKAGE -- . ':!*lock*' ':!CHANGELOG.md' ':!package.json'
  ```

  and check `package.json` itself for any key other than its `devDependencies` entry.

Compute the set **after** release-it is wired, so `conventional-changelog` — which release-it needs —
is never mistaken for a leftover. Never remove a package outside the legacy set, however unused it
looks; that is a separate cleanup the user did not ask for. The `husky` package and a `prepare`
hook-install script are handled by
[Migrating a repo wired by an earlier version](../SKILL.md#packagejson--the-hook-install-command), not here.
List every removal in the prompt. Do not reinstall yourself — as under
[Install and activate](../SKILL.md#install-and-activate), tell the user to run the hook-install command, which
reinstalls with the detected manager so the lockfile drops the removed packages.

**Python commitizen** (`[tool.commitizen]` in `pyproject.toml`, or `.cz.toml`) is a different tool:
`cz bump` owns the version in `pyproject.toml`, which release-it cannot bump on its own — it needs
[`@release-it/bumper`](https://github.com/release-it/bumper) pointed at that file. Still ask, but
state that extra plugin in the question and do not mark the migration as recommended: where the
version lives is the user's decision.
