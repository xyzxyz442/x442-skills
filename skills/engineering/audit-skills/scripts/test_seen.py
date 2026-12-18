#!/usr/bin/env python3
"""Tests for seen.py — the local baseline of decisions on discovered upstream items.

No git runs here: item dicts are built by hand, as `sources.discover` returns them.
Run: python3 -I test_seen.py
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import seen  # noqa: E402

TREE = "a" * 40
RELEASE = "b" * 40
TODAY = date(2026, 12, 18)


def item(path: str, kind: str = "skill", repo: str = "acme/skills") -> dict:
    return {
        "id": "%s/%s" % (repo, path),
        "repo": repo,
        "path": path,
        "kind": kind,
        "name": path.rsplit("/", 1)[-1],
        "tree": TREE,
        "release": RELEASE,
        "description": "x",
    }


class TmpCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def write(self, text: str) -> None:
        d = self.tmp / "upstream"
        d.mkdir(parents=True, exist_ok=True)
        (d / "seen.json").write_text(text, encoding="utf-8")

    def entry(self, **over) -> dict:
        e = {
            "repo": "acme/skills",
            "path": "skills/a",
            "kind": "skill",
            "tree": TREE,
            "release": RELEASE,
            "decision": "watch",
            "reason": "baseline",
            "date": "2026-12-18",
        }
        e.update(over)
        return e


class Load(TmpCase):
    def test_load_missing_is_empty(self):
        self.assertEqual(seen.load(self.tmp), {"schema": 1, "sources": {}, "items": {}})

    def test_load_rejects_bad_decision(self):
        bad = self.entry(decision="maybe")
        self.write(
            json.dumps({"schema": 1, "sources": {}, "items": {"acme/skills/a": bad}})
        )
        with self.assertRaises(ValueError) as cm:
            seen.load(self.tmp)
        self.assertIn("seen.json", str(cm.exception))
        self.assertIn("acme/skills/a", str(cm.exception))

    def test_load_rejects_input_without_handoff(self):
        bad = self.entry(decision="input")
        self.write(
            json.dumps({"schema": 1, "sources": {}, "items": {"acme/skills/a": bad}})
        )
        with self.assertRaises(ValueError) as cm:
            seen.load(self.tmp)
        self.assertIn("seen.json", str(cm.exception))
        self.assertIn("acme/skills/a", str(cm.exception))

    def test_load_rejects_bad_json(self):
        self.write("{not json")
        with self.assertRaises(ValueError) as cm:
            seen.load(self.tmp)
        self.assertIn("seen.json", str(cm.exception))

    def test_load_rejects_install_on_agent(self):
        for kind in ("agent", "command"):
            bad = self.entry(decision="install", kind=kind)
            self.write(
                json.dumps(
                    {"schema": 1, "sources": {}, "items": {"acme/skills/a": bad}}
                )
            )
            with self.assertRaises(ValueError) as cm:
                seen.load(self.tmp)
            self.assertIn("seen.json", str(cm.exception))
            self.assertIn("acme/skills/a", str(cm.exception))

    def test_save_then_load_round_trips(self):
        data = seen.load(self.tmp)
        seen.decide(data, item("skills/a"), "input", "needs work", "ho-1", TODAY)
        seen.save(self.tmp, data)
        self.assertEqual(seen.load(self.tmp), data)
        text = (self.tmp / "upstream" / "seen.json").read_text(encoding="utf-8")
        self.assertEqual(text, json.dumps(data, indent=1, sort_keys=True))


class Decide(TmpCase):
    def test_decide_records_tree_and_release(self):
        data = seen.load(self.tmp)
        seen.decide(data, item("skills/a"), "skip", "not for us", None, TODAY)
        self.assertEqual(
            data["items"]["acme/skills/skills/a"],
            {
                "repo": "acme/skills",
                "path": "skills/a",
                "kind": "skill",
                "tree": TREE,
                "release": RELEASE,
                "decision": "skip",
                "reason": "not for us",
                "date": "2026-12-18",
            },
        )

    def test_decide_input_keeps_the_handoff(self):
        data = seen.load(self.tmp)
        seen.decide(data, item("skills/a"), "input", "worth a look", "ho-7", TODAY)
        self.assertEqual(data["items"]["acme/skills/skills/a"]["handoff"], "ho-7")

    def test_decide_refuses_install_on_agent(self):
        data = seen.load(self.tmp)
        for kind in ("agent", "command"):
            with self.assertRaises(ValueError):
                seen.decide(
                    data, item("agents/x.md", kind), "install", "r", None, TODAY
                )
        self.assertEqual(data["items"], {})

    def test_decide_refuses_bad_input(self):
        data = seen.load(self.tmp)
        for args in (
            ("maybe", "r", None),
            ("skip", "  ", None),
            ("input", "r", None),
            ("input", "r", ""),
        ):
            with self.assertRaises(ValueError):
                seen.decide(data, item("skills/a"), *args, TODAY)
        self.assertEqual(data["items"], {})


SEED = """# Seed

Intro text.

## Seed

| Item | Decision | Reason | Handoff |
| --- | --- | --- | --- |
| `acme/skills/skills/a` | Adapt | restated in x442 | |
| `acme/skills/principles/*` | input | study these | ho-3 |

## Later

