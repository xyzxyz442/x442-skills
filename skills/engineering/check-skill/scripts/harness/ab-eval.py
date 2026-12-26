#!/usr/bin/env python3
"""Measure what a skill changes: run its pre-state cases with and without it, then grade both arms.

Prints a plan and starts nothing, unless --run is given. A run calls `claude plugin eval`
(https://code.claude.com/docs/en/plugin-evals), which gives each session a temporary home. That
command closes the workspace of a session when it ends. So a Stop hook in the staged plugin copies the
workspace out first, and the grade.py of the workspace grades the copy.

Usage:
    python3 -I ab-eval.py WORKSPACE [--root DIR] [--case ID ...] [--runs N] [--one-arm]
    python3 -I ab-eval.py WORKSPACE ... --run --max-cost USD

WORKSPACE is a directory name under harness/, such as review-handoff-workspace. Its evals.json holds
the preregistration in the key `ab`; the SKILL.md of check-skill describes each field. USD is the
list price of the tokens. On a subscription the sessions count against the plan limits.

Results go to harness/WORKSPACE/iterations/iteration-N/. Exits 0 when every session finished and was
graded, 1 when one did not, 2 on a refusal, 3 when `claude plugin eval` is not available.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import math
import os
import re
import shlex
import shutil
import statistics
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import aggregate  # noqa: E402
import grade_common as gc  # noqa: E402

ARMS = ("with_skill", "without_skill")
MAX_RUNS = 3
REQUIRED = ("model", "session_estimate_usd", "bars", "decisions", "stop")
BARS = ("with_skill_all", "shared_delta")
OUTCOMES = ("met", "with_low", "delta_low")
# A session that knows it is under test behaves differently.
TELLING = re.compile(r"\b(evals?|judges?|graders?|rubrics?)\b", re.I)
SKILL_LINK = re.compile(r"\]\((\.\./[^)#]*SKILL\.md)")
OPENED = "skill-opened"
# All that a graded copy takes from the .git of a session. Anything else there can name a program that
# the next git command runs: config, hooks, commondir, modules, worktrees.
GIT_DATA = ("HEAD", "index", "objects", "refs", "logs", "packed-refs")


class Refusal(Exception):
    """A reason to stop before a session starts. `code` is the exit code."""

    def __init__(self, text: str, code: int = 2):
        super().__init__(text)
        self.code = code


def plural(n: int, noun: str) -> str:
    return f"{n} {noun}{'' if n == 1 else 's'}"


def skill_dirs(root: Path, skill: Path) -> dict[str, Path]:
    """Frontmatter name -> folder, for the skill and each skill that its SKILL.md links to."""
    dirs = [root / skill]
    text = (root / skill / "SKILL.md").read_text(encoding="utf-8")
    for link in SKILL_LINK.findall(text):
        linked = (root / skill / link).resolve().parent
        if (linked / "SKILL.md").is_file() and linked not in dirs:
            dirs.append(linked)
    return {gc.frontmatter(d / "SKILL.md")["name"]: d for d in dirs}


def starting_tree(ws: Path, case: dict) -> Path:
    """The git repo that a session starts from: prepare(case) of the grader, or the fixture."""
    spec = importlib.util.spec_from_file_location("grade", ws / "grade.py")
    source = (ws / "grade.py").read_text(encoding="utf-8")
    if re.search(r"^def prepare\(", source, re.M):
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module.prepare(case["id"])[0]
    tree, _ = gc.isolated_git_target(ws / case["fixture"])
    return tree


def stage(
    root: Path, ws: Path, cases: list, ab: dict, skills: dict, dest: Path
) -> dict:
    """Write one plugin for each arm under dest. Returns case id -> its starting tree."""
    trees = {}
    for case in cases:
        tree = trees[case["id"]] = starting_tree(ws, case)
        for src, rel in ab.get("copy", {}).items():
            (tree / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(root / src, tree / rel)
            with open(tree / ".git/info/exclude", "a", encoding="utf-8") as f:
                f.write(f"/{rel}\n")
        for key, value in (("name", "dev"), ("email", "dev@example.invalid")):
            subprocess.run(
                ["git", "-C", str(tree), "config", f"user.{key}", value], check=True
            )
    skill_name = next(iter(skills))
    for arm in ARMS:
        plugin = dest / arm
        shutil.copytree(HERE / "stage", plugin)  # the Stop hook of both arms
        (plugin / ".claude-plugin").mkdir()
        (plugin / ".claude-plugin/plugin.json").write_text(
            json.dumps({"name": "team", "version": "1.0.0", "description": "Skills"})
        )
        if arm == "with_skill":
            for name, src in skills.items():
                shutil.copytree(
                    src,
                    plugin / "skills" / name,
                    ignore=shutil.ignore_patterns("__pycache__"),
                )
        for case in cases:
            cdir = plugin / "evals" / case["id"]
            (cdir / "graders").mkdir(parents=True)
            (cdir / "case.yaml").write_text(
                f'schema_version: "1.1"\nname: {case["id"]}\n'
                "context:\n  scaffold_script: scaffold.sh\n"
            )
            (cdir / "prompt.md").write_text(
                f"---\nmax_turns: {ab.get('max_turns', 60)}\n"
                f"timeout_seconds: {ab.get('timeout_seconds', 900)}\n"
                f"allowed_tools: [Read, Glob, Grep, Skill]\n---\n\n{case['prompt']}\n"
            )
            (cdir / f"graders/{OPENED}.md").write_text(
                f"---\ntype: tool_used\ntool: Skill\ninput_match: {skill_name}\n---\n"
            )
            log = dest / f"{arm}-{case['id']}.workspaces"
            (cdir / "scaffold.sh").write_text(
                "#!/usr/bin/env bash\nset -euo pipefail\n"
                f"cp -R {shlex.quote(str(trees[case['id']]))}/. .\n"
                f"pwd -P >> {shlex.quote(str(log))}\n"
            )
    return trees


def run_arm(plugin: Path, runs: int, model: str, budget: float, out: Path) -> dict:
    """One `claude plugin eval` call. Returns its result document."""
    cmd = ["claude", "plugin", "eval", str(plugin)]
    cmd += ["--trust-plugin", "--scaffold", "--no-publish"]
    cmd += ["--ablation", "none", "--threshold", "0", "--runs", str(runs)]
    cmd += ["--model", model, "--max-cost-usd", f"{budget:.2f}"]
    cmd += ["--allow-tools", "Bash", "Write", "Edit", "--disallow-tools", "Agent"]
    proc = subprocess.run([*cmd, "--json", str(out)], capture_output=True, text=True)
    try:
        return json.loads(out.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        tail = (proc.stderr or proc.stdout).strip()[-600:]
        return {
            "cases": [],
            "partial": True,
            "partialReason": f"no result (exit {proc.returncode}) {tail}",
        }


def last_copy(exports: Path, workspace: str) -> Path | None:
    """The newest copy that the Stop hook made of this workspace."""
    base = exports / workspace.strip("/").replace("/", "_")
    copies = sorted(base.iterdir(), key=lambda p: int(p.name)) if base.is_dir() else []
    return copies[-1] if copies and (copies[-1] / "tree").is_dir() else None


def keep_outputs(copy: Path, tree: Path, outputs: Path, case: str) -> Path:
    """Copy a session's result, with only GIT_DATA of its .git and with no nested .git at all."""
    theirs, ours = copy / "tree/.git", outputs / case / ".git"
    if theirs.is_symlink() or not theirs.is_dir():
        raise OSError("its .git is not a folder")
    shutil.copytree(
        copy / "tree",
        outputs / case,
        symlinks=True,
        ignore=lambda _, names: [n for n in names if n.lower() == ".git"],
    )
    (ours / "info").mkdir(parents=True)
    for name in GIT_DATA:
        entry = theirs / name
        if entry.is_dir() and not entry.is_symlink():
            shutil.copytree(entry, ours / name, symlinks=True)
        elif entry.is_file() and not entry.is_symlink():
            shutil.copy2(entry, ours / name)
    for name in ("config", "info/exclude"):
        if (tree / ".git" / name).is_file():
            shutil.copy2(tree / ".git" / name, ours / name)
    if (copy / "transcript.jsonl").is_file():
        shutil.copyfile(copy / "transcript.jsonl", outputs / "transcript.jsonl")
    return outputs / case


