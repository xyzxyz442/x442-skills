#!/usr/bin/env python3
"""Tests for board.py, against the real handoff CLI on a scratch board with a bare remote.

Every test works in a temporary folder: the board, its bare remote and the repository. The
inherited HANDOFF_* and GIT_* variables are cleared first, and HOME and XDG_DATA_HOME point into
the folder, so no user-level CLI and no real board is ever used. Git runs with the system and
global config off and an identity from the environment.

Run: python3 -I test_board.py
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import board  # noqa: E402

SKILLS = HERE.parents[2]
SETUP = SKILLS / "engineering" / "setup-handoff"
PAYLOAD = SETUP / "scripts" / "payload"
TEMPLATES = SETUP / "assets"
ME = "run-session"
OTHER = "other-session"


def clean_env(root: Path) -> dict[str, str]:
    """The environment of every call: no inherited board or git state, no user config."""
    env = {
        k: v
        for k, v in os.environ.items()
        if not (k.startswith("HANDOFF_") or k.startswith("GIT_"))
    }
    env.update(
        HOME=str(root / "home"),
        XDG_DATA_HOME=str(root / "xdg"),
        GIT_CONFIG_GLOBAL="/dev/null",
        GIT_CONFIG_SYSTEM="/dev/null",
        GIT_AUTHOR_NAME="Test",
        GIT_AUTHOR_EMAIL="test@example.com",
        GIT_COMMITTER_NAME="Test",
        GIT_COMMITTER_EMAIL="test@example.com",
    )
    return env


def run(cwd: Path, env: dict, *argv: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        list(argv), cwd=cwd, env=env, capture_output=True, text=True, timeout=120
    )


class Case(unittest.TestCase):
    """A scratch repository and a scratch board with a bare remote, for each test."""

    def setUp(self):
        # Not removed on purpose: the OS reaps the temporary folder.
        self.root = Path(os.path.realpath(tempfile.mkdtemp()))
        (self.root / "home").mkdir()
        (self.root / "xdg").mkdir()
        self.env = clean_env(self.root)
        patcher = mock.patch.dict(os.environ, self.env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.git(self.repo, "init", "-q", "-b", "main")
        (self.repo / "a.txt").write_text("hello\n")
        self.git(self.repo, "add", "-A")
        self.git(self.repo, "commit", "-q", "-m", "init")
        self.board_dir = self.make_board("board")
        self.point(self.board_dir)

    # --- the scratch world ---------------------------------------------------------

    def git(self, where: Path, *args: str) -> str:
        r = run(where, self.env, "git", *args)
        if r.returncode != 0:
            raise AssertionError(f"git {args} failed: {r.stderr}")
        return r.stdout

    def make_board(self, name: str, remote: bool = True, **config) -> Path:
        """A board laid out as an install is: the dispatcher, a vendored CLI, the templates."""
        b = self.root / name
        for sub in ("scripts", "templates", "archive", "briefs"):
            (b / sub).mkdir(parents=True)
        shutil.copy(PAYLOAD / "dispatcher", b / "handoff")
        shutil.copy(PAYLOAD / "handoff", b / "scripts" / "handoff-cli")
        shutil.copy(PAYLOAD / "config.sh", b / "scripts" / "config.sh")
        for tmpl in TEMPLATES.glob("handoff-*-template.md"):
            shutil.copy(tmpl, b / "templates" / tmpl.name)
        (b / "handoff").chmod(0o755)
        (b / "handoff.json").write_text(
            json.dumps({"topology": "cross-repo", "ttlHours": 4, **config}) + "\n"
        )
        (b / ".gitignore").write_text(".locks/\n")
        if remote:
            bare = self.root / f"{name}-origin.git"
            self.git(self.root, "init", "-q", "--bare", "-b", "main", str(bare))
            self.git(b, "init", "-q", "-b", "main")
            self.git(b, "remote", "add", "origin", str(bare))
            self.git(b, "add", "-A")
            self.git(b, "commit", "-q", "-m", "board")
            self.git(b, "push", "-q", "-u", "origin", "HEAD")
        return b

    def point(self, board_dir: Path, **extra) -> None:
        """The repository's own pointer: `board` in .agents/handoff.json."""
        (self.repo / ".agents").mkdir(exist_ok=True)
        (self.repo / ".agents" / "handoff.json").write_text(
            json.dumps({"board": str(board_dir), "repo": "acme-api", **extra})
        )

    @property
    def bare(self) -> Path:
        return self.root / f"{self.board_dir.name}-origin.git"

    def cli(self, *args: str, session: str = OTHER, group: str | None = None):
        """The board CLI as another session, to set up and to look."""
        env = {**self.env, "HANDOFF_SESSION_ID": session, "HANDOFF_NONINTERACTIVE": "1"}
        if group:
            env["HANDOFF_GROUP"] = group
        r = run(self.repo, env, str(self.board_dir / "handoff"), *args)
        if r.returncode != 0:
            raise AssertionError(f"handoff {args} failed: {r.stderr}")
        return r.stdout

    @property
    def doc_dir(self) -> Path:
        return self.board_dir

    def doc_path(self, id: str) -> Path:
        return self.doc_dir / f"{id}-handoff.md"

    def file_doc(
        self,
        id: str,
        *,
        context="Some context.",
        where="a.txt:1",
        verify="- unit — run it",
        after=None,
        plan=None,
        restricted=False,
        title=None,
    ) -> str:
        """Write one coordination handoff, as `handoff new` shapes it. Return its full id.

        The doc is written straight to the board folder, because a call of `new` costs most of a
        second, and the tests file many docs. The CLI reads it as it reads any doc.
        """
        full = f"{id}-handoff"
        front = [
            "---",
            f"id: {full}",
            f"title: {title or f'Job {id}'}",
            "type: coordination",
            "status: open",
            "audience: acme-api",
            "repos: []",
            "severity: medium",
            "environment: dev",
            f"sensitivity: {'restricted' if restricted else 'normal'}",
            f"depends_on: [{after}-handoff]" if after else "depends_on: []",
            "created: 2026-12-25",
            "updated: 2026-12-25",
            "note: ",
            "schema: 4",
            "home: acme-api",
        ]
        if plan:
            front.append(f'plan: "{plan}"')
        body = ["---", ""]
        for heading, text in (
            ("Current state", ""),
            ("Context", context),
            ("Where", where),
            ("Verify", verify),
            ("Decisions", ""),
            ("Ruled out", ""),
            ("Open calls", ""),
            ("Suggested skills", ""),
        ):
            body += [f"## {heading}", "", *([text, ""] if text else [])]
        self.doc_dir.mkdir(parents=True, exist_ok=True)
        self.doc_path(id).write_text("\n".join(front + body))
        return full

    @staticmethod
    def put_section(path: Path, heading: str, text: str) -> None:
        body = path.read_text()
        marker = f"## {heading}\n"
        assert marker in body, heading
        path.write_text(body.replace(marker, f"{marker}\n{text}\n", 1))

    @staticmethod
    def put_field(path: Path, key: str, value: str) -> None:
        body = path.read_text()
        new, n = re.subn(rf"^{key}:.*$", f"{key}: {value}", body, count=1, flags=re.M)
        if not n:
            new = body.replace("\n---\n", f"\n{key}: {value}\n---\n", 1)
        path.write_text(new)

    def publish(self) -> None:
        """Commit and push what a setup left on the board, as a person would."""
        self.git(self.board_dir, "add", "-A")
        self.git(self.board_dir, "commit", "-q", "-m", "setup")
        self.git(self.board_dir, "push", "-q", "origin", "HEAD")

    def make(self, run_id: str = "run-1") -> board.Board:
        return board.Board(self.repo, run_id)

    def remote_files(self) -> list[str]:
        out = self.git(
            self.root,
            "--git-dir",
            str(self.bare),
            "ls-tree",
            "-r",
            "--name-only",
            "HEAD",
        )
        return out.split()

    def remote_subjects(self) -> list[str]:
        out = self.git(self.root, "--git-dir", str(self.bare), "log", "--format=%s")
        return out.splitlines()

    def fill_brief(self, brief: Path, **kw):
        brief.write_text(fill(brief.read_text(), **kw))


