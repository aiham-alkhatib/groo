"""Granting a minion what it needs, from a screen instead of from a text editor.

What must hold, and why each one is here rather than assumed:

  - a group is on only when the whole group is held, so a half-edited registry reads as off rather
    than claiming a minion can write when it holds Write and not Edit;
  - a save keeps every tool the screen does not manage -- Alpha holds `Task`, which is nobody's
    checkbox, and a save from this screen must not quietly take it back;
  - a save keeps every folder the screen cannot name, which is how Alpha's two folders on another
    drive survive a screen that only ever offers projects by name;
  - a folder name from the browser becomes a path only if it is already a project. A name is never
    joined to a root and trusted, because a name from a browser is not a name from the disk;
  - and the same folder written two ways is one folder, because the registry holds some of these
    with backslashes and some without.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import powers                                                    # noqa: E402

ALL_READ = ["Read", "Glob", "Grep"]
ALL_WRITE = ["Write", "Edit"]


class PowersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "home"
        self.aside = Path(self.tmp.name) / "aside" / "Archive"
        self.aside.mkdir(parents=True)
        (self.root / powers.PROJECTS / "مشروع أول").mkdir(parents=True)
        (self.root / powers.PROJECTS / "مشروع تاني").mkdir(parents=True)
        # The panel's own corner of the home: a folder, and nobody's project.
        (self.root / ".minions").mkdir()
        patcher = patch.object(powers.vault, "root", return_value=self.root)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)

    def project(self, name):
        return str(self.root / powers.PROJECTS / name)

    def minion(self, tools=(), dirs=(), cwd=""):
        return SimpleNamespace(id="test", name="تجربة", style="", cwd=cwd,
                               allowed_tools=list(tools), add_dirs=list(dirs))

    # ---- reading ----------------------------------------------------------

    def test_projects_are_the_whole_menu(self):
        self.assertEqual(powers.projects(), ["مشروع أول", "مشروع تاني"])

    def test_a_half_held_group_reads_as_off(self):
        held = powers.held(self.minion(tools=["Write"]))
        self.assertFalse(held["tools"]["write"])
        held = powers.held(self.minion(tools=ALL_WRITE))
        self.assertTrue(held["tools"]["write"])

    def test_granted_projects_come_back_by_name(self):
        held = powers.held(self.minion(dirs=[self.project("مشروع تاني")]))
        self.assertEqual(held["folders"], ["مشروع تاني"])
        self.assertEqual(held["outside"], [])

    def test_folders_that_are_not_projects_come_back_by_their_own_name(self):
        # Their own last part, never the path they sit on (a count alone
        # would be the same as hidden, and a hidden folder reads as a missing one).
        held = powers.held(self.minion(dirs=["C:/dev/app", str(self.aside)]))
        self.assertEqual(held["folders"], [])
        self.assertEqual(held["outside"], ["app", "Archive"])

    def test_its_own_folder_is_named_but_not_a_grant(self):
        held = powers.held(self.minion(cwd=str(self.root / powers.PROJECTS / "مشروع أول")))
        self.assertEqual(held["home"], "مشروع أول")
        self.assertFalse(held["home_all"])
        self.assertEqual(held["folders"], [])

    def test_a_minion_whose_folder_is_the_vault_says_so(self):
        # One that works at the top. Its folder is the home itself, which is not a project and has no
        # name on the shelf -- so the screen would have shown it nothing at all.
        held = powers.held(self.minion(cwd=""))
        self.assertEqual(held["home"], "")
        self.assertTrue(held["home_all"])

    # ---- saving -----------------------------------------------------------

    def test_a_save_keeps_what_it_does_not_manage(self):
        # Alpha's case exactly: Task is not a switch, so no switch may take it away.
        after = powers.wanted_tools(["Task", *ALL_WRITE], {"read": True, "write": False})
        self.assertIn("Task", after)
        self.assertNotIn("Write", after)
        self.assertNotIn("Edit", after)
        for tool in ALL_READ:
            self.assertIn(tool, after)

    def test_switching_a_group_off_removes_all_of_it(self):
        after = powers.wanted_tools([*ALL_READ, *ALL_WRITE], {"write": True})
        self.assertEqual(sorted(after), sorted(ALL_WRITE))

    def test_folders_outside_the_projects_survive_a_save(self):
        kept = "C:/dev/app"
        after = powers.wanted_folders([kept, self.project("مشروع أول")], ["مشروع تاني"])
        self.assertIn(kept, after)
        self.assertNotIn(self.project("مشروع أول"), after)
        self.assertIn(self.project("مشروع تاني"), after)

    def test_a_name_that_is_not_a_project_is_dropped(self):
        # The browser sends names. A name becomes a path only by already being on the shelf --
        # never by being joined to the root and hoped about.
        after = powers.wanted_folders([], ["مشروع أول", "..", "Archive", ".minions", "../../windows"])
        self.assertEqual(after, [self.project("مشروع أول")])

    def test_two_spellings_of_one_folder_are_one_folder(self):
        both = self.project("مشروع أول").replace("/", "\\")
        held = powers.held(self.minion(dirs=[both, self.project("مشروع أول")]))
        self.assertEqual(held["folders"], ["مشروع أول"])
        self.assertEqual(held["outside"], [])

    def test_nothing_ticked_means_nothing_granted(self):
        after = powers.wanted_folders([self.project("مشروع أول")], [])
        self.assertEqual(after, [])

    # ---- who it is: name, glyph, colour (after making Sigma) ----

    def test_a_face_comes_back_trimmed_and_one_glyph(self):
        worn = powers.wanted_face({"name": "  سيغما  ", "emoji": "📈 (نمو)", "color": "#F0C85C"})
        self.assertEqual(worn, {"name": "سيغما", "emoji": "📈", "color": "#f0c85c"})

    def test_a_colour_that_is_not_a_colour_is_dropped_not_fatal(self):
        # It lands in a stylesheet, so it is held to six hex digits. And dropping it must not
        # cost the rename that came with it -- losing a name over a bad swatch is the worse bug.
        worn = powers.wanted_face({"name": "سيغما", "color": "red; background: url(x)"})
        self.assertEqual(worn, {"name": "سيغما"})
        for bad in ("#fff", "f0c85c", "rgb(1,2,3)", "#gggggg", ""):
            self.assertNotIn("color", powers.wanted_face({"color": bad}))

    def test_an_empty_field_means_leave_it_not_blank_it(self):
        # The screen sends all three every time. A minion must not lose its name because the
        # box it was read into had not been filled in yet.
        self.assertEqual(powers.wanted_face({"name": "", "emoji": "", "color": ""}), {})
        self.assertEqual(powers.wanted_face({}), {})
        self.assertEqual(powers.wanted_face(None), {})
        self.assertEqual(powers.wanted_face("سيغما"), {})

    def test_a_paragraph_where_a_name_belongs_is_cut(self):
        worn = powers.wanted_face({"name": "ا" * 200})
        self.assertEqual(len(worn["name"]), powers.NAME_MAX)

    def test_the_face_is_read_back_with_the_rest(self):
        who = self.minion()
        who.emoji, who.color = "📈", "#f0c85c"
        held = powers.held(who)
        self.assertEqual(held["emoji"], "📈")
        self.assertEqual(held["color"], "#f0c85c")
        self.assertIn("#5cd6c0", held["colors"])

    def test_the_switches_are_offered_by_key_and_never_by_tool_name(self):
        # What `conceive` is handed to design from, and what the screen draws. A tool name
        # leaving this module would be a tool name something outside it could send back.
        said = powers.groups()
        self.assertEqual([g["key"] for g in said], powers.OFFERED)
        for group in said:
            self.assertEqual(set(group), {"key", "said", "note"})

    def test_the_quiet_set_never_writes_or_runs(self):
        # What a minion gets when nothing designed it. If this ever grows a `run`, a minion
        # made by pressing "بعبّي بإيدي" ("I'll fill it in myself") and typing a name gets a shell on their machine.
        self.assertFalse(powers.QUIET.get("run"))
        self.assertFalse(powers.QUIET.get("write"))
        tools = powers.wanted_tools([], powers.QUIET)
        self.assertNotIn("Bash", tools)
        self.assertNotIn("PowerShell", tools)
        self.assertNotIn("Write", tools)
        self.assertIn("Read", tools)

    # ---- the key that is not on any screen -------------

    def test_running_commands_is_never_offered(self):
        # Three packages is what a customer is given, and running programs on their own
        # machine is not one of them: it comes with the paid plan. A screen that draws it
        # is a screen asking them a question the user has already said the user cannot answer.
        self.assertIn("run", powers.PAID)
        self.assertNotIn("run", powers.OFFERED)
        self.assertNotIn("run", [g["key"] for g in powers.groups()])

    def test_asking_for_a_locked_group_does_not_grant_it(self):
        # However it arrives -- a design call, an old panel, a hand-written body.
        tools = powers.wanted_tools([], {"read": True, "run": True})
        self.assertIn("Read", tools)
        self.assertNotIn("Bash", tools)
        self.assertNotIn("PowerShell", tools)

    def test_a_minion_that_already_runs_commands_keeps_them(self):
        # Alpha holds Bash because the user gave it. Taking `run` off the screen must not
        # take it off Alpha the first time anything about Alpha is saved -- the same
        # rule that has always kept `Task`.
        tools = powers.wanted_tools(["Bash", "PowerShell", "Task", "Read"], {"read": True})
        self.assertIn("Bash", tools)
        self.assertIn("PowerShell", tools)
        self.assertIn("Task", tools)

    # ---- what the engine hands every agent -------------------

    def test_what_every_agent_is_given_is_said_on_its_screen(self):
        # An agent can run commands while "what it can do" does not list them, because
        # Claude Code is handed the shell on every turn and runs a read-only
        # command without asking. The words follow PANEL_TOOLS both ways: a group the engine
        # always holds and the screen does not offer has to be in ALWAYS, and one in ALWAYS
        # has to be something the engine really holds.
        from drivers import claude_code
        engine = set(claude_code.PANEL_TOOLS)
        for key, group in powers.GROUPS.items():
            held_by_engine = set(group["tools"]) <= engine
            if key not in powers.OFFERED:
                self.assertEqual(key in powers.ALWAYS, held_by_engine, key)
        self.assertIn("run", powers.ALWAYS)

    def test_an_agent_with_no_tools_still_reads_as_running_commands(self):
        held = powers.held(self.minion(tools=[]))
        self.assertEqual([g["key"] for g in held["always"]], ["run"])
        for group in held["always"]:
            self.assertEqual(set(group), {"key", "said", "note"})
            self.assertTrue(group["said"] and group["note"])

    def test_saying_it_is_not_granting_it(self):
        # Shown is not given: the list of allowed tools -- what runs without asking -- does
        # not grow because the screen now tells the truth about the shell.
        self.assertNotIn("Bash", powers.wanted_tools([], {"read": True, "run": True}))
        self.assertNotIn("run", powers.OFFERED)

    def test_what_it_holds_is_reported_without_a_shelf_of_projects(self):
        # The system decides this on its own -- so there is nothing for a screen to tick,
        # and `held` offers none.
        held = powers.held(self.minion(tools=["Read"], dirs=[]))
        self.assertNotIn("offered", held)
        self.assertNotIn("run", held["tools"])


if __name__ == "__main__":
    unittest.main()
