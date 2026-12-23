"""The ear opens a new recognition by itself when the one it has is deaf ().

What must hold: while no word has come back, a recognition that stopped being fed (the open
microphone's limit), whose connection ended, or that heard them talk and said nothing, is replaced
under the same open microphone -- and the user is told only when words of their were lost. A recognition
that has given words is never touched, and an old one's late words are not theirs.
"""
from __future__ import annotations

import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import cloud_ear  # noqa: E402
import ear  # noqa: E402
from tests.lang_fixture import in_arabic  # noqa: E402

setUpModule = in_arabic

RATE = ear.TARGET_SR


class FakeMic:
    def __init__(self, **kw):
        self.callback = kw["callback"]
        self.device = 0
        self.closed = False

    def start(self): pass
    def stop(self): pass
    def close(self): self.closed = True


class FakeStream:
    made: list = []
    refuse = False

    def __init__(self, opts, rate, on_partial=None):
        if FakeStream.refuse:
            raise cloud_ear.CloudEarError("no network")
        self.opts, self.on_partial, self.text, self.error = opts, on_partial, "", ""
        self.alive, self.spent, self.finished = True, False, False
        FakeStream.made.append(self)

    def feed(self, block): pass

    def finish(self, timeout=None):
        self.finished = True
        return self.text


def speech(seconds):
    t = np.arange(int(RATE * seconds)) / RATE
    return (0.3 * np.sin(2 * np.pi * 220 * t)).astype(np.float32).reshape(-1, 1)


def quiet(seconds):
    return np.zeros((int(RATE * seconds), 1), dtype=np.float32)