# A brief as `handoff export` writes it, cut to the parts that a result touches.
UNFILLED_BRIEF = """---
brief: 1
handoff: job-handoff
title: Job
branch: feature/job
result_status:
result_by:
result_at:
---

# Job

## 5. Definition of done

- unit — run it

## 6. Result — fill this in

<!-- handoff:result:begin -->

### Status

<!-- done | partial | blocked — must match result_status in the frontmatter -->

### What changed

### Evidence

<!-- A command and its output, or a file:line you checked. Not "looks correct". -->

### Commits and PR

### Open questions and follow-ups

<!-- handoff:result:end -->
"""


def fill(text: str, status="done", evidence="unit: ran it, ok", calls=()) -> str:
    """A brief with its Result block filled in, as a session leaves it."""
    text = text.replace("result_status:\n", f"result_status: {status}\n", 1)
    text = text.replace("result_by:\n", "result_by: afk\n", 1)
    text = text.replace("result_at:\n", "result_at: 2026-12-25\n", 1)
    if evidence:
        text = text.replace("### Evidence\n", f"### Evidence\n\n{evidence}\n", 1)
    lines = "".join(f"- {c}\n" for c in calls)
    return text.replace(
        "### Open questions and follow-ups\n",
        f"### Open questions and follow-ups\n\n{lines}",
        1,
    )


# --- finding the board ---------------------------------------------------------------------


