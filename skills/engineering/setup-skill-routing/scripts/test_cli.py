#!/usr/bin/env python3
"""Tests for skill-routing.py, run as a subprocess under a fake $HOME.

Run: python3 -I test_cli.py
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


def _old_python() -> "str | None":
    """A Python 3.9 interpreter, the oldest one the CLI supports, or None."""
    for cand in ("/usr/bin/python3", shutil.which("python3.9")):
        if not cand or not Path(cand).is_file():
            continue
        out = subprocess.run(
            [cand, "-I", "-c", "import sys; print(sys.version_info[:2] == (3, 9))"],
            capture_output=True,
            text=True,
        )
        if out.stdout.strip() == "True":
            return cand
    return None


class ReviewMinorTests(Base):
    """Small findings from the routing map v1 review (handoff routing-map-v1-minors)."""

    def assert_clean_error(self, proc: subprocess.CompletedProcess, path: Path) -> None:
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn(str(path), proc.stdout)
        self.assertNotIn("Traceback", proc.stderr)

    def test_bad_record_names_the_file(self):
        write_json(self.layer, USER_LAYER)
        write_json(self.local, {"skillOverrides": {"acme-c": "off"}})
        record = self.home / ".agents" / "skills.rendered.json"
        record.write_text("{not json")
        for cmd in (("sync",), ("check",), ("import", "--repo", str(self.repo))):
            self.assert_clean_error(self.run_cli(*cmd), record)

    @unittest.skipUnless(_old_python(), "no Python 3.9 on this machine")
    def test_cli_runs_on_python_3_9(self):
        write_json(self.layer, USER_LAYER)
        env = {**os.environ, "HOME": str(self.home)}
        for cmd in ("sync", "check"):
            proc = subprocess.run(
                [_old_python(), "-I", str(CLI), cmd],
                cwd=self.home,
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_import_with_no_entries_creates_no_layer(self):
        self.assertEqual(self.run_cli("import").returncode, 0)
        self.assertFalse(self.layer.exists())
        self.assertEqual(self.run_cli("import", "--repo", str(self.repo)).returncode, 0)
        self.assertFalse((self.repo / ".agents" / "skills.json").exists())

    def test_import_place_with_no_entries_leaves_layer(self):
        write_json(self.layer, {"skills": {"x442-*": "off"}})
        before = self.layer.read_bytes()
        proc = self.run_cli("import", "--repo", str(self.repo), "--place")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.layer.read_bytes(), before)

    def test_import_refuses_a_layer_that_is_not_an_object(self):
        data = json.loads(self.settings.read_text())
        data["skillOverrides"] = {"acme-c": "off"}
        write_json(self.settings, data)
        write_json(self.local, {"skillOverrides": {"acme-c": "off"}})
        place = ("import", "--repo", str(self.repo), "--place")
        for bad, cmd in (
            ([], ("import",)),
            ({"skills": []}, ("import",)),
            ({"places": {}}, place),
            ({"places": [{"paths": ["~/work/repo"], "plugins": []}]}, place),
        ):
            write_json(self.layer, bad)
            before = self.layer.read_bytes()
            self.assert_clean_error(self.run_cli(*cmd), self.layer)
            self.assertEqual(self.layer.read_bytes(), before)

    def test_import_repo_into_place_keeps_local_plugins(self):
        write_json(self.layer, {})
        write_json(
            self.local,
            {
                "skillOverrides": {"acme-c": "off"},
                "enabledPlugins": {"acme-plugin@acme": False, "other@m": True},
            },
        )
        proc = self.run_cli("import", "--repo", str(self.repo), "--place")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("other@m", proc.stdout)
        places = json.loads(self.layer.read_text())["places"]
        self.assertEqual(
            places,
            [
                {
                    "paths": ["~/work/repo"],
                    "skills": {"acme-c": "off"},
                    "plugins": {"acme-plugin@acme": False},
                }
            ],
        )
        proc = self.run_cli("sync")
        self.assertEqual(proc.returncode, 0, proc.stdout)
        local = json.loads(self.local.read_text())
        self.assertEqual(local["enabledPlugins"], {"acme-plugin@acme": False})

    def test_import_repo_layer_keeps_local_plugins(self):
        write_json(self.layer, {})
        write_json(self.local, {"enabledPlugins": {"acme-plugin@acme": False}})
        proc = self.run_cli("import", "--repo", str(self.repo))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        repo_layer = json.loads((self.repo / ".agents" / "skills.json").read_text())
        self.assertEqual(repo_layer, {"plugins": {"acme-plugin@acme": False}})
        self.assertEqual(self.run_cli("sync", cwd=self.repo).returncode, 0)

    def test_check_counts_place_project_skills(self):
        (self.repo / ".claude" / "skills" / "proj-skill").mkdir(parents=True)
        layer = json.loads(json.dumps(USER_LAYER))
        layer["places"][0]["skills"].update({"proj-skill": "off", "gone-skill": "off"})
        write_json(self.layer, layer)
        self.assertEqual(self.run_cli("sync").returncode, 0)
        warn = [
            line
            for line in self.run_cli("check").stdout.splitlines()
            if "skill.not_installed" in line
        ]
        self.assertEqual(len(warn), 1, warn)
        self.assertIn("gone-skill", warn[0])
        self.assertNotIn("proj-skill", warn[0])


PACK_LAYER = {
    **USER_LAYER,
    "packs": {"acme": {"skills": ["acme-*"]}},
    "places": [{**USER_LAYER["places"][0], "packs": {"acme": ["src/**/*.acme"]}}],
}


class PackBase(Base):
    def setUp(self):
        super().setUp()
        skill = self.home / ".claude" / "skills" / "acme-c" / "SKILL.md"
        skill.write_text("---\nname: acme-c\ndescription: Use for acme files\n---\n")
        self.pointer = self.repo / ".claude" / "skills" / "pack-acme" / "SKILL.md"
        self.record = self.home / ".agents" / "skills.rendered.json"

    def env(self) -> dict:
        # No $XDG_CONFIG_HOME: git reads its git/ignore even without a global config.
        return {
            **{k: v for k, v in os.environ.items() if k != "XDG_CONFIG_HOME"},
            "HOME": str(self.home),
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
        }

    def run_cli(self, *args: str, cwd: Path | None = None):
        return subprocess.run(
            [sys.executable, "-I", str(CLI), *args],
            cwd=cwd or self.home,
            env=self.env(),
            capture_output=True,
            text=True,
        )

    def git_repo(self, ignore_pack: bool) -> None:
        subprocess.run(
            ["git", "init", "-q", str(self.repo)], check=True, env=self.env()
        )
        lines = [".claude/settings.local.json"] + (
            [".claude/skills/pack-*/"] if ignore_pack else []
        )
        (self.repo / ".gitignore").write_text("\n".join(lines) + "\n")

    def layer_with(self, **place_packs) -> None:
        data = json.loads(json.dumps(PACK_LAYER))
        data["places"][0]["packs"] = place_packs
        write_json(self.layer, data)

    def pack_synced(self) -> None:
        write_json(self.layer, PACK_LAYER)
        proc = self.run_cli("sync")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertTrue(self.pointer.is_file(), proc.stdout)


class PackSyncTests(PackBase):
    def test_sync_writes_pointer_outside_git(self):
        self.pack_synced()
        text = self.pointer.read_text()
        self.assertIn("name: pack-acme\n", text)
        self.assertIn('  - "src/**/*.acme"\n', text)
        self.assertIn("| Use for acme files |", text)

    def test_sync_twice_no_change_with_pointer(self):
        self.pack_synced()
        before = self.pointer.read_bytes()
        proc = self.run_cli("sync")
        self.assertIn("no change", proc.stdout)
        self.assertEqual(self.pointer.read_bytes(), before)

    def test_guard_refuses_unignored_pointer(self):
        self.git_repo(ignore_pack=False)
        write_json(self.layer, PACK_LAYER)
        before = self.snapshot()
        proc = self.run_cli("sync")
        self.assertEqual(proc.returncode, 1, proc.stdout)
        self.assertIn(str(self.pointer), proc.stdout)
        self.assertIn(".claude/skills/pack-*/", proc.stdout)
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(self.pointer.exists())
        self.assertFalse(self.record.exists())

    def test_guard_dry_run_refuses_too(self):
        self.git_repo(ignore_pack=False)
        write_json(self.layer, PACK_LAYER)
        proc = self.run_cli("sync", "--dry-run")
        self.assertEqual(proc.returncode, 1, proc.stdout)
        self.assertIn(".claude/skills/pack-*/", proc.stdout)

    def test_guard_passes_ignored_pointer(self):
        self.git_repo(ignore_pack=True)
        self.pack_synced()
        self.assertTrue(self.pointer.is_file())

    def test_pack_turned_off_removes_pointer(self):
        self.pack_synced()
        self.layer_with(acme=False)
        proc = self.run_cli("sync")
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertFalse(self.pointer.exists())
        self.assertFalse(self.pointer.parent.exists())
        self.assertNotIn("pack-acme", self.record.read_text())

    def test_pointer_hand_edit_blocks_sync(self):
        self.pack_synced()
        self.pointer.write_text(self.pointer.read_text() + "mine\n")
        self.layer_with(acme=["*.acme"])
        proc = self.run_cli("sync")
        self.assertEqual(proc.returncode, 2, proc.stdout)
        self.assertIn("drift:", proc.stdout)
        self.assertIn("mine", self.pointer.read_text())

    def test_pointer_drift_message_names_the_map(self):
        self.pack_synced()
        self.pointer.write_text(self.pointer.read_text() + "mine\n")
        proc = self.run_cli("sync")
        self.assertEqual(proc.returncode, 2, proc.stdout)
        self.assertIn("move the edit into ~/.agents/skills.json", proc.stdout)
        self.assertIn("--discard", proc.stdout)

    def test_pointer_removal_prints_removed(self):
        self.pack_synced()
        self.layer_with(acme=False)
        proc = self.run_cli("sync", "--dry-run")
        self.assertIn(f"would remove {self.pointer}", proc.stdout)
        proc = self.run_cli("sync")
        self.assertIn(f"removed {self.pointer}", proc.stdout)
        self.assertNotIn("wrote", proc.stdout)

    def test_unrecorded_pointer_is_drift(self):
        self.pointer.parent.mkdir(parents=True)
        self.pointer.write_text("hand written\n")
        write_json(self.layer, PACK_LAYER)
        proc = self.run_cli("sync")
        self.assertEqual(proc.returncode, 2, proc.stdout)
        self.assertEqual(self.pointer.read_text(), "hand written\n")

    def test_edited_unresolved_pointer_is_drift_until_discard(self):
        self.pack_synced()
        self.pointer.write_text("edited\n")
        self.layer_with(acme=False)
        proc = self.run_cli("sync")
        self.assertEqual(proc.returncode, 2, proc.stdout)
        self.assertTrue(self.pointer.exists())
        proc = self.run_cli("sync", "--discard")
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertFalse(self.pointer.exists())

    def test_removed_repo_folder_does_not_crash(self):
        self.pack_synced()
        self.repo.rename(self.home / "work" / "moved")
        data = json.loads(json.dumps(PACK_LAYER))
        data["places"] = []
        write_json(self.layer, data)
        proc = self.run_cli("sync")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertNotIn("pack-acme", self.record.read_text())

    def test_deleted_pointer_is_rewritten_not_drift(self):
        self.pack_synced()
        before = self.pointer.read_text()
        self.pointer.unlink()
        proc = self.run_cli("check")
        self.assertIn(f"[FAIL] repo.pack {self.pointer}: stale, run sync", proc.stdout)
        proc = self.run_cli("sync")
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertEqual(self.pointer.read_text(), before)

    def test_sync_prints_pack_warnings(self):
        self.layer_with(nope=["*.x"])
        proc = self.run_cli("sync")
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertIn("[warn] pack.undefined", proc.stdout)


class TrackedLocalTests(PackBase):
    def track_local(self, skip_worktree: bool) -> None:
        """A repo that committed its settings.local.json before it ignored it."""
        self.git_repo(ignore_pack=True)
        write_json(self.local, {"model": "m"})
        git = ["git", "-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@t"]
        rel = ".claude/settings.local.json"
        env = self.env()
        subprocess.run([*git, "add", "-f", rel], check=True, env=env)
        subprocess.run([*git, "commit", "-q", "-m", "init"], check=True, env=env)
        if skip_worktree:
            subprocess.run(
                [*git, "update-index", "--skip-worktree", rel], check=True, env=env
            )

    def test_sync_refuses_tracked_local_settings(self):
        self.track_local(skip_worktree=False)
        write_json(self.layer, USER_LAYER)
        before = self.snapshot()
        proc = self.run_cli("sync")
        self.assertEqual(proc.returncode, 1, proc.stdout)
        self.assertIn(f"refused: {self.local} is tracked by git", proc.stdout)
        self.assertIn("Nothing written.", proc.stdout)
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(self.record.exists())

    def test_dry_run_refuses_tracked_local_settings(self):
        self.track_local(skip_worktree=False)
        write_json(self.layer, USER_LAYER)
        before = self.snapshot()
        proc = self.run_cli("sync", "--dry-run")
        self.assertEqual(proc.returncode, 1, proc.stdout)
        self.assertIn(f"refused: {self.local} is tracked by git", proc.stdout)
        self.assertEqual(self.snapshot(), before)

    def test_sync_writes_skip_worktree_local_settings(self):
        self.track_local(skip_worktree=True)
        write_json(self.layer, USER_LAYER)
        proc = self.run_cli("sync")
        self.assertEqual(proc.returncode, 0, proc.stdout)
        local = json.loads(self.local.read_text())
        self.assertEqual(local["model"], "m")
        self.assertEqual(local["skillOverrides"], {"acme-c": "off", "x442-a": "on"})

    def test_check_fails_tracked_local_settings(self):
        self.track_local(skip_worktree=False)
        write_json(self.layer, USER_LAYER)
        proc = self.run_cli("check")
        self.assertEqual(proc.returncode, 1, proc.stdout)
        self.assertIn(
            f"[FAIL] repo.local_tracked {self.local}: tracked by git", proc.stdout
        )


class PackCheckTests(PackBase):
    def test_check_passes_after_pack_sync(self):
        self.pack_synced()
        proc = self.run_cli("check", "--repo", str(self.repo))
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertIn(f"[PASS] repo.pack {self.pointer}", proc.stdout)

    def test_check_names_pointer_hand_edit(self):
        self.pack_synced()
        self.pointer.write_text("edited\n")
        proc = self.run_cli("check")
        self.assertEqual(proc.returncode, 1, proc.stdout)
        self.assertIn(f"[FAIL] repo.pack {self.pointer}: hand edit", proc.stdout)

    def test_check_names_stale_pointer(self):
        self.pack_synced()
        self.layer_with(acme=["*.acme"])
        proc = self.run_cli("check")
        self.assertEqual(proc.returncode, 1, proc.stdout)
        self.assertIn(f"[FAIL] repo.pack {self.pointer}: stale, run sync", proc.stdout)

    def test_check_fails_unignored_pointer(self):
        self.git_repo(ignore_pack=False)
        write_json(self.layer, PACK_LAYER)
        proc = self.run_cli("check")
        self.assertEqual(proc.returncode, 1, proc.stdout)
        self.assertIn(
            f"[FAIL] repo.pack_ignored {self.pointer}: git does not ignore it",
            proc.stdout,
        )

    def test_check_warns_member_on(self):
        data = json.loads(json.dumps(PACK_LAYER))
        data["places"][0]["skills"]["acme-c"] = "name-only"
        write_json(self.layer, data)
        self.assertEqual(self.run_cli("sync").returncode, 0)
        proc = self.run_cli("check")
        self.assertIn("[warn] pack.member_on", proc.stdout)
        self.assertIn("acme-c is name-only", proc.stdout)

    def test_check_quiet_when_members_off(self):
        self.pack_synced()
        self.assertNotIn("pack.member_on", self.run_cli("check").stdout)

    def test_check_prints_pack_warnings(self):
        self.layer_with(nope=["*.x"])
        self.assertIn("[warn] pack.undefined", self.run_cli("check").stdout)


class CopilotBase(PackBase):
    IGNORE = ".github/copilot/settings.local.json"
    TOOLS = ["claude", "copilot"]

    def setUp(self):
        super().setUp()
        for name in ("x442-a", "x442-repair-b", "acme-c"):
            path = self.home / ".agents" / "skills" / name / "SKILL.md"
            path.parent.mkdir(parents=True)
            path.write_text(f"---\nname: {name}\ndescription: Use for {name}\n---\n")
        self.user_copilot = self.home / ".copilot" / "settings.json"
        self.local_copilot = self.repo / self.IGNORE
        self.git_repo(ignore_pack=True)
        self.gitignore = self.repo / ".gitignore"
        self.claude_only = self.gitignore.read_text()
        self.gitignore.write_text(self.claude_only + f"{self.IGNORE}\n")

    def snapshot(self) -> dict:
        files = (self.user_copilot, self.local_copilot, self.record)
        return {
            **super().snapshot(),
            **{p: p.read_bytes() for p in files if p.is_file()},
        }

    def write_layer(self, **changes) -> None:
        write_json(self.layer, {**USER_LAYER, "tools": self.TOOLS, **changes})

    def copilot_synced(self, **changes) -> None:
        self.write_layer(**changes)
        proc = self.run_cli("sync")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def names(self, path: Path) -> list:
        data = json.loads(path.read_text()) if path.is_file() else {}
        return data.get("disabledSkills", [])


class CopilotSyncTests(CopilotBase):
    def test_without_tools_no_copilot_file(self):
        self.synced()
        self.assertFalse((self.home / ".copilot").exists())
        self.assertFalse((self.repo / ".github").exists())

    def test_sync_writes_user_and_local_lists(self):
        # x442-a is off at home and on in the place; acme-c is off only in the place.
        self.copilot_synced()
        self.assertEqual(self.names(self.user_copilot), [])
        self.assertEqual(self.names(self.local_copilot), ["acme-c"])

    def test_name_hidden_everywhere_goes_to_the_user_file(self):
        self.copilot_synced(places=[{"paths": ["~/work/repo"]}])
        self.assertEqual(self.names(self.user_copilot), ["x442-a"])
        self.assertFalse(self.local_copilot.exists())

    def test_sync_keeps_other_copilot_keys(self):
        write_json(self.user_copilot, {"theme": "dark", "model": "m"})
        self.copilot_synced(places=[])
        data = json.loads(self.user_copilot.read_text())
        self.assertEqual(
            list(data.items()),
            [("theme", "dark"), ("model", "m"), ("disabledSkills", ["x442-a"])],
        )

    def test_sync_twice_no_change_with_copilot(self):
        self.copilot_synced()
        before = self.snapshot()
        proc = self.run_cli("sync")
        self.assertIn("no change", proc.stdout)
        self.assertEqual(self.snapshot(), before)

    def test_existing_name_that_the_map_hides_is_not_drift(self):
        write_json(self.local_copilot, {"disabledSkills": ["acme-c"]})
        self.copilot_synced()
        self.assertEqual(self.names(self.local_copilot), ["acme-c"])

    def test_existing_name_that_the_map_shows_is_drift(self):
        write_json(self.local_copilot, {"disabledSkills": ["acme-c", "x442-a"]})
        self.write_layer()
        before = self.snapshot()
        proc = self.run_cli("sync")
        self.assertEqual(proc.returncode, 2, proc.stdout)
        self.assertIn(f"drift: {self.local_copilot} disabledSkills", proc.stdout)
        self.assertIn("'skills' in ~/.agents/skills.json", proc.stdout)
        self.assertIn("--discard", proc.stdout)
        self.assertNotIn("Import the entries", proc.stdout)
        self.assertEqual(self.snapshot(), before)

    def test_drift_names_only_the_skills_that_the_map_rules(self):
        self.copilot_synced()
        write_json(self.local_copilot, {"disabledSkills": ["x442-a", "Built In"]})
        proc = self.run_cli("sync")
        self.assertEqual(proc.returncode, 2, proc.stdout)
        self.assertIn("the map does not hide: x442-a\n", proc.stdout)
        self.assertIn("the map hides, but the file lacks: acme-c\n", proc.stdout)
        self.assertIn("set its folder name to off", proc.stdout)
        self.assertNotIn("Built In", proc.stdout)

    def test_unrecognized_name_is_kept(self):
        # A built-in or plugin skill that the person turned off in Copilot itself.
        write_json(self.user_copilot, {"disabledSkills": ["Built In"]})
        write_json(self.local_copilot, {"disabledSkills": ["acme-plugin-skill"]})
        self.copilot_synced()
        self.assertEqual(self.names(self.user_copilot), ["Built In"])
        self.assertEqual(
            self.names(self.local_copilot), ["acme-c", "acme-plugin-skill"]
        )
        self.assertIn("no change", self.run_cli("sync").stdout)
        proc = self.run_cli("check")
        self.assertEqual(proc.returncode, 0, proc.stdout)

    def test_unrecognized_name_added_after_a_render_changes_nothing(self):
        self.copilot_synced()
        write_json(self.local_copilot, {"disabledSkills": ["z-built-in", "acme-c"]})
        before = self.snapshot()
        proc = self.run_cli("sync")
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertIn("no change", proc.stdout)
        self.assertEqual(self.snapshot(), before)

    def test_installed_name_in_another_letter_case_is_recognized(self):
        write_json(self.local_copilot, {"disabledSkills": ["X442-A"]})
        self.write_layer()
        proc = self.run_cli("sync")
        self.assertEqual(proc.returncode, 2, proc.stdout)
        self.assertIn("the map does not hide: X442-A\n", proc.stdout)

    def test_uninstalled_skill_leaves_the_list(self):
        self.copilot_synced()
        write_json(self.local_copilot, {"disabledSkills": ["Built In", "acme-c"]})
        skill = self.home / ".agents" / "skills" / "acme-c"
        skill.rename(self.home / "acme-c")
        proc = self.run_cli("sync")
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertEqual(self.names(self.local_copilot), ["Built In"])

    def test_name_added_by_hand_and_in_the_map_is_not_drift(self):
        place = {"paths": ["~/work/repo"], "skills": {"acme-*": "off", "x442-*": "on"}}
        self.copilot_synced(places=[place])
        write_json(self.local_copilot, {"disabledSkills": ["acme-c", "x442-a"]})
        place["skills"].update({"x442-a": "off", "x442-repair-b": "off"})
        other = self.home / "work" / "other"
        other.mkdir()
        shown = {"paths": ["~/work/other"], "skills": {"x442-*": "on"}}
        self.copilot_synced(places=[place, shown])
        self.assertEqual(
            self.names(self.local_copilot), ["acme-c", "x442-a", "x442-repair-b"]
        )

    def test_opt_out_removes_only_what_sync_wrote(self):
        self.copilot_synced()
        listed = ["Built In", "acme-c", "x442-a"]
        write_json(self.local_copilot, {"disabledSkills": listed})
        self.copilot_synced(tools=["claude"])
        self.assertEqual(self.names(self.local_copilot), ["Built In", "x442-a"])
        self.assertNotIn("disabledSkills", self.record.read_text())

    def test_malformed_list_stops_sync(self):
        write_json(self.user_copilot, {"disabledSkills": ["acme-mine", 5]})
        self.write_layer()
        before = self.snapshot()
        proc = self.run_cli("sync")
        self.assertEqual(proc.returncode, 1, proc.stdout)
        self.assertIn(f"{self.user_copilot}: 'disabledSkills'", proc.stdout)
        self.assertEqual(self.snapshot(), before)

    def test_removed_name_is_drift_after_a_render(self):
        self.copilot_synced()
        write_json(self.local_copilot, {"disabledSkills": []})
        self.assertEqual(self.run_cli("sync").returncode, 2)

    def test_discard_replaces_a_hand_edit(self):
        write_json(self.local_copilot, {"disabledSkills": ["x442-a", "Built In"]})
        self.write_layer()
        proc = self.run_cli("sync", "--discard")
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertEqual(self.names(self.local_copilot), ["Built In", "acme-c"])

    def test_commented_settings_stop_sync(self):
        self.user_copilot.parent.mkdir()
        self.user_copilot.write_text('// mine\n{"theme": "dark"}\n')
        self.write_layer()
        before = self.snapshot()
        proc = self.run_cli("sync")
        self.assertEqual(proc.returncode, 1, proc.stdout)
        self.assertIn(str(self.user_copilot), proc.stdout)
        self.assertEqual(self.snapshot(), before)

    def refused(self) -> None:
        self.write_layer()
        before = self.snapshot()
        proc = self.run_cli("sync")
        self.assertEqual(proc.returncode, 1, proc.stdout)
        self.assertIn(f"refused: {self.local_copilot}", proc.stdout)
        self.assertIn(f"**/{self.IGNORE}", proc.stdout)
        self.assertEqual(self.snapshot(), before)

    def test_guard_refuses_unignored_copilot_file(self):
        self.gitignore.write_text(self.claude_only)
        self.refused()
        self.assertFalse(self.local_copilot.exists())

    def test_guard_refuses_tracked_copilot_file(self):
        write_json(self.local_copilot, {"theme": "dark"})
        subprocess.run(
            ["git", "-C", str(self.repo), "add", "-f", self.IGNORE],
            check=True,
            env=self.env(),
        )
        self.refused()

    def test_guard_is_quiet_when_nothing_would_change(self):
        self.gitignore.write_text(self.claude_only)
        self.copilot_synced(places=[{"paths": ["~/work/repo"]}])

    def test_target_without_git_is_skipped_with_a_warning(self):
        plain = self.home / "work" / "plain"
        plain.mkdir()
        self.write_layer(
            places=[{"paths": ["~/work/plain"], "skills": {"acme-*": "off"}}]
        )
        proc = self.run_cli("sync")
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertIn("[warn] copilot.no_repo", proc.stdout)
        self.assertIn(str(plain), proc.stdout)
        self.assertFalse((plain / ".github").exists())

    def test_name_shown_in_a_target_without_git_stays_visible(self):
        (self.home / "work" / "plain").mkdir()
        self.copilot_synced(
            places=[{"paths": ["~/work/plain"], "skills": {"x442-a": "on"}}]
        )
        self.assertEqual(self.names(self.user_copilot), [])

    def test_tools_removed_clears_the_keys(self):
        write_json(self.user_copilot, {"theme": "dark"})
        write_json(self.local_copilot, {"theme": "light"})
        place = {"paths": ["~/work/repo"], "skills": {"acme-*": "off"}}
        self.copilot_synced(places=[place])
        self.assertEqual(self.names(self.user_copilot), ["x442-a"])
        self.assertEqual(self.names(self.local_copilot), ["acme-c"])
        self.copilot_synced(places=[place], tools=["claude"])
        self.assertEqual(json.loads(self.user_copilot.read_text()), {"theme": "dark"})
        self.assertEqual(json.loads(self.local_copilot.read_text()), {"theme": "light"})
        self.assertNotIn("disabledSkills", self.record.read_text())

    def test_folder_that_left_git_is_cleared(self):
        self.copilot_synced()
        (self.repo / ".git").rename(self.repo / "old-git")
        self.copilot_synced()
        self.assertEqual(self.names(self.local_copilot), [])

    def test_dry_run_writes_no_copilot_file(self):
        self.write_layer()
        proc = self.run_cli("sync", "--dry-run")
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertIn(f"would write {self.local_copilot} disabledSkills", proc.stdout)
        self.assertFalse(self.local_copilot.exists())


class CopilotCheckTests(CopilotBase):
    def trust(self, *folders: Path) -> None:
        config = self.home / ".copilot" / "config.json"
        config.parent.mkdir(exist_ok=True)
        data = json.dumps({"trustedFolders": [str(f) for f in folders]})
        config.write_text(f"// Written by the tool\n{data}\n")

    def test_check_passes_after_copilot_sync(self):
        self.copilot_synced()
        self.trust(self.home / "work")
        proc = self.run_cli("check")
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertIn(f"[PASS] copilot.user {self.user_copilot}", proc.stdout)
        self.assertIn(f"[PASS] copilot.repo {self.local_copilot}", proc.stdout)
        self.assertNotIn("copilot.untrusted", proc.stdout)
        self.assertNotIn("copilot.no_repo", proc.stdout)

    def test_check_names_copilot_hand_edit(self):
        self.copilot_synced()
        write_json(self.local_copilot, {"disabledSkills": ["acme-c", "x442-a"]})
        proc = self.run_cli("check")
        self.assertEqual(proc.returncode, 1, proc.stdout)
        self.assertIn(
            f"[FAIL] copilot.repo {self.local_copilot}: hand edit", proc.stdout
        )

    def test_check_names_stale_copilot_list(self):
        self.copilot_synced()
        self.write_layer(places=[])
        proc = self.run_cli("check")
        self.assertEqual(proc.returncode, 1, proc.stdout)
        self.assertIn(
            f"[FAIL] copilot.user {self.user_copilot}: stale, run sync", proc.stdout
        )

    def test_check_fails_unignored_copilot_file(self):
        self.copilot_synced()
        self.gitignore.write_text(self.claude_only)
        proc = self.run_cli("check")
        self.assertEqual(proc.returncode, 1, proc.stdout)
        self.assertIn(f"[FAIL] copilot.local_ignored {self.local_copilot}", proc.stdout)

    def test_check_counts_untrusted_targets_in_one_line(self):
        paths = []
        for i in range(5):
            repo = self.home / "work" / f"r{i}"
            repo.mkdir()
            subprocess.run(["git", "init", "-q", str(repo)], check=True, env=self.env())
            (repo / ".gitignore").write_text(self.gitignore.read_text())
            paths.append(str(repo))
        self.copilot_synced(places=[{"paths": paths, "skills": {"acme-*": "off"}}])
        proc = self.run_cli("check")
        self.assertEqual(proc.returncode, 0, proc.stdout)
        lines = [x for x in proc.stdout.splitlines() if "copilot.untrusted" in x]
        self.assertEqual(len(lines), 1, proc.stdout)
        self.assertTrue(lines[0].startswith("[warn] copilot.untrusted 5 "), lines[0])
        self.assertTrue(
            lines[0].endswith(", ".join(paths[:3]) + " and 2 more"), lines[0]
        )

    def test_check_quiet_without_tools(self):
        self.synced()
        self.assertNotIn("copilot.", self.run_cli("check").stdout)

    def test_check_knows_a_place_skill_that_only_copilot_reads(self):
        path = self.repo / ".agents" / "skills" / "acme-local" / "SKILL.md"
        path.parent.mkdir(parents=True)
        path.write_text("---\nname: acme-local\n---\n")
        place = {"paths": ["~/work/repo"], "skills": {"acme-local": "off"}}
        self.copilot_synced(places=[place])
        self.assertEqual(self.names(self.local_copilot), ["acme-local"])
        self.assertNotIn("skill.not_installed", self.run_cli("check").stdout)

    def test_check_knows_a_skill_that_only_copilot_reads(self):
        path = self.home / ".agents" / "skills" / "acme-shared" / "SKILL.md"
        path.parent.mkdir()
        path.write_text("---\nname: acme-shared\n---\n")
        self.copilot_synced(skills={"acme-shared": "off", "acme-gone": "off"})
        proc = self.run_cli("check")
        self.assertIn("[warn] skill.not_installed acme-gone\n", proc.stdout)


if __name__ == "__main__":
    unittest.main()
