#!/usr/bin/env python3
"""Tests for draft.py — what a session opened, and which drafts may reach a vault.

Real vault folders under a fake $HOME. Run: python3 -I test_draft.py
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import draft  # noqa: E402

HEAD = {
    "title": "Event streaming",
    "type": "concept",
    "status": "draft",
    "created": "2026-12-25",
    "updated": "2026-12-25",
    "tags": "[events]",
    "kb_id": "KB-zzzzzz",
    "kb_kind": "concept",
    "kb_level": None,
}


class DraftCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        env = mock.patch.dict(os.environ, {"HOME": str(self.tmp)})
        env.start()
        self.addCleanup(env.stop)
        self.setup_vaults("reference", "personal")

    def setup_vaults(self, public: str, private: str) -> None:
        self.public, self.private = public, private
        levels = {public: "public", private: "internal", "team": "internal"}
        self.data = {
            "vaults": {
                n: {"path": self.tmp / n, "level": level, "aliases": []}
                for n, level in levels.items()
            },
            "places": [],
            "exclude": {},
            "blocked_terms": self.tmp / "blocked.txt",
        }
        for n in levels:
            (self.tmp / n).mkdir(exist_ok=True)
        self.to_public = {"read": {public: "public"}, "write": public}
        self.to_private = {
            "read": {public: "public", private: "internal"},
            "write": private,
        }

    def good(self, body: str = "A general idea.\n", **change) -> Path:
        head = {**HEAD, **change}
        lines = [f"{k}: {v}\n" for k, v in head.items() if v is not None]
        f = self.tmp / "draft.md"
        f.write_text("---\n" + "".join(lines) + "---\n" + body)
        return f

    def check(
        self,
        file: Path,
        entry: dict | None = None,
        blocked: str | None = "acme-broker\n",
        session: str | None = "s0",
        scanner: Path | None = None,
    ) -> tuple[list[str], list[str]]:
        if blocked is not None:
            (self.tmp / "blocked.txt").write_text(blocked)
        return draft.check(self.data, entry or self.to_public, file, session, scanner)

    def one(self, *args, **kwargs) -> str:
        """The single refusal of a draft that has one fault."""
        refusals = self.check(*args, **kwargs)[0]
        self.assertEqual(len(refusals), 1, refusals)
        return refusals[0]


class Fields(DraftCase):
    def test_good_draft_passes(self):
        self.assertEqual(self.check(self.good())[0], [])

    def test_field_refusals(self):
        for change, word in (
            ({"title": None}, "title"),
            ({"status": ""}, "status"),
            ({"tags": None}, "tags"),
            ({"kb_id": None}, "kb_id"),
            ({"kb_id": "KB-UPPER1"}, "kb_id"),
            ({"kb_kind": "idea"}, "kb_kind"),
            ({"kb_kind": None}, "kb_kind"),
            ({"kb_level": "restricted"}, "restricted"),
            ({"kb_level": "secretish"}, "restricted"),
            ({"kb_level": "confidential"}, "confidential"),
        ):
            with self.subTest(change):
                self.assertIn(word, self.one(self.good(**change)))

    def test_empty_tags_are_fine(self):
        self.assertEqual(self.check(self.good(tags="[]"))[0], [])

    def test_no_write_vault(self):
        entry = {"read": {"reference": "public"}, "write": None}
        self.assertIn("may not write", self.one(self.good(), entry))

    def test_no_draft_file(self):
        self.assertIn("cannot read", self.one(self.tmp / "none.md"))

    def test_missing_vault_folder(self):
        (self.tmp / "reference").rmdir()
        self.assertIn("missing", self.one(self.good()))


class Links(DraftCase):
    def test_a_public_page_never_names_a_narrower_page(self):
        link = "personal#KB-aaaaaa"
        for name, f in {
            "field": lambda: self.good(kb_links=f"['{link}']"),
            "text": lambda: self.good(f"See {link}.\n"),
            "case": lambda: self.good("See Personal#KB-aaaaaa.\n"),
            "path": lambda: self.good("See personal#wiki/a.md.\n"),
            "unknown vault": lambda: self.good("See ghost#KB-aaaaaa.\n"),
        }.items():
            with self.subTest(name):
                self.assertIn("links to another vault", self.one(f()))

    def test_personal_page_may_link_to_reference(self):
        f = self.good(kb_links="['reference#KB-aaaaaa', 'personal#KB-bbbbbb']")
        self.assertEqual(self.check(f, self.to_private)[0], [])

    def test_personal_page_may_not_link_to_a_second_private_vault(self):
        f = self.good("See team#KB-aaaaaa.\n")
        self.assertIn("links to another vault", self.one(f, self.to_private))

    def test_alias_of_the_target_is_not_another_vault(self):
        self.data["vaults"]["reference"]["aliases"] = ["general"]
        self.data["vaults"]["personal"]["aliases"] = ["mine"]
        self.assertEqual(self.check(self.good("See general#KB-aaaaaa.\n"))[0], [])
        self.assertIn(
            "links to another vault", self.one(self.good("See mine#wiki/a.md.\n"))
        )


class Blocked(DraftCase):
    def test_blocked_term_gives_the_line_and_not_the_term(self):
        f = self.good("line\nuses ACME-Broker here\n")
        text = self.one(f)
        want = f.read_text().splitlines().index("uses ACME-Broker here") + 1
        self.assertIn(f"line {want}", text)
        self.assertNotIn("acme-broker", text.lower())

    def test_blocked_term_in_the_title(self):
        self.assertIn("line 2", self.one(self.good(title="The acme-broker way")))

    def test_blocked_term_in_another_form(self):
        for body in (
            "our acme\nbroker team\n",
            "our ａｃｍｅ broker team\n",
            "our ac\u200bme broker\n",
        ):
            with self.subTest(body):
                self.assertIn(
                    "blocked", self.one(self.good(body), blocked="Acme Broker\n")
                )

    def test_word_breaks_in_a_term_do_not_matter(self):
        for term in ("acme-broker", "Acme Broker", "acme_broker"):
            for body in ("AcmeBroker\n", "acme_broker\n", "ACME broker\n"):
                with self.subTest(term=term, body=body):
                    self.assertIn("blocked", self.one(self.good(body), blocked=term))

    def test_a_short_term_matches_a_whole_word_only(self):
        self.assertEqual(self.check(self.good("It starts\n"), blocked="ART\n")[0], [])
        for body in ("the art team\n", "art_core\n", "ART2\n"):
            with self.subTest(body):
                self.assertIn("blocked", self.one(self.good(body), blocked="ART\n"))

    def test_a_short_term_in_a_script_without_spaces(self):
        for term, body in (
            ("星辰", "我们和星辰公司合作\n"),
            ("ไทย", "ประเทศไทยแลนด์\n"),
            ("ART", "บริษัทartไทย\n"),
            ("ไทย", "acmeไทยok\n"),
        ):
            with self.subTest(term):
                self.assertIn("blocked", self.one(self.good(body), blocked=term))

    def test_a_personal_page_is_checked_too(self):
        f = self.good("uses acme-broker\n")
        self.assertIn("blocked", self.one(f, self.to_private))

    def test_no_blocked_file(self):
        self.assertIn("blocked terms", self.one(self.good(), blocked=None))
        refusals, notes = self.check(self.good(), self.to_private, blocked=None)
        self.assertEqual(refusals, [])
        self.assertIn("blocked terms", " ".join(notes))

    def test_empty_blocked_file_is_a_note(self):
        refusals, notes = self.check(self.good(), blocked="# a comment\n\n")
        self.assertEqual(refusals, [])
        self.assertIn("empty", " ".join(notes))


class Session(DraftCase):
    def test_session_that_read_a_personal_page_cannot_save_to_reference(self):
        draft.record("s1", "personal", "internal")
        self.assertIn("new session", self.one(self.good(), session="s1"))
        self.assertEqual(self.check(self.good(), session="s2")[0], [])

    def test_same_vault_or_equal_level_is_allowed(self):
        draft.record("s1", "personal", "confidential")
        draft.record("s1", "reference", "public")
        draft.record("s1", "team", "internal")
        self.assertEqual(self.check(self.good(), self.to_private, session="s1")[0], [])

    def test_a_stricter_page_of_a_second_private_vault_is_refused(self):
        draft.record("s1", "team", "confidential")
        self.assertIn(
            "new session", self.one(self.good(), self.to_private, session="s1")
        )

    def test_a_renamed_vault_is_the_same_vault(self):
        draft.record("s1", "mine", "confidential")
        self.data["vaults"]["personal"]["aliases"] = ["mine"]
        self.assertEqual(self.check(self.good(), self.to_private, session="s1")[0], [])

    def test_no_session_id_refuses_a_public_vault_only(self):
        self.assertIn("session", self.one(self.good(), session=None))
        self.assertEqual(self.check(self.good(), self.to_private, session=None)[0], [])

    def test_a_damaged_record_is_refused(self):
        draft.record("s1", "reference", "public")
        f = next((self.tmp / ".agents/knowledge/sessions").iterdir())
        f.write_text(f.read_text() + '{"vault": "per')
        self.assertIn("new session", self.one(self.good(), session="s1"))

    def test_record_holds_no_title_and_no_session_id(self):
        draft.record("session-one", "personal", "internal")
        f = next((self.tmp / ".agents/knowledge/sessions").iterdir())
        self.assertNotIn("session-one", f.name + f.read_text())
        self.assertEqual(f.read_text(), '{"vault": "personal", "level": "internal"}\n')
        self.assertEqual(f.stat().st_mode & 0o777, 0o600)

    def test_parallel_records_are_all_kept(self):
        code = (
            "import sys; sys.path.insert(0, sys.argv[1]); import draft; "
            "draft.record('s1', 'v' + sys.argv[2], 'public')"
        )
        procs = [
            subprocess.Popen([sys.executable, "-I", "-c", code, str(HERE), str(i)])
            for i in range(20)
        ]
        self.assertEqual({p.wait() for p in procs}, {0})
        self.assertEqual(
            {v for v, _ in draft.opened("s1")}, {f"v{i}" for i in range(20)}
        )

    def test_session_id_comes_from_the_tool(self):
        self.assertEqual(draft.session_id({"CLAUDE_CODE_SESSION_ID": "a"}), "a")
        self.assertEqual(draft.session_id({"ANTIGRAVITY_CONVERSATION_ID": "b"}), "b")
        self.assertIsNone(draft.session_id({"CLAUDE_CODE_SESSION_ID": ""}))


class Ids(DraftCase):
    def page(self, vault: str, **fields) -> None:
        head = "".join(f"{k}: {v}\n" for k, v in fields.items())
        (self.tmp / vault / "a.md").write_text(f"---\n{head}---\n")

    def test_existing_id_is_an_update(self):
        self.page("reference", kb_id="KB-zzzzzz")
        refusals, notes = self.check(self.good())
        self.assertEqual(refusals, [])
        self.assertIn("updates reference#KB-zzzzzz", " ".join(notes))

    def test_an_update_of_a_page_above_the_level_is_refused(self):
        self.page("personal", kb_id="KB-zzzzzz", kb_level="confidential")
        self.assertIn("may not read", self.one(self.good(), self.to_private))

    def test_new_id_is_free(self):
        self.page("reference", kb_id="KB-aaaaaa")
        with mock.patch("secrets.choice", side_effect="aaaaaa" + "bbbbbb"):
            self.assertEqual(draft.new_id(self.data, "reference"), "KB-bbbbbb")


class Scanner(DraftCase):
    def stub(self, code: int, out: str = "") -> Path:
        f = self.tmp / "secret-scan"
        f.write_text(f"#!/bin/sh\nprintf '{out}'\nexit {code}\n")
        f.chmod(0o755)
        return f

    def test_scanner_exit_codes(self):
        hit = self.one(
            self.good(), scanner=self.stub(0, "private-key-block\\tdraft.md\\n")
        )
        self.assertIn("private-key-block", hit)
        self.assertEqual(self.check(self.good(), scanner=self.stub(1)), ([], []))
        self.assertIn("scanner failed", self.one(self.good(), scanner=self.stub(2)))
        self.assertIn(
            "scanner failed", self.one(self.good(), scanner=self.tmp / "none")
        )

    def test_no_scanner_is_a_note(self):
        self.assertIn("not scanned", " ".join(self.check(self.good())[1]))

    def test_a_token_in_prose_is_refused(self):
        # `secret-scan` reads assignments in config files, so it calls these drafts clean.
        for rule, token in {
            "github-token": "ghp_" + "a1" * 18,
            "aws-access-key-id": "AKIA" + "Z9" * 8,
            "quoted-credential-assignment": "password = '" + "x7" * 8 + "'",
        }.items():
            for scanner in (self.stub(1), None):
                hit = self.one(self.good(f"Use {token} here.\n"), scanner=scanner)
                self.assertIn(rule, hit)
                self.assertNotIn(token, hit)

    def test_prose_about_credentials_passes(self):
        body = "A token such as `ghp_...` or a password never goes in a page.\n"
        self.assertEqual(self.check(self.good(body), scanner=self.stub(1))[0], [])

    def test_the_token_rules_match_the_handoff_cli(self):
        cli = HERE.parents[2] / "engineering/setup-handoff/scripts/payload/handoff"
        if not cli.is_file():
            self.skipTest("setup-handoff is not beside this skill")
        table = cli.read_text(encoding="utf-8").split("cat << 'RULES'\n")[1]
        self.assertEqual(draft.TOKEN_RULES, table.split("\nRULES\n")[0])

    def test_find_scanner_takes_the_project_first(self):
        env = {"HOME": str(self.tmp), "CLAUDE_PROJECT_DIR": str(self.tmp / "repo")}
        self.assertIsNone(draft.find_scanner(env))
        for base in (self.tmp, self.tmp / "repo"):
            f = base / ".claude/bin/secret-scan"
            f.parent.mkdir(parents=True)
            f.write_text("")
            self.assertEqual(draft.find_scanner(env), f)


class OtherNames(DraftCase):
    def test_the_rules_hold_under_other_names(self):
        self.setup_vaults("acme-notes", "acme-own")
        self.assertEqual(self.check(self.good())[0], [])
        self.assertIn(
            "links to another vault", self.one(self.good("acme-own#KB-aaaaaa\n"))
        )
        self.assertIn("blocked terms", self.one_without_blocked())
        draft.record("s1", "acme-own", "internal")
        self.assertIn("new session", self.one(self.good(), session="s1"))

    def one_without_blocked(self) -> str:
        self.data["blocked_terms"] = None
        try:
            return self.one(self.good())
        finally:
            self.data["blocked_terms"] = self.tmp / "blocked.txt"


if __name__ == "__main__":
    unittest.main()
