r"""Every setting, in one file, read once.

WHY THERE WAS MORE THAN ONE

Seven: uploads.json, walls.json, focus.json, calendar.json, ocr.json,
ear.json, voice.json. Each grew beside the module that needed it, which was
right at the time and wrong by the seventh -- six of them had ended up with a
byte-for-byte copy of the same loader, and a person wanting to change one
thing had to know which of seven files the thing lived in. For a program that
is going to be handed to someone who has never opened a JSON file, "the
settings are in settings.json" is the only answer that survives contact.

WHAT IS A SETTING AND WHAT IS NOT

A setting is something a person chooses. This file holds those. It does not
hold state the program writes about itself -- usage-*.json, sessions.json,
the logs -- because those are the program's notes, not their instructions, and
mixing them means an edit the user makes can be overwritten by a turn the user takes.

minions.json is also not here. It is the family, it is edited through the
panel, and it is long enough to deserve its own file.

READ ONCE, RE-READ WHEN IT CHANGES

Every one of the old loaders opened its file on every request -- and the
files tab alone asks three of them. That was invisible on one machine and is
the first thing to bite on a slower one, so the file is cached and the cache
is dropped when the file's mtime or size moves. Editing settings.json while
the panel is running still takes effect on the next request, which is the
behaviour the old ones had and the reason nobody wanted to cache them.

MIGRATION

If settings.json is not there and the old files are, they are read and folded
into one and it is written. That happens once, on the first start after this
change, so an installation that has been running for weeks keeps every wall,
every deadline and every voice exactly as it had them.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any
import instance

ROOT = Path(__file__).resolve().parent
CONFIG = instance.state_dir() / "settings.json"

# Section name -> the file it used to be. Only read when settings.json is
# missing; after the first write these are dead and can be deleted.
LEGACY: dict[str, str] = {
    "uploads": "uploads.json",
    "walls": "walls.json",
    "focus": "focus.json",
    "calendar": "calendar.json",
    "ocr": "ocr.json",
    "ear": "ear.json",
    "voice": "voice.json",
}

NOTE = (
    "Every setting of the panel is here, in sections. Edit and save -- the panel picks the "
    "change up without a restart. Keys that start with _ are notes; the panel ignores them."
)

# Re-entrant: the server's sentences read the language from here (i18n.t), and
# preferences.py raises its errors -- words from the books -- while it holds this lock. A plain Lock
# hung the whole test run on the first one.
_lock = threading.RLock()
_cache: dict[str, Any] = {}
_stamp: tuple[float, int] | None = None


def _migrate() -> dict[str, Any]:
    """One file out of seven, on the first run after they became one."""
    out: dict[str, Any] = {"_note": NOTE}
    found: list[str] = []
    for name, filename in LEGACY.items():
        path = CONFIG.parent / filename
        try:
            out[name] = json.loads(path.read_text(encoding="utf-8"))
            found.append(filename)
        except FileNotFoundError:
            continue
        except (ValueError, OSError) as why:
            # Loud, and the section is skipped rather than half written. A
            # migration that silently drops a wall is worse than one that
            # refuses to run.
            print(f"[settings] {filename} unreadable, not migrated: {why}")
    if not found:
        return out
    try:
        CONFIG.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n",
                          encoding="utf-8")
        print(f"[settings] merged into settings.json: {', '.join(found)}")
    except OSError as why:
        # The values are still returned, so the panel runs on them; it will
        # simply try again next time.
        print(f"[settings] could not write settings.json: {why}")
    return out


def _load() -> dict[str, Any]:
    global _cache, _stamp
    with _lock:
        try:
            info = CONFIG.stat()
            stamp = (info.st_mtime, info.st_size)
        except OSError:
            stamp = None

        if stamp is None:
            if _stamp is None and _cache:
                return _cache                 # already migrated in this run
            _cache, _stamp = _migrate(), None
            return _cache

        if stamp == _stamp:
            return _cache
        try:
            data = json.loads(CONFIG.read_text(encoding="utf-8"))
        except (ValueError, OSError) as why:
            # The previous good copy stands, and it says so. A settings file
            # with a typo in it must not empty every wall in the program --
            # that failure mode has already cost this project a day, when a
            # Windows path inside JSON made calendar.json parse as nothing.
            print(f"[settings] settings.json unreadable, keeping the last "
                  f"good copy: {why}")
            _stamp = stamp
            return _cache
        if not isinstance(data, dict):
            print("[settings] settings.json is not an object — ignoring it")
            data = {}
        _cache, _stamp = data, stamp
        return _cache


def section(name: str, defaults: dict[str, Any] | None = None) -> dict[str, Any]:
    """One section over its defaults.

    Keys beginning with `_` are notes to the person editing the file and are
    not settings -- every one of the old loaders had that rule and it is worth
    keeping, because the file explains itself to someone who has never seen it.
    """
    out = dict(defaults or {})
    raw = _load().get(name)
    if isinstance(raw, dict):
        for key, value in raw.items():
            if not str(key).startswith("_"):
                out[key] = value
    return out


def value(name: str, default: Any = None) -> Any:
    """A top-level setting, for the few things that belong to no section."""
    got = _load().get(name)
    return default if got is None else got


def remember(name: str, key: str, setting: Any) -> None:
    """Write one setting back, leaving everything else exactly as it was --
    including the notes that explain the file to whoever opens it next.

    The panel writes here in one place only: the voice it is actually using,
    when a person picks one. Atomic, because a crash halfway through a write
    must not leave a settings file that will not parse.
    """
    def into(data: dict[str, Any]) -> None:
        held = data.get(name)
        data[name] = {**held, key: setting} if isinstance(held, dict) else {key: setting}
    _write(into, f"{name}.{key}")


def keep(name: str, setting: Any) -> None:
    """Write one top-level setting back -- the few things that belong to no section (`value`).
    Same care as `remember`: everything else stays as it was, and the write is atomic."""
    def into(data: dict[str, Any]) -> None:
        data[name] = setting
    _write(into, name)


def _write(change, what: str) -> None:
    global _cache, _stamp
    with _lock:
        try:
            data = json.loads(CONFIG.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            data = dict(_cache)
        if not isinstance(data, dict):
            data = {}
        change(data)
        temporary = CONFIG.with_suffix(".tmp")
        try:
            temporary.write_text(
                json.dumps(data, ensure_ascii=False, indent=2) + chr(10),
                encoding="utf-8")
            temporary.replace(CONFIG)
        except OSError as why:
            print(f"[settings] could not save {what}: {why}")
            return
        _cache = data
        try:
            info = CONFIG.stat()
            _stamp = (info.st_mtime, info.st_size)
        except OSError:
            _stamp = None


def forget() -> None:
    """Drop the cache. For tests, which write a settings file and expect it to
    be read rather than the one that happened to be loaded first."""
    global _cache, _stamp
    with _lock:
        _cache, _stamp = {}, None
