r"""The broker as a program: one absolute command, one pinned version.

WHY. A broker living in an experiments folder, started by whatever command the settings file
said, would be wrong in two ways at the moment of a first real run:

  * the first live session would have run a script out of an experiments folder, where nothing
    promises the file is the one the tests measured, and
  * a command assembled from a name -- `python`, or a path relative to somebody's working
    directory -- resolves through `PATH` and through the caller's cwd. Production pins absolute
    paths and versions, and never relies on the name `python` or a relative script.

So the broker is part of the program now, and this module is the only place that says how it is
started: an absolute interpreter, the absolute path of `broker.py` beside this file, and a version
the program has to answer with before a session is prepared.

WHAT THE VERSION CHECK IS. `PROGRAM --version` is actually run, and its answer compared to
`VERSION`. It is a measurement of the file on disk -- not of the file this process imported -- so a
broker left behind by an older install, or a half-finished edit, stops the session instead of
serving it. `broker.VERSION` and this `VERSION` are held together by a test.

WHAT IT IS NOT. Not a signature and not a hash: somebody who can write to the program folder can
write a program that prints the right line. That is not this mode's threat -- the program folder is
the user's machine. What this stops is a *wrong* broker, quietly.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import settings
from brokered import Refused

#: The broker this build runs: the file beside this one, by absolute path, never by name.
PROGRAM = Path(__file__).resolve().parent / "broker.py"

#: The version `PROGRAM` must answer with. Bumped together with `broker.VERSION`.
VERSION = "1.4"

#: What `--version` prints, whole. Compared as a line, so a longer greeting is not a match.
ANSWER = f"vault-broker {VERSION}"

#: The settings section the interpreter override is read from -- the same one that decides who runs
#: brokered at all, so there is one place to look.
SETTING = "brokered"

#: A version check must not flash a console window.
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

#: Seconds. A broker that cannot say its version in this long is not one we start a session with.
TIMEOUT = 20

#: command -> the stamp of the files it names, the last time it answered correctly. A session does
#: not pay for a subprocess every turn, and an edited file is not trusted because an older one
#: passed: the stamp is size and mtime, so a rebuilt broker is checked again.
_answered: dict[tuple[str, ...], tuple] = {}


def _stamp(path: str) -> tuple:
    """Size and modification time of a file that has to be there. Absolute, never a name."""
    where = Path(path)
    if not where.is_absolute():
        raise Refused("the broker is started by full paths only")
    try:
        info = os.stat(where)
    except OSError:
        # Never the path itself in a message.
        raise Refused("the broker program is not where it should be") from None
    if not os.path.isfile(where):
        raise Refused("the broker program is not where it should be")
    return info.st_size, info.st_mtime_ns


def interpreter(config: dict | None = None) -> str:
    """The python that runs the broker.

    This process's own interpreter by default -- the panel is already running on it, so the broker
    runs on the same one the tests ran on. A setting may name another, and then it has to be an
    absolute path to a file that exists: an interpreter named `python` would be resolved out of
    `PATH`, which is the one thing this module exists to stop.

    [unverified] for a packaged build: nothing packages the panel today, and if one ever does,
    `sys.executable` becomes the bundled program rather than a python that can run a script. That
    build sets `python` in the setting, or ships the broker differently -- it does not inherit this
    default silently, which is why the default is written down here rather than assumed.
    """
    section = dict(config if config is not None else settings.section(SETTING, {}) or {})
    stated = section.get("python")
    if stated is None:
        chosen = sys.executable
        if not chosen:
            raise Refused("there is no interpreter to run the broker with")
        return chosen
    if not isinstance(stated, str) or not stated.strip():
        raise Refused("the broker interpreter setting is not a path")
    _stamp(stated)                     # absolute, and there
    return stated


def verify(cmd: list[str] | tuple[str, ...]) -> None:
    """Run the broker and refuse unless it answers with the version this build expects.

    Called before a session is prepared, not after. The answer is cached against the stamps of the
    interpreter and the script, so the cost is one subprocess per program per panel run, and an
    edit to either one is measured again rather than taken on the old answer's word.
    """
    cmd = [str(part) for part in cmd]
    if len(cmd) < 2 or not all(cmd):
        raise Refused("the broker program is not a command")
    key = tuple(cmd)
    stamps = tuple(_stamp(part) for part in (cmd[0], cmd[-1]))
    if _answered.get(key) == stamps:
        return
    try:
        out = subprocess.run([*cmd, "--version"], capture_output=True, timeout=TIMEOUT,
                             stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        raise Refused("the broker program does not run") from None
    if out.returncode != 0:
        raise Refused("the broker program does not run")
    said = out.stdout.decode("utf-8", errors="replace").strip()
    if said != ANSWER:
        # The version is not a secret and naming it is how the next reader knows what to rebuild.
        raise Refused(f"the broker program is not version {VERSION}")
    _answered[key] = stamps


def program(config: dict | None = None) -> list[str]:
    """The command that starts this build's broker: absolute, pinned, and measured.

    The whole contract of this module in one call. `broker_policy.server_for` uses it, and so does
    the canary probe, so the synthetic live cycle runs the same unit production would.
    """
    cmd = [interpreter(config), str(PROGRAM)]
    verify(cmd)
    return cmd
