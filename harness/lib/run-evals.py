#!/usr/bin/env python3
"""Grade every scripted eval of the harness on a scratch copy of its fixture.

Runs each post-state, precondition and behavioral case in harness/*-workspace/evals/evals.json.
Pre-state cases are skipped: they are inputs that fail by design until an agent runs the skill
(the repair targets, for example). Each fixture is copied (tracked files only, so a local
gitignored file cannot change a result) to a directory named after the fixture, because some
installers derive the repo name from the dirname. The workspace's grade.py then grades that copy.
Read-only on the repo, LLM-free, standard library only.

Usage:
    python3 harness/lib/run-evals.py [--workspace NAME ...] [--out DIR]
    python3 harness/lib/run-evals.py --list-workspaces

--workspace takes a directory name such as setup-project-tooling-workspace and may repeat; with
none, every workspace runs. Results (each grading.json) stay in --out, by default a new temporary
directory. --list-workspaces prints a JSON array of the workspaces that hold at least one scripted
case. Exits 0 iff every case graded and nothing failed.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
HARNESS = REPO / "harness"
GRADED_KINDS = ("post-state", "precondition", "behavioral")


def scripted_cases(workspace: Path) -> list[dict]:
    evals_file = workspace / "evals" / "evals.json"
    if not (evals_file.is_file() and (workspace / "grade.py").is_file()):
        return []
    data = json.loads(evals_file.read_text())
    cases = data["evals"] if isinstance(data, dict) else data
    return [c for c in cases if c.get("kind") in GRADED_KINDS]


def workspaces() -> list[Path]:
    return [w for w in sorted(HARNESS.glob("*-workspace")) if scripted_cases(w)]


def copy_tracked(src: Path, dst: Path) -> None:
    listed = subprocess.run(
        ["git", "-C", str(src), "ls-files", "-z", "."], capture_output=True, check=True
    ).stdout
    for rel in filter(None, listed.decode().split("\0")):
        s, t = src / rel, dst / rel
        t.parent.mkdir(parents=True, exist_ok=True)
        if s.is_symlink():
            os.symlink(os.readlink(s), t)
        elif s.exists():
            shutil.copy2(s, t)


def grade_case(
    ws: Path, case: dict, out: Path
) -> tuple[str, dict | None, str, list[str]]:
    """Grade one case. Returns (label, summary-or-None, problem-or-empty, failed expectations)."""
    label = f"{ws.name}/{case['id']}"
    fixture = ws / case["fixture"]
    run_dir = out / ws.name / case["id"]
    # A fresh directory per case, so a grading.json left by an earlier run into the same --out
    # can never stand in for this one.
    try:
        run_dir.mkdir(parents=True)
    except FileExistsError:
        return label, None, f"{run_dir} already exists; pass a fresh --out", []
    target = run_dir / fixture.name
    copy_tracked(fixture, target)
    grading = run_dir / "grading.json"
    proc = subprocess.run(
        [
            sys.executable,
            str(ws / "grade.py"),
            str(target),
            case["id"],
            "--out",
            str(grading),
        ],
        capture_output=True,
        text=True,
    )
    try:
        result = json.loads(grading.read_text())
        summary = result["summary"]
    except (OSError, ValueError, KeyError):
        return (
            label,
            None,
            f"no grading.json (exit {proc.returncode}) {proc.stderr.strip()[-300:]}",
            [],
        )
    total = summary["passed"] + summary["failed"]
    if summary["failed"]:
        details = [
            f"{exp['text']}: {str(exp.get('evidence', ''))[:300]}"
            for exp in result.get("expectations", [])
            if not exp.get("passed") and not exp.get("skipped")
        ]
        return label, summary, f"{summary['passed']}/{total}", details
    if proc.returncode != 0:
        # A grader exits 0 iff nothing failed; a nonzero exit over a clean summary means it
        # crashed after writing its result.
        return (
            label,
            summary,
            f"exit {proc.returncode} {proc.stderr.strip()[-300:]}",
            [],
        )
    return label, summary, "", []


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--workspace", action="append", default=[])
    ap.add_argument("--out", help="result directory (default: a temporary one)")
    ap.add_argument("--list-workspaces", action="store_true")
    args = ap.parse_args()

    if args.list_workspaces:
        print(json.dumps([w.name for w in workspaces()]))
        return 0

    selected = workspaces()
    if args.workspace:
        unknown = sorted(set(args.workspace) - {w.name for w in selected})
        if unknown:
            print(f"unknown or empty workspace: {', '.join(unknown)}", file=sys.stderr)
            return 2
        selected = [w for w in selected if w.name in args.workspace]

    out = Path(args.out) if args.out else Path(tempfile.mkdtemp(prefix="run-evals-"))
    cases = passed = failed = skipped = 0
    problems: list[str] = []
    for ws in selected:
        for case in scripted_cases(ws):
            label, summary, problem, details = grade_case(ws, case, out)
            if summary is not None:
                cases += 1
                passed += summary["passed"]
                failed += summary["failed"]
                skipped += summary.get("skipped", 0)
                total = summary["passed"] + summary["failed"]
                print(
                    f"{'FAIL' if problem else 'ok  '} {label}: {summary['passed']}/{total}"
                )
            else:
                print(f"FAIL {label}: not graded")
            for d in details:
                print(f"       - {d}")
            if problem:
                problems.append(f"{label}: {problem}")

    print(
        f"\nTOTAL {passed}/{passed + failed} assertions passed across {cases} evals (skipped {skipped})"
    )
    for p in problems:
        print(f"PROBLEM {p}")
    print(f"results: {out}")
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
