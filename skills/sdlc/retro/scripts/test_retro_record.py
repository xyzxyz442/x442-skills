#!/usr/bin/env python3
"""Tests for retro_record.py. Run them as `python3 -I test_retro_record.py`.

Offline, with no LLM call. `good()` is one digest and one answer that fits it. Each test changes one
thing, so a defect that a rule reports comes from that change.
"""

import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import retro_record  # noqa: E402

RUN = "20261228-030000"
RECORD = "retro-2026-12-28"
OLD = "prediction:retro-2026-10-01:"


def item(key, date, flags=()):
    return {
        "key": key,
        "kind": key.split(":")[0],
        "date": date,
        "source": "a source",
        "text": "a text",
        "flags": list(flags),
    }


def prediction(n, fix, status, done, due, level, keys, name, word):
    return {
        "id": OLD + str(n),
        "record": "retro-2026-10-01",
        "by": "2026-10-31",
        "fix": fix,
        "fix_status": status,
        "fix_done": done,
        "due": due,
        "level": level,
        "keys": keys,
        "class": name,
        "what": "no more",
        "word": word,
    }


def good():
    digest = {
        "window": {
            "start": "2026-10-01",
            "rule": "marker",
            "marker": "retro-2026-10-01",
            "bundle": None,
        },
        "items": [
            item("ruled-out:c:1", "2026-11-10"),
            item("verdict:a:1", "2026-11-20"),
            item("verdict:b:1", "2026-11-21"),
            item("commit:demo:abc1234", "2026-11-22"),
            item("reopened:d:1", "2026-11-23", ["returned"]),
        ],
        "predictions": [
            prediction(
                1,
                "fix-a",
                "done",
                "2026-10-02",
                "2026-11-01",
                "check",
                ["verdict:x:1", "verdict:y:1"],
                "Stale cache",
                "held",
            ),
            prediction(
                2,
                "fix-b",
                "done",
                "2026-12-15",
                "2027-01-14",
                "hook",
                ["verdict:z:1", "verdict:w:1"],
                "Bad path",
                "too early",
            ),
            prediction(
                3,
                "fix-c",
                "open",
                None,
                None,
                "test",
                ["reopened:d:1", "ruled-out:e:1"],
                "Open fix",
                "not merged",
            ),
        ],
        "skipped": [],
    }
    answer = {
        "scores": [
            {
                "prediction": OLD + "1",
                "word": "held",
                "evidence": "",
                "reason": "no case",
            },
            {
                "prediction": OLD + "2",
                "word": "too early",
                "evidence": "",
                "reason": "time is left",
            },
            {
                "prediction": OLD + "3",
                "word": "not merged",
                "evidence": "",
                "reason": "the fix is open",
            },
        ],
        "classes": [
            {
                "name": "Lost lock",
                "keys": ["verdict:a:1", "verdict:b:1"],
                "level": "check",
                "skipped": "structure needs a rewrite",
                "proposal": "a check that fails on a lost lock",
                "fails_on": "verdict:a:1",
                "pick": "build",
                "why_not": "",
                "handoff": {
                    "id": "stop-lost-lock",
                    "title": "Stop a lost lock",
                    "context": "Two reviews found a lost lock.",
                    "where": [{"path": "src/lock.py", "what": "the release path"}],
                    "verify": [
                        {"name": "lost", "how": "the check fails on the old code"}
                    ],
                },
                "prediction": {"what": "no verdict on a lost lock", "days": 30},
            },
            {
                "name": "Open fix",
                "keys": ["commit:demo:abc1234", "reopened:d:1"],
                "level": "text",
                "skipped": "no check can see it",
                "proposal": "wait for the fix",
                "fails_on": "",
                "pick": "none",
                "why_not": "the fix is open",
                "handoff": None,
                "prediction": None,
            },
        ],
        "watch": [{"key": "ruled-out:c:1", "reason": "a lone item"}],
    }
    return digest, answer


