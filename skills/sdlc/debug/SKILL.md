---
name: x442-debug
description: Use when a bug, failing test, crash, wrong output or performance regression needs its cause found — "debug this", "fix this bug", "it gives X but should be Y", "why does this fail", "this test is red", "it broke after the upgrade", or a pasted stack trace or error log. Builds a loop that goes red on the bug before any theory, disproves hypotheses before trusting them, keeps every ruled-out theory on the handoff board so it survives compaction, and closes only with a test that failed before the fix. Chains after run-handoff.
---

# x442-debug

A discipline for finding the cause of a bug and proving the fix. It has six phases. Each phase
ends in a "Done when" checklist. Do not start a phase before the previous checklist holds.

The exit artifact is a root cause plus a regression test that failed before the fix.

## When to use

- A bug, a failing test, a crash, wrong output, or a performance regression.
- A fix already failed, or the cause is not clear.

Do not use it for a bug whose cause and fix are both clear before any run, such as a typo. Do not
use it for a live outage: that needs incident response first. A write-up after the fix belongs to
the retro.

## Start with the recital

State these four lines once, in the first response of a debug session:

1. Loop first — one command that goes red on this bug.
2. Find where it fails — debugger, then trace, then probes.
3. Disprove before you believe.
4. Every run goes in the ledger.

If the person says to skip it, skip the recital and keep the steps.

## The board

The **ledger** is the record of every run in the session: what changed, what happened, and what it
ruled in or out. When the repo has `.agents/handoff/`, the board keeps it. Use
[`x442-run-handoff`](../../engineering/run-handoff/SKILL.md) for the commands.

- **Start.** If the session holds a handoff for this bug, use it. If not, file one with
  `handoff new ID --title "TITLE"` and claim it. The title names the symptom.
- **Read first.** Read its `## Ruled out` before the first hypothesis. Do not test a listed theory
  again without new evidence.
- **The loop.** When the red command exists, write it in `## Verify` and run `handoff checkpoint ID`.
- **The ledger.** A run that rules a hypothesis out becomes one `## Ruled out` line at once:
  `- HYPOTHESIS — WHY IT FAILED — THE RUN THAT SHOWED IT`. Runs that support a hypothesis stay in
  the conversation. At each checkpoint, write their summary and the current lead in
  `## Current state`.
- **Close.** `handoff release ID --status done --verified-by "EVIDENCE"`. The evidence names the
  regression test. It also says that the test failed before the fix commit and passes after it.
  Use `--for-review` when the person should look first.
- **No repro.** Release `--status blocked --blocked-on "external: WHAT WAS ASKED FOR"`. Or release
  `--status open`, with `## Current state` saying what is missing.

When the repo has no board, run the same steps. Keep the ledger in the conversation, and say once
that it does not survive compaction.

## Phase 1 — Build a loop that goes red

A loop is one command that drives the bug's code path and asserts the person's exact symptom. With
a tight loop, the later phases only consume it. Without one, reading code gives you a theory and no
way to test it. Spend most of the effort here.

Ways to build one, roughly in this order:

1. A failing test at the seam that reaches the bug: unit, integration or end to end.
2. An HTTP script against a running dev server.
3. A CLI call with a fixture input, diffed against a known-good output.
4. A headless browser script that asserts on the DOM, the console or the network.
5. A captured request, payload or event log, replayed through the code path alone.
6. A throwaway harness: the smallest part of the system that reaches the bug.
7. A property or fuzz loop over many random inputs, for "sometimes wrong" output.
8. A bisection harness between a good and a bad state, run with `git bisect run`.
9. A differential loop: the same input through two versions or two configs, diffed.
10. A person in the loop, as a last resort. Copy [`scripts/hitl-loop.sh`](scripts/hitl-loop.sh), so the loop is still structured.

Then tighten it. Make it faster: cache setup and narrow the scope. Make the signal sharper: assert
the symptom, not "did not crash". Make it deterministic: pin the time, seed the random generator,
isolate the file system, and freeze the network.

