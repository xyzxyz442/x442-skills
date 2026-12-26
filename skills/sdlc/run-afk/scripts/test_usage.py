#!/usr/bin/env python3
"""Tests for usage.py, against small fixtures and stub executables. No test starts a real claude.

Run: python3 -I test_usage.py
"""

from __future__ import annotations

import contextlib
import dataclasses
import json
import os
import signal
import stat
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import afkconfig  # noqa: E402
import usage  # noqa: E402

DATA = HERE / "testdata"
NOW = datetime(2026, 12, 24, 18, 0, tzinfo=timezone.utc)
DEADLINE = NOW + timedelta(hours=10)
SESSION_RESET = datetime(2026, 12, 24, 20, 10, tzinfo=timezone.utc)
FABLE = "claude-fable-5-2"
SONNET = "claude-sonnet-5-5"


def fixture(name: str) -> str:
    return (DATA / name).read_text()


def limit(
    kind, percent, group="weekly", resets="2026-12-29T20:00:00+00:00", model=None
):
    scope = {"model": {"display_name": model}} if model else None
    return {
        "kind": kind,
        "group": group,
        "percent": percent,
        "resets_at": resets,
        "scope": scope,
    }


def session(percent, resets="2026-12-24T20:10:00+00:00"):
    return limit("session", percent, group="session", resets=resets)


def stream(limits, api_key_source="none") -> str:
    init = {"type": "system", "subtype": "init", "apiKeySource": api_key_source}
    report = {"type": "assistant", "usage_report": {"rate_limits": {"limits": limits}}}
    return json.dumps(init) + "\n" + json.dumps(report) + "\n"


def usage_of(limits) -> usage.Usage:
    return usage.parse(stream(limits))


class Parse(unittest.TestCase):
    def test_parse_reads_the_three_rows(self):
        u = usage.parse(fixture("usage-subscription.jsonl"))
        self.assertEqual(
            [(r.kind, r.percent, r.model) for r in u.rows],
            [
                ("session", 41, None),
                ("weekly_all", 14, None),
                ("weekly_scoped", 0, "Fable"),
            ],
        )
        self.assertEqual(u.rows[0].resets_at, SESSION_RESET)
        self.assertEqual(
            u.rows[1].resets_at, datetime(2026, 12, 29, 20, 0, tzinfo=timezone.utc)
        )
        self.assertIsNotNone(u.rows[0].resets_at.tzinfo)

    def test_api_key_has_no_rows(self):
        self.assertIsNone(usage.parse(fixture("usage-api-key.jsonl")).rows)

    def test_a_trailing_z_is_utc(self):
        u = usage_of([session(10, resets="2026-12-24T20:10:00Z")])
        self.assertEqual(u.rows[0].resets_at, SESSION_RESET)

    def test_an_offset_is_kept_as_the_same_instant(self):
        u = usage_of([session(10, resets="2026-12-25T03:10:00+07:00")])
        self.assertEqual(u.rows[0].resets_at, SESSION_RESET)

    def test_a_missing_reset_is_none(self):
        self.assertIsNone(usage_of([session(10, resets=None)]).rows[0].resets_at)

    def test_a_reset_without_an_offset_raises(self):
        with self.assertRaises(usage.UsageError):
            usage_of([session(10, resets="2026-12-24T20:10:00")])

    def test_null_limits_on_a_subscription_raise(self):
        text = fixture("usage-api-key.jsonl").replace("ANTHROPIC_API_KEY", "none")
        with self.assertRaises(usage.UsageError):
            usage.parse(text)

    def test_null_limits_without_an_init_event_raise(self):
        line = json.dumps({"type": "assistant", "usage_report": {"rate_limits": None}})
        with self.assertRaises(usage.UsageError):
            usage.parse(line + "\n")

    def test_null_percent_raises(self):
        with self.assertRaises(usage.UsageError):
            usage_of([limit("weekly_all", None)])

    def test_a_non_number_percent_raises(self):
        for bad in ("41", True, float("nan")):
            with self.subTest(bad=bad), self.assertRaises(usage.UsageError):
                usage.parse(stream([limit("weekly_all", bad)]))

    def test_a_negative_percent_raises(self):
        with self.assertRaises(usage.UsageError) as cm:
            usage_of([limit("weekly_all", -1)])
        self.assertIn("below 0", str(cm.exception))

    def test_a_percent_above_100_is_kept(self):
        self.assertEqual(usage_of([limit("weekly_all", 130)]).rows[0].percent, 130)

    def test_a_bad_percent_message_does_not_echo_the_value(self):
        for bad in ("SECRET-MARKER-VALUE", True, float("nan")):
            with self.subTest(bad=bad), self.assertRaises(usage.UsageError) as cm:
                usage_of([limit("weekly_all", bad)])
            self.assertNotIn("MARKER", str(cm.exception))

    def test_a_long_kind_is_cut_in_an_error_message(self):
        with self.assertRaises(usage.UsageError) as cm:
            usage_of([limit("k" * 200, None)])
        self.assertIn("k" * 40, str(cm.exception))
        self.assertNotIn("k" * 41, str(cm.exception))

    def test_no_report_event_raises(self):
        init = json.dumps({"type": "system", "subtype": "init", "apiKeySource": "none"})
        with self.assertRaises(usage.UsageError):
            usage.parse(init + "\n")

    def test_a_malformed_limits_list_raises(self):
        line = json.dumps(
            {"type": "assistant", "usage_report": {"rate_limits": {"limits": 3}}}
        )
        with self.assertRaises(usage.UsageError):
            usage.parse(line + "\n")

    def test_lines_that_are_not_json_are_skipped(self):
        u = usage.parse("noise\n" + fixture("usage-subscription.jsonl"))
        self.assertEqual(len(u.rows), 3)


