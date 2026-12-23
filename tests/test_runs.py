"""Several minions at once: what each one's run may and may not do to the others.

Four things are pinned here, because all four were broken in the same way --
one global standing in for something that was never one:

  * two minions work at the same time, and a stop for one is not a stop for the other
  * words sent while a minion works join its run instead of cancelling it
  * an answer to a question card reaches the run that asked, even while that minion is "working"
  * a run belongs to the backend, not to whatever is on screen

No provider, no audio, no user files: the stream is a generator in the test.
"""
import json
import threading
import time
import unittest
from types import SimpleNamespace

import runs
from tests import test_task_store as store_tests
from tests.lang_fixture import in_arabic  # noqa: E402

setUpModule = in_arabic

ASK_LINE = ('[[سؤال: {"q": "أي واحد؟", "options": [{"label": "الأول"}, {"label": "التاني"}]}]]')


def quiet_down():
    """Wait for every turn thread to finish before the journal closes under it.

    Without this a run that was still going when a test ended kept writing to a database its
    teardown had already closed -- noise in the output that looks like a failure and is not.
    """
    for worker in threading.enumerate():
        if worker.name.startswith("turn-"):
            worker.join(5)


def a_session(stream, minion_id="a"):
    return SimpleNamespace(stream=stream, minion=SimpleNamespace(id=minion_id), session_id="fake")


class RunsRegistry(unittest.TestCase):
    """The registry alone: the part that has no threads in it."""

    def test_each_minion_gets_its_own_worker(self):
        registry = runs.Runs()
        self.assertIsNot(registry.worker("a"), registry.worker("b"))
        self.assertIs(registry.worker("a"), registry.worker("a"))

    def test_a_late_finish_cannot_end_the_run_that_replaced_it(self):
        registry = runs.Runs()
        registry.start("a", "one")
        second = registry.start("a", "two")
        self.assertIsNone(registry.finish("a", "one"))
        self.assertTrue(second.working)

    def test_cancelling_one_minion_leaves_the_other_alone(self):
        registry = runs.Runs()
        first, second = registry.start("a", "one"), registry.start("b", "two")
        registry.cancel("a")
        self.assertTrue(first.cancel.is_set())
        self.assertFalse(second.cancel.is_set())

    def test_waiting_for_an_answer_is_still_working(self):
        registry = runs.Runs()
        run = registry.start("a", "one")
        registry.set_state(run.id, runs.WAITING_FOR_USER, question="q1")
        self.assertTrue(registry.working("a"))
        self.assertEqual("q1", registry.of("a").question)


class Concurrency(unittest.TestCase):
    setUp = store_tests.StoreTests.setUp

    def tearDown(self):
        quiet_down()
        store_tests.StoreTests.tearDown(self)
    make_hub = store_tests.WorkerTests.make_hub
    wait_done = store_tests.WorkerTests.wait_done

    def hub_for(self, *minions):
        hub = self.make_hub()
        hub.minions = {m: SimpleNamespace(name=m.upper(), model="fake") for m in minions}
        return hub

    def test_two_minions_work_at_the_same_time(self):
        hub = self.hub_for("a", "b")
        running = {m: threading.Event() for m in ("a", "b")}
        release = threading.Event()

        def stream(text, *args, minion="a", **kwargs):
            running[minion].set()
            self.assertTrue(release.wait(5))
            yield {"kind": "text", "text": f"{minion} done"}

        hub.session_for = lambda who: a_session(
            lambda *args, **kwargs: stream(*args, minion=who, **kwargs), who)
        first = hub.ask("a", "long one")
        self.assertTrue(running["a"].wait(2))
        second = hub.ask("b", "another")
        # B did not have to wait for A, and neither one is the other's task.
        self.assertTrue(running["b"].wait(2))
        self.assertNotEqual(first["id"], second["id"])
        self.assertTrue(hub.runs.working("a"))
        self.assertTrue(hub.runs.working("b"))
        self.assertEqual({"a", "b"}, {run.minion for run in hub.runs.active()})
        release.set()
        self.wait_done(first["id"])
        self.wait_done(second["id"])
        self.assertEqual("completed", self.store.get(first["id"])["state"])
        self.assertEqual("completed", self.store.get(second["id"])["state"])

    def test_stopping_one_minion_does_not_stop_the_other(self):
        hub = self.hub_for("a", "b")
        started = {m: threading.Event() for m in ("a", "b")}
        release = threading.Event()
        stopped = []
        hub.sessions = {m: SimpleNamespace(stop=lambda m=m: stopped.append(m)) for m in ("a", "b")}

        def stream(text, *args, minion="a", cancel=None, **kwargs):
            started[minion].set()
            release.wait(5)
            if cancel is not None and cancel.is_set():
                return
            yield {"kind": "text", "text": "done"}

        hub.session_for = lambda who: a_session(
            lambda *args, **kwargs: stream(*args, minion=who, **kwargs), who)
        first = hub.ask("a", "one")
        second = hub.ask("b", "two")
        self.assertTrue(started["a"].wait(2) and started["b"].wait(2))
        hub.stop_turn("a")
        self.assertTrue(hub.runs.of("a").cancel.is_set())
        self.assertFalse(hub.runs.of("b").cancel.is_set())
        self.assertEqual(["a"], stopped)
        release.set()
        self.wait_done(first["id"])
        self.wait_done(second["id"])
        self.assertEqual("cancelled", self.store.get(first["id"])["state"])
        self.assertEqual("completed", self.store.get(second["id"])["state"])

    def test_every_event_of_a_turn_names_its_minion_and_its_run(self):
        hub = self.hub_for("a", "b")
        seen = []
        hub.publish = lambda kind, **data: seen.append((kind, data))
        hub.session_for = lambda who: a_session(
            lambda *a, **k: iter([{"kind": "tool", "tool": "Read", "detail": "x"},
                                  {"kind": "text", "text": "خلصت"}]), who)
        task = hub.ask("a", "go")
        self.wait_done(task["id"])
        carried = [data for kind, data in seen if kind in ("activity", "said", "state")]
        self.assertTrue(carried)
        for data in carried:
            self.assertEqual("a", data.get("minion"))
        self.assertTrue(any(data.get("run_id") == task["id"] for _, data in seen))


