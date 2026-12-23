r"""Which program this process is: its lock, its ports, its address file, its state folder.

The open edition is one program. Its ports and folders are its own, apart from the closed program's,
so the two run side by side on one machine without finding each other: the lock port that says
"already running", the ports the panel serves on, and the state outside the program's folder (an
installed program's folder is not writable, and a checkout's holds files nobody's state belongs in).

The entry says which instance it is (run.py: PROGRAMMERS). Nothing here reads an environment
variable to decide it: a name in the environment is inherited by every child.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parent

#: How many ports up from its first one a panel tries before giving up (server.Panel.start).
SPAN = 12


class Instance(NamedTuple):
    edition: str
    lock_port: int        # held for the life of the process: taken = already running
    panel_port: int       # the first port the panel tries; it walks up SPAN of them
    folder: str           # its private folder's name, under LOCALAPPDATA
    beside_program: bool  # its state files sit in the program's folder (the programmers', as before)

    def ports(self) -> range:
        return range(self.panel_port, self.panel_port + SPAN)


PROGRAMMERS = Instance("programmers", 8779, 8780, "groo", beside_program=False)

ALL = (PROGRAMMERS,)

#: Panels no window lists (the closed program has its factory's); none here.
TRIALS: tuple[Instance, ...] = ()


def private(inst: Instance) -> Path:
    """The instance's folder outside the program: sessions' run folders, the box, the service.

    GROO_STATE first -- the tests point it at a temporary folder (isolate_state), the same
    switch brokered.state_root has always read."""
    base = os.environ.get("GROO_STATE") or os.environ.get("LOCALAPPDATA")
    return Path(base) / inst.folder if base else Path.home() / ("." + inst.folder)


def shared_dir() -> Path:
    """What belongs to the machine's account rather than to one edition -- the ear's minutes, which
    Google counts per account (cloud_ear.LEDGER). GROO_STATE first, as private."""
    base = os.environ.get("GROO_STATE") or os.environ.get("LOCALAPPDATA")
    return Path(base) / "groo-shared" if base else Path.home() / ".groo-shared"


def state(inst: Instance) -> Path:
    """Where its state files live: beside the program, or in a folder of its own (the open edition)."""
    return ROOT if inst.beside_program else private(inst)


#: Which instance this process is. The entry chooses once, first thing (use), before it imports the
#: modules that build their paths at import time. A module that asks before anyone chose gets the
#: programmers -- what every one of them was before this file existed, and what the tests run as.
_chosen: Instance | None = None
_asked = False


def use(inst: Instance) -> None:
    """The entry's choice. Once any module has asked, a different choice is refused, loudly: those
    modules already hold the other instance's paths, and the panel would run on two states at once."""
    global _chosen
    if inst not in ALL + TRIALS:
        raise ValueError(f"not an instance: {inst!r}")
    if _asked and inst is not current():
        raise RuntimeError(f"instance chosen after it was read: {current().edition} is already in use, "
                           f"so {inst.edition} cannot start in this process -- call use() before any import")
    _chosen = inst


def current() -> Instance:
    global _asked
    _asked = True
    return _chosen or PROGRAMMERS


def state_dir() -> Path:
    """This process's state folder -- made on the first start, when nothing has written it yet."""
    here = state(current())
    here.mkdir(parents=True, exist_ok=True)
    return here


def private_dir() -> Path:
    return private(current())


def address_file(inst: Instance) -> Path:
    """The panel's address with its session token: written on start, removed on stop, read by the
    window. Never printed, never on a command line."""
    return state(inst) / "panel-url.txt"
