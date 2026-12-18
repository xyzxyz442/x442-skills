#!/usr/bin/env python3
"""Tests for sources.py — pull the upstream source clones and resolve their release.

Real git runs against temp repositories. Run: python3 -I test_sources.py
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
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
        (clone / "untracked.txt").write_text("x\n")
        r = sources.pull(clone)
        self.assertEqual(r["skipped"], "local changes")
        self.assertFalse(r["pulled"])
        self.assertEqual(gf.run(clone, "rev-parse", "HEAD"), head)
        (clone / "untracked.txt").unlink()
        (clone / "README.md").write_text("edited\n")
        self.assertEqual(sources.pull(clone)["skipped"], "local changes")
        self.assertEqual(gf.run(clone, "rev-parse", "HEAD"), head)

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


if __name__ == "__main__":
    unittest.main()
