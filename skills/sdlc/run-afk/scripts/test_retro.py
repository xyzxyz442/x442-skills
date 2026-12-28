#!/usr/bin/env python3
"""Tests for retro.py: the skill lookup, the digest, the prompt and the check of an answer.

Every test works in a temporary folder, on a small board section and a small repository, with the
real scripts of the retro skill. No session starts.

Run: python3 -I test_retro.py
"""

from __future__ import annotations

import datetime
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import retro  # noqa: E402

SKILL = HERE.parents[1] / "retro"
DAY = datetime.date.today().isoformat()
RECORD = f"retro-{DAY}"
KEYS = ("ruled-out:job-a:1", "ruled-out:job-b:1")


def doc(id_: str, day: str = DAY) -> str:
    return (
        f"---\nid: {id_}-handoff\ntitle: {id_}\ntype: coordination\nstatus: open\n"
        f"created: {day}\nupdated: {day}\n---\n\n## Ruled out\n\n- a way — it failed — a.txt:1\n"
    )


def a_class(**over) -> dict:
    return {
        "name": "the same gap",
        "keys": list(KEYS),
        "level": "test",
        "skipped": "a structure change does not reach it",
        "proposal": "add a test",
        "fails_on": KEYS[0],
        "pick": "build",
        "why_not": "",
        "handoff": {
            "id": "close-the-gap",
            "title": "Close the gap",
            "context": "It came back twice.",
            "where": [{"path": "src/a.py", "what": "the gap"}],
            "verify": [{"name": "unit", "how": "run the tests"}],
        },
        "prediction": {"what": "no new gap", "days": 30},
        **over,
    }


def handoff(**over) -> dict:
    return {**a_class()["handoff"], **over}


def an_answer(*classes: dict) -> dict:
    return {"scores": [], "classes": list(classes), "watch": []}


def same(id_: str) -> str:
    return id_


class Case(unittest.TestCase):
    def setUp(self):
        # Not removed on purpose: the OS reaps the temporary folder.
        self.root = Path(os.path.realpath(tempfile.mkdtemp()))
        env = {
            k: v
            for k, v in os.environ.items()
            if not (k.startswith("HANDOFF_") or k.startswith("GIT_"))
        }
        env.update(
            HOME=str(self.root),
            GIT_CONFIG_GLOBAL="/dev/null",
            GIT_CONFIG_SYSTEM="/dev/null",
        )
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.section = self.root / "section"
        self.section.mkdir()
        for id_ in ("job-a", "job-b", "secret-job", "this-run"):
            (self.section / f"{id_}-handoff.md").write_text(doc(id_))
        self.repo = self.root / "acme-api"
        self.repo.mkdir()
        for args in (
            ("init", "-q", "-b", "main"),
            ("-c", "user.name=T", "-c", "user.email=t@example.com")
            + ("commit", "-q", "--allow-empty", "-m", "fix(bug): one"),
        ):
            subprocess.run(["git", "-C", str(self.repo), *args], check=True)
        self.folder = self.root / "run" / "retro"
        self.retro = retro.Retro(SKILL, self.folder)

    def digest(self, *exclude: str) -> dict:
        return self.retro.digest(self.section, self.repo, exclude)


class Lookup(Case):
    def test_another_retro_skill_is_not_used(self):
        skills = self.root / "skills"
        (skills / "retro").mkdir(parents=True)
        (skills / "retro" / "SKILL.md").write_text("another skill\n")
        copied = skills / "x442-run-afk"
        copied.mkdir()
        self.assertIsNone(retro.find_skill(copied))
        copied.rmdir()
        copied.symlink_to(HERE.parent)
        self.assertEqual(retro.find_skill(copied), SKILL)

    def test_the_prefixed_folder_comes_first(self):
        skills = self.root / "skills"
        for name in ("retro", "x442-retro"):
            (skills / name / "scripts").mkdir(parents=True)
            (skills / name / "scripts" / "retro_record.py").write_text("")
        (skills / "x442-run-afk").mkdir()
        self.assertEqual(
            retro.find_skill(skills / "x442-run-afk"), skills / "x442-retro"
        )


