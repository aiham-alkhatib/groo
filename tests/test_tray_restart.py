"""Restart from the tray ().

What must hold: the menu offers it only when run.py hands it a restart, it sits before Quit, and the
new panel is the same program started the same way -- no console, and nothing of this one's kept.
"""
import sys
import unittest
from unittest.mock import patch

import app_tray
import launch
import run
from tests.lang_fixture import in_arabic

setUpModule = in_arabic


def labels(tray):
    return [str(item.text) for item in tray.icon.menu.items if not callable(item.text)]


class Menu(unittest.TestCase):
    def test_restart_sits_before_quit(self):
        tray = app_tray.Tray(url="http://x", on_quit=lambda: None, on_restart=lambda: None)
        words = labels(tray)
        self.assertIn("أعد التشغيل", words)
        self.assertLess(words.index("أعد التشغيل"), words.index("سكّر"))

    def test_without_a_restart_there_is_no_item(self):
        tray = app_tray.Tray(url="http://x", on_quit=lambda: None)
        self.assertNotIn("أعد التشغيل", labels(tray))

    def test_pressing_it_asks_for_the_restart(self):
        asked = []
        tray = app_tray.Tray(url="http://x", on_quit=lambda: None, on_restart=lambda: asked.append(1))
        item = next(i for i in tray.icon.menu.items if str(i.text) == "أعد التشغيل")
        item(tray.icon)
        self.assertEqual([1], asked)


class Relaunch(unittest.TestCase):
    def test_the_same_program_with_the_same_switches(self):
        with patch.object(sys, "argv", ["run.py", "--no-open"]):
            cmd = launch.relaunch_command(run.ENTRY)
        self.assertEqual(sys.executable, cmd[0])
        self.assertTrue(cmd[1].endswith("run.py"))
        self.assertEqual(["--no-open"], cmd[2:])

    def test_the_entry_restarts_as_itself(self):
        source = run.ENTRY.read_text(encoding="utf-8")
        self.assertIn("ENTRY = Path(__file__).resolve()", source)

    def test_no_console_and_nothing_inherited(self):
        with patch("subprocess.Popen") as popen:
            launch.relaunch(run.ENTRY)
        kwargs = popen.call_args.kwargs
        import subprocess
        self.assertTrue(kwargs["creationflags"] & getattr(subprocess, "CREATE_NO_WINDOW", 0) or sys.platform != "win32")
        self.assertTrue(kwargs["close_fds"])


class WayOut(unittest.TestCase):
    """the address file's unlink raised, and the windows after it were never closed."""

    def test_a_step_that_raises_does_not_stop_the_rest(self):
        done = []

        def held():
            raise PermissionError(32, "being used by another process")

        with patch("sys.stderr"):
            launch.each(lambda: done.append(1), held, lambda: done.append(2))
        self.assertEqual([1, 2], done)

    def test_the_failure_is_written_not_swallowed(self):
        import io
        err = io.StringIO()
        with patch("sys.stderr", err):
            launch.each(lambda: 1 / 0)
        self.assertIn("ZeroDivisionError", err.getvalue())

    def test_both_ways_out_use_it(self):
        source = run.ENTRY.with_name("launch.py").read_text(encoding="utf-8")
        self.assertEqual(1, source.count("each(hub.stop_turn"))
        self.assertNotIn("        address_file.unlink(missing_ok=True)", source)


if __name__ == "__main__":
    unittest.main()
