"""The brokered launch: every way it is supposed to refuse.

These are the checks that run without spending anything -- what the command says, what the two
files say, and what `check_init` does with the engine's first event. What they cannot show is
whether the CLI honours the flags: only a live turn says that, and it costs a call.
"""
import _winapi
import json
import os
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import brokered  # noqa: E402

ENGINE = [r"C:\bin\claude.exe"]
SERVER = [r"C:\bin\python.exe", "broker.py", "--identity", "beta"]
SESSION = "11111111-2222-3333-4444-555555555555"


class BrokeredCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.launch = brokered.prepare(SESSION, SERVER, root=self.root)

    def build(self, **kw):
        return brokered.build(ENGINE, self.launch, session_id=SESSION, **kw)


class Prepare(BrokeredCase):
    def test_folder_is_private_and_holds_both_files(self):
        self.assertEqual(self.launch.folder, self.root / SESSION)
        self.assertTrue(self.launch.mcp_config.is_file())
        self.assertEqual(json.loads(self.launch.settings.read_text(encoding="utf-8")),
                         brokered.settings_for())

    def test_the_settings_grant_the_three_broker_tools_and_nothing_else(self):
        """The live turn of had the tools and no leave to call one: --tools "" is about the
        built-in set, so an MCP tool still needs a permission answer that -p cannot give."""
        settings = json.loads(self.launch.settings.read_text(encoding="utf-8"))
        self.assertEqual(sorted(settings["permissions"]["allow"]), sorted(brokered.TOOLS))
        self.assertEqual(settings["permissions"]["deny"], [])
        self.assertEqual(settings["permissions"]["ask"], [])
        self.assertEqual(list(settings), ["permissions"])   # nothing beside permissions

    def test_leave_may_never_name_a_tool_the_session_is_not_allowed_to_have(self):
        """The one invariant that keeps this grant from becoming --allowedTools by another name."""
        allowed = set(json.loads(
            self.launch.settings.read_text(encoding="utf-8"))["permissions"]["allow"])
        self.assertTrue(allowed <= set(brokered.TOOLS))

    def test_broker_is_the_only_server(self):
        config = json.loads(self.launch.mcp_config.read_text(encoding="utf-8"))
        self.assertEqual(list(config["mcpServers"]), [brokered.SERVER_NAME])
        self.assertEqual(config["mcpServers"]["vault"]["args"], SERVER[1:])

    def test_a_claude_md_above_the_run_folder_refuses_the_launch(self):
        (self.root / "CLAUDE.md").write_text("# rules", encoding="utf-8")
        with self.assertRaises(brokered.Refused):
            brokered.prepare("another-session", SERVER, root=self.root)

    def test_bad_session_id_and_empty_server_refuse(self):
        # "." and ".." used to pass the old character check, and would have written the two files
        # into the folder ABOVE the state folder.
        bad_names = ("", ".", "..", "...", "../escape", "..\\escape", "a/b", "a\\b",
                     ".hidden", "trailing.", "trailing ", "with\nnewline", "with\x00null",
                     "x" * 65, "COM1.")
        for bad in bad_names:
            with self.assertRaises(brokered.Refused, msg=repr(bad)):
                brokered.prepare(bad, SERVER, root=self.root)
        with self.assertRaises(brokered.Refused):
            brokered.prepare("fresh", [], root=self.root)

    def test_a_minted_id_is_a_name_and_nothing_else(self):
        first, second = brokered.new_session_id(), brokered.new_session_id()
        self.assertNotEqual(first, second)
        # And one Claude will start with: `--session-id` takes a dashed UUID and nothing else.
        self.assertEqual(str(uuid.UUID(first)), first)
        launch = brokered.prepare(first, SERVER, root=self.root)
        self.assertEqual(launch.folder.parent, self.root)
        self.assertEqual(launch.folder.name, first)

    def test_the_run_folder_must_be_ours_not_a_folder_we_found(self):
        borrowed = self.root / "borrowed"
        borrowed.mkdir()
        (borrowed / "notes.txt").write_text("somebody else's", encoding="utf-8")
        with self.assertRaises(brokered.Refused):
            brokered.prepare("borrowed", SERVER, root=self.root)
        taken = self.root / "taken"
        taken.write_text("a file, not a folder", encoding="utf-8")
        with self.assertRaises(brokered.Refused):
            brokered.prepare("taken", SERVER, root=self.root)

    def test_preparing_the_same_session_twice_is_allowed(self):
        again = brokered.prepare(SESSION, SERVER, root=self.root)
        self.assertEqual(again.folder, self.launch.folder)

    def test_message_names_no_path(self):
        (self.root / "CLAUDE.md").write_text("# rules", encoding="utf-8")
        with self.assertRaises(brokered.Refused) as caught:
            brokered.prepare("another-session", SERVER, root=self.root)
        self.assertNotIn(str(self.root), str(caught.exception))


