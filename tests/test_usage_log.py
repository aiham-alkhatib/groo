"""Reading the cache and writing it are counted apart, and each turn can be written down.

Writing the cache costs about ten times reading it, so a total that adds the
two cannot tell a warm turn from one whose cache broke. Nothing here spawns a
CLI; the settings are patched, the real settings file is never touched.
"""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import hub as hub_module


def make_hub():
    h = hub_module.Hub.__new__(hub_module.Hub)
    h.spent = {"turns": 0, "input": 0, "output": 0, "cache": 0,
               "cache_read": 0, "cache_write": 0, "cost": 0.0}
    return h


TURN = {"usage": {"input_tokens": 2, "output_tokens": 91,
                  "cache_read_input_tokens": 28668, "cache_creation_input_tokens": 38049},
        "cost": 0.25, "fields": []}


class UsageTest(unittest.TestCase):
    def spend(self, h, log_on, event=TURN):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(hub_module, "USAGE_LOG", Path(tmp) / "logs" / "usage.jsonl"), \
                mock.patch.object(hub_module.settings, "section",
                                  lambda name, defaults=None: {"log": log_on}):
            h.spend(event, "alpha", "s-1")
            path = hub_module.USAGE_LOG
            return path.read_text(encoding="utf-8").splitlines() if path.exists() else None

    def test_read_and_write_are_counted_apart(self):
        h = make_hub()
        self.spend(h, False)
        self.assertEqual(h.spent["cache_read"], 28668)
        self.assertEqual(h.spent["cache_write"], 38049)
        self.assertEqual(h.spent["cache"], 28668 + 38049)   # the old sum, for the page that reads it
        self.assertEqual(h.spent["turns"], 1)

    def test_nothing_is_written_down_unless_asked(self):
        self.assertIsNone(self.spend(make_hub(), False))

    def test_a_turn_is_one_line_of_numbers(self):
        lines = self.spend(make_hub(), True)
        self.assertEqual(len(lines), 1)
        line = json.loads(lines[0])
        self.assertEqual((line["minion"], line["session"]), ("alpha", "s-1"))
        self.assertEqual((line["cache_read"], line["cache_write"], line["output"]), (28668, 38049, 91))
        self.assertEqual(set(line), {"at", "minion", "session", "input", "output",
                                     "cache_read", "cache_write", "cost", "note"})   # no words, ever
        self.assertIsNone(line["note"])                     # no note built on this hub

    def test_the_turns_note_rides_as_layer_names_sizes_and_fingerprints_only(self):
        h = make_hub()
        h.voice_on = False
        with mock.patch.object(hub_module, "seat_minion", lambda hub, mid: None):
            note = h._note_for("alpha")
        lines = self.spend(h, True)
        manifest = json.loads(lines[0])["note"]
        self.assertEqual(manifest["chars"], len(note))
        self.assertIn("language", [layer[0] for layer in manifest["layers"]])
        for name, chars, sha in manifest["layers"]:
            self.assertRegex(name, r"^[a-z_]+$")            # a fixed layer name, never its words
            self.assertIsInstance(chars, int)
            self.assertRegex(sha, r"^[0-9a-f]{10}$")


if __name__ == "__main__":
    unittest.main()
