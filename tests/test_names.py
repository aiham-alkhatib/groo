r"""A dropped file's name is the one input a file itself controls.

`clean_name` has to turn it into a name -- never a path, never a device
Windows still answers to, never something long enough to break the filesystem
it lands on. Each case below is a thing a browser has actually handed over, or
a thing Windows actually does.
"""

from __future__ import annotations

import pathlib
import sys
import unicodedata
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import uploads                                                  # noqa: E402


class CleanNameTest(unittest.TestCase):

    def test_a_plain_name_survives(self) -> None:
        self.assertEqual(uploads.clean_name("ورقة قواعد.pdf"), "ورقة قواعد.pdf")

    def test_directories_are_dropped(self) -> None:
        for raw in ("../../secret.pdf",
                    "/etc/passwd.pdf",
                    r"C:\Windows\System32\x.pdf",
                    r"..\..\..\x.pdf",
                    "a/b/c/x.pdf"):
            with self.subTest(raw=raw):
                got = uploads.clean_name(raw)
                self.assertNotIn("/", got)
                self.assertNotIn("\\", got)
                self.assertFalse(got.startswith("."))

    def test_forbidden_characters_are_replaced(self) -> None:
        got = uploads.clean_name('a<b>c:d"e|f?g*h.pdf')
        self.assertEqual(got, "a_b_c_d_e_f_g_h.pdf")

    def test_control_characters_are_replaced(self) -> None:
        self.assertEqual(uploads.clean_name("a\x00b\x1fc.pdf"), "a_b_c.pdf")

    def test_reserved_device_names_are_defused(self) -> None:
        # `con.txt` on Windows is not a file, it is the console.
        for stem in ("con", "PRN", "aux", "NUL", "com1", "lpt9"):
            with self.subTest(stem=stem):
                got = uploads.clean_name(f"{stem}.txt")
                self.assertTrue(got.startswith("_"), got)

    def test_a_name_without_an_extension_is_refused(self) -> None:
        with self.assertRaises(uploads.Refused):
            uploads.clean_name("passwd")

    def test_an_empty_name_is_refused(self) -> None:
        for raw in ("", "   ", "...", "/", None):
            with self.subTest(raw=raw):
                with self.assertRaises(uploads.Refused):
                    uploads.clean_name(raw)

    def test_the_extension_is_lowercased(self) -> None:
        self.assertEqual(uploads.clean_name("Scan.PDF"), "Scan.pdf")

    def test_the_same_arabic_name_from_two_browsers_is_one_name(self) -> None:
        """One sends it composed, the other decomposed. They must not become
        two files sitting next to each other looking identical."""
        # A word with hamza in it: أ is one character composed and two
        # decomposed. (The shadda is not a decomposition -- picking it first
        # gave a test that passed for the wrong reason.)
        composed = "أوراق.pdf"
        decomposed = unicodedata.normalize("NFD", composed)
        self.assertNotEqual(composed, decomposed)
        self.assertEqual(uploads.clean_name(composed), uploads.clean_name(decomposed))

    def test_a_very_long_name_is_capped(self) -> None:
        got = uploads.clean_name("x" * 400 + ".pdf")
        self.assertLessEqual(len(got), uploads.NAME_MAX)
        self.assertTrue(got.endswith(".pdf"))


if __name__ == "__main__":
    unittest.main()
