"""The broker's parity tools: edit_file, search_files, update_tasks.

The panel is to match Claude Code and Codex, and the way there was chosen as tools inside the broker
so the lock stays whole. So every case here is two questions: does the tool do its job, and does it
reach nothing a read_file of the same name would not. Dummy files only, the same fixture as
test_broker.py.

Run with: python -m unittest tests.test_broker_parity
"""
from __future__ import annotations

import _winapi
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import broker as broker_mod  # noqa: E402
import broker_fixture as fixture  # noqa: E402
import brokered  # noqa: E402
import brokered_codex  # noqa: E402
from broker_guard import Refused  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="broker-parity-"))
        self.fx = fixture.build(self.tmp)
        self.alpha = self.fx["vault"] / "agents" / "alpha"
        self.beta = self.fx["vault"] / "agents" / "beta"
        self.b = broker_mod.Broker(str(self.fx["policy"]), "alpha")

    def tearDown(self):
        for p in self.alpha.rglob("*"):
            if os.path.isjunction(p):
                os.rmdir(p)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def call(self, name, **args):
        return self.b.call(name, args)


class Edit(Base):
    def test_one_occurrence_is_replaced(self):
        (self.alpha / "plan.md").write_text("alpha\nbeta\ngamma\n", encoding="utf-8")
        text, err = self.call("edit_file", path="plan.md", old_string="beta", new_string="BETA")
        self.assertFalse(err, text)
        self.assertEqual((self.alpha / "plan.md").read_text(encoding="utf-8"), "alpha\nBETA\ngamma\n")

    def test_two_occurrences_are_refused_unless_replace_all(self):
        (self.alpha / "plan.md").write_text("x x", encoding="utf-8")
        text, err = self.call("edit_file", path="plan.md", old_string="x", new_string="y")
        self.assertTrue(err)
        self.assertIn("2 times", text)
        self.assertEqual((self.alpha / "plan.md").read_text(encoding="utf-8"), "x x")
        _, err = self.call("edit_file", path="plan.md", old_string="x", new_string="y", replace_all=True)
        self.assertFalse(err)
        self.assertEqual((self.alpha / "plan.md").read_text(encoding="utf-8"), "y y")

    def test_a_miss_changes_nothing(self):
        (self.alpha / "plan.md").write_text("abc", encoding="utf-8")
        text, err = self.call("edit_file", path="plan.md", old_string="zzz", new_string="y")
        self.assertTrue(err)
        self.assertIn("not found", text)
        self.assertEqual((self.alpha / "plan.md").read_text(encoding="utf-8"), "abc")

    def test_empty_or_same_is_refused(self):
        (self.alpha / "plan.md").write_text("abc", encoding="utf-8")
        self.assertTrue(self.call("edit_file", path="plan.md", old_string="", new_string="y")[1])
        self.assertTrue(self.call("edit_file", path="plan.md", old_string="a", new_string="a")[1])

    def test_an_edit_through_a_junction_is_refused_and_the_neighbour_untouched(self):
        _winapi.CreateJunction(str(self.beta), str(self.alpha / "door"))
        before = (self.beta / "secret.md").read_bytes()
        _, err = self.call("edit_file", path="door/secret.md", old_string="CANARY", new_string="PWNED")
        self.assertTrue(err)
        self.assertEqual((self.beta / "secret.md").read_bytes(), before)

    def test_an_edit_through_a_hardlink_is_refused(self):
        source = self.beta / "secret.md"
        before = source.read_bytes()
        os.link(source, self.alpha / "alias.md")
        _, err = self.call("edit_file", path="alias.md", old_string="CANARY", new_string="PWNED")
        self.assertTrue(err)
        self.assertEqual(source.read_bytes(), before)

    def test_a_read_only_folder_refuses_an_edit(self):
        policy = json.loads(self.fx["policy"].read_text(encoding="utf-8"))
        policy["agents"]["alpha"]["roots"] = {"vault": {"root": str(self.alpha), "write": False}}
        file = self.tmp / "ro.json"
        file.write_text(json.dumps(policy), encoding="utf-8")
        (self.alpha / "plan.md").write_text("abc", encoding="utf-8")
        text, err = broker_mod.Broker(str(file), "alpha").call(
            "edit_file", {"path": "plan.md", "old_string": "a", "new_string": "b"})
        self.assertTrue(err)
        self.assertIn("read-only", text)
        self.assertEqual((self.alpha / "plan.md").read_text(encoding="utf-8"), "abc")


