r"""Files dropped on the panel, and where they are allowed to land.

THE ONE RULE THIS IS BUILT AROUND

A dropped file lands in an inbox and **does not move until someone decides
where it goes**. If the minion falls over, or misunderstands, or the panel is
closed mid-thought, the file is still sitting in the inbox with its name
intact. Nothing here deletes, and nothing here overwrites: a name that is
already taken gets a number, never the other file's contents.

WHERE THE INBOX IS

Inside the minion's own folder, numbered so that it sorts after the folders
already there rather than jumping to the top of them. The folder is created on
the first upload, by the panel.

WHAT IS CHECKED, AND WHY EACH CHECK IS HERE

The name comes from whatever the browser hands over, which is the one input
here that a file itself controls. So it is reduced to a bare name (no
separators, no `..`), screened for the characters Windows will not take and
the device names it still reserves, capped in length, and given a number if
it collides. The destination is never a path from the client -- the client
sends a folder *name* and it must match one of the folders that already exist
in the minion's own directory. And every resolved path is checked to be
inside that directory before anything is written or moved.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import time
import unicodedata
from pathlib import Path
from typing import Any

import extract
import i18n
import settings as app_settings
import walls

ROOT = Path(__file__).resolve().parent

# A picture or file the user pasted or attached to a message (ui/attached.js) rides at its end as a
# line of its own; the line on every turn says what it is. English, as every instruction.
NOTE_ATTACHED = (
    "A line [[file: path]] in the user's message is a picture or file they sent with it, saved in your "
    "working folder at that path. Open it before you answer (reading a picture shows it to you). If you "
    "cannot open it, say so; never answer as if you had seen it."
)

DEFAULTS: dict[str, Any] = {
    "inbox": "Inbox",
    "max_mb": 50,
    # What a language tutor is actually handed: course PDFs, exercise sheets,
    # a photo of a page, a recording of themselves speaking. Extensions rather
    # than sniffed types, because the extension is what Windows will open it
    # with and therefore the thing that decides what running it would mean.
    "allow": [
        ".pdf", ".docx", ".doc", ".odt", ".rtf", ".txt", ".md",
        ".png", ".jpg", ".jpeg", ".webp", ".gif", ".heic",
        #.opus and.aac: voice notes as phones and WhatsApp save them, heard into words
        # by recording.py.
        ".mp3", ".m4a", ".wav", ".ogg", ".opus", ".aac",
        ".pptx", ".xlsx", ".csv",
        # AutoCAD drawings: read as data through cad_convert, never run or opened by a program
        # of the drawing's choosing.
        ".dwg", ".dxf",
        # Every other format file_readers reads: models (IFC), survey (LandXML
        # as.xml), schedules (P6.xer, Project.xml), office and ODF, mail, maps, structural inputs, archives.
        # All are read as data; an archive is unpacked into a throwaway folder and nothing inside is run.
        ".xlsm", ".ods", ".odp", ".xml", ".ifc", ".xer", ".eml", ".kml", ".kmz", ".geojson", ".json",
        ".std", ".e2k", ".$2k", ".s2k", ".f2k", ".zip",
    ],
    # User material and generated reports. _shown also includes text/Markdown outputs,
    # while excluding setup files and extraction sidecars. Executable HTML stays excluded.
    "show": [
        ".pdf", ".docx", ".doc", ".odt", ".rtf", ".pptx", ".xlsx", ".csv",
        ".png", ".jpg", ".jpeg", ".webp", ".gif", ".heic",
        ".mp3", ".m4a", ".wav", ".ogg", ".opus", ".aac",
        ".mp4", ".mov", ".m4v", ".webm", ".mkv",
        ".dwg", ".dxf",
        ".xlsm", ".ods", ".odp", ".xml", ".ifc", ".xer", ".eml", ".kml", ".kmz", ".geojson",
        ".std", ".e2k", ".$2k", ".s2k", ".f2k", ".zip",
    ],
    "max_undo": 20,
}

# Everything Windows refuses in a file name, plus the control range.
FORBIDDEN = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
# The device names it still reserves, with or without an extension.
RESERVED = {"con", "prn", "aux", "nul",
            *(f"com{n}" for n in range(1, 10)),
            *(f"lpt{n}" for n in range(1, 10))}
NAME_MAX = 120

# Moves that can still be taken back, newest last. In memory on purpose: undo
# is a few seconds of "that was the wrong folder", not a history of the vault.
# The file itself is the durable thing, and it is never gone -- only moved.
_undo: list[dict] = []


def settings() -> dict[str, Any]:
    return app_settings.section("uploads", DEFAULTS)


class Refused(Exception):
    """A reason a person can act on. "The file is over 50 MB" tells them to send
    a smaller one; "upload failed" tells them nothing at all."""


def clean_name(raw: str) -> str:
    """A file name, or Refused. Never a path."""
    # NFC first: the same Arabic name can arrive decomposed from one browser
    # and composed from another, and they would then be two files.
    name = unicodedata.normalize("NFC", str(raw or "")).strip().strip(".")
    name = Path(name.replace("\\", "/")).name          # drop any directory part
    name = FORBIDDEN.sub("_", name)
    if not name:
        raise Refused(i18n.t("server.uploads.error.no-name"))
    stem, dot, ext = name.rpartition(".")
    if not dot:
        raise Refused(i18n.t("server.uploads.error.no-extension"))
    if stem.lower() in RESERVED:
        stem = f"_{stem}"
    if len(name) > NAME_MAX:
        stem = stem[: NAME_MAX - len(ext) - 1]
    return f"{stem}.{ext.lower()}"


def _shown(path: Path, conf: dict[str, Any]) -> bool:
    """Is this one of their files, or one the minion wrote?"""
    from newborn import CARD
    name = path.name.casefold()
    # User reports and notes belong here too; setup, cards and extraction sidecars do not.
    if (name.startswith('.') or name in {'agents.md', 'claude.md', 'commands.md', 'skill.md', 'panel-url.txt'}
            or CARD.match(path.name)
            or (name.endswith('.md') and path.with_suffix('').suffix.lower() in DEFAULTS['allow'])):
        return False
    return path.suffix.lower() in set(conf.get("show") or DEFAULTS["show"]) | {'.md', '.txt'}


def _inside(base: Path, target: Path) -> bool:
    try:
        target.resolve().relative_to(base.resolve())
        return True
    except (ValueError, OSError):
        return False


def _free(folder: Path, name: str) -> Path:
    """A path that is not taken. Overwriting a file whose name happens to
    match is a data loss that looks like a successful upload."""
    stem, _, ext = name.rpartition(".")
    target = folder / name
    n = 2
    while target.exists():
        target = folder / f"{stem} ({n}).{ext}"
        n += 1
    return target


def inbox(cwd: str, conf: dict[str, Any] | None = None) -> Path:
    conf = conf or settings()
    return Path(cwd) / str(conf["inbox"])


def save(cwd: str, raw_name: str, data: bytes) -> dict:
    conf = settings()
    base = Path(cwd)
    if not base.is_dir():
        raise Refused(i18n.t("server.uploads.error.no-minion-folder"))

    name = clean_name(raw_name)
    ext = "." + name.rpartition(".")[2]
    if ext not in set(conf["allow"]):
        raise Refused(i18n.t("server.uploads.error.type", ext=ext))
    cap = int(conf["max_mb"]) * 1024 * 1024
    if len(data) > cap:
        raise Refused(i18n.t("server.uploads.error.size", mb=conf['max_mb']))
    if not data:
        raise Refused(i18n.t("server.uploads.error.empty"))

    folder = inbox(cwd, conf)
    folder.mkdir(parents=True, exist_ok=True)
    target = _free(folder, name)
    if not _inside(base, target):
        raise Refused(i18n.t("server.uploads.error.path"))
    target.write_bytes(data)
    return entry(target, base)


def entry(path: Path, base: Path) -> dict:
    stat = os.stat(_long(path))
    return {
        "name": path.name,
        "size": stat.st_size,
        "at": int(stat.st_mtime),
        "where": path.parent.name,
    }


def listing(cwd: str, who: str = "") -> dict[str, Any]:
    """What is waiting, and the folders it could go to."""
    conf = settings()
    base = Path(cwd)
    folder = inbox(cwd, conf)
    waiting: list[dict] = []
    if folder.is_dir():
        for path in sorted(folder.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
            # A file's pulled-out text is the file's, not another file waiting.
            # The sorter reads this list too, so it skips them.
            if path.is_file() and not extract.is_sidecar(path):
                waiting.append(entry(path, base))
    return {
        "inbox": str(conf["inbox"]),
        "waiting": waiting,
        "folders": folders(cwd, conf, who),
        "max_mb": int(conf["max_mb"]),
        "allow": list(conf["allow"]),
    }


def folders(cwd: str, conf: dict[str, Any] | None = None, who: str = "") -> list[str]:
    """Where a file may go: the folders the minion's owner already made. Not a
    path the client chose -- a name that has to match one of these."""
    conf = conf or settings()
    base = Path(cwd)
    if not base.is_dir():
        return []
    #.groo-guide: the program's guide for the agent (guide.py), never a place for their files.
    skip = {str(conf["inbox"]).casefold(), ".obsidian", ".git", ".groo-guide"}
    return sorted(p.name for p in base.iterdir()
                  if p.is_dir() and p.name.casefold() not in skip
                  and not walls.denied(who, p.name))


# What went wrong, in words the user can act on. A failed move showed Windows' own
# message -- English, two full paths, one per file, all run together. The raw text helps nobody reading
# the panel; the kind of failure does.
def plain(why: BaseException, fallback: str | None = None) -> str:
    if isinstance(why, Refused):
        return str(why)
    win = getattr(why, "winerror", None)
    if win in (32, 33):
        return i18n.t("server.uploads.error.in-use")
    if win in (3, 206):
        return i18n.t("server.uploads.error.too-long")
    if isinstance(why, FileExistsError) or win in (80, 183):
        return i18n.t("server.uploads.error.exists")
    if isinstance(why, PermissionError) or win == 5:
        return i18n.t("server.uploads.error.denied")
    if isinstance(why, FileNotFoundError) or win == 2:
        return i18n.t("server.uploads.error.gone")
    if win in (39, 112) or getattr(why, "errno", None) == 28:
        return i18n.t("server.uploads.error.disk-full")
    return fallback or i18n.t("server.uploads.error.move")


def _long(path: Path) -> str:
    """Past Windows' 260-character limit: the vault's Arabic folder names and a long file name reach it."""
    text = str(path)
    if os.name == "nt" and len(text) >= 240 and not text.startswith("\\\\?\\"):
        return "\\\\?\\" + os.path.abspath(text)
    return text


def _shift(source: Path, target: Path) -> None:
    """shutil.move, a few tries when the file is held for a moment (a viewer, the indexer, extraction)."""
    for attempt in range(4):
        try:
            shutil.move(_long(source), _long(target))
            return
        except OSError as why:
            if getattr(why, "winerror", None) not in (32, 33) or attempt == 3:
                raise
            time.sleep(0.4)


def move(cwd: str, raw_name: str, destination: str, who: str = "") -> dict:
    """Out of the inbox and into one of those folders. Returns a token that
    puts it back."""
    conf = settings()
    base = Path(cwd)
    name = clean_name(raw_name)
    source = inbox(cwd, conf) / name
    if not (_inside(base, source) and os.path.isfile(_long(source))):
        raise Refused(i18n.t("server.uploads.error.not-in-inbox"))

    if destination not in folders(cwd, conf, who):
        raise Refused(i18n.t("server.uploads.error.no-folder-in-minion"))
    folder = base / destination
    target = _free(folder, name)
    if not _inside(base, target):
        raise Refused(i18n.t("server.uploads.error.path"))

    _shift(source, target)
    token = f"{int(time.time() * 1000)}-{target.name}"
    _undo.append({"token": token, "from": str(source), "to": str(target),
                  "base": str(base), "at": time.time()})
    del _undo[: max(0, len(_undo) - int(conf["max_undo"]))]
    return {"token": token, **entry(target, base)}


# Where a file taken out of the inbox goes: a hidden folder inside the inbox itself. Not deleted --
# "nothing here deletes" still holds -- and hidden, so the tree, the folder view and the sorter all
# skip it like any dot-folder. A batch uploaded by mistake needs a way back out.
REMOVED = ".removed"


def discard(cwd: str, raw_name: str) -> dict:
    """Out of the inbox and into its hidden `.removed` folder. Returns a token that puts it back."""
    conf = settings()
    base = Path(cwd)
    name = clean_name(raw_name)
    source = inbox(cwd, conf) / name
    if not (_inside(base, source) and os.path.isfile(_long(source))):
        raise Refused(i18n.t("server.uploads.error.not-in-inbox"))
    folder = inbox(cwd, conf) / REMOVED
    folder.mkdir(parents=True, exist_ok=True)
    target = _free(folder, name)
    if not _inside(base, target):
        raise Refused(i18n.t("server.uploads.error.path"))
    _shift(source, target)
    token = f"{int(time.time() * 1000)}-x-{target.name}"
    _undo.append({"token": token, "from": str(source), "to": str(target),
                  "base": str(base), "at": time.time()})
    del _undo[: max(0, len(_undo) - int(conf["max_undo"]))]
    return {"token": token, "name": name, "size": os.stat(_long(target)).st_size, "where": REMOVED}


def undo(token: str) -> dict:
    for i, record in enumerate(_undo):
        if record["token"] != token:
            continue
        base, source, target = Path(record["base"]), Path(record["from"]), Path(record["to"])
        if not os.path.isfile(_long(target)):
            raise Refused(i18n.t("server.uploads.error.moved-away"))
        source.parent.mkdir(parents=True, exist_ok=True)
        back = _free(source.parent, source.name)
        if not (_inside(base, back) and _inside(base, target)):
            raise Refused(i18n.t("server.uploads.error.path"))
        _shift(target, back)
        _undo.pop(i)
        return entry(back, base)
    raise Refused(i18n.t("server.uploads.error.nothing-to-undo"))


# ---- browsing what is already there ---------------------------------------
#
# The inbox is what just arrived; this is everything the user already has: a
# Files tab that only lists an empty inbox is a tab about uploading, not about
# files.
#
# Reading only. Nothing here writes, renames or deletes, and every path is
# rebuilt from the minion's own directory rather than taken from the browser.

def _resolve(base: Path, relative: str, who: str = "") -> Path:
    """A folder inside the minion's directory and not behind the wall, or
    Refused.

    The browser sends a path relative to that directory and it is checked
    after resolution, not before: `01 rules/../../..` only looks harmless
    until the filesystem has had its say.

    The wall is asked here, on the resolved path, and not by the callers on
    the text they were sent. Checked on the text, `06 Archive/../06 Archive/
    <denied>` matched no rule as text and resolved into the denied folder.
    A wall that compares strings is a wall that can be spelled around."""
    target = (base / str(relative or "").replace("\\", "/")).resolve()
    if not _inside(base, target):
        raise Refused(i18n.t("server.uploads.error.outside"))
    if not walls.allowed(who, base, target):
        raise Refused(i18n.t("server.uploads.error.no-folder"))
    return target


def tree(cwd: str, who: str = "") -> dict[str, Any]:
    """Folders and user outputs, with setup files filtered by the same serving policy."""
    conf = settings()
    base = Path(cwd)
    if not base.is_dir():
        raise Refused(i18n.t("server.uploads.error.no-minion-folder"))
    out: list[dict] = []
    for path in sorted(base.iterdir()):
        if not path.is_dir() or path.name.startswith(".") or not _inside(base, path) or not walls.allowed(who, base, path):
            continue
        # Behind the wall: not listed at all rather than listed and refused.
        # A folder you can see but cannot open is an invitation to ask why.
        if walls.denied(who, path.name):
            continue
        files = dirs = 0
        held = False
        try:
            for child in path.iterdir():
                if not _inside(base, child) or not walls.allowed(who, base, child):
                    continue
                if child.is_dir():
                    dirs += 1
                elif child.name.startswith("."):
                    continue
                elif _shown(child, conf):
                    files += 1
                else:
                    held = True
        except OSError:
            pass
        # A folder of nothing but the minion's own writing is not empty, and
        # calling it empty would send them looking for corrections that are
        # exactly where they should be. It says where they went instead. This
        # is not a count of something invisible -- it is a pointer to another
        # tab, which is a question with an answer.
        out.append({"name": path.name, "files": files, "folders": dirs,
                    "held": held and not files and not dirs,
                    "inbox": path.name == str(conf["inbox"])})
    # Reports at the root are user outputs too. Internal setup stays excluded by _shown.
    return {"folders": out, "files": [p for p in browse(cwd, "", who)["items"] if p["kind"] == "file"],
            "inbox": str(conf["inbox"])}


def browse(cwd: str, relative: str, who: str = "") -> dict[str, Any]:
    """What is inside one folder. Folders first, then files, both by name --
    a listing that reorders itself by date is a listing you cannot learn."""
    conf = settings()
    base = Path(cwd)
    folder = _resolve(base, relative, who)
    if not folder.is_dir():
        raise Refused(i18n.t("server.uploads.error.no-folder"))
    items: list[dict] = []
    for path in sorted(folder.iterdir(), key=lambda p: (p.is_file(), p.name.casefold())):
        if path.name.startswith(".") or not _inside(base, path) or not walls.allowed(who, base, path):
            continue
        if path.is_dir():
            if walls.denied(who, f"{relative}/{path.name}" if relative else path.name):
                continue
            items.append({"name": path.name, "kind": "dir"})
            continue
        if not _shown(path, conf):
            continue
        stat = path.stat()
        # Whether its text has been pulled out yet, and the first line of it.
        # That line is what lets them find a sheet by a word inside it instead
        # of by remembering what it looked like.
        items.append({"name": path.name, "kind": "file", "size": stat.st_size,
                      "at": int(stat.st_mtime),
                      "ext": path.suffix.lower().lstrip("."),
                      **extract.status(path)})
    return {"folder": str(relative or ""), "items": items,
            "up": str(Path(str(relative or "")).parent).replace("\\", "/").strip(".")}


def locate(cwd: str, relative: str, name: str, who: str = "") -> Path:
    """One file, for reading back to the browser. The name is reduced to a
    bare name first so it cannot climb out of the folder it was listed in."""
    base = Path(cwd)
    folder = _resolve(base, relative, who)
    target = folder / Path(str(name or "").replace("\\", "/")).name
    if not (_inside(base, target) and walls.allowed(who, base, target) and target.is_file()):
        raise Refused(i18n.t("server.uploads.error.no-file"))
    # Only what the tab would have listed. This used to hand back any file in
    # the folder by name, and among the things a minion writes into its own
    # folder are.md notes and -- if it is ever talked into it by a document
    # it read -- an.html page, which this endpoint would then have served
    # on the panel's own origin. The listing filter is now the serving filter.
    if not _shown(target, settings()):
        raise Refused(i18n.t("server.uploads.error.no-file"))
    return target
