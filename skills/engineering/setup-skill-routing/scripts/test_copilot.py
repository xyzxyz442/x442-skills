#!/usr/bin/env python3
"""Tests for copilot.py, the GitHub Copilot side of the render. Run: python3 -I test_copilot.py"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import copilot  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.home = Path(self._tmp.name).resolve() / "home"
        self.shared = self.home / ".agents" / "skills"
        self.shared.mkdir(parents=True)
        self.repo = self.home / "work" / "repo"
        self.other = self.home / "work" / "other"
        for path in (self.repo, self.other):
            path.mkdir(parents=True)

    def tearDown(self):
        self._tmp.cleanup()

    def skill(self, root: Path, folder: str, name: str | None = None) -> None:
        path = root / folder / "SKILL.md"
        path.parent.mkdir(parents=True)
        head = f"name: {name}\n" if name else ""
        path.write_text(f"---\n{head}description: Use for {folder}.\n---\n\nBody.\n")

    def map(self, skills: dict, *places: tuple[Path, dict]) -> None:
        entries = [{"paths": [str(p)], "skills": s} for p, s in places]
        (self.home / ".agents" / "skills.json").write_text(
            json.dumps({"skills": skills, "places": entries})
        )


class InstalledTests(Base):
    def test_reads_every_root_of_home_and_repo(self):
        self.skill(self.home / ".copilot" / "skills", "a", "a")
        self.skill(self.shared, "b", "b")
        for root, name in ((".github", "c"), (".agents", "d"), (".claude", "e")):
            self.skill(self.repo / root / "skills", name, name)
        self.assertEqual(copilot.installed(self.home, None), {"a": {"a"}, "b": {"b"}})
        self.assertEqual(set(copilot.installed(self.home, self.repo)), set("abcde"))

    def test_claude_user_skills_are_not_read(self):
        self.skill(self.home / ".claude" / "skills", "a", "a")
        self.assertEqual(copilot.installed(self.home, None), {})

    def test_folder_without_a_name_counts_as_its_folder(self):
        self.skill(self.shared, "acme-a")
        self.assertEqual(copilot.installed(self.home, None), {"acme-a": {"acme-a"}})

    def test_skips_no_skill_file_and_pack_pointers(self):
        (self.shared / "empty").mkdir()
        self.skill(self.repo / ".claude" / "skills", "pack-acme", "pack-acme")
        self.assertEqual(copilot.installed(self.home, self.repo), {})


class ResolveTests(Base):
    def test_union_never_hides_a_name_that_one_target_shows(self):
        for name in ("acme-a", "acme-b"):
            self.skill(self.shared, name, name)
        self.map({"acme-*": "off"}, (self.repo, {"acme-a": "on"}))
        user, local = copilot.resolve(self.home, [self.repo])
        self.assertEqual(user, ["acme-b"])
        self.assertEqual(local, {self.repo: []})

    def test_target_hides_more_than_the_user_layer(self):
        self.skill(self.shared, "acme-a", "acme-a")
        self.map({}, (self.repo, {"acme-a": "off"}))
        self.assertEqual(
            copilot.resolve(self.home, [self.repo]), ([], {self.repo: ["acme-a"]})
        )

    def test_name_left_out_of_the_user_list_returns_in_the_other_targets(self):
        for name in ("acme-a", "acme-b"):
            self.skill(self.shared, name, name)
        self.map({"acme-*": "off"}, (self.repo, {"acme-a": "on"}), (self.other, {}))
        user, local = copilot.resolve(self.home, [self.repo, self.other])
        self.assertEqual(
            (user, local[self.repo], local[self.other]), (["acme-b"], [], ["acme-a"])
        )

    def test_declared_name_beats_the_folder(self):
        self.skill(self.shared, "debug-issue", "Debug Issue")
        self.map({"debug-issue": "off"})
        self.assertEqual(copilot.resolve(self.home, [])[0], ["Debug Issue"])

    def test_same_declared_name_stays_visible_when_one_folder_is_on(self):
        self.skill(self.shared, "acme-a", "acme-shared")
        self.skill(self.shared, "other-a", "acme-shared")
        self.map({"acme-a": "off"})
        self.assertEqual(copilot.resolve(self.home, [])[0], [])
        self.map({"acme-a": "off", "other-a": "off"})
        self.assertEqual(copilot.resolve(self.home, [])[0], ["acme-shared"])

    def test_same_name_in_another_letter_case_stays_visible(self):
        # Copilot ignores letter case when it matches an entry.
        self.skill(self.shared, "acme-a", "Acme-Shared")
        self.skill(self.shared, "other-a", "acme-shared")
        self.map({"acme-a": "off"})
        self.assertEqual(copilot.resolve(self.home, [])[0], [])

    def test_place_for_the_home_folder_does_not_reach_the_user_list(self):
        # The user file rules every folder, so only the user layer may fill it.
        self.skill(self.shared, "acme-a", "acme-a")
        places = [(self.home, {"acme-a": "off"}), (self.repo, {"acme-a": "off"})]
        self.map({}, *places)
        user, local = copilot.resolve(self.home, [self.home, self.repo])
        self.assertEqual((user, local[self.repo]), ([], ["acme-a"]))

    def test_only_off_disables(self):
        for name in ("acme-a", "acme-b", "acme-c", "acme-d"):
            self.skill(self.shared, name, name)
        self.map(
            {"acme-a": "name-only", "acme-b": "user-invocable-only", "acme-c": "off"}
        )
        self.assertEqual(copilot.resolve(self.home, [])[0], ["acme-c"])

    def test_uninstalled_exact_name_is_not_written(self):
        self.map({"acme-gone": "off"})
        self.assertEqual(copilot.resolve(self.home, [])[0], [])

    def test_repo_skill_goes_to_the_repo_list(self):
        self.skill(self.repo / ".github" / "skills", "acme-local", "acme-local")
        self.map({"acme-*": "off"}, (self.repo, {}))
        user, local = copilot.resolve(self.home, [self.repo])
        self.assertNotIn("acme-local", user)
        self.assertEqual(local[self.repo], ["acme-local"])


class TrustTests(Base):
    def config(self, text: str) -> None:
        path = self.home / ".copilot" / "config.json"
        path.parent.mkdir(parents=True)
        path.write_text(text)

    def test_trust_covers_folders_below(self):
        data = json.dumps({"trustedFolders": [str(self.home / "work")]}, indent=2)
        self.config(f"// Managed by the tool.\n{data}\n")
        folders = copilot.trusted(self.home)
        self.assertEqual(folders, [self.home / "work"])
        self.assertTrue(copilot.is_trusted(self.home / "work", folders))
        self.assertTrue(copilot.is_trusted(self.repo, folders))
        self.assertFalse(copilot.is_trusted(self.home / "workshop", folders))

    def test_trusted_without_a_file_is_empty(self):
        self.assertEqual(copilot.trusted(self.home), [])

    def test_unreadable_trust_file_is_empty(self):
        self.config("{ not json")
        self.assertEqual(copilot.trusted(self.home), [])


if __name__ == "__main__":
    unittest.main()
