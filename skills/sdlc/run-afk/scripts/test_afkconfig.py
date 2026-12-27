#!/usr/bin/env python3
"""Tests for afkconfig.py, against a fake home and fake repos.

Run: python3 -I test_afkconfig.py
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

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import afkconfig  # noqa: E402


def put(folder: Path, data) -> Path:
    """Write folder/.agents/afk.json from a dict, or from raw text."""
    path = folder / ".agents" / "afk.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data if isinstance(data, str) else json.dumps(data))
    return path


def git_init(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", str(folder)], check=True, capture_output=True)


class Cascade(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.home = self.root / "home"
        self.work = self.root / "work"
        self.repo = self.work / "repo"
        self.home.mkdir()
        self.repo.mkdir(parents=True)

    def load(self):
        return afkconfig.load(self.repo, self.home)

    def test_defaults_match_the_spec(self):
        c = self.load()
        self.assertEqual(c.session_stop, 80)
        self.assertEqual(c.session_on_reach, "wait")
        self.assertEqual(c.weekly_stop, 60)
        self.assertEqual(c.weekly_max_run, 15)
        self.assertEqual(c.hard_stop, 95)
        self.assertEqual(c.usd_per_session, 10)
        self.assertIsNone(c.usd_per_run)
        self.assertEqual(c.agents_per_session, 20)
        self.assertEqual(c.handoffs, 3)
        self.assertEqual(c.fix_rounds, 1)
        self.assertEqual(c.minutes_per_session, 180)
        self.assertEqual(c.hours, 10)
        self.assertEqual(c.run_branch, "wip/afk-{run}")
        self.assertEqual(c.protected, ("main", "master", "develop", "release/*"))
        self.assertEqual(
            c.judges, ("harness/**/grade*.py", "harness/**/evals/**", "**/verify-*.sh")
        )
        self.assertEqual(
            c.frozen,
            ("skills/sdlc/run-afk/**", "**/afk.json", ".claude/**", ".husky/**"),
        )
        self.assertEqual(
            c.models,
            {
                "build": afkconfig.Model("claude-sonnet-5-5", "high"),
                "review": afkconfig.Model("claude-opus-5-6", "high"),
                "retro": afkconfig.Model("claude-opus-5-6", "high"),
            },
        )
        self.assertIsNone(c.setup)
        self.assertIsNone(c.verify)
        self.assertEqual(c.sources, ())

    def test_home_layer_can_raise_a_default(self):
        put(self.home, {"limits": {"handoffs": 5}})
        self.assertEqual(self.load().handoffs, 5)

    def test_home_layer_replaces_protected(self):
        put(self.home, {"branches": {"protected": ["trunk"]}})
        self.assertEqual(self.load().protected, ("trunk",))

    def test_home_layer_is_the_user_layer_even_in_a_git_work_tree(self):
        git_init(self.home)
        put(
            self.home,
            {
                "limits": {"handoffs": 5},
                "models": {"build": {"model": "m1", "effort": "low"}},
            },
        )
        c = self.load()
        self.assertEqual(c.handoffs, 5)
        self.assertEqual(c.models["build"], afkconfig.Model("m1", "low"))
        self.assertEqual(c.models["review"], afkconfig.Model("claude-opus-5-6", "high"))

    def test_repo_layer_only_lowers(self):
        put(self.home, {"limits": {"handoffs": 5}})
        put(self.repo, {"limits": {"handoffs": 9}})
        self.assertEqual(self.load().handoffs, 5)
        put(self.repo, {"limits": {"handoffs": 2}})
        self.assertEqual(self.load().handoffs, 2)

    def test_repo_layer_lowers_every_number(self):
        put(
            self.repo,
            {
                "limits": {
                    "session": {"stopAtPercent": 50},
                    "weekly": {"stopAtPercent": 40, "maxRunPercent": 5},
                    "hardStopPercent": 70,
                    "usdPerSession": 2.5,
                    "usdPerRun": 8,
                    "agentsPerSession": 4,
                    "fixRounds": 0,
                    "minutesPerSession": 30,
                    "hours": 1.5,
                }
            },
        )
        c = self.load()
        self.assertEqual(
            (c.session_stop, c.weekly_stop, c.weekly_max_run, c.hard_stop),
            (50, 40, 5, 70),
        )
        self.assertEqual((c.usd_per_session, c.usd_per_run), (2.5, 8))
        self.assertEqual(
            (c.agents_per_session, c.fix_rounds, c.minutes_per_session, c.hours),
            (4, 0, 30, 1.5),
        )

    def test_repo_layer_can_cap_the_run_cost_only_downward(self):
        put(self.home, {"limits": {"usdPerRun": 20}})
        put(self.repo, {"limits": {"usdPerRun": 50}})
        self.assertEqual(self.load().usd_per_run, 20)
        put(self.repo, {"limits": {"usdPerRun": 5}})
        self.assertEqual(self.load().usd_per_run, 5)

    def test_a_null_cap_in_a_nearer_layer_changes_nothing(self):
        put(self.home, {"limits": {"usdPerRun": 20}})
        put(self.repo, {"limits": {"usdPerRun": None}})
        self.assertEqual(self.load().usd_per_run, 20)

    def test_a_null_cap_with_no_earlier_cap_stays_null(self):
        put(self.repo, {"limits": {"usdPerRun": None}})
        self.assertIsNone(self.load().usd_per_run)

    def test_run_branch_must_hold_the_run_placeholder(self):
        path = put(self.home, {"branches": {"run": "wip/afk-nightly"}})
        with self.assertRaises(afkconfig.ConfigError) as cm:
            self.load()
        self.assertIn(str(path), str(cm.exception))

    def test_repo_layer_adds_protected(self):
        put(self.repo, {"branches": {"protected": ["hotfix/*"]}})
        self.assertEqual(
            self.load().protected,
            ("main", "master", "develop", "release/*", "hotfix/*"),
        )

    def test_repo_layer_unions_judges_and_frozen(self):
        put(self.repo, {"judges": ["extra/**"], "frozen": ["docs/**"]})
        c = self.load()
        self.assertEqual(c.judges[-1], "extra/**")
        self.assertEqual(len(c.judges), 4)
        self.assertEqual(c.frozen[-1], "docs/**")
        self.assertEqual(len(c.frozen), 5)

    def test_repo_stop_beats_wait(self):
        put(self.repo, {"limits": {"session": {"onReach": "stop"}}})
        self.assertEqual(self.load().session_on_reach, "stop")

    def test_repo_cannot_loosen_stop_to_wait(self):
        put(self.home, {"limits": {"session": {"onReach": "stop"}}})
        put(self.repo, {"limits": {"session": {"onReach": "wait"}}})
        self.assertEqual(self.load().session_on_reach, "stop")

    def test_nearest_layer_sets_setup_and_verify(self):
        put(self.home, {"setup": "make home", "verify": "make check"})
        put(self.repo, {"setup": "make repo"})
        c = self.load()
        self.assertEqual(c.setup, "make repo")
        self.assertEqual(c.verify, "make check")

    def test_repo_layer_cannot_set_models(self):
        git_init(self.repo)
        path = put(self.repo, {"models": {"build": {"model": "x", "effort": "low"}}})
        with self.assertRaises(afkconfig.ConfigError) as cm:
            self.load()
        self.assertIn(str(path), str(cm.exception))

    def test_repo_layer_cannot_set_run_branch(self):
        git_init(self.repo)
        path = put(self.repo, {"branches": {"run": "wip/mine-{run}"}})
        with self.assertRaises(afkconfig.ConfigError) as cm:
            self.load()
        self.assertIn(str(path), str(cm.exception))

    def test_layer_outside_git_may_set_models_and_run_branch(self):
        put(
            self.work,
            {
                "models": {"build": {"model": "m2", "effort": "max"}},
                "branches": {"run": "wip/ws-{run}"},
            },
        )
        c = self.load()
        self.assertEqual(c.models["build"], afkconfig.Model("m2", "max"))
        self.assertEqual(c.run_branch, "wip/ws-{run}")

    def test_the_owner_may_turn_a_plugin_off_for_the_review(self):
        self.assertEqual(self.load().review_plugins_off, ())
        put(self.home, {"reviewPluginsOff": ["mem@acme"]})
        put(self.work, {"reviewPluginsOff": ["notes@acme", "mem@acme"]})
        self.assertEqual(self.load().review_plugins_off, ("mem@acme", "notes@acme"))

    def test_repo_layer_cannot_turn_a_plugin_off(self):
        # the plugin can be a guard, and a committed file could be planted
        git_init(self.repo)
        path = put(self.repo, {"reviewPluginsOff": ["guard@acme"]})
        with self.assertRaises(afkconfig.ConfigError) as cm:
            self.load()
        self.assertIn(str(path), str(cm.exception))
        self.assertIn("reviewPluginsOff", str(cm.exception))

    def test_a_git_that_cannot_answer_counts_as_a_work_tree(self):
        # "I could not tell" must not let a planted file turn a guard off
        put(self.work, {"reviewPluginsOff": ["guard@acme"]})
        self.assertEqual(self.load().review_plugins_off, ("guard@acme",))
        tools = self.root / "bin"
        tools.mkdir()
        with mock.patch.dict(os.environ, {"PATH": str(tools)}):
            with self.assertRaises(afkconfig.ConfigError):
                self.load()
            fake = tools / "git"
            fake.write_text(
                "#!/bin/sh\necho 'fatal: detected dubious ownership' >&2\nexit 128\n"
            )
            fake.chmod(0o755)
            with self.assertRaises(afkconfig.ConfigError):
                self.load()

    def test_sources_lists_the_files_read(self):
        a = put(self.home, {"limits": {"handoffs": 5}})
        b = put(self.repo, {"limits": {"handoffs": 2}})
        sources = [Path(s).resolve() for s in self.load().sources]
        self.assertEqual(sources, [a.resolve(), b.resolve()])

    def test_bad_values_are_refused(self):
        cases = {
            "percent 0": {"limits": {"session": {"stopAtPercent": 0}}},
            "percent 96": {"limits": {"hardStopPercent": 96}},
            "percent true": {"limits": {"weekly": {"stopAtPercent": True}}},
            "percent text": {"limits": {"weekly": {"maxRunPercent": "15"}}},
            "negative number": {"limits": {"handoffs": -1}},
            "zero handoffs": {"limits": {"handoffs": 0}},
            "bool count": {"limits": {"handoffs": True}},
            "negative usd": {"limits": {"usdPerSession": -1}},
            "negative hours": {"limits": {"hours": -2}},
            "bad onReach": {"limits": {"session": {"onReach": "sleep"}}},
            "unknown key": {"limits": {"colour": 1}},
            "unknown top key": {"surprise": True},
            "unknown nested key": {
                "limits": {"session": {"stopAtPercent": 50, "x": 1}}
            },
            "unknown model role": {"models": {"deploy": {"model": "a", "effort": "b"}}},
            "model without effort": {"models": {"build": {"model": "a"}}},
            "version 2": {"version": 2},
            "version true": {"version": True},
            "not json": "this is not json",
            "not an object": "[1, 2]",
            "nan": '{"limits": {"hours": NaN}}',
            "protected not a list": {"branches": {"protected": "main"}},
            "empty pattern": {"branches": {"protected": [""]}},
            "empty setup": {"setup": ""},
            "plugins not a list": {"reviewPluginsOff": "mem@acme"},
            "plugin without its marketplace": {"reviewPluginsOff": ["mem"]},
            "plugin without its name": {"reviewPluginsOff": ["@acme"]},
        }
        for label, data in cases.items():
            with self.subTest(label):
                put(self.home, data)
                with self.assertRaises(afkconfig.ConfigError):
                    self.load()

    def test_a_refusal_names_the_file(self):
        path = put(self.repo, {"limits": {"handoffs": -1}})
        with self.assertRaises(afkconfig.ConfigError) as cm:
            self.load()
        self.assertIn(str(path), str(cm.exception))

    def test_run_branch_must_not_be_protected(self):
        put(self.home, {"branches": {"run": "release/{run}"}})
        with self.assertRaises(afkconfig.ConfigError):
            self.load()

    def test_run_branch_must_not_match_a_pattern_a_repo_adds(self):
        put(self.repo, {"branches": {"protected": ["wip/*"]}})
        with self.assertRaises(afkconfig.ConfigError):
            self.load()

    def test_a_plain_run_branch_name_is_refused_when_protected(self):
        put(self.home, {"branches": {"run": "main"}})
        with self.assertRaises(afkconfig.ConfigError):
            self.load()


class Matches(unittest.TestCase):
    def test_matches_whole_branch_names(self):
        self.assertTrue(afkconfig.matches("main", ["main"]))
        self.assertTrue(afkconfig.matches("release/1.2", ["main", "release/*"]))
        self.assertTrue(afkconfig.matches("release/1.2/rc", ["release/*"]))
        self.assertFalse(afkconfig.matches("mainline", ["main"]))
        self.assertFalse(afkconfig.matches("wip/main", ["main"]))
        self.assertFalse(afkconfig.matches("main", []))

    def test_matching_is_case_sensitive(self):
        self.assertFalse(afkconfig.matches("Main", ["main"]))


if __name__ == "__main__":
    unittest.main()
