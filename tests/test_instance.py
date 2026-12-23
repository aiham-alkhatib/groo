"""Groo owns its lock, ports, address file and state (instance.py).

It runs beside another panel on one machine without either finding the other "already
running": its ports are its own, and its state is a folder of its own -- never the
program's folder, which an installed program cannot write and a checkout fills with files that are
nobody's state.
"""
import ast
import os
import re
import unittest
from pathlib import Path
from unittest import mock

import app_window
import brokered
import instance

ROOT = Path(__file__).resolve().parent.parent

#: Ports another panel on the same machine may hold: never ours.
CLOSED_PORTS = {8759, 8739, 8719, *range(8760, 8772), *range(8740, 8752), *range(8720, 8732)}


class OneProgram(unittest.TestCase):
    def test_one_instance(self):
        self.assertEqual(instance.ALL, (instance.PROGRAMMERS,))
        self.assertEqual(instance.TRIALS, ())

    def test_no_port_of_the_closed_program(self):
        mine = {instance.PROGRAMMERS.lock_port, *instance.PROGRAMMERS.ports()}
        self.assertEqual(mine & CLOSED_PORTS, set())
        self.assertNotIn(instance.PROGRAMMERS.lock_port, instance.PROGRAMMERS.ports())

    def test_the_state_is_its_own_folder_and_not_the_program(self):
        env = {k: v for k, v in os.environ.items() if k != "GROO_STATE"}
        env["LOCALAPPDATA"] = r"C:\u\l"
        with mock.patch.dict(os.environ, env, clear=True):
            state = instance.state(instance.PROGRAMMERS)
            self.assertEqual(state, Path(r"C:\u\l\groo"))
            self.assertFalse(state.is_relative_to(ROOT) or ROOT.is_relative_to(state))
            self.assertEqual(instance.address_file(instance.PROGRAMMERS).parent, state)
            self.assertEqual(instance.shared_dir(), Path(r"C:\u\l\groo-shared"))

    def test_the_private_folder_is_the_brokered_one(self):
        with mock.patch.dict(os.environ, {"GROO_STATE": r"C:\t\s"}):
            self.assertEqual(instance.private(instance.PROGRAMMERS), brokered.state_root().parent)

    def test_run_py_is_the_entry(self):
        source = (ROOT / "run.py").read_text(encoding="utf-8")
        self.assertIn("INSTANCE = instance.PROGRAMMERS", source)
        self.assertIn("instance.use(INSTANCE)", source)

    def test_the_panel_serves_on_the_instance_it_was_handed(self):
        tree = ast.parse((ROOT / "launch.py").read_text(encoding="utf-8"))
        panels = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
                  and isinstance(n.func, ast.Name) and n.func.id == "Panel"]
        self.assertEqual(len(panels), 1)
        port = {k.arg: ast.unparse(k.value) for k in panels[0].keywords}.get("port")
        self.assertEqual(port, "inst.panel_port")

    def test_the_window_knows_its_edition(self):
        main = (app_window.SHELL / "main.js").read_text(encoding="utf-8")
        table = re.search(r"const EDITIONS = \{([^}]*)\}", main).group(1)
        self.assertIn(instance.PROGRAMMERS.edition, set(re.findall(r"(\w+):", table)))
        self.assertIn("!KNOWN || !app.requestSingleInstanceLock()", main)

    def test_the_window_has_a_profile_of_its_own(self):
        # Electron's default profile is shared with any other panel on the machine, and the
        # one-window lock lives in it: measured the window handed itself to the
        # other program's and closed. Every edition names its own folder.
        main = (app_window.SHELL / "main.js").read_text(encoding="utf-8")
        table = re.search(r"const EDITIONS = \{([^}]*)\}", main).group(1)
        folders = dict(re.findall(r"(\w+):\s*'([^']+)'", table))
        self.assertEqual(folders.get(instance.PROGRAMMERS.edition), "groo")


class Window(unittest.TestCase):
    def test_the_window_is_told_its_edition_and_address_file_and_nothing_else(self):
        got = app_window.window_env(instance.PROGRAMMERS, {"SystemRoot": r"C:\Windows"})
        self.assertEqual(set(got), {"SystemRoot", "MINION_EDITION", "MINION_PANEL_FILE",
                                    "MINION_PANEL_FILE_PROGRAMMERS"})
        self.assertEqual(got["MINION_EDITION"], "programmers")
        self.assertEqual(got["MINION_PANEL_FILE"], str(instance.address_file(instance.PROGRAMMERS)))
        self.assertEqual(got["MINION_PANEL_FILE_PROGRAMMERS"], got["MINION_PANEL_FILE"])

    def test_the_panels_environment_cannot_pick_the_edition(self):
        got = app_window.window_env(instance.PROGRAMMERS, {"MINION_EDITION": "engineers",
                                                            "MINION_PANEL_FILE": r"C:\x.txt",
                                                            "MINION_PANEL_URL": "http://x"})
        self.assertEqual(got["MINION_EDITION"], "programmers")
        self.assertNotEqual(got["MINION_PANEL_FILE"], r"C:\x.txt")
        self.assertNotIn("MINION_PANEL_URL", got)

    def test_the_bar_has_the_panel_and_nothing_of_the_closed_program(self):
        spaces = (app_window.SHELL / "spaces.js").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"id: '(\w+)'", spaces), ["programmers"])
        main = (app_window.SHELL / "main.js").read_text(encoding="utf-8")
        for gone in ("MINION_START_", "MINION_COMPANY_BOARD", "eye_control", "eye-frame", "run_eye"):
            self.assertNotIn(gone, main)

    def test_open_panel_spawns_with_the_instance(self):
        calls = []
        with mock.patch.object(app_window, "available", return_value=True):
            app_window.open_panel("http://127.0.0.1:8780/#t=x", instance.PROGRAMMERS,
                                  spawn=lambda *a, **k: calls.append(k) or "proc", browser=print)
        self.assertEqual(calls[0]["env"]["MINION_EDITION"], "programmers")


if __name__ == "__main__":
    unittest.main()
