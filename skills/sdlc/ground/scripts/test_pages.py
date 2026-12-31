#!/usr/bin/env python3
"""Tests for pages.py — read pages from the allowed vaults, and hold back the rest.

Two real vault folders. Run: python3 -I test_pages.py
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unicodedata
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pages  # noqa: E402


class VaultCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.data = {
            "vaults": {
                "reference": self.vault("reference", "public", ["general"]),
                "personal": self.vault("personal", "internal", []),
            },
            "places": [],
            "exclude": {"personal": ["private/**"]},
            "blocked_terms": None,
        }
        self.both = {
            "read": {"reference": "public", "personal": "internal"},
            "write": "personal",
        }
        self.reference_only = {"read": {"reference": "public"}, "write": "reference"}

    def vault(self, name: str, level: str, aliases: list) -> dict:
        (self.tmp / name).mkdir()
        return {"path": self.tmp / name, "level": level, "aliases": aliases}

    def write(self, vault: str, rel: str, text: str | bytes) -> Path:
        f = self.tmp / vault / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(text.encode() if isinstance(text, str) else text)
        return f

    def page(self, vault: str, rel: str, body: str = "text\n", **fields) -> Path:
        head = "".join(f"{k}: {v}\n" for k, v in fields.items())
        return self.write(vault, rel, f"---\n{head}---\n{body}")

    def find(self, *terms: str, entry: dict | None = None):
        return pages.find(self.data, entry or self.both, list(terms))

    def titles(self, *terms: str) -> list[str]:
        return [p.title for p in self.find(*terms)[0]]

    def level(self, rel: str) -> str:
        return next(p.level for p in pages.scan("personal", self.data) if p.rel == rel)


class AgentFiles(VaultCase):
    def test_agent_files_at_the_root_are_not_pages(self):
        for name in (
            "AGENTS.md",
            "claude.md",
            "ANTIGRAVITY.md",
            "GEMINI.md",
            "README.md",
        ):
            self.write("personal", name, "rules for topics\n")
        self.page("personal", "wiki/AGENTS.md", "a note on topics\n")
        found = sorted(p.rel for p in self.find("topics")[0])
        self.assertEqual(found, ["README.md", "wiki/AGENTS.md"])


class Parse(unittest.TestCase):
    def test_lists_and_scalars(self):
        fields, body = pages.parse(
            "---\ntitle: 'A: b'\ntags: [one, \"two\"]\nkb_links:\n  - 'reference#KB-2m8x4d'\n"
            "  - reference#KB-aaaaaa\nempty:\n---\nthe body\n"
        )
        self.assertEqual(fields["title"], ["A: b"])
        self.assertEqual(fields["tags"], ["one", "two"])
        self.assertEqual(
            fields["kb_links"], ["reference#KB-2m8x4d", "reference#KB-aaaaaa"]
        )
        self.assertEqual(fields["empty"], [])
        self.assertEqual(body, "the body\n")

    def test_windows_line_ends_and_a_byte_order_mark(self):
        fields, body = pages.parse("\ufeff---\r\ntitle: A\r\n---\r\nbody\r\n")
        self.assertEqual((fields["title"], body.strip()), (["A"], "body"))


class Find(VaultCase):
    def test_find_reads_every_allowed_vault(self):
        self.page("reference", "wiki/a.md", title="Event streaming")
        self.page("personal", "wiki/b.md", title="My event streaming rule")
        hits, withheld, missing = self.find("event", "streaming")
        self.assertEqual({p.vault for p in hits}, {"reference", "personal"})
        self.assertEqual((withheld, missing), (0, []))

    def test_a_vault_outside_the_entry_is_not_read(self):
        self.page("personal", "wiki/b.md", title="Event")
        self.assertEqual(self.find("event", entry=self.reference_only), ([], 0, []))

    def test_every_term_must_match_and_a_title_hit_comes_first(self):
        self.page("reference", "wiki/q.md", "event streaming here", title="Queues")
        self.page("reference", "wiki/e.md", title="Event streaming")
        self.page("reference", "wiki/x.md", "only an event", title="Other")
        self.assertEqual(
            self.titles("event", "streaming"), ["Event streaming", "Queues"]
        )

    def test_newest_first_among_equal_hits(self):
        self.page("reference", "a.md", title="Event one", updated="2026-01-01")
        self.page("reference", "b.md", title="Event two", updated="2026-12-01")
        self.assertEqual(self.titles("event"), ["Event two", "Event one"])

    def test_a_tag_matches(self):
        self.page("reference", "a.md", title="A", tags="[kafka, queues]")
        self.assertEqual(self.titles("kafka"), ["A"])

    def test_page_above_the_level_is_counted_not_listed(self):
        self.page("personal", "a.md", title="Event", kb_level="confidential")
        hits, withheld, _ = self.find("event")
        self.assertEqual((hits, withheld), ([], 1))

    def test_skips_excluded_hidden_inbox_and_meta(self):
        self.data["exclude"]["personal"] += ["**/deep/**", "Drafts"]
        for rel in (
            "private/x.md",
            "PRIVATE/sub/x.md",
            ".raw/x.md",
            "wiki/.x.md",
            "inbox/x.md",
            "deep/x.md",
            "wiki/deep/x.md",
            "drafts/x.md",
        ):
            self.page("personal", rel, title="Event")
        self.page("personal", "wiki/index.md", title="Event", type="meta")
        self.assertEqual(self.find("event"), ([], 0, []))

    def test_an_inbox_folder_lower_down_is_read(self):
        self.page("personal", "wiki/inbox/x.md", title="Event")
        self.assertEqual(self.titles("event"), ["Event"])

    def test_a_named_pipe_does_not_hang(self):
        os.mkfifo(self.tmp / "personal/pipe.md")
        self.page("personal", "a.md", title="Event")
        code = "import sys; sys.path.insert(0, sys.argv[1]); import pages; "
        code += (
            "from pathlib import Path; print(len(pages._files(Path(sys.argv[2]), [])))"
        )
        args = [sys.executable, "-I", "-c", code, str(HERE), str(self.tmp / "personal")]
        out = subprocess.run(args, capture_output=True, text=True, timeout=20)
        self.assertEqual(out.stdout.strip(), "1", out.stderr)

    def test_symlink_out_of_the_vault_is_skipped(self):
        self.write("outside", "x.md", "event")
        (self.tmp / "personal/link.md").symlink_to(self.tmp / "outside/x.md")
        (self.tmp / "personal/dir").symlink_to(self.tmp / "outside")
        self.assertEqual(self.titles("event"), [])

    def test_symlink_to_an_excluded_page_is_skipped(self):
        self.write("personal", "private/x.md", "event")
        (self.tmp / "personal/link.md").symlink_to(self.tmp / "personal/private/x.md")
        self.assertEqual(self.titles("event"), [])

    def test_missing_vault_is_named_and_the_rest_answers(self):
        self.page("reference", "a.md", title="Event")
        (self.tmp / "personal").rmdir()
        hits, _, missing = self.find("event")
        self.assertEqual(([p.title for p in hits], missing), (["Event"], ["personal"]))

    def test_unicode_forms_match(self):
        title = unicodedata.normalize("NFD", "café การออกแบบ")
        self.page("personal", "wiki/th.md", title=title)
        self.assertEqual(
            len(self.titles(unicodedata.normalize("NFC", "CAFÉ"), "ออกแบบ")), 1
        )

    def test_not_utf8_does_not_crash(self):
        self.write("personal", "a.md", b"---\ntitle: Event\n---\n\xff\xfe body\n")
        self.assertEqual(self.titles("event", "body"), ["Event"])

    def test_no_frontmatter_uses_the_file_name(self):
        self.write("personal", "wiki/loose-note.md", "an event\n")
        page = self.find("event")[0][0]
        self.assertEqual(
            (page.title, page.id, page.ref),
            ("loose-note", None, "personal#wiki/loose-note.md"),
        )


class Level(VaultCase):
    def test_missing_level_takes_the_vault_default(self):
        self.page("personal", "a.md", title="A")
        self.page("personal", "b.md", title="B", kb_level="")
        self.assertEqual((self.level("a.md"), self.level("b.md")), ("internal",) * 2)

    def test_a_page_is_never_looser_than_its_vault(self):
        self.page("personal", "a.md", kb_level="public")
        self.assertEqual(self.level("a.md"), "internal")

    def test_unknown_level_is_restricted(self):
        self.page("personal", "a.md", title="Event", kb_level="restrcted")
        self.assertEqual(self.find("event")[:2], ([], 1))
        with self.assertRaises(pages.Refused):
            pages.get(self.data, self.both, "personal#a.md")

    def test_two_level_lines_take_the_strictest(self):
        for name, order in {
            "a.md": ("internal", "confidential"),
            "b.md": ("confidential", "internal"),
        }.items():
            head = "".join(f"kb_level: {x}\n" for x in order)
            self.write("personal", name, f"---\n{head}---\n")
            self.assertEqual(self.level(name), "confidential", name)

    def test_level_ignores_case_quotes_and_comment(self):
        self.write("personal", "a.md", '---\n"KB_Level": "Confidential"  # note\n---\n')
        self.assertEqual(self.level("a.md"), "confidential")

    def test_a_head_that_never_closes_still_sets_the_level(self):
        self.write("personal", "a.md", "---\ntitle: A\nkb_level: restricted\nbody\n")
        self.assertEqual(self.level("a.md"), "restricted")

    def test_a_badly_typed_level_line_still_counts(self):
        self.write("personal", "a.md", "---\nkb_level:confidential\n---\n")
        self.write("personal", "b.md", "\n---\nkb_level: confidential\n---\n")
        self.assertEqual(
            (self.level("a.md"), self.level("b.md")), ("confidential",) * 2
        )

    def test_a_level_in_the_body_does_not_count(self):
        self.page("personal", "a.md", "kb_level: restricted\n", title="A")
        self.assertEqual(self.level("a.md"), "internal")


class Get(VaultCase):
    def refused(self, entry: dict, ref: str) -> str:
        with self.assertRaises(pages.Refused) as e:
            pages.get(self.data, entry, ref)
        return str(e.exception)

    def test_get_by_id(self):
        self.page("reference", "a.md", "the text\n", title="A", kb_id="KB-aaaaaa")
        page = pages.get(self.data, self.both, "reference#KB-aaaaaa")
        self.assertEqual((page.ref, page.body), ("reference#KB-aaaaaa", "the text\n"))

    def test_get_by_an_old_name(self):
        self.page("reference", "a.md", title="A", kb_id="KB-aaaaaa")
        page = pages.get(self.data, self.both, "General#KB-aaaaaa")
        self.assertEqual(page.ref, "reference#KB-aaaaaa")

    def test_get_does_not_disclose_a_vault(self):
        self.page("personal", "a.md", title="A", kb_id="KB-aaaaaa")
        a = self.refused(self.reference_only, "personal#KB-aaaaaa")
        b = self.refused(self.reference_only, "ghost#KB-aaaaaa")
        self.assertEqual(a.replace("personal", "X"), b.replace("ghost", "X"))

    def test_get_does_not_disclose_the_new_name_of_a_vault(self):
        self.data["vaults"]["personal"]["aliases"] = ["mine"]
        self.assertNotIn("personal", self.refused(self.reference_only, "mine#x.md"))

    def test_get_refuses_a_page_above_the_level(self):
        self.page("personal", "a.md", title="Secret plan", kb_level="confidential")
        text = self.refused(self.both, "personal#a.md")
        self.assertIn("confidential", text)
        self.assertNotIn("Secret plan", text)

    def test_one_id_on_two_levels_names_the_stricter(self):
        self.page("personal", "a.md", kb_id="KB-aaaaaa")
        self.page("personal", "b.md", kb_id="KB-aaaaaa", kb_level="confidential")
        self.assertIn("is confidential", self.refused(self.both, "personal#KB-aaaaaa"))

    def test_get_never_opens_a_restricted_page(self):
        self.page("personal", "a.md", kb_level="restricted")
        entry = {"read": {"personal": "restricted"}, "write": None}
        self.assertIn("Obsidian", self.refused(entry, "personal#a.md"))

    def test_get_by_path_stays_inside_the_vault(self):
        self.page("personal", "wiki/a.md", title="A")
        for ref in (
            "reference#../personal/wiki/a.md",
            f"reference#{self.tmp}/personal/wiki/a.md",
        ):
            self.assertIn("no page", self.refused(self.both, ref))

    def test_get_does_not_read_an_excluded_page(self):
        self.page("personal", "private/a.md", title="A")
        self.assertIn("no page", self.refused(self.both, "personal#private/a.md"))

    def test_get_refuses_a_duplicate_id(self):
        self.page("reference", "a.md", kb_id="KB-aaaaaa")
        self.page("reference", "b.md", kb_id="KB-aaaaaa")
        text = self.refused(self.both, "reference#KB-aaaaaa")
        self.assertIn("a.md", text)
        self.assertIn("b.md", text)

    def test_get_of_a_missing_vault(self):
        (self.tmp / "personal").rmdir()
        self.assertIn("missing", self.refused(self.both, "personal#a.md"))

    def test_get_needs_a_vault_and_a_page(self):
        self.assertIn("VAULT#ID", self.refused(self.both, "KB-aaaaaa"))


if __name__ == "__main__":
    unittest.main()
