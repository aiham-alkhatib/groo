"""The language setting (i18n.py): one of the two languages whatever the file says, the page's tag
the right way round, and a missing string shown as its name rather than as nothing."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import i18n  # noqa: E402


def set_to(value):
    return mock.patch.object(i18n.settings, "section", lambda name: {"language": value} if name == "ui" else {})


class Language(unittest.TestCase):
    def test_the_two_languages_and_their_direction(self):
        for value, lang, way in (("en", "en", "ltr"), ("AR", "ar", "rtl")):
            with set_to(value):
                self.assertEqual(i18n.language(), lang)
                self.assertEqual(i18n.html_tag(), f'<html lang="{lang}" dir="{way}">')

    def test_anything_else_is_the_default(self):
        for value in (None, "", "fr", 3):
            with set_to(value):
                self.assertEqual(i18n.language(), i18n.DEFAULT)

    def test_the_default_is_english(self):
        self.assertEqual(i18n.DEFAULT, "en")

    def test_a_missing_string_falls_back_to_english_then_to_its_key(self):
        books = {"en": {"a": "Hello {name}"}, "ar": {}}
        with mock.patch.object(i18n, "ui_book", lambda lang: books[lang]):
            self.assertEqual(i18n.t("a", "ar", name="Sam"), "Hello Sam")
            self.assertEqual(i18n.t("nowhere", "ar"), "nowhere")

    def test_the_served_page_starts_with_the_tag_the_server_replaces(self):
        page = (Path(__file__).resolve().parents[1] / "ui" / "index.html").read_text(encoding="utf-8")
        self.assertEqual(len(i18n.HTML_TAG.findall(page)), 1, "page() writes the language over this tag")


if __name__ == "__main__":
    unittest.main()
