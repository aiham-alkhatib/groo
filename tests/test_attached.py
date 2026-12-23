"""A picture pasted with a message (ui/attached.js):.

The message carries a [[file: path]] line; every agent is told on every turn what the line is, whether or
not it can write, since reading a picture needs no more than reading.
"""
import tempfile
import unittest

import uploads
from tests.test_charts import TheTurn


class TheLine(unittest.TestCase):
    def test_every_agent_is_told_what_a_file_line_is(self):
        with tempfile.TemporaryDirectory() as home:
            for tools in (["Read"], ["Read", "Write"]):
                self.assertIn(uploads.NOTE_ATTACHED, TheTurn.note(self, home, tools))

    def test_the_line_named_is_the_line_the_page_writes(self):
        page = (uploads.ROOT / "ui" / "attached.js").read_text(encoding="utf-8")
        self.assertIn("export const FILE_OPEN = '[[file:'", page)
        self.assertIn("[[file: path]]", uploads.NOTE_ATTACHED)


if __name__ == "__main__":
    unittest.main()
