"""The user's own keys for the voice services, kept in Windows' credential store.

The open edition speaks and hears with the user's key (the plan: one key field, the key in the
operating system's store -- never in a file beside the program, never in settings.json, never in a
log). Windows Credential Manager keeps it encrypted under the user's own sign-in; another account
on the machine cannot read it, and a copy of the program's folders carries nothing.

What it does not do: a program running as this user can read the store -- that is what the store
is. It keeps the key out of files, backups and screenshots of folders, not out of reach of the
user's own processes.

The page never gets a key back. It learns only which services have one (`held`).

Only the standard library: the four calls are in advapi32.
"""

from __future__ import annotations

import ctypes
import re
import sys
from ctypes import wintypes

import instance

#: Whose key. The name is part of the entry's name in the store and never anything else. The two market
#: data keys (markets_live.py) are their free ones, set from the markets panel in the developer
#: mode; the voice settings list their own two.
SERVICES = ("gemini", "openai")

#: Linked accounts: written by their own sign-in, never by
#: the key page -- `held()` and the key routes know SERVICES only, so a page can neither set nor see these.
ACCOUNTS = ("meta-social",
            # social_link.py: one account per platform.
            "linkedin-social", "threads-social", "tiktok-social", "youtube-social")

#: Windows' own ceiling for a generic credential's secret (CRED_MAX_CREDENTIAL_BLOB_SIZE).
MAX_BYTES = 5 * 512

#: A key is one line of printable ASCII. Anything else is a paste gone wrong, and is refused whole.
KEY = re.compile(r"^[\x21-\x7e]{8,512}$")
#: A linked account's token, written by its sign-in and never pasted. Some run past a key's
#: length and may pass MAX_BYTES, so an account's token is kept in
#: pieces of MAX_BYTES: "<target>", "<target>#2",... and read back in order.
TOKEN = re.compile(r"^[\x21-\x7e]{8,16384}$")

CRED_TYPE_GENERIC = 1
CRED_PERSIST_LOCAL_MACHINE = 2
ERROR_NOT_FOUND = 1168


class KeyStoreError(RuntimeError):
    """The store refused, or what was handed in is not a key. Never carries the key."""


def target(service: str) -> str:
    if service not in SERVICES + ACCOUNTS:
        raise KeyStoreError(f"unknown service: {service!r}")
    return f"{instance.PROGRAMMERS.folder}/{service}"


class _Windows:
    """The credential store itself. One entry per service, type generic, kept on this machine."""

    class _Credential(ctypes.Structure):
        _fields_ = [("Flags", wintypes.DWORD), ("Type", wintypes.DWORD),
                    ("TargetName", wintypes.LPWSTR), ("Comment", wintypes.LPWSTR),
                    ("LastWritten", wintypes.FILETIME), ("CredentialBlobSize", wintypes.DWORD),
                    ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)), ("Persist", wintypes.DWORD),
                    ("AttributeCount", wintypes.DWORD), ("Attributes", ctypes.c_void_p),
                    ("TargetAlias", wintypes.LPWSTR), ("UserName", wintypes.LPWSTR)]

    def __init__(self) -> None:
        if sys.platform != "win32":
            raise KeyStoreError("the key store is Windows' credential store; this is not Windows")
        api = ctypes.WinDLL("advapi32", use_last_error=True)
        pointer = ctypes.POINTER(self._Credential)
        api.CredWriteW.argtypes = [pointer, wintypes.DWORD]
        api.CredWriteW.restype = wintypes.BOOL
        api.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(pointer)]
        api.CredReadW.restype = wintypes.BOOL
        api.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
        api.CredDeleteW.restype = wintypes.BOOL
        api.CredFree.argtypes = [ctypes.c_void_p]
        api.CredFree.restype = None
        self._api = api

    def write(self, name: str, secret: bytes) -> None:
        blob = (ctypes.c_ubyte * len(secret)).from_buffer_copy(secret)
        entry = self._Credential(Type=CRED_TYPE_GENERIC, TargetName=name, CredentialBlobSize=len(secret),
                                 CredentialBlob=blob, Persist=CRED_PERSIST_LOCAL_MACHINE,
                                 UserName=instance.PROGRAMMERS.folder)
        if not self._api.CredWriteW(ctypes.byref(entry), 0):
            raise KeyStoreError(f"Windows refused to keep the key (error {ctypes.get_last_error()})")

    def read(self, name: str) -> bytes | None:
        found = ctypes.POINTER(self._Credential)()
        if not self._api.CredReadW(name, CRED_TYPE_GENERIC, 0, ctypes.byref(found)):
            code = ctypes.get_last_error()
            if code == ERROR_NOT_FOUND:
                return None
            raise KeyStoreError(f"Windows refused to read the key (error {code})")
        try:
            entry = found.contents
            return bytes(entry.CredentialBlob[:entry.CredentialBlobSize])
        finally:
            self._api.CredFree(found)

    def delete(self, name: str) -> bool:
        if self._api.CredDeleteW(name, CRED_TYPE_GENERIC, 0):
            return True
        code = ctypes.get_last_error()
        if code == ERROR_NOT_FOUND:
            return False
        raise KeyStoreError(f"Windows refused to remove the key (error {code})")


_store = None


def store():
    """The store in use: Windows', made on first need (and replaced whole by the tests)."""
    global _store
    if _store is None:
        _store = _Windows()
    return _store


def put(service: str, key: str) -> None:
    """Keep `key` for `service`, over whatever was there. Spaces and line ends around it are a
    paste's, and go; anything else that is not a key is refused, and nothing is written."""
    name = target(service)
    key = (key or "").strip()
    if service in ACCOUNTS:
        if not TOKEN.match(key):
            raise KeyStoreError("that does not look like an account's token")
        data = key.encode("utf-8")
        pieces = [data[i:i + MAX_BYTES] for i in range(0, len(data), MAX_BYTES)]
        for n, piece in enumerate(pieces, 1):
            store().write(_piece(name, n), piece)
        n = len(pieces) + 1
        while store().delete(_piece(name, n)):    # a longer token kept before leaves no tail
            n += 1
        return
    if not KEY.match(key) or len(key.encode("utf-8")) > MAX_BYTES:
        raise KeyStoreError("that does not look like a key: one line, no spaces, 8 to 512 characters")
    store().write(name, key.encode("utf-8"))


def _piece(name: str, n: int) -> str:
    return name if n == 1 else f"{name}#{n}"


def get(service: str) -> str:
    """The key, or "" when none is kept. For the code that calls the service -- never for a page."""
    name = target(service)
    secret = store().read(name)
    if not secret:
        return ""
    if service in ACCOUNTS:
        n = 2
        while more := store().read(_piece(name, n)):
            secret += more
            n += 1
    return secret.decode("utf-8", "replace")


def forget(service: str) -> bool:
    """Remove the key. True when there was one."""
    name = target(service)
    there = store().delete(name)
    n = 2
    while service in ACCOUNTS and store().delete(_piece(name, n)):
        n += 1
    return there


def held() -> dict[str, bool]:
    """Which services have a key -- all a page is ever told."""
    return {service: bool(store().read(target(service))) for service in SERVICES}
