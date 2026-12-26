---
name: x442-audit-skills
description: >-
  Use when the installed skill set changed or is about to change — "audit my skills", "scan this
  skill before I install it", "is this plugin safe", "what changed in my skills since the last
  audit", "skill suite retro", "what changed upstream", "pull my source clones", "upstream check
  due", or before and after a big x442 release. Snapshots every installed skill, plugin and MCP
  server, diffs two snapshots, gates a third-party source with SkillSpector static, and each month
  pulls source clones and lists new and changed upstream items. No LLM runs. Chains after
  check-skill.
---

# audit-skills

> **Status: beta.** The audit writes only under `~/.agents/audit/`, with three exceptions.
> `upstream` pulls the source clones that `sources.json` lists. `upstream accept` edits the ledger
> the report names. `upstream install-reminder` adds one hook to `~/.claude/settings.json`, after
> it asks. It never edits a skill, a plugin or a baseline file.

The suite audit is the retro for the skill suite itself. [check-skill](../check-skill/SKILL.md)
grades one skill in its repo at commit time, and it blocks. This skill looks at everything installed
on the machine, compares it with the last audit, and proposes changes. It never blocks. A person
decides what to apply.

Read [ADR 0036](../../../docs/adr/0036-a-suite-audit-finding-is-known-by-its-fingerprint.md) before
you change the finding identity, the folder hash or the audit folder layout.

## When to use

| Trigger                                         | Run                                        |
| ----------------------------------------------- | ------------------------------------------ |
| Before you adopt a third-party skill or plugin  | `gate SOURCE`                              |
| Before and after a big x442 change or release   | `snapshot`, then `snapshot` and `diff`     |
| After the monthly upstream watch pulls changes  | `snapshot` and `diff`                      |
| A person asks what changed in the installed set | `snapshot` and `diff` against the last one |
| Monthly, or a session says `upstream check due` | `upstream` (see "Upstream watch")          |

## The command

```text
python3 -I SKILL_DIR/scripts/audit-skills.py COMMAND [--audit-dir DIR]
```

| Command                                      | What it does                                                    |
| -------------------------------------------- | --------------------------------------------------------------- |
| `snapshot`                                   | Writes one snapshot of the installed set for one project.       |
| `import DIR`                                 | Turns a hand-made step-1 folder into a snapshot.                |
| `diff [OLD NEW]`                             | Compares two snapshots, by default the two newest scanned ones. |
| `gate SOURCE`                                | Scans a git URL, a folder or a zip before you install it.       |
| `accept IDENTITY --skill NAME --reason TEXT` | Records a finding that stays, with a reason.                    |
| `check`                                      | Read-only check of the newest snapshot. The verifier wraps it.  |
| `upstream`                                   | Pulls source clones and lists new and changed upstream items.   |
| `upstream accept ID [--commit SHA]`          | Records the decision on one changed entry.                      |
| `upstream decide ID WORD --reason TEXT`      | Records one decision on one item. Add `--handoff ID` for input. |
| `upstream seed FILE`                         | Writes a reviewed report's decisions into `seen.json`.          |
| `upstream install-reminder [--remove]`       | Adds or takes out the session-start reminder.                   |

`snapshot` takes these flags:

- `--project DIR` names the project. Overrides and plugins differ per repo. The default is the
  current folder. A diff of two different projects says so at the top. It then compares no
  listed states and no project skills, because those depend on the project. Cost totals and
  security findings still include each project's own skills.
- `--context FILE` and `--skill-doctor FILE` name the person's pasted output (see below).
- `--skip-security` skips the scan, for a quick cost check. A diff against such a snapshot reports no
  finding as new. When the newest snapshot scanned, the default diff passes over a skipped one.
- `--jobs N` runs N scans at once. The default is 4.
- `--scan-timeout S` stops one scan after S seconds. The default is 120, and 0 means no limit.
- `--reuse-days N` and `--rescan` control reuse. Reuse is described below.

Exit codes:

