#!/usr/bin/env python3
"""Grader for the x442-setup-vault skill.

claude-obsidian creates the notes, so the fixture starts after that step. The grader then runs the
real installers of the chained skills on a scratch copy, and grades with verify-vault.sh.
Read-only on the fixture, LLM-free, and with no network.

Usage:
    python3 grade.py <vault> [eval_id] [--out grading.json]

`eval_id` is one of the ids in evals/evals.json (bare | finished | own-words | code-repo). With no eval_id, only
verify-vault.sh runs. Exits 0 iff nothing failed.
"""

import hashlib
import os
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

SKILLS = gc.repo_root(HERE) / "skills/engineering"
SKILL = SKILLS / "setup-vault"
VERIFY = SKILL / "scripts/verify-vault.sh"
TOOLING = SKILLS / "setup-project-tooling/scripts/vault-tooling.py"


class Sandbox:
    """A vault in its own repo, and a HOME that holds only the secret scanner."""

    def __init__(self, vault: Path, home: Path):
        self.vault = vault
        self.env = {**os.environ, "HOME": str(home)}
        for name, where in (("secret-scan", "bin"), ("secret_redact.py", "scripts")):
            folder = home / ".claude" / where
            folder.mkdir(parents=True)
            shutil.copy2(
                SKILLS / "setup-secret-guard/scripts/payload" / name, folder / name
            )

    def run(self, *args: object) -> subprocess.CompletedProcess:
        return subprocess.run(
            [str(a) for a in args],
            cwd=self.vault,
            env=self.env,
            capture_output=True,
            text=True,
        )

    def tree(self, folder: str = ".") -> str:
        h = hashlib.sha256()
        for f in sorted((self.vault / folder).rglob("*")):
            if f.is_file() and ".git" not in f.relative_to(self.vault).parts:
                h.update(str(f.relative_to(self.vault)).encode() + f.read_bytes())
        return h.hexdigest()

    def verify(self) -> subprocess.CompletedProcess:
        return self.run("bash", VERIFY, self.vault)

    def setup(self) -> list[str]:
        """The steps of SKILL.md after the vault exists. Returns what each failed step said."""
        agents = self.vault / "AGENTS.md"
        if not agents.exists():
            template = SKILL / "references/agents-vault-section.md"
            text = template.read_text(encoding="utf-8")
            agents.write_text(text.split("---8<---\n")[1], encoding="utf-8")
            (self.vault / "CLAUDE.md").write_text("# CLAUDE.md\n\n@AGENTS.md\n")
            copilot = self.vault / ".github/copilot-instructions.md"
            copilot.parent.mkdir()
            copilot.write_text("# Copilot\n\nRead [AGENTS.md](../AGENTS.md).\n")
        steps = [
            ("bash", SKILLS / "initial-project/scripts/install-governance.sh", "."),
            (sys.executable, "-I", TOOLING, ".", "--apply"),
            ("bash", SKILLS / "setup-secret-guard/scripts/setup-secret-guard.sh", "."),
        ]
        runs = [self.run(*step) for step in steps]
        return [r.stdout + r.stderr for r in runs if r.returncode != 0]


def grade_bare(box: Sandbox) -> list:
    r = box.verify()
    failed = [x for x in r.stdout.splitlines() if "[FAIL]" in x]
    return [gc.expectation("a bare vault fails", r.returncode == 1, r.stdout)] + [
        gc.expectation(f"it names {what}", any(what in x for x in failed), r.stdout)
        for what in ("AGENTS.md", ".husky/commit-msg", "secret rules")
    ]


def grade_finished(box: Sandbox) -> list:
    notes = box.tree("wiki")
    wrong = box.setup()
    r, once = box.verify(), box.tree()
    wrong += box.setup()
    return [
        gc.expectation("each step works, twice", not wrong, "\n".join(wrong) or "ok"),
        gc.expectation(
            "verify-vault.sh passes",
            r.returncode == 0 and ", 0 failed" in r.stdout,
            r.stdout + r.stderr,
        ),
        gc.expectation(
            "the only warning is the check that is not active yet",
            [x for x in r.stdout.splitlines() if "[warn]" in x and "active" not in x]
            == [],
            r.stdout,
        ),
        gc.expectation("a second run changes nothing", box.tree() == once, "hashed"),
        gc.expectation("the notes stay", box.tree("wiki") == notes, "hashed"),
    ]


def grade_own_words(box: Sandbox) -> list:
    agents = box.vault / "AGENTS.md"
    said = []
    for text in ("Sources are in `.raw/`, and pages are in `wiki/`.", "Be brief."):
        agents.write_text(f"# AGENTS.md\n\n## The wiki\n\n{text}\n", encoding="utf-8")
        said.append(box.verify().stdout)
    return [
        gc.expectation(
            "a description in its own words counts",
            "[PASS] AGENTS.md describes the vault" in said[0],
            said[0],
        ),
        gc.expectation(
            "a file that does not describe the vault fails",
            "[FAIL] AGENTS.md does not describe the vault" in said[1],
            said[1],
        ),
    ]


def grade_code_repo(box: Sandbox) -> list:
    before = box.tree()
    r = box.verify()
    said = r.stdout + r.stderr
    apply = box.run(sys.executable, "-I", TOOLING, ".", "--apply")
    return [
        gc.expectation(
            "it is not a vault", r.returncode == 1 and "not a vault" in said, said
        ),
        gc.expectation(
            "nothing is written",
            apply.returncode == 3 and box.tree() == before,
            apply.stdout + apply.stderr,
        ),
    ]


CASES = {
    "bare": grade_bare,
    "finished": grade_finished,
    "own-words": grade_own_words,
    "code-repo": grade_code_repo,
}


def grade(target: Path, eval_id: str | None) -> list:
    gc.pre_state_hint(HERE, eval_id)
    if eval_id is None:
        return [gc.run_verify_script(VERIFY, target)]
    case = CASES.get(eval_id)
    if case is None:
        # An id with no grader is a harness defect. Never fall back to a grader that passes.
        return [gc.expectation(f"case {eval_id!r} has a grader", False, "add it")]
    with tempfile.TemporaryDirectory() as tmp:
        vault = Path(tmp).resolve() / "vault"
        shutil.copytree(target, vault, ignore=shutil.ignore_patterns(".git"))
        subprocess.run(["git", "init", "-q", str(vault)], check=True)
        return case(Sandbox(vault, Path(tmp).resolve() / "home"))


if __name__ == "__main__":
    code = gc.run_grader(grade, sys.argv[1:])
    if code == 2:
        print(__doc__)
    sys.exit(code)