class Week(unittest.TestCase):
    def test_week_is_the_highest_applicable_weekly_row(self):
        u = usage_of(
            [
                session(90),
                limit("weekly_all", 14),
                limit("weekly_scoped", 30, model="Fable"),
            ]
        )
        self.assertEqual(usage.week(u, FABLE), 30)
        self.assertEqual(usage.week(u, SONNET), 14)

    def test_week_is_none_without_a_weekly_row(self):
        self.assertIsNone(usage.week(usage_of([session(10)]), SONNET))
        self.assertIsNone(usage.week(usage.Usage(None), SONNET))


class SessionReading(unittest.TestCase):
    def test_session_is_the_highest_applicable_session_row(self):
        u = usage_of(
            [
                session(41),
                limit("session_scoped", 70, group="session", model="Fable"),
                limit("weekly_all", 90),
            ]
        )
        self.assertEqual(usage.session(u, FABLE), 70)
        self.assertEqual(usage.session(u, SONNET), 41)

    def test_session_is_none_without_a_session_row(self):
        self.assertIsNone(usage.session(usage_of([limit("weekly_all", 14)]), SONNET))
        self.assertIsNone(usage.session(usage.Usage(None), SONNET))


class Decide(unittest.TestCase):
    def setUp(self):
        root = Path(tempfile.mkdtemp())
        (root / "home").mkdir()
        (root / "work").mkdir()
        self.cfg = afkconfig.load(root / "work", root / "home")

    def decide(
        self,
        u,
        *,
        model=SONNET,
        week_start=None,
        expected=None,
        spent=0.0,
        cfg=None,
        deadline=DEADLINE,
    ):
        return usage.decide(
            u,
            cfg or self.cfg,
            model=model,
            week_start=week_start,
            expected=expected or {},
            spent_usd=spent,
            now=NOW,
            deadline=deadline,
        )

    def test_go_below_every_ceiling(self):
        d = self.decide(usage.parse(fixture("usage-subscription.jsonl")))
        self.assertEqual(d.action, "go")
        self.assertIsNone(d.until)

    def test_session_at_80_waits_for_the_reset(self):
        d = self.decide(usage_of([session(80), limit("weekly_all", 14)]))
        self.assertEqual(d.action, "wait")
        self.assertEqual(d.until, SESSION_RESET)
        self.assertIn("session", d.reason)
        self.assertIn("80", d.reason)

    def test_session_at_79_goes(self):
        self.assertEqual(
            self.decide(usage_of([session(79), limit("weekly_all", 14)])).action, "go"
        )

    def test_session_wait_past_the_deadline_stops(self):
        d = self.decide(
            usage_of([session(85), limit("weekly_all", 14)]),
            deadline=NOW + timedelta(hours=1),
        )
        self.assertEqual(d.action, "stop")

    def test_session_wait_with_no_reset_time_stops(self):
        self.assertEqual(
            self.decide(
                usage_of([session(85, resets=None), limit("weekly_all", 14)])
            ).action,
            "stop",
        )

    def test_session_on_reach_stop_stops(self):
        cfg = dataclasses.replace(self.cfg, session_on_reach="stop")
        self.assertEqual(
            self.decide(
                usage_of([session(85), limit("weekly_all", 14)]), cfg=cfg
            ).action,
            "stop",
        )

    def test_expected_use_is_added(self):
        u = usage_of([session(70), limit("weekly_all", 14)])
        self.assertEqual(self.decide(u).action, "go")
        d = self.decide(u, expected={"session": 12})
        self.assertEqual(d.action, "wait")
        self.assertIn("12", d.reason)

    def test_week_at_60_stops(self):
        d = self.decide(usage_of([session(10), limit("weekly_all", 60)]))
        self.assertEqual(d.action, "stop")
        self.assertIn("weekly_all", d.reason)
        self.assertIn("60", d.reason)

    def test_week_at_59_goes(self):
        self.assertEqual(
            self.decide(usage_of([session(10), limit("weekly_all", 59)])).action, "go"
        )

    def test_expected_weekly_use_is_added(self):
        u = usage_of([session(10), limit("weekly_all", 50)])
        self.assertEqual(self.decide(u, expected={"weekly": 9}).action, "go")
        self.assertEqual(self.decide(u, expected={"weekly": 10}).action, "stop")

    def test_run_that_used_15_points_stops(self):
        u = usage_of([session(10), limit("weekly_all", 29)])
        d = self.decide(u, week_start=14)
        self.assertEqual(d.action, "stop")
        self.assertIn("15", d.reason)

    def test_run_that_used_14_points_goes(self):
        u = usage_of([session(10), limit("weekly_all", 28)])
        self.assertEqual(self.decide(u, week_start=14).action, "go")

    def test_unmeasured_week_start_skips_the_run_budget(self):
        u = usage_of([session(10), limit("weekly_all", 50)])
        self.assertEqual(self.decide(u, week_start=None).action, "go")

    def test_unmeasured_week_start_keeps_the_weekly_ceiling(self):
        u = usage_of([session(10), limit("weekly_all", 60)])
        self.assertEqual(self.decide(u, week_start=None).action, "stop")

    def test_a_weekly_stop_beats_a_session_wait(self):
        u = usage_of([session(85), limit("weekly_all", 61)])
        self.assertEqual(self.decide(u).action, "stop")

    def test_scoped_row_counts_only_for_its_model(self):
        u = usage_of(
            [
                session(10),
                limit("weekly_all", 14),
                limit("weekly_scoped", 99, model="Fable"),
            ]
        )
        self.assertEqual(self.decide(u, model=FABLE).action, "stop")
        self.assertEqual(self.decide(u, model=SONNET).action, "go")

    def test_unknown_group_counts_as_weekly(self):
        u = usage_of([limit("monthly_pool", 99, group="monthly")])
        d = self.decide(u)
        self.assertEqual(d.action, "stop")
        self.assertIn("monthly_pool", d.reason)

    def test_a_row_built_by_hand_without_a_group_counts_by_its_kind(self):
        u = usage.Usage(
            (
                usage.Row("session", 85, SESSION_RESET, None),
                usage.Row("weekly_all", 14, None, None),
            )
        )
        self.assertEqual(self.decide(u).action, "wait")

    def test_an_empty_report_stops_as_unknown(self):
        d = self.decide(usage_of([]))
        self.assertEqual(d.action, "stop")
        self.assertIn("session", d.reason)
        self.assertIn("weekly", d.reason)
        self.assertIn("unknown", d.reason)

    def test_a_session_only_report_stops_as_unknown_weekly(self):
        d = self.decide(usage_of([session(10)]))
        self.assertEqual(d.action, "stop")
        self.assertIn("weekly use is unknown", d.reason)

    def test_a_weekly_only_report_stops_as_unknown_session(self):
        d = self.decide(usage_of([limit("weekly_all", 14)]))
        self.assertEqual(d.action, "stop")
        self.assertIn("session use is unknown", d.reason)

    def test_only_a_scoped_weekly_row_of_another_model_stops_as_unknown(self):
        u = usage_of([session(10), limit("weekly_scoped", 0, model="Fable")])
        self.assertEqual(self.decide(u, model=FABLE).action, "go")
        d = self.decide(u, model=SONNET)
        self.assertEqual(d.action, "stop")
        self.assertIn("weekly use is unknown", d.reason)

    def test_a_missing_meter_does_not_hide_a_stop_that_can_run(self):
        d = self.decide(usage_of([limit("weekly_all", 61)]))
        self.assertEqual(d.action, "stop")
        self.assertIn("weekly_all", d.reason)

    def test_a_session_wait_with_a_missing_weekly_meter_stops(self):
        d = self.decide(usage_of([session(85)]))
        self.assertEqual(d.action, "stop")
        self.assertIn("weekly use is unknown", d.reason)

    def test_a_past_reset_waits_one_minute_from_now(self):
        past = "2026-12-24T17:00:00+00:00"
        d = self.decide(usage_of([session(85, resets=past), limit("weekly_all", 14)]))
        self.assertEqual(d.action, "wait")
        self.assertEqual(d.until, NOW + timedelta(seconds=usage.MIN_WAIT_SECONDS))
        self.assertEqual(usage.MIN_WAIT_SECONDS, 60)

    def test_a_past_reset_with_the_deadline_under_a_minute_away_stops(self):
        past = "2026-12-24T17:00:00+00:00"
        u = usage_of([session(85, resets=past), limit("weekly_all", 14)])
        d = self.decide(u, deadline=NOW + timedelta(seconds=59))
        self.assertEqual(d.action, "stop")

    def test_api_key_needs_usd_per_run(self):
        with self.assertRaises(usage.UsageError):
            self.decide(usage.Usage(None))

    def test_api_key_stops_at_usd_per_run(self):
        cfg = dataclasses.replace(self.cfg, usd_per_run=25.0, usd_per_session=10.0)
        self.assertEqual(
            self.decide(usage.Usage(None), spent=15.0, cfg=cfg).action, "go"
        )
        d = self.decide(usage.Usage(None), spent=15.01, cfg=cfg)
        self.assertEqual(d.action, "stop")
        self.assertIn("25", d.reason)

    def test_a_plan_account_stops_at_usd_per_run_too(self):
        cfg = dataclasses.replace(self.cfg, usd_per_run=25.0, usd_per_session=10.0)
        u = usage.parse(fixture("usage-subscription.jsonl"))
        self.assertEqual(self.decide(u, spent=15.0, cfg=cfg).action, "go")
        d = self.decide(u, spent=15.01, cfg=cfg)
        self.assertEqual(d.action, "stop")
        self.assertIn("25", d.reason)

    def test_a_plan_account_needs_no_usd_per_run(self):
        self.assertIsNone(self.cfg.usd_per_run)
        u = usage.parse(fixture("usage-subscription.jsonl"))
        self.assertEqual(self.decide(u, spent=999.0).action, "go")


