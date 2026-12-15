#!/usr/bin/env python3
"""Tests for security.py, with the stub scanner in testdata/ on PATH.

Run: python3 -I test_security.py
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import security  # noqa: E402

STUB_DIR = HERE / "testdata"


def report(verdict: str, n: int = 1) -> dict:
    issue = {
        "id": "E1",
        "location": {"file": "SKILL.md", "start_line": 3},
        "match_fingerprint": "fp",
    }
    return {
        "risk_assessment": {"score": 50, "recommendation": verdict},
        "issues": [issue] * n,
    }


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.old_env = dict(os.environ)
        os.environ["PATH"] = str(STUB_DIR) + os.pathsep + "/usr/bin:/bin"
        self.log = self.tmp / "stub.log"
        os.environ["STUB_LOG"] = str(self.log)
        self.dest = self.tmp / "snap"
        self.dest.mkdir()

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.old_env)

    def skill(self, name: str, marker: str | None = None, content: str = "") -> dict:
        folder = self.tmp / "skills" / name.replace(":", "_")
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "SKILL.md").write_text(f"---\nname: {name}\n---\nbody\n")
        if marker:
            (folder / marker).write_text(content)
        return {
            "source": "user",
            "skill": name,
            "real_path": str(folder),
            "hash": "h-" + name,
        }

    def run_part(self, rows, previous=None, previous_dir=None, **kw):
        opts = dict(jobs=2, timeout=30, reuse_days=30, rescan=False)
        opts.update(kw)
        return security.security_part(
            rows, self.dest, previous, previous_dir, progress=lambda _l: None, **opts
        )

    def logged(self) -> list[str]:
        return self.log.read_text().split() if self.log.exists() else []


class Scan(Base):
    def test_safe_name(self):
        self.assertEqual(
            security.safe_name("acme-plugin:do-thing"), "acme-plugin__do-thing"
        )
        self.assertEqual(security.safe_name("Acme Tool"), "Acme_Tool")

    def test_version(self):
        self.assertEqual(security.skillspector_version(), "0.0.0-stub")

    def test_not_available(self):
        os.environ["PATH"] = "/usr/bin:/bin"
        got = self.run_part([self.skill("acme-a")])
        self.assertEqual(got["status"], "not available")
        self.assertIn("uv tool install", got["reason"])

    def test_safe_report(self):
        got = self.run_part([self.skill("acme-a")])["skills"]["acme-a"]
        self.assertEqual(
            (got["state"], got["verdict"], got["findings"]), ("scanned", "SAFE", {})
        )
        self.assertTrue((self.dest / got["report"]).is_file())

    def test_nonzero_with_report_is_verdict(self):
        row = self.skill(
            "acme-a", ".stub-report.json", json.dumps(report("DO_NOT_INSTALL", 2))
        )
        got = self.run_part([row])["skills"]["acme-a"]
        self.assertEqual((got["state"], got["verdict"]), ("scanned", "DO_NOT_INSTALL"))
        self.assertEqual(got["findings"], {"E1|SKILL.md|fp": 2})

    def test_garbage_is_failed(self):
        got = self.run_part([self.skill("acme-a", ".stub-garbage")])["skills"]["acme-a"]
        self.assertEqual(got["state"], "failed")
        self.assertIsNone(got["verdict"])

    def test_malformed_report_is_failed(self):
        cases = {
            "risk is a list": {"risk_assessment": [], "issues": []},
            "verdict is a list": {
                "risk_assessment": {"score": 1, "recommendation": []},
                "issues": [],
            },
            "issue is a string": {
                "risk_assessment": {"score": 1, "recommendation": "SAFE"},
                "issues": ["x"],
            },
        }
        for label, body in cases.items():
            with self.subTest(label):
                row = self.skill("acme-" + label.split()[0], ".stub-report.json")
                Path(row["real_path"], ".stub-report.json").write_text(json.dumps(body))
                got = self.run_part([row])["skills"][row["skill"]]
                self.assertEqual((got["state"], got["verdict"]), ("failed", None))

    def test_timeout(self):
        row = self.skill("acme-a", ".stub-sleep", "5")
        got = self.run_part([row], timeout=1)["skills"]["acme-a"]
        self.assertEqual(got["state"], "timed out")
        self.assertGreater(got["folder_bytes"], 0)

    def test_colon_name_report_path(self):
        got = self.run_part([self.skill("acme-plugin:do-thing")])["skills"]
        rel = got["acme-plugin:do-thing"]["report"]
        self.assertTrue(rel.startswith("skillspector/user/acme-plugin__do-thing-"), rel)
        self.assertTrue(rel.endswith(".json"), rel)

    def test_hostile_name_stays_in_the_snapshot(self):
        row = self.skill("acme-x")
        row["skill"] = "/".join([os.pardir] * 3 + ["victim"])
        got = self.run_part([row])["skills"][row["skill"]]
        report = (self.dest / got["report"]).resolve()
        self.assertIn(self.dest.resolve() / "skillspector" / "user", report.parents)
        self.assertEqual(list(self.tmp.glob("victim*")), [])

    def test_similar_names_get_distinct_reports(self):
        rows = [self.skill("acme a"), self.skill("acme_a")]
        got = self.run_part(rows)["skills"]
        self.assertNotEqual(got["acme a"]["report"], got["acme_a"]["report"])

    def test_shadowed_copy_is_not_scanned(self):
        user = self.skill("acme-a")
        project = dict(self.skill("acme-a-project"), source="project", skill="acme-a")
        self.run_part([user, project])
        self.assertEqual(self.logged(), [user["real_path"]])

    def test_parallel_all_scanned(self):
        rows = [self.skill(f"acme-{i}") for i in range(6)]
        got = self.run_part(rows, jobs=3)["skills"]
        self.assertEqual({s["state"] for s in got.values()}, {"scanned"})
        self.assertEqual(len(self.logged()), 6)


class Reuse(Base):
    def previous(
        self,
        row,
        days=1,
        version="0.0.0-stub",
        state="scanned",
        hash_=None,
        scanned_days=None,
    ):
        prev_dir = self.tmp / "prev"
        rel = "skillspector/user/acme-a.json"
        (prev_dir / rel).parent.mkdir(parents=True, exist_ok=True)
        (prev_dir / rel).write_text(json.dumps(report("CAUTION")))
        created = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        snap = {
            "created": created,
            "tools": {"skillspector": version},
            "inventory": {"skills": [dict(row, hash=hash_ or row["hash"])]},
            "security": {
                "status": "ok",
                "skills": {
                    "acme-a": {
                        "state": state,
                        "verdict": "CAUTION",
                        "score": 50,
                        "folder_bytes": 1,
                        "findings": {"E1|SKILL.md|fp": 1},
                        "report": rel,
                    }
                },
            },
        }
        if scanned_days is not None:
            snap["security"]["skills"]["acme-a"]["scanned_at"] = (
                datetime.now(timezone.utc) - timedelta(days=scanned_days)
            ).isoformat()
        return snap, prev_dir

    def test_reuse_keeps_the_scan_time(self):
        row = self.skill("acme-a")
        snap, prev_dir = self.previous(row, scanned_days=10)
        got = self.run_part([row], snap, prev_dir)["skills"]["acme-a"]
        self.assertEqual(got["state"], "reused")
        self.assertEqual(
            got["scanned_at"], snap["security"]["skills"]["acme-a"]["scanned_at"]
        )

    def test_fresh_scan_records_its_time(self):
        got = self.run_part([self.skill("acme-a")])["skills"]["acme-a"]
        self.assertIsNotNone(security._parse_time(got.get("scanned_at")))

    def test_reuse(self):
        row = self.skill("acme-a")
        snap, prev_dir = self.previous(row)
        got = self.run_part([row], snap, prev_dir)["skills"]["acme-a"]
        self.assertEqual((got["state"], got["verdict"]), ("reused", "CAUTION"))
        self.assertEqual(got["findings"], {"E1|SKILL.md|fp": 1})
        self.assertTrue((self.dest / got["report"]).is_file())
        self.assertEqual(self.logged(), [])

    def test_no_reuse_cases(self):
        cases = {
            "hash differs": dict(hash_="other"),
            "version differs": dict(version="9.9.9"),
            "too old": dict(days=31),
            "chained reuse too old": dict(days=1, scanned_days=31),
            "timed out before": dict(state="timed out"),
        }
        for label, kw in cases.items():
            with self.subTest(label):
                row = self.skill("acme-a")
                snap, prev_dir = self.previous(row, **kw)
                got = self.run_part([row], snap, prev_dir)["skills"]["acme-a"]
                self.assertEqual(got["state"], "scanned")
        row = self.skill("acme-a")
        snap, prev_dir = self.previous(row)
        got = self.run_part([row], snap, prev_dir, rescan=True)["skills"]["acme-a"]
        self.assertEqual(got["state"], "scanned")

    def test_null_hash_never_reused(self):
        row = dict(self.skill("acme-a"), hash=None)
        snap, prev_dir = self.previous(row)
        snap["inventory"]["skills"][0]["hash"] = None
        got = self.run_part([row], snap, prev_dir)["skills"]["acme-a"]
        self.assertEqual(got["state"], "scanned")


if __name__ == "__main__":
    unittest.main()
