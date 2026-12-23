"""End a process together with everything it started.

On Windows, Popen.terminate() ends one PID. A CLI launched through an npm
`cmd /c` shim, or one running a shell tool, leaves its children alive: still
working, still spending, and still holding our stdout pipe open, so the turn
keeps streaming after. taskkill /T walks the tree by parent PID, which
only works while the root is alive -- so call this before anything else ends it.
"""
from __future__ import annotations

import os
import subprocess

#: Windows: start a console program without the console it would have been born with.
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def hidden() -> dict:
    """The spawn arguments that keep a child's window off the screen.

    CREATE_NO_WINDOW alone is not the whole answer, and that is why the flag was on every spawn in
    this program for months and a console still came up when a turn started. The flag decides the
    console a process is BORN with. A child that then asks Windows for one of its own -- AllocConsole, which a
    CLI does when it wants a terminal to draw in -- is given one, and it is visible.

    STARTUPINFO with SW_HIDE is the other half: it is the show-state Windows hands the first window
    the process opens, an allocated console included.

    ⚠️ What this does not promise. A child that opens a window and then asks for it to be shown --
    or a grandchild started with CREATE_NEW_CONSOLE -- is past what a parent can decide. If a console
    still appears after this, that is the case, and the next step is to find which executable opens
    it rather than to add another flag here.

    Which minions it shows up for is not a coincidence: Claude's driver is warmed while the user is still
    speaking (bridge.warm), and the other two are started at the first word of the answer -- which is
    exactly "when it starts thinking".
    """
    if os.name != "nt":
        return {}
    info = subprocess.STARTUPINFO()
    info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    info.wShowWindow = subprocess.SW_HIDE
    return {"creationflags": NO_WINDOW, "startupinfo": info}


def end(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    if os.name != "nt":
        process.terminate()
        return
    try:
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=10, **hidden(),
        )
    except (OSError, subprocess.SubprocessError):
        pass
    if process.poll() is None:
        process.kill()          # taskkill missing or refused: at least the root goes
