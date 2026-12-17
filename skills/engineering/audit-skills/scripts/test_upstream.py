#!/usr/bin/env python3
"""Tests for upstream.py — the upstream watch. GitHub is never called: check() gets a fake gh.

Run: python3 -I test_upstream.py
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import upstream  # noqa: E402


class FakeGh:
    """Answers API paths from a dict; a missing path is a 404. Records every call."""

    def __init__(self, answers: dict):
        self.answers = answers
        self.calls: list[str] = []

    def __call__(self, args: list[str]) -> tuple[int, str, str]:
        path = args[0]
        self.calls.append(path)
        a = self.answers.get(path)
        if a is None:
            return 1, "", "gh: Not Found (HTTP 404)"
        if isinstance(a, tuple):
            return a
        return 0, json.dumps(a), ""


def tree(sha: str) -> dict:
    return {"sha": sha}


def commit(sha: str, date: str, subject: str = "change") -> dict:
    return {
        "sha": sha,
        "commit": {"message": subject + "\n\nbody", "committer": {"date": date}},
    }


def installed(**over) -> dict:
    e = {
        "id": "acme-a",
        "kind": "installed",
        "repo": "acme/x",
        "path": "skills/acme-a",
        "commit": None,
        "tree": "t1",
        "since": "2026-10-01T00:00:00.000Z",
        "type": "github",
    }
    e.update(over)
    return e


def adapted(**over) -> dict:
    e = {
        "id": "acme-guide",
        "kind": "adapted",
        "repo": "acme/y",
        "path": "skills/guide",
        "commit": "c0",
        "licence": "MIT",
        "checked": "2026-12-03",
        "files": ["docs/guide.md"],
    }
    e.update(over)
    return e


class Ledger(unittest.TestCase):
    def write(self, data) -> Path:
        p = Path(tempfile.mkdtemp()) / "upstream.json"
        p.write_text(json.dumps(data))
        return p

    def test_ledger_rejects_duplicate_id(self):
        e = {k: v for k, v in adapted().items() if k != "kind"}
        with self.assertRaises(ValueError):
            upstream.load_ledger(self.write({"schema": 1, "entries": [e, e]}))

    def test_ledger_rejects_missing_key(self):
        e = {k: v for k, v in adapted().items() if k not in ("kind", "licence")}
        with self.assertRaises(ValueError):
            upstream.load_ledger(self.write({"schema": 1, "entries": [e]}))

    def test_ledger_entries_are_adapted(self):
        e = {k: v for k, v in adapted().items() if k != "kind"}
        got = upstream.load_ledger(self.write({"schema": 1, "entries": [e]}))
        self.assertEqual(got[0]["kind"], "adapted")


class Lock(unittest.TestCase):
    def test_lock_entry_shape(self):
        p = Path(tempfile.mkdtemp()) / "lock.json"
        p.write_text(
            json.dumps(
                {
                    "version": 3,
                    "skills": {
                        "acme-a": {
                            "source": "acme/x",
                            "sourceType": "github",
                            "skillPath": "skills/acme-a/SKILL.md",
                            "skillFolderHash": "t1",
                            "commit": "c1",
                            "updatedAt": "2026-10-01T00:00:00.000Z",
                        },
                        "acme-root": {
                            "source": "acme/r",
                            "sourceType": "github",
                            "skillPath": "SKILL.md",
                            "skillFolderHash": "t9",
                            "installedAt": "2026-09-01T00:00:00.000Z",
                        },
                    },
                }
            )
        )
        got = {e["id"]: e for e in upstream.load_lock(p)}
        self.assertEqual(got["acme-a"]["path"], "skills/acme-a")
        self.assertEqual(got["acme-a"]["commit"], "c1")
        self.assertEqual(got["acme-a"]["kind"], "installed")
        self.assertEqual(got["acme-root"]["path"], "")
        self.assertIsNone(got["acme-root"]["commit"])
        self.assertEqual(got["acme-root"]["since"], "2026-09-01T00:00:00.000Z")


class Check(unittest.TestCase):
    def run_check(self, entries, answers, accepted=None):
        gh = FakeGh(answers)
        return upstream.check(entries, accepted or {}, gh=gh, jobs=4), gh

    def test_equal_trees_are_current(self):
        (r,), gh = self.run_check(
            [installed()], {"repos/acme/x/git/trees/HEAD:skills/acme-a": tree("t1")}
        )
        self.assertEqual(r["state"], "current")
        self.assertFalse([c for c in gh.calls if "/commits" in c])

    def test_different_trees_list_commits(self):
        e = installed(commit="c0")
        (r,), _ = self.run_check(
            [e],
            {
                "repos/acme/x/git/trees/HEAD:skills/acme-a": tree("t2"),
                "repos/acme/x/commits/c0": commit("c0", "2026-10-01T00:00:00Z"),
                "repos/acme/x/commits?path=skills/acme-a"
                "&since=2026-10-01T00:00:00Z&per_page=100": [
                    commit("c2", "2026-11-02T00:00:00Z", "second"),
                    commit("c1", "2026-11-01T00:00:00Z", "first"),
                    commit("c0", "2026-10-01T00:00:00Z", "recorded"),
                ],
            },
        )
        self.assertEqual(r["state"], "changed")
        self.assertEqual(r["head_tree"], "t2")
        self.assertEqual([c["sha"] for c in r["commits"]], ["c2", "c1"])
        self.assertEqual(r["commits"][0]["subject"], "second")
        self.assertEqual(r["url"], "https://github.com/acme/x/compare/c0...HEAD")
        self.assertFalse(r["more"])

    def test_root_skill_uses_head_alone(self):
        e = installed(path="")
        (r,), gh = self.run_check(
            [e],
            {
                "repos/acme/x/git/trees/HEAD": tree("t2"),
                "repos/acme/x/commits?since=2026-10-01T00:00:00.000Z&per_page=100": [],
            },
        )
        self.assertEqual(r["state"], "changed")
        self.assertIn("repos/acme/x/git/trees/HEAD", gh.calls)

    def test_no_commit_uses_since_and_commits_url(self):
        (r,), gh = self.run_check(
            [installed()],
            {
                "repos/acme/x/git/trees/HEAD:skills/acme-a": tree("t2"),
                "repos/acme/x/commits?path=skills/acme-a"
                "&since=2026-10-01T00:00:00.000Z&per_page=100": [
                    commit("c5", "2026-11-01T00:00:00Z")
                ],
            },
        )
        self.assertEqual(r["state"], "changed")
        self.assertEqual(
            r["url"], "https://github.com/acme/x/commits/HEAD/skills/acme-a"
        )

    def test_gh_failure_is_unreachable(self):
        other = installed(id="acme-b", path="skills/acme-b")
        res, _ = self.run_check(
            [installed(), other],
            {
                "repos/acme/x/git/trees/HEAD:skills/acme-a": (
                    1,
                    "",
                    "HTTP 403 rate limit\nmore",
                ),
                "repos/acme/x/git/trees/HEAD:skills/acme-b": tree("t1"),
            },
        )
        got = {r["id"]: r for r in res}
        self.assertEqual(got["acme-a"]["state"], "unreachable")
        self.assertEqual(got["acme-a"]["reason"], "HTTP 403 rate limit")
        self.assertEqual(got["acme-b"]["state"], "current")

    def test_gh_missing_is_unreachable(self):
        old = os.environ.get("PATH", "")
        os.environ["PATH"] = tempfile.mkdtemp()
        try:
            code, _, err = upstream.run_gh(["repos/acme/x"])
        finally:
            os.environ["PATH"] = old
        self.assertEqual((code, err), (127, "gh not found"))

    def test_no_folder_hash_and_non_github(self):
        res, gh = self.run_check(
            [installed(tree=None), installed(id="acme-b", type="local")], {}
        )
        got = {r["id"]: r for r in res}
        self.assertEqual(got["acme-a"]["reason"], "lock records no folder hash")
        self.assertEqual(got["acme-b"]["reason"], "not a github source")
        self.assertEqual({r["state"] for r in res}, {"unreachable"})
        self.assertEqual(gh.calls, [])

    def test_hundred_commits_sets_more(self):
        many = [commit("c%d" % i, "2026-11-01T00:00:00Z") for i in range(100)]
        (r,), _ = self.run_check(
            [installed()],
            {
                "repos/acme/x/git/trees/HEAD:skills/acme-a": tree("t2"),
                "repos/acme/x/commits?path=skills/acme-a"
                "&since=2026-10-01T00:00:00.000Z&per_page=100": many,
            },
        )
        self.assertTrue(r["more"])
        self.assertEqual(len(r["commits"]), 100)

    def test_m1_failed_commit_list_keeps_the_entry_changed(self):
        res, _ = self.run_check(
            [installed(), installed(id="acme-b", path="skills/acme-b", since=None)],
            {
                "repos/acme/x/git/trees/HEAD:skills/acme-a": tree("t2"),
                "repos/acme/x/commits?path=skills/acme-a"
                "&since=2026-10-01T00:00:00.000Z&per_page=100": (
                    1,
                    "",
                    "HTTP 403 rate limit",
                ),
                "repos/acme/x/git/trees/HEAD:skills/acme-b": tree("t2"),
            },
        )
        for r in res:
            self.assertEqual(r["state"], "changed", r["id"])
            self.assertEqual(r["head_tree"], "t2", r["id"])
            self.assertEqual(r["commits"], [], r["id"])
            self.assertIn("commit list not available", r["reason"], r["id"])
        self.assertIn("HTTP 403 rate limit", res[0]["reason"])

    def test_m2_since_is_url_quoted(self):
        (r,), _ = self.run_check(
            [installed(since="2026-10-01T00:00:00+02:00")],
            {
                "repos/acme/x/git/trees/HEAD:skills/acme-a": tree("t2"),
                "repos/acme/x/commits?path=skills/acme-a"
                "&since=2026-10-01T00:00:00%2B02:00&per_page=100": [
                    commit("c5", "2026-11-01T00:00:00Z")
                ],
            },
        )
        self.assertEqual(r["reason"], None)
        self.assertEqual([c["sha"] for c in r["commits"]], ["c5"])

    def test_m2_accepted_entry_lists_only_commits_after_the_accept(self):
        (r,), _ = self.run_check(
            [installed()],
            {
                "repos/acme/x/git/trees/HEAD:skills/acme-a": tree("t3"),
                "repos/acme/x/commits?path=skills/acme-a"
                "&since=2026-12-16T10:00:00Z&per_page=100": [
                    commit("c9", "2026-12-17T00:00:00Z", "new")
                ],
            },
            {
                "acme-a": {
                    "lock_tree": "t1",
                    "tree": "t2",
                    "date": "2026-12-16",
                    "since": "2026-12-16T10:00:00Z",
                }
            },
        )
        self.assertEqual(r["reason"], None)
        self.assertEqual([c["sha"] for c in r["commits"]], ["c9"])

    def test_m7_404_names_what_is_missing(self):
        head = "repos/acme/x/git/trees/HEAD:skills/acme-a"
        (gone,), _ = self.run_check([installed()], {})
        self.assertIn("repo acme/x not found", gone["reason"])
        (moved,), _ = self.run_check([installed()], {"repos/acme/x": {"id": 1}})
        self.assertIn("acme/x exists", moved["reason"])
        self.assertIn("skills/acme-a", moved["reason"])
        (denied,), _ = self.run_check(
            [installed()], {head: (1, "", "HTTP 403 rate limit")}
        )
        self.assertEqual(denied["reason"], "HTTP 403 rate limit")

    def test_m9_more_counts_shown_commits_not_the_raw_page(self):
        page = [commit("c%d" % i, "2026-11-01T00:00:00Z") for i in range(99)]
        page.append(commit("c0r", "2026-10-01T00:00:00Z", "recorded"))
        (r,), _ = self.run_check(
            [installed(commit="c0r")],
            {
                "repos/acme/x/git/trees/HEAD:skills/acme-a": tree("t2"),
                "repos/acme/x/commits/c0r": commit("c0r", "2026-10-01T00:00:00Z"),
                "repos/acme/x/commits?path=skills/acme-a"
                "&since=2026-10-01T00:00:00Z&per_page=100": page,
            },
        )
        self.assertEqual(len(r["commits"]), 99)
        self.assertFalse(r["more"])

    def test_accepted_tree_counts_as_recorded(self):
        (r,), _ = self.run_check(
            [installed()],
            {"repos/acme/x/git/trees/HEAD:skills/acme-a": tree("t2")},
            {"acme-a": {"lock_tree": "t1", "tree": "t2", "date": "2026-12-16"}},
        )
        self.assertEqual(r["state"], "current")

    def test_accepted_dropped_when_lock_moves(self):
        (r,), _ = self.run_check(
            [installed(tree="t3")],
            {
                "repos/acme/x/git/trees/HEAD:skills/acme-a": tree("t2"),
                "repos/acme/x/commits?path=skills/acme-a"
                "&since=2026-10-01T00:00:00.000Z&per_page=100": [],
            },
            {"acme-a": {"lock_tree": "t1", "tree": "t2", "date": "2026-12-16"}},
        )
        self.assertEqual(r["state"], "changed")

    def test_adapted_entry_reads_tree_at_commit(self):
        (r,), gh = self.run_check(
            [adapted()],
            {
                "repos/acme/y/git/trees/c0:skills/guide": tree("g1"),
                "repos/acme/y/git/trees/HEAD:skills/guide": tree("g1"),
            },
        )
        self.assertEqual(r["state"], "current")
        self.assertIn("repos/acme/y/git/trees/c0:skills/guide", gh.calls)

    def test_one_call_per_api_path(self):
        a = installed(commit="c0")
        b = installed(id="acme-b", path="skills/acme-b", commit="c0")
        _, gh = self.run_check(
            [a, b],
            {
                "repos/acme/x/git/trees/HEAD:skills/acme-a": tree("t2"),
                "repos/acme/x/git/trees/HEAD:skills/acme-b": tree("t2"),
                "repos/acme/x/commits/c0": commit("c0", "2026-10-01T00:00:00Z"),
                "repos/acme/x/commits?path=skills/acme-a"
                "&since=2026-10-01T00:00:00Z&per_page=100": [],
                "repos/acme/x/commits?path=skills/acme-b"
                "&since=2026-10-01T00:00:00Z&per_page=100": [],
            },
        )
        self.assertEqual(gh.calls.count("repos/acme/x/commits/c0"), 1)


SHA_A = "a" * 40
SHA_B = "b" * 40


class SourceLines(unittest.TestCase):
    def repo(self, files: dict) -> Path:
        root = Path(tempfile.mkdtemp())
        for rel, text in files.items():
            f = root / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(text)
        env = dict(os.environ, GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1")
        for cmd in (["init", "-q"], ["add", "-A"]):
            subprocess.run(["git", "-C", str(root)] + cmd, check=True, env=env)
        return root

    def ledger(self, commit=SHA_A):
        return [adapted(commit=commit, files=["docs/guide.md"])]

    def test_listed_matching_line_is_clean(self):
        root = self.repo(
            {"docs/guide.md": "# G\n\nSource: acme at commit `%s`.\n" % SHA_A}
        )
        self.assertEqual(
            upstream.source_lines(root, self.ledger()), {"unlisted": [], "stale": []}
        )

    def test_unlisted_source_line(self):
        root = self.repo({"docs/x.md": "a\nb\nSource: acme, commit %s, MIT\n" % SHA_A})
        self.assertEqual(
            upstream.source_lines(root, self.ledger())["unlisted"], ["docs/x.md:3"]
        )

    def test_stale_source_line(self):
        root = self.repo({"docs/guide.md": "a\nb\nSource: acme at `%s`.\n" % SHA_B})
        got = upstream.source_lines(root, self.ledger())
        self.assertEqual(got["stale"], ["docs/guide.md:3"])
        self.assertEqual(got["unlisted"], [])

    def test_line_without_sha_is_ignored(self):
        root = self.repo({"docs/x.md": "Source: written for this repo.\n"})
        self.assertEqual(
            upstream.source_lines(root, self.ledger()), {"unlisted": [], "stale": []}
        )

    def test_harness_files_are_skipped(self):
        root = self.repo({"harness/w/f/docs/x.md": "Source: acme %s\n" % SHA_B})
        self.assertEqual(
            upstream.source_lines(root, self.ledger()), {"unlisted": [], "stale": []}
        )

    def two(self):
        return [
            adapted(id="a", commit=SHA_A, files=["docs/guide.md"]),
            adapted(id="b", commit=SHA_B, files=["docs/guide.md"]),
        ]

    def test_two_entries_accept_either_commit(self):
        root = self.repo(
            {"docs/guide.md": "Source: a `%s`.\nSource: b `%s`.\n" % (SHA_A, SHA_B)}
        )
        self.assertEqual(
            upstream.source_lines(root, self.two()), {"unlisted": [], "stale": []}
        )

    def test_two_entries_flag_a_third_commit(self):
        root = self.repo(
            {"docs/guide.md": "Source: a `%s`.\nSource: c `%s`.\n" % (SHA_A, "c" * 40)}
        )
        self.assertEqual(
            upstream.source_lines(root, self.two())["stale"], ["docs/guide.md:2"]
        )

    def test_same_commit_siblings_flag_the_bumped_entry(self):
        # Two entries from one repo share a commit until one of them is accepted forward. The
        # line naming the bumped entry's folder is stale, though its sibling still owns the SHA.
        ledger = [
            adapted(id="a", path="p/alpha", commit=SHA_B, files=["docs/guide.md"]),
            adapted(id="b", path="p/beta", commit=SHA_A, files=["docs/guide.md"]),
        ]
        root = self.repo(
            {
                "docs/guide.md": "Source: `%s`, the `alpha` skill.\nSource: `%s`, the `beta` skill.\n"
                % (SHA_A, SHA_A)
            }
        )
        self.assertEqual(
            upstream.source_lines(root, ledger),
            {"unlisted": [], "stale": ["docs/guide.md:1"]},
        )


def result(e: dict, state: str, **over) -> dict:
    r = dict(
        e, state=state, head_tree="t2", commits=[], more=False, url=None, reason=None
    )
    r.update(over)
    return r


class Report(unittest.TestCase):
    def report(self, entries) -> dict:
        return {
            "schema": 1,
            "created": "2026-12-16T00:00:00+00:00",
            "ledger": None,
            "lock": "/lock.json",
            "entries": entries,
            "sources": None,
        }

    def test_render_groups_installed_by_repo(self):
        md = upstream.render_md(
            self.report(
                [
                    result(installed(id="acme-b", repo="acme/z"), "current"),
                    result(
                        installed(),
                        "changed",
                        commits=[
                            {
                                "sha": "c" * 40,
                                "date": "2026-11-01T00:00:00Z",
                                "subject": "fix it",
                            }
                        ],
                        url="https://github.com/acme/x/commits/HEAD/skills/acme-a",
                    ),
                ]
            )
        )
        self.assertLess(md.index("### acme/x"), md.index("### acme/z"))
        self.assertIn("fix it", md)
        self.assertIn("https://github.com/acme/x/commits/HEAD/skills/acme-a", md)

    def test_render_prints_more(self):
        md = upstream.render_md(
            self.report([result(installed(), "changed", more=True)])
        )
        self.assertIn("100+ commits", md)

    def test_accept_adapted_changes_only_that_entry(self):
        p = Path(tempfile.mkdtemp()) / "upstream.json"
        one = {k: v for k, v in adapted().items() if k != "kind"}
        two = dict(one, id="acme-other")
        p.write_text(json.dumps({"schema": 1, "entries": [one, two]}, indent=2) + "\n")
        upstream.accept_adapted(p, "acme-guide", "d" * 40, date(2026, 12, 16))
        got = json.loads(p.read_text())["entries"]
        self.assertEqual(
            (got[0]["commit"], got[0]["checked"]), ("d" * 40, "2026-12-16")
        )
        self.assertEqual(got[1], two)
        self.assertEqual(list(got[0]), list(one))

    def test_accept_installed_writes_accepted(self):
        root = Path(tempfile.mkdtemp())
        upstream.accept_installed(root, "acme-a", "t1", "t2", date(2026, 12, 16))
        self.assertEqual(
            upstream.load_accepted(root),
            {"acme-a": {"lock_tree": "t1", "tree": "t2", "date": "2026-12-16"}},
        )
        self.assertEqual(upstream.load_accepted(Path(tempfile.mkdtemp())), {})


class Raising(unittest.TestCase):
    def test_gh_raising_does_not_hang(self):
        # Run in a child process: on a hang the pool threads would also block this one at exit.
        code = (
            "import sys; sys.path.insert(0, %r); import upstream\n"
            "def gh(args):\n"
            "    raise OSError('gh is not executable')\n"
            "e = dict(kind='installed', repo='acme/x', commit='c0', tree='t1',\n"
            "         since='2026-10-01T00:00:00Z', type='github')\n"
            "es = [dict(e, id='a', path='skills/a'), dict(e, id='b', path='skills/b')]\n"
            "r = upstream.check(es, {}, gh=gh, jobs=2)\n"
            "print(sorted((x['state'], x['reason']) for x in r))\n"
        ) % str(HERE)
        try:
            p = subprocess.run(
                [sys.executable, "-I", "-c", code],
                capture_output=True,
                text=True,
                timeout=10,
            )
        except subprocess.TimeoutExpired:
            self.fail("check() hung when the gh callable raised")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("('unreachable', 'gh is not executable')", p.stdout)

    def test_run_gh_survives_an_os_error(self):
        d = Path(tempfile.mkdtemp())
        (d / "gh").write_text("#!/bin/sh\n")  # not executable
        old = os.environ.get("PATH", "")
        os.environ["PATH"] = str(d)
        try:
            code, _, err = upstream.run_gh(["repos/acme/x"])
        finally:
            os.environ["PATH"] = old
        self.assertNotEqual(code, 0)
        self.assertTrue(err)

    def test_accept_adapted_refuses_a_short_commit(self):
        p = Path(tempfile.mkdtemp()) / "upstream.json"
        one = {k: v for k, v in adapted().items() if k != "kind"}
        p.write_text(json.dumps({"schema": 1, "entries": [one]}, indent=2) + "\n")
        before = p.read_text()
        with self.assertRaises(ValueError):
            upstream.accept_adapted(p, "acme-guide", "abc", date(2026, 12, 16))
        self.assertEqual(p.read_text(), before)


class Skip(unittest.TestCase):
    def test_skip_missing_is_empty(self):
        self.assertEqual(upstream.load_skip(Path(tempfile.mkdtemp())), set())

    def test_skip_owners_fold_case(self):
        root = Path(tempfile.mkdtemp())
        (root / "upstream").mkdir()
        (root / "upstream" / "skip.json").write_text('{"owners": ["Acme-Team"]}')
        self.assertEqual(upstream.load_skip(root), {"acme-team"})

    def test_m8_skip_of_the_wrong_shape_is_a_named_error(self):
        for body in ("[]", '{"owners": "acme"}', '{"owners": [1, {}]}'):
            root = Path(tempfile.mkdtemp())
            (root / "upstream").mkdir()
            (root / "upstream" / "skip.json").write_text(body)
            with self.assertRaises(ValueError) as ctx:
                upstream.load_skip(root)
            self.assertIn("skip.json", str(ctx.exception))


class Due(unittest.TestCase):
    def root_with(self, *names: str) -> Path:
        root = Path(tempfile.mkdtemp())
        (root / "upstream").mkdir()
        for n in names:
            (root / "upstream" / n).write_text("{}")
        return root

    def test_due_without_report(self):
        self.assertEqual(
            upstream.due(self.root_with("accepted.json"), date(2026, 12, 16)),
            "upstream check due — no upstream report yet. Run audit-skills.py upstream",
        )

    def test_due_at_30_days_is_quiet(self):
        root = self.root_with("2026-11-01.json", "2026-11-16.json")
        self.assertIsNone(upstream.due(root, date(2026, 12, 16)))

    def test_due_at_31_days(self):
        root = self.root_with("2026-11-15.json")
        self.assertEqual(
            upstream.due(root, date(2026, 12, 16)),
            "upstream check due — last report 2026-11-15 (31 days ago). "
            "Run audit-skills.py upstream",
        )

    def test_due_script_never_fails(self):
        home = Path(tempfile.mkdtemp())
        (home / ".agents" / "audit").mkdir(parents=True)
        (home / ".agents" / "audit" / "upstream").write_text("not a folder")
        p = subprocess.run(
            [sys.executable, "-I", str(HERE / "upstream-due.py")],
            capture_output=True,
            text=True,
            env=dict(os.environ, HOME=str(home)),
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stderr, "")


MINE = 'python3 -I "/x/upstream-due.py" || true'


class Reminder(unittest.TestCase):
    def settings(self, data) -> Path:
        p = Path(tempfile.mkdtemp()) / "settings.json"
        p.write_text(
            data if isinstance(data, str) else json.dumps(data, indent=2) + "\n"
        )
        return p

    def other(self) -> dict:
        return {
            "model": "acme",
            "hooks": {
                "SessionStart": [
                    {"hooks": [{"type": "command", "command": "acme-start"}]}
                ],
                "Stop": [{"hooks": [{"type": "command", "command": "acme-stop"}]}],
            },
        }

    def test_install_keeps_other_hooks(self):
        p = self.settings(self.other())
        self.assertEqual(upstream.install_reminder(p, MINE), "added")
        got = json.loads(p.read_text())
        self.assertEqual(got["model"], "acme")
        self.assertEqual(got["hooks"]["Stop"], self.other()["hooks"]["Stop"])
        starts = got["hooks"]["SessionStart"]
        self.assertEqual(starts[0], self.other()["hooks"]["SessionStart"][0])
        self.assertEqual(
            starts[1], {"hooks": [{"type": "command", "command": MINE, "timeout": 10}]}
        )

    def test_install_twice_is_present(self):
        p = self.settings(self.other())
        upstream.install_reminder(p, MINE)
        before = p.read_text()
        self.assertEqual(upstream.install_reminder(p, MINE), "present")
        self.assertEqual(p.read_text(), before)

    def test_remove_takes_only_ours(self):
        p = self.settings(self.other())
        upstream.install_reminder(p, MINE)
        self.assertEqual(upstream.install_reminder(p, MINE, remove=True), "removed")
        self.assertEqual(json.loads(p.read_text()), self.other())
        self.assertEqual(upstream.install_reminder(p, MINE, remove=True), "absent")

    def test_install_refuses_bad_json(self):
        p = self.settings("{ not json")
        with self.assertRaises(ValueError):
            upstream.install_reminder(p, MINE)
        self.assertEqual(p.read_text(), "{ not json")

    def test_install_follows_a_symlinked_settings_and_keeps_its_mode(self):
        d = Path(tempfile.mkdtemp())
        real = d / "dotfiles" / "settings.json"
        real.parent.mkdir()
        real.write_text(json.dumps(self.other(), indent=2) + "\n")
        os.chmod(real, 0o600)
        link = d / "settings.json"
        link.symlink_to(real)
        self.assertEqual(upstream.install_reminder(link, MINE), "added")
        self.assertTrue(link.is_symlink())
        self.assertIn("upstream-due.py", real.read_text())
        self.assertEqual(os.stat(real).st_mode & 0o777, 0o600)

    def test_install_refuses_a_wrong_shape(self):
        for bad in ('{"hooks": []}', '{"hooks": {"SessionStart": {}}}'):
            p = self.settings(bad)
            with self.assertRaises(ValueError):
                upstream.install_reminder(p, MINE)
            self.assertEqual(p.read_text(), bad)

    def test_install_updates_a_moved_script(self):
        old = 'python3 -I "/old/place/upstream-due.py" || true'
        p = self.settings(self.other())
        upstream.install_reminder(p, old)
        self.assertEqual(upstream.install_reminder(p, MINE), "updated")
        starts = json.loads(p.read_text())["hooks"]["SessionStart"]
        mine = [e for e in starts if "upstream-due.py" in e["hooks"][0]["command"]]
        self.assertEqual(len(mine), 1)
        self.assertEqual(mine[0]["hooks"][0]["command"], MINE)

    def test_selftest_flag_passes(self):
        proc = subprocess.run(
            [sys.executable, "-I", str(HERE / "upstream.py"), "--selftest"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("upstream.py selftest", proc.stdout)
        self.assertIn(" 0 failed", proc.stdout)

    def test_install_creates_missing_file(self):
        p = Path(tempfile.mkdtemp()) / "sub" / "settings.json"
        self.assertEqual(upstream.install_reminder(p, MINE), "added")
        self.assertEqual(
            json.loads(p.read_text())["hooks"]["SessionStart"][0]["hooks"][0][
                "command"
            ],
            MINE,
        )


if __name__ == "__main__":
    # The agents-md-blocks harness runs every hook-merge file with --selftest; here that means
    # the whole suite.
    unittest.main(argv=[a for a in sys.argv if a != "--selftest"])
