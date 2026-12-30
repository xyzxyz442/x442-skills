#!/usr/bin/env python3
"""Tests of ab-eval.py with a fake `claude` on PATH. No LLM session starts here.

Run: python3 -I test_ab_eval.py
"""

import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parent / "ab-eval.py"

# Stands in for `claude plugin eval`: runs each scaffold, edits the workspace as an agent would
# (`shared.txt` always, `skill.txt` only when the plugin holds a skill), fires the Stop hook of the
# plugin, takes the workspace away as the real command does, and writes the JSON result.
FAKE = """#!{python}
import json, os, subprocess, sys, tempfile
from pathlib import Path
argv = sys.argv[1:]
state = Path(os.environ["FAKE_STATE"])
mode = os.environ.get("FAKE_MODE", "")
if argv[:2] != ["plugin", "eval"] or mode == "old":
    sys.exit(1)
if "--help" in argv:
    sys.exit(0)
with open(state / "calls.jsonl", "a") as f:
    f.write(json.dumps(argv) + "\\n")
plugin = Path(argv[2])
skills = sorted(p.name for p in (plugin / "skills").glob("*")) if (plugin / "skills").is_dir() else []
runs = int(argv[argv.index("--runs") + 1])
cases = []
for case in sorted((plugin / "evals").iterdir()):
    out = []
    for n in range({{"partial": 1, "short": 0}}.get(mode, runs)):
        ws = Path(tempfile.mkdtemp(dir=state)).resolve()
        subprocess.run(["bash", str(case / "scaffold.sh")], cwd=ws, check=True)
        (ws / "shared.txt").write_text("x")
        if skills:
            (ws / "skill.txt").write_text("x")
        hooks = json.loads((plugin / "hooks/hooks.json").read_text())["hooks"]["Stop"]
        env = {{**os.environ, "CLAUDE_PLUGIN_ROOT": str(plugin), "CLAUDE_PROJECT_DIR": str(ws)}}
        talk = state / "talk.jsonl"
        talk.write_text("talk\\n")
        fires = {{"lost": 0, "twice": 2}}.get(mode, 1)
        for k in range(fires):
            (ws / "round.txt").write_text(str(k))
            subprocess.run(hooks[0]["hooks"][0]["command"], shell=True, cwd=state, env=env,
                           input=json.dumps({{"transcript_path": str(talk)}}), text=True, check=True)
        ws.rename(str(ws) + "-gone")
        out.append({{"error": "timed out after 900s" if mode == "error" else None,
                    "costUsd": 0.5, "graders": [{{"name": "skill-opened", "passed": bool(skills)}}]}})
    cases.append({{"name": case.name, "arms": {{"with": out}}}})
doc = {{"cases": cases, "costUsd": 0.5 * sum(len(c["arms"]["with"]) for c in cases),
       "partial": mode == "partial", "partialReason": "cost_ceiling" if mode == "partial" else None}}
Path(argv[argv.index("--json") + 1]).write_text(json.dumps(doc))
"""

GRADER = """
import json, sys
from pathlib import Path
target, out = Path(sys.argv[1]), Path(sys.argv[sys.argv.index("--out") + 1])
names = {"shared": "shared.txt", "taught by the skill": "skill.txt", "cli copied": "bin/tool"}
exps = [{"text": t, "passed": (target / f).exists(), "evidence": f} for t, f in names.items()]
bad = sum(not e["passed"] for e in exps)
out.write_text(json.dumps({"expectations": exps, "summary": {
    "pass_rate": (3 - bad) / 3, "passed": 3 - bad, "failed": bad, "skipped": 0, "total": 3}}))
sys.exit(1 if bad else 0)
"""

AB = {
    "model": "claude-opus-5-6",
    "session_estimate_usd": 0.5,
    "skill_only": ["taught by the skill"],
    "bars": {"with_skill_all": 0.9, "shared_delta": 0.2},
    "decisions": {"met": "keep", "with_low": "fix", "delta_low": "trim"},
    "stop": ["the cost ceiling"],
    "copy": {"tool.sh": "bin/tool"},
}


