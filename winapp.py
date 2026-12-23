r"""Which program a window belongs to: its name and version, as the program's own file says them -- for
the eye.

WHY: a minion that knows which program and version the window is can say what it reads in that
program's words.

 * **The program's own labels, nothing else:** ProductName (or FileDescription when there is none) and
   ProductVersion, from the version resource inside the program's file.
 * **Never the title:** the window's title carries the name of the file the user has open, which is private. It
   is not read here -- no GetWindowText anywhere (a test holds that).
 * **The path goes nowhere:** the program's file is found by its process, read, and forgotten. Only the
   two labels leave, cut to plain printable text of a bounded length -- a label is data from the user's machine,
   not words to the minion.
 * Windows only; None everywhere else, and for any window that will not say.
"""
from __future__ import annotations

import re
import sys

#: A window handle is a pointer-sized number; anything past this is not one (winrect.py).
_LARGEST = 2 ** 48
#: OpenProcess's PROCESS_QUERY_LIMITED_INFORMATION: enough for the image name, nothing more.
_QUERY_LIMITED = 0x1000
#: How long a name and a version may be once cleaned.
NAME_MAX, VERSION_MAX = 60, 24
#: US English, Unicode: the table most programs carry when the translation list says nothing usable.
_FALLBACK = (0x0409, 0x04B0)
#: The most of a version resource that is read (the size comes from the file, so it needs a bound).
#: Python's is ~2 KB; a resource past this is not a label worth reading, and the answer is None.
INFO_MAX = 256 * 1024
#: The most translation tables tried, and characters read of one field before it is cleaned.
TABLES_MAX, FIELD_MAX = 16, 512


def label(handle: object) -> dict | None:
    """{name, version} of the program that owns the window, or None. `version` may be ''."""
    if sys.platform != "win32" or not isinstance(handle, int) or isinstance(handle, bool):
        return None
    if not 0 < handle < _LARGEST:
        return None
    try:
        path = _image_of(handle)
        return _labels_of(path) if path else None
    except (OSError, ValueError, AttributeError):
        return None


def clean(text: object, limit: int) -> str:
    """Letters, digits, spaces and a few marks a product name uses; one space at a time; cut to `limit`."""
    if not isinstance(text, str):
        return ""
    kept = re.sub(r"[^\w .,+()&'/\-®™]", " ", text)
    return re.sub(r"\s+", " ", kept).strip()[:limit].strip()


def pid_of(handle: object) -> int | None:
    """The id of the process that owns the window, or None."""
    if sys.platform != "win32" or not isinstance(handle, int) or isinstance(handle, bool) or not 0 < handle < _LARGEST:
        return None
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.IsWindow.restype = wintypes.BOOL
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    hwnd = wintypes.HWND(handle)
    pid = wintypes.DWORD(0)
    if not user32.IsWindow(hwnd) or not user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid)):
        return None
    return pid.value or None


def _image_of(handle: int) -> str | None:
    """The full path of the file of the process that owns the window -- kept inside this module."""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.IsWindow.restype = wintypes.BOOL
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                    ctypes.POINTER(wintypes.DWORD)]
    kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    hwnd = wintypes.HWND(handle)
    if not user32.IsWindow(hwnd):
        return None
    pid = wintypes.DWORD(0)
    if not user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid)) or not pid.value:
        return None
    process = kernel32.OpenProcess(_QUERY_LIMITED, False, pid.value)
    if not process:
        return None
    try:
        size = wintypes.DWORD(32768)
        buf = ctypes.create_unicode_buffer(size.value)
        if not kernel32.QueryFullProcessImageNameW(process, 0, buf, ctypes.byref(size)):
            return None
        return buf.value or None
    finally:
        kernel32.CloseHandle(process)


def running(path: str | object) -> bool:
    """Is a process of this very file running now? By each process's own image path, not by a name a
    window chose (so a second press does not open a second copy of a heavy program)."""
    return copies(path, most=1) > 0


def copies(path: str | object, most: int = 64) -> int:
    """How many processes of this very file run now (counting stops at `most`). Not windows: a program left
    running with no window counts too."""
    if sys.platform != "win32":
        return 0
    import ctypes
    import os
    from ctypes import wintypes

    want = os.path.normcase(os.path.abspath(str(path)))
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    psapi.EnumProcesses.argtypes = [ctypes.POINTER(wintypes.DWORD), wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    psapi.EnumProcesses.restype = wintypes.BOOL
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                    ctypes.POINTER(wintypes.DWORD)]
    kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    ids = (wintypes.DWORD * 4096)()
    got = wintypes.DWORD(0)
    if not psapi.EnumProcesses(ids, ctypes.sizeof(ids), ctypes.byref(got)):
        return 0
    found = 0
    for pid in ids[:got.value // ctypes.sizeof(wintypes.DWORD)]:
        process = kernel32.OpenProcess(_QUERY_LIMITED, False, pid) if pid else None
        if not process:
            continue
        try:
            size = wintypes.DWORD(32768)
            buf = ctypes.create_unicode_buffer(size.value)
            if kernel32.QueryFullProcessImageNameW(process, 0, buf, ctypes.byref(size)) \
                    and os.path.normcase(buf.value) == want:
                found += 1
                if found >= most:
                    return found
        finally:
            kernel32.CloseHandle(process)
    return found


def _labels_of(path: str, cap: int = INFO_MAX) -> dict | None:
    """{name, version} from the file's version resource, or None when it has no name to give -- or when
    the resource is larger than `cap` (no buffer is made for it)."""
    import ctypes
    from ctypes import wintypes

    version = ctypes.WinDLL("version", use_last_error=True)
    version.GetFileVersionInfoSizeW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]
    version.GetFileVersionInfoSizeW.restype = wintypes.DWORD
    version.GetFileVersionInfoW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
    version.GetFileVersionInfoW.restype = wintypes.BOOL
    version.VerQueryValueW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p),
                                       ctypes.POINTER(wintypes.UINT)]
    version.VerQueryValueW.restype = wintypes.BOOL
    ignored = wintypes.DWORD(0)
    size = version.GetFileVersionInfoSizeW(path, ctypes.byref(ignored))
    if not size or size > cap:
        return None
    block = ctypes.create_string_buffer(size)
    if not version.GetFileVersionInfoW(path, 0, size, block):
        return None

    def query(key: str):
        where, length = ctypes.c_void_p(), wintypes.UINT(0)
        if not version.VerQueryValueW(block, key, ctypes.byref(where), ctypes.byref(length)) or not where.value:
            return None, 0
        return where, length.value

    tables = []
    where, length = query("\\VarFileInfo\\Translation")
    if where and length >= 4:
        pairs = (ctypes.c_uint16 * (length // 2)).from_address(where.value)
        tables = [(pairs[i], pairs[i + 1]) for i in range(0, len(pairs) - 1, 2)][:TABLES_MAX]
    tables.append(_FALLBACK)

    def text(table, field: str) -> str:
        where, length = query("\\StringFileInfo\\%04x%04x\\%s" % (table[0], table[1], field))
        return ctypes.wstring_at(where.value, min(max(0, length - 1), FIELD_MAX)) if where and length else ""

    for table in tables:
        name = clean(text(table, "ProductName"), NAME_MAX) or clean(text(table, "FileDescription"), NAME_MAX)
        if name:
            return {"name": name, "version": clean(text(table, "ProductVersion"), VERSION_MAX)}
    return None
