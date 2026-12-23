r"""Where a window is on their screen, in real pixels -- for the eye's marks.

The shell (Electron) can take a picture of a window but cannot ask where that window is: it has no way
into the system's windows. So the eye asks here, twice: when the picture is taken, and again before a
mark is drawn. A window that moved, changed size, was minimised or closed in between is not the window
the minion looked at -- its marks are not drawn somewhere near.

 * **The frame the picture shows:** DWM's extended frame bounds, the window as it is seen -- not
   GetWindowRect, which on Windows 10/11 counts the invisible resize borders too. Those bounds are in
   physical pixels whatever the process's DPI awareness (Microsoft: "not adjusted for DPI").
 * **A place, nothing else:** no title, no process, no class name -- only four numbers, and only for
   a window that is there, visible and not minimised. Anything else is None.
 * **And whose it is, without saying:** a size that matches does not make it the same
   window -- a handle can be reused, a program can be closed and another opened in its place. `life` is
   a short hash of the owning process's id and the moment it started: the same while that process
   lives, different for any other, and it tells the shell nothing about the program. No `life` (the
   process would not say) is a doubt, and the shell does not point on a doubt.
 * Windows only; None everywhere else.
"""
from __future__ import annotations

import sys

#: DwmGetWindowAttribute's DWMWA_EXTENDED_FRAME_BOUNDS.
_EXTENDED_FRAME_BOUNDS = 9
#: A window handle is a pointer-sized number; anything past this is not one.
_LARGEST = 2 ** 48


def rect(handle: object) -> dict | None:
    """{x, y, w, h} of the window's frame in physical screen pixels -- and `client`, its inside, the same
    way (see _client) -- or None."""
    if sys.platform != "win32" or not isinstance(handle, int) or isinstance(handle, bool):
        return None
    if not 0 < handle < _LARGEST:
        return None
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    dwm = ctypes.WinDLL("dwmapi")
    for name in ("IsWindow", "IsWindowVisible", "IsIconic"):
        getattr(user32, name).argtypes = [wintypes.HWND]
        getattr(user32, name).restype = wintypes.BOOL
    dwm.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
    dwm.DwmGetWindowAttribute.restype = ctypes.c_long
    hwnd = wintypes.HWND(handle)
    if not user32.IsWindow(hwnd) or not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
        return None
    box = wintypes.RECT()
    if dwm.DwmGetWindowAttribute(hwnd, _EXTENDED_FRAME_BOUNDS, ctypes.byref(box), ctypes.sizeof(box)) != 0:
        return None
    w, h = box.right - box.left, box.bottom - box.top
    if w <= 0 or h <= 0:
        return None
    out = {"x": box.left, "y": box.top, "w": w, "h": h}
    inner = _client(user32, hwnd)
    if inner:
        out["client"] = inner
    life = _life(user32, hwnd)
    if life:
        out["life"] = life
    return out


#: OpenProcess's PROCESS_QUERY_LIMITED_INFORMATION: enough for GetProcessTimes, nothing more.
_QUERY_LIMITED = 0x1000


def _life(user32, hwnd) -> str | None:
    """A hash of (process id, process start time) for the window's owner, or None."""
    import ctypes
    import hashlib
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    pid = wintypes.DWORD(0)
    if not user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid)) or not pid.value:
        return None
    process = kernel32.OpenProcess(_QUERY_LIMITED, False, pid.value)
    if not process:
        return None
    try:
        times = [wintypes.FILETIME() for _ in range(4)]
        if not kernel32.GetProcessTimes(process, *(ctypes.byref(t) for t in times)):
            return None
        born = (times[0].dwHighDateTime << 32) | times[0].dwLowDateTime
    finally:
        kernel32.CloseHandle(process)
    return hashlib.sha256(f"{pid.value}:{born}".encode()).hexdigest()[:16]


#: SetThreadDpiAwarenessContext's DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2.
_PER_MONITOR_V2 = -4


def _client(user32, hwnd) -> dict | None:
    """The window's inside -- without its title bar and borders -- in physical screen pixels.

    Measured (the eye probe, a framed window at 112.5 %): the picture the shell takes of a
    window is its inside, 706x406, while the frame is 708x442. Programs that draw their own frame may be
    the other way, so both are said and the shell takes the one the picture's size matches. Asked as a
    per-monitor-aware thread: an unaware one is told scaled-down numbers on a scaled display."""
    import ctypes
    from ctypes import wintypes

    user32.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
    user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
    user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
    was = user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(_PER_MONITOR_V2))
    try:
        box, corner = wintypes.RECT(), wintypes.POINT(0, 0)
        if not user32.GetClientRect(hwnd, ctypes.byref(box)) or not user32.ClientToScreen(hwnd, ctypes.byref(corner)):
            return None
    finally:
        if was:
            user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(was))
    w, h = box.right - box.left, box.bottom - box.top
    return {"x": corner.x, "y": corner.y, "w": w, "h": h} if w > 0 and h > 0 else None
