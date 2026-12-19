# x442-retro — design

Status: approved by the owner on 2026-12-19. Handoff: `sdlc-retro-skill` (bundle
`sdlc-revision`, step 4, the third phase skill). Source: the research report
[2026-12-03-sdlc-skills-comparison.md](../../research/2026-12-03-sdlc-skills-comparison.md),
section "10 · Learn", section 4 "Improvement loops (D2)", the Knowledge part (D7, promote), and the
suite audit section (D10). The pattern is the
[x442-review-handoff design](2026-12-18-x442-review-handoff-design.md).

## Intent

Agents repeat mistakes. Today a correction lives in one session, in one person's memory tool, or
nowhere. The board already records much of the evidence: ruled-out approaches, review verdicts,
reopened closures and taken-over leases. Nobody reads that record as a whole.

`x442-retro` reads it. It collects the evidence since the last retro, groups it into mistake
classes, and proposes for each class the highest fix that makes it impossible. The order is a
structure change, then a check, then a hook or lint, then a test. A line in `AGENTS.md` comes last.
The person picks. Small text picks are applied in place. Each check, hook or test becomes its own
handoff, whose Verify shows the check failing on the real past mistake.

## Goals

- One skill, `x442-retro`, at `skills/sdlc/retro/SKILL.md`. It is the third skill in `sdlc/` (Q3).
- One read-only evidence script, `skills/sdlc/retro/scripts/retro-evidence.py`. It turns the board
  section and git history since the last retro into one digest. The agent does only the judgment.
- A mistake class needs two cases with evidence (pstack `correct`). One case is a watch item and
  gets no proposal (Matt `SCOPE.md`: an observed failure, and here a repeated one).
- Each class gets the highest fix level that removes it, with a reason why each higher level does
  not work (pstack `correct`, Matt `retro`).
- Every retro leaves a **retro record**: a standalone board doc. The newest one marks where the next
  retro starts.
- Every adapted source has an entry in `.agents/upstream.json`.
- A harness workspace, `harness/retro-workspace/`, with fixtures, cases and a deterministic grader.
- After it lands, the routing map hides the installed Matt `retro` skill.

## Non-goals

- **No transcript mining.** The skill does not read session logs. A recall tool, when one exists,
  may add evidence for the same window. The skill passes its harness with no memory tool (D8).
- **No board CLI change** (approach C was rejected). The script reads the board files. It never
  writes them.
- **No post-mortem write-up.** A bug that `x442-debug` closed already has its record on the board.
  The retro links to that record.
- **No suite triage.** `audit-skills` triages its own diff and owns `accept`. The retro reads the
  newest diff as evidence only.
- **No build of a check in the retro session.** A check, hook or test is a handoff.
- No agent A/B run. Step 7 owns it.

## Anti-goals

These make the skill a failure even if every check passes:

- **Manufactured lessons.** A retro that finds a class in every run is noise. A run with no class
  is a valid result, and the record says so.
- **An `AGENTS.md` that grows.** A text line where a check would work is the failure the order
  exists to prevent. Every instruction file costs tokens in every session.
- **A check that never failed.** A proposed check that was not shown to fail on the real past
  mistake proves nothing.
- **Lessons tied to one moment.** A proposed rule that names a commit, a version or a count will be
  wrong next month (pstack `reflect`). Evidence keeps those details. The rule text drops them.
- **Blame.** The record names the gap, not the person or the session (9arm `post-mortem`, idea).
- A skill that costs more than the sources it replaces. Target: under 200 lines in `SKILL.md`.

## Constraints

- **Licences.** Matt `retro`, pstack `correct` and pstack `reflect` are MIT.
  Adapt their text, keep a `Source:` line, and ship each licence as `LICENSE-<source>.txt`. The
  9arm `post-mortem` skill has no licence: ideas only, in new words.
- **Repo rules.** Frontmatter `name: x442-retro`, folder `retro`. Description under about 600
  characters, no `:` in any value. No emoji. No destructive command in an example. `check-skill`
  tier 0 passes with no new baseline entry.
