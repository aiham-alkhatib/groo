"""Two sessions, one file.

The claim is by file, between every seat, of one minion or
of two. And of another minion the stopped one learns its name and the file, never
its conversation. What has to hold: the same file stops and asks; another file goes; a seat whose turn
has ended holds nothing; their goes, their waits for the other to let go; no answer, or a
wait that outlasts the other, is a no that says why; a stopped turn is not kept waiting.
And for the wiring: a turn stopped or over edits nothing and takes no
file; a stop in the same second as the other letting go, or as theirs, is still a stop.
"""
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

import file_claims
import hub as hub_module
from tests import test_task_store as store_tests
from tests.lang_fixture import in_arabic  # noqa: E402
from tests.test_runs import quiet_down

setUpModule = in_arabic


class Gate(unittest.TestCase):
    setUp = store_tests.StoreTests.setUp
    make_hub = store_tests.WorkerTests.make_hub

    def tearDown(self):
        quiet_down()
        store_tests.StoreTests.tearDown(self)

    def a_hub(self):
        hub = self.make_hub()
        hub.minions = {"a": SimpleNamespace(name="A"), "b": SimpleNamespace(name="Gamma")}
        mine, other = hub.convos.new("a", "claude"), hub.convos.new("a", "claude", activate=False)
        hub.convos.active("a")["title"] = "خطة الدفتر"
        self.seat = f"a@{other['id']}"
        hub.seats = {self.seat: 0.0}
        hub.sessions = {"a": SimpleNamespace(session_id="s-a"), self.seat: SimpleNamespace(session_id="s-seat"),
                        "b": SimpleNamespace(session_id="s-b")}
        # The hook only asks while a turn runs: every seat here is in one.
        self.turns = {key: hub.runs.start(key, f"r-{key}") for key in ("a", self.seat, "b")}
        self.events = []
        hub.publish = lambda kind, **data: self.events.append((kind, data))
        self.home = self.make_home()
        return hub

    def make_home(self):
        import tempfile
        return tempfile.mkdtemp()

    def edit(self, hub, session, name="plan.md", minion="a", tool="Edit"):
        return hub.file_gate(minion, session, tool, {"file_path": str(Path(self.home) / name)}, "")

    def in_background(self, hub, session, **kw):
        out = {}
        thread = threading.Thread(target=lambda: out.update(self.edit(hub, session, **kw)), daemon=True)
        thread.start()
        return thread, out

    def card(self, timeout=3.0):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            cards = [data for kind, data in self.events if kind == "conflict"]
            if cards:
                return cards[0]
            time.sleep(0.01)
        self.fail("no card")

    def done(self):
        return [data for kind, data in self.events if kind == "conflict-done"]

    # ---- free, or not ---------------------------------------------------------------------------

    def test_a_free_file_goes_and_is_held_for_the_turn(self):
        hub = self.a_hub()
        self.assertEqual("allow", self.edit(hub, "s-a")["decision"])
        self.assertEqual("allow", self.edit(hub, "s-a")["decision"], "its own file again")
        self.assertEqual(1, len(hub_module.file_claims_of(hub).held("a")))
        self.assertEqual([], self.events)

    def test_another_file_goes_without_asking(self):
        hub = self.a_hub()
        self.edit(hub, "s-a", "plan.md")
        self.assertEqual("allow", self.edit(hub, "s-seat", "notes.md")["decision"])
        self.assertEqual([], self.events)

    def test_what_is_not_a_seat_or_not_a_file_takes_no_part(self):
        hub = self.a_hub()
        self.edit(hub, "s-a")
        self.assertEqual("allow", self.edit(hub, "s-company")["decision"], "a session the panel does not seat")
        self.assertEqual("allow", hub.file_gate("a", "s-seat", "Read", {"file_path": "plan.md"})["decision"])
        self.assertEqual([], self.events)

    def test_a_notebook_is_claimed_by_its_own_field(self):
        hub = self.a_hub()
        path = str(Path(self.home) / "n.ipynb")
        hub.file_gate("a", "s-a", "NotebookEdit", {"notebook_path": path})
        self.assertEqual(hub_module.file_claims_of(hub).held("a"), [file_claims.key(path)])

    def test_a_turn_that_ends_lets_its_files_go(self):
        hub = self.a_hub()
        self.edit(hub, "s-a")
        hub_module.release_files(hub, "a")
        self.assertEqual("allow", self.edit(hub, "s-seat")["decision"])
        self.assertEqual([], self.events)

    # ---- the card and their answer ----------------------------------------------------------------

    def test_the_same_file_stops_and_asks_and_go_goes(self):
        hub = self.a_hub()
        self.edit(hub, "s-a")
        thread, out = self.in_background(hub, "s-seat")
        card = self.card()
        self.assertEqual((self.seat, "plan.md", "خطة الدفتر"), (card["seat"], card["file"], card["other_title"]))
        self.assertTrue(thread.is_alive(), "it waits for them")
        waiting = hub.conflicts_waiting()
        self.assertEqual([(card["id"], None)], [(c["id"], c["answer"]) for c in waiting], "a page opened now shows it")
        self.assertTrue(hub.answer_conflict(card["id"], "go")["ok"])
        thread.join(3)
        self.assertEqual("allow", out["decision"])
        self.assertEqual("go", self.done()[0]["outcome"])
        self.assertFalse(hub.answer_conflict(card["id"], "wait")["ok"], "answered once")
        self.assertEqual([], hub.conflicts_waiting())

    def test_the_other_letting_go_while_the_user_has_not_answered_goes(self):
        hub = self.a_hub()
        self.edit(hub, "s-a")
        thread, out = self.in_background(hub, "s-seat")
        self.card()
        hub_module.release_files(hub, "a")
        thread.join(3)
        self.assertEqual(("allow", "freed"), (out["decision"], self.done()[0]["outcome"]))

    def test_wait_goes_when_the_other_lets_go(self):
        hub = self.a_hub()
        self.edit(hub, "s-a")
        thread, out = self.in_background(hub, "s-seat")
        card = self.card()
        hub.answer_conflict(card["id"], "wait")
        time.sleep(0.2)
        self.assertTrue(thread.is_alive(), "«استنّى» waits")
        self.assertEqual("wait", hub.conflicts_waiting()[0]["answer"], "a page opened now shows it waiting")
        hub_module.release_files(hub, "a")
        thread.join(3)
        self.assertEqual(("allow", "waited"), (out["decision"], self.done()[0]["outcome"]))

    def test_no_answer_in_time_is_a_no_that_says_why(self):
        hub = self.a_hub()
        claims = hub_module.file_claims_of(hub)
        file = file_claims.key("plan.md", self.home)
        claims.claim("a", file)
        out = hub._file_conflict(self.seat, "a", file, "plan.md", wait=0.3)
        self.assertEqual("deny", out["decision"])
        self.assertIn("plan.md", out["reason"])
        self.assertIn("did not answer", out["reason"])
        self.assertEqual("unanswered", self.done()[0]["outcome"])
        self.assertEqual([], claims.held(self.seat), "nothing taken")

    def test_a_wait_that_outlasts_the_other_is_a_no(self):
        hub = self.a_hub()
        claims = hub_module.file_claims_of(hub)
        file = file_claims.key("plan.md", self.home)
        claims.claim("a", file)
        threading.Timer(0.1, lambda: hub.answer_conflict(self.card()["id"], "wait")).start()
        out = hub._file_conflict(self.seat, "a", file, "plan.md", wait=0.5)
        self.assertEqual(("deny", "still"), (out["decision"], self.done()[0]["outcome"]))
        self.assertIn("still editing", out["reason"])

    def test_a_stopped_turn_is_not_kept_waiting(self):
        hub = self.a_hub()
        self.edit(hub, "s-a")
        thread, out = self.in_background(hub, "s-seat")
        self.card()
        self.turns[self.seat].cancel.set()
        thread.join(3)
        self.assertEqual(("deny", "stopped"), (out["decision"], self.done()[0]["outcome"]))

    # ---- a turn that is over ---------------------------------------------------------

    def test_a_stopped_turn_edits_nothing_and_takes_no_file(self):
        hub = self.a_hub()
        self.turns[self.seat].cancel.set()
        self.assertEqual("deny", self.edit(hub, "s-seat")["decision"])
        self.assertEqual([], hub_module.file_claims_of(hub).held(self.seat))
        self.assertEqual("allow", self.edit(hub, "s-a")["decision"], "nothing left held for the other")

    def test_a_late_ask_after_the_turn_ended_takes_no_file(self):
        hub = self.a_hub()
        hub.runs.finish(self.seat, f"r-{self.seat}")
        hub_module.release_files(hub, self.seat)
        self.assertEqual("deny", self.edit(hub, "s-seat")["decision"])
        self.assertEqual([], hub_module.file_claims_of(hub).held(self.seat),
                         "held until its next turn ended, stopping the other seat meanwhile")

    def test_a_stop_as_the_other_lets_go_is_still_a_stop(self):
        hub = self.a_hub()
        claims = hub_module.file_claims_of(hub)
        file = file_claims.key("plan.md", self.home)
        self.turns[self.seat].cancel.set()          # both have happened by the time it looks
        out = hub._file_conflict(self.seat, "a", file, "plan.md", wait=1.0)
        self.assertEqual(("deny", "stopped"), (out["decision"], self.done()[0]["outcome"]))
        self.assertEqual([], claims.held(self.seat))

    def test_a_stop_as_the_user_says_go_is_still_a_stop(self):
        hub = self.a_hub()
        claims = hub_module.file_claims_of(hub)
        file = file_claims.key("plan.md", self.home)
        claims.claim("a", file)
        thread = threading.Thread(target=lambda: hub._file_conflict(self.seat, "a", file, "plan.md", wait=3.0),
                                  daemon=True)
        thread.start()
        card = self.card()
        with claims.changed:                    # both land before it wakes to look
            self.turns[self.seat].cancel.set()
            hub.answer_conflict(card["id"], "go")
        thread.join(3)
        self.assertEqual("stopped", self.done()[0]["outcome"])
        self.assertEqual([], claims.held(self.seat), "«كمّل» for a stopped turn takes nothing")

    def test_a_turn_gone_ends_the_card_now(self):
        hub = self.a_hub()
        claims = hub_module.file_claims_of(hub)
        file = file_claims.key("plan.md", self.home)
        claims.claim("a", file)
        threading.Timer(0.1, lambda: hub.runs.drop(self.seat)).start()
        began = time.monotonic()
        out = hub._file_conflict(self.seat, "a", file, "plan.md", wait=5.0)
        self.assertEqual(("deny", "stopped"), (out["decision"], self.done()[0]["outcome"]))
        self.assertLess(time.monotonic() - began, 2.0, "not the whole wait")

    # ---- what the stopped one learns of the other -----------------------------------------------

    def test_of_its_own_minion_it_learns_the_topic(self):
        hub = self.a_hub()
        claims = hub_module.file_claims_of(hub)
        file = file_claims.key("plan.md", self.home)
        claims.claim("a", file)
        out = hub._file_conflict(self.seat, "a", file, "plan.md", wait=0.1)
        self.assertIn("خطة الدفتر", out["reason"])

    def test_of_another_minion_its_name_and_the_file_and_nothing_else(self):
        hub = self.a_hub()
        hub.convos.new("b", "claude")
        hub.convos.active("b")["title"] = "قضية سرّية"
        hub.convos.active("b")["notes"] = [{"who": "you", "text": "طلب خاص"}]
        self.edit(hub, "s-b", minion="b")
        thread, out = self.in_background(hub, "s-seat")
        card = self.card()
        self.assertEqual("Gamma", card["other_name"])
        self.assertNotIn("other_title", card)
        hub_module.release_files(hub, "b")
        thread.join(3)
        text = repr(self.events) + out["reason"]
        self.assertNotIn("قضية سرّية", text)
        self.assertNotIn("طلب خاص", text)
        self.assertIn("Gamma", out["reason"])
        self.assertIn("plan.md", out["reason"])

    def test_a_card_never_says_the_folder(self):
        hub = self.a_hub()
        self.edit(hub, "s-a")
        thread, _ = self.in_background(hub, "s-seat")
        card = self.card()
        hub.answer_conflict(card["id"], "go")
        thread.join(3)
        self.assertNotIn(self.home, repr(self.events))


