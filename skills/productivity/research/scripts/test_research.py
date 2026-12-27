#!/usr/bin/env python3
"""Tests for research.py. A fake `agy` stands first in PATH, so no test spends quota.

Run: python3 -I test_research.py
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import research  # noqa: E402

CLI = HERE / "research.py"
# The real `agy` spends quota and sends the question to Google. When the first `agy` in PATH cannot
# start, the system tries the next one. So no folder with an `agy` stays in PATH.
SAFE_PATH = [
    d
    for d in os.environ["PATH"].split(os.pathsep)
    if d and not os.path.lexists(os.path.join(d, "agy"))
]

FAKE = r"""
import json, os, subprocess, sys, time

mode = os.environ["FAKE_MODE"]
log = {"argv": sys.argv[1:], "cwd": os.listdir("."), "pwd": os.getcwd()}
if mode == "hang":
    log["child"] = subprocess.Popen(["sleep", "60"]).pid
with open(os.environ["FAKE_LOG"], "w") as f:
    json.dump(log, f)


def say(event):
    print(json.dumps(event), flush=True)


def search(state="DONE"):
    step = {"state": state, "step_type": "tool", "tool_name": "search_web"}
    say({"event": "step_update", "step_update": step})


def result(status="SUCCESS", **more):
    say({"event": "result", "result": {"status": status, "response": "", **more}})


def claim(text, url):
    return {"claim": text, "url": url, "source_date": "unknown", "source_type": "official"}


GOOD = {"claims": [claim("A", "https://example.com/a"), claim("B", "see above")], "gaps": ["g"]}

say({"event": "init", "init": {"tools": ["search_web"]}})
search("ACTIVE")
if mode == "hang":
    time.sleep(60)
if mode != "no-search":
    search()
if mode in ("good", "no-search"):
    result(structured_output=GOOD)
elif mode == "noise":
    print("warning: x", flush=True)
    result(structured_output=GOOD)
elif mode == "writes":
    open("left.txt", "w").close()
    result(structured_output=GOOD)
elif mode == "error-status":
    result("ERROR", error="quota is used up")
elif mode == "exit-3":
    sys.stderr.write("not signed in\n")
    sys.exit(3)
elif mode == "no-claims":
    result(structured_output={"claims": [], "gaps": []})
elif mode == "only-bad-urls":
    result(structured_output={"claims": [claim("B", "see above")], "gaps": []})
elif mode == "empty":
    result()
elif mode == "not-an-object":
    result(structured_output=["A"])
elif mode == "text-only":
    result(response="Here is what I found.")
elif mode == "odd-claims":
    result(structured_output={"claims": ["A", {"claim": "C"}, claim("A", "https://example.com/a")]})
elif mode == "lingers":
    result(structured_output=GOOD)
    log["child"] = subprocess.Popen(["sleep", "60"]).pid
    with open(os.environ["FAKE_LOG"], "w") as f:
        json.dump(log, f)
elif mode == "flood":
    page = "https://example.com/a"
    many = [claim("x" * 100000, page)] + [{**claim("A", page), "more": "x" * 100000}] * 50
    result(structured_output={"claims": many, "gaps": ["g" * 100000] * 50})
elif mode == "odd-gaps":
    result(structured_output={**GOOD, "gaps": "none"})
