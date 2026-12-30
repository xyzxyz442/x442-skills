#!/usr/bin/env python3
# test_hook.py — what a tool sees when it fires the pre-tool graph hooks.
#
# Every case goes through hook.sh with a tool's own payload, in a scratch repo with a small
# hand-built graph. Offline and LLM-free. The expected answers are written by hand.
#
# Usage: python3 -I test_hook.py
import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path

HOOKS = Path(__file__).resolve().parent / "graph-hooks"
SCRATCH = Path(tempfile.mkdtemp(prefix="test-hook-")).resolve()


def make_repo(name, symbols=(), calls=(), graphify=(), provider=None):
    """A git-rooted folder with a graph.db of `symbols` and `calls`, and a graph.json."""
    repo = SCRATCH / name
    (repo / ".git").mkdir(parents=True)
    (repo / ".git" / "HEAD").write_text("ref: refs/heads/main\n")
    os.utime(repo / ".git" / "HEAD", (1, 1))
    if symbols:
        (repo / ".code-review-graph").mkdir()
        c = sqlite3.connect(repo / ".code-review-graph" / "graph.db")
        c.executescript(
            "CREATE TABLE nodes(id INTEGER PRIMARY KEY, kind, name, file_path, line_start);"
            "CREATE TABLE edges(kind, source_qualified, target_qualified, file_path, line);"
            "CREATE TABLE embeddings(provider);"
        )
        for s in symbols:
            c.execute(
                "INSERT INTO nodes(kind, name, file_path, line_start) VALUES (?,?,?,?)",
                ("Function", s, f"src/{s}.ts", 7),
            )
        for s in calls:
            c.execute(
                "INSERT INTO edges VALUES (?,?,?,?,?)",
                ("CALLS", "src/app.ts::main", f"src/{s}.ts::{s}", "src/app.ts", 9),
            )
        if provider:
            c.execute("INSERT INTO embeddings VALUES (?)", (provider,))
        c.commit()
        c.close()
    if graphify:
        (repo / "graphify-out").mkdir()
        nodes = [{"id": g, "label": g, "source_file": f"docs/{g}"} for g in graphify]
        (repo / "graphify-out" / "graph.json").write_text(json.dumps({"nodes": nodes}))
    return repo


class HookCase(unittest.TestCase):
    def setUp(self):
        self.cache = tempfile.mkdtemp(dir=SCRATCH)

    def fire(
        self, repo, payload, kind="pretool-shell", tool="claude", hooks=HOOKS, **env
    ):
        full = {**os.environ, "GRAPH_STEER_CACHE": self.cache, "PWD": str(repo), **env}
        text = payload if isinstance(payload, str) else json.dumps(payload)
        r = subprocess.run(
            ["bash", str(hooks / "hook.sh"), "--tool", tool, "--kind", kind],
            input=text,
            text=True,
            capture_output=True,
            cwd=repo,
            env=full,
            check=False,
        )
        self.assertEqual(r.returncode, 0, "a hook must never fail a tool call")
        return json.loads(r.stdout) if r.stdout.strip() else None

    def grep(self, repo, command, **kw):
        return self.fire(repo, {"tool_input": {"command": command}}, **kw)

    def context(self, out):
        self.assertIsNotNone(out, "expected advice, got silence")
        self.assertNotIn("permissionDecision", out["hookSpecificOutput"])
        return out["hookSpecificOutput"]["additionalContext"]

    def denied(self, out):
        self.assertIsNotNone(out, "expected a deny, got silence")
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        return out["hookSpecificOutput"]["permissionDecisionReason"]