class Finding(Case):
    def test_finds_the_board_from_each_source(self):
        want = self.board_dir
        in_repo = self.repo / ".agents" / "handoff"
        cases = {
            "HANDOFF_BOARD_PATH": lambda: mock.patch.dict(
                os.environ, {"HANDOFF_BOARD_PATH": str(want)}
            ),
            "handoff.local.json": lambda: self.write_cfg("handoff.local.json", want),
            "handoff.json": lambda: self.write_cfg("handoff.json", want),
            "in-repo": lambda: self.in_repo(in_repo),
        }
        for name, arrange in cases.items():
            with self.subTest(source=name):
                (self.repo / ".agents" / "handoff.json").unlink(missing_ok=True)
                (self.repo / ".agents" / "handoff.local.json").unlink(missing_ok=True)
                with contextlib.ExitStack() as stack:
                    got = arrange()
                    if hasattr(got, "__enter__"):
                        stack.enter_context(got)
                    found = self.make().board
                expected = in_repo if name == "in-repo" else want
                self.assertEqual(found, expected)

    def write_cfg(self, name: str, target: Path) -> None:
        (self.repo / ".agents").mkdir(exist_ok=True)
        (self.repo / ".agents" / name).write_text(json.dumps({"board": str(target)}))

    def in_repo(self, where: Path) -> None:
        for sub in ("scripts", "templates"):
            (where / sub).mkdir(parents=True, exist_ok=True)
        shutil.copy(
            self.board_dir / "scripts" / "config.sh", where / "scripts" / "config.sh"
        )
        shutil.copy(self.board_dir / "handoff", where / "handoff")
        (where / "handoff").chmod(0o755)

    def test_a_higher_source_wins(self):
        other = self.make_board("other", remote=False)
        self.write_cfg("handoff.json", self.board_dir)
        self.write_cfg("handoff.local.json", other)
        self.assertEqual(self.make().board, other)
        with mock.patch.dict(os.environ, {"HANDOFF_BOARD_PATH": str(self.board_dir)}):
            self.assertEqual(self.make().board, self.board_dir)

    def test_a_relative_board_path_is_read_from_the_repository(self):
        self.write_cfg("handoff.json", Path(os.path.relpath(self.board_dir, self.repo)))
        self.assertEqual(self.make().board, self.board_dir)

    def test_no_board_names_the_four_places(self):
        (self.repo / ".agents" / "handoff.json").unlink()
        with self.assertRaises(board.BoardError) as ctx:
            self.make()
        text = str(ctx.exception)
        for place in (
            "HANDOFF_BOARD_PATH",
            "handoff.local.json",
            "handoff.json",
            ".agents/handoff",
        ):
            self.assertIn(place, text)

    def test_a_named_board_that_is_absent_is_an_error_and_never_a_fallback(self):
        self.in_repo(self.repo / ".agents" / "handoff")
        self.write_cfg("handoff.json", self.root / "gone")
        with self.assertRaises(board.BoardError) as ctx:
            self.make()
        self.assertIn("gone", str(ctx.exception))

    def test_a_board_without_its_command_is_an_error(self):
        empty = self.root / "empty"
        empty.mkdir()
        self.write_cfg("handoff.json", empty)
        with self.assertRaises(board.BoardError):
            self.make()

    def test_a_group_in_the_config_reaches_the_cli(self):
        # a fake CLI that writes down its environment and its arguments
        fake = self.root / "fake"
        fake.mkdir()
        calls = self.root / "calls.txt"
        script = fake / "handoff"
        script.write_text(
            "#!/bin/sh\n"
            'printf "%s|%s|%s|%s\\n" "$HANDOFF_GROUP" "$HANDOFF_SESSION_ID" '
            f'"$HANDOFF_NONINTERACTIVE" "$*" >> {calls}\n'
        )
        script.chmod(0o755)
        self.point(fake, group="grp")
        b = self.make("run-x")
        b.touch("some-id")
        group, session, quiet, args = calls.read_text().strip().split("|")
        self.assertEqual((group, quiet, args), ("grp", "1", "touch some-id"))
        self.assertEqual(session, b.session_id)
        self.assertNotIn("--force-secret", args)

    def test_the_first_eight_characters_of_the_session_id_differ_for_each_run(self):
        ids = {self.make("run-1").session_id[:8] for _ in range(5)}
        self.assertEqual(len(ids), 5)

    def test_a_failing_command_raises_with_the_last_lines_of_its_stderr(self):
        with self.assertRaises(board.BoardError) as ctx:
            self.make().touch("no-such-doc")
        self.assertIn("not claimed", str(ctx.exception))

    def test_a_command_that_hangs_raises(self):
        fake = self.root / "slow"
        fake.mkdir()
        (fake / "handoff").write_text("#!/bin/sh\nsleep 30\n")
        (fake / "handoff").chmod(0o755)
        self.point(fake)
        with mock.patch.object(board.Board, "TIMEOUT", 0.5):
            with self.assertRaises(board.BoardError) as ctx:
                self.make().touch("x")
        self.assertIn("timed out", str(ctx.exception))


# --- select --------------------------------------------------------------------------------


class Select(Case):
    def names(self, docs):
        return [d.id for d in docs]

    def test_select_reads_a_doc(self):
        self.file_doc("alpha", plan="docs/plans/alpha.md", after="beta")
        d = self.make().doc("alpha")
        self.assertEqual(d.id, "alpha-handoff")
        self.assertEqual(d.title, "Job alpha")
        self.assertEqual(d.kind, "coordination")
        self.assertEqual(d.status, "open")
        self.assertEqual(d.depends_on, ("beta-handoff",))
        self.assertEqual(d.plan, "docs/plans/alpha.md")
        self.assertFalse(d.restricted)
        self.assertEqual(d.sections["Context"], "Some context.")
        self.assertEqual(d.sections["Where"], "a.txt:1")
        self.assertEqual(d.path, self.doc_path("alpha"))

    def test_select_orders_by_depends_on(self):
        for name, after in (("a", None), ("b", "a"), ("c", "b"), ("d", None)):
            self.file_doc(name, after=after)
        work, refused = self.make().select(["c", "d", "b", "a"], 10)
        self.assertEqual(
            self.names(work), ["d-handoff", "a-handoff", "b-handoff", "c-handoff"]
        )
        self.assertEqual(refused, [])

    def test_select_refuses_a_cycle(self):
        self.file_doc("x", after="y")
        self.file_doc("y", after="x")
        self.file_doc("z")
        self.file_doc("w", after="x")
        work, refused = self.make().select(["x", "y", "z", "w"], 10)
        self.assertEqual(self.names(work), ["z-handoff", "w-handoff"])
        self.assertEqual([r[0] for r in refused], ["x-handoff", "y-handoff"])
        for _, reason in refused:
            self.assertIn("cycle", reason)

    def test_a_dependency_outside_the_selection_does_not_refuse(self):
        self.file_doc("base")
        self.file_doc("next", after="base")
        work, refused = self.make().select(["next"], 10)
        self.assertEqual(self.names(work), ["next-handoff"])
        self.assertEqual(refused, [])

    def test_select_expands_a_bundle(self):
        for name in ("one", "two", "three", "four"):
            self.file_doc(name, restricted=(name == "two"))
        self.cli("new", "pack", "--orchestrator", "--children", "one,two,three,four")
        self.put_field(self.doc_path("one"), "status", "done")
        self.put_field(self.doc_path("three"), "review", "pending")
        work, refused = self.make().select(["pack"], 10)
        self.assertEqual(self.names(work), ["four-handoff"])
        self.assertEqual([r[0] for r in refused], ["two-handoff", "three-handoff"])
        self.assertEqual(refused[0][1], "restricted")
        self.assertEqual(refused[1][1], "waits for review")

    def test_select_gives_each_refusal_a_plain_reason_in_the_order_given(self):
        self.file_doc("blocked-one")
        self.put_field(self.doc_path("blocked-one"), "status", "blocked")
        self.file_doc("leased-one")
        self.cli("claim", "leased-one", "taken", session=OTHER)
        self.cli("new", "notes", "--standalone")
        self.file_doc("fine")
        work, refused = self.make().select(
            ["blocked-one", "leased-one", "notes", "nowhere", "fine"], 10
        )
        self.assertEqual(self.names(work), ["fine-handoff"])
        self.assertEqual(
            [r[0] for r in refused],
            ["blocked-one-handoff", "leased-one-handoff", "notes-handoff", "nowhere"],
        )
        reasons = [r[1] for r in refused]
        self.assertIn("status is blocked", reasons[0])
        self.assertTrue(reasons[1].startswith("leased by"), reasons[1])
        self.assertIn("standalone", reasons[2])
        self.assertIn("no such handoff", reasons[3])

    def test_select_refuses_an_empty_section(self):
        self.file_doc("no-where", where="")
        self.file_doc("no-verify", verify="")
        self.file_doc("no-context", context="")
        work, refused = self.make().select(["no-where", "no-verify", "no-context"], 10)
        self.assertEqual(work, [])
        reasons = dict(refused)
        self.assertIn("Where", reasons["no-where-handoff"])
        self.assertIn("Verify", reasons["no-verify-handoff"])
        self.assertIn("Context", reasons["no-context-handoff"])
        self.assertNotIn("Context", reasons["no-where-handoff"])

    def test_template_comment_is_not_text(self):
        self.cli("new", "bare", "--audience", "acme-api")
        work, refused = self.make().select(["bare"], 10)
        self.assertEqual(work, [])
        self.assertIn("Context, Where, Verify", refused[0][1])
        d = self.make().doc("bare")
        self.assertEqual(d.sections["Context"], "")

    def test_a_heading_inside_a_fence_does_not_cut_a_section(self):
        self.file_doc(
            "fenced", context="Before.\n\n```\n## Not a heading\n```\n\nAfter."
        )
        d = self.make().doc("fenced")
        self.assertIn("After.", d.sections["Context"])
        self.assertNotIn("Not a heading", d.sections)

    def test_select_leaves_out_the_last_handoffs_above_the_limit(self):
        for name, after in (("a", None), ("b", "a"), ("c", "b")):
            self.file_doc(name, after=after)
        work, refused = self.make().select(["c", "b", "a"], 2)
        self.assertEqual(self.names(work), ["a-handoff", "b-handoff"])
        self.assertEqual(refused, [("c-handoff", "over the limit of 2")])

    def test_select_counts_a_name_given_twice_once(self):
        self.file_doc("solo")
        work, refused = self.make().select(["solo", "solo-handoff", "solo"], 10)
        self.assertEqual(self.names(work), ["solo-handoff"])
        self.assertEqual(refused, [])