class Turn(unittest.TestCase):
    """A turn that ends -- however it ends -- lets its files go."""
    setUp = store_tests.StoreTests.setUp
    make_hub = store_tests.WorkerTests.make_hub
    wait_done = store_tests.WorkerTests.wait_done

    def tearDown(self):
        quiet_down()
        store_tests.StoreTests.tearDown(self)

    def test_the_files_go_when_the_turn_ends(self):
        hub = self.make_hub()
        file = file_claims.key("plan.md", "C:/somewhere")

        def stream(*args, **kwargs):
            hub_module.file_claims_of(hub).claim("a", file)
            yield {"kind": "text", "text": "done"}

        hub.session_for = lambda _: SimpleNamespace(stream=stream, minion=SimpleNamespace(id="a"), session_id="s")
        task = hub.ask("a", "edit it")
        self.wait_done(task["id"])
        self.assertEqual([], hub_module.file_claims_of(hub).held("a"))

    def test_and_when_it_fails(self):
        hub = self.make_hub()
        file = file_claims.key("plan.md", "C:/somewhere")

        def stream(*args, **kwargs):
            hub_module.file_claims_of(hub).claim("a", file)
            raise RuntimeError("the engine fell over")
            yield  # noqa -- a generator

        hub.session_for = lambda _: SimpleNamespace(stream=stream, minion=SimpleNamespace(id="a"), session_id="s")
        task = hub.ask("a", "edit it")
        self.wait_done(task["id"])
        self.assertEqual([], hub_module.file_claims_of(hub).held("a"))


if __name__ == "__main__":
    unittest.main()
