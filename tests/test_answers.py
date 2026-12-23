"""A question card answered: the answers go on its line, and the reply is not written twice."""
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import hub
from conversations import Conversations


class AnswerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp())
        self.events = []
        self.fake = SimpleNamespace(convos=Conversations(self.dir), _answering={},
                                    publish=lambda kind, **k: self.events.append((kind, k)))
        self.card = {"id": "q1", "who": "ask", "text": "", "questions": [{"q": "?", "options": []}]}
        self.fake.convos.add_note("gamma", self.card, "claude")

    def tearDown(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)

    def answer(self, *args):
        return hub.Hub.answer_questions(self.fake, "gamma", *args)

    def test_the_answers_are_kept_on_the_card(self) -> None:
        out = self.answer("q1", [["الأول"], ["تخطّيت"]], "ردّي")
        self.assertTrue(out["ok"])
        kept = self.fake.convos.active("gamma")["notes"][0]
        self.assertEqual(kept["answers"], [["الأول"], ["تخطّيت"]])
        self.assertEqual(self.fake._answering["gamma"], ("q1", "ردّي"))
        self.assertEqual(self.events[-1][0], "answered")

    def test_nonsense_is_refused(self) -> None:
        for answers, reply in (([], "x"), ([[""]], "x"), ("x", "x"), ([["a"]], "  ")):
            with self.subTest(answers=answers, reply=reply):
                self.assertFalse(self.answer("q1", answers, reply)["ok"])

    def test_only_a_question_line_takes_answers(self) -> None:
        self.fake.convos.add_note("gamma", {"id": "m1", "who": "gamma", "text": "hi"}, "claude")
        self.assertFalse(self.answer("m1", [["a"]], "a")["ok"])
        self.assertFalse(self.answer("nothing", [["a"]], "a")["ok"])


if __name__ == "__main__":
    unittest.main()
