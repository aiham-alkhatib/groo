"""The panel hands Claude only the tools a minion can use from it.

The CLI describes about thirty tools at the start of every session; the panel uses ten of
them. Measured on a hello: 35.5k tokens with all, 29.6k with the ten. Nothing here spawns a CLI.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from drivers.claude_code import PANEL_TOOLS, available_tools   # noqa: E402


class PanelToolsTest(unittest.TestCase):
    def test_nothing_granted_is_the_panel_set(self):
        self.assertEqual(available_tools([]), list(PANEL_TOOLS))

    def test_a_grant_outside_the_set_comes_back(self):
        self.assertEqual(available_tools(["Bash", "Task"])[-1], "Task")

    def test_a_pattern_is_its_tool_and_a_connector_is_left_alone(self):
        got = available_tools(["Bash(git:*)", "mcp__notion__search", "NotebookEdit(x)"])
        self.assertNotIn("mcp__notion__search", got)
        self.assertEqual(got.count("Bash"), 1)
        self.assertIn("NotebookEdit", got)

    def test_the_order_never_moves(self):
        # The list is at the head of the prompt: a new order is a broken cache.
        self.assertEqual(available_tools(["WebFetch", "Task", "Monitor"]),
                         available_tools(["Monitor", "Task", "WebFetch"]))

    def test_publishing_to_the_web_is_not_in_the_set(self):
        self.assertNotIn("Artifact", PANEL_TOOLS)


if __name__ == "__main__":
    unittest.main()
