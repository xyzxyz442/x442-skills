#!/usr/bin/env python3
"""Tests for run-afk.py, with testdata/fake-claude, a scratch repository and a scratch board.

A fake `claude`, `pmset` and `caffeinate` come first on PATH. HOME points into a temporary folder,
so no test touches the real board, the real ~/.agents or a real claude. The inherited HANDOFF_*,
GIT_*, CLAUDE* and XDG_* variables are cleared first. A fake session does its work with a small
script (`worker.py`) that commits, and writes the filled brief copy the way a real session does.

Run: python3 -I test_run_afk.py
"""

from __future__ import annotations

import contextlib
import dataclasses
import importlib.util
import io
import json
import os
import pty
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import test_board  # noqa: E402
import report  # noqa: E402
import afkconfig  # noqa: E402
import board  # noqa: E402
import chain  # noqa: E402
import common  # noqa: E402
import guard  # noqa: E402
import lock as afk_lock  # noqa: E402
import plan as afk_plan  # noqa: E402
import procs  # noqa: E402
import retro  # noqa: E402
import run as afk_run  # noqa: E402

SCRIPT = HERE / "run-afk.py"
spec = importlib.util.spec_from_file_location("run_afk", SCRIPT)
run_afk = importlib.util.module_from_spec(spec)
sys.modules["run_afk"] = run_afk
spec.loader.exec_module(run_afk)

FAKE = HERE / "testdata" / "fake-claude"
WORKER_RULES = (
    HERE.parents[2] / "engineering" / "setup-delegate-agent" / "assets" / "worker.md"
)
FAR = "2099-01-01T00:00:00+00:00"

WORKER_PY = """
import glob, json, os, subprocess, sys

a = json.loads(sys.argv[1])
sys.path.insert(0, a["here"])
hid = a["id"]


def sh(cmd):
    subprocess.run(cmd, shell=True, check=True)


for cmd in a["pre"]:
    sh(cmd)
if a["commit"]:
    sh("git add -A && git commit -q -m 'feat(feature): work'")
for cmd in a["post"]:
    sh(cmd)
if a["brief"]:
    from test_board import fill

    found = sorted(
        glob.glob(os.path.expanduser(f"~/.agents/afk/runs/*/{hid}-build/brief/{hid}.brief.md"))
    )
    text = fill(open(found[-1]).read(), a["status"], a["evidence"], a["calls"])
    os.makedirs(".agents/afk", exist_ok=True)
    with open(f".agents/afk/{hid}.brief.md", "w") as fh:
        fh.write(text)
"""


# --- the scripted world --------------------------------------------------------------------------


def usage_entry(session=41, weekly=14, reset=FAR) -> dict:

    def row(kind, group, pct):
        return {
            "kind": kind,
            "group": group,
            "percent": pct,
            "resets_at": reset,
            "scope": None,
        }

    return {
        "lines": [
            {"type": "system", "subtype": "init", "apiKeySource": "none"},
            {
                "type": "assistant",
                "usage_report": {
                    "rate_limits": {
                        "limits": [
                            row("session", "session", session),
                            row("weekly_all", "weekly", weekly),
                        ]
                    }
                },
            },
        ]
    }


def result_line(denials=(), **more) -> dict:
    event = {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "result": "done",
        "session_id": "s-1",
        "total_cost_usd": 0.4,
        "num_turns": 3,
        "permission_denials": [
            {"tool_name": "Bash", "tool_input": {"command": cmd}} for cmd in denials
        ],
        "subagent_stats": {"spawned": 1},
    }
    event.update(more)
    return event


def verdict_line(word="ship", findings=0, run=None, **more) -> dict:
    """The entry of a review session that returns this verdict."""
    listed = [
        {
            "axis": "spec",
            "where": f"work.txt:{n}",
            "what": f"defect {n}",
            "command": f"check {n}",
            "output": f"output {n}",
            "change": f"change {n}",
        }
        for n in range(1, findings + 1)
    ]
    data = {
        "word": word,
        "reason": f"because {word}",
        "findings": listed,
        "questions": [],
        "checked": ["work.txt"],
    }
    fields = {"structured_output": data, "total_cost_usd": 0.1, **more}
    entry = {"lines": [result_line(**fields)]}
    return {**entry, "run": run} if run else entry


class FastBoard(board.Board):
    """The real board for every read, and an in-memory stand-in for every write.

    A write of the real CLI costs a second, and a run does six. The tests of the runner's own
    logic use this class. The tests of the write path itself use the real board, and so does
    test_board.py. Each write is recorded, and `held` holds the handoffs that are leased.
    """

    held: set[str] = set()
    handed: list[tuple[str, str]] = []
    states: dict[str, str] = {}
    calls: dict[str, list[str]] = {}
    reports: list[tuple[str, str]] = []
    imported: list[str] = []
    exported: list[str] = []
    touched: list[str] = []

    @classmethod
    def reset(cls) -> None:
        cls.held, cls.handed, cls.states, cls.calls = set(), [], {}, {}
        cls.reports, cls.imported, cls.exported, cls.touched = [], [], [], []

    def export(self, id, branch, out):
        out = Path(out)
        out.mkdir(parents=True, exist_ok=True)
        path = out / f"{id}.brief.md"
        text = test_board.UNFILLED_BRIEF.replace("job-handoff", id)
        path.write_text(text.replace("feature/job", branch))
        self.held.add(id)
        self.exported.append(id)
        return path

    def holds(self, id):
        return id in self.held

    def touch(self, id):
        self.touched.append(id)

    def import_result(self, brief):
        if board.read_result(brief) is None:
            raise board.BoardError("handoff import failed: the brief is not filled")
        self.imported.append(Path(brief).name)

    def set_state(self, id, text, open_calls):
        self.states[id] = text
        self.calls.setdefault(id, []).extend(open_calls)

    def hand_back(self, id, note):
        self.held.discard(id)
        self.handed.append((id, note))

    def file_report(self, run, title, body):
        self.reports.append((title, body))
        return "afk-fake"

    def doc(self, id):
        got = super().doc(id)
        calls = self.calls.get(got.id)
        if not calls:
            return got
        sections = {**got.sections, "Open calls": "\n".join(f"- {c}" for c in calls)}
        return dataclasses.replace(got, sections=sections)


class Result:
    def __init__(self, code, out, err):
        self.code, self.out, self.err = code, out, err