# --- the write path ------------------------------------------------------------------------


class Writes(Case):
    def export(self, b: board.Board, name: str = "job") -> Path:
        return b.export(name, f"feature/{name}", self.root / "briefs-out")

    def test_export_import_hand_back(self):
        self.file_doc("job")
        self.publish()
        b = self.make()
        brief = self.export(b)
        self.assertEqual(brief, self.root / "briefs-out" / "job-handoff.brief.md")
        self.assertTrue(brief.is_file())
        self.assertIn("feature/job", brief.read_text())
        # the runner holds the lease now, and nobody else can take it
        self.assertIn(
            "leased by", dict(self.make("run-2").select(["job"], 5)[1])["job-handoff"]
        )
        b.touch("job")
        self.fill_brief(brief, calls=["A or B? — A — a wrong pick can be undone"])
        # the brief that the real CLI wrote reads back as the literal one does
        got = board.read_result(brief)
        self.assertEqual(
            got,
            board.BriefResult(
                "done",
                "unit: ran it, ok",
                ("A or B? — A — a wrong pick can be undone",),
            ),
        )
        b.import_result(brief)
        b.set_state(
            "job", "AFK run — PASS", ["A or B? — A — a wrong pick can be undone"]
        )
        b.hand_back("job", "PASS — unit: ran it")
        doc = self.make().doc("job")
        self.assertEqual(doc.status, "open")
        self.assertEqual(doc.review, "pending")
        text = doc.path.read_text()
        self.assertRegex(text, r"(?m)^executed_by: afk$")
        self.assertRegex(text, r"(?m)^result_claimed: done$")
        self.assertFalse((self.board_dir / ".locks" / "job-handoff").exists())
        self.assertNotIn(
            "leased by",
            dict(self.make("run-3").select(["job"], 5)[1]).get("job-handoff", ""),
        )
        # the board remote has the claim and the release
        subjects = self.remote_subjects()
        self.assertTrue(any("claim job-handoff" in s for s in subjects), subjects)
        self.assertTrue(any("release job-handoff" in s for s in subjects), subjects)
        self.assertTrue(any("checkpoint job-handoff" in s for s in subjects), subjects)

    def test_a_push_that_did_not_land_is_reported_by_the_board(self):
        self.file_doc("job")
        self.publish()
        b = self.make()
        self.export(b)
        self.assertFalse(b.take_unlanded())  # the claim reached the remote
        self.git(
            self.board_dir, "remote", "set-url", "origin", str(self.root / "gone.git")
        )
        b.set_state("job", "AFK run — PASS", [])
        self.assertTrue(b.take_unlanded())
        self.assertFalse(b.take_unlanded())  # taking it clears it
        b.hand_back("job", "PASS — unit: ran it")
        self.assertTrue(b.take_unlanded())
        self.assertFalse(
            b.holds("job-handoff")
        )  # the release is real, only its push is not

    def test_holds_tells_whose_lease_it_is(self):
        self.file_doc("job")
        self.publish()
        mine, other = self.make("run-1"), self.make("run-2")
        self.assertFalse(mine.holds("job-handoff"))
        self.export(mine)
        self.assertTrue(mine.holds("job-handoff"))
        self.assertFalse(other.holds("job-handoff"))  # a lease of another session
        mine.hand_back("job", "GAP — no result")
        self.assertFalse(mine.holds("job-handoff"))

    def test_a_release_by_another_session_is_refused_in_the_words_the_runner_knows(
        self,
    ):
        self.file_doc("job")
        self.publish()
        first = self.make("run-1")
        self.export(first)
        with self.assertRaises(board.BoardError) as caught:
            self.make("run-2").hand_back("job", "GAP — not mine")
        self.assertIn(board.NOT_HOLDER, str(caught.exception))
        self.assertTrue(first.holds("job-handoff"))  # the lease stands

    def test_import_of_an_unfilled_brief_is_a_board_error(self):
        self.file_doc("job")
        b = self.make()
        brief = self.export(b)
        with self.assertRaises(board.BoardError):
            b.import_result(brief)

    def test_state_text_stays_whole_and_a_leading_flag_is_not_a_flag(self):
        self.file_doc("job")
        b = self.make()
        self.export(b)
        b.set_state("job", "--verdict ship\nsecond: line", [])
        self.assertIn(
            "--verdict ship", self.make().doc("job").sections["Current state"]
        )
        self.assertIn("second: line", self.make().doc("job").sections["Current state"])
        b.hand_back("job", "--odd note")
        self.assertEqual(self.make().doc("job").review, "pending")

    def test_open_calls_land_in_their_section(self):
        self.file_doc("job")
        b = self.make()
        self.export(b)
        b.set_state("job", "state", ["first — A — low", "second — B — high"])
        self.assertIn("2 open calls", self.cli("list"))  # the board reader counts them
        calls = self.make().doc("job").sections["Open calls"]
        self.assertIn("- first — A — low", calls)
        self.assertIn("- second — B — high", calls)

    def test_open_calls_keep_the_text_that_was_there(self):
        self.file_doc("job")
        path = self.doc_path("job")
        self.put_section(path, "Open calls", "Owner note.\n\n- earlier — X — risk")
        b = self.make()
        self.export(b)
        b.set_state("job", "state", ["new one — A — low"])
        b.set_state("job", "state", ["new one — A — low"])  # a second run adds nothing
        calls = self.make().doc("job").sections["Open calls"]
        self.assertIn("Owner note.", calls)
        self.assertIn("- earlier — X — risk", calls)
        self.assertEqual(calls.count("- new one — A — low"), 1)
        self.assertLess(calls.index("- earlier"), calls.index("- new one"))
        self.assertIn("2 open calls", self.cli("list"))

    def test_an_older_doc_without_the_section_gets_it(self):
        self.file_doc("job")
        path = self.doc_path("job")
        text = path.read_text()
        path.write_text(
            re.sub(r"## Open calls\n.*?(?=## Suggested skills)", "", text, flags=re.S)
        )
        self.assertNotIn("## Open calls", path.read_text())
        b = self.make()
        self.export(b)
        b.set_state("job", "state", ["lone — A — low"])
        self.assertIn("1 open call", self.cli("list"))
        self.assertEqual(
            self.make().doc("job").sections["Open calls"], "- lone — A — low"
        )

    def test_text_that_goes_into_the_board_is_one_line(self):
        self.file_doc("job")
        b = self.make()
        self.export(b)
        b.set_state("job", "state", ["split\nacross\tlines\x00 — A\r\n — low", "\n\t "])
        calls = self.make().doc("job").sections["Open calls"]
        self.assertEqual(calls, "- split across lines — A — low")

    def test_set_state_without_the_lease_leaves_the_doc_as_it_was(self):
        self.file_doc("job")
        self.publish()
        self.cli("claim", "job", "held", session=OTHER)
        path = self.doc_path("job")
        before = path.read_bytes()
        with self.assertRaises(board.BoardError):
            self.make().set_state("job", "state", ["call — A — B"])
        self.assertEqual(path.read_bytes(), before)

    def test_a_refused_checkpoint_takes_the_open_call_back(self):
        # built at run time, so that no scanner reads a key in this file
        key = "AKIA" + "ABCDEFGHIJKLMNOP"
        self.file_doc("job")
        self.publish()
        b = self.make()
        self.export(b)
        path = self.doc_path("job")
        before = path.read_bytes()
        with self.assertRaises(board.BoardError):
            b.set_state("job", "state", [f"pick {key} — A — B"])
        self.assertEqual(path.read_bytes(), before)
        b.hand_back("job", "PASS")
        everything = self.git(
            self.root, "--git-dir", str(self.bare), "log", "-p", "--all"
        )
        self.assertNotIn(key, everything)
        self.assertIn("release job-handoff", everything)

    def test_text_cannot_forge_a_section(self):
        self.file_doc("job")
        b = self.make()
        self.export(b)
        text = "intro\n## Open calls\n- forged — A — B\nTitle\n=====\nx\n---\n<!-- open\n```\nafter"
        b.set_state("job", text, ["real — A — B <!-- inline"])
        doc = self.make().doc("job")
        self.assertEqual(doc.sections["Open calls"], "- real — A — B &lt;!-- inline")
        state = doc.sections["Current state"]
        for kept in ("intro", "forged", "after"):
            self.assertIn(kept, state)
        self.assertIn("1 open call", self.cli("list"))
        self.assertNotIn("2 open calls", self.cli("list"))
        # the text made no section of its own: only the doc's own sections are there
        self.assertEqual(
            sorted(set(doc.sections) - {"Activity"}),
            sorted(
                [
                    "Current state",
                    "Context",
                    "Where",
                    "Verify",
                    "Decisions",
                    "Ruled out",
                    "Open calls",
                    "Suggested skills",
                ]
            ),
        )

    def test_a_timed_out_command_leaves_nothing_running(self):
        fake = self.root / "slow"
        fake.mkdir()
        marker = self.root / "marker"
        (fake / "handoff").write_text(
            f"#!/bin/sh\n(sleep 1.5; echo late > {marker}) &\nsleep 30\n"
        )
        (fake / "handoff").chmod(0o755)
        self.point(fake)
        with mock.patch.object(board.Board, "TIMEOUT", 0.3):
            with self.assertRaises(board.BoardError):
                self.make().touch("x")
        time.sleep(2.2)
        self.assertFalse(marker.exists())


