#!/usr/bin/env python3
"""Tests for review.py: the verdict of a review session, its text, and the prompts.

Run: python3 -I test_review.py
"""

from __future__ import annotations

import dataclasses
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import review  # noqa: E402
import run  # noqa: E402


def finding(**over) -> dict:
    return {
        "axis": "spec",
        "where": "src/app.py:12",
        "what": "an empty name is accepted",
        "command": "python3 app.py ''",
        "output": "PRIVATE-OUTPUT",
        "change": "refuse an empty name",
        **over,
    }


def verdict(word="ship", **over) -> dict:
    return {
        "word": word,
        "reason": "the checks pass",
        "findings": [finding()] if word == "fix" else [],
        "questions": [],
        "checked": ["the callers of app.main"],
        **over,
    }


class Read(unittest.TestCase):
    def test_each_word_reads_back(self):
        for word in ("ship", "fix", "rework", "reject"):
            with self.subTest(word):
                got = review.read(verdict(word))
                self.assertEqual((got.word, got.reason), (word, "the checks pass"))
                self.assertEqual(got.checked, ("the callers of app.main",))
        (one,) = review.read(verdict("fix")).findings
        self.assertEqual((one.axis, one.where), ("spec", "src/app.py:12"))

    def test_an_unusable_verdict_is_none(self):
        cases = {
            "nothing": None,
            "no object": [],
            "an unknown word": verdict("approve"),
            "an empty reason": verdict(reason=" "),
            "a fix with no finding": verdict("fix", findings=[]),
            "a ship with a finding": verdict(findings=[finding()]),
            "findings that are no list": verdict("fix", findings="many"),
            "a finding that is no object": verdict("fix", findings=["bad"]),
            "an unknown axis": verdict("fix", findings=[finding(axis="mood")]),
            "a question that is no text": verdict(questions=[1]),
            "a missing key": {k: v for k, v in verdict().items() if k != "checked"},
        }
        for key in ("where", "what", "command"):
            cases[f"an empty {key}"] = verdict("fix", findings=[finding(**{key: ""})])
        for name, data in cases.items():
            with self.subTest(name):
                self.assertIsNone(review.read(data))


class Text(unittest.TestCase):
    def test_the_state_text_starts_with_the_afk_line_and_holds_no_command_output(self):
        got = review.read(verdict("fix", questions=["is a space a name?"]))
        rows = review.state_text(got, "2026-12-27").splitlines()
        self.assertEqual(
            rows[0], "AFK review verdict — fix — 2026-12-27 — the checks pass"
        )
        self.assertEqual(
            rows[1],
            "1. [spec] src/app.py:12 — an empty name is accepted — "
            "proof: python3 app.py '' — change: refuse an empty name",
        )
        self.assertIn("Question: is a space a name?", rows)
        self.assertIn("Checked: the callers of app.main", rows)
        self.assertNotIn("PRIVATE-OUTPUT", "\n".join(rows))

    def test_the_line_is_not_the_verdict_line_of_an_attended_review(self):
        # x442-review-handoff skips a doc whose state starts with its own ship line
        text = review.state_text(review.read(verdict()), "2026-12-27")
        self.assertFalse(text.startswith("Review verdict"))

    def test_the_findings_file_holds_the_output_for_the_fix_session(self):
        text = review.findings_text(review.read(verdict("fix")))
        for needle in ("src/app.py:12", "PRIVATE-OUTPUT", "refuse an empty name"):
            self.assertIn(needle, text)


class Prompts(unittest.TestCase):
    ARGS = dict(
        run="20261227-000000",
        repo=Path("/r"),
        id_="job-handoff",
        brief=Path("/runs/brief.md"),
        result=Path("/wt/.agents/afk/job-handoff.brief.md"),
        branch="feature/job-handoff",
        base="abc123",
    )

    def prompts(self) -> dict[str, str]:
        return {
            "review": review.review_prompt(**self.ARGS),
            "fix": review.fix_prompt(
                **self.ARGS, findings=Path("/runs/findings.md"), agents=7
            ),
        }

    def test_both_prompts_name_the_paths_the_range_and_the_no_push_rule(self):
        for name, text in self.prompts().items():
            with self.subTest(name):
                for needle in (
                    "AFK run 20261227-000000",
                    "nobody can answer a question",
                    "/runs/brief.md",
                    "/wt/.agents/afk/job-handoff.brief.md",
                    "abc123..feature/job-handoff",
                    "Do not push",
                ):
                    self.assertIn(needle, text)

    def test_the_review_prompt_names_no_board_command(self):
        text = self.prompts()["review"]
        self.assertIn("x442-review-handoff", text)
        self.assertIn("The runner writes the verdict to the board", text)
        for command in ("handoff claim", "handoff release", "handoff show"):
            self.assertNotIn(command, text)
        self.assertIn("Change no file", text)
        self.assertIn("at most two sub-agents", text)

    def test_the_fix_prompt_names_the_findings_and_the_rules_of_the_worker(self):
        text = self.prompts()["fix"]
        for needle in (
            "/runs/findings.md",
            "/r/.agents/delegate/worker.md",
            "The AFK contract",
            "up to 7",
            "open call",
            "Never edit a grader",
        ):
            self.assertIn(needle, text)

    def test_the_worker_prompts_say_what_is_not_an_open_call(self):
        # an open call stops the chain, and a real worker sent a rule of the handoff back as one
        for name, text in {
            "build": run.prompt_for(
                run="20261227-000000",
                repo=Path("/r"),
                doc=SimpleNamespace(id="job-handoff", plan=None),
                brief=Path("/runs/brief.md"),
                branch="feature/job-handoff",
                base="abc123",
                agents=7,
            ),
            "fix": self.prompts()["fix"],
        }.items():
            with self.subTest(name):
                self.assertIn(review.OPEN_CALLS, text)
        for needle in ("does not settle", "is decided", '"What changed"'):
            self.assertIn(needle, review.OPEN_CALLS)
        # the fix prompt must not ask for an open call where the rule above says it is none
        self.assertNotIn("Write an open call that says why", self.prompts()["fix"])
        self.assertIn('say why under "What changed"', self.prompts()["fix"])


class Schema(unittest.TestCase):
    def test_the_schema_asks_for_what_read_needs(self):
        self.assertNotIn("$schema", review.SCHEMA)
        for schema, cls in (
            (review.SCHEMA, review.Verdict),
            (review.SCHEMA["properties"]["findings"]["items"], review.Finding),
        ):
            names = {f.name for f in dataclasses.fields(cls)}
            self.assertEqual(set(schema["required"]), names)
            self.assertEqual(set(schema["properties"]), names)
            self.assertFalse(schema["additionalProperties"])


if __name__ == "__main__":
    unittest.main()
