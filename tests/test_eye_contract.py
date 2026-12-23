"""The eye's two contracts (eye_contract.py).

What must hold: a picture becomes an observation only with the shell's word on what was taken, and
that word has to match the picture's own bytes; the observation carries no name or path of theirs; it
lives a short time. An answer leaves a turn only in its fields, and a mark is refused unless it sits
inside one picture that the answer names -- nothing is drawn "somewhere near".
"""
from __future__ import annotations

import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import eye  # noqa: E402
import eye_contract as contract  # noqa: E402


def png(w: int, h: int) -> bytes:
    return b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + struct.pack(">II", w, h) + b"\x08\x02\x00\x00\x00" + b"\x00" * 4


def jpeg(w: int, h: int) -> bytes:
    app0 = b"\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00" + b"\x00" * 9
    sof = b"\xff\xc0" + struct.pack(">HBHHB", 11, 8, h, w, 1) + b"\x01\x11\x00"
    return b"\xff\xd8" + app0 + sof + b"\xff\xd9"


SAID = {"source": "window", "width": 640, "height": 400}


class Observation(unittest.TestCase):
    def picture(self, data=None):
        data = data if data is not None else png(640, 400)
        return eye.Picture(eye.kind_of(data) or "image/png", data)

    def test_the_size_is_read_from_the_picture_itself(self):
        self.assertEqual(contract.size_of(png(1920, 1080)), (1920, 1080))
        self.assertEqual(contract.size_of(jpeg(706, 406)), (706, 406))
        self.assertIsNone(contract.size_of(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32))
        self.assertIsNone(contract.size_of(b"GIF89a"))

    def test_an_observation_is_ours_and_short_lived(self):
        seen = contract.observe(self.picture(), SAID, minion="m", task="t", seq=2, now=lambda: 1000.0)
        self.assertRegex(seen["id"], r"^[0-9a-f]{32}$")
        self.assertRegex(seen["sha256"], r"^[0-9a-f]{64}$")
        self.assertEqual((seen["source"], seen["width"], seen["height"], seen["seq"]), ("window", 640, 400, 2))
        self.assertEqual(seen["expires_at"] - seen["taken_at"], contract.OBSERVATION_TTL)
        self.assertTrue(contract.fresh(seen, now=lambda: 1000.0 + contract.OBSERVATION_TTL - 1))
        self.assertFalse(contract.fresh(seen, now=lambda: 1000.0 + contract.OBSERVATION_TTL))
        self.assertFalse(contract.fresh(None))
        two = contract.observe(self.picture(), SAID, minion="m", task="t", seq=3)
        self.assertNotEqual(seen["id"], two["id"])

    def test_what_the_shell_says_must_match_and_carry_nothing_of_theirs(self):
        refused = [None, "window", {}, {**SAID, "width": 641}, {**SAID, "height": 0}, {**SAID, "source": "desktop"},
                   {**SAID, "width": True}, {**SAID, "width": "640"}, {**SAID, "title": "Payroll.xlsx - Excel"},
                   {**SAID, "path": "C:/Users/x"}]
        for said in refused:
            with self.subTest(said=said), self.assertRaises(eye.Refused):
                contract.observe(self.picture(), said, minion="m", task="t", seq=1)
        with self.assertRaises(eye.Refused):
            contract.observe(self.picture(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32), SAID, minion="m", task="t", seq=1)

    def test_a_screen_and_a_jpeg_are_observations_too(self):
        seen = contract.observe(self.picture(jpeg(2560, 1440)), {"source": "screen", "width": 2560, "height": 1440},
                                minion="m", task="t", seq=1)
        self.assertEqual(seen["source"], "screen")

    def test_a_part_of_a_screen_is_an_observation_and_says_so(self):
        # the user dragged a part of a screen; the picture is that part, at its own size
        seen = contract.observe(self.picture(png(270, 180)), {"source": "region", "width": 270, "height": 180},
                                minion="m", task="t", seq=1)
        self.assertEqual(seen["source"], "region")
        with self.assertRaises(eye.Refused):
            contract.observe(self.picture(png(270, 180)), {"source": "desktop", "width": 270, "height": 180},
                             minion="m", task="t", seq=1)


