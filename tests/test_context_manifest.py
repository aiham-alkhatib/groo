"""The context inspector: a turn's note, layer by layer, and the report that says which layer broke a cache."""
from __future__ import annotations

import json
import unittest

import context_manifest as cm
from tools import context_report as cr


class Manifest(unittest.TestCase):
    def test_the_note_is_the_same_string_and_its_layers_are_named(self):
        lines = cm.Layers()
        lines.add("constitution", "rules")
        lines.add("today", "Today is Thursday")
        self.assertEqual("\n".join(lines), "rules\nToday is Thursday")      # the note itself does not change
        m = lines.manifest()
        self.assertEqual([l[:2] for l in m["layers"]], [["constitution", 5], ["today", 17]])
        self.assertEqual(m["chars"], len("rules\nToday is Thursday"))
        self.assertNotIn("rules", json.dumps(m))                           # sizes and fingerprints, no words

    def test_stable_leaves_out_what_changes_by_design(self):
        a, b = cm.Layers(), cm.Layers()
        for layers, day in ((a, "Thursday"), (b, "Friday")):
            layers.add("constitution", "rules")
            layers.add("today", day)
        self.assertNotEqual(a.manifest()["all"], b.manifest()["all"])
        self.assertEqual(a.manifest()["stable"], b.manifest()["stable"])

    def test_empty_is_still_falsy(self):
        self.assertFalse(cm.Layers())


class Report(unittest.TestCase):
    def note(self, **layers):
        lines = cm.Layers()
        for name, text in layers.items():
            lines.add(name, text)
        return lines.manifest()

    def test_a_broken_cache_names_the_layer_that_changed(self):
        rows = [
            {"minion": "civil", "session": "s1", "cache_read": 0, "cache_write": 9000, "input": 10, "cost": 0.05,
             "note": self.note(constitution="rules", mistakes="none")},
            {"minion": "civil", "session": "s1", "cache_read": 9000, "cache_write": 200, "input": 10, "cost": 0.01,
             "note": self.note(constitution="rules", mistakes="none")},
            {"minion": "civil", "session": "s1", "cache_read": 100, "cache_write": 9500, "input": 10, "cost": 0.05,
             "note": self.note(constitution="rules", mistakes="one mistake counted")},
        ]
        out = cr.report(rows)
        self.assertEqual(len(out["cache_breaks"]), 1)                       # the session's first turn is not one
        self.assertEqual(out["cache_breaks"][0]["note_layers_changed"], ["mistakes 4->19 chars"])
        civil = out["minions"]["civil"]
        self.assertEqual(civil["turns"], 3)
        self.assertEqual(civil["cost"], 0.11)
        self.assertEqual(civil["note_chars_avg"], round((10 + 10 + 25) / 3))

    def test_a_break_with_the_note_unchanged_says_so(self):
        n = self.note(constitution="rules")
        rows = [{"minion": "m", "session": "s", "cache_read": 5, "cache_write": 5, "note": n},
                {"minion": "m", "session": "s", "cache_read": 1, "cache_write": 900, "note": n}]
        self.assertEqual(cr.report(rows)["cache_breaks"][0]["note_layers_changed"], "the note did not change")


if __name__ == "__main__":
    unittest.main()
