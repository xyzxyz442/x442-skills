# Plan — fix the skill and workspace counts in README.md

Handoff: `readme-counts-handoff`. Scope: `README.md` only. No script, no sub-agent.

## Goal

The counts in words in `README.md` match the folders on disk.

## Counts at the base commit

- Skills: 25 (`ls -d skills/*/*/SKILL.md | wc -l`). Engineering 17, sdlc 7, productivity 1.
- Workspaces: 24 (`ls -d harness/*-workspace | wc -l`). 23 grade a skill, and 1 is
  `agents-md-blocks-workspace`.

## Steps

1. Recount. Verify: the commands above print 25 (17, 7, 1) and 24.
2. Edit the paragraph that starts `Twenty-one skills`. Verify: the words match the counts.
3. Edit the `**Iteration 2**` roadmap line. Verify: the words match the counts.
4. Run `check-skill.py --all` and `prettier --check README.md`. Verify: both exit 0.
5. Commit the edit. Verify: `git diff` shows only the two text changes.
