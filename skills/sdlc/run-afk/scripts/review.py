"""review — the verdict of a review session, and the prompts of the review and the fix session.

A review session follows `x442-review-handoff` cold, changes nothing, and returns its verdict as
validated JSON (`SCHEMA`). `read` turns that into a `Verdict`, or None when it cannot be used: the
schema proves the shape, and `read` proves the sense. The runner writes the verdict to the board.

`state_text` is for the board, where the CLI scans it, so it holds no command output. A verdict
starts with "AFK review verdict", because an attended review skips a doc that starts with its own
"Review verdict — ship" line. `findings_text` is a private file for the fix session.

The module reads and writes nothing.
"""

from __future__ import annotations

from dataclasses import dataclass, fields
from pathlib import Path

from plan import CONTRACT, WORKER_RULES
from report import line

SHIP, FIX, REWORK, REJECT = "ship", "fix", "rework", "reject"
WORDS = (SHIP, FIX, REWORK, REJECT)
AXES = ("necessity", "spec", "standards")


@dataclass(frozen=True)
class Finding:
    axis: str
    where: str
    what: str
    command: str
    output: str
    change: str


@dataclass(frozen=True)
class Verdict:
    word: str
    reason: str
    findings: tuple[Finding, ...]
    questions: tuple[str, ...]
    checked: tuple[str, ...]


def _object(cls, **properties: dict) -> dict:
    names = [f.name for f in fields(cls)]
    return {
        "type": "object",
        "properties": {n: properties.get(n, {"type": "string"}) for n in names},
        "required": names,
        "additionalProperties": False,
    }


_TEXTS = {"type": "array", "items": {"type": "string"}}
# JSON Schema draft-07, the version that Claude Code validates against. It has no `$schema` key.
SCHEMA = _object(
    Verdict,
    word={"type": "string", "enum": list(WORDS)},
    findings={
        "type": "array",
        "items": _object(Finding, axis={"type": "string", "enum": list(AXES)}),
    },
    questions=_TEXTS,
    checked=_TEXTS,
)


def _finding(data: object) -> Finding | None:
    names = [f.name for f in fields(Finding)]
    if not isinstance(data, dict) or not all(
        isinstance(data.get(n), str) for n in names
    ):
        return None
    if data["axis"] not in AXES:
        return None
    # A defect is a defect only when a command proves it.
    if not all(data[n].strip() for n in ("where", "what", "command")):
        return None
    return Finding(**{n: data[n] for n in names})


def _texts(data: object) -> tuple[str, ...] | None:
    if not isinstance(data, list) or not all(isinstance(t, str) for t in data):
        return None
    return tuple(data)


def read(data: object) -> Verdict | None:
    """The verdict in the structured output, or None when a run cannot act on it."""
    if not isinstance(data, dict) or data.get("word") not in WORDS:
        return None
    reason, listed = data.get("reason"), data.get("findings")
    if (
        not isinstance(reason, str)
        or not reason.strip()
        or not isinstance(listed, list)
    ):
        return None
    findings = tuple(_finding(item) for item in listed)
    questions, checked = _texts(data.get("questions")), _texts(data.get("checked"))
    if None in findings or questions is None or checked is None:
        return None
    # `fix` with nothing to fix, and `ship` with a proven defect, contradict themselves.
    if (data["word"] == FIX and not findings) or (data["word"] == SHIP and findings):
        return None
    return Verdict(data["word"], reason, findings, questions, checked)


def state_text(v: Verdict, day: str) -> str:
    """The verdict for `## Current state`, one line for each part, with no command output."""
    rows = [f"AFK review verdict — {v.word} — {day} — {line(v.reason)}"]
    rows += [
        f"{n}. [{f.axis}] {line(f.where)} — {line(f.what)} — proof: {line(f.command)}"
        f" — change: {line(f.change) or 'none given'}"
        for n, f in enumerate(v.findings, 1)
    ]
    rows += [f"Question: {line(q)}" for q in v.questions]
    rows += [f"Checked: {line(c)}" for c in v.checked]
    return "\n".join(rows)


