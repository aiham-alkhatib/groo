"""A card over 20,000 characters puts one line in the turn's note, asking the minion to trim it.

The card is read on every session, so its size is paid on every session. Nothing here reads this machine's settings or cards
-- every card is written into a temporary folder, and the lock is passed in, not looked up.

Run with: python -m unittest tests.test_card_cap
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import card_cap                                                 # noqa: E402
import hub as hub_module                                        # noqa: E402

FIXTURE_ID = "fixture-minion"


class Find(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_the_one_card_shaped_file_is_the_card(self) -> None:
        card = self.folder / "تجربة — مينيون الاختبار.md"
        card.write_text("x", encoding="utf-8")
        (self.folder / "ملاحظات.md").write_text("x", encoding="utf-8")
        self.assertEqual(card_cap.find(self.folder), card)

    def test_the_article_form_is_a_card_too(self) -> None:
        """Some cards say `— المينيون` ("the minion", with the article); the panel's own pattern missed them."""
        card = self.folder / "غاما — المينيون المستشار القانوني.md"
        card.write_text("x", encoding="utf-8")
        self.assertEqual(card_cap.find(self.folder), card)

    def test_two_cards_is_not_a_guess(self) -> None:
        for name in ("أ — مينيون ١.md", "ب — مينيون ٢.md"):
            (self.folder / name).write_text("x", encoding="utf-8")
        self.assertIsNone(card_cap.find(self.folder))

    def test_a_card_in_a_sub_folder_is_a_memory_file(self) -> None:
        (self.folder / "ذاكرة").mkdir()
        (self.folder / "ذاكرة" / "تجربة — مينيون · دروس.md").write_text("x", encoding="utf-8")
        self.assertIsNone(card_cap.find(self.folder))

    def test_a_stated_card_wins_and_must_exist(self) -> None:
        stated = self.folder / "elsewhere.md"
        self.assertIsNone(card_cap.find(self.folder, stated))
        stated.write_text("x", encoding="utf-8")
        self.assertEqual(card_cap.find(self.folder, stated), stated)


class Note(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.card = Path(self.tmp.name) / "تجربة — مينيون الاختبار.md"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def sized(self, n: int) -> Path:
        self.card.write_text("ا" * n, encoding="utf-8")
        return self.card

    def test_characters_not_bytes(self) -> None:
        """20,000 Arabic letters are 40,000 bytes -- and still exactly at the cap, not over it."""
        self.assertIsNone(card_cap.note(self.sized(card_cap.CAP), locked=True))
        self.assertIsNotNone(card_cap.note(self.sized(card_cap.CAP + 1), locked=True))

    def test_the_line_says_how_big_and_where_to_trim_to(self) -> None:
        line = card_cap.note(self.sized(card_cap.CAP + 1), locked=True)
        self.assertIn("20,001", line)
        self.assertIn("17,000", line)
        self.assertIn("Delete nothing", line)

    def test_a_minion_that_cannot_write_hears_nothing(self) -> None:
        """Asking for what it cannot do would ask for a permission on every turn."""
        big = self.sized(card_cap.CAP + 1)
        self.assertIsNone(card_cap.note(big, allowed_tools=["WebSearch"], locked=False))
        self.assertIsNone(card_cap.note(big, allowed_tools=["Edit"], locked=False))
        self.assertIsNotNone(card_cap.note(big, allowed_tools=["Write", "Edit"], locked=False))
        self.assertIsNotNone(card_cap.note(big, allowed_tools=[], locked=True))

    def test_no_card_is_no_line(self) -> None:
        self.assertIsNone(card_cap.note(None, locked=True))


class TheTurnNote(unittest.TestCase):
    """The line reaches the turn through hub._note_for, and only while the card is over."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name)
        self.card = self.folder / "تجربة — مينيون الاختبار.md"
        minion = SimpleNamespace(id=FIXTURE_ID, cwd=str(self.folder), card="", note="",
                                 allowed_tools=[])
        self.hub = SimpleNamespace(minions={FIXTURE_ID: minion}, voice_on=False)
        self.locked = mock.patch.object(hub_module.broker_policy, "server_for", return_value="srv")
        self.locked.start()

    def tearDown(self) -> None:
        self.locked.stop()
        self.tmp.cleanup()

    def note(self) -> str:
        return hub_module.Hub._note_for(self.hub, FIXTURE_ID)

    def test_over_the_cap_the_turn_carries_the_line(self) -> None:
        self.card.write_text("ا" * (card_cap.CAP + 1), encoding="utf-8")
        self.assertIn("over the limit", self.note())

    def test_under_the_cap_the_note_is_what_it_was(self) -> None:
        self.card.write_text("ا" * 100, encoding="utf-8")
        self.assertNotIn("over the limit", self.note())

    def test_a_failure_here_never_costs_the_turn(self) -> None:
        self.card.write_text("ا" * (card_cap.CAP + 1), encoding="utf-8")
        with mock.patch.object(hub_module.card_cap, "size", side_effect=RuntimeError("boom")):
            self.assertNotIn("over the limit", self.note())


class FixtureIsolation(unittest.TestCase):
    def test_no_fixture_is_a_real_minion(self) -> None:
        import json
        file = Path(hub_module.__file__).parent / "minions.json"
        if not file.is_file():
            self.skipTest("no registry in this copy: nobody for a fixture to be mistaken for")
        registry = json.loads(file.read_text(encoding="utf-8"))
        ids = {m["id"] for m in (registry if isinstance(registry, list) else registry["minions"])}
        self.assertNotIn(FIXTURE_ID, ids)


if __name__ == "__main__":
    unittest.main()
