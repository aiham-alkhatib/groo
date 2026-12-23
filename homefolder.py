r"""Choosing the home: the one folder a person's minions live in.

WHY THIS EXISTS

A fresh copy has no family and no home. Before this, the home was wherever one particular minion
worked -- a name the program looked for in the registry -- so a copy without that minion could not
make its first one, and the page stopped at "no agents registered" with nothing to press.

Now the home is a choice, made once on first run and changeable afterwards: a folder of the
person's own. Each minion gets a folder inside it, and the two small files the panel keeps about
the family sit in `.minions/` there (newborn.py).

WHAT MAY BE A HOME

Any existing folder except: the top of a drive (every project on the disk would be a "minion
folder"), and anything inside the program or its state -- or containing them -- since a minion
works in its home and would walk into the program's own files.

The page is shown the path. This is a programmer's tool, and a path is what a programmer wants to
see and may want to type.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import instance
import settings
import vault

#: The folder offered when nothing is chosen, inside the person's Documents. One constant to
#: change when the program has its final name.
SUGGESTED_NAME = "Minions"

#: Why a folder was refused, as the key the page shows.
NOT_A_FOLDER = "server.home.not-a-folder"
DRIVE = "server.home.drive"
PROGRAM = "server.home.program"
BUSY = "server.home.busy"


def _key(path: str | Path) -> str:
    return os.path.normcase(os.path.normpath(os.path.realpath(str(path)))).rstrip("\\/")


def _under(child: str, parent: str) -> bool:
    return child == parent or child.startswith(parent + os.sep)


def _own() -> list[str]:
    """The program's folder and every state folder of it."""
    keys = [_key(instance.ROOT)]
    for inst in instance.ALL + instance.TRIALS:
        keys += [_key(instance.private(inst)), _key(instance.state(inst))]
    return keys


def refusal(folder: str | Path) -> str | None:
    """None when `folder` may be the home; otherwise the key that says why not."""
    raw = str(folder or "").strip()
    if not raw:
        return NOT_A_FOLDER
    path = Path(raw).expanduser()
    try:
        if not path.is_absolute() or not path.is_dir():
            return NOT_A_FOLDER
    except OSError:
        return NOT_A_FOLDER
    key = _key(path)
    if Path(key).parent == Path(key) or key.startswith("\\\\") and key.count("\\") < 4:
        return DRIVE
    for own in _own():
        if _under(key, own) or _under(own, key):
            return PROGRAM
    return None


def suggested() -> Path:
    return Path.home() / "Documents" / SUGGESTED_NAME


def choose(folder: str | Path) -> Path:
    """Keep `folder` as the home. ValueError(key) when it is refused.

    A folder that does not exist yet is made when its parent does: the user typed where the user wants it, or
    took the suggestion, and one new folder is what that obviously implies. Nothing deeper."""
    raw = str(folder or "").strip()
    path = Path(raw).expanduser() if raw else Path()
    if raw and path.is_absolute() and not path.exists() and path.parent.is_dir():
        try:
            path.mkdir()
        except OSError:
            raise ValueError(NOT_A_FOLDER)
    why = refusal(path if raw else "")
    if why:
        raise ValueError(why)
    settings.keep(vault.SETTING, str(path).replace("\\", "/"))
    return path


#: The native folder dialog, asked of a child process so a window toolkit never loads into the
#: server. Where to start comes in the environment and the answer goes back as UTF-8 bytes: no
#: path rides a command line, and no console code page gets to mangle one.
PICKER = (
    "import os, sys, tkinter, tkinter.filedialog as dialog\n"
    "top = tkinter.Tk(); top.withdraw(); top.attributes('-topmost', True)\n"
    "said = dialog.askdirectory(parent=top, mustexist=False,\n"
    "                           initialdir=os.environ.get('MINION_PICK_START') or None)\n"
    "sys.stdout.buffer.write((said or '').encode('utf-8'))\n"
)
#: How long the user may keep the dialog open before the request gives up on it.
PICK_TIMEOUT = 600


def pick(run=None) -> Path | None:
    """Ask the system for a folder. None when the user closed the dialog, or it could not be shown."""
    import subprocess
    run = run or subprocess.run
    start = vault.home() or suggested().parent
    env = {**os.environ, "MINION_PICK_START": str(start)}
    try:
        done = run([sys.executable, "-c", PICKER], capture_output=True, timeout=PICK_TIMEOUT,
                   env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        return None
    said = (done.stdout or b"").decode("utf-8", errors="replace").strip()
    return Path(said) if said else None


def state() -> dict:
    """What the page needs: whether a home is set, where it is, and what to offer if not."""
    chosen = vault.home()
    return {"set": chosen is not None,
            "folder": str(chosen) if chosen else "",
            "suggested": str(suggested())}
