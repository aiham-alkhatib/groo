"""No control characters in a text file.

An edit script run through a shell heredoc turns `\\0`, `\\a`, `\\b` into NUL, BEL and BS. It
happened (four files) and twice -- and the first run of this test found three
more, onwards. One of them was in test_modules.mjs: `\\b` in a regex had become a real
backspace, so a shader check matched nothing and passed on every run without checking anything.

Run with: python -m unittest tests.test_control_chars
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools import control_chars                                  # noqa: E402


class ScannerTest(unittest.TestCase):
    def test_what_a_heredoc_leaves_behind_is_found(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "card.md"
            path.write_bytes("من \x002 قيد البناء\r\n%LOCALAPPDATA%\x07gy\x08in\n".encode("utf-8"))
            found = control_chars.scan([path])
        self.assertEqual(len(found), 3)
        self.assertIn("NUL", found[0])
        self.assertIn(":1:", found[0])
        self.assertIn(":2:", found[1])

    def test_tab_and_line_endings_are_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ok.py"
            path.write_bytes(b"a\tb\r\nc\n")
            self.assertEqual(control_chars.scan([path]), [])


class CleanTest(unittest.TestCase):
    def test_the_repository_is_clean(self):
        found = control_chars.scan(control_chars.tracked())
        self.assertEqual(found, [], "\n" + "\n".join(found))


if __name__ == "__main__":
    unittest.main()
