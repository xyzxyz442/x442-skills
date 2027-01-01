#!/usr/bin/env python3
"""Tests for gate.py, with the stub scanner in testdata/ on PATH.

Run: python3 -I test_gate.py
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import gate  # noqa: E402

DAY = date(2026, 12, 15)


def canned(verdict: str) -> str:
    issue = {
        "id": "E1",
        "location": {"file": "SKILL.md", "start_line": 1},
        "match_fingerprint": "fp",
    }
    return json.dumps(
        {"risk_assessment": {"score": 50, "recommendation": verdict}, "issues": [issue]}
    )


class Gate(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.old_env = dict(os.environ)
        os.environ["PATH"] = str(HERE / "testdata") + os.pathsep + "/usr/bin:/bin"
        self.root = self.tmp / "audit"
        self.src = self.tmp / "acme-pack"
        self.add_skill("one")

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.old_env)

    def add_skill(
        self, name: str, marker: str | None = None, content: str = ""
    ) -> Path:
        folder = self.src / "skills" / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "SKILL.md").write_text(f"---\nname: acme-{name}\n---\nbody\n")
        if marker:
            (folder / marker).write_text(content)
        return folder

    def run_gate(self, source=None, timeout=30):
        return gate.gate(str(source or self.src), self.root, timeout, DAY)

    def test_folder_safe(self):
        code, text = self.run_gate()
        self.assertEqual(code, 0)
        self.assertIn("SAFE", text)
        self.assertTrue(
            (
                self.root
                / "gate"
                / "acme-pack-2026-12-15"
                / "source"
                / "skills"
                / "one"
                / "SKILL.md"
            ).is_file()
        )

    def test_link_out_of_the_source_is_caution(self):
        outside = self.tmp / "outside"
        outside.mkdir()
        os.symlink(outside, self.src / "skills" / "one" / "ref")
        code, text = self.run_gate()
        self.assertEqual(code, 1)
        self.assertIn("Verdict: CAUTION", text)
        self.assertIn("skills/one/ref", text)

    def test_link_inside_the_source_is_fine(self):
        os.symlink("SKILL.md", self.src / "skills" / "one" / "alias.md")
        self.assertEqual(self.run_gate()[0], 0)

    def test_zip_link_member_is_caution(self):
        zpath = self.tmp / "acme.zip"
        with zipfile.ZipFile(zpath, "w") as z:
            z.writestr("skills/one/SKILL.md", "---\nname: acme-one\n---\nbody\n")
            info = zipfile.ZipInfo("skills/one/ref")
            info.external_attr = 0o120777 << 16
            z.writestr(info, "/etc")
        code, text = self.run_gate(zpath)
        self.assertEqual(code, 1)
        self.assertIn("skills/one/ref", text)

    def fake_git(self, body: str) -> Path:
        bindir = self.tmp / "bin"
        bindir.mkdir(exist_ok=True)
        git = bindir / "git"
        git.write_text("#!/bin/sh\n" + body + "\n")
        git.chmod(0o755)
        os.environ["PATH"] = str(bindir) + os.pathsep + os.environ["PATH"]
        return self.tmp / "git.log"

    def test_clone_guards_its_arguments_and_ssh(self):
        log = self.fake_git(
            'printf "%s\\n" "$@" > "$GIT_LOG"; echo "$GIT_SSH_COMMAND" >> "$GIT_LOG"; exit 1'
        )
        os.environ["GIT_LOG"] = str(self.tmp / "git.log")
        os.environ["GIT_SSH_COMMAND"] = "ssh -i acme-key"
        code, text = self.run_gate("https://example.invalid/acme/pack.git")
        self.assertEqual(code, 2)
        args = log.read_text().splitlines()
        self.assertEqual(
            args[args.index("--") + 1], "https://example.invalid/acme/pack.git"
        )
        self.assertEqual(args[-1], "ssh -i acme-key")

    def test_clone_has_a_time_limit(self):
        pidfile = self.tmp / "child.pid"
        # The child gives up the output pipe. If it kept the pipe, a gate that kills only git would
        # wait for the child to end by itself, and this test would pass.
        self.fake_git('sleep 60 >/dev/null 2>&1 & echo $! > "%s"; wait' % pidfile)
        old = gate.CLONE_TIMEOUT
        try:
            # On a loaded machine a short limit can end before git has started its child. Such a
            # run proves nothing, so try again with a longer limit.
            for gate.CLONE_TIMEOUT in (1, 5, 25):
                code, text = self.run_gate("https://example.invalid/acme/pack.git")
                self.assertEqual(code, 2)
                self.assertIn("timed out", text)
                if pidfile.is_file() and pidfile.read_text().strip():
                    break
            else:
                self.fail("the fake git never started its child process")
        finally:
            gate.CLONE_TIMEOUT = old
        pid = int(pidfile.read_text())
        for _ in range(50):
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                break
            time.sleep(0.1)
        else:
            os.kill(pid, 9)
            self.fail("the clone's child process outlived the timeout")

    def test_zip_over_the_size_limit_is_refused(self):
        zpath = self.tmp / "big.zip"
        with zipfile.ZipFile(zpath, "w") as z:
            z.writestr("skills/one/SKILL.md", "x" * 100)
        old, gate.ZIP_LIMIT = gate.ZIP_LIMIT, 10
        try:
            code, text = self.run_gate(zpath)
        finally:
            gate.ZIP_LIMIT = old
        self.assertEqual(code, 2)
        self.assertIn("larger than", text)

    def test_worst_wins(self):
        self.add_skill("two", ".stub-report.json", canned("CAUTION"))
        code, text = self.run_gate()
        self.assertEqual(code, 1)
        self.assertIn("Verdict: CAUTION", text)
        self.assertIn("E1|SKILL.md|fp", text)

    def test_root_only(self):
        bare = self.tmp / "acme-plugin"
        bare.mkdir()
        (bare / ".stub-report.json").write_text(canned("DO_NOT_INSTALL"))
        code, text = self.run_gate(bare)
        self.assertEqual(code, 1)
        self.assertIn("Verdict: DO_NOT_INSTALL", text)

    def test_timeout_is_2(self):
        self.add_skill("slow", ".stub-sleep", "5")
        code, text = self.run_gate(timeout=1)
        self.assertEqual(code, 2)
        self.assertIn("timed out", text)

    def test_no_scanner_is_2(self):
        os.environ["PATH"] = "/usr/bin:/bin"
        code, text = self.run_gate()
        self.assertEqual(code, 2)
        self.assertIn("uv tool install", text)

    def test_zip(self):
        archive = self.tmp / "acme-pack.zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.write(self.src / "skills" / "one" / "SKILL.md", "skills/one/SKILL.md")
        code, _ = self.run_gate(archive)
        self.assertEqual(code, 0)

    def test_zip_escape_refused(self):
        archive = self.tmp / "evil.zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr(os.pardir + "/outside.txt", "x")  # a member that escapes
        code, text = self.run_gate(archive)
        self.assertEqual(code, 2)
        self.assertFalse((self.root / "gate" / "outside.txt").exists())

    def test_git_url(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")

        def g(*a):
            subprocess.run(
                ["git", "-C", str(self.src), *a],
                check=True,
                capture_output=True,
                env=env,
            )

        g("init", "-q")
        g("add", "-A")
        g(
            "-c",
            "user.name=t",
            "-c",
            "user.email=t@t",
            "-c",
            "commit.gpgsign=false",
            "commit",
            "-qm",
            "x",
        )
        code, _ = self.run_gate("file://" + str(self.src))
        self.assertEqual(code, 0)
        self.assertTrue(
            (
                self.root
                / "gate"
                / "acme-pack-2026-12-15"
                / "source"
                / "skills"
                / "one"
            ).is_dir()
        )

    def test_second_gate_same_day(self):
        self.run_gate()
        self.run_gate()
        self.assertTrue((self.root / "gate" / "acme-pack-2026-12-15-2").is_dir())

    def test_never_runs_source(self):
        marker = self.tmp / "ran"
        script = self.src / "install.sh"
        script.write_text(f"#!/bin/sh\ntouch {marker}\n")
        script.chmod(0o755)
        self.run_gate()
        self.assertFalse(marker.exists())


if __name__ == "__main__":
    unittest.main()
