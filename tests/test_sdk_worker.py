"""The Agent SDK path: what the worker takes, what the SDK is allowed to build from it, and
what comes back out.

The middle class is the one that matters. It asks the INSTALLED SDK to build its command for each of
the three shapes this program starts Claude in -- a minion's turn, a brokered turn, a service call --
and holds it to exactly the flags we gave. It reaches into the SDK's internal transport to do that,
on purpose: an SDK update that moves a flag fails here, before it runs a minion.

Nothing here starts an engine or spends a token. Run with: python -m unittest tests.test_sdk_worker
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import brokered                                                 # noqa: E402
import bridge                                                   # noqa: E402
import engine_call                                              # noqa: E402
import sdk_worker                                               # noqa: E402
from drivers import claude_code                                 # noqa: E402
from sdk_worker import Refused                                  # noqa: E402
from tests.test_bridge import a_minion, isolate_state           # noqa: E402

#: The worker as the driver names it -- a command prefix, not something these tests run.
WORKER = [r"C:\not-a-real-venv\python.exe", "-I", r"C:\not-a-real-install\sdk_worker.py"]
SESSION = "11111111-2222-3333-4444-555555555555"
BROKER = [r"C:\bin\python.exe", "broker.py", "--identity", "fixture-minion"]


def sdk_command(cmd: list[str], engine: list[str] = WORKER) -> list[str]:
    """What the installed SDK would start for this command -- through the worker's own check."""
    flags, _ = sdk_worker.parse(cmd[len(engine):])
    made = sdk_worker.options(flags, "C:\\")
    transport = sdk_worker._transport_class()(None, made, want=sdk_worker.expected(flags),
                                              out=lambda m: None)
    transport._cli_path = "claude.exe"
    return transport._build_command()


class ParseTest(unittest.TestCase):
    def test_a_flag_nobody_listed_is_refused(self) -> None:
        with self.assertRaises(Refused):
            sdk_worker.parse(["--dangerously-skip-permissions"])

    def test_the_equals_form_is_refused(self) -> None:
        with self.assertRaises(Refused):
            sdk_worker.parse(["--resume=abc"])

    def test_a_flag_twice_is_refused_unless_it_repeats_by_nature(self) -> None:
        with self.assertRaises(Refused):
            sdk_worker.parse(["--model", "a", "--model", "b"])
        flags, _ = sdk_worker.parse(["--add-dir", "a", "--add-dir", "b"])
        self.assertEqual(flags["--add-dir"], ["a", "b"])

    def test_an_empty_tool_list_is_a_value_not_a_missing_one(self) -> None:
        flags, loose = sdk_worker.parse(["--tools", "", "--strict-mcp-config"])
        self.assertEqual(flags["--tools"], [""])
        self.assertEqual(loose, [])

    def test_one_question_on_the_line_and_no_more(self) -> None:
        _, loose = sdk_worker.parse(["-p", "صمّم لي مينيون"])
        self.assertEqual(loose, ["صمّم لي مينيون"])
        with self.assertRaises(Refused):
            sdk_worker.parse(["one", "two"])

    def test_a_tool_name_with_a_comma_is_refused(self) -> None:
        """The SDK joins tool lists with commas; one name would arrive as two grants."""
        flags, _ = sdk_worker.parse(["--allowedTools", "Bash(a,b)"])
        with self.assertRaises(Refused):
            sdk_worker.options(flags, ".")


class OptionsTest(unittest.TestCase):
    def test_the_system_prompt_is_never_left_empty(self) -> None:
        """None means `--system-prompt ""` to the SDK: a minion without Claude Code's own prompt."""
        made = sdk_worker.options(sdk_worker.parse(["--model", "x"])[0], ".")
        self.assertEqual(made.system_prompt, {"type": "preset", "preset": "claude_code",
                                              "snapshot": False})

    def test_the_note_is_appended_and_rebuilt_every_turn(self) -> None:
        made = sdk_worker.options(sdk_worker.parse(["--append-system-prompt", "قصير"])[0], ".")
        self.assertEqual(made.system_prompt["append"], "قصير")
        self.assertIs(made.system_prompt["snapshot"], False)

    def test_no_setting_sources_is_an_empty_list_not_all_of_them(self) -> None:
        made = sdk_worker.options(sdk_worker.parse(["--setting-sources", ""])[0], ".")
        self.assertEqual(made.setting_sources, [])
        self.assertIsNone(sdk_worker.options({}, ".").setting_sources)


