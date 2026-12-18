---
status: accepted
date: 2026-12-19
---

# A retro reads the board since the last retro record

`x442-retro` is the skill that learns from finished work. Agents repeat mistakes. A correction
usually lives in one session, in one person's memory tool, or nowhere. The board already records
much of the evidence: ruled-out approaches, review verdicts, reopened closures and taken-over
leases. Nobody reads that record as a whole.

The owner chose approach B on 2026-12-18: a skill plus a read-only evidence script. The owner also
made two scope decisions. A run covers everything closed since the last retro, and `--bundle`
narrows it to one bundle. A text-only pick is applied in place. Every other pick becomes a handoff.

## Decision

**A retro reads one board section since the last retro record, through a read-only script.** The
script `retro-evidence.py` turns the section and the git history of the named repos into one
digest. It writes nothing. The agent does only the judgment: it groups the items and proposes a fix
level, and the person picks. The newest standalone doc with a `retro-` id is the marker. It sets where the window starts.

**A mistake class needs two cases.** A case is a doc or a commit. Two items from one doc are one
case. A lone item is not a class. It goes on the watch list and gets no proposal.

**A lone item carries over once.** The retro record lists it under `## Watch`. The next run adds it
to its window, whatever its date, so that it can meet its repeat. If it is still alone, the record
marks it `[expired]` and the next run does not carry it again. The record also cites every key of a
handled class. The next run drops those keys, so no mistake is counted twice. The designer made
the carry-over-once ruling while planning, because a lone item that never carries over can never
meet its repeat.

**Each class gets the highest fix level that removes it.** The levels are a structure change, a
check, a hook or lint, a test, and a text line. A text line is right only for a judgment call that
no check can catch.

**Text picks are applied in place, and every other pick becomes a handoff.** A small text-only
pick is applied in one commit after the person approves it. A check, hook, lint or test pick
becomes a handoff whose `## Verify` shows the new check failing on the real past mistake. A
structure pick becomes a handoff whose `## Verify` shows that the old way is gone. The retro
session builds neither.

**Every retro leaves a retro record.** It is a standalone board doc with five sections. A run with
no class still writes it, and it says so.

## Considered and rejected

- **Markdown only (approach A).** The agent opens every doc closed since the last retro. A window
  of many archived docs costs many tokens in each run, and two runs read the board in different
  ways. The gathering is mechanical and has one right answer, so a script does it.
- **A `handoff retro` CLI command (approach C).** It needs a payload change, a version bump and a
  team port. The owner kept the CLI unchanged for `x442-review-handoff` too. The script
  reads the board files and needs no change to the CLI.
- **Transcript mining.** The skill does not read session logs. The board is the record that every
  tool can read, and the skill must pass its harness with no memory tool. A recall tool, when one
  exists, may add evidence for the same window, but it cannot make a class alone.

## Consequences

- A retro needs a board. With no board section, the script exits 2, and the skill names
  `x442-setup-handoff`.
- The record gives the next run its start date, so the harness fixtures never depend on today's
  date.
- A run with no class is a valid result. A retro that finds a class every time is noise.
- The retro names the gap and never the person or the session.
- The skill needs no change to the handoff CLI and no payload bump.
