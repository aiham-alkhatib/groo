"""Keep the computer awake while the program runs, for the phone (awake.py).


What is held here: the switch is off until the user turns it on; turning it on holds one power request and
turning it off drops it; a refusal from Windows is reported as not held, never as held; the program's
stop drops it; and the request is the only thing it does -- no system setting, no command."""
from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import awake  # noqa: E402


class _Kernel:
    """kernel32 as far as awake.py uses it, counting what was asked."""

    def __init__(self, create=1234, set_ok=1):
        self.PowerCreateRequest = MagicMock(return_value=create)
        self.PowerSetRequest = MagicMock(return_value=set_ok)
        self.PowerClearRequest = MagicMock(return_value=1)
        self.CloseHandle = MagicMock(return_value=1)


class AwakeTests(unittest.TestCase):
    def setUp(self) -> None:
        awake._handle = None
        self.saved: dict = {}
        patches = [
            patch("settings.section", side_effect=lambda name, defaults=None: dict(self.saved.get(name, {}))),
            patch("settings.remember", side_effect=lambda name, key, v: self.saved.setdefault(name, {}).__setitem__(key, v)),
            patch.object(awake.os, "name", "nt"),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(setattr, awake, "_handle", None)

    def _with(self, kernel: _Kernel):
        p = patch.object(awake, "_kernel32", return_value=kernel)
        p.start()
        self.addCleanup(p.stop)
        return kernel

    def test_off_until_the_user_turns_it_on(self):
        for kept in ({}, {"awake": "yes"}, {"awake": 1}, {"awake": False}):
            self.saved["power"] = kept
            self.assertFalse(awake.wanted())
        k = self._with(_Kernel())
        self.saved.pop("power")
        self.assertFalse(awake.apply())
        k.PowerCreateRequest.assert_not_called()

    def test_on_holds_one_request_and_off_drops_it(self):
        k = self._with(_Kernel())
        self.assertEqual(awake.choose(True), {"on": True, "held": True})
        self.assertEqual(self.saved["power"]["awake"], True)
        awake.apply()           # the start, again: still one request
        self.assertEqual(k.PowerCreateRequest.call_count, 1)
        k.PowerSetRequest.assert_called_once_with(1234, awake._SYSTEM_REQUIRED)
        self.assertEqual(awake.choose(False), {"on": False, "held": False})
        k.PowerClearRequest.assert_called_once_with(1234, awake._SYSTEM_REQUIRED)
        k.CloseHandle.assert_called_once_with(1234)

    def test_a_refusal_is_not_held(self):
        for kernel in (_Kernel(create=None), _Kernel(create=awake._INVALID), _Kernel(set_ok=0)):
            with self.subTest(kernel=kernel), patch.object(awake, "_kernel32", return_value=kernel), \
                    patch("sys.stderr"):
                awake._handle = None
                self.assertEqual(awake.choose(True), {"on": True, "held": False})
        # A request made but not set is closed, not left open.
        kernel.CloseHandle.assert_called_once()

    def test_the_stop_drops_it(self):
        k = self._with(_Kernel())
        awake.choose(True)
        awake.release()
        self.assertFalse(awake.holding())
        k.CloseHandle.assert_called_once_with(1234)
        self.assertTrue(self.saved["power"]["awake"])      # the switch stays; the next start holds again

    def test_nothing_but_the_power_request(self):
        text = Path(awake.__file__).read_text(encoding="utf-8")
        for word in ("subprocess", "powercfg /set", "os.system", "winreg"):
            self.assertNotIn(word, text)


class WhereItLives(unittest.TestCase):
    """. Read from the files, since the window cannot run here."""

    ROOT = Path(__file__).resolve().parents[1]

    def read(self, name: str) -> str:
        return (self.ROOT / name).read_text(encoding="utf-8")

    def test_not_in_the_settings(self):
        self.assertNotIn("awake", self.read("ui/settings.js"))
        for book in ("ui/lang/en.js", "ui/lang/ar.js"):
            self.assertNotIn("settings.about.awake", self.read(book))

    def test_the_bar_has_the_eye_then_profile_then_settings(self):
        bar = self.read("desktop/bar.js")
        order = [bar.index(f"tool('{n}'") for n in ("awake", "profile", "settings")]
        self.assertEqual(order, sorted(order))
        css = self.read("desktop/bar.css")
        for state in ("off", "on", "refused"):
            self.assertIn(f'data-state="{state}"', css)

    def test_the_bar_runs_only_fixed_calls(self):
        main = self.read("desktop/main.js")
        calls = set(re.findall(r"ask\('(\w+)'\)", main)) | set(re.findall(r"openIn\('(\w+)'\)", main))
        self.assertEqual(calls, {"awake", "toggleAwake", "settings", "profile"})
        shellbar = self.read("ui/shellbar.js")
        for call in calls:
            self.assertRegex(shellbar, rf"\b{call}\b")

    def test_the_menu_keeps_them_outside_the_window(self):
        # Hidden only by the window's word; a browser keeps the profile and the settings in the menu.
        self.assertIn("body.in-shell .rail-foot { display: none; }", self.read("ui/layout.css"))
        self.assertIn("shell=bar", self.read("desktop/main.js"))
        self.assertIn("get('shell') === 'bar'", self.read("ui/shellbar.js"))
        self.assertIn("location.pathname + location.search", self.read("ui/app.js"))


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class OnWindows(unittest.TestCase):
    """The real call, on this machine: a request is made, set and dropped without an error."""

    def test_hold_and_drop(self):
        awake._handle = None
        self.addCleanup(setattr, awake, "_handle", None)
        with awake._lock:
            self.assertTrue(awake._hold())
            self.assertTrue(awake.holding())
            awake._drop()
        self.assertFalse(awake.holding())


if __name__ == "__main__":
    unittest.main()