**A flaky bug** needs a higher reproduction rate, not a clean repro. Loop the trigger, run it in
parallel, add stress, and narrow the timing window. A 50% rate is debuggable. A 1% rate is not.

**No loop.** Stop and say so. List what you tried. Ask for one of three things: access to an
environment that shows the bug, a redacted artifact, or permission to add temporary
instrumentation. A HAR file, a log dump and a core dump are useful artifacts. Do not hypothesise without a loop.

Done when you can name one command, already run at least once, with its redacted output shown:

- [ ] It drives the bug's code path and can go red on this bug, and green once it is fixed.
- [ ] It gives the same verdict on every run, or a pinned high rate for a flaky bug.
- [ ] It runs in seconds.
- [ ] An agent can run it with no person, or a person only through `scripts/hitl-loop.sh`.

## Phase 2 — Reproduce and minimise

Run the loop and watch it go red. Check that it shows the symptom the person reported, not a
different failure nearby. Capture the exact symptom: the error text, the wrong value, the timing.

Then minimise. Remove one input, caller, config value or step at a time, and run the loop after each
cut. Keep only what the failure needs. A small repro leaves fewer suspects, and it becomes the
regression test in Phase 5.

Done when:

- [ ] The loop shows the reported symptom on repeated runs.
- [ ] Removing any element that is left makes the loop go green.

## Phase 3 — Find where it fails

Find where the code breaks, and what keeps it from breaking in the working case. Use the tools in
this order, and go to the next one only when the previous one cannot reach the bug:

1. A debugger. Step to the failure. One breakpoint gives more than ten logs.
2. A source trace. Follow the path from end to end. List every setting that can change the result.
   Look at config, environment variables, flags, branch conditions, input shape and timing.
3. Probes in the code, at the place you suspect. Tag each one `[DBG-xxxx]` with four hex characters.

Then change one setting at a time. Also do these checks:

- Read the whole error and the whole stack trace. Note each file, line and code.
- Check recent changes: the diff, recent commits, new dependencies, config and environment.
- Find similar code that works. List every difference between it and the broken code, however small.
- Trace a bad value backward through its callers to the place where it starts.
- In a system of several parts, log what enters and leaves each boundary. Run once, and see which boundary breaks.

Done when you can name the place where the real behaviour leaves your model of the code.

## Phase 4 — Hypothesise and disprove

Write 3 to 5 ranked hypotheses before you test any of them. One hypothesis anchors on the first
plausible idea. Each hypothesis states a prediction: "If X is the cause, changing Y makes the bug
go away." A hypothesis with no prediction is a guess. Sharpen it or drop it.

Show the ranked list to the person. They often know something that re-ranks it. Do not wait for an
answer if they are away.

Then test the list:

1. Run the cleanest disproof first. A hypothesis that survives it is worth a proof.
2. Change one variable in each run.
3. Pick the run that splits the remaining candidates the most, as in a binary search.
4. Check a surviving hypothesis against every run in the ledger, not only the last one.
5. When a run refutes a hypothesis, revert every change it motivated, and write its ledger line.

Done when one hypothesis survives its disproof and explains every run in the ledger.

## Phase 5 — Fix with a regression test

First ask whether the state that triggered the bug is legitimate. If it is, handle it where the code
broke. If it should never exist, find what produced it: a guard, a retry or a swallowed error at the
symptom only hides the bug.

Find a correct seam for the test: one where the test runs the bug's real pattern as it happens at
the call site. A test at a seam that is too shallow gives false confidence. When no correct seam
exists, that is a finding. Record it in `## Current state` and in the commit message.

1. Turn the minimised repro into a test at that seam.
2. Run it and watch it fail on the symptom.
3. If you forced the red by changing code or a fixture, diff it against a clean copy.
4. Commit the failing test alone.
5. Make the smallest change the evidence supports, and commit it separately.
6. Run the test, then the Phase 1 loop on the original scenario.
7. Search for the same fault in other places, and fix the pattern.

