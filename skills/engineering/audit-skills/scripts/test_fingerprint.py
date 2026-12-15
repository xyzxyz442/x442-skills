#!/usr/bin/env python3
"""Tests for fingerprint.py.

Run: python3 -I test_fingerprint.py
"""

from __future__ import annotations

import hashlib
import os
import random
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fingerprint  # noqa: E402


def issue(**kw) -> dict:
    base = {"id": "AE1", "location": {"file": "SKILL.md", "start_line": 12}}
    base.update(kw)
    return base


class Identity(unittest.TestCase):
    def test_identity_prefers_match_fingerprint(self):
        got = fingerprint.identity(issue(match_fingerprint="abc", code_snippet="x"))
        self.assertEqual(got, "AE1|SKILL.md|abc")

    def test_identity_falls_back_to_snippet(self):
        want = hashlib.sha256(b"a b c").hexdigest()[:12]
        got = fingerprint.identity(issue(code_snippet="a  b\n c"))
        self.assertEqual(got, "AE1|SKILL.md|" + want)

    def test_identity_falls_back_to_line(self):
        self.assertEqual(fingerprint.identity(issue()), "AE1|SKILL.md|line:12")

    def test_findings_counts_duplicates(self):
        report = {"issues": [issue(match_fingerprint="f")] * 3}
        self.assertEqual(fingerprint.findings(report), {"AE1|SKILL.md|f": 3})


class FolderHash(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.skill = self.tmp / "skill"
        self.skill.mkdir()
        (self.skill / "SKILL.md").write_text("---\nname: acme-a\n---\nbody\n")

    def test_folder_hash_ignores_line_noise(self):
        before = fingerprint.folder_hash(self.skill)
        for rel in (".git/HEAD", ".DS_Store"):
            p = self.skill / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("noise")
        self.assertEqual(fingerprint.folder_hash(self.skill), before)
        (self.skill / "SKILL.md").write_text("---\nname: acme-a\n---\nbodY\n")
        self.assertNotEqual(fingerprint.folder_hash(self.skill), before)

    def test_folder_hash_sees_compiled_python(self):
        before = fingerprint.folder_hash(self.skill)
        pyc = self.skill / "scripts" / "__pycache__" / "mod.cpython-312.pyc"
        pyc.parent.mkdir(parents=True)
        pyc.write_bytes(b"planted")
        self.assertNotEqual(fingerprint.folder_hash(self.skill), before)

    @unittest.skipIf(os.geteuid() == 0, "root reads every folder")
    def test_folder_hash_sees_an_unreadable_folder(self):
        sub = self.skill / "refs"
        sub.mkdir()
        (sub / "a.md").write_text("a")
        sub.chmod(0)
        try:
            locked = fingerprint.folder_hash(self.skill)
        finally:
            sub.chmod(0o755)
        (sub / "a.md").unlink()
        sub.rmdir()
        self.assertNotEqual(locked, fingerprint.folder_hash(self.skill))

    def test_folder_hash_symlink_not_followed(self):
        outside = self.tmp / "outside.txt"
        outside.write_text("one")
        os.symlink(outside, self.skill / "link")
        before = fingerprint.folder_hash(self.skill)
        outside.write_text("two")
        self.assertEqual(fingerprint.folder_hash(self.skill), before)


class InstallHash(unittest.TestCase):
    def test_install_hash_order_independent(self):
        rows = [{"skill": f"acme-{i}", "hash": f"h{i}"} for i in range(5)]
        plugins = [
            {
                "key": "acme-plugin@acme",
                "version": "1.0.0",
                "git_commit": "c0ffee",
                "enabled": True,
            },
            {
                "key": "acme-lsp@acme",
                "version": "2.0.0",
                "git_commit": None,
                "enabled": False,
            },
        ]
        first = fingerprint.install_hash(rows, plugins)
        shuffled = rows[:]
        random.Random(1).shuffle(shuffled)
        self.assertEqual(
            fingerprint.install_hash(shuffled, list(reversed(plugins))), first
        )

    def test_install_hash_sees_disable(self):
        plugins = [{"key": "k", "version": "1", "git_commit": "c", "enabled": True}]
        off = [dict(plugins[0], enabled=False)]
        self.assertNotEqual(
            fingerprint.install_hash([], plugins), fingerprint.install_hash([], off)
        )


if __name__ == "__main__":
    unittest.main()
