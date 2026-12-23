"""Several conversations per minion (phase 3).

Pins what the user decided: the notebook survives a restart, each conversation keeps
its engine, the title is their first sentence, nothing disappears unless the user
deletes it, and a conversation from before this store is kept as the first row.

Run with: python -m unittest tests.test_conversations
"""
from __future__ import annotations

import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import hub as hub_module                                        # noqa: E402
import runs
from conversations import Conversations, TITLE_CHARS            # noqa: E402


def line(who, text):
    return {"id": text, "who": who, "text": text, "at": 0}


class StoreTest(unittest.TestCase):

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp())
        self.store = Conversations(self.root)

    def test_the_notebook_survives_a_restart(self) -> None:
        self.store.add_note("a", line("you", "مرحبا"), "claude")
        self.store.add_note("a", line("a", "أهلين"), "claude")
        again = Conversations(self.root)
        self.assertEqual([n["text"] for n in again.active("a")["notes"]], ["مرحبا", "أهلين"])

    def test_title_is_their_first_sentence_cut_short(self) -> None:
        self.store.add_note("a", line("a", "المينيون حكى أول"), "claude")
        self.store.add_note("a", line("you", "كلمة " * 40), "claude")
        self.store.add_note("a", line("you", "تانية"), "claude")
        title = self.store.active("a")["title"]
        self.assertTrue(title.startswith("كلمة"))
        self.assertLessEqual(len(title), TITLE_CHARS)

    def test_a_new_one_leaves_the_old_in_the_list(self) -> None:
        self.store.add_note("a", line("you", "الأولى"), "claude")
        first = self.store.active("a")["id"]
        self.store.new("a", "claude")
        rows = self.store.listing("a")
        self.assertEqual({r["id"] for r in rows} - {first}, {self.store.active("a")["id"]})
        self.assertEqual([r["active"] for r in rows if r["id"] == first], [False])

    def test_an_empty_one_is_listed_only_while_open(self) -> None:
        self.store.add_note("a", line("you", "الأولى"), "claude")
        first = self.store.active("a")["id"]
        self.store.new("a", "claude")
        self.store.open("a", first)
        self.assertEqual([r["id"] for r in self.store.listing("a")], [first])

    def test_a_started_conversation_goes_with_the_engine(self) -> None:
        #. Until then the switch opened a new, empty one.
        self.store.add_note("a", line("you", "على كلود"), "claude")
        self.store.add_note("a", line("a", "جواب كلود"), "claude")
        self.store.add_note("a", line("tool", "سطر اللوحة"), "claude")
        self.store.set_session("a", "claude", "s1")
        old = self.store.active("a")["id"]
        moved = self.store.set_driver("a", "codex")
        self.assertEqual(moved["id"], old)
        self.assertEqual((moved["driver"], moved["session"]), ("codex", None))
        self.assertEqual(moved["carried"], "User: على كلود\n\nYou: جواب كلود")
        self.assertEqual(len(self.store.listing("a")), 1)

    def test_a_waiting_summary_is_kept_ahead_of_the_lines(self) -> None:
        self.store.add_note("a", line("you", "بعد الضغط"), "claude")
        self.store.compacted("a", None, carried="SUMMARY")
        moved = self.store.set_driver("a", "codex")
        self.assertEqual(moved["carried"], "SUMMARY\n\nUser: بعد الضغط")

    def test_there_and_back_with_no_turn_carries_the_lines_once(self) -> None:
        # Measured live Claude to Codex and back carried every line twice.
        self.store.add_note("a", line("you", "سؤال"), "claude")
        self.store.compacted("a", None, carried="SUMMARY")
        self.store.set_driver("a", "codex")
        back = self.store.set_driver("a", "claude")
        self.assertEqual(back["carried"], "SUMMARY\n\nUser: سؤال")
        self.assertEqual(self.store.take_carried("a"), "SUMMARY\n\nUser: سؤال")
        self.assertNotIn("carried_summary", self.store.active("a"))

    def test_what_is_carried_is_the_newest_lines_within_the_budget(self) -> None:
        import conversations
        with mock.patch.object(conversations, "CARRY_CHARS", 40):
            for n in range(5):
                self.store.add_note("a", line("you", f"line-{n}-" + "x" * 10), "claude")
            self.store.set_session("a", "claude", "s1")
            carried = self.store.set_driver("a", "codex")["carried"]
        self.assertTrue(carried.startswith("[… earlier lines left out]"))
        self.assertIn("line-4-", carried)
        self.assertNotIn("line-0-", carried)
        self.assertLessEqual(len(carried.split("\n\n", 1)[1]), 40)

    def test_a_seat_still_refuses_another_engine(self) -> None:
        convo = self.store.new("a", "claude", activate=False)
        seat = f"a@{convo['id']}"
        self.store.add_note(seat, line("you", "hi"), "claude")
        with self.assertRaises(ValueError):
            self.store.set_driver(seat, "codex")

    def test_an_empty_conversation_just_takes_the_engine(self) -> None:
        convo = self.store.new("a", "claude")
        self.assertEqual(self.store.set_driver("a", "codex")["id"], convo["id"])

    def test_compacting_keeps_the_conversation(self) -> None:
        self.store.add_note("a", line("you", "طويلة"), "claude")
        self.store.set_session("a", "claude", "big")
        before = self.store.active("a")["id"]
        self.store.compacted("a", None)
        after = self.store.active("a")
        self.assertEqual(after["id"], before)
        self.assertEqual(after["compactions"], 1)
        self.assertEqual(len(after["notes"]), 1)

    def test_only_a_delete_removes_one(self) -> None:
        self.store.add_note("a", line("you", "امسحها"), "claude")
        cid = self.store.active("a")["id"]
        self.store.delete("a", cid)
        self.assertEqual(self.store.listing("a"), [])
        self.assertIsNone(self.store.active("a"))
        with self.assertRaises(ValueError):
            self.store.delete("a", cid)

    def test_ids_cannot_walk_out_of_the_folder(self) -> None:
        for bad in ("../x", "a/b", "..", "x.json"):
            with self.assertRaises(ValueError):
                self.store.open("a", bad)

    def test_an_old_session_is_adopted_once(self) -> None:
        self.store.adopt("a", "claude", "old")
        self.store.adopt("a", "claude", "again")
        rows = self.store.listing("a")
        self.assertEqual(len(rows), 1)
        self.assertEqual(self.store.active("a")["session"], "old")


