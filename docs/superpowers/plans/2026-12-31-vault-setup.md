# Vault setup implementation plan

> **For agentic workers:** implement this plan task by task, test first. Steps use checkbox syntax.

**Goal:** set up a knowledge vault in one run, with commit linting, agent files and secret rules.

**Architecture:** a script gives `setup-project-tooling` a vault mode, and its verifier grades one. A new skill,
`x442-setup-vault`, chains `claude-obsidian`, `x442-initial-project` and that mode.

**Tech stack:** Python 3.9 standard library, bash 3.2, Markdown.

**Spec:** [the design](../specs/2026-12-31-vault-setup-design.md)

## Global constraints

- No real vault, project, team or machine path in any file or commit message. Use `acme` names.
- The payload edit moves `setup-project-tooling` from 21 to 22 in the same commit.
- `python3 -I` for every inline or shipped Python call. No `rm -r` in any script.
- Nothing changes a real vault. Every test uses a scratch folder and a scratch `HOME`.

## Review focus

- A settings file with a comment or broken JSON: stop with its name, before the first write.
- A `commit-msg` hook of someone else: keep it and report it.
- A `.gitignore` with no final newline: the added lines do not join the last line.
- A vault path with a space, and a vault that is a symlink.
- A code repo that people also open in Obsidian: it stays a code repo.

## Tasks

### Task 1: `vault-tooling.py`

**Files:** create `skills/engineering/setup-project-tooling/scripts/{vault-tooling.py,test_vault_tooling.py}` and
`assets/vault/{package.json,commit-msg,gitignore,gitattributes}`. Modify `scripts/payload.version` and
`assets/husky.sh` (the stamp), `scripts/ci.sh`.

**Interface:** `vault-tooling.py VAULT [--apply]`. Exit 0 is done, 1 is a refusal, 2 is a usage error. Each plan
line is `create|update|keep|extra|stop PATH: REASON`.

- [ ] Write the tests: one for each row of the design table, the key stop, the second run, and the review focus.
- [ ] Run them and see them fail. Write the script. Run them and see them pass.
- [ ] Test the hook with a real commit in a vault with commitlint installed.
- [ ] Commit.

### Task 2: the verifier and the fixture

**Files:** modify `scripts/verify-project-tooling.sh`, `harness/setup-project-tooling-workspace/{grade.py,evals/evals.json}`.
Create `fixtures/vault-scaffolded/`.

**Interface:** findings `vault.detected`, `vault.commitlint`, `vault.hook`, `vault.devdeps`, `vault.ignore`,
`vault.raw_bytes`, `vault.agent_files_hidden`, `vault.backup_message`, `vault.root_tooling`.

- [ ] Add the fixture and the eval case. See the grader fail.
- [ ] Add the vault section and skip the sections for code. See the grader pass, and the other fixtures too.
- [ ] Commit.

### Task 3: `x442-ground` skips agent files

- [ ] Add `test_agent_files_at_the_root_are_not_pages` to `test_pages.py`. See it fail.
- [ ] Skip the four names at the root in `pages.py`. See it pass. Commit.

### Task 4: `x442-setup-vault` and the chain

**Files:** create `skills/engineering/setup-vault/{SKILL.md,references/agents-vault-section.md,scripts/verify-vault.sh}`
and `harness/setup-vault-workspace/`. Modify `initial-project/SKILL.md`, `setup-project-tooling/SKILL.md`, and add
`references/vault.md`.

- [ ] Write the fixture, the grader and `verify-vault.sh`, and see each check fail on a bare vault.
- [ ] Write the skill text and the chain rules. Commit.

### Task 5: the records

- [ ] ADR 0053, `CONTEXT.md`, the catalogs, the harness docs and the READMEs. Commit.

### Task 6: end to end

- [ ] Create a vault with `claude-obsidian` in a scratch folder, and run the whole flow on it.
- [ ] Make one good and one bad commit. Run the flow again and see no change.
- [ ] Run `pnpm run ci` and `pnpm run ci:linux`, then one fresh review of the branch.
