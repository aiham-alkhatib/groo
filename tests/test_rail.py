"""An agent's side panel and the developer mode (rail.py · ui/rail.js).


What is held here: a rail from the browser is stored only as page names the panel knows; the birth
keeps it in the registry and the minion carries it to the page; the switch is off until the user turns it
on; and the Python list of names is the page's list -- the two languages are where a name added on
one side only would live unnoticed.
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import bridge                                                    # noqa: E402
import newborn as rail_newborn                                   # noqa: E402
import rail                                                      # noqa: E402
from tests.test_newborn_card import BornWithACard                # noqa: E402


class TheNames(unittest.TestCase):
    def test_the_server_knows_the_pages_the_panel_draws(self):
        js = (ROOT / "ui" / "rail.js").read_text(encoding="utf-8")
        drawn = re.search(r"export const PAGES = \[([^\]]*)\]", js).group(1)
        # A page name may carry a hyphen (the training panel's fit-today).
        self.assertEqual(tuple(re.findall(r"'([a-z-]+)'", drawn)), rail.PAGES)

    def test_only_known_pages_are_kept_once_in_order(self):
        self.assertEqual(rail.checked(["skills", "eye", "files", "skills", 3, None, "../x", "profile"]),
                         ["skills", "files", "profile"])

    def test_anything_but_a_list_is_no_rail(self):
        for sent in (None, "files", {"files": 1}, 7):
            self.assertEqual(rail.checked(sent), [])


class TheSwitch(unittest.TestCase):
    def test_off_until_the_user_turns_it_on(self):
        for kept in ({}, {"developer": "yes"}, {"developer": 1}, {"developer": False}):
            with patch("settings.section", return_value=kept):
                self.assertFalse(rail.developer())
        with patch("settings.section", return_value={"developer": True}):
            self.assertTrue(rail.developer())

    def test_saving_writes_ui_developer(self):
        with patch("settings.remember") as remember:
            self.assertTrue(rail.set_developer(True))
        remember.assert_called_once_with("ui", "developer", True)


class BornWithItsRail(BornWithACard):
    def registry(self):
        path = rail_newborn.vault_file(str(self.root))
        return {m["id"]: m for m in json.loads(path.read_text(encoding="utf-8"))["minions"]}

    def test_the_birth_keeps_the_rail_checked(self):
        self.made(rail=["plugins", "skills", "C:/", "files", "profile"])
        self.assertEqual(self.registry()["fixture-sigma"]["rail"], ["plugins", "skills", "files", "profile"])

    def test_no_rail_writes_none(self):
        self.made(rail=["nothing-known"])
        self.assertNotIn("rail", self.registry()["fixture-sigma"])

    def test_a_draft_keeps_its_rail_for_the_finish(self):
        self.made(draft=True, rail=["plugins", "files"])
        self.assertEqual(self.registry()["fixture-sigma"]["rail"], ["plugins", "files"])

    def test_the_minion_carries_it_to_the_page(self):
        self.made(rail=["skills", "files"])
        known = bridge.Minion.__dataclass_fields__.keys()
        entry = self.registry()["fixture-sigma"]
        with patch.object(bridge.vault, "resolve", side_effect=lambda s: str(s)):
            minion = bridge.Minion(**{k: v for k, v in entry.items() if k in known}, voice="")
        self.assertEqual(vars(minion)["rail"], ["skills", "files"])


del BornWithACard            # its own tests run from their own file


if __name__ == "__main__":
    unittest.main()
