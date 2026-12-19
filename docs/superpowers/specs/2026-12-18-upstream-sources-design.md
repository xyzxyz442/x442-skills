# Upstream sources — design

Status: decisions approved by the owner on 2026-12-18 in a grilling session (Q1 to Q24). The spec
text waits for the owner's review. Handoff: `upstream-sources-watch`. It extends the monthly
upstream watch in [2026-12-16-upstream-watch-design.md](2026-12-16-upstream-watch-design.md).

## Intent

The owner keeps local clones of the repos that x442 adopts skills from. Today nothing pulls them,
and nothing lists a skill that an upstream repo adds. The watch knows only what is already in the
ledger or the skill lock. With this change, one monthly run pulls the clones and lists every new,
changed, moved or removed upstream item. It prints the exact command for each decision. A person
still decides each item. No LLM runs in the tool.

## Terms

- **Source.** A local git clone of an upstream repo, with an optional subfolder. The owner lists
  sources in a local file.
- **Item.** One unit that x442 can adopt from a source. It is a folder that holds a `SKILL.md`, a
  file under `agents/`, or a file under `commands/`.
- **Release.** The upstream commit that the watch compares with and installs from. The section
  "Release" defines it.
- **Decision.** What the owner chose for an item: `adapt`, `input`, `install`, `watch` or `skip`.

## Goals

### One run

- `audit-skills.py upstream` runs three steps in order: pull the sources, discover items, and check
  the ledger and the lock. The existing 30-day reminder covers the whole run.
- It writes one report pair per date, `~/.agents/audit/upstream/YYYY-MM-DD.md` and `.json`. The
  new sections come before the existing ones.

### Sources

- A local file that is never committed, `~/.agents/audit/upstream/sources.json`, lists the sources:
  `{"sources": [{"path": "DIR", "subdir": "SUB"}]}`. `subdir` is optional. It works like
  `skip.json`. x442 never names a machine path, so the file stays local.
- For each source the watch runs `git fetch --tags` and then `git pull --ff-only`.
- The watch skips a source that has local changes, a detached HEAD or a diverged branch. The report
  names the source and the reason. The watch never stashes, resets or switches branches.

### Discovery

- The watch lists every item in each source. An item's ID is `OWNER/REPO/PATH`.
- Only an `agents/` or `commands/` folder at the source root or at a plugin root holds items. A
  folder such as `docs/agents/` does not.
- Hooks and scripts are not items. A change to them shows as one line per source,
  `other files changed`, with the paths.
- Each item has one git tree SHA, from `git rev-parse RELEASE:PATH`. For a single file the SHA is
  the blob SHA.
- A local file, `~/.agents/audit/upstream/seen.json`, keeps the baseline. Each entry holds the
  source repo, the path, the tree SHA, the release, the decision, a one-line reason and a date. An
  `input` decision also names a handoff id.
- The report puts each item in one group:
  - `new`: the path is not in `seen.json`.
  - `changed`: the path is in `seen.json`, and the tree SHA moved.
  - `moved`: an identical tree SHA appears at a new path.
  - `removed`: the path and its tree SHA are gone. An item that was only seen, with no install and
    no ledger entry, is dropped from `seen.json`.
- Each item shows its description, cut to one line, so the report itself is the first triage.
- Each item carries an installed label, from one of three places:
  - `installed (skills lock)` from `~/.agents/.skill-lock.json`;
  - `installed (plugin NAME)` from `~/.claude/plugins/cache`;
  - `adapted` from the ledger.
- The label does not reverse the 2026-12-16 decision that plugin updates are out of scope.

### Release

- The release of a source is the first of these that exists:
  1. The latest tag that is not a prerelease. A tag with a suffix such as `-rc` or `-beta` is a
     prerelease.
  2. The last commit that changed a version manifest inside the source scope, for example
     `plugin.json` or `package.json`.
  3. The pulled HEAD, labelled `untagged`.
- The report and every printed command show which of the three applied.
- Tags come from the clone. A repo with no clone uses `gh api repos/OWNER/REPO/releases` and skips
  drafts and prereleases.
- `changed` means changed between the recorded commit and the release, not HEAD. Commits after the
  release show as one line, `unreleased: N commits`, with no action.
- The watch never proposes a downgrade. When an installed commit is newer than the release, the
  item shows `ahead of release`. A later install moves only to a newer release.

### The existing change check

- When a ledger or lock entry names a repo that has a source, the watch reads the tree SHA from the
  clone. Otherwise it uses `gh api`, as before.
- The watch never calls the `skills` CLI.

### Printed commands

The watch prints a command for each decision. It never runs one.

