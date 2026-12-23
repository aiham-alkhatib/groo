"""Tracks: one agent's conversations gathered under headings, each with a line of its own.

Pins what that
needs underneath the list: a conversation names its track, + on a track opens one in it, the track's
line rides the turn of a conversation in it and only that one, and taking a track away never takes a
conversation with it.

Run with: python -m unittest tests.test_tracks
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import hub as hub_module                                        # noqa: E402
import runs                                                     # noqa: E402
import skill_runtime                                            # noqa: E402
import track_skills                                             # noqa: E402
from conversations import Conversations, TRACK_NOTE_CHARS       # noqa: E402


class StoreTest(unittest.TestCase):

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp())
        self.store = Conversations(self.root)

    def test_tracks_survive_a_restart_in_order(self) -> None:
        self.store.add_track("a", "Front end", "UI work")
        self.store.add_track("a", "Bug hunting")
        again = Conversations(self.root)
        self.assertEqual([t["name"] for t in again.tracks("a")], ["Front end", "Bug hunting"])
        self.assertEqual(again.tracks("b"), [])

    def test_a_track_is_never_mistaken_for_a_conversation(self) -> None:
        """The list reads every json in the minion's folder: the tracks live beside active.json."""
        self.store.add_track("a", "Front end")
        self.store.add_note("a", {"id": "1", "who": "you", "text": "hi"}, "claude")
        self.assertEqual(len(self.store.listing("a")), 1)

    def test_names_are_needed_unique_and_short(self) -> None:
        self.store.add_track("a", "Front end")
        for name, note in (("  ", ""), ("front END", ""), ("x" * 41, ""), ("ok", "x" * (TRACK_NOTE_CHARS + 1))):
            with self.assertRaises(ValueError):
                self.store.add_track("a", name, note)

    def test_a_new_conversation_in_a_track_is_listed_under_it(self) -> None:
        tid = self.store.add_track("a", "Front end")["id"]
        convo = self.store.new("a", "claude", track=tid)
        self.assertEqual(self.store.listing("a")[0]["track"], tid)
        self.assertEqual(self.store.track_of("a")["id"], tid)
        self.assertEqual(self.store.track_of(f"a@{convo['id']}")["id"], tid)
        with self.assertRaises(ValueError):
            self.store.new("a", "claude", track="nope")

    def test_removing_a_track_keeps_its_conversations(self) -> None:
        tid = self.store.add_track("a", "Front end")["id"]
        convo = self.store.new("a", "claude", track=tid)
        self.store.add_note("a", {"id": "1", "who": "you", "text": "keep me"}, "claude")
        self.store.remove_track("a", tid)
        kept = Conversations(self.root).get("a", convo["id"])
        self.assertEqual(kept["notes"][0]["text"], "keep me")
        self.assertNotIn("track", kept)

    def test_moving_a_conversation_between_tracks_and_out(self) -> None:
        one = self.store.add_track("a", "One")["id"]
        two = self.store.add_track("a", "Two")["id"]
        cid = self.store.new("a", "claude", track=one)["id"]
        self.assertEqual(self.store.set_track("a", cid, two)["track"], two)
        self.assertNotIn("track", self.store.set_track("a", cid, None))
        with self.assertRaises(ValueError):
            self.store.set_track("a", cid, "nope")

    def test_editing_keeps_the_id(self) -> None:
        tid = self.store.add_track("a", "Front end")["id"]
        self.store.edit_track("a", tid, "Frontend", "React only")
        self.assertEqual(self.store.track("a", tid), {"id": tid, "name": "Frontend", "note": "React only"})


