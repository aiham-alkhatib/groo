"""A minion born on the panel is born with a card.

WHY THIS FILE EXISTS

Sigma was made on the creation page. `newborn.create` made their folder and their row in the
registry and nothing else, so six days later the user had no card, no line in the family, and nothing in
the vault that said the user existed -- the family guard reads the family, and the user was never in it.

What is held here is the trace, not the prose: a finished birth leaves a card under the name every
card has, one the panel's own `discover` would recognise; a draft leaves none; and a card that is
already there is never written over.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import newborn                                                   # noqa: E402
import powers                                                    # noqa: E402


class BornWithACard(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / newborn.PROJECTS).mkdir(parents=True, exist_ok=True)
        for module in (newborn, powers):
            patcher = patch.object(module.vault, "root", return_value=self.root)
            patcher.start()
            self.addCleanup(patcher.stop)
        for name, fake in (("store", lambda f: str(f)), ("resolve", lambda s: str(s))):
            patcher = patch.object(newborn.vault, name, side_effect=fake)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = patch.object(newborn.walls, "denied", return_value=False)
        patcher.start()
        self.addCleanup(patcher.stop)
        # The machine's settings are not read by a test: the language is named here.
        patcher = patch.object(newborn.i18n, "language", return_value="ar")
        patcher.start()
        self.addCleanup(patcher.stop)

    def made(self, draft=False, **entry):
        base = {"id": "fixture-sigma", "name": "سيغما", "emoji": "📈",
                "field": "تسويق وإطلاق المنتجات", "style": "عملي ومختصر", "why": "لإطلاق المنتج"}
        base.update(entry)
        return newborn.create(str(self.root), base, {}, draft=draft)

    def folder(self, name="سيغما"):
        return self.root / newborn.PROJECTS / name

    def test_a_finished_birth_leaves_a_card_discover_would_find(self):
        self.made()
        card = newborn.card_in(self.folder())
        self.assertIsNotNone(card)
        self.assertEqual(card.name, "سيغما — minion تسويق وإطلاق المنتجات.md")
        emoji, latin = newborn._card_face(card)
        self.assertEqual((emoji, latin), ("📈", "fixture-sigma"))

    def test_the_card_carries_what_the_design_gave(self):
        self.made(powers={"read": True, "write": False, "run": False, "web": True, "notes": True})
        text = newborn.card_in(self.folder()).read_text(encoding="utf-8")
        for said in ("تسويق وإطلاق المنتجات", "عملي ومختصر", "لإطلاق المنتج", "`Read`"):
            self.assertIn(said, text)
        self.assertNotIn("{", text)                  # every placeholder was filled

    def test_a_draft_leaves_no_card(self):
        self.made(draft=True)
        self.assertIsNone(newborn.card_in(self.folder()))

    def test_finishing_a_draft_writes_the_card(self):
        self.made(draft=True)
        newborn.create(str(self.root), {"id": "fixture-sigma", "name": "سيغما", "emoji": "📈",
                                        "field": "تسويق"}, {"fixture-sigma": {"draft": True}})
        self.assertIsNotNone(newborn.card_in(self.folder()))

    def test_a_card_that_is_there_is_never_written_over(self):
        folder = self.folder()
        folder.mkdir(parents=True)
        # Written with the Arabic word: a card in either language is a card (newborn.CARD).
        mine = folder / "سيغما — مينيون التسويق.md"
        mine.write_text("# بطاقة مكتوبة بالإيد", encoding="utf-8")
        self.made()
        self.assertEqual(mine.read_text(encoding="utf-8"), "# بطاقة مكتوبة بالإيد")
        self.assertEqual(len(list(folder.glob("*.md"))), 1)

    def test_a_field_cannot_carry_the_card_out_of_its_folder(self):
        self.made(field="../../خارج/التسويق")
        cards = list(self.folder().glob("*.md"))
        self.assertEqual(len(cards), 1)
        self.assertEqual(cards[0].parent, self.folder())


if __name__ == "__main__":
    unittest.main()


class ADraftCanBeCarriedOn(BornWithACard):
    """a draft saved on the first run had nothing kept to carry on from -- the description,
    the switches and the skills were gone, and only the name and face were in the row."""

    def test_a_draft_keeps_what_the_page_needs_to_open_it_again(self):
        got = self.made(draft=True, want="  helps me   prepare interviews ", skills=["tool:watch", 3],
                        powers={"read": True, "web": False}, folders=["notes", None])
        self.assertEqual(got["resume"], {"want": "helps me prepare interviews",
                                         "powers": {"read": True, "web": False},
                                         "folders": ["notes"], "skills": ["tool:watch"]})
        self.assertNotIn("want", got)
        self.assertNotIn("skills", got)

    def test_a_finished_minion_keeps_no_resume(self):
        self.made(draft=True, want="x" * 900)
        got = newborn.create(str(self.root), {"id": "fixture-sigma", "name": "سيغما", "emoji": "📈",
                                              "field": "تسويق", "want": "w", "resume": {"want": "w"}},
                             {"fixture-sigma": {"draft": True}})
        self.assertNotIn("resume", got)
        self.assertNotIn("want", got)

    def test_the_kept_description_is_cut_like_the_design_step_cuts_it(self):
        got = self.made(draft=True, want="x" * 900)
        self.assertEqual(len(got["resume"]["want"]), newborn.WANT_MAX)


class ABirthKeepsItsBrief(BornWithACard):
    """a finished minion kept nothing of the description it was made from. A ready agent
    made from a press on the creation page knew its name and none of its job. The description now goes
    into its card, and a fixed line of the program's -- never their words -- tells it to read the card."""

    def test_the_description_goes_into_the_card(self):
        self.made(want="  helps me   find work ")
        text = newborn.card_in(self.folder()).read_text(encoding="utf-8")
        self.assertIn(newborn.i18n.t("server.newborn.card.want"), text)
        self.assertIn("helps me find work", text)

    def test_the_note_points_at_the_card_and_never_carries_their_words(self):
        got = self.made(want='find work " & del')
        self.assertEqual(got["note"], newborn.i18n.t("server.newborn.note.card"))
        self.assertNotIn("del", got["note"])

    def test_no_description_no_note_and_no_section(self):
        got = self.made()
        self.assertNotIn("note", got)
        text = newborn.card_in(self.folder()).read_text(encoding="utf-8")
        self.assertNotIn(newborn.i18n.t("server.newborn.card.want"), text)

    def test_a_note_the_program_gave_is_kept(self):
        # The Hermes import hands its own note (hermes_import.NOTE_FILE); a description does not replace it.
        got = self.made(want="find work", note="Read SOUL.md first.")
        self.assertEqual(got["note"], "Read SOUL.md first.")

    def test_a_draft_has_no_note(self):
        got = self.made(draft=True, want="find work")
        self.assertNotIn("note", got)
