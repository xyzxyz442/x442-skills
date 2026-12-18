---
name: x442-review-handoff
description: Use when work waits for review — a handoff in review pending, "review this handoff", "review this branch", "is this ready to ship", "check the change before I close it". Reviews the change cold against its handoff as the spec, keeps the spec and standards axes apart, reports a defect only with the command that proves it, and turns the verdict into a handoff release. Not for reviewing a plan or design doc, or for fixing the code under review. Chains after run-handoff.
---

# x442-review-handoff

A discipline for the reviewer hat: the session that picks up a handoff in `review: pending` and
decides if the work ships. The handoff is the spec. The verdict becomes a handoff release. A defect
is a defect only when a run proves it.

The output is a report, a verdict, and a handoff in the state that the verdict names. The reviewer
never changes the code under review.

## When to use

- A handoff shows `review: pending`, or `handoff list` marks it `⇤ review`.
- The person asks to review a branch, a commit range, or a change before they close the work.

Do not use it to review a plan or a design doc: this skill reviews a change against its handoff.
Do not use it to fix the code under review. When the change has no spec, ask the person for one.
Stop if nobody can say what the change should do.

## Review cold

Read the change as an outsider. Do not use recall or memory notes about the handoff under review.
Memory carries the author's reasons, and the review must test them.

A session is **warm** when any one of these holds:

- It edited a changed file in this conversation.
- The handoff's `## Activity` shows a checkpoint, hand-back or takeover by this session's id.
  The `handoff claim` output prints the first 8 characters of the id. Compare those with the log.
- Its context was compacted after it worked on this handoff.

If you cannot tell, the session is warm. A warm session never reviews inline.

## Tiers

- **Inline.** The session is cold and the diff is small. One session runs every step.
- **Two axis sub-agents.** The session is cold and the diff is big. One fresh sub-agent runs step
  5 and one runs step 6, in parallel. The session runs the other steps, re-runs every returned
  finding (step 8), and gives the verdict.
- **One whole-review sub-agent.** The session is warm. One fresh sub-agent runs steps 1 to 9. The
  session re-runs every returned finding and applies the verdict.

A diff is **big** when it has more than 300 changed lines or more than 8 files. Changed lines are
insertions plus deletions. Measure with `git diff --merge-base BASE --shortstat`, then add each
untracked file and its line count.

State how many sub-agents you will start and why. Wait for a yes where the person's rules ask for
one. A sub-agent gets the diff commands, the commit list, the handoff path and the sources, as in
[references/sub-agent-brief.md](references/sub-agent-brief.md). It never gets this session's
history. It is read-only on the checkout.

## The board

When the repo has `.agents/handoff/`, use
[`x442-run-handoff`](../../engineering/run-handoff/SKILL.md) for the lease rules.

- **Start.** The person names the handoff, or `handoff list` marks it. Run `handoff show ID`
  first. If `review` is not `pending`, say so and ask before you go on. If `## Current state`
  starts with a `ship` verdict line, the doc waits for the person: report it and do not review it
  again. If it starts with another verdict line, review again only when `## Activity` shows a
  hand-back after that line. Then claim it with
  `handoff claim ID "reviewing"`. The CLI does not record who reviews, so you decide the hat from
  the doc and the session.
- **The verdict line.** Every verdict starts `## Current state` with one line:
  `Review verdict — VERDICT — YYYY-MM-DD`. The findings and the commands that you ran follow it.
  Keep the text that was there below your findings. In a second round, the new verdict line goes
  first and the older ones stay below it. A later session tells a reviewed doc from an unreviewed
  one by this line.
- **ship.** Run the handoff's `## Verify` yourself. Write the verdict line and what you ran. Then
  run `handoff release ID --status open "review verdict ship — waiting for the person to close"`.
  A plain `open` release keeps `review: pending`, so `list` still shows `⇤ review`. The person
  closes it. Never use `--for-review` here: its log line says that the releasing session did the
  work. Run `handoff release ID --status done --verified-by "EVIDENCE"` only when the person told
  this session to close it. The evidence names what you ran, never the author's words.
- **fix or rework.** Write the verdict line and the findings, each with its proof. Under the
  lease, delete the `review:` line from the frontmatter. Never set it to `done`: that means
  reviewed and passed. Leave `reviewer:` as it is. Then run
  `handoff release ID --status open "review verdict VERDICT — N findings"`, with `fix` or `rework`
  as VERDICT. The author claims the doc,
  fixes it, and hands it back with `--for-review`.
- **reject.** Write the verdict line and its reason. Delete `review:`. Run
  `handoff release ID --status open "review verdict reject — REASON"`. Withdrawing the work is the
  person's call, not the reviewer's.
- **Archive.** Never archive the doc unless the person said to close it.

An AI session is a member, not a person. It never holds a person's gate, so a "ship" goes to the
person by default.

When the repo has no board, the person names the change and the spec. Run the same steps. Give the
report and the verdict in the conversation, and say once that it does not survive compaction.

## Step 1 — Pin the change

Use the commit or range that the handoff or the person names. Else use the merge base of the
branch with its target. BASE is the commit before the change: for a range `A..B`, BASE is `A`.
The diff is `git diff --merge-base BASE` plus
`git ls-files --others --exclude-standard`. When a range `A..B` ends at a commit that is not
`HEAD`, use `git diff A B` and skip the untracked files. List the commits with `git log BASE..HEAD --oneline`.

Run `git rev-parse BASE` and check that the diff is not empty. A bad ref or an empty diff fails
here, not inside a sub-agent.

Done when:

- [ ] The range resolves and the diff is not empty.
- [ ] The tier is chosen and, where needed, the person said yes.

## Step 2 — Read the spec

