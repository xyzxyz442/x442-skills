---
status: accepted
date: 2026-12-09
---

# Tier 0 ratchets every rule against a committed baseline

`check-skill` is the tier 0 markdown lint. It checks the frontmatter of each skill, the links, the
emoji and the destructive commands. It also checks the writing rules of the governance block:
sentences of at most 25 words, and plain words.

This repo already breaks those rules. On 2026-12-08, 1,670 sentences were longer than 25 words, in
109 of 115 markdown files. A gate that fails on every old finding cannot start. A rewrite of every
flagged file comes first, and that is a large diff on the setup skills before any new work.

## Decision

**Every rule is a two-way ratchet against `.check-skill.json`.** The file holds one count for each
file and each rule. The check compares the live count with the baseline:

- A count above the baseline fails. New text must add no finding.
- A count below the baseline also fails. The same commit must lower the baseline.
- A file with no baseline entry starts at zero.

**There is no separate hard rule.** The frontmatter rules start at a baseline of 0 on every
skill, so in practice they are hard. Nobody ever raises a baseline to pass a check. The author
rewrites the text instead.

**A fix lowers the baseline in the same commit.** Run `check-skill.py --staged --update-baseline`
and stage `.check-skill.json`. The pre-commit hook and the CI job run the same check.

## Considered options

- **Clean first.** Rewrite every flagged file, then make every rule a hard gate. Rejected: it
  delays all new work behind a rewrite of 1,670 sentences.
- **New files only.** Apply the writing rules only to new specs, plans and ADRs. Rejected: old
  files can get worse, and nobody ever fixes an existing finding.
- **A one-way ratchet.** Fail on a rise and ignore a fall. Rejected: a fixed file could then
  regress up to its old count without a failure.

## Consequences

- Old findings stay until someone touches the file. A touch that fixes one costs one extra edit.
- A new file starts clean. A new rule can start on a repo with existing findings.
- The baseline is one small committed file. A reviewer sees every change to it in the diff.
- A rename moves the baseline entry. Run `--staged --update-baseline` in the renaming commit.
- The check runs from the skill folder in this version. The CI of other repos waits for tier 1.
