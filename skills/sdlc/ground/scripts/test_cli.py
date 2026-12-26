#!/usr/bin/env python3
"""Tests for knowledge.py, run as a subprocess under a fake $HOME.

`init` runs in process, with the answers of a person passed in. Run: python3 -I test_cli.py
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import kmap  # noqa: E402
import knowledge  # noqa: E402

CLI = HERE / "knowledge.py"


def old_python() -> str | None:
    """A Python 3.9 interpreter, the oldest one the CLI supports, or None."""
    for cand in ("/usr/bin/python3", shutil.which("python3.9")):
        if not cand or not Path(cand).is_file():
            continue
        code = "import sys; print(sys.version_info[:2] == (3, 9))"
        out = subprocess.run([cand, "-I", "-c", code], capture_output=True, text=True)
        if out.stdout.strip() == "True":
            return cand
    return None


class Home(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        for d in ("vaults/reference", "vaults/personal", "work/acme-app", "work/other"):
            (self.home / d).mkdir(parents=True)
        self.map = self.home / ".agents/knowledge.json"

    def write_map(self) -> None:
        self.map.parent.mkdir(exist_ok=True)
        (self.map.parent / "knowledge-blocked.txt").write_text("acme-broker\n")
        data = {
            "vaults": {
                "reference": {"path": "~/vaults/reference", "level": "public"},
                "personal": {"path": "~/vaults/personal", "level": "internal"},
            },
            "places": [
                {
                    "paths": ["~/work/acme-app"],
                    "read": {"reference": "public"},
                    "write": "reference",
                },
                {
                    "paths": ["~/vaults/personal"],
                    "read": {"reference": "public", "personal": "internal"},
                    "write": "personal",
                },
            ],
            "blocked_terms": "~/.agents/knowledge-blocked.txt",
        }
        self.map.write_text(json.dumps(data))

    def page(self, rel: str, body: str = "text\n", **fields) -> Path:
        f = self.home / "vaults" / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        head = "".join(f"{k}: {v}\n" for k, v in fields.items())
        f.write_text(f"---\n{head}---\n{body}")
        return f


class Commands(Home):
    def setUp(self):
        super().setUp()
        self.write_map()
        self.page(
            "reference/wiki/a.md",
            "the page text\n",
            title="Event streaming",
            kb_id="KB-7f3k9q",
            kb_kind="concept",
            updated="2026-12-25",
        )
        self.page(
            "personal/wiki/b.md",
            title="My event rule",
            kb_id="KB-bbbbbb",
            kb_kind="preference",
        )

    def cli(
        self,
        *args: str,
        cwd: str = "work/acme-app",
        session: str | None = "s1",
        python=None,
    ):
        env = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDE")}
        env.pop("ANTIGRAVITY_CONVERSATION_ID", None)
        env["HOME"] = str(self.home)
        if session:
            env["CLAUDE_CODE_SESSION_ID"] = session
        return subprocess.run(
            [python or sys.executable, "-I", str(CLI), *args],
            cwd=self.home / cwd,
            env=env,
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
        )

    def tree(self) -> str:
        h = hashlib.sha256()
        for f in sorted(self.home.rglob("*")):
            h.update(str(f).encode() + (f.read_bytes() if f.is_file() else b""))
        return h.hexdigest()

    def test_find_output(self):
        r = self.cli("find", "event")
        self.assertEqual(r.returncode, 0)
        self.assertIn(
            "reference#KB-7f3k9q  Event streaming  [concept, public, 2026-12-25]",
            r.stdout,
        )
        self.assertNotIn("personal", r.stdout + r.stderr)

    def test_find_reports_withheld_and_no_match(self):
        self.page("reference/c.md", title="Hidden event", kb_level="internal")
        r = self.cli("find", "event")
        self.assertIn("1 page withheld by level", r.stdout)
        self.assertNotIn("Hidden", r.stdout)
        r = self.cli("find", "nothing-like-this")
        self.assertEqual(r.returncode, 0)
        self.assertIn("no page in the allowed vaults", r.stdout)

    def test_find_names_a_missing_vault(self):
        (self.home / "vaults/reference").rename(self.home / "moved")
        r = self.cli("find", "event", cwd="vaults/personal")
        self.assertIn("personal#KB-bbbbbb", r.stdout)
        self.assertIn("the folder of the vault reference is missing", r.stdout)

    def test_find_needs_a_term(self):
        for args in (["find"], ["find", " "]):
            self.assertEqual(self.cli(*args).returncode, 2, args)

    def test_unmapped_folder_reads_nothing(self):
        for args in (
            ["find", "event"],
            ["show", "personal#KB-bbbbbb"],
            ["new-id", "reference"],
            ["check-draft", "x.md"],
        ):
            r = self.cli(*args, cwd="work/other")
            self.assertEqual(r.returncode, 1, args)
            self.assertIn("this folder is not in the map", r.stderr)
            self.assertNotRegex(r.stdout + r.stderr, "reference|personal")

    def test_no_map(self):
        self.map.rename(self.home / "moved.json")
        r = self.cli("find", "event")
        self.assertEqual(r.returncode, 2)
        self.assertIn("run init", r.stderr)

    def rows(self) -> list[str]:
        folder = self.home / ".agents/knowledge/sessions"
        return [x for f in folder.glob("*") for x in f.read_text().splitlines()]

    def test_show_prints_the_page_and_records_it(self):
        r = self.cli("show", "reference#KB-7f3k9q")
        self.assertEqual(r.returncode, 0, r.stderr)
        first = r.stdout.splitlines()[0]
        self.assertIn("reference#KB-7f3k9q", first)
        self.assertIn("public", first)
        self.assertIn("the page text", r.stdout)
        self.assertEqual(self.rows(), ['{"vault": "reference", "level": "public"}'])

    def test_show_refuses(self):
        r = self.cli("show", "personal#KB-bbbbbb")
        self.assertEqual((r.returncode, r.stdout), (1, ""))
        self.assertEqual(self.rows(), [])

    def test_show_refuses_when_the_record_cannot_be_written(self):
        (self.home / ".agents/knowledge").write_text("a file\n")
        r = self.cli("show", "reference#KB-7f3k9q")
        self.assertEqual(r.returncode, 1)
        self.assertNotIn("the page text", r.stdout + r.stderr)

    def test_show_without_a_session_id_warns(self):
        r = self.cli("show", "reference#KB-7f3k9q", session=None)
        self.assertIn("the page text", r.stdout)
        self.assertIn("not recorded", r.stderr)

    def test_new_id_is_for_the_write_vault_only(self):
        r = self.cli("new-id", "reference")
        self.assertRegex(r.stdout, r"^KB-[0-9a-z]{6}\n$")
        a, b = (self.cli("new-id", v) for v in ("personal", "ghost"))
        self.assertEqual((a.returncode, b.returncode), (1, 1))
        self.assertEqual(
            a.stderr.replace("personal", "X"), b.stderr.replace("ghost", "X")
        )

    def draft(self, body: str) -> str:
        head = "title: T\ntype: concept\nstatus: draft\ncreated: 2026-12-25\n"
        head += "updated: 2026-12-25\ntags: [a]\nkb_id: KB-zzzzzz\nkb_kind: concept\n"
        f = self.home / "draft.md"
        f.write_text(f"---\n{head}---\n{body}")
        return str(f)

    def test_check_draft_exit_codes(self):
        r = self.cli("check-draft", self.draft("fine\n"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn(f"reference  {self.home}/vaults/reference", r.stdout)
        r = self.cli("check-draft", self.draft("uses acme-broker\n"))
        self.assertEqual(r.returncode, 1)
        self.assertIn("line 11", r.stdout)
        self.assertNotIn("broker", r.stdout + r.stderr)

    def test_verify_is_clean_then_fails(self):
        r = self.cli("verify", cwd="vaults/personal")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.page("reference/dup.md", title="D", kb_id="KB-7f3k9q")
        self.page("reference/lvl.md", title="L", kb_level="secretish")
        self.page("reference/out.md", "personal#KB-bbbbbb\n", kb_id="KB-oooooo")
        self.page("reference/term.md", "acme-broker\n", kb_id="KB-tttttt")
        self.page("reference/bad.md", kb_id="KB-1")
        self.page("personal/gone.md", "reference#KB-gggggg\n", kb_id="KB-llllll")
        r = self.cli("verify", cwd="vaults/personal")
        self.assertEqual(r.returncode, 1)
        for words in (
            "reference#KB-7f3k9q: 2 pages have this ID",
            "reference#KB-oooooo: links to another vault: personal",
            "reference#KB-tttttt: line 4 names a blocked term",
            "reference#bad.md: `kb_id`",
            "personal#KB-llllll: links to a missing page: reference#KB-gggggg",
        ):
            self.assertIn(words, r.stdout)
        self.assertNotIn("lvl.md", r.stdout)  # it counts as restricted
        self.assertIn("1 problem in vaults or pages that this folder may not", r.stdout)

    def test_verify_gives_only_a_count_for_a_vault_out_of_reach(self):
        self.page("personal/bad.md", kb_id="KB-1")
        r = self.cli("verify")
        self.assertEqual(r.returncode, 1)
        self.assertIn(
            "1 problem in vaults or pages that this folder may not read", r.stdout
        )
        self.assertNotIn("personal", r.stdout + r.stderr)

    def test_verify_does_not_describe_what_the_folder_may_not_read(self):
        self.page("personal/x.md", kb_id="KB-xxxxxx")
        self.page(
            "reference/secret.md",
            "personal#KB-123456 and acme-broker\n",
            kb_id="KB-pppppp",
            kb_level="restricted",
        )
        self.page(
            "reference/out.md",
            "personal#KB-nnnnnn ghost#KB-gggggg\n",
            kb_id="KB-qqqqqq",
        )
        r = self.cli("verify")
        self.assertEqual(r.returncode, 1)
        self.assertIn("reference#KB-qqqqqq: links to another vault", r.stdout)
        for word in ("personal", "ghost", "KB-pppppp", "KB-nnnnnn", "missing page"):
            self.assertNotIn(word, r.stdout + r.stderr)

    def test_verify_all_needs_a_terminal(self):
        r = self.cli("verify", "--all")
        self.assertEqual((r.returncode, r.stdout), (2, ""))
        self.assertIn("terminal", r.stderr)

    def test_verify_all_shows_the_owner_each_problem(self):
        self.page("personal/lvl.md", title="L", kb_level="secretish")
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"HOME": str(self.home)}):
            with contextlib.redirect_stdout(out):
                code = knowledge.cmd_verify(everything=True)
        self.assertEqual(code, 1)
        self.assertIn("personal#lvl.md: unknown level", out.getvalue())

    def test_verify_names_a_missing_vault(self):
        (self.home / "vaults/reference").rename(self.home / "moved")
        r = self.cli("verify")
        self.assertEqual(r.returncode, 1)
        self.assertIn("the folder of the vault reference is missing", r.stdout)

    def test_verify_changes_nothing(self):
        before = self.tree()
        self.cli("verify", cwd="vaults/personal")
        self.assertEqual(self.tree(), before)

    def test_init_needs_a_terminal(self):
        before = self.tree()
        r = self.cli("init")
        self.assertEqual(r.returncode, 2)
        self.assertIn("terminal", r.stderr)
        self.assertEqual(self.tree(), before)

    @unittest.skipUnless(old_python(), "no Python 3.9 on this machine")
    def test_runs_on_python_3_9(self):
        for args in (["find", "event"], ["show", "reference#KB-7f3k9q"], ["verify"]):
            r = self.cli(*args, python=old_python())
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


class Init(Home):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {"HOME": str(self.home)})
        env.start()
        self.addCleanup(env.stop)

    def init(self, *answers: str) -> tuple[int, str]:
        """Answer each question in turn. A question too many ends like a closed terminal."""
        left = list(answers)

        def ask(_question: str) -> str:
            if not left:
                raise EOFError
            return left.pop(0)

        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = knowledge.init(ask)
        self.assertEqual(left, [], out.getvalue())
        return code, out.getvalue()

    PUBLIC = ("reference", "public", "~/vaults/reference", "~/work/acme-app", "")
    PUBLIC += ("public", "y", "", "", "y")

    def test_init_writes_the_map(self):
        code, out = self.init(*self.PUBLIC)
        self.assertEqual(code, 0, out)
        data = kmap.load(self.map)
        self.assertEqual(
            kmap.place(data, self.home / "work/acme-app"),
            {"read": {"reference": "public"}, "write": "reference"},
        )
        self.assertEqual(self.map.stat().st_mode & 0o777, 0o600)
        self.assertIn('"~/vaults/reference"', self.map.read_text())
        blocked = self.home / ".agents/knowledge-blocked.txt"
        self.assertEqual(data["blocked_terms"], blocked)
        self.assertTrue(
            all(x.startswith("#") for x in blocked.read_text().splitlines())
        )

    def test_init_keeps_the_other_vaults(self):
        self.write_map()
        blocked = (self.home / ".agents/knowledge-blocked.txt").read_text()
        (self.home / "vaults/team").mkdir()
        code, out = self.init(
            "team", "internal", "~/vaults/team", "~/work/acme-app", "~/work/other", "",
            "internal", "n", "private/**", "", "y",
        )  # fmt: skip
        self.assertEqual(code, 0, out)
        data = kmap.load(self.map)
        self.assertEqual(set(data["vaults"]), {"reference", "personal", "team"})
        self.assertEqual(
            kmap.place(data, self.home / "work/acme-app"),
            {"read": {"reference": "public", "team": "internal"}, "write": "reference"},
        )
        self.assertEqual(
            kmap.place(data, self.home / "work/other"),
            {"read": {"team": "internal"}, "write": None},
        )
        self.assertEqual(data["exclude"], {"team": ["private/**"]})
        self.assertEqual(
            (self.home / ".agents/knowledge-blocked.txt").read_text(), blocked
        )

    def test_init_gives_one_folder_of_a_shared_entry_its_own_entry(self):
        self.write_map()
        raw = json.loads(self.map.read_text())
        raw["places"][0]["paths"].append("~/work/other")
        self.map.write_text(json.dumps(raw))
        (self.home / "vaults/team").mkdir()
        self.init("team", "internal", "~/vaults/team", "~/work/other", "", "internal",
                  "y", "", "y")  # fmt: skip
        data = kmap.load(self.map)
        self.assertEqual(
            kmap.place(data, self.home / "work/acme-app")["read"],
            {"reference": "public"},
        )
        self.assertEqual(kmap.place(data, self.home / "work/other")["write"], "team")

    def test_init_changes_a_known_vault_and_keeps_its_old_names(self):
        self.write_map()
        raw = json.loads(self.map.read_text())
        raw["vaults"]["reference"]["aliases"] = ["general"]
        self.map.write_text(json.dumps(raw))
        (self.home / "vaults/moved").mkdir()
        self.init("General", "public", "~/vaults/moved", "", "", "", "y")
        spec = kmap.load(self.map)["vaults"]["reference"]
        self.assertEqual(spec["path"], self.home / "vaults/moved")
        self.assertEqual(spec["aliases"], ["general"])

    def test_init_takes_any_name(self):
        code, out = self.init("my notes", "acme-notes", *self.PUBLIC[1:])
        self.assertEqual(code, 0, out)
        self.assertEqual(list(kmap.load(self.map)["vaults"]), ["acme-notes"])

    def test_init_refuses_a_later_preset(self):
        self.write_map()
        before = self.map.read_text()
        for preset, word in (
            ("restricted", "sealed vault"),
            ("restricted-eyes-only", "sealed vault"),
            ("confidential", "redacted"),
        ):
            code, out = self.init("finance", preset)
            self.assertEqual(code, 1)
            self.assertIn(word, out)
        self.assertEqual(self.map.read_text(), before)

    def test_init_never_creates_a_vault(self):
        code, _ = self.init("reference", "public", "~/vaults/none", "~/vaults/none")
        self.assertEqual(code, 1)
        self.assertFalse((self.home / "vaults/none").exists())
        self.assertFalse(self.map.exists())

    def test_init_without_a_yes_writes_nothing(self):
        code, _ = self.init(*self.PUBLIC[:-1], "")
        self.assertEqual(code, 1)
        self.assertFalse(self.map.parent.exists())

    def test_init_shows_a_map_error_and_writes_nothing(self):
        self.write_map()
        before = sorted(self.map.parent.iterdir()), self.map.read_text()
        (self.home / "vaults/reference/in").mkdir()
        code, out = self.init("inner", "internal", "~/vaults/reference/in", "", "", "y")
        self.assertEqual(code, 1)
        self.assertIn("inside", out)
        self.assertEqual(
            (sorted(self.map.parent.iterdir()), self.map.read_text()), before
        )


if __name__ == "__main__":
    unittest.main()