def grade_run(ws: Path, case: str, target: Path, run_dir: Path) -> dict | None:
    out = run_dir / "grading.json"
    cmd = [sys.executable, "-I", str(ws / "grade.py"), str(target), case]
    # A grader that drives the handoff CLI must never follow HANDOFF_BOARD_PATH to a real board.
    env = {k: v for k, v in os.environ.items() if not k.startswith("HANDOFF_")}
    subprocess.run([*cmd, "--out", str(out)], capture_output=True, text=True, env=env)
    return json.loads(out.read_text(encoding="utf-8")) if out.is_file() else None


def shared_rate(grading: dict, skill_only: list) -> float | None:
    checks = [
        e["passed"]
        for e in grading["expectations"]
        if e["text"] not in skill_only and not e.get("skipped")
    ]
    return sum(map(bool, checks)) / len(checks) if checks else None


def arm_means(rates: dict) -> dict:
    """Mean of each arm, and with minus without when both arms ran."""
    out = {a: round(statistics.mean(v), 4) if v else None for a, v in rates.items()}
    w, wo = (out[a] for a in ARMS)
    out["delta"] = None if w is None or wo is None else round(w - wo, 4)
    return out


def verdict(all_rates: dict, shared: dict, bars: dict) -> str | None:
    """The key of `ab.decisions` that applies, or None when an arm is absent."""
    if shared["delta"] is None:
        return None
    if all_rates["with_skill"] < bars["with_skill_all"]:
        return "with_low"
    return "met" if shared["delta"] >= bars["shared_delta"] else "delta_low"