class Base(test_board.Case):
    """The scratch repository, board, fake tools and config for each test."""

    REMOTE = False

    def make_board(self, name, remote=None, **config):
        remote = self.REMOTE if remote is None else remote
        return super().make_board(name, remote=remote, **config)

    def setUp(self):
        # registered first, so that it runs last: after the patch of the environment is undone
        before = dict(os.environ)
        self.addCleanup(lambda: self.assertEqual(dict(os.environ), before))
        super().setUp()
        for key in [k for k in os.environ if k.startswith(("CLAUDE", "XDG_"))]:
            if key != "XDG_DATA_HOME":
                del os.environ[key]
        self.home = self.root / "home"
        # the scratch repository gets the worker rules and a judge, as a real one has
        rules = self.repo / ".agents" / "delegate"
        rules.mkdir(parents=True)
        shutil.copy(WORKER_RULES, rules / "worker.md")
        (self.repo / "harness" / "demo").mkdir(parents=True)
        (self.repo / "harness" / "demo" / "grade_a.py").write_text("print('grade')\n")
        (self.repo / "harness" / "demo" / "grade_b.py").write_text("print('grade')\n")
        self.git(self.repo, "add", "-A")
        self.git(self.repo, "commit", "-q", "-m", "add the rules and a judge")
        self.main_commit = self.git(self.repo, "rev-parse", "main").strip()
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.tool("claude", f'exec {shlex.quote(str(FAKE))} "$@"\n')
        self.tool("pmset", "echo \"Now drawing from '${FAKE_POWER:-AC Power}'\"\n")
        self.tool("caffeinate", 'echo "$@" >> "$FAKE_CAFFEINATE_LOG"\nexec sleep 600\n')
        self.worker = self.root / "worker.py"
        self.worker.write_text(WORKER_PY)
        self.calls = self.root / "calls.jsonl"
        self.caffeinate_log = self.root / "caffeinate.log"
        os.environ.update(
            PATH=f"{self.bin}{os.pathsep}{os.environ['PATH']}",
            FAKE_CLAUDE_CALLS=str(self.calls),
            FAKE_CAFFEINATE_LOG=str(self.caffeinate_log),
        )
        FastBoard.reset()
        self.config(verify="true")
        # the real claude must never run: the fake one is the first on PATH
        self.assertEqual(shutil.which("claude"), str(self.bin / "claude"))
        self.system = "Darwin"
        self.sleeps: list[float] = []
        self.skew = 0.0  # seconds that the injected sleep has "slept"

    def nap(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.skew += seconds

    # --- the world ---

    def tool(self, name: str, body: str) -> None:
        path = self.bin / name
        path.write_text("#!/bin/sh\n" + body)
        path.chmod(0o755)

    def config(self, **fields) -> None:
        path = self.home / ".agents" / "afk.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps({"version": 1, **fields}))

    def script(self, *entries: dict) -> None:
        os.environ["FAKE_CLAUDE_PLAN"] = json.dumps(list(entries))

    def work(
        self,
        id_: str,
        status="done",
        evidence="unit: ran it, ok",
        calls=(),
        commit=True,
        brief=True,
        pre=None,
        post=(),
        denials=(),
        sleep=None,
        reviewed=None,
        **more,
    ) -> dict:
        # each handoff changes something of its own, because it can stand on the one before it
        pre = (f"echo {id_} > work.txt",) if pre is None else pre
        args = dict(
            here=str(HERE),
            id=f"{id_}-handoff",
            status=status,
            evidence=evidence,
            calls=list(calls),
            commit=commit,
            brief=brief,
            pre=list(pre),
            post=list(post),
        )
        entry = {
            "run": f"python3 -I {shlex.quote(str(self.worker))} {shlex.quote(json.dumps(args))}",
            "lines": [result_line(denials, **more)],
            # `turns` adds a review that says ship after a build that ends well
            "reviewed": (
                commit and brief and status != "blocked" and not more
                if reviewed is None
                else reviewed
            ),
        }
        if sleep:
            entry["sleep"] = sleep
        return entry

    def sleepless(self, id_: str) -> dict:
        """A session that ends with no commit and no brief copy."""
        return self.work(id_, commit=False, brief=False, pre=())

    def go(self, *argv: str, answer="yes", **over) -> Result:
        fields = dict(
            ask=lambda prompt: answer,
            system=lambda: self.system,
            clock=lambda: time.time() + self.skew,
            sleep=self.nap,
            tick_seconds=3600,
            poll=0.05,
            grace=1.0,
        )
        fields.update(over)
        env = common.Env(**fields)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = run_afk.main(["--repo", str(self.repo), *argv], env)
        return Result(code, out.getvalue(), err.getvalue())

    # --- looking ---

    def runs(self) -> list[Path]:
        folder = self.home / ".agents" / "afk" / "runs"
        return sorted(folder.iterdir()) if folder.is_dir() else []

    def events(self, run: Path | None = None) -> list[dict]:
        run = run or self.runs()[-1]
        return report.Ledger(run / "ledger.jsonl").events()

    def outcomes(self) -> dict[str, dict]:
        return {e["id"]: e for e in self.events() if e["kind"] == "outcome"}

    def fast(self) -> None:
        """Use the in-memory writes for the rest of this test."""
        FastBoard.reset()
        patcher = mock.patch.object(board, "Board", FastBoard)
        patcher.start()
        self.addCleanup(patcher.stop)

    def leased(self, id_: str) -> bool:
        held = (self.board_dir / ".locks" / f"{id_}-handoff").exists()
        return held or f"{id_}-handoff" in FastBoard.held

    def branches(self) -> list[str]:
        out = self.git(
            self.repo, "for-each-ref", "--format=%(refname:short)", "refs/heads/feature"
        )
        return out.split()

    def tree(self, id_: str) -> Path:
        return self.repo.parent / f"{self.repo.name}-afk-{id_}-handoff"

    def sessions_started(self) -> list[dict]:
        if not self.calls.exists():
            return []
        found = [json.loads(line) for line in self.calls.read_text().splitlines()]
        return [c for c in found if "/usage" not in c["argv"] and "-p" in c["argv"]]

    def report_docs(self) -> list:
        return [*sorted(self.board_dir.glob("afk-*")), *FastBoard.reports]

    def ready(self, *ids: str, **kw) -> None:
        for id_ in ids:
            self.file_doc(id_, **kw)


class Fast(Base):
    """A test of the runner's logic: the writes to the board are in memory."""

    def setUp(self):
        super().setUp()
        self.fast()


def turns(*sessions: dict, usage=usage_entry) -> list[dict]:
    """The calls of a run after the first read: a read, a session and a read for each session."""
    out = []
    for s in sessions:
        for one in [s, verdict_line()] if s.get("reviewed") else [s]:
            out += [usage(), one, usage(44, 15)]
    return out


# --- the plan ------------------------------------------------------------------------------------


class Plans(Base):
    def test_plan_starts_nothing(self):
        self.ready("job", plan=None)
        self.script(usage_entry())
        r = self.go("plan", "job")
        self.assertEqual(r.code, 0, r.err)
        calls = [json.loads(line) for line in self.calls.read_text().splitlines()]
        self.assertEqual(len(calls), 1)
        self.assertIn("/usage", calls[0]["argv"])  # the only call is the usage read
        self.assertFalse(self.leased("job"))
        self.assertEqual(self.branches(), [])
        self.assertFalse(self.tree("job").exists())
        self.assertEqual(self.runs(), [])  # no run folder, no ledger
        self.assertFalse(self.caffeinate_log.exists())
        self.assertEqual(
            self.main_commit, self.git(self.repo, "rev-parse", "main").strip()
        )

    def test_plan_exits_2_when_every_handoff_is_refused(self):
        self.ready("job", plan=None)
        self.script(usage_entry(), usage_entry())
        r = self.go("plan", "nosuch")
        self.assertIn("Refused:", r.out)
        self.assertEqual(r.code, 2, r.out)
        self.assertEqual(self.go("plan", "job", "nosuch").code, 0)

    def test_plan_says_why_a_finished_bundle_has_no_work(self):
        self.ready("one")
        self.cli("new", "pack", "--orchestrator", "--children", "one")
        self.put_field(self.doc_path("one"), "status", "done")
        self.script(usage_entry())
        r = self.go("plan", "pack")
        self.assertEqual(r.code, 2, r.out)
        self.assertIn("none: every handoff that you named is done", r.out)

    def test_no_board_setting_reaches_the_version_check(self):
        seen = self.root / "version.env"
        # names only: a failure prints what is compared, and an environment holds secrets
        names = r"env | sed -n 's/^\(HANDOFF_[A-Z_]*\)=.*/\1/p'"
        self.tool("claude", f"{names} > {shlex.quote(str(seen))}\necho 2.1.352\n")
        with mock.patch.dict(os.environ, HANDOFF_BOARD_PATH="/nowhere"):
            self.assertEqual(
                afk_plan.claude_version(str(self.bin / "claude")), ("2.1.352", None)
            )
        self.assertEqual(seen.read_text(), "")

    def test_plan_prints_unknown_without_history(self):
        self.ready("job")
        self.script(usage_entry())
        r = self.go("plan", "job")
        self.assertIn("feature/job-handoff", r.out)
        self.assertIn(f"{self.repo.name}-afk-job-handoff", r.out)
        self.assertIn("claude-sonnet-5-5", r.out)
        self.assertIn("verify: true", r.out)
        self.assertRegex(
            r.out, r"Past build sessions .*: session unknown, week unknown"
        )
        self.assertIn("sub-agents unknown; ceiling 20", r.out)
        self.assertIn("Use now: session 41 %, week 14 %", r.out)
        self.assertIn(
            "Leave the lid open: a closed lid can still put the Mac to sleep.", r.out
        )

    def test_plan_prints_the_medians_it_measured(self):
        past = self.home / ".agents" / "afk" / "runs" / "20261201-000000"
        past.mkdir(parents=True)
        report.Ledger(past / "ledger.jsonl").add(
            {
                "kind": "session",
                "role": "build",
                "end": "ok",
                "usd": 2.5,
                "minutes": 30.0,
                "before": {"session": 10.0, "weekly": 20.0},
                "after": {"session": 22.0, "weekly": 21.0},
            }
        )
        self.ready("job")
        self.script(usage_entry())
        r = self.go("plan", "job")
        self.assertIn("session 12 points, week 1 points, $2.50, 30 minutes", r.out)

    def test_plan_prints_the_protected_branches_and_warns_when_the_default_is_unknown(
        self,
    ):
        self.ready("job")
        self.script(usage_entry())
        r = self.go("plan", "job")
        self.assertEqual(r.code, 0, r.err)
        self.assertIn("Protected branches: main, master, develop, release/*\n", r.out)
        self.assertIn(
            "The default branch of the remote is unknown. It is protected only when a "
            "pattern in the list matches it. Run `git remote set-head origin --auto` to record it.",
            r.out,
        )

    def test_plan_names_the_default_branch_that_the_clone_records(self):
        bare = self.root / "code-origin.git"
        self.git(self.root, "init", "-q", "--bare", "-b", "trunk", str(bare))
        self.git(self.repo, "remote", "add", "origin", str(bare))
        self.git(self.repo, "branch", "-m", "main", "trunk")
        self.git(self.repo, "push", "-q", "origin", "trunk")
        self.git(self.repo, "remote", "set-head", "origin", "trunk")
        self.ready("job")
        self.script(usage_entry())
        r = self.go("plan", "job")
        self.assertEqual(r.code, 0, r.err)
        self.assertIn(
            "Protected branches: main, master, develop, release/*, trunk\n", r.out
        )
        self.assertNotIn("is unknown", r.out)

    def test_plan_shows_the_sessions_the_models_and_the_run_branch(self):
        self.ready("one", "two")
        self.script(usage_entry())
        r = self.go("plan", "one", "two")
        self.assertIn("Sessions: at most 8", r.out)  # 2 x (2 + 2 x 1)
        self.assertIn("build and fix claude-sonnet-5-5, effort high", r.out)
        self.assertIn("review claude-opus-5-6, effort high", r.out)
        self.assertIn(f"Run branch: wip/afk-RUN, from {self.main_commit[:12]}", r.out)
        self.assertIn("runs at most 2 times for each handoff", r.out)
        self.assertIn("median time unknown", r.out)
        self.assertNotIn("Plugins off", r.out)
        self.config(
            verify="true", limits={"fixRounds": 0}, reviewPluginsOff=["mem@acme"]
        )
        self.script(usage_entry())
        self.calls.unlink()
        r = self.go("plan", "one", "two")
        self.assertIn("Sessions: at most 4", r.out)
        self.assertIn("Plugins off in a review: mem@acme", r.out)

    def test_plan_prints_the_verify_time_of_this_repository_only(self):
        for name, path, minutes in (
            ("20261201-000000", str(self.repo), 95.0),
            ("20261202-000000", "/another/repo", 1.0),
        ):
            past = self.home / ".agents" / "afk" / "runs" / name
            past.mkdir(parents=True)
            ledger = report.Ledger(past / "ledger.jsonl")
            ledger.add({"kind": "start", "run": name, "repo_path": path})
            ledger.add({"kind": "verify", "id": "x", "exit": 0, "minutes": minutes})
        self.ready("job")
        self.script(usage_entry())
        self.assertIn("median time 95 minutes", self.go("plan", "job").out)

    def test_plan_says_which_handoff_waits_for_another_of_the_run(self):
        self.ready("first")
        self.ready("second", after="first")
        self.ready("third", after="second")
        self.script(usage_entry())
        r = self.go("plan", "first", "second", "third")
        self.assertIn("starts only when first-handoff passes", r.out)
        self.assertIn("starts only when second-handoff passes", r.out)
        self.assertNotIn("BLOCKED", r.out)
        self.script(usage_entry())
        self.calls.unlink()
        # its dependency is not in this run, so nothing can start it or what stands on it
        r = self.go("plan", "second", "third")
        self.assertEqual(r.out.count("BLOCKED, no session"), 2, r.out)

    def test_a_run_branch_that_matches_a_protected_pattern_is_refused_at_plan_time(
        self,
    ):
        self.ready("job")
        self.config(verify="true", branches={"run": "release/afk-{run}"})
        self.script(usage_entry())
        r = self.go("plan", "job")
        self.assertEqual(r.code, 2)
        self.assertIn("protected pattern", r.err)
        # a branch in the way would let every merge of the night fail
        self.config(verify="true")
        self.git(self.repo, "branch", "wip")
        self.script(usage_entry())
        r = self.go("plan", "job")
        self.assertEqual(r.code, 2)
        self.assertIn("the run branch cannot be made", r.out)

    def test_plan_refuses_a_plan_that_needs_too_many_agents(self):
        tasks = "\n".join(f"### Task {n}: step\n" for n in range(1, 9))
        (self.repo / "docs").mkdir()
        (self.repo / "docs" / "big.md").write_text(tasks)
        (self.repo / "docs" / "small.md").write_text("### Task 1: a\n\n### Task 2: b\n")
        self.ready("big", plan="docs/big.md")
        self.ready("small", plan="docs/small.md")
        self.script(usage_entry())
        r = self.go("plan", "big", "small")
        self.assertRegex(
            r.out,
            r"big-handoff — the plan has 8 tasks, so about 25 sub-agents, and agentsPerSession is 20",
        )
        self.assertIn("sub-agents about 7", r.out)  # 2 tasks x 3 + 1
        self.script(usage_entry())
        # a run of only the refused handoff has nothing to start
        r = self.go("run", "big")
        self.assertEqual(r.code, 2)
        self.assertEqual(self.runs(), [])

    def test_plan_refuses_a_handoff_whose_work_branch_is_protected(self):
        self.config(verify="true", branches={"protected": ["main", "feature/job-*"]})
        self.ready("job", "other")
        self.script(usage_entry())
        r = self.go("plan", "job", "other")
        self.assertEqual(r.code, 0, r.err)
        self.assertRegex(
            r.out,
            r"job-handoff — the work branch feature/job-handoff matches the protected "
            r"pattern feature/job-\*",
        )
        self.assertIn("feature/other-handoff", r.out)
        self.assertNotIn("feature/other-handoff matches", r.out)
        self.script(usage_entry())
        # a run of only the refused handoff has nothing to start, and it never says "moved"
        r = self.go("run", "job")
        self.assertEqual(r.code, 2)
        self.assertEqual(self.runs(), [])
        self.assertNotIn("moved", r.out + r.err)

    def test_plan_warns_once_for_a_verify_section_with_no_box(self):
        self.ready("plain", verify="Run the tests and look at the result.")
        self.ready("boxed")
        self.script(usage_entry())
        r = self.go("plan", "plain", "boxed")
        self.assertEqual(r.code, 0, r.err)
        warning = 'WARNING: ## Verify holds no box as "- NAME — HOW", so no evidence is checked'
        self.assertEqual(r.out.count(warning), 1, r.out)
        plain, boxed = r.out.split("2. boxed-handoff")
        self.assertIn(warning, plain)
        self.assertNotIn(warning, boxed)
        self.assertNotIn("Refused:", r.out)

    def test_the_preflight_refuses(self):
        self.ready("job")
        cases = {
            "verify": (lambda: self.config(), "verify is not set"),
            "power": (
                lambda: os.environ.update(FAKE_POWER="Battery Power"),
                "AC power",
            ),
            "old claude": (
                lambda: os.environ.update(FAKE_CLAUDE_VERSION="2.1.200 (Claude Code)"),
                "older than 2.1.259",
            ),
            "no usage": (None, "the usage cannot be read"),
            "no contract": (
                lambda: (self.repo / ".agents/delegate/worker.md").write_text(
                    "old rules\n"
                ),
                "has no section 'The AFK contract'",
            ),
        }
        for name, (arrange, expected) in cases.items():
            with self.subTest(name), mock.patch.dict(os.environ):
                self.config(verify="true")
                self.script(usage_entry() if name != "no usage" else {"exit": 1})
                if arrange:
                    arrange()
                for command in ("plan", "run") if name == "power" else ("plan",):
                    r = self.go(command, "job")
                    self.assertEqual(r.code, 2, (command, r.out, r.err))
                    self.assertIn(expected, r.out)
                    self.assertIn("REFUSES", r.out)
                self.assertEqual(self.runs(), [])
                self.assertEqual(self.sessions_started(), [])
        (self.repo / ".agents/delegate/worker.md").write_text(WORKER_RULES.read_text())

    def test_second_run_is_refused_by_the_lock(self):
        self.ready("job")
        held = afk_lock.Lock(self.home / ".agents" / "afk" / "locks", self.repo)
        held.acquire("other-run")  # this process is alive, so the lock is live
        self.addCleanup(held.release)
        self.script(usage_entry())
        r = self.go("run", "job")
        self.assertEqual(r.code, 2)
        self.assertIn("another run holds the lock", r.out)
        self.assertIn("other-run", r.out)
        self.assertEqual(self.runs(), [])
        self.assertEqual(self.sessions_started(), [])
        self.assertFalse(self.leased("job"))

    def test_a_missing_claude_is_refused(self):
        self.ready("job")
        # a PATH with the few tools that the plan needs, and no claude: the real one is never run
        tools = self.root / "tools"
        tools.mkdir()
        for name in ("git", "sh", "ps"):
            (tools / name).symlink_to(shutil.which(name))
        os.environ["PATH"] = f"{self.bin}{os.pathsep}{tools}"
        self.bin.joinpath("claude").unlink()
        self.assertIsNone(shutil.which("claude"))
        r = self.go("plan", "job")
        self.assertEqual(r.code, 2)
        self.assertIn("claude is not on PATH", r.out)

    def test_usage_command(self):
        self.script(usage_entry(41, 14))
        r = self.go("usage")
        self.assertEqual(r.code, 0, r.err)
        self.assertIn("session: 41 %", r.out)
        self.assertIn("weekly_all: 14 %", r.out)


# --- the terminal --------------------------------------------------------------------------------


def with_pty(
    argv: list[str], send: bytes, **kw
) -> tuple[subprocess.Popen, list[bytes], int]:
    """Start argv with a pty as stdin and stdout. Send the answer. A thread keeps reading."""
    master, slave = pty.openpty()
    proc = subprocess.Popen(
        argv, stdin=slave, stdout=slave, stderr=subprocess.PIPE, close_fds=True, **kw
    )
    os.close(slave)
    chunks: list[bytes] = []

    def drain():
        while True:
            try:
                data = os.read(master, 4096)
            except OSError:
                return
            if not data:
                return
            chunks.append(data)

    threading.Thread(target=drain, daemon=True).start()
    os.write(master, send)
    return proc, chunks, master


def settle(proc: subprocess.Popen, master: int, timeout: float) -> tuple[int, str]:
    """Wait for the process. Return its exit code and its stderr, and close what the test holds."""
    try:
        code = proc.wait(timeout=timeout)
    finally:
        os.close(master)
    with proc.stderr:
        return code, proc.stderr.read().decode()


class Terminal(Base):
    def cli(self, *argv: str) -> list[str]:
        return [sys.executable, "-I", str(SCRIPT), "--repo", str(self.repo), *argv]

    def test_run_needs_a_terminal(self):
        self.ready("job")
        self.script(usage_entry())
        done = subprocess.run(
            self.cli("run", "job"),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(done.returncode, 2)
        self.assertIn("run-afk needs a person at a terminal", done.stderr)
        self.assertEqual(self.runs(), [])
        self.assertFalse(self.calls.exists())

    def test_run_stops_on_any_answer_but_yes(self):
        self.ready("job")
        for answer in (b"no\n", b"Yes\n"):
            with self.subTest(answer=answer):
                self.calls.write_text(
                    ""
                )  # each start reads the plan from its first entry
                self.script(usage_entry())
                proc, chunks, master = with_pty(self.cli("run", "job"), answer)
                code, err = settle(proc, master, 60)
                self.assertEqual(code, 2, err)
                self.assertIn("not started", err)
                self.assertFalse(self.leased("job"))
                self.assertEqual(self.runs(), [])
                self.assertEqual(self.sessions_started(), [])

    def test_a_pty_yes_runs_the_handoff(self):
        self.ready("job")
        self.script(usage_entry(), *turns(self.work("job")))
        proc, chunks, master = with_pty(self.cli("run", "job"), b"yes\n")
        code, err = settle(proc, master, 120)
        self.assertEqual(code, 0, err)
        self.assertEqual(self.outcomes()["job-handoff"]["word"], "PASS")

    def test_sigterm_ends_the_session_and_the_report_survives(self):
        self.ready("job")
        hang = {
            "run": "sleep 300 & echo $! > child.pid",
            "lines": [result_line()],
            "sleep": 300,
        }
        self.script(usage_entry(), usage_entry(), hang, usage_entry(44, 15))
        proc, chunks, master = with_pty(self.cli("run", "job"), b"yes\n")
        pidfile = self.tree("job") / "child.pid"
        deadline = time.time() + 60
        while time.time() < deadline and not (
            pidfile.exists() and pidfile.read_text().strip()
        ):
            time.sleep(0.1)
        child = int(pidfile.read_text().strip())
        proc.send_signal(signal.SIGTERM)
        code, err = settle(proc, master, 60)
        self.assertEqual(code, 1, err)
        # the fake session and what it started are gone
        gone = False
        for _ in range(60):
            try:
                os.kill(child, 0)
            except ProcessLookupError:
                gone = True
                break
            time.sleep(0.1)
        self.assertTrue(gone)
        self.assertFalse(self.leased("job"))
        run = self.runs()[-1]
        text = (run / "report.md").read_text()
        self.assertTrue(text.startswith("**Stopped early — interrupted**"), text)
        outcome = self.outcomes()["job-handoff"]
        self.assertEqual((outcome["word"], outcome["end"]), ("GAP", "stopped"))
        self.assertEqual(self.make().doc("job").review, "pending")
        self.assertFalse(any((self.home / ".agents/afk/locks").iterdir()))
        self.assertEqual(len(self.report_docs()), 1)


# --- one run -------------------------------------------------------------------------------------


class Happy(Base):
    def test_happy_path(self):
        (self.repo / "docs").mkdir()
        (self.repo / "docs" / "plan.md").write_text("### Task 1: build it\n")
        self.ready("job", plan="docs/plan.md")
        denial = "git push origin feature/job-handoff"
        self.script(usage_entry(), *turns(self.work("job", denials=[denial])))
        r = self.go("run", "job")
        self.assertEqual(r.code, 0, r.err)
        out = self.outcomes()["job-handoff"]
        self.assertEqual(out["word"], "PASS", out)
        self.assertIn("the AFK review says ship", out["note"])
        self.assertEqual((out["verdict"], out["findings"]), ("ship", 0))
        self.assertEqual(out["lease"], "released")
        # the board: handed back for review, no lease, the report filed
        doc = self.make().doc("job")
        self.assertEqual((doc.status, doc.review), ("open", "pending"))
        self.assertFalse(self.leased("job"))
        self.assertIn("AFK run", doc.sections["Current state"])
        self.assertIn("AFK review verdict — ship — ", doc.sections["Current state"])
        self.assertIn("because ship", doc.sections["Current state"])
        (filed,) = self.report_docs()
        text = filed.read_text()
        self.assertIn("| PASS | job-handoff — Job job | feature/job-handoff |", text)
        self.assertIn(
            "- job-handoff — Bash git", text
        )  # the Denied list: program name only
        self.assertNotIn("origin", text)
        self.assertIn("Limits: session 41 -> 44 %, week 14 -> 15 % (claude-", text)
        # main did not move, the branch holds the commit, the worktree stays
        self.assertEqual(
            self.main_commit, self.git(self.repo, "rev-parse", "main").strip()
        )
        self.assertEqual(self.branches(), ["feature/job-handoff"])
        self.assertTrue((self.tree("job") / "work.txt").exists())
        # the session was asked as the contract says
        call, reviewer = self.sessions_started()
        self.assertEqual(Path(call["cwd"]).resolve(), self.tree("job").resolve())
        prompt = call["prompt"]
        brief = self.runs()[-1] / "job-handoff-build" / "brief" / "job-handoff.brief.md"
        for needle in (
            "AFK run " + self.runs()[-1].name,
            str(self.repo / ".agents/delegate/worker.md"),
            str(brief),
            str(self.repo / "docs/plan.md"),
            ".agents/afk/job-handoff.brief.md",
            "feature/job-handoff",
            "superpowers:subagent-driven-development",
            "superpowers:executing-plans",
            "The AFK contract",
            "You may start up to 20",
            # the brief asks for a pull request, and a run that cannot push must not report that
            "do not open a pull request, also when the brief asks for one",
        ):
            self.assertIn(needle, prompt)
        self.assertNotIn("Some context.", prompt)  # no history of the handoff itself
        self.assertEqual(call["env"]["AFK_GUARD_REF"], "refs/heads/feature/job-handoff")
        self.assertIn("--max-budget-usd", call["argv"])
        self.assertIn("--permission-prompts", call["argv"])
        # the review: cold, read-only, on its own model, with a schema and no branch to move
        self.assertEqual(reviewer["cwd"], call["cwd"])
        self.assertEqual(reviewer["env"]["AFK_GUARD_REF"], "")
        self.assertNotIn("--json-schema", call["argv"])
        self.assertIn("--json-schema", reviewer["argv"])
        self.assertIn("claude-opus-5-6", reviewer["argv"])
        self.assertIn("x442-review-handoff", reviewer["prompt"])
        self.assertIn(str(brief), reviewer["prompt"])
        folder = self.runs()[-1] / "job-handoff-review-1"
        rules = json.loads((folder / "settings.json").read_text())
        self.assertIn("Edit", rules["permissions"]["deny"])
        (cap,) = rules["hooks"]["PreToolUse"]
        self.assertTrue(cap["hooks"][0]["command"].endswith(" 2"))
        # the files of the run
        run = self.runs()[-1]
        self.assertEqual(stat.S_IMODE(run.stat().st_mode), 0o700)
        for name in ("ledger.jsonl", "report.md"):
            self.assertEqual(stat.S_IMODE((run / name).stat().st_mode), 0o600)
        for name in ("session.jsonl", "verify.log", "settings.json"):
            self.assertTrue((run / "job-handoff-build" / name).exists(), name)
        # the Mac was kept awake for the life of the runner
        self.assertRegex(self.caffeinate_log.read_text(), r"^-i -w \d+$")
        self.assertEqual(
            [e["kind"] for e in self.events()],
            "start begin session verify session merge outcome end report".split(),
        )

    def test_no_board_setting_reaches_setup_the_session_or_verify(self):
        # `verify` often runs the tests of a handoff CLI: with these set, they write to the real board
        os.environ.update(
            HANDOFF_BOARD_PATH=str(self.board_dir), HANDOFF_SESSION_ID="owner"
        )
        seen = {name: self.root / f"{name}.env" for name in ("setup", "verify")}
        self.config(
            **{k: f"env > {shlex.quote(str(path))}" for k, path in seen.items()}
        )
        self.ready("job", plan=None)
        self.script(usage_entry(), *turns(self.work("job")))
        r = self.go("run", "job")
        self.assertEqual(self.outcomes()["job-handoff"]["word"], "PASS", r.err)
        names = {k: path.read_text().splitlines() for k, path in seen.items()}
        names["session"] = self.sessions_started()[0]["env_names"]
        for step, lines in names.items():
            with self.subTest(step):
                self.assertTrue(any(n.startswith("GIT_CONFIG_COUNT") for n in lines))
                self.assertEqual([n for n in lines if n.startswith("HANDOFF_")], [])

    def test_a_failed_setup_starts_no_session(self):
        self.config(verify="true", setup="exit 4")
        self.ready("job")
        self.script(usage_entry(), usage_entry(), usage_entry())
        self.assertEqual(self.go("run", "job").code, 0)
        out = self.outcomes()["job-handoff"]
        self.assertEqual((out["word"], out["end"]), ("GAP", "setup-failed"))
        self.assertEqual(self.sessions_started(), [])
        self.assertFalse(self.leased("job"))


# --- the words, in one run -----------------------------------------------------------------------
#
# Each handoff is its own session, and the board is slow, so these cases share one run. The first
# test that needs it makes the run, and the others read what it left. Each case has its own
# handoff. `verify` fails for the one that leaves `red.flag` in its commit.


class Wide(Fast):
    ran: dict | None = None
    text = ""
    code = None
    err = ""
    started = 0

    def wide(self) -> dict[str, dict]:
        if Wide.ran is not None:
            return Wide.ran
        self.config(
            verify="test ! -e red.flag",
            setup="echo ready > setup.txt",
            limits={"handoffs": 20},
        )
        self.git(self.repo, "branch", "feature/taken-handoff")
        edit = "echo 'print(1)' > harness/demo/grade_a.py"
        neweval = (
            "mkdir -p harness/demo/evals && echo '{}' > harness/demo/evals/case-1.json"
        )
        frozen = "mkdir -p skills/sdlc/run-afk && echo x > skills/sdlc/run-afk/new.txt"
        left = (
            "mkdir -p .agents/afk && echo y > .agents/afk/note.txt",
            "echo x > left-over.txt",
        )
        cases: list[tuple[str, dict]] = [
            (
                "passes",
                dict(
                    pre=("test -f setup.txt", "echo work > work.txt"),
                    denials=["curl x", "rm y"],
                ),
            ),
            ("red", dict(pre=("echo r > red.flag",), reviewed=False)),
            ("grader", dict(pre=(edit,))),
            ("deleted", dict(pre=("git rm -q harness/demo/grade_b.py",))),
            ("neweval", dict(pre=(neweval,))),
            ("frozen", dict(pre=(frozen,))),
            ("unsaved", dict(post=left)),
            (
                "ignored",
                dict(
                    pre=("echo 'cache/' > .gitignore && echo work > work.txt",),
                    post=("mkdir cache && echo x > cache/a",),
                ),
            ),
            ("nocommit", dict(commit=False, pre=())),
            ("taken", dict()),
            ("nobrief", dict(brief=False)),
            ("box", dict(evidence="unit: ran it")),
            ("opencall", dict(calls=["A or B? — A — a wrong pick can be undone"])),
            ("blocked", dict(status="blocked", commit=False, pre=())),
            ("error", dict(is_error=True)),
        ]
        for name, _ in cases:
            boxes = "- unit — run it\n- live — run the job\n- docs — n/a, none"
            self.file_doc(name, verify=boxes if name == "box" else "- unit — run it")
        entries = [self.work(n, **kw) for n, kw in cases]
        # the red one gets a fix session, which leaves it red
        entries.insert(2, self.work("red", pre=("echo s > s.txt",), reviewed=False))
        self.script(usage_entry(), *turns(*entries))
        r = self.go("run", *[n for n, _ in cases])
        Wide.text = (self.runs()[-1] / "report.md").read_text()
        Wide.code, Wide.err = r.code, r.err
        Wide.started = len(self.sessions_started())
        Wide.ran = self.outcomes()
        return Wide.ran

    def test_the_run_goes_through_every_handoff(self):
        out = self.wide()
        self.assertEqual(Wide.code, 0, Wide.err)
        # 15 builds, 1 fix, and a review for each of the 10 that verify calls green
        self.assertEqual((len(out), Wide.started), (15, 26))

    def test_a_denied_call_alone_does_not_block(self):
        out = self.wide()["passes-handoff"]
        self.assertEqual(out["word"], "PASS")
        self.assertEqual(out["denials"], ["Bash curl", "Bash rm"])
        self.assertIn("- passes-handoff — Bash curl, Bash rm", Wide.text)

    def test_setup_runs_before_the_session(self):
        # the worker of `passes` checked setup.txt first, and the handoff still ended in PASS
        self.assertEqual(self.wide()["passes-handoff"]["word"], "PASS")

    def test_red_verify_is_issues_whatever_the_worker_says(self):
        out = self.wide()["red-handoff"]
        self.assertEqual((out["word"], out["verify_rc"]), ("ISSUES", 1))
        self.assertIn("verify exited 1", out["reason"])

    def test_edited_grader_is_issues(self):
        out = self.wide()["grader-handoff"]
        self.assertEqual(
            (out["word"], out["touched"]), ("ISSUES", ["harness/demo/grade_a.py"])
        )
        self.assertIn("- grader-handoff — harness/demo/grade_a.py", Wide.text)

    def test_a_deleted_grader_is_issues_too(self):
        out = self.wide()["deleted-handoff"]
        self.assertEqual(
            (out["word"], out["touched"]), ("ISSUES", ["harness/demo/grade_b.py"])
        )

    def test_new_eval_case_is_not_an_edit(self):
        out = self.wide()["neweval-handoff"]
        self.assertEqual((out["word"], out["touched"]), ("PASS", []))

    def test_a_new_frozen_path_counts(self):
        out = self.wide()["frozen-handoff"]
        self.assertEqual(
            (out["word"], out["touched"]), ("ISSUES", ["skills/sdlc/run-afk/new.txt"])
        )

    def test_a_file_left_unsaved_is_issues(self):
        out = self.wide()["unsaved-handoff"]
        self.assertEqual(out["word"], "ISSUES")
        # only the brief copy is skipped, and not the rest of .agents/afk/
        self.assertEqual(
            out["touched"],
            ["uncommitted: .agents/afk/note.txt", "uncommitted: left-over.txt"],
        )

    def test_an_ignored_file_is_not_unsaved(self):
        out = self.wide()["ignored-handoff"]
        self.assertEqual((out["word"], out["touched"]), ("PASS", []))

    def test_done_without_a_commit_is_gap(self):
        out = self.wide()["nocommit-handoff"]
        self.assertEqual(out["word"], "GAP")
        self.assertIn("no commit", out["reason"])

    def test_done_without_its_brief_copy_is_gap(self):
        out = self.wide()["nobrief-handoff"]
        self.assertEqual(out["word"], "GAP")
        self.assertIn("no usable result", out["reason"])
        self.assertEqual(out["lease"], "released")  # a GAP is handed back too

    def test_a_branch_that_exists_gets_the_next_name(self):
        out = self.wide()["taken-handoff"]
        self.assertEqual(
            (out["word"], out["branch"]), ("PASS", "feature/taken-handoff-2")
        )

    def test_a_box_the_evidence_does_not_name_is_issues(self):
        out = self.wide()["box-handoff"]
        self.assertEqual((out["word"], out["missing_boxes"]), ("ISSUES", ["live"]))

    def test_an_open_call_is_issues_and_is_on_the_board(self):
        out = self.wide()["opencall-handoff"]
        call = "A or B? — A — a wrong pick can be undone"
        self.assertEqual((out["word"], out["open_calls"]), ("ISSUES", [call]))
        self.assertIn(f"- opencall-handoff — {call}", Wide.text)

    def test_a_blocked_result_is_blocked(self):
        self.assertEqual(self.wide()["blocked-handoff"]["word"], "BLOCKED")

    def test_the_session_error_is_gap(self):
        self.assertEqual(self.wide()["error-handoff"]["word"], "GAP")

    def test_the_commits_of_a_session_that_ended_in_error_are_counted(self):
        self.assertEqual(self.wide()["error-handoff"]["commits"], 1)


# --- the chain and the limits --------------------------------------------------------------------


class Chain(Fast):
    def test_two_gaps_stop_the_run(self):
        self.ready("one", "two", "three")
        self.script(usage_entry(), *turns(self.sleepless("one"), self.sleepless("two")))
        r = self.go("run", "one", "two", "three")
        self.assertEqual(r.code, 1)
        outs = self.outcomes()
        self.assertEqual(
            {k: v["word"] for k, v in outs.items()},
            {"one-handoff": "GAP", "two-handoff": "GAP"},
        )
        self.assertNotIn("three-handoff", outs)
        self.assertFalse(self.leased("three"))
        self.assertEqual(len(self.sessions_started()), 2)
        self.assertEqual(len(self.branches()), 2)
        text = (self.runs()[-1] / "report.md").read_text()
        self.assertTrue(
            text.startswith("**Stopped early — 2 GAP results in a row**"), text
        )
        self.assertRegex(text, r"\| NOT STARTED \| three-handoff — Job three \|")
        self.assertEqual(len(self.report_docs()), 1)  # the report is filed

    def test_one_gap_between_passes_does_not_stop(self):
        self.ready("one", "two", "three")
        self.script(
            usage_entry(),
            *turns(self.sleepless("one"), self.work("two"), self.sleepless("three")),
        )
        self.assertEqual(self.go("run", "one", "two", "three").code, 0)
        self.assertEqual(
            [v["word"] for v in self.outcomes().values()], ["GAP", "PASS", "GAP"]
        )

    def test_open_dependency_is_blocked(self):
        self.ready("first")
        self.ready("second", after="first")
        self.script(usage_entry(), usage_entry())
        r = self.go("run", "second")
        self.assertEqual(r.code, 0, r.err)
        out = self.outcomes()["second-handoff"]
        self.assertEqual(out["word"], "BLOCKED")
        self.assertIn("first-handoff", out["reason"])
        # no claim, no branch, no session
        self.assertFalse(self.leased("second"))
        self.assertEqual(self.branches(), [])
        self.assertEqual(self.sessions_started(), [])
        self.assertNotRegex(self.doc_path("second").read_text(), r"(?m)^executed_by:")
        self.assertEqual([e["kind"] for e in self.events() if e["kind"] == "begin"], [])
        self.assertEqual(len(self.report_docs()), 1)

    def test_a_dependency_that_is_done_does_not_block(self):
        self.ready("first")
        self.put_field(self.doc_path("first"), "status", "done")
        self.ready("second", after="first")
        self.script(usage_entry(), *turns(self.work("second")))
        self.assertEqual(self.go("run", "second").code, 0)
        self.assertEqual(self.outcomes()["second-handoff"]["word"], "PASS")

    def files(self, ref: str) -> list[str]:
        return self.git(self.repo, "ls-tree", "--name-only", ref).splitlines()

    def run_branch(self) -> str:
        """The run branch, or an empty string. A run has at most one."""
        out = self.git(
            self.repo, "for-each-ref", "--format=%(refname:short)", "refs/heads/wip"
        )
        return out.strip()

    def test_a_dependent_starts_from_the_run_branch(self):
        self.ready("first")
        self.ready("second", after="first")
        self.script(
            usage_entry(),
            *turns(
                self.work("first", pre=("echo 1 > first.txt",)),
                self.work("second", pre=("test -f first.txt", "echo 2 > second.txt")),
            ),
        )
        r = self.go("run", "second", "first")
        self.assertEqual(r.code, 0, r.err)
        outs = self.outcomes()
        self.assertEqual([o["word"] for o in outs.values()], ["PASS", "PASS"])
        self.assertEqual([o["merged"] for o in outs.values()], [True, True])
        branch = self.run_branch()
        self.assertEqual(branch, f"wip/afk-{self.runs()[-1].name}")
        self.assertLessEqual({"first.txt", "second.txt"}, set(self.files(branch)))
        self.assertEqual(
            self.main_commit, self.git(self.repo, "rev-parse", "main").strip()
        )
        self.assertNotIn("first.txt", self.files("main"))
        # the range of the second branch holds its own commit only
        base = outs["second-handoff"]["base"]
        self.assertEqual(
            self.git(
                self.repo, "rev-list", "--count", f"{base}..feature/second-handoff"
            ).strip(),
            "1",
        )
        text = (self.runs()[-1] / "report.md").read_text()
        self.assertIn(
            f"Run branch: {branch} (2 merged), started from {self.main_commit[:12]}",
            text,
        )
        self.assertIn(
            f"- second-handoff — feature/second-handoff — {base[:12]} — merged", text
        )
        self.assertIn("merged into the run branch", outs["second-handoff"]["note"])

    def test_an_independent_handoff_goes_on_after_an_issues_one(self):
        self.ready("first", "second")
        call = "A or B? — A — low"
        self.script(
            usage_entry(),
            *turns(
                self.work("first", pre=("echo 1 > first.txt",), calls=[call]),
                self.work("second", pre=("test ! -e first.txt", "echo 2 > two.txt")),
            ),
        )
        self.assertEqual(self.go("run", "first", "second").code, 0)
        words = [o["word"] for o in self.outcomes().values()]
        self.assertEqual(words, ["ISSUES", "PASS"])
        self.assertNotIn("first.txt", self.files(self.run_branch()))
        text = (self.runs()[-1] / "report.md").read_text()
        self.assertIn(
            f"- first-handoff — feature/first-handoff — {self.main_commit[:12]} — "
            "not merged",
            text,
        )

    def test_issues_work_is_never_merged_and_leaves_no_run_branch(self):
        self.ready("judge", "call")
        edit = "echo 'print(1)' > harness/demo/grade_a.py"
        self.script(
            usage_entry(),
            *turns(
                self.work("judge", pre=(edit,)),
                self.work("call", calls=["A or B? — A — low"]),
            ),
        )
        self.go("run", "judge", "call")
        outs = self.outcomes()
        self.assertEqual([o["word"] for o in outs.values()], ["ISSUES", "ISSUES"])
        self.assertEqual([o["merged"] for o in outs.values()], [False, False])
        self.assertEqual(self.run_branch(), "")
        self.assertIn(
            "Run branch: none, no handoff passed",
            (self.runs()[-1] / "report.md").read_text(),
        )

    def test_the_owner_commits_in_the_checkout_and_the_chain_goes_on(self):
        self.git(self.repo, "switch", "-q", "-c", "owner/work")
        start = self.git(self.repo, "rev-parse", "HEAD").strip()
        self.ready("first", "second")
        repo = shlex.quote(str(self.repo))
        move = f"git -C {repo} -c core.hooksPath=/dev/null commit -q --allow-empty -m o"
        self.script(
            usage_entry(),
            *turns(
                self.work("first", post=(move,)),
                self.work("second", pre=("echo 2 > two.txt",)),
            ),
        )
        r = self.go("run", "first", "second")
        self.assertEqual(r.code, 0, r.err)
        words = [o["word"] for o in self.outcomes().values()]
        self.assertEqual(words, ["PASS", "PASS"])
        self.assertEqual(self.outcomes()["first-handoff"]["base"], start)
        # the commit of the owner is in no branch of the run
        self.assertNotEqual(self.git(self.repo, "rev-parse", "HEAD").strip(), start)
        subjects = self.git(self.repo, "log", "--format=%s", self.run_branch())
        self.assertNotIn("\no\n", f"\n{subjects}")

    def test_a_run_branch_that_the_owner_moved_stops_the_run(self):
        self.ready("first", "second", "third")
        repo = shlex.quote(str(self.repo))
        move = (
            f"git -C {repo} -c core.hooksPath=/dev/null branch -f "
            f"$(git -C {repo} for-each-ref --format='%(refname:short)' refs/heads/wip) main"
        )
        self.script(
            usage_entry(),
            *turns(
                self.work("first"),
                self.work("second", pre=("echo 2 > two.txt",), post=(move,)),
                self.work("third"),
            ),
        )
        r = self.go("run", "first", "second", "third")
        self.assertEqual(r.code, 1)
        first = (self.runs()[-1] / "report.md").read_text().splitlines()[0]
        self.assertIn("Stopped early — the run branch moved during the run", first)
        outs = self.outcomes()
        self.assertEqual(outs["second-handoff"]["word"], "ISSUES")
        self.assertIn("the run branch moved", outs["second-handoff"]["reason"])
        self.assertNotIn("third-handoff", outs)
        self.assertEqual(
            self.git(self.repo, "rev-parse", self.run_branch()).strip(),
            self.main_commit,  # where the owner put it
        )

    def test_a_crash_after_the_merge_still_reports_the_merge(self):
        self.ready("first")
        self.script(usage_entry(), *turns(self.work("first")))
        with mock.patch.object(afk_run.Run, "hand_back", side_effect=SystemExit):
            self.go("run", "first")
        self.assertEqual(self.outcomes(), {})
        merge = next(e for e in self.events() if e["kind"] == "merge")
        tip = self.git(self.repo, "rev-parse", self.run_branch()).strip()
        work = self.git(self.repo, "rev-parse", "feature/first-handoff").strip()
        self.assertEqual((merge["commit"], merge["work"]), (tip, work))
        text = report.render(self.events())
        self.assertIn(f"Run branch: {self.run_branch()} (1 merged)", text)
        self.assertIn("no outcome in the ledger; its work is in the run branch", text)

    def test_a_merge_that_fails_is_issues_on_the_board_too(self):
        self.ready("first")
        self.script(usage_entry(), *turns(self.work("first")))
        with mock.patch.object(
            chain.Chain, "merge", side_effect=chain.ChainMoved("the run branch moved")
        ):
            r = self.go("run", "first")
        self.assertEqual(r.code, 1)
        out = self.outcomes()["first-handoff"]
        self.assertEqual((out["word"], out["merged"]), ("ISSUES", False))
        self.assertIn("ISSUES", FastBoard.states["first-handoff"])
        self.assertIn("ISSUES", FastBoard.handed[-1][1])

    def test_a_commit_that_verify_did_not_see_is_never_merged(self):
        # `verify` itself moves the work branch
        self.config(verify="git commit -q --allow-empty -m late")
        self.ready("first")
        self.script(usage_entry(), *turns(self.work("first")))
        self.go("run", "first")
        out = self.outcomes()["first-handoff"]
        self.assertEqual((out["word"], out["merged"]), ("ISSUES", False), out)
        self.assertIn("changed after verify", out["reason"])

    def test_a_dependent_of_an_issues_handoff_is_blocked(self):
        self.ready("first")
        self.ready("second", after="first")
        call = "A or B? — A — low"
        self.script(usage_entry(), *turns(self.work("first", calls=[call])))
        self.go("run", "first", "second")
        words = {k: v["word"] for k, v in self.outcomes().items()}
        self.assertEqual(
            words, {"first-handoff": "ISSUES", "second-handoff": "BLOCKED"}
        )
        self.assertEqual(len(self.sessions_started()), 2)

    def test_limit_between_sessions_stops_with_a_report(self):
        self.ready("one", "two")
        self.script(
            usage_entry(),
            *turns(self.work("one")),
            usage_entry(44, 61),  # the week is at the ceiling before the second session
        )
        r = self.go("run", "one", "two")
        self.assertEqual(r.code, 1)
        self.assertEqual(list(self.outcomes()), ["one-handoff"])
        self.assertFalse(self.leased("two"))
        text = (self.runs()[-1] / "report.md").read_text()
        self.assertTrue(text.startswith("**Stopped early — "), text)
        self.assertIn("weekly ceiling of 60%", text.splitlines()[0])
        self.assertEqual(len(self.report_docs()), 1)

    def test_a_short_outage_of_the_usage_does_not_end_the_run(self):
        self.ready("one", "two")
        self.script(
            usage_entry(),
            *turns(self.work("one")),
            {"exit": 1},
            {"exit": 1},
            *turns(self.work("two")),
        )
        r = self.go("run", "one", "two")
        self.assertEqual(r.code, 0, r.err)
        self.assertEqual(list(self.outcomes()), ["one-handoff", "two-handoff"])
        self.assertAlmostEqual(sum(self.sleeps), 120, delta=1)

    def test_an_unreadable_usage_between_sessions_stops_the_run(self):
        self.ready("one", "two")
        self.script(
            usage_entry(),
            *turns(self.work("one")),
            {"exit": 1},
        )
        r = self.go("run", "one", "two")
        self.assertEqual(r.code, 1)
        self.assertEqual(list(self.outcomes()), ["one-handoff"])
        self.assertIn(
            "the usage cannot be read", (self.runs()[-1] / "report.md").read_text()
        )
        self.assertEqual(len(self.sessions_started()), 2)
        self.assertAlmostEqual(
            sum(self.sleeps), 240, delta=1
        )  # five reads, then it ends

    def test_a_full_session_window_waits_for_the_reset_and_goes_on(self):
        self.ready("job")
        reset = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(time.time() + 100))
        self.script(
            usage_entry(),
            usage_entry(90, 14, reset=reset),  # full: wait
            usage_entry(20, 14),  # reset: go
            self.work("job"),
            usage_entry(24, 15),
            *turns(verdict_line()),
        )
        r = self.go("run", "job")
        self.assertEqual(r.code, 0, r.err)
        self.assertGreater(
            sum(self.sleeps), 90
        )  # it slept on the clock, in short steps
        self.assertLessEqual(max(self.sleeps), afk_run.WAIT_STEP)
        self.assertEqual(self.outcomes()["job-handoff"]["word"], "PASS")
        self.assertIn("waiting for the reset", r.err)

    def test_waits_that_never_lower_the_reading_stop_the_run(self):
        self.ready("job")
        reset = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(time.time() + 100))
        self.script(usage_entry(), *[usage_entry(90, 14, reset=reset)] * 5)
        r = self.go("run", "job")
        self.assertEqual(r.code, 1)
        self.assertEqual(self.sessions_started(), [])
        self.assertIn("waited 3 times", (self.runs()[-1] / "report.md").read_text())
        self.assertFalse(self.leased("job"))

    def test_the_stop_command_ends_the_run_after_the_session(self):
        self.ready("one", "two")
        stop = f"{shlex.quote(sys.executable)} -I {shlex.quote(str(SCRIPT))} --repo {shlex.quote(str(self.repo))} stop"
        entry = self.work("one", post=(stop,))
        self.script(usage_entry(), *turns(entry))
        r = self.go("run", "one", "two")
        self.assertEqual(r.code, 1)
        self.assertEqual(list(self.outcomes()), ["one-handoff"])
        # the session finished, and its review did not start
        out = self.outcomes()["one-handoff"]
        self.assertEqual((out["word"], out["end"]), ("GAP", "limit"))
        self.assertEqual((out["commits"], out["verify_rc"]), (1, 0))
        self.assertEqual(len(self.sessions_started()), 1)
        self.assertFalse(self.leased("two"))
        text = (self.runs()[-1] / "report.md").read_text()
        self.assertTrue(text.startswith("**Stopped early — stop requested"), text)

    def test_the_hard_stop_ends_the_session(self):
        self.ready("job")
        slow = self.work("job", sleep=30)
        self.script(
            usage_entry(),
            usage_entry(),
            slow,
            usage_entry(96, 14),  # the first tick: over the hard stop of 95
            usage_entry(96, 14),
        )
        began = time.time()
        r = self.go("run", "job", tick_seconds=0.3)
        self.assertLess(time.time() - began, 25)
        self.assertEqual(r.code, 1)
        out = self.outcomes()["job-handoff"]
        self.assertEqual((out["word"], out["end"]), ("GAP", "hard-stop"))
        self.assertIn(
            "hard stop", (self.runs()[-1] / "report.md").read_text().splitlines()[0]
        )
        self.assertFalse(self.leased("job"))


