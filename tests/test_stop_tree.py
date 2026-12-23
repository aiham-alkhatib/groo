""" reaches the whole tree -- through the panel's own stop, with a real grandchild.

WHY THIS EXISTS (the one thing the live cycle of could not show): the cycle probe called
`stop()` and recorded that the conversation survived. It never measured whether anything DIED.
The tests that touch cancellation all patch `proctree.end`, so they prove the call is made, not
that a tree ends -- and `tests/test_session_origin.py` reads the SOURCE for the line, which a
refactor to `process.terminate()` would not fail either.

So this starts a real tree behind a `cmd` shim -- the shape an npm-installed CLI has, and the
shape that leaves an orphan when only the PID we hold is ended -- and then uses the panel's own
two exits:

  stop() the turn is cut short while it runs (what calls)
  cool() the user said nothing, put the warm one down (what a warmed process gets)

Both must leave nothing behind. Windows only: the orphan is a Windows behaviour, and `proctree`
says so itself.
"""
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import bridge
from tests.test_bridge import a_minion


def a_tree(folder: Path) -> tuple[subprocess.Popen, str]:
    """A process behind a `cmd` shim, plus the PID of the child it started.

    The child writes its own PID and then sleeps: ending only the shim leaves it running, which
    is exactly the leak being measured.
    """
    pid_file = folder / "child.pid"
    child = f"import os,time; open(r'{pid_file}','w').write(str(os.getpid())); time.sleep(60)"
    process = subprocess.Popen(
        ["cmd", "/c", sys.executable, "-c", child],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW)
    for _ in range(100):
        if pid_file.exists() and pid_file.read_text().strip():
            break
        time.sleep(0.05)
    return process, pid_file.read_text().strip()


def still_listed(pid: str) -> bool:
    listed = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"],
                            capture_output=True, text=True,
                            creationflags=subprocess.CREATE_NO_WINDOW).stdout
    return pid in listed


@unittest.skipUnless(os.name == "nt", "the orphaned child is a Windows behaviour")
class StopTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.session = bridge.MinionSession(a_minion())

    def end_it(self, process):
        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                       capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
        for pipe in (process.stdout, process.stderr):
            if pipe is not None:
                pipe.close()

    def assert_nothing_survives(self, process, child, call):
        self.addCleanup(self.end_it, process)
        self.assertTrue(child, "the child never reported its PID")
        self.assertTrue(still_listed(child), "the child was not running before the stop")
        call()
        process.wait(timeout=10)
        for _ in range(40):                      # taskkill returns before the tree is reaped
            if not still_listed(child):
                break
            time.sleep(0.05)
        self.assertFalse(still_listed(child), "the stop left the child running")

    def test_stop_ends_the_child_the_shim_started(self):
        process, child = a_tree(Path(self.folder.name))
        self.session._process = process
        self.assert_nothing_survives(process, child, self.session.stop)

    def test_cool_ends_the_child_of_a_warm_process(self):
        process, child = a_tree(Path(self.folder.name))
        self.session._warm = process
        self.assert_nothing_survives(process, child, self.session.cool)
        self.assertIsNone(self.session._warm)

    def test_stop_without_a_process_is_quiet(self):
        self.session.stop()                      # nothing registered: it must not raise
        self.assertIsNone(self.session._process)


if __name__ == "__main__":
    unittest.main()
