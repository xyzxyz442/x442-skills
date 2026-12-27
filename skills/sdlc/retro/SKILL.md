---
name: x442-retro
description: >-
  Use when work has shipped and the person wants to learn from it — "run a retro", "retrospective",
  "what keeps going wrong", "why do agents keep making this mistake", "lessons from this bundle",
  or after a bundle closes. Reads the handoff board and git history since the last retro, groups
  repeated mistakes into classes, and proposes the highest fix for each, a check before a rule.
  Not for writing up one bug, or for auditing installed skills. Chains after review-handoff.
---

# x442-retro

A discipline for learning from finished work. A **retro** reads the evidence that the board and git
already hold. It groups repeated mistakes into classes. For each class, it proposes the highest fix
that makes the class impossible. The person picks. The exit artifact is a **retro record** on the board.

## When to use

- A bundle closed, or a run of handoffs closed, and the person asks what to change.
- The person says that agents keep making the same mistake.

Do not use it to write up one bug: `x442-debug` leaves that record on the board, so link to it.
Do not use it to audit installed skills: that is `x442-audit-skills`. A retro reads that audit's
newest diff as evidence only.

## AFK mode

Only `x442-run-afk` starts this mode. Its prompt then gives you the digest and the number of free
slots. Follow Steps 2 to 5, then return the JSON of [references/afk-mode.md](references/afk-mode.md).
Apply nothing, file nothing, and ask nothing. In every other session, ignore this mode.

## Rules that bind every run

- **No manufactured lessons.** A run with no class is a valid result. The record says so.
- **No blame.** Name the gap, never the person or the session. Do not invent a cause.
- **A class needs two cases.** A case is one doc or one commit. Two items from one doc are one case.
- **A check must fail first.** A proposed check proves nothing until it fails on the real past mistake.
- **A rule drops details.** Evidence keeps commits, versions and counts. The rule text keeps none.
- **No board, no retro.** The script exits 2 when the section folder is missing, or holds no
  `*-handoff.md` doc. Then stop and point the person to
  [`x442-setup-handoff`](../../engineering/setup-handoff/SKILL.md). Do not guess the evidence.

## The evidence script

The script reads the board files and git history, and it writes nothing. `SKILL_DIR` is the folder
that holds this `SKILL.md`.

```bash
python3 -I SKILL_DIR/scripts/retro-evidence.py --section DIR [--since YYYY-MM-DD] \
  [--bundle ID] [--repo DIR]... [--audit DIR] [--exclude ID]... [--json]
```

- `--section DIR` is one board section: one group's folder, with its live docs and `archive/`. Get
  an id from `handoff list`. The section is the folder of `handoff show ID --path`, or its parent
  when that folder is `archive/`. On a grouped board, run `handoff new` with that section's
  `HANDOFF_GROUP` set, so the handoff and record land in the reviewed section. A prefix-layout
  board is not supported.
- `--since` moves only the window start. The marker's Classes drop and Watch carry-over still apply.
- `--bundle ID` keeps the bundle and its children. A child in another group is listed as skipped.
- `--repo DIR` names a git repo to read. It repeats. The default is the current folder.
- `--audit DIR` is the audit folder. The default is `~/.agents/audit`.
- `--exclude ID` leaves out the items of that doc. It repeats.
- `--json` prints the items and the open **predictions** as JSON. The default is markdown, which
  lists the open predictions after the items.

The **marker** is the newest standalone doc in the section with an id like `retro-YYYY-MM-DD` or
`retro-YYYY-MM-DD-N`. The window starts on the marker's date. With no marker and no `--since`, it is
the 30 days before today. The digest names the rule that set the window.

The script sees a fix commit only in Conventional Commits form: `fix:`, `fix(scope):` or `fix!:`.
A revert is a subject that starts `Revert` or `revert`. An undated doc is left out, with a note.

Each item has a key that the record cites:

| Kind        | Key                | Evidence                                                    |
| ----------- | ------------------ | ----------------------------------------------------------- |
| `ruled-out` | `ruled-out:DOC:N`  | One line under `## Ruled out`                               |
| `verdict`   | `verdict:DOC:N`    | A review verdict of `fix`, `rework` or `reject`             |
| `reopened`  | `reopened:DOC:N`   | A closed doc that someone reopened                          |
| `takeover`  | `takeover:DOC:N`   | A lease taken over from another session                     |
| `re-review` | `re-review:DOC`    | A doc handed back for review two times or more              |
| `fix`       | `commit:REPO:SHA7` | A fix commit, as `SUBJECT \| scope=S \| folders=A,B`        |
| `revert`    | `commit:REPO:SHA7` | A revert commit, in the same text form                      |
| `audit`     | `audit:YYYY-MM-DD` | The newest audit diff in the window. Read the file it names |

`DOC` is the doc id without `-handoff`. `N` counts from 1 in file order, a verdict from the bottom.

The **watch rule** keeps the count honest across runs. The script drops the in-window items that the
marker cites under `## Classes`, because that class is handled. It adds the items that the marker
cites under `## Watch`, whatever their date, with the flag `watch`. It skips a watch line that holds
the token `[expired]`. A lone item therefore carries over once. The digest prints the flags as
`[watch]`, `[returned]` and `[marker-day]`. An item flagged `[returned]` was in a handled class, but the
fix of that class never landed. An item flagged `[marker-day]` may already be in the last record, so
judge it on its merits.

## Step 1 — Collect

Run the script for the section. Add one `--repo` for each repo that the board's work touched. Read
the digest. When the session has a recall tool, it may add corrections from the same window. Give
each the key `recall:N`.

