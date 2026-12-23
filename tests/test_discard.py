"""Taking files back out of the inbox (uploads.discard).

An uploaded batch had no way to be undone. What must hold: nothing is deleted, a removed file
leaves the inbox listing and the sorter's view, only a real inbox file can be removed, and each one
comes back with its token.
"""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import uploads

CONF = {"inbox": "_Inbox", "allow": [".pdf", ".txt"], "max_mb": 5, "max_undo": 50}


class DiscardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        (self.base / "Grammatik").mkdir()
        self.inbox = self.base / "_Inbox"
        self.inbox.mkdir()
        for name in ("a.txt", "b.pdf"):
            (self.inbox / name).write_text(name, encoding="utf-8")
        self.patches = [patch.object(uploads, "settings", return_value=CONF), patch("walls.denied", return_value=False)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def test_removed_is_kept_hidden_not_deleted_and_comes_back(self):
        item = uploads.discard(str(self.base), "a.txt")
        self.assertTrue((self.inbox / uploads.REMOVED / "a.txt").is_file())
        self.assertEqual([w["name"] for w in uploads.listing(str(self.base))["waiting"]], ["b.pdf"])
        self.assertNotIn(uploads.REMOVED, uploads.folders(str(self.base)))
        uploads.undo(item["token"])
        self.assertTrue((self.inbox / "a.txt").is_file())
        self.assertFalse((self.inbox / uploads.REMOVED / "a.txt").exists())

    def test_a_files_pulled_out_text_is_not_listed_as_a_file(self):
        # 118: the inbox showed each read file twice, itself and.
        import extract
        (self.inbox / "b.pdf.md").write_text(extract.STAMP + "\ntext", encoding="utf-8")
        (self.inbox / "own.pdf.md").write_text(extract.STAMP + "\norphan", encoding="utf-8")   # no original
        (self.inbox / "a.txt.md").write_text("their own notes", encoding="utf-8")               # not ours
        names = sorted(w["name"] for w in uploads.listing(str(self.base))["waiting"])
        self.assertEqual(names, ["a.txt", "a.txt.md", "b.pdf", "own.pdf.md"])

    def test_the_same_name_twice_does_not_overwrite_the_first(self):
        uploads.discard(str(self.base), "a.txt")
        (self.inbox / "a.txt").write_text("second", encoding="utf-8")
        uploads.discard(str(self.base), "a.txt")
        self.assertEqual(len(list((self.inbox / uploads.REMOVED).iterdir())), 2)

    def test_only_a_file_in_the_inbox_can_be_removed(self):
        (self.base / "Grammatik" / "keep.txt").write_text("x", encoding="utf-8")
        for name in ("../Grammatik/keep.txt", "missing.txt", "", uploads.REMOVED):
            with self.assertRaises(uploads.Refused):
                uploads.discard(str(self.base), name)
        self.assertTrue((self.base / "Grammatik" / "keep.txt").is_file())


if __name__ == "__main__":
    unittest.main()
