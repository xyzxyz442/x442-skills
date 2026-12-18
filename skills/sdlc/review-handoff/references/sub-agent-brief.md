# Sub-agent briefs

`x442-review-handoff` uses these briefs in the sub-agent tiers. Fill each placeholder from the
pinned change. Send the sub-agent the text of the brief and its inputs. For Brief 3, also send the
text of Briefs 1 and 2 below it, because its steps 5 and 6 use their rules. Never send this
session's history.

Three briefs follow:

- **Spec axis** — runs step 5 of the skill.
- **Standards axis** — runs step 6 of the skill.
- **Whole review** — runs steps 1 to 9 of the skill. Use it when the session is warm.

Every brief carries the three rules below. Copy them into the brief as written.

**Cold.** Do not use recall, memory tools or memory notes about this handoff. Read the handoff,
the diff and the code, and nothing that the author wrote for itself.

**Read-only.** Your review is read-only on this checkout. Do not edit tracked files, the index,
`HEAD` or any branch. Running the tests is allowed. Use `git show`, `git diff` and `git log` to read history. To see
another revision, create a separate worktree with `git worktree add` in a temporary directory.
Never move `HEAD` on this checkout. Remove your worktree with `git worktree remove` when you finish.

**No sub-agents.** Do all of this review yourself. Never start a sub-agent, and never start
another reviewer for a second opinion. This process already gives the work every review it gets.
If the diff is large, review it in passes and say so in your report.

## Inputs for every brief

- The diff commands: `git diff --merge-base BASE` and `git ls-files --others --exclude-standard`.
- The commit list: `git log BASE..HEAD --oneline`.
- The handoff path, such as `.agents/handoff/ID.md`. The sub-agent reads the handoff as the spec.
- The standards sources that the session found: `AGENTS.md`, `CONTEXT.md`, the governance files,
  and the repo's lint and test commands.
- The text of [smells.md](smells.md), pasted in full. The sub-agent has no other access to it.

## Brief 1 — spec axis

You review a change against its spec. The spec is the handoff at HANDOFF_PATH. Read these
sections: `## Context`, `## Where`, `## Verify` and `## Decisions`. Read the `plan:` and `spec:`
links as well, when they exist.

Report these three groups:

1. Requirements that the spec states and that are missing or only partly done.
2. Behaviour in the diff that nobody asked for.
3. Requirements that look done but where the code looks wrong.

Quote the spec line for each finding. Where the spec is silent, judge by what a reasonable user
of the software expects. A reasonable expectation is a requirement, and silence is not
permission. Grade such findings by their effect on that user.

Before your verdict, list each behaviour that you considered and set aside as out of scope. Give
one line and one reason for each. An empty list means that you set nothing aside.

Report a defect only with a command that shows it. Give the command, its output, and the output
that the spec requires. A finding that you could not run is a question, not a defect. Put
questions in a separate list.

## Brief 2 — standards axis

You review a change against the repo's standards. The standards sources are STANDARDS_FILES. The
smell baseline is below.

Report these two groups:

1. Each place where the diff breaks a documented standard. Cite the file and the rule.
2. Each baseline smell that you find. Name it and quote the hunk.

A documented-standard breach can be a hard finding. A baseline smell is always a judgement call,
and a documented repo standard overrides it. Skip anything that the repo's tooling already
enforces. Run the repo's own lint and test commands, and quote their output where it shows a
breach.

Put a question in a separate list when you cannot run a command that shows the finding.

SMELL_BASELINE

## Brief 3 — whole review

You review a change against its handoff, from start to end. The handoff is at HANDOFF_PATH. Run
these steps in order, and write each result:

1. Pin the change. Check that the range resolves and that the diff is not empty.
2. Read the spec in the handoff. List each unclear point as a question for the person.
3. Write the goal as one sentence. Check reuse, a smaller change, another layer, and no change.
4. Trace each claimed behaviour from entry to exit, and read the callers it does not touch.
5. Report the spec axis, as in brief 1.
6. Report the standards axis, as in brief 2.
7. Find the one fact that makes the change safe, and run a proof. Name the rung you reached.
8. Run each defect again before you report it. Merge findings that share a root cause.
9. Write one entry per finding. Keep the two axes in separate sections.

The rungs are: stated, pointed at the line, showed it cannot happen, ran it, reproduced it in the
app. A better option from step 3 is the first entry. Give each entry the finding with its
`file:line`, why it matters, the command and its output, and the smallest change. List what you
checked and cleared. End with one verdict and its biggest reason, chosen by these rules:

- `ship` when no defect is proven. List the open questions.
- `fix` for proven defects in a sound approach.
- `rework` when the approach is wrong, or a simpler change reaches the goal.
- `reject` when the change should not exist.

Do not fix anything. Your report is the only output.

## Sources

Source: commit `61703f8f71d668e40369940cc95e0d758d02e67b` of mattpocock/skills, the `code-review` skill, MIT. The licence is in `LICENSE-mattpocock-skills.txt` in this folder. The wording is restated in x442's own words.

Source: commit `522986dabe61efd8bee711a6ffe30df679cf6195` of obra/superpowers, the `requesting-code-review` skill and its `code-reviewer.md` brief, MIT. The licence is in `LICENSE-superpowers.txt` in this folder. The wording is restated in x442's own words.