class Digest(Case):
    def test_the_digest_leaves_out_this_run_and_restricted_docs(self):
        got = self.digest("secret-job-handoff", "this-run-handoff")
        keys = {i["key"] for i in got["items"]}
        self.assertEqual({k for k in keys if k.startswith("ruled-out:")}, set(KEYS))
        self.assertTrue(any(k.startswith("commit:acme-api:") for k in keys), keys)
        file = self.folder / "digest.json"
        self.assertEqual(json.loads(file.read_text()), got)
        self.assertEqual(stat.S_IMODE(file.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.folder.stat().st_mode), 0o700)

    def test_a_failing_script_is_a_retro_error(self):
        with self.assertRaises(retro.RetroError):
            self.retro.digest(self.root / "none", self.repo, ())
        for body in (
            "print('no json')",
            "print('[]')",
            "raise SystemExit(1)",
            "import time; time.sleep(60)",
        ):
            with self.subTest(body):
                skill = self.root / "stub"
                (skill / "scripts").mkdir(parents=True, exist_ok=True)
                for name in ("retro-evidence.py", "retro_record.py"):
                    (skill / "scripts" / name).write_text(body + "\n")
                stub = retro.Retro(skill, self.folder)
                with mock.patch.object(retro, "TIMEOUT", 1.0):
                    with self.assertRaises(retro.RetroError):
                        stub.digest(self.section, self.repo, ())
                    with self.assertRaises(retro.RetroError):
                        stub.schema()
                    if "print" not in body:
                        # Python itself exits 1 on a crash, so 1 with no defect is no answer
                        with self.assertRaises(retro.RetroError):
                            stub.check(an_answer(), 3)

    def test_a_script_sees_no_board_variable(self):
        skill = self.root / "stub"
        (skill / "scripts").mkdir(parents=True)
        (skill / "scripts" / "retro_record.py").write_text(
            "import json, os\n"
            "print(json.dumps({'n': [k for k in os.environ if k.startswith('HANDOFF_')]}))\n"
        )
        with mock.patch.dict(os.environ, {"HANDOFF_BOARD_PATH": "x"}):
            self.assertEqual(retro.Retro(skill, self.folder).schema(), {"n": []})


class Prompt(Case):
    def test_the_prompt_names_the_files_and_the_slots(self):
        text = self.retro.prompt(2, ("scripts/ci.sh", ".github/**"))
        order = [
            str(SKILL / "SKILL.md"),
            str(SKILL / "references" / "afk-mode.md"),
            str(self.folder / "digest.json"),
            "2",
            "scripts/ci.sh, .github/**",
            "Change no file",
        ]
        at = [text.find(word) for word in order]
        self.assertNotIn(-1, at)
        self.assertEqual(
            [at[i] for i in (0, 1, 2, 4, 5)], sorted(at[i] for i in (0, 1, 2, 4, 5))
        )
        for path in order[:2]:
            self.assertTrue(Path(path).is_file(), path)


