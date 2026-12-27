#!/usr/bin/env python3
"""Tests for session.py and agent-cap.py, with testdata/fake-claude. No test starts a real claude.

Run: python3 -I test_session.py
"""

from __future__ import annotations

import dataclasses
import fcntl
import inspect
import json
import os
import shlex
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import afkconfig  # noqa: E402
import session  # noqa: E402
import sessionsettings  # noqa: E402

FAKE = str(HERE / "testdata" / "fake-claude")
CAP = HERE / "agent-cap.py"
CEILING = "CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS"
MODEL = afkconfig.Model("claude-sonnet-5-5", "high")


def result_event(**fields) -> dict:
    event = {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "result": "all done",
        "session_id": "sess-1",
        "total_cost_usd": 0.42,
        "num_turns": 7,
        "permission_denials": [],
        "subagent_stats": {"spawned": 3},
    }
    event.update(fields)
    return event


def never() -> None:
    return None


class Case(unittest.TestCase):
    """A scratch folder, a plan and a calls file for each test."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(os.path.realpath(tmp.name))
        self.cwd = self.tmp / "repo one"
        self.cwd.mkdir()
        self.calls = self.tmp / "calls.jsonl"
        patcher = mock.patch.dict(os.environ, {"FAKE_CLAUDE_CALLS": str(self.calls)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def plan(self, *entries) -> None:
        os.environ["FAKE_CLAUDE_PLAN"] = json.dumps(list(entries))

    def spec(self, name="one", **over) -> session.Spec:
        fields = dict(
            role="build",
            prompt="do the work\n",
            cwd=self.cwd,
            model=MODEL,
            env={},
            settings=self.tmp / "settings" / "settings.json",
            usd=10.0,
            minutes=3,
            log=self.tmp / "logs" / f"{name}.jsonl",
        )
        fields.update(over)
        return session.Spec(**fields)

    def go(self, spec=None, tick=never, **kw) -> session.Result:
        kw.setdefault("poll", 0.05)
        kw.setdefault("grace", 0.5)
        return session.run(spec or self.spec(), FAKE, tick, **kw)

    def calls_seen(self) -> list:
        return [json.loads(line) for line in self.calls.read_text().splitlines()]

    def child_pid(self) -> int | None:
        """The pid that the plan entry wrote with `echo $! > child.pid`, once it is there."""
        path = self.cwd / "child.pid"
        text = path.read_text().strip() if path.exists() else ""
        return int(text) if text else None

    def logged(self, spec: session.Spec) -> bool:
        return spec.log.exists() and spec.log.stat().st_size > 0

    def clock_after_output(self, spec: session.Spec):
        """A wall clock that jumps far ahead once the session has written to its log."""
        first = []

        def clock() -> float:
            if not first:
                first.append(1)
                return 1000.0
            return 1000.0 + (10**6 if self.logged(spec) else 0)

        return clock

    def gone(self, pid: int) -> bool:
        """True when the process is gone. A reaped zombie can take a moment."""
        for _ in range(60):
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return True
            time.sleep(0.05)
        return False


class Argv(Case):
    def test_argv_has_every_flag(self):
        cmd = session.argv(self.spec(), "claude")
        self.assertEqual(cmd[:2], ["claude", "-p"])
        for flag, value in (
            ("--output-format", "stream-json"),
            ("--permission-mode", "auto"),
            ("--permission-prompts", "none"),
            ("--disallowedTools", "Workflow"),
            ("--model", "claude-sonnet-5-5"),
            ("--effort", "high"),
            ("--max-budget-usd", "10.0"),
            ("--settings", str(self.tmp / "settings" / "settings.json")),
            ("--name", "afk-build-repo one"),
        ):
            self.assertEqual(cmd[cmd.index(flag) + 1], value, flag)
        self.assertIn("--verbose", cmd)

    def test_argv_never_has_bare(self):
        self.assertNotIn("--bare", session.argv(self.spec(), "claude"))

    def test_the_prompt_is_not_an_argument(self):
        cmd = session.argv(self.spec(prompt="SECRET-BRIEF"), "claude")
        self.assertFalse([c for c in cmd if "SECRET-BRIEF" in c])

    def test_a_flag_follows_the_multi_value_flag(self):
        # --disallowedTools takes a list, so a positional argument after it would join the list.
        cmd = session.argv(self.spec(), "claude")
        after = cmd[cmd.index("--disallowedTools") + 2]
        self.assertTrue(after.startswith("--"), after)

    def test_name_follows_role_and_folder(self):
        spec = self.spec(role="review", cwd=self.tmp / "wt" / "feature-x")
        cmd = session.argv(spec, "claude")
        self.assertEqual(cmd[cmd.index("--name") + 1], "afk-review-feature-x")

    def test_a_schema_is_one_argument_and_is_absent_without_one(self):
        self.assertNotIn("--json-schema", session.argv(self.spec(), "claude"))
        schema = {"type": "object", "required": ["word"]}
        cmd = session.argv(self.spec(schema=schema), "claude")
        self.assertEqual(json.loads(cmd[cmd.index("--json-schema") + 1]), schema)


class Outcome(Case):
    def test_data_is_the_structured_output_of_the_last_result(self):
        self.plan(
            {
                "lines": [
                    result_event(structured_output={"word": "fix"}),
                    result_event(structured_output={"word": "ship"}),
                    result_event(result="a late sub-agent turn"),
                ]
            }
        )
        self.assertEqual(self.go().data, {"word": "ship"})

    def test_data_is_none_on_an_error_result_or_when_it_is_no_object(self):
        good = result_event(structured_output={"word": "ship"})
        for last in (
            result_event(is_error=True, structured_output={"word": "ship"}),
            result_event(structured_output="ship"),
            result_event(),
        ):
            with self.subTest(last=last):
                self.plan({"lines": [last]})
                self.calls.unlink(missing_ok=True)
                self.assertIsNone(self.go().data)
        self.plan({"lines": [good, result_event(is_error=True)]})
        self.calls.unlink(missing_ok=True)
        self.assertIsNone(self.go().data)

    def test_ok_session_reads_cost_turns_and_denials(self):
        event = result_event(
            permission_denials=[
                {
                    "tool_name": "Bash",
                    "tool_input": {"command": "git push origin main"},
                },
                {"tool_name": "Write", "tool_input": {"file_path": "/x"}},
            ]
        )
        self.plan({"lines": [{"type": "system", "subtype": "init"}, event]})
        got = self.go()
        self.assertEqual(got.end, "ok")
        self.assertEqual(got.usd, 0.42)
        self.assertEqual(got.turns, 7)
        self.assertEqual(got.agents, 3)
        self.assertEqual(got.denials, ("Bash git", "Write"))
        self.assertEqual(got.session_id, "sess-1")
        self.assertEqual(got.text, "all done")

    def test_denials_never_hold_the_command_line(self):
        denied = [
            {
                "tool_name": "Bash",
                "tool_input": {"command": "TOKEN=abc123 GIT_X=1 git push"},
            },
            {
                "tool_name": "Bash",
                "tool_input": {"command": 'KEY="k1 k2" /usr/bin/curl -H "k: v9"'},
            },
            {"tool_name": "Bash", "tool_input": {"command": "echo 'unbalanced"}},
            {"tool_name": "Bash", "tool_input": {"command": 'KEY="aa bb'}},
            {"tool_name": "Bash", "tool_input": {"command": 42}},
            {"tool_name": "Bash", "tool_input": {"command": "  "}},
            {"tool_name": "Bash", "tool_input": {"command": "x\n| y"}},
            {"tool_name": "Edit", "tool_input": {"file_path": "/srv/secret"}},
        ]
        self.plan({"lines": [result_event(permission_denials=denied)]})
        got = self.go()
        self.assertEqual(
            got.denials,
            ("Bash git", "Bash curl", "Bash", "Bash", "Bash", "Bash", "Bash x", "Edit"),
        )
        joined = " ".join(got.denials)
        for secret in ("abc123", "k1", "KEY", "v9", "secret", "unbalanced", "bb"):
            self.assertNotIn(secret, joined)

    def test_odd_denials_are_skipped_or_made_safe(self):
        denied = [
            "not a dict",
            {"tool_input": {}},
            {"tool_name": "Evil\nTool|x", "tool_input": {}},
            {"tool_name": "Bash", "tool_input": {"command": "a|b\tc"}},
        ]
        self.plan({"lines": [result_event(permission_denials=denied)]})
        got = self.go()
        self.assertEqual(got.denials, ("Evil?Tool?x", "Bash a?b"))

    def test_error_result_is_error(self):
        self.plan({"lines": [result_event(is_error=True, subtype="error_max_turns")]})
        got = self.go()
        self.assertEqual(got.end, "error")
        self.assertEqual(got.usd, 0.42)
        self.assertEqual(got.turns, 7)

    def test_a_nonzero_exit_is_error_even_with_an_ok_result(self):
        self.plan({"lines": [result_event()], "exit": 3})
        self.assertEqual(self.go().end, "error")

    def test_no_result_event_is_error(self):
        self.plan({"lines": [{"type": "system", "subtype": "init"}, "not json"]})
        got = self.go()
        self.assertEqual(got.end, "error")
        self.assertEqual(
            (got.usd, got.turns, got.agents, got.denials, got.session_id, got.text),
            (None, None, None, (), None, ""),
        )

    def test_a_value_the_log_lacks_is_none(self):
        bare = {"type": "result", "is_error": False}
        self.plan({"lines": [bare]})
        got = self.go()
        self.assertEqual(got.end, "ok")
        self.assertEqual((got.usd, got.turns, got.agents, got.session_id), (None,) * 4)

    def test_bad_numbers_count_as_missing(self):
        event = result_event(
            total_cost_usd=True, num_turns="7", subagent_stats={"spawned": -1}
        )
        self.plan({"lines": [event]})
        got = self.go()
        self.assertEqual((got.usd, got.turns, got.agents), (None, None, None))

    def test_several_result_events_are_joined(self):
        first = result_event(
            num_turns=5,
            total_cost_usd=0.30,
            subagent_stats={"spawned": 2},
            permission_denials=[
                {"tool_name": "Bash", "tool_input": {"command": "gh pr create"}}
            ],
            result="first answer",
        )
        last = result_event(
            num_turns=0,
            total_cost_usd=0.55,
            subagent_stats={"spawned": 4},
            result="",
            session_id="sess-1",
        )
        self.plan({"lines": [first, last]})
        got = self.go()
        self.assertEqual(got.denials, ("Bash gh",))
        self.assertEqual(got.turns, 5)
        self.assertEqual(got.usd, 0.55)
        self.assertEqual(got.agents, 4)
        self.assertEqual(got.text, "first answer")

    def test_a_last_event_without_a_total_keeps_the_earlier_total(self):
        first = result_event(total_cost_usd=0.30)
        last = {"type": "result", "is_error": False, "num_turns": 0}
        self.plan({"lines": [first, last]})
        got = self.go()
        self.assertEqual((got.usd, got.agents), (0.30, 3))

    def test_the_error_flag_of_the_last_event_decides(self):
        self.plan(
            {"lines": [result_event(is_error=True), result_event(is_error=False)]}
        )
        self.assertEqual(self.go().end, "ok")
        self.plan(
            {"lines": [result_event(is_error=False), result_event(is_error=True)]}
        )
        self.assertEqual(self.go(self.spec("two")).end, "error")


class Ends(Case):
    def test_timeout_uses_the_wall_clock(self):
        # The default clock is time.time, so a sleeping Mac counts. The real time barely moves
        # here, and the clock jumps past the limit once the session has written something.
        self.assertIs(
            inspect.signature(session.run).parameters["clock"].default, time.time
        )
        spec = self.spec()
        self.plan(
            {
                "run": "sleep 300 & echo $! > child.pid",
                "lines": [result_event(num_turns=2)],
                "sleep": 60,
            }
        )
        started = time.monotonic()
        got = self.go(spec, clock=self.clock_after_output(spec))
        self.assertLess(time.monotonic() - started, 10)
        self.assertEqual((got.end, got.usd, got.turns), ("timeout", 0.42, 2))
        self.assertTrue(self.gone(self.child_pid()))

    def test_the_limit_is_the_minutes_of_the_spec(self):
        readings = iter([1000.0, 1000.0 + 59, 1000.0 + 61])
        self.plan({"sleep": 60})
        got = self.go(self.spec(minutes=1), clock=lambda: next(readings))
        self.assertEqual(got.end, "timeout")

    def test_tick_can_end_the_session(self):
        self.plan({"run": "sleep 300 & echo $! > child.pid", "sleep": 60})
        stop = lambda: "hard-stop" if self.child_pid() else None  # noqa: E731
        got = self.go(tick=stop, tick_seconds=0)
        self.assertEqual(got.end, "hard-stop")
        self.assertTrue(self.gone(self.child_pid()))

    def test_tick_none_lets_the_session_finish(self):
        self.plan({"sleep": 0.3, "lines": [result_event()]})
        ticks = []
        got = self.go(tick=lambda: ticks.append(1), tick_seconds=0)
        self.assertEqual(got.end, "ok")
        self.assertTrue(ticks)

    def test_tick_waits_for_its_interval(self):
        self.plan({"sleep": 0.3, "lines": [result_event()]})
        ticks = []
        self.go(tick=lambda: ticks.append(1), tick_seconds=300)
        self.assertEqual(ticks, [])

    def test_a_child_left_after_a_normal_end_is_killed(self):
        self.plan({"run": "sleep 300 & echo $! > child.pid", "lines": [result_event()]})
        got = self.go()
        self.assertEqual(got.end, "ok")
        self.assertTrue(self.gone(self.child_pid()))

    def test_a_session_that_ignores_sigterm_is_killed_after_the_grace(self):
        spec = self.spec()
        self.plan({"ignore_term": True, "lines": ["ready"], "sleep": 60})
        stop = lambda: "stopped" if self.logged(spec) else None  # noqa: E731
        started = time.monotonic()
        got = self.go(spec, tick=stop, tick_seconds=0, grace=0.3)
        self.assertEqual(got.end, "stopped")
        self.assertLess(time.monotonic() - started, 10)

    def test_a_raising_tick_stops_the_session_and_raises_again(self):
        self.plan({"run": "sleep 300 & echo $! > child.pid", "sleep": 60})

        def boom():
            if self.child_pid():
                raise RuntimeError("tick failed")

        with self.assertRaisesRegex(RuntimeError, "tick failed"):
            self.go(tick=boom, tick_seconds=0)
        self.assertTrue(self.gone(self.child_pid()))

    def test_an_interrupt_stops_the_session_and_raises_again(self):
        self.plan({"run": "sleep 300 & echo $! > child.pid", "sleep": 60})

        def interrupt():
            if self.child_pid():
                raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            self.go(tick=interrupt, tick_seconds=0)
        self.assertTrue(self.gone(self.child_pid()))


class Process(Case):
    def test_the_prompt_reaches_stdin_and_the_folder_is_the_cwd(self):
        prompt = "line one\n" + "x" * 2_000_000  # bigger than any pipe buffer
        self.plan({"lines": [result_event()]})
        self.go(self.spec(prompt=prompt))
        (call,) = self.calls_seen()
        self.assertEqual(call["prompt"], prompt)
        self.assertEqual(call["cwd"], str(self.cwd))

    def test_the_child_gets_the_environment_the_spec_and_the_ceiling(self):
        self.plan({"lines": [result_event()]})
        spec = self.spec(
            minutes=90, env={"AFK_GUARD_REF": "wip/x", "PLAIN_VAR": "hunter2"}
        )
        with mock.patch.dict(os.environ, {"FAKE_OUTER": "seen", "OUTER_SECRET": "x"}):
            self.go(spec)
        (call,) = self.calls_seen()
        self.assertEqual(call["env"][CEILING], str(90 * 60 * 1000))
        self.assertEqual(call["env"]["AFK_GUARD_REF"], "wip/x")
        self.assertEqual(call["env"]["FAKE_OUTER"], "seen")
        self.assertIn("PLAIN_VAR", call["env_names"])
        self.assertIn("OUTER_SECRET", call["env_names"])

    def test_the_ceiling_cannot_be_overridden_by_the_spec(self):
        self.plan({"lines": [result_event()]})
        self.go(self.spec(minutes=2, env={CEILING: "1"}))
        (call,) = self.calls_seen()
        self.assertEqual(call["env"][CEILING], "120000")

    def test_fake_claude_writes_no_secret_value(self):
        self.plan({"lines": [result_event()]})
        spec = self.spec(env={"ANTHROPIC_API_KEY": "sk-not-a-real-key"})
        with mock.patch.dict(os.environ, {"GH_TOKEN": "ghp_not-a-real-token"}):
            self.go(spec)
        text = self.calls.read_text()
        self.assertIn("ANTHROPIC_API_KEY", text)
        self.assertIn("GH_TOKEN", text)
        self.assertNotIn("sk-not-a-real-key", text)
        self.assertNotIn("ghp_not-a-real-token", text)

    def test_the_log_holds_stdout_and_a_sibling_file_holds_stderr(self):
        self.plan({"lines": [result_event()], "stderr": "a warning"})
        spec = self.spec()
        self.go(spec)
        err = session.err_path(spec.log)
        self.assertEqual(err, spec.log.with_name("one.jsonl.err"))
        self.assertIn('"type": "result"', spec.log.read_text())
        self.assertNotIn("warning", spec.log.read_text())
        self.assertEqual(err.read_text().strip(), "a warning")

    def test_log_modes_are_private(self):
        self.plan({"lines": [result_event()], "stderr": "x"})
        spec = self.spec()
        old = os.umask(0o000)  # a loose umask must not widen the modes
        self.addCleanup(os.umask, old)
        self.go(spec)
        mode = lambda p: stat.S_IMODE(p.stat().st_mode)  # noqa: E731
        self.assertEqual(mode(spec.log.parent), 0o700)
        self.assertEqual(mode(spec.log), 0o600)
        self.assertEqual(mode(session.err_path(spec.log)), 0o600)

    def test_several_calls_read_the_plan_in_order(self):
        self.plan(
            {"lines": [result_event(result="first")]},
            {"lines": [result_event(result="second")], "exit": 1},
        )
        one = self.go(self.spec("one"))
        two = self.go(self.spec("two"))
        self.assertEqual((one.end, one.text), ("ok", "first"))
        self.assertEqual((two.end, two.text), ("error", "second"))
        self.assertEqual([c["index"] for c in self.calls_seen()], [0, 1])

    def test_a_call_past_the_plan_is_an_error(self):
        self.plan()
        self.assertEqual(self.go().end, "error")


class Cap(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.count = self.tmp / "count"

    def start(self, count=None, cap="20", stdin="{}", hold=False):
        """Start the hook. With hold, it waits on stdin until `release`, so a test can line them up."""
        proc = subprocess.Popen(
            [sys.executable, "-I", str(CAP), str(count or self.count), cap],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        if not hold:
            self.release(proc, stdin)
        return proc

    def release(self, proc, stdin="{}"):
        proc.stdin.write(stdin)
        proc.stdin.close()

    def finish(self, proc):
        out = proc.stdout.read()
        err = proc.stderr.read()
        proc.wait()
        proc.stdout.close()
        proc.stderr.close()
        return proc.returncode, out, err

    def test_cap_denies_call_21(self):
        # The hooks wait on stdin, and then run at the same moment, as parallel calls do.
        procs = [self.start(hold=True) for _ in range(21)]
        for proc in procs:
            self.release(proc)
        results = [self.finish(p) for p in procs]
        denied = [r for r in results if r[1].strip()]
        self.assertEqual(len(denied), 1)
        self.assertEqual({r[0] for r in results}, {0})
        self.assertEqual(len(self.count.read_text().splitlines()), 21)
        reply = json.loads(denied[0][1])
        decision = reply["hookSpecificOutput"]
        self.assertEqual(decision["hookEventName"], "PreToolUse")
        self.assertEqual(decision["permissionDecision"], "deny")
        self.assertIn("20", decision["permissionDecisionReason"])

    def test_the_count_waits_for_the_lock(self):
        # A parallel call must not read the count while another call writes it.
        with open(self.count, "a+") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            proc = self.start()
            time.sleep(0.5)
            self.assertIsNone(proc.poll())
            fcntl.flock(held, fcntl.LOCK_UN)
        self.assertEqual(self.finish(proc), (0, "", ""))

    def test_an_allowed_call_prints_nothing(self):
        code, out, err = self.finish(self.start(cap="2"))
        self.assertEqual((code, out, err), (0, "", ""))

    def test_every_call_above_the_cap_is_denied(self):
        results = [self.finish(self.start(cap="1")) for _ in range(4)]
        self.assertEqual([bool(r[1]) for r in results], [False, True, True, True])

    def test_an_error_denies(self):
        bad = self.tmp / "no-such-folder" / "count"
        for kwargs in (
            {"count": bad},
            {"cap": "twenty"},
            {"cap": ""},
        ):
            code, out, _ = self.finish(self.start(**kwargs))
            self.assertEqual(code, 0, kwargs)
            decision = json.loads(out)["hookSpecificOutput"]
            self.assertEqual(decision["permissionDecision"], "deny", kwargs)

    def test_missing_arguments_deny(self):
        proc = subprocess.run(
            [sys.executable, "-I", str(CAP)],
            input="{}",
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0)
        decision = json.loads(proc.stdout)["hookSpecificOutput"]
        self.assertEqual(decision["permissionDecision"], "deny")


class Settings(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dest = Path(tmp.name) / "a folder" / "settings.json"
        self.cfg = afkconfig.load(Path(tmp.name), Path(tmp.name))

    def written(self) -> dict:
        return self.written_at(self.dest)

    def written_at(self, path: Path) -> dict:
        return json.loads(path.read_text())

    def test_settings_deny_push(self):
        self.assertEqual(sessionsettings.write_settings(self.dest, self.cfg), self.dest)
        deny = self.written()["permissions"]["deny"]
        self.assertEqual(
            deny,
            [
                "Bash(git push)",
                "Bash(git push *)",
                "Bash(gh pr *)",
                "Bash(gh release *)",
                "Bash(npm publish *)",
                "Bash(pnpm publish *)",
                "Bash(yarn publish *)",
                "Bash(cargo publish *)",
                "Bash(uv publish *)",
                "Bash(pnpm run release*)",
            ],
        )

    def test_a_read_only_session_denies_the_edit_tools(self):
        sessionsettings.write_settings(self.dest, self.cfg)
        self.assertNotIn("Edit", self.written()["permissions"]["deny"])
        sessionsettings.write_settings(self.dest, self.cfg, read_only=True)
        deny = self.written()["permissions"]["deny"]
        for rule in ("Edit", "Write", "NotebookEdit", "Bash(git push *)"):
            self.assertIn(rule, deny)

    def test_only_a_read_only_session_turns_the_listed_plugins_off(self):
        # a memory plugin hands the notes of the build session to the review
        cfg = dataclasses.replace(self.cfg, review_plugins_off=("mem@acme",))
        sessionsettings.write_settings(self.dest, cfg)
        self.assertNotIn("enabledPlugins", self.written())
        sessionsettings.write_settings(self.dest, cfg, read_only=True)
        self.assertEqual(self.written()["enabledPlugins"], {"mem@acme": False})
        sessionsettings.write_settings(self.dest, self.cfg, read_only=True)
        self.assertNotIn("enabledPlugins", self.written())

    def test_the_cap_of_a_session_can_be_lower_than_the_config(self):
        sessionsettings.write_settings(self.dest, self.cfg, agents=2)
        (rule,) = self.written()["hooks"]["PreToolUse"]
        self.assertEqual(shlex.split(rule["hooks"][0]["command"])[-1], "2")

    def test_the_file_holds_only_permissions_and_hooks(self):
        sessionsettings.write_settings(self.dest, self.cfg)
        self.assertEqual(set(self.written()), {"permissions", "hooks"})
        self.assertEqual(set(self.written()["permissions"]), {"deny"})

    def test_the_file_is_private_even_with_a_loose_umask(self):
        old = os.umask(0o000)
        self.addCleanup(os.umask, old)
        sessionsettings.write_settings(self.dest, self.cfg)
        self.assertEqual(stat.S_IMODE(self.dest.stat().st_mode), 0o600)

    def test_the_cap_hook_is_wired_on_agent_calls(self):
        sessionsettings.write_settings(self.dest, self.cfg)
        (entry,) = self.written()["hooks"]["PreToolUse"]
        self.assertEqual(entry["matcher"], "Agent|Task")
        (hook,) = entry["hooks"]
        self.assertEqual(hook["type"], "command")
        words = shlex.split(hook["command"])
        self.assertEqual(words[:2], [sys.executable, "-I"])
        self.assertEqual(Path(words[2]), CAP)
        self.assertEqual(Path(words[3]), self.dest.parent / "agent-count")
        self.assertEqual(words[4], str(self.cfg.agents_per_session))

    def test_the_hook_command_runs_from_a_folder_with_a_space(self):
        cfg = dataclasses.replace(self.cfg, agents_per_session=1)
        sessionsettings.write_settings(self.dest, cfg)
        command = self.written()["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
        outs = [
            subprocess.run(
                ["sh", "-c", command], input="{}", capture_output=True, text=True
            )
            for _ in range(2)
        ]
        self.assertEqual([o.returncode for o in outs], [0, 0])
        self.assertEqual(outs[0].stdout, "")
        self.assertIn("deny", outs[1].stdout)

    def test_the_hook_command_needs_no_python_on_the_path(self):
        # Exit code 127 would not block, so a bare python3 off the PATH would let every call pass.
        cfg = dataclasses.replace(self.cfg, agents_per_session=1)
        sessionsettings.write_settings(self.dest, cfg)
        command = self.written()["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
        outs = [
            subprocess.run(
                ["/bin/sh", "-c", command],
                input="{}",
                capture_output=True,
                text=True,
                env={"PATH": ""},
                check=False,
            )
            for _ in range(2)
        ]
        self.assertEqual([o.returncode for o in outs], [0, 0])
        self.assertEqual(outs[0].stdout, "")
        self.assertIn("deny", outs[1].stdout)

    def test_no_interpreter_path_is_an_error(self):
        with mock.patch.object(sys, "executable", ""):
            with self.assertRaisesRegex(RuntimeError, "interpreter"):
                sessionsettings.write_settings(self.dest, self.cfg)
        self.assertFalse(self.dest.exists())

    def test_a_relative_dest_gives_an_absolute_count_path(self):
        old = os.getcwd()
        os.chdir(self.dest.parent.parent)
        self.addCleanup(os.chdir, old)
        rel = Path("rel") / "settings.json"
        got = sessionsettings.write_settings(rel, self.cfg)
        self.assertTrue(got.is_absolute())
        self.assertEqual(got, Path(os.getcwd()) / rel)
        words = shlex.split(
            self.written_at(got)["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
        )
        self.assertEqual(Path(words[3]), Path(os.getcwd()) / "rel" / "agent-count")

    def test_a_new_session_starts_its_count_at_zero(self):
        sessionsettings.write_settings(self.dest, self.cfg)
        count = self.dest.parent / "agent-count"
        count.write_text("x\n" * 50)
        sessionsettings.write_settings(self.dest, self.cfg)
        self.assertEqual(count.read_text(), "")


if __name__ == "__main__":
    unittest.main()