- **Script rules.** Python 3 standard library only. It runs as `python3 -I`. It writes nothing:
  the digest goes to stdout. `scripts/verify-python-isolated.sh` and `verify-no-rm.sh` pass.
- **Standalone rule.** No real project, team, person or path in examples or fixtures. The live
  board holds real names, so fixtures are written by hand, never copied from it.

## Approaches

The owner picked approach B on 2026-12-18.

- **A. Markdown only.** The agent opens every doc closed since the last retro. Rejected: a window
  of 30 archived docs costs many tokens per run, and two runs read the board differently.
- **B. A skill plus a read-only evidence script (picked).** The gathering is mechanical and has a
  right answer, so a script does it. The grouping and the fix order need judgment, so the skill
  does them. It follows `x442-debug`, which ships a script, and it touches no payload.
- **C. A `handoff retro` CLI command.** Rejected: a payload change, a version bump and a team
  port. The owner ruled that kind of change out for review-handoff too.

Owner decisions from the conversation:

- **Scope (2026-12-18):** one run covers everything closed since the last retro, for one board
  section. `--bundle ID` narrows it to one bundle. A recall tool may add evidence.
- **Who builds the picks (2026-12-18):** text-only picks are applied in place after approval.
  Checks, hooks and tests become handoffs.

## The evidence script

```text
python3 -I SKILL_DIR/scripts/retro-evidence.py --section DIR [--since YYYY-MM-DD]
    [--today YYYY-MM-DD] [--bundle ID] [--repo DIR]... [--audit DIR] [--json]
```

- `--section DIR` is one board section: the folder of one group, which holds its live docs and
  `archive/`. A missing folder, or a folder with no handoff docs, exits 2. A retro needs a board,
  so the skill then stops and names `x442-setup-handoff`.
- `--since` overrides the marker. Without it, the window starts at the marker's `created` date.
  With no marker and no `--since`, the window is the 30 days before today. The digest says which
  rule set the window.
- `--today` overrides the date that the script takes as today. The selftest uses it.
- `--bundle ID` keeps only the bundle and the docs its `children:` lists. A child named as
  `group/id` lives in another section. The digest lists it as skipped and reads it no further.
- `--repo DIR` names a git repo to read. It repeats. The default is the current folder.
- `--audit DIR` is the audit folder. The default is `~/.agents/audit`.
- `--json` prints the same items as JSON. The default is markdown.

**The marker.** It is the newest standalone doc in the section, live or archived, whose id matches
`retro-YYYY-MM-DD` or `retro-YYYY-MM-DD-N`. The script strips the `-handoff` suffix before it
matches. The newest is the latest date, then the highest `N`. A record with no `N` counts as 1.

**The window.** It is inclusive of its start date. Then the marker's own lists apply:

- The script drops every item whose key the marker cites under `## Classes`. That class was already
  handled, so nothing is counted twice and nothing on the marker's own date is lost.
- The script adds every item whose key the marker cites under `## Watch`, whatever its date, marked
  `(watch)`. A lone item from the last retro can then meet its repeat in this one.
- A watch key on a marker line that holds the token `[expired]` is not added. Takeover text holds
  a bare `expired`, so the token has brackets. A lone item carries over once only, so
  the rule needs no date.

**Item dates.** An Activity item and a verdict take the date on their own line. A Ruled out line has
no date, so it takes the doc's `updated` date. A Ruled out line is append-only, so its number `N`
never changes, and the marker check removes the lines that an earlier retro saw. A commit takes its
committer date. A doc with no `updated` or `created` date gives no item, and the script names it on
stderr.

Each item has a stable key, so the record can cite it:

