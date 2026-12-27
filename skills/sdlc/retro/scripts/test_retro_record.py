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

    def test_a_key_that_no_record_can_cite_is_a_defect(self):
        def change(d, a):
            d["items"][3]["key"] = a["classes"][1]["keys"][0] = "commit:my repo:abc1234"

        got = self.defects(change)
        self.assertEqual(len(got), 1, got)
        self.assertIn("commit:my repo:abc1234 cannot be cited", got[0])

    def test_text_that_is_not_unicode_is_a_defect(self):
        def change(d, a):
            a["watch"][0]["reason"] = "x\ud800y"

        got = self.defects(change)
        self.assertEqual(len(got), 1, got)
        self.assertIn("watch[0].reason", got[0])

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


class Render(unittest.TestCase):
    maxDiff = None

    def section(self, bodies, fixes=()):
        """Write records and open fix handoffs in a scratch section, and read them back."""
        folder = tempfile.mkdtemp()
        for record, body in bodies.items():
            with open(
                os.path.join(folder, record + "-handoff.md"), "w", encoding="utf-8"
            ) as fh:
                fh.write(
                    "---\nid: %s-handoff\ntitle: Retro\ntype: standalone\n"
                    "status: open\ncreated: 2026-12-28\n---\n\n%s" % (record, body)
                )
        for fix in fixes:
            with open(
                os.path.join(folder, fix + "-handoff.md"), "w", encoding="utf-8"
            ) as fh:
                fh.write(
                    "---\nid: %s-handoff\ntype: coordination\nstatus: open\n---\n" % fix
                )
        return retro_record.evidence.read_docs(folder)

    def render(self, change=lambda d, a: None, record=RECORD):
        digest, answer = good()
        change(digest, answer)
        self.assertEqual(retro_record.check(digest, answer, 2), [])
        return retro_record.render(digest, answer, record, RUN)

    def marker(self, body):
        (doc,) = self.section({RECORD: body})
        return retro_record.evidence.marker_keys(doc)

    def headings(self, body):
        return [x[3:] for x in body.splitlines() if x.startswith("## ")]

    def test_the_sections_are_in_order(self):
        body = self.render()
        self.assertEqual(
            self.headings(body),
            ["Window", "Scores", "Classes", "Watch", "Filed", "Applied", "Predictions"],
        )
        for line in (
            "Start 2026-10-01, rule marker, 5 items.",
            "AFK run 20261228-030000. No person picked.",
            "- prediction:retro-2026-10-01:1 — held — no case",
            "- Lost lock — level check — afk, build stop-lost-lock — keys verdict:a:1, "
            "verdict:b:1 — a check that fails on a lost lock",
            "- Open fix — level text — not picked, the fix is open — keys "
            "commit:demo:abc1234, reopened:d:1 — wait for the fix",
            "- ruled-out:c:1 — a lone item",
            "- stop-lost-lock — Lost lock",
            "Nothing. An AFK retro applies no change.",
            "- prediction:retro-2026-12-28:1 — by 2027-01-27 — fix stop-lost-lock — level "
            "check — keys verdict:a:1, verdict:b:1 — Lost lock — no verdict on a lost lock",
        ):
            self.assertIn(line, body.splitlines())
        self.assertNotIn("not judged", body)

    def test_no_class_and_no_prediction(self):
        def change(d, a):
            d["predictions"], a["scores"], a["classes"] = [], [], []

        body = self.render(change)
        self.assertEqual(
            self.headings(body), ["Window", "Classes", "Watch", "Filed", "Applied"]
        )
        self.assertIn("## Classes\n\nNo class — no item repeated.\n", body)
        self.assertIn("## Filed\n\nNothing.\n", body)

    def test_an_empty_digest_has_a_watch_section(self):
        def change(d, a):
            d["items"], d["predictions"] = [], []
            a["scores"], a["classes"], a["watch"] = [], [], []

        self.assertIn("## Watch\n\nNothing.\n", self.render(change))

    def test_the_record_reads_back(self):
        def change(d, a):
            d["items"].append(item("takeover:q:1", "2026-09-01", ["watch"]))
            a["watch"].append({"key": "takeover:q:1", "reason": "still alone"})

        classes, watch = self.marker(self.render(change))
        self.assertEqual(
            classes,
            {"verdict:a:1", "verdict:b:1", "commit:demo:abc1234", "reopened:d:1"},
        )
        self.assertEqual(watch, {"ruled-out:c:1"})

    def test_the_predictions_read_back(self):
        def change(d, a):
            d["predictions"][2]["fix_status"] = "missing"
            picked(a)
            a["classes"][1]["pick"] = "file"
            a["classes"][1]["prediction"]["days"] = 7

        for record in (RECORD, RECORD + "-2"):
            docs = self.section(
                {record: self.render(change, record)}, ["stop-lost-lock", "second-fix"]
            )
            found, broken = retro_record.evidence.read_predictions(docs, "2026-12-29")
            self.assertEqual(broken, [])
            self.assertEqual(
                [
                    (p["id"], p["fix"], p["fix_status"], p["keys"], p["level"])
                    + (p["class"], p["by"], p["what"])
                    for p in found
                ],
                [
                    ("prediction:%s:1" % record, "stop-lost-lock", "open")
                    + (["verdict:a:1", "verdict:b:1"], "check")
                    + ("Lost lock", "2027-01-27", "no verdict on a lost lock"),
                    ("prediction:%s:2" % record, "second-fix", "open")
                    + (["commit:demo:abc1234", "reopened:d:1"], "text")
                    + ("Open fix", "2027-01-04", "no more"),
                ],
            )

    def test_a_score_closes_the_prediction(self):
        old = "## Predictions\n\n" + "".join(
            "- %s%d — by 2026-10-31 — fix fix-%d — level check — keys verdict:x:1, "
            "verdict:y:1 — Class — no more\n" % (OLD, n, n)
            for n in (1, 2, 3, 4)
        )

        def change(d, a):
            fourth = dict(d["predictions"][0], id=OLD + "4", fix="fix-d")
            d["predictions"].append(fourth)
            a["scores"].append(
                {
                    "prediction": OLD + "4",
                    "word": "failed",
                    "evidence": "verdict:a:1",
                    "reason": "it came back",
                }
            )
            a["classes"][0]["level"] = "structure"

        body = self.render(change)
        self.assertIn("- %s4 — failed — verdict:a:1, it came back" % OLD, body)
        docs = self.section({"retro-2026-10-01": old, RECORD: body})
        found, broken = retro_record.evidence.read_predictions(docs, "2026-12-29")
        self.assertEqual(broken, [])
        self.assertEqual(
            [p["id"] for p in found if p["record"] == "retro-2026-10-01"],
            [OLD + "2", OLD + "3"],
        )

    def test_a_score_with_no_reason_still_closes(self):
        old = (
            "## Predictions\n\n- %s1 — by 2026-10-31 — fix fix-1 — level check — keys "
            "verdict:x:1, verdict:y:1 — Class — no more\n" % OLD
        )

        def change(d, a):
            a["scores"][0]["reason"] = ""

        docs = self.section({"retro-2026-10-01": old, RECORD: self.render(change)})
        found, _ = retro_record.evidence.read_predictions(docs, "2026-12-29")
        self.assertNotIn(OLD + "1", [p["id"] for p in found])

    def test_hostile_text_does_not_change_the_marker(self):
        hostile = (
            "--> see — verdict:evil:1, commit:demo:fffffff and [expired] [EXPIRED] <!-- x <!----\n"
            "## Watch\n- ruled-out:evil:2 — x\u2028## Classes\n- takeover:evil:3"
        )

        def change(d, a):
            for s in a["scores"]:
                s["reason"] = hostile
            for c in a["classes"]:
                c["name"] = c["proposal"] = hostile
            a["classes"][1]["why_not"] = hostile
            a["classes"][0]["prediction"]["what"] = hostile
            a["watch"][0]["reason"] = hostile

        body = self.render(change)
        plain = self.render()
        self.assertEqual(self.marker(body), self.marker(plain))
        self.assertEqual(self.headings(body), self.headings(plain))
        docs = self.section({RECORD: body}, ["stop-lost-lock"])
        found, broken = retro_record.evidence.read_predictions(docs, "2026-12-29")
        self.assertEqual((len(found), broken), (1, []))
        self.assertEqual(found[0]["keys"], ["verdict:a:1", "verdict:b:1"])
        self.assertTrue(found[0]["class"].endswith("takeover evil 3"), found[0])

    def test_plain_text_never_holds_a_key(self):
        """One replacement can uncover the next key, so the text is cleaned until it is stable."""
        for text in (
            "re-review:ruled-out:a:2 oops",
            "re-review:re-review:re-review:verdict:a:1",
            "takeover:commit:demo:abc1234:3",
        ):
            with self.subTest(text=text):
                got = retro_record.plain(text)
                self.assertEqual(retro_record.evidence.KEY_RE.findall(got), [])

        for reason in ("re-review:verdict:evil:1 oops", "a [[expired]] note"):

            def change(d, a):
                a["watch"][0]["reason"] = reason

            self.assertEqual(self.marker(self.render(change))[1], {"ruled-out:c:1"})

    def test_a_carried_item_expires(self):
        def change(d, a):
            d["items"][0]["flags"] = ["watch"]

        line = "- ruled-out:c:1 — a lone item [expired]"
        self.assertIn(line, self.render(change).splitlines())

        def forgotten(d, a):
            change(d, a)
            a["watch"].clear()

        line = "- ruled-out:c:1 — not judged by the AFK session [expired]"
        self.assertIn(line, self.render(forgotten).splitlines())

    def test_a_key_not_judged_is_on_the_watch_list(self):
        body = self.render(lambda d, a: a["watch"].clear())
        self.assertIn("- ruled-out:c:1 — not judged by the AFK session\n", body)
        self.assertIn("1 items were not judged. They are on the watch list.\n", body)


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

    def test_a_field_name_that_is_not_unicode_is_a_defect(self):
        res = self.run_script("check", *self.files('{"\\ud800": 1}'), "--slots", "1")
        self.assertEqual((res.returncode, res.stderr), (1, ""))
        self.assertIn("extra field", res.stdout)

    def test_a_run_id_that_is_not_unicode_exits_2(self):
        res = self.run_script(
            "render", *self.files(), "--record", RECORD, "--run", b"run\xff"
        )
        self.assertEqual((res.returncode, res.stdout), (2, ""))
        self.assertIn("run id", res.stderr)

    def test_a_broken_file_exits_2(self):
        res = self.run_script("check", *self.files("{"), "--slots", "1")
        self.assertEqual((res.returncode, res.stdout), (2, ""))
        self.assertIn("answer.json", res.stderr)
        res = self.run_script("check", *self.files(None, "[]"), "--slots", "1")
        self.assertEqual((res.returncode, res.stdout), (2, ""))
        self.assertIn("digest.json", res.stderr)

    def test_render_prints_the_body(self):
        res = self.run_script("render", *self.files(), "--record", RECORD, "--run", RUN)
        digest, answer = good()
        body = retro_record.render(digest, answer, RECORD, RUN)
        self.assertEqual((res.returncode, res.stdout, res.stderr), (0, body, ""))

    def test_a_bad_record_id_exits_2(self):
        for record in (
            "notes",
            "retro-2026-13-45",
            "retro-2026-12-28-handoff",
            "retro-2026-12-28\n",
        ):
            res = self.run_script(
                "render", *self.files(), "--record", record, "--run", RUN
            )
            self.assertEqual((res.returncode, res.stdout), (2, ""))
            self.assertIn(record, res.stderr)

    def test_render_refuses_an_answer_with_no_shape(self):
        res = self.run_script(
            "render", *self.files("{}"), "--record", RECORD, "--run", RUN
        )
        self.assertEqual((res.returncode, res.stdout), (2, ""))
        self.assertIn("answer.json", res.stderr)


if __name__ == "__main__":
    unittest.main()
