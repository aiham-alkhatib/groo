"""Keep the computer awake while the program runs.

Not only for the phone, so the switch is the eye in the window's top bar (desktop/bar.js ·
ui/shellbar.js), not a setting.

This is stage one, "awake while it runs": Windows does not go to sleep for lack of use while the
program is open. No system setting is touched -- it is a power request the program holds. Windows
drops it when the program ends, a crash included, and turning the eye off drops it at once.

What it does not do: the screen still turns off on its own, and a closed lid, the sleep button and a
shut down still win. Stage two (a closed lid, on the charger only) changes a system setting and waits
on two measurements first.

Off unless the user turns it on (settings "power" > "awake")."""
from __future__ import annotations

import ctypes
import os
import sys
import threading

import settings

#: Shown by Windows only (`powercfg /requests`), never by the program.
REASON = "Groo keeps this computer awake while it is open."

_SYSTEM_REQUIRED = 1            # POWER_REQUEST_TYPE PowerRequestSystemRequired
_CONTEXT_VERSION = 0            # POWER_REQUEST_CONTEXT_VERSION
_SIMPLE_STRING = 0x1            # POWER_REQUEST_CONTEXT_SIMPLE_STRING
_INVALID = ctypes.c_void_p(-1).value

_lock = threading.Lock()
_handle: int | None = None


class _Reason(ctypes.Structure):
    # REASON_CONTEXT with the simple string: the union's first member is the only one read.
    _fields_ = [("Version", ctypes.c_ulong), ("Flags", ctypes.c_ulong),
                ("SimpleReasonString", ctypes.c_wchar_p)]


def _kernel32():
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.PowerCreateRequest.argtypes = [ctypes.POINTER(_Reason)]
    k.PowerCreateRequest.restype = ctypes.c_void_p
    k.PowerSetRequest.argtypes = [ctypes.c_void_p, ctypes.c_int]
    k.PowerSetRequest.restype = ctypes.c_int
    k.PowerClearRequest.argtypes = [ctypes.c_void_p, ctypes.c_int]
    k.PowerClearRequest.restype = ctypes.c_int
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    k.CloseHandle.restype = ctypes.c_int
    return k


def wanted() -> bool:
    """The switch: off unless the user turned it on."""
    return settings.section("power").get("awake") is True


def holding() -> bool:
    """Whether the program holds the request right now."""
    return _handle is not None


def _hold() -> bool:
    global _handle
    if _handle is not None:
        return True
    if os.name != "nt":
        return False
    k = _kernel32()
    reason = _Reason(_CONTEXT_VERSION, _SIMPLE_STRING, REASON)
    handle = k.PowerCreateRequest(ctypes.byref(reason))
    if not handle or handle == _INVALID:
        print(f"awake: the power request was refused ({ctypes.get_last_error()})", file=sys.stderr)
        return False
    if not k.PowerSetRequest(handle, _SYSTEM_REQUIRED):
        print(f"awake: the power request was not set ({ctypes.get_last_error()})", file=sys.stderr)
        k.CloseHandle(handle)
        return False
    _handle = handle
    return True


def _drop() -> None:
    global _handle
    handle, _handle = _handle, None
    if handle:
        k = _kernel32()
        k.PowerClearRequest(handle, _SYSTEM_REQUIRED)
        k.CloseHandle(handle)


def apply() -> bool:
    """Hold or drop the request to match the switch: at the program's start and after each change."""
    with _lock:
        if wanted():
            return _hold()
        _drop()
        return False


def release() -> None:
    """At the program's stop. Windows would drop it anyway; this says so out loud."""
    with _lock:
        _drop()


def status() -> dict:
    return {"on": wanted(), "held": holding()}


def choose(on: bool) -> dict:
    settings.remember("power", "awake", bool(on))
    apply()
    return status()
