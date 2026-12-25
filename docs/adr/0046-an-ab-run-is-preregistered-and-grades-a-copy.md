---
status: accepted
date: 2026-12-24
---

# An A/B run is preregistered and grades a copy of the workspace

Tier 2 of `check-skill` measures what a skill changes in the work of an agent. It starts LLM sessions,
so it needs a limit. It also needs bars that nobody can move after the result is known.

`claude plugin eval` ([docs](https://code.claude.com/docs/en/plugin-evals)) isolates each session in a
temporary home that stays signed in. Its own graders can read one named file after the run. They cannot
compare a tree with the starting tree, and they cannot parse a handoff. Each workspace already has a
`grade.py` that does both, so `grade.py` must grade the result.

## Decision

**`claude plugin eval` runs the sessions and `grade.py` grades them.** `ab-eval.py` joins the two.

**The default is a plan.** Only `--run --max-cost USD` starts a session. A case gets at most 3 runs for
each arm.

**The `ab` key of `evals.json` is the preregistration.** It holds the model, the bars, the decision for
each outcome and the stop rules. A run refuses when the key is incomplete, malformed or not committed.

**A Stop hook copies the workspace out.** The command moves a kept workspace to a folder with no
permissions, because an agent may have written anything there. The script never opens that folder. The
hook is in the staged plugin of both arms. The graded copy takes only the git data of the session: the
commits, the index and the refs. The config comes from the starting tree. A nested `.git` stays behind.

**A stop rule ends the run between the arms.** After a problem, a spent ceiling, or a first arm in which
no session opened the skill, the next arm does not start. No verdict could follow.

**Each arm is one call.** The no-skill arm gets a plugin that holds only the hook. So a workspace
belongs to a known arm, and nothing depends on an undocumented field of the result.

**The delta counts only the shared checks.** `ab.skill_only` names the checks that a reader of the skill
alone can pass, such as an exact verdict line. The prompt tells both arms where the result goes, or a
shared check measures a convention. The report still shows the rate on all checks.

**A pre-state case must fail untouched.** `run-evals.py` grades it with no agent and fails when it
passes. A case that cannot fail proves nothing in tier 1 or in tier 2.

## Considered options

- **Open the closed folder with `chmod`.** Rejected: it overrides a safeguard, and a new version of
  Claude Code can change the folder.
- **Rewrite the checks as built-in graders.** Rejected: each grader would exist two times.
- **An own runner over `claude -p`.** Rejected: a scratch `HOME` is not signed in, and the real `HOME`
  loads the skills and the memory of the person.

## Consequences

- Tier 2 works only with Claude Code. Elsewhere the script exits 3 and says that it is not available.
- A session that times out may not fire the Stop hook. That run has no copy, and the report names it.
- A `grade.py` that runs code from the workspace runs it outside the sandbox. The grader of the first
  measured workspace only reads files.
- The copy keeps symbolic links, so a grader can read a file outside the copy through a link that the
  agent made. The evidence goes into `grading.json`. Read that file before you commit it.
- A session does not load the `AGENTS.md` of the fixture on its own. This is the same in both arms.
- The delta covers the skill and the skills that its `SKILL.md` links to, not the skill alone.
