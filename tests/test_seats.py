"""A minion in two of its conversations at once -- seats.

. Phase 1: the
backend. What has to hold: two seats of one minion each have their own work (run, lock, notebook);
who the minion IS stays one thing -- the same id, folders and powers from every seat, and the
Claude-only lock asked again for a seat -- and a seat's engine and model never touch the roster.
"""
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace

import hub as hub_module
from bridge import Minion
from conversations import Conversations, seat_of
from tests import test_task_store as store_tests
from tests.lang_fixture import in_arabic  # noqa: E402
from tests.test_runs import a_session, quiet_down

setUpModule = in_arabic


def a_minion(mid="a", cwd=None, **extra):
    return Minion(id=mid, name=mid.upper(), emoji="", field="", voice="",
                  cwd=tempfile.mkdtemp() if cwd is None else cwd,
                  driver="claude", model="opus", models={"claude": "opus"}, **extra)


class Conversation(unittest.TestCase):
    def setUp(self):
        self.convos = Conversations(Path(tempfile.mkdtemp()))

    def test_the_name_says_the_minion_and_the_conversation(self):
        self.assertEqual(("alpha", None), seat_of("alpha"))
        self.assertEqual(("alpha", "3f2a"), seat_of("alpha@3f2a"))

    def test_a_seats_lines_go_to_its_own_conversation_not_the_one_the_user_is_in(self):
        mine = self.convos.new("a", "claude")
        other = self.convos.new("a", "claude", activate=False)
        self.assertEqual(mine["id"], self.convos.active("a")["id"], "a seat's conversation is not made current")
        self.convos.add_note(f"a@{other['id']}", {"who": "you", "text": "التانية"}, "claude")
        self.convos.add_note("a", {"who": "you", "text": "الأولى"}, "claude")
        self.assertEqual(["التانية"], [n["text"] for n in self.convos.get("a", other["id"])["notes"]])
        self.assertEqual(["الأولى"], [n["text"] for n in self.convos.get("a", mine["id"])["notes"]])
        self.assertEqual({mine["id"], other["id"]}, {c["id"] for c in self.convos.listing("a@" + other["id"])})

    def test_a_seat_whose_conversation_is_gone_is_not_quietly_given_a_new_one(self):
        with self.assertRaises(ValueError):
            self.convos.add_note("a@gone", {"who": "you", "text": "x"}, "claude")

    def test_a_started_seat_keeps_its_engine(self):
        convo = self.convos.new("a", "claude", activate=False)
        seat = f"a@{convo['id']}"
        self.convos.add_note(seat, {"who": "you", "text": "بلّشنا"}, "claude")
        with self.assertRaises(ValueError):
            self.convos.set_driver(seat, "codex")


class Identity(unittest.TestCase):
    """Who the minion is, from any seat of it."""

    def setUp(self):
        self.a = a_minion("a")
        self.hub = SimpleNamespace(minions={"a": self.a}, seats={},
                                   convos=Conversations(Path(tempfile.mkdtemp())))
        self.hub._driver_of = lambda key: hub_module.Hub._driver_of(self.hub, key)
        self.hub.convos.new("a", "claude")          # the conversation the minion is in

    def open(self, cid=None):
        out = hub_module.Hub.open_seat(self.hub, "a", cid)
        self.assertTrue(out["ok"], out)
        return out["seat"]

    def test_a_seat_is_known_only_while_it_is_open(self):
        seat = self.open()
        self.assertTrue(hub_module.seat_known(self.hub, seat))
        self.assertFalse(hub_module.seat_known(self.hub, "a@nothing"))
        self.assertFalse(hub_module.seat_known(self.hub, "b@" + seat_of(seat)[1]), "another minion's name on it")
        self.hub.seats.pop(seat)
        self.assertIsNone(hub_module.seat_minion(self.hub, seat))

    def test_it_is_the_same_minion_with_its_own_engine_settings(self):
        seat = self.open()
        own = hub_module.seat_minion(self.hub, seat)
        self.assertEqual((self.a.id, self.a.cwd), (own.id, own.cwd))
        # Its model, written through the seat: in its conversation, not the roster, not the minion.
        hub_module.Hub._edit_registry(self.hub, seat, lambda e: e.update(model="sonnet", models={"claude": "sonnet"},
                                                                  allowed_tools=["X"]))
        self.assertEqual("sonnet", hub_module.seat_minion(self.hub, seat).model)
        self.assertEqual("opus", self.a.model)
        self.assertEqual({"driver", "model", "models", "efforts"},
                         set(self.hub.convos.get("a", seat_of(seat)[1])["settings"]),
                         "nothing about who it is can be written through a seat")

    def test_a_power_taken_from_the_minion_is_gone_from_its_seats_at_once(self):
        seat = self.open()
        self.a.allowed_tools = ["Bash"]
        self.assertEqual(["Bash"], hub_module.seat_minion(self.hub, seat).allowed_tools)
        self.a.allowed_tools = []
        self.assertEqual([], hub_module.seat_minion(self.hub, seat).allowed_tools)

    def test_one_conversation_is_never_in_two_seats(self):
        current = self.hub.convos.active("a")["id"]
        self.assertFalse(hub_module.Hub.open_seat(self.hub, "a", current)["ok"], "the minion's own seat is in it")
        seat = self.open(self.hub.convos.new("a", "claude", activate=False)["id"])
        self.assertEqual(seat, self.open(seat_of(seat)[1]), "opening it again is the page coming back")
        self.assertFalse(hub_module.Hub.open_seat(self.hub, seat)["ok"], "a seat does not open seats")

    def test_opening_says_what_the_page_draws_the_pickers_from(self):
        out = hub_module.Hub.open_seat(self.hub, "a")
        self.assertEqual(("claude", "opus"), (out["driver"], out["model"]))
        self.assertIn("effort", out)


