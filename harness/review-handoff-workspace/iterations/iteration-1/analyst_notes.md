# Analyst notes — review-handoff, iteration-1

## What this measures

This is the pilot of the first A/B run with real agent sessions. It ran `defect`, `clean` and `unneeded`
one time in each arm, on 2026-12-25, at commit `5da656e7`. The bars, the decisions and the stop rules were
committed before the run, in the `ab` key of `evals.json`. The with-skill arm also had `run-handoff`,
because the skill links to it.

## Result

The preregistered verdict is **`delta_low`**: the shared delta is +0.11, and the bar is +0.20.

| Measure              | With skill | Without skill | Delta |
| -------------------- | ---------- | ------------- | ----- |
| Shared checks        | 1.00       | 0.89          | +0.11 |
| All checks           | 1.00       | 0.50          | +0.50 |
| Mean list price, USD | 0.43       | 0.60          | -0.17 |
| Mean turns           | 13         | 15            | -2    |

All 6 sessions finished and were graded. Each with-skill session opened the skill. The run cost
3.09 USD at list price, above the estimate of 2.40 and below the ceiling of 5.

## What the sessions show

- **The model reviews well without the skill.** It found the split defect, it found the duplicate of
  `slugify`, and it approved the clean change. It never edited the code and never closed the handoff.
- **The skill adds the protocol.** Only the with-skill arm wrote the verdict line, and only that arm
  removed `review:` after a negative verdict. These 8 failures explain almost all of the +0.50.
- **One shared check differs.** Without the skill, the `defect` review gave a table of inputs and
  outputs, and no command. So the whole shared delta is one check in one session.

## Limits

- One run for each case and arm shows a direction, not a proof.
- The cases are small, and both arms found every planted fault. This run cannot show if the skill helps on
  a big diff, with a warm session, or with a fault that is hard to find.
- The shared checks have little room. An untouched workspace already passes 0.67 to 0.75 of them.
- The price difference is 3 sessions against 3. Do not cite it as a saving.

## Decision

The preregistered decision is to cut the skill down to what the skill-only checks need. The bars stay as
they are. The cut is a change to another skill, so it is separate work. Before that cut, the person decides if
harder cases must come first, because these cases do not test the sections on tiers, tracing and safety.

## Reproduce

`python3 -I skills/engineering/check-skill/scripts/harness/ab-eval.py review-handoff-workspace --run
--max-cost 5` starts 6 new sessions. Ask the person first.