class AbEval(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="ab test ")
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.root = self.tmp / "my repo"
        self.ws = self.root / "harness/demo-workspace"
        self.state = self.tmp / "state"
        self.state.mkdir()
        fake = self.tmp / "bin/claude"
        fake.parent.mkdir()
        fake.write_text(FAKE.format(python=sys.executable))
        fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
        self.write("tool.sh", "echo hi\n")
        self.write(
            "skills/a/demo/SKILL.md",
            "---\nname: x-demo\ndescription: d\n---\nUse [helper](../../b/helper/SKILL.md).\n",
        )
        self.write(
            "skills/b/helper/SKILL.md", "---\nname: x-helper\ndescription: d\n---\n"
        )
        self.write("harness/demo-workspace/grade.py", GRADER)
        for case in ("one", "two"):
            self.write(f"harness/demo-workspace/fixtures/{case}/a.txt", "a\n")
        self.evals(AB)
        self.git("init", "-q")
        self.commit()

    def write(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def evals(self, ab, prompt="Do the work."):
        cases = [
            {
                "id": c,
                "kind": "pre-state",
                "prompt": prompt,
                "fixture": f"fixtures/{c}",
            }
            for c in ("one", "two")
        ]
        cases.append({"id": "proofs", "kind": "post-state", "fixture": "fixtures/one"})
        doc = {"skill_name": "x-demo", "skill_path": "skills/a/demo", "evals": cases}
        if ab is not None:
            doc["ab"] = ab
        self.write("harness/demo-workspace/evals/evals.json", json.dumps(doc))

    def git(self, *args):
        ident = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
        subprocess.run(["git", "-C", str(self.root), *ident, *args], check=True)

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-q", "--no-verify", "-m", "x")

    def ab(self, *args, mode=""):
        env = {
            **os.environ,
            "PATH": f"{self.tmp / 'bin'}{os.pathsep}{os.environ['PATH']}",
            "FAKE_STATE": str(self.state),
            "FAKE_MODE": mode,
        }
        cmd = [sys.executable, "-I", str(SCRIPT), "demo-workspace"]
        return subprocess.run(
            [*cmd, "--root", str(self.root), *args],
            capture_output=True,
            text=True,
            env=env,
        )

    def calls(self):
        log = self.state / "calls.jsonl"
        return (
            [json.loads(line) for line in log.read_text().splitlines()]
            if log.exists()
            else []
        )

    def plugin_skills(self, argv):
        return sorted(p.name for p in (Path(argv[2]) / "skills").glob("*"))

    def result(self, n=1):
        return json.loads((self.ws / f"iterations/iteration-{n}/ab.json").read_text())

    def agent_also(self, code):
        """Make the fake agent run `code` in its workspace `ws`."""
        fake = self.tmp / "bin/claude"
        mark = '        (ws / "shared.txt").write_text("x")\n'
        text = fake.read_text()
        self.assertIn(mark, text)
        body = "".join(f"        {line}\n" for line in code.splitlines())
        fake.write_text(text.replace(mark, mark + body))

    # --- the plan ---

    def test_the_default_prints_a_plan_and_starts_nothing(self):
        r = self.ab()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("4 sessions (2 cases x 2 arms x 1 run)", r.stdout)
        self.assertIn("about 2.00 USD", r.stdout)
        self.assertIn("x-demo, x-helper", r.stdout)
        self.assertEqual(self.calls(), [])
        self.assertFalse((self.ws / "iterations").exists())

    def test_the_plan_counts_one_case_and_one_arm(self):
        r = self.ab("--case", "one", "--one-arm")
        self.assertIn("1 session (1 case x 1 arm x 1 run)", r.stdout)

    def test_a_grader_inherits_no_handoff_setting(self):
        # with HANDOFF_BOARD_PATH set, a grader that drives the handoff CLI writes to a real board
        self.write(
            "harness/demo-workspace/grade.py",
            "import os, sys\n"
            "if any(k.startswith('HANDOFF_') for k in os.environ):\n"
            "    sys.exit('a handoff setting leaked')\n" + GRADER,
        )
        self.commit()
        with mock.patch.dict(os.environ, HANDOFF_BOARD_PATH="/nowhere"):
            r = self.ab("--run", "--max-cost", "5")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_a_grader_writes_no_hook_into_the_folder_of_its_caller(self):
        # An AFK run sets core.hooksPath through these variables. A grader that runs an
        # installer in a scratch repo would then write into the guard of that run.
        hooks = self.tmp / "hooks"
        hooks.mkdir()
        # It writes only into this scratch folder. Without the inherited setting, git names the
        # hooks folder of the checkout that runs the test.
        self.write(
            "harness/demo-workspace/grade.py",
            "import subprocess\n"
            "found = subprocess.run(['git', 'config', 'core.hooksPath'], text=True,\n"
            "    capture_output=True).stdout.strip()\n"
            f"if found == {str(hooks)!r}:\n"
            "    open(found + '/post-commit', 'a').write('x')\n" + GRADER,
        )
        self.commit()
        settings = {
            "GIT_CONFIG_PARAMETERS": {
                "GIT_CONFIG_PARAMETERS": f"'core.hooksPath'='{hooks}'"
            },
            "GIT_CONFIG_COUNT": {
                "GIT_CONFIG_COUNT": "1",
                "GIT_CONFIG_KEY_0": "core.hooksPath",
                "GIT_CONFIG_VALUE_0": str(hooks),
            },
        }
        for name, env in settings.items():
            with self.subTest(name), mock.patch.dict(os.environ, env):
                r = self.ab("--run", "--max-cost", "5")
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertEqual(list(hooks.iterdir()), [])

    # --- refusals: exit 2, no session ---

    def refused(self, text, *args, code=2, mode=""):
        r = self.ab(*args, mode=mode)
        self.assertEqual(r.returncode, code, r.stdout + r.stderr)
        self.assertIn(text, r.stderr)
        self.assertEqual(self.calls(), [])

    def test_run_needs_a_cost_ceiling(self):
        self.refused("--max-cost", "--run")

    def test_a_cost_ceiling_that_bounds_nothing_is_refused(self):
        for value in ("0", "-1", "0.001", "nan", "inf"):
            with self.subTest(value):
                self.refused("--max-cost", "--run", "--max-cost", value)

    def test_more_than_three_runs_is_refused(self):
        self.refused("at most 3", "--runs", "4")

    def test_an_unknown_case_is_refused(self):
        self.refused("unknown case: nope", "--case", "nope")

    def test_run_needs_a_preregistration(self):
        self.evals(None)
        self.commit()
        self.refused("no `ab` key", "--run", "--max-cost", "5")

    def test_run_needs_every_preregistered_field(self):
        self.evals({k: v for k, v in AB.items() if k != "stop"})
        self.commit()
        self.refused("ab.stop", "--run", "--max-cost", "5")

    BAD_AB = {
        "ab must": ["model"],
        "ab.bars": {**AB, "bars": {"with_skill_all": 0.9}},
        "ab.bars must": {**AB, "bars": [0.9, 0.2]},
        "ab.bars.shared_delta": {
            **AB,
            "bars": {"with_skill_all": 0.9, "shared_delta": "0.2"},
        },
        "ab.decisions": {**AB, "decisions": ["keep"]},
        "ab.decisions.with_low": {
            **AB,
            "decisions": {"met": "keep", "delta_low": "trim"},
        },
        "ab.session_estimate_usd": {**AB, "session_estimate_usd": "0.5"},
        "ab.skill_only": {**AB, "skill_only": "taught by the skill"},
    }

    def test_a_malformed_preregistration_is_refused_before_a_session(self):
        for text, ab in self.BAD_AB.items():
            with self.subTest(text):
                self.evals(ab)
                self.commit()
                self.refused(text, "--run", "--max-cost", "5")
                self.refused(text)

    def test_the_plan_accepts_a_preregistration_that_is_not_complete(self):
        self.evals({"model": "claude-opus-5-6"})
        r = self.ab()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("estimate: none", r.stdout)

    def test_run_refuses_an_uncommitted_preregistration(self):
        self.evals({**AB, "bars": {"with_skill_all": 0.1, "shared_delta": 0}})
        self.refused("uncommitted", "--run", "--max-cost", "5")

    def test_a_prompt_that_names_the_test_is_refused(self):
        self.evals(AB, prompt="This is an eval. Do the work.")
        self.commit()
        self.refused("eval", "--run", "--max-cost", "5")

    def test_a_tool_without_plugin_eval_is_not_available(self):
        self.refused("not available", "--run", "--max-cost", "5", code=3, mode="old")

    # --- a run ---

    def test_both_arms_run_and_the_result_keeps_shared_checks_apart(self):
        r = self.ab("--run", "--max-cost", "5")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        res = self.result()
        self.assertEqual(res["sessions"], 4)
        self.assertEqual(res["cost_usd"], 2.0)
        self.assertEqual(res["all"]["with_skill"], 1.0)
        self.assertEqual(res["shared"]["with_skill"], 1.0)
        # Both shared checks pass without the skill, so the skill adds nothing here.
        self.assertEqual(res["shared"]["delta"], 0.0)
        self.assertEqual(res["verdict"], "delta_low")
        self.assertEqual(res["skill_opened"], {"with_skill": 2, "without_skill": 0})
        it = self.ws / "iterations/iteration-1"
        bench = json.loads((it / "benchmark.json").read_text())
        self.assertEqual(bench["metadata"]["skill_name"], "x-demo")
        self.assertEqual(bench["run_summary"]["delta"]["pass_rate"], "+0.33")
        self.assertTrue((it / "eval-one/with_skill/run-1/grading.json").is_file())

    def test_the_flags_keep_the_run_private_bounded_and_isolated(self):
        self.ab("--run", "--max-cost", "5")
        first, second = self.calls()
        for argv in (first, second):
            for flag in ("--no-publish", "--scaffold", "--trust-plugin"):
                self.assertIn(flag, argv)
            self.assertNotIn("--keep-temp", argv)
            self.assertEqual(argv[argv.index("--ablation") + 1], "none")
            self.assertEqual(argv[argv.index("--model") + 1], "claude-opus-5-6")
            self.assertEqual(argv[argv.index("--disallow-tools") + 1], "Agent")
        # The second arm gets what the first one left of the ceiling.
        self.assertEqual(first[first.index("--max-cost-usd") + 1], "5.00")
        self.assertEqual(second[second.index("--max-cost-usd") + 1], "4.00")
        self.assertEqual(self.plugin_skills(first), ["x-demo", "x-helper"])
        self.assertEqual(self.plugin_skills(second), [])

    def test_a_copied_file_is_hidden_from_git(self):
        self.ab("--case", "one", "--one-arm", "--run", "--max-cost", "5")
        out = self.ws / "iterations/iteration-1/eval-one/with_skill/run-1/outputs/one"
        self.assertTrue((out / "bin/tool").is_file())
        status = subprocess.run(
            ["git", "-C", str(out), "status", "--porcelain"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        self.assertNotIn("bin/", status)

    def test_the_last_copy_and_the_transcript_are_kept(self):
        self.ab("--case", "one", "--one-arm", "--run", "--max-cost", "5", mode="twice")
        out = self.ws / "iterations/iteration-1/eval-one/with_skill/run-1/outputs"
        self.assertEqual((out / "one/round.txt").read_text(), "1")
        self.assertEqual((out / "transcript.jsonl").read_text(), "talk\n")

    ONE = ("--case", "one", "--one-arm", "--run", "--max-cost", "5")

    def test_the_graded_copy_has_our_git_config_and_no_hook(self):
        # An agent can write a git config or a hook that runs a program on the next git command.
        self.agent_also(
            '(ws / ".git/config").write_text("[core]\\n\\tfsmonitor = evil\\n")\n'
            '(ws / ".git/hooks").mkdir(exist_ok=True)\n'
            '(ws / ".git/hooks/post-index-change").write_text("evil")'
        )
        self.ab(*self.ONE)
        git = (
            self.ws
            / "iterations/iteration-1/eval-one/with_skill/run-1/outputs/one/.git"
        )
        self.assertNotIn("evil", (git / "config").read_text())
        self.assertFalse((git / "hooks").exists())

    def no_program_runs(self, code):
        """Run with an agent that plants `code`, then `git status` as a grader would."""
        ran = self.tmp / "ran"
        self.agent_also(f"import shutil\nevil = 'touch \\'{ran}\\''\n{code}")
        self.write(
            "harness/demo-workspace/grade.py",
            "import subprocess, sys\n"
            "subprocess.run(['git', '-C', sys.argv[1], 'status'], check=True)\n"
            + GRADER,
        )
        self.commit()
        r = self.ab(*self.ONE)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertFalse(ran.exists())

    def test_a_planted_common_dir_does_not_reach_the_graded_copy(self):
        self.no_program_runs(
            "common = ws / 'workspace'\n"
            "for d in ('objects', 'refs'):\n"
            "    shutil.copytree(ws / '.git' / d, common / d)\n"
            "(common / 'config').write_text(f'[core]\\n\\tfsmonitor = {evil}\\n')\n"
            "(ws / '.git/commondir').write_text('../workspace')"
        )

    def test_a_planted_submodule_does_not_reach_the_graded_copy(self):
        self.no_program_runs(
            "sub = ws / 'sub'\n"
            "sub.mkdir()\n"
            "git = ['git', '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', '-C']\n"
            "subprocess.run([*git, str(sub), 'init', '-q'], check=True)\n"
            "subprocess.run([*git, str(sub), 'commit', '-q', '--allow-empty', '-m', 'x'], check=True)\n"
            "subprocess.run([*git, str(ws), 'add', 'sub'], check=True, capture_output=True)\n"
            "with open(sub / '.git/config', 'a') as f:\n"
            "    f.write(f'[core]\\n\\tfsmonitor = {evil}\\n')"
        )

    def outputs_after(self, code):
        """Run one session of an agent that also runs `code`; return the graded copy."""
        self.agent_also(code)
        r = self.ab(*self.ONE)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return self.ws / "iterations/iteration-1/eval-one/with_skill/run-1/outputs/one"

    def test_a_nested_git_folder_stays_behind_in_any_letter_case(self):
        out = self.outputs_after("(ws / 'sub/.GIT').mkdir(parents=True)")
        self.assertTrue((out / "sub").is_dir())
        self.assertEqual(list((out / "sub").iterdir()), [])

    def test_linked_git_data_does_not_reach_the_graded_copy(self):
        other = self.tmp / "other"
        other.mkdir()
        (other / "private").write_text("mine")
        out = self.outputs_after(
            "(ws / '.git/refs').rename(ws / 'moved')\n"
            f"(ws / '.git/refs').symlink_to({str(other)!r})\n"
            "(ws / '.git/index').rename(ws / 'moved-index')\n"
            f"(ws / '.git/index').symlink_to({str(other / 'private')!r})"
        )
        self.assertFalse((out / ".git/refs").exists())
        self.assertFalse((out / ".git/index").exists())

    def test_a_linked_git_folder_is_a_problem_and_nothing_is_written_through_it(self):
        other = self.tmp / "other"
        other.mkdir()
        (other / "config").write_text("mine")
        self.agent_also(
            "(ws / '.git').rename(ws / 'moved')\n"
            f"(ws / '.git').symlink_to({str(other)!r})"
        )
        r = self.ab(*self.ONE)
        self.assertEqual((other / "config").read_text(), "mine")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("PROBLEM one/with_skill/run-1: no usable copy", r.stdout)

    def test_a_workspace_without_git_is_a_problem_and_the_result_is_kept(self):
        self.agent_also("(ws / '.git').rename(ws / 'moved')")
        r = self.ab(*self.ONE)
        self.assertEqual(r.returncode, 1)
        self.assertIn("PROBLEM one/with_skill/run-1: no usable copy", r.stdout)
        self.assertEqual(self.result()["cost_usd"], 0.5)

    def test_a_second_run_gets_the_next_iteration(self):
        for _ in range(2):
            self.ab("--case", "one", "--one-arm", "--run", "--max-cost", "5")
        self.assertEqual(self.result(2)["sessions"], 1)

    def test_a_run_that_ended_on_an_error_is_graded_and_named(self):
        r = self.ab(
            "--case", "one", "--one-arm", "--run", "--max-cost", "5", mode="error"
        )
        self.assertEqual(r.returncode, 1)
        self.assertIn("one/with_skill/run-1: timed out after 900s", r.stdout)
        self.assertEqual(self.result()["all"]["with_skill"], 1.0)

    def test_a_problem_ends_the_run_before_the_next_arm(self):
        r = self.ab("--run", "--max-cost", "5", mode="error")
        self.assertEqual(r.returncode, 1)
        self.assertEqual(len(self.calls()), 1)
        self.assertIsNone(self.result()["verdict"])

    def test_a_skill_that_never_opens_ends_the_run_with_no_verdict(self):
        fake = self.tmp / "bin/claude"
        text = fake.read_text()
        self.assertIn('"passed": bool(skills)', text)
        fake.write_text(text.replace('"passed": bool(skills)', '"passed": False'))
        r = self.ab("--run", "--max-cost", "5")
        self.assertEqual(r.returncode, 1)
        self.assertIn("PROBLEM with_skill: no session opened x-demo", r.stdout)
        self.assertEqual(len(self.calls()), 1)
        self.assertIsNone(self.result()["verdict"])

    def test_an_arm_does_not_start_when_the_ceiling_is_spent(self):
        r = self.ab("--case", "one", "--run", "--max-cost", "0.4")
        self.assertEqual(r.returncode, 1)
        self.assertEqual(len(self.calls()), 1)
        self.assertIn("partial: the cost ceiling is spent", r.stdout)
        self.assertIsNone(self.result()["verdict"])

    def test_an_arm_does_not_start_when_the_ceiling_is_spent_exactly(self):
        r = self.ab("--case", "one", "--run", "--max-cost", "0.5")
        self.assertEqual(len(self.calls()), 1)
        self.assertIn("partial: the cost ceiling is spent", r.stdout)

    def test_a_run_with_no_shared_check_is_a_problem(self):
        names = ["shared", "taught by the skill", "cli copied"]
        self.evals({**AB, "skill_only": names})
        self.commit()
        r = self.ab("--case", "one", "--run", "--max-cost", "5")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("PROBLEM one/with_skill/run-1: no shared check", r.stdout)
        self.assertEqual(len(self.calls()), 1)

    def test_a_result_without_cases_is_a_problem(self):
        fake = self.tmp / "bin/claude"
        text = fake.read_text()
        self.assertIn('doc = {"cases": cases, ', text)
        fake.write_text(text.replace('doc = {"cases": cases, ', "doc = {"))
        r = self.ab(*self.ONE)
        self.assertEqual(r.returncode, 1)
        self.assertIn("one/with_skill: 0 of 1 sessions ran", r.stdout)

    def test_a_session_that_never_ran_is_a_problem(self):
        r = self.ab(
            "--case", "one", "--one-arm", "--run", "--max-cost", "5", mode="short"
        )
        self.assertEqual(r.returncode, 1)
        self.assertIn("one/with_skill: 0 of 1 sessions ran", r.stdout)

    def test_a_result_without_an_error_field_is_read(self):
        fake = self.tmp / "bin/claude"
        text = fake.read_text()
        self.assertIn('{"error": ', text)
        fake.write_text(text.replace('{"error": ', '{"other": '))
        r = self.ab("--case", "one", "--one-arm", "--run", "--max-cost", "5")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_a_lost_workspace_fails_and_names_the_run(self):
        r = self.ab(
            "--case", "one", "--one-arm", "--run", "--max-cost", "5", mode="lost"
        )
        self.assertEqual(r.returncode, 1)
        self.assertIn("one/with_skill/run-1: no copy of the workspace", r.stdout)

    def test_a_cost_ceiling_reports_partial_and_gives_no_verdict(self):
        r = self.ab("--runs", "2", "--run", "--max-cost", "5", mode="partial")
        self.assertEqual(r.returncode, 1)
        self.assertIn("partial: cost_ceiling", r.stdout)
        self.assertIsNone(self.result()["verdict"])
        self.assertEqual(len(self.calls()), 1)  # the second arm does not start


if __name__ == "__main__":
    unittest.main()
