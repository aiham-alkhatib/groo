"""Each subscription's usage, as the engines answer it (plan_usage.py).

The answers are cut from the first live read of both engines, with
the account id and anything else not kept left out. Pure: no engine is started here.

Run with: python -m unittest tests.test_plan_usage
"""
from __future__ import annotations

import contextlib
import sys
import threading
import unittest
import unittest.mock
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import allowance  # noqa: E402
import hub as hub_module  # noqa: E402
import plan_usage  # noqa: E402
from tests.lang_fixture import in_arabic  # noqa: E402

setUpModule = in_arabic

NOW = 1_790_166_736.0
CLAUDE = {"subscription_type": "pro", "rate_limits_available": True, "rate_limits": {
    "five_hour": {"utilization": 5, "resets_at": "2026-09-23T13:10:00.342955+00:00"},
    "seven_day": {"utilization": 14, "resets_at": "2026-09-25T04:00:00.343026+00:00"},
    "seven_day_opus": None,
    "extra_usage": {"is_enabled": False, "monthly_limit": None}}, "behaviors": None}
CODEX = {"rateLimits": {"limitId": "codex", "primary": {"usedPercent": 3, "windowDurationMins": 300,
                                                        "resetsAt": 1790182994},
                        "secondary": {"usedPercent": 92, "windowDurationMins": 10080, "resetsAt": 1790416417},
                        "credits": {"hasCredits": False, "unlimited": False, "balance": "0"},
                        "planType": "plus"}}


class Views(unittest.TestCase):
    def test_claude(self):
        v = plan_usage.claude_view(CLAUDE, NOW)
        self.assertTrue(v["known"])
        self.assertEqual(v["plan"], "pro")
        self.assertEqual([(w["key"], w["percent"]) for w in v["windows"]], [("five_hour", 5.0), ("seven_day", 14.0)])
        self.assertAlmostEqual(v["windows"][0]["resets_at"], 1790169000.342955, places=3)
        self.assertFalse(v["extra_usage"])

    def test_codex(self):
        v = plan_usage.codex_view(CODEX, NOW)
        self.assertTrue(v["known"])
        self.assertEqual(v["plan"], "plus")
        self.assertEqual([(w["key"], w["percent"]) for w in v["windows"]], [("five_hour", 3.0), ("seven_day", 92.0)])

    def test_nothing_kept_but_the_numbers(self):
        for v in (plan_usage.claude_view(CLAUDE, NOW), plan_usage.codex_view(CODEX, NOW)):
            self.assertEqual(set(v), {"engine", "plan", "windows", "extra_usage", "at", "known"})

    def test_a_shape_we_do_not_know_is_unknown_not_zero(self):
        self.assertFalse(plan_usage.claude_view({"rate_limits": None}, NOW)["known"])
        self.assertFalse(plan_usage.claude_view({}, NOW)["known"])
        self.assertFalse(plan_usage.codex_view({}, NOW)["known"])
        self.assertFalse(plan_usage.claude_view({"rate_limits_available": False, "rate_limits": {}}, NOW)["known"])


class Spent(unittest.TestCase):
    def view(self, percent, resets=NOW + 3600, extra=False):
        return {"windows": [{"key": "seven_day", "percent": percent, "resets_at": resets}], "extra_usage": extra}

    def test_under_a_hundred_is_not_spent(self):
        self.assertIsNone(plan_usage.spent(self.view(99.9), NOW))

    def test_a_hundred_is_spent_until_the_reset(self):
        self.assertEqual(plan_usage.spent(self.view(100), NOW), {"window": "seven_day", "resets_at": NOW + 3600})
        self.assertIsNone(plan_usage.spent(self.view(100), NOW + 3600))

    def test_extra_usage_is_not_spent(self):
        self.assertIsNone(plan_usage.spent(self.view(100, extra=True), NOW))


class TheTurn(unittest.TestCase):
    def test_a_codex_minion_is_refused_when_codex_is_spent(self):
        spent = {"engine": "codex", "known": True, "extra_usage": False,
                 "windows": [{"key": "seven_day", "percent": 100, "resets_at": 9e9}]}
        stub = SimpleNamespace(minions={"fixture-minion": object()}, limits={}, plan={"codex": spent},
                               _driver_of=lambda _id: "codex")
        stub._spent = lambda mid: hub_module.Hub._spent(stub, mid)   # the real check
        with self.assertRaises(allowance.Exhausted) as caught:
            hub_module.Hub.ask(stub, "fixture-minion", "هلا")
        self.assertIn("كوديكس", str(caught.exception))


