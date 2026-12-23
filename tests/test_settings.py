r"""One settings file, and the ways a settings file goes wrong.

The two that matter here are both things this project has actually done: a
config with a typo in it that parsed as nothing and silently emptied every
setting behind it (calendar.json, a Windows path inside JSON), and
seven files each read from disk on every request.
"""

from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import settings                                               # noqa: E402


class SettingsTest(unittest.TestCase):

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self._tmp.name)
        self.config = self.root / "settings.json"
        self._root = mock.patch.object(settings, "ROOT", self.root)
        self._file = mock.patch.object(settings, "CONFIG", self.config)
        self._root.start()
        self._file.start()
        settings.forget()
        self.addCleanup(settings.forget)
        self.addCleanup(self._file.stop)
        self.addCleanup(self._root.stop)
        self.addCleanup(self._tmp.cleanup)

    def write(self, data) -> None:
        self.config.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        settings.forget()

    # ---- reading --------------------------------------------------------

    def test_a_section_lands_over_its_defaults(self) -> None:
        self.write({"uploads": {"max_mb": 5}})
        got = settings.section("uploads", {"max_mb": 50, "inbox": "وارد"})
        self.assertEqual(got["max_mb"], 5)
        self.assertEqual(got["inbox"], "وارد")

    def test_a_missing_section_is_just_the_defaults(self) -> None:
        self.write({"uploads": {}})
        self.assertEqual(settings.section("nothing", {"a": 1}), {"a": 1})

    def test_notes_are_not_settings(self) -> None:
        self.write({"walls": {"_note": "شرح", "deny": {"x": []}}})
        got = settings.section("walls", {})
        self.assertNotIn("_note", got)
        self.assertIn("deny", got)

    def test_the_defaults_are_not_mutated_by_a_read(self) -> None:
        defaults = {"max_mb": 50}
        self.write({"uploads": {"max_mb": 5}})
        settings.section("uploads", defaults)
        self.assertEqual(defaults, {"max_mb": 50})

    def test_a_top_level_value(self) -> None:
        self.write({"vault": "C:/vault"})
        self.assertEqual(settings.value("vault"), "C:/vault")
        self.assertEqual(settings.value("missing", "fallback"), "fallback")

    # ---- the cache ------------------------------------------------------

    def test_it_is_read_from_disk_only_when_it_changes(self) -> None:
        self.write({"uploads": {"max_mb": 5}})
        settings.section("uploads")
        reads = 0
        real = pathlib.Path.read_text

        def counted(self_path, *a, **kw):
            nonlocal reads
            if self_path == self.config:
                reads += 1
            return real(self_path, *a, **kw)

        with mock.patch.object(pathlib.Path, "read_text", counted):
            for _ in range(20):
                settings.section("uploads")
        self.assertEqual(reads, 0, "the settings file was re-read while unchanged")

    def test_an_edit_while_running_is_picked_up(self) -> None:
        self.write({"uploads": {"max_mb": 5}})
        self.assertEqual(settings.section("uploads")["max_mb"], 5)
        # A new size as well as a new mtime: a same-second write of the same
        # length is the one edit an mtime alone would miss.
        self.config.write_text(json.dumps({"uploads": {"max_mb": 500}}), encoding="utf-8")
        self.assertEqual(settings.section("uploads")["max_mb"], 500)

    # ---- when it is broken ----------------------------------------------

    def test_a_broken_file_keeps_the_last_good_copy(self) -> None:
        """The failure that cost a day: a typo must not empty every wall."""
        self.write({"walls": {"deny": {"who": ["secret"]}}})
        self.assertEqual(settings.section("walls")["deny"], {"who": ["secret"]})
        self.config.write_text('{"walls": {"deny": ', encoding="utf-8")
        self.assertEqual(settings.section("walls")["deny"], {"who": ["secret"]},
                         "a broken settings file opened the wall")

    def test_a_file_that_is_not_an_object_is_ignored(self) -> None:
        self.write([1, 2, 3])
        self.assertEqual(settings.section("walls", {"deny": {}}), {"deny": {}})

    def test_no_file_at_all_is_the_defaults(self) -> None:
        self.assertFalse(self.config.exists())
        self.assertEqual(settings.section("uploads", {"max_mb": 50}), {"max_mb": 50})

    # ---- writing one setting back ---------------------------------------

    def test_remember_changes_one_key_and_nothing_else(self) -> None:
        self.write({"_note": "شرح", "voice": {"backend": "google", "model": "x"},
                    "walls": {"deny": {"who": ["secret"]}}})
        settings.remember("voice", "backend", "gemini")
        on_disk = json.loads(self.config.read_text(encoding="utf-8"))
        self.assertEqual(on_disk["voice"], {"backend": "gemini", "model": "x"})
        self.assertEqual(on_disk["walls"], {"deny": {"who": ["secret"]}})
        self.assertEqual(on_disk["_note"], "شرح")

    def test_remember_is_visible_without_re_reading(self) -> None:
        self.write({"voice": {"backend": "google"}})
        settings.remember("voice", "backend", "gemini")
        self.assertEqual(settings.section("voice")["backend"], "gemini")

    def test_remember_into_a_file_that_does_not_exist_yet(self) -> None:
        settings.remember("voice", "backend", "google")
        self.assertTrue(self.config.exists())
        self.assertEqual(settings.section("voice")["backend"], "google")

    def test_remember_leaves_no_temporary_file_behind(self) -> None:
        settings.remember("voice", "backend", "google")
        self.assertEqual([p.name for p in self.root.glob("*.tmp")], [])

    # ---- the migration --------------------------------------------------

    def test_the_seven_old_files_become_one(self) -> None:
        (self.root / "uploads.json").write_text(
            json.dumps({"_note": "شرح", "max_mb": 7}), encoding="utf-8")
        (self.root / "walls.json").write_text(
            json.dumps({"deny": {"banana": ["secret"]}}), encoding="utf-8")
        settings.forget()

        self.assertEqual(settings.section("uploads", {"max_mb": 50})["max_mb"], 7)
        self.assertEqual(settings.section("walls")["deny"], {"banana": ["secret"]})
        self.assertTrue(self.config.exists(), "the merge was not written")

        merged = json.loads(self.config.read_text(encoding="utf-8"))
        self.assertEqual(merged["uploads"]["max_mb"], 7)
        # The note in the old file travels with it; the reader is what ignores
        # notes, not the migration, so nothing a person wrote is thrown away.
        self.assertEqual(merged["uploads"]["_note"], "شرح")

    def test_the_migration_does_not_run_twice(self) -> None:
        (self.root / "uploads.json").write_text(json.dumps({"max_mb": 7}), encoding="utf-8")
        settings.forget()
        settings.section("uploads")
        self.config.write_text(json.dumps({"uploads": {"max_mb": 99}}), encoding="utf-8")
        settings.forget()
        self.assertEqual(settings.section("uploads")["max_mb"], 99,
                         "the old file overwrote settings.json a second time")

    def test_nothing_to_migrate_is_not_an_empty_file(self) -> None:
        settings.section("uploads")
        self.assertFalse(self.config.exists(),
                         "a settings file was written with nothing in it")


if __name__ == "__main__":
    unittest.main()