class GrepSteer(HookCase):
    @classmethod
    def setUpClass(cls):
        cls.repo = make_repo(
            "local", ["parseOrder", "total"], ["parseOrder"], ["parseOrder.md", "Guide"]
        )

    def test_first_hit_is_answered_and_allowed_then_the_repeat_is_denied(self):
        first = self.context(self.grep(self.repo, "grep -rn parseOrder src"))
        self.assertIn("src/parseOrder.ts:7", first)
        self.assertIn("src/app.ts:9", first)
        again = self.denied(self.grep(self.repo, "grep -rn parseOrder src"))
        self.assertIn("src/parseOrder.ts:7", again)
        self.assertIn("src/app.ts:9", again)

    def test_a_miss_is_allowed_with_a_hint_once_and_then_silent(self):
        first = self.context(self.grep(self.repo, "rg nothingLikeThis"))
        self.assertIn("No graph hit for 'nothingLikeThis'", first)
        self.assertIsNone(self.grep(self.repo, "rg nothingLikeThis"))

    def test_graphify_adds_nothing_when_the_code_graph_has_answered(self):
        self.assertNotIn(
            "docs/parseOrder.md", self.context(self.grep(self.repo, "rg parseOrder"))
        )

    def test_the_answer_covers_a_name_that_only_graphify_knows(self):
        self.grep(self.repo, "rg warmUp")
        self.assertIn("docs/Guide", self.denied(self.grep(self.repo, "rg Guide")))

    def test_these_commands_pass_in_silence_and_keep_the_allowance(self):
        for command in (
            "ls -la",
            "grep -rn parseOrder src --graph-tried",
            "grep parseOrder README.md",
            "grep -rn parseOrder node_modules",
            "grep -rn ab .",
        ):
            with self.subTest(command):
                self.assertIsNone(self.grep(self.repo, command))
        self.context(self.grep(self.repo, "grep -rn parseOrder src"))

    def test_a_quote_that_never_closes_does_not_hide_the_search_before_it(self):
        self.grep(self.repo, "rg warmUp")
        for command in (
            "grep -rn parseOrder src # don't",
            "grep -rn 'parseOrder' src # don't",
            "grep -rn parseOrder src; cat << EOF\nit's here\nEOF",
        ):
            with self.subTest(command):
                reason = self.denied(self.grep(self.repo, command))
                self.assertIn("src/parseOrder.ts:7", reason)

    def test_a_quote_that_never_closes_does_not_change_the_term(self):
        self.grep(self.repo, "rg warmUp")
        for command in ('grep -rn "total cost" src # don\'t', "grep -rn 'total src"):
            with self.subTest(command):
                self.assertIsNone(self.grep(self.repo, command))

    def test_a_repo_without_a_graph_is_left_alone(self):
        self.assertIsNone(self.grep(make_repo("bare"), "grep -rn parseOrder src"))

    def test_the_vector_tier_is_named_when_the_graph_has_one(self):
        custom = make_repo("custom", ["total"], provider="openai:embed-x@http://h:1")
        self.assertIn("custom (embed-x)", self.context(self.grep(custom, "rg total")))
        local = make_repo("minilm", ["total"], provider="local:mini")
        self.assertIn("local (mini)", self.context(self.grep(local, "rg total")))
        self.assertNotIn(
            "Vector tier", self.context(self.grep(self.repo, "rg parseOrder"))
        )

    def test_copilot_gets_a_top_level_deny_and_no_advice(self):
        payload = {"toolArgs": {"command": "grep -rn parseOrder src"}}
        self.assertIsNone(self.fire(self.repo, payload, tool="copilot"))
        out = self.fire(self.repo, payload, tool="copilot")
        self.assertEqual(out["permissionDecision"], "deny")


