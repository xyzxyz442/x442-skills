"""Inventory and cost parts of a suite-audit snapshot.

The inventory lists every skill a Claude Code session in one project can load (user, project and
enabled plugin skills), every installed plugin, every configured MCP server and Copilot's skill
folders. MCP entries keep only name, scope and transport: configs can hold credentials in env,
args, headers and URLs, and none of those may reach a snapshot.
"""

from __future__ import annotations

import glob
import json
import os
import re
from pathlib import Path

import fingerprint

CUT = 1536  # Claude Code cuts description + when_to_use in the listing


def _json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def frontmatter(path: Path) -> tuple[dict | None, int]:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None, 0
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    body_chars = len(text) - (m.end() if m else 0)
    if not m:
        return {}, body_chars
    fm: dict = {}
    key = None
    for line in m.group(1).splitlines():
        km = re.match(r"^([A-Za-z_][\w-]*):\s?(.*)$", line)
        if km:
            key, val = km.group(1), km.group(2).strip()
            fm[key] = "" if val in (">-", ">", "|", "|-") else val.strip("'\"")
        elif key and line.startswith((" ", "\t")):
            fm[key] = (fm[key] + " " + line.strip()).strip()
    return fm, body_chars


def _settings(home: Path, project: Path) -> list[dict]:
    return [
        _json(home / ".claude" / "settings.json"),
        _json(project / ".claude" / "settings.json"),
        _json(project / ".claude" / "settings.local.json"),
    ]


def _plugins(home: Path, layers: list[dict]) -> list[dict]:
    enabled: dict = {}
    for s in layers:  # later scopes win
        enabled.update(s.get("enabledPlugins") or {})
    installed = (
        _json(home / ".claude" / "plugins" / "installed_plugins.json").get("plugins")
        or {}
    )
    out = []
    for key in sorted(installed):
        entries = installed[key]
        entry = (entries[0] if isinstance(entries, list) and entries else entries) or {}
        out.append(
            {
                "key": key,
                "version": entry.get("version"),
                "git_commit": entry.get("gitCommitSha"),
                "enabled": bool(enabled.get(key, False)),
                "path": entry.get("installPath"),
            }
        )
    return out


def _mcp(home: Path, project: Path, plugins: list[dict]) -> list[dict]:
    out = []

    def add(servers, scope):
        if not isinstance(servers, dict):
            return
        for name in sorted(servers):
            cfg = servers[name] if isinstance(servers[name], dict) else {}
            transport = cfg.get("type") or ("stdio" if "command" in cfg else "unknown")
            out.append({"name": name, "scope": scope, "transport": str(transport)})

    top = _json(home / ".claude.json")
    add(top.get("mcpServers"), "user")
    projects = top.get("projects") or {}
    add((projects.get(str(project)) or {}).get("mcpServers"), "local")
    add(_json(project / ".mcp.json").get("mcpServers"), "project")
    for p in plugins:
        if p["enabled"] and p.get("path"):
            add(
                _json(Path(p["path"]) / ".mcp.json").get("mcpServers"),
                "plugin:" + p["key"],
            )
    return out


def _copilot(home: Path, project: Path) -> dict:
    out = {}
    for label, base in (
        ("~/.agents/skills", home / ".agents" / "skills"),
        ("~/.copilot/skills", home / ".copilot" / "skills"),
        (".agents/skills", project / ".agents" / "skills"),
        (".github/skills", project / ".github" / "skills"),
        (".claude/skills", project / ".claude" / "skills"),
    ):
        files = glob.glob(str(base / "*" / "SKILL.md"))
        chars = sum(
            len((frontmatter(Path(f))[0] or {}).get("description", "")) for f in files
        )
        out[label] = {"skills": len(files), "description_chars": chars}
    return out


def inventory_part(home: Path, project: Path) -> dict:
    home, project = Path(home), Path(project)
    layers = _settings(home, project)
    overrides: dict = {}
    for s in layers:
        overrides.update(s.get("skillOverrides") or {})
    plugins = _plugins(home, layers)

    sources = [("user", home / ".claude" / "skills", "", None)]
    sources.append(("project", project / ".claude" / "skills", "", None))
    for p in plugins:
        if p["enabled"] and p.get("path"):
            sources.append(
                ("plugin", Path(p["path"]) / "skills", p["key"].split("@")[0] + ":", p)
            )

    rows = []
    for kind, base, prefix, plugin in sources:
        for skill_md in sorted(glob.glob(str(base / "*" / "SKILL.md"))):
            skill_md = Path(skill_md)
            fm, body = frontmatter(skill_md)
            if fm is None:
                continue
            folder = skill_md.parent.name
            name = prefix + (fm.get("name") or folder)
            listing = (
                fm.get("description", "") + " " + fm.get("when_to_use", "")
            ).strip()
            # Plugin skills ignore skillOverrides (Claude Code docs, "Override skill visibility").
            ov = (
                "on"
                if kind == "plugin"
                else overrides.get(
                    fm.get("name") or folder, overrides.get(folder, "on")
                )
            )
            dmi = fm.get("disable-model-invocation", "").lower() == "true"
            if ov in ("off", "user-invocable-only") or dmi:
                listed = "hidden"
            elif ov == "name-only":
                listed = "name-only"
            else:
                listed = "full"
            chars = {
                "hidden": 0,
                "name-only": len(name),
                "full": len(name) + min(len(listing), CUT),
            }
            real = Path(os.path.realpath(skill_md.parent))
            rows.append(
                {
                    "source": kind,
                    "skill": name,
                    "folder": folder,
                    "real_path": str(real),
                    "override": ov,
                    "disable_model_invocation": dmi,
                    "paths": fm.get("paths", ""),
                    "context": fm.get("context", ""),
                    "listed": listed,
                    "description_chars": len(listing),
                    "listing_chars": chars[listed],
                    "body_chars": body,
                    "hash": fingerprint.folder_hash(real),
                    "plugin": (
                        None
                        if plugin is None
                        else {
                            "key": plugin["key"],
                            "version": plugin["version"],
                            "git_commit": plugin["git_commit"],
                        }
                    ),
                }
            )

    plugin_rows = [
        {k: p[k] for k in ("key", "version", "git_commit", "enabled")} for p in plugins
    ]
    return {
        "status": "ok",
        "skills": rows,
        "plugins": plugin_rows,
        "mcp": _mcp(home, project, plugins),
        "copilot": _copilot(home, project),
        "install_hash": fingerprint.install_hash(rows, plugin_rows),
    }


def cost_part(rows: list[dict]) -> dict:
    totals: dict = {}
    for r in rows:
        t = totals.setdefault(
            "%s/%s" % (r["source"], r["listed"]), {"skills": 0, "chars": 0, "tokens": 0}
        )
        t["skills"] += 1
        t["chars"] += r.get("listing_chars") or 0
    for t in totals.values():
        t["tokens"] = t["chars"] // 4
    return {"status": "ok", "totals": totals}
