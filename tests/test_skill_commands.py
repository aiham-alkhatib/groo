"""A minion's skills as / commands (skills.given_to, skills.invocation).

What this pins: the shelf in the minion's own folder is what the menu offers, a link on the way is not
followed, `/name words` becomes the skill's text with their words under it, and anything that is not one
of this minion's skills goes to the engine exactly as the user typed it.

Temporary folders only; nothing touches the real vault or settings.
"""
from __future__ import annotations

import _winapi
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import skill_runtime                                            # noqa: E402
import skills                                                   # noqa: E402

SKILL = "---\nname: letters\ndescription: Write a formal letter.\n---\n\nStart with the date. LETTERS-CANARY\n"


class Shelf(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "minion"
        self.other = Path(self.tmp.name) / "brother"
        for holder in (patch.object(skill_runtime, "SAID_AR", Path(self.tmp.name) / "none.json"),):
            holder.start()
            self.addCleanup(holder.stop)
        skill_runtime._said_cache = None

    def tearDown(self):
        for p in self.home.rglob("*"):
            if p.is_junction():
                os.rmdir(p)

    def give(self, folder: Path, name: str, text: str = SKILL) -> Path:
        where = folder / ".claude" / "skills" / name
        where.mkdir(parents=True, exist_ok=True)
        (where / "SKILL.md").write_text(text, encoding="utf-8")
        return where

    def test_the_menu_lists_the_shelf_by_name_and_line(self):
        self.give(self.home, "letters")
        self.assertEqual(skills.given_to(str(self.home)),
                         [{"name": "letters", "title": "letters", "says": "Write a formal letter."}])

    def test_no_shelf_is_no_skills(self):
        self.assertEqual(skills.given_to(str(self.home)), [])

    def test_a_folder_without_skill_md_or_with_a_strange_name_is_left_out(self):
        (self.home / ".claude" / "skills" / "empty").mkdir(parents=True)
        self.give(self.home, "bad name")
        self.assertEqual(skills.given_to(str(self.home)), [])

    def test_a_linked_skill_is_not_offered_or_run(self):
        self.give(self.other, "theirs")
        (self.home / ".claude" / "skills").mkdir(parents=True)
        _winapi.CreateJunction(str(self.other / ".claude" / "skills" / "theirs"),
                               str(self.home / ".claude" / "skills" / "theirs"))
        self.assertEqual(skills.given_to(str(self.home)), [])
        self.assertIsNone(skills.invocation(str(self.home), "/theirs go"))

    def test_the_skill_and_their_words_reach_the_engine(self):
        self.give(self.home, "letters")
        sent = skills.invocation(str(self.home), "/letters to the landlord\nabout the heating")
        self.assertIn("LETTERS-CANARY", sent)
        self.assertIn('<skill name="letters">', sent)
        self.assertTrue(sent.endswith("The request: to the landlord\nabout the heating"))
        self.assertIn(".claude/skills/letters/", sent)

    def test_the_name_is_matched_whatever_its_case_and_with_no_words(self):
        self.give(self.home, "letters")
        sent = skills.invocation(str(self.home), "/Letters")
        self.assertIn("/letters", sent)
        self.assertIn("do what the skill is for", sent)

    def test_anything_else_goes_as_typed(self):
        self.give(self.home, "letters")
        for text in ("hello", "/nothere x", "/../x", "/", "/letters2", "letters", " /letters"):
            self.assertIsNone(skills.invocation(str(self.home), text), text)


if __name__ == "__main__":
    unittest.main()
