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

    def test_parse_seed_reads_an_escaped_pipe_in_a_cell(self):
        text = "## Seed\n\n| Item | Decision | Reason | Handoff |\n| - | - | - | - |\n"
        text += "| `acme/skills/skills/a` | skip | not a\\|b, nor c\\| | |\n"
        text += "| `acme/skills/skills/b` | input | r | ho\\|1 |\n"
        rows = seen.parse_seed(text)
        self.assertEqual(rows[0]["reason"], "not a|b, nor c|")
        self.assertEqual(rows[0]["handoff"], None)
        self.assertEqual((rows[1]["reason"], rows[1]["handoff"]), ("r", "ho|1"))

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
        installed = {
            "acme/skills/skills/installed": "installed (skills lock)",
            "acme/skills/skills/adapted": "installed (skills lock)",
        }
        data = seen.load(self.tmp)
        counts = seen.seed(data, rows, items, ledger, installed, TODAY)
        got = {k.rsplit("/", 1)[-1]: v for k, v in data["items"].items()}
        self.assertEqual(got["rowed"]["decision"], "skip")
        self.assertEqual(got["rowed"]["reason"], "chosen")
        self.assertEqual(got["adapted"]["decision"], "adapt")
        self.assertEqual(got["installed"]["decision"], "install")
        self.assertEqual(got["installed"]["reason"], "installed (skills lock)")
        self.assertEqual(got["plain"]["decision"], "watch")
        self.assertEqual(got["plain"]["reason"], "baseline 2026-12-18")
        self.assertEqual(got["plain"]["date"], "2026-12-18")
        self.assertEqual(counts, {"skip": 1, "adapt": 1, "install": 1, "watch": 1})

    def test_seed_group_row_applies_to_each_match(self):
        items = [item("principles/%s" % n) for n in ("a", "b", "c")]
        items.append(item("skills/other"))
        rows = seen.parse_seed(SEED)
        data = seen.load(self.tmp)
        counts = seen.seed(data, rows, items, set(), {}, TODAY)
        self.assertEqual(counts, {"input": 3, "watch": 1})
        for n in ("a", "b", "c"):
            e = data["items"]["acme/skills/principles/%s" % n]
            self.assertEqual((e["decision"], e["handoff"]), ("input", "ho-3"))
        self.assertNotIn("handoff", data["items"]["acme/skills/skills/other"])

    def test_seed_installed_agent_or_command_falls_to_watch(self):
        items = [item("agents/x.md", "agent"), item("commands/y.md", "command")]
        data = seen.load(self.tmp)
        installed = {i["id"]: "installed (skills lock)" for i in items}
        counts = seen.seed(data, [], items, set(), installed, TODAY)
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
            seen.seed(data, rows, [item("agents/x.md", "agent")], set(), {}, TODAY)
        self.assertIn("acme/skills/*", str(cm.exception))
        self.assertIn("acme/skills/agents/x.md", str(cm.exception))

    def test_seed_names_an_item_without_a_release(self):
        bare = item("skills/a")
        del bare["release"]
        data = seen.load(self.tmp)
        with self.assertRaises(ValueError) as cm:
            seen.seed(data, [], [bare], set(), {}, TODAY)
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


def seen_with(*entries: tuple) -> dict:
    """A baseline holding (id, tree) pairs; the repo and path come from the id."""
    items = {}
    for item_id, tree in entries:
        repo = "/".join(item_id.split("/")[:2])
        path = item_id[len(repo) + 1 :]
        items[item_id] = {
            "repo": repo,
            "path": path,
            "kind": "skill",
            "tree": tree,
            "release": RELEASE,
            "decision": "install",
            "reason": "kept",
            "date": "2026-12-18",
        }
    return {"schema": 1, "sources": {}, "items": items}


def with_tree(it: dict, tree: str) -> dict:
    return dict(it, tree=tree)


T1, T2, T3 = "1" * 40, "2" * 40, "3" * 40
READ = {"acme/skills"}