Open a doc section with `handoff show ID --section NAME` only when an item needs context. Never
read the whole archive. Do not read session logs.

When the digest lists open predictions, give each one its **score**. Use the word that the digest
prints. Use `failed` only when an item from after the fix shows the same mistake, and cite that item.

Done when you know which rule set the window, each open prediction has its score, and each item has enough context to name its cause.

## Step 2 — Group

A class is one cause behind two or more items from two different docs or commits. Name the cause,
never the symptom. A class needs at least one item that is not a `recall` item. A lone item goes on
the watch list. A carried `[watch]` item that is still alone goes there too, marked `[expired]`.

Done when each item sits in one class or on the watch list.

## Step 3 — Check what exists first

Read the repo's own checks: its `verify-*.sh` scripts, lint rules, hooks and CI steps. A check that
exists but did not fire is the finding. A rule that is written and that nothing enforces is a
repeat, so fix it at a higher level.

Done when each class says which existing check should have caught it, or says that none exists.

## Step 4 — Pick a level for each class

Use the first level that removes the class:

1. **Structure.** Give each piece of state one owner and each task one supported way. Delete the old
   ways that an agent would copy.
2. **Check.** A check that fails on the bad state, with an error that names the fix.
3. **Hook or lint.** The same check, run at commit time or in CI.
4. **Test.** A test of the behavior. A test that passes when the behavior breaks is no test.
5. **Text.** A line in `AGENTS.md`, a `CONTEXT.md` term or an ADR note. It comes last, because
   nothing fails when an agent skips it.

Say why each higher level does not work. Text is right only for a judgment call that no check can
catch. A fact that other people need goes to `CONTEXT.md` or an ADR.

Done when each class has a level and a reason for each higher level that it skipped.

## Step 5 — Write each proposal

A proposal gives the class, its evidence keys, the level, the change, and the reason. For a check, hook
or test, name the past mistake that it must fail on.

Done when each proposal holds all five parts and names no person.

## Step 6 — Present and wait

Rank the classes by how often they happened. Show the watch list. A set-aside item goes on it with
its reason, so every digest key still lands in Classes or Watch. The person picks. Edit nothing
before the pick.

Done when the person answered for each class: picked, or not picked.

## Step 7 — Act on the picks

- **A small text-only pick** is applied in place, in one commit in the project repo. This covers an
  `AGENTS.md` line, a `CONTEXT.md` term or an ADR note. The pick at Step 6 is the approval. Show the
  exact diff, then apply it. Do not ask a second time.
- **A structure, check, hook, lint or test pick** becomes a handoff. Run
  `handoff new ID --title "TITLE"`, and put the evidence keys in `## Context`. Its `## Verify` says
  that the new check must fail on the named past mistake before it lands. For a structure pick, it
  names how someone shows that the old way is gone: it no longer compiles, imports or runs. Do not
  build it in the retro session.
- Never edit a skill under a plugin cache. Copy it to the user's own skills folder first.

Done when each pick is a commit or a filed handoff, and nothing else changed.

## Step 8 — Write the retro record

File it with
`handoff new retro-YYYY-MM-DD --standalone --role reference --title "Retro — YYYY-MM-DD"`. A second
retro on the same day takes `-2`, then `-3`. Write it even when no class was found. The record is a
standalone doc, so it needs no claim. Replace the template's sections with these five, in order:

- `## Window`: the start date, the rule that set it (`marker`, `since` or `default`), the bundle if
  one narrowed it, and the number of items.
- `## Classes`: one entry for each class, with its name, evidence keys, level, proposal and the pick.
  A class with no pick says `not picked`. With no class, the section holds one line:
  `No class — no item repeated.`
- `## Watch`: one line for each lone item, with its key. A carried item that is still alone gets the
  token `[expired]`.
- `## Filed`: one line for each handoff filed, with its id.
- `## Applied`: one line for each text pick, with its commit as `REPO@SHA7`.

With open predictions, add `## Scores` after `## Window`, with one line for each. The word `held` or
`failed` closes the prediction:

```text
- prediction:RECORD:N — WORD — REASON
```

The record cites every key of the digest, in `## Classes` or in `## Watch`. The next run needs that
to drop a handled class and to carry a lone item once.

Done when the record exists, `handoff show retro-YYYY-MM-DD` reads back, and every digest key
appears in it once.

## Red flags

| You think                                 | Do this                                                  |
| ----------------------------------------- | -------------------------------------------------------- |
| "Three fix commits, so that is a class."  | Check the cause. One cause, two cases, or it is a watch. |
| "The agent should just be told."          | Go up the levels first. Text is last.                    |
| "No class this time, so skip the record." | Write it. The next run needs the marker.                 |

## Sources

Source: commit `349eb107553f051004ac8fb48323ba4e0e804193` of mattpocock/skills, the `retro` skill, MIT. The licence is in `LICENSE-mattpocock-skills.txt` in this folder. The wording is restated in x442's own words. The bar of an observed failure comes from that repo's `SCOPE.md`, as an idea only.

Source: commit `6ddd43568b1b1629fa4a51a7e834324e8fae88eb` of cursor/plugins, the pstack `correct` skill, MIT. The licence is in `LICENSE-pstack.txt` in this folder. The wording is restated in x442's own words.

Source: commit `6ddd43568b1b1629fa4a51a7e834324e8fae88eb` of cursor/plugins, the pstack `reflect` skill, MIT. The licence is in `LICENSE-pstack.txt` in this folder. The wording is restated in x442's own words.

Source: commit `a1fc303b274ed06c32d405ba5a6db00ded6e5663` of thananon/9arm-skills, the `post-mortem` skill. Ideas only. That repo has no licence, so no text is copied.