class HubTest(unittest.TestCase):

    def setUp(self) -> None:
        self.unlocked = mock.patch.object(hub_module.broker_policy, "server_for", return_value=None)
        self.unlocked.start()
        hub = hub_module.Hub.__new__(hub_module.Hub)
        hub.convos = Conversations(Path(tempfile.mkdtemp()))
        hub.minions = {"a": SimpleNamespace(id="a", driver="claude", cwd="", card="", note="",
                                            allowed_tools=[], name="A")}
        hub.sessions = {}
        hub.runs = runs.Runs()
        hub.flags = {}
        hub.state = {"state": "idle", "minion": None}
        hub.pending = None
        hub.voice_on = False
        self.hub = hub

    def tearDown(self) -> None:
        self.unlocked.stop()

    def test_plus_on_a_track_opens_a_conversation_in_it(self) -> None:
        tid = self.hub.track_act("a", "track-add", {"name": "Bug hunting", "note": "Reproduce first."})["track"]["id"]
        made = self.hub.new_conversation("a", tid)
        self.assertTrue(made["ok"])
        self.assertEqual(made["track"], tid)
        listed = self.hub.conversations("a")
        self.assertEqual([t["id"] for t in listed["tracks"]], [tid])

    def test_the_empty_one_the_user_is_in_takes_the_track(self) -> None:
        tid = self.hub.track_act("a", "track-add", {"name": "One"})["track"]["id"]
        plain = self.hub.new_conversation("a")["id"]
        self.assertEqual(self.hub.new_conversation("a", tid)["id"], plain)
        self.assertEqual(self.hub.convos.active("a")["track"], tid)

    def test_the_instructions_are_the_same_in_every_track(self) -> None:
        # A track switch must not change the cached start of
        # the prompt. Before, the track's name and line joined the note only in its own conversations.
        one = self.hub.track_act("a", "track-add", {"name": "Bug hunting", "note": "Reproduce first."})["track"]["id"]
        two = self.hub.track_act("a", "track-add", {"name": "Front end"})["track"]["id"]
        self.hub.new_conversation("a")
        plain = hub_module.Hub._note_for(self.hub, "a")
        self.hub.note_down("a", "you", "x")      # started: + makes a new one, not the same
        self.hub.new_conversation("a", one)
        in_one = hub_module.Hub._note_for(self.hub, "a")
        self.hub.note_down("a", "you", "y")
        self.hub.new_conversation("a", two)
        in_two = hub_module.Hub._note_for(self.hub, "a")
        self.assertEqual(plain, in_one)
        self.assertEqual(in_one, in_two)
        self.assertIn('"Bug hunting"', in_one)                 # the index names every track
        self.assertNotIn("Reproduce first.", in_one)           # its way of working is in its skill

    def test_the_track_rides_the_message_of_its_conversation_only(self) -> None:
        tid = self.hub.track_act("a", "track-add", {"name": "Bug hunting", "note": "Reproduce first."})["track"]["id"]
        self.hub.new_conversation("a")
        self.assertEqual(track_skills.turn_line(self.hub.convos.track_of("a")), "")
        self.hub.note_down("a", "you", "x")
        self.hub.new_conversation("a", tid)
        line = track_skills.turn_line(self.hub.convos.track_of("a"))
        self.assertIn('"Bug hunting"', line)
        self.assertIn(f"track-{tid}", line)

    def test_an_unknown_act_or_track_is_refused(self) -> None:
        self.assertFalse(self.hub.track_act("a", "nope", {})["ok"])
        self.assertFalse(self.hub.track_act("a", "track-remove", {"track": "nope"})["ok"])
        self.assertFalse(self.hub.new_conversation("a", "nope")["ok"])