class Refresh(unittest.TestCase):
    def setUp(self):
        self.mics = []

        def mic(**kw):
            self.mics.append(FakeMic(**kw))
            return self.mics[-1]
        patches = [
            mock.patch.object(ear.sd, "InputStream", mic),
            mock.patch.object(ear.sd, "query_devices", lambda _d: {"name": "m"}),
            mock.patch.object(cloud_ear, "Stream", FakeStream),
            mock.patch.object(cloud_ear, "usage", lambda api="v1": {"left": 10.0, "minutes": 1.0}),
            mock.patch.object(ear, "settings", lambda: {"silence_rms": 0.005, "min_speech_seconds": 0.25}),
            mock.patch.object(ear, "keep", lambda audio, text: None),
            mock.patch.object(ear, "UNHEARD_GRACE", 0.05),
            mock.patch.object(ear, "REFRESH_AFTER", 10.0),     # the limit's own test makes it short
        ]
        for patcher in patches:
            patcher.start()
            self.addCleanup(patcher.stop)
        FakeStream.made, FakeStream.refuse = [], False
        self.ear = ear.Ear()
        self.told = []
        self.said = threading.Event()

        def refreshed(why, lost):
            self.told.append((why, lost))
            self.said.set()
        self.ear.on_refresh = refreshed
        self.ear.start()
        self.addCleanup(self.ear.stop)

    def feed(self, block, step=0.1):
        """In blocks of `step` seconds, the way the microphone hands them over."""
        n = int(RATE * step)
        for i in range(0, len(block), n):
            part = block[i:i + n]
            self.mics[-1].callback(part, len(part), None, None)

    def test_a_long_open_microphone_gets_a_new_recognition_before_it_stops_being_fed(self):
        with mock.patch.object(ear, "REFRESH_AFTER", 2.0):
            self.feed(quiet(2.1))
            self.assertTrue(self.said.wait(2), "no new recognition after the open microphone's limit")
        self.assertEqual(self.told, [("limit", False)])
        self.assertEqual(len(FakeStream.made), 2)
        self.assertTrue(FakeStream.made[0].finished, "the old recognition is closed")
        self.assertIs(self.ear._cloud, FakeStream.made[1])
        self.assertLess(self.ear._samples, RATE, "the new one counts from zero, so MAX_SECONDS is not reached")
        self.assertFalse(self.mics[-1].closed, "the microphone stays open")

    def test_a_dropped_connection_is_replaced_under_the_open_microphone(self):
        FakeStream.made[0].alive = False
        self.feed(quiet(0.2))
        self.assertTrue(self.said.wait(2))
        self.assertEqual(self.told, [("dead", False)])

    def test_talk_that_brings_no_word_back_is_said_lost_and_listened_for_again(self):
        self.feed(quiet(0.3))     # the room first, the way a microphone opens
        self.feed(speech(1.4))
        self.feed(quiet(1.6))
        self.assertTrue(self.said.wait(2), "a deaf recognition was left open")
        self.assertEqual(self.told, [("deaf", True)])

    def test_a_cough_brings_a_new_recognition_but_no_message(self):
        self.feed(quiet(0.3))
        self.feed(speech(0.4))
        self.feed(quiet(1.6))
        self.assertTrue(self.said.wait(2))
        self.assertEqual(self.told, [("deaf", False)])

    def test_a_recognition_that_gave_words_is_never_touched(self):
        FakeStream.made[0].on_partial("مرحبا")
        self.feed(quiet(0.3))
        self.feed(speech(1.4))
        self.feed(quiet(2.4))
        FakeStream.made[0].alive = False
        self.feed(quiet(0.2))
        time.sleep(0.2)
        self.assertEqual(self.told, [])
        self.assertEqual(len(FakeStream.made), 1)

    def test_an_old_recognitions_late_words_are_not_theirs(self):
        heard = []
        self.ear.on_partial = heard.append
        old = FakeStream.made[0]
        old.alive = False
        self.feed(quiet(0.2))
        self.assertTrue(self.said.wait(2))
        old.on_partial("كلام قديم")
        FakeStream.made[1].on_partial("كلام جديد")
        self.assertEqual(heard, ["كلام جديد"])

    def test_one_that_will_not_open_is_not_tried_on_every_block(self):
        FakeStream.refuse = True
        FakeStream.made[0].alive = False
        with mock.patch("sys.stderr"):
            self.feed(quiet(0.2))
            time.sleep(0.2)
            self.feed(quiet(1.0))
            time.sleep(0.2)
        self.assertEqual(self.told, [])
        self.assertGreater(self.ear._next_try, time.monotonic(), "it waits before the next try")

    def test_a_spent_month_is_not_tried_again(self):
        FakeStream.made[0].alive, FakeStream.made[0].spent = False, True
        self.feed(quiet(0.3))
        time.sleep(0.2)
        self.assertEqual(self.told, [])
        self.assertEqual(len(FakeStream.made), 1)

    def test_closing_the_microphone_while_it_waits_opens_nothing(self):
        with mock.patch.object(ear, "UNHEARD_GRACE", 0.4):
            self.feed(quiet(0.3))
            self.feed(speech(1.4))
            self.feed(quiet(1.4))
            self.ear.stop()
            time.sleep(0.6)
        self.assertEqual(self.told, [])
        self.assertEqual(len(FakeStream.made), 1)

    # a sitting of ~40 minutes with the microphone open sent.

    def test_open_with_no_word_for_long_it_stops_and_says_so(self):
        self.ear.idle_after = 3.0
        fed = []
        FakeStream.made[0].feed = lambda block: fed.append(len(block))
        self.feed(quiet(3.1))
        self.assertTrue(self.said.wait(2), "an idle microphone kept listening")
        self.assertEqual(self.told, [("idle", False)])
        before = len(fed)
        self.feed(quiet(15))                       # past REFRESH_AFTER (10 here): no new recognition either
        time.sleep(0.2)
        self.assertEqual(len(fed), before, "fed to Google after it stopped")
        self.assertEqual(self.told, [("idle", False)])
        self.assertEqual(len(FakeStream.made), 1)

    def test_a_word_starts_the_count_again(self):
        self.ear.idle_after = 3.0
        self.feed(quiet(2.0))
        FakeStream.made[0].on_partial("مرحبا")
        self.feed(quiet(2.0))
        time.sleep(0.2)
        self.assertNotIn(("idle", False), self.told)

    def test_the_count_goes_on_across_new_recognitions(self):
        # Not from zero at each REFRESH_AFTER: forty minutes are forty, not ten minutes four times.
        self.ear.idle_after = 3.0
        with mock.patch.object(ear, "REFRESH_AFTER", 2.0):
            self.feed(quiet(2.1))
            self.assertTrue(self.said.wait(2))
            self.said.clear()
            self.feed(quiet(1.2))
            self.assertTrue(self.said.wait(2))
        self.assertEqual(self.told, [("limit", False), ("idle", False)])

    def test_an_ear_nobody_set_it_on_never_stops_for_it(self):
        self.assertIsNone(ear.Ear().idle_after)

    def test_the_eye_sets_it_and_the_bubble_closes(self):
        hub = (ROOT / "hub.py").read_text(encoding="utf-8")
        self.assertIn("ear.EAR.idle_after = EYE_IDLE_AFTER", hub)
        # The eye's failed open and eye_listened, and the panel's failed open.
        self.assertEqual(hub.count("ear.EAR.idle_after = None"), 3)
        self.assertIn('self.publish("eye-idle"', hub)
        main = (ROOT / "desktop" / "eye.js").read_text(encoding="utf-8")
        self.assertIn("'eye:idle'", main)
        bubble = (ROOT / "desktop" / "eye-bubble.js").read_text(encoding="utf-8")
        on_idle = bubble[bubble.index("api.onIdle("):]
        self.assertIn("await api.listen('drop')", on_idle[:400])
        for lang in ("ar", "en"):
            self.assertIn('"server.ear.idle":', (ROOT / "ui" / "lang" / f"{lang}.js").read_text(encoding="utf-8"))