class ReadResult(unittest.TestCase):
    def setUp(self):
        self.dir = Path(os.path.realpath(tempfile.mkdtemp()))

    def write(self, text: str) -> Path:
        path = self.dir / "job-handoff.brief.md"
        path.write_text(text)
        return path

    def brief(self, **kw) -> Path:
        return self.write(fill(UNFILLED_BRIEF, **kw))

    def test_read_result(self):
        got = board.read_result(
            self.brief(calls=["A or B? — A — risk", "also — B — risk"])
        )
        self.assertEqual(
            got,
            board.BriefResult(
                "done", "unit: ran it, ok", ("A or B? — A — risk", "also — B — risk")
            ),
        )

    def test_read_result_takes_partial_and_blocked(self):
        for status in ("partial", "blocked"):
            with self.subTest(status=status):
                self.assertEqual(
                    board.read_result(self.brief(status=status)).status, status
                )

    def test_read_result_without_evidence_is_none(self):
        self.assertIsNone(board.read_result(self.brief(evidence="")))
        self.assertIsNone(board.read_result(self.brief(evidence="  \n")))

    def test_read_result_of_a_missing_file_is_none(self):
        self.assertIsNone(board.read_result(self.dir / "nowhere.brief.md"))

    def test_read_result_with_a_bad_status_is_none(self):
        for status in ("", "finished", "needs_input", "DONE"):
            with self.subTest(status=status):
                self.assertIsNone(board.read_result(self.brief(status=status)))

    def test_read_result_of_the_unfilled_brief_is_none(self):
        self.assertIsNone(board.read_result(self.write(UNFILLED_BRIEF)))

    def test_read_result_never_raises_on_malformed_output(self):
        junk = self.dir / "junk.brief.md"
        for data in (
            b"",
            b"\xff\xfe\x00garbage",
            b"---\nresult_status: done\n",
            b"# nothing\n",
        ):
            with self.subTest(data=data[:8]):
                junk.write_bytes(data)
                self.assertIsNone(board.read_result(junk))
        self.assertIsNone(board.read_result(self.dir))  # a folder, not a file

    def test_a_none_line_is_not_an_open_call(self):
        got = board.read_result(self.brief(calls=["None", "real — A — risk"]))
        self.assertEqual(got.open_calls, ("real — A — risk",))

    def test_an_inline_comment_mark_loses_nothing(self):
        got = board.read_result(
            self.brief(
                evidence="ran it <!-- not a comment\nsecond line",
                calls=["first <!-- inline — A — risk", "second — B — risk"],
            )
        )
        self.assertIn("second line", got.evidence)
        self.assertIn("<!-- not a comment", got.evidence)
        self.assertEqual(
            got.open_calls, ("first <!-- inline — A — risk", "second — B — risk")
        )

    def test_a_comment_that_never_closes_is_text(self):
        text = fill(
            UNFILLED_BRIEF,
            evidence="ran it\n<!-- unclosed start\nmore evidence",
            calls=["real — A — risk"],
        ).replace(
            '<!-- A command and its output, or a file:line you checked. Not "looks correct". -->\n',
            "",
        )
        got = board.read_result(self.write(text))
        self.assertIn("unclosed start", got.evidence)
        self.assertIn("more evidence", got.evidence)
        self.assertEqual(got.open_calls, ("real — A — risk",))

    def test_an_indented_line_continues_its_open_call(self):
        got = board.read_result(
            self.brief(
                calls=["pick A or B — A\n  — the risk is low", "next — B — risk"]
            )
        )
        self.assertEqual(
            got.open_calls, ("pick A or B — A — the risk is low", "next — B — risk")
        )

    def test_an_evidence_heading_inside_a_fence_stays_evidence(self):
        got = board.read_result(
            self.brief(evidence="```\n### Fake\nnot a heading\n```")
        )
        self.assertIn("not a heading", got.evidence)