class TrackLineThroughTheTurnTest(unittest.TestCase):
    """Through the hub's real turn path, with a fake engine (as tests/test_carried_summary.py)."""

    def setUp(self) -> None:
        from tests import test_task_store as store_tests
        store_tests.StoreTests.setUp(self)
        self._down = lambda: store_tests.StoreTests.tearDown(self)
        self.make_hub = lambda: store_tests.WorkerTests.make_hub(self)
        self.wait_done = lambda tid: store_tests.WorkerTests.wait_done(self, tid)

    def tearDown(self) -> None:
        self._down()

    def test_the_engine_gets_the_track_and_the_notebook_does_not(self) -> None:
        hub = self.make_hub()
        tid = hub.convos.add_track("a", "Bug hunting", "Reproduce first.")["id"]
        hub.convos.new("a", "claude", track=tid)
        sent = []

        def stream(prompt, *args, **kwargs):
            sent.append(prompt)
            yield {"kind": "text", "text": "ok"}
        hub.session_for = lambda _: SimpleNamespace(stream=stream, minion=SimpleNamespace(id="a"),
                                                    session_id="fake", started=True)
        task = hub.ask("a", "why does it crash?", request_id="t1")
        self.wait_done(task["id"])
        track = {"id": tid, "name": "Bug hunting", "note": "Reproduce first."}
        self.assertEqual(sent, [track_skills.turn_line(track) + "why does it crash?"])
        notes = hub.convos.active("a")["notes"]
        self.assertEqual([n["text"] for n in notes if n["who"] == "you"], ["why does it crash?"])


class TrackSkillsTest(unittest.TestCase):

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp())
        self.shelf = self.home / ".claude" / "skills"

    def test_each_track_is_a_skill_and_a_removed_one_goes(self) -> None:
        tracks = [{"id": "ab12cd34", "name": 'Say "hi"', "note": "Reproduce first."},
                  {"id": "ef56ab78", "name": "Front end", "note": ""}]
        self.assertEqual(sorted(track_skills.sync(str(self.home), tracks)), ["track-ab12cd34", "track-ef56ab78"])
        head = (self.shelf / "track-ab12cd34" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("name: track-ab12cd34", head)
        self.assertIn("Reproduce first.", head)
        self.assertEqual(skill_runtime._front_matter(head)["name"], "track-ab12cd34")
        self.assertEqual(track_skills.sync(str(self.home), tracks), [])        # nothing differs, nothing written
        self.assertEqual(track_skills.sync(str(self.home), tracks[1:]), ["track-ab12cd34"])
        self.assertFalse((self.shelf / "track-ab12cd34").exists())

    def test_an_edited_way_of_working_changes_the_version_the_message_names(self) -> None:
        # Live check after a mid-session edit the agent kept the skill it had read. The
        # version in the message is how it learns the one it holds is old.
        before = {"id": "ab12cd34", "name": "Cooking", "note": "Sign with -- kitchen desk"}
        after = {**before, "note": "Sign with -- pantry desk"}
        track_skills.sync(str(self.home), [before])
        old_line = track_skills.turn_line(before)
        track_skills.sync(str(self.home), [after])
        head = (self.shelf / "track-ab12cd34" / "SKILL.md").read_text(encoding="utf-8")
        new_line = track_skills.turn_line(after)
        self.assertNotEqual(track_skills.version_of(before), track_skills.version_of(after))
        self.assertIn(f"version {track_skills.version_of(after)}", new_line)
        self.assertNotIn(track_skills.version_of(before), new_line)
        self.assertIn(f"Version {track_skills.version_of(after)} ", head)
        self.assertIn("read the skill again", new_line)
        self.assertNotEqual(old_line, new_line)
        self.assertEqual(track_skills.turn_line(after), new_line)           # the same track, the same line

    def test_a_folder_that_is_not_ours_is_never_touched(self) -> None:
        mine = self.shelf / "track-ab12cd34"
        mine.mkdir(parents=True)
        (mine / "SKILL.md").write_text("their own", encoding="utf-8")
        track_skills.sync(str(self.home), [{"id": "ab12cd34", "name": "X"}])
        track_skills.sync(str(self.home), [])
        self.assertEqual((mine / "SKILL.md").read_text(encoding="utf-8"), "their own")

    def test_track_skills_are_not_slash_commands(self) -> None:
        track_skills.sync(str(self.home), [{"id": "ab12cd34", "name": "X"}])
        given = self.shelf / "pdf"
        given.mkdir(parents=True)
        (given / "SKILL.md").write_text("---\nname: pdf\ndescription: d\n---\n", encoding="utf-8")
        self.assertEqual([s["name"] for s in skill_runtime.given_to(str(self.home))], ["pdf"])


if __name__ == "__main__":
    unittest.main()
