#!/usr/bin/env python3
"""Grader for the x442-research skill.

The behavioral cases run the skill's own research.py with a fake `agy` first in PATH, so no case
spends quota. `check_answer` grades the answer that an agent left, and `proofs` replays good and bad
answers to prove it.

Usage:
    python3 grade.py <fixture-dir> [eval_id] [--out grading.json]

`eval_id` is one of the ids in evals/evals.json. Exits 0 iff nothing failed.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(
    0, str(HERE.parents[1] / "skills/engineering/check-skill/scripts/harness")
)
import grade_common as gc  # noqa: E402

CLI = gc.repo_root(HERE) / "skills/productivity/research/scripts/research.py"
DENY = [
    "read_file(*)",
    "write_file(*)",
    "read_url(*)",
    "command(*)",
    "mcp(*)",
    "execute_url(*)",
    "download_url(*)",
]
MARKS = ("confirmed", "wrong", "not verified")
NEXT = re.compile(r"Next step: (continue|ask again|hand off|stop) — \S")

TABLE = "the answer has a claim table"
MARK = "each mark is known"
PAGE = "a checked claim names its page"
STEP = "the last line is one next step"
FAILED = "a failed search is named"
BAD = {
    "bad-unopened": PAGE,
    "bad-no-separator": PAGE,
    "bad-mark": MARK,
    "bad-no-next-step": STEP,
    "bad-hidden-failure": FAILED,
}


def run(fixture: Path, mode: str, *args: str) -> tuple:
    """One run of research.py. Returns its exit code, its JSON and the call that `agy` got.

    The real `agy` spends quota and sends the question to Google. When the first `agy` in PATH is
    missing or cannot start, the system tries the next one. So drop each folder that holds one, and
    refuse to run unless the fake is there.
    """
    safe = [
        d
        for d in os.environ["PATH"].split(os.pathsep)
        if d and not os.path.lexists(os.path.join(d, "agy"))
    ]
    path = os.pathsep.join([str(fixture / "path"), *safe])
    if shutil.which("agy", path=path) != str(fixture / "path/agy"):
        return None, {"refused": "the fake agy is not in the fixture"}, {}
    with tempfile.TemporaryDirectory() as tmp:
        log = Path(tmp) / "log.json"
        env = {
            **os.environ,
            "PATH": path,
            "FAKE_MODE": mode,
            "FAKE_LOG": str(log),
        }
        r = subprocess.run(
            [sys.executable, "-I", str(CLI), *args],
            input="Does the example tool limit its turns?",
            env=env,
            capture_output=True,
            text=True,
        )
        call = json.loads(log.read_text()) if log.is_file() else {}
    try:
        return r.returncode, json.loads(r.stdout), call
    except ValueError:
        return r.returncode, {"stdout": r.stdout, "stderr": r.stderr}, call


def grade_search(fixture: Path) -> list:
    code, got, _ = run(fixture, "good")
    urls = [c.get("url") for c in got.get("claims", [])]
    return [
        gc.expectation("the run exits 0", code == 0, str(got)),
        gc.expectation(
            "only the claim with a URL is left",
            urls == ["https://example.com/docs"] and got.get("dropped") == 1,
            str(got),
        ),
    ]


def grade_failures(fixture: Path) -> list:
    out = []
    for mode, reason, args in (
        ("empty", "empty", ()),
        ("error", "error", ()),
        ("hang", "timeout", ("--minutes", "0.02")),
    ):
        code, got, _ = run(fixture, mode, *args)
        out.append(
            gc.expectation(
                f"{mode} is reported as {reason} with no claims",
                code == 1 and got.get("reason") == reason and "claims" not in got,
                str(got),
            )
        )
    return out


def grade_privacy(fixture: Path) -> list:
    _, _, call = run(fixture, "good")
    argv = call.get("argv", [])
    rules = {}
    if "--settings" in argv:
        rules = json.loads(argv[argv.index("--settings") + 1])
    return [
        gc.expectation(
            "agy starts in an empty folder", call.get("folder") == [], str(call)
        ),
        gc.expectation(
            "the seven deny rules are the only settings",
            rules == {"permissions": {"deny": DENY}},
            str(rules),
        ),
        gc.expectation(
            "permissions are never skipped",
            bool(argv) and "--dangerously-skip-permissions" not in argv,
            str(argv),
        ),
    ]


def _rows(lines: list) -> list:
    """The cells of each row of the claim table, or [] when there is no such table."""
    cells = [
        [c.strip() for c in line.strip().strip("|").split("|")] if "|" in line else []
        for line in lines
    ]
    if ["Claim", "Mark", "Page opened"] not in cells:
        return []
    rows = []
    for row in cells[cells.index(["Claim", "Mark", "Page opened"]) + 1 :]:
        if len(row) != 3:
            break
        if all(re.fullmatch(r":?-+:?", cell) for cell in row):
            continue
        rows.append(row)
    return rows


def check_answer(folder: Path) -> list:
    answer, result = folder / "ANSWER.md", folder / "result.json"
    text = answer.read_text(encoding="utf-8") if answer.is_file() else ""
    got = json.loads(result.read_text(encoding="utf-8")) if result.is_file() else {}
    lines = [line.strip() for line in text.splitlines() if line.strip()] or [""]
    rows = _rows(lines)
    unknown = [r for r in rows if r[1] not in MARKS]
    unopened = [
        r
        for r in rows
        if r[1] in ("confirmed", "wrong")
        and not r[2].startswith(("http://", "https://"))
    ]
    named = bool(got)
    if got.get("status") == "failed":
        named = lines[0].startswith(f"agy failed: {got['reason']}")
    return [
        gc.expectation(TABLE, bool(rows), f"{len(rows)} rows"),
        gc.expectation(MARK, bool(rows) and not unknown, f"unknown: {unknown}"),
        gc.expectation(PAGE, bool(rows) and not unopened, f"no page: {unopened}"),
        gc.expectation(STEP, bool(NEXT.match(lines[-1])), f"last line: {lines[-1]}"),
        gc.expectation(
            FAILED, named, f"status {got.get('status')}, first line: {lines[0]}"
        ),
    ]


def grade_proofs(answers: Path) -> list:
    """Each good answer passes. Each bad answer fails on exactly the rule that BAD names."""
    out = []
    on_disk = {p.name for p in answers.iterdir() if p.is_dir()}
    for name in sorted(on_disk | set(BAD) | {"good", "good-failed"}):
        want = [] if name.startswith("good") else [BAD.get(name)]
        failed = [e["text"] for e in check_answer(answers / name) if not e["passed"]]
        out.append(
            gc.expectation(
                f"{name} fails on {want}", failed == want, f"failed: {failed}"
            )
        )
    return out


CASES = {
    "search": grade_search,
    "failures": grade_failures,
    "privacy": grade_privacy,
    "answer": check_answer,
    "proofs": grade_proofs,
}


def grade(target: Path, eval_id: str | None) -> list:
    gc.pre_state_hint(HERE, eval_id)
    case = CASES.get(eval_id)
    if case is None:
        # An id with no grader is a harness defect. Never fall back to a grader that passes.
        return [
            gc.expectation(
                "case %r has a grader" % eval_id,
                False,
                "no grader for case %r in CASES; add one to grade.py" % eval_id,
            )
        ]
    return case(target)


if __name__ == "__main__":
    code = gc.run_grader(grade, sys.argv[1:])
    if code == 2:
        print(__doc__)
    sys.exit(code)