class HubConversationTest(unittest.TestCase):

    def make(self):
        hub = hub_module.Hub.__new__(hub_module.Hub)
        hub.convos = Conversations(Path(tempfile.mkdtemp()))
        hub.minions = {"a": SimpleNamespace(id="a", driver="claude")}
        hub.sessions = {}
        hub.runs = runs.Runs()
        hub.flags = {}
        hub.state = {"state": "idle", "minion": None}
        hub.pending = None
        return hub

    def test_new_open_and_delete(self) -> None:
        hub = self.make()
        hub.note_down("a", "you", "الأولى")
        first = hub.convos.active("a")["id"]
        self.assertTrue(hub.new_conversation("a")["ok"])
        self.assertEqual(hub.page("a"), [])
        opened = hub.open_conversation("a", first)
        self.assertEqual([n["text"] for n in opened["notes"]], ["الأولى"])
        self.assertTrue(hub.delete_conversation("a", first)["ok"])
        self.assertEqual(hub.page("a"), [])

    def test_a_new_one_on_an_empty_one_is_the_same_one(self) -> None:
        hub = self.make()
        one = hub.new_conversation("a")["id"]
        self.assertEqual(hub.new_conversation("a")["id"], one)

    def test_nothing_changes_under_a_working_minion(self) -> None:
        hub = self.make()
        hub.note_down("a", "you", "شغّال")
        hub.runs.start("a", "run-1")           # this minion is mid-run
        self.assertFalse(hub.new_conversation("a")["ok"])
        hub.runs.finish("a", "run-1")
        self.assertTrue(hub.new_conversation("a")["ok"])

    def test_nothing_changes_under_a_compacting_conversation(self) -> None:
        """T2:.
        Measured on a trial copy: the auto-compaction after a big turn holds no run, so the move went
        through -- the ball went on thinking in a conversation that was not, and the compaction landed
        on the one the user moved to (its counter and its line). A compaction is work."""
        hub = self.make()
        hub.note_down("a", "you", "الأولى")
        first = hub.convos.active("a")["id"]
        self.assertTrue(hub.new_conversation("a")["ok"])
        hub.note_down("a", "you", "التانية")
        hub._compacting = {"a"}                # _compact_behind holds this while it runs
        self.assertFalse(hub.open_conversation("a", first)["ok"])
        self.assertFalse(hub.new_conversation("a")["ok"])
        self.assertFalse(hub.delete_conversation("a", hub.convos.active("a")["id"])["ok"])
        hub._compacting = set()
        self.assertTrue(hub.open_conversation("a", first)["ok"])

    # ---- Mueller's stuck question ----------------------------------------

    def quiet(self, hub):
        """set_flags and the task store, without a panel to tell."""
        hub.publish = lambda *a, **k: None
        hub.tasks = SimpleNamespace(update=lambda *a, **k: None)
        return hub

    def test_a_question_waiting_on_them_does_not_hold_the_conversation(self) -> None:
        hub = self.quiet(self.make())
        hub.note_down("a", "you", "شو نعمل؟")
        hub.runs.start("a", "run-1")
        hub.runs.set_state("run-1", runs.WAITING_FOR_USER, question="q-1")
        hub.flags["a"] = {"working": False, "speaking": False, "listening": False, "waiting": True}
        self.assertTrue(hub.new_conversation("a")["ok"])
        # And it stops waiting: the question is not in the conversation on screen any more.
        self.assertFalse(hub.runs.working("a"))
        self.assertFalse(hub.flags["a"]["waiting"])

    def test_opening_the_same_conversation_keeps_the_question_waiting(self) -> None:
        hub = self.quiet(self.make())
        hub.note_down("a", "you", "شو نعمل؟")
        here = hub.convos.active("a")["id"]
        hub.runs.start("a", "run-1")
        hub.runs.set_state("run-1", runs.WAITING_FOR_USER, question="q-1")
        self.assertTrue(hub.open_conversation("a", here)["ok"])
        self.assertTrue(hub.runs.working("a"))

    def test_the_end_of_a_turn_does_not_split_a_conversation_marked_with_another_engine(self) -> None:
        hub = self.make()
        hub.convos.new("a", "antigravity", session="old-agy")
        hub.note_down("a", "you", "الحديث كلّه هون")
        before = hub.convos.active("a")["id"]
        hub.sessions = {"a": SimpleNamespace(driver=SimpleNamespace(name="claude"))}
        with mock.patch.object(hub_module, "STATE_FILE", Path(tempfile.mkdtemp()) / "sessions.json"):
            hub._remember("a", "claude-1")
        after = hub.convos.active("a")
        self.assertEqual(after["id"], before)
        self.assertEqual((after["driver"], after["session"]), ("claude", "claude-1"))
        self.assertEqual(len(hub.convos.listing("a")), 1)

    def test_a_conversation_on_a_retired_engine_opens_on_the_current_one(self) -> None:
        hub = self.make()
        hub.convos.new("a", "antigravity", session="old-agy")
        hub.note_down("a", "you", "قديمة")
        old = hub.convos.active("a")["id"]
        hub.new_conversation("a")
        opened = hub.open_conversation("a", old)      # antigravity is no engine of the open edition
        self.assertTrue(opened["ok"], opened)
        self.assertEqual([n["text"] for n in opened["notes"]], ["قديمة"])
        self.assertEqual((opened["driver"], hub.minions["a"].driver), ("claude", "claude"))


if __name__ == "__main__":
    unittest.main()
