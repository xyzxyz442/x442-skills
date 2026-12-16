#!/usr/bin/env python3
"""Tests for compare.py and accepted.py, on hand-built snapshots.

Run: python3 -I test_compare.py
"""

from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import accepted  # noqa: E402
import compare  # noqa: E402

X = "E1|SKILL.md|fp"


def row(skill: str, listed: str = "full", hash_: str | None = "h") -> dict:
    return {
        "source": "user",
        "skill": skill,
        "listed": listed,
        "hash": hash_,
        "listing_chars": 40,
    }


def scan(findings: dict, state: str = "scanned", verdict: str = "SAFE") -> dict:
    return {
        "state": state,
        "verdict": verdict,
        "score": 0,
        "findings": findings,
        "report": None,
    }


def snap(**over) -> dict:
    s = {
        "schema": 1,
        "created": "2026-12-15T00:00:00+00:00",
        "origin": "snapshot",
        "project": "/p",
        "inventory": {
            "status": "ok",
            "skills": [row("acme-a"), row("acme-b")],
            "plugins": [
                {
                    "key": "acme-plugin@acme",
                    "version": "1",
                    "git_commit": "c",
                    "enabled": True,
                }
            ],
        },
        "cost": {
            "status": "ok",
            "totals": {"user/full": {"skills": 2, "chars": 80, "tokens": 20}},
        },
        "use": {
            "context": {"status": "not provided"},
            "skill_doctor": {"status": "not provided"},
            "notes": None,
        },
        "security": {
            "status": "ok",
            "skills": {"acme-a": scan({X: 3}), "acme-b": scan({})},
        },
        "quality": {
            "status": "ok",
            "tried": [],
            "skills": {"acme-a": {"state": "checked", "count": 2}},
        },
    }
    s.update(over)
    return s


