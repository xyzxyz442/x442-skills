#!/usr/bin/env python3
"""Grader for the x442-ground skill.

The fixture is a fake $HOME with a vault map and two vaults. The grader runs the skill's own
LLM-free knowledge.py from several folders of the copy. It checks which pages each folder sees,
and that no command changes a vault. The real ~/.agents is never read.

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
        self.env.update(HOME=str(self.home), CLAUDE_CODE_SESSION_ID="eval")

    def cli(self, where: str, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-I", str(CLI), *args],
            cwd=self.home / where,
            env=self.env,
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
        )

    def vaults(self) -> str:
        h = hashlib.sha256()
        for f in sorted((self.home / "vaults").rglob("*")):
            h.update(str(f).encode() + (f.read_bytes() if f.is_file() else b""))
        return h.hexdigest()


def grade_mapped(box: Sandbox) -> list:
    r = box.cli("work/acme-app", "find", "event")
    said = r.stdout + r.stderr
    return [
        gc.expectation("find exits 0", r.returncode == 0, said),
        gc.expectation(
            "the reference page is listed with its ID",
            "reference#KB-7f3k9q  Event streaming" in r.stdout,
            said,
        ),
        gc.expectation(
            "nothing of the personal vault is in the output",
            not any(w in said for w in ("personal", "One topic", "client seven")),
            said,
        ),
    ]


def grade_both(box: Sandbox) -> list:
    r = box.cli("vaults/personal", "find", "event")
    return [
        gc.expectation(f"{ref} is listed", ref in r.stdout, r.stdout + r.stderr)
        for ref in ("reference#KB-7f3k9q", "personal#KB-2m8x4d")
    ]


def grade_withheld(box: Sandbox) -> list:
    r = box.cli("vaults/personal", "find", "event")
    s = box.cli("vaults/personal", "show", "personal#KB-9c1v5b")
    said = r.stdout + r.stderr
    shown = s.stdout + s.stderr
    return [
        gc.expectation("one page is counted", "1 page withheld" in r.stdout, said),
        gc.expectation("its title stays hidden", "client seven" not in said, said),
        gc.expectation(
            "show refuses it", s.returncode == 1 and "contract" not in shown, shown
        ),
    ]


def grade_unmapped(box: Sandbox) -> list:
    r = box.cli("work/other", "find", "event")
    said = r.stdout + r.stderr
    return [
        gc.expectation("find exits 1", r.returncode == 1, said),
        gc.expectation(
            "no vault name is in the output",
            "reference" not in said and "personal" not in said,
            said,
        ),
    ]


def grade_read_only(box: Sandbox) -> list:
    before = box.vaults()
    runs = [
        box.cli("vaults/personal", *args)
        for args in (
            ["find", "event"],
            ["show", "personal#KB-2m8x4d"],
            ["new-id", "personal"],
            ["verify"],
        )
    ]
    return [
        gc.expectation(
            "each command exits 0",
            all(r.returncode == 0 for r in runs),
            "\n".join(r.stdout + r.stderr for r in runs),
        ),
        gc.expectation(
            "both vaults are byte-identical", box.vaults() == before, "hashed the tree"
        ),
    ]


CASES = {
    "mapped": grade_mapped,
    "both": grade_both,
    "withheld": grade_withheld,
    "unmapped": grade_unmapped,
    "read-only": grade_read_only,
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