- Install or update a skill item:

  ```text
  pnpm dlx skills add OWNER/REPO@RELEASE_SHA --skill NAME -g -y --no-telemetry \
    -a claude-code -a github-copilot -a antigravity -a gemini-cli
  ```

  - `RELEASE_SHA` is the full 40-character commit SHA of the release. The CLI accepts a version
    tag or a full SHA as a pin, and nothing shorter. A full SHA cannot move.
  - The pin goes on `OWNER/REPO`, not on a path. With a path, `skills` 1.11.0 reads `PATH@SHA` as
    the folder name, and nothing is pinned. `--skill NAME` selects the item.
  - `-g` is required. Without it, the CLI writes a project lock in the working directory.
  - The `-a` list names only the owner's tools. Without it, an install can go to every agent in
    the lock's `lastSelectedAgents`.

- The CLI installs only folders that hold a `SKILL.md`. An agent or command item therefore takes
  `adapt`, `input`, `watch` or `skip`, never `install`.
- Remove an installed item that is gone upstream: `pnpm dlx skills remove NAME -g --no-telemetry`.
- An adapted entry whose upstream is gone is marked `upstream gone` in the ledger. The x442 copy
  stays. Nothing is deleted.

### Decisions

- `audit-skills.py upstream decide ID adapt|input|install|watch|skip --reason TEXT [--handoff ID]`
  records one decision in `seen.json`. `ID` is the item ID. `input` requires `--handoff`.
- `adapt` keeps the existing flow: the x442 copy and its ledger entry land in one commit.
- An item with a decision shows again only when its tree SHA moves.

### Seed

- `audit-skills.py upstream seed FILE` reads a reviewed report and writes its decisions into
  `seen.json`. The first run uses the manual report of 2026-12-18. The next run then shows only
  real changes, not about 220 new items.
- Every item gets a seed decision:
  - An item named in a report row takes that row's decision. A row that names a group, such as
    "other pstack principles", applies to each item in the group.
  - An item with a ledger entry takes `adapt`.
  - An installed item takes `install`.
  - Every other item takes `watch`, with the reason `baseline 2026-12-18`.
- A row whose decision is not one of the five words is refused. The report says `watch` for a
  possible adaptation, with the reason "adapt only if a gap shows".

### Review session

The `SKILL.md` section "Upstream watch" gains the review steps:

1. Show the report. Triage from the one-line descriptions.
2. Read the full text only of items the person picks, at most 3 per round. Read on the main thread,
   with no subagent.
3. Record each choice with `decide`.

### Plugin migration rule

`SKILL.md` states the rule. A plugin moves to `pnpm dlx skills` only when its skill folders are
self-contained and it ships no agents, MCP server or LSP server. The CLI installs only folders that
hold a `SKILL.md`, so the report lists each hook that a migration would drop. The person decides.

## Non-goals

- No install, update or removal by the tool. It prints the command.
- No call to the `skills` CLI, not even `skills check`. `check` sends telemetry to skills.sh unless
  it is turned off, and it cannot tell an adapted entry from an installed one.
- No install from a local clone. The lock then records no commit, its hash is a content hash and
  not a tree SHA, and `skills update` skips a local source. The watch could not track it.
- No CI job and no scheduled workflow, as in the 2026-12-16 design.
- No automated LLM review.

## Correction to the 2026-12-16 design

Its non-goal says that version 1.11.0 "has no `check` command". That is wrong. `skills` 1.11.0
ships a read-only `check`. The decision still stands, for the reasons in "Non-goals" above. This
change corrects the sentence.

## Verify

- Unit tests build small git repos in a temporary folder. They use no network and no real clone.
  Each test is seen to fail first. The fixtures cover:
  - a tagged repo, an untagged repo with a version manifest, and a repo with neither;
  - a prerelease tag that is skipped;
  - a new, a changed, a moved and a removed item;
  - unreleased commits after a tag;
  - an installed commit ahead of the release;
  - a dirty clone, a detached HEAD and a diverged branch, each skipped and reported;
  - `decide`, `seed`, and an item that shows again only after its tree SHA moves.
- A harness case wraps `verify-audit-skills.sh`.
- A live run over the owner's sources pulls each clone and seeds from the 2026-12-18 report. A
  second run then lists no item that the seed decided.
- `pnpm run ci` and `pnpm run ci:linux` pass.

## Left to the builder

- The JSON layout of `seen.json` and of the new report sections.
- How `moved` is told apart when two paths share one tree SHA.
- How the `seed` command reads the manual report's table.
- Confirm from the `skills` source that a pinned install records the pinned `commit` in the lock.
  The change check needs it. This was not checked on 2026-12-18.
