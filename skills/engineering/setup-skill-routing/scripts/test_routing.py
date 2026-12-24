#!/usr/bin/env python3
"""Tests for routing.py, the skill routing resolver. Run: python3 -I test_routing.py"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import routing  # noqa: E402


def write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.home = Path(self._tmp.name).resolve() / "home"
        (self.home / ".claude" / "skills").mkdir(parents=True)
        for name in ("x442-a", "x442-repair-b", "acme-c"):
            (self.home / ".claude" / "skills" / name).mkdir()
        self.repo = self.home / "work" / "repo"
        self.repo.mkdir(parents=True)

    def tearDown(self):
        self._tmp.cleanup()

    def user(self, data: dict) -> None:
        write_json(self.home / ".agents" / "skills.json", data)

    def skill(self, name: str, desc: str, root: Path | None = None) -> Path:
        path = (root or self.home / ".claude" / "skills") / name / "SKILL.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"---\nname: {name}\ndescription: {desc}\n---\n\nBody.\n")
        return path


class ExpandTests(Base):
    def test_exact_beats_pattern(self):
        got = routing.expand({"x442-*": "off", "x442-a": "on"}, {"x442-a", "x442-b"})
        self.assertEqual(got, {"x442-a": "on", "x442-b": "off"})

    def test_longer_pattern_wins(self):
        got = routing.expand(
            {"x442-*": "off", "x442-repair-*": "user-invocable-only"},
            {"x442-a", "x442-repair-b"},
        )
        self.assertEqual(got, {"x442-a": "off", "x442-repair-b": "user-invocable-only"})

    def test_uninstalled_exact_kept(self):
        self.assertEqual(routing.expand({"gone": "off"}, set()), {"gone": "off"})

    def test_installed_follows_symlinks(self):
        skills = self.home / "linked"
        skills.mkdir()
        (skills / "good").symlink_to(self.home / ".claude" / "skills" / "acme-c")
        (skills / "broken").symlink_to(self.home / "nowhere")
        self.assertEqual(routing.installed_skills(skills), {"good"})


class LayerTests(Base):
    def assert_rejected(self, data: dict, kind: str) -> None:
        path = self.home / "layer" / "skills.json"
        write_json(path, data)
        with self.assertRaises(routing.LayerError) as ctx:
            routing.load_layer(path, kind, self.home)
        self.assertTrue(str(ctx.exception).startswith(str(path)))

    def test_layer_rejects_plugin_skill_key(self):
        self.assert_rejected({"skills": {"design:x": "off"}}, "user")

    def test_layer_rejects_unknown_state(self):
        self.assert_rejected({"skills": {"a": "hidden"}}, "repo")

    def test_memory_only_in_user(self):
        self.assert_rejected({"memory": {"recall": "claude-mem"}}, "repo")

    def test_plugins_not_in_user(self):
        self.assert_rejected({"plugins": {"p@m": False}}, "user")

    def test_plugins_only_false(self):
        self.assert_rejected({"plugins": {"p@m": True}}, "repo")

    def test_place_paths_must_be_a_list(self):
        self.assert_rejected({"places": [{"paths": "~/"}]}, "user")

    def test_place_path_must_be_absolute(self):
        self.assert_rejected({"places": [{"paths": ["work/repo"]}]}, "user")

    def test_bad_json_names_file(self):
        path = self.home / "layer" / "skills.json"
        path.parent.mkdir(parents=True)
        path.write_text("{not json")
        with self.assertRaises(routing.LayerError) as ctx:
            routing.load_layer(path, "repo", self.home)
        self.assertIn(str(path), str(ctx.exception))


class ResolveTests(Base):
    def test_resolve_user_drops_on(self):
        self.user({"skills": {"x442-*": "off", "acme-*": "on"}})
        self.assertEqual(
            routing.resolve_user(self.home), {"x442-a": "off", "x442-repair-b": "off"}
        )

    def test_place_turns_x442_on(self):
        self.user(
            {
                "skills": {"x442-*": "off"},
                "places": [
                    {
                        "paths": ["~/work/repo"],
                        "skills": {"x442-*": "on", "acme-*": "off"},
                    }
                ],
            }
        )
        skills, plugins = routing.resolve_repo(self.repo, self.home)
        self.assertEqual(
            skills, {"x442-a": "on", "x442-repair-b": "on", "acme-c": "off"}
        )
        self.assertEqual(plugins, {})

    def test_nearest_wins_on_concrete_name(self):
        self.user(
            {
                "skills": {"x442-repair-*": "user-invocable-only"},
                "places": [{"paths": ["~/work/repo"], "skills": {"x442-*": "on"}}],
            }
        )
        skills, _ = routing.resolve_repo(self.repo, self.home)
        self.assertEqual(skills, {"x442-repair-b": "on"})

    def test_repo_file_beats_place(self):
        self.user({"places": [{"paths": ["~/work/repo"], "skills": {"acme-c": "off"}}]})
        write_json(self.repo / ".agents" / "skills.json", {"skills": {"acme-c": "on"}})
        skills, _ = routing.resolve_repo(self.repo, self.home)
        self.assertNotIn("acme-c", skills)

    def test_workspace_layer_applies(self):
        self.user({})
        write_json(
            self.home / "work" / ".agents" / "skills.json",
            {"skills": {"acme-*": "off"}},
        )
        skills, _ = routing.resolve_repo(self.repo, self.home)
        self.assertEqual(skills, {"acme-c": "off"})

    def test_repo_local_skill_counts_as_installed(self):
        self.user({"skills": {"x442-*": "off"}})
        (self.repo / ".claude" / "skills" / "x442-local").mkdir(parents=True)
        skills, _ = routing.resolve_repo(self.repo, self.home)
        self.assertEqual(skills, {"x442-local": "off"})

    def test_repo_plugins_merge(self):
        self.user(
            {
                "places": [
                    {"paths": ["~/work/repo"], "plugins": {"p@m": False, "q@m": False}}
                ]
            }
        )
        write_json(self.repo / ".agents" / "skills.json", {"plugins": {"r@m": False}})
        _, plugins = routing.resolve_repo(self.repo, self.home)
        self.assertEqual(plugins, {"p@m": False, "q@m": False, "r@m": False})


class TargetTests(Base):
    def test_repo_targets_dedupe(self):
        self.user(
            {"places": [{"paths": ["~/work/repo/"], "skills": {"acme-c": "off"}}]}
        )
        self.assertEqual(routing.repo_targets(self.home, self.repo), [self.repo])

    def test_repo_targets_skip_missing_place(self):
        self.user({"places": [{"paths": ["~/work/gone"], "skills": {"acme-c": "off"}}]})
        self.assertEqual(routing.repo_targets(self.home, None), [])

    def test_home_as_target_has_only_user_layer(self):
        self.user({"skills": {"acme-c": "off"}, "memory": {"recall": "x"}})
        self.assertEqual(
            [layer.kind for layer in routing.cascade(self.home, self.home)], ["user"]
        )
        self.assertEqual(routing.repo_targets(self.home, self.home), [])

    def test_current_without_layer_is_not_a_target(self):
        self.user({"skills": {"acme-c": "off"}})
        self.assertEqual(routing.repo_targets(self.home, self.repo), [])


class PackTests(Base):
    PLACE = {"paths": ["~/work/repo"], "packs": {"acme": ["src/**/*.acme"]}}

    def test_user_layer_defines_packs(self):
        self.user(
            {"packs": {"acme": {"skills": ["acme-*"], "description": "Acme tools"}}}
        )
        layer = routing.user_layer(self.home)
        self.assertEqual(layer.packs["acme"], routing.PackDef(["acme-*"], "Acme tools"))

    def test_pack_definition_shape_refused(self):
        for bad in (
            {"acme": ["x"]},
            {"acme": {"skills": []}},
            {"acme": {"skills": ["pack-x"]}},
            {"acme": {"skills": ["a"], "extra": 1}},
            {"Acme Pack": {"skills": ["a"]}},
            {"acme": {"skills": ["a"], "description": 3}},
        ):
            with self.subTest(bad=bad), self.assertRaises(routing.LayerError):
                self.user({"packs": bad})
                routing.user_layer(self.home)

    def test_pack_globs_shape_refused(self):
        for bad in ([], True, ["a:b"], [""], {"g": 1}):
            with self.subTest(bad=bad), self.assertRaises(routing.LayerError):
                write_json(
                    self.repo / ".agents" / "skills.json", {"packs": {"acme": bad}}
                )
                routing.cascade(self.repo, self.home)

    def test_place_globs_shape_refused(self):
        with self.assertRaises(routing.LayerError):
            self.user({"places": [{"paths": ["~/work/repo"], "packs": {"acme": []}}]})
            routing.user_layer(self.home)

    def test_resolve_packs_from_place(self):
        for name in ("acme-b", "acme-a", "acme-c"):
            self.skill(name, f"Use for {name}")
        self.user({"packs": {"acme": {"skills": ["acme-*"]}}, "places": [self.PLACE]})
        pointers, warnings = routing.resolve_packs(self.repo, self.home)
        sk = self.home / ".claude" / "skills"
        members = [(n, sk / n / "SKILL.md") for n in ("acme-a", "acme-b", "acme-c")]
        self.assertEqual(
            pointers, [routing.Pointer("acme", ["src/**/*.acme"], None, members)]
        )
        self.assertEqual(warnings, [])

    def test_repo_false_turns_place_pack_off(self):
        self.skill("acme-c", "Use for c")
        self.user({"packs": {"acme": {"skills": ["acme-c"]}}, "places": [self.PLACE]})
        write_json(self.repo / ".agents" / "skills.json", {"packs": {"acme": False}})
        self.assertEqual(routing.resolve_packs(self.repo, self.home), ([], []))

    def test_false_without_earlier_layer_does_nothing(self):
        self.user({"packs": {"acme": {"skills": ["acme-c"]}}})
        write_json(self.repo / ".agents" / "skills.json", {"packs": {"acme": False}})
        self.assertEqual(routing.resolve_packs(self.repo, self.home), ([], []))

    def test_undefined_pack_warns(self):
        self.user({})
        write_json(self.repo / ".agents" / "skills.json", {"packs": {"nope": ["*.x"]}})
        pointers, warnings = routing.resolve_packs(self.repo, self.home)
        self.assertEqual(pointers, [])
        self.assertEqual([w[0] for w in warnings], ["pack.undefined"])
        self.assertIn("nope", warnings[0][1])

    def test_member_missing_and_empty(self):
        self.user({"packs": {"acme": {"skills": ["gone"]}}, "places": [self.PLACE]})
        pointers, warnings = routing.resolve_packs(self.repo, self.home)
        self.assertEqual(pointers, [])
        self.assertEqual(
            [w[0] for w in warnings], ["pack.member_missing", "pack.empty"]
        )

    def test_repo_local_member_used_when_no_user_copy(self):
        local = self.skill("acme-l", "Local", root=self.repo / ".claude" / "skills")
        self.user({"packs": {"acme": {"skills": ["acme-l"]}}, "places": [self.PLACE]})
        pointers, _ = routing.resolve_packs(self.repo, self.home)
        self.assertEqual(pointers[0].members, [("acme-l", local)])

    def test_user_copy_wins_over_repo_copy(self):
        self.skill("acme-l", "Local", root=self.repo / ".claude" / "skills")
        home_copy = self.skill("acme-l", "Home")
        self.user({"packs": {"acme": {"skills": ["acme-*"]}}, "places": [self.PLACE]})
        pointers, _ = routing.resolve_packs(self.repo, self.home)
        self.assertIn(("acme-l", home_copy), pointers[0].members)

    def test_repo_pointer_is_never_a_member(self):
        self.skill("acme-c", "Use for c")
        self.skill("pack-acme", "Pointer", root=self.repo / ".claude" / "skills")
        self.user({"packs": {"acme": {"skills": ["*"]}}, "places": [self.PLACE]})
        pointers, _ = routing.resolve_packs(self.repo, self.home)
        self.assertNotIn("pack-acme", [m for m, _ in pointers[0].members])

    def test_installed_user_pack_skill_refused(self):
        (self.home / ".claude" / "skills" / "pack-x").mkdir()
        self.user({"packs": {"acme": {"skills": ["acme-c"]}}, "places": [self.PLACE]})
        with self.assertRaises(routing.LayerError) as ctx:
            routing.resolve_packs(self.repo, self.home)
        self.assertIn("pack-x", str(ctx.exception))

    def test_installed_user_pack_skill_refused_at_layer_load(self):
        (self.home / ".claude" / "skills" / "pack-x").mkdir()
        self.user({"packs": {"acme": {"skills": ["acme-c"]}}})
        with self.assertRaises(routing.LayerError) as ctx:
            routing.user_layer(self.home)
        self.assertIn("pack-x", str(ctx.exception))

    def test_installed_user_pack_skill_allowed_without_packs(self):
        (self.home / ".claude" / "skills" / "pack-x").mkdir()
        self.user({})
        self.assertIsNotNone(routing.user_layer(self.home))
        self.assertEqual(routing.resolve_packs(self.repo, self.home), ([], []))

    def test_unmatched_member_pattern_warns(self):
        self.skill("beta-a", "Use for a")
        self.user(
            {
                "packs": {"acme": {"skills": ["beta-*", "zeta-*"]}},
                "places": [self.PLACE],
            }
        )
        pointers, warnings = routing.resolve_packs(self.repo, self.home)
        self.assertEqual([m for m, _ in pointers[0].members], ["beta-a"])
        self.assertEqual([w[0] for w in warnings], ["pack.member_missing"])
        self.assertIn("zeta-*", warnings[0][1])

    def test_glob_list_in_user_layer_names_both_shapes(self):
        self.user({"packs": {"acme": ["src/**"]}})
        with self.assertRaises(routing.LayerError) as ctx:
            routing.user_layer(self.home)
        self.assertIn("list of globs", str(ctx.exception))

    def test_pattern_never_expands_to_pointer(self):
        got = routing.expand(
            {"*": "off", "pack-acme": "on"}, {"pack-acme", "pack-b", "x"}
        )
        self.assertEqual(got, {"pack-acme": "on", "x": "off"})

    def test_repo_states_include_unnamed_as_on(self):
        self.user({"skills": {"acme-*": "off"}})
        states = routing.repo_states(self.repo, self.home)
        self.assertEqual(states.get("acme-c"), "off")
        self.assertNotIn("x442-a", states)


class ToolsTests(Base):
    def test_tools_default_is_claude(self):
        self.user({"skills": {}})
        self.assertEqual(routing.user_layer(self.home).tools, ("claude",))

    def test_tools_reads_copilot(self):
        self.user({"tools": ["claude", "copilot"]})
        self.assertEqual(routing.user_layer(self.home).tools, ("claude", "copilot"))

    def test_tools_shape_refused(self):
        for bad in (
            "copilot",
            [],
            ["copilot"],
            ["claude", "acme"],
            ["claude", 1],
            {"claude": True},
        ):
            with self.subTest(bad=bad):
                self.user({"tools": bad})
                with self.assertRaisesRegex(routing.LayerError, "'tools' must") as ctx:
                    routing.user_layer(self.home)
                self.assertTrue(str(ctx.exception).startswith(str(self.home)))

    def test_tools_only_in_user(self):
        write_json(self.repo / ".agents" / "skills.json", {"tools": ["claude"]})
        with self.assertRaisesRegex(
            routing.LayerError, "'tools'.*not allowed in a repo layer"
        ):
            routing.cascade(self.repo, self.home)

    def test_repo_states_takes_installed(self):
        self.user({"skills": {"acme-*": "off"}})
        states = routing.repo_states(self.home, self.home, {"acme-only-copilot"})
        self.assertEqual(states, {"acme-only-copilot": "off"})


if __name__ == "__main__":
    unittest.main()
