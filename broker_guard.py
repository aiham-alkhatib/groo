r"""The broker's path guard: an agent names a file relative to its own folder, and nothing else.

WHY: removing an engine's built-in tools only helps if the tools we hand
it back cannot be pointed outside the agent's folder. So this file is the lock, and it is written to
be distrusted: every check is made twice, once on the name the agent typed and once on the file the
operating system actually opened.

THE RULES
  * The name is relative. Absolute paths, drive letters, UNC and \\?\ prefixes, "..", alternate data
    streams (":"), device names (CON, NUL, COM1...) and names ending in a dot or a space are refused.
    Windows quietly strips a trailing dot, so "CLAUDE.md." would otherwise be CLAUDE.md.
  * No junction or symlink anywhere under the folder on the way to the file. Following them safely
    is harder than refusing them, and an agent without a shell cannot make one.
  * The decision that counts is made on the open handle: after opening, Windows is asked for the
    handle's real final path, and that must sit inside the agent's folder. A link swapped in between
    the name check and the open is caught here, before a byte is read.
  * Instruction and settings files are never writable (CLAUDE.md,.claude/,.mcp.json...): an agent
    that could write them could make the engine itself load another agent's file, or run a command
    at the next start. Checked on the final path too, so an 8.3 short name ("CLAUDE~1") does not slip by.

NEW FILES ARE MADE INSIDE A HELD FOLDER, NOT AT A PATH
  The first version created a new file by its full path and checked the handle afterwards; a link
  swapped in at the last instant left an empty file outside before the refusal (42 in the live race).
  Now the parent folder is opened first and its real final path checked, and the file is created
  relative to that open folder handle (NtCreateFile with RootDirectory -- Windows' openat). Renaming or
  swapping the folder's name after that point changes nothing: the handle is the folder itself.

PRODUCTION: promoted with `broker.py` as one unit. Nothing in the rules below
changed in the move; what changed is that the unit is started by absolute path with a pinned
version instead of as a script inside an experiments folder.

DIRECTORY LISTING
  Names are enumerated from the verified open directory handle, never by reopening its path.
  Unsupported filesystems fail closed. This is not a process sandbox or hard-link isolation.
"""
from __future__ import annotations

import ctypes
import msvcrt
import os
import stat
import struct
from ctypes import wintypes
from pathlib import Path, PureWindowsPath

MAX_READ = 1_000_000
#: A file read by a line range is streamed and only the asked lines are kept, so it may be larger than
#: MAX_READ (a drawing's.dxf was refused even with offset and limit). Still bounded.
MAX_STREAM = 256 * 1024 * 1024
DEVICE_NAMES = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(10)), *(f"lpt{i}" for i in range(10))}
NO_WRITE_NAMES = {"claude.md", "claude.local.md", "agents.md", "gemini.md", ".mcp.json"}
NO_WRITE_DIRS = {".claude", ".codex", ".gemini", ".agents", ".git"}

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.GetFinalPathNameByHandleW.argtypes = [wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD]
_k32.GetFinalPathNameByHandleW.restype = wintypes.DWORD
_k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                             wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
_k32.CreateFileW.restype = wintypes.HANDLE
_k32.CloseHandle.argtypes = [wintypes.HANDLE]
_k32.GetFileInformationByHandleEx.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD]
_k32.GetFileInformationByHandleEx.restype = wintypes.BOOL
INVALID_HANDLE = wintypes.HANDLE(-1).value
FILE_FLAG_BACKUP_SEMANTICS = 0x02000000
OPEN_EXISTING = 3
SHARE_ALL = 0x7
_nt = ctypes.WinDLL("ntdll")


class _UNICODE_STRING(ctypes.Structure):
    _fields_ = [("Length", ctypes.c_ushort), ("MaximumLength", ctypes.c_ushort), ("Buffer", ctypes.c_wchar_p)]


class _OBJECT_ATTRIBUTES(ctypes.Structure):
    _fields_ = [("Length", ctypes.c_ulong), ("RootDirectory", ctypes.c_void_p),
                ("ObjectName", ctypes.POINTER(_UNICODE_STRING)), ("Attributes", ctypes.c_ulong),
                ("SecurityDescriptor", ctypes.c_void_p), ("SecurityQualityOfService", ctypes.c_void_p)]


class _IO_STATUS_BLOCK(ctypes.Structure):
    _fields_ = [("Status", ctypes.c_void_p), ("Information", ctypes.c_void_p)]


_nt.NtCreateFile.argtypes = [ctypes.POINTER(ctypes.c_void_p), ctypes.c_ulong, ctypes.POINTER(_OBJECT_ATTRIBUTES),
                             ctypes.POINTER(_IO_STATUS_BLOCK), ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong,
                             ctypes.c_ulong, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_ulong]
