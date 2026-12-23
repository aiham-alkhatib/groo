"""Importing the hub or the server starts no program and reaches no one (review).

Every test that builds a handler imports the server, and every one that touches the hub imports the
hub -- and until today that import ran the engines' account programs (`codex login status`,
`claude auth status`, `codex app-server`) and asked Google for the voice's token. The panel's start
does those now (launch.main). This runs the import in a process of its own, with starting a program
and opening a connection written down (not blocked), waits for the threads the import may have
started, and holds the list to empty. Loopback is allowed: it never leaves the machine.
Run with: python -m unittest tests.test_quiet_import
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]

PROBE = r"""
import json, socket, subprocess, sys, threading, time
sys.path.insert(0, sys.argv[1])
seen = []
real_init = subprocess.Popen.__init__
def init(self, args, *a, **k):
    seen.append(["run", " ".join(map(str, args)) if isinstance(args, (list, tuple)) else str(args)])
    return real_init(self, args, *a, **k)
subprocess.Popen.__init__ = init
real_connect = socket.socket.connect
def connect(self, address):
    host = address[0] if isinstance(address, tuple) else str(address)
    if host not in ("127.0.0.1", "::1", "localhost"):
        seen.append(["net", str(address)])
    return real_connect(self, address)
socket.socket.connect = connect
import hub, server
time.sleep(3)                                  # the threads an import would have started
seen += [["thread", t.name] for t in threading.enumerate() if t.name == "family-watch"]
print(json.dumps(seen))
"""


class QuietImport(unittest.TestCase):
    def test_importing_the_hub_and_the_server_starts_nothing(self):
        env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        done = subprocess.run([sys.executable, "-c", PROBE, str(ROOT)], cwd=str(ROOT), env=env,
                              capture_output=True, text=True, encoding="utf-8", errors="replace",
                              stdin=subprocess.DEVNULL, timeout=120,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        seen = json.loads(done.stdout.strip().splitlines()[-1])
        self.assertEqual(seen, [], "the import started a program, reached out, wrote a setting or began watching")


class GoLive(unittest.TestCase):
    """What the import no longer does, the panel's start does (hub.go_live, from launch.main)."""

    def test_a_live_panel_watches(self):
        import hub as hub_module
        h = hub_module.Hub.__new__(hub_module.Hub)
        h.minions = {}
        with patch.object(hub_module.Hub, "watch_family") as watch:
            h.go_live()
        watch.assert_called_once()

    def test_launch_goes_live_before_the_panel_serves(self):
        text = (ROOT / "launch.py").read_text(encoding="utf-8")
        self.assertLess(text.index("hub.go_live()"), text.index("panel.start()"))


if __name__ == "__main__":
    unittest.main()
