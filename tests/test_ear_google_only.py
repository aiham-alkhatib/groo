"""The ear on Google only (pre-beta item ③).

There is no model on this machine behind the service any more. What must hold: when the service
cannot listen -- it does not open, the month's minutes are spent, the connection drops -- the ear
says so in their terms and closes the microphone, and never falls back to anything; when it can, its
words are the answer. And the model is not quietly still in the environment list.
"""
from __future__ import annotations

import sys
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
        self.stopped = self.closed = False

    def start(self): pass
    def stop(self): self.stopped = True
    def close(self): self.closed = True


class FakeStream:
    """A recognition that answers `said`, or fails with `error`."""
    said, error = "", ""

    def __init__(self, opts, rate, on_partial=None):
        self.opts, self.on_partial, self.text = opts, on_partial, ""
        self.error = ""

    def feed(self, block): pass

    def finish(self, timeout=None):
        self.error = FakeStream.error
        return FakeStream.said


def speech(seconds=1.0):
    t = np.arange(int(RATE * seconds)) / RATE
    return (0.3 * np.sin(2 * np.pi * 220 * t)).astype(np.float32).reshape(-1, 1)


class GoogleOnly(unittest.TestCase):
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
        ]
        for patcher in patches:
            patcher.start()
            self.addCleanup(patcher.stop)
        FakeStream.said, FakeStream.error = "", ""
        self.ear = ear.Ear()

    def talk(self):
        self.ear.start()
        self.mics[-1].callback(speech(), len(speech()), None, None)
        return self.ear.stop()

    def test_the_service_answer_is_the_answer(self):
        FakeStream.said = "مرحبا"
        self.assertEqual(self.talk(), "مرحبا")
        self.assertEqual(self.ear.mode, "google")

    def test_a_dropped_connection_is_said_and_nothing_else_listens(self):
        FakeStream.error = "503 failed to connect to all addresses"
        with self.assertRaises(ear.EarUnavailable) as caught:
            self.talk()
        self.assertIn("إنترنت", str(caught.exception))

    def test_a_stream_that_does_not_open_closes_the_microphone(self):
        with mock.patch.object(cloud_ear, "Stream", side_effect=cloud_ear.CloudEarError("ما في google-tts.json")):
            with self.assertRaises(ear.EarUnavailable):
                self.ear.start()
        self.assertTrue(self.mics[-1].closed, "the microphone is not left open")
        self.assertFalse(self.ear._recording)

    def test_a_spent_month_is_refused_before_listening(self):
        with mock.patch.object(cloud_ear, "usage", lambda api="v1": {"left": 0.0, "minutes": 110.0}):
            with self.assertRaises(ear.EarUnavailable) as caught:
                self.ear.start()
        self.assertIn("يعود الشهر القادم", str(caught.exception))
        self.assertTrue(self.mics[-1].closed)

    def test_a_spent_month_is_known_by_its_kind_not_its_words(self):
        """It used to look for in the sentence; in English that word is not there."""
        with mock.patch.object(ear.i18n, "language", return_value="en"):
            said = cloud_ear.spent_message("v1", 110 * 60)
            self.assertIn("Back next month", said)
            self.assertEqual(ear._unheard(cloud_ear.MonthSpent(said)), said)

    def test_silence_is_not_an_error(self):
        self.ear.start()
        quiet = np.zeros((RATE, 1), dtype=np.float32)
        self.mics[-1].callback(quiet, len(quiet), None, None)
        self.assertEqual(self.ear.stop(), "")


class NoModelLeft(unittest.TestCase):
    def test_the_ear_has_nothing_to_load(self):
        self.assertFalse(hasattr(ear.Ear, "load"))
        self.assertFalse(hasattr(ear, "_enable_cuda_dlls"))

    def test_the_environment_list_does_not_bring_it_back(self):
        listed = (ROOT / "requirements.txt").read_text(encoding="utf-8").lower()
        lines = [line.split("#")[0].strip() for line in listed.splitlines()]
        for gone in ("faster-whisper", "nvidia-", "ctranslate2", "edge-tts"):
            self.assertFalse(any(line.startswith(gone) for line in lines), gone)
        self.assertTrue(any(line.startswith("google-cloud-speech==") for line in lines),
                        "the ear's own library is listed, pinned")


if __name__ == "__main__":
    unittest.main()