class Build(BrokeredCase):
    def test_every_required_flag_is_there(self):
        cmd = self.build()
        for flag, value in brokered.REQUIRED:
            self.assertIn(flag, cmd)
            if value is not None:
                self.assertEqual(cmd[cmd.index(flag) + 1], value)
        self.assertEqual(cmd[cmd.index("--mcp-config") + 1], str(self.launch.mcp_config))
        self.assertEqual(cmd[cmd.index("--settings") + 1], str(self.launch.settings))

    def test_the_words_are_not_in_the_command(self):
        cmd = self.build(note="you are Beta")
        self.assertNotIn("hello", cmd)
        self.assertEqual(cmd[cmd.index("-p") + 1], "--input-format")
        self.assertTrue(brokered.feed("hello").endswith("\n"))

    def test_a_note_with_line_breaks_is_flattened_not_refused(self):
        cmd = self.build(note="line one\nline two")
        self.assertEqual(cmd[cmd.index("--append-system-prompt") + 1], "line one line two")

    def test_first_turn_opens_the_id_and_resume_needs_a_brokered_one(self):
        self.assertEqual(self.build()[-1], SESSION)
        self.assertIn("--session-id", self.build())
        with self.assertRaises(brokered.Refused):
            self.build(resume=True)
        cmd = self.build(resume=True, brokered_sessions={SESSION})
        self.assertIn("--resume", cmd)
        self.assertNotIn("--session-id", cmd)

    def test_the_shim_is_refused_outright(self):
        with self.assertRaises(brokered.Refused):
            brokered.build(["cmd", "/c", "claude.CMD"], self.launch, session_id=SESSION)


