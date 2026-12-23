"""A voice recording, heard ().

What must hold: the recording goes to Google in pieces under a minute, cut where it is quiet and
nothing lost between them; silence is neither sent nor paid for; the words land beside the file,
stamped as ours and saying they are an ear's hearing; a file of their own by that name is never
overwritten; and when the month is spent or Google fails, the user is told so and nothing is written.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import cloud_ear  # noqa: E402
import extract  # noqa: E402
import recording  # noqa: E402
from tests.lang_fixture import in_arabic  # noqa: E402

setUpModule = in_arabic

RATE = recording.RATE


def speech(seconds: float, loud: float = 0.1) -> np.ndarray:
    t = np.arange(int(seconds * RATE)) / RATE
    return (loud * np.sin(2 * np.pi * 220 * t)).astype("float32")


def pcm(audio: np.ndarray) -> bytes:
    return (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()


class Cutting(unittest.TestCase):
    def test_short_is_one_piece(self):
        self.assertEqual(recording.cut(speech(10)), [(0, 10 * RATE)])

    def test_long_is_cut_under_a_minute_at_the_quiet_and_nothing_is_lost(self):
        # 50 s of speech, a breath of 0.6 s, 40 s more: the cut falls inside the breath.
        audio = np.concatenate([speech(50), np.zeros(int(0.6 * RATE), "float32"), speech(40)])
        spans = recording.cut(audio)
        self.assertEqual(len(spans), 2)
        self.assertTrue(all((e - s) / RATE <= recording.PIECE for s, e in spans))
        self.assertTrue(50 * RATE <= spans[0][1] <= int(50.6 * RATE), f"cut at {spans[0][1] / RATE:.2f} s")
        self.assertEqual((spans[0][0], spans[-1][1]), (0, len(audio)))
        self.assertTrue(all(a[1] == b[0] for a, b in zip(spans, spans[1:])), "a gap or an overlap between pieces")

    def test_twenty_minutes_of_talk_without_a_breath_still_goes_in_pieces(self):
        spans = recording.cut(speech(20 * 60))
        self.assertTrue(all((e - s) / RATE <= recording.PIECE for s, e in spans))
        self.assertEqual(spans[-1][1], 20 * 60 * RATE)


class Hearing(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.file = self.dir / "task from the site.m4a"
        self.file.write_bytes(b"not decoded here")
        self.sent = []
        opts = mock.patch.object(recording, "options", lambda: {"api": "v2", "languages": ["ar-XA", "en-US"],
                                                                 "silence_rms": 0.005})
        opts.start()
        self.addCleanup(opts.stop)

    def google(self, *replies):
        answers = iter(replies)

        def hear(audio, opts, rate):
            self.sent.append(len(audio) / rate)
            answer = next(answers)
            if isinstance(answer, Exception):
                raise answer
            return answer, "google"
        patch = mock.patch.object(cloud_ear, "hear", hear)
        patch.start()
        self.addCleanup(patch.stop)

    def test_the_words_land_beside_it_stamped_and_marked_as_heard(self):
        self.google("بدي تحسبلي كميات الحديد", "for the second floor slab")
        audio = np.concatenate([speech(50), np.zeros(RATE, "float32"), speech(30)])
        out = recording.hear(self.file, pcm(audio))
        beside = extract.sidecar(self.file)
        text = beside.read_text(encoding="utf-8")
        self.assertEqual(out["name"], beside.name)
        self.assertTrue(text.startswith(extract.STAMP), "not stamped: it could never be replaced")
        self.assertIn("بدي تحسبلي كميات الحديد\n\nfor the second floor slab", text)
        self.assertIn("do not guess", text)
        self.assertIn("ar-XA+en-US", text)
        self.assertTrue(extract.is_sidecar(beside))

    def test_silence_is_not_sent(self):
        self.google("اول شي")
        audio = np.concatenate([speech(40), np.zeros(90 * RATE, "float32")])
        out = recording.hear(self.file, pcm(audio))
        self.assertEqual(len(self.sent), 1, f"sent {self.sent}")
        self.assertGreaterEqual(out["silent"], 1)

    def test_nothing_heard_writes_nothing(self):
        self.google("")
        with self.assertRaises(recording.Cannot):
            recording.hear(self.file, pcm(speech(5)))
        self.assertFalse(extract.sidecar(self.file).exists())

    def test_a_spent_month_is_said_and_nothing_is_written(self):
        self.google(cloud_ear.MonthSpent("خلصت دقائق الشهر"))
        with self.assertRaisesRegex(recording.Cannot, "خلصت دقائق الشهر"):
            recording.hear(self.file, pcm(speech(5)))
        self.assertFalse(extract.sidecar(self.file).exists())

    def test_googles_own_words_stay_in_the_log(self):
        self.google(cloud_ear.CloudEarError("503: backend unavailable at speech.googleapis.com"))
        with self.assertRaises(recording.Cannot) as caught:
            recording.hear(self.file, pcm(speech(5)))
        self.assertNotIn("googleapis", str(caught.exception))

    def test_their_own_file_by_that_name_is_never_overwritten(self):
        extract.sidecar(self.file).write_text("my own notes", encoding="utf-8")
        self.google("كلام")
        with self.assertRaises(recording.Cannot):
            recording.hear(self.file, pcm(speech(5)))
        self.assertEqual(extract.sidecar(self.file).read_text(encoding="utf-8"), "my own notes")

    def test_heard_once_unless_asked_again(self):
        self.google("مرة", "مرتين")
        recording.hear(self.file, pcm(speech(5)))
        self.assertTrue(recording.hear(self.file, pcm(speech(5)))["already"])
        recording.hear(self.file, pcm(speech(5)), force=True)
        self.assertIn("مرتين", extract.sidecar(self.file).read_text(encoding="utf-8"))

    def test_not_a_recording_and_not_samples(self):
        with self.assertRaises(recording.Cannot):
            recording.hear(self.dir / "plan.pdf", pcm(speech(1)))
        for raw in (b"", b"\x00\x01\x02"):
            with self.assertRaises(recording.Cannot):
                recording.hear(self.file, raw)
        with self.assertRaises(recording.Cannot):
            recording.samples(b"\x00\x00" * (recording.MOST_MINUTES * 60 * RATE + 1))


class Choosing(unittest.TestCase):
    def test_arabic_and_english_by_default_and_the_free_ear_until_the_user_decides(self):
        import ear
        with mock.patch.object(ear, "settings", lambda: {"tongue": {"use": "cloud", "modes": {"cloud": {
                "api": "v1", "languages": ["ar-XA"], "location": "eu"}}}}):
            opts = recording.options()
        self.assertEqual((opts["api"], opts["languages"], opts["location"]), ("v1", ["ar-XA", "en-US"], "eu"))
        with mock.patch.object(ear, "settings", lambda: {"recordings": {"api": "v2", "_note": "x"}}):
            opts = recording.options()
        self.assertEqual(opts["api"], "v2")
        self.assertNotIn("_note", opts)

if __name__ == "__main__":
    unittest.main()