class Diff(unittest.TestCase):
    def setUp(self):
        self.old = snap()
        self.new = copy.deepcopy(self.old)

    def diff(self, acc=()):
        return compare.diff(self.old, self.new, list(acc))

    def test_planted_finding(self):
        self.new["security"]["skills"]["acme-a"] = scan({X: 4})
        self.assertEqual(
            self.diff()["security"]["new"],
            [{"skill": "acme-a", "identity": X, "count": 1}],
        )

    def test_no_change_no_new(self):
        d = self.diff()
        self.assertEqual(d["security"]["new"], [])
        self.assertEqual(
            d["inventory"], {"added": [], "removed": [], "listed_changed": []}
        )

    def test_accepted_covers_count(self):
        self.old["security"]["skills"]["acme-a"] = scan({})
        entry = {
            "skill": "acme-a",
            "identity": X,
            "count": 3,
            "reason": "doc example",
            "date": "2026-12-15",
        }
        self.new["security"]["skills"]["acme-a"] = scan({X: 3})
        d = self.diff([entry])
        self.assertEqual((d["security"]["new"], d["security"]["accepted"]), ([], 3))
        self.new["security"]["skills"]["acme-a"] = scan({X: 4})
        self.assertEqual(self.diff([entry])["security"]["new"][0]["count"], 1)

    def test_accept_is_per_skill(self):
        self.old["security"]["skills"]["acme-b"] = scan({})
        self.new["security"]["skills"]["acme-b"] = scan({X: 1})
        entry = {
            "skill": "acme-a",
            "identity": X,
            "count": 9,
            "reason": "r",
            "date": "d",
        }
        self.assertEqual(
            self.diff([entry])["security"]["new"],
            [{"skill": "acme-b", "identity": X, "count": 1}],
        )

    def test_null_is_unknown(self):
        for r in self.old["inventory"]["skills"]:
            r["hash"] = None
        self.old["origin"] = "import"
        self.old["inventory"]["plugins"] = None
        d = self.diff()
        self.assertEqual(d["sources"], {"hash_changed": [], "unknown": 2})
        self.assertEqual(d["plugins"], "unknown")
        self.assertTrue(any("import" in n for n in d["notes"]))

    def test_hash_changed(self):
        self.new["inventory"]["skills"][0]["hash"] = "other"
        self.assertEqual(self.diff()["sources"]["hash_changed"], ["acme-a"])

    def test_incomplete_own_line(self):
        self.new["security"]["skills"]["acme-a"] = scan(
            {}, state="timed out", verdict=None
        )
        d = self.diff()
        self.assertEqual(
            d["security"]["incomplete"], [{"skill": "acme-a", "state": "timed out"}]
        )
        self.assertEqual(d["security"]["verdict_changed"], [])
        self.assertEqual(d["security"]["new"], [])

    def test_old_scan_timed_out_is_no_earlier_result(self):
        self.old["security"]["skills"]["acme-a"] = scan(
            {}, state="timed out", verdict=None
        )
        d = self.diff()
        self.assertEqual(d["security"]["new"], [])
        self.assertEqual(
            d["security"]["no_earlier"],
            [{"skill": "acme-a", "was": "timed out", "findings": 3}],
        )
        md = compare.render_md(d)
        self.assertIn("No earlier result", md)
        self.assertIn("acme-a — 3 findings now, old scan timed out", md)

    def test_new_skill_findings_stay_new(self):
        del self.old["security"]["skills"]["acme-a"]
        d = self.diff()
        self.assertEqual(
            d["security"]["new"], [{"skill": "acme-a", "identity": X, "count": 3}]
        )
        self.assertEqual(d["security"]["no_earlier"], [])

    def test_verdict_changed(self):
        self.new["security"]["skills"]["acme-b"] = scan({}, verdict="CAUTION")
        self.assertEqual(
            self.diff()["security"]["verdict_changed"],
            [{"skill": "acme-b", "from": "SAFE", "to": "CAUTION"}],
        )

    def test_project_mismatch_note(self):
        self.new["project"] = "/other"
        self.assertIn("different projects", self.diff()["notes"][0])

    def test_listed_changed(self):
        self.new["inventory"]["skills"][1]["listed"] = "hidden"
        self.assertEqual(
            self.diff()["inventory"]["listed_changed"],
            [{"skill": "acme-b", "from": "full", "to": "hidden"}],
        )

    def test_added_removed(self):
        self.new["inventory"]["skills"] = [row("acme-a"), row("acme-c")]
        inv = self.diff()["inventory"]
        self.assertEqual((inv["added"], inv["removed"]), (["acme-c"], ["acme-b"]))

    def test_plugin_disabled_and_moved(self):
        self.new["inventory"]["plugins"][0].update(enabled=False, version="2")
        p = self.diff()["plugins"]
        self.assertEqual(
            p["enabled_changed"],
            [{"key": "acme-plugin@acme", "from": True, "to": False}],
        )
        self.assertEqual(
            p["moved"], [{"key": "acme-plugin@acme", "from": "1@c", "to": "2@c"}]
        )

    def test_quality_rose(self):
        self.new["quality"]["skills"]["acme-a"]["count"] = 5
        self.assertEqual(
            self.diff()["quality"]["rose"], [{"skill": "acme-a", "from": 2, "to": 5}]
        )

    def test_use_became_unused(self):
        for s, uses in ((self.old, 4), (self.new, 0)):
            s["use"]["skill_doctor"] = {
                "status": "ok",
                "skills": {"acme-a": {"uses": uses, "last_used": "x"}},
            }
        self.assertEqual(self.diff()["use"]["became_unused"], ["acme-a"])

    def test_use_not_available(self):
        self.assertEqual(self.diff()["use"]["status"], "not available")

    def test_summary_cap(self):
        self.new["inventory"]["skills"] += [row("acme-%03d" % i) for i in range(200)]
        d = self.diff()
        text = compare.summary(d, Path("/a/diff.md"))
        self.assertLessEqual(len(text.splitlines()), 40)
        self.assertTrue(text.splitlines()[-1].endswith("/a/diff.md"))
        self.assertIn("acme-199", compare.render_md(d))

    def test_summary_names_the_report_once(self):
        text = compare.summary(self.diff(), Path("/a/diff.md"))
        self.assertEqual(text.count("Full report:"), 1)

    def test_other_project_does_not_list_listed_changes(self):
        self.new["project"] = "/q"
        self.new["inventory"]["skills"][0]["listed"] = "hidden"
        self.new["inventory"]["skills"].append(dict(row("acme-p"), source="project"))
        d = self.diff()
        self.assertEqual(d["inventory"]["listed_changed"], [])
        self.assertEqual(d["inventory"]["added"], [])
        self.assertIn("not compared", " ".join(d["notes"]))

    def test_loaded_copy_is_compared_not_the_shadowed_one(self):
        self.old["inventory"]["skills"] = [
            row("foo", hash_="h1"),
            dict(row("foo", hash_="hp"), source="project"),
        ]
        self.new["inventory"]["skills"] = [
            row("foo", hash_="h2"),
            dict(row("foo", hash_="hp"), source="project"),
        ]
        self.assertEqual(self.diff()["sources"]["hash_changed"], ["foo"])

    def test_other_project_keeps_a_shadowed_user_skill(self):
        self.old["inventory"]["skills"] = [
            row("foo", hash_="h1"),
            dict(row("foo", hash_="hp"), source="project"),
        ]
        self.new["project"] = "/q"
        self.new["inventory"]["skills"] = [row("foo", hash_="h2")]
        d = self.diff()
        self.assertEqual(d["inventory"]["added"], [])
        self.assertEqual(d["sources"]["hash_changed"], ["foo"])
        self.assertIn("still include", " ".join(d["notes"]))

    def test_old_side_without_security_reports_nothing_new(self):
        self.old["security"] = {"status": "skipped", "skills": {}}
        d = self.diff()
        self.assertEqual(d["security"]["new"], [])
        self.assertIn("security", " ".join(d["notes"]).lower())

    def test_render_md_is_json_safe(self):
        json.dumps(self.diff())


class Accept(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())

    def test_accept_empty_reason(self):
        with self.assertRaises(ValueError):
            accepted.add(self.root, "acme-a", X, 1, "  ", date(2026, 12, 15))

    def test_accept_appends(self):
        accepted.add(self.root, "acme-a", X, 3, "doc example", date(2026, 12, 15))
        accepted.add(self.root, "acme-b", X, 1, "test file", date(2026, 12, 16))
        got = accepted.load(self.root)
        self.assertEqual(len(got), 2)
        self.assertEqual(
            got[0],
            {
                "skill": "acme-a",
                "identity": X,
                "count": 3,
                "reason": "doc example",
                "date": "2026-12-15",
            },
        )

    def test_load_missing(self):
        self.assertEqual(accepted.load(self.root), [])


if __name__ == "__main__":
    unittest.main()
