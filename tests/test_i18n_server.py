"""The server's sentences are in both books (stage 4).

Every `i18n.t("server.…")` written in the code has its key in English and in Arabic, and the two
carry the same {placeholders} -- a sentence missing from a book would show as its key, and one with
a placeholder the other lacks would raise when it is filled.
"""
from __future__ import annotations

import re
import string
import unittest
from pathlib import Path

import i18n

ROOT = Path(__file__).resolve().parents[1]
USED = re.compile(r"""\bt\(\s*["'](server\.[\w.-]+)["']""")


def used() -> dict[str, str]:
    found = {}
    for path in [*ROOT.glob("*.py"), *ROOT.glob("tts/*.py"), *ROOT.glob("drivers/*.py")]:
        for key in USED.findall(path.read_text(encoding="utf-8", errors="ignore")):
            found.setdefault(key, path.name)
    return found


def fields(text: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(text) if name}


class ServerBooks(unittest.TestCase):
    def test_every_key_the_server_uses_is_in_both_books(self):
        en, ar = i18n.ui_book("en"), i18n.ui_book("ar")
        missing = {key: where for key, where in used().items() if key not in en or key not in ar}
        self.assertEqual(missing, {})

    def test_both_books_fill_the_same_placeholders(self):
        en, ar = i18n.ui_book("en"), i18n.ui_book("ar")
        odd = {k: (sorted(fields(en[k])), sorted(fields(ar[k])))
               for k in en if k.startswith("server.") and k in ar and fields(en[k]) != fields(ar[k])}
        self.assertEqual(odd, {})

    def test_a_sentence_can_be_said_while_the_settings_are_held(self):
        """preferences.py raises under settings._lock; a plain Lock deadlocked here."""
        import threading
        import settings
        said = []

        def under_the_lock():
            with settings._lock:
                said.append(i18n.t("server.prefs.error.refresh"))

        worker = threading.Thread(target=under_the_lock, daemon=True)
        worker.start()
        worker.join(5)
        self.assertEqual(len(said), 1, "i18n.t hung under settings._lock")

    def test_the_guard_sees_a_key(self):
        self.assertIn("server.connectors.error.walled", used())


if __name__ == "__main__":
    unittest.main()
