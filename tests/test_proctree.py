""" ends the whole tree, not only the shim the panel started (Windows)."""
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import proctree


@unittest.skipUnless(os.name == "nt", "the orphaned child is a Windows behaviour")
class TreeTests(unittest.TestCase):
    def test_child_behind_cmd_shim_dies_with_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            pid_file = Path(tmp) / "child.pid"
            child = f"import os,time; open(r'{pid_file}','w').write(str(os.getpid())); time.sleep(60)"
            process = subprocess.Popen(["cmd", "/c", sys.executable, "-c", child],
                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                       stdin=subprocess.DEVNULL,
                                       creationflags=subprocess.CREATE_NO_WINDOW)
            try:
                for _ in range(100):
                    if pid_file.exists() and pid_file.read_text():
                        break
                    time.sleep(0.05)
                pid = pid_file.read_text()
                proctree.end(process)
                process.wait(timeout=10)
                time.sleep(0.3)
                listed = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"],
                                        capture_output=True, text=True).stdout
                self.assertNotIn(pid, listed)
            finally:
                subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True)

    def test_finished_process_is_left_alone(self):
        process = subprocess.Popen([sys.executable, "-c", "pass"])
        process.wait(timeout=10)
        proctree.end(process)
        self.assertEqual(0, process.returncode)


if __name__ == "__main__":
    unittest.main()
