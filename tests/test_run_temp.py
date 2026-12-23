"""The run's temporary files stay in the run's own folder (tests/__init__.py).

Tests made their folders straight in Windows' temp and never removed them: 541,000 entries by
and an installer that walks that folder hung for hours. These fail the day the redirect
is lost, so the folder does not start filling again in silence.
"""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import tests


class RunTemp(unittest.TestCase):
    def test_tempfile_makes_its_folders_in_the_run_folder(self):
        made = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: made.rmdir())
        self.assertEqual(Path(tests.RUN_TEMP), made.parent)

    def test_the_state_folder_is_inside_the_run_folder(self):
        self.assertEqual(Path(tests.RUN_TEMP), Path(os.environ["GROO_STATE"]).parent)

    def test_a_child_process_writes_its_temporary_files_there_too(self):
        said = subprocess.run([sys.executable, "-c", "import tempfile; print(tempfile.gettempdir())"],
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(os.path.normcase(tests.RUN_TEMP), os.path.normcase(said.stdout.strip()))


if __name__ == "__main__":
    unittest.main()