class WordsWhileItWorks(unittest.TestCase):
    """Another instruction mid-task must not cancel it or start over."""

    setUp = store_tests.StoreTests.setUp

    def tearDown(self):
        quiet_down()
        store_tests.StoreTests.tearDown(self)
    make_hub = store_tests.WorkerTests.make_hub
    wait_done = store_tests.WorkerTests.wait_done

    def test_a_second_message_joins_the_run_and_arrives_next_turn(self):
        hub = self.make_hub()
        started, release = threading.Event(), threading.Event()
        said = []

        def stream(text, *args, **kwargs):
            said.append(text)
            if len(said) == 1:
                started.set()
                release.wait(5)
            yield {"kind": "text", "text": "تمام"}

        hub.session_for = lambda _: a_session(stream)
        task = hub.ask("a", "ابنِ صفحة الإعدادات")
        self.assertTrue(started.wait(2))
        joined = hub.ask("a", "وخليها تشتغل عالموبايل")
        # Same run, still running, nothing cancelled and nothing started over.
        self.assertEqual(task["id"], joined["id"])
        self.assertFalse(hub.runs.of("a").cancel.is_set())
        self.assertEqual("running", self.store.get(task["id"])["state"])
        pending = self.store.get(task["id"])["guidance"]
        self.assertEqual(["pending"], [g["state"] for g in pending])
        release.set()
        self.wait_done(task["id"])
        guidance = self.store.get(task["id"])["guidance"][0]
        self.wait_done(guidance["task_id"])
        self.assertEqual(2, len(said))
        self.assertIn("عالموبايل", said[1])
        self.assertEqual("queued", guidance["state"])

    def test_the_words_are_written_down_when_they_are_sent(self):
        hub = self.make_hub()
        started, release = threading.Event(), threading.Event()

        def stream(text, *args, **kwargs):
            started.set()
            release.wait(5)
            yield {"kind": "text", "text": "تمام"}

        hub.session_for = lambda _: a_session(stream)
        task = hub.ask("a", "الأولى")
        self.assertTrue(started.wait(2))
        hub.ask("a", "التانية وهو عم يشتغل")
        lines = [note["text"] for note in hub.page("a")]
        self.assertIn("التانية وهو عم يشتغل", lines)
        release.set()
        self.wait_done(task["id"])


