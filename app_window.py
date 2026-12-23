"""Open the panel in its own window: the program, not a browser tab.

The window is desktop/ (Electron). Two reasons it replaces the browser tab
(study (b)):
  * the discrete GPU. A page in the browser renders on whatever card Windows
    gave the browser (Intel here, measured); our own exe asks for the strong one.
  * the four spaces as pages of one program.

The window reads the panel's address from panel-url.txt itself, so the address
-- and the token in it -- never goes on a command line, where any process on
the machine can read it.

If the window is not there (a machine where desktop/ was not installed), the
browser tab is the fallback: the panel must open either way.
"""
from __future__ import annotations

import os
import subprocess
import webbrowser
from pathlib import Path
from typing import Callable

import instance

ROOT = Path(__file__).resolve().parent
SHELL = ROOT / "desktop"
EXE = SHELL / "node_modules" / "electron" / "dist" / "electron.exe"

#: The COMPLETE environment the window gets -- an allow list, not os.environ
#: minus a few names. Electron reads its environment as instructions:
#: ELECTRON_RUN_AS_NODE turns the exe into a plain Node that runs whatever
#: script it is handed, and NODE_OPTIONS can load code before ours. Neither
#: can come in from the panel's environment, because nothing does that is not
#: named here. What is named is what Windows and Chromium need to start.
KEEP = frozenset(name.upper() for name in (
    "SystemRoot", "windir", "SystemDrive", "ComSpec", "PATH", "PATHEXT",
    "TEMP", "TMP", "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "USERNAME", "USERDOMAIN",
    "APPDATA", "LOCALAPPDATA", "ProgramData", "ProgramFiles", "ProgramFiles(x86)",
    "ProgramW6432", "CommonProgramFiles", "CommonProgramFiles(x86)", "PUBLIC",
    "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE", "PROCESSOR_IDENTIFIER", "OS",
))

#: A GUI program has no console, so this changes nothing today -- it is here
#: because every child of this program carries it (lesson 10). Deliberately NOT
#: proctree.hidden(): its SW_HIDE is the show-state Windows gives the child's
#: first window, and for this child the first window is the one the user should see.
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def env(source: dict[str, str] | None = None) -> dict[str, str]:
    source = os.environ if source is None else source
    return {k: v for k, v in source.items() if k.upper() in KEEP}


def window_env(inst: instance.Instance, source: dict[str, str] | None = None) -> dict[str, str]:
    """The allow list, and which panel this window belongs to -- set here, never passed through.
    The file's path is not the token -- the token stays in the file."""
    out = env(source)
    out["MINION_EDITION"] = inst.edition
    out["MINION_PANEL_FILE"] = str(instance.address_file(inst))
    out[f"MINION_PANEL_FILE_{inst.edition.upper()}"] = str(instance.address_file(inst))
    return out


def available() -> bool:
    return EXE.is_file()


def open_panel(url: str, inst: instance.Instance = instance.PROGRAMMERS, *,
               spawn: Callable = subprocess.Popen,
               browser: Callable[[str], object] = webbrowser.open):
    """Show the panel. Returns the window's process, or None when the browser
    opened it instead. Opening again while a window is up only brings that
    window forward (desktop/main.js holds one instance per edition)."""
    if available():
        try:
            return spawn([str(EXE), str(SHELL)], cwd=str(SHELL), env=window_env(inst),
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
        except OSError:
            pass
    browser(url)
    return None
