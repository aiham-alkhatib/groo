"""Nothing of this machine in what the factory writes (leak_guard.py,.

The last test is the guard: it reads catalog/ as it is and fails when a real-looking address or a
home folder is there, so a factory run that let one through cannot be committed with a green suite.
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import leak_guard  # noqa: E402


class Scrub(unittest.TestCase):
    def test_a_real_looking_address_goes_and_an_example_stays(self):
        text = "Write to someone@realmail.de or to jane@example.com, or to hr@test"
        out = leak_guard.scrub(text, allowed=set())
        self.assertNotIn("realmail", out)
        self.assertIn("[email]", out)
        self.assertIn("jane@example.com", out)
        self.assertIn("hr@test", out)

    def test_an_address_the_test_itself_made_up_stays(self):
        out = leak_guard.scrub("from hr@madeup-careers.net", allowed={"hr@madeup-careers.net"})
        self.assertIn("hr@madeup-careers.net", out)

    def test_a_home_folder_goes_also_inside_json(self):
        raw = json.dumps({"cwd": r"C:\Users\somebody\AppData\Local\Temp\x"})
        out = leak_guard.scrub(raw, allowed=set())
        self.assertNotIn("somebody", out)
        self.assertEqual(json.loads(out)["cwd"], r"[home folder]\AppData\Local\Temp\x")
        self.assertNotIn("person", leak_guard.scrub("/home/person/x and /Users/person/y", allowed=set()))

    def test_what_is_found_is_said_by_kind_never_by_value(self):
        self.assertEqual(leak_guard.find_in("a@b.org and C:/Users/x/y", allowed=set()), ["email", "home folder"])


class Catalog(unittest.TestCase):
    def test_the_catalog_carries_nothing_of_this_machine(self):
        hits = leak_guard.find(leak_guard.CATALOG)
        self.assertEqual(hits, [], "run `python leak_guard.py` -- and scrub before committing")


if __name__ == "__main__":
    unittest.main()