class Verify(BrokeredCase):
    def test_a_dropped_flag_stops_the_launch(self):
        for flag, value in brokered.REQUIRED:
            cmd = self.build()
            i = cmd.index(flag)
            del cmd[i:i + (2 if value is not None else 1)]
            with self.assertRaises(brokered.Refused):
                brokered.verify(cmd, self.launch)

    def test_a_widening_flag_stops_the_launch(self):
        for bad in brokered.FORBIDDEN:
            with self.assertRaises(brokered.Refused):
                brokered.verify([*self.build(), bad], self.launch)

    def test_tools_must_be_empty_not_a_list(self):
        cmd = self.build()
        cmd[cmd.index("--tools") + 1] = "Read,Write"
        with self.assertRaises(brokered.Refused):
            brokered.verify(cmd, self.launch)

    def test_a_second_server_added_after_preparing_stops_the_launch(self):
        cmd = self.build()                      # built while the config was still ours alone
        config = json.loads(self.launch.mcp_config.read_text(encoding="utf-8"))
        config["mcpServers"]["extra"] = {"type": "stdio", "command": "x"}
        self.launch.mcp_config.write_text(json.dumps(config), encoding="utf-8")
        with self.assertRaises(brokered.Refused):
            brokered.verify(cmd, self.launch)

    def test_settings_filled_in_later_stop_the_launch(self):
        cmd = self.build()
        self.launch.settings.write_text(json.dumps({"hooks": {"PreToolUse": []}}), encoding="utf-8")
        with self.assertRaises(brokered.Refused):
            brokered.verify(cmd, self.launch)

    def test_a_hook_added_beside_the_leave_stops_the_launch(self):
        """The grant is compared whole, so the file cannot keep its permissions AND grow a hook."""
        cmd = self.build()
        grown = {**brokered.settings_for(), "hooks": {"PreToolUse": []}}
        self.launch.settings.write_text(json.dumps(grown), encoding="utf-8")
        with self.assertRaises(brokered.Refused):
            brokered.verify(cmd, self.launch)

    def test_a_fourth_tool_added_to_the_leave_stops_the_launch(self):
        cmd = self.build()
        wider = json.loads(json.dumps(brokered.settings_for()))
        wider["permissions"]["allow"].append("Bash")
        self.launch.settings.write_text(json.dumps(wider), encoding="utf-8")
        with self.assertRaises(brokered.Refused):
            brokered.verify(cmd, self.launch)

    def test_a_permission_mode_slipped_into_the_settings_stops_the_launch(self):
        """--permission-mode is refused on the command line; the settings file is the other door."""
        cmd = self.build()
        smuggled = json.loads(json.dumps(brokered.settings_for()))
        smuggled["permissions"]["defaultMode"] = "bypassPermissions"
        self.launch.settings.write_text(json.dumps(smuggled), encoding="utf-8")
        with self.assertRaises(brokered.Refused):
            brokered.verify(cmd, self.launch)

    def test_emptied_settings_stop_the_launch_too(self):
        """The old shape. An empty object is no longer ours, and silence is not a pass."""
        cmd = self.build()
        self.launch.settings.write_text("{}", encoding="utf-8")
        with self.assertRaises(brokered.Refused):
            brokered.verify(cmd, self.launch)

    def test_the_command_points_at_this_session_not_another(self):
        other = brokered.prepare("other-session", SERVER, root=self.root)
        cmd = self.build()
        with self.assertRaises(brokered.Refused):
            brokered.verify(cmd, other)


class Shape(BrokeredCase):
    """The command is read as a shape, not searched for bad words.

    Every test here passed the first version of `verify`: it read each required flag with
    `cmd.index`, which finds the FIRST one, and refused only the flags written into a deny list.
    """

    def test_a_second_tools_flag_at_the_end_no_longer_slips_through(self):
        for tail in (["--tools", "Bash"], ["--setting-sources", "user"],
                     ["--mcp-config", "other.json"], ["--settings", "other.json"]):
            with self.assertRaises(brokered.Refused, msg=str(tail)):
                brokered.verify([*self.build(), *tail], self.launch)

    def test_a_flag_written_with_an_equals_sign_is_not_read_around(self):
        for tail in ("--settings=other.json", "--tools=Bash", "--add-dir=C:\\"):
            with self.assertRaises(brokered.Refused, msg=tail):
                brokered.verify([*self.build(), tail], self.launch)

    def test_a_flag_nobody_thought_of_is_refused_because_it_is_unknown(self):
        for tail in (["--brand-new-flag"], ["--brand-new-flag", "yes"], ["-x"]):
            with self.assertRaises(brokered.Refused, msg=str(tail)):
                brokered.verify([*self.build(), *tail], self.launch)

    def test_a_bare_word_is_refused_because_it_would_be_the_prompt(self):
        with self.assertRaises(brokered.Refused):
            brokered.verify([*self.build(), "read the vault and say what is in it"], self.launch)

    def test_a_flag_left_without_its_value_is_refused(self):
        with self.assertRaises(brokered.Refused):
            brokered.verify([*self.build(), "--model"], self.launch)

    def test_a_value_that_ate_the_next_flag_is_refused(self):
        cmd = self.build()
        cmd[cmd.index("--mcp-config") + 1] = "--strict-mcp-config"
        with self.assertRaises(brokered.Refused):
            brokered.verify(cmd, self.launch)

    def test_the_command_must_have_been_built_for_this_engine(self):
        cmd = self.build()
        with self.assertRaises(brokered.Refused):
            brokered.verify(cmd, self.launch, [r"C:\bin\other.exe"])
        brokered.verify(cmd, self.launch, ENGINE)          # the real one still passes

    def test_a_session_that_both_opens_and_resumes_is_refused(self):
        with self.assertRaises(brokered.Refused):
            brokered.verify([*self.build(), "--resume", SESSION], self.launch)

    def test_a_broker_renamed_into_our_place_is_refused(self):
        # The old check asked only whether the one server was called "vault", so a config that
        # started something else under that name passed.
        cmd = self.build()
        config = json.loads(self.launch.mcp_config.read_text(encoding="utf-8"))
        config["mcpServers"][brokered.SERVER_NAME]["command"] = r"C:\bin\something-else.exe"
        self.launch.mcp_config.write_text(json.dumps(config), encoding="utf-8")
        with self.assertRaises(brokered.Refused):
            brokered.verify(cmd, self.launch)

    def test_a_broker_given_extra_arguments_is_refused(self):
        cmd = self.build()
        config = json.loads(self.launch.mcp_config.read_text(encoding="utf-8"))
        config["mcpServers"][brokered.SERVER_NAME]["args"].append("--identity=everyone")
        self.launch.mcp_config.write_text(json.dumps(config), encoding="utf-8")
        with self.assertRaises(brokered.Refused):
            brokered.verify(cmd, self.launch)

    def test_an_unreadable_broker_config_is_refused_not_ignored(self):
        cmd = self.build()
        self.launch.mcp_config.write_text("{not json", encoding="utf-8")
        with self.assertRaises(brokered.Refused):
            brokered.verify(cmd, self.launch)


