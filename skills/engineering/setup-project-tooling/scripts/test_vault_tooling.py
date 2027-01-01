#!/usr/bin/env python3
"""Tests for vault-tooling.py — the vault mode of setup-project-tooling.

Each test builds a scratch vault and a scratch HOME. Run: python3 -I test_vault_tooling.py
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "vault-tooling.py"
ASSETS = HERE.parent / "assets"
GUARD = HERE.parents[1] / "setup-secret-guard/scripts/payload"
REST = ".obsidian/plugins/obsidian-local-rest-api/data.json"
GIT_PLUGIN = ".obsidian/plugins/obsidian-git/data.json"
# Built at run time, so that this file holds no text that looks like a key.
KEY = json.dumps({"apiKey": "".join(f"{n:x}" * 3 for n in range(1, 16)) + "9f3c7"})


class VaultCase(unittest.TestCase):
    folder = "my vault"  # a space on purpose

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.root = self.tmp / self.folder
        self.root.mkdir()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(HOME=str(self.home), GIT_CONFIG_NOSYSTEM="1")
        self.env.pop("XDG_CONFIG_HOME", None)
        self.env.pop("CLAUDE_PROJECT_DIR", None)

    def write(self, rel: str, text: str) -> Path:
        f = self.root / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
        return f

    def read(self, rel: str) -> str:
        return (self.root / rel).read_text(encoding="utf-8")

    def json(self, rel: str):
        return json.loads(self.read(rel))

    def git(self, *args: str) -> str:
        r = subprocess.run(
            ["git", *args], cwd=self.root, env=self.env, capture_output=True, text=True
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def vault(self) -> None:
        """What `claude-obsidian init` leaves, in a new repo."""
        self.git("init", "-q")
        self.write(".claude-obsidian.json", '{"role": "vault", "vault": "."}\n')
        self.write(".gitignore", ".vault-meta/\n.obsidian/workspace*.json\n.trash/\n")
        self.write(
            ".obsidian/app.json", '{\n  "userIgnoreFilters": [\n    ".raw/"\n  ]\n}\n'
        )
        self.write(
            ".obsidian/appearance.json",
            '{\n  "enabledCssSnippets": [\n    "vault-colors"\n  ]\n}\n',
        )
        self.write("wiki/index.md", "# Index\n")

    def scanner(self) -> None:
        for name, where in (("secret-scan", "bin"), ("secret_redact.py", "scripts")):
            folder = self.home / ".claude" / where
            folder.mkdir(parents=True, exist_ok=True)
            shutil.copy2(GUARD / name, folder / name)

    def run_it(
        self, *args: str, path: Path | None = None
    ) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-I", str(SCRIPT), str(path or self.root), *args],
            cwd=self.tmp,
            env=self.env,
            capture_output=True,
            text=True,
        )

    def apply(self) -> str:
        r = self.run_it("--apply")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout

    def tree(self) -> dict:
        return {
            str(f.relative_to(self.root)): (f.read_bytes(), f.stat().st_mode)
            for f in self.root.rglob("*")
            if f.is_file() and ".git/" not in str(f)
        }

    def refused(self, *words: str, path: Path | None = None, code: int = 1) -> str:
        """Both modes refuse, and neither writes."""
        before = self.tree()
        for args in ((), ("--apply",)):
            r = self.run_it(*args, path=path)
            said = r.stdout + r.stderr
            self.assertEqual(r.returncode, code, said)
            for word in words:
                self.assertIn(word, said)
        self.assertEqual(self.tree(), before)
        return said


class NewVault(VaultCase):
    def setUp(self):
        super().setUp()
        self.vault()

    def test_the_plan_writes_nothing(self):
        before = self.tree()
        r = self.run_it()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("create .tooling/package.json", r.stdout)
        self.assertIn("update .gitignore", r.stdout)
        self.assertEqual(self.tree(), before)

    def test_commit_linting_is_in_the_hidden_folder(self):
        self.apply()
        self.assertEqual(
            self.read(".tooling/commitlint.config.mjs"),
            (ASSETS / "commitlint.config.mjs").read_text(encoding="utf-8"),
        )
        self.assertIn("install:dev", self.json(".tooling/package.json")["scripts"])
        self.assertTrue(os.access(self.root / ".husky/commit-msg", os.X_OK))
        self.assertFalse((self.root / "package.json").exists())

    def test_a_second_run_changes_nothing(self):
        for name in ("AGENTS.md", "CLAUDE.md"):
            self.write(name, "# x\n")
        self.write(GIT_PLUGIN, '{"commitMessage": "vault backup: {{date}}"}')
        self.scanner()
        self.apply()
        before = self.tree()
        said = self.apply()
        self.assertEqual(self.tree(), before)
        self.assertNotIn("create ", said)
        self.assertNotIn("update ", said)

    def test_git_ignores_and_attributes(self):
        self.apply()
        ignored = [
            REST,
            ".tooling/node_modules/x",
            ".husky/_/x",
            ".env",
            ".DS_Store",
            ".vault-meta/x",
        ]
        self.assertEqual(
            self.git("check-ignore", "--no-index", *ignored).splitlines(), ignored
        )
        lines = self.read(".gitignore").splitlines()
        self.assertNotIn(
            ".obsidian/workspace.json", lines
        )  # `workspace*.json` covers it
        attrs = self.git("check-attr", "text", "eol", "--", ".raw/a.txt", "wiki/a.md")
        self.assertIn(".raw/a.txt: text: unset", attrs)
        self.assertIn("wiki/a.md: eol: lf", attrs)

    def test_files_that_hold_a_credential_by_name_are_ignored(self):
        self.write(".gitignore", "*.key\n")
        self.apply()
        names = [".mcp.json", ".env.local", ".git-credentials"]
        names += ["ca.pem", "ca.key", "ca.p12", "ca.pfx"]
        names += ["id_rsa", "id_ed25519", "id_ecdsa", "id_dsa"]
        names += ["inbox/ca.pem"]
        said = self.git("check-ignore", "--no-index", *names).splitlines()
        self.assertEqual(said, names)
        self.assertEqual(self.read(".gitignore").splitlines().count("*.key"), 1)
        self.assertIn("The vault has all of its tooling", self.apply())

    def test_a_last_line_without_a_line_end_stays_whole(self):
        self.write(".gitignore", "drafts/")
        self.write(".gitattributes", "*.md text eol=lf")
        self.apply()
        self.assertEqual(self.read(".gitignore").splitlines()[0], "drafts/")
        self.assertEqual(
            self.read(".gitattributes").splitlines()[0], "*.md text eol=lf"
        )
        self.assertIn(".raw/** -text", self.read(".gitattributes").splitlines())

    def test_a_rule_in_the_users_own_git_config_does_not_count(self):
        mine = self.home / ".gitignore"
        mine.write_text(".DS_Store\n", encoding="utf-8")
        self.git("config", "core.excludesFile", str(mine))
        self.apply()
        self.assertIn(".DS_Store", self.read(".gitignore").splitlines())

    def test_agent_files_are_hidden_in_obsidian(self):
        for name in ("AGENTS.md", "CLAUDE.md", "README.md"):
            self.write(name, "# x\n")
        self.apply()
        self.assertEqual(
            self.json(".obsidian/app.json")["userIgnoreFilters"],
            [".raw/", "AGENTS.md", "CLAUDE.md"],
        )
        css = self.read(".obsidian/snippets/hide-project-files.css")
        self.assertIn('[data-path="CLAUDE.md"]', css)
        self.assertNotIn("README.md", css)
        self.assertEqual(
            self.json(".obsidian/appearance.json")["enabledCssSnippets"],
            ["vault-colors", "hide-project-files"],
        )

    def test_without_agent_files_no_snippet_is_added(self):
        self.apply()
        self.assertFalse(
            (self.root / ".obsidian/snippets/hide-project-files.css").exists()
        )
        self.assertEqual(
            self.json(".obsidian/appearance.json")["enabledCssSnippets"],
            ["vault-colors"],
        )

    def test_a_symlink_to_the_vault_works(self):
        link = self.tmp / "link"
        link.symlink_to(self.root)
        self.assertEqual(self.run_it("--apply", path=link).returncode, 0)
        self.assertTrue((self.root / ".husky/commit-msg").exists())


class ExistingFiles(VaultCase):
    def setUp(self):
        super().setUp()
        self.vault()

    def test_the_commit_rules_of_the_vault_stay(self):
        self.write(".tooling/commitlint.config.mjs", "export default {};\n")
        self.assertIn("keep   .tooling/commitlint.config.mjs", self.apply())
        self.assertEqual(
            self.read(".tooling/commitlint.config.mjs"), "export default {};\n"
        )

    def test_a_package_file_gets_only_what_it_lacks(self):
        self.write(
            ".tooling/package.json",
            '{"name": "acme", "devDependencies": {"@commitlint/cli": "^20.0.0", "x": "1"}}',
        )
        self.apply()
        got = self.json(".tooling/package.json")
        self.assertEqual(got["name"], "acme")
        self.assertEqual(got["devDependencies"]["@commitlint/cli"], "^20.0.0")
        self.assertEqual(got["devDependencies"]["x"], "1")
        self.assertIn("@commitlint/config-conventional", got["devDependencies"])
        self.assertIn("install:dev", got["scripts"])

    def test_a_hook_of_someone_else_stays(self):
        self.write(".husky/commit-msg", "#!/bin/sh\necho mine\n")
        self.assertIn("keep   .husky/commit-msg", self.apply())
        self.assertEqual(self.read(".husky/commit-msg"), "#!/bin/sh\necho mine\n")

    def test_our_older_hooks_are_replaced(self):
        shipped = (ASSETS / "vault/commit-msg").read_text(encoding="utf-8")
        lines = shipped.splitlines(keepends=True)
        stamp = next(x for x in lines if "x442-payload-version" in x)
        older = {
            "an old stamp": shipped.replace(
                stamp, "# x442-payload-version: setup-project-tooling 1\n# old\n"
            ),
            "no stamp yet": shipped.replace(stamp, ""),
            "the hook for code": '#!/bin/sh\n\nscripts/husky.sh commit-msg "$@"\n',
        }
        for name, text in older.items():
            with self.subTest(name):
                self.write(".husky/commit-msg", text)
                self.assertIn("update .husky/commit-msg", self.apply())
                self.assertEqual(self.read(".husky/commit-msg"), shipped)

    def test_a_backup_message_that_commitlint_refuses_is_replaced(self):
        self.scanner()
        self.write(
            GIT_PLUGIN,
            '{"commitMessage": "docs: my notes {{date}}", "autoCommitMessage": "vault backup: {{date}}", "autoSaveInterval": 7}',
        )
        self.apply()
        got = self.json(GIT_PLUGIN)
        self.assertEqual(got["commitMessage"], "docs: my notes {{date}}")
        self.assertEqual(got["autoCommitMessage"], "chore: vault backup {{date}}")
        self.assertEqual(got["autoSaveInterval"], 7)

    def test_the_message_that_the_plugin_uses_by_default_is_replaced(self):
        self.scanner()
        self.write(GIT_PLUGIN, '{"autoSaveInterval": 1}')
        self.apply()
        self.assertEqual(
            self.json(GIT_PLUGIN)["autoCommitMessage"], "chore: vault backup {{date}}"
        )

    def test_no_plugin_is_added(self):
        self.apply()
        self.assertFalse((self.root / ".obsidian/plugins").exists())

    def test_tools_for_code_are_listed_and_stay(self):
        self.write("package.json", "{}")
        self.write(".prettierrc", "{}")
        self.write(".husky/pre-commit", "x")
        said = self.apply()
        for rel in ("package.json", ".prettierrc", ".husky/pre-commit"):
            self.assertIn(f"extra  {rel}", said)
            self.assertTrue((self.root / rel).exists())


class Keys(VaultCase):
    OTHER = ".obsidian/plugins/acme-sync/data.json"

    def setUp(self):
        super().setUp()
        self.vault()
        self.scanner()

    def test_a_key_that_git_would_commit_stops_the_run(self):
        self.write(self.OTHER, KEY)
        said = self.refused("stop   " + self.OTHER)
        self.assertNotIn(json.loads(KEY)["apiKey"], said)

    def test_a_key_that_git_already_tracks_stops_the_run(self):
        self.write(REST, KEY)
        self.git("add", "-f", REST)
        self.refused("stop   " + REST, "tracks")

    def test_an_ignored_key_is_fine(self):
        self.write(REST, KEY)  # the new ignore rules name this file
        self.write(self.OTHER, KEY)
        self.write(".gitignore", ".obsidian/plugins/acme-sync/data.json\n")
        self.apply()
        self.assertNotIn("data.json", self.git("status", "--porcelain", "-uall"))

    def test_settings_that_only_look_like_keys_do_not_stop(self):
        harmless = {
            "allowPinchZoom": False,
            "maxResponseTokens": 0,
            "apiKey": "",
            "models": [{"apiKey": ""}],
            "lineAuthor": {"authorDisplay": "initials and full name"},
        }
        self.write(self.OTHER, json.dumps(harmless))
        self.apply()
        # A real key beside them still stops, at any depth, as does a password of eight letters.
        for real in (
            json.loads(KEY),
            {"password": "hunter2x"},
            {"authorToken": "hunter2x"},
        ):
            with self.subTest(list(real)):
                self.write(self.OTHER, json.dumps({**harmless, "models": [real]}))
                self.refused("stop   " + self.OTHER)

    def test_settings_that_are_not_json_are_still_checked(self):
        self.write(self.OTHER, "// a comment\n" + KEY)
        self.refused("stop   " + self.OTHER)

    def test_without_a_scanner_the_settings_are_not_trusted(self):
        (self.home / ".claude").rename(self.home / "gone")
        self.write(self.OTHER, "{}")
        ran = self.tmp / "ran"
        planted = self.write(
            ".claude/bin/secret-scan", f"#!/bin/sh\ntouch '{ran}'\nexit 1\n"
        )
        planted.chmod(0o755)
        self.refused("stop   " + self.OTHER, "setup-secret-guard")
        self.assertFalse(ran.exists(), "a scanner inside the vault must not run")


class Refusals(VaultCase):
    def test_broken_json_stops_before_the_first_write(self):
        self.vault()
        for rel in (".obsidian/app.json", ".tooling/package.json"):
            with self.subTest(rel):
                old = self.read(rel) if (self.root / rel).exists() else "{}"
                self.write(rel, "{ // a comment\n}")
                self.write("AGENTS.md", "# x\n")
                self.refused("stop   " + rel)
                self.write(rel, old)

    def test_json_of_another_shape_stops(self):
        self.vault()
        self.write("AGENTS.md", "# x\n")
        self.write(".obsidian/app.json", '{"userIgnoreFilters": "AGENTS.md"}')
        self.refused("stop   .obsidian/app.json")

    def test_a_file_that_leads_out_of_the_vault_stops(self):
        self.vault()
        (self.tmp / "shared").mkdir()
        (self.root / ".husky").symlink_to(self.tmp / "shared")
        self.refused("stop   .husky/commit-msg")
        self.assertEqual(list((self.tmp / "shared").iterdir()), [])

    def test_a_code_repo_is_not_a_vault(self):
        self.git("init", "-q")
        self.write(".obsidian/app.json", "{}")
        self.write("package.json", "{}")
        self.refused("not a vault", code=3)

    def test_a_code_repo_that_points_to_a_vault_is_not_a_vault(self):
        self.git("init", "-q")
        self.write(".claude-obsidian.json", '{"vault": "../acme-notes"}')
        self.refused("not a vault", code=3)

    def test_a_vault_inside_another_repo(self):
        self.vault()
        inner = self.root / "docs"
        (inner / ".obsidian").mkdir(parents=True)
        self.refused("inside the repo", path=inner, code=3)

    def test_a_plain_obsidian_folder_is_a_vault(self):
        self.git("init", "-q")
        self.write(".obsidian/app.json", "{}")
        self.apply()

    def test_a_new_folder_gets_a_plan_only(self):
        new = self.tmp / "new"
        r = self.run_it(path=new)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("create .husky/commit-msg", r.stdout)
        self.assertEqual(self.run_it("--apply", path=new).returncode, 3)
        self.assertFalse(new.exists())

    def test_usage(self):
        r = subprocess.run(
            [sys.executable, "-I", str(SCRIPT)], capture_output=True, text=True
        )
        self.assertEqual(r.returncode, 2)


class Hook(VaultCase):
    """The hook, with a stand-in for commitlint that accepts `docs: ok` only."""

    def setUp(self):
        super().setUp()
        self.vault()
        self.apply()
        self.git("config", "core.hooksPath", ".husky")
        self.git("config", "user.name", "a")
        self.git("config", "user.email", "a@example.com")
        self.git("add", "-A")

    def commit(self, message: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["git", "commit", "-qm", message],
            cwd=self.root,
            env=self.env,
            capture_output=True,
            text=True,
        )

    def test_without_an_install_each_commit_is_refused_with_the_command(self):
        r = self.commit("docs: ok")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("pnpm --dir .tooling run install:dev", r.stderr)

    def test_the_message_reaches_commitlint(self):
        tool = self.root / ".tooling/node_modules/.bin/commitlint"
        tool.parent.mkdir(parents=True)
        tool.write_text(
            '#!/bin/sh\n[ "$1" = --edit ] && [ "$(head -1 "$2")" = "docs: ok" ]\n'
        )
        tool.chmod(0o755)
        self.assertNotEqual(self.commit("bad").returncode, 0)
        r = self.commit("docs: ok")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_the_stamp_is_the_version_of_the_skill(self):
        stamp = (HERE / "payload.version").read_text(encoding="utf-8").strip()
        self.assertIn(
            f"# x442-payload-version: {stamp}\n", self.read(".husky/commit-msg")
        )


if __name__ == "__main__":
    unittest.main()
