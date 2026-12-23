"""The ear's trace: where a sentence was cut ().

What must hold: the endpoint keeps their loudness step by step, the moments words came back (a count, never
the words) and every end it decided -- so the eye's ear log says where it closed the sentence -- and it
stops writing at its cap instead of growing with an open microphone.
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import ear  # noqa: E402

RATE = ear.TARGET_SR
BLOCK = 320                     # 20 ms


def feed(endpoint, level: float, seconds: float) -> list[bool]:
    return [endpoint.feed(np.full(BLOCK, level, dtype="float32")) for _ in range(round(seconds * RATE / BLOCK))]


class EndpointTrace(unittest.TestCase):
    def test_levels_words_and_the_end(self):
        end = ear.Endpoint(RATE, 0.005, quiet=1.3)
        feed(end, 0.0, 0.3)                     # the room heard quiet first, as an open microphone does
        feed(end, 0.03, 0.5)
        end.heard("كلمة")
        end.heard("كلمة تانية")
        ended = feed(end, 0.0, 1.5)
        self.assertEqual(sum(ended), 1)
        trace = end.trace()
        self.assertEqual(trace["step_ms"], 100)
        self.assertEqual(len(trace["levels"]), 23)
        self.assertEqual(trace["levels"][0], 0)
        self.assertEqual(trace["levels"][3], 300)
        self.assertEqual(trace["levels"][-1], 0)
        self.assertEqual([count for _, count in trace["words"]], [1, 2])
        self.assertEqual(len(trace["ends"]), 1)
        self.assertAlmostEqual(trace["ends"][0], 2100, delta=40)

    def test_never_their_words(self):
        end = ear.Endpoint(RATE, 0.005)
        feed(end, 0.03, 0.2)
        end.heard("سرّي جداً")
        self.assertNotIn("سرّي", json.dumps(end.trace(), ensure_ascii=False))

    def test_stops_at_its_cap(self):
        end = ear.Endpoint(RATE, 0.005)
        feed(end, 0.03, ear.TRACE_MOST * ear.TRACE_STEP + 5)
        self.assertEqual(len(end.trace()["levels"]), ear.TRACE_MOST)


if __name__ == "__main__":
    unittest.main()