def picked(answer, name="second-fix"):
    """Turn the second class into a pick, with a handoff of its own."""
    first, second = answer["classes"]
    second.update(pick="build", why_not="", prediction={"what": "no more", "days": 30})
    second["handoff"] = copy.deepcopy(first["handoff"])
    second["handoff"]["id"] = name


class Check(unittest.TestCase):
    maxDiff = None

    def defects(self, change=lambda d, a: None, slots=2):
        digest, answer = good()
        change(digest, answer)
        return retro_record.check(digest, answer, slots)

    def test_a_good_answer_has_no_defect(self):
        self.assertEqual(self.defects(), [])

    def test_no_class_is_a_good_answer(self):
        def change(d, a):
            a["classes"] = []
            a["watch"] = [{"key": i["key"], "reason": "alone"} for i in d["items"]]

        self.assertEqual(self.defects(change, slots=0), [])

    def test_a_key_not_judged_is_no_defect(self):
        self.assertEqual(self.defects(lambda d, a: a["watch"].clear()), [])

    def test_each_rule_has_one_defect(self):
        def put(path, value):
            def change(d, a):
                at = a
                for part in path[:-1]:
                    at = at[part]
                at[path[-1]] = value

            return change

        one, two = ("classes", 0), ("classes", 1)

        def failed(d, a, n=0, key="verdict:a:1", level="structure"):
            a["scores"][n].update(word="failed", evidence=key)
            a["classes"][0]["level"] = level

        def second_pick(d, a):
            d["predictions"][2]["keys"] = ["ruled-out:e:1"]
            picked(a)

        def same_id(d, a):
            second_pick(d, a)
            a["classes"][1]["handoff"]["id"] = "stop-lost-lock"

        def two_boxes(d, a):
            boxes = a["classes"][0]["handoff"]["verify"]
            boxes.append(dict(boxes[0]))

        def failed_in_flight(d, a):
            d["predictions"][0].update(fix_done="2026-11-20")
            failed(d, a)

        def failed_not_in_a_class(d, a):
            a["scores"][0].update(word="failed", evidence="ruled-out:c:1")

        cases = [
            # rule, what the defect names, what it says, the change, the free slots
            (1, "answer", "is missing", lambda d, a: a.pop("watch"), 2),
            (1, "classes[0].level", "is not one of", put(one + ("level",), "rule"), 2),
            (1, "answer", "extra field notes", put(("notes",), "x"), 2),
            (1, "classes[0].keys[1]", "is not a string", put(one + ("keys", 1), 7), 2),
            (
                1,
                "classes[0].prediction.days",
                "integer",
                put(one + ("prediction", "days"), True),
                2,
            ),
            (
                1,
                "classes[0].prediction.days",
                "7 to 180",
                put(one + ("prediction", "days"), 181),
                2,
            ),
            (
                1,
                "classes[0].prediction.days",
                "7 to 180",
                put(one + ("prediction", "days"), 6),
                2,
            ),
            (2, OLD + "3", "no score", lambda d, a: a["scores"].pop(), 2),
            (
                2,
                OLD + "1",
                "two scores",
                lambda d, a: a["scores"].append(dict(a["scores"][0])),
                2,
            ),
            (
                2,
                OLD + "9",
                "not an open prediction",
                lambda d, a: a["scores"].append(
                    dict(a["scores"][0], prediction=OLD + "9")
                ),
                2,
            ),
            (3, OLD + "2", "is too early", put(("scores", 1, "word"), "held"), 2),
            (
                3,
                OLD + "2",
                "only for the word failed",
                put(("scores", 1, "evidence"), "verdict:a:1"),
                2,
            ),
            (4, OLD + "3", "is not done", lambda d, a: failed(d, a, 2), 2),
            (4, OLD + "1", "not after", failed_in_flight, 2),
            (
                4,
                OLD + "1",
                "not in the digest",
                lambda d, a: failed(d, a, 0, "verdict:q:1"),
                2,
            ),
            (
                5,
                "verdict:q:1",
                "not in the digest",
                lambda d, a: a["classes"][0]["keys"].append("verdict:q:1"),
                2,
            ),
            (
                5,
                "verdict:a:1",
                "two places",
                lambda d, a: a["watch"].append({"key": "verdict:a:1", "reason": "x"}),
                2,
            ),
            (
                5,
                "verdict:q:1",
                "not in the digest",
                lambda d, a: a["watch"].append({"key": "verdict:q:1", "reason": "x"}),
                2,
            ),
            (
                6,
                "Lost lock",
                "two cases",
                lambda d, a: a["classes"][0]["keys"].pop(),
                2,
            ),
            (7, "picks", "free slots", lambda d, a: None, 0),
            (7, "picks", "free slots", second_pick, 1),
            (8, "Lost lock", "context", put(one + ("handoff", "context"), " "), 2),
            (8, "Lost lock", "where", put(one + ("handoff", "where"), []), 2),
            (8, "Lost lock", "verify", put(one + ("handoff", "verify"), []), 2),
            (8, "Lost lock", "title", put(one + ("handoff", "title"), ""), 2),
            (8, "Lost lock", "no handoff", put(one + ("handoff",), None), 2),
            (8, "Lost lock", "no prediction", put(one + ("prediction",), None), 2),
            (8, "Lost lock", "prediction", put(one + ("prediction", "what"), "\n"), 2),
            (8, "classes[0]", "no name", put(one + ("name",), " "), 2),
            (8, "Lost lock", "proposal", put(one + ("proposal",), ""), 2),
            (8, "Open fix", "why_not", put(two + ("why_not",), ""), 2),
            (
                8,
                "Open fix",
                "not picked",
                put(two + ("prediction",), {"what": "x", "days": 30}),
                2,
            ),
            (
                9,
                "Stop_Lock",
                "kebab-case",
                put(one + ("handoff", "id"), "Stop_Lock"),
                2,
            ),
            (
                9,
                "stop-handoff",
                "-handoff",
                put(one + ("handoff", "id"), "stop-handoff"),
                2,
            ),
            (9, "stop-lost-lock", "two picks", same_id, 2),
            (
                10,
                "/etc/x",
                "inside the repository",
                put(one + ("handoff", "where", 0, "path"), "/etc/x"),
                2,
            ),
            (
                10,
                "a/../../x",
                "inside the repository",
                put(one + ("handoff", "where", 0, "path"), "a/../../x"),
                2,
            ),
            (
                10,
                "~/x",
                "inside the repository",
                put(one + ("handoff", "where", 0, "path"), "~/x"),
                2,
            ),
            (
                11,
                "Lost Box",
                "kebab-case",
                put(one + ("handoff", "verify", 0, "name"), "Lost Box"),
                2,
            ),
            (11, "lost", "two boxes", two_boxes, 2),
            (12, "Lost lock", "fails_on", put(one + ("fails_on",), ""), 2),
            (12, "Lost lock", "fails_on", put(one + ("fails_on",), "ruled-out:c:1"), 2),
            (13, "fix-c", "Open fix", lambda d, a: picked(a), 2),
            (14, "Lost lock", "higher", lambda d, a: failed(d, a, level="check"), 2),
            (15, "ruled-out:c:1", "in no class", failed_not_in_a_class, 2),
        ]
        self.assertEqual({c[0] for c in cases}, set(range(1, 16)))
        for rule, names, says, change, slots in cases:
            with self.subTest(rule=rule, names=names, says=says):
                got = self.defects(change, slots)
                self.assertEqual(len(got), 1, got)
                self.assertIn(names, got[0])
                self.assertIn(says, got[0])

    def test_a_fix_in_flight_is_not_picked_again(self):
        got = self.defects(lambda d, a: picked(a))
        self.assertEqual(len(got), 1, got)
        self.assertIn("fix-c", got[0])

        def blocked(d, a):
            d["predictions"][2]["fix_status"] = "blocked"
            picked(a)

        self.assertEqual(len(self.defects(blocked)), 1)

        def gone(d, a):
            d["predictions"][2]["fix_status"] = "missing"
            picked(a)

        self.assertEqual(self.defects(gone), [])

    def test_a_failed_fix_goes_up_one_level(self):
        def change(before, now):
            def do(d, a):
                d["predictions"][0]["level"] = before
                a["scores"][0].update(word="failed", evidence="verdict:a:1")
                a["classes"][0]["level"] = now

            return do

        self.assertEqual(len(self.defects(change("check", "hook"))), 1)
        self.assertEqual(self.defects(change("check", "structure")), [])
        self.assertEqual(self.defects(change("structure", "structure")), [])

    def test_one_case_is_one_doc_or_one_commit(self):
        def keys(first, second):
            def do(d, a):
                d["items"] += [item(first, "2026-11-20"), item(second, "2026-11-20")]
                a["classes"][0].update(keys=[first, second], fails_on=first)

            return do

        one_doc = keys("verdict:q:1", "re-review:q")
        self.assertEqual(len(self.defects(one_doc)), 1)
        commits = keys("commit:demo:aaaaaaa", "commit:demo:bbbbbbb")
        self.assertEqual(self.defects(commits), [])

    def test_the_schema_lists_every_property(self):
        seen = []

        def walk(node):
            if isinstance(node, dict):
                if node.get("type") == "object":
                    seen.append(node)
                    self.assertEqual(node["required"], list(node["properties"]))
                    self.assertIs(node["additionalProperties"], False)
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for value in node:
                    walk(value)

        walk(retro_record.SCHEMA)
        self.assertEqual(len(seen), 8)


