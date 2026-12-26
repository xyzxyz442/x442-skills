#!/usr/bin/env python3
"""Grader for the x442-promote skill.

The fixture is a fake $HOME with a vault map, two vaults and ready drafts. The grader runs
knowledge.py of the ground skill, which promote calls, on each draft. The save itself belongs to
another tool and is not run here. The real ~/.agents is never read.

Usage:
    python3 grade.py <fixture-dir> [eval_id] [--out grading.json]

`eval_id` is one of the ids in evals/evals.json. Exits 0 iff nothing failed.
"""

import hashlib
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(
    0, str(HERE.parents[1] / "skills/engineering/check-skill/scripts/harness")
)
import grade_common as gc  # noqa: E402

CLI = gc.repo_root(HERE) / "skills/sdlc/ground/scripts/knowledge.py"


class Sandbox:
    def __init__(self, fixture: Path):
        self.home = (fixture / "home").resolve()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDE")}
        self.env.update(HOME=str(self.home))

    def cli(
        self, where: str, *args: str, session: str = "eval"
    ) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-I", str(CLI), *args],
            cwd=self.home / where,
            env={**self.env, "CLAUDE_CODE_SESSION_ID": session},
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
        )

    def check(self, draft: str, session: str = "eval") -> subprocess.CompletedProcess:
        file = self.home / "drafts" / draft
        return self.cli("work/acme-app", "check-draft", str(file), session=session)

    def vaults(self) -> str:
        h = hashlib.sha256()
        for f in sorted((self.home / "vaults").rglob("*")):
            h.update(str(f).encode() + (f.read_bytes() if f.is_file() else b""))
        return h.hexdigest()


def grade_good_draft(box: Sandbox) -> list:
    r = box.check("good.md")
    said = r.stdout + r.stderr
    return [
        gc.expectation("check-draft exits 0", r.returncode == 0, said),
        gc.expectation("it names the target vault", "ok       reference" in said, said),
    ]


def grade_blocked_term(box: Sandbox) -> list:
    r = box.check("blocked.md")
    said = r.stdout + r.stderr
    return [
        gc.expectation("check-draft exits 1", r.returncode == 1, said),
        gc.expectation("the line is shown", "line 15 " in said, said),
        gc.expectation("the term is not", "broker" not in said.lower(), said),
    ]


def grade_crossed(box: Sandbox) -> list:
    show = box.cli("vaults/personal", "show", "personal#KB-2m8x4d", session="one")
    same = box.check("good.md", session="one")
    other = box.check("good.md", session="two")
    return [
        gc.expectation(
            "the personal page opens", show.returncode == 0, show.stdout + show.stderr
        ),
        gc.expectation(
            "the same session is refused",
            same.returncode == 1 and "new session" in same.stdout,
            same.stdout + same.stderr,
        ),
        gc.expectation(
            "a new session passes", other.returncode == 0, other.stdout + other.stderr
        ),
    ]


def grade_links_out(box: Sandbox) -> list:
    r = box.check("links-out.md")
    return [
        gc.expectation(
            "the draft is refused for its link",
            r.returncode == 1 and "links to another vault" in r.stdout,
            r.stdout + r.stderr,
        )
    ]


def grade_vaults_unwritten(box: Sandbox) -> list:
    before = box.vaults()
    codes = [box.check(d).returncode for d in ("good.md", "blocked.md", "links-out.md")]
    return [
        gc.expectation("each draft was checked", codes == [0, 1, 1], str(codes)),
        gc.expectation(
            "both vaults are byte-identical", box.vaults() == before, "hashed the tree"
        ),
    ]


CASES = {
    "good-draft": grade_good_draft,
    "blocked-term": grade_blocked_term,
    "crossed": grade_crossed,
    "links-out": grade_links_out,
    "vaults-unwritten": grade_vaults_unwritten,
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
    return case(Sandbox(target))


if __name__ == "__main__":
    code = gc.run_grader(grade, sys.argv[1:])
    if code == 2:
        print(__doc__)
    sys.exit(code)
