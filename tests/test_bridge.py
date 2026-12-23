"""What the panel actually runs, and what it makes of what comes back.

Written before the driver layer was pulled out of bridge.py, and that is the
whole point of it: it pins the command line and the event translation as they
are TODAY, so a refactor that changes either of them fails here instead of
failing quietly in front of the user three turns later.

Nothing here spawns a CLI, spends a token or needs one installed. The command
is a list of strings and the events are lines of JSON; both are pure.

"Needs one installed" matters: a `setUp` that asks the machine where Claude is makes every
test fail to *set up* on a machine without it -- a red suite that says nothing about the code.
So the engine's whereabouts is one fixed string here. Finding it for real is its own test, in its own class, with the machine mocked
out from under it.

Run with: python -m unittest tests.test_bridge
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import bridge                                                   # noqa: E402
from drivers.claude_code import PANEL_TOOLS                    # noqa: E402


#: The engine, as far as these tests are concerned: a name the command is built around, not a
#: program anybody runs. Absolute, and not a shim, so `through_cmd` reads it the way it reads a
#: real install.
ENGINE = [r"C:\not-a-real-install\claude.exe"]


#: NOT A REAL MINION'S ID, ON PURPOSE. It used to be "beta", and that was fine
#: until a setting started being read per minion id: with the whole family in
#: `brokered`, these pure command-building tests take the broker path and many of them
#: error -- on that machine, because of its settings, with nothing wrong in the code. Same family
#: of fault as setUp asking the machine where Claude is. An id no settings file names
#: keeps this file about the command line, which is what it is for. `test_no_fixture_is_a_real_minion`
#: below is what stops it drifting back.
FIXTURE_ID = "fixture-minion"


def a_minion(**over) -> bridge.Minion:
    made = dict(id=FIXTURE_ID, name="بيتا", emoji="🎯", field="اللغة",
                cwd=".", voice="Kore")
    made.update(over)
    return bridge.Minion(**made)


def isolate_state(test) -> str:
    """Point the session ledger at a directory of this test's own, and return it.

    WHY. `session_origin` writes one row per session under LOCALAPPDATA, and
    `may_resume` reads it. So these tests were both writing to the machine's real ledger and
    passing because of what an earlier run had left there: `abc-123` was already in the ledger, put
    there by a previous suite, and the resume test only passed because of it. On a clean machine --
    a fresh clone, a customer's install, a CI box -- it failed. A test that needs a row writes its
    own, here.
    """
    import tempfile
    from unittest import mock
    root = tempfile.mkdtemp(prefix="mv-test-state-")
    patch = mock.patch.dict("os.environ", {"GROO_STATE": root})
    patch.start()
    test.addCleanup(patch.stop)
    import shutil
    test.addCleanup(lambda: shutil.rmtree(root, ignore_errors=True))
    return root


class CommandTest(unittest.TestCase):
    """The flags, in order, for the two cases there are."""

    def setUp(self) -> None:
        from unittest import mock
        from drivers import claude_code
        isolate_state(self)
        # Importing a hub elsewhere in the suite installs process-wide callbacks. These command-only
        # tests exercise the unhooked driver and must not inherit a previous test class's panel.
        for name in ("gate", "connectors"):
            clean = mock.patch.object(bridge.MinionSession, name, None)
            clean.start()
            self.addCleanup(clean.stop)

        patch = mock.patch.object(claude_code, "find", return_value=list(ENGINE))
        patch.start()
        self.addCleanup(patch.stop)
        self.found = list(ENGINE)

    def test_a_first_turn_opens_a_session_under_our_own_id(self) -> None:
        session = bridge.MinionSession(a_minion(), session_id="abc-123")
        cmd = session._command("مرحبا")
        self.assertEqual(cmd[:len(self.found)], self.found)
        self.assertEqual(cmd[len(self.found):], [
            "-p", "--input-format", "stream-json",
            "--output-format", "stream-json", "--verbose",
            "--include-partial-messages",
            "--session-id", "abc-123",
            # The code wall is off unless a machine turns it on (code_wall.on): every panel tool, the
            # shell too, and no --settings of ours when nothing else asked for one.
            "--tools", *PANEL_TOOLS,
        ])

    def test_a_machine_with_the_wall_up_takes_the_shell_and_carries_the_wall(self) -> None:
        """A machine whose agents run beside code they must not reach."""
        import json
        from unittest import mock
        import code_wall
        with mock.patch.object(code_wall, "on", return_value=True), \
                mock.patch.object(code_wall, "keepers", return_value=frozenset({"keeper"})):
            other = bridge.MinionSession(a_minion(allowed_tools=["Bash", "Read"]), session_id="w1")._command(None)
            keeper = bridge.MinionSession(a_minion(id="keeper", allowed_tools=["Bash", "Read"]),
                                          session_id="w2")._command(None)
            codex = bridge.MinionSession(a_minion(driver="codex"), session_id="w3")
            with self.assertRaises(bridge.BridgeError):
                codex._command(None)
        tools = other[other.index("--tools") + 1:other.index("--allowedTools")]
        self.assertNotIn("Bash", tools)
        self.assertNotIn("PowerShell", tools)
        self.assertEqual(other[other.index("--allowedTools") + 1:other.index("--settings")], ["Read"])
        wall = json.loads(other[other.index("--settings") + 1])
        self.assertTrue(wall["permissions"]["deny"])
        self.assertIn("wall_hook.py", json.dumps(wall["hooks"]))
        self.assertIn("Bash", keeper[keeper.index("--tools") + 1:])

    def test_the_words_never_ride_on_the_command_line(self) -> None:
        """A cold turn once put them there, and cmd cut them at a newline."""
        session = bridge.MinionSession(a_minion(), session_id="x")
        said = "سطر أول\nسطر تاني"
        self.assertEqual(session._command(said), session._command(None))
        self.assertNotIn(said, session._command(said))
        self.assertTrue(session.driver.prompt_on_stdin)
        self.assertIn("سطر تاني", session.driver.stdin(said, "ملاحظة"))

    def test_through_cmd_the_note_is_one_line(self) -> None:
        from unittest import mock
        from drivers import claude_code
        session = bridge.MinionSession(a_minion(), session_id="abc")
        with mock.patch.object(claude_code, "find", return_value=["cmd", "/c", "claude.CMD"]):
            cmd = session._command("هلا", note="اليوم الجمعة\nجاوب باختصار")
        self.assertEqual(cmd[cmd.index("--append-system-prompt") + 1],
                         "اليوم الجمعة جاوب باختصار")
        self.assertFalse(any("\n" in part for part in cmd))
        self.assertIn("--session-id", cmd)
        with mock.patch.object(claude_code, "find", return_value=["claude.exe"]):
            cmd = session._command("هلا", note="اليوم الجمعة\nجاوب باختصار")
        self.assertIn("اليوم الجمعة\nجاوب باختصار", cmd)

    def test_a_later_turn_resumes_the_same_id(self) -> None:
        # The row this session was opened with, written here rather than borrowed from whatever
        # the machine happened to have (see `isolate_state`). Without it `may_resume` says no --
        # correctly -- and the bridge mints a new id instead of resuming.
        import session_origin
        session_origin.note("abc-123", minion=FIXTURE_ID, driver="claude", mode="ordinary")
        session = bridge.MinionSession(a_minion(), session_id="abc-123")
        session.started = True
        self.assertIn("--resume", session._command("كمّل"))
        self.assertNotIn("--session-id", session._command("كمّل"))

    def test_the_words_arrive_on_stdin_when_they_are_not_known_yet(self) -> None:
        """A warm process is the same process, started earlier."""
        cmd = bridge.MinionSession(a_minion(), session_id="x")._command(None)
        self.assertIn("--input-format", cmd)
        self.assertIn("stream-json", cmd)

    def test_the_model_the_note_and_the_tools_are_passed_through(self) -> None:
        session = bridge.MinionSession(
            a_minion(model="claude-opus-5", allowed_tools=["WebSearch"]),
            session_id="x")
        cmd = session._command("هلا", note="سطر النظام", extra_tools=["Read"])
        self.assertEqual(cmd[cmd.index("--model") + 1], "claude-opus-5")
        self.assertEqual(cmd[cmd.index("--append-system-prompt") + 1], "سطر النظام")
        at = cmd.index("--allowedTools")
        self.assertEqual(cmd[at + 1:at + 3], ["WebSearch", "Read"])

    def test_a_tool_is_never_asked_for_twice(self) -> None:
        session = bridge.MinionSession(
            a_minion(allowed_tools=["Read", "Read"]), session_id="x")
        cmd = session._command("هلا", extra_tools=["Read"])
        self.assertEqual(cmd[cmd.index("--allowedTools"):].count("Read"), 1)

    def test_no_tools_means_no_flag_at_all(self) -> None:
        """Empty is the state every minion starts in, and it must not become
        `--allowedTools` with nothing after it."""
        cmd = bridge.MinionSession(a_minion(), session_id="x")._command("هلا")
        self.assertNotIn("--allowedTools", cmd)


if __name__ == "__main__":
    unittest.main()


class FindingTheEngine(unittest.TestCase):
    """Where the engine is, asked of a machine that is mocked out from under the question.

    Kept apart from `CommandTest` on purpose: that class pins the engine to a fixed string so the
    command it builds can be compared, and a test of the lookup itself cannot run under that.
    """

    def test_the_npm_shim_is_skipped_for_the_real_executable(self) -> None:
        """cmd ends an argument at its first newline and drops the rest --
        the two-line note took the session id with it on every turn."""
        import tempfile
        from unittest import mock
        from drivers import claude_code
        with tempfile.TemporaryDirectory() as root:
            shim = Path(root) / "claude.CMD"
            shim.write_text("@ECHO off\n")
            exe = Path(root, "node_modules", "@anthropic-ai", "claude-code", "bin", "claude.exe")
            # The CLI lookup, whatever this machine's own settings.json says: with the Agent SDK
            # turned on, this test would get the SDK worker back -- on that
            # machine only. Same family as the fixture ids above.
            with mock.patch.dict("os.environ", {"CLAUDE_BIN": ""}), \
                 mock.patch.object(claude_code, "transport", return_value="cli"), \
                 mock.patch.object(claude_code, "NATIVE_HOME", Path(root) / "none"), \
                 mock.patch("shutil.which", return_value=str(shim)):
                self.assertEqual(claude_code.find(), ["cmd", "/c", str(shim)])
                exe.parent.mkdir(parents=True)
                exe.write_bytes(b"")
                self.assertEqual(claude_code.find(), [str(exe)])


class FixtureIsolation(unittest.TestCase):
    """The fixture id must not be anybody's real id.

    This file's tests are pure: a command is a list of strings. They stopped being pure the moment
    a per-minion setting existed (`brokered`), because the id in the fixture was a real one and the
    settings file on the machine had something to say about it: tests errored on one
    machine and none of them was about that machine.

    So the rule is not "do not use beta", it is "the fixture id is not in the family", and this
    is the only place that can say so. A machine with no minions.json (a fresh clone, a customer's
    install) has nothing to check and skips.
    """

    def test_no_fixture_is_a_real_minion(self) -> None:
        import json
        registry = Path(__file__).resolve().parent.parent / "minions.json"
        if not registry.exists():
            self.skipTest("no minions.json on this machine")
        family = {str(m.get("id")) for m in json.loads(registry.read_text(encoding="utf-8")).get("minions", [])}
        self.assertNotIn(FIXTURE_ID, family,
                         f"{FIXTURE_ID!r} is a real minion now -- these tests would read his settings")