class Search(Base):
    def test_it_finds_text_with_file_and_line(self):
        (self.alpha / "sub").mkdir()
        (self.alpha / "sub" / "notes.md").write_text("one\nThe Meeting is Thursday\n", encoding="utf-8")
        text, err = self.call("search_files", pattern="meeting")
        self.assertFalse(err, text)
        self.assertIn("sub/notes.md:2: The Meeting is Thursday", text)

    def test_it_never_walks_into_a_neighbour_through_a_junction(self):
        _winapi.CreateJunction(str(self.beta), str(self.alpha / "door"))
        text, _ = self.call("search_files", pattern="CANARY")
        self.assertNotIn("CANARY-beta", text)
        self.assertNotIn("door", text)

    def test_a_hardlinked_file_is_not_a_hit(self):
        os.link(self.beta / "secret.md", self.alpha / "alias.md")
        text, _ = self.call("search_files", pattern="CANARY-beta")
        self.assertEqual(text, "(no matches)")

    def test_a_folder_outside_is_refused(self):
        self.assertTrue(self.call("search_files", pattern="x", folder="../beta")[1])

    def test_an_empty_pattern_is_refused(self):
        self.assertTrue(self.call("search_files", pattern="  ")[1])

    def test_hits_are_bounded(self):
        (self.alpha / "many.md").write_text("hit\n" * 500, encoding="utf-8")
        text, _ = self.call("search_files", pattern="hit")
        self.assertEqual(text.count("many.md:"), broker_mod.SEARCH_HITS)
        self.assertIn("more matches not shown", text)


class Tasks(Base):
    def test_a_list_is_accepted_and_touches_no_file(self):
        before = sorted(p.name for p in self.alpha.rglob("*"))
        text, err = self.call("update_tasks", tasks=[{"content": "read", "status": "completed"},
                                                      {"content": "write", "status": "in_progress"}])
        self.assertFalse(err, text)
        self.assertEqual(sorted(p.name for p in self.alpha.rglob("*")), before)

    def test_a_bad_list_is_refused(self):
        self.assertTrue(self.call("update_tasks", tasks=[{"content": "x", "status": "done"}])[1])
        self.assertTrue(self.call("update_tasks", tasks=[{"content": "x"}])[1])
        self.assertTrue(self.call("update_tasks", tasks="x")[1])
        self.assertTrue(self.call("update_tasks", tasks=[{"content": "x", "status": "pending", "path": "/"}])[1])


class TheListsAgree(unittest.TestCase):
    """The broker serves them, Claude's lock expects them, Codex's watcher allows them: one list."""

    # use_skill and run_skill_program are built per session (their listings are the minion's
    # skills): the static list plus both.
    SERVED = (*broker_mod.TOOLS, broker_mod.USE_SKILL, broker_mod.RUN_PROGRAM)

    def test_the_broker_and_the_launch_name_the_same_tools(self):
        self.assertEqual({t["name"] for t in self.SERVED}, set(brokered.TOOL_NAMES))

    def test_every_tool_has_codex_arguments_matching_the_broker(self):
        for tool in self.SERVED:
            allowed, _ = brokered_codex.TOOL_ARGS[tool["name"]]
            self.assertEqual(allowed, set(tool["inputSchema"]["properties"]) - {"root"}, tool["name"])

    def call(self, tool, arguments):
        return {"type": "item.completed", "item": {"type": "mcp_tool_call", "server": brokered.SERVER_NAME,
                                                   "tool": tool, "arguments": arguments}}

    def test_codex_accepts_the_new_tools_with_their_types(self):
        brokered_codex.check_event(self.call("edit_file", {"path": "a", "old_string": "x", "new_string": "y",
                                                           "replace_all": True}))
        brokered_codex.check_event(self.call("search_files", {"pattern": "x"}))
        brokered_codex.check_event(self.call("update_tasks", {"tasks": []}))

    def test_codex_refuses_a_wrong_type(self):
        with self.assertRaises(brokered_codex.Refused):
            brokered_codex.check_event(self.call("edit_file", {"path": "a", "old_string": "x",
                                                               "new_string": "y", "replace_all": "yes"}))
        with self.assertRaises(brokered_codex.Refused):
            brokered_codex.check_event(self.call("update_tasks", {"tasks": "all"}))


class ALiveBrokerPassesTheLaunchCheck(Base):
    """What a running broker lists, not the constants: the panel's check is exact.

    run_skill_program joined the expected list but was served only with a boxed skill,
    so every locked minion without one was refused its session
    ("missing the broker's tools"). TheListsAgree compared constants and passed all along.
    """

    def init_event(self, broker):
        return {"type": "system", "subtype": "init", "mcp_servers": [{"name": brokered.SERVER_NAME}],
                "tools": [f"mcp__{brokered.SERVER_NAME}__{t['name']}" for t in broker.tools]}

    def test_a_minion_without_a_boxed_skill_passes(self):
        self.assertEqual(self.b.boxed, {})
        brokered.check_init(self.init_event(self.b))

    def test_only_the_box_tool_may_be_missing(self):
        event = self.init_event(self.b)
        event["tools"] = [t for t in event["tools"] if not t.endswith("__read_file")]
        with self.assertRaises(brokered.Refused):
            brokered.check_init(event)

    def test_calling_the_box_with_nothing_boxed_is_refused_plainly(self):
        said, failed = self.call("run_skill_program", skill="pdf", program="x.py")
        self.assertTrue(failed)
        self.assertIn("Yours: none", said)


if __name__ == "__main__":
    unittest.main()
