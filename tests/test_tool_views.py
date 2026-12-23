"""What a tool call looks like in the notebook (tool_views.py).

One name per hand whatever engine and whatever lock, a view with a file's NAME and never its path,
and every text bounded. Pure: no engine, no disk.

Run with: python -m unittest tests.test_tool_views
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import tool_views as tv  # noqa: E402


class Names(unittest.TestCase):
    def test_the_broker_reads_as_the_hand_it_stands_for(self):
        self.assertEqual(tv.canonical("mcp__vault__edit_file"), "Edit")
        self.assertEqual(tv.canonical("mcp__vault__read_file"), "Read")
        self.assertEqual(tv.canonical("mcp__vault__update_tasks"), "TodoWrite")
        self.assertEqual(tv.canonical("Edit"), "Edit")
        self.assertEqual(tv.canonical("mcp__gmail__send"), "mcp__gmail__send")


class ScreenText(unittest.TestCase):
    """A reply carries no path of the machine to the screen or the voice (Gamma)."""

    def test_the_programs_folder_is_cut_to_its_name(self):
        said = tv.screen_text("عندها وصول لـ `C:\\dev\\groo` بس.")
        self.assertNotIn("C:\\dev", said)
        self.assertIn("groo", said)

    def test_a_home_folder_with_a_space_goes_whole(self):
        said = tv.screen_text('افتح "C:\\Users\\Some One\\vault\\CLAUDE.md" هون')
        self.assertNotIn("Users", said)
        self.assertIn('"CLAUDE.md"', said)

    def test_a_links_target_reaches_the_page_whole(self):
        # The notebook opens it itself and never draws it (ui/markdown.js).
        text = "شوف [الخطة](C:\\Users\\x\\vault\\plan.md) و C:/Users/x/vault/other.md"
        said = tv.screen_text(text)
        self.assertIn("](C:\\Users\\x\\vault\\plan.md)", said)
        self.assertNotIn("C:/Users", said)

    def test_web_addresses_and_fractions_are_left_alone(self):
        text = "https://example.com/a/b و and/or و 3/4"
        self.assertEqual(text, tv.screen_text(text))

    #: the two ways a path still reached the screen. Made-up names only.
    def test_a_bare_link_tail_in_code_is_not_a_link(self):
        # No label, so the page draws it as it stands.
        said = tv.screen_text("شوف `](C:\\dev\\groo\\hub.py)` هون")
        self.assertNotIn("C:\\dev", said)
        self.assertIn("hub.py", said)

    def test_a_link_inside_a_fence_is_drawn_so_it_is_cut(self):
        said = tv.screen_text("قبل\n```\n[x](C:\\Users\\x\\vault\\plan.md)\n```\nبعد [y](C:\\Users\\x\\a.md)")
        self.assertNotIn("\\vault\\plan.md", said)
        self.assertIn("[x](plan.md)", said)
        self.assertIn("](C:\\Users\\x\\a.md)", said, "outside the fence the page opens it, never draws it")
        self.assertTrue(said.startswith("قبل\n```\n") and said.endswith("```\nبعد [y](C:\\Users\\x\\a.md)"))

    def test_a_links_label_is_drawn_so_it_is_cut(self):
        said = tv.screen_text("[C:\\Users\\x\\plan.md](C:\\Users\\x\\plan.md)")
        self.assertEqual(said, "[plan.md](C:\\Users\\x\\plan.md)")

    def test_an_unquoted_path_with_a_space_goes_whole(self):
        for text, expected in [
            ("الملف C:\\Users\\Example User\\private\\hub.py انفتح", "الملف hub.py انفتح"),
            ("C:/Users/Example User/private/hub.py", "hub.py"),
            ("\\\\host\\My Share\\deep\\x.txt و بس", "x.txt و بس"),
            ("C:\\Users\\A B\\C D\\e.md", "e.md"),
        ]:
            with self.subTest(text=text):
                self.assertEqual(tv.screen_text(text), expected)

    def test_prose_after_a_path_is_left_alone(self):
        for text in ["C:\\dev\\x.md then more words", "C:\\dev\\x.md and/or y", "C:/dev/x.md a\\b"]:
            with self.subTest(text=text):
                self.assertEqual(tv.screen_text(text), "x.md" + text.split("x.md", 1)[1])

    def test_line_breaks_survive(self):
        text = "سطر\n\nسطر تاني\n```py\nprint(1)\n```\n"
        self.assertEqual(tv.screen_text(text), text)


class Views(unittest.TestCase):
    def test_an_edit_is_a_diff_with_the_file_name_only(self):
        v = tv.view("Edit", {"file_path": r"C:\Users\someone\vault\notes\plan.md",
                             "old_string": "a", "new_string": "b"})
        self.assertEqual(v, {"type": "diff", "file": "plan.md", "hunks": [{"old": "a", "new": "b"}], "cut": False})

    def test_the_broker_edit_uses_path(self):
        self.assertEqual(tv.view("Edit", {"path": "sub/x.md", "old_string": "a", "new_string": "b"})["file"], "x.md")

    def test_a_long_text_is_cut_and_says_so(self):
        v = tv.view("Write", {"path": "x.md", "content": "y" * (tv.TEXT_CAP + 10)})
        self.assertEqual(len(v["text"]), tv.TEXT_CAP)
        self.assertTrue(v["cut"])

    def test_tasks_from_claude_and_from_the_broker_look_the_same(self):
        claude = tv.view("TodoWrite", {"todos": [{"content": "a", "status": "completed", "activeForm": "A"}]})
        broker = tv.view("TodoWrite", {"tasks": [{"content": "a", "status": "completed"}]})
        self.assertEqual(claude, broker)
        self.assertEqual(tv.detail_for_tasks(claude), "1/1")

    def test_a_read_has_no_view(self):
        self.assertIsNone(tv.view("Read", {"path": "x.md"}))


class Codex(unittest.TestCase):
    def parse(self, item):
        return list(codex_driver.Codex().parse({"type": "item.completed", "item": item}, None)) \
            if hasattr(codex_driver.Codex, "parse") else None

    def test_a_broker_call_reads_as_its_hand(self):
        name, params, v = tv.codex({"type": "mcp_tool_call", "server": "vault", "tool": "edit_file",
                                    "arguments": {"path": "a/b.md", "old_string": "x", "new_string": "y"}})
        self.assertEqual(name, "Edit")
        self.assertEqual(v["file"], "b.md")
        self.assertEqual(tv.detail(name, params, v), "b.md")

    def test_its_own_task_list_is_a_task_list(self):
        name, _, v = tv.codex({"type": "todo_list", "items": [{"text": "a", "completed": True},
                                                              {"text": "b", "completed": False}]})
        self.assertEqual(name, "TodoWrite")
        self.assertEqual([i["state"] for i in v["items"]], ["completed", "pending"])

    def test_another_server_is_left_to_the_driver(self):
        self.assertIsNone(tv.codex({"type": "mcp_tool_call", "server": "gmail", "tool": "send", "arguments": {}}))


if __name__ == "__main__":
    unittest.main()
