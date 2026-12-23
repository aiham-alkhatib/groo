"""A watched Codex session: what the command may be, and what an event may say.

Nothing here spawns Codex, spends a token or needs it installed. The command is a list of strings
and the events are dicts; both are pure. The one thing that touches disk is `brokered.prepare`,
which writes the session's own folder under a temporary root.

WHAT THESE TESTS ARE DEFENDING. Codex has no `--tools ""`, so this mode cannot promise
what Claude's does. Two things follow, and both are tested here rather than left to a comment:

  * The command is the whole of the prevention. Every flag, every disabled feature and every config
    override is pinned, and anything else refuses the launch BEFORE a process exists.
  * The mode is called "watched", not "brokered", everywhere it is written down. A test asserts the
    word itself, because the day it quietly becomes "brokered" is the day the panel starts
    promising an isolation nobody measured.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import brokered                                                  # noqa: E402
import brokered_codex as bc                                      # noqa: E402
from brokered import Refused                                     # noqa: E402

#: The engine, as far as these tests are concerned: a name the command is built around.
ENGINE = [r"C:\not-a-real-install\codex.exe"]


class WatchedCommand(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="watched-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.root, ignore_errors=True))
        self.policy = {"agent": "alef", "folder": str(self.root / "vault")}
        self.launch = brokered.prepare("alpha", [sys.executable, "broker.py"],
                                       root=self.root, policy=self.policy)

    def build(self, **over):
        kwargs = dict(session_id="alpha", model=None, resume=False)
        kwargs.update(over)
        return bc.build(list(ENGINE), self.launch, **kwargs)

    # ---- the name -------------------------------------------------------

    def test_the_mode_is_not_called_brokered(self) -> None:
        """The whole point of the separate word. Claude removes its tools; Codex does not, and a
        panel that calls both "brokered" is promising something that was never measured."""
        self.assertEqual("watched", bc.MODE)
        self.assertNotEqual("brokered", bc.MODE)

    # ---- the shape ------------------------------------------------------

    def test_the_words_go_on_stdin_and_never_on_the_command_line(self) -> None:
        cmd = self.build()
        self.assertEqual("-", cmd[-1])
        self.assertNotIn("a question", cmd)
        with self.assertRaises(Refused):
            bc.verify([*cmd[:-1], "a question", "-"], self.launch, ENGINE, "alpha")

    def test_every_feature_that_hands_codex_a_way_out_is_disabled(self) -> None:
        cmd = self.build()
        disabled = {cmd[i + 1] for i, a in enumerate(cmd[:-1]) if a == "--disable"}
        self.assertEqual(set(bc.OFF), disabled)
        self.assertIn("shell_tool", disabled)
        self.assertIn("browser_use", disabled)

    def test_one_feature_left_on_refuses_the_launch(self) -> None:
        cmd = self.build()
        at = cmd.index("shell_tool")
        del cmd[at - 1:at + 1]
        with self.assertRaises(Refused):
            bc.verify(cmd, self.launch, ENGINE, "alpha")

    def test_the_sandbox_cannot_be_widened(self) -> None:
        cmd = self.build()
        self.assertEqual("read-only", cmd[cmd.index("--sandbox") + 1])
        for wider in ("workspace-write", "danger-full-access"):
            spoiled = list(cmd)
            spoiled[spoiled.index("read-only")] = wider
            with self.assertRaises(Refused):
                bc.verify(spoiled, self.launch, ENGINE, "alpha")

    def test_the_session_starts_in_its_own_folder(self) -> None:
        cmd = self.build()
        self.assertEqual(str(self.launch.cwd), cmd[cmd.index("-C") + 1])
        spoiled = list(cmd)
        spoiled[spoiled.index("-C") + 1] = str(self.root)
        with self.assertRaises(Refused):
            bc.verify(spoiled, self.launch, ENGINE, "alpha")

    def test_every_widening_flag_is_refused(self) -> None:
        for bad in bc.FORBIDDEN:
            with self.subTest(flag=bad), self.assertRaises(Refused):
                bc.verify([*self.build()[:-1], bad, "-"], self.launch, ENGINE, "alpha")

    def test_no_argument_may_carry_a_line_break(self) -> None:
        """cmd ends an argument at its first newline and drops the rest -- measured with Claude,
        and the reason the note never rides on this command line."""
        with self.assertRaises(Refused):
            bc.verify([*self.build()[:-1], "a\nb", "-"], self.launch, ENGINE, "alpha")

    def test_an_unknown_option_is_refused_rather_than_ignored(self) -> None:
        cmd = self.build()
        with self.assertRaises(Refused):
            bc.verify([*cmd[:-1], "--profile", "mine", "-"], self.launch, ENGINE, "alpha")

    def test_the_broker_is_the_only_tool_server_and_only_its_three_tools(self) -> None:
        cmd = self.build()
        configs = dict(a.split("=", 1) for a in cmd if a.startswith("mcp_servers.") or "=" in a)
        tools = configs.get("mcp_servers.vault.enabled_tools", "")
        for name in brokered.TOOL_NAMES:
            self.assertIn(name, tools)
        self.assertIn("mcp_servers.vault.required=true", cmd)
        self.assertIn("web_search='disabled'", cmd)
        self.assertIn("agents.enabled=false", cmd)

    def test_a_changed_config_override_is_refused(self) -> None:
        cmd = self.build()
        at = cmd.index("web_search='disabled'")
        spoiled = list(cmd)
        spoiled[at] = "web_search='enabled'"
        with self.assertRaises(Refused):
            bc.verify(spoiled, self.launch, ENGINE, "alpha")

    def test_an_extra_config_override_is_refused(self) -> None:
        # The example was model_reasoning_effort, when the thinking level became
        # the one override a caller picks (EFFORT_KEY, a word from a closed list -- tests/test_effort).
        # Every other key is still refused, which is what this test is for.
        with self.assertRaises(Refused):
            bc.verify([*self.build()[:-1], "-c", "model_verbosity='high'", "-"],
                      self.launch, ENGINE, "alpha")

    def test_a_session_without_a_policy_file_is_refused(self) -> None:
        bare = brokered.prepare("beta", [sys.executable, "broker.py"], root=self.root)
        with self.assertRaises(Refused):
            bc.build(list(ENGINE), bare, session_id="beta")

    def test_the_note_never_reaches_the_command_line(self) -> None:
        """Codex has no --append-system-prompt, and every alternative writes the role's rules
        somewhere the session could have written them. They go with the words instead."""
        cmd = self.build(note="اليوم الجمعة")
        self.assertNotIn("اليوم الجمعة", cmd)
        self.assertNotIn("--append-system-prompt", cmd)

    # ---- resume ---------------------------------------------------------

    def test_only_a_session_this_mode_opened_may_be_resumed(self) -> None:
        with self.assertRaises(Refused):
            self.build(resume=True, brokered_sessions=frozenset())

    def test_a_resume_uses_codexs_own_thread_id_and_never_ours(self) -> None:
        """Codex mints the conversation's id; ours names the folder. Mixing them would resume a
        conversation Codex never minted (found before the first live call)."""
        thread = "01a082a8-2160-7341-9f3f-a201af36de93"
        bc.remember_thread(self.launch, thread)
        self.assertEqual(thread, bc.thread_for(self.launch))
        cmd = self.build(resume=True, brokered_sessions={"alpha"})
        self.assertEqual(["resume", thread, "-"], cmd[-3:])
        self.assertNotIn("alpha", cmd[-3:])
        # Ours still names the folder the command points at.
        self.assertEqual(str(self.launch.cwd), cmd[cmd.index("-C") + 1])

    def test_a_resume_without_a_known_thread_refuses_rather_than_starting_fresh(self) -> None:
        """The ledger says it may resume and the folder does not know the conversation. Starting
        fresh while saying "resume" would lose the turn silently."""
        with self.assertRaises(Refused):
            self.build(resume=True, brokered_sessions={"alpha"})

    def test_only_a_real_thread_id_is_written_down(self) -> None:
        for bad in ("", "../escape", "a b", "x" * 200, "not a uuid at all"):
            with self.subTest(thread=bad), self.assertRaises(Refused):
                bc.remember_thread(self.launch, bad)

    # ---- the environment ------------------------------------------------

    def test_the_environment_is_an_allow_list_not_a_patch(self) -> None:
        made = bc.env({"PATH": "p", "SystemRoot": "s", "OPENAI_BASE_URL": "elsewhere",
                       "OPENAI_API_KEY": "secret"})
        self.assertEqual({"PATH": "p", "SystemRoot": "s"}, made)

    def test_a_wider_environment_is_refused(self) -> None:
        bc.check_env(bc.env({"PATH": "p"}))            # the locked one passes
        with self.assertRaises(Refused):
            bc.check_env({"PATH": "p", "OPENAI_BASE_URL": "elsewhere"})


class TheBrokerCommandIsTheOneThatWasPrepared(unittest.TestCase):
    """The config must point at the broker command `broker_policy` built, argument for argument.

    WHY THIS TEST EXISTS (and it cost a live run). `brokered_codex` used to assemble
    the broker's arguments itself -- the broker's path, `--policy`, and `--identity <session id>`.
    That last one is wrong: the identity is the AGENT's name, read out of the policy by
    `broker_policy.command`, whose docstring says "assembled here so no caller ever types an
    identity". Every existing test passed, because they all call `brokered.prepare` directly with a
    bare program, and a bare program is what the hand-built version happened to reproduce.

    So this test goes through `broker_policy.session_for`, the way production does, and compares.
    """

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="prepared-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.root, ignore_errors=True))
        self.vault = self.root / "vault"
        (self.vault / "alef").mkdir(parents=True)

    def test_the_config_carries_the_prepared_command_not_one_we_invented(self) -> None:
        import broker_policy
        registry = {"minions": [{"id": "alef", "cwd": str(self.vault / "alef")}]}
        launch = broker_policy.session_for(registry, "alef", "alpha",
                                           [sys.executable, "broker.py"], root=self.root)
        cmd = bc.build(list(ENGINE), launch, session_id="alpha")
        configs = {a.split("=", 1)[0]: a.split("=", 1)[1]
                   for a in cmd if "=" in a and a.startswith("mcp_servers.")}
        import tomllib
        command = tomllib.loads("v=" + configs["mcp_servers.vault.command"])["v"]
        args = tomllib.loads("v=" + configs["mcp_servers.vault.args"])["v"]
        self.assertEqual(str(launch.server[0]), command)
        self.assertEqual([str(a) for a in launch.server[1:]], args)
        # The identity the broker is started with is the AGENT, never the session.
        self.assertIn("--identity", args)
        self.assertEqual("alef", args[args.index("--identity") + 1])
        self.assertNotIn("alpha", args)


class FeatureNamesAreReal(unittest.TestCase):
    """Every name in `OFF` must be a name the installed CLI actually knows.

    WHY THIS TEST EXISTS (measured). `--disable <name>` does not validate the name:
    `--disable no_such_feature_xyz` was accepted with exit 0, while an invented FLAG was refused
    with exit 2. So a feature OpenAI renames does not break the launch -- the switch just stops
    doing anything, silently, and the session gets that hand back. No check inside the command can
    see it. This asks the CLI itself.

    Skips when Codex is not installed: a machine without it has nothing to compare against, and a
    red suite that only means "not installed here" is a suite nobody reads.
    """

    def test_no_switch_in_off_is_a_name_codex_does_not_know(self) -> None:
        known = bc.installed_features()
        if not known:
            self.skipTest("Codex is not installed here, or could not be asked")
        self.assertGreater(len(known), 50, "the feature list did not parse as expected")
        self.assertEqual([], bc.unknown_features(known),
                         "these switches name features Codex does not know -- they disable nothing")


class FeaturesAreReviewed(unittest.TestCase):
    """A new Codex release is read before it is trusted.

    `OFF` shuts what was a hand on the day it was written. A release that adds a stable, on-by-default
    feature adds it to every watched session without a word -- 0.159.0 had eleven such since 0.153.4.
    So every stable or default-on feature must be named, in `OFF` or in `KEPT` with its reason.
    """

    def test_the_rows_are_read_as_the_cli_writes_them(self) -> None:
        text = ("shell_tool                  stable             true\n"
                "context_management          under development  false\n"
                "item_ids                    removed            true\n"
                "guardianv2.thread_context   removed            false\n"
                "junk\n")
        self.assertEqual(bc.parse_rows(text), [("shell_tool", "stable", True),
                                               ("context_management", "under development", False),
                                               ("item_ids", "removed", True),
                                               ("guardianv2.thread_context", "removed", False)])

    def test_a_new_hand_is_caught_and_a_gone_one_is_not(self) -> None:
        rows = [("shell_tool", "stable", True), ("fast_mode", "stable", True),
                ("brand_new_hand", "stable", True), ("quiet_new", "stable", False),
                ("trial", "under development", True), ("item_ids", "removed", True),
                ("old", "deprecated", True), ("idea", "under development", False)]
        self.assertEqual(bc.unreviewed(rows), ["brand_new_hand", "quiet_new", "trial"])

    def test_nothing_is_both_off_and_kept(self) -> None:
        self.assertEqual(set(), set(bc.OFF) & set(bc.KEPT))

    def test_the_installed_cli_has_nothing_unreviewed(self) -> None:
        rows = bc.feature_rows()
        if not rows:
            self.skipTest("Codex is not installed here, or could not be asked")
        self.assertEqual([], bc.unreviewed(rows),
                         "a Codex release added these -- read each and put it in OFF or KEPT")


class WatchedEvents(unittest.TestCase):
    """The tripwire. It reads what already happened -- it does not prevent it."""

    def call(self, **over):
        item = {"type": "mcp_tool_call", "server": "vault", "tool": "read_file",
                "arguments": {"path": "notes.md"}}
        item.update(over)
        return {"type": "item.completed", "item": item}

    def test_the_brokers_own_tools_pass(self) -> None:
        bc.check_event(self.call())
        bc.check_event(self.call(tool="list_files", arguments={}))
        bc.check_event(self.call(tool="write_file", arguments={"path": "a.md", "content": "x"}))

    def test_anything_that_is_not_an_item_is_not_this_checks_business(self) -> None:
        bc.check_event({"type": "turn.started"})
        bc.check_event({"type": "thread.started", "thread_id": "x"})

    def test_a_native_tool_stops_the_turn(self) -> None:
        """apply_patch is the one that cannot be turned off -- this is the whole reason for the
        tripwire, and the reason the mode is not called locked."""
        for tool in ("apply_patch", "shell", "update_plan"):
            with self.subTest(tool=tool), self.assertRaises(Refused):
                bc.check_event(self.call(tool=tool))

    def test_another_server_stops_the_turn(self) -> None:
        with self.assertRaises(Refused):
            bc.check_event(self.call(server="somewhere-else"))

    def test_an_unknown_item_kind_stops_the_turn(self) -> None:
        with self.assertRaises(Refused):
            bc.check_event({"type": "item.completed", "item": {"type": "command_execution"}})

    def test_broker_arguments_are_shaped(self) -> None:
        for args in ({"path": "a.md", "extra": "x"}, {}, {"path": 5},
                     {"path": "a.md", "content": "x"}):
            with self.subTest(args=args), self.assertRaises(Refused):
                bc.check_event(self.call(arguments=args))

    def test_the_resource_readers_may_only_reach_the_broker(self) -> None:
        bc.check_event(self.call(tool="read_mcp_resource", server="vault",
                                 arguments={"server": "vault", "uri": "file://x"}))
        bc.check_event(self.call(tool="list_mcp_resources", server="codex", arguments={}))
        for bad in ({"server": "other", "uri": "file://x"}, {"uri": "file://x"}):
            with self.subTest(args=bad), self.assertRaises(Refused):
                bc.check_event(self.call(tool="read_mcp_resource", server="vault", arguments=bad))
        with self.assertRaises(Refused):
            bc.check_event(self.call(tool="list_mcp_resources", server="other", arguments={}))

    def test_a_malformed_event_stops_the_turn(self) -> None:
        for event in (None, {}, {"type": 5}, {"type": "item.completed"},
                      {"type": "item.completed", "item": "text"}):
            with self.subTest(event=event), self.assertRaises(Refused):
                bc.check_event(event)


if __name__ == "__main__":
    unittest.main()
