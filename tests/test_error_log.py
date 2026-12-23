"""The panel's errors are kept, and what leaves is scrubbed."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import error_log

ROOT = Path(__file__).resolve().parent.parent


class Scrub(unittest.TestCase):
    def test_the_windows_user_folder_loses_its_name(self):
        said = error_log.scrub(r'File "C:\Users\Some One\AppData\x.py", line 3')
        self.assertNotIn("Some One", said)
        self.assertIn(r"C:\Users\…\AppData\x.py", said)

    def test_forward_slashes_and_git_bash_paths_too(self):
        for path in ("C:/Users/someone/dev/a.py", "/c/Users/someone/dev/a.py", "/home/someone/a.py"):
            self.assertNotIn("someone", error_log.scrub(path), path)

    def test_the_panel_token_and_keys_do_not_leave(self):
        said = error_log.scrub("http://127.0.0.1:8760/?token=abc123SECRET&x=1 "
                               "key sk-ant-api03-ABCDEFGHIJKLMNOPQRST "
                               "google AIzaSyA1234567890abcdefghijklmnopqrstu "
                               "Authorization: Bearer eyJhbGciOi.payload.sig")
        for secret in ("abc123SECRET", "ABCDEFGHIJKLMNOPQRST", "1234567890abcdefghij", "eyJhbGciOi"):
            self.assertNotIn(secret, said)
        self.assertIn("&x=1", said)

    def test_a_private_key_block_goes_whole(self):
        said = error_log.scrub("a\n-----BEGIN PRIVATE KEY-----\nMIIEv\nQ==\n-----END PRIVATE KEY-----\nb")
        self.assertEqual(said, "a\n[private key]\nb")

    def test_panel_fragment_oauth_tokens_and_email_do_not_leave(self):
        said = error_log.scrub('http://127.0.0.1:8760/#PANEL_SECRET '
                               'refresh_token="REFRESH_SECRET" access_token=ACCESS_SECRET '
                               'user=person@example.invalid')
        for secret in ("PANEL_SECRET", "REFRESH_SECRET", "ACCESS_SECRET", "person"):
            self.assertNotIn(secret, said)
        self.assertIn("…@example.invalid", said)

    def test_oauth_tokens_spelled_as_json_or_a_dict_do_not_leave(self):
        # An OAuth answer is JSON: a quote sits between the name and the colon.
        said = error_log.scrub('{"refresh_token": "REFRESH_SECRET", "access_token":"ACCESS_SECRET"} '
                               "{'id_token': 'ID_SECRET'}")
        for secret in ("REFRESH_SECRET", "ACCESS_SECRET", "ID_SECRET"):
            self.assertNotIn(secret, said)
        self.assertIn('"refresh_token": "…"', said)

    def test_an_ordinary_traceback_is_left_readable(self):
        line = "ValueError: model 'sonnet' not in list"
        self.assertEqual(error_log.scrub(line), line)


class Stream(unittest.TestCase):
    def test_it_appends_and_marks_each_start(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "logs" / "errors.log"
            for _ in range(2):
                with error_log.open_stream(path) as s:
                    s.write("boom\n")
            text = path.read_text(encoding="utf-8")
            self.assertEqual(text.count("--- started"), 2)
            self.assertEqual(text.count("boom"), 2)

    def test_past_the_cap_it_rolls_over_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "errors.log"
            path.write_text("x" * 100, encoding="utf-8")
            error_log.open_stream(path, cap=50).close()
            self.assertEqual(Path(tmp, "errors.log.1").read_text(encoding="utf-8"), "x" * 100)
            self.assertNotIn("x" * 100, path.read_text(encoding="utf-8"))

    def test_the_cap_is_enforced_while_the_stream_stays_open(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "errors.log"
            with error_log.open_stream(path, cap=64) as stream:
                stream.write("x" * 4096)
                stream.flush()
                self.assertLessEqual(path.stat().st_size, 64)
            old = path.with_suffix(".log.1")
            self.assertTrue(old.is_file())
            self.assertLessEqual(old.stat().st_size, 64)


class Report(unittest.TestCase):
    def test_no_log_is_an_empty_report(self):
        self.assertEqual(error_log.report(Path(tempfile.gettempdir()) / "no-such-errors.log"), "")

    def test_it_carries_the_end_scrubbed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "errors.log"
            path.write_text("\n".join(f"line {i}" for i in range(10))
                            + "\n  File \"C:\\Users\\sam\\x.py\"\n", encoding="utf-8")
            said = error_log.report(path, lines=3)
            self.assertEqual(said.splitlines()[0], "line 8")
            self.assertNotIn("sam", said)


class UnderPythonw(unittest.TestCase):
    """The case this exists for: no console, stdout None. A traceback must reach the file."""

    def test_a_crash_with_no_console_is_written_down(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "errors.log"
            code = (
                "import sys; sys.stdout = None; sys.path.insert(0, %r)\n"
                "import error_log\n"
                "if sys.stdout is None:\n"
                "    sys.stderr = error_log.open_stream(__import__('pathlib').Path(%r))\n"
                "raise RuntimeError('the shortcut did nothing')\n" % (str(ROOT), str(log)))
            subprocess.run([sys.executable, "-c", code], capture_output=True, timeout=60)
            self.assertIn("RuntimeError: the shortcut did nothing", log.read_text(encoding="utf-8"))

    def test_run_py_sends_stderr_to_the_log_not_to_devnull(self):
        source = (ROOT / "run.py").read_text(encoding="utf-8")
        self.assertIn("sys.stderr = error_log.open_stream()", source)
        self.assertNotIn("sys.stdout = sys.stderr = open(os.devnull", source)


if __name__ == "__main__":
    unittest.main()
