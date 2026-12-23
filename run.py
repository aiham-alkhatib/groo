r"""Start the panel.

Double-click the desktop shortcut, or:

.venv\Scripts\pythonw.exe run.py hidden, opens the panel

The panel opens in its own window (desktop/, app_window.py) -- the browser tab
only when that window is not installed.

It lives in the tray while it runs: the icon shows what the minion is doing,
and its menu is how you close it — before this there was no off switch short
of Task Manager.
.venv\Scripts\python.exe run.py with a console
... run.py --no-open just print the address

Running it twice does not start a second panel: the second launch finds the
first one and opens its window instead. Two servers would each mint their own
token, and the page you were looking at would start answering 401.

The panel holds its own microphone (ear.py) and hears through Google
(cloud_ear.py): the sister program does not have to be running for any of this.

This is the program's entry. The panel's life itself -- lock,
serve, tray, stop, restart -- is launch.py.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

# Taken before the heavy imports below, because those imports are the most
# likely answer to where the startup goes and a stopwatch started after them
# would measure them as free.
_STARTED = time.time()

# First, before any module builds a path from it: which installed program this is (instance.py).
import instance

INSTANCE = instance.PROGRAMMERS         # its own lock, ports, address file and state
instance.use(INSTANCE)

# Launched with pythonw there is no console, and sys.stdout is None -- the
# first print() then kills the process before anything starts, silently,
# which looks exactly like a shortcut that does nothing.
# stderr is where tracebacks land, so it goes to a local file rather than
# nowhere (error_log.py). stdout stays in devnull: it prints the panel's
# address, and the address carries the token that opens it.
if sys.stdout is None:
    import error_log
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
    sys.stderr = error_log.open_stream()

from hub import hub
from timing import boot

# This entry hands the core its stores.
import edition_programmers

edition_programmers.install(hub)

import launch

boot.begin(_STARTED)
boot.mark("imports")

ENTRY = Path(__file__).resolve()


def main() -> int:
    return launch.main(INSTANCE, ENTRY,
                       routes=edition_programmers.ROUTES)   # the stores' and making a minion's routes


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