- `0` means done.
- `1` means `check` failed or the gate verdict is not SAFE.
- `2` means a usage error, a missing input, or an incomplete gate.

## The before/after flow

1. Ask the person to run `/context` and `/skill-doctor` in a Claude Code terminal session.
2. Ask the person to save each output to a file.
3. Run `snapshot` with `--context FILE --skill-doctor FILE` before the branch starts.
4. Do the change. Merge it.
5. Repeat steps 1 to 3 after the merge.
6. Run `diff`. It writes `diff.md` and `diff.json` into the newer snapshot folder.
7. Show the person the printed summary and the path of `diff.md`.

No script can capture `/context` or `/skill-doctor`. `/skill-doctor` runs only in the terminal
CLI and prints only to the screen; the editor extensions report it as not found. The skill reads
its columns as printed, or as a markdown table. Without the files, the use part says "not provided". A paste
that does not parse is kept as raw text.

## What leaves the machine

Say this to the person before the first scan.

| Part                    | What leaves the machine                                                                 |
| ----------------------- | --------------------------------------------------------------------------------------- |
| Inventory, cost, use    | Nothing.                                                                                |
| SkillSpector static     | Dependency names and versions, to OSV.dev. No file content.                             |
| `gate` on a URL         | A `git clone` of that URL.                                                              |
| Quality (`check-skill`) | Nothing.                                                                                |
| `upstream`              | `git fetch` of each source clone. `gh api` reads: repo names, folder paths and commits. |

The audit never runs the SkillSpector LLM stage or agent-scan. It reads MCP configs and never
starts an MCP server. A snapshot records an MCP server by name, scope and transport only, because
`env`, `args`, headers and URLs can hold credentials.

## The snapshot

Each snapshot is a folder `~/.agents/audit/YYYY-MM-DD/` with a `snapshot.json` of five parts.

- **Inventory**: every skill a session in the project can load, every installed plugin, every MCP
  server, and Copilot's skill folders. Each skill has a hash of its folder.
- **Cost**: listing characters per skill and per group. Tokens are characters divided by four.
- **Use**: the parsed `/context` and `/skill-doctor` output.
- **Security**: the SkillSpector static verdict and findings per skill.
- **Quality**: `check-skill` tier 0 counts, for skills in a repo with a `.check-skill.json`.

The scan is the slow part. One large skill can take minutes. So `snapshot` reuses the previous
report when all of these hold:

- the skill folder hash is equal;
- the SkillSpector version is equal;
- the scan ran at most 30 days ago (a reused report keeps the time of its first scan);
- the previous scan finished.

New advisories reach OSV.dev all the time, so reuse has an age limit. A scan that timed out or
failed is never reused. The diff lists it on its own line, never as "no findings".

## Triage

The diff is the report. It shows new security findings only, verdict changes and the cost change.
It also shows skills added or removed, listed states that changed, and plugins that moved. Last, it
shows folders that changed and skills that became unused.

A skill whose scan timed out or failed in the old snapshot has no earlier result. Its findings are
listed under "No earlier result", not as new findings.

For each finding, pick the first fix in this order that removes it:

1. A structural change to the skill or the install.
2. A check that catches it, such as a `check-skill` rule.
3. A hook.
4. A test.
5. A line in `AGENTS.md`.

The person picks. A finding that stays is accepted with a reason:

```text
python3 -I SKILL_DIR/scripts/audit-skills.py accept 'E1|SKILL.md|FINGERPRINT' --skill NAME --reason "why it is safe"
```

An accepted entry covers the count of that finding in the newest scanned snapshot. A higher count later is
new again. Nothing removes an accepted entry.

## Upstream watch (monthly)

x442 uses an upstream in three ways. It adapts text into its own files, listed under `entries` in the
committed ledger `.agents/upstream.json`. It depends on a tool and copies nothing from it, listed
under `dependencies` in the same ledger. It also installs skills with `pnpm dlx skills`, recorded in
`~/.agents/.skill-lock.json`. The owner keeps a local clone of each upstream repo. The watch
pulls those clones and lists what is new or changed. It prints the command for each decision and
never runs one. No LLM runs.

