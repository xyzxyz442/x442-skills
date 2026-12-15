#!/usr/bin/env python3
"""Tests for quality.py. Runs the real check-skill.py that sits beside this skill.

Run: python3 -I test_quality.py
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import quality  # noqa: E402

SKILL_DIR = HERE.parent
LONG = " ".join(["word"] * 40) + "."


def git(repo: Path, *args: str) -> None:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, env=env
    )


class Quality(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.repo = self.tmp / "repo"
        # check-skill wants the frontmatter name to be the prefix plus the folder name.
        folder = self.repo / "skills" / "a"
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_text(
            "---\nname: acme-a\ndescription: Use when acme.\n---\n\n" + LONG + "\n"
        )
        (self.repo / ".check-skill.json").write_text(
            json.dumps(
                {
                    "prefix": "acme-",
                    "include": ["skills/**/*.md"],
                    "exclude": [],
                    "baseline": {},
                }
            )
        )
        git(self.repo, "init", "-q")
        git(self.repo, "add", "-A")
        self.row = {"skill": "acme-a", "real_path": str(folder)}
        self.home = self.tmp / "home"

    def test_counts_per_skill(self):
        got = quality.quality_part([self.row], SKILL_DIR, self.home)
        self.assertEqual(got["status"], "ok")
        self.assertEqual(got["skills"]["acme-a"], {"state": "checked", "count": 1})

    def test_outside_repo_not_checked(self):
        loose = self.tmp / "loose" / "acme-b"
        loose.mkdir(parents=True)
        row = {"skill": "acme-b", "real_path": str(loose)}
        got = quality.quality_part([row], SKILL_DIR, self.home)
        self.assertEqual(
            got["skills"]["acme-b"], {"state": "not checked", "count": None}
        )

    def test_not_available(self):
        lonely = self.tmp / "skills" / "audit-skills"
        lonely.mkdir(parents=True)
        got = quality.quality_part([self.row], lonely, self.home)
        self.assertEqual(got["status"], "not available")
        self.assertEqual(len(got["tried"]), 2)
        self.assertIn("x442-check-skill", got["tried"][1])

    def test_installed_copy_found(self):
        lonely = self.tmp / "skills" / "audit-skills"
        lonely.mkdir(parents=True)
        installed = self.home / ".claude" / "skills" / "x442-check-skill"
        installed.parent.mkdir(parents=True)
        os.symlink(SKILL_DIR.parent / "check-skill", installed)
        path, _tried = quality.find_check_skill(lonely, self.home)
        self.assertEqual(path, installed / "scripts" / "check-skill.py")


if __name__ == "__main__":
    unittest.main()
