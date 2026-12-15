#!/usr/bin/env python3
"""Tests for use.py (the pasted /context and /skill-doctor output).

Run: python3 -I test_use.py
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import use  # noqa: E402

CONTEXT = """\
| Category                | Tokens | Percentage |
| ----------------------- | ------ | ---------- |
| System prompt           | 3.3k   | 0.3%       |
| Skills                  | 10k    | 2.5%       |

### Skills

| Skill                  | Source               | Tokens |
| ---------------------- | -------------------- | ------ |
| acme-a                 | User                 | ~90    |
| acme-plugin:do-thing   | Plugin (acme-plugin) | < 20   |
| acme-b                 | User                 | ~210   |

### MCP tools

| Tool | Server | Tokens |
| ---- | ------ | ------ |
| x    | y      | 20     |
"""

DOCTOR = """\
| Last used | Skill   | Uses | Context |
| --------- | ------- | ---- | ------- |
| today     | acme-a  | 4    | ~90     |
| -         | acme-b  | 0    | -       |
"""


DOCTOR_TERMINAL = """\
Skills loaded this session

Skill                       Source            Context  7d tokens  Uses  Last used
acme-a                      userSettings           90      43.5m     4  2 days ago
acme-plugin:do-thing        plugin                  -          -     0  never
Acme Tool                   projectSettings        12          -     1  today

context = this skill's one-line listing in the system prompt, included every turn
Plugins not used recently
"""


class Context(unittest.TestCase):
    def test_context_parsed(self):
        got = use.parse_context(CONTEXT)
        self.assertEqual(
            got, {"status": "ok", "skills_row": "10k", "rows": 3, "name_only_rows": 1}
        )

    def test_context_first_of_two(self):
        second = CONTEXT.replace("10k", "9.9k").replace("~210", "< 20")
        got = use.parse_context(CONTEXT + "\n" + second)
        self.assertEqual(got["skills_row"], "10k")
        self.assertEqual(got["name_only_rows"], 1)

    def test_context_not_parsed(self):
        self.assertEqual(use.parse_context("nothing useful")["status"], "not parsed")


class Doctor(unittest.TestCase):
    def test_doctor_parsed(self):
        got = use.parse_skill_doctor(DOCTOR)
        self.assertEqual(got["status"], "ok")
        self.assertEqual(got["skills"]["acme-a"], {"uses": 4, "last_used": "today"})
        self.assertEqual(got["skills"]["acme-b"]["uses"], 0)

    def test_doctor_terminal_columns_parsed(self):
        got = use.parse_skill_doctor(DOCTOR_TERMINAL)
        self.assertEqual(got["status"], "ok")
        self.assertEqual(
            got["skills"],
            {
                "acme-a": {"uses": 4, "last_used": "2 days ago"},
                "acme-plugin:do-thing": {"uses": 0, "last_used": "never"},
                "Acme Tool": {"uses": 1, "last_used": "today"},
            },
        )

    def test_doctor_not_parsed(self):
        self.assertEqual(use.parse_skill_doctor("no table")["status"], "not parsed")


class Part(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.dest = self.tmp / "snap"
        self.dest.mkdir()

    def test_no_paste(self):
        got = use.use_part(None, None, self.dest)
        self.assertEqual(got["context"]["status"], "not provided")
        self.assertEqual(got["skill_doctor"]["status"], "not provided")
        self.assertIsNone(got["notes"])

    def test_raw_copied_even_when_not_parsed(self):
        paste = self.tmp / "ctx.txt"
        paste.write_text("free text only")
        got = use.use_part(paste, None, self.dest)
        self.assertEqual(got["context"]["status"], "not parsed")
        self.assertEqual((self.dest / "use-context.txt").read_text(), "free text only")

    def test_both_parsed(self):
        c, d = self.tmp / "c.txt", self.tmp / "d.txt"
        c.write_text(CONTEXT)
        d.write_text(DOCTOR)
        got = use.use_part(c, d, self.dest)
        self.assertEqual(got["context"]["rows"], 3)
        self.assertEqual(got["skill_doctor"]["skills"]["acme-a"]["uses"], 4)
        self.assertTrue((self.dest / "use-skill-doctor.txt").is_file())


if __name__ == "__main__":
    unittest.main()
