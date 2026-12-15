#!/usr/bin/env python3
"""Tests for audit-skills.py, run as a subprocess under a fake $HOME with the stub scanner.

Run: python3 -I test_cli.py
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
CLI = HERE / "audit-skills.py"
VERIFY = HERE / "verify-audit-skills.sh"


def canned(n: int) -> str:
    issue = {
        "id": "E1",
        "location": {"file": "SKILL.md", "start_line": 1},
        "match_fingerprint": "fp",
    }
    return json.dumps(
        {
            "risk_assessment": {"score": 50, "recommendation": "CAUTION"},
            "issues": [issue] * n,
        }
    )


class Cli(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.home = self.tmp / "home"
        self.project = self.home / "work" / "repo"
        self.project.mkdir(parents=True)
        self.audit = self.tmp / "audit"
        for name in ("acme-a", "acme-b"):
            folder = self.home / ".claude" / "skills" / name
            folder.mkdir(parents=True)
            (folder / "SKILL.md").write_text(
                f"---\nname: {name}\ndescription: Use when {name}.\n---\nbody\n"
            )
        self.log = self.tmp / "stub.log"
        self.env = dict(
            os.environ,
            HOME=str(self.home),
            PATH=str(HERE / "testdata") + os.pathsep + "/usr/bin:/bin",
            STUB_LOG=str(self.log),
        )

    def test_cli_writes_no_bytecode_into_its_folder(self):
        scripts = self.tmp / "copy" / "scripts"
        shutil.copytree(HERE, scripts, ignore=shutil.ignore_patterns("__pycache__"))
        subprocess.run(
            [sys.executable, "-I", str(scripts / "audit-skills.py"), "check"],
            capture_output=True,
            env=dict(self.env, PYTHONDONTWRITEBYTECODE=""),
            cwd=self.tmp,
        )
        self.assertEqual(list(scripts.rglob("*.pyc")), [])

    def cli(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-I", str(CLI), *args, "--audit-dir", str(self.audit)],
            capture_output=True,
            text=True,
            env=self.env,
            cwd=self.project,
        )

    def snapshot(self, *extra: str) -> Path:
        proc = self.cli("snapshot", "--project", str(self.project), *extra)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        folder = Path(proc.stdout.strip().splitlines()[0].split(": ", 1)[1])
        self.assertTrue((folder / "snapshot.json").is_file())
        return folder

    def snap(self, folder: Path) -> dict:
        return json.loads((folder / "snapshot.json").read_text())

    def test_skip_security_snapshot_is_not_the_reuse_base(self):
        self.snapshot()
        self.snapshot("--skip-security")
        scanned = len(self.log.read_text().splitlines())
        third = self.snap(self.snapshot())
        self.assertEqual(len(self.log.read_text().splitlines()), scanned)
        states = {s["state"] for s in third["security"]["skills"].values()}
        self.assertEqual(states, {"reused"})

    def test_snapshot_then_check(self):
        folder = self.snapshot()
        snap = self.snap(folder)
        self.assertEqual(snap["origin"], "snapshot")
        self.assertEqual(snap["security"]["skills"]["acme-a"]["state"], "scanned")
        proc = self.cli("check")
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertIn("Summary:", proc.stdout.splitlines()[-1])

    def test_verifier_wraps_check(self):
        self.snapshot()
        proc = subprocess.run(
            ["bash", str(VERIFY), "--audit-dir", str(self.audit)],
            capture_output=True,
            text=True,
            env=self.env,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_verifier_positional_dir(self):
        self.snapshot()
        proc = subprocess.run(
            ["bash", str(VERIFY), str(self.audit)],
            capture_output=True,
            text=True,
            env=self.env,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn(str(self.audit), proc.stdout)

    def test_check_without_snapshot_skips(self):
        proc = self.cli("check")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("[skip] snapshot.none", proc.stdout)

    def test_snapshot_skip_security(self):
        folder = self.snapshot("--skip-security")
        self.assertEqual(self.snap(folder)["security"]["status"], "skipped")
        self.assertFalse(self.log.exists())

    def test_snapshot_prints_osv_notice(self):
        proc = self.cli("snapshot", "--project", str(self.project))
        self.assertIn("OSV.dev", proc.stdout + proc.stderr)

    def test_second_snapshot_reuses(self):
        self.snapshot()
        folder = self.snapshot()
        states = {s["state"] for s in self.snap(folder)["security"]["skills"].values()}
        self.assertEqual(states, {"reused"})

    def test_diff_writes_reports(self):
        first = self.snapshot()
        (self.home / ".claude" / "skills" / "acme-a" / ".stub-report.json").write_text(
            canned(1)
        )
        second = self.snapshot()
        proc = self.cli("diff")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue((second / "diff.md").is_file())
        d = json.loads((second / "diff.json").read_text())
        self.assertEqual(
            d["security"]["new"],
            [{"skill": "acme-a", "identity": "E1|SKILL.md|fp", "count": 1}],
        )
        self.assertIn("New security findings: 1", proc.stdout)
        self.assertFalse((first / "diff.md").exists())

    def test_diff_needs_two(self):
        self.snapshot()
        self.assertEqual(self.cli("diff").returncode, 2)

    def test_check_fails_on_mcp_extra_key(self):
        folder = self.snapshot()
        snap = self.snap(folder)
        snap["inventory"]["mcp"] = [
            {"name": "x", "scope": "user", "transport": "stdio", "env": {"K": "v"}}
        ]
        (folder / "snapshot.json").write_text(json.dumps(snap))
        proc = self.cli("check")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("[FAIL]", proc.stdout)

    def test_accept_then_diff(self):
        self.snapshot()
        (self.home / ".claude" / "skills" / "acme-a" / ".stub-report.json").write_text(
            canned(2)
        )
        self.snapshot()
        proc = self.cli(
            "accept",
            "E1|SKILL.md|fp",
            "--skill",
            "acme-a",
            "--reason",
            "an example in the docs",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        d = json.loads(
            self.cli("diff").stdout
            and (sorted(self.audit.glob("*/diff.json"))[-1]).read_text()
        )
        self.assertEqual(d["security"]["new"], [])
        self.assertEqual(d["security"]["accepted"], 2)

    def test_default_diff_skips_a_skip_security_snapshot(self):
        first = self.snap(self.snapshot())
        self.snapshot("--skip-security")
        (self.home / ".claude" / "skills" / "acme-a" / ".stub-report.json").write_text(
            canned(1)
        )
        self.snapshot()
        self.assertEqual(self.cli("diff").returncode, 0)
        d = json.loads(sorted(self.audit.glob("*/diff.json"))[-1].read_text())
        self.assertEqual(d["old"], first["created"])
        self.assertEqual(len(d["security"]["new"]), 1)

    def test_accept_reads_the_newest_scanned_snapshot(self):
        (self.home / ".claude" / "skills" / "acme-a" / ".stub-report.json").write_text(
            canned(1)
        )
        self.snapshot()
        self.snapshot("--skip-security")
        proc = self.cli(
            "accept", "E1|SKILL.md|fp", "--skill", "acme-a", "--reason", "a doc example"
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_accept_unknown_identity(self):
        self.snapshot()
        proc = self.cli("accept", "E9|x|y", "--skill", "acme-a", "--reason", "r")
        self.assertEqual(proc.returncode, 2)

    def test_import_then_diff(self):
        step1 = self.tmp / "2026-12-08"
        (step1 / "skillspector" / "user").mkdir(parents=True)
        rows = [
            {
                "source": "user",
                "skill": "acme-a",
                "listed": "full",
                "listing_chars": 20,
                "file": "/x/acme-a/SKILL.md",
            }
        ]
        (step1 / "inventory.json").write_text(
            json.dumps({"project": str(self.project), "skills": rows})
        )
        (step1 / "skillspector" / "user" / "acme-a.json").write_text(canned(0))
        proc = self.cli("import", str(step1))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        new = self.snapshot()
        proc = self.cli("diff", str(step1), str(new))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("import", proc.stdout)
        self.assertIn("acme-b", (new / "diff.md").read_text())

    def test_usage_error(self):
        self.assertEqual(self.cli("frobnicate").returncode, 2)


if __name__ == "__main__":
    unittest.main()