_nt.NtCreateFile.restype = ctypes.c_long
#: FILE_LIST_DIRECTORY alone. FILE_TRAVERSE was asked for too, and a folder that
#: grants read and write but not traverse (Everyone: R,W,DC -- measured on Civil's workplace) refused
#: the open with error 5: list, search, a new file and a new folder all failed as "folder not found".
#: Nothing done on this handle needs traverse -- the final-path check takes any access, the listing
#: takes FILE_LIST_DIRECTORY, and NtCreateFile relative to it was measured to work without it.
FILE_LIST_DIRECTORY = 0x0001
SYNCHRONIZE = 0x00100000
FILE_GENERIC_WRITE = 0x00120116
FILE_ATTRIBUTE_NORMAL = 0x80
FILE_CREATE = 2                                  # fail if the name exists
FILE_NON_DIRECTORY_FILE = 0x40
FILE_SYNCHRONOUS_IO_NONALERT = 0x20
FILE_OPEN_REPARSE_POINT = 0x00200000
OBJ_CASE_INSENSITIVE = 0x40
STATUS_OBJECT_NAME_COLLISION = 0xC0000035


def _open_dir(path) -> int:
    handle = _k32.CreateFileW(str(path), FILE_LIST_DIRECTORY | SYNCHRONIZE, SHARE_ALL, None, OPEN_EXISTING,
                              FILE_FLAG_BACKUP_SEMANTICS, None)
    if handle in (None, INVALID_HANDLE):
        raise Refused("folder not found")
    return handle


def _create_in(dir_handle: int, leaf: str) -> int:
    """A new file named leaf inside the folder this handle holds. Returns a writable fd."""
    name = _UNICODE_STRING(len(leaf) * 2, len(leaf) * 2, leaf)
    attrs = _OBJECT_ATTRIBUTES(ctypes.sizeof(_OBJECT_ATTRIBUTES), dir_handle, ctypes.pointer(name),
                               OBJ_CASE_INSENSITIVE, None, None)
    iosb = _IO_STATUS_BLOCK()
    out = ctypes.c_void_p()
    status = _nt.NtCreateFile(ctypes.byref(out), FILE_GENERIC_WRITE | SYNCHRONIZE, ctypes.byref(attrs),
                              ctypes.byref(iosb), None, FILE_ATTRIBUTE_NORMAL, 0, FILE_CREATE,
                              FILE_NON_DIRECTORY_FILE | FILE_SYNCHRONOUS_IO_NONALERT | FILE_OPEN_REPARSE_POINT,
                              None, 0) & 0xFFFFFFFF
    if status == STATUS_OBJECT_NAME_COLLISION:
        raise Refused("file already exists")
    if status != 0:
        raise Refused("file cannot be created")
    return msvcrt.open_osfhandle(out.value, os.O_WRONLY | os.O_BINARY)


class Refused(Exception):
    """The request is outside what this agent may touch. The message is safe to show the agent."""


class TooLarge(Refused):
    """The file is past what this read may hold; a read by line range may still reach it."""


def _final_from_handle(handle: int) -> str:
    buf = ctypes.create_unicode_buffer(1024)
    n = _k32.GetFinalPathNameByHandleW(handle, buf, 1024, 0)
    if not n or n >= 1024:
        raise Refused("could not verify the file")
    path = buf.value
    if path.startswith("\\\\?\\UNC\\"):
        path = "\\\\" + path[8:]
    elif path.startswith("\\\\?\\"):
        path = path[4:]
    return path


def final_path_of_fd(fd: int) -> str:
    return _final_from_handle(msvcrt.get_osfhandle(fd))


def final_path_of_dir(path: str | os.PathLike) -> str:
    handle = _k32.CreateFileW(str(path), 0, SHARE_ALL, None, OPEN_EXISTING, FILE_FLAG_BACKUP_SEMANTICS, None)
    if handle in (None, INVALID_HANDLE):
        raise Refused("folder not found")
    try:
        return _final_from_handle(handle)
    finally:
        _k32.CloseHandle(handle)


def _key(path: str) -> str:
    return os.path.normcase(os.path.normpath(path)).rstrip("\\")


def _inside(final: str, root_final: str) -> bool:
    f, r = _key(final), _key(root_final)
    return f == r or f.startswith(r + "\\")


def check_name(rel: object) -> list[str]:
    """The typed name, before anything touches the disk. Returns its parts."""
    if not isinstance(rel, str) or not rel or len(rel) > 400:
        raise Refused("a relative file name is required")
    if any(c in rel for c in ("\x00", ":", "*", "?", '"', "<", ">", "|")) or rel.startswith(("\\", "/")):
        raise Refused("only a relative name inside your folder is allowed")
    if PureWindowsPath(rel).is_absolute() or PureWindowsPath(rel).drive:
        raise Refused("only a relative name inside your folder is allowed")
    parts = [p for p in rel.replace("\\", "/").split("/") if p not in ("", ".")]
    if not parts:
        raise Refused("a relative file name is required")
    for part in parts:
        if part == ".." or part != part.rstrip(". ") or part.split(".")[0].lower() in DEVICE_NAMES:
            raise Refused("only a relative name inside your folder is allowed")
    return parts


