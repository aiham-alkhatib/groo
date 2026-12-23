"""The voice of the last replies is kept, so plays them again without a new request."""
import threading
import unittest
from collections import OrderedDict
from types import SimpleNamespace

import numpy as np

import hub as hub_module


class FakeVoice:
    name = "fake"

    def __init__(self, voice="Kore", style=None):
        self.voice, self.model, self.opts, self.calls = voice, "m", {"style": style}, 0

    def synthesize(self, text):
        self.calls += 1
        return SimpleNamespace(pcm=np.zeros(24000, dtype=np.float32), rate=24000, seconds=1.0)


def make_hub():
    h = hub_module.Hub.__new__(hub_module.Hub)
    h._cancel = threading.Event()
    h._spoken, h._spoken_bytes, h._spoken_lock = OrderedDict(), 0, threading.Lock()
    h.published = []
    h.publish = lambda kind, **kw: h.published.append(kind)
    h.quota = lambda: {}
    return h


class SpeechCacheTest(unittest.TestCase):
    def test_the_same_words_in_the_same_voice_are_not_asked_for_twice(self):
        h, v = make_hub(), FakeVoice()
        first = h._synthesize(v, "مرحبا")
        again = h._synthesize(v, "مرحبا")
        self.assertIs(first, again)
        self.assertEqual(v.calls, 1)
        self.assertEqual(h.published.count("quota"), 1)     # nothing new was spent on the replay

    def test_another_voice_or_delivery_is_a_new_request(self):
        h = make_hub()
        a, b, c = FakeVoice("Kore"), FakeVoice("Leda"), FakeVoice("Kore", style="شامي")
        for v in (a, b, c):
            h._synthesize(v, "مرحبا")
        self.assertEqual((a.calls, b.calls, c.calls), (1, 1, 1))
        h._synthesize(FakeVoice("Kore"), "مرحبا")               # same shape as a: served from memory
        self.assertEqual(len(h._spoken), 3)

    def test_the_oldest_go_first_when_the_memory_is_full(self):
        h, v = make_hub(), FakeVoice()
        one = 24000 * 4                                       # one second of float32
        old_cap = hub_module.SPOKEN_CACHE_BYTES
        hub_module.SPOKEN_CACHE_BYTES = one * 3
        try:
            for word in ("a", "b", "c", "d"):
                h._synthesize(v, word)
            self.assertEqual([k[-1] for k in h._spoken], ["b", "c", "d"])
            self.assertLessEqual(h._spoken_bytes, one * 3)
            h._synthesize(v, "b")                            # used again: now the newest
            h._synthesize(v, "e")
            self.assertEqual([k[-1] for k in h._spoken], ["d", "b", "e"])
        finally:
            hub_module.SPOKEN_CACHE_BYTES = old_cap

    def test_a_stopped_voice_is_not_served_from_memory_either(self):
        h, v = make_hub(), FakeVoice()
        h._synthesize(v, "مرحبا")
        h._cancel.set()
        self.assertIsNone(h._synthesize(v, "مرحبا"))


if __name__ == "__main__":
    unittest.main()