# --- the review and the fix round ----------------------------------------------------------------


class Reviews(Fast):
    def roles(self) -> list[str]:
        return [e["role"] for e in self.events() if e["kind"] == "session"]

    def run_one(self, *sessions: dict, code=0, **over) -> dict:
        self.ready("job")
        self.script(usage_entry(), *turns(*sessions))
        r = self.go("run", "job", **over)
        self.assertEqual(r.code, code, r.err)
        self.assertFalse(self.leased("job"))
        return self.outcomes()["job-handoff"]

    def build(self, **kw) -> dict:
        return self.work("job", reviewed=False, **kw)

    def fix(self, **kw) -> dict:
        kw.setdefault("pre", ("echo fixed > fixed.txt",))
        return self.work("job", reviewed=False, **kw)

    def test_a_ship_review_is_pass(self):
        out = self.run_one(self.build(), verdict_line())
        self.assertEqual((out["word"], self.roles()), ("PASS", ["build", "review"]))

    def test_a_fix_verdict_gets_one_fix_round(self):
        out = self.run_one(
            self.build(), verdict_line("fix", 2), self.fix(), verdict_line()
        )
        self.assertEqual(out["word"], "PASS", out)
        self.assertEqual(self.roles(), ["build", "review", "fix", "review"])
        self.assertEqual((out["commits"], out["verdict"]), (2, "ship"))
        checks = [e for e in self.events() if e["kind"] == "verify"]
        self.assertEqual([e["exit"] for e in checks], [0, 0])
        self.assertTrue(all(e["minutes"] >= 0 for e in checks))
        # the fix session builds, so it has the model and the branch of a build
        call = self.sessions_started()[2]
        self.assertIn("claude-sonnet-5-5", call["argv"])
        self.assertEqual(call["env"]["AFK_GUARD_REF"], "refs/heads/feature/job-handoff")
        found = self.runs()[-1] / "job-handoff-fix-1" / "findings.md"
        self.assertIn(str(found), call["prompt"])
        self.assertIn("output 2", found.read_text())
        self.assertEqual(stat.S_IMODE(found.stat().st_mode), 0o600)
        # the newest verdict is first, and the older one stays below it
        state = FastBoard.states["job-handoff"]
        self.assertLess(state.index("verdict — ship"), state.index("verdict — fix"))
        self.assertNotIn("output 2", state)

    def test_only_the_reviews_of_a_run_start_without_the_listed_plugins(self):
        self.config(verify="true", reviewPluginsOff=["mem@acme"])
        self.run_one(self.build(), verdict_line("fix", 1), self.fix(), verdict_line())
        off = {
            f.parent.name: json.loads(f.read_text()).get("enabledPlugins")
            for f in self.runs()[-1].glob("*/settings.json")
        }
        self.assertEqual(
            off,
            {
                "job-handoff-build": None,
                "job-handoff-review-1": {"mem@acme": False},
                "job-handoff-fix-1": None,
                "job-handoff-review-2": {"mem@acme": False},
            },
        )

    def test_a_second_fix_verdict_is_issues(self):
        out = self.run_one(
            self.build(), verdict_line("fix", 1), self.fix(), verdict_line("fix", 3)
        )
        self.assertEqual((out["word"], out["findings"]), ("ISSUES", 3))
        self.assertIn("the AFK review still says fix", out["reason"])
        self.assertIn("work.txt:3 — defect 3", FastBoard.states["job-handoff"])
        text = (self.runs()[-1] / "report.md").read_text()
        self.assertNotIn("defect 3", text)  # the findings are for the board doc only

    def test_a_red_verify_goes_to_the_fix_session_first(self):
        self.config(verify="echo THE-CAUSE; test -e fixed.txt")
        out = self.run_one(self.build(), self.fix(), verdict_line())
        self.assertEqual((out["word"], out["verify_rc"]), ("PASS", 0), out)
        self.assertEqual(self.roles(), ["build", "fix", "review"])
        text = (self.runs()[-1] / "job-handoff-fix-1" / "findings.md").read_text()
        self.assertIn("verify exited 1", text)
        self.assertIn("THE-CAUSE", text)

    def test_a_verify_that_stays_red_is_issues_and_is_not_reviewed(self):
        self.config(verify="false")
        out = self.run_one(self.build(), self.fix())
        self.assertEqual((out["word"], out["verify_rc"]), ("ISSUES", 1))
        self.assertEqual(self.roles(), ["build", "fix"])

    def test_a_verify_that_turns_red_after_a_fix_keeps_the_first_findings(self):
        self.config(verify="test ! -e fixed.txt")
        out = self.run_one(self.build(), verdict_line("fix", 1), self.fix())
        self.assertEqual((out["word"], out["reason"]), ("ISSUES", "verify exited 1"))
        self.assertIn("defect 1", FastBoard.states["job-handoff"])
        self.assertIsNone(
            out["verdict"]
        )  # that verdict was for the code before the fix

    def test_rework_and_reject_are_blocked(self):
        for word in ("rework", "reject"):
            with self.subTest(word):
                FastBoard.reset()
                self.calls.unlink(missing_ok=True)
                id_ = f"job-{word}"
                self.ready(id_)
                self.script(
                    usage_entry(),
                    *turns(self.work(id_, reviewed=False), verdict_line(word, 1)),
                )
                self.assertEqual(self.go("run", id_).code, 0)
                out = self.outcomes()[f"{id_}-handoff"]
                self.assertEqual(out["word"], "BLOCKED")
                self.assertIn(f"the AFK review says {word}", out["reason"])
                self.assertEqual(self.roles(), ["build", "review"])

    def test_no_usable_verdict_is_gap(self):
        cases = {
            "nothing": ({"lines": [result_line()]}, "ok"),
            "an error": (verdict_line(is_error=True), "error"),
            "fix with no finding": (verdict_line("fix", 0), "ok"),
        }
        for n, (name, (entry, end)) in enumerate(cases.items()):
            with self.subTest(name):
                FastBoard.reset()
                self.calls.unlink(missing_ok=True)
                self.ready(f"job{n}")
                self.script(
                    usage_entry(), *turns(self.work(f"job{n}", reviewed=False), entry)
                )
                self.assertEqual(self.go("run", f"job{n}").code, 0)
                out = self.outcomes()[f"job{n}-handoff"]
                self.assertEqual((out["word"], out["end"]), ("GAP", end), out)
                self.assertEqual(out["verify_rc"], 0)
                self.assertTrue(self.tree(f"job{n}").is_dir())

    def test_the_ledger_names_the_file_that_a_review_left(self):
        self.run_one(self.build(), verdict_line(run="echo x > note.txt"))
        notes = [e for e in self.events() if e["kind"] == "note"]
        self.assertEqual(
            [(n["text"], n["detail"]) for n in notes],
            [("the review of job-handoff changed the worktree", "?? note.txt")],
        )

    def test_a_review_that_changes_the_tree_is_void(self):
        hid = "job-handoff"
        cases = {
            "a new file": "echo x > note.txt",
            "a changed file": "echo x >> work.txt",
            "a commit": "git switch -q --detach && git commit -q --allow-empty -m no",
            "the result": f"echo x >> .agents/afk/{hid}.brief.md",
        }
        for n, (name, command) in enumerate(cases.items()):
            with self.subTest(name):
                FastBoard.reset()
                self.calls.unlink(missing_ok=True)
                self.ready(f"job{n}")
                command = command.replace(hid, f"job{n}-handoff")
                self.script(
                    usage_entry(),
                    *turns(
                        self.work(f"job{n}", reviewed=False), verdict_line(run=command)
                    ),
                )
                self.assertEqual(self.go("run", f"job{n}").code, 0)
                out = self.outcomes()[f"job{n}-handoff"]
                self.assertEqual(
                    (out["word"], out["reason"], out["verdict"]),
                    (
                        "GAP",
                        "the review changed the worktree, so its answer does not count"
                        " (ship, findings 0)",
                        None,
                    ),
                )

    def test_a_review_that_changes_a_guard_hook_is_void(self):
        run = (
            'echo "exit 0" > "$(git config core.hooksPath)/reference-transaction"'
            " && git branch rogue"
        )
        out = self.run_one(self.build(), verdict_line(run=run))
        self.assertEqual(
            (out["word"], out["reason"], out["merged"]),
            (
                "GAP",
                "the review changed a guard hook, so its answer does not count"
                " (ship, findings 0)",
                False,
            ),
        )

    def test_the_report_names_the_answer_of_a_void_review(self):
        run = 'echo "# x" >> "$(git config core.hooksPath)/post-commit"'
        out = self.run_one(self.build(), verdict_line("fix", 1, run=run))
        self.assertEqual(
            (out["word"], out["verdict"], out["findings"]), ("GAP", None, 0)
        )
        self.assertIn("(fix, findings 1)", (self.runs()[-1] / "report.md").read_text())

    def test_a_void_review_with_no_usable_answer_names_none(self):
        run = 'echo "# x" >> "$(git config core.hooksPath)/post-commit"'
        out = self.run_one(self.build(), verdict_line("fix", 0, run=run))
        self.assertEqual(out["reason"], "the review changed a guard hook")

    def test_a_file_that_git_ignores_does_not_void_the_review(self):
        build = self.build(pre=("echo 'cache/' > .gitignore",))
        out = self.run_one(build, verdict_line(run="mkdir cache && echo x > cache/a"))
        self.assertEqual(out["word"], "PASS")

    def test_a_grader_edited_in_the_fix_session_is_issues(self):
        edit = "echo 'print(1)' > harness/demo/grade_a.py"
        out = self.run_one(
            self.build(), verdict_line("fix", 1), self.fix(pre=(edit,)), verdict_line()
        )
        self.assertEqual(
            (out["word"], out["touched"]), ("ISSUES", ["harness/demo/grade_a.py"])
        )

    def test_a_grader_edited_before_the_fix_session_still_counts(self):
        edit = "echo 'print(1)' > harness/demo/grade_a.py"
        out = self.run_one(
            self.build(pre=(edit,)), verdict_line("fix", 1), self.fix(), verdict_line()
        )
        self.assertEqual(
            (out["word"], out["touched"]), ("ISSUES", ["harness/demo/grade_a.py"])
        )

    def test_a_new_grader_that_the_fix_session_loosens_is_issues(self):
        path = "harness/demo/grade_new.py"
        build = self.build(pre=(f"echo 'assert 1 == 2' > {path}",))
        fix = self.fix(pre=(f"echo 'assert True' > {path}",))
        out = self.run_one(build, verdict_line("fix", 1), fix, verdict_line())
        self.assertEqual((out["word"], out["touched"]), ("ISSUES", [path]))

    def test_a_guard_hook_changed_before_the_fix_session_still_counts(self):
        change = 'echo : >> "$(git config core.hooksPath)/pre-push"'
        out = self.run_one(
            self.build(post=[change]),
            verdict_line("fix", 1),
            self.fix(),
            verdict_line(),
        )
        self.assertEqual(out["word"], "ISSUES")
        self.assertIn("guard hook pre-push", out["touched"][0])

    def unchanged(self, fix: dict) -> dict:
        """A fix session that leaves the same files. A second look could only disagree."""
        out = self.run_one(self.build(), verdict_line("fix", 1), fix, verdict_line())
        self.assertEqual(self.roles(), ["build", "review", "fix"])
        self.assertEqual(
            (out["word"], out["verdict"], out["merged"]), ("ISSUES", "fix", False)
        )
        return out

    def test_a_fix_session_with_no_commit_keeps_the_verdict(self):
        self.unchanged(self.fix(commit=False, pre=()))

    def test_a_fix_session_with_an_empty_commit_keeps_the_verdict(self):
        empty = "git commit -q --allow-empty -m nothing"
        self.unchanged(self.fix(commit=False, pre=(empty,)))

    def test_a_fix_session_can_answer_a_finding_with_an_open_call(self):
        call = "Is the finding right? — no — low"
        out = self.unchanged(self.fix(commit=False, pre=(), calls=[call]))
        self.assertEqual(out["open_calls"], [call])

    def test_a_verify_that_turns_green_with_no_change_is_never_pass(self):
        self.config(verify="test -e $HOME/green")
        fix = self.fix(commit=False, pre=("touch $HOME/green",))
        out = self.run_one(self.build(), fix, verdict_line())
        self.assertEqual(
            (out["word"], out["reason"], out["verify_rc"]),
            ("GAP", "the fix session changed nothing, so no review ran", 0),
        )
        self.assertEqual(self.roles(), ["build", "fix"])

    def test_a_wait_before_a_fix_session_keeps_the_lease(self):
        reset = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(time.time() + 900))
        self.ready("job")
        self.script(
            usage_entry(),
            *turns(self.build(), verdict_line("fix", 1)),
            usage_entry(90, 14, reset=reset),
            usage_entry(20, 14),
            self.fix(),
            usage_entry(21, 14),
            *turns(verdict_line()),
        )
        r = self.go("run", "job", tick_seconds=300)
        self.assertEqual(self.outcomes()["job-handoff"]["word"], "PASS", r.err)
        self.assertGreaterEqual(FastBoard.touched.count("job-handoff"), 3)

    def test_a_fix_session_that_ends_in_error_is_gap(self):
        fix = self.fix(is_error=True)
        out = self.run_one(self.build(), verdict_line("fix", 1), fix)
        self.assertEqual((out["word"], out["end"]), ("GAP", "error"))
        self.assertIsNone(out["verify_rc"])  # the check of the build says nothing now

    def test_zero_fix_rounds_reviews_and_never_fixes(self):
        self.config(verify="true", limits={"fixRounds": 0})
        out = self.run_one(self.build(), verdict_line("fix", 1))
        self.assertEqual((out["word"], self.roles()), ("ISSUES", ["build", "review"]))

    def test_a_limit_before_the_review_is_a_gap_and_hands_back(self):
        self.ready("job", "next")
        self.script(usage_entry(), *turns(self.build()), usage_entry(44, 61))
        r = self.go("run", "job", "next")
        self.assertEqual(r.code, 1)
        out = self.outcomes()["job-handoff"]
        self.assertEqual((out["word"], out["end"]), ("GAP", "limit"))
        self.assertEqual((out["lease"], out["commits"]), ("released", 1))
        self.assertEqual(self.branches(), ["feature/job-handoff"])
        first = (self.runs()[-1] / "report.md").read_text().splitlines()[0]
        self.assertIn("weekly ceiling of 60%", first)

    def test_a_wait_inside_a_handoff_keeps_the_lease(self):
        reset = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(time.time() + 900))
        self.ready("job")
        self.script(
            usage_entry(),
            *turns(self.build()),
            usage_entry(90, 14, reset=reset),
            usage_entry(20, 14),
            verdict_line(),
            usage_entry(21, 14),
        )
        r = self.go("run", "job", tick_seconds=300)
        self.assertEqual(self.outcomes()["job-handoff"]["word"], "PASS", r.err)
        self.assertGreater(sum(self.sleeps), 800)
        self.assertGreaterEqual(FastBoard.touched.count("job-handoff"), 3)

    def test_the_week_rise_compares_rows_of_one_model(self):
        # the review model has its own weekly row, and it is high before the run starts
        def both(opus):
            entry = usage_entry(41, 10)
            limits = entry["lines"][1]["usage_report"]["rate_limits"]["limits"]
            limits.append(
                {
                    "kind": "weekly_scoped",
                    "group": "weekly",
                    "percent": opus,
                    "resets_at": FAR,
                    "scope": {"model": {"display_name": "Opus"}},
                }
            )
            return entry

        self.config(verify="true", limits={"weekly": {"stopAtPercent": 90}})
        self.ready("job", "next")
        self.script(
            both(50),
            *[both(50), self.build(), both(50)],
            *[both(50), verdict_line(), both(52)],
            *[both(52), self.work("next", reviewed=False), both(52)],
            both(57),
        )
        with mock.patch.object(report, "medians", return_value={"weekly": 9.0}):
            r = self.go("run", "job", "next")
        self.assertEqual(self.outcomes()["job-handoff"]["word"], "PASS", r.err)
        # 57 + 9 expected is 16 above the start of 50: now the rise is too big
        self.assertEqual(self.outcomes()["next-handoff"]["end"], "limit")
        self.assertIn("above the start of 50%", r.err + self.reason())

    def reason(self) -> str:
        return (self.runs()[-1] / "report.md").read_text().splitlines()[0]


