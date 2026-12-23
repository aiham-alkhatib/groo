"""What of the open microphone is their voice (voice_gate.py) -- after a sitting of ~40 minutes
with the microphone open:.

What must hold: typing, a constant hum and a quiet room are not a voice and open no connection; a voice
is, and goes with its lead-in; webrtcvad is there (without it the gate is loudness and length only).
Measured on 45 real clips: every voiced stretch kept, ten minutes of typing 0 s (was 600), fast typing
15.5 s, a room at rms 0.008 0 s (was 600), forty minutes of silence 0 s.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import cloud_ear  # noqa: E402
import voice_gate  # noqa: E402

RATE = 16_000
BLOCK = RATE // 10


def split(audio) -> list:
    return [audio[i:i + BLOCK] for i in range(0, len(audio) - BLOCK + 1, BLOCK)]


def typing(seconds: float, per_second: float = 6.0, seed: int = 3):
    """Key presses: a short decaying click each, loud enough that loudness alone called every block a voice."""
    rng = np.random.default_rng(seed)
    out = rng.normal(0, 0.0008, int(seconds * RATE)).astype("float32")
    at = 0.0
    while True:
        at += rng.exponential(1.0 / per_second)
        start, n = int(at * RATE), int(rng.uniform(0.008, 0.025) * RATE)
        if start + n >= len(out):
            return out
        out[start:start + n] += (rng.normal(0, 0.25, n) * np.exp(-np.linspace(0, 6, n))).astype("float32")


def hum(seconds: float, level: float = 0.008, seed: int = 4):
    """A room louder than the silence bar, all the time: a fan, a computer."""
    return np.random.default_rng(seed).normal(0, level, int(seconds * RATE)).astype("float32")


def spoken(seconds: float, seed: int = 1):
    """Voiced, the way speech is: a pitch with its harmonics, ~3.5 syllables a second, a breath between."""
    rng = np.random.default_rng(seed)
    t = np.arange(int(seconds * RATE)) / RATE
    phase = 2 * np.pi * np.cumsum(130 * (1 + 0.05 * np.sin(2 * np.pi * 3 * t))) / RATE
    sound = sum(np.sin(k * phase) / k * (1.6 if 4 <= k <= 6 else 1.0) * (1.4 if 15 <= k <= 19 else 1.0)
                for k in range(1, 30))
    syllables = np.clip(np.sin(np.pi * ((t * 3.5) % 1.0)), 0, None) ** 0.6
    return (0.08 * sound * syllables / np.max(np.abs(sound)) + rng.normal(0, 0.0005, len(t))).astype("float32")


def voiced_seconds(audio) -> float:
    gate = voice_gate.VoiceGate(RATE, 0.005)
    return sum(gate.speech(b) for b in split(audio))


class TheGate(unittest.TestCase):
    def test_it_asks_webrtcvad(self):
        # In requirements.txt: a build without it hears every key as a voice.
        self.assertTrue(voice_gate.VoiceGate(RATE, 0.005).checks_speech)

    def test_typing_is_not_a_voice(self):
        self.assertLess(voiced_seconds(typing(60)), 1.0)

    def test_a_hum_over_the_bar_is_the_room(self):
        # The first half second, before the room is known, may count a little -- under what opens a connection.
        self.assertLess(voiced_seconds(hum(30)), cloud_ear.ONSET)

    def test_silence_is_not_a_voice(self):
        self.assertEqual(voiced_seconds(np.zeros(RATE * 30, dtype="float32")), 0.0)

    def test_a_voice_is(self):
        self.assertGreater(voiced_seconds(spoken(5)), 1.5)

    def test_a_voice_over_the_hum_still_is(self):
        self.assertGreater(voiced_seconds(np.concatenate([hum(10), spoken(5) + hum(5, seed=7)])), 1.5)

    def test_blocks_of_any_size_say_the_same(self):
        # sounddevice hands over what it has: the frames carry across blocks.
        audio = spoken(5)
        gate = voice_gate.VoiceGate(RATE, 0.005)
        small = sum(gate.speech(audio[i:i + 333]) for i in range(0, len(audio), 333))
        self.assertAlmostEqual(small, voiced_seconds(audio), delta=0.1)


class TheStream(unittest.TestCase):
    """Through cloud_ear.Stream, with the connection replaced: what would have gone to Google."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ledger = Path(tmp.name) / "usage-speech.json"
        self.sent: list[int] = []

        def connection(stream, first):
            for audio in stream._blocks(first):
                self.sent.append(len(audio) // 2)

        for patch in (mock.patch.object(cloud_ear, "LEDGER", self.ledger),
                      mock.patch.object(cloud_ear, "OLD_LEDGERS", ()),
                      mock.patch.object(cloud_ear, "CLOSE_AFTER", 0.05),
                      mock.patch.object(cloud_ear.Stream, "_run_v1", connection)):
            patch.start()
            self.addCleanup(patch.stop)

    def through(self, audio):
        s = cloud_ear.Stream({"api": "v1", "silence_rms": 0.005}, RATE)
        for block in split(audio):
            s.feed(block)
        s.finish(timeout=5)
        return sum(self.sent) / RATE, s.connections

    def test_two_minutes_of_typing_open_nothing(self):
        # Was all of it: 120 s sent, every block over the bar (measured on ten minutes: 600 of 600).
        self.assertEqual(self.through(typing(120)), (0.0, 0))

    def test_a_humming_room_opens_nothing(self):
        self.assertEqual(self.through(hum(120)), (0.0, 0))

    def test_the_user_types_then_speaks_and_only_the_voice_goes(self):
        seconds, connections = self.through(np.concatenate([typing(60), spoken(3), hum(0)]))
        self.assertEqual(connections, 1)
        self.assertLess(seconds, 3 + cloud_ear.PRE_ROLL + cloud_ear.DECIDE + cloud_ear.HANG_ON + 0.2)
        self.assertGreater(seconds, 2.0)
        counted = json.loads(self.ledger.read_text(encoding="utf-8"))[cloud_ear._month()]
        self.assertEqual(counted, float(np.ceil(seconds)))


if __name__ == "__main__":
    unittest.main()
