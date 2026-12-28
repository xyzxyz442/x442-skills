#!/usr/bin/env python3
"""Tests for report.py: the words, the ledger, the medians and the report text.

Run: python3 -I test_report.py
"""

from __future__ import annotations

import dataclasses
import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import report  # noqa: E402
from board import BriefResult  # noqa: E402


def good() -> report.Outcome:
    """An outcome that earns PASS. Each test breaks one field."""
    return report.Outcome(
        id="job-handoff",
        title="Job",
        branch="feature/job-handoff",
        end="ok",
        commits=2,
        verify_rc=0,
        result=BriefResult("done", "unit: ran it", ()),
        missing_boxes=(),
        touched=(),
        blocked_by=None,
        denials=(),
        verdict="ship",
    )


def changed(**fields) -> report.Outcome:
    return dataclasses.replace(good(), **fields)


class Words(unittest.TestCase):
    def test_word(self):
        cases = {
            "blocked by a dependency": (
                changed(blocked_by="waits on a-handoff"),
                report.BLOCKED,
            ),
            "a result that says blocked": (
                changed(result=BriefResult("blocked", "x", ())),
                report.BLOCKED,
            ),
            "blocked wins over a session error": (
                changed(end="error", result=BriefResult("blocked", "x", ())),
                report.BLOCKED,
            ),
            "the session ended on an error": (changed(end="error"), report.GAP),
            "the session timed out": (changed(end="timeout"), report.GAP),
            "no session ran": (changed(end=None), report.GAP),
            "no commit": (changed(commits=0), report.GAP),
            "no result": (changed(result=None), report.GAP),
            "verify is red": (changed(verify_rc=1), report.ISSUES),
            "verify did not run": (changed(verify_rc=None), report.ISSUES),
            "verify is red and nothing was reviewed": (
                changed(verify_rc=1, verdict=None),
                report.ISSUES,
            ),
            "no usable verdict": (changed(verdict=None), report.GAP),
            "no usable verdict wins over an open call": (
                changed(
                    verdict=None,
                    result=BriefResult("done", "x", ("A or B? — A — low",)),
                ),
                report.GAP,
            ),
            "the review says rework": (changed(verdict="rework"), report.BLOCKED),
            "the review says reject": (changed(verdict="reject"), report.BLOCKED),
            "the review still says fix": (changed(verdict="fix"), report.ISSUES),
            "the work cannot be merged": (
                changed(unmergeable="the run branch moved"),
                report.ISSUES,
            ),
            "a word that no review gives": (changed(verdict="maybe"), report.GAP),
            "an open call": (
                changed(result=BriefResult("done", "x", ("A or B? — A — low",))),
                report.ISSUES,
            ),
            "partial": (
                changed(result=BriefResult("partial", "x", ())),
                report.ISSUES,
            ),
            "a missing box": (changed(missing_boxes=("live",)), report.ISSUES),
            "a judge or a frozen path": (
                changed(touched=("harness/x/grade.py",)),
                report.ISSUES,
            ),
            "a denied call alone": (
                changed(denials=("Bash git",)),
                report.PASS,
            ),
            "everything is in order": (good(), report.PASS),
        }
        for name, (outcome, expected) in cases.items():
            with self.subTest(name):
                got, why = report.word(outcome)
                self.assertEqual(got, expected, why)
                self.assertTrue(why)
                self.assertNotIn("\n", why)

    def test_the_first_row_of_the_table_wins(self):
        # a red verify and an open call: the order of the table gives the verify reason
        o = changed(verify_rc=2, result=BriefResult("partial", "x", ("one — A — low",)))
        self.assertEqual(report.word(o), (report.ISSUES, "verify exited 2"))
        # no commit and a red verify: GAP comes before ISSUES
        self.assertEqual(report.word(changed(commits=0, verify_rc=1))[0], report.GAP)

    def test_done_without_a_commit_is_gap(self):
        got, why = report.word(changed(commits=0))
        self.assertEqual(got, report.GAP)
        self.assertIn("commit", why)

    def test_done_without_its_brief_copy_is_gap(self):
        got, why = report.word(changed(result=None))
        self.assertEqual(got, report.GAP)
        self.assertIn("result", why)

    def test_the_reason_of_a_void_review_is_shown(self):
        o = changed(verdict=None, review_gap="the review changed the worktree")
        self.assertEqual(report.word(o)[1], "the review changed the worktree")

    def test_a_long_list_in_a_reason_is_cut(self):
        _, why = report.word(changed(touched=tuple(f"p{i}" for i in range(9))))
        self.assertIn("p0", why)
        self.assertNotIn("p8", why)
        self.assertIn("6 more", why)


