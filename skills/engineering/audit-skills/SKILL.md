---
name: x442-audit-skills
description: >-
  Use when the installed skill set changed or is about to change — "audit my skills", "scan this
  skill before I install it", "is this plugin safe", "what changed in my skills since the last
  audit", "skill suite retro", "what changed upstream", "upstream check due", or before and after
  a big x442 release. Snapshots every installed skill, plugin and MCP server, diffs two snapshots,
  gates a third-party source with SkillSpector static, and lists upstream changes to adapted and
  installed skills each month. No LLM runs. Chains after check-skill.
---

# audit-skills

> **Status: beta.** The audit writes only under `~/.agents/audit/`, with two exceptions.
> `upstream accept` edits the ledger the report names. `upstream install-reminder` adds one hook to
> `~/.claude/settings.json`, after it asks. It never edits a skill, a plugin or a baseline file.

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
| `upstream`                                   | Lists upstream changes to adapted and installed skills.         |
| `upstream accept ID [--commit SHA]`          | Records the decision on one changed entry.                      |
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

| Part                    | What leaves the machine                                     |
| ----------------------- | ----------------------------------------------------------- |
| Inventory, cost, use    | Nothing.                                                    |
| SkillSpector static     | Dependency names and versions, to OSV.dev. No file content. |
| `gate` on a URL         | A `git clone` of that URL.                                  |
| Quality (`check-skill`) | Nothing.                                                    |
| `upstream`              | `gh api` reads: repo names, folder paths and commits.       |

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

x442 takes skills from upstream in two ways. It adapts text into its own files, listed in the
committed ledger `.agents/upstream.json`. It also installs skills with `npx skills`, recorded in
`~/.agents/.skill-lock.json`. The watch compares the git tree of each upstream folder as recorded
with the tree at upstream HEAD. No LLM runs.

```text
python3 -I SKILL_DIR/scripts/audit-skills.py upstream [--ledger FILE] [--lock FILE]
```

Run it from the x442 checkout, so it finds the ledger. It writes
`~/.agents/audit/upstream/YYYY-MM-DD.md` and `.json`. Each entry is `current`, `changed` with its
commits, or `unreachable` with the reason. The report also lists each `Source:` line that names a
commit but is missing from the ledger, or names another commit. A file that several entries list may
carry a `Source:` line for each of them. A line is checked against the entry whose folder name it
contains.
A run where every entry is `unreachable` is not a completed run. It goes to
`YYYY-MM-DD.unreachable.md` and `.json`, so it never replaces a report and the reminder stays due.

Some installed skills belong to another suite, such as a team's internal repos. Keep them out with
a local file, `~/.agents/audit/upstream/skip.json`: `{"owners": ["OWNER"]}`. The watch then skips
every installed skill whose source repo has that owner, before any `gh` call. The report gives only
a count of skipped entries. Never commit this file, and never name such an owner in x442.

Show the person the report. Then decide each changed entry with them:

- **Pull** an installed skill: the person runs `npx skills update NAME -g`. The lock moves, so the
  next run shows it as `current`.
- **Adapt** an upstream change: edit the x442 copies the entry lists and their `Source:` lines,
  then run `upstream accept ID`. It moves the ledger commit to the newest listed commit.
- **Ignore** a change: run `upstream accept ID`. For an installed skill, the upstream tree goes to
  `~/.agents/audit/upstream/accepted.json` until the lock moves.

Commit the ledger change with the adapted files. After a pull, run `snapshot` and `diff` over the
pulled skills.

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
accepted finding has a reason. No snapshot
is a skip, not a failure. It writes nothing and ends with a `Summary:` line.

## Requirements

- `python3` 3.9 or later. Standard library only.
- [SkillSpector](https://github.com/NVIDIA/skillspector) for the security part and the gate. It has
  no PyPI release. Install it with `uv tool install git+https://github.com/NVIDIA/skillspector.git`.
  Without it, the security part says "not available".
- `git`, for `gate` on a URL and for the quality part.
- [`gh`](https://cli.github.com/), signed in, for `upstream`. Without it, every entry is
  `unreachable`.
