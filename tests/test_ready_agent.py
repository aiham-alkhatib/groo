"""A ready agent is born with its tracks.

. The job-search agent on the shelf carries
four tracks; pressing it and making it must leave an agent whose conversations already sit under them.
Pinned here: the tracks arrive as words only and are cut to size, they never go into the registry,
a draft keeps them until it is finished, and planting them twice plants nothing twice.

Run with: python -m unittest tests.test_ready_agent
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import newborn                                                   # noqa: E402
from conversations import Conversations                          # noqa: E402
from routes_programmers import plant_tracks                      # noqa: E402
from test_newborn_powers import BornWithPowers                   # noqa: E402

JOBS = [{"name": "Companies & research", "note": "Name the source of every fact."},
        {"name": "CV & documents", "note": ""},
        {"name": "Emails & outreach", "note": "Nothing goes out unapproved."},
        {"name": "Interview prep", "note": "One question at a time."}]


class Shape(unittest.TestCase):

    def test_words_only_and_cut_to_size(self):
        got = newborn.born_tracks([{"name": "  A  b ", "note": "x" * 900}, {"name": ""}, "C:/", 7,
                                   {"name": "a B"}, {"name": "y" * 90, "path": "C:/"}])
        self.assertEqual([t["name"] for t in got], ["A b", "y" * 40])
        self.assertEqual(len(got[0]["note"]), 400)
        self.assertNotIn("path", got[1])
        self.assertEqual(newborn.born_tracks("nope"), [])


class Born(BornWithPowers):

    def test_a_finished_one_hands_them_back_and_keeps_them_out_of_the_registry(self):
        out = self.made(tracks=JOBS)
        self.assertEqual([t["name"] for t in out["tracks"]], [t["name"] for t in JOBS])
        registry = json.loads(newborn.ensure(str(self.root)).read_text(encoding="utf-8"))
        self.assertNotIn("tracks", registry["minions"][0])

    def test_a_draft_keeps_them_until_it_is_finished(self):
        out = newborn.create(str(self.root), {"id": "sigma", "name": "سيغما", "emoji": "📈", "tracks": JOBS},
                             {}, draft=True)
        self.assertNotIn("tracks", out)
        self.assertEqual(len(out["resume"]["tracks"]), 4)

    def test_nothing_sent_is_nothing_back(self):
        self.assertNotIn("tracks", self.made())


class Planted(unittest.TestCase):

    def test_planted_once_beside_their_own(self):
        convos = Conversations(Path(tempfile.mkdtemp()))
        convos.add_track("jobs", "Interview prep", "their own line")
        plant_tracks(convos, "jobs", newborn.born_tracks(JOBS))
        plant_tracks(convos, "jobs", newborn.born_tracks(JOBS))
        names = [t["name"] for t in convos.tracks("jobs")]
        self.assertEqual(names, ["Interview prep", "Companies & research", "CV & documents", "Emails & outreach"])
        self.assertEqual(convos.tracks("jobs")[0]["note"], "their own line")
        plant_tracks(convos, "jobs", None)


if __name__ == "__main__":
    unittest.main()