class HardStop(unittest.TestCase):
    def setUp(self):
        root = Path(tempfile.mkdtemp())
        (root / "home").mkdir()
        (root / "work").mkdir()
        self.cfg = afkconfig.load(root / "work", root / "home")

    def test_hard_stop_at_95(self):
        self.assertTrue(usage.over_hard_stop(usage_of([session(95)]), self.cfg, SONNET))
        self.assertTrue(
            usage.over_hard_stop(usage_of([limit("weekly_all", 96)]), self.cfg, SONNET)
        )
        self.assertFalse(
            usage.over_hard_stop(
                usage_of([session(94), limit("weekly_all", 94)]), self.cfg, SONNET
            )
        )

    def test_hard_stop_respects_the_model_scope(self):
        u = usage_of([limit("weekly_scoped", 99, model="Fable")])
        self.assertTrue(usage.over_hard_stop(u, self.cfg, FABLE))
        self.assertFalse(usage.over_hard_stop(u, self.cfg, SONNET))

    def test_hard_stop_follows_the_config(self):
        cfg = dataclasses.replace(self.cfg, hard_stop=50)
        self.assertTrue(usage.over_hard_stop(usage_of([session(50)]), cfg, SONNET))

    def test_no_rows_is_never_over(self):
        self.assertFalse(usage.over_hard_stop(usage.Usage(None), self.cfg, SONNET))


