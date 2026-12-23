"""The one door the program's own services ask the engine through., finding 3: the lock lives in `bridge`, and two services -- the
inbox sorter and the icon designer -- started an engine without going through it. The sorter carried
`--tools ""`, which removes the BUILT-IN tools only, and inherited the machine's whole environment;
the designer carried no `--tools` at all while its comment said "no tools".

Nothing here spawns an engine: a command is a list of strings.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import brokered                                                 # noqa: E402
import engine_call                                              # noqa: E402
import sorter                                                   # noqa: E402

ENGINE = ["claude.exe"]


class Shape(unittest.TestCase):
    def test_a_service_command_carries_the_whole_narrowing(self) -> None:
        cmd = engine_call.command(ENGINE, "--model", "m", "-p")
        for flag in ("--tools", "--strict-mcp-config", "--setting-sources",
                     "--disable-slash-commands"):
            self.assertIn(flag, cmd)
        self.assertEqual(cmd[cmd.index("--tools") + 1], "")
        self.assertEqual(cmd[cmd.index("--setting-sources") + 1], "")

    def test_a_missing_flag_is_refused(self) -> None:
        for flag in ("--tools", "--strict-mcp-config", "--disable-slash-commands"):
            with self.subTest(flag=flag):
                cmd = [part for part in engine_call.command(ENGINE, "-p") if part != flag]
                with self.assertRaises(brokered.Refused):
                    engine_call.verify(cmd, ENGINE)

    def test_tools_may_not_be_given_a_value(self) -> None:
        cmd = engine_call.command(ENGINE, "-p")
        cmd[cmd.index("--tools") + 1] = "Bash"
        with self.assertRaises(brokered.Refused):
            engine_call.verify(cmd, ENGINE)

    def test_a_widening_flag_is_refused(self) -> None:
        for bad in ("--add-dir", "--allowedTools", "--dangerously-skip-permissions",
                    "--permission-mode", "--resume", "--mcp-config"):
            with self.subTest(bad=bad):
                with self.assertRaises(brokered.Refused):
                    engine_call.command(ENGINE, bad, "x")

    def test_a_service_does_not_start_through_the_shim(self) -> None:
        with self.assertRaises(brokered.Refused):
            engine_call.command(["cmd.exe", "/c", "claude"], "-p")


class Surroundings(unittest.TestCase):
    def test_the_environment_is_the_allow_list_and_not_the_machine(self) -> None:
        made = engine_call.env({"PATH": "p", "ANTHROPIC_BASE_URL": "http://elsewhere",
                                "CLAUDE_CONFIG_DIR": "c"})
        self.assertNotIn("ANTHROPIC_BASE_URL", made)
        self.assertNotIn("CLAUDE_CONFIG_DIR", made)
        self.assertEqual(made["CLAUDE_CODE_DISABLE_AUTO_MEMORY"], "1")
        self.assertEqual(made["CLAUDE_CODE_DISABLE_CLAUDE_MDS"], "1")
        self.assertEqual(made["ENABLE_CLAUDEAI_MCP_SERVERS"], "false")
        brokered.check_env(made)

    def test_the_service_folder_has_no_instruction_file_above_it(self) -> None:
        self.assertIsNone(brokered.instructions_above(engine_call.folder()))

    def test_every_service_spawn_takes_its_folder_and_environment_from_here(self) -> None:
        made = engine_call.spawn()
        self.assertEqual(made["cwd"], str(engine_call.folder()))
        brokered.check_env(made["env"])


class TheTwoServices(unittest.TestCase):
    """Both of them go through the door -- read off the source, so a third one that copies either
    of them is visible here rather than only in a review."""

    def source(self, name: str) -> str:
        return (Path(__file__).resolve().parents[1] / name).read_text(encoding="utf-8")

    def test_the_sorter_builds_its_command_here(self) -> None:
        self.assertIn("engine_call.command(", self.source("sorter.py"))

    def test_it_does_not_spawn_with_the_machines_environment(self) -> None:
        src = self.source("sorter.py")
        self.assertIn("engine_call.spawn()", src)
        self.assertNotIn("{**os.environ", src)

    def test_the_engine_does_not_start_inside_the_minions_folder(self) -> None:
        """The sorter still knows whose inbox it is sorting; the engine no longer starts there."""
        block = self.source("sorter.py").split("def _run(", 1)[1].split("def ", 1)[0]
        self.assertNotIn("cwd=cwd", block)
        self.assertIn("engine_call.spawn()", block)

    def test_the_module_still_imports(self) -> None:
        self.assertTrue(callable(sorter.sort_inbox))


if __name__ == "__main__":
    unittest.main()
