#!/usr/bin/env python3
"""Tests for owned.py, the owned-key and memory-block writers. Run: python3 -I test_owned.py"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import owned  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.settings = self.dir / ".claude" / "settings.json"
        self.md = self.dir / "CLAUDE.md"

    def tearDown(self):
        self._tmp.cleanup()


class KeyTests(Base):
    def seed(self) -> dict:
        data = {
            "model": "x",
            "permissions": {"allow": []},
            "enabledPlugins": {"p@m": True},
        }
        self.settings.parent.mkdir(parents=True)
        self.settings.write_text(json.dumps(data, indent=2) + "\n")
        return data

    def test_write_key_keeps_other_keys(self):
        before = self.seed()
        self.assertTrue(
            owned.write_key(self.settings, "skillOverrides", {"a": "off"}, False)
        )
        after = json.loads(self.settings.read_text())
        self.assertEqual(
            list(after), ["model", "permissions", "enabledPlugins", "skillOverrides"]
        )
        for key, value in before.items():
            self.assertEqual(after[key], value)
        self.assertEqual(after["skillOverrides"], {"a": "off"})
        self.assertTrue(self.settings.read_text().endswith("}\n"))

    def test_write_key_keeps_the_file_indent(self):
        for indent in (4, "\t"):
            self.settings.parent.mkdir(parents=True, exist_ok=True)
            self.settings.write_text(json.dumps({"model": "x"}, indent=indent) + "\n")
            owned.write_key(self.settings, "skillOverrides", {"a": "off"}, False)
            want = {"model": "x", "skillOverrides": {"a": "off"}}
            self.assertEqual(
                self.settings.read_text(), json.dumps(want, indent=indent) + "\n"
            )

    def test_write_key_empty_removes_key(self):
        self.seed()
        owned.write_key(self.settings, "skillOverrides", {"a": "off"}, False)
        self.assertTrue(owned.write_key(self.settings, "skillOverrides", {}, False))
        self.assertNotIn("skillOverrides", json.loads(self.settings.read_text()))

    def test_write_key_no_change_returns_false(self):
        self.seed()
        owned.write_key(self.settings, "skillOverrides", {"a": "off"}, False)
        before = self.settings.read_bytes()
        self.assertFalse(
            owned.write_key(self.settings, "skillOverrides", {"a": "off"}, False)
        )
        self.assertEqual(self.settings.read_bytes(), before)

    def test_write_key_list_round_trip(self):
        before = self.seed()
        self.assertTrue(
            owned.write_key(self.settings, "disabledSkills", ["a", "b"], False)
        )
        self.assertEqual(owned.read_list(self.settings, "disabledSkills"), ["a", "b"])
        after = json.loads(self.settings.read_text())
        self.assertEqual(list(after), [*before, "disabledSkills"])

    def test_write_key_empty_list_removes_key(self):
        self.seed()
        owned.write_key(self.settings, "disabledSkills", ["a"], False)
        self.assertTrue(owned.write_key(self.settings, "disabledSkills", [], False))
        self.assertNotIn("disabledSkills", json.loads(self.settings.read_text()))

    def test_write_key_empty_list_on_missing_key_is_no_change(self):
        self.seed()
        before = self.settings.read_bytes()
        self.assertFalse(owned.write_key(self.settings, "disabledSkills", [], False))
        self.assertEqual(self.settings.read_bytes(), before)

    def test_read_list_refuses_another_shape(self):
        for bad in ("a", {"a": True}, ["a", 1]):
            with self.subTest(bad=bad):
                self.settings.parent.mkdir(parents=True, exist_ok=True)
                self.settings.write_text(json.dumps({"disabledSkills": bad}))
                with self.assertRaisesRegex(ValueError, "disabledSkills") as ctx:
                    owned.read_list(self.settings, "disabledSkills")
                self.assertTrue(str(ctx.exception).startswith(str(self.settings)))

    def test_read_list_without_the_key_is_empty(self):
        self.seed()
        self.assertEqual(owned.read_list(self.settings, "disabledSkills"), [])

    def test_read_list_sorts(self):
        self.settings.parent.mkdir(parents=True, exist_ok=True)
        self.settings.write_text(json.dumps({"disabledSkills": ["b", "a"]}))
        self.assertEqual(owned.read_list(self.settings, "disabledSkills"), ["a", "b"])

    def test_write_key_empty_on_missing_file_creates_nothing(self):
        self.assertFalse(owned.write_key(self.settings, "skillOverrides", {}, False))
        self.assertFalse(self.settings.exists())

    def test_write_key_creates_parent_folders(self):
        self.assertTrue(
            owned.write_key(self.settings, "skillOverrides", {"a": "off"}, False)
        )
        self.assertEqual(owned.read_key(self.settings, "skillOverrides"), {"a": "off"})

    def test_write_key_dry_run_writes_nothing(self):
        self.seed()
        before = self.settings.read_bytes()
        self.assertTrue(
            owned.write_key(self.settings, "skillOverrides", {"a": "off"}, True)
        )
        self.assertEqual(self.settings.read_bytes(), before)

    def test_failed_write_leaves_settings_intact(self):
        self.seed()
        before = self.settings.read_bytes()
        real = Path.write_text

        def broken(path, data, *args, **kwargs):
            real(path, data[:5])
            raise OSError("disk full")

        with mock.patch.object(Path, "write_text", broken):
            with self.assertRaises(OSError):
                owned.write_key(self.settings, "skillOverrides", {"a": "off"}, False)
        self.assertEqual(self.settings.read_bytes(), before)
        self.assertEqual(
            sorted(p.name for p in self.settings.parent.iterdir()), ["settings.json"]
        )

    def test_write_key_through_symlink_keeps_link(self):
        real = self.dir / "dotfiles" / "settings.json"
        real.parent.mkdir()
        real.write_text('{"model": "x"}\n')
        self.settings.parent.mkdir(parents=True)
        self.settings.symlink_to(real)
        owned.write_key(self.settings, "skillOverrides", {"a": "off"}, False)
        self.assertTrue(self.settings.is_symlink())
        self.assertEqual(json.loads(real.read_text())["skillOverrides"], {"a": "off"})

    def test_read_key_absent_is_empty(self):
        self.assertEqual(owned.read_key(self.settings, "skillOverrides"), {})

    def test_read_key_bad_json_names_file(self):
        self.settings.parent.mkdir(parents=True)
        self.settings.write_text("{oops")
        with self.assertRaises(ValueError) as ctx:
            owned.read_key(self.settings, "skillOverrides")
        self.assertIn(str(self.settings), str(ctx.exception))


class BlockTests(Base):
    def test_memory_line_text(self):
        self.assertEqual(
            owned.memory_line({"recall": "claude-mem", "continuity": "none"}),
            "Memory: continuity uses no tool. Recall uses claude-mem.",
        )

    def test_memory_line_none(self):
        self.assertIsNone(owned.memory_line(None))

    def test_memory_line_empty_is_none(self):
        self.assertIsNone(owned.memory_line({}))

    def test_block_append_replace_remove(self):
        original = "# Prefs\n\nKeep this.\n"
        self.md.write_text(original)
        self.assertTrue(owned.write_block(self.md, "Memory: a uses b.", False))
        text = self.md.read_text()
        self.assertTrue(text.startswith(original))
        self.assertEqual(owned.read_block(self.md), "Memory: a uses b.")

        self.md.write_text(text + "\nAfter.\n")
        self.assertTrue(owned.write_block(self.md, "Memory: a uses c.", False))
        text = self.md.read_text()
        self.assertTrue(text.startswith(original))
        self.assertTrue(text.endswith("\nAfter.\n"))
        self.assertEqual(owned.read_block(self.md), "Memory: a uses c.")

        self.assertTrue(owned.write_block(self.md, None, False))
        text = self.md.read_text()
        self.assertNotIn(owned.BEGIN, text)
        self.assertTrue(text.startswith(original))
        self.assertTrue(text.endswith("After.\n"))

    def test_block_append_then_remove_restores_bytes(self):
        original = "Line one.\nLine two.\n"
        self.md.write_text(original)
        owned.write_block(self.md, "Memory: a uses b.", False)
        owned.write_block(self.md, None, False)
        self.assertEqual(self.md.read_text(), original)

    def test_splice_keeps_sibling_block_separated(self):
        text = "Prose.\n\n<!-- other:begin -->\nx\n<!-- other:end -->\n"
        block = f"{owned.BEGIN} -->\nMemory: a uses b.\n{owned.END}\n"
        once = owned.splice(text, block)
        self.assertIn("<!-- other:end -->\n\n" + owned.BEGIN, once)
        self.assertEqual(owned.splice(once, block), once)
        self.assertTrue(once.startswith(text))

    def test_marker_follows_house_shape(self):
        self.assertEqual(owned.BEGIN, "<!-- skill-routing:begin")
        self.assertEqual(owned.END, "<!-- skill-routing:end -->")

    def test_unpaired_marker_raises_naming_file(self):
        self.md.write_text(f"x\n{owned.BEGIN} -->\nMemory: a uses b.\n")
        with self.assertRaises(ValueError) as ctx:
            owned.read_block(self.md)
        self.assertIn(str(self.md), str(ctx.exception))

    def test_selftest_flag_passes(self):
        proc = subprocess.run(
            [sys.executable, str(Path(owned.__file__)), "--selftest"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("owned.py selftest", proc.stdout)
        self.assertIn(" 0 failed", proc.stdout)

    def test_block_unchanged_returns_false(self):
        self.md.write_text("x\n")
        owned.write_block(self.md, "Memory: a uses b.", False)
        self.assertFalse(owned.write_block(self.md, "Memory: a uses b.", False))
        self.assertFalse(owned.write_block(self.dir / "none.md", None, False))

    def test_block_dry_run_writes_nothing(self):
        self.md.write_text("x\n")
        self.assertTrue(owned.write_block(self.md, "Memory: a uses b.", True))
        self.assertEqual(self.md.read_text(), "x\n")


class RecordTests(Base):
    def test_fingerprint_stable_across_key_order(self):
        self.assertEqual(
            owned.fingerprint({"a": "off", "b": "on"}),
            owned.fingerprint({"b": "on", "a": "off"}),
        )
        self.assertEqual(len(owned.fingerprint({})), 16)

    def test_record_round_trip(self):
        self.assertEqual(owned.load_record(self.dir), {})
        owned.save_record(self.dir, {"/x#skillOverrides": "abc"})
        self.assertEqual(owned.load_record(self.dir), {"/x#skillOverrides": "abc"})
        self.assertTrue((self.dir / owned.RECORD).is_file())


class PointerTests(Base):
    def setUp(self):
        super().setUp()
        self.ptr = self.dir / "repo" / ".claude" / "skills" / "pack-x" / "SKILL.md"

    def test_write_pointer_creates_and_removes(self):
        self.assertTrue(owned.write_pointer(self.ptr, "text\n", False))
        self.assertEqual(owned.read_pointer(self.ptr), "text\n")
        self.assertFalse(owned.write_pointer(self.ptr, "text\n", False))
        self.assertTrue(owned.write_pointer(self.ptr, None, False))
        self.assertFalse(self.ptr.exists())
        self.assertFalse(self.ptr.parent.exists())
        self.assertTrue(self.ptr.parent.parent.is_dir())
        self.assertIsNone(owned.read_pointer(self.ptr))

    def test_remove_keeps_folder_with_other_files(self):
        owned.write_pointer(self.ptr, "text\n", False)
        (self.ptr.parent / "notes.md").write_text("mine\n")
        self.assertTrue(owned.write_pointer(self.ptr, None, False))
        self.assertFalse(self.ptr.exists())
        self.assertTrue((self.ptr.parent / "notes.md").is_file())

    def test_remove_missing_is_no_change(self):
        self.assertFalse(owned.write_pointer(self.ptr, None, False))

    def test_write_pointer_dry_run_writes_nothing(self):
        self.assertTrue(owned.write_pointer(self.ptr, "text\n", True))
        self.assertFalse(self.ptr.exists())
        owned.write_pointer(self.ptr, "text\n", False)
        self.assertTrue(owned.write_pointer(self.ptr, None, True))
        self.assertTrue(self.ptr.exists())


if __name__ == "__main__":
    unittest.main()
