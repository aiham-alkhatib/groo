"""A minion is born holding what its description asked for.

WHY THIS FILE EXISTS

If only the user may grant, and `newborn.create` forces `allowed_tools` and `add_dirs` empty no matter
what reaches it, then minions made on the creation page sit in the registry holding nothing at all --
minions that cannot do a single thing, and no screen in the program to change it. A user often does
not know what to choose.

So the design proposes permissions now and the creation page passes them through. That makes this
the most dangerous path in the program, and what is tested here is the danger rather than the
feature:

  - a grant arrives as five switch KEYS, never as tool names. `allowed_tools` in the body is a
    field nothing reads, so a page -- or anything wearing one -- cannot name its own tools;
  - a folder arrives as a project NAME, never as a path, and becomes a path only by already being
    a real project. This is the one that matters: a tool name off the shelf is a dead string, a
    path is a place files are read out of;
  - and nothing designed means the quiet set, which reads and searches but does not write or run.
    "Nobody said" must not be the loudest answer in the room.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import newborn                                                   # noqa: E402
import powers                                                    # noqa: E402


class BornWithPowers(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / newborn.PROJECTS / "الضرائب").mkdir(parents=True)
        (self.root / newborn.PROJECTS / "الدراسة").mkdir(parents=True)
        (self.root / "07 الوكلاء").mkdir(parents=True, exist_ok=True)
        for module in (newborn, powers):
            patcher = patch.object(module.vault, "root", return_value=self.root)
            patcher.start()
            self.addCleanup(patcher.stop)
        # The vault is the temp one, so a stored path is worked out against it too.
        store = patch.object(newborn.vault, "store", side_effect=lambda f: str(f))
        store.start()
        self.addCleanup(store.stop)
        resolve = patch.object(newborn.vault, "resolve", side_effect=lambda s: str(s))
        resolve.start()
        self.addCleanup(resolve.stop)
        walls = patch.object(newborn.walls, "denied", return_value=False)
        walls.start()
        self.addCleanup(walls.stop)

    def made(self, **entry):
        base = {"id": "sigma", "name": "سيغما", "emoji": "📈"}
        base.update(entry)
        return newborn.create(str(self.root), base, {})

    def project(self, name):
        return str(self.root / newborn.PROJECTS / name)

    # ---- what it is given -------------------------------------------------

    def test_the_switches_it_was_designed_with_become_its_tools(self):
        out = self.made(powers={"read": True, "write": True, "run": False, "web": True, "notes": True})
        self.assertIn("Read", out["allowed_tools"])
        self.assertIn("Write", out["allowed_tools"])
        self.assertIn("WebSearch", out["allowed_tools"])
        self.assertNotIn("Bash", out["allowed_tools"])
        self.assertNotIn("PowerShell", out["allowed_tools"])

    def test_running_commands_is_not_given_however_it_is_asked_for(self):
        # The basic switches are enough for a new user; running commands comes with the
        # higher plan. A `run: true` reaching this code is a design call, a stale panel or
        # a hand-written file -- and none of those is a grant.
        out = self.made(powers={"run": True})
        self.assertNotIn("Bash", out["allowed_tools"])
        self.assertNotIn("PowerShell", out["allowed_tools"])

    def test_a_project_it_was_designed_for_becomes_a_real_folder(self):
        out = self.made(folders=["الضرائب"])
        self.assertEqual(out["add_dirs"], [self.project("الضرائب")])

    def test_nothing_designed_means_the_quiet_set_not_nothing(self):
        out = self.made()
        self.assertIn("Read", out["allowed_tools"])
        self.assertIn("WebSearch", out["allowed_tools"])
        self.assertNotIn("Write", out["allowed_tools"])
        self.assertNotIn("Bash", out["allowed_tools"])
        self.assertEqual(out["add_dirs"], [])

    # ---- what it cannot be given -----------------------------------------

    def test_tool_names_in_the_body_are_a_field_nothing_reads(self):
        out = self.made(allowed_tools=["Bash", "PowerShell", "Task"],
                        powers={"read": True})
        self.assertNotIn("Bash", out["allowed_tools"])
        self.assertNotIn("PowerShell", out["allowed_tools"])
        self.assertNotIn("Task", out["allowed_tools"])
        self.assertEqual(sorted(out["allowed_tools"]), sorted(["Read", "Glob", "Grep"]))

    def test_a_path_in_the_body_never_becomes_a_folder(self):
        out = self.made(add_dirs=["C:/", str(Path.home())], folders=[])
        self.assertEqual(out["add_dirs"], [])

    def test_a_folder_name_that_is_not_a_project_is_dropped(self):
        out = self.made(folders=["الضرائب", "..", "C:/Windows",
                                 "../../etc", "مشروع ما بيوجد"])
        self.assertEqual(out["add_dirs"], [self.project("الضرائب")])

    def test_a_switch_it_invented_grants_nothing(self):
        out = self.made(powers={"sudo": True, "everything": True, "run ": True})
        self.assertEqual(out["allowed_tools"], [])

    def test_powers_that_are_not_an_object_fall_back_to_quiet(self):
        for junk in ("كل شي", ["run"], 7):
            out = self.made(powers=junk)
            self.assertNotIn("Bash", out["allowed_tools"])
            self.assertIn("Read", out["allowed_tools"])

    # ---- and what is written down ----------------------------------------

    def test_the_grant_is_on_disk_and_the_inputs_are_not(self):
        # `powers` and `folders` are how a grant is asked for, not what a minion is. A
        # registry that kept them would have two records of the same decision, and the
        # drivers read the other one.
        self.made(powers={"read": True}, folders=["الدراسة"])
        written = json.loads(newborn.vault_file(str(self.root)).read_text(encoding="utf-8"))
        entry = next(m for m in written["minions"] if m["id"] == "sigma")
        self.assertIn("Read", entry["allowed_tools"])
        self.assertEqual(entry["add_dirs"], [self.project("الدراسة")])
        self.assertNotIn("powers", entry)
        self.assertNotIn("folders", entry)

    def test_a_proposal_from_a_file_still_grants_itself_nothing(self):
        # The half of rule 3 that did NOT change. A minion proposed by a JSON file in the
        # vault arrives able to do nothing, because a file that can grant itself tools only
        # has to be written once.
        dressed = newborn._face({"id": "x", "name": "y", "allowed_tools": ["Bash"],
                                 "add_dirs": ["C:/"]}, set(), set(), 0)
        self.assertEqual(dressed["allowed_tools"], [])
        self.assertEqual(dressed["add_dirs"], [])


if __name__ == "__main__":
    unittest.main()