class Command(unittest.TestCase):
    def run_script(self, *args):
        return subprocess.run(
            [sys.executable, "-I", os.path.join(HERE, "retro_record.py"), *args],
            capture_output=True,
            text=True,
            check=False,
        )

    def files(self, answer=None, digest=None):
        folder = tempfile.mkdtemp()
        good_digest, good_answer = good()
        paths = []
        for name, value, default in (
            ("digest.json", digest, good_digest),
            ("answer.json", answer, good_answer),
        ):
            path = os.path.join(folder, name)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(value if value is not None else json.dumps(default))
            paths.append(path)
        return ["--digest", paths[0], "--answer", paths[1]]

    def test_schema_prints_the_schema(self):
        res = self.run_script("schema")
        self.assertEqual(json.loads(res.stdout), retro_record.SCHEMA)

    def test_check_exits_0_with_no_output(self):
        res = self.run_script("check", *self.files(), "--slots", "1")
        self.assertEqual((res.returncode, res.stdout, res.stderr), (0, "", ""))

    def test_check_exits_1_and_prints_defects(self):
        _, answer = good()
        answer["classes"][0]["name"] = "Lost\nlock"
        answer["classes"][0]["fails_on"] = ""
        res = self.run_script("check", *self.files(json.dumps(answer)), "--slots", "0")
        self.assertEqual((res.returncode, res.stderr), (1, ""))
        self.assertEqual(len(res.stdout.splitlines()), 2, res.stdout)

    def test_a_broken_file_exits_2(self):
        res = self.run_script("check", *self.files("{"), "--slots", "1")
        self.assertEqual((res.returncode, res.stdout), (2, ""))
        self.assertIn("answer.json", res.stderr)
        res = self.run_script("check", *self.files(None, "[]"), "--slots", "1")
        self.assertEqual((res.returncode, res.stdout), (2, ""))
        self.assertIn("digest.json", res.stderr)


if __name__ == "__main__":
    unittest.main()