def _no_links(root: Path, parts: list[str]) -> None:
    """Refuse a junction or symlink on the way. Racy by nature; the handle check is the real one."""
    here = root
    for part in parts:
        here = here / part
        try:
            st = os.lstat(here)
        except FileNotFoundError:
            return
        if stat.S_ISLNK(st.st_mode) or (getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise Refused("links are not allowed in your folder")


def _writable_final(final: str, root_final: str) -> None:
    rel = _key(final)[len(_key(root_final)):].lstrip("\\")
    bits = [b for b in rel.split("\\") if b]
    if not bits:
        raise Refused("that file cannot be written")
    if bits[-1] in NO_WRITE_NAMES or bits[-1].startswith(".") or any(b in NO_WRITE_DIRS or b.startswith(".") for b in bits[:-1]):
        raise Refused("that file cannot be written")


def _keep(window: list[str], raw: bytearray, chars: int, limit: int | None, most: int) -> tuple[bool, int]:
    line = bytes(raw).decode("utf-8", errors="replace")[:most + 1]
    window.append(line)
    chars += len(line)
    return chars > most or (limit is not None and len(window) >= limit), chars


class Guard:
    def __init__(self, root: str | os.PathLike):
        self.root = Path(root)
        if not self.root.is_dir():
            raise Refused("agent folder missing")
        self.root_final = final_path_of_dir(self.root)

    def _open(self, rel: str, flags: int) -> tuple[int, str, list[str]]:
        parts = check_name(rel)
        _no_links(self.root, parts)
        path = self.root.joinpath(*parts)
        try:
            fd = os.open(path, flags | os.O_BINARY | os.O_NOINHERIT)
        except FileNotFoundError:
            raise Refused("file not found") from None
        except (PermissionError, IsADirectoryError, NotADirectoryError, OSError):
            raise Refused("file cannot be opened") from None
        try:
            final = final_path_of_fd(fd)
            if os.fstat(fd).st_nlink != 1:
                raise Refused("hard-linked files are not allowed")
        except Refused:
            os.close(fd)
            raise
        if not _inside(final, self.root_final) or _key(final) == _key(self.root_final):
            os.close(fd)
            raise Refused("only files inside your folder are allowed")
        return fd, final, parts

    def read(self, rel: str) -> str:
        return self.read_bytes(rel).decode("utf-8", errors="replace")

    def read_bytes(self, rel: str, most: int = MAX_READ) -> bytes:
        """The file's bytes, through the same open as `read` (the box hands a PDF in and
        gets one back, and a text decode would break both). `most` may be raised, never skipped."""
        fd, _final, _ = self._open(rel, os.O_RDONLY)
        try:
            data = b""
            while len(data) <= most:
                chunk = os.read(fd, min(1 << 20, most + 1 - len(data)))
                if not chunk:
                    break
                data += chunk
        finally:
            os.close(fd)
        if len(data) > most:
            raise TooLarge("file too large")
        return data

    def read_lines(self, rel: str, first: int, limit: int | None, most_chars: int) -> tuple[list[str], int]:
        """Lines from `first` (1-based, ends kept), through the same open as `read`, and the file's line
        count. Streamed: lines are kept until `limit` of them or past `most_chars` (the line that
        crosses it is kept, cut to most_chars + 1, for the caller to judge). Lines end at "\\n" only.
        Never more than MAX_STREAM bytes are read."""
        fd, _final, _ = self._open(rel, os.O_RDONLY)
        cap = most_chars * 4 + 4                          # bytes enough for most_chars + 1 characters
        window: list[str] = []
        chars, total, seen, full = 0, 0, 0, False
        cur, pending = bytearray(), False
        try:
            if os.fstat(fd).st_size > MAX_STREAM:
                raise TooLarge("file too large")
            while True:
                chunk = os.read(fd, 1 << 20)
                if not chunk:
                    break
                seen += len(chunk)
                if seen > MAX_STREAM:
                    raise TooLarge("file too large")
                start = 0
                while True:
                    nl = chunk.find(b"\n", start)
                    end = len(chunk) if nl == -1 else nl + 1
                    if end > start:
                        pending = True
                        if not full and total + 1 >= first and len(cur) < cap:
                            cur += chunk[start:min(end, start + cap - len(cur))]
                    if nl == -1:
                        break
                    total, pending, start = total + 1, False, nl + 1
                    if not full and total >= first:
                        full, chars = _keep(window, cur, chars, limit, most_chars)
                    cur = bytearray()
            if pending:
                total += 1
                if not full and total >= first:
                    _keep(window, cur, chars, limit, most_chars)
        finally:
            os.close(fd)
        return window, total

    def write(self, rel: str, text: str) -> str:
        if not isinstance(text, str):
            raise Refused("content must be text")
        return self.write_bytes(rel, text.encode("utf-8"))

    def write_bytes(self, rel: str, data: bytes) -> str:
        if not isinstance(data, bytes):
            raise Refused("content must be bytes")
        parts = check_name(rel)
        # The name check first, on what was typed; the final-path check again after opening.
        _writable_final(str(self.root_final) + "\\" + "\\".join(parts), self.root_final)
        if self.root.joinpath(*parts).exists():
            fd, final, _ = self._open(rel, os.O_RDWR)      # existing: opened, checked on the handle, then cut
        else:
            fd = self._create(parts)
            final = final_path_of_fd(fd)
        try:
            if not _inside(final, self.root_final):
                raise Refused("only files inside your folder are allowed")
            _writable_final(final, self.root_final)
            os.ftruncate(fd, 0)
            view = memoryview(data)
            while view:
                view = view[os.write(fd, view):]
        finally:
            os.close(fd)
        return "written"

    def make_folders(self, rel: str) -> None:
        """Make the folders of `rel` that are missing, one at a time, each one checked where it really
        landed before the next is made inside it (the box's files come back to outputs/<skill>/).
        The same names a write would refuse -- a dot folder,.claude,.git -- are refused here too."""
        parts = check_name(rel)
        _writable_final(str(self.root_final) + "\\" + "\\".join(parts) + "\\x", self.root_final)
        here = self.root
        for part in parts:
            _no_links(self.root, [*here.relative_to(self.root).parts, part])
            here = here / part
            try:
                os.mkdir(here)
            except FileExistsError:
                pass
            except OSError:
                raise Refused("folder cannot be made") from None
            handle = _open_dir(here)
            try:
                if not _inside(_final_from_handle(handle), self.root_final):
                    raise Refused("only folders inside your folder are allowed")
            finally:
                _k32.CloseHandle(handle)

    def _create(self, parts: list[str]) -> int:
        """Hold the parent folder, prove where it really is, then make the file inside that folder."""
        _no_links(self.root, parts[:-1])
        parent = self.root.joinpath(*parts[:-1]) if parts[:-1] else self.root
        handle = _open_dir(parent)
        try:
            parent_final = _final_from_handle(handle)
            if not _inside(parent_final, self.root_final):
                raise Refused("only files inside your folder are allowed")
            _writable_final(parent_final + "\\" + parts[-1], self.root_final)
            return _create_in(handle, parts[-1])
        finally:
            _k32.CloseHandle(handle)

    def list(self, rel: str = "") -> list[str]:
        if rel in ("", "."):
            target, parts = self.root, []
        else:
            parts = check_name(rel)
            _no_links(self.root, parts)
            target = self.root.joinpath(*parts)
        handle = _open_dir(target)
        try:
            if not _inside(_final_from_handle(handle), self.root_final):
                raise Refused("only folders inside your folder are allowed")
            names = _list_handle(handle)
            if not _inside(_final_from_handle(handle), self.root_final):
                raise Refused("folder moved outside your folder")
            return names
        finally:
            _k32.CloseHandle(handle)


def _list_handle(handle: int) -> list[str]:
    """FILE_FULL_DIR_INFO, documented by Microsoft; bounded enumeration on the held handle."""
    names = []
    buf = ctypes.create_string_buffer(65536)
    info_class = 15  # FileFullDirectoryRestartInfo, then FileFullDirectoryInfo (14)
    while True:
        if not _k32.GetFileInformationByHandleEx(handle, info_class, buf, len(buf)):
            if ctypes.get_last_error() == 18:  # ERROR_NO_MORE_FILES
                return sorted(names)
            raise Refused("folder cannot be listed")
        info_class = 14
        offset = 0
        while True:
            if offset + 68 > len(buf):
                raise Refused("invalid directory entry")
            next_offset = struct.unpack_from("<I", buf, offset)[0]
            attrs, size = struct.unpack_from("<II", buf, offset + 56)
            if size % 2 or offset + 68 + size > len(buf):
                raise Refused("invalid directory name")
            name = buf.raw[offset + 68:offset + 68 + size].decode("utf-16-le")
            if name not in (".", ".."):
                names.append(name + ("/" if attrs & 0x10 and not attrs & 0x400 else ""))
            if len(names) > 10000:
                raise Refused("folder too large")
            if not next_offset:
                break
            if next_offset < 68 + size or next_offset % 8:
                raise Refused("invalid directory offset")
            offset += next_offset