class Report(Case):
    def test_report_is_on_the_remote(self):
        b = self.make()
        rid = b.file_report(
            "run:1", "AFK run: 2 handoffs | all PASS", "AFK run line\n\nPASS  a  b"
        )
        self.assertRegex(rid, r"^afk-\d{4}-\d{2}-\d{2}-handoff$")
        self.assertIn(f"{rid}.md", self.remote_files())
        self.assertTrue(
            any(rid in s for s in self.remote_subjects()), self.remote_subjects()
        )
        show = self.git(
            self.root, "--git-dir", str(self.bare), "show", f"HEAD:{rid}.md"
        )
        self.assertIn("PASS  a  b", show)
        self.assertRegex(show, r"(?m)^type: standalone$")
        self.assertRegex(show, r"(?m)^role: reference$")
        # the CLI folds a colon of the title and of the note, so the frontmatter stays whole
        self.assertRegex(show, r"(?m)^title: AFK run — 2 handoffs \| all PASS$")
        self.assertRegex(show, r"(?m)^note: afk run run — 1$")
        self.assertEqual(self.make().doc(rid).kind, "standalone")

    def test_second_report_of_a_day_gets_2(self):
        b = self.make()
        first = b.file_report("run-1", "one", "body one")
        second = b.file_report("run-2", "two", "body two")
        third = b.file_report("run-3", "three", "body three")
        self.assertRegex(second, r"^afk-\d{4}-\d{2}-\d{2}-2-handoff$")
        self.assertRegex(third, r"^afk-\d{4}-\d{2}-\d{2}-3-handoff$")
        self.assertEqual(first.replace("-handoff", "") + "-2-handoff", second)

    def test_the_report_commit_holds_that_one_path(self):
        self.file_doc("other")  # an unrelated change sits in the board
        rid = self.make().file_report("run-1", "t", "body")
        files = self.git(
            self.board_dir, "show", "--name-only", "--format=", "HEAD"
        ).split()
        self.assertEqual(files, [f"{rid}.md"])
        self.assertIn("other-handoff.md", self.git(self.board_dir, "status", "--short"))

    def test_a_refused_push_is_a_warning_and_the_id_still_comes_back(self):
        self.git(
            self.board_dir, "remote", "set-url", "origin", str(self.root / "gone.git")
        )
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rid = self.make().file_report("run-1", "t", "body")
        self.assertRegex(rid, r"^afk-")
        self.assertIn("push", err.getvalue())
        self.assertIn(rid, self.git(self.board_dir, "log", "-1", "--format=%s"))

    def test_a_board_without_a_remote_commits_and_pushes_nothing(self):
        solo = self.make_board("solo")
        self.git(solo, "remote", "remove", "origin")
        self.point(solo)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rid = self.make().file_report("run-1", "t", "body")
        self.assertEqual(err.getvalue(), "")
        self.assertIn(rid, self.git(solo, "log", "-1", "--format=%s"))

    def test_an_in_repo_board_leaves_the_repository_alone(self):
        # a board inside the target repository: the report is a file, and nothing is pushed
        inside = self.repo / ".agents" / "handoff"
        for sub in ("scripts", "templates"):
            (inside / sub).mkdir(parents=True)
        shutil.copy(PAYLOAD / "config.sh", inside / "scripts" / "config.sh")
        shutil.copy(PAYLOAD / "handoff", inside / "scripts" / "handoff-cli")
        shutil.copy(PAYLOAD / "dispatcher", inside / "handoff")
        (inside / "handoff").chmod(0o755)
        for tmpl in TEMPLATES.glob("handoff-*-template.md"):
            shutil.copy(tmpl, inside / "templates" / tmpl.name)
        (self.repo / ".agents" / "handoff.json").unlink()
        head = self.git(self.repo, "rev-parse", "HEAD")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rid = self.make().file_report("run-1", "t", "body")
        self.assertTrue((inside / f"{rid}.md").is_file())
        self.assertEqual(self.git(self.repo, "rev-parse", "HEAD"), head)
        self.assertEqual(len(err.getvalue().strip().splitlines()), 1)
        self.assertIn("not committed", err.getvalue())

    def test_a_board_without_git_is_not_said_to_be_inside_the_repository(self):
        loose = self.make_board("loose")
        (loose / ".git").rename(self.root / "loose-git")
        self.point(loose)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rid = self.make().file_report("run-1", "t", "body")
        self.assertTrue((loose / f"{rid}.md").is_file())
        self.assertIn("not committed", err.getvalue())
        self.assertIn("not a git repository of its own", err.getvalue())
        self.assertNotIn("inside", err.getvalue())

    def test_a_report_body_cannot_forge_a_section_but_keeps_its_own_headings(self):
        rid = self.make().file_report(
            "run-1",
            "--odd title",
            "### Own heading\n```\ncode\n```\n## Open calls\n- forged\n# Top\nx\n---\n<!-- c",
        )
        doc = self.make().doc(rid)
        self.assertEqual(list(doc.sections), ["Summary"])
        self.assertIn("### Own heading", doc.sections["Summary"])
        self.assertIn("forged", doc.sections["Summary"])
        self.assertEqual(self.cli("show", rid, "--section", "Open calls").strip(), "")
        self.assertEqual(doc.title, "--odd title")

    def test_a_commit_that_fails_is_a_board_error(self):
        hook = self.board_dir / ".git" / "hooks" / "pre-commit"
        hook.write_text("#!/bin/sh\necho refused >&2\nexit 1\n")
        hook.chmod(0o755)
        with self.assertRaises(board.Uncommitted) as got:
            self.make().file_report("run-1", "t", "body")
        # the doc is on the board, so the error names it
        self.assertTrue(self.make().doc(got.exception.id))
        self.assertIn("refused", str(got.exception))

    def test_a_credential_in_the_title_is_refused_and_never_forced(self):
        key = "AKIA" + "ABCDEFGHIJKLMNOP"
        with self.assertRaises(board.BoardError):
            self.make().file_report("run-1", f"key {key}", "body")