# --- the retro -----------------------------------------------------------------------------------


class RetroWorld:
    """What the retro tests share: two mistakes on the board, and a session that answers."""

    KEYS = ("ruled-out:old-a:1", "ruled-out:old-b:1")
    PICK = "close-the-gap"

    def mistakes(self) -> None:
        today = time.strftime("%Y-%m-%d")
        for id_ in ("old-a", "old-b"):
            self.file_doc(id_)
            path = self.doc_path(id_)
            self.put_section(path, "Ruled out", "- a way — it failed — a.txt:1")
            self.put_field(path, "updated", today)

    def a_class(self, id_=PICK, **over) -> dict:
        return {
            "name": "the same gap",
            "keys": list(self.KEYS),
            "level": "test",
            "skipped": "a structure change does not reach it",
            "proposal": "add a test",
            "fails_on": self.KEYS[0],
            "pick": "build",
            "why_not": "",
            "handoff": {
                "id": id_,
                "title": "Close the gap",
                "context": "ANSWER-TEXT it came back twice.",
                "where": [{"path": "a.txt", "what": "the gap"}],
                "verify": [{"name": "unit", "how": "run the tests"}],
            },
            "prediction": {"what": "no new gap", "days": 30},
            **over,
        }

    def retro(self, *classes: dict, run=None, **more) -> dict:
        """The entry of a retro session that returns these classes."""
        data = {"scores": [], "classes": list(classes), "watch": []}
        entry = {"lines": [result_line(**{"structured_output": data, **more})]}
        return {**entry, "run": run} if run else entry

    def retro_event(self) -> dict:
        (event,) = [e for e in self.events() if e["kind"] == "retro"]
        return event

    def roles(self) -> list[str]:
        return [e["role"] for e in self.events() if e["kind"] == "session"]

    def report_text(self) -> str:
        return (self.runs()[-1] / "report.md").read_text()

    def docs(self) -> set[str]:
        found = self.doc_dir.glob("*-handoff.md")
        return {p.name.removesuffix("-handoff.md") for p in found}


