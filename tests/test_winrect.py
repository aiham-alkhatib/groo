"""winrect.py: where a window is -- and whose it is (`life`) without saying.

On this machine's own windows: the place and the life come back for a window that is there, the life
is the same when asked twice and different for a window of another process, and it is a short hash --
nothing a reader could turn back into a program. Not Windows, or no window to ask about: skipped."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import winrect  # noqa: E402


def visible_windows() -> list[tuple[int, int]]:
    """(handle, process id) of top-level windows winrect answers for."""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.WinDLL("user32")
    found: list[tuple[int, int]] = []
    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def each(hwnd, _):
        if hwnd and winrect.rect(int(hwnd)):
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            found.append((int(hwnd), pid.value))
        return len(found) < 40
    user32.EnumWindows(proc(each), 0)
    return found


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class Life(unittest.TestCase):
    def test_a_window_has_a_life_that_stays_and_another_process_has_another(self):
        windows = visible_windows()
        if not windows:
            self.skipTest("no visible window to ask about")
        handle, pid = windows[0]
        a, b = winrect.rect(handle), winrect.rect(handle)
        self.assertRegex(a.get("life", ""), r"^[0-9a-f]{16}$")
        self.assertEqual(a["life"], b["life"], "the same window's owner said two lives")
        self.assertNotIn(str(pid), a["life"])
        other = next((h for h, p in windows if p != pid), None)
        if other is not None:
            self.assertNotEqual(winrect.rect(other).get("life"), a["life"], "two processes, one life")

    def test_what_is_not_a_window_has_no_place(self):
        for handle in (0, -1, 2 ** 60, True, "123", None, 12345):
            self.assertIsNone(winrect.rect(handle))


if __name__ == "__main__":
    unittest.main()