class Read(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())

    def stub(self, name: str, body: str) -> str:
        path = self.dir / name
        path.write_text("#!/bin/sh\n" + body)
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
        return str(path)

    def test_read_runs_usage_and_parses_the_output(self):
        args = self.dir / "args.txt"
        stdin = self.dir / "stdin.txt"
        claude = self.stub(
            "claude",
            f'printf "%s\\n" "$@" > "{args}"\ncat > "{stdin}"\ncat "{DATA / "usage-subscription.jsonl"}"\n',
        )
        u = usage.read(claude)
        self.assertEqual(len(u.rows), 3)
        self.assertEqual(
            args.read_text().split("\n")[:-1],
            [
                "-p",
                "/usage",
                "--output-format",
                "stream-json",
                "--verbose",
                "--no-session-persistence",
                "--setting-sources",
                "",
            ],
        )
        self.assertEqual(stdin.read_text(), "")

    def test_read_passes_no_handoff_setting(self):
        seen = self.dir / "env.txt"
        data = DATA / "usage-subscription.jsonl"
        # names only: a failure prints what is compared, and an environment holds secrets
        names = r"env | sed -n 's/^\(HANDOFF_[A-Z_]*\)=.*/\1/p'"
        claude = self.stub("claude", f'{names} > "{seen}"\ncat "{data}"\n')
        with mock.patch.dict(os.environ, HANDOFF_BOARD_PATH="/nowhere"):
            usage.read(claude)
        self.assertEqual(seen.read_text(), "")

    def test_a_timeout_raises(self):
        claude = self.stub("claude", "exec sleep 30\n")
        with self.assertRaises(usage.UsageError) as cm:
            usage.read(claude, timeout=1)
        self.assertIn("timed out", str(cm.exception))

    def test_a_timeout_kills_a_grandchild_that_holds_the_pipe(self):
        pid = self.dir / "grandchild.pid"
        claude = self.stub("claude", f'sleep 60 &\necho $! > "{pid}"\nexec sleep 60\n')

        def clean_up():
            # whatever the result, do not leave the sleep of the stub behind
            if pid.exists():
                with contextlib.suppress(ProcessLookupError, ValueError):
                    os.kill(int(pid.read_text()), signal.SIGKILL)

        self.addCleanup(clean_up)
        with self.assertRaises(usage.UsageError) as cm:
            usage.read(claude, timeout=1)
        self.assertIn("timed out", str(cm.exception))
        time.sleep(0.2)
        with self.assertRaises(ProcessLookupError):
            os.kill(int(pid.read_text()), 0)

    def test_a_grandchild_that_outlives_claude_is_killed_at_the_timeout(self):
        pid = self.dir / "grandchild.pid"
        claude = self.stub("claude", f'sleep 60 &\necho $! > "{pid}"\nexit 0\n')

        def clean_up():
            if pid.exists():
                with contextlib.suppress(ProcessLookupError, ValueError):
                    os.kill(int(pid.read_text()), signal.SIGKILL)

        self.addCleanup(clean_up)
        began = time.monotonic()
        with self.assertRaises(usage.UsageError) as cm:
            usage.read(claude, timeout=1)
        self.assertIn("timed out", str(cm.exception))
        self.assertLess(time.monotonic() - began, 10)
        time.sleep(0.2)
        with self.assertRaises(ProcessLookupError):
            os.kill(int(pid.read_text()), 0)

    def test_a_detached_helper_that_holds_the_pipe_does_not_block(self):
        # The helper has a process group of its own, so the kill of the group does not reach it.
        pid = self.dir / "helper.pid"
        start = (
            "import subprocess, sys; "
            "p = subprocess.Popen(['sleep', '20'], start_new_session=True); "
            "open(sys.argv[1], 'w').write(str(p.pid))"
        )
        claude = self.stub(
            "claude", f'"{sys.executable}" -I -c "{start}" "{pid}"\nexec sleep 60\n'
        )

        def clean_up():
            if pid.exists():
                with contextlib.suppress(ProcessLookupError, ValueError):
                    os.kill(int(pid.read_text()), signal.SIGKILL)

        self.addCleanup(clean_up)
        began = time.monotonic()
        with self.assertRaises(usage.UsageError) as cm:
            usage.read(claude, timeout=2)
        self.assertIn("timed out", str(cm.exception))
        self.assertLess(time.monotonic() - began, 10)
        os.kill(int(pid.read_text()), 0)  # the helper lives: the test met the real case

    def test_a_missing_binary_raises(self):
        with self.assertRaises(usage.UsageError):
            usage.read(str(self.dir / "no-such-claude"))

    def test_a_binary_that_cannot_run_raises(self):
        path = self.dir / "claude"
        path.write_text("#!/bin/sh\n")
        path.chmod(0o644)
        with self.assertRaises(usage.UsageError):
            usage.read(str(path))

    def test_a_non_zero_exit_raises_without_raw_output(self):
        claude = self.stub(
            "claude", 'echo "RAW-STDOUT-MARKER"\necho "RAW-STDERR-MARKER" >&2\nexit 3\n'
        )
        with self.assertRaises(usage.UsageError) as cm:
            usage.read(claude)
        message = str(cm.exception)
        self.assertIn("3", message)
        self.assertNotIn("MARKER", message)

    def test_unreadable_output_raises_without_raw_output(self):
        claude = self.stub("claude", 'echo "RAW-STDOUT-MARKER"\n')
        with self.assertRaises(usage.UsageError) as cm:
            usage.read(claude)
        self.assertNotIn("MARKER", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