class Answer(unittest.TestCase):
    SEEN = "0123456789abcdef0123456789abcdef"

    def answer(self, **change):
        return {**contract.from_reply("افتح القائمة من هون.", self.SEEN), **change}

    def test_the_marks_line_is_cut_off_the_words(self):
        mark = {"type": "point", "x": 0.5, "y": 0.5}
        self.assertEqual(eye.split_marks("مرحبا"), ("مرحبا", []))
        self.assertEqual(eye.split_marks('هون\n[[MARKS]] [{"type": "point", "x": 0.5, "y": 0.5}]'), ("هون", [mark]))
        self.assertEqual(eye.split_marks('هون\n[[MARKS]]\n```json\n[{"type": "point", "x": 0.5, "y": 0.5}]\n```'),
                         ("هون", [mark]))
        self.assertEqual(eye.split_marks("هون [[MARKS]] not json"), ("هون", None))
        self.assertEqual(eye.split_marks('هون [[MARKS]] {"type": "point"}'), ("هون", None))
        # while it is written: nothing of the line, nor of what could still become it
        for arriving, seen in (("هون [[MARKS]] [{", "هون"), ("هون [[MA", "هون"), ("هون [", "هون"),
                               ("هون", "هون"), ("a[[b", "a[[b")):
            self.assertEqual(eye.shown(arriving), seen, arriving)

    def test_marks_to_show_all_or_none(self):
        seen = {"id": self.SEEN, "expires_at": 200.0}
        now = lambda: 100.0  # noqa: E731
        good = [{"type": "point", "x": 0.7, "y": 0.1, "confidence": 0.9}, {"type": "box", "x": 0.1, "y": 0.2, "w": 0.3, "h": 0.1}]
        self.assertEqual(contract.marks_to_show(good, seen, now), good)
        unsure = good + [{"type": "point", "x": 0.2, "y": 0.2, "confidence": 0.3}]
        self.assertEqual(contract.marks_to_show(unsure, seen, now), good, "the unsure one was drawn")
        for name, marks, picture, at in (
                ("malformed", None, seen, now), ("empty", [], seen, now),
                ("one is a click", good + [{"type": "click", "x": 0.5, "y": 0.5}], seen, now),
                ("off the picture", [{"type": "point", "x": 1.5, "y": 0.5}], seen, now),
                ("too many", [good[0]] * (contract.MAX_MARKS + 1), seen, now),
                ("no picture", good, None, now), ("picture too old", good, seen, lambda: 300.0)):
            self.assertEqual(contract.marks_to_show(marks, picture, at), [], name)
        answer = contract.check_answer(contract.from_reply("هون", self.SEEN, good))
        self.assertEqual(answer["annotations"], good)
        self.assertEqual(contract.from_reply(eye.LOOK, None, good)["annotations"], [], "LOOK carried marks")

    def test_todays_answer_in_its_fields(self):
        self.assertEqual(contract.from_reply("مرحبا"), {"display_text": "مرحبا", "speech_text": "مرحبا",
                                                        "annotations": [], "needs_new_observation": False,
                                                        "observation_id": None})
        look = contract.from_reply(eye.LOOK)
        self.assertTrue(look["needs_new_observation"])
        self.assertEqual(look["display_text"], "")
        for good in (contract.from_reply("مرحبا"), look, self.answer()):
            self.assertIs(contract.check_answer(good), good)

    def test_a_mark_inside_one_named_picture_passes(self):
        marks = [{"type": "point", "x": 0.72, "y": 0.14, "label": "Layers", "confidence": 0.91},
                 {"type": "box", "x": 0.1, "y": 0.2, "w": 0.3, "h": 0.4}]
        contract.check_answer(self.answer(annotations=marks))

    def test_refused_answers(self):
        bad = {
            "not a dict": [],
            "a field missing": {k: v for k, v in self.answer().items() if k != "speech_text"},
            "a field added": self.answer(action="click"),
            "words not text": self.answer(display_text=12),
            "too long": self.answer(display_text="x" * (contract.MAX_TEXT + 1)),
            "look not yes/no": self.answer(needs_new_observation="no"),
            "asks to look AND answers": self.answer(needs_new_observation=True),
            "neither looks nor answers": self.answer(display_text="  "),
            "an observation that is not ours": self.answer(observation_id="../x"),
            "a mark on no picture": self.answer(observation_id=None, annotations=[{"type": "point", "x": .5, "y": .5}]),
            "a mark off the picture": self.answer(annotations=[{"type": "point", "x": 1.2, "y": .5}]),
            "a box past the edge": self.answer(annotations=[{"type": "box", "x": .8, "y": .1, "w": .3, "h": .1}]),
            "an empty box": self.answer(annotations=[{"type": "box", "x": .1, "y": .1, "w": 0, "h": .1}]),
            "a click dressed as a mark": self.answer(annotations=[{"type": "click", "x": .5, "y": .5}]),
            "a mark with more in it": self.answer(annotations=[{"type": "point", "x": .5, "y": .5, "press": True}]),
            "screen pixels, not 0..1": self.answer(annotations=[{"type": "point", "x": 640, "y": 12}]),
            "a long label": self.answer(annotations=[{"type": "point", "x": .5, "y": .5, "label": "x" * 81}]),
            "too many marks": self.answer(annotations=[{"type": "point", "x": .5, "y": .5}] * (contract.MAX_MARKS + 1)),
        }
        for why, answer in bad.items():
            with self.subTest(why), self.assertRaises(eye.Refused):
                contract.check_answer(answer)


if __name__ == "__main__":
    unittest.main()