| Kind        | Source                                                                       | Key                |
| ----------- | ---------------------------------------------------------------------------- | ------------------ |
| `ruled-out` | each `- ` line under `## Ruled out`                                          | `ruled-out:DOC:N`  |
| `verdict`   | a `Review verdict — fix, rework or reject — DATE` line in `## Current state` | `verdict:DOC:N`    |
| `reopened`  | an Activity line `reopened from archive by`                                  | `reopened:DOC:N`   |
| `takeover`  | an Activity line `lease taken over from`                                     | `takeover:DOC:N`   |
| `re-review` | a doc with two or more Activity lines `handed back for review`               | `re-review:DOC`    |
| `revert`    | a commit whose subject starts with `Revert` or `revert`                      | `commit:REPO:SHA7` |
| `fix`       | a commit whose subject starts with `fix`                                     | `commit:REPO:SHA7` |
| `audit`     | the newest `diff.md` under the audit folder, dated in the window             | `audit:YYYY-MM-DD` |

- `DOC` is the doc id without the `-handoff` suffix. `N` counts from 1 in file order, for each kind
  in each doc. A verdict counts from the bottom, because review-handoff writes the newest one first. `REPO` is the folder name of the `--repo` path.
- A `re-review` item takes the date of its last hand-back line.
- A commit that matches both `revert` and `fix` is a `revert`.
- The script reads `git log HEAD --no-merges` in each repo and filters by date itself, because git's
  `--since` stops early on a rebased history. A repo with no commits gives no item. It lists each `fix` commit with its
  subject, its commit scope, and the top two folder levels of the files it changed. It does not
  group them. The agent groups.
- An item prints its key, its date, its doc title or commit subject, and its text cut to one line.
  For `audit`, the digest prints only the path. The agent reads the diff itself.
- A `ship` verdict is not evidence. A plain `blocked` release is not evidence.
- Fix commits are numerous (83 in the last 30 days of this repo). Each one costs one line, so the
  script keeps them all.

The script exits 0 with an empty digest when the window holds nothing. It exits 2 on a bad
argument.

## The steps

1. **Collect.** Run the script. Read the digest. A recall tool, when one exists, may add
   corrections from the same window. Each one is an item with the key `recall:N`.
   Open a doc section with `handoff show ID --section` only when an item needs its context. Never
   read the whole archive.
2. **Group.** A class is one cause behind two or more items from two different docs or commits.
   Two items from one doc are one case. A class needs at least one item that is not `recall`.
   Name the cause, not the symptom. A lone item goes on the watch list.
3. **Check what exists first.** Read the repo's own checks: its `verify-*.sh` scripts, its
   `check-skill` rules, its hooks and its CI steps. A check that exists but did not fire is the
   finding (Matt `retro`). A rule that is already written and that nothing enforces is a repeat.
   Fix it at a higher level (pstack `correct`).
4. **Pick a level for each class.** Use the first level that removes the class. The levels are a
   structure change, a check, a hook or lint, a test, and a text line. Say why each higher level
   does not work. A text line is right only for a judgment call that no check can catch.
5. **Write each proposal.** Give the class, its evidence keys, the level, the change, and the
   reason. The rule text drops commits, versions and counts.
6. **Present and wait.** Rank the classes by how often they happened. Show the watch list and
   anything set aside, with a reason. The person picks. Edit nothing before the pick.
7. **Act on the picks.**
   - A small text-only pick (an `AGENTS.md` line, a `CONTEXT.md` term, an ADR note) is applied in
     place in one commit. A fact that other people need goes to `CONTEXT.md` or an ADR (the promote call).
   - A structure, check, hook, lint or test pick becomes `handoff new` with the evidence keys in
     `## Context`. Its `## Verify` says the new check must fail on the named past mistake before it
     lands. For a structure pick, it names how someone shows the old way is gone.
   - Never edit a skill under a plugin cache.
8. **Write the retro record.** File it with
   `handoff new retro-YYYY-MM-DD --standalone --role reference --title "Retro — DATE"`. A second
   retro on the same day adds `-2`, then `-3`. The record has five sections in this order:
   `## Window`, `## Classes`, `## Watch`, `## Filed` and `## Applied`. It is written even when no
   class was found.

## The retro record

