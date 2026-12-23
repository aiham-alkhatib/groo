"""app_window: the panel opens in its own window, and in the browser only without one.

What this pins: the address (it carries the session token) never goes on the window's command line
-- the window reads it from its file; the window's environment is an allow list, so the two names
that turn Electron into a script runner cannot arrive from the panel's; and a missing or broken
window still opens the panel, in the browser. No process is started: `spawn` and `browser` are fakes.
"""
import re
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

import app_window

URL = "http://127.0.0.1:8760/?t=secret-token"


class Opening(unittest.TestCase):
    def test_the_window_opens_and_the_address_stays_off_its_command_line(self):
        calls = []
        with patch.object(app_window, "available", return_value=True):
            got = app_window.open_panel(URL, spawn=lambda *a, **k: calls.append((a, k)) or "proc",
                                        browser=lambda u: self.fail("browser opened"))
        self.assertEqual(got, "proc")
        (args, kwargs), = calls
        self.assertEqual(args[0], [str(app_window.EXE), str(app_window.SHELL)])
        self.assertNotIn("secret-token", " ".join(args[0]))
        self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)
        self.assertNotIn("startupinfo", kwargs)   # SW_HIDE would hide the window the user should see

    def test_without_the_window_the_browser_opens_it(self):
        opened = []
        with patch.object(app_window, "available", return_value=False):
            got = app_window.open_panel(URL, spawn=lambda *a, **k: self.fail("spawned"),
                                        browser=opened.append)
        self.assertIsNone(got)
        self.assertEqual(opened, [URL])

    def test_a_window_that_will_not_start_falls_back_to_the_browser(self):
        opened = []

        def broken(*a, **k):
            raise OSError("not a valid Win32 application")

        with patch.object(app_window, "available", return_value=True):
            got = app_window.open_panel(URL, spawn=broken, browser=opened.append)
        self.assertIsNone(got)
        self.assertEqual(opened, [URL])


class Environment(unittest.TestCase):
    SOURCE = {"SystemRoot": r"C:\Windows", "Path": r"C:\Windows\system32", "TEMP": r"C:\t",
              "ELECTRON_RUN_AS_NODE": "1", "NODE_OPTIONS": "--require evil.js",
              "ANTHROPIC_API_KEY": "sk-x", "MINION_PANEL_URL": URL, "CLAUDE_CONFIG_DIR": r"C:\c"}

    def test_only_what_windows_needs_goes_through(self):
        got = app_window.env(self.SOURCE)
        self.assertEqual(set(got), {"SystemRoot", "Path", "TEMP"})   # names matched without case

    def test_the_names_that_make_electron_run_a_script_never_pass(self):
        got = app_window.env(self.SOURCE)
        for name in ("ELECTRON_RUN_AS_NODE", "NODE_OPTIONS"):
            self.assertNotIn(name, got)


class Bar(unittest.TestCase):
    """The bar's page lies under the whole window, and Windows takes its drag region wherever it is.
    At full height every click in the panel dragged the window."""

    def test_the_drag_region_is_the_bar_and_not_the_window(self):
        css = (app_window.SHELL / "bar.css").read_text(encoding="utf-8")
        main = (app_window.SHELL / "main.js").read_text(encoding="utf-8")
        body = re.search(r"\nbody\s*\{([^}]*)\}", css).group(1)
        self.assertIn("-webkit-app-region: drag", body)
        bar = re.search(r"BAR_HEIGHT\s*=\s*(\d+)", main).group(1)
        self.assertRegex(body, rf"(?<![-\w])height:\s*{bar}px")
        self.assertNotRegex(re.search(r"\nhtml\s*\{([^}]*)\}", css).group(1), "app-region")

    def test_no_path_reaches_past_the_program(self):
        # desktop/ sits one level under the program; '../../' was right in experiments/app-window
        # and pointed outside after the move -- the bar's font broke without a word.
        for name in ("bar.css", "bar.html", "main.js", "placeholder.html"):
            self.assertNotIn("../../", (app_window.SHELL / name).read_text(encoding="utf-8"), name)


class Installed(unittest.TestCase):
    def test_the_window_lives_in_the_program_and_its_binary_is_not_in_git(self):
        ignore = (Path(app_window.ROOT) / ".gitignore").read_text(encoding="utf-8").splitlines()
        self.assertIn("desktop/node_modules/", ignore)
        self.assertTrue((app_window.SHELL / "main.js").is_file())


class SecondStart(unittest.TestCase):
    """the panel's window was closed, the eye kept the app alive, and every new start
    brought the first window forward -- the eye's ball. The panel's own window comes, or a new one."""

    main = (app_window.SHELL / "main.js").read_text(encoding="utf-8")

    def handler(self):
        at = self.main.index("app.on('second-instance'")
        return self.main[at:self.main.index("});", at)]

    def test_it_brings_the_panel_not_the_first_window(self):
        self.assertNotIn("getAllWindows", self.handler())
        self.assertIn("panel = createWindow()", self.handler())
        self.assertIn("isDestroyed()", self.handler())

    def test_a_window_made_again_lets_go_of_the_last_ones_handlers(self):
        body = self.main[self.main.index("function createWindow()"):]
        for channel in ("removeHandler('spaces:list')", "removeAllListeners('spaces:open')",
                        "removeAllListeners('spaces:tab')"):
            self.assertLess(body.index(channel), body.index("ipcMain.handle('spaces:list'"), channel)


if __name__ == "__main__":
    unittest.main()
