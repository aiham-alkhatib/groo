"""Claude's allowance spent: the panel stops too, and says so (allowance.py).

The shapes are the engine's own (claude-agent-sdk 0.2.158, RateLimitInfo), as the Claude driver
hands them to the hub: {info, status, resets_at, window}. Pure clock, fixture minion.

Run with: python -m unittest tests.test_allowance
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import allowance  # noqa: E402
import hub as hub_module  # noqa: E402
from tests.lang_fixture import in_arabic  # noqa: E402

setUpModule = in_arabic

NOW = 1_800_000_000.0
FIXTURE_ID = "fixture-minion"


def event(status, resets=NOW + 3600, window="five_hour", overage=None):
    info = {"status": status, "resetsAt": resets, "rateLimitType": window}
    if overage:
        info["overageStatus"] = overage
    return {"info": info, "status": status, "resets_at": resets, "window": window}


class Blocked(unittest.TestCase):
    def test_nothing_known_is_no_stop(self):
        self.assertIsNone(allowance.blocked({}, NOW))

    def test_allowed_and_warning_are_no_stop(self):
        self.assertIsNone(allowance.blocked({"five_hour": event("allowed"),
                                             "seven_day": event("allowed_warning")}, NOW))

    def test_rejected_stops_until_the_reset(self):
        limits = {"five_hour": event("rejected")}
        self.assertEqual(allowance.blocked(limits, NOW), {"window": "five_hour", "resets_at": NOW + 3600})
        self.assertIsNone(allowance.blocked(limits, NOW + 3600))

    def test_extra_usage_paying_on_is_no_stop(self):
        self.assertIsNone(allowance.blocked({"five_hour": event("rejected", overage="allowed")}, NOW))
        self.assertIsNotNone(allowance.blocked({"five_hour": event("rejected", overage="rejected")}, NOW))

    def test_the_window_that_frees_last_is_the_answer(self):
        limits = {"five_hour": event("rejected", NOW + 3600),
                  "seven_day": event("rejected", NOW + 86400 * 2, "seven_day")}
        self.assertEqual(allowance.blocked(limits, NOW)["window"], "seven_day")

    def test_a_rejection_with_no_reset_time_stops(self):
        self.assertIsNotNone(allowance.blocked({"five_hour": event("rejected", None)}, NOW))

    def test_the_notice_names_the_window_and_the_time(self):
        text = allowance.notice({"window": "five_hour", "resets_at": NOW + 3600}, NOW)
        self.assertIn("حصة الخمس ساعات", text)
        self.assertIn("تعود الساعة", text)
        self.assertIn("حتى يجدّدها كلود", allowance.notice({"window": "x", "resets_at": None}, NOW))


class TheTurn(unittest.TestCase):
    def hub(self, driver, limits):
        published = []
        stub = SimpleNamespace(minions={FIXTURE_ID: object()}, limits=limits,
                               _driver_of=lambda _id: driver,
                               publish=lambda kind, **kw: published.append((kind, kw)))
        stub._spent = lambda mid: hub_module.Hub._spent(stub, mid)   # the real check
        stub._admit = lambda *a: hub_module.Hub._admit(stub, *a)     # ask's second half
        return stub, published

    def test_a_claude_minion_is_refused_while_spent(self):
        stub, _ = self.hub("claude", {"five_hour": event("rejected", resets=9e12)})
        with self.assertRaises(allowance.Exhausted) as caught:
            hub_module.Hub.ask(stub, FIXTURE_ID, "هلا")
        self.assertIn("نفدت", str(caught.exception))
        self.assertIsInstance(caught.exception, ValueError, "the page keeps their text on a ValueError")

    def test_a_codex_minion_is_not_stopped_by_claude(self):
        stub, _ = self.hub("codex", {"five_hour": event("rejected", resets=9e12)})
        stub.runs = SimpleNamespace(of=lambda _id: None)
        stub.tasks = SimpleNamespace(create=lambda *a: ({"id": "t"}, False))
        self.assertEqual(hub_module.Hub.ask(stub, FIXTURE_ID, "هلا"), {"id": "t"})


class TheSpokenTurn(unittest.TestCase):
    """Spoken words to a spent Claude (). The ear sets the minion thinking the moment the user stops talking; the refusal wrote theirs
    words down and said why, and nothing set it back -- it thought forever."""

    def test_a_refused_spoken_turn_goes_back_to_rest(self):
        settled, cooled, published = [], [], []
        stub = SimpleNamespace(
            voice_on=False, turn=None,
            set_state=lambda *a, **kw: None,
            session_for=lambda _id: SimpleNamespace(cool=lambda: cooled.append(_id)),
            publish=lambda kind, **kw: published.append(kind),
            note_down=lambda *a: {"text": a[-1]},
            _settle=settled.append)

        def refused(_id, _text):
            raise allowance.Exhausted("خلصت حصة الخمس ساعات")
        stub.ask = refused
        was = hub_module.ear.stop_listening
        hub_module.ear.stop_listening = lambda: "هلا"
        try:
            hub_module.Hub._collect(stub, FIXTURE_ID)
        finally:
            hub_module.ear.stop_listening = was
        self.assertIn("error", published, "the reason is on screen")
        self.assertIn("said", published, "their words are in the notebook")
        self.assertEqual(settled, [FIXTURE_ID], "and the minion is not left thinking")
        self.assertEqual(cooled, [FIXTURE_ID], "nor its warming process left running")


if __name__ == "__main__":
    unittest.main()
