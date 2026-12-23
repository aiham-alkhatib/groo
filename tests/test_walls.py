r"""The wall, and the spelling that walked around it.

Every case here is a real one: `browse()`,
`locate()` and the calendar's `_target()` once asked `walls.denied()` about the
*text* they were handed and only then resolved it -- so a path that matches no
rule as text, and resolves into a denied folder, was allowed, and a minion's files
tab opened a denied folder.

The fix was to ask after resolution, with the absolute path. This file is what
stops it coming back: the next person to touch a path check has to keep these
passing, and they fail loudly rather than quietly opening a folder.
"""

from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import calendar_source                                          # noqa: E402
import uploads                                                  # noqa: E402
import walls                                                    # noqa: E402

WHO = "tester"
RULES = {"deny": {WHO: ["secret", "deep/inner"], "*": []}}


class WallTest(unittest.TestCase):
    """A small vault with one folder behind the wall and one in front."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.base = pathlib.Path(self._tmp.name) / "vault"
        for folder in ("open", "open/sub", "secret", "deep/inner", "deep/outer"):
            (self.base / folder).mkdir(parents=True)
        for name in ("open/a.pdf", "open/a.pdf.md", "secret/s.pdf",
                     "deep/inner/i.pdf", "deep/outer/o.pdf"):
            (self.base / name).write_bytes(b"x")
        (self.base / "secret/s.md").write_text("14.03.2027 something\n", encoding="utf-8")

        # The rules, without touching the real walls.json.
        self._walls = mock.patch.object(walls, "settings", lambda: RULES)
        self._walls.start()
        self.addCleanup(self._walls.stop)
        self.addCleanup(self._tmp.cleanup)

    # ---- the wall itself ------------------------------------------------

    def test_denied_root_file_is_not_downloadable_by_a_guessed_name(self):
        (self.base / "private.md").write_text("private", encoding="utf-8")
        with mock.patch.object(walls, "settings", return_value={"deny": {WHO: ["private.md"], "*": []}}):
            with self.assertRaises(uploads.Refused):
                uploads.locate(str(self.base), "", "private.md", WHO)
            with mock.patch.object(uploads.extract, "status", return_value={}):
                self.assertNotIn("private.md", {f["name"] for f in uploads.tree(str(self.base), WHO)["files"]})

    def test_root_outputs_show_but_setup_and_sidecars_stay_hidden(self):
        for name in ("budget.md", "report.txt", "CLAUDE.md", "AGENTS.md", "COMMANDS.md",
                     "Lumi — minion Study.md", "page.html", "a.pdf.md"):
            (self.base / name).write_text("report", encoding="utf-8")
        with mock.patch.object(uploads.extract, "status", return_value={}):
            names = {p["name"] for p in uploads.tree(str(self.base), WHO)["files"]}
            self.assertEqual(names, {"budget.md", "report.txt"})
        for name in ("page.html", "CLAUDE.md", "a.pdf.md"):
            with self.assertRaises(uploads.Refused):
                uploads.locate(str(self.base), "", name, WHO)
        self.assertEqual(uploads.locate(str(self.base), "", "budget.md", WHO).name, "budget.md")

    def test_rule_matches_the_folder_and_everything_under_it(self) -> None:
        self.assertTrue(walls.denied(WHO, "secret"))
        self.assertTrue(walls.denied(WHO, "secret/deeper/x"))
        self.assertFalse(walls.denied(WHO, "open"))

    def test_rule_matches_whole_segments_only(self) -> None:
        # `secret` must not catch `secretariat`, and must not be dodged by it.
        self.assertFalse(walls.denied(WHO, "secretariat"))

    def test_another_minion_is_not_walled(self) -> None:
        self.assertFalse(walls.denied("someone-else", "secret"))

    # ---- browsing -------------------------------------------------------

    def test_browse_refuses_the_denied_folder(self) -> None:
        with self.assertRaises(uploads.Refused):
            uploads.browse(str(self.base), "secret", WHO)

    def test_browse_refuses_the_denied_folder_spelled_with_dotdot(self) -> None:
        """The regression. Matched no rule as text; resolved straight in."""
        for spelling in ("open/../secret",
                         "./secret",
                         "deep/outer/../../secret",
                         "open/sub/../../secret",
                         r"open\..\secret"):
            with self.subTest(spelling=spelling):
                with self.assertRaises(uploads.Refused):
                    uploads.browse(str(self.base), spelling, WHO)

    def test_browse_refuses_a_nested_rule_reached_sideways(self) -> None:
        with self.assertRaises(uploads.Refused):
            uploads.browse(str(self.base), "deep/outer/../inner", WHO)

    def test_browse_refuses_climbing_out_of_the_vault(self) -> None:
        with self.assertRaises(uploads.Refused):
            uploads.browse(str(self.base), "../..", WHO)

    def test_browse_still_opens_what_is_allowed(self) -> None:
        listing = uploads.browse(str(self.base), "open", WHO)
        self.assertEqual([i["name"] for i in listing["items"]], ["sub", "a.pdf"])

    def test_tree_leaves_the_denied_folder_out_entirely(self) -> None:
        names = [f["name"] for f in uploads.tree(str(self.base), WHO)["folders"]]
        self.assertNotIn("secret", names)
        self.assertIn("open", names)

    # ---- one file back --------------------------------------------------

    def test_locate_refuses_through_the_wall(self) -> None:
        with self.assertRaises(uploads.Refused):
            uploads.locate(str(self.base), "open/../secret", "s.pdf", WHO)

    def test_locate_refuses_a_name_that_climbs(self) -> None:
        with self.assertRaises(uploads.Refused):
            uploads.locate(str(self.base), "open", "../secret/s.pdf", WHO)

    def test_locate_serves_only_what_the_tab_lists(self) -> None:
        """A minion writes.md into its own folder. The endpoint used to hand
        back anything by name, on the panel's own origin."""
        self.assertTrue(uploads.locate(str(self.base), "open", "a.pdf", WHO).is_file())
        with self.assertRaises(uploads.Refused):
            uploads.locate(str(self.base), "open", "a.pdf.md", WHO)

    # ---- the calendar's writer -----------------------------------------

    def test_calendar_target_refuses_through_the_wall(self) -> None:
        for spelling in ("secret/s.md", "open/../secret/s.md", "./secret/s.md"):
            with self.subTest(spelling=spelling):
                with self.assertRaises(calendar_source.Refused):
                    calendar_source._target(str(self.base), WHO, spelling)

    def test_calendar_target_refuses_outside_the_vault(self) -> None:
        with self.assertRaises(calendar_source.Refused):
            calendar_source._target(str(self.base), WHO, "../../x.md")


if __name__ == "__main__":
    unittest.main()
