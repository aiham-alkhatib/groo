"""The broker is started by an absolute path and a pinned version, or it is not started.

Every case here is about the same sentence: the
command that starts the broker may not be a name, a relative script, or a file this build has not
been told to expect. The version check is not simulated -- the program is run.
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import broker  # noqa: E402
import broker_program  # noqa: E402
import brokered  # noqa: E402

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def fake(folder: Path, name: str, body: str) -> Path:
    """A stand-in broker: a python script that answers `--version` the way `body` says."""
    path = folder / name
    path.write_text(body, encoding="utf-8")
    return path


class Pinned(unittest.TestCase):
    """The real unit, measured -- not a fixture standing in for it."""

    def test_the_command_is_two_absolute_paths_and_nothing_resolved_by_name(self):
        cmd = broker_program.program()
        self.assertEqual(len(cmd), 2)
        for part in cmd:
            with self.subTest(part=part):
                self.assertTrue(Path(part).is_absolute())
                self.assertTrue(Path(part).is_file())
        self.assertEqual(Path(cmd[1]), broker_program.PROGRAM)

    def test_the_program_really_answers_with_the_pinned_version(self):
        out = subprocess.run([*broker_program.program(), "--version"], capture_output=True,
                             timeout=20, creationflags=NO_WINDOW)
        self.assertEqual(out.returncode, 0)
        self.assertEqual(out.stdout.decode("utf-8").strip(), broker_program.ANSWER)

    def test_the_two_versions_are_one_version(self):
        """`broker.VERSION` is what the file prints; `broker_program.VERSION` is what we expect."""
        self.assertEqual(broker.VERSION, broker_program.VERSION)

    def test_version_needs_no_policy_and_no_folder(self):
        """The check must not need any of the state a real session has, or it is not a check."""
        out = subprocess.run([sys.executable, str(broker_program.PROGRAM), "--version"],
                             capture_output=True, timeout=20, creationflags=NO_WINDOW,
                             cwd=tempfile.gettempdir())
        self.assertEqual(out.returncode, 0)
        self.assertEqual(out.stdout.decode("utf-8").strip(), broker_program.ANSWER)


class Refusals(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="broker-program-"))
        broker_program._answered.clear()

    def test_another_version_is_refused(self):
        other = fake(self.tmp, "old.py", "print('vault-broker 0.9')\n")
        with self.assertRaises(brokered.Refused):
            broker_program.verify([sys.executable, str(other)])

    def test_a_program_that_says_nothing_is_refused(self):
        quiet = fake(self.tmp, "quiet.py", "pass\n")
        with self.assertRaises(brokered.Refused):
            broker_program.verify([sys.executable, str(quiet)])

    def test_a_program_that_fails_is_refused(self):
        broken = fake(self.tmp, "broken.py", "import sys\nprint('vault-broker 1.0')\nsys.exit(3)\n")
        with self.assertRaises(brokered.Refused):
            broker_program.verify([sys.executable, str(broken)])

    def test_a_greeting_around_the_right_line_is_not_a_match(self):
        chatty = fake(self.tmp, "chatty.py",
                      f"print('starting')\nprint({broker_program.ANSWER!r})\n")
        with self.assertRaises(brokered.Refused):
            broker_program.verify([sys.executable, str(chatty)])

    def test_a_missing_program_is_refused(self):
        with self.assertRaises(brokered.Refused):
            broker_program.verify([sys.executable, str(self.tmp / "nope.py")])

    def test_a_relative_script_is_refused_before_anything_runs(self):
        for cmd in (["python", "broker.py"], [sys.executable, "broker.py"],
                    [sys.executable, "./broker.py"]):
            with self.subTest(cmd=cmd):
                with self.assertRaises(brokered.Refused):
                    broker_program.verify(cmd)

    def test_something_that_is_not_a_command_is_refused(self):
        for cmd in ([], [sys.executable], ["", str(broker_program.PROGRAM)]):
            with self.subTest(cmd=cmd):
                with self.assertRaises(brokered.Refused):
                    broker_program.verify(cmd)

    def test_a_folder_in_place_of_the_program_is_refused(self):
        with self.assertRaises(brokered.Refused):
            broker_program.verify([sys.executable, str(self.tmp)])

    def test_no_refusal_names_a_path(self):
        """A refusal says nothing that describes how the machine is laid out."""
        bad = fake(self.tmp, "old.py", "print('vault-broker 0.9')\n")
        for cmd in ([sys.executable, str(bad)], [sys.executable, str(self.tmp / "nope.py")],
                    ["python", "broker.py"]):
            with self.subTest(cmd=cmd):
                with self.assertRaises(brokered.Refused) as caught:
                    broker_program.verify(cmd)
                said = str(caught.exception)
                self.assertNotIn("\\", said)
                self.assertNotIn("/", said)
                self.assertNotIn(".py", said)


class Interpreter(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="broker-python-"))

    def test_the_default_is_the_one_the_panel_runs_on(self):
        self.assertEqual(broker_program.interpreter({}), sys.executable)

    def test_a_setting_may_name_another_one_by_full_path(self):
        self.assertEqual(broker_program.interpreter({"python": sys.executable}), sys.executable)

    def test_a_name_is_refused_because_it_would_come_out_of_the_path(self):
        for stated in ("python", "python.exe", r".\python.exe", "", 5, ["python"]):
            with self.subTest(stated=stated):
                with self.assertRaises(brokered.Refused):
                    broker_program.interpreter({"python": stated})

    def test_an_interpreter_that_is_not_there_is_refused(self):
        with self.assertRaises(brokered.Refused):
            broker_program.interpreter({"python": str(self.tmp / "python.exe")})


class Cache(unittest.TestCase):
    """One subprocess per program per run -- and an edited program is measured again."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="broker-cache-"))
        broker_program._answered.clear()
        self.good = fake(self.tmp, "good.py", f"print({broker_program.ANSWER!r})\n")
        self.cmd = [sys.executable, str(self.good)]

    def test_the_answer_is_not_asked_for_twice(self):
        broker_program.verify(self.cmd)
        with patch("broker_program.subprocess.run") as never:
            broker_program.verify(self.cmd)
        never.assert_not_called()

    def test_a_changed_program_is_asked_again(self):
        broker_program.verify(self.cmd)
        # A different length as well as a different moment: the stamp is size and mtime, and a
        # test that only moved the clock would pass on a filesystem with a coarser one.
        self.good.write_text("print('vault-broker 0.9 (an older build)')\n", encoding="utf-8")
        with self.assertRaises(brokered.Refused):
            broker_program.verify(self.cmd)


if __name__ == "__main__":
    unittest.main(verbosity=2)