"""


class Command(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.log_path = self.tmp / "log.json"
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.fake = self.bin / "agy"
        self.fake.write_text(f"#!{sys.executable} -I\n{FAKE}")
        self.fake.chmod(0o755)
        (self.tmp / "work").mkdir()

    def env(self, mode, path=None):
        path = path or os.pathsep.join([str(self.bin), *SAFE_PATH])
        return {
            **os.environ,
            "PATH": path,
            "TMPDIR": str(self.tmp / "work"),
            "FAKE_MODE": mode,
            "FAKE_LOG": str(self.log_path),
        }

    def run_cli(self, mode, *args, question="What is new?", path=None):
        env = self.env(mode, path)
        return subprocess.run(
            [sys.executable, "-I", str(CLI), *args],
            input=question,
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )

    def log(self):
        return json.loads(self.log_path.read_text())

    def wait_gone(self, pid, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            os.kill(pid, 0)
            time.sleep(0.05)

    def test_good_run_prints_claims_and_counts(self):
        r = self.run_cli("good")
        d = json.loads(r.stdout)
        self.assertEqual(
            (r.returncode, d["status"], d["searches"], d["dropped"]), (0, "ok", 1, 1)
        )
        self.assertEqual([c["url"] for c in d["claims"]], ["https://example.com/a"])
        self.assertEqual(d["gaps"], ["g"])
        self.assertIsInstance(d["seconds"], int)

    def test_each_failure_has_its_reason(self):
        for mode, reason in (
            ("error-status", "error"),
            ("exit-3", "error"),
            ("no-search", "no-search"),
            ("empty", "empty"),
            ("no-claims", "empty"),
            ("only-bad-urls", "empty"),
            ("no-result", "bad-output"),
            ("not-an-object", "bad-output"),
            ("text-only", "bad-output"),
        ):
            with self.subTest(mode):
                r = self.run_cli(mode)
                d = json.loads(r.stdout)
                self.assertEqual(
                    (r.returncode, d["status"], d["reason"]), (1, "failed", reason)
                )
                self.assertNotIn("claims", d)

    def test_failure_detail_holds_the_words_of_agy(self):
        self.assertIn(
            "quota", json.loads(self.run_cli("error-status").stdout)["detail"]
        )
        self.assertIn("signed in", json.loads(self.run_cli("exit-3").stdout)["detail"])

    def test_claims_that_do_not_fit_are_dropped(self):
        d = json.loads(self.run_cli("odd-claims").stdout)
        self.assertEqual((len(d["claims"]), d["dropped"], d["gaps"]), (1, 2, []))

    def test_missing_agy(self):
        empty = self.tmp / "none"
        empty.mkdir()
        r = self.run_cli("good", path=str(empty))
        self.assertEqual((r.returncode, json.loads(r.stdout)["reason"]), (1, "no-agy"))

    def test_log_line_between_events(self):
        r = self.run_cli("noise")
        self.assertEqual((r.returncode, json.loads(r.stdout)["status"]), (0, "ok"))

    def test_call_is_locked_down(self):
        self.run_cli("good")
        log = self.log()
        self.assertEqual(log["cwd"], [])
        a = log["argv"]
        self.assertEqual(
            json.loads(a[a.index("--settings") + 1]),
            {"permissions": {"deny": list(research.DENY)}},
        )
        self.assertEqual(
            research.DENY,
            (
                "read_file(*)",
                "write_file(*)",
                "read_url(*)",
                "command(*)",
                "mcp(*)",
                "execute_url(*)",
                "download_url(*)",
            ),
        )
        self.assertNotIn("--dangerously-skip-permissions", a)
        self.assertIn("--disable-slash-commands", a)
        self.assertTrue(a[a.index("-p") + 1].endswith("Question:\nWhat is new?"))

    def test_model_is_passed_only_when_given(self):
        self.run_cli("good")
        self.assertNotIn("--model", self.log()["argv"])
        self.run_cli("good", "--model", "m1")
        a = self.log()["argv"]
        self.assertEqual(a[a.index("--model") + 1], "m1")

    def test_timeout_stops_agy_and_its_child(self):
        r = self.run_cli("hang", "--minutes", "0.02")
        self.assertEqual((r.returncode, json.loads(r.stdout)["reason"]), (1, "timeout"))
        with self.assertRaises(ProcessLookupError):
            self.wait_gone(self.log()["child"], seconds=5)

    def test_a_stopped_script_stops_agy_too(self):
        for sig in (signal.SIGTERM, signal.SIGHUP):
            with self.subTest(sig):
                self.stop_with(sig)
                self.log_path.write_text("")

    def stop_with(self, sig):
        env = self.env("hang")
        proc = subprocess.Popen(
            [sys.executable, "-I", str(CLI)],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=env,
        )
        proc.stdin.write(b"What is new?")
        proc.stdin.close()
        end = time.monotonic() + 10
        while time.monotonic() < end:
            if self.log_path.exists() and self.log_path.stat().st_size:
                break
            time.sleep(0.05)
        proc.send_signal(sig)
        proc.wait(timeout=10)
        with self.assertRaises(ProcessLookupError):
            self.wait_gone(self.log()["child"], seconds=5)

    def test_a_child_that_holds_the_output_open_does_not_cost_the_result(self):
        r = self.run_cli("lingers", "--minutes", "0.05")
        self.assertEqual((r.returncode, json.loads(r.stdout)["status"]), (0, "ok"))
        with self.assertRaises(ProcessLookupError):
            self.wait_gone(self.log()["child"], seconds=5)

    def test_a_flood_is_cut(self):
        r = self.run_cli("flood")
        d = json.loads(r.stdout)
        self.assertEqual((len(d["claims"]), d["dropped"]), (12, 39))
        self.assertLess(len(r.stdout), 20000)

    def test_gaps_are_always_a_list(self):
        self.assertEqual(json.loads(self.run_cli("odd-gaps").stdout)["gaps"], [])

    def test_agy_that_cannot_start_is_an_error(self):
        self.fake.write_bytes(b"\x00\x01 not a program")
        r = self.run_cli("good")
        self.assertEqual((r.returncode, json.loads(r.stdout)["reason"]), (1, "error"))

    def test_agy_limit_is_later_than_ours_and_never_zero(self):
        a = research.argv("q", 0.5, None)
        self.assertEqual(a[a.index("--print-timeout") + 1], "31s")

    def test_usage_errors_start_no_call(self):
        for args, question in (
            (["--minutes", "0"], "q"),
            (["--minutes", "16"], "q"),
            (["--minutes", "nan"], "q"),
            ([], "  "),
            ([], "x" * 2001),
            ([], "a\0b"),
        ):
            with self.subTest(args=args, size=len(question)):
                r = self.run_cli("good", *args, question=question)
                self.assertEqual(r.returncode, 2)
                self.assertFalse(self.log_path.exists())

    def test_empty_folder_is_removed(self):
        self.run_cli("good")
        self.assertFalse(Path(self.log()["pwd"]).exists())

    def test_folder_with_a_file_stays(self):
        r = self.run_cli("writes")
        folder = self.log()["pwd"]
        self.assertEqual(r.returncode, 0)
        self.assertTrue(Path(folder, "left.txt").exists())
        self.assertIn(folder, r.stderr)


if __name__ == "__main__":
    unittest.main()