class Classify(unittest.TestCase):
    def test_new_changed_and_unchanged(self):
        data = seen_with(
            ("acme/skills/skills/same", T1), ("acme/skills/skills/edit", T1)
        )
        items = [
            with_tree(item("skills/same"), T1),
            with_tree(item("skills/edit"), T2),
            with_tree(item("skills/fresh"), T3),
        ]
        got = seen.classify(items, data, READ)
        self.assertEqual(
            got,
            {
                "new": ["acme/skills/skills/fresh"],
                "changed": ["acme/skills/skills/edit"],
                "moved": [],
                "removed": [],
            },
        )

    def test_moved_pairs_one_to_one(self):
        data = seen_with(("acme/skills/old/a", T1), ("acme/skills/skills/keep", T2))
        items = [
            with_tree(item("new/a"), T1),
            with_tree(item("skills/keep"), T2),
        ]
        got = seen.classify(items, data, READ)
        self.assertEqual(
            got,
            {
                "new": [],
                "changed": [],
                "moved": [{"id": "acme/skills/new/a", "from": "acme/skills/old/a"}],
                "removed": [],
            },
        )

    def test_moved_ambiguous_is_new_and_removed(self):
        two_removed = seen_with(("acme/skills/old/a", T1), ("acme/skills/old/b", T1))
        got = seen.classify([with_tree(item("new/a"), T1)], two_removed, READ)
        self.assertEqual(got["moved"], [])
        self.assertEqual(got["new"], ["acme/skills/new/a"])
        self.assertEqual(got["removed"], ["acme/skills/old/a", "acme/skills/old/b"])
        two_new = seen_with(("acme/skills/old/a", T1))
        got = seen.classify(
            [with_tree(item("new/a"), T1), with_tree(item("new/b"), T1)],
            two_new,
            READ,
        )
        self.assertEqual(got["moved"], [])
        self.assertEqual(got["new"], ["acme/skills/new/a", "acme/skills/new/b"])
        self.assertEqual(got["removed"], ["acme/skills/old/a"])

    def test_unread_repo_is_never_removed(self):
        data = seen_with(("acme/other/skills/a", T1))
        got = seen.classify([], data, READ)
        self.assertEqual(got, {"new": [], "changed": [], "moved": [], "removed": []})

    def test_read_repos_compare_case_insensitively(self):
        data = seen_with(("acme/skills/skills/gone", T1))
        got = seen.classify([], data, {"ACME/Skills"})
        self.assertEqual(got["removed"], ["acme/skills/skills/gone"])

    def test_root_skill_has_id_equal_to_repo(self):
        root = dict(item(""), id="acme/skills", path="")
        data = seen_with(("acme/skills", T1))
        got = seen.classify([with_tree(root, T2)], data, READ)
        self.assertEqual(got["changed"], ["acme/skills"])

    def test_apply_run_drops_seen_only_and_keeps_installed(self):
        data = seen_with(
            ("acme/skills/old/a", T1),
            ("acme/skills/skills/gone", T2),
            ("acme/skills/skills/mine", T3),
        )
        data["items"]["acme/skills/old/a"]["decision"] = "skip"
        data["sources"] = {"acme/other": {"release": "old"}}
        groups = {
            "new": [],
            "changed": [],
            "moved": [{"id": "acme/skills/new/a", "from": "acme/skills/old/a"}],
            "removed": ["acme/skills/skills/gone", "acme/skills/skills/mine"],
        }
        meta = {"acme/skills": {"release": RELEASE}}
        seen.apply_run(data, groups, {"acme/skills/skills/mine"}, meta, TODAY)
        self.assertEqual(
            sorted(data["items"]), ["acme/skills/new/a", "acme/skills/skills/mine"]
        )
        moved = data["items"]["acme/skills/new/a"]
        self.assertEqual(moved["decision"], "skip")
        self.assertEqual((moved["repo"], moved["path"]), ("acme/skills", "new/a"))
        self.assertEqual(
            data["sources"],
            {"acme/other": {"release": "old"}, "acme/skills": {"release": RELEASE}},
        )


