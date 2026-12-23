r"""The home, and the absolute paths that used to be in the registry.

Every one of them began C:\Users\someone\Documents\vault, which is fine on one
machine and is the whole reason the panel could not be copied to a second one.
These tests are what keeps them relative -- and what keeps the home a choice:
it comes from the setting and from nowhere else, never from a minion's name.
"""

from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import bridge                                                 # noqa: E402
import settings as app_settings                               # noqa: E402
import vault                                                  # noqa: E402


class VaultTest(unittest.TestCase):

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.home = pathlib.Path(self._tmp.name)
        self.vault = self.home / "vault"
        (self.vault / "Work" / "Writer").mkdir(parents=True)
        self.config = self.home / "settings.json"

        for patch in (mock.patch.object(app_settings, "CONFIG", self.config),
                      mock.patch.object(app_settings, "ROOT", self.home),
                      mock.patch.object(vault, "ROOT", self.home)):
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(self._tmp.cleanup)
        self.forget()

    def forget(self) -> None:
        app_settings.forget()
        vault._warned = False
        # The floor under root(), which deliberately survives a settings file
        # going away. A test that wants the fallback has to clear it too.
        vault._last_good = None

    def told(self) -> None:
        self.config.write_text(json.dumps({"vault": str(self.vault)}), encoding="utf-8")
        self.forget()

    # ---- where it is ----------------------------------------------------

    def test_the_setting_says_where(self) -> None:
        self.told()
        self.assertEqual(vault.root(), self.vault)
        self.assertEqual(vault.home(), self.vault)

    def test_no_setting_is_no_home(self) -> None:
        """A fresh copy. Nothing is guessed: the page asks (homefolder.py)."""
        self.assertIsNone(vault.home())

    def test_a_minion_in_the_registry_does_not_say_where(self) -> None:
        """The home was once read off one minion's folder, found by its id. A registry naming an
        absolute folder for anyone is just a registry."""
        (self.home / "minions.json").write_text(json.dumps(
            {"minions": [{"id": "fixture-top", "cwd": str(self.vault)}]}), encoding="utf-8")
        self.forget()
        self.assertIsNone(vault.home())
        with mock.patch("builtins.print"):
            self.assertEqual(vault.root(), self.home)

    def test_a_home_that_is_gone_is_no_home(self) -> None:
        self.config.write_text(json.dumps({"vault": str(self.home / "deleted")}), encoding="utf-8")
        self.forget()
        self.assertIsNone(vault.home())

    # ---- storing and resolving ------------------------------------------

    def test_a_folder_inside_the_vault_is_stored_relative(self) -> None:
        self.told()
        self.assertEqual(vault.store(self.vault / "Work" / "Writer"), "Work/Writer")

    def test_forward_slashes_whatever_the_platform(self) -> None:
        self.told()
        self.assertNotIn("\\", vault.store(self.vault / "Work" / "Writer"))

    def test_the_vault_itself_is_stored_as_nothing(self) -> None:
        """A minion working at the top. Empty is the honest way to write that."""
        self.told()
        self.assertEqual(vault.store(self.vault), "")

    def test_nothing_resolves_back_to_the_vault(self) -> None:
        self.told()
        self.assertEqual(vault.resolve(""), str(self.vault))

    def test_a_folder_outside_the_vault_keeps_its_full_path(self) -> None:
        """A minion whose folder is a source tree on another drive has nowhere
        relative to be."""
        self.told()
        outside = self.home / "dev" / "somewhere"
        self.assertEqual(pathlib.Path(vault.store(outside)), outside)
        self.assertEqual(vault.resolve(str(outside)), str(outside))

    def test_a_round_trip_lands_where_it_started(self) -> None:
        self.told()
        for folder in (self.vault, self.vault / "Work" / "Writer",
                       self.home / "dev" / "x"):
            with self.subTest(folder=folder):
                self.assertEqual(pathlib.Path(vault.resolve(vault.store(folder))),
                                 folder)

    def test_an_absolute_path_is_read_unchanged(self) -> None:
        """The registry as it was written before today."""
        self.told()
        old = str(self.vault / "Work" / "Writer")
        self.assertEqual(vault.resolve(old), old)

    def test_a_backslash_separator_still_resolves(self) -> None:
        self.told()
        self.assertEqual(pathlib.Path(vault.resolve(r"Work\Writer")),
                         self.vault / "Work" / "Writer")

    # ---- the same vault, a different machine ----------------------------

    def test_moving_the_vault_moves_every_minion(self) -> None:
        """The point of the whole thing: one line changes, every folder follows."""
        self.told()
        stored = vault.store(self.vault / "Work" / "Writer")

        moved = self.home / "Elsewhere"
        (moved / "Work" / "Writer").mkdir(parents=True)
        self.config.write_text(json.dumps({"vault": str(moved)}), encoding="utf-8")
        self.forget()

        self.assertEqual(pathlib.Path(vault.resolve(stored)),
                         moved / "Work" / "Writer")
        self.assertTrue(pathlib.Path(vault.resolve(stored)).is_dir())

    def test_a_minion_resolves_its_folder_when_it_is_built(self) -> None:
        """Every minion in the program is constructed through this, so it is
        the one place the stored form and the used form meet."""
        self.told()
        minion = bridge.Minion(id="x", name="س", emoji="🐣", field="f",
                               cwd="Work/Writer", voice="Kore")
        self.assertEqual(pathlib.Path(minion.cwd), self.vault / "Work" / "Writer")
        self.assertTrue(pathlib.Path(minion.cwd).is_dir())

    def test_a_minion_built_with_nothing_gets_the_vault(self) -> None:
        self.told()
        top = bridge.Minion(id="fixture-top", name="ألفا", emoji="🐣", field="f",
                            cwd="", voice="Kore")
        self.assertEqual(pathlib.Path(top.cwd), self.vault)

    # ---- misconfigured --------------------------------------------------

    def test_no_setting_falls_back_and_says_so(self) -> None:
        self.forget()
        with mock.patch("builtins.print") as said:
            self.assertEqual(vault.root(), self.home)
        self.assertTrue(said.called, "it fell back silently")


if __name__ == "__main__":
    unittest.main()
