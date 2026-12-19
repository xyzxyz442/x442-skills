#!/usr/bin/env python3
"""Tests for sources.py — pull the upstream source clones and resolve their release.

Real git runs against temp repositories. Run: python3 -I test_sources.py
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "testdata"))
import gitfixture as gf  # noqa: E402  (sets the git environment first)
import sources  # noqa: E402


class TmpCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)


class Pull(TmpCase):
    def test_pull_fast_forwards(self):
        clone, bare = gf.make_source(self.tmp)
        other = gf.second_clone(bare, self.tmp / "other")
        pushed = gf.commit(other, {"a.txt": "a\n"})
        gf.run(other, "push", "-q", "origin", "main")
        r = sources.pull(clone)
        self.assertTrue(r["pulled"])
        self.assertIsNone(r["skipped"])
        self.assertEqual(r["after"], pushed)
        self.assertNotEqual(r["before"], r["after"])
        self.assertEqual(r["repo"], "acme/skills")

    def test_pull_up_to_date_is_not_pulled(self):
        clone, _ = gf.make_source(self.tmp)
        r = sources.pull(clone)
        self.assertFalse(r["pulled"])
        self.assertIsNone(r["skipped"])
        self.assertEqual(r["before"], r["after"])

    def test_pull_skips_local_changes(self):
        clone, bare = gf.make_source(self.tmp)
        other = gf.second_clone(bare, self.tmp / "other")
        gf.commit(other, {"a.txt": "a\n"})
        gf.run(other, "push", "-q", "origin", "main")
        head = gf.run(clone, "rev-parse", "HEAD")
        origin = gf.run(clone, "rev-parse", "origin/main")
        (clone / "untracked.txt").write_text("x\n")
        r = sources.pull(clone)
        self.assertEqual(r["skipped"], "local changes")
        self.assertFalse(r["pulled"])
        self.assertEqual(gf.run(clone, "rev-parse", "HEAD"), head)
        (clone / "untracked.txt").unlink()
        (clone / "README.md").write_text("edited\n")
        self.assertEqual(sources.pull(clone)["skipped"], "local changes")
        self.assertEqual(gf.run(clone, "rev-parse", "HEAD"), head)
        # A skip on local changes must come before the fetch: origin/main stays where it was.
        self.assertEqual(gf.run(clone, "rev-parse", "origin/main"), origin)

    def test_pull_skips_detached_head(self):
        clone, _ = gf.make_source(self.tmp)
        gf.run(clone, "checkout", "-q", "--detach")
        r = sources.pull(clone)
        self.assertEqual(r["skipped"], "detached HEAD")
        self.assertFalse(r["pulled"])

    def test_pull_skips_diverged(self):
        clone, bare = gf.make_source(self.tmp)
        other = gf.second_clone(bare, self.tmp / "other")
        gf.commit(other, {"remote.txt": "r\n"})
        gf.run(other, "push", "-q", "origin", "main")
        local = gf.commit(clone, {"local.txt": "l\n"})
        r = sources.pull(clone)
        self.assertEqual(r["skipped"], "diverged from upstream")
        self.assertFalse(r["pulled"])
        self.assertEqual(gf.run(clone, "rev-parse", "HEAD"), local)

    def test_pull_reports_ahead_only(self):
        clone, _ = gf.make_source(self.tmp)
        local = gf.commit(clone, {"local.txt": "l\n"})
        r = sources.pull(clone)
        self.assertEqual(r["skipped"], "ahead of upstream")
        self.assertFalse(r["pulled"])
        self.assertEqual(gf.run(clone, "rev-parse", "HEAD"), local)

    def test_pull_skips_when_status_cannot_be_read(self):
        clone, _ = gf.make_source(self.tmp)
        (clone / ".git" / "index").write_bytes(b"not an index file\n")
        r = sources.pull(clone)
        self.assertTrue(r["skipped"].startswith("cannot read status"), r["skipped"])
        self.assertFalse(r["pulled"])

    def test_git_never_prompts(self):
        clone, _ = gf.make_source(self.tmp)
        with mock.patch.dict(os.environ):
            os.environ.pop("GIT_TERMINAL_PROMPT", None)
            env = sources.git(clone, "-c", "alias.showenv=!env", "showenv")
            leaked = os.environ.get("GIT_TERMINAL_PROMPT")
        # Compare one line only: a failure message must never print the whole environment.
        seen = [x for x in env.splitlines() if x.startswith("GIT_TERMINAL_PROMPT=")]
        self.assertEqual(seen, ["GIT_TERMINAL_PROMPT=0"])
        self.assertIsNone(leaked)
        probe = "!python3 -I -c 'import os;print(os.path.samestat(os.fstat(0),os.stat(os.devnull)))'"
        self.assertEqual(sources.git(clone, "-c", "alias.fd0=" + probe, "fd0"), "True")

    def test_pull_without_upstream_branch(self):
        clone, _ = gf.make_source(self.tmp)
        gf.run(clone, "branch", "--unset-upstream")
        r = sources.pull(clone)
        self.assertEqual(r["skipped"], "no upstream branch")
        self.assertFalse(r["pulled"])

    def test_fetch_failure_keeps_going(self):
        clone, _ = gf.make_source(self.tmp)
        gf.run(clone, "remote", "set-url", "origin", str(self.tmp / "missing.git"))
        r = sources.pull(clone)
        self.assertTrue(r["skipped"].startswith("fetch failed"), r["skipped"])
        self.assertFalse(r["pulled"])
        self.assertEqual(r["before"], r["after"])

    def test_not_a_repo(self):
        plain = self.tmp / "plain"
        plain.mkdir()
        r = sources.pull(plain)
        self.assertEqual(r["skipped"], "not a git repo")
        self.assertFalse(r["pulled"])
        self.assertIsNone(r["repo"])
        self.assertEqual(sources.pull(self.tmp / "absent")["skipped"], "not a git repo")

    def test_repo_id_forms(self):
        for url in (
            "https://github.com/acme/skills.git",
            "https://github.com/acme/skills",
            "git@github.com:acme/skills.git",
            "ssh://git@github.com/acme/skills.git",
            "/tmp/x/acme/skills.git",
        ):
            self.assertEqual(sources.repo_id(url), "acme/skills", url)
        self.assertIsNone(sources.repo_id(""))

    def test_is_github_forms(self):
        for url in (
            "https://github.com/acme/skills.git",
            "https://github.com/acme/skills",
            "https://user@github.com/acme/skills.git",
            "git@github.com:acme/skills.git",
            "ssh://git@github.com/acme/skills.git",
        ):
            self.assertTrue(sources.is_github(url), url)
        for url in (
            "",
            "/tmp/x/acme/skills.git",
            "https://gitlab.com/acme/skills.git",
            "git@gitlab.com:acme/skills.git",
            "git@github.com.evil.net:acme/skills.git",
            "https://evil.net/github.com/acme/skills.git",
            "https://github.com.evil.net/acme/skills.git",
        ):
            self.assertFalse(sources.is_github(url), url)

    def test_pull_says_whether_the_origin_is_github(self):
        clone, _ = gf.make_source(self.tmp)
        self.assertTrue(sources.pull(clone)["github"])
        local, _ = gf.make_source(self.tmp, repo="local", github=False)
        r = sources.pull(local)
        self.assertFalse(r["github"])
        self.assertEqual(r["repo"], "acme/local")
        gf.run(clone, "remote", "remove", "origin")
        self.assertFalse(sources.pull(clone)["github"])

    def test_pull_without_origin_has_no_repo(self):
        clone, _ = gf.make_source(self.tmp)
        gf.run(clone, "remote", "remove", "origin")
        r = sources.pull(clone)
        self.assertIsNone(r["repo"])
        self.assertEqual(r["skipped"], "no upstream branch")

    def test_git_error_names_the_failure(self):
        clone, _ = gf.make_source(self.tmp)
        with self.assertRaises(sources.GitError) as cm:
            sources.git(clone, "rev-parse", "no-such-ref")
        self.assertTrue(str(cm.exception))


class Release(TmpCase):
    def test_release_newest_tag(self):
        clone, _ = gf.make_source(self.tmp)
        gf.tag(clone, "v1.2.0")
        gf.commit(clone, {"a.txt": "a\n"})
        gf.tag(clone, "v1.10.0")
        gf.commit(clone, {"b.txt": "b\n"})
        r = sources.release(clone, "")
        self.assertEqual(r["kind"], "tag")
        self.assertEqual(r["name"], "v1.10.0")
        self.assertEqual(r["sha"], gf.run(clone, "rev-parse", "v1.10.0^{commit}"))

    def test_release_annotated_tag_resolves_to_commit(self):
        clone, _ = gf.make_source(self.tmp)
        gf.run(clone, "tag", "-a", "v3.0.0", "-m", "three")
        r = sources.release(clone, "")
        self.assertEqual(r["sha"], gf.run(clone, "rev-parse", "HEAD"))
        self.assertEqual(len(r["sha"]), 40)

    def test_release_skips_prerelease(self):
        clone, _ = gf.make_source(self.tmp)
        gf.tag(clone, "v1.10.0")
        gf.commit(clone, {"a.txt": "a\n"})
        gf.tag(clone, "v2.0.0-rc1")
        gf.tag(clone, "nightly")
        r = sources.release(clone, "")
        self.assertEqual(r["name"], "v1.10.0")

    def test_release_manifest_commit(self):
        clone, _ = gf.make_source(self.tmp)
        manifest = gf.commit(
            clone, {"skills/acme/.claude-plugin/plugin.json": "{}\n"}, "manifest"
        )
        gf.commit(clone, {"skills/acme/other.md": "o\n"}, "later")
        r = sources.release(clone, "skills/acme")
        self.assertEqual(r["kind"], "manifest")
        self.assertEqual(r["sha"], manifest)

    def test_release_manifest_at_scope_root(self):
        clone, _ = gf.make_source(self.tmp)
        manifest = gf.commit(clone, {"skills/acme/package.json": "{}\n"}, "manifest")
        r = sources.release(clone, "skills/acme")
        self.assertEqual(r["kind"], "manifest")
        self.assertEqual(r["sha"], manifest)

    def test_release_manifest_outside_scope_is_ignored(self):
        clone, _ = gf.make_source(self.tmp)
        gf.commit(clone, {"elsewhere/plugin.json": "{}\n"}, "manifest")
        r = sources.release(clone, "skills/acme")
        self.assertEqual(r["kind"], "untagged")

    def test_release_empty_scope_uses_any_plugin_json(self):
        clone, _ = gf.make_source(self.tmp)
        manifest = gf.commit(clone, {"deep/er/plugin.json": "{}\n"}, "manifest")
        gf.commit(clone, {"x.md": "x\n"})
        r = sources.release(clone, "")
        self.assertEqual(r["kind"], "manifest")
        self.assertEqual(r["sha"], manifest)

    def test_release_untagged(self):
        clone, _ = gf.make_source(self.tmp)
        gf.commit(clone, {"a.txt": "a\n"})
        r = sources.release(clone, "")
        self.assertEqual(r["kind"], "untagged")
        self.assertEqual(r["sha"], gf.run(clone, "rev-parse", "HEAD"))

    def test_unreleased_counts_scope_only(self):
        clone, _ = gf.make_source(self.tmp)
        gf.tag(clone, "v1.0.0")
        gf.commit(clone, {"skills/acme/SKILL.md": "s\n"})
        gf.commit(clone, {"docs/readme.md": "d\n"})
        rel = sources.release(clone, "skills/acme")
        self.assertEqual(sources.unreleased(clone, "skills/acme", rel["sha"]), 1)
        self.assertEqual(sources.unreleased(clone, "", rel["sha"]), 2)
        self.assertEqual(sources.unreleased(clone, "nothing/here", rel["sha"]), 0)


class Discover(TmpCase):
    def rev(self, clone):
        return gf.run(clone, "rev-parse", "HEAD")

    def by_id(self, items):
        return {i["id"]: i for i in items}

    def test_skill_folders_are_items(self):
        clone, _ = gf.make_source(self.tmp)
        gf.commit(
            clone,
            {
                "skills/a/SKILL.md": "---\nname: alpha\ndescription: First one\n---\n",
                "skills/b/SKILL.md": "# no frontmatter\n",
                "skills/b/notes.md": "n\n",
            },
        )
        rev = self.rev(clone)
        items = sources.discover(clone, "", rev, "acme/skills")
        self.assertEqual(
            [i["id"] for i in items], ["acme/skills/skills/a", "acme/skills/skills/b"]
        )
        a, b = items
        self.assertEqual(a["kind"], "skill")
        self.assertEqual(a["repo"], "acme/skills")
        self.assertEqual(a["path"], "skills/a")
        self.assertEqual(a["name"], "alpha")
        self.assertEqual(a["description"], "First one")
        self.assertEqual(a["tree"], gf.run(clone, "rev-parse", rev + ":skills/a"))
        self.assertEqual(b["name"], "b")
        self.assertEqual(b["description"], "(no description)")
        self.assertEqual(b["tree"], gf.run(clone, "rev-parse", rev + ":skills/b"))

    def test_agents_at_root_and_plugin_root_only(self):
        clone, _ = gf.make_source(self.tmp)
        gf.commit(
            clone,
            {
                "agents/x.md": "---\ndescription: Root agent\n---\n",
                "plug/.claude-plugin/plugin.json": "{}\n",
                "plug/agents/y.md": "y\n",
                "docs/agents/z.md": "z\n",
                "agents/nested/w.md": "w\n",
                "agents/notes.txt": "t\n",
            },
        )
        rev = self.rev(clone)
        items = sources.discover(clone, "", rev, "acme/skills")
        self.assertEqual(
            [(i["kind"], i["path"], i["name"]) for i in items],
            [("agent", "agents/x.md", "x"), ("agent", "plug/agents/y.md", "y")],
        )
        self.assertEqual(items[0]["id"], "acme/skills/agents/x.md")
        self.assertEqual(items[0]["description"], "Root agent")
        self.assertEqual(
            items[0]["tree"], gf.run(clone, "rev-parse", rev + ":agents/x.md")
        )
        self.assertEqual(
            items[1]["tree"], gf.run(clone, "rev-parse", rev + ":plug/agents/y.md")
        )

    def test_every_plugin_manifest_form_makes_a_plugin_root(self):
        clone, _ = gf.make_source(self.tmp)
        gf.commit(
            clone,
            {
                "p1/.cursor-plugin/plugin.json": "{}\n",
                "p1/commands/c1.md": "c\n",
                "p2/plugin.json": "{}\n",
                "p2/commands/c2.md": "c\n",
                "p3/commands/c3.md": "c\n",
            },
        )
        items = sources.discover(clone, "", self.rev(clone), "acme/skills")
        self.assertEqual(
            [i["path"] for i in items], ["p1/commands/c1.md", "p2/commands/c2.md"]
        )

    def test_commands_are_items(self):
        clone, _ = gf.make_source(self.tmp)
        gf.commit(clone, {"commands/run.md": "---\nname: go\n---\n"})
        items = sources.discover(clone, "", self.rev(clone), "acme/skills")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["kind"], "command")
        self.assertEqual(items[0]["name"], "go")
        self.assertEqual(items[0]["path"], "commands/run.md")

    def test_scope_limits_discovery(self):
        clone, _ = gf.make_source(self.tmp)
        gf.commit(
            clone,
            {
                "pstack/skills/a/SKILL.md": "a\n",
                "pstack/agents/x.md": "x\n",
                "other/skills/b/SKILL.md": "b\n",
                "other/agents/y.md": "y\n",
                "agents/z.md": "z\n",
                "pstack2/skills/c/SKILL.md": "c\n",
                "pstack/.claude-plugin/plugin.json": "{}\n",
            },
        )
        for scope in ("pstack", "pstack/"):
            items = sources.discover(clone, scope, self.rev(clone), "acme/skills")
            self.assertEqual(
                [i["id"] for i in items],
                ["acme/skills/pstack/agents/x.md", "acme/skills/pstack/skills/a"],
            )
        rev = self.rev(clone)
        self.assertEqual(
            sources.discover(clone, "nothing/here", rev, "acme/skills"), []
        )
        # A plugin root above the scope adds nothing, and `agents/` counts at the scope root.
        gf.commit(clone, {"pstack/skills/agents/w.md": "w\n"})
        got = sources.discover(clone, "pstack/skills", self.rev(clone), "acme/skills")
        self.assertEqual(
            [i["path"] for i in got], ["pstack/skills/a", "pstack/skills/agents/w.md"]
        )

    def test_scope_root_can_be_a_plugin_root_or_a_skill(self):
        clone, _ = gf.make_source(self.tmp)
        gf.commit(
            clone,
            {
                "pstack/.claude-plugin/plugin.json": "{}\n",
                "pstack/agents/x.md": "x\n",
                "one/SKILL.md": "---\nname: solo\n---\n",
            },
        )
        rev = self.rev(clone)
        got = sources.discover(clone, "pstack", rev, "acme/skills")
        self.assertEqual([i["path"] for i in got], ["pstack/agents/x.md"])
        got = sources.discover(clone, "one", rev, "acme/skills")
        self.assertEqual([(i["path"], i["name"]) for i in got], [("one", "solo")])

    def test_discover_reads_the_release_not_the_worktree(self):
        clone, _ = gf.make_source(self.tmp)
        gf.commit(clone, {"skills/a/SKILL.md": "---\ndescription: old\n---\n"})
        rel = self.rev(clone)
        gf.commit(
            clone,
            {
                "skills/b/SKILL.md": "b\n",
                "skills/a/SKILL.md": "---\ndescription: new\n---\n",
            },
        )
        items = sources.discover(clone, "", rel, "acme/skills")
        self.assertEqual([i["path"] for i in items], ["skills/a"])
        self.assertEqual(items[0]["description"], "old")
        self.assertEqual(
            len(sources.discover(clone, "", self.rev(clone), "acme/skills")), 2
        )

    def test_unusual_file_names_and_bytes_do_not_crash(self):
        clone, _ = gf.make_source(self.tmp)
        gf.commit(
            clone, {"skills/caf\u00e9 x/SKILL.md": "x\n", "commands/sp ace.md": "c\n"}
        )
        (clone / "agents").mkdir()
        (clone / "agents" / "bin.md").write_bytes(
            b"---\ndescription: bad \xff byte\n---\n"
        )
        gf.run(clone, "add", "-A")
        gf.run(clone, "commit", "-q", "-m", "bytes")
        items = self.by_id(sources.discover(clone, "", self.rev(clone), "acme/skills"))
        self.assertIn("acme/skills/skills/caf\u00e9 x", items)
        self.assertIn("acme/skills/commands/sp ace.md", items)
        self.assertIn("\ufffd", items["acme/skills/agents/bin.md"]["description"])

    def test_test_and_fixture_folders_are_not_items(self):
        clone, _ = gf.make_source(self.tmp)
        skill = "---\nname: s\ndescription: d\n---\n"
        gf.commit(
            clone,
            {
                "skills/real/SKILL.md": skill,
                "skills/real/tests/inner/SKILL.md": skill,
                "tests/a/SKILL.md": skill,
                "test/b/SKILL.md": skill,
                "skills/fixtures/c/SKILL.md": skill,
                "testdata/d/SKILL.md": skill,
                "examples/e/SKILL.md": skill,
                "skills/testing/f/SKILL.md": skill,
                "Fixtures/g/SKILL.md": skill,
                "tests/agents/x.md": "x\n",
                "plug/.claude-plugin/plugin.json": "{}\n",
                "plug/agents/y.md": "y\n",
                "plug/tests/agents/z.md": "z\n",
            },
        )
        items = sources.discover(clone, "", self.rev(clone), "acme/skills")
        self.assertEqual(
            [i["path"] for i in items],
            [
                "Fixtures/g",
                "examples/e",
                "plug/agents/y.md",
                "skills/real",
                "skills/testing/f",
            ],
        )

    def test_scanning_once_serves_discover_and_plugin_extras(self):
        clone, _ = gf.make_source(self.tmp)
        gf.commit(
            clone,
            {
                "plug/.claude-plugin/plugin.json": "{}\n",
                "plug/hooks/h.sh": "h\n",
                "plug/skills/s/SKILL.md": "s\n",
            },
        )
        rev = self.rev(clone)
        want_items = sources.discover(clone, "", rev, "acme/skills")
        want_extras = sources.plugin_extras(clone, "", rev)
        with mock.patch.object(sources, "scan_tree", wraps=sources.scan_tree) as spy:
            tree = sources.scan_tree(clone, "", rev)
            got_items = sources.discover(clone, "", rev, "acme/skills", tree)
            got_extras = sources.plugin_extras(clone, "", rev, tree)
        self.assertEqual(spy.call_count, 1)
        self.assertEqual(got_items, want_items)
        self.assertEqual(got_extras, want_extras)

    def test_describe_forms(self):
        cases = {
            "---\nname: n\ndescription: Use when foo\n---\nbody\n": "Use when foo",
            "---\ndescription: >-\n  line one\n  line two\nname: n\n---\n": "line one line two",
            "---\ndescription: |\n  first\n\n  second\n---\n": "first second",
            '---\ndescription: "quoted: value"\n---\n': "quoted: value",
            "---\ndescription: 'single'\n---\n": "single",
            "---\r\ndescription: crlf one\r\n---\r\n": "crlf one",
            "---\ndescription: plain\n  continues here\n---\n": "plain continues here",
            "# just a heading\n": "(no description)",
            "---\nname: n\n---\n": "(no description)",
            "---\ndescription:\n---\n": "(no description)",
            "": "(no description)",
            "description: not in frontmatter\n": "(no description)",
            "---\nname: n\n---\ndescription: in the body\n": "(no description)",
            b"---\ndescription: a\xffb\n---\n".decode(
                "utf-8", errors="replace"
            ): "a\ufffdb",
        }
        for text, want in cases.items():
            got = sources.describe(text)
            self.assertEqual(got, want, repr(text))
            self.assertNotIn("\n", got)
            self.assertNotIn("\r", got)

    def test_describe_cuts_long_values(self):
        got = sources.describe("---\ndescription: %s\n---\n" % ("x" * 300))
        self.assertEqual(len(got), 160)
        self.assertTrue(got.endswith("\u2026"))
        exact = "y" * 160
        self.assertEqual(sources.describe("---\ndescription: %s\n---\n" % exact), exact)

    def test_other_changes(self):
        clone, _ = gf.make_source(self.tmp)
        gf.commit(
            clone,
            {
                "hooks/session.sh": "1\n",
                "skills/a/SKILL.md": "1\n",
                "skills/a/ref.md": "1\n",
                "agents/x.md": "1\n",
                "skills/ab/SKILL.md": "1\n",
            },
        )
        old = self.rev(clone)
        gf.commit(
            clone,
            {
                "hooks/session.sh": "2\n",
                "skills/a/SKILL.md": "2\n",
                "skills/a/ref.md": "2\n",
                "agents/x.md": "2\n",
                "skills/ab/extra.txt": "2\n",
            },
        )
        new = self.rev(clone)
        paths = ["skills/a", "agents/x.md"]
        got = sources.other_changes(clone, "", old, new, paths)
        self.assertEqual(got, ["hooks/session.sh", "skills/ab/extra.txt"])
        self.assertEqual(
            sources.other_changes(clone, "hooks", old, new, paths), ["hooks/session.sh"]
        )
        self.assertEqual(sources.other_changes(clone, "", old, old, paths), [])

    def test_other_changes_lists_both_sides_of_a_move(self):
        clone, _ = gf.make_source(self.tmp)
        gf.commit(clone, {"hooks/a.sh": "same content\n"})
        old = self.rev(clone)
        gf.run(clone, "mv", "hooks/a.sh", "hooks/b.sh")
        gf.run(clone, "commit", "-q", "-m", "move")
        new = self.rev(clone)
        got = sources.other_changes(clone, "", old, new, [])
        self.assertEqual(got, ["hooks/a.sh", "hooks/b.sh"])

    def test_plugin_extras_lists_what_a_migration_drops(self):
        clone, _ = gf.make_source(self.tmp)
        gf.commit(
            clone,
            {
                "plug/.claude-plugin/plugin.json": "{}\n",
                "plug/hooks/hooks.json": "{}\n",
                "plug/hooks/run.sh": "x\n",
                "plug/.mcp.json": "{}\n",
                "plug/.lsp.json": "{}\n",
                "plug/hooks.json": "{}\n",
                "plug/agents/a.md": "a\n",
                "plug/commands/c.md": "c\n",
                "plug/skills/s/SKILL.md": "s\n",
                "bare/plugin.json": "{}\n",
                "bare/skills/t/SKILL.md": "t\n",
                "loose/hooks/h.sh": "h\n",
            },
        )
        rev = self.rev(clone)
        got = sources.plugin_extras(clone, "", rev)
        self.assertEqual(
            got,
            [
                {
                    "root": "plug",
                    "drops": [
                        "plug/.lsp.json",
                        "plug/.mcp.json",
                        "plug/agents/a.md",
                        "plug/commands/c.md",
                        "plug/hooks.json",
                        "plug/hooks/hooks.json",
                        "plug/hooks/run.sh",
                    ],
                }
            ],
        )
        self.assertEqual(sources.plugin_extras(clone, "bare", rev), [])


class LoadSources(TmpCase):
    def write(self, text: str) -> None:
        f = self.tmp / "upstream" / "sources.json"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")

    def test_load_sources_shape(self):
        self.write(json.dumps({"sources": [{"path": "~/x"}]}))
        out = sources.load_sources(self.tmp)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["subdir"], "")
        self.assertEqual(out[0]["path"], Path("~/x").expanduser())
        self.assertNotIn("~", str(out[0]["path"]))

    def test_subdir_is_kept(self):
        self.write(json.dumps({"sources": [{"path": "/a/b", "subdir": "skills"}]}))
        out = sources.load_sources(self.tmp)
        self.assertEqual(out, [{"path": Path("/a/b"), "subdir": "skills"}])

    def test_wrong_shape_raises_naming_the_file(self):
        for bad in (
            {"sources": "x"},
            {"sources": [{"nopath": 1}]},
            {"sources": [{"path": "/a", "subdir": 3}]},
            ["x"],
        ):
            self.write(json.dumps(bad))
            with self.assertRaises(ValueError) as cm:
                sources.load_sources(self.tmp)
            self.assertIn("sources.json", str(cm.exception))

    def test_bad_json_raises_naming_the_file(self):
        self.write("{not json")
        with self.assertRaises(ValueError) as cm:
            sources.load_sources(self.tmp)
        self.assertIn("sources.json", str(cm.exception))

    def test_missing_file_is_empty(self):
        self.assertEqual(sources.load_sources(self.tmp), [])

    def test_two_clone_paths_for_one_repo_are_refused(self):
        one, _ = gf.make_source(self.tmp)
        two = self.tmp / "second"
        gf.second_clone(self.tmp / "acme" / "skills.git", two)
        gf.run(two, "remote", "set-url", "origin", "https://github.com/ACME/Skills.git")
        self.write(json.dumps({"sources": [{"path": str(one)}, {"path": str(two)}]}))
        with self.assertRaises(ValueError) as cm:
            sources.load_sources(self.tmp)
        msg = str(cm.exception)
        self.assertIn("sources.json", msg)
        self.assertIn("acme/skills", msg.lower())
        self.assertIn(str(one), msg)
        self.assertIn(str(two), msg)

    def test_one_clone_path_may_list_two_subdirs(self):
        one, _ = gf.make_source(self.tmp)
        entries = [
            {"path": str(one), "subdir": "skills/a"},
            {"path": str(one), "subdir": "skills/b"},
        ]
        self.write(json.dumps({"sources": entries}))
        out = sources.load_sources(self.tmp)
        self.assertEqual([o["subdir"] for o in out], ["skills/a", "skills/b"])

    def test_two_subdirs_of_one_clone_are_both_discovered_and_share_a_release(self):
        one, _ = gf.make_source(self.tmp)
        skill = "---\nname: s\ndescription: d\n---\n"
        gf.commit(one, {"skills/a/x/SKILL.md": skill, "skills/b/y/SKILL.md": skill})
        gf.tag(one, "v1.0.0")
        rev = gf.run(one, "rev-parse", "HEAD")
        self.write(
            json.dumps(
                {
                    "sources": [
                        {"path": str(one), "subdir": "skills/a"},
                        {"path": str(one), "subdir": "skills/b"},
                    ]
                }
            )
        )
        found, releases = [], set()
        for src in sources.load_sources(self.tmp):
            rel = sources.release(src["path"], src["subdir"])
            releases.add(rel["sha"])
            found += sources.discover(src["path"], src["subdir"], rev, "acme/skills")
        self.assertEqual([i["path"] for i in found], ["skills/a/x", "skills/b/y"])
        self.assertEqual(releases, {rev})


if __name__ == "__main__":
    unittest.main()