class Retro(Case):
    """The record of a retro and its picks, and the secret scan that comes before them."""

    KEY = "reopened:old-job:1"

    def pick(self, id="fix-the-gap", **kw) -> board.Pick:
        have = dict(
            id=id,
            title="Close the gap",
            context="The same gap came back twice.",
            where=(("scripts/a.sh", "the check"), ("docs/b.md", "the text")),
            verify=(("unit", "run the tests"), ("suite", "run CI")),
            keys=(self.KEY, "commit:acme-api:1234567"),
            cls="gap",
            build=True,
        )
        return board.Pick(**{**have, **kw})

    def fake_cli(self, body: str) -> None:
        """Replace the CLI of the board with a stub, as an older install could answer."""
        cli = self.board_dir / "handoff"
        cli.write_text("#!/bin/sh\n" + body + "\n")
        cli.chmod(0o755)

    def test_a_record_is_a_marker(self):
        b = self.make()
        body = f"## Window\n\nStart.\n\n## Classes\n\n- gap — level test — keys {self.KEY} — x\n"
        rid = b.file_record("retro-2026-12-28", "run-1", body)
        self.assertEqual(rid, "retro-2026-12-28-handoff")
        shown = self.cli("show", rid)
        self.assertIn(body.strip(), shown)
        self.assertNotIn("## Summary", shown)
        doc = b.doc(rid)
        self.assertEqual((doc.kind, doc.title), ("standalone", "Retro — 2026-12-28"))
        self.assertIn(f"{rid}.md", self.remote_files())
        self.assertIn("retro record", self.remote_subjects()[0])
        script = SKILLS / "sdlc" / "retro" / "scripts" / "retro-evidence.py"
        out = run(
            self.repo,
            self.env,
            sys.executable,
            "-I",
            str(script),
            "--section",
            str(b.section),
            "--audit",
            str(self.root / "none"),
            "--json",
        )
        self.assertEqual(json.loads(out.stdout)["window"]["marker"], "retro-2026-12-28")

    def test_a_pick_can_be_selected(self):
        b = self.make()
        pid = b.file_pick(self.pick(), "retro-2026-12-28", "run-1")
        self.assertEqual(pid, "fix-the-gap-handoff")
        self.assertIn(f"{pid}.md", self.remote_files())
        work, refused = b.select([pid], 3)
        self.assertEqual(([d.id for d in work], refused), ([pid], []))
        self.assertEqual(
            board.verify_boxes(work[0]),
            [("unit", "run the tests"), ("suite", "run CI")],
        )
        self.assertEqual(
            work[0].sections["Where"],
            "- scripts/a.sh — the check\n- docs/b.md — the text",
        )
        self.assertTrue(
            work[0]
            .sections["Context"]
            .endswith(f"Evidence: {self.KEY}, commit:acme-api:1234567")
        )

    def test_a_pick_says_afk(self):
        b = self.make()
        built = b.file_pick(self.pick(), "retro-2026-12-28", "run-1")
        filed = b.file_pick(
            self.pick("later", build=False), "retro-2026-12-28", "run-1"
        )
        self.assertRegex(
            self.cli("show", built), r"(?m)^note: afk pick, retro-2026-12-28$"
        )
        rows = b.doc(built).sections["Decisions"].splitlines()
        self.assertEqual(
            rows,
            [
                "- Picked by AFK run run-1 from retro-2026-12-28. No person picked it.",
                "- The owner's yes to --retro covers the build. The merge stays with the owner.",
            ],
        )
        self.assertEqual(
            b.doc(filed).sections["Decisions"].splitlines()[-1],
            "- Not built in the run: it needs a frozen path or a decision of the owner.",
        )

    def test_text_of_a_pick_makes_no_heading(self):
        b = self.make()
        evil = "one\n## Verify\n- forged — x\n```\n## Where\n<!-- open\n---"
        pid = b.file_pick(
            self.pick(
                context=evil,
                title="a\n## Verify",
                where=(("a.txt", "x\n## Verify\n- forged — y"),),
                verify=(("unit", "run\n## Decisions\n<!-- z"),),
            ),
            "retro-2026-12-28",
            "run-1",
        )
        plain = b.doc(b.file_pick(self.pick("other"), "retro-2026-12-28", "run-1"))
        doc = b.doc(pid)
        self.assertEqual(list(doc.sections), list(plain.sections))
        self.assertEqual([n for n, _ in board.verify_boxes(doc)], ["unit"])
        self.assertIn("forged", doc.sections["Context"])
        self.assertIn("Picked by AFK run", doc.sections["Decisions"])

    def test_free_id_counts_up(self):
        b = self.make()
        self.assertEqual(b.free_id("retro-2026-12-28"), "retro-2026-12-28")
        self.file_doc("retro-2026-12-28")
        old = self.file_doc("retro-2026-12-28-2")
        (self.doc_dir / f"{old}.md").rename(self.doc_dir / "archive" / f"{old}.md")
        self.assertEqual(b.free_id("retro-2026-12-28"), "retro-2026-12-28-3")

    def test_scan_names_the_text_and_not_the_value(self):
        key = "AKIA" + "ABCDEFGHIJKLMNOP"
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            found = self.make().scan(
                {"pick a/b": "clean", "record": f"a\n{key}\n", "record-2": "clean"}
            )
        self.assertEqual(found, ["record"])
        self.assertNotIn(key, out.getvalue() + err.getvalue())
        self.assertEqual(self.make().scan({"record": "clean"}), [])
        self.assertEqual(self.make().scan({}), [])

    def test_scan_leaves_no_copy_of_the_text(self):
        made = self.root / "tmp"
        made.mkdir()
        with mock.patch.object(tempfile, "tempdir", str(made)):
            self.make().scan({"record": "clean"})
        self.assertEqual(list(made.iterdir()), [])

    def test_scan_needs_a_cli_that_has_it(self):
        for body in (
            "exit 3",
            "exit 2",
            "echo usage >&2; exit 1",
            "echo record; exit 1",
        ):
            with self.subTest(body):
                self.fake_cli(body)
                with self.assertRaises(board.BoardError):
                    self.make().scan({"record": "clean"})

    def test_restricted_lists_live_and_archived_docs(self):
        self.file_doc("open-one")
        self.file_doc("live", restricted=True)
        old = self.file_doc("old", restricted=True)
        (self.doc_dir / f"{old}.md").rename(self.doc_dir / "archive" / f"{old}.md")
        self.assertEqual(self.make().restricted(), ["live-handoff", "old-handoff"])