```text
python3 -I SKILL_DIR/scripts/audit-skills.py upstream [--ledger FILE] [--lock FILE]
```

One run does three steps in order:

1. Pull each source clone that `sources.json` lists.
2. Discover the items in each clone, and group them against `seen.json`.
3. Check each ledger and lock entry against the latest release.

Run it from the x442 checkout, so it finds the ledger. Two local files hold the state. Never commit
them, and never name a machine path in x442.

- `~/.agents/audit/upstream/sources.json` lists the clones:
  `{"sources": [{"path": "DIR", "subdir": "SUB"}]}`. `subdir` is optional.
  Two entries may share one `path` with different `subdir` values. Two different paths for one
  repo stop the run, and the error names both paths. The repo comes from the `origin` URL.
- `~/.agents/audit/upstream/seen.json` is the baseline. Each entry keeps the item's tree SHA, the
  release, the decision, a one-line reason and a date. The run, `decide` and `seed` write it. Do
  not edit it by hand. A decision outside the five words, or bad JSON, stops the run, and the
  verifier fails.

The run writes `~/.agents/audit/upstream/YYYY-MM-DD.md` and `.json`. The source sections come
before the ledger and lock sections.

### Dependencies

A dependency records why x442 uses a tool, and what x442 does about its limits. Each row names the
upstream paths behind it:

- `relies_on` holds a strength: `what` and `paths`.
- `works_around` holds a limit: `limit`, `ours`, `drop_when` and `paths`.

The run compares those paths at the recorded commit with the latest release of the local clone. A
dependency with no clone in `sources.json` shows as `unreachable`. The report gives two lists:

- **Check that this still holds** names each strength whose paths changed. Test it before you update.
- **Maybe no longer needed** names each limit whose paths changed, with its `drop_when` text. Remove
  the workaround only when that text is true.

After the review, `upstream accept ID` moves the recorded release and commit. It never edits a row,
and it never updates the tool.

### Pull and release

For each source, the watch runs `git fetch --tags`, then `git pull --ff-only`. It never stashes,
resets, switches or merges.

- The watch skips a source that has local changes, a detached HEAD, a diverged branch, or a branch
  ahead of upstream. It also skips a folder that is not a git repo. It also skips a source where
  `git pull --ff-only` fails (`pull failed`).
- The report names each skip and its reason. The items of a skipped source stay as they are in
  `seen.json`.
- A failed fetch, such as offline, does not stop the run. The source shows `fetch failed` in its
  `not pulled` reason. The watch then reads the clone as it is. It does the same for a branch with
  no upstream branch (`no upstream branch`).
- The release of a source is the first of these three that exists. The report shows which one
  applied.
  1. The newest version tag that is merged into HEAD. A version tag is digits and dots, with an
     optional leading `v`, such as `v1.2.0`.
  2. The last commit in scope that changed a `plugin.json` or `package.json`.
  3. HEAD, labelled `untagged`.
- Commits after the release show as one line, `unreleased: N commits`. They need no action.
- The watch never proposes a downgrade. An installed commit that is newer than the release shows as
  `ahead`, with no install command.

### Items and groups

An item is a folder that holds a `SKILL.md`, a `*.md` file in `agents/`, or a `*.md` file in
`commands/`. The `agents/` and `commands/` folders count only at the source root or at a plugin
root. The item ID is `OWNER/REPO/PATH`. An item whose path has a folder named exactly `test`,
`tests`, `fixtures` or `testdata` is left out. A folder named `examples` is not. Hooks and scripts
are not items. A change to them shows as `other files changed`, with the paths.

The report puts each item in one group:

- `new`: the path is not in `seen.json`.
- `changed`: the path is there, and its tree SHA moved.
- `moved`: an identical tree SHA appears at a new path.
- `removed`: the path and its tree SHA are gone from the release.