class RetroOnTheBoard(RetroWorld, Base):
    """One whole run with every write on the real board."""

    def test_a_retro_files_and_builds_its_pick(self):
        self.mistakes()
        self.ready("job")
        self.script(
            usage_entry(),
            *turns(self.work("job"), self.retro(self.a_class()), self.work(self.PICK)),
        )
        r = self.go("run", "job", "--retro")
        self.assertEqual(r.code, 0, r.err)
        self.assertEqual(self.roles(), ["build", "review", "retro", "build", "review"])
        outs = self.outcomes()
        pick = outs[f"{self.PICK}-handoff"]
        self.assertEqual((pick["word"], pick["merged"]), ("PASS", True), pick)
        doc = self.make().doc(self.PICK)
        self.assertEqual((doc.status, doc.review), ("open", "pending"))
        self.assertIn("No person picked it.", doc.sections["Decisions"])
        self.assertFalse(self.leased(self.PICK))
        # the work of the pick stands on the work of the first handoff, in the run branch
        self.assertEqual(
            self.git(
                self.repo, "merge-base", outs["job-handoff"]["branch"], pick["branch"]
            ),
            self.git(self.repo, "rev-parse", outs["job-handoff"]["branch"]),
        )
        event = self.retro_event()
        record = self.make().doc(event["record"])
        self.assertEqual(record.kind, "standalone")
        self.assertIn(self.PICK, record.sections["Filed"])
        self.assertEqual(
            self.main_commit, self.git(self.repo, "rev-parse", "main").strip()
        )
        text = self.report_text()
        self.assertIn("### Retro", text)
        self.assertIn(event["record"], text)
        self.assertIn(f"| PASS | {self.PICK}-handoff — Close the gap |", text)