class Grouped(Case):
    """The real board is sectioned: every call must carry the group."""

    def setUp(self):
        super().setUp()
        self.board_dir = self.make_board(
            "sectioned", groups=["grp", "other"], groupLayout="subfolder"
        )
        self.point(self.board_dir, group="grp")

    @property
    def doc_dir(self) -> Path:
        return self.board_dir / "grp"

    def cli(self, *args, session=OTHER, group="grp"):
        return super().cli(*args, session=session, group=group)

    def test_a_dependency_that_names_the_group_orders_the_work(self):
        self.file_doc("first")
        self.file_doc("second", after="grp/first")
        work, refused = self.make().select(["second", "first"], 5)
        self.assertEqual([d.id for d in work], ["first-handoff", "second-handoff"])
        self.assertEqual(refused, [])

    def test_a_grouped_board_works_end_to_end(self):
        self.file_doc("job")
        self.publish()
        b = self.make()
        self.assertEqual(b.select(["job"], 5)[0][0].id, "job-handoff")
        brief = b.export("job", "feature/job", self.root / "briefs-out")
        self.fill_brief(brief)
        b.import_result(brief)
        b.set_state("job", "state", ["a — b — c"])
        b.hand_back("job", "PASS")
        rid = b.file_report("run-1", "title", "body")
        self.assertIn(f"grp/{rid}.md", self.remote_files())
        self.assertEqual(self.make().doc("job").review, "pending")

    def test_the_section_of_a_group_is_its_folder(self):
        self.assertEqual(self.make().section, self.board_dir / "grp")
        pid = self.make().file_record("retro-2026-12-28", "run-1", "## Window\n\nx\n")
        self.assertIn(f"grp/{pid}.md", self.remote_files())


if __name__ == "__main__":
    unittest.main()