class PanelIdle(unittest.TestCase):
    """The panel's own microphone ()."""

    def setUp(self):
        import hub as hub_module
        from types import SimpleNamespace
        self.hub_module = hub_module
        self.calls = []
        self.stub = SimpleNamespace(
            hearing=None, _eye_hearing=None, turn=None, _grants={}, minions={},
            _mic=lambda v: None, _partial=lambda text: None, _tongue=lambda _id: {},
            _note_for=lambda _id: None, runs=SimpleNamespace(working=lambda _id: True),
            session_for=lambda _id: SimpleNamespace(warm=lambda *a: None),
            set_state=lambda *a: None, publish=lambda *a, **kw: None,
            heard=lambda: self.calls.append("heard"),
            drop=lambda said="": self.calls.append(("drop", said)))
        for patcher in (mock.patch.object(hub_module, "seat_known", lambda *a: True),
                        mock.patch.object(hub_module.ear, "start_listening", lambda: None)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(setattr, ear.EAR, "idle_after", None)
        self.addCleanup(setattr, ear.EAR, "on_refresh", None)
        hub_module.Hub.hear(self.stub, "m")

    def test_opening_it_sets_the_limit(self):
        self.assertEqual(ear.EAR.idle_after, self.hub_module.PANEL_IDLE_AFTER)
        self.assertEqual(self.stub.hearing, "m")

    def test_nothing_said_closes_it_and_says_why(self):
        ear.EAR.on_refresh("idle", False)
        self.assertEqual(len(self.calls), 1)
        kind, said = self.calls[0]
        self.assertEqual(kind, "drop")
        self.assertIn("3", said)

    def test_what_the_user_did_say_is_sent_not_thrown_away(self):
        ear.EAR.on_partial("مرحبا")
        ear.EAR.on_refresh("idle", False)
        self.assertEqual(self.calls, ["heard"])

    def test_the_eyes_microphone_is_not_the_panels_to_close(self):
        self.stub._eye_hearing = "m"
        ear.EAR.on_refresh("idle", False)
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
