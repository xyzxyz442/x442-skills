#!/usr/bin/env python3
"""Tests for guard.py and guard-hook.sh, against real git in a temporary folder.

Every git call runs with the system and global config off and an identity from the environment.
The inherited GIT_DIR, GIT_WORK_TREE, GIT_INDEX_FILE and GIT_CONFIG_* are cleared first, because
the suite can run inside a git hook or under the guard of `run-afk`. A test never touches the repository it lives in.

Run: python3 -I test_guard.py
"""

from __future__ import annotations

import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import afkconfig  # noqa: E402
import guard  # noqa: E402

WORK = "feature/work"
OTHER = "feature/other"


def setUpModule():
    """No inherited GIT_CONFIG_* for any test, `guard.install` included.

    `install` adds its entries after the GIT_CONFIG_COUNT that it finds in os.environ, and
    `run-afk` runs `verify` with a guard on. A test that reads the entries by number would fail there.
    """
    patch = mock.patch.dict(os.environ)
    patch.start()
    unittest.addModuleCleanup(patch.stop)
    for key in [k for k in os.environ if k.startswith("GIT_CONFIG")]:
        del os.environ[key]


def clean_env() -> dict[str, str]:
    """The environment of every git call: no inherited git state, no user config."""
    env = {
        k: v
        for k, v in os.environ.items()
        if not (
            k in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR")
            or k.startswith("GIT_CONFIG")
            or k.startswith("AFK_GUARD")
        )
    }
    env.update(
        GIT_CONFIG_GLOBAL="/dev/null",
        GIT_CONFIG_SYSTEM="/dev/null",
        GIT_AUTHOR_NAME="Test",
        GIT_AUTHOR_EMAIL="test@example.com",
        GIT_COMMITTER_NAME="Test",
        GIT_COMMITTER_EMAIL="test@example.com",
    )
    return env


def run(cwd: Path, env: dict, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )


def script(path: Path, body: str, executable: bool = True) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\n" + body)
    path.chmod(0o755 if executable else 0o644)
    return path


class Base(unittest.TestCase):
    def setUp(self):
        # Not resolved on purpose: on macOS the temporary folder sits behind a link.
        self.root = Path(tempfile.mkdtemp())
        self.plain = clean_env()
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main", str(self.repo), cwd=self.root)
        self.commit(self.repo, "first")
        self.git("branch", WORK, cwd=self.repo)
        self.git("branch", OTHER, cwd=self.repo)
        self.guard_dir = self.root / "guard"
        self.session = {
            **self.plain,
            **guard.install(self.guard_dir, self.repo, WORK),
        }

    def git(self, *args, cwd=None, env=None, check=True):
        r = run(cwd or self.repo, env or self.plain, *args)
        if check and r.returncode != 0:
            raise AssertionError(f"git {args} failed: {r.stderr}")
        return r

    def commit(self, where: Path, message: str, env=None):
        return run(
            where, env or self.plain, "commit", "--allow-empty", "-q", "-m", message
        )

    def sgit(self, *args, cwd=None):
        """A git call with the session environment."""
        return run(cwd or self.repo, self.session, *args)

    def tip(self, branch: str, repo=None) -> str:
        return self.git("rev-parse", branch, cwd=repo or self.repo).stdout.strip()

    def worktree(self, branch=WORK, name="wt") -> Path:
        path = self.root / name
        self.git("worktree", "add", "-q", str(path), branch)
        return path

    def reinstall(self):
        """Install again, after a test added a remote to the guarded repository."""
        self.session = {
            **self.plain,
            **guard.install(self.guard_dir, self.repo, WORK),
        }

    def bare_remote(self, name="remote.git") -> Path:
        path = self.root / name
        self.git("init", "-q", "--bare", "-b", "main", str(path), cwd=self.root)
        return path