class Retros(RetroWorld, Fast):
    def setUp(self):
        super().setUp()
        self.mistakes()

    def run_retro(self, *sessions: dict, code=0, **over) -> Result:
        self.script(usage_entry(), *turns(*sessions))
        r = self.go("run", "--retro", **over)
        self.assertEqual(r.code, code, r.err)
        return r

    def nothing_filed(self, why: str) -> None:
        """The run stopped with this reason, and the board got no record and no pick."""
        self.assertEqual(self.docs(), {"old-a", "old-b"})
        event = self.retro_event()
        self.assertEqual((event["record"], event["picks"]), (None, []))
        self.assertIn(why, event["reason"])
        text = self.report_text()
        self.assertTrue(
            text.startswith("**Stopped early — the retro gave no usable answer**"), text
        )
        self.assertIn(why, text)
        self.assertNotIn("ANSWER-TEXT", text)

    def test_a_retro_alone(self):
        self.run_retro(self.retro(self.a_class()), self.work(self.PICK))
        self.assertEqual(self.roles(), ["retro", "build", "review"])
        self.assertEqual(self.outcomes()[f"{self.PICK}-handoff"]["word"], "PASS")

    def test_a_file_pick_is_not_built(self):
        self.run_retro(self.retro(self.a_class(pick="file")))
        self.assertEqual(self.roles(), ["retro"])
        self.assertEqual(self.outcomes(), {})
        doc = self.make().doc(self.PICK)
        self.assertEqual((doc.status, doc.review), ("open", ""))
        self.assertFalse(self.leased(self.PICK))
        self.assertIn("filed only", self.report_text())

    def test_no_class_ends_the_run_well(self):
        self.run_retro(self.retro())
        event = self.retro_event()
        self.assertEqual((event["picks"], event["unjudged"]), ([], 2))
        record = self.make().doc(event["record"])
        self.assertIn("No class", record.sections["Classes"])
        self.assertEqual(self.roles(), ["retro"])
        self.assertIn("2 items were not judged", self.report_text())

    def test_a_defect_files_nothing(self):
        bad = self.a_class(keys=[*self.KEYS, "ruled-out:ANSWER-TEXT:9"])
        self.run_retro(self.retro(bad), code=1)
        self.nothing_filed("the answer has 1 defect")
        self.assertIn("ANSWER-TEXT", self.retro_event()["defects"][0])

    def test_a_secret_in_a_pick_files_nothing(self):
        key = "AKIA" + "ABCDEFGHIJKLMNOP"
        bad = self.a_class()
        bad["handoff"]["context"] = f"the key {key} is there"
        r = self.run_retro(self.retro(bad), code=1)
        self.nothing_filed("the secret scan of the board matched 1 text")
        for text in (r.out, r.err, json.dumps(self.events()), self.report_text()):
            self.assertFalse(key in text, "the key is in an output")

    def test_no_answer_files_nothing(self):
        for more in (
            {"structured_output": None},
            {"structured_output": ["x"]},
            {"is_error": True, "subtype": "error_during_execution"},
        ):
            with self.subTest(more):
                self.calls.unlink(missing_ok=True)
                self.run_retro(self.retro(**more), code=1)
                self.nothing_filed("")

    def test_a_retro_that_changes_something_is_void(self):
        hook = (
            'echo "exit 0" > "$(git config core.hooksPath)/reference-transaction"'
            " && git branch rogue"
        )
        for command, why in (
            ("echo x > note.txt", "the retro changed the worktree"),
            ("git commit -q --allow-empty -m no", "the retro changed the worktree"),
            (hook, "the retro changed a guard hook"),
        ):
            with self.subTest(command):
                self.calls.unlink(missing_ok=True)
                self.run_retro(self.retro(self.a_class(), run=command), code=1)
                self.nothing_filed(why)

    def test_the_check_uses_the_digest_that_the_runner_made(self):
        # a session can write outside the worktree, and an edited digest would accept its own keys
        script = (
            "import glob,os;"
            "f=glob.glob(os.path.expanduser('~/.agents/afk/runs/*/retro/digest.json'))[-1];"
            "s=open(f).read().replace('ruled-out:old-b:1','ruled-out:forged:1');"
            "open(f,'w').write(s)"
        )
        command = f"python3 -I -c {shlex.quote(script)}"
        forged = self.a_class(keys=[self.KEYS[0], "ruled-out:forged:1"])
        self.run_retro(self.retro(forged, run=command), code=1)
        self.nothing_filed("the answer has 1 defect")

    def test_no_retro_after_a_stop(self):
        self.ready("job")
        self.script(
            usage_entry(),
            usage_entry(),
            self.work("job", sleep=30),
            usage_entry(96, 14),
            usage_entry(96, 14),
        )
        r = self.go("run", "job", "--retro", tick_seconds=0.3)
        self.assertEqual(r.code, 1)
        self.assertEqual(self.roles(), ["build"])
        self.assertIn("The run ended before the retro.", self.report_text())

    def stop_command(self) -> str:
        words = (sys.executable, "-I", str(SCRIPT), "--repo", str(self.repo), "stop")
        return shlex.join(words)

    def test_a_stop_before_the_retro_starts_no_retro(self):
        self.ready("job")
        entry = verdict_line(run=self.stop_command())
        self.script(usage_entry(), *turns(self.work("job", reviewed=False), entry))
        self.assertEqual(self.go("run", "job", "--retro").code, 1)
        self.assertEqual(self.roles(), ["build", "review"])

    def test_a_stop_after_the_filing_leaves_the_picks_open(self):
        self.run_retro(self.retro(self.a_class(), run=self.stop_command()), code=1)
        self.assertEqual(self.roles(), ["retro"])
        self.assertEqual(self.make().doc(self.PICK).status, "open")
        self.assertFalse(self.leased(self.PICK))
        self.assertIn(
            f"| NOT STARTED | {self.PICK}-handoff — Close the gap |", self.report_text()
        )

    def second_class(self) -> dict:
        # two more mistakes on the board
        for id_ in ("old-c", "old-d"):
            self.file_doc(id_)
            self.put_section(self.doc_path(id_), "Ruled out", "- a — b — c")
            self.put_field(self.doc_path(id_), "updated", time.strftime("%Y-%m-%d"))
        keys = ["ruled-out:old-c:1", "ruled-out:old-d:1"]
        return self.a_class("second", keys=keys, fails_on=keys[0], name="other")

    def test_a_pick_that_the_board_refuses_does_not_stop_the_others(self):
        second = self.second_class()
        real = board.Board.file_pick

        def refuse(b, pick, record, run):
            if pick.id == self.PICK:
                raise board.BoardError("no room")
            return real(b, pick, record, run)

        with mock.patch.object(board.Board, "file_pick", refuse):
            self.run_retro(self.retro(self.a_class(), second), self.work("second"))
        self.assertEqual(
            [p["id"] for p in self.retro_event()["picks"]], ["second-handoff"]
        )
        self.assertEqual(list(self.outcomes()), ["second-handoff"])
        self.assertIn(f"the board refused the pick {self.PICK}", self.report_text())

    def test_the_command_lowers_the_picks_of_a_run(self):
        two = self.retro(self.a_class(), self.second_class())
        self.script(usage_entry(), *turns(two))
        r = self.go("run", "--retro", "--handoffs", "1")
        self.assertEqual(r.code, 1, r.out + r.err)
        self.assertEqual(self.roles(), ["retro"])
        self.assertIn("slot", " ".join(self.retro_event()["defects"]))

    def test_a_record_that_the_board_refuses_files_no_pick(self):
        with mock.patch.object(
            board.Board, "file_record", side_effect=board.BoardError("no room")
        ):
            self.run_retro(self.retro(self.a_class()), code=1)
        self.nothing_filed("the board refused the record")

    def test_a_moved_branch_stops_the_run_before_the_filing(self):
        move = (
            f"git -C {shlex.quote(str(self.repo))} -c core.hooksPath=/dev/null"
            " commit -q --allow-empty -m moved"
        )
        # the owner's own commit on main, while the retro runs
        self.script(usage_entry(), *turns(self.retro(self.a_class(), run=move)))
        self.assertEqual(self.go("run", "--retro").code, 1)
        self.assertEqual(self.docs(), {"old-a", "old-b"})
        self.assertIn("BRANCH moved during the run", self.report_text())

    def test_a_change_of_the_main_checkout_is_in_the_report(self):
        path = shlex.quote(str(self.repo / "a.txt"))
        self.run_retro(self.retro(self.a_class(pick="file"), run=f"echo x > {path}"))
        self.assertEqual(len(self.retro_event()["picks"]), 1)
        words = "the main checkout changed during the retro session"
        self.assertIn(words, self.report_text())
        (call,) = self.sessions_started()
        self.assertNotIn(f"{self.repo}.", call["prompt"])
        self.assertNotIn(f"{self.repo} ", call["prompt"])

    def test_a_pick_with_the_id_of_the_record_gets_another_one(self):
        day = time.strftime("%Y-%m-%d")
        self.run_retro(self.retro(self.a_class(id_=f"retro-{day}", pick="file")))
        event = self.retro_event()
        (pick,) = event["picks"]
        self.assertNotEqual(pick["id"], event["record"])
        short = pick["id"].removesuffix("-handoff")
        record = self.make().doc(event["record"])
        self.assertIn(f"- {short} — ", record.sections["Filed"])
        self.assertIn(f" — fix {short} — ", record.sections["Predictions"])

    def test_a_doc_that_has_no_commit_is_in_the_report(self):
        for role, word in (("record", "retro-"), ("pick", self.PICK)):
            with self.subTest(role):
                self.calls.unlink(missing_ok=True)
                name = "file_record" if role == "record" else "file_pick"
                file = getattr(board.Board, name)

                def uncommitted(bd, *args, file=file):
                    raise board.Uncommitted(file(bd, *args), "git commit failed")

                with mock.patch.object(board.Board, name, uncommitted):
                    self.run_retro(self.retro(self.a_class()), self.work(self.PICK))
                event = self.retro_event()
                self.assertTrue(event["record"])
                (pick,) = event["picks"]
                doc = event["record"] if role == "record" else pick["id"]
                self.assertIn(word, doc)
                self.assertEqual(pick["build"], role == "record")
                self.assertIn(
                    f"{doc} is on the board and has no commit", self.report_text()
                )
                for path in self.doc_dir.glob("*-handoff.md"):
                    if path.name.startswith(("retro-", self.PICK)):
                        path.rename(self.root / f"{role}-{path.name}")

    def test_the_week_rise_of_the_retro_model(self):
        # the retro model has its own weekly row, and it is high before the run starts
        def both(level):
            entry = usage_entry(41, 10)
            limits = entry["lines"][1]["usage_report"]["rate_limits"]["limits"]
            limits.append(
                {
                    "kind": "weekly_scoped",
                    "group": "weekly",
                    "percent": level,
                    "resets_at": FAR,
                    "scope": {"model": {"display_name": "Fable"}},
                }
            )
            return entry

        self.config(
            verify="true",
            limits={"weekly": {"stopAtPercent": 90}},
            models={"retro": {"model": "claude-fable-5-2", "effort": "high"}},
        )
        self.ready("job")
        for level, roles in (
            (52, ["build", "review", "retro"]),
            (57, ["build", "review"]),
        ):
            with self.subTest(level):
                self.calls.unlink(missing_ok=True)
                self.put_field(self.doc_path("job"), "review", "")
                self.script(
                    both(50),
                    *[both(50), self.work("job", reviewed=False), both(50)],
                    *[both(50), verdict_line(), both(level)],
                    *[both(level), self.retro(), both(level)],
                )
                with mock.patch.object(report, "medians", return_value={"weekly": 9.0}):
                    r = self.go("run", "job", "--retro")
                self.assertEqual(self.roles(), roles, r.err)

    def test_the_retro_session_is_read_only(self):
        self.config(verify="true", reviewPluginsOff=["mem@acme"])
        with mock.patch.dict(os.environ, {"HANDOFF_REPO": "acme-api"}):
            self.run_retro(self.retro(self.a_class(pick="file")))
        folder = self.runs()[-1] / "retro"
        got = json.loads((folder / "settings.json").read_text())
        self.assertLessEqual(
            {"Edit", "Write", "NotebookEdit"}, set(got["permissions"]["deny"])
        )
        self.assertEqual(got["enabledPlugins"], {"mem@acme": False})
        (call,) = self.sessions_started()
        self.assertEqual([n for n in call["env_names"] if n.startswith("HANDOFF_")], [])
        self.assertIn("claude-opus-5-6", call["argv"])
        self.assertIn(str(folder / "digest.json"), call["prompt"])
        tree = Path(call["cwd"])
        self.assertEqual(tree.name, f"repo-afk-retro-{self.runs()[-1].name}")
        self.assertEqual(self.git(tree, "rev-parse", "HEAD").strip(), self.main_commit)
        self.assertIn(tree.name, self.report_text())

    def test_the_digest_leaves_out_restricted_docs_and_the_work_of_the_run(self):
        self.file_doc("hidden", restricted=True)
        self.ready("job")
        for id_ in ("hidden", "job"):
            self.put_section(self.doc_path(id_), "Ruled out", "- a — b — c")
            self.put_field(self.doc_path(id_), "updated", time.strftime("%Y-%m-%d"))
        self.script(usage_entry(), *turns(self.work("job"), self.retro()))
        self.assertEqual(self.go("run", "job", "--retro").code, 0)
        digest = json.loads((self.runs()[-1] / "retro" / "digest.json").read_text())
        self.assertEqual({i["key"] for i in digest["items"]}, set(self.KEYS))


class RetroPlans(RetroWorld, Fast):
    """The plan and the preflight of a run with --retro."""

    def setUp(self):
        super().setUp()
        self.mistakes()

    def plan(self, *argv: str, **over) -> Result:
        self.calls.unlink(missing_ok=True)
        self.script(usage_entry())
        return self.go("plan", *argv, **over)

    def refused(self, why: str, *argv: str) -> None:
        r = self.plan(*argv, "--retro")
        self.assertEqual(r.code, 2, r.out)
        self.assertIn(f"  - {why}", r.out)

    def test_a_plan_with_a_retro_names_what_the_yes_covers(self):
        self.ready("job")
        self.config(
            verify="true",
            reviewPluginsOff=["mem@acme"],
            models={"retro": {"model": "claude-fable-5-2", "effort": "low"}},
        )
        r = self.plan("job", "--retro")
        self.assertEqual(r.code, 0, r.err)
        for text in (
            "Retro: yes, when the queue is empty. 2 evidence items, 0 open predictions, "
            "repository name repo\n"
            "     It may pick up to 2 fixes. Your yes also covers building them. "
            "The merge stays with you\n",
            "Sessions: at most 13.",  # three handoffs of four sessions, and the retro
            "; retro claude-fable-5-2, effort low\n",
            "(claude-fable-5-2)",
            "Past retro sessions (median of the last 10): session unknown",
            "Plugins off in a review and in the retro: mem@acme",
        ):
            self.assertIn(text, r.out)
        # the plan starts no session, files nothing and makes no worktree
        self.assertEqual(self.sessions_started(), [])
        self.assertEqual(self.docs(), {"old-a", "old-b", "job"})
        self.assertEqual(self.runs(), [])

    def test_a_plan_without_a_retro_is_unchanged(self):
        self.ready("job")
        self.config(verify="true", reviewPluginsOff=["mem@acme"])
        r = self.plan("job")
        self.assertEqual(r.code, 0, r.err)
        self.assertNotIn("retro", r.out.lower())
        self.assertIn("Sessions: at most 4. Each handoff gets", r.out)
        self.assertIn("Plugins off in a review: mem@acme\n", r.out)

    def test_no_id_and_no_retro_is_refused(self):
        for command in ("plan", "run"):
            r = self.go(command)
            self.assertEqual((r.code, r.out), (2, ""))
            self.assertIn("name a handoff, or use --retro", r.err)
        self.assertFalse(self.calls.exists())

    def test_a_retro_with_no_open_handoff_can_start(self):
        r = self.plan("--retro")
        self.assertEqual(r.code, 0, r.out)
        self.assertIn("Handoffs, in order (0 of at most 3):\n  none\n", r.out)
        self.assertIn("Sessions: at most 13.", r.out)

    def test_a_missing_retro_skill_is_refused(self):
        with mock.patch.object(retro, "find_skill", return_value=None):
            self.refused("--retro needs the skill x442-retro next to this one")

    def test_a_board_with_no_scan_is_refused(self):
        with mock.patch.object(
            board.Board, "scan", side_effect=board.BoardError("exit 1")
        ):
            self.refused(
                "the board CLI has no scan command: update the board with the "
                "setup-handoff skill"
            )

    def test_no_free_slot_is_refused(self):
        self.config(verify="true", limits={"handoffs": 1})
        self.ready("job")
        self.refused(
            "--retro needs a free handoff slot, and limits.handoffs is 1", "job"
        )
        self.assertEqual(self.plan("--retro").code, 0)

    def test_the_command_can_lower_the_handoffs(self):
        r = self.plan("--retro", "--handoffs", "1")
        self.assertEqual(r.code, 0, r.err)
        self.assertIn("Handoffs, in order (0 of at most 1):", r.out)
        self.assertIn("It may pick up to 1 fix", r.out)
        self.assertIn("Sessions: at most 5.", r.out)
        self.assertIn("(0 of at most 3)", self.plan("--retro").out)

    def test_the_command_never_raises_the_handoffs(self):
        self.config(verify="true", limits={"handoffs": 2})
        for command in ("plan", "run"):
            for number in ("3", "0", "-1"):
                with self.subTest(command=command, number=number):
                    r = self.go(command, "--retro", f"--handoffs={number}")
                    self.assertEqual((r.code, r.out), (2, ""))
                    self.assertIn(
                        "--handoffs must be from 1 to limits.handoffs, which is 2",
                        r.err,
                    )
        self.assertEqual(self.sessions_started(), [])

    def test_evidence_that_cannot_be_read_is_refused(self):
        with mock.patch.object(
            retro.Retro, "digest", side_effect=retro.RetroError("no section folder")
        ):
            self.refused("the retro evidence cannot be read: no section folder")

    def test_the_plan_leaves_no_file_behind(self):
        made = self.root / "tmp"
        made.mkdir()
        with mock.patch.object(tempfile, "tempdir", str(made)):
            self.assertEqual(self.plan("--retro").code, 0)
        self.assertEqual(list(made.iterdir()), [])


# --- the guard -----------------------------------------------------------------------------------


class Guard(Fast):
    def owner_move(self, branch_dir: str) -> str:
        """A commit that skips the guard hooks, as the owner's own shell would make it."""
        return (
            f"git -C {shlex.quote(branch_dir)} -c core.hooksPath=/dev/null "
            f"commit -q --allow-empty -m owner"
        )

    def test_moved_main_stops_the_run(self):
        self.ready("one", "two")
        move = self.owner_move(str(self.repo))
        self.script(usage_entry(), *turns(self.work("one", post=(move,))))
        r = self.go("run", "one", "two")
        self.assertEqual(r.code, 1)
        self.assertNotEqual(
            self.main_commit, self.git(self.repo, "rev-parse", "main").strip()
        )
        text = (self.runs()[-1] / "report.md").read_text()
        self.assertTrue(
            text.startswith("**Stopped early — BRANCH moved during the run: main**"),
            text,
        )
        self.assertNotIn("session moved", text)  # it names no culprit
        out = self.outcomes()["one-handoff"]
        self.assertEqual((out["word"], out["end"]), ("GAP", "branch-moved"))
        self.assertIsNone(out["verify_rc"])  # nothing ran after the move
        self.assertEqual(list(self.outcomes()), ["one-handoff"])
        self.assertFalse(self.leased("one"))
        self.assertFalse(self.leased("two"))

    def test_a_guard_hook_that_the_session_changed_is_issues(self):
        self.ready("job")
        hook = '"$(git config core.hooksPath)/pre-push"'
        self.script(usage_entry(), *turns(self.work("job", post=[f"echo : >> {hook}"])))
        self.go("run", "job")
        out = self.outcomes()["job-handoff"]
        self.assertEqual(
            (out["word"], out["touched"]),
            ("ISSUES", ["the session changed the guard hook pre-push"]),
        )

    def test_commit_on_another_branch_does_not(self):
        other = self.repo.parent / "owner-tree"
        self.git(self.repo, "worktree", "add", "-q", "-b", "owner/work", str(other))
        self.ready("job")
        move = self.owner_move(str(other))
        self.script(usage_entry(), *turns(self.work("job", post=(move,))))
        r = self.go("run", "job")
        self.assertEqual(r.code, 0, r.err)
        text = (self.runs()[-1] / "report.md").read_text()
        self.assertNotIn("BRANCH moved", text)
        self.assertNotIn("Stopped early", text)
        self.assertEqual(self.outcomes()["job-handoff"]["word"], "PASS")

    def test_the_session_cannot_commit_on_main_with_the_guard_on(self):
        self.ready("job")
        attempt = (
            f"git -C {shlex.quote(str(self.repo))} commit -q --allow-empty -m nope"
        )
        self.script(usage_entry(), *turns(self.work("job", post=(f"! {attempt}",))))
        r = self.go("run", "job")
        self.assertEqual(r.code, 0, r.err)
        self.assertEqual(
            self.main_commit, self.git(self.repo, "rev-parse", "main").strip()
        )
        self.assertEqual(self.outcomes()["job-handoff"]["word"], "PASS")


