#!/usr/bin/env python3
"""Tests for dependencies.py — the upstreams that x442 depends on without copying text.

Real git runs against temp repositories. Run: python3 -I test_dependencies.py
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
sys.path.insert(0, str(HERE / "testdata"))
import gitfixture as gf  # noqa: E402  (sets the git environment first)
import dependencies  # noqa: E402

LEDGER = HERE.parents[3] / ".agents" / "upstream.json"


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.clone, _ = gf.make_source(self.tmp, repo="tool")
        self.old = gf.commit(
            self.clone,
            {"save/a.md": "1\n", "lint.py": "1\n", "lock.md": "1\n", "paths.py": "1\n"},
        )

    def dep(self, **change) -> dict:
        return {
            "id": "acme-tool",
            "repo": "acme/tool",
            "release": "v1.0.0",
            "commit": self.old,
            "licence": "MIT",
            "checked": "2026-12-01",
            "relies_on": [
                {"what": "saves are one transaction", "paths": ["save"]},
                {"what": "a read-only lint", "paths": ["lint.py"]},
            ],
            "works_around": [
                {
                    "limit": "one writer at a time",
                    "ours": "pull requests",
                    "drop_when": "it supports several writers",
                    "paths": ["lock.md"],
                },
                {
                    "limit": "one vault",
                    "ours": "our own search",
                    "drop_when": "it searches several vaults",
                    "paths": ["paths.py"],
                },
            ],
            **change,
        }

    def ledger(self, *deps: dict, **top) -> Path:
        f = self.tmp / "upstream.json"
        f.write_text(json.dumps({"schema": 1, "entries": [], **top}))
        if deps:
            f.write_text(
                json.dumps(
                    {"schema": 1, "entries": [{"id": "x"}], "dependencies": deps}
                )
            )
        return f

    def check(self, sha: str, dep: dict | None = None) -> dict:
        release = {"sha": sha, "name": "v2.0.0", "kind": "tag"}
        clones = {"acme/tool": {"path": self.clone, "release": release}}
        return dependencies.check([dep or self.dep()], clones)[0]


class Load(Case):
    def test_no_key_is_an_empty_list(self):
        self.assertEqual(dependencies.load(self.ledger()), [])

    def test_load_names_a_missing_field(self):
        no_paths = {"what": "x"}
        limit = {**self.dep()["works_around"][0]}
        del limit["drop_when"]
        for change, word in (
            ({"relies_on": [no_paths]}, "paths"),
            ({"relies_on": [{"what": "x", "paths": []}]}, "paths"),
            ({"works_around": [limit]}, "drop_when"),
            ({"commit": "abc"}, "commit"),
        ):
            with self.subTest(change), self.assertRaisesRegex(ValueError, word):
                dependencies.load(self.ledger(self.dep(**change)))

    def test_an_id_is_used_once(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            dependencies.load(self.ledger(self.dep(), self.dep()))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            dependencies.load(self.ledger(self.dep(id="x")))

    def test_ledger_of_this_repo_loads(self):
        deps = dependencies.load(LEDGER)
        self.assertIn("claude-obsidian", [d["id"] for d in deps])


class Check(Case):
    def test_unchanged_paths_are_current(self):
        new = gf.commit(self.clone, {"other.md": "2\n"})
        got = self.check(new)
        self.assertEqual(
            (got["state"], got["holds"], got["maybe"]), ("current", [], [])
        )

    def test_changed_strength_and_changed_limit_are_split(self):
        new = gf.commit(self.clone, {"save/a.md": "2\n", "lock.md": "2\n"})
        got = self.check(new)
        self.assertEqual(got["state"], "changed")
        self.assertEqual(
            [r["what"] for r in got["holds"]], ["saves are one transaction"]
        )
        self.assertEqual([r["limit"] for r in got["maybe"]], ["one writer at a time"])
        self.assertEqual(got["holds"][0]["changed"], ["save"])

    def test_removed_path_counts_as_changed(self):
        gf.run(self.clone, "rm", "-q", "lint.py")
        gf.run(self.clone, "commit", "-q", "-m", "drop lint")
        got = self.check(gf.run(self.clone, "rev-parse", "HEAD"))
        self.assertEqual([r["what"] for r in got["holds"]], ["a read-only lint"])

    def test_path_unknown_at_the_recorded_commit_is_an_error_row(self):
        dep = self.dep(relies_on=[{"what": "x", "paths": ["lnt.py"]}])
        got = self.check(self.old, dep)
        self.assertEqual(got["state"], "unreachable")
        self.assertIn("lnt.py", got["reason"])

    def test_no_clone_or_no_commit_is_unreachable(self):
        got = dependencies.check([self.dep()], {})[0]
        self.assertEqual(
            (got["state"], got["reason"]), ("unreachable", "no local clone")
        )
        got = self.check(self.old, self.dep(commit="c" * 40))
        self.assertEqual(
            (got["state"], got["reason"]), ("unreachable", "commit not in the clone")
        )

    def test_the_repo_name_ignores_case(self):
        self.assertEqual(
            self.check(self.old, self.dep(repo="Acme/Tool"))["state"], "current"
        )


class Accept(Case):
    def test_accept_moves_release_commit_and_date_only(self):
        f = self.ledger(self.dep(), self.dep(id="other"))
        before = json.loads(f.read_text())
        release = {"sha": "d" * 40, "name": "v2.0.0", "kind": "tag"}
        dependencies.accept(f, "acme-tool", release, date(2026, 12, 25))
        want = before
        want["dependencies"][0].update(
            release="v2.0.0", commit="d" * 40, checked="2026-12-25"
        )
        self.assertEqual(json.loads(f.read_text()), want)

    def test_accept_of_an_unknown_id(self):
        with self.assertRaisesRegex(ValueError, "ghost"):
            dependencies.accept(
                self.ledger(self.dep()), "ghost", {}, date(2026, 12, 25)
            )


class Render(Case):
    def test_render_shows_drop_when(self):
        new = gf.commit(self.clone, {"save/a.md": "2\n", "lock.md": "2\n"})
        text = "\n".join(dependencies.render([self.check(new)]))
        holds, maybe = text.split("Maybe no longer needed")
        self.assertIn("Check that this still holds", holds)
        self.assertIn("saves are one transaction", holds)
        self.assertIn("it supports several writers", maybe)
        self.assertIn("pull requests", maybe)
        self.assertNotIn("a read-only lint", text)
        self.assertIn("upstream accept acme-tool", text)

    def test_render_names_the_reason(self):
        text = "\n".join(dependencies.render(dependencies.check([self.dep()], {})))
        self.assertIn("unreachable: no local clone", text)


if __name__ == "__main__":
    unittest.main()
