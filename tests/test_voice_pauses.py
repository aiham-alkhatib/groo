"""The long stops in the voice ().

Two causes, measured the same day: the device was opened and closed for every piece (0.38-0.46 s
of silence between every two), and each piece carried its own quiet -- 0.49 s at a full stop, up to
0.25 s at a comma, 0.55 s before the first word. What must hold: pieces that follow each other share
one open device, a stop still drops what is buffered at once, and no pause inside a piece is longer
than PAUSE_S while every loud sample is kept.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tts import engine, player as player_module  # noqa: E402

RATE = 24000


def tone(seconds: float) -> np.ndarray:
    t = np.arange(int(RATE * seconds)) / RATE
    return (0.3 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)


def quiet(seconds: float) -> np.ndarray:
    return np.zeros(int(RATE * seconds), dtype=np.float32)


class Tighten(unittest.TestCase):
    def test_the_full_stop_and_the_comma_keep_a_short_stop(self):
        #: half of each pause, the lead gone, a fixed tail
        pcm = np.concatenate([quiet(0.55), tone(0.5), quiet(0.49), tone(0.5), quiet(0.2), tone(0.5), quiet(0.2)])
        out = engine.tighten(pcm, RATE)
        loud_in = int((np.abs(pcm) > engine.QUIET).sum())
        self.assertEqual(int((np.abs(out) > engine.QUIET).sum()), loud_in, "no sound is cut")
        self.assertAlmostEqual(len(out) / RATE, 1.5 + 0.245 + 0.10 + engine.TAIL_S, delta=0.01)

    def test_no_pause_is_long_and_a_comma_stays_shorter_than_a_full_stop(self):
        def kept(gap):
            return len(engine.tighten(np.concatenate([tone(0.3), quiet(gap), tone(0.3)]), RATE)) / RATE \
                - 0.6 - engine.TAIL_S
        self.assertLessEqual(kept(1.5), engine.PAUSE_MAX_S + 0.001)
        self.assertLess(kept(0.2), kept(0.49))
        self.assertGreater(kept(0.2), 0.05, "a comma is still heard")

    def test_the_holds_inside_words_stay(self):
        pcm = np.concatenate([tone(0.3), quiet(0.08), tone(0.3)])
        # the 0.08 s hold is all there; a sine's own first sample is quiet, so an end may lose one
        self.assertAlmostEqual(len(engine.tighten(pcm, RATE)) / RATE, 0.68 + engine.TAIL_S, delta=0.001)

    def test_a_clip_of_silence_only_is_left_as_it_came(self):
        self.assertEqual(len(engine.tighten(quiet(0.5), RATE)), len(quiet(0.5)))


class FakeStream:
    opened = 0

    def __init__(self, **kw):
        FakeStream.opened += 1
        self.written, self.aborted, self.closed = 0, False, False

    def start(self): pass
    def stop(self): pass
    def abort(self): self.aborted = True
    def close(self): self.closed = True
    def write(self, block): self.written += len(block)


class HeldDevice(unittest.TestCase):
    def setUp(self):
        FakeStream.opened = 0
        patcher = mock.patch.object(player_module.sd, "OutputStream", FakeStream)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.p = player_module.Player()
        self.addCleanup(lambda: self.p._close(abort=True))

    def test_pieces_that_follow_share_one_device(self):
        for _ in range(3):
            self.assertAlmostEqual(self.p.play(tone(0.1), RATE), 0.1, delta=0.05)
        self.assertEqual(FakeStream.opened, 1)

    def test_a_stop_drops_the_buffer_and_the_device(self):
        stream_seen = []
        def level(_):
            stream_seen.append(self.p._stream)
            self.p.stop()
        played = self.p.play(tone(1.0), RATE, on_level=level)
        self.assertLess(played, 1.0)
        self.assertTrue(stream_seen[0].aborted, "abort(), not a draining close")
        self.assertIsNone(self.p._stream)

    def test_the_device_closes_when_no_piece_follows(self):
        with mock.patch.object(player_module, "HOLD_S", 0.01):
            self.p.play(tone(0.05), RATE)
            held = self.p._stream
            self.p._closer.join(1)
        self.assertTrue(held.closed)
        self.assertIsNone(self.p._stream)


if __name__ == "__main__":
    unittest.main()
