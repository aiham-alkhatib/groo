"""The tab list's two questions -- "is there a calendar?", "is there a focus
page?" -- answered without reading everything, and without walking into
folders whose notes would be thrown away anyway.

Measured /api/panels took 2.2 s for Alpha, most of it a walk
through 18 browser profiles (6,566 entries) that hold no notes at all.

Run with: python -m unittest tests.test_tab_checks
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import calendar_source                                         # noqa: E402
import focus                                                   # noqa: E402

NOTE = "# ملاحظة\n\n## نقاط ضعف\n- الأرتيكل\n"


class FocusWalkTest(unittest.TestCase):

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp())
        (self.root / "notes.md").write_text(NOTE, encoding="utf-8")
        (self.root / "sub").mkdir()
        (self.root / "sub" / "more.md").write_text(NOTE, encoding="utf-8")
        profile = self.root / "runs" / "abc" / "profile"
        (profile / "Default").mkdir(parents=True)
        (profile / "Local State").write_text("{}")
        (profile / "Default" / "inside.md").write_text(NOTE, encoding="utf-8")
        (self.root / ".git").mkdir()
        (self.root / ".git" / "x.md").write_text(NOTE, encoding="utf-8")

    def test_the_walk_matches_rglob_minus_what_read_would_reject(self) -> None:
        with mock.patch.object(focus.walls, "denied", return_value=False):
            found = focus._markdown(self.root, {".git"}, "x")
        self.assertEqual(found, sorted([self.root / "notes.md", self.root / "sub" / "more.md"]))

    def test_a_browser_profile_is_never_entered(self) -> None:
        self.assertTrue(focus.browser_profile(["Local State", "x"]))
        self.assertFalse(focus.browser_profile(["notes.md"]))

    def test_first_stops_at_one_section_and_agrees_with_the_full_read(self) -> None:
        with mock.patch.object(focus.walls, "denied", return_value=False):
            full = focus.read(str(self.root), "x")
            one = focus.read(str(self.root), "x", first=True)
        self.assertGreater(len(full["groups"]), 1)
        self.assertEqual(len(one["groups"]), 1)
        self.assertEqual(one["groups"][0], full["groups"][0])


class CalendarAnyTest(unittest.TestCase):

    def test_any_events_agrees_with_events(self) -> None:
        root = Path(tempfile.mkdtemp())
        conf = {**calendar_source.settings(), "deadlines": {}}
        with mock.patch.object(calendar_source, "settings", return_value=conf):
            self.assertFalse(calendar_source.any_events(str(root), "x"))
            (root / "plan.md").write_text("- 14.03.2027 الامتحان\n", encoding="utf-8")
            full = calendar_source.events(str(root), "x")
            self.assertTrue(full["events"])
            self.assertEqual(calendar_source.any_events(str(root), "x"),
                             bool(full["events"] or full["spans"]))


if __name__ == "__main__":
    unittest.main()