class Answer(Case):
    def setUp(self):
        super().setUp()
        self.digest("secret-job", "this-run")

    def picks(self, answer: dict, frozen=(), free=same) -> tuple:
        self.assertEqual(self.retro.check(answer, 3), [])
        return self.retro.picks(answer, tuple(frozen), free)

    def test_a_defect_comes_back_as_text(self):
        bad = an_answer(a_class(keys=[KEYS[0], KEYS[1], "ruled-out:nobody:9"]))
        found = self.retro.check(bad, 3)
        self.assertEqual(len(found), 1)
        self.assertIn("ruled-out:nobody:9", found[0])
        self.assertEqual(self.retro.check(an_answer(a_class()), 3), [])

    def test_too_many_picks_for_the_slots_is_a_defect(self):
        self.assertEqual(len(self.retro.check(an_answer(a_class()), 0)), 1)

    def test_a_pick_holds_the_handoff_and_its_class(self):
        (pick,) = self.picks(an_answer(a_class()))
        self.assertEqual(
            (pick.id, pick.title, pick.context, pick.cls, pick.build),
            ("close-the-gap", "Close the gap", "It came back twice.", "the same gap")
            + (True,),
        )
        self.assertEqual(pick.where, (("src/a.py", "the gap"),))
        self.assertEqual(pick.verify, (("unit", "run the tests"),))
        self.assertEqual(pick.keys, KEYS)

    def test_a_class_with_no_pick_gives_none(self):
        none = a_class(pick="none", why_not="rare", handoff=None, prediction=None)
        self.assertEqual(self.picks(an_answer(none)), ())
        self.assertEqual(self.picks(an_answer()), ())
        self.assertIn("No class", self.retro.record(RECORD, "run-1"))

    def test_a_frozen_path_is_filed_and_not_built(self):
        frozen = ("scripts/ci.sh", ".github/**")
        for path in (
            "scripts/ci.sh",
            "./scripts//ci.sh",
            "scripts/ci.sh:12",
            "scripts/ci.sh:12-40",
            ".github/workflows/x.yml",
            ".github/",
            "scripts",
            # what a model writes in place of a plain path
            "`scripts/ci.sh`",
            '"scripts/ci.sh"',
            "the gate (scripts/ci.sh)",
            "Scripts/CI.sh",
            "scripts\\ci.sh",
            "scripts/*.sh",
            "scripts/c?.sh",
            "scripts/[c]i.sh",
            ".",
        ):
            with self.subTest(path):
                h = handoff(
                    where=[
                        {"path": "src/a.py", "what": "x"},
                        {"path": path, "what": "y"},
                    ]
                )
                (pick,) = self.picks(an_answer(a_class(handoff=h)), frozen)
                self.assertFalse(pick.build)
                self.assertIn(
                    "afk, file close-the-gap", self.retro.record(RECORD, "run-1")
                )
        (pick,) = self.picks(an_answer(a_class()), frozen)
        self.assertTrue(pick.build)

    def test_a_plain_path_near_a_frozen_one_is_built(self):
        for path in ("scripts/ci.sh.md", "`src/a.py`", "src/a.py:3", "script"):
            with self.subTest(path):
                h = handoff(where=[{"path": path, "what": "x"}])
                (pick,) = self.picks(an_answer(a_class(handoff=h)), ("scripts/ci.sh",))
                self.assertTrue(pick.build)

    def test_a_record_holds_no_control_character(self):
        bad = a_class(name="a gap\x1b[2K\x1b[1A\x00", proposal="a test\x07\x9b")
        self.picks(an_answer(bad))
        record = self.retro.record(RECORD, "run-1")
        self.assertIn("a gap", record)
        self.assertEqual([c for c in "\x1b\x00\x07\x9b" if c in record], [])

    def test_a_filed_pick_stays_filed(self):
        (pick,) = self.picks(an_answer(a_class(pick="file")))
        self.assertFalse(pick.build)

    def test_a_taken_id_changes_in_the_pick_and_the_record(self):
        (pick,) = self.picks(an_answer(a_class()), free=lambda id_: f"{id_}-2")
        self.assertEqual(pick.id, "close-the-gap-2")
        record = self.retro.record(RECORD, "run-1")
        filed = record.split("## Filed")[1].split("## ")[0]
        predicted = record.split("## Predictions")[1]
        self.assertIn("- close-the-gap-2 — ", filed)
        self.assertIn("fix close-the-gap-2 — ", predicted)
        self.assertNotIn("close-the-gap —", record)

    def test_two_picks_never_get_one_id(self):
        self.digest()  # four docs, so two classes with two cases each
        first = a_class()
        second = a_class(
            keys=["ruled-out:secret-job:1", "ruled-out:this-run:1"],
            fails_on="ruled-out:this-run:1",
            handoff=handoff(id="close-the-gap-2"),
        )
        taken = {"close-the-gap"}

        def free(id_: str) -> str:
            n, got = 1, id_
            while got in taken:
                n += 1
                got = f"{id_}-{n}"
            return got

        got = [p.id for p in self.picks(an_answer(first, second), free=free)]
        self.assertEqual(len(set(got)), 2, got)
        self.assertNotIn("close-the-gap", got)


if __name__ == "__main__":
    unittest.main()