**When fixes fail.** After two failed fixes that share a premise, write the premise in one sentence.
Test the premise itself before a third fix. After three failed fixes, stop and ask the person
whether the design is wrong. Do not try a fourth.

If finding the cause needed a deep dig, propose a cheap signal that would show it at first look.

## Phase 6 — Clean up and close

Do not close without a reliable repro, a known root cause, and a fix that the loop proves.

Done when:

- [ ] The Phase 1 loop is green on the original scenario.
- [ ] The regression test passes, or the missing seam is recorded.
- [ ] `grep -rn "\[DBG-" .` finds nothing.
- [ ] Throwaway scripts are removed with `trash`, or kept in a marked debug folder.
- [ ] The fix commit message states the cause that held.
- [ ] The handoff is closed with the evidence described in "The board".

Sometimes the cause is outside the code: the environment, timing or an external system. Then record
what you investigated, handle the condition (a retry, a timeout or a clear error), and add a signal.
Most "no root cause" results are an investigation that stopped too early.

## Performance bugs

Logs are usually the wrong tool. Measure a baseline first: a timing harness, a profiler or a query
plan. Then bisect between the good and the bad state, and measure each step. Fix only after the
measurement shows where the time goes.

## Red flags

| You think                                   | Do this                                  |
| ------------------------------------------- | ---------------------------------------- |
| "Quick fix now, investigate later."         | Go back to Phase 1.                      |
| "Change X and see what happens."            | Write the prediction first.              |
| "Make several changes, then run the tests." | Change one variable in each run.         |
| "I see the problem, let me fix it."         | Run the disproof first.                  |
| "One more fix" after two failed fixes.      | Write the shared premise and test it.    |
| "I checked it by hand, the test can wait."  | Write the test. Do not close without it. |

## Redact

You show commands, output and captured artifacts. Replace every secret with `<REDACTED>` first.
Build loops that read credentials from environment variables, so the value stays out of what you
show. Captured artifacts carry auth headers: quote only the lines that carry the signal. If the
redacted output is not enough, say so and ask the person.

## Sources

Source: commit `61703f8f71d668e40369940cc95e0d758d02e67b` of mattpocock/skills, the `diagnosing-bugs` skill and its `hitl-loop.template.sh`, MIT. The licence is in `LICENSE-mattpocock-skills.txt` in this folder. The wording is restated in x442's own words.

Source: commit `522986dabe61efd8bee711a6ffe30df679cf6195` of obra/superpowers, the `systematic-debugging` skill and `root-cause-tracing.md`, MIT. The licence is in `LICENSE-superpowers.txt` in this folder. The wording is restated in x442's own words.

Source: commit `21fd23b108e61ccfbc99f48a07a3168dbec8e052` of cursor/plugins, the pstack `poteto-mode/playbooks/bug-fix.md` playbook, MIT. The licence is in `LICENSE-pstack.txt` in this folder. The wording is restated in x442's own words.

Source: commit `21fd23b108e61ccfbc99f48a07a3168dbec8e052` of cursor/plugins, the pstack `principle-fix-root-causes` skill, MIT. The licence is in `LICENSE-pstack.txt` in this folder. The wording is restated in x442's own words.

Source: commit `21fd23b108e61ccfbc99f48a07a3168dbec8e052` of cursor/plugins, the pstack `principle-attack-the-premise` skill, MIT. The licence is in `LICENSE-pstack.txt` in this folder. The wording is restated in x442's own words.

Source: commit `a1fc303b274ed06c32d405ba5a6db00ded6e5663` of thananon/9arm-skills, the `debug-mantra` skill. Ideas only. That repo has no licence, so no text is copied.

Source: commit `a1fc303b274ed06c32d405ba5a6db00ded6e5663` of thananon/9arm-skills, the `post-mortem` skill. Ideas only. That repo has no licence, so no text is copied.