class Refusals(Base):
    def test_commit_on_the_work_branch_passes(self):
        wt = self.worktree()
        before = self.tip(WORK)
        r = self.commit(wt, "work", env=self.session)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotEqual(self.tip(WORK), before)

    def test_commit_and_merge_on_main_are_refused(self):
        before = self.tip("main")
        r = self.commit(self.repo, "no", env=self.session)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn(
            "afk guard: refs/heads/main is not the branch of this session", r.stderr
        )
        self.assertEqual(self.tip("main"), before)
        # A merge commit: the work branch holds a commit that main lacks.
        wt = self.worktree()
        self.commit(wt, "work")
        r = self.sgit("merge", "--no-ff", "-m", "merge", WORK)
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.tip("main"), before)
        # A fast-forward is a ref update as well.
        r = self.sgit("merge", "--ff-only", WORK)
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.tip("main"), before)

    def test_other_feature_branch_is_refused(self):
        before = self.tip(OTHER)
        wt = self.worktree()
        self.commit(wt, "work")
        r = self.sgit("branch", "-f", OTHER, WORK)
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.tip(OTHER), before)

    def test_deleting_a_guarded_ref_is_refused(self):
        r = self.sgit("branch", "-D", OTHER)
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.git("branch", "--list", OTHER).stdout.strip(), OTHER)

    def test_creating_a_new_branch_is_refused(self):
        r = self.sgit("branch", "feature/new")
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.git("branch", "--list", "feature/new").stdout.strip(), "")

    def test_a_tag_is_refused(self):
        r = self.sgit("tag", "v1")
        self.assertNotEqual(r.returncode, 0)
        r = self.sgit("tag", "-a", "-m", "x", "v2")
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.git("tag", "--list").stdout.strip(), "")

    def test_a_session_with_no_branch_moves_none(self):
        wt = self.worktree()
        before = self.tip(WORK)
        env = {**self.plain, **guard.install(self.guard_dir, self.repo, None)}
        r = self.commit(wt, "no", env=env)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn(f"refs/heads/{WORK} is not the branch of this session", r.stderr)
        self.assertNotEqual(run(wt, env, "tag", "v1").returncode, 0)
        self.assertEqual(self.tip(WORK), before)
        # the guard is what refuses: without its hook the same commit passes
        (self.guard_dir / "reference-transaction").unlink()
        self.assertEqual(self.commit(wt, "yes", env=env).returncode, 0)

    def test_push_is_refused(self):
        remote = self.bare_remote()
        self.git("remote", "add", "origin", str(remote))
        wt = self.worktree()
        self.commit(wt, "work")
        r = self.sgit("push", "origin", WORK, cwd=wt)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("afk guard", r.stderr)
        refs = self.git("for-each-ref", cwd=remote).stdout.strip()
        self.assertEqual(refs, "")

    def test_another_repository_is_free(self):
        self.git("remote", "add", "origin", str(self.bare_remote()))
        self.reinstall()
        other = self.root / "other"
        other.mkdir()
        self.git("init", "-q", "-b", "main", str(other), cwd=self.root)
        remote = self.bare_remote("other-remote.git")
        self.git("remote", "add", "origin", str(remote), cwd=other)
        r = self.commit(other, "free", env=self.session)
        self.assertEqual(r.returncode, 0, r.stderr)
        r = run(other, self.session, "tag", "v1")
        self.assertEqual(r.returncode, 0, r.stderr)
        r = run(other, self.session, "push", "origin", "main")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("refs/heads/main", self.git("for-each-ref", cwd=remote).stdout)

    def test_a_link_to_the_repository_is_still_the_repository(self):
        link = self.root / "link"
        link.symlink_to(self.repo)
        before = self.tip("main")
        r = self.commit(link, "no", env=self.session)
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.tip("main"), before)

    def test_head_stash_and_remote_refs_pass(self):
        wt = self.worktree()
        # refs/stash
        (wt / "f.txt").write_text("x")
        run(wt, self.plain, "add", "f.txt")
        r = run(wt, self.session, "stash")
        self.assertEqual(r.returncode, 0, r.stderr)
        # HEAD only: a detached checkout
        r = run(wt, self.session, "checkout", "-q", "--detach", "main")
        self.assertEqual(r.returncode, 0, r.stderr)
        # refs/remotes/*: a fetch
        remote = self.bare_remote()
        self.git("remote", "add", "origin", str(remote))
        self.git("push", "-q", "origin", "main")
        r = self.sgit("fetch", "origin")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("refs/remotes/origin/main", self.git("for-each-ref").stdout)

    def test_guard_is_what_refuses(self):
        before = self.tip("main")
        r = self.commit(self.repo, "free", env=self.plain)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotEqual(self.tip("main"), before)
        self.assertEqual(run(self.repo, self.plain, "tag", "v1").returncode, 0)
        remote = self.bare_remote()
        self.git("remote", "add", "origin", str(remote))
        self.assertEqual(
            run(self.repo, self.plain, "push", "origin", "main").returncode, 0
        )

    def test_fail_closed_without_the_guarded_ref(self):
        env = {**self.session, "AFK_GUARD_REF": ""}
        wt = self.worktree()
        before = self.tip(WORK)
        r = self.commit(wt, "no", env=env)
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.tip(WORK), before)

    def test_fail_closed_without_the_common_dir(self):
        env = {**self.session, "AFK_GUARD_COMMON_DIR": ""}
        before = self.tip("main")
        r = self.commit(self.repo, "no", env=env)
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.tip("main"), before)
        other = self.root / "other"
        other.mkdir()
        self.git("init", "-q", "-b", "main", str(other), cwd=self.root)
        r = self.commit(other, "no", env=env)
        self.assertNotEqual(r.returncode, 0)

    def test_the_hook_refuses_a_transaction_it_cannot_read(self):
        hook = self.guard_dir / "reference-transaction"
        r = subprocess.run(
            [str(hook), "prepared"],
            cwd=self.repo,
            env=self.session,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
        )
        # An empty transaction is no ref at all.
        self.assertEqual(r.returncode, 0, r.stderr)
        closed = subprocess.run(
            ["/bin/bash", "-c", f'exec "{hook}" prepared < .'],
            cwd=self.repo,
            env=self.session,
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(closed.returncode, 0)

    def test_only_the_prepared_state_stops_a_transaction(self):
        hook = self.guard_dir / "reference-transaction"
        line = f"{'0' * 40} {self.tip('main')} refs/heads/main\n"
        for state, expect_ok in (
            ("prepared", False),
            ("committed", True),
            ("aborted", True),
        ):
            r = subprocess.run(
                [str(hook), state],
                cwd=self.repo,
                env=self.session,
                input=line,
                capture_output=True,
                text=True,
            )
            self.assertEqual(r.returncode == 0, expect_ok, f"{state}: {r.stderr}")


class Pushes(Base):
    """A push that skips the pre-push hook is refused by the url rewrite of install."""

    def setUp(self):
        super().setUp()
        self.remote = self.bare_remote()
        self.git("remote", "add", "origin", str(self.remote))
        self.git("push", "-q", "origin", "main")  # the remote starts with one ref
        self.reinstall()
        self.wt = self.worktree()
        self.commit(self.wt, "work")
        self.before = self.git("for-each-ref", cwd=self.remote).stdout

    def assert_remote_unchanged(self):
        self.assertEqual(self.git("for-each-ref", cwd=self.remote).stdout, self.before)

    def test_push_no_verify_to_the_remote_name_is_refused(self):
        r = run(self.wt, self.session, "push", "--no-verify", "origin", WORK)
        self.assertNotEqual(r.returncode, 0)
        self.assert_remote_unchanged()

    def test_push_no_verify_to_the_url_is_refused(self):
        r = run(self.wt, self.session, "push", "--no-verify", str(self.remote), WORK)
        self.assertNotEqual(r.returncode, 0)
        self.assert_remote_unchanged()

    def test_push_no_verify_through_git_c_is_refused(self):
        r = run(
            self.root,
            self.session,
            "-C",
            str(self.wt),
            "push",
            "--no-verify",
            "origin",
            WORK,
        )
        self.assertNotEqual(r.returncode, 0)
        self.assert_remote_unchanged()

    def test_fetch_from_the_same_remote_still_works(self):
        r = run(self.wt, self.session, "fetch", "origin")
        self.assertEqual(r.returncode, 0, r.stderr)
        r = run(self.wt, self.session, "ls-remote", "origin")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_a_remote_url_is_read_raw_not_rewritten(self):
        self.git("config", f"url.{self.root}/.insteadOf", "alias:")
        self.git("remote", "add", "second", "alias:remote.git")
        got = guard.install(self.root / "guard5", self.repo, WORK)
        values = [v for k, v in got.items() if k.startswith("GIT_CONFIG_VALUE_")]
        self.assertIn("alias:remote.git", values)
        self.assertIn(str(self.remote), values)

    def test_the_hooks_path_entry_stays_last(self):
        n = int(self.session["GIT_CONFIG_COUNT"])
        self.assertEqual(self.session[f"GIT_CONFIG_KEY_{n - 1}"], "core.hooksPath")
        self.assertEqual(self.session["GIT_CONFIG_KEY_0"], guard.PUSH_KEY)
        self.assertEqual(self.session["GIT_CONFIG_VALUE_0"], str(self.remote))

    def test_known_gap_send_pack_is_not_refused(self):
        # The guard is a barrier against mistakes, not a sandbox. `git send-pack` skips the
        # pre-push hook and the url rewrite of a push. This test pins the gap, so a change in
        # git or in the guard shows up here. Fix the docstring of guard.py when it fails.
        r = run(self.wt, self.session, "send-pack", str(self.remote), WORK)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(
            f"refs/heads/{WORK}", self.git("for-each-ref", cwd=self.remote).stdout
        )


class RepositoryHooks(Base):
    def _enable_husky(self, where: Path, body: str):
        script(where / ".husky" / "pre-commit", body)
        self.git("config", "core.hooksPath", ".husky")

    def _hook_runs_in(self, where: Path):
        marker = self.root / "marker"
        self._enable_husky(where, f'echo ran "$@" >> "{marker}"\nexit 0\n')
        r = self.commit(where, "ok", env=self.session)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("ran", marker.read_text())
        script(where / ".husky" / "pre-commit", 'echo "husky says no" >&2\nexit 1\n')
        before = self.tip("HEAD", where)
        r = self.commit(where, "no", env=self.session)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("husky says no", r.stderr)
        self.assertEqual(self.tip("HEAD", where), before)

    def test_the_repository_hook_still_runs(self):
        self.git("checkout", "-q", WORK)
        self._hook_runs_in(self.repo)

    def test_the_repository_hook_still_runs_in_a_second_worktree(self):
        wt = self.worktree()
        self._hook_runs_in(wt)

    def test_the_repository_hook_gets_arguments_and_stdin(self):
        wt = self.worktree()
        marker = self.root / "tx"
        script(
            wt / ".husky" / "reference-transaction",
            f'echo "state=$1" >> "{marker}"\ncat >> "{marker}"\n',
        )
        self.git("config", "core.hooksPath", ".husky")
        r = self.commit(wt, "work", env=self.session)
        self.assertEqual(r.returncode, 0, r.stderr)
        text = marker.read_text()
        self.assertIn("state=prepared", text)
        self.assertIn("state=committed", text)
        self.assertIn(f"refs/heads/{WORK}", text)

    def test_the_repository_hook_may_refuse_a_push_in_another_repository(self):
        other = self.root / "other"
        other.mkdir()
        self.git("init", "-q", "-b", "main", str(other), cwd=self.root)
        remote = self.bare_remote("other-remote.git")
        self.git("remote", "add", "origin", str(remote), cwd=other)
        self.commit(other, "x")
        script(other / ".husky" / "pre-push", "cat > /dev/null\nexit 1\n")
        self.git("config", "core.hooksPath", ".husky", cwd=other)
        r = run(other, self.session, "push", "origin", "main")
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.git("for-each-ref", cwd=remote).stdout.strip(), "")

    def test_a_global_hooks_path_still_runs(self):
        global_hooks = self.root / "global-hooks"
        script(global_hooks / "pre-commit", 'echo "global says no" >&2\nexit 1\n')
        cfg = self.root / "global.cfg"
        cfg.write_text(f"[core]\n\thooksPath = {global_hooks}\n")
        env = {**self.session, "GIT_CONFIG_GLOBAL": str(cfg)}
        wt = self.worktree()
        r = self.commit(wt, "no", env=env)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("global says no", r.stderr)

    def test_the_default_hooks_folder_of_the_repository_runs(self):
        script(
            self.repo / ".git" / "hooks" / "pre-commit",
            'echo "plain says no" >&2\nexit 1\n',
        )
        wt = self.worktree()
        r = self.commit(wt, "no", env=self.session)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("plain says no", r.stderr)

    def test_a_hook_that_is_not_executable_is_skipped(self):
        wt = self.worktree()
        script(wt / ".husky" / "pre-commit", "exit 1\n", executable=False)
        self.git("config", "core.hooksPath", ".husky")
        r = self.commit(wt, "ok", env=self.session)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_the_guard_folder_as_hooks_path_does_not_loop(self):
        wt = self.worktree()
        self.git("config", "core.hooksPath", str(self.guard_dir))
        env = {
            k: v for k, v in self.session.items() if not k.startswith("GIT_CONFIG_KEY")
        }
        env["GIT_CONFIG_COUNT"] = "0"
        r = subprocess.run(
            ["git", "commit", "--allow-empty", "-q", "-m", "x"],
            cwd=wt,
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )
        # With the folder named by the repository itself, the hook runs once and stops.
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_an_entry_after_the_guard_entry_does_not_hide_the_repository_hook(self):
        n = int(self.session["GIT_CONFIG_COUNT"])
        env = {
            **self.session,
            "GIT_CONFIG_COUNT": str(n + 1),
            f"GIT_CONFIG_KEY_{n}": "user.name",
            f"GIT_CONFIG_VALUE_{n}": "Later Entry",
        }
        wt = self.worktree()
        script(wt / ".husky" / "pre-commit", 'echo "husky says no" >&2\nexit 1\n')
        self.git("config", "core.hooksPath", ".husky")
        r = self.commit(wt, "no", env=env)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("husky says no", r.stderr)

    def test_existing_git_config_entries_survive(self):
        with mock.patch.dict(
            os.environ,
            {
                "GIT_CONFIG_COUNT": "1",
                "GIT_CONFIG_KEY_0": "user.name",
                "GIT_CONFIG_VALUE_0": "Entry Zero",
            },
        ):
            extra = guard.install(self.root / "guard2", self.repo, WORK)
        self.assertEqual(extra["GIT_CONFIG_COUNT"], "2")
        self.assertEqual(extra["GIT_CONFIG_KEY_1"], "core.hooksPath")
        self.assertEqual(
            extra["GIT_CONFIG_VALUE_1"], str((self.root / "guard2").resolve())
        )
        self.assertNotIn("GIT_CONFIG_KEY_0", extra)
        env = {
            **self.plain,
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": "user.name",
            "GIT_CONFIG_VALUE_0": "Entry Zero",
            **extra,
        }
        self.assertEqual(
            run(self.repo, env, "config", "user.name").stdout.strip(), "Entry Zero"
        )
        r = self.commit(self.repo, "no", env=env)
        self.assertNotEqual(r.returncode, 0)