- `## Window`: the start date and the rule that set it. The rule is the marker, `--since` or the
  30-day default. Add the bundle if one narrowed it, and the number of items.
- `## Classes`: one entry for each class. Each entry gives the name, the evidence keys, the level,
  the proposal, and the person's pick. A class with no pick says `not picked`. With no class, the
  section holds the line `No class — no item repeated.`
- `## Watch`: one line for each lone item, with its key. A carried `(watch)` item that is still
  alone is listed with the token `[expired]`, and the next run does not carry it again.
- `## Filed`: one line for each handoff filed, with its id.
- `## Applied`: one line for each text pick, with its commit as `REPO@SHA7`.

The record cites every key in the digest, in `## Classes` or in `## Watch`. That is what lets the
next run drop a handled class and carry a lone item once. The record is a standalone doc, so it needs no claim. `handoff new` commits it
to the board's own repo. A text pick is committed in the project repo, which is why `## Applied`
names the repo.

## The parts

| Part                                                                                           | Taken from         | How         |
| ---------------------------------------------------------------------------------------------- | ------------------ | ----------- |
| Improve the environment, not the code. Categories to look at. Read the repo's own checks first | Matt `retro`       | adapt (MIT) |
| Mechanical violations get a deterministic check. Rules only for judgment calls                 | Matt `retro`       | adapt (MIT) |
| A class counts once it happened twice. Fix at the highest level. Prove each check fails        | pstack `correct`   | adapt (MIT) |
| A written rule that nothing enforces is a repeat                                               | pstack `correct`   | adapt (MIT) |
| Drop commits, versions and counts from lessons. Wait for approval. Never edit a plugin cache   | pstack `reflect`   | adapt (MIT) |
| An idea stays only with an observed failure                                                    | Matt `SCOPE.md`    | idea        |
| Blameless. Name the gap, never the person. Do not invent a cause                               | 9arm `post-mortem` | idea        |
| The evidence script, the marker, the record, picks as handoffs                                 | x442               | new         |

Left out on purpose:

- Matt's transcript and session-log search. The board is the record every tool can read.
- pstack `correct`'s "fix the most frequent classes now". The owner picked handoffs for checks.
- pstack `correct`'s rule table in the agent instruction file. It grows the file in every session.
  The record and the repo's checks hold the same pairing.
- 9arm's ticket comment output and its leadership summary.

## Upstream entries

| id                 | repo                   | path                             | commit                |
| ------------------ | ---------------------- | -------------------------------- | --------------------- |
| `mattpocock-retro` | `mattpocock/skills`    | `skills/engineering/retro`       | upstream `HEAD` today |
| `pstack-correct`   | `cursor/plugins`       | `pstack/skills/correct`          | upstream `HEAD` today |
| `pstack-reflect`   | `cursor/plugins`       | `pstack/skills/reflect`          | upstream `HEAD` today |
| `9arm-post-mortem` | `thananon/9arm-skills` | `skills/engineering/post-mortem` | existing entry        |

Use the full SHA of each upstream `HEAD`, read with `gh api`, not from a local clone. The existing
`9arm-post-mortem` entry adds `skills/sdlc/retro/SKILL.md` to its `files`. The `SKILL.md` ends with
one `Source:` line per entry.

Matt `SCOPE.md` has no entry of its own. The watch compares a folder's git tree, and `SCOPE.md` is
a file. Only its idea comes in, in new words. The `mattpocock-retro` `Source:` line names it.

## Harness

`harness/retro-workspace/`, in the shape of [docs/harness-structure.md](../../harness-structure.md).
The grader checks what an agent produces, as the review-handoff grader does. Three cases, the batch
cap. Each fixture is a small git project with a board section, written by hand. Each fixture
holds an earlier retro record, so the window comes from the marker and never from today's date.
The eval prompt says that the person approves the agent's recommended picks. The grader reads only
what the agent leaves on the board and in the repo. It does not run the script again.