class Shutting(unittest.TestCase):
    """Phase 2: the page shuts a pane. A turn going in it is not cut; the seat goes when it ends, and
    until then its conversation is not free."""

    def setUp(self):
        Identity.setUp(self)
        self.working, self.dropped = set(), []
        h, Hub = self.hub, hub_module.Hub
        h._working_on = lambda key: key in self.working
        h._drop_session = self.dropped.append
        h._close_if_asked = lambda key: Hub._close_if_asked(h, key)
        h._in_a_seat = lambda minion, cid: Hub._in_a_seat(h, minion, cid)

    def seat(self):
        return Identity.open(self)

    def test_an_idle_seat_goes_at_once(self):
        seat = self.seat()
        out = hub_module.Hub.close_seat(self.hub, seat)
        self.assertEqual((True, False), (out["ok"], out["later"]))
        self.assertNotIn(seat, self.hub.seats)
        self.assertEqual([seat], self.dropped)

    def test_a_working_seat_goes_when_its_turn_ends(self):
        seat = self.seat()
        self.working.add(seat)
        out = hub_module.Hub.close_seat(self.hub, seat)
        self.assertEqual((True, True), (out["ok"], out["later"]))
        self.assertIn(seat, self.hub.seats, "its turn is still going")
        self.assertTrue(self.hub._in_a_seat("a", seat_of(seat)[1]), "and it still holds its conversation")
        self.working.clear()
        self.assertFalse(self.hub._in_a_seat("a", seat_of(seat)[1]), "free once the turn is over")
        self.assertNotIn(seat, self.hub.seats)
        self.assertEqual([seat], self.dropped)

    def test_opened_again_before_it_ended_it_stays(self):
        seat = self.seat()
        self.working.add(seat)
        hub_module.Hub.close_seat(self.hub, seat)
        self.assertEqual(seat, Identity.open(self, seat_of(seat)[1]))
        self.working.clear()
        self.assertFalse(self.hub._close_if_asked(seat), "not shut any more")
        self.assertIn(seat, self.hub.seats)
        self.assertEqual([], self.dropped)


