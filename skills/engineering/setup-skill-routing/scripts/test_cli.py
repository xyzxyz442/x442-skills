#!/usr/bin/env python3
"""Tests for skill-routing.py, run as a subprocess under a fake $HOME.

Run: python3 -I test_cli.py
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CLI = Path(__file__).resolve().parent / "skill-routing.py"

USER_LAYER = {
    "skills": {"x442-*": "off", "x442-repair-*": "user-invocable-only"},
    "memory": {"recall": "claude-mem"},
    "places": [
        {
            "paths": ["~/work/repo"],
            "skills": {
                "x442-*": "on",
                "x442-repair-*": "user-invocable-only",
                "acme-*": "off",
            },
            "plugins": {"acme-plugin@acme": False},
        }
    ],
}


def write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n")


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.home = Path(self._tmp.name).resolve() / "home"
        for name in ("x442-a", "x442-repair-b", "acme-c"):
            (self.home / ".claude" / "skills" / name).mkdir(parents=True)
        self.settings = self.home / ".claude" / "settings.json"
        write_json(
            self.settings,
            {
                "model": "m",
                "permissions": {"allow": []},
                "enabledPlugins": {"acme-plugin@acme": True},
            },
        )
        self.md = self.home / ".claude" / "CLAUDE.md"
        self.md.write_text("# Prefs\n\nKeep this.\n")
        self.repo = self.home / "work" / "repo"
        self.repo.mkdir(parents=True)
        self.local = self.repo / ".claude" / "settings.local.json"
        self.layer = self.home / ".agents" / "skills.json"

    def tearDown(self):
        self._tmp.cleanup()

    def run_cli(
        self, *args: str, cwd: Path | None = None
    ) -> subprocess.CompletedProcess:
        env = {**os.environ, "HOME": str(self.home)}
        return subprocess.run(
            [sys.executable, "-I", str(CLI), *args],
            cwd=cwd or self.home,
            env=env,
            capture_output=True,
            text=True,
        )

    def snapshot(self) -> dict:
        return {
            p: p.read_bytes()
            for p in (self.settings, self.md, self.local, self.layer)
            if p.is_file()
        }

    def synced(self) -> None:
        write_json(self.layer, USER_LAYER)
        proc = self.run_cli("sync")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)


class SyncTests(Base):
    def test_sync_without_layer_exits_1(self):
        proc = self.run_cli("sync")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("run import first", proc.stdout + proc.stderr)

    def test_sync_fresh_then_check_passes(self):
        self.synced()
        user = json.loads(self.settings.read_text())["skillOverrides"]
        self.assertEqual(
            user, {"x442-a": "off", "x442-repair-b": "user-invocable-only"}
        )
        local = json.loads(self.local.read_text())
        self.assertEqual(local["skillOverrides"], {"acme-c": "off", "x442-a": "on"})
        self.assertEqual(local["enabledPlugins"], {"acme-plugin@acme": False})
        self.assertIn("Memory: recall uses claude-mem.", self.md.read_text())
        proc = self.run_cli("check")
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertIn("Summary: ", proc.stdout)
        self.assertIn(" 0 failed", proc.stdout)

    def test_sync_twice_no_change(self):
        self.synced()
        before = self.snapshot()
        proc = self.run_cli("sync")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("no change", proc.stdout)
        self.assertEqual(self.snapshot(), before)

    def test_sync_dry_run_writes_nothing(self):
        write_json(self.layer, USER_LAYER)
        before = self.snapshot()
        proc = self.run_cli("sync", "--dry-run")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("skillOverrides", proc.stdout)
        self.assertEqual(self.snapshot(), before)
        self.assertFalse((self.home / ".agents" / "skills.rendered.json").exists())

    def test_sync_keeps_unowned(self):
        self.synced()
        data = json.loads(self.settings.read_text())
        self.assertEqual(data["model"], "m")
        self.assertEqual(data["permissions"], {"allow": []})
        self.assertEqual(data["enabledPlugins"], {"acme-plugin@acme": True})
        self.assertTrue(self.md.read_text().startswith("# Prefs\n\nKeep this.\n"))

    def test_first_sync_into_empty_targets_is_not_drift(self):
        write_json(self.layer, USER_LAYER)
        self.assertFalse(self.local.exists())
        self.assertEqual(self.run_cli("sync").returncode, 0)

    def test_hand_edit_fails_check_and_blocks_sync(self):
        self.synced()
        data = json.loads(self.settings.read_text())
        data["skillOverrides"]["acme-c"] = "off"
        write_json(self.settings, data)
        proc = self.run_cli("check")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("[FAIL] user.skillOverrides", proc.stdout)
        self.assertIn("hand edit", proc.stdout)
        proc = self.run_cli("sync")
        self.assertEqual(proc.returncode, 2)
        self.assertIn(str(self.settings), proc.stdout)
        self.assertEqual(self.run_cli("sync", "--discard").returncode, 0)
        self.assertEqual(self.run_cli("check").returncode, 0)

    def test_layer_edit_is_stale_not_hand_edit(self):
        self.synced()
        layer = json.loads(self.layer.read_text())
        layer["skills"]["acme-c"] = "name-only"
        write_json(self.layer, layer)
        proc = self.run_cli("check")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("stale, run sync", proc.stdout)
        self.assertNotIn("hand edit", proc.stdout)

    def test_sync_bad_layer_writes_nothing(self):
        bad = json.loads(json.dumps(USER_LAYER))
        bad["places"][0]["plugins"] = {"acme-plugin@acme": True}
        write_json(self.layer, bad)
        before = self.snapshot()
        proc = self.run_cli("sync")
        self.assertEqual(proc.returncode, 1)
        self.assertIn(str(self.layer), proc.stdout + proc.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_sync_bad_settings_json_writes_nothing(self):
        write_json(self.layer, USER_LAYER)
        self.local.parent.mkdir(parents=True)
        self.local.write_text("{oops")
        before = self.snapshot()
        proc = self.run_cli("sync")
        self.assertEqual(proc.returncode, 1)
        self.assertIn(str(self.local), proc.stdout + proc.stderr)
        self.assertEqual(self.snapshot(), before)

    @unittest.skipIf(os.geteuid() == 0, "root ignores the read-only folder")
    def test_sync_unwritable_target_exits_1_cleanly(self):
        write_json(self.layer, USER_LAYER)
        (self.repo / ".claude").mkdir()
        (self.repo / ".claude").chmod(0o555)
        try:
            proc = self.run_cli("sync")
        finally:
            (self.repo / ".claude").chmod(0o755)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("error:", proc.stdout)
        self.assertNotIn("Traceback", proc.stderr)

    def test_sync_drift_in_place_blocks_user_write(self):
        self.synced()
        data = json.loads(self.local.read_text())
        data["skillOverrides"]["acme-c"] = "on"
        write_json(self.local, data)
        layer = json.loads(self.layer.read_text())
        layer["skills"]["acme-c"] = "name-only"
        write_json(self.layer, layer)
        before = self.settings.read_bytes()
        proc = self.run_cli("sync")
        self.assertEqual(proc.returncode, 2)
        self.assertIn(str(self.local), proc.stdout)
        self.assertEqual(self.settings.read_bytes(), before)

    def test_removed_place_clears_its_keys(self):
        self.synced()
        layer = json.loads(self.layer.read_text())
        layer["places"] = []
        write_json(self.layer, layer)
        self.assertEqual(self.run_cli("sync").returncode, 0)
        local = json.loads(self.local.read_text())
        self.assertNotIn("skillOverrides", local)
        self.assertNotIn("enabledPlugins", local)
        self.assertEqual(self.run_cli("check").returncode, 0)

    def test_memory_removed_clears_block(self):
        self.synced()
        layer = json.loads(self.layer.read_text())
        del layer["memory"]
        write_json(self.layer, layer)
        self.assertEqual(self.run_cli("sync").returncode, 0)
        self.assertEqual(self.md.read_text(), "# Prefs\n\nKeep this.\n")

    def test_missing_place_warns(self):
        layer = json.loads(json.dumps(USER_LAYER))
        layer["places"][0]["paths"].append("~/work/gone")
        write_json(self.layer, layer)
        proc = self.run_cli("sync")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("work/gone", proc.stdout)
        self.assertIn("[warn] place.missing", self.run_cli("check").stdout)


class ImportTests(Base):
    def test_import_drops_plugin_keys(self):
        data = json.loads(self.settings.read_text())
        data["skillOverrides"] = {"acme-c": "off", "design:x": "off"}
        write_json(self.settings, data)
        proc = self.run_cli("import")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("design:x", proc.stdout)
        self.assertEqual(
            json.loads(self.layer.read_text())["skills"], {"acme-c": "off"}
        )
        self.assertEqual(self.run_cli("sync").returncode, 0)
        user = json.loads(self.settings.read_text())["skillOverrides"]
        self.assertEqual(user, {"acme-c": "off"})

    def test_import_reports_conflicting_value(self):
        write_json(self.layer, {"skills": {"x442-a": "off"}})
        data = json.loads(self.settings.read_text())
        data["skillOverrides"] = {"x442-a": "name-only"}
        write_json(self.settings, data)
        proc = self.run_cli("import")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("kept layer value off for x442-a", proc.stdout)
        self.assertIn("name-only", proc.stdout)

    def test_import_keeps_existing_layer_keys(self):
        write_json(self.layer, {"skills": {"acme-c": "name-only"}})
        data = json.loads(self.settings.read_text())
        data["skillOverrides"] = {"acme-c": "off", "x442-a": "off"}
        write_json(self.settings, data)
        self.assertEqual(self.run_cli("import").returncode, 0)
        skills = json.loads(self.layer.read_text())["skills"]
        self.assertEqual(skills, {"acme-c": "name-only", "x442-a": "off"})

    def test_import_repo_into_place(self):
        write_json(self.layer, {"skills": {"x442-*": "off"}})
        write_json(self.local, {"skillOverrides": {"acme-c": "off"}, "permissions": {}})
        proc = self.run_cli("import", "--repo", str(self.repo), "--place")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        places = json.loads(self.layer.read_text())["places"]
        self.assertEqual(
            places, [{"paths": ["~/work/repo"], "skills": {"acme-c": "off"}}]
        )
        self.assertEqual(self.run_cli("sync").returncode, 0)

    def test_import_repo_into_repo_layer(self):
        write_json(self.layer, {})
        write_json(self.local, {"skillOverrides": {"acme-c": "off"}})
        self.assertEqual(self.run_cli("import", "--repo", str(self.repo)).returncode, 0)
        repo_layer = json.loads((self.repo / ".agents" / "skills.json").read_text())
        self.assertEqual(repo_layer, {"skills": {"acme-c": "off"}})


class CheckTests(Base):
    def test_check_without_layer_skips(self):
        proc = self.run_cli("check")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("[skip] layer.none", proc.stdout)

    def test_check_warns_when_local_settings_not_ignored(self):
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        self.synced()
        self.assertIn("[warn] repo.local_ignored", self.run_cli("check").stdout)
        (self.repo / ".gitignore").write_text(".claude/settings.local.json\n")
        self.assertNotIn("repo.local_ignored", self.run_cli("check").stdout)

    def test_check_warns_on_uninstalled_exact_name(self):
        write_json(self.layer, {"skills": {"gone-skill": "off"}})
        self.assertEqual(self.run_cli("sync").returncode, 0)
        proc = self.run_cli("check")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("[warn] skill.not_installed", proc.stdout)
        self.assertIn("gone-skill", proc.stdout)

    def test_check_from_repo_covers_current_repo(self):
        write_json(self.layer, {})
        write_json(self.repo / ".agents" / "skills.json", {"skills": {"acme-c": "off"}})
        self.assertEqual(self.run_cli("sync", cwd=self.repo).returncode, 0)
        self.assertEqual(
            json.loads(self.local.read_text())["skillOverrides"], {"acme-c": "off"}
        )
        self.assertIn(
            "[PASS] repo.skillOverrides", self.run_cli("check", cwd=self.repo).stdout
        )


if __name__ == "__main__":
    unittest.main()
