# Upstream watch — design

Status: approved by the owner on 2026-12-16, with the session-start hook. Handoff: `sdlc-upstream-watch` (bundle `sdlc-revision`,
step 3). Source: the research report
[2026-12-03-sdlc-skills-comparison.md](../../research/2026-12-03-sdlc-skills-comparison.md),
decision D2, section "4. Improvement loops (D2)", and question Q2. The owner picked the place on
2026-12-16: on the owner's machine only, as a command of `x442-audit-skills`. There is no CI job.

## Intent

The skills that x442 copies from and installs keep improving upstream. Nothing tells the owner when
they change. D2 asks for a monthly check that lists those changes with no LLM call. A person then
starts one review session and decides, per change, to pull, adapt or ignore it.

## Two kinds of upstream

- **Adapted.** x442 restated upstream text in its own files. Today that is the Karpathy guidelines
  and four pstack principles. Each has two copies: `.agents/governance/` and
  `skills/engineering/initial-project/assets/governance/`. Each file ends in a `Source:` line with
  the repo, commit and licence. No file lists them for a script.
- **Installed.** `npx skills` installed 88 skills from 15 sources. `~/.agents/.skill-lock.json`
  records `source`, `skillPath` and `commit` for each one. Plugins update themselves, and the
  suite audit diff already reports each plugin version that moved. So plugins are out of scope.

## Goals

- A committed ledger, `.agents/upstream.json`, lists every adapted upstream: `id`, `repo`
  (`OWNER/REPO`), `path`, `commit`, `licence`, `checked` (date) and `files` (the x442 copies).
- A new command, `audit-skills.py upstream`, reads the ledger and the skill lock. For each entry it
  compares two git tree SHAs of the upstream folder: the recorded one and the one at upstream
  `HEAD` (`gh api repos/OWNER/REPO/git/trees/HEAD:PATH`). Equal means `current`.
- When they differ, it lists the commits on the folder with
  `gh api repos/OWNER/REPO/commits?path=PATH&since=DATE`, with a compare URL.
- Builder's call, from a check on 2026-12-16. The lock's `skillFolderHash` is that tree SHA at
  install. 48 of the 88 lock entries record no `commit`, but each has this hash. For those, DATE is
  the lock's `updatedAt`. For a ledger entry, the recorded tree is the tree at its `commit`.
- Added by the owner on 2026-12-16: internal team repos stay out of the personal suite's watch. A
  local, uncommitted `~/.agents/audit/upstream/skip.json` (`{"owners": [...]}`) drops installed
  entries by repo owner before any `gh` call. The report gives only a count of skipped entries.
- It writes `~/.agents/audit/upstream/YYYY-MM-DD.md` and `.json`, and prints a short summary.
- Each entry gets one state: `current`, `changed` (with its commits), or `unreachable` (repo gone,
  path gone, or `gh` missing). An unreachable entry never stops the run.
- It lists each committed `Source:` line that names a commit but has no ledger entry. It also lists
  each one whose commit differs from its entry's. Harness fixtures are skipped.
- `audit-skills.py upstream accept ID` records a decision. For a ledger entry, it moves `commit`
  and `checked` in the committed ledger. For an installed skill, it writes the upstream tree to
  `~/.agents/audit/upstream/accepted.json`, so an ignored change stops showing. A later
  `npx skills update` moves the lock's hash, and that drops the accepted tree.
- A reminder at session start prints one line, `upstream check due`, when the last report is more
  than 30 days old. It prints nothing otherwise, and it reads only one local file.
- `SKILL.md` gains a section for the review session: how to read the report, and how to pull,
  adapt or ignore each change.

## Non-goals

- No CI job and no scheduled workflow. No issue is opened anywhere.
- No call to `npx skills`. Version 1.11.0 has a read-only `check`, but `update` changes files, and
  the CLI sends telemetry by default. The watch reads the lock file and asks `gh` instead. (The
  earlier text said 1.11.0 had no `check`; corrected on 2026-12-18 by
  [2026-12-18-upstream-sources-design.md](2026-12-18-upstream-sources-design.md).)
- No automatic pull. The review session is the only LLM step, and a person starts it.
- No "suite audit due" reminder (D10). It needs folder hashes at session start, and it is a
  separate change.
- No `check-skill` rule for ledger completeness. The `upstream` command reports it, and tier 0
  can take it over in step 7.

## Approaches

- **A. On this machine, inside `x442-audit-skills` (picked).** No new CI trigger. `gh` uses the
  owner's login. It reuses the audit folder and the skill's tests and harness.
- **B. A plus a monthly CI job.** Rejected: a new kind of trigger, and public issues that name what
  x442 copies from.
- **C. A separate skill.** Rejected: it repeats the audit skill's inventory and folder handling.

## The reminder

Claude Code runs a `SessionStart` hook from `~/.claude/settings.json`. The skill ships
`scripts/upstream-due.py` and a command, `audit-skills.py upstream install-reminder`, that adds one
marked hook entry. Running it again changes nothing. `--remove` takes the entry out. The command
asks before it writes, because the file is shared with other tools.

## Verify

- Unit tests run offline with a stub `gh` on `PATH`. Each test is seen to fail first. They cover:
  - a current entry, a changed entry and an unreachable repo;
  - an unlisted `Source:` line;
  - `accept` for both kinds;
  - the 30-day reminder on both sides of the limit.
- A live run lists 5 adapted entries and 88 installed skills, grouped by source, and writes the
  report. It lists no unlisted and no out-of-step `Source:` line.
- `accept` on one ledger entry changes only that entry, and a second run shows it as `current`.
- `pnpm run ci` passes.

## Left to the builder

- The JSON layout of the report, and the order of its sections.
- How to group installed skills by source in the summary.
- Paths for the pstack entries: `pstack/skills/principle-<name>` in `cursor/plugins`.