class Siblings(unittest.TestCase):
    """Phase 3: before a turn, a seat is told about the other open seats of its minion -- the topic,
    whether it works, its last request, the files it edited -- and only when there are any."""

    def setUp(self):
        Shutting.setUp(self)
        self.hub._siblings_for = lambda key, session: hub_module.Hub._siblings_for(self.hub, key, session)
        base = self.hub.convos.active("a")
        base["title"] = "خطة الدفتر"
        base["notes"] += [{"who": "you", "text": "عدّل   ملف الخطة"},
                          {"who": "tool", "text": "plan.md", "view": {"type": "diff", "file": "plan.md"}},
                          {"who": "tool", "text": "x", "view": {"type": "tasks", "items": []}},
                          {"who": "tool", "text": "notes.md", "view": {"type": "write", "file": "notes.md"}},
                          {"who": "tool", "text": "plan.md", "view": {"type": "diff", "file": "plan.md"}}]

    def line(self, key):
        return hub_module.siblings_line(self.hub, key)

    def test_a_minion_in_one_session_is_told_nothing(self):
        self.assertIsNone(self.line("a"))

    def test_a_seat_is_told_what_its_sibling_is_on(self):
        seat = Identity.open(self)
        line = self.line(seat)
        self.assertIn("«خطة الدفتر» · idle · last request: «عدّل ملف الخطة» · files it edited: plan.md, notes.md",
                      line)
        self.assertIn("git commit -- <paths>", line)

    def test_and_the_minions_own_seat_is_told_about_the_seat(self):
        seat = Identity.open(self)
        self.working.add(seat)
        line = self.line("a")
        self.assertIn("working now · last request: «none» · files it edited: none", line)
        self.assertNotIn("خطة الدفتر", line, "never about itself")

    def test_the_minions_own_seat_is_a_sibling_only_once_its_conversation_began(self):
        self.hub.convos.active("a")["notes"] = []
        self.assertIsNone(self.line(Identity.open(self)))

    def test_a_shut_seat_counts_only_while_its_turn_runs(self):
        seat = Identity.open(self)
        hub_module.closing_seats(self.hub).add(seat)
        self.assertIsNone(self.line("a"))
        self.working.add(seat)
        self.assertIsNotNone(self.line("a"))

    def test_another_minions_seat_is_no_sibling(self):
        self.hub.minions["b"] = a_minion("b")
        self.hub.convos.new("b", "claude")
        self.hub.seats["b@x"] = 0.0
        self.assertIsNone(self.line("a"))

    def test_the_same_line_is_not_said_twice_into_one_session(self):
        seat = Identity.open(self)
        session = SimpleNamespace(session_id="s1", started=True)
        tell = self.hub._siblings_for
        self.assertIsNotNone(tell(seat, session))
        self.assertIsNone(tell(seat, session), "already in the conversation it resumes")
        self.working.add("a")
        self.assertIsNotNone(tell(seat, session), "said again once something changed")
        self.assertIsNotNone(tell(seat, SimpleNamespace(session_id="s2", started=False)), "a new session")

    def test_when_its_last_sibling_goes_it_hears_so_once(self):
        #: the line it was told is still in the session it resumes.
        seat = Identity.open(self)
        session = SimpleNamespace(session_id="s1", started=True)
        tell = self.hub._siblings_for
        self.assertIsNotNone(tell(seat, session))
        self.hub.convos.active("a")["notes"] = []           # its only sibling is no sibling now
        self.assertEqual(hub_module.SIBLINGS_GONE, tell(seat, session))
        self.assertIsNone(tell(seat, session), "once")

    def test_a_fresh_session_alone_hears_nothing_of_the_old_ones(self):
        seat = Identity.open(self)
        tell = self.hub._siblings_for
        tell(seat, SimpleNamespace(session_id="s1", started=True))
        self.hub.convos.active("a")["notes"] = []
        self.assertIsNone(tell(seat, SimpleNamespace(session_id="s2", started=True)))