class Labels(TmpCase):
    def write_json(self, rel: str, obj: object) -> Path:
        f = self.tmp / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(obj), encoding="utf-8")
        return f

    def make_home(self, source: dict, plugin_source: object) -> Path:
        """A home with one plugin, `tool`, from marketplace `mkt`; returns the install path."""
        home = self.tmp / "home"
        mkt = self.tmp / "mkt-clone"
        cache = self.tmp / "cache" / "tool"
        cache.mkdir(parents=True, exist_ok=True)
        self.write_json(
            "home/.claude/plugins/installed_plugins.json",
            {
                "plugins": {
                    "tool@mkt": [
                        {"installPath": str(self.tmp / "stale"), "version": "0.1.0"},
                        {"installPath": str(cache), "version": "1.0.0"},
                    ]
                }
            },
        )
        self.write_json(
            "home/.claude/plugins/known_marketplaces.json",
            {"mkt": {"source": source, "installLocation": str(mkt)}},
        )
        self.write_json(
            "mkt-clone/.claude-plugin/marketplace.json",
            {"plugins": [{"name": "tool", "source": plugin_source}]},
        )
        self.home = home
        return cache

    def test_plugin_repo_from_marketplace_entry(self):
        cache = self.make_home(
            {"source": "github", "repo": "acme/market"},
            {"source": "url", "url": "https://github.com/acme/plug.git"},
        )
        got = seen.plugins(self.home)
        self.assertEqual(
            got,
            [
                {"name": "tool", "repo": "acme/plug", "path": p, "root": ""}
                for p in (str(self.tmp / "stale"), str(cache))
            ],
        )

    def test_plugins_reads_every_install_entry(self):
        cache = self.make_home(
            {"source": "github", "repo": "acme/market"},
            {"source": "github", "repo": "acme/skills"},
        )
        (self.tmp / "stale" / "skills" / "a").mkdir(parents=True)
        plug = seen.plugins(self.home)
        self.assertEqual(
            [p["path"] for p in plug], [str(self.tmp / "stale"), str(cache)]
        )
        # The file sits in the first entry only. The last entry is no longer the only one read.
        self.assertEqual(
            seen.labels(item("skills/a"), [], [], plug), ["installed (plugin tool)"]
        )

    def test_plugin_github_source_and_relative_source(self):
        cache = self.make_home(
            {"source": "github", "repo": "acme/market"},
            {"source": "github", "repo": "acme/other"},
        )
        self.assertEqual(seen.plugins(self.home)[0]["repo"], "acme/other")
        self.make_home(
            {"source": "git", "url": "https://example.com/acme/market.git"},
            "./plugins/x",
        )
        got = seen.plugins(self.home)
        self.assertEqual(
            got,
            [
                {
                    "name": "tool",
                    "repo": "acme/market",
                    "path": p,
                    "root": "plugins/x",
                }
                for p in (str(self.tmp / "stale"), str(cache))
            ],
        )

    def test_plugins_missing_or_unreadable_files_give_nothing(self):
        self.assertEqual(seen.plugins(self.tmp / "nowhere"), [])
        self.make_home({"source": "github", "repo": "acme/market"}, "./x")
        (self.tmp / "mkt-clone/.claude-plugin/marketplace.json").write_text("{bad")
        self.assertEqual(seen.plugins(self.home), [])
        (self.tmp / "home/.claude/plugins/installed_plugins.json").write_text("[1]")
        self.assertEqual(seen.plugins(self.home), [])

    def test_labels_from_three_places(self):
        cache = self.tmp / "cache" / "tool"
        (cache / "skills" / "a").mkdir(parents=True)
        (cache / "agents").mkdir()
        (cache / "agents" / "x.md").write_text("x")
        ledger = [
            {"id": "p", "repo": "Acme/Skills", "path": "skills/a", "kind": "adapted"}
        ]
        lock = [
            {
                "id": "a",
                "kind": "installed",
                "repo": "ACME/skills",
                "path": "skills/a",
            },
            {"id": "b", "kind": "installed", "repo": "acme/skills", "path": "skills/B"},
        ]
        plug = [
            {"name": "tool", "repo": "Acme/Skills", "path": str(cache), "root": ""},
        ]
        a = item("skills/a")
        self.assertEqual(
            seen.labels(a, ledger, lock, plug),
            ["installed (skills lock)", "installed (plugin tool)", "adapted"],
        )
        self.assertEqual(
            seen.labels(item("agents/x.md", "agent"), [], [], plug),
            ["installed (plugin tool)"],
        )
        self.assertEqual(seen.labels(item("agents/none.md", "agent"), [], [], plug), [])
        self.assertEqual(seen.labels(item("skills/b"), ledger, lock, plug), [])
        self.assertEqual(
            seen.labels(item("skills/a", repo="acme/other"), ledger, lock, plug), []
        )

    def test_plugin_label_respects_the_plugin_root(self):
        cache = self.tmp / "cache" / "tool"
        (cache / "skills" / "a").mkdir(parents=True)
        plug = [
            {
                "name": "tool",
                "repo": "acme/skills",
                "path": str(cache),
                "root": "plugins/x",
            }
        ]
        self.assertEqual(
            seen.labels(item("plugins/x/skills/a"), [], [], plug),
            ["installed (plugin tool)"],
        )
        self.assertEqual(seen.labels(item("skills/a"), [], [], plug), [])
        self.assertEqual(seen.labels(item("plugins/xy/skills/a"), [], [], plug), [])

    def test_lock_entry_for_a_root_skill(self):
        root = dict(item(""), id="acme/skills", path="")
        lock = [{"id": "r", "kind": "installed", "repo": "acme/skills", "path": ""}]
        self.assertEqual(seen.labels(root, [], lock, []), ["installed (skills lock)"])
        self.assertEqual(seen.labels(root, [], [{"repo": None, "path": ""}], []), [])


if __name__ == "__main__":
    unittest.main()