def execute(root, ws, cases, arms, args, data, skills) -> int:
    ab = data["ab"]
    dest = Path(tempfile.mkdtemp(prefix="staged-")).resolve()
    trees = stage(root, ws, cases, ab, skills, dest)
    iterations = ws / "iterations"
    n = 1
    while (iterations / f"iteration-{n}").exists():
        n += 1
    iteration = iterations / f"iteration-{n}"
    iteration.mkdir(parents=True)

    left, cost, sessions, problems, partial = args.max_cost, 0.0, 0, [], None
    all_rates, shared = ({a: [] for a in ARMS} for _ in range(2))
    opened = {a: 0 for a in arms}
    for arm in arms:
        if round(left, 2) <= 0:
            partial = "the cost ceiling is spent"
            break
        print(f"--- {arm}: {plural(len(cases) * args.runs, 'session')}", flush=True)
        doc = run_arm(dest / arm, args.runs, ab["model"], left, dest / f"{arm}.json")
        spent = doc.get("costUsd") or 0.0
        cost, left, before = cost + spent, left - spent, sessions
        by_name = {c["name"]: c for c in doc.get("cases", [])}
        for case in cases:
            cid = case["id"]
            log = dest / f"{arm}-{cid}.workspaces"
            places = log.read_text().splitlines() if log.is_file() else []
            results = by_name.get(cid, {}).get("arms", {}).get("with", [])
            if len(results) < args.runs and not doc.get("partial"):
                problems.append(
                    f"{cid}/{arm}: {len(results)} of {args.runs} sessions ran"
                )
            for i, result in enumerate(results):
                label = f"{cid}/{arm}/run-{i + 1}"
                run_dir = iteration / f"eval-{cid}" / arm / f"run-{i + 1}"
                run_dir.mkdir(parents=True)
                sessions += 1
                timing = {
                    "cost_usd": result.get("costUsd"),
                    "duration_s": result.get("durationSeconds"),
                    "turns": result.get("turns"),
                    "error": result.get("error"),
                }
                (run_dir / "timing.json").write_text(
                    json.dumps(timing, indent=2) + "\n"
                )
                if result.get("error"):
                    problems.append(f"{label}: {result['error']}")
                opened[arm] += any(
                    g.get("name") == OPENED and g.get("passed")
                    for g in result.get("graders", [])
                )
                copy = (
                    last_copy(dest / "exports", places[i]) if i < len(places) else None
                )
                if copy is None:
                    problems.append(f"{label}: no copy of the workspace")
                    continue
                try:
                    target = keep_outputs(copy, trees[cid], run_dir / "outputs", cid)
                except OSError as exc:
                    problems.append(f"{label}: no usable copy of the workspace: {exc}")
                    continue
                grading = grade_run(ws, cid, target, run_dir)
                if grading is None:
                    problems.append(f"{label}: grade.py gave no result")
                    continue
                s = grading["summary"]
                print(f"    {label}: {s['passed']}/{s['passed'] + s['failed']}")
                all_rates[arm].append(s["pass_rate"])
                rate = shared_rate(grading, ab.get("skill_only", []))
                if rate is None:
                    problems.append(f"{label}: no shared check, see ab.skill_only")
                    continue
                shared[arm].append(rate)
        if doc.get("partial"):
            partial = doc.get("partialReason") or "unknown"
        if arm == "with_skill" and sessions > before and not opened[arm]:
            problems.append(f"{arm}: no session opened {next(iter(skills))}")
        if partial or problems:  # no verdict can follow, so do not pay for the next arm
            break

    all_means, shared_means = arm_means(all_rates), arm_means(shared)
    decided = (
        None if partial or problems else verdict(all_means, shared_means, ab["bars"])
    )
    head = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True
    ).stdout.strip()
    result = {
        "commit": head,
        "model": ab["model"],
        "skills": list(skills),
        "sessions": sessions,
        "cost_usd": round(cost, 4),
        "all": all_means,
        "shared": shared_means,
        "skill_opened": opened,
        "bars": ab["bars"],
        "verdict": decided,
        "partial": partial,
        "problems": problems,
    }
    (iteration / "ab.json").write_text(json.dumps(result, indent=2) + "\n")
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    aggregate.aggregate(
        iteration, executor_model=ab["model"], timestamp=now, workspace=ws
    )

    print(f"all checks:    {all_means}")
    print(f"shared checks: {shared_means}")
    print(f"skill opened:  {opened} of {sessions} sessions, {cost:.2f} USD list price")
    if partial:
        print(f"partial: {partial}")
    for p in problems:
        print(f"PROBLEM {p}")
    if decided:
        print(f"verdict: {decided} — {ab['decisions'][decided]}")
    print(f"results: {iteration}\nstaged:  {dest}")
    return 1 if partial or problems else 0