class TwoAtOnce(unittest.TestCase):
    """The work: each seat its own run and its own lock."""
    setUp = store_tests.StoreTests.setUp
    make_hub = store_tests.WorkerTests.make_hub
    wait_done = store_tests.WorkerTests.wait_done

    def tearDown(self):
        quiet_down()
        store_tests.StoreTests.tearDown(self)

    def two_seats(self):
        hub = self.make_hub()
        hub.minions = {"a": a_minion("a")}
        # A real minion has a folder, so a turn looks for `/skill` in it; nothing to find here.
        type(hub)._turn.__globals__.setdefault("skill_runtime", SimpleNamespace(invocation=lambda home, text: None))
        hub.convos = Conversations(Path(tempfile.mkdtemp()))
        hub.convos.new("a", "claude")
        other = hub.convos.new("a", "claude", activate=False)
        seat = f"a@{other['id']}"
        hub.seats = {seat: 0.0}
        return hub, seat

    def test_a_minion_works_in_two_conversations_at_the_same_time(self):
        hub, seat = self.two_seats()
        running = {k: threading.Event() for k in ("a", seat)}
        release = threading.Event()

        def stream(text, *args, key="a", **kwargs):
            running[key].set()
            self.assertTrue(release.wait(5))
            yield {"kind": "text", "text": "done"}

        hub.session_for = lambda key: a_session(lambda *a, **k: stream(*a, key=key, **k), "a")
        first = hub.ask("a", "long one")
        self.assertTrue(running["a"].wait(2))
        second = hub.ask(seat, "another")
        # The second seat did not wait for the first, and neither is the other's task.
        self.assertTrue(running[seat].wait(2))
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual({"a", seat}, {run.minion for run in hub.runs.active()})
        release.set()
        self.wait_done(first["id"])
        self.wait_done(second["id"])

    def test_stopping_one_seat_does_not_stop_the_other(self):
        hub, seat = self.two_seats()
        started = {k: threading.Event() for k in ("a", seat)}
        release = threading.Event()
        stopped = []
        hub.sessions = {k: SimpleNamespace(stop=lambda k=k: stopped.append(k)) for k in ("a", seat)}

        def stream(text, *args, key="a", cancel=None, **kwargs):
            started[key].set()
            release.wait(5)
            if cancel is not None and cancel.is_set():
                return
            yield {"kind": "text", "text": "done"}

        hub.session_for = lambda key: a_session(lambda *a, **k: stream(*a, key=key, **k), "a")
        first = hub.ask("a", "one")
        second = hub.ask(seat, "two")
        self.assertTrue(started["a"].wait(2) and started[seat].wait(2))
        hub.stop_turn(seat)
        self.assertTrue(hub.runs.of(seat).cancel.is_set())
        self.assertFalse(hub.runs.of("a").cancel.is_set())
        self.assertEqual([seat], stopped)
        release.set()
        self.wait_done(first["id"])
        self.wait_done(second["id"])
        self.assertEqual("completed", self.store.get(first["id"])["state"])
        self.assertEqual("cancelled", self.store.get(second["id"])["state"])

    def test_a_seat_that_is_not_open_is_refused(self):
        hub, seat = self.two_seats()
        self.assertIsNone(hub.ask("a@closed", "hello"))

    def test_a_seats_reply_is_signed_by_the_minion_itself(self):
        # The page names a line's speaker from the family, where a seat is not (notebook.js).
        hub, seat = self.two_seats()
        hub.session_for = lambda key: a_session(lambda *a, **k: iter([{"kind": "text", "text": "تمام"}]), "a")
        self.wait_done(hub.ask(seat, "hello")["id"])
        said = [n for n in hub.convos.get("a", seat_of(seat)[1])["notes"] if n["who"] != "you"]
        self.assertEqual(["a"], [n["who"] for n in said if n.get("text") == "تمام"])

    def test_the_sibling_line_reaches_the_engine_and_not_the_notebook(self):
        hub, seat = self.two_seats()
        hub.convos.add_note("a", {"who": "you", "text": "الأولى"}, "claude")
        heard = {}

        def stream(prompt, *args, key="a", **kwargs):
            heard[key] = prompt
            yield {"kind": "text", "text": "تمام"}

        hub.session_for = lambda key: a_session(lambda *a, **k: stream(*a, key=key, **k), "a")
        self.wait_done(hub.ask(seat, "التانية")["id"])
        self.assertTrue(heard[seat].startswith("[The user has other sessions of you open"))
        self.assertTrue(heard[seat].endswith("التانية"))
        mine = hub.convos.get("a", seat_of(seat)[1])["notes"]
        self.assertEqual(["التانية"], [n["text"] for n in mine if n["who"] == "you"])

    def test_a_minion_alone_gets_its_words_as_they_are(self):
        hub, seat = self.two_seats()
        hub.seats = {}
        heard = []
        hub.session_for = lambda key: a_session(lambda prompt, *a, **k: heard.append(prompt) or iter(()), "a")
        self.wait_done(hub.ask("a", "وحدي")["id"])
        self.assertEqual(["وحدي"], heard)

    def test_a_seat_shut_mid_turn_is_gone_when_the_turn_ends(self):
        hub, seat = self.two_seats()
        started, release = threading.Event(), threading.Event()
        hub.sessions = {seat: SimpleNamespace(stop=lambda: None)}

        def stream(*args, **kwargs):
            started.set()
            release.wait(5)
            yield {"kind": "text", "text": "done"}

        hub.session_for = lambda key: a_session(stream, "a")
        task = hub.ask(seat, "long one")
        self.assertTrue(started.wait(2))
        self.assertTrue(hub.close_seat(seat)["later"])
        self.assertIn(seat, hub.seats)
        release.set()
        self.wait_done(task["id"])
        for _ in range(100):                   # the seat goes in the turn's last lines, after the task
            if seat not in hub.seats:
                break
            threading.Event().wait(0.02)
        self.assertNotIn(seat, hub.seats)


if __name__ == "__main__":
    unittest.main()
