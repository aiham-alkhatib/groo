"""The restore point, and getting back to it.

Every test here runs against a throwaway vault in a temporary folder. None of
them touches the real one -- which matters more than usual for this module,
because the only thing it does is overwrite files.

Run with: python -m unittest tests.test_history
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import history                                                  # noqa: E402


class HistoryTest(unittest.TestCase):
    def setUp(self) -> None:
        self.vault = Path(tempfile.mkdtemp(prefix="vault-"))
        (self.vault / "03 Projects").mkdir()
        self.note = self.vault / "03 Projects" / "خطة.md"
        self.note.write_text("السطر الأصلي\n", encoding="utf-8")
        history._checked.clear()

    def tearDown(self) -> None:
        history._checked.clear()
        shutil.rmtree(self.vault, ignore_errors=True)

    def read(self) -> str:
        return self.note.read_text(encoding="utf-8")

    # ---- the repository ---------------------------------------------------

    def test_the_vault_gets_a_repository_on_first_use(self) -> None:
        self.assertFalse((self.vault / ".git").exists())
        self.assertEqual(history.ready(self.vault), self.vault)
        self.assertTrue((self.vault / ".git").is_dir())
        self.assertTrue((self.vault / ".gitignore").is_file())

    def test_a_clean_vault_makes_no_restore_point(self) -> None:
        """Two turns that only read files should not leave two identical
        commits -- and the point before the first of them is still the one to
        go back to."""
        self.assertIsNotNone(history.mark("أول", self.vault))
        self.assertIsNone(history.mark("تاني بلا تغيير", self.vault))

    # ---- what it protects -------------------------------------------------

    def test_notes_are_versioned_and_heavy_binaries_are_not(self) -> None:
        (self.vault / "محاضرة.pdf").write_bytes(b"%PDF-1.4 pretend")
        (self.vault / "رسم.png").write_bytes(b"\x89PNG pretend")
        history.mark("البداية", self.vault)
        tracked = history._git(self.vault, "ls-files").stdout
        self.assertIn("خطة.md", tracked)
        self.assertNotIn(".pdf", tracked, "810 MB of scans stay out")
        self.assertIn("رسم.png", tracked,
                      "a small image a minion drew is a thing it wrote")

    # ---- what changed -----------------------------------------------------

    def test_it_lists_what_changed_since_the_point(self) -> None:
        point = history.mark("قبل الدور", self.vault)
        self.note.write_text("المينيون كتب هون\n", encoding="utf-8")
        (self.vault / "03 Projects" / "جديد.md").write_text("ملف جديد\n",
                                                            encoding="utf-8")
        changed = {row["path"]: row["how"]
                   for row in history.changed_since(point, self.vault)}
        self.assertEqual(len(changed), 2)
        self.assertTrue(any(p.endswith("خطة.md") for p in changed))
        self.assertTrue(any(p.endswith("جديد.md") for p in changed))

    # ---- going back -------------------------------------------------------

    def test_an_edit_is_put_back(self) -> None:
        point = history.mark("قبل الدور", self.vault)
        self.note.write_text("المينيون خرّب الملف\n", encoding="utf-8")
        paths = [row["path"] for row in history.changed_since(point, self.vault)]
        out = history.undo(point, paths, self.vault)
        self.assertTrue(out["ok"])
        self.assertEqual(self.read(), "السطر الأصلي\n")

    def test_a_file_the_minion_created_is_removed(self) -> None:
        point = history.mark("قبل الدور", self.vault)
        made = self.vault / "03 Projects" / "ما كان لازم.md"
        made.write_text("ملف ما لازم ينكتب\n", encoding="utf-8")
        paths = [row["path"] for row in history.changed_since(point, self.vault)]
        history.undo(point, paths, self.vault)
        self.assertFalse(made.exists())

    def test_a_restore_that_fails_for_another_reason_keeps_the_file(self) -> None:
        """A failed restore is not proof the file was created after the point.

        git fails for reasons that have nothing to do with the file -- a locked
        index, a broken object, a bad ref. Treating every failure as "the
        minion made this" deleted the user's work on a guess, which is the
        difference between an undo and a loss. So the tree is asked directly,
        and only what it says was never there is removed.
        """
        point = history.mark("قبل الدور", self.vault)
        self.note.write_text("شغل المينيون\n", encoding="utf-8")

        real = history._git

        def restore_is_broken(where, *args, **kw):
            if args and args[0] == "restore":
                return subprocess.CompletedProcess(
                    ["git"], 1, "", "fatal: index file is locked")
            return real(where, *args, **kw)

        history._git = restore_is_broken
        try:
            out = history.undo(point, ["03 Projects/خطة.md"], self.vault)
        finally:
            history._git = real

        self.assertTrue(self.note.exists(), "the file must survive")
        self.assertEqual(self.read(), "شغل المينيون\n")
        self.assertEqual(out["failed"], ["03 Projects/خطة.md"])
        self.assertEqual(out["removed"], [])
        self.assertFalse(out["ok"])

    def test_the_undo_can_itself_be_undone(self) -> None:
        """The one property that makes this safe to put behind a button."""
        point = history.mark("قبل الدور", self.vault)
        self.note.write_text("شغل المينيون\n", encoding="utf-8")
        out = history.undo(point, ["03 Projects/خطة.md"], self.vault)
        self.assertEqual(self.read(), "السطر الأصلي\n")
        # The state that was overwritten was committed before it was replaced.
        history.undo(out["safety"], ["03 Projects/خطة.md"], self.vault)
        self.assertEqual(self.read(), "شغل المينيون\n")

    def test_only_the_paths_given_are_touched(self) -> None:
        """While a minion writes, the user may be typing in Obsidian. Rolling the
        whole vault back would take their work with it, silently."""
        point = history.mark("قبل الدور", self.vault)
        self.note.write_text("شغل المينيون\n", encoding="utf-8")
        mine = self.vault / "00 يومياتي.md"
        mine.write_text("كتبتها أنا وقت ما كان شغّال\n", encoding="utf-8")
        history.undo(point, ["03 Projects/خطة.md"], self.vault)
        self.assertEqual(self.read(), "السطر الأصلي\n")
        self.assertTrue(mine.exists(), "their own file was not in the list")
        self.assertEqual(mine.read_text(encoding="utf-8"),
                         "كتبتها أنا وقت ما كان شغّال\n")

    def test_a_path_outside_the_vault_is_refused(self) -> None:
        """The list comes back from a browser."""
        point = history.mark("قبل الدور", self.vault)
        self.note.write_text("تغيير\n", encoding="utf-8")
        out = history.undo(point, ["../../خارج.md", "..\\خارج.md"], self.vault)
        self.assertFalse(out["ok"])
        self.assertEqual(self.read(), "تغيير\n", "and nothing was restored")

    def test_the_points_come_back_newest_first(self) -> None:
        history.mark("الأول", self.vault)
        self.note.write_text("تاني\n", encoding="utf-8")
        history.mark("التاني", self.vault)
        made = history.points(5, self.vault)
        self.assertEqual(len(made), 2)
        self.assertTrue(made[0]["label"].startswith("التاني"))
        self.assertTrue(made[1]["label"].startswith("الأول"))

    def test_failed_safety_commit_does_not_overwrite_work(self):
        from unittest.mock import patch
        point = history.mark("start", self.vault)
        self.note.write_text("unsaved work", encoding="utf-8")
        with patch.object(history, "mark", return_value=None):
            out = history.undo(point, ["03 Projects/خطة.md"], self.vault)
        self.assertFalse(out["ok"])
        self.assertEqual(self.read(), "unsaved work")

    def test_invalid_ref_keeps_a_new_file(self):
        history.mark("start", self.vault)
        new = self.vault / "new.md"
        new.write_text("keep", encoding="utf-8")
        out = history.undo("not-a-real-ref", ["new.md"], self.vault)
        self.assertFalse(out["ok"])
        self.assertEqual(new.read_text(encoding="utf-8"), "keep")

    def test_directory_and_git_metadata_are_not_restore_targets(self):
        point = history.mark("start", self.vault)
        self.note.write_text("keep", encoding="utf-8")
        out = history.undo(point, [".", "03 Projects", ".git/config"], self.vault)
        self.assertFalse(out["ok"])
        self.assertEqual(self.read(), "keep")

    def test_pathspec_magic_cannot_restore_another_file(self):
        point = history.mark("start", self.vault)
        self.note.write_text("keep", encoding="utf-8")
        history.undo(point, [":(glob)**/*.md"], self.vault)
        self.assertEqual(self.read(), "keep")


if __name__ == "__main__":
    unittest.main()