class Limits(unittest.TestCase):
    def use(self, model, week, session=(10.0, 14.0)) -> dict:
        ends = [{"session": s, "weekly": w} for s, w in zip(session, week)]
        return {"model": model, "before": ends[0], "after": ends[1]}

    def test_each_model_gets_its_own_week_numbers(self):
        text = report._limits(
            [
                self.use("claude-sonnet-5-5", (20.0, 21.0)),
                self.use("claude-opus-5-6", (50.0, 52.0), (14.0, 15.0)),
                self.use("claude-sonnet-5-5", (21.0, 23.0), (15.0, 18.0)),
            ]
        )
        self.assertEqual(
            text,
            "Limits: session 10 -> 18 %, week 20 -> 23 % (claude-sonnet-5-5), "
            "week 50 -> 52 % (claude-opus-5-6)",
        )

    def test_one_model_needs_no_name(self):
        text = report._limits([self.use("claude-sonnet-5-5", (20.0, 21.0))])
        self.assertEqual(text, "Limits: session 10 -> 14 %, week 20 -> 21 %")


class Ledgers(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(os.path.realpath(tmp.name))

    def test_events_come_back_in_order(self):
        ledger = report.Ledger(self.tmp / "ledger.jsonl")
        ledger.add({"kind": "start", "run": "r"})
        ledger.add({"kind": "end", "text": "naïve — ok"})
        self.assertEqual(
            [e["kind"] for e in ledger.events()],
            ["start", "end"],
        )
        self.assertEqual(ledger.events()[1]["text"], "naïve — ok")

    def test_the_file_is_private_and_each_line_is_on_disk(self):
        path = self.tmp / "ledger.jsonl"
        report.Ledger(path).add({"kind": "start"})
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        # read through another handle at once: the line is there without a close of the ledger
        self.assertEqual(json.loads(path.read_text()), {"kind": "start"})

    def test_a_cut_last_line_is_skipped(self):
        path = self.tmp / "ledger.jsonl"
        ledger = report.Ledger(path)
        ledger.add({"kind": "start"})
        with open(path, "a") as fh:
            fh.write('{"kind": "outcome", "id": "a-hand')
        self.assertEqual([e["kind"] for e in ledger.events()], ["start"])
        ledger.add({"kind": "end"})
        self.assertEqual([e["kind"] for e in ledger.events()], ["start", "end"])

    def test_a_missing_file_is_an_empty_ledger(self):
        self.assertEqual(report.Ledger(self.tmp / "none.jsonl").events(), [])


def session(run, role="build", end="ok", **more) -> dict:
    event = {
        "kind": "session",
        "id": "a-handoff",
        "role": role,
        "end": end,
        "usd": 1.0,
        "minutes": 10.0,
        "before": {"session": 10.0, "weekly": 20.0},
        "after": {"session": 14.0, "weekly": 21.0},
    }
    event.update(more)
    return event


class Medians(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.runs = Path(os.path.realpath(tmp.name)) / "runs"
        self.runs.mkdir()

    def put(self, run: str, *events: dict) -> None:
        (self.runs / run).mkdir(exist_ok=True)
        ledger = report.Ledger(self.runs / run / "ledger.jsonl")
        for event in events:
            ledger.add(event)

    def test_median_without_history_is_empty(self):
        self.assertEqual(report.medians(self.runs, "build"), {})
        self.assertEqual(report.medians(self.runs / "nowhere", "build"), {})

    def test_median_of_finished_sessions(self):
        self.put(
            "20261201-000000",
            session("r1", after={"session": 12.0, "weekly": 21.0}),
            session("r1", after={"session": 20.0, "weekly": 22.0}),
        )
        self.put(
            "20261202-000000", session("r2", after={"session": 14.0, "weekly": 26.0})
        )
        got = report.medians(self.runs, "build")
        self.assertEqual(got["session"], 4.0)  # rises 2, 10 and 4
        self.assertEqual(got["weekly"], 2.0)  # rises 1, 2 and 6 -> 2
        self.assertEqual(got["usd"], 1.0)
        self.assertEqual(got["minutes"], 10.0)

    def test_median_ignores_unfinished_sessions(self):
        loud = {"after": {"session": 90.0, "weekly": 80.0}, "usd": 50.0}
        self.put(
            "20261201-000000",
            session("r", end="ok"),
            session("r", end="timeout", **loud),
            session("r", end="hard-stop", **loud),
            session("r", end="stopped", **loud),
            session("r", role="review", **loud),
            {"kind": "outcome", "id": "x"},
        )
        got = report.medians(self.runs, "build")
        self.assertEqual(
            got, {"session": 4.0, "weekly": 1.0, "usd": 1.0, "minutes": 10.0}
        )
        self.assertEqual(report.medians(self.runs, "retro"), {})

    def test_a_session_with_a_missing_reading_counts_for_what_it_holds(self):
        self.put(
            "20261201-000000",
            session("r", after={"session": None, "weekly": None}, usd=3.0),
        )
        self.assertEqual(
            report.medians(self.runs, "build"), {"usd": 3.0, "minutes": 10.0}
        )

    def test_a_reset_in_the_session_is_not_a_negative_rise(self):
        self.put(
            "20261201-000000", session("r", after={"session": 2.0, "weekly": 21.0})
        )
        got = report.medians(self.runs, "build")
        self.assertNotIn("session", got)
        self.assertEqual(got["weekly"], 1.0)

    def test_only_the_last_ten_sessions_count(self):
        old = [session("r", after={"session": 110.0, "weekly": 20.0}) for _ in range(5)]
        new = [session("r", after={"session": 11.0, "weekly": 20.0}) for _ in range(10)]
        self.put("20261201-000000", *old)
        self.put("20261202-000000", *new)
        self.assertEqual(report.medians(self.runs, "build")["session"], 1.0)


def run_events(**over) -> list[dict]:
    """A run of three handoffs: one PASS, one ISSUES, one that the run never started."""
    events = [
        {
            "kind": "start",
            "run": "20261226-010203",
            "repo": "repo",
            "at": "2026-12-26 01:02",
            "handoffs": [
                {"id": "a-handoff", "title": "Job a"},
                {"id": "b-handoff", "title": "Job b"},
                {"id": "c-handoff", "title": "Job c"},
            ],
            "refused": [["d-handoff", "restricted"]],
        },
        {
            "kind": "begin",
            "id": "a-handoff",
            "title": "Job a",
            "branch": "feature/a-handoff",
            "worktree": "/work/repo-afk-a-handoff",
        },
        session("r", id="a-handoff"),
        {
            "kind": "outcome",
            "id": "a-handoff",
            "title": "Job a",
            "word": "PASS",
            "reason": "verify is green",
            "note": "verify is green; no AFK review yet",
            "branch": "feature/a-handoff",
            "denials": [],
            "touched": [],
            "open_calls": [],
            "lease": "released",
        },
        {
            "kind": "outcome",
            "id": "b-handoff",
            "title": "Job b",
            "word": "ISSUES",
            "reason": "1 open call",
            "note": "1 open call",
            "branch": "feature/b-handoff",
            "denials": ["Bash git", "Edit"],
            "touched": ["harness/x/grade.py"],
            "open_calls": ["A or B? — A — low"],
            "lease": "released",
        },
        {"kind": "end", "at": "2026-12-26 02:00", "stopped": None},
    ]
    events[-1].update(over)
    return events


class Render(unittest.TestCase):
    def test_the_report_holds_each_part(self):
        text = report.render(run_events())
        self.assertIn("AFK run 20261226-010203 — 3 handoffs, 1 session,", text)
        self.assertIn("Limits: session 10 -> 14 %, week 20 -> 21 %", text)
        self.assertRegex(text, r"\| PASS \| a-handoff — Job a \| feature/a-handoff \|")
        self.assertRegex(text, r"\| ISSUES \| b-handoff — Job b \|")
        self.assertRegex(text, r"\| NOT STARTED \| c-handoff — Job c \|")
        self.assertIn("no AFK review yet", text)
        self.assertIn("- b-handoff — A or B? — A — low", text)
        self.assertIn("- b-handoff — Bash git, Edit", text)  # the Denied list
        self.assertIn("- b-handoff — harness/x/grade.py", text)
        self.assertIn("- d-handoff — restricted", text)
        self.assertIn("- a-handoff — repo-afk-a-handoff", text)  # the folder name
        self.assertNotIn("/work/", text)  # no path reaches the board
        self.assertNotIn("Stopped early", text)

    def retro_events(self, **fields) -> list[dict]:
        """A run of one retro: a score, a pick that was built and one that was only filed."""
        event = {
            "kind": "retro",
            "end": "ok",
            "reason": None,
            "worktree": "repo-afk-retro-r1",
            "denied": 0,
            "defects": [],
            "record": "retro-2026-12-28-handoff",
            "unjudged": 1,
            "scores": [{"id": "prediction:retro-2026-12-01:1", "word": "held"}],
            "picks": [
                {"id": "one-handoff", "title": "One", "class": "c", "build": True},
                {"id": "two-handoff", "title": "Two", "class": "d", "build": False},
            ],
            **fields,
        }
        outcome = {"kind": "outcome", "id": "one-handoff", "word": "PASS"}
        return [
            {"kind": "start", "run": "r1", "handoffs": [], "retro": True},
            event,
            {**outcome, "branch": "feature/one-handoff", "note": "good"},
            {"kind": "end", "stopped": None},
        ]

    def test_a_retro_has_its_section(self):
        text = report.render(self.retro_events())
        part = text.split("### Retro\n")[1].split("### ")[0]
        self.assertEqual(
            part.strip().splitlines(),
            [
                "Record: retro-2026-12-28-handoff",
                "1 item was not judged",
                "- prediction:retro-2026-12-01:1 — held",
                "- one-handoff — One — built, PASS",
                "- two-handoff — Two — filed only",
            ],
        )
        self.assertIn("- retro — repo-afk-retro-r1", text)

    def test_the_picks_are_in_the_table(self):
        events = self.retro_events()
        text = report.render(events)
        self.assertIn("AFK run r1 — 1 handoff,", text)
        self.assertIn("| PASS | one-handoff — One | feature/one-handoff | good |", text)
        self.assertNotIn("two-handoff — Two |", text)
        text = report.render([e for e in events if e["kind"] != "outcome"])
        self.assertIn("| NOT STARTED | one-handoff — One |", text)
        self.assertIn("one-handoff — One — filed, and the run ended", text)

    def test_a_retro_that_filed_nothing_says_why_and_shows_no_answer(self):
        text = report.render(
            self.retro_events(
                record=None,
                picks=[],
                scores=[],
                denied=2,
                reason="the answer has 1 defect",
                defects=["WORKER-TEXT is not in the digest"],
            )
        )
        self.assertIn("No record and no pick: the answer has 1 defect.", text)
        self.assertNotIn("WORKER-TEXT", text)
        self.assertIn("- retro — 2 calls, see the ledger", text)
        self.assertNotIn("No call was denied", text)

    def test_a_run_without_a_retro_has_no_section(self):
        self.assertNotIn("Retro", report.render(run_events()))
        start = {"kind": "start", "run": "r1", "handoffs": [], "retro": True}
        self.assertIn("The run ended before the retro.", report.render([start]))

    def test_an_early_end_comes_first(self):
        text = report.render(run_events(stopped="BRANCH moved during the run: main"))
        self.assertEqual(
            text.splitlines()[0],
            "**Stopped early — BRANCH moved during the run: main**",
        )
        self.assertIn("stopped: BRANCH moved during the run: main", text)

    def test_a_run_with_no_end_event_says_so(self):
        events = [e for e in run_events() if e["kind"] != "end"]
        events = [e for e in events if e.get("id") != "b-handoff"]
        events.insert(
            2, {"kind": "begin", "id": "b-handoff", "branch": "feature/b-handoff"}
        )
        text = report.render(events)
        self.assertTrue(
            text.startswith("**Stopped early — the ledger has no end event")
        )
        # a handoff that began and never got an outcome is a GAP, never a quiet blank
        self.assertRegex(
            text, r"\| GAP \| b-handoff — Job b \| feature/b-handoff \| no outcome"
        )

    def test_a_lease_that_is_still_held_is_shown(self):
        events = run_events()
        events[3]["lease"] = "kept"
        self.assertIn("THE LEASE IS STILL HELD", report.render(events))

    def test_an_empty_ledger_renders(self):
        self.assertIn("nothing to report", report.render([]))

    def test_render_keeps_the_table_whole(self):
        nasty = "Job | with a pipe\nand a break: and a colon\\| and a slash"
        events = run_events()
        events[0]["handoffs"][0]["title"] = nasty
        events[1]["title"] = nasty
        events[3].update(
            title=nasty,
            note="note | one\ntwo: three",
            reason="x | y",
        )
        events[3]["branch"] = "feature/a|b"
        events[2].update(id="a|handoff\nx", end="ok\nerror")
        text = report.render(events)
        tables = [row for row in text.splitlines() if row.startswith("|")]
        self.assertTrue(tables)
        widths = {}
        block = 0
        for row in text.splitlines():
            if not row.startswith("|"):
                block += 1
                continue
            widths.setdefault(block, set()).add(row.count("|"))
        for cells in widths.values():
            self.assertEqual(len(cells), 1, cells)  # one width for each table
        # nothing of the title leaks out as a raw pipe or as a second line
        self.assertNotIn(
            "and a break", [row for row in text.splitlines() if row.startswith("and")]
        )
        self.assertIn(
            "Job &#124; with a pipe and a break: and a colon&#92;&#124; and a slash",
            text,
        )

    def test_text_in_a_list_stays_on_one_line(self):
        events = run_events()
        events[4]["open_calls"] = ["first\nsecond | third"]
        text = report.render(events)
        self.assertIn("- b-handoff — first second | third", text)


if __name__ == "__main__":
    unittest.main()
