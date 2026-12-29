#!/usr/bin/env python3
"""Tests of run-evals.py on a throwaway repo with a one-file grader. No LLM, no network.

Run: python3 -I test_run_evals.py
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parent / "run-evals.py"

# Passes when the fixture holds `done.txt`; dies without a result when it holds `crash.txt`.
GRADER = """
import json, sys
from pathlib import Path
target, out = Path(sys.argv[1]), Path(sys.argv[sys.argv.index("--out") + 1])
if (target / "crash.txt").exists():
    sys.exit("grader crashed")
ok = (target / "done.txt").exists()
out.write_text(json.dumps({
    "expectations": [{"text": "done.txt exists", "passed": ok, "evidence": ""}],
    "summary": {"passed": int(ok), "failed": int(not ok), "skipped": 0},
}))
sys.exit(0 if ok else 1)
"""


class RunEvals(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="run evals ")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve() / "repo"
        self.ws = self.root / "harness" / "demo-workspace"

    def repo(self, cases):
        """cases: id -> (kind, file that the fixture holds)."""
        (self.ws / "evals").mkdir(parents=True)
        (self.ws / "grade.py").write_text(GRADER)
        for cid, (_, name) in cases.items():
            fixture = self.ws / "fixtures" / cid
            fixture.mkdir(parents=True)
            (fixture / name).write_text("x\n")
        evals = [
            {"id": cid, "kind": kind, "fixture": f"fixtures/{cid}"}
            for cid, (kind, _) in cases.items()
        ]
        (self.ws / "evals/evals.json").write_text(json.dumps({"evals": evals}))
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        subprocess.run(["git", "-C", str(self.root), "add", "-A"], check=True)

    def run_evals(self, *args, cwd=None):
        return subprocess.run(
            [sys.executable, "-I", str(SCRIPT), *args],
            capture_output=True,
            text=True,
            cwd=cwd or self._tmp.name,
        )

    def test_pre_state_case_that_fails_untouched_is_ok(self):
        self.repo({"wired": ("post-state", "done.txt"), "bare": ("pre-state", "a.txt")})
        r = self.run_evals("--root", str(self.root))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("TOTAL 1/1 assertions passed across 1 evals", r.stdout)
        self.assertIn("ABLE TO FAIL 1/1", r.stdout)

    def test_a_grader_inherits_no_handoff_setting(self):
        # with HANDOFF_BOARD_PATH set, a grader that drives the handoff CLI writes to a real board
        self.repo({"wired": ("post-state", "done.txt")})
        (self.ws / "grade.py").write_text(
            "import os, sys\n"
            "if any(k.startswith('HANDOFF_') for k in os.environ):\n"
            "    sys.exit('a handoff setting leaked')\n" + GRADER
        )
        with mock.patch.dict(os.environ, HANDOFF_BOARD_PATH="/nowhere"):
            r = self.run_evals("--root", str(self.root))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_a_grader_writes_no_hook_into_the_folder_of_its_caller(self):
        # An AFK run sets core.hooksPath through these variables. A grader that runs an
        # installer in a scratch repo would then write into the guard of that run.
        self.repo({"wired": ("post-state", "done.txt")})
        (self.ws / "grade.py").write_text(
            "import subprocess\n"
            "found = subprocess.run(['git', 'config', 'core.hooksPath'], text=True,\n"
            "    capture_output=True).stdout.strip()\n"
            "if found:\n"
            "    open(found + '/post-commit', 'a').write('x')\n" + GRADER
        )
        for name in ("GIT_CONFIG_PARAMETERS", "GIT_CONFIG_COUNT"):
            with self.subTest(name):
                hooks = Path(self._tmp.name) / name
                hooks.mkdir()
                pair = {
                    "GIT_CONFIG_PARAMETERS": f"'core.hooksPath'='{hooks}'",
                    "GIT_CONFIG_COUNT": "1",
                }
                env = {
                    name: pair[name],
                    "GIT_CONFIG_KEY_0": "core.hooksPath",
                    "GIT_CONFIG_VALUE_0": str(hooks),
                }
                with mock.patch.dict(os.environ, env):
                    r = self.run_evals("--root", str(self.root))
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertEqual(list(hooks.iterdir()), [])

    def test_pre_state_case_that_passes_untouched_is_a_problem(self):
        self.repo({"wrong": ("pre-state", "done.txt")})
        r = self.run_evals("--root", str(self.root))
        self.assertEqual(r.returncode, 1)
        self.assertIn("ABLE TO FAIL 0/1", r.stdout)
        self.assertIn("PROBLEM demo-workspace/wrong: passes untouched", r.stdout)

    def test_grader_crash_on_a_pre_state_case_is_not_a_failure_of_the_case(self):
        self.repo({"boom": ("pre-state", "crash.txt")})
        r = self.run_evals("--root", str(self.root))
        self.assertEqual(r.returncode, 1)
        self.assertIn("PROBLEM demo-workspace/boom: no grading.json", r.stdout)

    def test_root_defaults_to_the_git_top_level(self):
        self.repo({"wired": ("post-state", "done.txt")})
        r = self.run_evals(cwd=self.ws)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("TOTAL 1/1", r.stdout)

    def test_a_root_without_workspaces_is_an_error(self):
        self.root.mkdir()
        r = self.run_evals("--root", str(self.root))
        self.assertEqual(r.returncode, 2)
        self.assertIn("no workspace", r.stderr)


if __name__ == "__main__":
    unittest.main()