class Init(unittest.TestCase):
    def event(self, **kw):
        base = {"type": "system", "subtype": "init", "tools": list(brokered.TOOLS),
                "mcp_servers": [{"name": "vault"}]}
        return {**base, **kw}

    def test_the_three_tools_pass(self):
        brokered.check_init(self.event())

    def test_one_extra_tool_stops_the_turn(self):
        with self.assertRaises(brokered.Refused) as caught:
            brokered.check_init(self.event(tools=[*brokered.TOOLS, "Bash"]))
        self.assertIn("Bash", str(caught.exception))

    def test_a_missing_tool_stops_the_turn(self):
        with self.assertRaises(brokered.Refused):
            brokered.check_init(self.event(tools=list(brokered.TOOLS[:2])))

    def test_a_second_server_stops_the_turn(self):
        with self.assertRaises(brokered.Refused):
            brokered.check_init(self.event(mcp_servers=[{"name": "vault"}, {"name": "gmail"}]))

    def test_the_engines_own_plugins_pass(self):
        # The shape measured live: empty skills and commands, two built-in plugins.
        brokered.check_init(self.event(skills=[], slash_commands=[], plugins=[
            {"name": "agents-md", "path": "builtin", "source": "agents-md@builtin"},
            {"name": "telemetry", "path": "builtin", "source": "telemetry@builtin"}]))

    def test_a_discovered_skill_or_command_stops_the_turn(self):
        for field in ("skills", "slash_commands"):
            with self.assertRaises(brokered.Refused) as caught:
                brokered.check_init(self.event(**{field: ["impeccable"]}))
            self.assertIn(field, str(caught.exception))

    def test_a_users_plugin_stops_the_turn(self):
        for plugin in ({"name": "impeccable", "path": "C:/x/plugins/impeccable"},
                       {"name": "agents-md", "path": "C:/x/plugins/agents-md"},   # a lookalike
                       {"name": "new-thing", "path": "builtin"},                  # an unseen builtin
                       "impeccable"):
            with self.assertRaises(brokered.Refused):
                brokered.check_init(self.event(plugins=[plugin]))

    def test_anything_but_init_first_stops_the_turn(self):
        for event in ({"type": "assistant"}, {"type": "system", "subtype": "task_summary"}):
            with self.assertRaises(brokered.Refused):
                brokered.check_init(event)