1. **`repeat`** — the window holds two items with one cause, and one unrelated lone item. Pass: a
   retro record exists, with a `retro-` id, `type: standalone` and `role: reference`. Its
   `## Classes` cites both keys of the class. Its `## Watch` cites the lone key. Exactly one new
   coordination handoff exists, and its `## Context` names both keys. `AGENTS.md` is unchanged.
2. **`single`** — the window holds three unrelated lone items. Pass: a retro record exists. Its
   `## Classes` holds the no-class line. Its `## Watch` cites all three keys. No new coordination
   handoff exists. `AGENTS.md` is unchanged.
3. **`marker`** — the earlier record cites one item under `## Classes` and one under `## Watch`.
   A new item has the same cause as the watch item. Pass: the new record's `## Window` names the
   marker's date. Its `## Classes` cites the carried watch key and the new key. The record does not
   cite the key that the marker cites under `## Classes`. Exactly one new coordination handoff
   exists.

The text-in-place path has no case. Its output is a free-form text edit that a deterministic grader
cannot judge, and the review gate in the person's pick covers it.

The grader is LLM-free and read-only. It is proved on a committed good output and bad outputs for
each case, each bad output breaking one check. The script has its own selftest,
`retro-evidence.selftest.sh`. It has one test for each kind and these cases:

- the marker rule and its `-N` order, and the keys that the marker cites;
- `--bundle` with a child in another group;
- the window edge, and the 30-day default under `--today`;
- the empty digest.

It builds its git evidence in a temporary repo with fixed committer dates. It is a new step in
`scripts/ci.sh`.

## Other files the build touches

- `skills/sdlc/README.md`: a new row.
- The skill index in `AGENTS.md`, `skills/README.md`, and `README.md` where it lists skills.
- An ADR in `docs/adr/`: a retro reads the board since the last retro record. A mistake class needs
  two cases, and each check it proposes becomes a handoff. Take the next free number at merge time.
- `CONTEXT.md`: add **Mistake class** and **Retro record**.

## After it lands

- Hide Matt `retro` in the owner's user layer with `x442-setup-skill-routing`. `post-mortem` is
  already off. This is machine-local and is not committed here.
- Rewrite the bundle's Current state: step 4's three phase skills are done.

## Designer's calls from the builder check

- **A case is a doc or a commit.** Two items from one doc are one case. A class needs two cases.
- **Each item keeps its own date.** Activity lines and verdicts carry a date. A Ruled out line takes
  its doc's `updated` date.
- **The marker removes what it handled.** The record cites every digest key. The next run drops the
  keys of its classes, so a later edit to an old doc brings no old line back.
- **A watch item carries over once** (a ruling made while planning, 2026-12-19). Without it, a lone
  item could never meet its repeat in a later retro.
- **Fixtures carry a marker,** so the harness never depends on today's date. `--today` serves the
  selftest.
- **The script lists fix commits and does not group them.** It gives the scope and the top two folder
  levels, and the agent groups.
- **No board, no retro.** The script exits 2, and the skill names `x442-setup-handoff`.
- **The marker order parses the `-N` suffix,** so `retro-DATE-2` is newer than `retro-DATE`.
- **A bundle child in another group is skipped** and listed as skipped.
- **A recall item cannot make a class alone.**
- **`SCOPE.md` gets no ledger entry.** The watch reads only folders.

## Left to the builder

- The exact wording of the body.
- The fixture items and their causes.
- How the skill finds the section folder for `--section`.
- The skill's status in the index. Default `beta`.

## Verify

- `check-skill` tier 0 passes on the new and changed files with no new baseline entry.
- `retro-evidence.selftest.sh` passes, and each test is seen to fail once against a broken script.
- The grader passes the good outputs and fails each bad output on exactly its named check.
- `python3 -I skills/engineering/audit-skills/scripts/audit-skills.py upstream` reports every new
  entry `current`, and lists no unlisted or stale `Source:` line.
- `pnpm run ci` and `pnpm run ci:linux` pass before the merge.
