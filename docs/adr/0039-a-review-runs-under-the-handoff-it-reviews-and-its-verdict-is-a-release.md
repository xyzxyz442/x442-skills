---
status: accepted
date: 2026-12-18
---

# A review runs under the handoff it reviews, and its verdict is a release

`x442-review-handoff` is the skill for the reviewer hat. It merges the strongest parts of several
upstream review skills. None of those skills reads or writes the board, so a review leaves no state
that the next session can see.

The board already holds the spec for the work: the handoff. It also holds the hold that asks for a
reader, `review: pending`. The handoff CLI has no state for "reviewed, changes needed". The owner
chose on 2026-12-18 to keep the CLI as it is for now (option A). The owner left the approach to
the designer, who chose one skill that reviews inline by default.

## Decision

**A review runs under the handoff it reviews, and the handoff is its spec.** The reviewer reads the
handoff first. It claims the handoff, reviews the change against the handoff, and releases it.

**The verdict is a release, with no CLI change.** The first line of `## Current state` is the
verdict line, `Review verdict — VERDICT — YYYY-MM-DD`. VERDICT is `ship`, `fix`, `rework` or `reject`.
Then the board changes as follows.

- A `fix` or `rework` verdict deletes the `review:` line under the lease. The reviewer then
  releases with `--status open` and a note, `review verdict VERDICT — N findings`. The author
  claims the handoff again, fixes it, and hands it back with `--for-review`.
- A `reject` verdict deletes `review:` and releases `--status open` with the reason in the note.
  The person decides what happens to the work, not the reviewer.
- A `ship` verdict keeps `review: pending`. The reviewer releases with `--status open` and the note
  `review verdict ship — waiting for the person to close`.
- The reviewer never uses `--for-review`. Its log line says that the releasing session did the work.

**An AI reviewer hands a "ship" to the person, unless told to close.** An AI session is a member of
the board, not a person. The person can delegate the close in words. Then the session closes the
handoff with `--status done --verified-by`, and the evidence names what the reviewer ran.

**A session that cannot show it is cold reviews through a sub-agent.** A session is warm in three
cases. It edited a changed file. The handoff log shows its own session id. Its context was
compacted after the work. A session that cannot tell counts as warm. A big diff (more than 300
changed lines or more than 8 files) also uses fresh sub-agents. A small diff in a cold session
runs inline.

## Considered and rejected

- **A `review: changes` state in the CLI.** It is the clean home for a `fix` verdict, because the
  handoff would stay marked as reviewed. It needs a CLI change, a payload bump and a fixture
  refresh. The owner chose option A. It stays as future work, and the verdict line carries the
  state until then.
- **Always fork.** Run every review in a fork with `context: fork` in the frontmatter. Every small
  review would pay the sub-agent cost, and the person would see only a summary at the gate. When a
  fresh reviewer session picks up the handoff, the fork adds nothing.
- **A thin wrapper.** Wrap the installed `code-review` and `scrutinize` skills with board steps.
  The skill must write board state, and the competing review triggers would stay listed.

## Consequences

- A reviewed handoff is told from an unreviewed one by the verdict line. A `fix` handoff no longer
  shows `review: pending`, so `list` does not mark it for review until the author hands it back.
- The skill needs no change to the handoff CLI. It uses `show`, `claim`, `release` and, on a
  delegated close, `release --status done`.
- The plugin skills `requesting-code-review` and `code-review` stay listed, because
  `skillOverrides` cannot hide them. The description names its triggers and carries a "Not for"
  clause.
