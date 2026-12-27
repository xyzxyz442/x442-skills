#!/usr/bin/env python3
"""Tests for chain.py, on real git in a scratch repository.

Run: python3 -I test_chain.py
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import chain  # noqa: E402

RUN = "wip/afk-20261227-000000"


def setUpModule():
    # `verify` runs these tests in a session of its own, with the guard on and git variables set
    for key in [k for k in os.environ if k.startswith(("GIT_", "AFK_GUARD"))]:
        del os.environ[key]
    os.environ.update(
        GIT_CONFIG_GLOBAL="/dev/null",
        GIT_CONFIG_SYSTEM="/dev/null",
        GIT_AUTHOR_NAME="Test",
        GIT_AUTHOR_EMAIL="test@example.com",
        GIT_COMMITTER_NAME="Test",
        GIT_COMMITTER_EMAIL="test@example.com",
    )


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(os.path.realpath(tmp.name))
        self.repo = self.root / "repo"
        self.git("init", "-q", "-b", "main", str(self.repo), cwd=self.root)
        self.start = self.commit(self.repo, "base")
        self.chain = chain.Chain(self.repo, RUN, self.start)

    def git(self, *args, cwd=None) -> str:
        done = subprocess.run(
            ["git", *args],
            cwd=cwd or self.repo,
            capture_output=True,
            text=True,
            timeout=60,
        )
        if done.returncode != 0:
            raise AssertionError(f"git {args} failed: {done.stderr}")
        return done.stdout.strip()

    def commit(self, tree: Path, name: str) -> str:
        (tree / f"{name}.txt").write_text(name)
        self.git("add", "-A", cwd=tree)
        self.git("commit", "-q", "-m", f"add {name}", cwd=tree)
        return self.git("rev-parse", "HEAD", cwd=tree)

    def work(self, name: str, base: str) -> str:
        """A work branch with one commit on `base`. Return the commit."""
        tree = self.root / f"tree-{name}"
        self.git("worktree", "add", "-q", "-b", f"feature/{name}", str(tree), base)
        return self.commit(tree, name)

    def files(self, ref: str) -> list[str]:
        return self.git("ls-tree", "--name-only", ref).splitlines()

    def exists(self) -> bool:
        return RUN in self.git("for-each-ref", "--format=%(refname:short)").splitlines()


class Merges(Case):
    def test_the_first_merge_makes_the_branch_and_leaves_the_checkout_alone(self):
        self.assertFalse(self.exists())
        self.assertEqual(self.chain.tip, self.start)
        new = self.chain.merge(self.work("a", self.chain.tip), "a-handoff")
        self.assertEqual((self.git("rev-parse", RUN), self.chain.tip), (new, new))
        self.assertEqual(self.chain.merged, ["a-handoff"])
        self.assertEqual(self.git("symbolic-ref", "--short", "HEAD"), "main")
        self.assertEqual(self.git("rev-parse", "main"), self.start)
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_the_merge_has_two_parents_and_the_tree_of_the_work_branch(self):
        a = self.work("a", self.chain.tip)
        first = self.chain.merge(a, "a-handoff")
        b = self.work("b", self.chain.tip)
        self.assertIsNone(self.chain.why_not(b))
        second = self.chain.merge(b, "b-handoff")
        self.assertEqual(
            self.git("rev-parse", f"{second}^1", f"{second}^2"), f"{first}\n{b}"
        )
        self.assertEqual(self.files(RUN), ["a.txt", "b.txt", "base.txt"])
        self.assertEqual(
            self.git("rev-parse", f"{second}^{{tree}}"),
            self.git("rev-parse", f"{b}^{{tree}}"),
        )
        self.assertEqual(
            self.git("log", "-1", "--format=%s", RUN), "chore(other): merge b-handoff"
        )

    def test_a_work_branch_that_left_the_tip_is_refused(self):
        self.chain.merge(self.work("a", self.chain.tip), "a-handoff")
        stray = self.work("b", self.start)  # it does not hold the work of a
        self.assertIn("does not start from the run branch", self.chain.why_not(stray))
        with self.assertRaises(chain.ChainMoved):
            self.chain.merge(stray, "b-handoff")
        self.assertEqual(self.files(RUN), ["a.txt", "base.txt"])
        self.assertEqual(self.chain.merged, ["a-handoff"])

    def test_a_run_branch_that_the_owner_moved_is_never_overwritten(self):
        self.chain.merge(self.work("a", self.chain.tip), "a-handoff")
        b = self.work("b", self.chain.tip)
        owner = self.work("owner", self.chain.tip)
        self.git("branch", "-f", RUN, owner)
        self.assertIn("moved", self.chain.why_not(b))
        with self.assertRaises(chain.ChainMoved):
            self.chain.merge(b, "b-handoff")
        self.assertEqual(self.git("rev-parse", RUN), owner)

    def test_a_run_branch_that_is_checked_out_is_left_alone(self):
        self.chain.merge(self.work("a", self.chain.tip), "a-handoff")
        b, tip = self.work("b", self.chain.tip), self.chain.tip
        self.git("switch", "-q", RUN)
        self.assertEqual(self.chain.why_not(b), chain.IN_USE)
        with self.assertRaises(chain.ChainMoved):
            self.chain.merge(b, "b-handoff")
        self.assertEqual(self.git("rev-parse", RUN), tip)
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.git("switch", "-q", "main")
        self.assertIsNone(self.chain.why_not(b))

    def test_a_branch_of_that_name_before_the_first_merge_is_never_overwritten(self):
        a = self.work("a", self.chain.tip)
        self.git("branch", RUN, self.start)
        with self.assertRaises(chain.ChainMoved):
            self.chain.merge(a, "a-handoff")
        self.assertEqual(self.git("rev-parse", RUN), self.start)

    def test_a_move_in_the_last_moment_is_refused_by_git_itself(self):
        a = self.work("a", self.chain.tip)
        self.chain.why_not = lambda work: None  # the check saw nothing
        self.git("branch", RUN, self.start)
        with self.assertRaises(chain.ChainMoved):
            self.chain.merge(a, "a-handoff")
        self.assertEqual(self.git("rev-parse", RUN), self.start)
        self.assertEqual((self.chain.tip, self.chain.merged), (self.start, []))


class Names(Case):
    def test_a_free_name_is_accepted(self):
        self.assertIsNone(chain.refusal(self.repo, RUN, ("main", "release/*")))

    def test_a_protected_or_taken_name_is_refused(self):
        self.assertIn(
            "protected pattern wip/*", chain.refusal(self.repo, RUN, ("main", "wip/*"))
        )
        self.assertIn(
            "not a valid", chain.refusal(self.repo, "wip/afk..x", ("main",)) or ""
        )
        # git keeps a branch as a file, so `wip` and `wip/x` cannot both exist
        for taken, name in (("wip", RUN), (RUN, RUN), (f"{RUN}/x", RUN)):
            with self.subTest(taken):
                self.git("branch", taken, self.start)
                self.assertIn(f"branch {taken}", chain.refusal(self.repo, name, ()))
                self.git("branch", "-D", taken)


if __name__ == "__main__":
    unittest.main()
