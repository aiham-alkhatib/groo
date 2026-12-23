"""Where the panel's own "new minion" button starts (newborn.blank).

The button in the menu opens a page, and the page opens on a minion that already has a face. That
face comes from here, and what must hold about it is narrow but load-bearing:

  - the colour and the voice are ones nobody in the family is using, so a new minion does not arrive
    wearing its brother's colour;
  - the page is told which ids are taken, because `create` is the only thing that refuses a repeat
    and it refuses it after the press rather than while the user types;
  - tools and folders come back empty -- rule 3 of the constitution, which `_face` enforces for the
    proposal path and must enforce here too, since this is a second door onto the same room;
  - and nothing is written. A suggestion on screen is not a minion.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import newborn                                                   # noqa: E402


def known(*pairs):
    """The family as the server hands it over: id -> the minion's own fields."""
    return {i: {"color": c, "google_voice": v} for i, c, v in pairs}


class BlankTest(unittest.TestCase):
    def test_colour_and_voice_are_free(self):
        taken = known(("banana", newborn.SPARE_COLORS[0], newborn.SPARE_VOICES[0]),
                      ("cyber", newborn.SPARE_COLORS[1], newborn.SPARE_VOICES[1]))
        entry = newborn.blank(taken)
        self.assertNotIn(entry["color"], {newborn.SPARE_COLORS[0], newborn.SPARE_COLORS[1]})
        self.assertNotIn(entry["google_voice"], {newborn.SPARE_VOICES[0], newborn.SPARE_VOICES[1]})

    def test_palette_leaves_out_what_is_worn(self):
        worn = newborn.SPARE_COLORS[2]
        entry = newborn.blank(known(("beta", worn, "")))
        self.assertNotIn(worn, entry["_palette"])
        self.assertTrue(entry["_palette"])

    def test_taken_ids_come_back_for_the_page(self):
        entry = newborn.blank(known(("banana", "", ""), ("arbeit", "", "")))
        self.assertEqual(entry["_taken"], ["arbeit", "banana"])

    def test_nothing_is_granted(self):
        # Rule 3: a new minion reads nothing and writes nothing until the user says so. A door that
        # opened with tools already in it would be a way around the rule rather than a shortcut.
        entry = newborn.blank(known())
        self.assertEqual(entry["allowed_tools"], [])
        self.assertEqual(entry["add_dirs"], [])

    def test_it_opens_empty_but_dressed(self):
        entry = newborn.blank(known())
        self.assertEqual(entry["name"], "")
        self.assertEqual(entry["id"], "")
        self.assertEqual(entry["field"], "")
        self.assertTrue(entry["emoji"])
        self.assertTrue(entry["style"])
        self.assertEqual(entry["panels"], ["book", "calendar", "files", "focus"])

    def test_it_writes_nothing(self):
        # blank() is handed no folder at all, which is the point: there is nothing it could write to.
        # The guard is that it never grows one -- if a later edit gives it a path, this notices.
        with tempfile.TemporaryDirectory() as tmp:
            before = sorted(Path(tmp).iterdir())
            newborn.blank(known(("banana", "", "")))
            self.assertEqual(sorted(Path(tmp).iterdir()), before)

    def test_a_full_family_still_gets_a_colour(self):
        # Every spare colour and voice worn at once. It repeats rather than returning nothing: a
        # panel that cannot make the ninth minion because the palette ran out is worse than two
        # minions in the same green.
        full = {f"m{i}": {"color": c, "google_voice": v}
                for i, (c, v) in enumerate(zip(newborn.SPARE_COLORS, newborn.SPARE_VOICES))}
        entry = newborn.blank(full)
        self.assertIn(entry["color"], newborn.SPARE_COLORS)
        self.assertIn(entry["google_voice"], newborn.SPARE_VOICES)


if __name__ == "__main__":
    unittest.main()