class AnswerRouting(unittest.TestCase):
    """An answer is not a new task, and it goes to the run that asked for it."""

    setUp = store_tests.StoreTests.setUp

    def tearDown(self):
        quiet_down()
        store_tests.StoreTests.tearDown(self)
    make_hub = store_tests.WorkerTests.make_hub
    wait_done = store_tests.WorkerTests.wait_done

    def asked(self, hub, minion="a"):
        """Run one turn that ends in a question card, and hand back (task, question id)."""
        hub.session_for = lambda who=minion: a_session(
            lambda *a, **k: iter([{"kind": "text", "text": "بسألك.\n" + ASK_LINE}]), minion)
        task = hub.ask(minion, "شو رأيك؟")
        self.wait_done(task["id"])
        card = next(note for note in hub.page(minion) if note["who"] == "ask")
        return task, card["id"]

    def test_a_question_leaves_the_run_waiting_not_finished(self):
        hub = self.make_hub()
        task, question = self.asked(hub)
        run = hub.runs.of("a")
        self.assertEqual(runs.WAITING_FOR_USER, run.state)
        self.assertEqual(question, run.question)
        self.assertEqual("waiting_user", self.store.get(task["id"])["state"])
        self.assertTrue(hub.flags_of("a")["waiting"])
        self.assertFalse(hub.flags_of("a")["working"])

    def test_the_question_comes_after_the_words_that_lead_to_it(self):
        
        hub = self.make_hub()
        self.asked(hub)
        whos = [note["who"] for note in hub.page("a")]
        self.assertEqual("ask", whos[-1])      # the words before the card must not come after it

    def test_the_answer_is_taken_while_the_minion_still_counts_as_working(self):
        hub = self.make_hub()
        task, question = self.asked(hub)
        self.assertTrue(hub.runs.working("a"))        # an answer must be taken even so
        said = []
        hub.session_for = lambda _: a_session(
            lambda text, *a, **k: (said.append(text), iter([{"kind": "text", "text": "تمام"}]))[1])
        out = hub.answer("a", question, [["الأول"]], "الأول")
        self.assertTrue(out["ok"])
        self.wait_done(out["task"]["id"])
        self.assertEqual(["الأول"], said)
        card = next(note for note in hub.page("a") if note["id"] == question)
        self.assertEqual([["الأول"]], card["answers"])

    def test_once_answered_it_stops_waiting(self):
        """`waiting` set by the question must be cleared by the answer, not only by leaving the
        conversation, or the minion shows "thinking" and "waiting on you" together, and "waiting"
        for good once done."""
        hub = self.make_hub()
        task, question = self.asked(hub)
        seen = []
        hub.session_for = lambda _: a_session(
            lambda *a, **k: (seen.append(hub.flags_of("a")), iter([{"kind": "text", "text": "تمام"}]))[1])
        out = hub.answer("a", question, [["الأول"]], "الأول")
        self.wait_done(out["task"]["id"])
        self.assertFalse(seen[0]["waiting"])         # working on the answer, not waiting on them
        self.assertTrue(seen[0]["working"])
        quiet_down()
        self.assertFalse(hub.flags_of("a")["waiting"])
        self.assertFalse(hub.flags_of("a")["working"])

    def test_an_answer_carrying_another_minions_run_is_refused(self):
        hub = self.make_hub()
        hub.minions["b"] = SimpleNamespace(name="B", model="fake")
        task, question = self.asked(hub)
        other = hub.runs.start("b", "run-of-b")
        out = hub.answer("a", question, [["الأول"]], "الأول", run_id=other.id)
        self.assertFalse(out["ok"])
        # and nothing was delivered to either of them
        self.assertEqual(runs.WAITING_FOR_USER, hub.runs.of("a").state)

    def test_an_answer_that_names_its_own_run_is_delivered(self):
        hub = self.make_hub()
        task, question = self.asked(hub)
        run_id = hub.runs.of("a").id
        hub.session_for = lambda _: a_session(
            lambda *a, **k: iter([{"kind": "text", "text": "تمام"}]))
        out = hub.answer("a", question, [["التاني"]], "التاني", run_id=run_id)
        self.assertTrue(out["ok"])
        self.assertEqual(run_id, out["run_id"])
        self.wait_done(out["task"]["id"])

    def test_words_sent_while_it_asked_ride_along_with_the_answer(self):
        hub = self.make_hub()
        task, question = self.asked(hub)
        said = []
        hub.session_for = lambda _: a_session(
            lambda text, *a, **k: (said.append(text), iter([{"kind": "text", "text": "تمام"}]))[1])
        self.store.guide(task["id"], "a", "وخلي بالك من الموبايل", "extra-1")
        out = hub.answer("a", question, [["الأول"]], "الأول")
        self.wait_done(out["task"]["id"])
        self.assertEqual(1, len(said))
        self.assertIn("الأول", said[0])
        self.assertIn("الموبايل", said[0])


