#!/usr/bin/env python3
"""Tests for kmap.py — the vault map, the levels, and the vaults that a folder may read.

Real folders and real git worktrees. Run: python3 -I test_kmap.py
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kmap  # noqa: E402


def git(cwd: Path, *args: str) -> None:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        cwd=cwd,
        env={**env, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"},
        check=True,
        capture_output=True,
    )


class MapCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        for d in ("vaults/reference", "vaults/personal", "work/acme-app/src"):
            (self.tmp / d).mkdir(parents=True)

    def raw(self, **change) -> dict:
        base = {
            "vaults": {
                "reference": {
                    "path": str(self.tmp / "vaults/reference"),
                    "level": "public",
                },
                "personal": {
                    "path": str(self.tmp / "vaults/personal"),
                    "level": "internal",
                },
            },
            "places": [
                {
                    "paths": [str(self.tmp / "work/acme-app")],
                    "read": {"reference": "public"},
                    "write": "reference",
                }
            ],
            "exclude": {"personal": ["private/**"]},
            "blocked_terms": str(self.tmp / "blocked.txt"),
        }
        base.update(change)
        return base

    def load(self, raw: object) -> dict:
        f = self.tmp / "knowledge.json"
        f.write_text(raw if isinstance(raw, str) else json.dumps(raw))
        return kmap.load(f)

    def map(self, **change) -> dict:
        return self.load(self.raw(**change))

    def wide(self) -> dict:
        """A wider entry for work/ that reads the personal vault, and a narrow one below it."""
        return self.map(
            places=[
                {
                    "paths": [str(self.tmp / "work")],
                    "read": {"reference": "public", "personal": "internal"},
                    "write": "personal",
                },
                {
                    "paths": [str(self.tmp / "work/acme-app")],
                    "read": {"reference": "public"},
                    "write": "reference",
                },
            ]
        )


class Levels(unittest.TestCase):
    def test_rank_is_strict_on_unknown(self):
        self.assertEqual(
            [kmap.rank(x) for x in ("public", "Internal", "restrcted", None)],
            [0, 1, 3, 3],
        )


class Place(MapCase):
    def test_longest_path_wins_and_entries_do_not_merge(self):
        self.assertEqual(
            kmap.place(self.wide(), self.tmp / "work/acme-app/src"),
            {"read": {"reference": "public"}, "write": "reference"},
        )

    def test_sibling_prefix_is_not_a_match(self):
        (self.tmp / "work/acme-app-old").mkdir()
        self.assertIsNone(kmap.place(self.map(), self.tmp / "work/acme-app-old"))

    def test_unmapped_folder_has_no_place(self):
        (self.tmp / "elsewhere").mkdir()
        self.assertIsNone(kmap.place(self.map(), self.tmp / "elsewhere"))

    def test_place_without_write(self):
        data = self.map(
            places=[
                {"paths": [str(self.tmp / "work")], "read": {"reference": "public"}}
            ]
        )
        self.assertIsNone(kmap.place(data, self.tmp / "work")["write"])

    def test_symlink_to_a_mapped_folder(self):
        (self.tmp / "link").symlink_to(self.tmp / "work/acme-app")
        got = kmap.place(self.map(), self.tmp / "link/src")
        self.assertEqual(got["write"], "reference")

    def test_other_case_of_the_folder_does_not_fall_to_a_wider_entry(self):
        other = self.tmp / "work/ACME-APP"
        if not other.exists():
            self.skipTest("this file system is case sensitive")
        self.assertEqual(kmap.place(self.wide(), other)["write"], "reference")

    def repo(self) -> Path:
        repo = self.tmp / "work/acme-app"
        git(repo, "init", "-q")
        git(repo, "commit", "-q", "--allow-empty", "-m", "a")
        return repo

    def test_linked_worktree_takes_the_main_checkout(self):
        git(self.repo(), "worktree", "add", "-q", "../acme-app-fix")
        got = kmap.place(self.wide(), self.tmp / "work/acme-app-fix")
        self.assertEqual(got["read"], {"reference": "public"})

    def test_a_worktree_needs_no_git_command(self):
        # An old git, or one that refuses the folder, must not leave it on the wider entry.
        git(self.repo(), "worktree", "add", "-q", "../acme-app-fix")
        with mock.patch.dict(os.environ, {"PATH": str(self.tmp / "none")}):
            got = kmap.place(self.wide(), self.tmp / "work/acme-app-fix")
        self.assertEqual(got["read"], {"reference": "public"})

    def test_linked_worktree_keeps_the_subfolder(self):
        repo = self.repo()
        git(repo, "worktree", "add", "-q", "../acme-app-fix")
        (self.tmp / "work/acme-app-fix/src").mkdir()
        data = self.map(
            places=[
                {"paths": [str(repo)], "read": {"personal": "internal"}},
                {"paths": [str(repo / "src")], "read": {"reference": "public"}},
            ]
        )
        got = kmap.place(data, self.tmp / "work/acme-app-fix/src")
        self.assertEqual(got["read"], {"reference": "public"})

    def test_submodule_in_a_linked_worktree_takes_the_main_checkout(self):
        git(self.repo(), "worktree", "add", "-q", "../acme-app-fix")
        sub = self.tmp / "work/acme-app-fix/lib"
        sub.mkdir()
        (sub / ".git").write_text("gitdir: ../../acme-app/.git/modules/lib\n")
        self.assertEqual(kmap.place(self.wide(), sub)["read"], {"reference": "public"})

    def test_worktree_of_a_bare_repo_uses_its_own_folder(self):
        git(self.repo(), "clone", "-q", "--bare", ".", str(self.tmp / "work/bare.git"))
        git(self.tmp / "work/bare.git", "worktree", "add", "-q", "../acme-bare")
        data = self.wide()
        data["places"][1]["paths"] = [self.tmp / "work/acme-bare"]
        got = kmap.place(data, self.tmp / "work/acme-bare")
        self.assertEqual(got["read"], {"reference": "public"})


class Names(MapCase):
    def test_names_are_free_and_an_alias_resolves(self):
        data = self.map(
            vaults={
                "acme-notes": {
                    "path": str(self.tmp / "vaults/reference"),
                    "level": "public",
                    "aliases": ["reference"],
                }
            },
            exclude={},
        )
        self.assertEqual(
            [kmap.resolve(data, n) for n in ("Acme-Notes", "reference", "ghost")],
            ["acme-notes", "acme-notes", None],
        )
        # The place still says `reference`, and it follows the rename.
        got = kmap.place(data, self.tmp / "work/acme-app")
        self.assertEqual(got, {"read": {"acme-notes": "public"}, "write": "acme-notes"})


class Load(MapCase):
    def test_home_is_expanded(self):
        old = os.environ["HOME"]
        self.addCleanup(os.environ.__setitem__, "HOME", old)
        os.environ["HOME"] = str(self.tmp)
        raw = self.raw()
        raw["vaults"]["personal"]["path"] = "~/vaults/personal"
        self.assertEqual(
            self.load(raw)["vaults"]["personal"]["path"], self.tmp / "vaults/personal"
        )
        self.assertEqual(kmap.map_path(), self.tmp / ".agents/knowledge.json")

    def test_load_names_each_error(self):
        ref = str(self.tmp / "vaults/reference")
        app = str(self.tmp / "work/acme-app")

        def vaults(**change) -> dict:
            return self.raw(vaults={**self.raw()["vaults"], **change})

        def place(**change) -> dict:
            entry = {"paths": [app], "read": {"reference": "public"}, **change}
            return self.raw(places=[entry])

        cases = {
            "not JSON": ("{", "JSON"),
            "not an object": ([], "object"),
            "read names an unknown vault": (place(read={"ghost": "public"}), "ghost"),
            "write not in read": (place(write="personal"), "write"),
            "sealed vault": (
                vaults(reference={"path": ref, "level": "restricted"}),
                "sealed",
            ),
            "read level restricted": (
                place(read={"reference": "restricted"}),
                "restricted",
            ),
            "unknown level": (
                vaults(reference={"path": ref, "level": "secretish"}),
                "secretish",
            ),
            "no level": (vaults(reference={"path": ref}), "level"),
            "same folder twice": (self.raw(places=place()["places"] * 2), "twice"),
            "unknown top key": (self.raw(blocked_term="x"), "blocked_term"),
            "unknown vault key": (
                vaults(reference={"path": ref, "level": "public", "exposure": "ask"}),
                "exposure",
            ),
            "unknown place key": (place(writes="reference"), "writes"),
            "bad name": (
                vaults(**{"my notes": {"path": ref, "level": "public"}}),
                "letters",
            ),
            "alias equals a name": (
                vaults(
                    reference={
                        "path": ref,
                        "level": "public",
                        "aliases": ["Personal"],
                    }
                ),
                "used twice",
            ),
            "relative path": (
                vaults(reference={"path": "vaults/reference", "level": "public"}),
                "full path",
            ),
            "one vault inside another": (
                vaults(inner={"path": ref + "/inner", "level": "internal"}),
                "inside",
            ),
            "one vault read under two names": (
                {
                    **vaults(
                        reference={"path": ref, "level": "public", "aliases": ["old"]}
                    ),
                    **{
                        "places": place(
                            read={"reference": "public", "old": "internal"}
                        )["places"]
                    },
                },
                "two names",
            ),
            "exclude names an unknown vault": (
                self.raw(exclude={"ghost": ["x"]}),
                "ghost",
            ),
            "exclude is not a list": (
                self.raw(exclude={"personal": "private/**"}),
                "list",
            ),
        }
        for name, (raw, word) in cases.items():
            with self.subTest(name), self.assertRaises(kmap.MapError) as e:
                self.load(raw)
            self.assertIn(word, str(e.exception), name)

    def test_missing_map(self):
        with self.assertRaises(kmap.MapError) as e:
            kmap.load(self.tmp / "none.json")
        self.assertIn("init", str(e.exception))


if __name__ == "__main__":
    unittest.main()