| `acme/skills/skills/z` | skip | not read | |
"""


class ParseSeed(unittest.TestCase):
    def test_parse_seed_rows(self):
        self.assertEqual(
            seen.parse_seed(SEED),
            [
                {
                    "pattern": "acme/skills/skills/a",
                    "decision": "adapt",
                    "reason": "restated in x442",
                    "handoff": None,
                },
                {
                    "pattern": "acme/skills/principles/*",
                    "decision": "input",
                    "reason": "study these",
                    "handoff": "ho-3",
                },
            ],
        )

    def test_parse_seed_refuses_unknown_word(self):
        text = "## Seed\n\n| Item | Decision | Reason | Handoff |\n| - | - | - | - |\n"
        text += "| `acme/skills/skills/a` | maybe | r | |\n"
        with self.assertRaises(ValueError) as cm:
            seen.parse_seed(text)
        self.assertIn("acme/skills/skills/a", str(cm.exception))

    def test_parse_seed_refuses_input_without_handoff(self):
        text = "## Seed\n\n| Item | Decision | Reason | Handoff |\n| - | - | - | - |\n"
        text += "| `acme/skills/skills/a` | input | r | |\n"
        with self.assertRaises(ValueError):
            seen.parse_seed(text)

    def test_parse_seed_refuses_empty_reason(self):
        text = "## Seed\n\n| Item | Decision | Reason | Handoff |\n| - | - | - | - |\n"
        text += "| `acme/skills/skills/a` | skip | | |\n"
        with self.assertRaises(ValueError) as cm:
            seen.parse_seed(text)
        self.assertIn("acme/skills/skills/a", str(cm.exception))

    def test_parse_seed_needs_heading(self):
        with self.assertRaises(ValueError):
            seen.parse_seed("# Notes\n\n| Item | Decision | Reason | Handoff |\n")


class Seed(TmpCase):
    def test_seed_order(self):
        items = [
            item("skills/rowed"),
            item("skills/adapted"),
            item("skills/installed"),
            item("skills/plain"),
        ]
        rows = [
            {
                "pattern": "acme/skills/skills/rowed",
                "decision": "skip",
                "reason": "chosen",
                "handoff": None,
            }
        ]
        ledger = {"acme/skills/skills/rowed", "acme/skills/skills/adapted"}
        installed = {"acme/skills/skills/installed", "acme/skills/skills/adapted"}
        data = seen.load(self.tmp)
        counts = seen.seed(data, rows, items, ledger, installed, TODAY)
        got = {k.rsplit("/", 1)[-1]: v for k, v in data["items"].items()}
        self.assertEqual(got["rowed"]["decision"], "skip")
        self.assertEqual(got["rowed"]["reason"], "chosen")
        self.assertEqual(got["adapted"]["decision"], "adapt")
        self.assertEqual(got["installed"]["decision"], "install")
        self.assertEqual(got["plain"]["decision"], "watch")
        self.assertEqual(got["plain"]["reason"], "baseline 2026-12-18")
        self.assertEqual(got["plain"]["date"], "2026-12-18")
        self.assertEqual(counts, {"skip": 1, "adapt": 1, "install": 1, "watch": 1})

    def test_seed_group_row_applies_to_each_match(self):
        items = [item("principles/%s" % n) for n in ("a", "b", "c")]
        items.append(item("skills/other"))
        rows = seen.parse_seed(SEED)
        data = seen.load(self.tmp)
        counts = seen.seed(data, rows, items, set(), set(), TODAY)
        self.assertEqual(counts, {"input": 3, "watch": 1})
        for n in ("a", "b", "c"):
            e = data["items"]["acme/skills/principles/%s" % n]
            self.assertEqual((e["decision"], e["handoff"]), ("input", "ho-3"))
        self.assertNotIn("handoff", data["items"]["acme/skills/skills/other"])

    def test_seed_installed_agent_or_command_falls_to_watch(self):
        items = [item("agents/x.md", "agent"), item("commands/y.md", "command")]
        data = seen.load(self.tmp)
        counts = seen.seed(data, [], items, set(), {i["id"] for i in items}, TODAY)
        self.assertEqual(counts, {"watch": 2})
        for i in items:
            e = data["items"][i["id"]]
            self.assertEqual(
                (e["decision"], e["reason"]), ("watch", "baseline 2026-12-18")
            )

    def test_seed_refuses_install_row_on_agent(self):
        rows = [
            {
                "pattern": "acme/skills/*",
                "decision": "install",
                "reason": "r",
                "handoff": None,
            }
        ]
        data = seen.load(self.tmp)
        with self.assertRaises(ValueError) as cm:
            seen.seed(data, rows, [item("agents/x.md", "agent")], set(), set(), TODAY)
        self.assertIn("acme/skills/*", str(cm.exception))
        self.assertIn("acme/skills/agents/x.md", str(cm.exception))

    def test_seed_names_an_item_without_a_release(self):
        bare = item("skills/a")
        del bare["release"]
        data = seen.load(self.tmp)
        with self.assertRaises(ValueError) as cm:
            seen.seed(data, [], [bare], set(), set(), TODAY)
        self.assertIn("acme/skills/skills/a", str(cm.exception))

    def test_seed_first_matching_row_wins(self):
        rows = [
            {"pattern": "acme/*", "decision": "skip", "reason": "one", "handoff": None},
            {
                "pattern": "acme/skills/*",
                "decision": "watch",
                "reason": "two",
                "handoff": None,
            },
        ]
        data = seen.load(self.tmp)
        seen.seed(data, rows, [item("skills/a")], set(), set(), TODAY)
        self.assertEqual(data["items"]["acme/skills/skills/a"]["reason"], "one")

    def test_seed_pattern_is_case_sensitive(self):
        rows = [
            {"pattern": "ACME/*", "decision": "skip", "reason": "x", "handoff": None}
        ]
        data = seen.load(self.tmp)
        seen.seed(data, rows, [item("skills/a")], set(), set(), TODAY)
        self.assertEqual(data["items"]["acme/skills/skills/a"]["decision"], "watch")


if __name__ == "__main__":
    unittest.main()
