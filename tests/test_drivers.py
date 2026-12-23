"""Two tools, one panel, and the three ways that could go wrong.

The requirement for the second driver was not "make it
work" -- it was "no conflicts, no breakage". So these tests are mostly about
the seams rather than about the happy path:

  * a minion stays inside its own folder in BOTH tools, and the sandbox is
    never widened by translation
  * the two session id namespaces never mix
  * an unknown driver name answers with Claude instead of refusing to load

Nothing here spawns a CLI or spends a token. The command is a list of strings,
the events are dicts, and `id_for` is a pure function.

Run with: python -m unittest tests.test_drivers
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import drivers                                                  # noqa: E402
from drivers import codex                                       # noqa: E402


class Fake:
    """The two things a driver reads off a session."""

    class Minion:
        def __init__(self, **over):
            self.cwd = str(Path.home())
            self.model = ""
            self.add_dirs = []
            self.allowed_tools = []
            self.__dict__.update(over)

    def __init__(self, started=False, session_id="thread-1", **minion):
        self.minion = self.Minion(**minion)
        self.started = started
        self.session_id = session_id


FAKE_CODEX = r"C:\fake\codex.exe"


class RegistryTest(unittest.TestCase):
    def test_no_name_is_claude(self) -> None:
        self.assertEqual(drivers.get("").name, "claude")
        self.assertEqual(drivers.get(None).name, "claude")

    def test_an_unknown_name_is_rejected(self) -> None:
        for name in ('gemin', 'nonsense'):
            with self.assertRaises(ValueError):
                drivers.get(name)

    def test_the_two_drivers_disagree_about_who_owns_the_session_id(self) -> None:
        self.assertTrue(drivers.get("claude").assigns_session)
        self.assertFalse(drivers.get("codex").assigns_session)


class CodexCommandTest(unittest.TestCase):
    """The command is built the same whether Codex is installed or not: the lookup is faked, so a
    clean machine runs these instead of skipping them."""

    def setUp(self) -> None:
        found = mock.patch.object(codex.shutil, "which", return_value=FAKE_CODEX)
        found.start()
        self.addCleanup(found.stop)

    def build(self, session, prompt="مرحبا", note=None, extra=None):
        return codex.DRIVER.command(session, prompt, note, extra)

    def test_the_command_starts_with_the_tool_that_was_found(self) -> None:
        self.assertEqual(self.build(Fake())[:2], [FAKE_CODEX, "exec"])

    def test_an_npm_shim_is_run_through_cmd(self) -> None:
        with mock.patch.object(codex.shutil, "which", return_value=r"C:\npm\codex.cmd"):
            self.assertEqual(self.build(Fake())[:4], ["cmd", "/c", r"C:\npm\codex.cmd", "exec"])

    def test_no_codex_on_this_machine_is_said_not_guessed(self) -> None:
        with mock.patch.object(codex.shutil, "which", return_value=None):
            self.assertFalse(codex.DRIVER.installed())
            with self.assertRaises(codex.NotFound):
                self.build(Fake())

    def test_a_first_turn_does_not_resume_anything(self) -> None:
        cmd = self.build(Fake())
        self.assertIn("exec", cmd)
        self.assertNotIn("resume", cmd)
        self.assertIn("--json", cmd)
        self.assertEqual(cmd[-1], "مرحبا")

    def test_a_later_turn_resumes_the_id_the_tool_gave_us(self) -> None:
        cmd = self.build(Fake(started=True, session_id="01a082a8-2160"))
        at = cmd.index("resume")
        self.assertEqual(cmd[at + 1], "01a082a8-2160")
        self.assertLess(cmd.index("exec"), at)
        self.assertLess(cmd.index("--sandbox"), at)
        self.assertLess(cmd.index("-C"), at)
        self.assertEqual(cmd[-1], "مرحبا")

    # ---- the rule that must not be loosened by translation --------------

    def test_a_minion_with_nothing_granted_may_only_look(self) -> None:
        cmd = self.build(Fake())
        self.assertEqual(cmd[cmd.index("--sandbox") + 1], "read-only")

    def test_a_granted_tool_lets_it_write_in_its_own_folder_only(self) -> None:
        cmd = self.build(Fake(allowed_tools=["Write"]))
        self.assertEqual(cmd[cmd.index("--sandbox") + 1], "workspace-write")
        self.assertEqual(cmd[cmd.index("-C") + 1], str(Path.home()),
                         "and the folder is its own")

    def test_full_access_is_never_asked_for_by_anything(self) -> None:
        """The one line in the driver that must never be loosened."""
        for session in (Fake(),
                        Fake(allowed_tools=["Write", "Bash"]),
                        Fake(started=True, allowed_tools=["Bash"])):
            cmd = " ".join(self.build(session, extra=["Read"]))
            self.assertNotIn("danger-full-access", cmd)
            self.assertNotIn("--dangerously-bypass", cmd)

    def test_the_model_is_passed_through(self) -> None:
        cmd = self.build(Fake(model="gpt-6-astra"))
        self.assertEqual(cmd[cmd.index("-m") + 1], "gpt-6-astra")

    def test_the_note_is_an_instruction_and_not_a_question(self) -> None:
        """The bug a real turn found, pinned.

        The note was prepended to the prompt, and the minion answered THE NOTE:
        asked what the most important rule in clean code is, with the note
        "answer in Levantine Arabic", it replied and never saw the question. It goes as a
        developer instruction now, and the prompt is the prompt.
        """
        cmd = self.build(Fake(), note="جاوب بالعربي الشامي")
        at = cmd.index("-c")
        self.assertTrue(cmd[at + 1].startswith("developer_instructions="))
        self.assertIn("جاوب بالعربي الشامي", cmd[at + 1])
        self.assertEqual(cmd[-1], "مرحبا", "the prompt is only the prompt")

    def test_no_note_asks_for_no_instruction(self) -> None:
        self.assertNotIn("developer_instructions", " ".join(self.build(Fake())))

    def test_a_note_with_a_quote_in_it_survives_the_parse(self) -> None:
        """The -c value is parsed as TOML first. A note is a sentence, and a
        sentence with a quote in it could parse as something nobody wrote."""
        cmd = self.build(Fake(), note='قول "تمام" وبعدين كمّل')
        value = cmd[cmd.index("-c") + 1].split("=", 1)[1]
        self.assertTrue(value.startswith('"') and value.endswith('"'))
        self.assertIn(chr(92) + '"تمام' + chr(92) + '"', value)


class CodexEventsTest(unittest.TestCase):
    """Captured from a real turn -- codex-cli 0.153.4,."""

    def translate(self, event, session=None):
        return list(codex.DRIVER.translate(event, session or Fake()))

    def test_the_thread_id_is_learned_and_written_down(self) -> None:
        session = Fake(session_id="a-uuid-we-invented")
        out = self.translate({"type": "thread.started",
                              "thread_id": "01a082a8-2160-7341"}, session)
        self.assertEqual(session.session_id, "01a082a8-2160-7341")
        self.assertTrue(session.started)
        self.assertEqual(out[0]["kind"], "ready")

    def test_an_agent_message_is_something_the_minion_said(self) -> None:
        out = self.translate({"type": "item.completed",
                              "item": {"type": "agent_message", "text": "دمشق"}})
        self.assertEqual(out, [{"kind": "text", "text": "دمشق"}])

    def test_an_empty_message_is_not_said_at_all(self) -> None:
        self.assertEqual(self.translate(
            {"type": "item.completed",
             "item": {"type": "agent_message", "text": "  "}}), [])

    def test_any_other_item_is_a_step_it_took(self) -> None:
        """Named by its own type: a driver that only shows the steps it already
        knows about can never show a new one."""
        out = self.translate({"type": "item.completed",
                              "item": {"type": "command_execution",
                                       "command": "ls -la"}})
        self.assertEqual(out[0]["kind"], "tool")
        self.assertEqual(out[0]["tool"], "command_execution")
        self.assertEqual(out[0]["detail"], "ls -la")

    def test_the_turn_reports_what_it_spent(self) -> None:
        out = self.translate({"type": "turn.completed",
                              "usage": {"input_tokens": 14948, "output_tokens": 6}})
        self.assertEqual(out[0]["kind"], "usage")
        self.assertEqual(out[0]["usage"]["input_tokens"], 14948)
        self.assertEqual(out[0]["fields"], ["input_tokens", "output_tokens"])

    def test_a_failed_turn_carries_its_reason(self) -> None:
        out = self.translate({"type": "turn.failed",
                              "error": {"message": "الموديل مش مدعوم"}})
        self.assertEqual(out[0]["kind"], "failed")
        self.assertIn("مش مدعوم", out[0]["message"])

    def test_a_line_it_has_never_seen_is_ignored_rather_than_fatal(self) -> None:
        self.assertEqual(self.translate({"type": "something.new"}), [])


class SessionNamespaceTest(unittest.TestCase):
    """The ids of two tools must never be handed to the wrong one."""

    def setUp(self) -> None:
        from hub import id_for
        self.id_for = id_for

    def test_each_driver_gets_its_own(self) -> None:
        held = {"claude": "uuid-ours", "codex": "01a082-theirs"}
        self.assertEqual(self.id_for(held, "claude"), "uuid-ours")
        self.assertEqual(self.id_for(held, "codex"), "01a082-theirs")

    def test_a_driver_with_no_conversation_yet_starts_one(self) -> None:
        self.assertIsNone(self.id_for({"claude": "uuid-ours"}, "codex"))

    def test_the_old_flat_form_belongs_to_claude(self) -> None:
        """Every id written before the second tool existed came from it."""
        self.assertEqual(self.id_for("uuid-from-before", "claude"), "uuid-from-before")
        self.assertIsNone(self.id_for("uuid-from-before", "codex"))

    def test_nothing_stored_is_not_an_error(self) -> None:
        for held in (None, {}, "", 7, []):
            self.assertIsNone(self.id_for(held, "claude"))
            self.assertIsNone(self.id_for(held, "codex"))


if __name__ == "__main__":
    unittest.main()
