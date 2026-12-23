"""Only their voice goes to Google, and every second that goes is counted (limiting what
the open microphone spends).

What must hold: quiet blocks are not sent and not paid; the voice goes with a short lead-in and tail;
a connection with nothing to send is closed, and the next sound opens another without losing what the
first one heard; what is sent is counted to the second, the last few seconds of a connection too; and
the editions share one ledger, started from what their old ones counted.
"""
from __future__ import annotations

import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import cloud_ear  # noqa: E402

RATE = 16_000
BLOCK = RATE // 10            # 0.1 s, as the microphone hands them over


def voice(seconds: float, seed: int = 1) -> list:
    """Loud, with a short breath in every second (0.4-0.5 s): a sound with no pause at all is the room's
    to voice_gate (a fan), not a voice."""
    rng = np.random.default_rng(seed)
    return [rng.normal(0, 0.0005 if i % 10 == 4 else 0.1, BLOCK).astype("float32") for i in range(round(seconds * 10))]


def quiet(seconds: float, seed: int = 2) -> list:
    rng = np.random.default_rng(seed)
    return [rng.normal(0, 0.0005, BLOCK).astype("float32") for _ in range(round(seconds * 10))]


class Gate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ledger = Path(self.tmp.name) / "usage-speech.json"
        self.sent: list[list[int]] = []          # samples, per connection

        test = self

        def connection(stream, first):
            got = []
            test.sent.append(got)
            for audio in stream._blocks(first):
                got.append(len(audio) // 2)
            stream._settled.append(f"part{len(test.sent)}")

        for patch in (mock.patch.object(cloud_ear, "LEDGER", self.ledger),
                      mock.patch.object(cloud_ear, "OLD_LEDGERS", ()),
                      mock.patch.object(cloud_ear, "CLOSE_AFTER", 0.25),
                      mock.patch.object(cloud_ear.Stream, "_run_v1", connection),
                      # The counting, not the hearing: this file's voice is white noise, which webrtcvad
                      # rightly calls no voice. What is a voice: tests/test_voice_gate.py.
                      mock.patch.object(cloud_ear.voice_gate, "VAD_MODE", None)):
            patch.start()
            self.addCleanup(patch.stop)

    def stream(self):
        return cloud_ear.Stream({"api": "v1", "silence_rms": 0.005}, RATE)

    def counted(self) -> float:
        try:
            return json.loads(self.ledger.read_text(encoding="utf-8")).get(cloud_ear._month(), 0.0)
        except OSError:
            return 0.0

    def feed(self, stream, blocks):
        for block in blocks:
            stream.feed(block)

    def test_quiet_is_not_sent_and_not_paid(self):
        s = self.stream()
        self.feed(s, quiet(30))
        s.finish(timeout=2)
        self.assertEqual(s.connections, 0)
        self.assertEqual(self.counted(), 0.0)

    def test_the_voice_goes_with_its_lead_in_and_tail_and_no_more(self):
        s = self.stream()
        self.feed(s, quiet(10) + voice(1.0) + quiet(10))
        s.finish(timeout=2)
        seconds = sum(self.sent[0]) / RATE
        # 0.5 lead-in + 1.0 voice + 0.8 tail -- not the twenty seconds the microphone was open
        self.assertAlmostEqual(seconds, cloud_ear.PRE_ROLL + 1.0 + cloud_ear.HANG_ON, delta=0.15)
        self.assertEqual(self.counted(), 3.0)       # 2.3 s sent, rounded up as Google rounds a request

    def test_a_short_sentence_is_counted(self):
        s = self.stream()
        self.feed(s, voice(3.0))
        s.finish(timeout=2)
        self.assertEqual(self.counted(), 3.0)       # under the ten-second step: counted when it closes

    def test_a_long_one_is_counted_in_steps_and_the_rest(self):
        s = self.stream()
        self.feed(s, voice(25.0))
        s.finish(timeout=2)
        self.assertEqual(self.counted(), 25.0)      # 10 + 10 + the 5 left

    def test_a_pause_closes_the_connection_and_the_next_sound_opens_one(self):
        s = self.stream()
        self.feed(s, voice(1.0) + quiet(1.0))
        time.sleep(0.6)                              # past CLOSE_AFTER with nothing to send
        self.feed(s, quiet(5.0) + voice(1.0))
        heard = s.finish(timeout=2)
        self.assertEqual(s.connections, 2)
        self.assertEqual(heard, "part1 part2")       # what the first one heard is kept
        self.assertTrue(s.alive is False)

    def test_a_spent_month_stops_sending(self):
        self.ledger.write_text(json.dumps({cloud_ear._month(): cloud_ear._ceiling("v1") * 60 - 5}),
                               encoding="utf-8")
        s = self.stream()
        self.feed(s, voice(30.0))
        s.finish(timeout=2)
        self.assertTrue(s.spent)
        self.assertLess(sum(self.sent[0]) / RATE, 11)

    def test_a_spent_month_sends_not_one_short_sentence(self):
        #: the first ten seconds of every connection used to go before the month was looked
        # at, so with nothing left each short sentence still went, and was counted over the ceiling.
        full = cloud_ear._ceiling("v1") * 60
        self.ledger.write_text(json.dumps({cloud_ear._month(): full}), encoding="utf-8")
        s = self.stream()
        for _ in range(3):
            self.feed(s, voice(2.0) + quiet(1.0))
            time.sleep(0.4)                          # each one its own connection
        s.finish(timeout=2)
        self.assertTrue(s.spent)
        self.assertEqual(sum(sum(c) for c in self.sent), 0)
        self.assertEqual(self.counted(), full)

    def test_the_last_seconds_of_the_month_are_used_and_not_passed(self):
        full = cloud_ear._ceiling("v1") * 60
        self.ledger.write_text(json.dumps({cloud_ear._month(): full - 4}), encoding="utf-8")
        s = self.stream()
        self.feed(s, voice(8.0))
        s.finish(timeout=2)
        self.assertTrue(s.spent)
        self.assertAlmostEqual(sum(self.sent[0]) / RATE, 4.0, delta=0.11)
        self.assertEqual(self.counted(), full)

    def test_two_streams_at_once_do_not_pass_the_month_between_them(self):
        full = cloud_ear._ceiling("v1") * 60
        self.ledger.write_text(json.dumps({cloud_ear._month(): full - 10}), encoding="utf-8")
        a, b = self.stream(), self.stream()
        for block in voice(8.0):
            a.feed(block)
            b.feed(block)
        a.finish(timeout=3)
        b.finish(timeout=3)
        self.assertLessEqual(sum(sum(c) for c in self.sent) / RATE, 10.0)
        self.assertLessEqual(self.counted(), full)
        self.assertTrue(a.spent or b.spent)

    def test_nothing_is_sent_from_the_audio_thread_while_quiet(self):
        s = self.stream()
        self.feed(s, quiet(3.0))
        self.assertTrue(s._audio.empty())
        self.assertLessEqual(s._held_samples, (cloud_ear.PRE_ROLL + cloud_ear.DECIDE + 0.1) * RATE)
        s.finish(timeout=2)


class OneLedger(unittest.TestCase):
    def test_the_editions_old_ledgers_are_added_up_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = []
            for i, months in enumerate(({"2026-09": 100.0, "_note": "x"}, {"2026-09": 20.0, "2026-10": 7.0})):
                path = Path(tmp) / f"old{i}.json"
                path.write_text(json.dumps(months), encoding="utf-8")
                old.append(path)
            shared = Path(tmp) / "shared" / "usage-speech.json"
            with mock.patch.object(cloud_ear, "LEDGER", shared), \
                 mock.patch.object(cloud_ear, "OLD_LEDGERS", tuple(old)):
                book = cloud_ear._book()
                self.assertEqual(book["2026-09"], 120.0)
                self.assertEqual(book["2026-10"], 7.0)
                cloud_ear._charge(3, "v1", sent=True)
                again = json.loads(shared.read_text(encoding="utf-8"))
                self.assertEqual(again["2026-09"], 120.0)        # not added a second time
            self.assertEqual(json.loads(old[0].read_text(encoding="utf-8"))["2026-09"], 100.0)

    def test_two_processes_counting_at_once_lose_nothing(self):
        # The editions are separate processes on one ledger; a thread lock alone let one's sum be
        # written over the other's.
        import subprocess
        with tempfile.TemporaryDirectory() as tmp:
            shared = Path(tmp) / "usage-speech.json"
            code = ("import sys, pathlib; sys.path.insert(0, sys.argv[1]); import cloud_ear; "
                    "cloud_ear.LEDGER = pathlib.Path(sys.argv[2]); cloud_ear.OLD_LEDGERS = (); "
                    "[cloud_ear._charge(1, 'v1', sent=True) for _ in range(40)]")
            procs = [subprocess.Popen([sys.executable, "-c", code, str(ROOT), str(shared)],
                                      creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                     for _ in range(3)]
            for p in procs:
                self.assertEqual(p.wait(timeout=60), 0)
            self.assertEqual(json.loads(shared.read_text(encoding="utf-8"))[cloud_ear._month()], 120.0)

    def test_every_edition_reads_the_same_ledger(self):
        import instance
        self.assertEqual(cloud_ear.LEDGER.parent, instance.shared_dir())
        self.assertEqual(len(cloud_ear.OLD_LEDGERS), len(instance.ALL) + len(instance.TRIALS))


if __name__ == "__main__":
    unittest.main()