class Install(Base):
    def test_install_returns_only_the_variables_it_adds(self):
        with mock.patch.dict(os.environ, clear=False):
            os.environ.pop("GIT_CONFIG_COUNT", None)
            got = guard.install(self.root / "fresh" / "nested", self.repo, WORK)
        self.assertEqual(
            set(got),
            {
                "AFK_GUARD_COMMON_DIR",
                "AFK_GUARD_REF",
                "GIT_CONFIG_COUNT",
                "GIT_CONFIG_KEY_0",
                "GIT_CONFIG_VALUE_0",
            },
        )
        self.assertEqual(got["AFK_GUARD_REF"], f"refs/heads/{WORK}")
        self.assertEqual(got["GIT_CONFIG_COUNT"], "1")
        self.assertEqual(got["GIT_CONFIG_KEY_0"], "core.hooksPath")
        self.assertEqual(
            got["AFK_GUARD_COMMON_DIR"], os.path.realpath(self.repo / ".git")
        )

    def test_install_copies_the_hook_under_each_client_name(self):
        names = {p.name for p in self.guard_dir.iterdir()}
        self.assertEqual(names, set(guard.HOOK_NAMES))
        for required in (
            "reference-transaction",
            "pre-push",
            "pre-commit",
            "commit-msg",
        ):
            self.assertIn(required, names)
        for server_side in ("pre-receive", "update", "post-receive"):
            self.assertNotIn(server_side, names)
        for p in self.guard_dir.iterdir():
            self.assertTrue(p.stat().st_mode & stat.S_IXUSR, p.name)

    def test_the_common_dir_of_a_worktree_is_the_main_one(self):
        wt = self.worktree()
        got = guard.install(self.root / "guard3", wt, WORK)
        self.assertEqual(
            got["AFK_GUARD_COMMON_DIR"], os.path.realpath(self.repo / ".git")
        )

    def test_a_repository_without_a_remote_installs_without_url_entries(self):
        self.assertEqual(self.git("remote").stdout.strip(), "")
        self.assertEqual(self.session["GIT_CONFIG_COUNT"], "1")
        self.assertEqual(self.session["GIT_CONFIG_KEY_0"], "core.hooksPath")

    def test_a_count_that_is_not_ascii_digits_raises_guard_error(self):
        with mock.patch.dict(os.environ, {"GIT_CONFIG_COUNT": "\u00b2"}):
            with self.assertRaises(guard.GuardError):
                guard.install(self.root / "guard6", self.repo, WORK)

    def test_install_refuses_an_empty_branch(self):
        with self.assertRaises(guard.GuardError):
            guard.install(self.root / "guard4", self.repo, "")