class TheKey(unittest.TestCase):
    """A `setup-token` key in the environment made Claude answer with no window."""

    def _env_of_a_read(self, **kw):
        seen = {}
        real = plan_usage._run
        plan_usage._run = lambda cmd, feed, cwd, env=None: seen.setdefault("env", env) and None
        try:
            with unittest.mock.patch.dict(plan_usage.os.environ, {"CLAUDE_CODE_OAUTH_TOKEN": "fixture-key",
                                                                   "PATH": "kept"}):
                plan_usage.read_claude(["worker"], **kw)
        finally:
            plan_usage._run = real
        return seen["env"]

    def test_on_ayhams_machine_the_read_goes_without_the_key(self):
        env = self._env_of_a_read(without_key=True)
        self.assertNotIn("CLAUDE_CODE_OAUTH_TOKEN", env)
        self.assertEqual(env["PATH"], "kept")

    def test_the_product_keeps_the_key_it_cannot_say_whose_account_the_saved_login_is(self):
        self.assertIsNone(self._env_of_a_read())       # None: the environment as it is, key and all

    def test_the_hub_reads_the_device_setting_and_it_is_off_by_default(self):
        with unittest.mock.patch.object(hub_module.settings, "section", return_value={}), \
             unittest.mock.patch.object(plan_usage, "read_claude") as read, \
             unittest.mock.patch("drivers.claude_code._worker", return_value=["worker"]):
            hub_module.Hub._plan_reader(SimpleNamespace(), "claude")()
        self.assertFalse(read.call_args.kwargs["without_key"])


class BothAlways(unittest.TestCase):
    """Every minion on Claude left Codex's allowance unread."""

    def test_both_are_read_when_no_minion_runs_on_codex(self):
        started = []
        real = hub_module.threading.Thread
        hub_module.threading.Thread = lambda target, args, **kw: SimpleNamespace(start=lambda: started.append(args[0]))
        try:
            stub = SimpleNamespace(PLAN_ENGINES=hub_module.Hub.PLAN_ENGINES, PLAN_EVERY_TURN=60, _plan_read={},
                                   _plan_lock=threading.Lock(), minions={"fixture-minion": object()},
                                   _driver_of=lambda _id: "claude", _read_plan=None)
            hub_module.Hub.refresh_plan(stub)
        finally:
            hub_module.threading.Thread = real
        self.assertEqual(sorted(started), ["claude", "codex"])


class Retry(unittest.TestCase):
    """The first Codex read after boot got no answer, and the meter said "—" for five minutes."""

    def test_no_answer_asks_again_soon_then_waits_as_usual(self):
        started = []
        real = hub_module.threading.Timer
        hub_module.threading.Timer = lambda wait, fn, args=(), kwargs=None: SimpleNamespace(
            daemon=False, start=lambda: started.append((wait, args)))
        try:
            stub = SimpleNamespace(_plan_failed={}, _plan_lock=threading.Lock(), refresh_plan=None,
                                   PLAN_RETRY=hub_module.Hub.PLAN_RETRY, PLAN_RETRIES=hub_module.Hub.PLAN_RETRIES)
            for _ in range(hub_module.Hub.PLAN_RETRIES + 2):
                hub_module.Hub._retry_plan(stub, "codex")
        finally:
            hub_module.threading.Timer = real
        self.assertEqual(started, [(hub_module.Hub.PLAN_RETRY, ("codex",))] * hub_module.Hub.PLAN_RETRIES)

    def test_an_answer_resets_the_count(self):
        stub = SimpleNamespace(plan={}, _plan_failed={"codex": 2}, _plan_lock=threading.Lock(),
                               publish=lambda *a, **k: None, models_view=lambda: {},
                               _plan_reader=lambda engine: (lambda: plan_usage.codex_view(CODEX, NOW)),
                               _engine_held=lambda engine: contextlib.nullcontext(True),
                               _retry_plan=lambda engine: self.fail("an answer is not retried"))
        hub_module.Hub._read_plan(stub, "codex")
        self.assertNotIn("codex", stub._plan_failed)
        self.assertTrue(stub.plan["codex"]["known"])


class AccountChanged(unittest.TestCase):
    """A login or logout drops the old numbers at once, reads again at once, and every session
    on that engine lets its engine go -- the other engine's are left alone."""

    def test_the_old_numbers_go_the_new_are_read_and_that_engines_sessions_restart(self):
        published, refreshed, restarted = [], [], []
        session = lambda name, tag: SimpleNamespace(driver=SimpleNamespace(name=name),
                                                    account_changed=lambda: restarted.append(tag))
        stub = SimpleNamespace(plan={"claude": {"old": 1}, "codex": {"kept": 1}}, _plan_read={"claude": 99.0},
                               _plan_failed={"claude": 3}, _plan_lock=threading.Lock(),
                               publish=lambda kind, **kw: published.append((kind, dict(kw["plan"]))),
                               refresh_plan=lambda engine, every=None: refreshed.append((engine, every)),
                               sessions={"a": session("claude", "a"), "b": session("codex", "b"),
                                         "c": session("claude", "c")})
        hub_module.Hub.account_changed(stub, "claude")
        self.assertEqual(published, [("plan", {"codex": {"kept": 1}})])
        self.assertEqual(refreshed, [("claude", 0)])
        self.assertEqual((stub._plan_read, stub._plan_failed), ({}, {}))
        self.assertEqual(sorted(restarted), ["a", "c"])

    def test_an_exception_is_retried_too(self):
        def boom():
            raise TimeoutError

        retried = []
        stub = SimpleNamespace(plan={}, _plan_failed={}, _plan_reader=lambda engine: boom,
                               _retry_plan=retried.append)
        hub_module.Hub._read_plan(stub, "codex")
        self.assertEqual(retried, ["codex"])


if __name__ == "__main__":
    unittest.main()