Two items with one tree SHA are never paired by guess. That case shows as one `new` and one
`removed`. A `removed` item that was only seen drops out of `seen.json`. An item with a decision
shows again only when its tree SHA moves. An item that `seen.json` holds in a test folder is
still in the release, but discovery leaves it out. It shows once under `removed` as
`now skipped (test folder)`, with no command. Then it drops out of `seen.json`, even with a label.

Each item shows its kind, its description cut to one line, and a label when one applies:
`installed (skills lock)`, `installed (plugin NAME)` or `adapted`. The labels do not reverse the
earlier decision that plugin updates are out of scope.

### Printed commands

- A new skill item gets the install command. A changed or moved skill gets it only when its
  decision is `install` or the skills lock holds it. An agent or command item never gets one,
  because the CLI installs only folders that hold a `SKILL.md`.
- A name or repo is safe when it starts with a letter or digit. After that it holds only letters,
  digits, `.`, `_` and `-`. The repo is `OWNER/REPO`, and each part follows that rule. Any other
  name shows as `(no command — unsafe name)`. The note means: read the skill, then install it by
  hand.
- A clone whose `origin` is not on `github.com` shows `(no command — not a GitHub origin)`. The
  `skills` CLI reads GitHub only. The watch still discovers and lists its items.
- Each command line ends with the release kind that it pins, such as `(release: tag)`. The kind is
  `tag`, `manifest` or `untagged`.
- An item that is `ahead` shows `ahead of release` and has no command.
- A removed item that the skills lock holds gets the remove command. A `now skipped` item does not.

```text
pnpm dlx skills add OWNER/REPO@RELEASE_SHA --skill NAME -g -y --no-telemetry -a claude-code -a github-copilot -a antigravity -a gemini-cli
pnpm dlx skills remove NAME -g --no-telemetry
```

`RELEASE_SHA` is the full 40-character commit SHA of the release. The pin goes on `OWNER/REPO`,
never on a path. The person runs the command. It replaces `npx skills update NAME -g`.

A repo with no clone gets its release commit from `gh`, which resolves the release tag to a commit.
If `gh` cannot find that commit, the line shows `(no command — release commit not found)`.

### Review

Do the review with the person on the main thread. Never hand it to a subagent.

1. Show the report. Triage from the one-line descriptions.
2. Read the full text only of items the person picks, at most 3 per round.
3. Record each choice with `upstream decide ID WORD --reason TEXT`. The words are `adapt`, `input`,
   `install`, `watch` and `skip`. `input` needs `--handoff ID`.

An agent or command item takes `adapt`, `input`, `watch` or `skip`, never `install`.

- **Install or update** a skill: the person runs the printed command, then you run `decide` with
  `install`. The lock moves, so the next run shows the entry as `current`.
- **Adapt** an upstream change: edit the x442 copies the entry lists and their `Source:` lines. For
  a ledger entry, run `upstream accept ID`. It moves the ledger commit to the newest listed commit.
  For a source item, run `upstream decide ID adapt --reason TEXT`.
- **Changed with no commits**: an adapted entry can show `changed (0 commits)`. The ledger
  recorded it against HEAD, and the run now compares it with the release tree. Run
  `upstream accept ID`. If it says `lists no commit`, add `--commit SHA` with the full release
  commit.
- **Ignore** a change: for a lock entry, run `upstream accept ID`. The upstream tree goes to
  `~/.agents/audit/upstream/accepted.json` until the lock moves. For a source item, `accept` does
  not apply. Run `upstream decide ID skip --reason TEXT`.
- **Gone upstream**: for an adapted entry in state `gone`, run `upstream accept ID`. It writes
  `"upstream": "gone"` into the ledger entry. The x442 copy stays, and nothing is deleted.

Commit the ledger change with the adapted files. After an install, run `snapshot` and `diff` over
the installed skills.

### Seed

The first run lists every upstream item as `new`. Write a reviewed report to a file with a
`## Seed` table, then run `upstream seed FILE`. The table has the columns `Item`, `Decision`,
`Reason` and `Handoff`.