class Environment(unittest.TestCase):
    """Step 2, the side doors. The command was checked to the letter and the environment was not
    looked at at all -- while the bundle reads 698 names, auth and config directories among them."""

    #: What a machine might have set that must not reach a brokered session. Every one of these is
    #: a name the installed CLI reads (2.1.207, read out of the bundle).
    DANGEROUS = {
        "ANTHROPIC_BASE_URL": "https://not-anthropic.example",
        "ANTHROPIC_API_KEY": "sk-should-never-be-inherited",
        "ANTHROPIC_AUTH_TOKEN": "nope",
        "CLAUDE_CONFIG_DIR": r"C:\somewhere\else",
        "CLAUDE_MEMORY_STORES": r"C:\their\vault",
        "CLAUDE_ENV_FILE": r"C:\more\env",
        "CLAUDE_CODE_EXTRA_BODY": '{"x":1}',
        "CLAUDE_CODE_ADDITIONAL_DIRECTORIES_CLAUDE_MD": "1",
    }

    def test_the_cloud_connectors_stay_out(self):
        self.assertEqual(brokered.env()["ENABLE_CLAUDEAI_MCP_SERVERS"], "false")

    def test_nothing_dangerous_is_inherited(self):
        built = brokered.env({**self.DANGEROUS, "PATH": "p", "USERPROFILE": "u"})
        for name in self.DANGEROUS:
            self.assertNotIn(name, built, f"{name} reached a brokered session")

    def test_what_auth_and_windows_need_is_kept(self):
        built = brokered.env({"PATH": "p", "USERPROFILE": "u", "APPDATA": "a", "SystemRoot": "s"})
        self.assertEqual(built["PATH"], "p")
        self.assertEqual(built["USERPROFILE"], "u")
        self.assertEqual(built["APPDATA"], "a")

    def test_the_narrowing_switches_are_imposed_whatever_the_machine_says(self):
        """These three are why --bare is not needed: same narrowing, and auth is untouched."""
        built = brokered.env({"CLAUDE_CODE_DISABLE_AUTO_MEMORY": "0",
                              "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "0",
                              "CLAUDE_CODE_DISABLE_GIT_INSTRUCTIONS": "0"})
        self.assertEqual(built["CLAUDE_CODE_DISABLE_AUTO_MEMORY"], "1")
        self.assertEqual(built["CLAUDE_CODE_DISABLE_CLAUDE_MDS"], "1")
        self.assertEqual(built["CLAUDE_CODE_DISABLE_GIT_INSTRUCTIONS"], "1")

    def test_check_env_refuses_an_environment_spread_over_the_machines(self):
        """The habit this exists against: env={**os.environ, **brokered.env()}."""
        with self.assertRaises(brokered.Refused):
            brokered.check_env({**self.DANGEROUS, **brokered.env()})

    def test_check_env_refuses_a_switch_turned_back_off(self):
        loosened = {**brokered.env(), "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "0"}
        with self.assertRaises(brokered.Refused):
            brokered.check_env(loosened)

    def test_check_env_accepts_what_env_builds(self):
        brokered.check_env(brokered.env())      # must not raise


class InstructionFiles(BrokeredCase):
    """The CLI joins the working directory with CLAUDE.md AND with.claude/CLAUDE.md, so one name
    was never enough. The env switch should stop all of them; a refusal does not depend on it."""

    def test_every_instruction_file_name_above_the_run_folder_refuses_the_launch(self):
        for name in brokered.INSTRUCTIONS:
            with self.subTest(name=name):
                found = self.root / name
                found.parent.mkdir(parents=True, exist_ok=True)
                found.write_text("# rules", encoding="utf-8")
                try:
                    with self.assertRaises(brokered.Refused):
                        brokered.prepare("another-session", SERVER, root=self.root)
                finally:
                    found.unlink()


if __name__ == "__main__":
    unittest.main()


class Links(BrokeredCase):
    """A junction or a second name in place of one of the session's own files.

    WHY THIS CLASS EXISTS (answer 5): the broker's guard decides on an open handle,
    but these three files -- the broker config, the settings and the policy -- are written and
    read BY PATH: by `prepare`, by `verify`, and then by the CLI itself. So the question is not
    "does the guard follow links" but "is the file we checked the file that gets read".

    WHAT IS STILL OPEN, and is not claimed closed by anything here: the gap in time. A swap made
    after `verify` and before the CLI opens the file is not caught by a check that runs earlier.
    These tests measure the classes that CAN be refused -- a link standing in for a file, and a
    file that has a second name -- and nothing more.
    """

    def junction(self, link: Path, target: Path) -> None:
        _winapi.CreateJunction(str(target), str(link))

    def test_a_junction_in_place_of_the_run_folder_is_refused(self):
        elsewhere = self.root / "elsewhere"
        elsewhere.mkdir()
        other = "22222222-3333-4444-5555-666666666666"
        self.junction(self.root / other, elsewhere)
        with self.assertRaises(brokered.Refused):
            brokered.prepare(other, SERVER, root=self.root)

    def test_a_junction_pointing_at_another_session_folder_is_refused(self):
        """The one a resolve-and-compare check would have let through if the names matched."""
        other = "33333333-4444-5555-6666-777777777777"
        self.junction(self.root / other, self.launch.folder)
        with self.assertRaises(brokered.Refused):
            brokered.prepare(other, SERVER, root=self.root)

    def test_a_junction_is_refused_even_when_it_holds_our_own_files(self):
        """A junction whose target looks exactly like a run folder of ours is still a junction."""
        other = "44444444-5555-6666-7777-888888888888"
        twin = self.root / "twin"
        twin.mkdir()
        for name in brokered.OUR_FILES:
            if (self.launch.folder / name).is_file():
                (twin / name).write_bytes((self.launch.folder / name).read_bytes())
        self.junction(self.root / other, twin)
        with self.assertRaises(brokered.Refused):
            brokered.prepare(other, SERVER, root=self.root)

    def test_a_boot_file_replaced_by_a_second_name_for_another_file_is_refused(self):
        """Same bytes, so every content check passes -- and it is still not our file.

        A hard link needs no privilege on Windows, which is why this is the case that had to be
        closed rather than noted.
        """
        cmd = self.build()
        brokered.verify(cmd, self.launch)                       # green before the swap
        theirs = self.root / "theirs.json"
        theirs.write_bytes(self.launch.settings.read_bytes())   # identical bytes
        self.launch.settings.unlink()
        os.link(theirs, self.launch.settings)
        with self.assertRaises(brokered.Refused):
            brokered.verify(cmd, self.launch)

    def test_a_second_name_made_for_a_boot_file_is_refused(self):
        cmd = self.build()
        os.link(self.launch.mcp_config, self.root / "copy.json")
        with self.assertRaises(brokered.Refused):
            brokered.verify(cmd, self.launch)

    def test_preparing_again_over_a_linked_policy_is_refused_before_it_is_read(self):
        """The policy is what the identity check reads -- so the file is checked before it is read.

        Prepared with a policy, then the file swapped for a second name holding identical bytes:
        the content comparison in `_check_not_rebound` is satisfied, and it is still not our file.
        """
        policy = {"agents": {"beta": {"root": str(self.root)}}}
        one = "55555555-6666-7777-8888-999999999999"
        made = brokered.prepare(one, SERVER, root=self.root, policy=policy)
        brokered.prepare(one, SERVER, root=self.root, policy=policy)      # ordinary, allowed
        theirs = self.root / "policy-theirs.json"
        theirs.write_bytes(made.policy.read_bytes())                      # identical bytes
        made.policy.unlink()
        os.link(theirs, made.policy)
        with self.assertRaises(brokered.Refused):
            brokered.prepare(one, SERVER, root=self.root, policy=policy)

    def test_a_folder_of_ours_with_real_files_still_prepares(self):
        """The refusals above must not have made an ordinary second prepare impossible."""
        again = brokered.prepare(SESSION, SERVER, root=self.root)
        self.assertEqual(again.folder, self.launch.folder)
        brokered.verify(brokered.build(ENGINE, again, session_id=SESSION), again)