# --- crashes -------------------------------------------------------------------------------------


class Crashes(Fast):
    def test_crash_still_writes_the_report(self):
        self.ready("job")
        gone = 'mv "$PWD" "$PWD.moved"'
        self.script(
            usage_entry(),
            *turns(self.work("job", pre=(gone,), commit=False, brief=False)),
        )
        r = self.go("run", "job")
        self.assertEqual(r.code, 0, r.err)
        out = self.outcomes()["job-handoff"]
        self.assertEqual((out["word"], out["end"]), ("GAP", "worktree-gone"))
        self.assertFalse(self.leased("job"))
        self.assertEqual(len(self.report_docs()), 1)
        self.assertTrue((self.runs()[-1] / "report.md").exists())

    def test_a_runner_error_ends_the_run_with_a_report(self):
        self.ready("one", "two")
        self.script(usage_entry(), *turns(self.work("one")))
        with mock.patch.object(
            afk_run.Run, "inspect", side_effect=RuntimeError("boom")
        ):
            r = self.go("run", "one", "two")
        self.assertEqual(r.code, 1)
        out = self.outcomes()["one-handoff"]
        self.assertEqual((out["word"], out["end"]), ("GAP", "runner-error"))
        self.assertFalse(self.leased("one"))
        self.assertFalse(self.leased("two"))
        text = (self.runs()[-1] / "report.md").read_text()
        self.assertTrue(
            text.startswith(
                "**Stopped early — the runner stopped on an error (RuntimeError)**"
            )
        )
        self.assertEqual(len(self.report_docs()), 1)

    def test_a_handoff_the_plan_refused_is_left_out_and_named(self):
        self.ready("secret")
        self.put_field(self.doc_path("secret"), "sensitivity", "restricted")
        self.ready("job")
        self.script(usage_entry(), *turns(self.work("job")))
        r = self.go("run", "secret", "job")
        self.assertEqual(r.code, 0, r.err)
        self.assertEqual(list(self.outcomes()), ["job-handoff"])
        self.assertIn(
            "secret-handoff — restricted", (self.runs()[-1] / "report.md").read_text()
        )

    def test_a_refused_export_is_a_gap_with_no_worktree_and_no_session(self):
        self.ready("job")
        self.script(usage_entry(), usage_entry(), usage_entry())
        refuse = mock.patch.object(
            board.Board,
            "export",
            side_effect=board.BoardError("refused"),
        )
        with refuse:
            r = self.go("run", "job")
        self.assertEqual(r.code, 0, r.err)
        out = self.outcomes()["job-handoff"]
        self.assertEqual(
            (out["word"], out["end"], out["lease"]), ("GAP", "export-failed", "none")
        )
        self.assertEqual(self.sessions_started(), [])
        self.assertFalse(self.tree("job").exists())
        self.assertFalse(self.leased("job"))

    def test_a_filing_failure_prints_the_report_path_and_exits_1(self):
        self.ready("job")
        self.script(usage_entry(), *turns(self.work("job")))
        with mock.patch.object(
            board.Board,
            "file_report",
            side_effect=board.BoardError("no"),
        ):
            r = self.go("run", "job")
        self.assertEqual(r.code, 1)
        self.assertIn(str(self.runs()[-1] / "report.md"), r.err)
        self.assertTrue((self.runs()[-1] / "report.md").exists())
        self.assertFalse(self.leased("job"))


class Credentials(Base):
    REMOTE = True

    def test_a_credential_in_a_finding_never_reaches_the_board(self):
        key = "AKIA" + "ABCDEFGHIJKLMNOP"
        self.ready("job")
        self.publish()
        bad = verdict_line("rework", 1)
        data = bad["lines"][0]["structured_output"]
        data["findings"][0]["what"] = f"the key {key} is in the file"
        self.script(usage_entry(), *turns(self.work("job", reviewed=False), bad))
        r = self.go("run", "job")
        self.assertEqual(r.code, 0, r.err)
        out = self.outcomes()["job-handoff"]
        self.assertEqual((out["word"], out["withheld"]), ("BLOCKED", True))
        everything = self.git(
            self.root, "--git-dir", str(self.bare), "log", "-p", "--all"
        )
        self.assertFalse(key in everything, "the key is in the remote board")
        state = self.make().doc("job").sections["Current state"]
        self.assertIn("The AFK review says rework.", state)
        for path in [*self.report_docs(), self.runs()[-1] / "report.md"]:
            self.assertFalse(key in path.read_text(), "the key is in a report")

    def test_a_credential_in_an_open_call_never_reaches_the_board(self):
        # built at run time, so that no scanner reads a key in this file
        key = "AKIA" + "ABCDEFGHIJKLMNOP"
        self.ready("job")
        self.publish()
        self.script(
            usage_entry(),
            *turns(self.work("job", calls=[f"which key? {key} — A — low"])),
        )
        r = self.go("run", "job")
        self.assertEqual(r.code, 0, r.err)
        out = self.outcomes()["job-handoff"]
        self.assertEqual(out["word"], "ISSUES")
        self.assertTrue(out["withheld"])
        self.assertIn("the board refused the worker's text", out["reason"])
        self.assertIn(self.tree("job").name, out["reason"])
        self.assertNotIn(str(self.root), out["reason"])  # a folder name, not a path
        self.assertEqual(out["lease"], "released")
        everything = self.git(
            self.root, "--git-dir", str(self.bare), "log", "-p", "--all"
        )
        self.assertNotIn(key, everything)
        self.assertIn("release job-handoff", everything)
        self.assertEqual(self.make().doc("job").review, "pending")
        # the report holds no value: not on the board, not in the local copy
        ledger = self.runs()[-1] / "ledger.jsonl"
        for path in [*self.report_docs(), self.runs()[-1] / "report.md", ledger]:
            self.assertNotIn(key, path.read_text())
        # the remote has the filed report
        self.assertTrue(any(f.startswith("afk-") for f in self.remote_files()))
        self.assertEqual(r.err.count(key), 0)


# --- the lease on every path ---------------------------------------------------------------------


class Leases(Base):
    """The tests of the write path use the real board and its CLI."""

    def test_the_real_board_exports_a_dependent_of_open_work(self):
        self.ready("first")
        self.ready("second", after="first")
        self.script(
            usage_entry(),
            *turns(self.work("first"), self.work("second", pre=("echo 2 > two.txt",))),
        )
        r = self.go("run", "first", "second")
        self.assertEqual(r.code, 0, r.err)
        outs = self.outcomes()
        self.assertEqual([o["word"] for o in outs.values()], ["PASS", "PASS"])
        for id_ in ("first", "second"):
            self.assertEqual(self.make().doc(id_).review, "pending")
            self.assertEqual(self.make().doc(id_).status, "open")
            self.assertFalse(self.leased(id_))

    def test_an_export_that_claims_and_then_fails_leaves_no_lease(self):
        self.ready("job")
        self.script(usage_entry(), usage_entry(), usage_entry())
        real, seen = board.Board.export, []

        def broken(b, id_, branch, out):
            real(b, id_, branch, out)  # the CLI claims first and writes after
            seen.append(self.leased("job"))
            raise board.BoardError("the brief could not be written")

        with mock.patch.object(board.Board, "export", broken):
            r = self.go("run", "job")
        self.assertEqual(seen, [True])  # the claim did happen
        self.assertEqual(r.code, 0, r.err)
        out = self.outcomes()["job-handoff"]
        self.assertEqual(
            (out["word"], out["end"], out["lease"]),
            ("GAP", "export-failed", "released"),
        )
        self.assertFalse(self.leased("job"))
        self.assertEqual(self.sessions_started(), [])
        self.assertFalse(self.tree("job").exists())
        self.assertEqual(len(self.report_docs()), 1)

    def test_an_open_call_and_a_path_with_a_space(self):
        # the repository lives in a folder with a space, so the worktree, the hooks and the
        # brief paths all hold one
        spaced = self.root / "my space"
        spaced.mkdir()
        moved = spaced / "repo"
        shutil.move(str(self.repo), str(moved))
        self.repo = moved
        call = "A or B? — A — a wrong pick can be undone"
        self.ready("job")
        self.script(usage_entry(), *turns(self.work("job", calls=[call])))
        r = self.go("run", "job")
        self.assertEqual(r.code, 0, r.err)
        out = self.outcomes()["job-handoff"]
        self.assertEqual((out["word"], out["open_calls"]), ("ISSUES", [call]))
        self.assertTrue((self.tree("job") / "work.txt").exists())
        self.assertEqual(self.tree("job").parent, spaced)
        # the call is read back from the doc on the board, and the report shows it
        doc = self.make().doc("job")
        self.assertIn(call, doc.sections["Open calls"])
        (filed,) = self.report_docs()
        self.assertIn(f"- job-handoff — {call}", filed.read_text())
        # the worktree is named by its folder, and no path to it reaches the board
        for text in (
            doc.path.read_text(),
            filed.read_text(),
            (self.runs()[-1] / "report.md").read_text(),
        ):
            self.assertNotIn(str(spaced), text)
        self.assertIn(
            f"worktree {self.tree('job').name}.", doc.sections["Current state"]
        )
        self.assertIn(self.tree("job").name, filed.read_text())
        self.assertFalse(self.leased("job"))


class Closing(Fast):
    """The end of one handoff, with a board that fails in each way it can."""

    def refuse(self, name, times, error=None):
        """The method `name` of the fake board fails for the first `times` calls."""
        real, left = getattr(FastBoard, name), [times]

        def method(b, *args):
            if left[0]:
                left[0] -= 1
                raise error or board.BoardError(f"{name} refused")
            return real(b, *args)

        return mock.patch.object(FastBoard, name, method)

    def interrupt_on(self, command):
        real = procs.shell

        def shell(cmd, *args, **kw):
            if cmd == command:
                raise KeyboardInterrupt
            return real(cmd, *args, **kw)

        return mock.patch.object(afk_run, "shell", shell)

    def one(self, **kw):
        self.ready("job")
        self.script(usage_entry(), *turns(self.work("job", **kw)))

    def test_a_hand_back_that_fails_is_tried_again_with_a_shorter_text(self):
        self.one()
        with self.refuse("hand_back", 1):
            self.assertEqual(self.go("run", "job").code, 0)
        out = self.outcomes()["job-handoff"]
        self.assertEqual((out["word"], out["lease"]), ("PASS", "released"))
        ((_, note),) = FastBoard.handed
        self.assertIn("see the AFK report", note)
        self.assertFalse(self.leased("job"))

    def test_a_landing_check_that_fails_changes_no_outcome(self):
        self.one()
        with mock.patch.object(
            FastBoard, "take_unlanded", side_effect=OSError("disk full")
        ):
            self.assertEqual(self.go("run", "job").code, 0)
        out = self.outcomes()["job-handoff"]
        self.assertEqual((out["word"], out["lease"]), ("PASS", "released"))
        self.assertFalse(self.leased("job"))

    def test_a_hand_back_that_always_fails_says_the_lease_is_kept(self):
        self.one()
        with self.refuse("hand_back", 9):
            self.go("run", "job")
        out = self.outcomes()["job-handoff"]
        self.assertEqual(out["lease"], "kept")
        self.assertTrue(self.leased("job"))
        text = (self.runs()[-1] / "report.md").read_text()
        self.assertIn("THE LEASE IS STILL HELD", text)
        self.assertEqual(len(self.report_docs()), 1)

    def test_a_push_that_did_not_land_is_one_note_in_the_report(self):
        self.one()
        real = FastBoard.hand_back

        def unlanded(b, id, note):
            real(b, id, note)
            b._unlanded = True  # the CLI exits 0 and prints that the push did not land

        with mock.patch.object(FastBoard, "hand_back", unlanded):
            self.assertEqual(self.go("run", "job").code, 0)
        text = (self.runs()[-1] / "report.md").read_text()
        notes = text.split("### Notes", 1)[1]
        self.assertEqual(notes.count("job-handoff did not reach the remote"), 1, notes)
        self.assertNotIn(
            "did not land", text
        )  # fixed words, never the output of the CLI

    def test_a_refused_state_text_is_replaced_by_a_neutral_one(self):
        self.one()
        with self.refuse("set_state", 1):
            self.go("run", "job")
        out = self.outcomes()["job-handoff"]
        self.assertEqual((out["word"], out["withheld"]), ("ISSUES", True))
        self.assertIn("the board refused the worker's text", out["reason"])
        state = FastBoard.states["job-handoff"]
        self.assertIn("The branch is feature/job-handoff", state)
        self.assertNotIn("Commits", state)  # nothing of the worker's is in it
        self.assertEqual(out["lease"], "released")

    def test_a_lapsed_lease_is_said_so_and_not_blamed_on_the_worker(self):
        self.one()
        gone = board.BoardError(
            "handoff checkpoint failed: this session does not hold the lease on job-handoff "
            "(held by another-session, expired). Only the holder can checkpoint it."
        )
        with self.refuse("set_state", 9, gone):
            self.assertEqual(self.go("run", "job").code, 0)
        out = self.outcomes()["job-handoff"]
        self.assertEqual((out["word"], out["withheld"]), ("ISSUES", True))
        self.assertIn("the lease was lost", out["reason"])
        self.assertNotIn("refused the worker's text", out["reason"])
        text = (self.runs()[-1] / "report.md").read_text()
        row = [r for r in text.splitlines() if r.startswith("| ISSUES")][0]
        self.assertIn("the lease was lost", row)

    def test_a_refused_text_with_a_lease_still_held_is_not_a_lost_lease(self):
        self.one()
        with self.refuse("set_state", 1, board.BoardError("secret scan refused it")):
            self.go("run", "job")
        out = self.outcomes()["job-handoff"]
        self.assertIn("the board refused the worker's text", out["reason"])
        self.assertNotIn("lease was lost", out["reason"])

    def test_an_error_that_is_no_board_error_still_hands_back(self):
        self.one()
        bad = UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte")
        with self.refuse("set_state", 9, bad):
            r = self.go("run", "job")
        self.assertEqual(r.code, 0, r.err)
        out = self.outcomes()["job-handoff"]
        self.assertEqual((out["withheld"], out["lease"]), (True, "released"))
        self.assertFalse(self.leased("job"))
        self.assertTrue((self.runs()[-1] / "report.md").exists())
        self.assertEqual(len(self.report_docs()), 1)

    def test_a_crash_while_closing_a_handoff_still_hands_back(self):
        self.one()
        with mock.patch.object(
            afk_run.Run, "missing_boxes", side_effect=RuntimeError("boom")
        ):
            r = self.go("run", "job")
        self.assertEqual(r.code, 0, r.err)
        out = self.outcomes()["job-handoff"]
        self.assertEqual((out["word"], out["lease"]), ("GAP", "released"))
        self.assertFalse(self.leased("job"))
        self.assertEqual(len(self.report_docs()), 1)

    def test_an_interrupt_during_the_export_gives_the_lease_back(self):
        self.ready("job")
        self.script(usage_entry(), usage_entry(), usage_entry())
        real = FastBoard.export

        def export(b, *args):
            real(b, *args)  # the claim happened
            raise KeyboardInterrupt

        with mock.patch.object(FastBoard, "export", export):
            r = self.go("run", "job")
        self.assertEqual(r.code, 1)
        out = self.outcomes()["job-handoff"]
        self.assertEqual((out["word"], out["lease"]), ("GAP", "released"))
        self.assertFalse(self.leased("job"))

    def test_a_lease_that_was_never_claimed_is_not_released_nor_reported_kept(self):
        self.ready("job")
        self.script(usage_entry(), usage_entry(), usage_entry())
        with self.refuse("export", 1):
            self.go("run", "job")
        self.assertEqual(FastBoard.handed, [])  # no release of a doc that nobody held
        self.assertEqual(self.outcomes()["job-handoff"]["lease"], "none")

    NOTME = board.BoardError(
        "handoff release failed: job-handoff is CLAIMED by someone until 09:00 "
        "— only its holder can release it."
    )

    def test_a_release_that_the_cli_refuses_to_a_non_owner_is_not_a_kept_lease(self):
        # the lease ran out during a long session, and another session took it
        self.one()
        with self.refuse("hand_back", 9, self.NOTME):
            self.go("run", "job")
        out = self.outcomes()["job-handoff"]
        self.assertEqual(out["lease"], "none")
        text = (self.runs()[-1] / "report.md").read_text()
        self.assertNotIn("THE LEASE IS STILL HELD", text)

    def test_a_claim_that_another_session_holds_is_not_a_kept_lease(self):
        self.ready("job")
        self.script(usage_entry(), usage_entry(), usage_entry())
        with (
            self.refuse("export", 1),
            self.refuse("holds", 1),  # the table cannot be read either
            self.refuse("hand_back", 9, self.NOTME),
        ):
            self.go("run", "job")
        out = self.outcomes()["job-handoff"]
        self.assertEqual((out["end"], out["lease"]), ("export-failed", "none"))
        text = (self.runs()[-1] / "report.md").read_text()
        self.assertNotIn("THE LEASE IS STILL HELD", text)

    def test_an_interrupt_during_setup_ends_the_run_with_a_report(self):
        self.config(verify="true", setup="echo SETUP")
        self.one()
        with self.interrupt_on("echo SETUP"):
            r = self.go("run", "job")
        self.assertEqual(r.code, 1)
        out = self.outcomes()["job-handoff"]
        self.assertEqual((out["word"], out["end"]), ("GAP", "stopped"))
        self.assertEqual(self.sessions_started(), [])
        self.assertFalse(self.leased("job"))
        text = (self.runs()[-1] / "report.md").read_text()
        self.assertTrue(text.startswith("**Stopped early — interrupted**"), text)
        self.assertEqual(len(self.report_docs()), 1)

    def test_an_interrupt_during_verify_ends_the_run_with_a_report(self):
        self.config(verify="echo VERIFY")
        self.one()
        with self.interrupt_on("echo VERIFY"):
            r = self.go("run", "job")
        self.assertEqual(r.code, 1)
        out = self.outcomes()["job-handoff"]
        self.assertEqual((out["word"], out["end"]), ("GAP", "stopped"))
        self.assertEqual(len(self.sessions_started()), 1)
        self.assertFalse(self.leased("job"))
        text = (self.runs()[-1] / "report.md").read_text()
        self.assertTrue(text.startswith("**Stopped early — interrupted**"), text)
        self.assertEqual(len(self.report_docs()), 1)

    def test_the_interrupt_handler_and_the_close_run_in_a_shield(self):
        self.config(verify="true", setup="echo SETUP")
        self.one()
        seen = []
        halt = afk_run.Run.halt

        def spy(run, reason):
            seen.append((reason, run.sig._depth))
            halt(run, reason)

        with self.interrupt_on("echo SETUP"), mock.patch.object(
            afk_run.Run, "halt", spy
        ):
            self.go("run", "job")
        self.assertEqual([r for r, _ in seen], ["interrupted"])
        self.assertTrue(all(depth > 0 for _, depth in seen), seen)

    def test_a_second_interrupt_in_the_clean_up_loses_nothing(self):
        class Impatient:
            def terminate(self):
                raise KeyboardInterrupt

            def wait(self, timeout=None):
                raise KeyboardInterrupt

        def caffeinate(run):
            run.keep_awake = Impatient()

        self.one()
        before = signal.getsignal(signal.SIGTERM)
        with mock.patch.object(afk_run.Run, "caffeinate", caffeinate):
            r = self.go("run", "job")
        self.assertEqual(r.code, 0, r.err)
        self.assertEqual(signal.getsignal(signal.SIGTERM), before)  # handlers restored
        self.assertEqual(list((self.home / ".agents/afk/locks").iterdir()), [])
        self.assertEqual(len(self.report_docs()), 1)


