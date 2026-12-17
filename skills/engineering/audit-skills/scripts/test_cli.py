#!/usr/bin/env python3
"""Tests for audit-skills.py, run as a subprocess under a fake $HOME with the stub scanner.

Run: python3 -I test_cli.py
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
CLI = HERE / "audit-skills.py"
VERIFY = HERE / "verify-audit-skills.sh"
REPORT = re.compile(r"^\d{4}-\d{2}-\d{2}\.json$")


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

    def upstream_setup(self, head_tree: str) -> None:
        lock = self.home / ".agents" / ".skill-lock.json"
        lock.parent.mkdir(parents=True, exist_ok=True)
        lock.write_text(
            json.dumps(
                {
                    "skills": {
                        "acme-a": {
                            "source": "acme/x",
                            "sourceType": "github",
                            "skillPath": "skills/acme-a/SKILL.md",
                            "skillFolderHash": "t1",
                            "updatedAt": "2026-10-01T00:00:00.000Z",
                        }
                    }
                }
            )
        )
        answers = {
            "repos/acme/x/git/trees/HEAD:skills/acme-a": {
                "out": json.dumps({"sha": head_tree})
            },
            "repos/acme/x/commits?path=skills/acme-a&since=2026-10-01T00:00:00.000Z"
            "&per_page=100": {
                "out": json.dumps(
                    [
                        {
                            "sha": "c" * 40,
                            "commit": {
                                "message": "fix it",
                                "committer": {"date": "2026-11-01T00:00:00Z"},
                            },
                        }
                    ]
                )
            },
        }
        stub = self.tmp / "gh.json"
        stub.write_text(json.dumps(answers))
        self.env["STUB_GH"] = str(stub)

    def test_upstream_writes_report(self):
        self.upstream_setup("t2")
        proc = self.cli("upstream")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        reports = sorted((self.audit / "upstream").glob("*.json"))
        self.assertEqual(len(reports), 1)
        report = json.loads(reports[0].read_text())
        self.assertEqual(report["entries"][0]["state"], "changed")
        self.assertTrue(reports[0].with_suffix(".md").is_file())
        self.assertIn("acme-a", proc.stdout)

    def test_upstream_skips_owners_in_the_local_skip_list(self):
        self.upstream_setup("t2")
        skip = self.audit / "upstream" / "skip.json"
        skip.parent.mkdir(parents=True)
        skip.write_text('{"owners": ["acme"]}')
        self.log_gh = self.tmp / "gh.log"
        self.env["STUB_GH_LOG"] = str(self.log_gh)
        proc = self.cli("upstream")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads(
            (self.audit / "upstream").glob("2*.json").__next__().read_text()
        )
        self.assertEqual(report["entries"], [])
        self.assertEqual(report["skipped"], 1)
        self.assertIn("Skipped: 1 installed entry", proc.stdout)
        self.assertNotIn("acme", proc.stdout)
        self.assertFalse(self.log_gh.exists())

    def test_m6_all_unreachable_run_is_not_a_completed_run(self):
        folder = self.audit / "upstream"
        stamp = date.today().isoformat()
        # A run that reaches nothing leaves no report that `due` counts.
        self.upstream_setup("t2")
        stub = Path(self.env["STUB_GH"])
        stub.write_text("{}")
        proc = self.cli("upstream")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("1 unreachable", proc.stdout)
        counted = [p.name for p in folder.glob("*.json") if REPORT.match(p.name)]
        self.assertEqual(counted, [])
        # And it never overwrites a good report from the same day.
        self.upstream_setup("t2")
        self.assertEqual(self.cli("upstream").returncode, 0)
        good = (folder / ("%s.json" % stamp)).read_text()
        stub.write_text("{}")
        self.assertEqual(self.cli("upstream").returncode, 0)
        self.assertEqual((folder / ("%s.json" % stamp)).read_text(), good)

    def test_m8_skip_of_the_wrong_shape_is_an_error_not_a_traceback(self):
        self.upstream_setup("t2")
        skip = self.audit / "upstream" / "skip.json"
        skip.parent.mkdir(parents=True)
        skip.write_text("[]")
        proc = self.cli("upstream")
        self.assertEqual(proc.returncode, 2)
        self.assertNotIn("Traceback", proc.stderr)
        self.assertIn("skip.json", proc.stderr)

    def test_ledger_outside_a_repo_skips_the_source_scan(self):
        self.upstream_setup("t2")
        ledger = self.tmp / "elsewhere" / "upstream.json"
        ledger.parent.mkdir()
        ledger.write_text(
            json.dumps(
                {
                    "schema": 1,
                    "entries": [
                        {
                            "id": "acme-guide",
                            "repo": "acme/y",
                            "path": "skills/guide",
                            "commit": "c" * 40,
                            "licence": "MIT",
                            "checked": "2026-12-03",
                            "files": ["docs/guide.md"],
                        }
                    ],
                }
            )
        )
        proc = self.cli("upstream", "--ledger", str(ledger))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("Source lines: not checked", proc.stdout)

    def test_accept_with_a_missing_ledger_is_an_error_not_a_traceback(self):
        folder = self.audit / "upstream"
        folder.mkdir(parents=True)
        entry = {
            "id": "acme-guide",
            "kind": "adapted",
            "state": "changed",
            "commits": [{"sha": "d" * 40, "date": "2026-12-01", "subject": "x"}],
        }
        (folder / "2026-12-16.json").write_text(
            json.dumps({"ledger": str(self.tmp / "gone.json"), "entries": [entry]})
        )
        proc = self.cli("upstream", "accept", "acme-guide")
        self.assertEqual(proc.returncode, 2)
        self.assertNotIn("Traceback", proc.stderr)

    def test_upstream_without_inputs_is_usage_error(self):
        proc = self.cli("upstream")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("no ledger and no lock", proc.stderr)

    def test_accept_unchanged_id_is_refused(self):
        self.upstream_setup("t1")
        self.assertEqual(self.cli("upstream").returncode, 0)
        proc = self.cli("upstream", "accept", "acme-a")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("acme-a is not changed in the newest report", proc.stderr)

    def test_accept_then_check_is_current(self):
        self.upstream_setup("t2")
        self.assertEqual(self.cli("upstream").returncode, 0)
        proc = self.cli("upstream", "accept", "acme-a")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.cli("upstream").returncode, 0)
        report = json.loads(
            sorted((self.audit / "upstream").glob("*.json"))[0].read_text()
        )
        self.assertEqual(report["entries"][0]["state"], "current")

    def test_m2_accept_records_when_the_accepted_report_was_made(self):
        self.upstream_setup("t2")
        self.assertEqual(self.cli("upstream").returncode, 0)
        self.assertEqual(self.cli("upstream", "accept", "acme-a").returncode, 0)
        got = json.loads((self.audit / "upstream" / "accepted.json").read_text())
        self.assertRegex(got["acme-a"]["since"], r"^\d{4}-\d{2}-\d{2}T[\d:]{8}Z$")

    def test_install_reminder_needs_yes_without_terminal(self):
        settings = self.tmp / "settings.json"
        cmd = [sys.executable, "-I", str(CLI), "upstream", "install-reminder"]
        proc = subprocess.run(
            cmd + ["--settings", str(settings)],
            capture_output=True,
            text=True,
            env=self.env,
            stdin=subprocess.DEVNULL,
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("pass --yes", proc.stderr)
        self.assertFalse(settings.exists())
        proc = subprocess.run(
            cmd + ["--settings", str(settings), "--yes"],
            capture_output=True,
            text=True,
            env=self.env,
            stdin=subprocess.DEVNULL,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("upstream-due.py", settings.read_text())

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
