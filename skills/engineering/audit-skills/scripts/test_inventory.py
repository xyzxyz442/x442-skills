#!/usr/bin/env python3
"""Tests for inventory.py, against a fake home.

Run: python3 -I test_inventory.py
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import inventory  # noqa: E402


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def skill(folder: Path, name: str, desc: str = "Use when acme.") -> None:
    write(
        folder / "SKILL.md",
        f"---\nname: {name}\ndescription: {desc}\n---\nBody text.\n",
    )


class Inventory(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp()) / "home"
        self.project = self.home / "work" / "repo"
        self.project.mkdir(parents=True)
        skills = self.home / ".claude" / "skills"
        skill(skills / "acme-a", "acme-a")
        skill(skills / "acme-b", "acme-b")
        skill(skills / "acme-c", "acme-c")
        plug = (
            self.home
            / ".claude"
            / "plugins"
            / "cache"
            / "acme"
            / "acme-plugin"
            / "1.0.0"
        )
        skill(plug / "skills" / "do-thing", "do-thing")
        write(
            plug / ".mcp.json",
            json.dumps({"mcpServers": {"acme-plug-mcp": {"command": "x"}}}),
        )
        lsp = (
            self.home / ".claude" / "plugins" / "cache" / "acme" / "acme-lsp" / "2.0.0"
        )
        lsp.mkdir(parents=True)
        write(
            self.home / ".claude" / "plugins" / "installed_plugins.json",
            json.dumps(
                {
                    "plugins": {
                        "acme-plugin@acme": [
                            {
                                "installPath": str(plug),
                                "version": "1.0.0",
                                "gitCommitSha": "c0ffee",
                            }
                        ],
                        "acme-lsp@acme": [
                            {"installPath": str(lsp), "version": "2.0.0"}
                        ],
                    }
                }
            ),
        )
        write(
            self.home / ".claude" / "settings.json",
            json.dumps(
                {
                    "skillOverrides": {"acme-b": "off"},
                    "enabledPlugins": {
                        "acme-plugin@acme": True,
                        "acme-lsp@acme": False,
                    },
                }
            ),
        )
        write(
            self.project / ".claude" / "settings.local.json",
            json.dumps({"skillOverrides": {"acme-c": "name-only"}}),
        )
        write(
            self.home / ".claude.json",
            json.dumps(
                {
                    "mcpServers": {
                        "acme-mcp": {
                            "command": "acme",
                            "args": ["--key", "placeholder"],
                            "env": {"ACME_TOKEN": "placeholder"},
                        }
                    },
                    "projects": {
                        str(self.project): {
                            "mcpServers": {"acme-local": {"command": "y"}}
                        }
                    },
                }
            ),
        )
        write(
            self.project / ".mcp.json",
            json.dumps(
                {
                    "mcpServers": {
                        "acme-http": {
                            "type": "http",
                            "url": "https://acme.test/m?q=secretish",
                        }
                    }
                }
            ),
        )

    def part(self) -> dict:
        return inventory.inventory_part(self.home, self.project)

    def rows(self) -> dict:
        return {r["skill"]: r for r in self.part()["skills"]}

    def test_listed_states(self):
        rows = self.rows()
        self.assertEqual(rows["acme-a"]["listed"], "full")
        self.assertEqual(rows["acme-b"]["listed"], "hidden")
        self.assertEqual(rows["acme-c"]["listed"], "name-only")
        self.assertEqual(rows["acme-plugin:do-thing"]["listed"], "full")
        self.assertEqual(rows["acme-plugin:do-thing"]["plugin"]["git_commit"], "c0ffee")
        self.assertEqual(rows["acme-a"]["source"], "user")
        self.assertIsNone(rows["acme-a"]["plugin"])

    def test_listing_chars_cut(self):
        skill(self.home / ".claude" / "skills" / "acme-a", "acme-a", "d" * 2000)
        row = self.rows()["acme-a"]
        self.assertEqual(row["listing_chars"], len("acme-a") + 1536)
        self.assertEqual(row["description_chars"], 2000)

    def test_plugins_listed(self):
        plugins = {p["key"]: p for p in self.part()["plugins"]}
        self.assertTrue(plugins["acme-plugin@acme"]["enabled"])
        self.assertFalse(plugins["acme-lsp@acme"]["enabled"])
        self.assertEqual(plugins["acme-lsp@acme"]["version"], "2.0.0")

    def test_mcp_keys_only(self):
        part = self.part()
        names = {m["name"]: m for m in part["mcp"]}
        self.assertEqual(
            set(names), {"acme-mcp", "acme-local", "acme-http", "acme-plug-mcp"}
        )
        for m in part["mcp"]:
            self.assertEqual(set(m), {"name", "scope", "transport"})
        self.assertEqual(names["acme-http"]["transport"], "http")
        self.assertEqual(names["acme-mcp"]["scope"], "user")
        self.assertEqual(names["acme-local"]["scope"], "local")
        self.assertEqual(names["acme-plug-mcp"]["scope"], "plugin:acme-plugin@acme")
        text = json.dumps(part)
        self.assertNotIn("placeholder", text)
        self.assertNotIn("secretish", text)

    def test_copilot_sources(self):
        copilot = self.part()["copilot"]
        self.assertEqual(
            set(copilot),
            {
                "~/.agents/skills",
                "~/.copilot/skills",
                ".agents/skills",
                ".github/skills",
                ".claude/skills",
            },
        )
        self.assertEqual(copilot["~/.agents/skills"]["skills"], 0)

    def test_install_hash_moves(self):
        before = self.part()["install_hash"]
        skill(
            self.home / ".claude" / "skills" / "acme-a",
            "acme-a",
            "Use when acme changed.",
        )
        self.assertNotEqual(self.part()["install_hash"], before)

    def test_cost_totals(self):
        part = self.part()
        cost = inventory.cost_part(part["skills"])
        self.assertEqual(cost["status"], "ok")
        full = cost["totals"]["user/full"]
        self.assertEqual(full["skills"], 1)
        self.assertEqual(full["tokens"], full["chars"] // 4)
        self.assertEqual(cost["totals"]["user/hidden"]["chars"], 0)


if __name__ == "__main__":
    unittest.main()
