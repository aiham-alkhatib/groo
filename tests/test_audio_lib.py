"""The sound library is not loaded before the panel is up (audio_lib.py,."""
from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class NotAtStart(unittest.TestCase):
    def test_importing_the_server_does_not_load_it(self):
        code = "import sys, server; print('sounddevice' in sys.modules)"
        done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr[-400:])
        self.assertEqual(done.stdout.strip().splitlines()[-1], "False",
                         "something imports sounddevice at start again -- use audio_lib.sd")

    def test_it_loads_on_first_use(self):
        import audio_lib
        self.assertTrue(hasattr(audio_lib.sd, "InputStream"))
        self.assertTrue(audio_lib.loaded())


if __name__ == "__main__":
    unittest.main()
