"""A long PDF's readable copy comes in parts, by page range.

Why: the Dubai Building Code (843 pages, 32.5 MB) became one readable copy of 1,646,102 bytes with no
page numbers in it. Past broker_guard.MAX_READ a file is skipped by search_files without a word, so a
search for a clause said "(no matches)"; the PDF itself was over the box's 16 MB, so pdf_find could not
take it either. Civil read not one clause of it, in two runs. What must hold: a long PDF's copy is in
parts each a reader can take whole, every page under its number; a short file's copy is what it was;
a file of their that happens to have a part's name is never written over; the parts are not files
waiting in the inbox.
"""
from __future__ import annotations

import datetime
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import broker_guard  # noqa: E402
import extract  # noqa: E402
import uploads  # noqa: E402
from pdf_fixture import tiny_pdf  # noqa: E402


def code(path: Path, count: int) -> Path:
    tiny_pdf(path, [[f"Clause K.{n} Page {n} of the building code",
                     "Fire separation between occupancies shall be provided"] for n in range(1, count + 1)])
    return path


class Parts(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pdf-parts-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        today = patch.object(extract.clock, "today", return_value=datetime.date(2026, 10, 1))
        today.start()
        self.addCleanup(today.stop)

    def small_parts(self, pages: int = 3, chars: int = 300):
        """Limits a test file reaches: a page of `code` is about 92 characters, so 300 splits a book of
        four pages or more, and `pages` is the limit that binds first."""
        for name, value in (("PART_PAGES", pages), ("PART_CHARS", chars)):
            p = patch.object(extract, name, value, create=True)
            p.start()
            self.addCleanup(p.stop)

    def test_a_short_pdf_keeps_one_copy_exactly_as_before(self):
        pdf = code(self.tmp / "short.pdf", 2)
        got = extract.extract(pdf)
        self.assertNotIn("parts", got)
        self.assertEqual(extract.parts(pdf), [])
        body = extract.sidecar(pdf).read_text(encoding="utf-8")
        text, pages = extract.read(pdf)
        self.assertEqual(body, f"{extract.STAMP}\n<!-- المصدر: short.pdf · 01.10.2026 · 2 صفحة -->\n\n"
                               f"# short\n\n{text}\n")
        self.assertNotIn("## page", body)

    def test_a_long_pdf_is_in_parts_by_page_and_each_page_says_its_number(self):
        self.small_parts(pages=3)
        pdf = code(self.tmp / "dbc.pdf", 7)
        got = extract.extract(pdf)
        self.assertEqual([(p["name"], p["pages"]) for p in got["parts"]],
                         [("dbc.pdf.p1-3.md", [1, 3]), ("dbc.pdf.p4-6.md", [4, 6]), ("dbc.pdf.p7-7.md", [7, 7])])
        self.assertEqual([p.name for p in extract.parts(pdf)], [p["name"] for p in got["parts"]])
        middle = (self.tmp / "dbc.pdf.p4-6.md").read_text(encoding="utf-8")
        self.assertTrue(middle.startswith(extract.STAMP))
        for n in (4, 5, 6):
            self.assertIn(f"## page {n}\n\nClause K.{n} Page {n}", middle)
        self.assertNotIn("K.3 ", middle)
        index = extract.sidecar(pdf).read_text(encoding="utf-8")
        self.assertTrue(index.startswith(extract.STAMP))
        for p in got["parts"]:
            self.assertIn(p["name"], index)
        self.assertIn("search_files", index)
        self.assertEqual(got["pages"], 7)
        self.assertTrue(got["snippet"].startswith("Clause K.1"))       # the tile still shows the text

    def test_characters_split_a_part_too_not_only_pages(self):
        self.small_parts(pages=100, chars=200)
        pdf = code(self.tmp / "dense.pdf", 6)
        got = extract.extract(pdf)
        self.assertGreater(len(got["parts"]), 1)
        covered = [n for p in got["parts"] for n in range(p["pages"][0], p["pages"][1] + 1)]
        self.assertEqual(covered, list(range(1, 7)))

    def test_every_part_fits_what_a_reader_and_a_search_take_whole(self):
        # At three bytes a character (the worst UTF-8 a page holds) plus the head, under MAX_READ.
        self.assertLess(extract.PART_CHARS * 3 + 2_000, broker_guard.MAX_READ)
        self.small_parts(pages=2)
        pdf = code(self.tmp / "dbc.pdf", 5)
        extract.extract(pdf)
        guard = broker_guard.Guard(self.tmp)
        hits = [p.name for p in extract.parts(pdf) if "K.5 " in guard.read(p.name)]
        self.assertEqual(hits, ["dbc.pdf.p5-5.md"])

    def test_a_file_of_their_with_a_parts_name_is_never_written_over(self):
        self.small_parts(pages=3)
        pdf = code(self.tmp / "dbc.pdf", 7)
        mine = self.tmp / "dbc.pdf.p4-6.md"
        mine.write_text("my own notes", encoding="utf-8")
        with self.assertRaises(extract.Cannot):
            extract.extract(pdf)
        self.assertEqual(mine.read_text(encoding="utf-8"), "my own notes")
        self.assertFalse(extract.is_sidecar(mine))

    def test_the_parts_are_not_files_waiting_in_the_inbox(self):
        self.small_parts(pages=3)
        inbox = self.tmp / "_Inbox"
        inbox.mkdir()
        pdf = code(inbox / "dbc.pdf", 7)
        extract.extract(pdf)
        conf = {"inbox": "_Inbox", "allow": [".pdf"], "max_mb": 50, "max_undo": 5}
        with patch.object(uploads, "settings", return_value=conf), patch("walls.denied", return_value=False):
            waiting = [w["name"] for w in uploads.listing(str(self.tmp))["waiting"]]
        self.assertEqual(waiting, ["dbc.pdf"])
        for part in extract.parts(pdf):
            self.assertTrue(extract.is_sidecar(part))


if __name__ == "__main__":
    unittest.main()
