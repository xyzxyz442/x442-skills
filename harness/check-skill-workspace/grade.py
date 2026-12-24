#!/usr/bin/env python3
"""Grader for the x442-check-skill skill.

Wraps the skill's bundled verify-check-skill.sh and asserts, per fixture, what the verifier
reported. The verifier names a failing (file, rule) in each check.clean message, so a failing
fixture must show exactly one check.clean failure that names its planted rule. Read-only and
LLM-free.

Usage:
    python3 grade.py <fixture-dir> [eval_id] [--out grading.json]

`eval_id` is one of the ids in evals/evals.json (clean | baselined | frontmatter-broken |
links-broken | prose-long | destructive-example). With no eval_id, only the generic
assertions run. Prints grading.json to stdout, and also writes it when --out is given.
Exits 0 iff nothing failed.
"""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(
    0, str(HERE.parents[1] / "skills/engineering/check-skill/scripts/harness")
)
import grade_common as gc  # noqa: E402

REPO = gc.repo_root(HERE)
VERIFY = REPO / "skills/engineering/check-skill/scripts/verify-check-skill.sh"

# The one rule each failing fixture plants.
PLANTED_RULE = {
    "frontmatter-broken": "F2",
    "links-broken": "L1",
    "prose-long": "W1",
    "destructive-example": "S1",
}
PASSING = ("clean", "baselined")


def grade(target: Path, eval_id: str | None) -> list[gc.Expectation]:
    """Grade in an isolated copy: check-skill reads files through git, and the verifier resolves
    the git toplevel, so a fixture nested in x442-skills would otherwise be graded as the outer
    repo."""
    gc.pre_state_hint(HERE, eval_id)
    graded, cleanup = gc.isolated_git_target(target)
    if graded != Path(target).resolve():
        print(
            f"[grade] isolated fixture to its own git root: {graded}", file=sys.stderr
        )
    try:
        return _grade(graded, eval_id)
    finally:
        cleanup()


def _grade(target: Path, eval_id: str | None) -> list[gc.Expectation]:
    findings = gc.verify_findings(VERIFY, target)
    exps = [gc.finding(findings, "config.present", "pass")]
    if eval_id in PASSING:
        # hook.wired warns here (the fixture has no hook). It is advisory and never moves the exit
        # code, so assert on fails rather than on a zero warn count.
        exps.append(gc.run_verify_script(VERIFY, target))
        exps.append(gc.finding(findings, "check.clean", "pass"))
        exps.append(gc.no_findings_at(findings, "fail"))
    elif eval_id in PLANTED_RULE:
        rule = PLANTED_RULE[eval_id]
        fails = [f for f in findings.get("check.clean", []) if f["level"] == "fail"]
        exps.append(
            gc.expectation(
                "exactly one check.clean failure",
                len(fails) == 1,
                f"{len(fails)} check.clean failure(s)",
            )
        )
        named = bool(fails) and f" {rule} " in f" {fails[0]['message']} "
        exps.append(
            gc.expectation(
                f"the check.clean failure names rule {rule}",
                named,
                fails[0]["message"][:160] if fails else "no check.clean failure",
            )
        )
        all_fails = [
            f for lst in findings.values() for f in lst if f["level"] == "fail"
        ]
        exps.append(
            gc.expectation(
                "no other check fails",
                len(all_fails) == len(fails),
                f"{len(all_fails)} fail(s) in all, {len(fails)} from check.clean",
            )
        )
    return exps


if __name__ == "__main__":
    code = gc.run_grader(grade, sys.argv[1:])
    if code == 2:
        print(__doc__)
    sys.exit(code)
