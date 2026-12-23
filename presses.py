r"""Did the user press a mouse button anywhere -- while the eye's light is on.

The light dims their screen and lets every press through to their program (the marks' window takes no press).
So the window itself never hears the press that should end it. This asks Windows instead, the button's
state, a few times a second -- and only while the light is on, at most `LONGEST` seconds:

 * **Nothing is taken from them:** their press goes to their program as always; this only learns that there
   was one. Not where, not in which program, not which key -- one word: pressed.
 * **A press, not a held button:** a button already down when watching starts is waited out first.
 * Windows only. Elsewhere watching says so (False), and the light ends by its own time, as the marks do.
"""
from __future__ import annotations

import sys
import threading
import time

#: The mouse's buttons: left, right, middle -- all three, since GetAsyncKeyState reads the physical
#: buttons and a left-handed mouse swaps the first two.
_BUTTONS = (0x01, 0x02, 0x04)
#: The longest a watch lasts: the marks go by themselves after 30 s (desktop/eye-marks.js).
LONGEST = 35.0
EVERY = 0.03


def _down() -> bool:
    import ctypes
    user32 = ctypes.WinDLL("user32")
    user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    user32.GetAsyncKeyState.restype = ctypes.c_short
    return any(user32.GetAsyncKeyState(b) & 0x8000 for b in _BUTTONS)


class Watch:
    """One watch at a time: a new one replaces the old; `stop` ends it with nothing said."""

    def __init__(self, down=None) -> None:
        self._down = down or _down
        self._lock = threading.Lock()
        self._stop: threading.Event | None = None

    def start(self, on_press, seconds: float = LONGEST, *, sleep=time.sleep, clock=time.monotonic) -> bool:
        if sys.platform != "win32" and self._down is _down:
            return False
        stop = threading.Event()
        with self._lock:
            if self._stop is not None:
                self._stop.set()
            self._stop = stop
        until = clock() + max(0.0, min(float(seconds), LONGEST))

        def run() -> None:
            try:
                was = self._down()                  # held when it started: wait for it to go up first
                while not stop.is_set() and clock() < until:
                    now = self._down()
                    if stop.is_set():               # stopped while it looked: nothing is said
                        return
                    if now and not was:
                        stop.set()
                        on_press()
                        return
                    was = now
                    sleep(EVERY)
            except Exception:                       # noqa: BLE001 -- the light still ends by its own time
                import traceback
                traceback.print_exc()
            finally:
                with self._lock:
                    if self._stop is stop:
                        self._stop = None

        threading.Thread(target=run, name="eye-press", daemon=True).start()
        return True

    def stop(self) -> None:
        with self._lock:
            if self._stop is not None:
                self._stop.set()
                self._stop = None