def check_ab(evals_file: Path, ab) -> None:
    """Raise a Refusal when a field that `ab` holds has a shape that fails after the sessions."""

    def need(ok: bool, text: str) -> None:
        if not ok:
            raise Refusal(f"{evals_file}: {text}")

    def number(value) -> bool:
        return type(value) in (int, float) and math.isfinite(value)

    need(isinstance(ab, dict), "ab must be an object")
    if "session_estimate_usd" in ab:
        need(
            number(ab["session_estimate_usd"]),
            "ab.session_estimate_usd is not a number",
        )
    need(isinstance(ab.get("skill_only", []), list), "ab.skill_only must be a list")
    for field, keys in (("bars", BARS), ("decisions", OUTCOMES)):
        if field in ab:
            need(isinstance(ab[field], dict), f"ab.{field} must be an object")
            for key in keys:
                value = ab[field].get(key)
                ok = number(value) if field == "bars" else isinstance(value, str)
                kind = "number" if field == "bars" else "text"
                need(ok, f"ab.{field}.{key} is missing or is not a {kind}")


def check_run(root: Path, evals_file: Path, args, data: dict, cases: list) -> None:
    """Raise a Refusal unless this run is bounded, preregistered, blind and possible."""
    if not (args.max_cost and 0.01 <= args.max_cost < math.inf):
        raise Refusal("--run needs --max-cost USD, a ceiling of at least 0.01")
    if "ab" not in data:
        raise Refusal(f"{evals_file} has no `ab` key: write the preregistration first")
    for field in REQUIRED:
        if not data["ab"].get(field):
            raise Refusal(f"{evals_file} has no ab.{field}")
    dirty = subprocess.run(
        ["git", "-C", str(root), "status", "--porcelain", "--", str(evals_file)],
        capture_output=True,
        text=True,
    )
    if dirty.returncode != 0 or dirty.stdout.strip():
        raise Refusal(f"{evals_file} is uncommitted: commit the bars before the run")
    for case in cases:
        told = TELLING.search(case["prompt"])
        if told:
            raise Refusal(f"the prompt of {case['id']} says '{told.group(0)}'")
    try:
        probe = subprocess.run(
            ["claude", "plugin", "eval", "--help"], capture_output=True
        )
    except OSError:
        probe = None
    if probe is None or probe.returncode != 0:
        raise Refusal("`claude plugin eval` is not available here", 3)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("workspace")
    ap.add_argument("--root", help="the repo (default: the git top level)")
    ap.add_argument("--case", action="append", default=[])
    ap.add_argument("--runs", type=int, default=1, help="runs per case and arm, 1 to 3")
    ap.add_argument("--one-arm", action="store_true", help="skip the no-skill arm")
    ap.add_argument("--run", action="store_true", help="start the LLM sessions")
    ap.add_argument("--max-cost", type=float, metavar="USD")
    args = ap.parse_args()

    try:
        if not 1 <= args.runs <= MAX_RUNS:
            raise Refusal(f"--runs is at most {MAX_RUNS} and at least 1")
        root = Path(args.root or ".").resolve()
        if not args.root:
            root = gc._git_toplevel(root) or root
        ws = root / "harness" / args.workspace
        evals_file = ws / "evals/evals.json"
        if not evals_file.is_file():
            raise Refusal(f"no {evals_file}")
        data = json.loads(evals_file.read_text(encoding="utf-8"))
        cases = [c for c in data["evals"] if c.get("kind") == "pre-state"]
        unknown = sorted(set(args.case) - {c["id"] for c in cases})
        if unknown:
            raise Refusal(f"unknown case: {', '.join(unknown)}")
        if args.case:
            cases = [c for c in cases if c["id"] in args.case]
        if not cases:
            raise Refusal(f"{args.workspace} has no pre-state case")
        arms = ARMS[:1] if args.one_arm else ARMS
        skills = skill_dirs(root, Path(data["skill_path"]))
        if "ab" in data:
            check_ab(evals_file, data["ab"])
        if args.run:
            check_run(root, evals_file, args, data, cases)

        ab = data.get("ab", {})
        total = len(cases) * len(arms) * args.runs
        print(f"skills:   {', '.join(skills)}")
        print(f"cases:    {', '.join(c['id'] for c in cases)}")
        print(
            f"sessions: {plural(total, 'session')} ({plural(len(cases), 'case')} x "
            f"{plural(len(arms), 'arm')} x {plural(args.runs, 'run')})"
        )
        each = ab.get("session_estimate_usd")
        print(
            f"estimate: about {total * each:.2f} USD list price"
            if each
            else "estimate: none, ab.session_estimate_usd is not set"
        )
        print(f"model:    {ab.get('model', 'not set')}")
        print(f"bars:     {json.dumps(ab.get('bars', 'not set'))}")
        if not args.run:
            print("No session started. Add --run --max-cost USD to start them.")
            return 0
        return execute(root, ws, cases, arms, args, data, skills)
    except Refusal as exc:
        print(f"ab-eval: {exc}", file=sys.stderr)
        return exc.code


if __name__ == "__main__":
    sys.exit(main())
