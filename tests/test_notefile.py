"""What the notebook's reader will open, and -- mostly -- what it will not.

The interesting tests here are the refusals. `notefile.read` is reached from a link inside a
minion's own reply, and a reply is whatever a model wrote after reading whatever a document told
it to. So the path arriving here is untrusted text, and every one of these cases is a way that
text could try to leave the folder it is supposed to stay in.

The rule being tested is one line: the check is made on the RESOLVED path. `..`, a symbolic link
and a junction are three spellings of the same escape, and resolving first answers all three
without knowing which one it was looking at.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import notefile                                                     # noqa: E402


class ReadTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.cwd = self.root / "minion"
        (self.cwd / "ui").mkdir(parents=True)
        (self.cwd / "note.md").write_text("# عنوان\n\nنص.\n", encoding="utf-8")
        (self.cwd / "ui" / "app.js").write_text("const a = 1\n", encoding="utf-8")
        (self.root / "outside.md").write_text("ما لازم ينقرا\n", encoding="utf-8")
        self.addCleanup(self.tmp.cleanup)

    def read(self, rel: str, who: str = "alpha") -> dict:
        return notefile.read(self.cwd, rel, who)

    # ---- what it opens -------------------------------------------------

    def test_a_note_in_the_folder_comes_back_as_name_and_text(self) -> None:
        out = self.read("note.md")
        self.assertEqual(out["name"], "note.md")
        self.assertIn("نص.", out["text"])
        self.assertFalse(out["clipped"])

    def test_a_source_file_deeper_in_opens_too(self) -> None:
        self.assertEqual(self.read("ui/app.js")["name"], "app.js")

    def test_backslashes_are_the_same_path(self) -> None:
        self.assertEqual(self.read(r"ui\app.js")["name"], "app.js")

    def test_a_dot_segment_in_the_middle_is_still_inside(self) -> None:
        self.assertEqual(self.read("ui/../note.md")["name"], "note.md")

    # ---- what it refuses, and why --------------------------------------

    def test_dot_dot_out_of_the_folder_is_refused(self) -> None:
        with self.assertRaises(notefile.Refused):
            self.read("../outside.md")

    def test_an_absolute_path_is_refused_before_anything_is_touched(self) -> None:
        with self.assertRaises(notefile.Refused):
            self.read(str(self.root / "outside.md"))

    def test_a_link_out_of_the_folder_is_refused_by_where_it_lands(self) -> None:
        """A symbolic link resolves outside; spelling it as a name inside does not help it."""
        link = self.cwd / "shortcut.md"
        try:
            os.symlink(self.root / "outside.md", link)
        except (OSError, NotImplementedError):
            self.skipTest("symbolic links need a privilege this machine did not grant")
        with self.assertRaises(notefile.Refused):
            self.read("shortcut.md")

    def test_a_dotfile_is_refused_even_inside(self) -> None:
        (self.cwd / ".env").write_text("SECRET=1\n", encoding="utf-8")
        with self.assertRaises(notefile.Refused):
            self.read(".env")

    def test_a_dotfolder_is_refused_too(self) -> None:
        (self.cwd / ".git").mkdir()
        (self.cwd / ".git" / "config.ini").write_text("x\n", encoding="utf-8")
        with self.assertRaises(notefile.Refused):
            self.read(".git/config.ini")

    def test_a_type_the_reader_cannot_show_is_refused(self) -> None:
        (self.cwd / "photo.png").write_bytes(b"\x89PNG\r\n")
        with self.assertRaises(notefile.Refused):
            self.read("photo.png")

    def test_a_missing_file_is_refused(self) -> None:
        with self.assertRaises(notefile.Refused):
            self.read("nope.md")

    def test_an_empty_path_is_refused(self) -> None:
        with self.assertRaises(notefile.Refused):
            self.read("")

    def test_a_file_too_big_for_the_reader_is_refused(self) -> None:
        (self.cwd / "big.txt").write_bytes(b"x" * (notefile.LIMIT + 1))
        with self.assertRaises(notefile.Refused):
            self.read("big.txt")

    def test_bytes_that_are_not_text_are_refused_whatever_the_extension(self) -> None:
        (self.cwd / "fake.txt").write_bytes(b"ok\x00then")
        with self.assertRaises(notefile.Refused):
            self.read("fake.txt")

    # ---- what a refusal is allowed to say ------------------------------

    def test_no_refusal_carries_a_path(self) -> None:
        """The red line: a message on screen must not describe this machine."""
        secret = str(self.root).replace("\\", "/")
        for rel in ["../outside.md", "nope.md", str(self.root / "outside.md"), ".env"]:
            with self.subTest(rel=rel):
                try:
                    self.read(rel)
                except notefile.Refused as why:
                    said = str(why).replace("\\", "/")
                    self.assertNotIn(secret, said)
                    self.assertNotIn("/", said)
                    self.assertNotIn(":", said)

    # ---- long files ----------------------------------------------------

    def test_a_very_long_file_is_clipped_and_says_so(self) -> None:
        (self.cwd / "long.txt").write_text("\n".join(str(i) for i in range(notefile.LINES + 50)),
                                           encoding="utf-8")
        out = self.read("long.txt")
        self.assertTrue(out["clipped"])
        self.assertEqual(len(out["text"].split("\n")), notefile.LINES)


if __name__ == "__main__":
    unittest.main()
