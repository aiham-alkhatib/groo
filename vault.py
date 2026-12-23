r"""Where the vault is -- and the one place a full path is written down.

THE PROBLEM

minions.json held eight absolute paths, every one of them beginning
`C:\Users\someone\Documents\vault`. That is fine on exactly one machine. It is
what stops the panel from being copied to a second computer, put on a memory
stick, restored from a backup, or handed to anybody at all: the family loads,
every folder is missing, and every tab is empty for a reason nothing on screen
explains.

THE SHAPE

A minion's folder is stored relative to the vault -- `Projects/Language` -- and
resolved against it at load. The vault itself is one setting, in
settings.json, and it is the only absolute path in the program's own files.
Move the vault and change one line; move the machine and change one line.

A minion that works from the top of it stores the empty string.

BOTH FORMS ARE READ, FOREVER

`resolve()` takes an absolute path and hands it back unchanged. Every
minions.json written before today holds absolute paths, and a minion whose
folder genuinely lives outside the vault -- a source tree on another drive --
has nowhere relative to be. So the rule is not "relative only", it is
"relative when it can be": `store()` returns a relative path for anything
inside the vault and the absolute one for anything else. Nothing has to be
migrated, and nothing breaks if it isn't.

IF THE SETTING IS NOT THERE

Nobody has chosen a home yet: `home()` says so with None, and the page asks for
one before anything can be made (homefolder.py). The home is never guessed from
a minion's name or from where the program happens to sit.
"""

from __future__ import annotations

import sys
from pathlib import Path

import settings as app_settings

ROOT = Path(__file__).resolve().parent
SETTING = "vault"


def home() -> Path | None:
    """The folder the person chose for their minions, or None until they have.

    None also when the setting names something that is no longer a folder -- deleted, moved, a
    drive that is not plugged in. A home that cannot be read is not a home, and falling back to
    anywhere else would make minions in a place nobody picked."""
    told = str(app_settings.value(SETTING) or "").strip()
    if not told:
        return None
    path = Path(told).expanduser()
    try:
        return path if path.is_dir() else None
    except OSError:
        return None


_warned = False
# The last answer that came from somewhere real. Not a cache -- the setting is
# re-read every time so an edit takes effect -- but a floor.
_last_good: Path | None = None


def root() -> Path:
    """The folder every minion works inside.

    Asked constantly: every minion resolves its folder through here, and the
    family is rebuilt whenever the vault registry changes. So the failure that
    matters is not "wrong once", it is "wrong for one call" -- and a single
    wrong answer relocates eight minions to the panel's own directory, where
    the next thing that happens is template files being written into it.

    That is not hypothetical. It happened, in the test suite, when one
    module patched the settings file while the hub's watcher thread was still
    running: the watcher asked, got nothing, and the family moved into the source
    tree. In a shipped copy the same shape is a settings file that is briefly
    unreadable -- being saved, on a synced folder, on a slow disk.

    So an answer that came from somewhere real is kept, and a later nothing
    does not overwrite it. Same rule as settings.py keeping the last good copy,
    for the same reason: silence must not be read as a new instruction.
    """
    global _warned, _last_good
    told = str(app_settings.value(SETTING) or "").strip()
    if told:
        _last_good = Path(told).expanduser()
        return _last_good
    if _last_good is not None:
        return _last_good
    # Nothing told and nothing known from before: no home has been chosen. Every
    # relative folder is about to resolve against the panel's own directory
    # and every tab is about to be empty, so say why once rather than let
    # missing folders explain it. On stderr: a hook's stdout is the JSON the engine reads
    # (this line broke it once the fake vault was unset).
    if not _warned:
        _warned = True
        print(f"[vault] no `vault` in settings.json — no home chosen yet, "
              f"falling back to {ROOT}", file=sys.stderr)
    return ROOT


def resolve(stored: str) -> str:
    """A minion's folder, absolute.

    An empty string is the vault itself. An
    absolute path is handed back as it came: it is either a folder outside the
    vault, or a registry written before this existed.
    """
    raw = str(stored or "").strip()
    if raw and Path(raw).is_absolute():
        return raw
    if not raw or raw in (".", "/"):
        return str(root())
    return str(root() / raw.replace("\\", "/"))


def store(folder: str | Path) -> str:
    """The same folder, ready to be written down.

    Relative when it is inside the vault, absolute when it is not. Forward
    slashes either way, so the registry reads the same on any machine and a
    path in it never needs a backslash escaped inside JSON -- which is its own
    small history: a Windows path inside a config file is how calendar.json
    silently parsed as nothing.
    """
    path = Path(str(folder or "")).expanduser()
    try:
        inside = path.resolve().relative_to(root().resolve())
    except (ValueError, OSError):
        return str(path)
    return str(inside).replace("\\", "/").strip(".") if str(inside) != "." else ""


def inside(folder: str | Path) -> bool:
    """Is this folder in the vault at all?"""
    try:
        Path(str(folder)).resolve().relative_to(root().resolve())
        return True
    except (ValueError, OSError):
        return False
