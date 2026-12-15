"""Quality part of a suite-audit snapshot: check-skill tier 0 counts per installed skill.

Only a skill inside a git repo that has a `.check-skill.json` is checked: tier 0 encodes x442's
own rules, and a third-party skill does not follow them.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path


def find_check_skill(skill_dir: Path, home: Path) -> tuple[Path | None, list[str]]:
    candidates = [
        Path(skill_dir).parent / "check-skill" / "scripts" / "check-skill.py",
        Path(home)
        / ".claude"
        / "skills"
        / "x442-check-skill"
        / "scripts"
        / "check-skill.py",
    ]
    for c in candidates:
        if c.is_file():
            return c, [str(p) for p in candidates]
    return None, [str(p) for p in candidates]


def _git_env() -> dict:
    return {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


def _toplevel(path: str) -> Path | None:
    try:
        out = subprocess.run(
            ["git", "-C", path, "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            env=_git_env(),
        )
    except OSError:
        return None
    return Path(out.stdout.strip()).resolve() if out.returncode == 0 else None


def quality_part(rows: list[dict], skill_dir: Path, home: Path) -> dict:
    check, tried = find_check_skill(skill_dir, home)
    if check is None:
        return {"status": "not available", "tried": tried, "skills": {}}
    skills = {r["skill"]: {"state": "not checked", "count": None} for r in rows}
    by_repo: dict = {}
    for r in rows:
        top = _toplevel(r["real_path"])
        if top is not None and (top / ".check-skill.json").is_file():
            by_repo.setdefault(top, []).append(r)
    for repo, repo_rows in by_repo.items():
        proc = subprocess.run(
            [sys.executable, "-I", str(check), "--root", str(repo), "--all", "--json"],
            capture_output=True,
            text=True,
            env=_git_env(),
        )
        try:
            files = json.loads(proc.stdout).get("files") or {}
        except ValueError:
            continue
        for r in repo_rows:
            rel = (
                Path(os.path.realpath(r["real_path"])).relative_to(repo).as_posix()
                + "/"
            )
            count = sum(
                rule.get("count", 0)
                for path, rules in files.items()
                if path.startswith(rel)
                for rule in rules.values()
            )
            skills[r["skill"]] = {"state": "checked", "count": count}
    return {"status": "ok", "tried": tried, "skills": skills}
