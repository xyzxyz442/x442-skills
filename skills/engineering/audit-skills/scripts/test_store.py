#!/usr/bin/env python3
"""Tests for store.py: the audit folder and the step-1 import.

Run: python3 -I test_store.py
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import store  # noqa: E402

DAY = date(2026, 12, 15)


def row(source: str, skill: str) -> dict:
    return {
        "source": source,
        "skill": skill,
        "override": "on",
        "disable_model_invocation": False,
        "paths": "",
        "context": "",
        "listed": "full",
        "description_chars": 40,
        "listing_chars": 40 + len(skill),
        "body_chars": 900,
        "file": f"/somewhere/{skill.split(':')[-1]}/SKILL.md",
    }


def report(verdict: str, n: int = 0) -> dict:
    issue = {
        "id": "E1",
        "location": {"file": "SKILL.md", "start_line": 1},
        "match_fingerprint": "fp",
    }
    return {
        "risk_assessment": {"score": 10, "recommendation": verdict},
        "issues": [issue] * n,
        "metadata": {"skillspector_version": "2.13.9"},
    }


class Folders(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())

    def test_suffix(self):
        names = [store.new_snapshot_dir(self.root, DAY).name for _ in range(3)]
        self.assertEqual(names, ["2026-12-15", "2026-12-15-2", "2026-12-15-3"])

    def test_list_skips_foreign(self):
        (self.root / "2026-12-14").mkdir()
        (self.root / "2026-12-14" / "notes.md").write_text("a measurement folder")
        a = store.new_snapshot_dir(self.root, DAY)
        store.write(a, {"schema": 1, "created": "2026-12-15T01:00:00+00:00"})
        b = store.new_snapshot_dir(self.root, DAY)
        store.write(b, {"schema": 1, "created": "2026-12-15T02:00:00+00:00"})
        self.assertEqual(store.list_snapshots(self.root), [a, b])
        self.assertEqual(store.read(b)["created"], "2026-12-15T02:00:00+00:00")


class Import(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp()) / "2026-12-08"
        rows = [
            row("user", "acme-a"),
            row("project", "acme-p"),
            row("plugin", "acme-plugin:do-thing"),
        ]
        copilot = {"~/.agents/skills": {"skills": 2, "description_chars": 80}}
        self.write(
            "inventory.json",
            {
                "project": "/somewhere/repo",
                "cut": 1536,
                "skills": rows,
                "copilot_sources": copilot,
            },
        )
        self.write("skillspector/user/acme-a.json", report("SAFE"))
        self.write("skillspector/user/acme-p.json", report("CAUTION", 2))
        self.write(
            "skillspector/plugin/acme-plugin__do-thing.json",
            report("DO_NOT_INSTALL", 1),
        )
        (self.dir / "skill-doctor.md").write_text("# notes\nacme-a used 4 times\n")

    def test_import_survives_a_malformed_report(self):
        self.write("skillspector/user/acme-a.json", {"risk_assessment": []})
        snap = store.import_step1(self.dir)
        self.assertNotEqual(snap["security"]["skills"]["acme-a"]["state"], "scanned")

    def write(self, rel: str, data: dict) -> None:
        p = self.dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(data))

    def files(self) -> dict:
        return {
            p: p.stat().st_mtime_ns for p in sorted(self.dir.rglob("*")) if p.is_file()
        }

    def test_import_mini_step1(self):
        before = self.files()
        snap = store.import_step1(self.dir)
        after = self.files()
        new = set(after) - set(before)
        self.assertEqual(new, {self.dir / "snapshot.json"})
        self.assertEqual({p: after[p] for p in before}, before)

        self.assertEqual(snap["origin"], "import")
        self.assertEqual(snap["schema"], 1)
        self.assertEqual(snap["project"], "/somewhere/repo")
        self.assertEqual(snap["tools"]["skillspector"], "2.13.9")
        inv = snap["inventory"]
        self.assertEqual(len(inv["skills"]), 3)
        self.assertTrue(all(r["hash"] is None for r in inv["skills"]))
        self.assertIsNone(inv["plugins"])
        self.assertIsNone(inv["mcp"])
        self.assertIsNone(inv["install_hash"])
        self.assertEqual(inv["copilot"]["~/.agents/skills"]["skills"], 2)
        verdicts = sorted(s["verdict"] for s in snap["security"]["skills"].values())
        self.assertEqual(verdicts, ["CAUTION", "DO_NOT_INSTALL", "SAFE"])
        self.assertIn("used 4 times", snap["use"]["notes"])
        self.assertEqual(snap["cost"]["totals"]["user/full"]["skills"], 1)
        self.assertEqual(store.read(self.dir), snap)

    def test_import_project_rows_map(self):
        scan = store.import_step1(self.dir)["security"]["skills"]["acme-p"]
        self.assertEqual(scan["state"], "scanned")
        self.assertEqual(scan["report"], "skillspector/user/acme-p.json")
        self.assertEqual(scan["findings"], {"E1|SKILL.md|fp": 2})

    def test_missing_report_is_failed(self):
        (self.dir / "skillspector/user/acme-a.json").unlink()
        scan = store.import_step1(self.dir)["security"]["skills"]["acme-a"]
        self.assertEqual(scan["state"], "failed")


if __name__ == "__main__":
    unittest.main()