- `Item` is an item ID or a glob, in backticks. The first matching row decides an item.
- `Decision` is one of the five words. `input` needs a `Handoff`. Every row needs a `Reason`.
- A `|` inside a cell splits it. Write `\|` for a literal `|`.
- An item that no row names takes `adapt` when the ledger lists it. It takes `install` when it is
  an installed skill, with the reason `installed (LABEL)`, such as `installed (skills lock)`. All
  other items take `watch`, with the reason `baseline DATE`.
- A row that gives `install` to an agent or command item is refused.

The next run then lists only real changes.

### Plugin migration

A plugin moves to `pnpm dlx skills` only when its skill folders are self-contained and it ships no
agents, MCP server or LSP server. The CLI installs only folders that hold a `SKILL.md`. So the
report lists each hook that a migration would drop. The person decides.

### Other settings

Some installed skills belong to another suite, such as a team's internal repos. Keep them out with
a local file, `~/.agents/audit/upstream/skip.json`: `{"owners": ["OWNER"]}`. The watch then skips
every installed skill whose source repo has that owner, before any `gh` call. The report gives only
a count of skipped entries. Never commit this file, and never name such an owner in x442.

The report also lists each `Source:` line that names a commit but is missing from the ledger, or
names another commit. A file that several entries list may carry a `Source:` line for each of them.
A line is checked against the entry whose folder name it contains.

A run that read a source writes `YYYY-MM-DD.json` and `.md`. A second run on the same day never
replaces the first report. It writes `YYYY-MM-DD.2.json` and `.md`, then `.3`, and so on.
`accept`, `decide` and `seed` read the latest run. The reminder counts only `YYYY-MM-DD.json`.

A run where every entry is `unreachable` and no source was read is not a completed run. It goes to
`YYYY-MM-DD.unreachable.md` and `.json`, so it never replaces a report and the reminder stays due.

Install the reminder once: `upstream install-reminder`. At each session start it prints
`upstream check due` when the newest report is more than 30 days old, and nothing otherwise.

## The gate

`gate SOURCE` copies the source into `~/.agents/audit/gate/NAME-YYYY-MM-DD/` and keeps it there as
evidence. It scans every folder that holds a `SKILL.md`, and it scans the whole source once. That
whole-source scan covers a plugin's hooks, scripts and MCP configs. The verdict is the worst scan.
It never runs anything from the source. A scan that timed out or failed gives the verdict
INCOMPLETE and exit 2. A symlink whose target is absolute or outside the source makes a SAFE
verdict CAUTION, and the gate lists it. A clone stops after 300 seconds, and ssh never prompts.
A zip larger than 512 MiB uncompressed is refused. Accepted findings do not apply to a gate.

## The first audit after step 1

The SDLC step-1 folder (`~/.agents/audit/2026-12-08/`) was made by hand. Run `import` on it once.
That folder recorded no folder hashes, plugins or MCP servers. So the first diff against it reports
those as unknown, and the first real snapshot scans every skill.

## Verify

```text
bash SKILL_DIR/scripts/verify-audit-skills.sh [DIR]
```

It checks the newest snapshot under `DIR` (default `~/.agents/audit`). It checks the schema and all
five parts. It checks that MCP entries hold only name, scope and transport. It checks that every
accepted finding has a reason. It checks that every `seen.json` entry holds one of the five
decision words. No snapshot is a skip, not a failure. It writes nothing and ends with a `Summary:`
line.

## Requirements

- `python3` 3.9 or later. Standard library only.
- [SkillSpector](https://github.com/NVIDIA/skillspector) for the security part and the gate. It has
  no PyPI release. Install it with `uv tool install git+https://github.com/NVIDIA/skillspector.git`.
  Without it, the security part says "not available".
- `git`, for `gate` on a URL and for the quality part.
- [`gh`](https://cli.github.com/), signed in, for `upstream` entries with no source clone. Without
  it, those entries are `unreachable`. Items read from a source clone need `git` only.
