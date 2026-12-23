"""The result card's source: what a turn's skill programs made (result_cards.py,.

Run with: python -m unittest tests.test_result_cards
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import result_cards  # noqa: E402


class MadeSince(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp(prefix="result-cards-"))
        self.out = self.home / "outputs" / "some-tools"
        self.out.mkdir(parents=True)

    def tearDown(self):
        for p in self.home.rglob("*"):
            if os.path.isjunction(p):
                os.rmdir(p)
        shutil.rmtree(self.home, ignore_errors=True)

    def old(self, path: Path) -> None:
        then = time.time() - 3600
        os.utime(path, (then, then))

    def test_no_outputs_folder_is_nothing(self):
        shutil.rmtree(self.home / "outputs")
        self.assertEqual(result_cards.made_since(self.home, time.time() - 5), [])
        self.assertEqual(result_cards.made_since("", 0), [])

    def test_only_what_the_turn_wrote(self):
        before = self.out / "last week.pdf"
        before.write_bytes(b"%PDF")
        self.old(before)
        began = time.time()
        (self.out / "TEM - marked.pdf").write_bytes(b"%PDF")
        got = result_cards.made_since(self.home, began)
        self.assertEqual([c["name"] for c in got], ["TEM - marked.pdf"])
        self.assertEqual(got[0]["folder"], "outputs/some-tools")
        self.assertEqual(got[0]["kind"], "pdf")
        self.assertNotIn("numbers", got[0])

    def test_numbers_come_from_the_result_file_not_the_model(self):
        began = time.time()
        (self.out / "TEM - marked.pdf").write_bytes(b"%PDF")
        (self.out / "TEM - marked.pdf.result.json").write_text(json.dumps(
            {"marks": 32, "not_found": ["DEM500"], "pages_without_text": [5], "source": "TEM.pdf"}), encoding="utf-8")
        got = result_cards.made_since(self.home, began)
        self.assertEqual(len(got), 1, "the result file is not a card of its own")
        self.assertEqual(got[0]["numbers"], {"marks": 32, "not_found": ["DEM500"], "scanned": [5], "source": "TEM.pdf"})

    def test_a_broken_result_file_leaves_the_card_without_numbers(self):
        began = time.time()
        (self.out / "a.pdf").write_bytes(b"%PDF")
        (self.out / "a.pdf.result.json").write_text("{not json", encoding="utf-8")
        (self.out / "b.pdf").write_bytes(b"%PDF")
        (self.out / "b.pdf.result.json").write_text(json.dumps({"marks": -3, "pages_without_text": ["x"]}),
                                                    encoding="utf-8")
        got = {c["name"]: c for c in result_cards.made_since(self.home, began)}
        self.assertNotIn("numbers", got["a.pdf"])
        self.assertEqual(got["b.pdf"]["numbers"], {"marks": None, "not_found": [], "scanned": []})

    def test_a_junction_is_never_walked(self):
        outside = Path(tempfile.mkdtemp(prefix="result-cards-outside-"))
        try:
            (outside / "secret.pdf").write_bytes(b"%PDF")
            began = time.time() - 60
            subprocess.run(["cmd", "/c", "mklink", "/J", str(self.out / "link"), str(outside)],
                           check=True, capture_output=True)
            self.assertEqual(result_cards.made_since(self.home, began), [])
        finally:
            shutil.rmtree(outside, ignore_errors=True)

    def test_a_card_is_a_few_files_not_a_listing(self):
        began = time.time()
        for i in range(result_cards.MOST_FILES + 5):
            (self.out / f"p{i}.png").write_bytes(b"\x89PNG")
        self.assertEqual(len(result_cards.made_since(self.home, began)), result_cards.MOST_FILES)


if __name__ == "__main__":
    unittest.main()
