"""The languages are the books.

A language is a file in ui/lang/ and nothing else lists it: a new book shows in the settings menu,
can be chosen, and a key it lacks is counted. Asked on a copy of the books in a temp folder (nothing
here writes to ui/lang/), and the two routes asked of the real `server.Panel` -- with the saving
itself stubbed, so no test changes the real settings.
"""
from __future__ import annotations

import http.client
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import i18n  # noqa: E402


class Books(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp())
        for code in ("en", "ar"):
            shutil.copy(i18n.UI_BOOKS / f"{code}.js", self.dir / f"{code}.js")
        patch = mock.patch.object(i18n, "UI_BOOKS", self.dir)
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(shutil.rmtree, self.dir, True)

    def test_every_book_is_offered_english_first_in_its_own_name(self):
        langs = i18n.available()
        self.assertEqual([l["code"] for l in langs], ["en", "ar"])
        self.assertEqual(langs[1]["name"], "العربية")
        self.assertEqual(langs[1]["dir"], "rtl")

    def test_a_new_language_is_one_file(self):
        i18n.new_book("de", "Deutsch")
        de = next(l for l in i18n.available() if l["code"] == "de")
        self.assertEqual((de["name"], de["dir"], de["covers"]), ("Deutsch", "ltr", 0))
        missing = i18n.missing("de")
        self.assertEqual(len(missing), len(i18n.ui_book("en")) - len(i18n.META))
        self.assertNotIn("language.name", missing)

    def test_a_book_written_back_reads_the_same(self):
        book = i18n.ui_book("ar")
        i18n.write_book("ar", dict(book))
        self.assertEqual(i18n.ui_book("ar"), book)

    def test_coverage_counts_the_keys_it_has(self):
        i18n.new_book("de", "Deutsch")
        some = dict(list(i18n.missing("de").items())[: len(i18n.missing("de")) // 2])
        i18n.write_book("de", {**i18n.ui_book("de"), **some})
        de = next(l for l in i18n.available() if l["code"] == "de")
        self.assertIn(de["covers"], (49, 50))

    def test_a_code_that_is_not_a_code_is_refused(self):
        for bad in ("../en", "EN", "english", "", "de_DE"):
            with self.assertRaises(ValueError):
                i18n.new_book(bad, "x")
        with self.assertRaises(ValueError):
            i18n.new_book("en", "English again")

    def test_a_language_with_a_book_can_be_chosen_and_one_without_cannot(self):
        with mock.patch.object(i18n.settings, "remember") as remember:
            self.assertEqual(i18n.choose("EN"), "en")
            remember.assert_called_once_with("ui", "language", "en")
            with self.assertRaises(ValueError):
                i18n.choose("fr")
        self.assertEqual(remember.call_count, 1)

    def test_a_chosen_book_that_is_gone_falls_back(self):
        with mock.patch.object(i18n.settings, "section", lambda name: {"language": "de"}):
            self.assertEqual(i18n.language(), i18n.DEFAULT)
            i18n.new_book("de", "Deutsch")
            self.assertEqual(i18n.language(), "de")
            self.assertEqual(i18n.html_tag(), '<html lang="de" dir="ltr">')


class Routes(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        import server
        cls.panel = server.Panel(port=8961)
        cls.panel.start()
        cls.port = cls.panel.port

    @classmethod
    def tearDownClass(cls) -> None:
        cls.panel.stop()

    def call(self, method, path, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        head = {"Host": f"127.0.0.1:{self.port}", "Content-Type": "application/json",
                "X-Minion-Token": self.panel.token, "Origin": self.panel.origin}
        conn.request(method, path, body=None if body is None else json.dumps(body), headers=head)
        res = conn.getresponse()
        out = res.status, json.loads(res.read())
        conn.close()
        return out

    def test_the_languages_are_listed_with_the_current_one(self):
        status, body = self.call("GET", "/api/languages")
        self.assertEqual(status, 200)
        self.assertEqual(body["languages"][0]["code"], "en")
        self.assertIn(body["current"], [l["code"] for l in body["languages"]])

    def test_an_unknown_language_is_refused_and_nothing_is_saved(self):
        with mock.patch.object(i18n.settings, "remember") as remember:
            status, _ = self.call("POST", "/api/language", {"language": "../settings"})
        self.assertEqual(status, 400)
        remember.assert_not_called()

    def test_a_known_language_is_saved(self):
        with mock.patch.object(i18n.settings, "remember") as remember:
            status, body = self.call("POST", "/api/language", {"language": "en"})
        self.assertEqual((status, body["current"]), (200, "en"))
        remember.assert_called_once_with("ui", "language", "en")


if __name__ == "__main__":
    unittest.main()