def findings_text(v: Verdict) -> str:
    """The findings for the fix session, with the output that proves each one."""
    parts = [f"Verdict: {v.word} — {line(v.reason)}"]
    for n, f in enumerate(v.findings, 1):
        parts.append(
            f"{n}. [{f.axis}] {line(f.where)}\n"
            f"What: {f.what}\nCommand: {f.command}\nOutput:\n{f.output}\n"
            f"Smallest change: {f.change}"
        )
    return "\n\n".join(parts) + "\n"


# --- the prompts --------------------------------------------------------------------------------


# An open call makes the handoff ISSUES and stops the chain, so a worker keeps the word for a choice.
OPEN_CALLS = """An open call is a choice that the handoff does not settle and only the owner can make. It keeps your
work out of the run branch, and it stops each handoff that waits for this one. So these are not
open calls:
- A rule that the handoff states is decided. Build it, also when you would choose differently.
- A step that the owner always does: the review, the push, the pull request, the merge, the CI.
- A note about work outside the scope.
Write a doubt about a decided rule, or such a note, under "What changed" in the result file."""


def review_prompt(
    run: str, repo: Path, id_: str, brief: Path, result: Path, branch: str, base: str
) -> str:
    return f"""AFK run {run}. Nobody is at the keyboard, so nobody can answer a question.

Review one change, cold. Follow the installed skill x442-review-handoff, steps 1 to 9.

- Handoff: {id_}. The spec is the brief {brief}.
- The change is the range {base}..{branch}. Your worktree stands on that branch.
- The author's claims are in {result}. A claim is not evidence: run the check yourself.
- The rules of the repository are in {repo}, the same files as in your worktree.

These rules win over the skill where they differ:

- The runner writes the verdict to the board. Do not read, claim or release anything there.
- Change no file and make no commit. A review that changes the worktree does not count.
  Write a scratch file only outside the worktree. Do not push.
- You are cold. When the diff is big, you may start at most two sub-agents, one for each axis.
  The yes to this run covers them. A hook denies each call above that number.
- A finding needs a command that you ran twice. Without one, it is a question.
- "ship" has no finding. "fix" has one or more. Put a remark that is no defect in the questions.
- Name paths from the root of the repository. Never copy a credential value into the verdict.

Return the verdict through the structured output, with these parts:
word (ship, fix, rework or reject), reason (the biggest one), findings, questions, and checked
(each path you traced and each command you ran).
"""


def fix_prompt(
    run: str,
    repo: Path,
    id_: str,
    brief: Path,
    result: Path,
    branch: str,
    base: str,
    findings: Path,
    agents: int,
) -> str:
    return f"""AFK run {run}. Nobody is at the keyboard, so nobody can answer a question.

An earlier session built a change. Fix what a check found in it, and nothing else.

Read these files first, in this order:
1. {repo / WORKER_RULES} — your rules. The section "{CONTRACT}" applies to you.
2. {brief} — the assignment, {id_}.
3. {findings} — what to fix.
4. {result} — the result of the earlier session.

Branch: {branch}. Your worktree stands on it already. Do not create, switch or merge a branch.
The change so far: {base}..{branch}
Do not push and do not open a pull request.

- Find the cause of each finding first, as x442-debug does. Then write a test that fails, where one
  fits, and make it pass.
- Commit the fix on the branch.
- When a finding is wrong, change nothing for it, and say why under "What changed".
- Never edit a grader, an eval case or a verify-*.sh file to make a check pass.
- Bring {result} up to date: the status, the evidence for each box, and the open calls. Do not
  commit it.

{OPEN_CALLS}

The yes to the plan of this run covers sub-agents. You may start up to {agents}. A hook denies each
call above that number.

Your final message is one short paragraph: the result status, the branch, and what is missing.
"""