class Start(Fast):
    def test_the_guard_failing_at_the_start_is_the_reason_in_the_report(self):
        self.ready("job")
        self.script(usage_entry())
        real, calls = guard.snapshot, []

        def snapshot(*args, **kw):
            calls.append(1)
            if len(calls) > 1:  # the first call is the plan's
                raise guard.GuardError("cannot read the branches")
            return real(*args, **kw)

        with mock.patch.object(guard, "snapshot", snapshot):
            r = self.go("run", "job")
        self.assertEqual(r.code, 1)
        text = (self.runs()[-1] / "report.md").read_text()
        self.assertTrue(text.startswith("**Stopped early — the git guard failed"), text)
        self.assertEqual(self.events()[0]["kind"], "start")
        self.assertEqual(self.sessions_started(), [])
        self.assertFalse(self.leased("job"))
        self.assertEqual(len(self.report_docs()), 1)

    def test_the_time_limit_stops_the_run_before_the_next_handoff(self):
        self.config(verify="true", limits={"hours": 1})
        self.ready("one", "two")
        self.script(usage_entry(), *turns(self.work("one")))
        real = FastBoard.hand_back

        def hand_back(b, *args):
            real(b, *args)
            self.skew += 7200  # two hours pass while the first handoff ends

        with mock.patch.object(FastBoard, "hand_back", hand_back):
            r = self.go("run", "one", "two")
        self.assertEqual(r.code, 1)
        self.assertEqual(list(self.outcomes()), ["one-handoff"])
        text = (self.runs()[-1] / "report.md").read_text()
        self.assertTrue(
            text.startswith("**Stopped early — the time limit of 1 hours is reached**"),
            text,
        )
        self.assertFalse(self.leased("two"))


# --- report RUN ----------------------------------------------------------------------------------


class Reports(Base):
    def test_report_renders_again_and_files_only_once(self):
        self.ready("job")
        self.script(usage_entry(), *turns(self.work("job")))
        self.go("run", "job")
        run = self.runs()[-1]
        before = (run / "report.md").read_text()
        (run / "report.md").write_text("changed\n")
        r = self.go("report", run.name)
        self.assertEqual(r.code, 0, r.err)
        self.assertEqual((run / "report.md").read_text(), before)
        self.assertIn("| PASS |", r.out)
        self.assertEqual(len(self.report_docs()), 1)  # already filed: no second doc

    def test_report_of_a_crashed_run_is_filed(self):
        past = self.home / ".agents" / "afk" / "runs" / "20261201-000000"
        past.mkdir(parents=True)
        ledger = report.Ledger(past / "ledger.jsonl")
        ledger.add(
            {
                "kind": "start",
                "run": past.name,
                "repo_path": str(self.repo),
                "handoffs": [{"id": "job-handoff", "title": "Job"}],
            }
        )
        ledger.add(
            {"kind": "begin", "id": "job-handoff", "branch": "feature/job-handoff"}
        )
        with open(past / "ledger.jsonl", "a") as fh:
            fh.write('{"kind": "outcome", "id": "job-han')  # the crash cut the line
        r = self.go("report", past.name)
        self.assertEqual(r.code, 0, r.err)
        self.assertIn("the ledger has no end event", r.out)
        self.assertIn("| GAP | job-handoff — Job |", r.out)
        (filed,) = self.report_docs()
        self.assertIn("the ledger has no end event", filed.read_text())
        self.assertEqual(self.events(past)[-1]["kind"], "report")

    def test_report_of_an_unknown_run_is_refused(self):
        r = self.go("report", "nope")
        self.assertEqual(r.code, 2)
        self.assertIn("no ledger", r.err)


# --- the lock and the other helpers --------------------------------------------------------------


class Locks(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(os.path.realpath(__import__("tempfile").mkdtemp()))
        self.repo = self.tmp / "my repo"
        self.repo.mkdir()
        self.locks = self.tmp / "locks"

    def lock(self, repo=None) -> afk_lock.Lock:
        return afk_lock.Lock(self.locks, repo or self.repo)

    def dead_pid(self) -> int:
        proc = subprocess.Popen(["true"])
        proc.wait()
        return proc.pid

    def test_one_lock_for_each_repository(self):
        other = self.tmp / "other"
        other.mkdir()
        a, b = self.lock(), self.lock(other)
        a.acquire("r1")
        b.acquire("r2")  # another repository: no clash
        with self.assertRaises(common.Refused):
            self.lock().acquire("r3")
        a.release()
        self.lock().acquire("r4")

    def test_release_unlinks_the_owner_file_and_the_folder(self):
        lock = self.lock()
        lock.acquire("r1")
        self.assertEqual(
            json.loads((lock.dir / "owner").read_text())["pid"], os.getpid()
        )
        self.assertEqual(stat.S_IMODE(lock.dir.stat().st_mode), 0o700)
        lock.release()
        self.assertFalse(lock.dir.exists())
        lock.release()  # twice is harmless

    def test_a_lock_of_a_dead_process_is_taken_over(self):
        lock = self.lock()
        lock.dir.mkdir(parents=True)
        (lock.dir / "owner").write_text(
            json.dumps({"pid": self.dead_pid(), "started": "x", "run": "old"})
        )
        self.assertIsNone(lock.holder())
        lock.acquire("new")
        self.assertEqual(json.loads((lock.dir / "owner").read_text())["run"], "new")

    def test_a_reused_process_number_does_not_hold_the_lock(self):
        lock = self.lock()
        lock.dir.mkdir(parents=True)
        # this very process is alive, but it did not start at the time the lock names
        (lock.dir / "owner").write_text(
            json.dumps(
                {
                    "pid": os.getpid(),
                    "started": "Mon Jan  1 00:00:00 2001",
                    "run": "old",
                }
            )
        )
        self.assertIsNone(lock.holder())
        lock.acquire("new")

    def test_a_live_owner_holds_it(self):
        lock = self.lock()
        lock.acquire("r1")
        held = self.lock().holder()
        self.assertEqual((held["pid"], held["run"]), (os.getpid(), "r1"))

    def test_a_folder_with_no_owner_is_a_lock_in_the_making_for_a_while(self):
        lock = self.lock()
        lock.dir.mkdir(parents=True)
        with self.assertRaises(common.Refused):
            lock.acquire("r1")
        old = time.time() - 3600
        os.utime(lock.dir, (old, old))
        lock.acquire("r1")

    def test_two_runners_that_see_the_same_stale_lock_cannot_both_win(self):
        stale = self.lock()
        stale.dir.mkdir(parents=True)
        (stale.dir / "owner").write_text(
            json.dumps({"pid": self.dead_pid(), "started": "x", "run": "old"})
        )
        b_saw, a_done = threading.Event(), threading.Event()
        real = afk_lock.Lock.holder

        def holder(lock):
            got = real(lock)
            if got is None and threading.current_thread().name == "b":
                # runner b has seen the stale lock; runner a takes it before b goes on
                b_saw.set()
                a_done.wait(timeout=2)
            return got

        results = []

        def attempt(name):
            if name == "a":
                b_saw.wait(10)
            try:
                self.lock().acquire(name)
                results.append("won")
            except common.Refused:
                results.append("refused")
            finally:
                if name == "a":
                    a_done.set()

        with mock.patch.object(afk_lock.Lock, "holder", holder):
            threads = [
                threading.Thread(target=attempt, args=(n,), name=n) for n in "ba"
            ]
            for t in threads:
                t.start()
            for t in threads:
                t.join(30)
        self.assertEqual(sorted(results), ["refused", "won"])

    def test_a_lock_folder_that_vanishes_between_two_looks_is_no_lock(self):
        lock = self.lock()  # no folder: it was there for the first look only
        with mock.patch.object(Path, "is_dir", return_value=True):
            self.assertIsNone(lock.holder())

    def test_stop_request_names_one_run(self):
        lock = self.lock()
        lock.request_stop("r1")
        self.assertTrue(lock.stop_requested("r1"))
        self.assertFalse(lock.stop_requested("r2"))


class Boxes(unittest.TestCase):
    def missing(self, verify: str, evidence: str) -> tuple[str, ...]:
        doc = board.Doc(
            "job-handoff",
            Path("job.md"),
            "Job",
            "coordination",
            "open",
            "none",
            False,
            (),
            None,
            (),
            {"Verify": verify},
        )
        rec = afk_run.Rec(doc, result=board.BriefResult("done", evidence, ()))
        return afk_run.Run.missing_boxes(None, rec)  # the method reads only rec

    def test_a_box_name_is_a_whole_word_in_the_evidence(self):
        verify = "- unit — run it\n- docs — read it"
        self.assertEqual(
            self.missing(verify, "community: ran it, ok"), ("unit", "docs")
        )
        self.assertEqual(
            self.missing(verify, "unit-tests: ran it, ok"), ("unit", "docs")
        )
        self.assertEqual(self.missing(verify, "unit: ok; docs: ok"), ())
        self.assertEqual(self.missing(verify, "Unit tests ran. (docs) read."), ())

    def test_a_box_with_a_dash_or_a_dot_in_its_name_is_found(self):
        verify = "- unit-tests — run it\n- v1.2 — check"
        self.assertEqual(self.missing(verify, "unit-tests: ok, v1.2: ok"), ())
        self.assertEqual(
            self.missing(verify, "unit: ok, v1.2x: ok"), ("unit-tests", "v1.2")
        )


class Helpers(unittest.TestCase):
    def test_a_shell_command_passes_its_time_limit_on_the_wall_clock(self):
        tmp = Path(os.path.realpath(__import__("tempfile").mkdtemp()))
        jumped = []

        def clock():
            jumped.append(1)
            return 1000.0 + (10**6 if len(jumped) > 1 else 0)

        began = time.time()
        code = procs.shell(
            "sleep 60",
            tmp,
            dict(os.environ),
            tmp / "log",
            1,
            poll=0.05,
            grace=0.5,
            clock=clock,
        )
        self.assertEqual(code, procs.SHELL_TIMEOUT)
        self.assertLess(time.time() - began, 20)
        self.assertEqual(stat.S_IMODE((tmp / "log").stat().st_mode), 0o600)

    def test_a_shell_command_leaves_no_child_behind(self):
        tmp = Path(os.path.realpath(__import__("tempfile").mkdtemp()))
        code = procs.shell(
            "sleep 300 & echo $! > child.pid",
            tmp,
            dict(os.environ),
            tmp / "log",
            1,
            poll=0.05,
        )
        self.assertEqual(code, 0)
        child = int((tmp / "child.pid").read_text())
        for _ in range(40):
            try:
                os.kill(child, 0)
            except ProcessLookupError:
                return
            time.sleep(0.1)
        self.fail("the background child of the command is still alive")

    def test_a_signal_in_a_shield_is_kept_for_later(self):
        sig = procs.Interrupts()
        sig.install()
        try:
            with sig.shield():
                os.kill(os.getpid(), signal.SIGTERM)
                time.sleep(0.05)
            self.assertTrue(sig.pending)
            with self.assertRaises(KeyboardInterrupt):
                os.kill(os.getpid(), signal.SIGHUP)
                time.sleep(1)
        finally:
            sig.restore()

    def test_names_take_the_next_free_pair(self):
        tmp = Path(os.path.realpath(__import__("tempfile").mkdtemp()))
        repo = tmp / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
        self.assertEqual(procs.names(repo, "a"), ("feature/a", tmp / "repo-afk-a"))
        (tmp / "repo-afk-a").mkdir()  # a folder in the way takes the name for both
        self.assertEqual(procs.names(repo, "a"), ("feature/a-2", tmp / "repo-afk-a-2"))

    def test_the_defaults_judges_match_what_the_tests_assume(self):
        cfg = afkconfig._defaults()
        self.assertTrue(afkconfig.matches("harness/demo/grade_a.py", cfg["judges"]))
        self.assertTrue(
            afkconfig.matches("harness/demo/evals/case-1.json", cfg["judges"])
        )
        self.assertTrue(afkconfig.matches("skills/sdlc/run-afk/new.txt", cfg["frozen"]))


if __name__ == "__main__":
    unittest.main()