class Siblings(HookCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = make_repo("lib", ["shipOrder"], ["shipOrder"])
        cls.bare = make_repo("defs-only", ["packOrder"])
        cls.old = make_repo("old", ["oldOrder"], ["oldOrder"])
        os.utime(cls.old / ".git" / "HEAD", (2**31, 2**31))
        cls.dropped = make_repo("dropped", ["dropOrder"], ["dropOrder"])
        cls.repo = make_repo("consumer", ["localOnly"])
        names = {"lib": cls.lib, "defs": cls.bare, "old": cls.old, "gone": cls.dropped}
        ledger = {
            "in_scope_aliases": ["lib", "defs", "old"],
            "crg_registered": [{"alias": a, "path": str(p)} for a, p in names.items()],
        }
        path = cls.repo / ".code-review-graph" / "cross-repo-state.json"
        path.write_text(json.dumps(ledger))
        cls.sub = cls.repo / "src"
        cls.sub.mkdir()

    def later(self, command, cwd=None):
        """The answer after this hour's allowance is spent."""
        self.grep(cwd or self.repo, "rg warmUp")
        return self.grep(cwd or self.repo, command)

    def test_a_grep_into_a_sibling_is_denied_with_its_call_sites(self):
        reason = self.denied(self.later(f"grep -rn shipOrder {self.lib}/src"))
        self.assertIn("[lib] CALLER", reason)

    def test_the_scope_holds_from_a_subfolder(self):
        self.denied(self.later(f"grep -rn shipOrder {self.lib}", cwd=self.sub))

    def test_a_definition_without_call_sites_only_advises(self):
        advice = self.context(self.later(f"grep -rn packOrder {self.bare}/src"))
        self.assertIn("not a full usage list", advice)

    def test_a_stale_sibling_warns_and_never_blocks(self):
        advice = self.context(self.later(f"grep -rn oldOrder {self.old}/src"))
        self.assertIn("WARNING: the 'old' graph predates", advice)

    def test_local_hits_never_deny_a_grep_into_a_sibling(self):
        self.denied(self.later("grep -rn localOnly src"))
        self.assertIsNone(self.later(f"grep -rn localOnly {self.lib}/src"))

    def test_a_local_grep_that_matches_a_sibling_only_advises(self):
        self.assertIn("[lib]", self.context(self.later("grep -rn shipOrder src")))

    def test_an_alias_that_left_the_scope_is_never_read(self):
        self.assertIsNone(self.later(f"grep -rn dropOrder {self.dropped}/src"))

    def test_a_read_into_a_sibling_names_the_tool_that_spans_it(self):
        read = {"tool_input": {"file_path": f"{self.lib}/src/a.ts"}}
        advice = self.context(self.fire(self.repo, read, kind="pretool-read"))
        self.assertIn("cross_repo_search_tool (the 'lib' repo's own graph", advice)


class ReadNudge(HookCase):
    @classmethod
    def setUpClass(cls):
        cls.repo = make_repo("reads", ["total"], graphify=["Guide"])

    def read(self, target):
        payload = {"tool_input": {"file_path": target}}
        return self.fire(self.repo, payload, kind="pretool-read")

    def test_a_source_file_is_nudged_every_time(self):
        for _ in range(2):
            self.assertIn("query_graph_tool", self.context(self.read("src/a.ts")))

    def test_other_files_and_the_graph_itself_are_not(self):
        for target in ("README.md", "graphify-out/a.py", ".code-review-graph/b.py"):
            with self.subTest(target):
                self.assertIsNone(self.read(target))


class NeverInTheWay(HookCase):
    @classmethod
    def setUpClass(cls):
        cls.repo = make_repo("sturdy", ["total"])

    def test_a_payload_it_cannot_read_passes(self):
        for payload in ("", "not json", "[]", "null", '{"tool_input": null}'):
            with self.subTest(payload):
                self.assertIsNone(self.fire(self.repo, payload))

    def test_a_broken_graph_passes(self):
        repo = make_repo("broken", ["total"])
        (repo / ".code-review-graph" / "graph.db").write_text("not a database")
        self.grep(repo, "rg warmUp")
        self.assertIsNone(self.grep(repo, "rg total"))

    def test_a_broken_sibling_ledger_only_loses_the_siblings(self):
        repo = make_repo("bad-ledger", ["total"], ["total"])
        entry = {"in_scope_aliases": ["a"], "crg_registered": ["not an object"]}
        number = {
            "in_scope_aliases": ["a"],
            "crg_registered": [{"alias": "a", "path": 5}],
        }
        nameless = {"in_scope_aliases": [None], "crg_registered": [{"path": "/x"}]}
        self.grep(repo, "rg warmUp")
        for ledger in (
            [],
            None,
            "text",
            entry,
            number,
            {"in_scope_aliases": [["a"]]},
            nameless,
        ):
            with self.subTest(ledger):
                path = repo / ".code-review-graph" / "cross-repo-state.json"
                path.write_text(json.dumps(ledger))
                self.assertIn(
                    "src/total.ts:7", self.denied(self.grep(repo, "rg total"))
                )

    def test_an_old_slot_that_cannot_be_removed_does_not_renew_the_allowance(self):
        (Path(self.cache) / "first-dead-2020010100").mkdir()
        self.context(self.grep(self.repo, "rg total"))
        self.denied(self.grep(self.repo, "rg total"))

    def test_the_slots_of_earlier_hours_are_swept(self):
        old = Path(self.cache) / "first-dead-2020010100"
        old.write_text("")
        self.grep(self.repo, "rg total")
        self.assertFalse(old.exists())

    def test_a_cache_that_cannot_be_written_never_blocks(self):
        for _ in range(2):
            out = self.grep(
                self.repo, "rg total", GRAPH_STEER_CACHE=str(HOOKS / "hook.py")
            )
            self.context(out)

    def test_no_python_on_the_path_passes(self):
        bin_dir = SCRATCH / "no-python"
        bin_dir.mkdir()
        for tool in ("bash", "dirname", "cat"):
            (bin_dir / tool).symlink_to(shutil.which(tool))
        self.assertIsNone(self.grep(self.repo, "rg total", PATH=str(bin_dir)))

    def test_firing_leaves_nothing_in_the_hook_folder(self):
        # A fresh copy: this folder is committed in a user's repo, so __pycache__ would show there.
        hooks = SCRATCH / "fresh-hooks"
        shutil.copytree(HOOKS, hooks, ignore=shutil.ignore_patterns("__pycache__"))
        before = sorted(hooks.rglob("*"))
        self.context(self.grep(self.repo, "rg total", hooks=hooks))
        self.assertEqual(sorted(hooks.rglob("*")), before)


if __name__ == "__main__":
    unittest.main()
