"""The program's guide for its agents (guide.py).


What is held: every side-panel page has a guide; a guide names buttons only by keys the page's books
have (a renamed or removed button fails here, not in a user's question); a guide stays short; the agent
gets the guides for its own pages, in the panel's language, and nothing of another page's; and the
folder they go into is never listed among their files or their notes.
"""
from __future__ import annotations

import re
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import guide        # noqa: E402
import i18n         # noqa: E402
import rail         # noqa: E402
import uploads      # noqa: E402


def agent(rail_pages=None, cwd=""):
    return SimpleNamespace(rail=rail_pages or [], cwd=cwd)


class TheTexts(unittest.TestCase):
    def test_every_page_and_the_basics_have_a_guide(self):
        for name in (guide.BASICS, *rail.PAGES):
            self.assertTrue((guide.ROOT / f"{name}.md").is_file(), name)

    def test_the_user_has_no_gender(self):
        # video: "Their study week", "What the user does here" -- the agent reads these, and the user
        # may be a woman. "the user" or "they", never the user or theirs.
        for path in sorted(guide.ROOT.glob("*.md")):
            words = re.sub(r"\{\{[^}]*\}\}", " ", path.read_text(encoding="utf-8"))
            self.assertEqual(re.findall(r"\b(?:[Hh]e|[Hh]is|[Hh]im|[Hh]imself)\b", words), [], path.name)

    def test_every_named_button_is_in_the_english_book(self):
        book = i18n.ui_book(i18n.ENGLISH)
        for path in guide.ROOT.glob("*.md"):
            for key in guide.KEY.findall(path.read_text(encoding="utf-8")):
                self.assertIn(key, book, f"{path.name}: {key}")

    def test_no_guide_grows_past_its_size(self):
        for path in guide.ROOT.glob("*.md"):
            self.assertLessEqual(len(path.read_text(encoding="utf-8")), guide.MAX_CHARS, path.name)

    def test_no_label_is_typed_by_hand_in_quotes(self):
        # A quoted word is the panel's own, from its book; a hand-typed one goes stale unseen.
        for path in guide.ROOT.glob("*.md"):
            text = guide.KEY.sub("", path.read_text(encoding="utf-8"))
            self.assertIsNone(re.search(r"[“”]", text), path.name)

    def test_a_missing_page_is_never_sent_to(self):
        # Asked for a page it does not have, an agent once sent the user to one that was not there.
        basics = (guide.ROOT / "basics.md").read_text(encoding="utf-8")
        section = basics.split("## Pages this agent does not have", 1)[1].split("\n## ", 1)[0]
        self.assertIn("never send them to it", section)
        for key in guide.KEY.findall(section):
            self.assertNotIn(key.removeprefix("layout.menu."), ("markets", "today", "posts", "study"), section)


class TheRender(unittest.TestCase):
    def test_a_key_becomes_the_panel_word_in_quotes(self):
        self.assertEqual(guide.render("{{layout.menu.files}}", "en"), "“" + i18n.ui_book("en")["layout.menu.files"] + "”")

    def test_the_arabic_page_gets_the_arabic_words(self):
        word = i18n.ui_book("ar").get("layout.menu.files")
        self.assertTrue(word)
        self.assertEqual(guide.render("{{layout.menu.files}}", "ar"), f"“{word}”")


class ThePages(unittest.TestCase):
    """The same answers as tests/test_rail.mjs gives railPages, with profile kept (it is asked about)."""

    # Work is on every agent's panel (ui/rail.js ALWAYS), so its guide is in every list, before the files.
    def test_no_rail_is_files_and_profile(self):
        self.assertEqual(guide.pages(agent(), developer=False), ["profile"])

    def test_the_developer_mode_adds_its_three(self):
        self.assertEqual(guide.pages(agent(), developer=True),
                         ["plugins", "connectors", "skills", "profile"])

    def test_a_programming_rail_brings_work_and_files(self):
        self.assertEqual(guide.pages(agent(["plugins", "connectors", "skills"]), developer=False),
                         ["plugins", "connectors", "skills", "work", "files"])

    def test_unknown_names_are_dropped(self):
        self.assertEqual(guide.pages(agent(["skills", "nothing"]), developer=False), ["skills", "work", "files"])


class ThePlacing(unittest.TestCase):
    def test_its_own_pages_only_and_the_old_ones_go(self):
        with tempfile.TemporaryDirectory() as home:
            files = guide.place(home, ["skills", "files"], "en")
            self.assertEqual(files, ["basics.md", "skills.md", "files.md"])
            folder = Path(home) / guide.GUIDE_DIR
            self.assertEqual(sorted(p.name for p in folder.iterdir()), ["basics.md", "files.md", "skills.md"])
            self.assertNotIn("{{", (folder / "skills.md").read_text(encoding="utf-8"))
            guide.place(home, ["files"], "en")
            self.assertEqual(sorted(p.name for p in folder.iterdir()), ["basics.md", "files.md"])

    def test_an_unchanged_guide_is_not_written_again(self):
        with tempfile.TemporaryDirectory() as home:
            guide.place(home, ["files"], "en")
            target = Path(home) / guide.GUIDE_DIR / "files.md"
            with patch.object(Path, "write_text") as wrote:
                guide.place(home, ["files"], "en")
            wrote.assert_not_called()
            self.assertTrue(target.is_file())

    def test_the_note_names_the_pages(self):
        with tempfile.TemporaryDirectory() as home:
            told = guide.note(home, ["skills", "work"], "en")
            self.assertIn("skills.md, work.md", told)
            self.assertIn(guide.GUIDE_DIR, told)

    def test_no_folder_no_note(self):
        self.assertIsNone(guide.note("", ["files"], "en"))
        self.assertIsNone(guide.note(str(ROOT / "no-such-folder"), ["files"], "en"))


class TheTurn(unittest.TestCase):
    """The hub's note for a turn names the guide, and the agent's folder has its own pages after it."""

    def note(self, cwd: str, rail_pages: list[str]) -> str:
        import hub as hub_module
        minion = SimpleNamespace(id="g", cwd=cwd, card="", note="", allowed_tools=[], name="G", rail=rail_pages)
        hub = SimpleNamespace(minions={"g": minion}, voice_on=False, sessions={})
        with patch.object(hub_module.broker_policy, "server_for", return_value=None), \
                patch.object(rail, "developer", return_value=False):
            return hub_module.Hub._note_for(hub, "g")

    def test_a_turn_carries_the_guide_for_its_pages(self):
        with tempfile.TemporaryDirectory() as home:
            told = self.note(home, ["skills", "files"])
            self.assertIn(guide.GUIDE_DIR + "/", told)
            self.assertIn("skills.md", told)
            self.assertIn("work.md", told)
            folder = Path(home) / guide.GUIDE_DIR
            self.assertEqual(sorted(p.name for p in folder.iterdir()), ["basics.md", "files.md", "skills.md", "work.md"])

    def test_a_folder_that_is_not_there_costs_the_turn_nothing(self):
        told = self.note(str(ROOT / "no-such-folder"), ["skills"])
        self.assertNotIn(guide.GUIDE_DIR, told or "")


class NeverHisFiles(unittest.TestCase):
    def test_not_a_place_to_move_a_file_to(self):
        with tempfile.TemporaryDirectory() as home:
            guide.place(home, ["files"], "en")
            (Path(home) / "Letters").mkdir()
            self.assertEqual(uploads.folders(home), ["Letters"])


if __name__ == "__main__":
    unittest.main()