class Protected(Base):
    def cfg(self) -> afkconfig.Config:
        home = self.root / "home"
        home.mkdir(exist_ok=True)
        return afkconfig.load(self.repo, home)

    def test_the_default_branch_of_origin_is_added(self):
        remote = self.bare_remote()
        self.git("remote", "add", "origin", str(remote))
        self.git("branch", "-m", "main", "trunk")
        self.git("push", "-q", "origin", "trunk")
        self.git("remote", "set-head", "origin", "trunk")
        got = guard.protected_patterns(self.repo, self.cfg())
        self.assertEqual(got, ("main", "master", "develop", "release/*", "trunk"))

    def test_the_default_branch_is_not_added_twice(self):
        remote = self.bare_remote()
        self.git("remote", "add", "origin", str(remote))
        self.git("push", "-q", "origin", "main")
        self.git("remote", "set-head", "origin", "main")
        got = guard.protected_patterns(self.repo, self.cfg())
        self.assertEqual(got, ("main", "master", "develop", "release/*"))

    def test_an_ambiguous_short_name_still_adds_the_default_branch(self):
        remote = self.bare_remote()
        self.git("remote", "add", "origin", str(remote))
        self.git("branch", "-m", "main", "trunk")
        self.git("push", "-q", "origin", "trunk")
        self.git("remote", "set-head", "origin", "trunk")
        self.git(
            "branch", "origin/trunk"
        )  # makes the short name of the remote ref ambiguous
        self.assertEqual(
            self.git(
                "symbolic-ref", "--short", "refs/remotes/origin/HEAD"
            ).stdout.strip(),
            "remotes/origin/trunk",
        )
        got = guard.protected_patterns(self.repo, self.cfg())
        self.assertEqual(got, ("main", "master", "develop", "release/*", "trunk"))

    def test_a_git_that_times_out_or_is_missing_raises(self):
        cfg = self.cfg()
        for err in (subprocess.TimeoutExpired("git", 30), FileNotFoundError("git")):
            with mock.patch.object(guard.subprocess, "run", side_effect=err):
                with self.assertRaises(guard.GuardError):
                    guard.protected_patterns(self.repo, cfg)

    def test_a_folder_that_is_no_repository_raises(self):
        with self.assertRaises(guard.GuardError):
            guard.protected_patterns(self.root / "missing", self.cfg())

    def test_without_origin_head_the_config_stands(self):
        got = guard.protected_patterns(self.repo, self.cfg())
        self.assertEqual(got, self.cfg().protected)