The handoff is the spec. Read `## Context`, `## Where`, `## Verify` and `## Decisions`. Read the
`plan:` and `spec:` links when they exist. Ask the person when the intent is still unclear.

Done when you can list the requirements that the review will check, each with its source line.

## Step 3 — Intent and necessity

Write the goal as one sentence. On every review, ask once if a simpler change reaches it. Check
four options: reuse code that already exists, a smaller change, a change in another layer, or no
change at all. A better option is the necessity finding, and it comes first in the report.

Done when the goal is one sentence, and the simpler-change question has a written answer.

## Step 4 — Trace

For each claimed behaviour, follow the real path from entry to exit. Read the callers and the
callees that the diff does not touch, because a fault often sits where new code meets old code. A
surprise on the path is a lead.

Done when each claimed behaviour has a traced path, and each surprise is a note.

## Step 5 — Spec axis

Find requirements that are missing or only partly done, behaviour that nobody asked for, and
requirements that look done but are wrong. Each finding quotes the spec line. Where the spec is
silent, a reasonable user's expectation is the requirement. List what you set aside as out of
scope, with one reason for each.

Done when each finding has a spec quote, and the set-aside list exists, even if it is empty.

## Step 6 — Standards axis

Read `AGENTS.md`, `CONTEXT.md`, the governance files, and the repo's own lint and test commands.
Skip what tooling already enforces. Apply the smell baseline in
[references/smells.md](references/smells.md) as a judgement call. A documented repo rule overrides
a smell.

Done when each finding cites a repo rule, or names a smell as a judgement call.

## Step 7 — Safety

Find the callers with the graph: `get_impact_radius_tool` with `detail_level="compact"`. Use a
search when the repo has no graph. Find the one fact that makes the change safe, and prove it with
a run. Record how far the proof got. The ladder has five rungs:

1. Stated: you said so. This is not proof.
2. Pointed at the line: a real `file:line`, or the library's own source.
3. Showed it cannot happen: you walked the failure step by step and it does not reach.
4. Ran it: a script or test that calls the real code and fails loudly if you are wrong.
5. Reproduced it in the app.

Done when the safety fact has a rung, and the list of what you checked and cleared exists.

## Step 8 — Prove each finding

A defect carries the command, its output, and the output that the spec requires. Run the command
again before you report it. A finding that you could not run is a question, not a defect. Merge
findings that share a root cause.

Done when each defect has a command that you ran twice, and each unproven finding sits in the
questions list.

## Step 9 — Report and verdict

Write one entry per finding, by severity. Each entry gives the finding with its `file:line`, why
it matters, the evidence, and the smallest change. Keep these parts in this order:

1. The necessity finding from step 3, when there is one.
2. The spec axis section, then the standards axis section. Do not re-rank across the axes.
3. The questions, apart from the defects.
4. The cleared list: what you checked and found safe.
5. One verdict with its biggest reason: `ship`, `fix`, `rework` or `reject`.

Pick the verdict by these rules:

- **ship**: no proven defect, and the necessity question has an answer. Open questions do not
  block a ship, but list them.
- **fix**: one or more proven defects, and the approach is sound.
- **rework**: the approach is wrong, or a simpler change reaches the goal.
- **reject**: the change should not exist at all.

A `ship` verdict lists the paths you traced and the commands you ran. Then write the board state
from "The board".

Done when:

- [ ] Each entry has a `file:line`, evidence, and a smallest change.
- [ ] The verdict has one word and one reason.
- [ ] The handoff, or the conversation, shows the verdict line.
- [ ] The code under review is unchanged: `git status` shows no edit from you to it.

## Red flags

| You think                                | Do this                                                  |
| ---------------------------------------- | -------------------------------------------------------- |
| "Looks good to me."                      | Say what you traced and ran, or keep reviewing.          |
| "I can fix this quickly."                | Report it. Then nobody has reviewed your fix.            |
| "It might break under load."             | Run it, or move it to the questions list.                |
| "The spec lacks it, so it is not a bug." | Judge by what a reasonable user expects.                 |
| "The standards finding is worse."        | Do not re-rank across the axes. Report each axis alone.  |
| "I wrote this, but I am cold."           | You are warm. Start a fresh sub-agent.                   |
| "The author said the check passed."      | Run the check. Write what you saw, never what they said. |

## Cross-model reviewers

Do not start reviewers from other models by default. Start them only when the person asks. Show
the call count first, and wait for a yes. Each reviewer gets the brief in
[references/sub-agent-brief.md](references/sub-agent-brief.md). Re-run every finding they return
(step 8), and merge findings that share a cause.

## Sources

Source: commit `61703f8f71d668e40369940cc95e0d758d02e67b` of mattpocock/skills, the `code-review` skill, MIT. The licence is in `LICENSE-mattpocock-skills.txt` in this folder. The wording is restated in x442's own words.

Source: commit `522986dabe61efd8bee711a6ffe30df679cf6195` of obra/superpowers, the `requesting-code-review` skill, MIT. The licence is in `LICENSE-superpowers.txt` in this folder. The wording is restated in x442's own words.

Source: commit `6ddd43568b1b1629fa4a51a7e834324e8fae88eb` of cursor/plugins, the pstack `interrogate` skill, MIT. The licence is in `LICENSE-pstack.txt` in this folder. The wording is restated in x442's own words.

Source: commit `6ddd43568b1b1629fa4a51a7e834324e8fae88eb` of cursor/plugins, the pstack `blast-radius` skill, MIT. The licence is in `LICENSE-pstack.txt` in this folder. The wording is restated in x442's own words.

Source: commit `a1fc303b274ed06c32d405ba5a6db00ded6e5663` of thananon/9arm-skills, the `scrutinize` skill. Ideas only. That repo has no licence, so no text is copied.
