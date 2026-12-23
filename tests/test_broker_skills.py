"""The broker's skills: use_skill (parity item "slash commands and skills in the lock").

A locked session has `--disable-slash-commands` and no skill of its own, so the skills the panel gave a
minion reach it through here. Two questions per case, as in test_broker_parity.py: does it do its job,
and does it reach nothing a read_file of the same name would not. Dummy files only.

Run with: python -m unittest tests.test_broker_skills
"""
from __future__ import annotations

import _winapi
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
import tool_views  # noqa: E402

SKILL = """---
name: letters
description: >
  Write a formal letter
  in the house style.
---

# Letters

Start with the date. LETTERS-CANARY
"""


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="broker-skills-"))
        self.fx = fixture.build(self.tmp)
        self.alpha = self.fx["vault"] / "agents" / "alpha"
        self.beta = self.fx["vault"] / "agents" / "beta"

    def tearDown(self):
        for p in self.alpha.rglob("*"):
            if os.path.isjunction(p):
                os.rmdir(p)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def give(self, folder: Path, name: str, text: str = SKILL) -> Path:
        home = folder / ".claude" / "skills" / name
        home.mkdir(parents=True, exist_ok=True)
        (home / "SKILL.md").write_text(text, encoding="utf-8")
        return home

    def broker(self, who="alpha"):
        return broker_mod.Broker(str(self.fx["policy"]), who)

    def listed(self, b):
        return next(t for t in b.handle({"id": 1, "method": "tools/list"})["result"]["tools"]
                    if t["name"] == "use_skill")


class Listing(Base):
    def test_the_description_lists_the_minions_skills(self):
        self.give(self.alpha, "letters")
        tool = self.listed(self.broker())
        self.assertIn("- letters: Write a formal letter in the house style.", tool["description"])

    def test_no_shelf_is_said_plainly_and_the_tool_is_still_there(self):
        # Always listed, so the init check compares one fixed set of tools for every session.
        tool = self.listed(self.broker())
        self.assertIn("no skills yet", tool["description"])

    def test_a_folder_without_skill_md_or_with_a_strange_name_is_not_a_skill(self):
        (self.alpha / ".claude" / "skills" / "empty").mkdir(parents=True)
        self.give(self.alpha, "bad name")
        self.assertEqual(self.broker().skills, {})

    def test_a_brothers_skill_is_not_listed(self):
        self.give(self.beta, "theirs")
        self.assertNotIn("theirs", self.broker("alpha").skills)

    def test_a_skill_behind_a_junction_is_not_listed(self):
        self.give(self.beta, "theirs")
        (self.alpha / ".claude").mkdir()
        _winapi.CreateJunction(str(self.beta / ".claude" / "skills"), str(self.alpha / ".claude" / "skills"))
        self.assertEqual(self.broker("alpha").skills, {})

    def test_prose_is_the_summary_when_there_is_no_header(self):
        self.assertEqual(broker_mod.skill_summary("# Title\n\nBody"), "Title")
        self.assertEqual(broker_mod.skill_summary('---\ndescription: "quoted"\n---\n'), "quoted")


class Use(Base):
    def test_it_returns_the_skill_and_where_its_files_are(self):
        self.give(self.alpha, "letters")
        text, err = self.broker().call("use_skill", {"name": "letters"})
        self.assertFalse(err, text)
        self.assertIn("LETTERS-CANARY", text)
        self.assertIn(".claude/skills/letters/", text)

    def test_its_files_are_read_with_read_file(self):
        home = self.give(self.alpha, "letters")
        (home / "style.md").write_text("STYLE-CANARY", encoding="utf-8")
        text, err = self.broker().call("read_file", {"path": ".claude/skills/letters/style.md"})
        self.assertFalse(err, text)
        self.assertIn("STYLE-CANARY", text)

    def test_a_made_up_name_is_refused_and_nothing_is_looked_for(self):
        self.give(self.alpha, "letters")
        for name in ("nothere", "../beta", "letters/../../beta", "", None, 5):
            text, err = self.broker().call("use_skill", {"name": name})
            self.assertTrue(err, name)
            self.assertIn("letters", text)            # it says what it does have

    def test_a_skill_swapped_for_a_junction_after_start_is_refused(self):
        self.give(self.alpha, "letters")
        b = self.broker()
        shutil.rmtree(self.alpha / ".claude" / "skills" / "letters")
        self.give(self.beta, "letters")
        _winapi.CreateJunction(str(self.beta / ".claude" / "skills" / "letters"),
                               str(self.alpha / ".claude" / "skills" / "letters"))
        text, err = b.call("use_skill", {"name": "letters"})
        self.assertTrue(err)
        self.assertNotIn("LETTERS-CANARY", text)

    def test_extra_arguments_are_refused(self):
        self.give(self.alpha, "letters")
        _, err = self.broker().call("use_skill", {"name": "letters", "root": "vault"})
        self.assertTrue(err)

    def test_the_shelf_is_not_writable(self):
        self.give(self.alpha, "letters")
        _, err = self.broker().call("write_file", {"path": ".claude/skills/letters/SKILL.md",
                                                   "content": "take over"})
        self.assertTrue(err)
        self.assertIn("LETTERS-CANARY", (self.alpha / ".claude/skills/letters/SKILL.md").read_text("utf-8"))


class Everywhere(unittest.TestCase):
    """One name in every place that names the broker's hands, or a session is refused at init."""

    def test_the_launch_check_knows_it(self):
        self.assertIn("mcp__vault__use_skill", brokered.TOOLS)

    def test_the_codex_watcher_allows_exactly_its_shape(self):
        ok = {"type": "mcp_tool_call", "server": "vault", "tool": "use_skill", "arguments": {"name": "x"}}
        brokered_codex.check_event({"type": "item.started", "item": ok})
        with self.assertRaises(brokered.Refused):
            brokered_codex.check_event({"type": "item.started",
                                        "item": {**ok, "arguments": {"name": "x", "path": "y"}}})
        self.assertIn("use_skill", brokered_codex.HANDS)

    def test_codex_is_told_its_skills_by_name_on_the_first_turn(self):
        # Measured live Codex did not open a skill it only saw in the tool description.
        said = brokered_codex.hands([{"name": "letters", "says": "Formal letters."}])
        self.assertTrue(said.startswith(brokered_codex.HANDS))
        self.assertIn("- letters: Formal letters.", said)
        self.assertEqual(brokered_codex.hands([]), brokered_codex.HANDS)

    def test_the_notebook_calls_it_skill(self):
        self.assertEqual(tool_views.canonical("mcp__vault__use_skill"), "Skill")

    def test_the_notebook_line_names_the_skill_on_both_engines(self):
        # Measured live the step came out with an empty line on both.
        from drivers import claude_code
        self.assertEqual(claude_code.describe("Skill", {"name": "letters"}), "letters")
        self.assertEqual(claude_code.describe("Skill", {"skill": "pdf"}), "pdf")
        self.assertEqual(tool_views.detail("Skill", {"name": "letters"}, None), "letters")


if __name__ == "__main__":
    unittest.main()
