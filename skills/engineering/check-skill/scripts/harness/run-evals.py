#!/usr/bin/env python3
"""Grade every scripted eval of the harness on a scratch copy of its fixture.

Runs each post-state, precondition and behavioral case in harness/*-workspace/evals/evals.json.
A pre-state case is an input that fails by design until an agent runs the skill (the repair
targets, for example). It is graded untouched and must fail at least one expectation. One that
passes is a problem, because its label or its grader is wrong. Each fixture is copied (tracked files only, so a local
gitignored file cannot change a result) to a directory named after the fixture, because some
installers derive the repo name from the dirname. The workspace's grade.py then grades that copy.
Read-only on the repo, LLM-free, standard library only.

Usage:
    python3 -I run-evals.py [--root DIR] [--workspace NAME ...] [--out DIR]
    python3 -I run-evals.py [--root DIR] --list-workspaces

--root is the repo that holds harness/. It defaults to the git top level of the current folder.

--workspace takes a directory name such as setup-project-tooling-workspace and may repeat; with
none, every workspace runs. Results (each grading.json) stay in --out, by default a new temporary
directory. --list-workspaces prints a JSON array of the workspaces that hold at least one case.
Exits 0 iff every case graded, nothing failed and every pre-state case failed untouched.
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

PRE_STATE = "pre-state"
GRADED_KINDS = ("post-state", "precondition", "behavioral", PRE_STATE)
# What no grader may inherit. HANDOFF_BOARD_PATH points the handoff CLI at a real board. A git config
# in the environment beats the one of a scratch repo: `run-afk` sets core.hooksPath this way, and an
# installer under test then writes into the guard folder of that run.
NOT_INHERITED = (
    "HANDOFF_",
    "GIT_CONFIG_COUNT",
    "GIT_CONFIG_KEY_",
    "GIT_CONFIG_VALUE_",
    "GIT_CONFIG_PARAMETERS",
)


def scripted_cases(workspace: Path) -> list[dict]:
    evals_file = workspace / "evals" / "evals.json"
    if not (evals_file.is_file() and (workspace / "grade.py").is_file()):
        return []
    data = json.loads(evals_file.read_text())
    cases = data["evals"] if isinstance(data, dict) else data
    return [c for c in cases if c.get("kind") in GRADED_KINDS]


def git_top_level() -> Path | None:
    proc = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True
    )
    return Path(proc.stdout.strip()) if proc.returncode == 0 else None


def workspaces(root: Path) -> list[Path]:
    return [
        w for w in sorted((root / "harness").glob("*-workspace")) if scripted_cases(w)
    ]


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
        env={k: v for k, v in os.environ.items() if not k.startswith(NOT_INHERITED)},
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
    ap.add_argument("--root", help="the repo to grade (default: the git top level)")
    ap.add_argument("--workspace", action="append", default=[])
    ap.add_argument("--out", help="result directory (default: a temporary one)")
    ap.add_argument("--list-workspaces", action="store_true")
    args = ap.parse_args()

    root = Path(args.root).resolve() if args.root else git_top_level()
    selected = workspaces(root) if root else []
    if not selected:
        print(f"no workspace with cases under {root}/harness", file=sys.stderr)
        return 2
    if args.list_workspaces:
        print(json.dumps([w.name for w in selected]))
        return 0

    if args.workspace:
        unknown = sorted(set(args.workspace) - {w.name for w in selected})
        if unknown:
            print(f"unknown or empty workspace: {', '.join(unknown)}", file=sys.stderr)
            return 2
        selected = [w for w in selected if w.name in args.workspace]

    out = Path(args.out) if args.out else Path(tempfile.mkdtemp(prefix="run-evals-"))
    cases = passed = failed = skipped = pre_cases = pre_failed = 0
    problems: list[str] = []
    for ws in selected:
        for case in scripted_cases(ws):
            label, summary, problem, details = grade_case(ws, case, out)
            if case["kind"] == PRE_STATE:
                pre_cases += 1
                if summary is None:
                    print(f"FAIL {label}: not graded")
                    problems.append(f"{label}: {problem}")
                elif summary["failed"]:
                    pre_failed += 1
                    print(f"ok   {label}: fails untouched ({summary['failed']} failed)")
                else:
                    print(f"FAIL {label}: passes untouched")
                    problems.append(
                        f"{label}: passes untouched, so its pre-state label or its grader is wrong"
                    )
                continue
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
    print(f"ABLE TO FAIL {pre_failed}/{pre_cases} pre-state cases fail untouched")
    for p in problems:
        print(f"PROBLEM {p}")
    print(f"results: {out}")
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
