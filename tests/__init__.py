"""The tests.

Standard library only, like the server they test: `python -m unittest` runs
them on any machine that can run the panel, with nothing installed first. That
matters more here than a nicer runner would -- a fresh clone should be able to
answer "does it still work?" in one command.

    python -m unittest discover -s tests -t. # the Python side
    python tools/run_tests.py # the same, on every core
    node --test tests/ # the page side

test_server.py boots a real panel on a spare port and asks it real questions,
so it needs nothing running and leaves nothing behind.

No test reads or writes this machine's state: the state folder is a temporary
one for the whole run (GROO_STATE, which instance.private reads first),
set here before any test imports the modules that build their paths from it.
tools/run_tests.py imports this package, so its workers get the same.

And every temporary file of the run goes in one folder of its own, removed when
the run ends: the tests made their folders straight in Windows' temp and left
them (541,000 entries on the owner's machine by and an installer that
walks that folder hung for hours). tempfile follows `tempfile.tempdir`, and a
child process follows TEMP/TMP; the workers inherit the folder through
MINION_TEST_TEMP, so the run that made it is the one that removes it.
"""
import atexit
import os
import shutil
import stat
import sys
import tempfile


def _run_folder() -> tuple[str, bool]:
    held = os.environ.get("MINION_TEST_TEMP")
    if held and os.path.isdir(held):
        return held, False
    made = tempfile.mkdtemp(prefix="groo-tests-run-")
    os.environ["MINION_TEST_TEMP"] = made
    return made, True


RUN_TEMP, _OWNED = _run_folder()
for _name in ("TEMP", "TMP", "TMPDIR"):
    os.environ[_name] = RUN_TEMP
tempfile.tempdir = RUN_TEMP


def _unlock(func, path, _exc) -> None:
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except OSError:
        pass


def _remove_run_folder() -> None:
    """Gone when the run ends; what a process still holding a file kept is said, not left in silence.
    (Measured a failing test re-run in this process keeps a panel's two sqlite files open
    to the end, so such a run leaves those four entries, and says so here.)"""
    shutil.rmtree(RUN_TEMP, **({"onexc": _unlock} if sys.version_info >= (3, 12) else {"onerror": _unlock}))
    if os.path.exists(RUN_TEMP):
        left = sum(len(files) + len(dirs) for _, dirs, files in os.walk(RUN_TEMP))
        print(f"tests: {left} temporary entries could not be removed (still open?): {RUN_TEMP}", file=sys.stderr)


if _OWNED:
    atexit.register(_remove_run_folder)

os.environ.setdefault("GROO_STATE", tempfile.mkdtemp(prefix="groo-tests-"))