class ScreenIsNotState(unittest.TestCase):
    """Items four, seven and eight: what the page does never ends a run."""

    setUp = store_tests.StoreTests.setUp

    def tearDown(self):
        quiet_down()
        store_tests.StoreTests.tearDown(self)
    make_hub = store_tests.WorkerTests.make_hub
    wait_done = store_tests.WorkerTests.wait_done

    def test_the_backend_can_say_what_is_running_after_a_reload(self):
        hub = self.make_hub()
        started, release = threading.Event(), threading.Event()

        def stream(text, *args, **kwargs):
            started.set()
            release.wait(5)
            yield {"kind": "text", "text": "تمام"}

        hub.session_for = lambda _: a_session(stream)
        task = hub.ask("a", "شغل طويل")
        self.assertTrue(started.wait(2))
        now = hub.runs_now()
        self.assertEqual(1, len(now))
        self.assertEqual({"a"}, {row["minion"] for row in now})
        self.assertEqual(task["id"], now[0]["run_id"])
        self.assertTrue(now[0]["working"])
        release.set()
        self.wait_done(task["id"])
        self.assertEqual([], hub.runs_now())

    def test_watching_another_minion_does_not_touch_a_run(self):
        hub = self.make_hub()
        hub.minions["b"] = SimpleNamespace(name="B", model="fake")
        started, release = threading.Event(), threading.Event()

        def stream(text, *args, **kwargs):
            started.set()
            release.wait(5)
            yield {"kind": "text", "text": "تمام"}

        hub.session_for = lambda _: a_session(stream)
        task = hub.ask("a", "شغل طويل")
        self.assertTrue(started.wait(2))
        hub.watching = "b"                      # the user walked over to another minion
        self.assertTrue(hub.runs.working("a"))
        self.assertFalse(hub.runs.of("a").cancel.is_set())
        release.set()
        self.wait_done(task["id"])
        self.assertEqual("completed", self.store.get(task["id"])["state"])

    def test_speaking_does_not_clear_working(self):
        hub = self.make_hub()
        hub.set_state("thinking", "a")
        hub.set_flags("a", speaking=True)
        facts = hub.flags_of("a")
        self.assertTrue(facts["working"] and facts["speaking"])
        hub.set_flags("a", speaking=False)
        self.assertTrue(hub.flags_of("a")["working"])

    def test_a_state_with_nobody_on_it_erases_nothing(self):
        hub = self.make_hub()
        hub.set_state("thinking", "a")
        hub.set_state("idle", None)
        self.assertTrue(hub.flags_of("a")["working"])

    def test_working_does_not_close_the_microphone(self):
        """What ends listening is the microphone closing, not the run saying it is working.

        Antigravity made the three words exclusive again, so `thinking` erased
        `listening`: the button went back to with the microphone still open, and the
        thinking_listening mood it had just added to the ball could never be reached.
        """
        hub = self.make_hub()
        hub.set_state("listening", "a")
        hub.set_state("thinking", "a")
        facts = hub.flags_of("a")
        self.assertTrue(facts["working"])
        self.assertTrue(facts["listening"])
        hub.set_flags("a", listening=False)          # the ear, when it lets go
        self.assertFalse(hub.flags_of("a")["listening"])
        self.assertTrue(hub.flags_of("a")["working"])

    def test_speaking_does_not_close_the_microphone(self):
        hub = self.make_hub()
        hub.set_state("listening", "a")
        hub.set_state("speaking", "a")
        self.assertTrue(hub.flags_of("a")["listening"])
        self.assertTrue(hub.flags_of("a")["speaking"])

    def test_turn_clears_working_when_stream_ends(self):
        hub = self.make_hub()
        hub.voice_on = False

        def stream(text, *args, **kwargs):
            yield {"kind": "text", "text": "تمام"}

        hub.session_for = lambda _: a_session(stream)
        task = hub.ask("a", "مرحبا")
        self.wait_done(task["id"])
        self.assertFalse(hub.flags_of("a")["working"])

    def test_read_aloud_publishes_reading_with_entry_id(self):
        hub = self.make_hub()
        events = []
        hub.publish = lambda kind, **data: events.append((kind, data))
        hub._read("نص التجربة", "a", entry_id="note-123")
        reading_events = [data for kind, data in events if kind == "reading"]
        self.assertTrue(len(reading_events) >= 2)
        self.assertEqual("note-123", reading_events[0].get("id"))
        self.assertTrue(reading_events[0].get("on"))
        self.assertEqual("note-123", reading_events[-1].get("id"))
        self.assertFalse(reading_events[-1].get("on"))


if __name__ == "__main__":
    unittest.main()