class Altered(Base):
    def test_an_untouched_guard_has_no_altered_hook(self):
        self.assertEqual(guard.altered(self.guard_dir), [])

    def test_a_hook_that_was_edited_removed_or_switched_off_is_named(self):
        with open(self.guard_dir / "post-commit", "a") as fh:
            fh.write("echo more\n")
        (self.guard_dir / "pre-push").unlink()
        (self.guard_dir / "pre-commit").chmod(0o644)
        self.assertEqual(
            guard.altered(self.guard_dir), ["post-commit", "pre-commit", "pre-push"]
        )


class Snapshot(Base):
    def test_matches_is_the_config_matcher(self):
        self.assertIs(guard.matches, afkconfig.matches)
        self.assertTrue(guard.matches("release/1.0", ("release/*",)))

    def test_snapshot_ignores_other_branches(self):
        patterns = ("main", "release/*")
        self.git("branch", "release/1.0")
        before = guard.snapshot(self.repo, patterns)
        self.assertEqual(set(before), {"main", "release/1.0"})
        self.assertEqual(before["main"], self.tip("main"))
        wt = self.worktree(OTHER)
        self.commit(wt, "owner work")
        self.assertEqual(guard.moved(before, guard.snapshot(self.repo, patterns)), [])
        wt2 = self.worktree("release/1.0", name="wt2")
        self.commit(wt2, "release work")
        self.assertEqual(
            guard.moved(before, guard.snapshot(self.repo, patterns)), ["release/1.0"]
        )

    def test_moved_sees_a_new_and_a_deleted_branch(self):
        patterns = ("main", "release/*")
        self.git("branch", "release/1.0")
        before = guard.snapshot(self.repo, patterns)
        self.git("branch", "release/2.0")
        self.git("branch", "-D", "release/1.0")
        self.assertEqual(
            guard.moved(before, guard.snapshot(self.repo, patterns)),
            ["release/1.0", "release/2.0"],
        )

    def test_snapshot_of_no_repository_raises(self):
        with self.assertRaises(guard.GuardError):
            guard.snapshot(self.root / "missing", ("main",))


if __name__ == "__main__":
    unittest.main()