class SdkCommandTest(unittest.TestCase):
    """The installed SDK, asked to build each of our three shapes, holds to exactly what we gave."""

    def test_a_minions_turn(self) -> None:
        isolate_state(self)
        minion = a_minion(add_dirs=[tempfile.gettempdir()], allowed_tools=["Read", "Bash(git:*)"],
                          model="claude-sonnet-5")
        session = bridge.MinionSession(minion, session_id=SESSION)
        with mock.patch.object(claude_code, "find", return_value=list(WORKER)):
            cmd = session._command(None, "جاوب بجملتين")
        built = sdk_command(cmd)
        self.assertIn("--append-system-prompt", built)
        self.assertNotIn("--system-prompt", built)
        self.assertIn(f"--session-id={SESSION}", built)

    def test_a_resumed_turn(self) -> None:
        # The driver, not the bridge: whether a session may resume is the ledger's question
        # (session_origin), and this one is about the flag the SDK writes once it may.
        from types import SimpleNamespace
        session = SimpleNamespace(minion=a_minion(), session_id=SESSION, started=True)
        with mock.patch.object(claude_code, "find", return_value=list(WORKER)):
            built = sdk_command(claude_code.DRIVER.command(session, None))
        self.assertIn(f"--resume={SESSION}", built)

    def test_a_brokered_turn(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            launch = brokered.prepare(SESSION, BROKER, root=Path(root))
            cmd = brokered.build(WORKER, launch, session_id=SESSION, model="claude-sonnet-5",
                                 note="الدور")
            built = sdk_command(cmd)
        self.assertIn("--tools", built)
        self.assertEqual(built[built.index("--tools") + 1], "")
        self.assertIn("--setting-sources=", built)
        self.assertIn("--disable-slash-commands", built)
        self.assertNotIn("--allowedTools", built)

    def test_a_service_call(self) -> None:
        schema = json.dumps({"type": "object", "properties": {"a": {"type": "string"}}})
        cmd = engine_call.command(WORKER, "--model", "claude-sonnet-5", "--output-format", "json",
                                  "--json-schema", schema, "--append-system-prompt", "رتّب", "-p")
        built = sdk_command(cmd)
        self.assertEqual(json.loads(built[built.index("--json-schema") + 1]), json.loads(schema))

    def test_anything_the_sdk_adds_stops_the_launch(self) -> None:
        flags, _ = sdk_worker.parse(["--tools", "", "--model", "m"])
        for widen in ({"permission_mode": "bypassPermissions"}, {"add_dirs": ["C:\\"]},
                      {"system_prompt": None}, {"tools": ["Bash"]}):
            with self.subTest(widen=widen):
                made = sdk_worker.options(flags, ".")
                for key, value in widen.items():
                    setattr(made, key, value)
                transport = sdk_worker._transport_class()(None, made,
                                                          want=sdk_worker.expected(flags),
                                                          out=lambda m: None)
                transport._cli_path = "claude.exe"
                with self.assertRaises(Refused):
                    transport._build_command()

    def test_control_only_sessions_cannot_inherit_account_connectors(self) -> None:
        made = sdk_worker.service_options(".")
        self.assertEqual(made.tools, [])
        self.assertEqual(made.setting_sources, [])
        self.assertEqual(made.mcp_servers, {})
        self.assertIs(made.strict_mcp_config, True)
        self.assertEqual(made.env, {"ENABLE_CLAUDEAI_MCP_SERVERS": "false"})


class OutputTest(unittest.TestCase):
    RESULT = {"type": "result", "subtype": "success", "is_error": False, "result": "تمام",
              "structured_output": {"a": "b"}}

    def run_through(self, mode: str, *messages: dict) -> tuple[str, int]:
        said: list[str] = []
        out = sdk_worker.Output(mode, said.append)
        for message in messages:
            out(message)
        code = out.finish()
        return "".join(said), code

    def test_the_sdks_own_conversation_never_reaches_the_bridge(self) -> None:
        text, _ = self.run_through("stream-json", {"type": "control_response"},
                                   {"type": "system", "subtype": "init"}, self.RESULT)
        kinds = [json.loads(line)["type"] for line in text.splitlines()]
        self.assertEqual(kinds, ["system", "result"])

    def test_a_json_caller_gets_the_result_alone(self) -> None:
        text, code = self.run_through("json", {"type": "assistant"}, self.RESULT)
        self.assertEqual(json.loads(text)["structured_output"], {"a": "b"})
        self.assertEqual(code, 0)

    def test_a_text_caller_gets_the_words(self) -> None:
        text, _ = self.run_through("text", self.RESULT)
        self.assertEqual(text.strip(), "تمام")

    def test_no_result_or_an_error_result_fails_the_exit(self) -> None:
        self.assertEqual(self.run_through("text")[1], 1)
        self.assertEqual(self.run_through("text", {**self.RESULT, "is_error": True})[1], 1)


class TransportSettingTest(unittest.TestCase):
    """drivers.claude.transport -- read from settings, never from this machine's file."""

    def settle(self, told):
        return mock.patch.object(claude_code.app_settings, "section",
                                 return_value={"claude": {"transport": told}} if told else {})

    def test_the_sdk_is_what_nothing_and_nonsense_both_mean(self) -> None:
        # the default is the path the program may ship on, not the older one.
        for told in (None, "", "sdk ", "SDK", "grpc"):
            with self.subTest(told=told), self.settle(told):
                self.assertEqual(claude_code.transport(), "sdk")

    def test_cli_is_still_there_when_asked_for_by_name(self) -> None:
        for told in ("cli", " CLI "):
            with self.subTest(told=told), self.settle(told):
                self.assertEqual(claude_code.transport(), "cli")

    def test_sdk_puts_every_caller_through_the_worker(self) -> None:
        with self.settle("sdk"):
            found = claude_code.find()
        self.assertEqual(found[1:], ["-I", str(claude_code.WORKER)])
        self.assertEqual(Path(found[0]).name.lower(), "python.exe")

    def test_the_worker_prefix_passes_the_brokered_and_service_checks(self) -> None:
        """Both checkers read the engine as a prefix; a three-part one must not trip them."""
        engine_call.command(WORKER, "--model", "m", "-p")
        with tempfile.TemporaryDirectory() as root:
            launch = brokered.prepare(SESSION, BROKER, root=Path(root))
            brokered.build(WORKER, launch, session_id=SESSION)


if __name__ == "__main__":
    unittest.main()
