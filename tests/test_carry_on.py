""": a turn the allowance cut off, carried on at the reset."""
import unittest

import carry_on
from carry_on import GRACE, GIVE_UP, RETRY, CarryOn

CONTINUE = carry_on.continue_text()


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class Timers:
    """threading.Timer's shape; `run_due()` fires what the clock has reached."""

    def __init__(self, clock):
        self.clock, self.live = clock, []

    def __call__(self, delay, fn, args=()):
        timers = self

        class T:
            daemon = False

            def __init__(self):
                self.due, self.cancelled = timers.clock.now + delay, False

            def start(self):
                timers.live.append(self)

            def cancel(self):
                self.cancelled = True

        t = T()
        t.fn, t.args = fn, args
        return t

    def run_due(self):
        due = [t for t in self.live if not t.cancelled and t.due <= self.clock.now]
        self.live = [t for t in self.live if t not in due]
        for t in due:
            t.fn(*t.args)
        return len(due)


class Base(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.timers = Timers(self.clock)
        self.asked, self.events, self.block = [], [], None
        self.refuse = None

        def ask(minion, text, rid):
            if self.refuse:
                raise self.refuse
            self.asked.append((minion, text, rid))

        self.carry = CarryOn(ask, lambda _m: self.block, lambda kind, **kw: self.events.append((kind, kw)),
                             timer=self.timers, clock=self.clock)


class Flow(Base):
    def test_a_stall_is_shown_and_nothing_happens_until_the_user_presses(self):
        self.carry.stalled("a", "t1", 2000.0)
        self.assertEqual(self.events[-1], ("stalled", {"minion": "a", "stalled": True, "armed": False,
                                                       "resets_at": 2000.0, "at": None}))
        self.clock.now = 5000.0
        self.assertEqual(self.timers.run_due(), 0)
        self.assertEqual(self.asked, [])

    def test_armed_it_carries_on_at_the_reset_and_not_before(self):
        self.carry.stalled("a", "t1", 2000.0)
        self.assertTrue(self.carry.arm("a", True)["armed"])
        self.clock.now = 2000.0 + GRACE - 1
        self.timers.run_due()
        self.assertEqual(self.asked, [])
        self.clock.now = 2000.0 + GRACE
        self.timers.run_due()
        self.assertEqual([(m, t) for m, t, _ in self.asked], [("a", CONTINUE)])
        self.assertTrue(self.asked[0][2].startswith(carry_on.MARK))
        # the job is going again: the page's row goes
        self.assertEqual(self.events[-1], ("stalled", {"minion": "a", "stalled": False}))

    def test_the_turn_it_started_ending_well_closes_it(self):
        self.carry.stalled("a", "t1", 2000.0)
        self.carry.arm("a", True)
        self.clock.now = 3000.0
        self.timers.run_due()
        self.carry.turn_done("a", "t2")
        self.assertEqual(self.carry.view("a"), {"stalled": False})

    def test_the_stalled_turn_itself_ending_does_not_close_it(self):
        # _tracked_turn's finally runs for the turn that stalled too
        self.carry.stalled("a", "t1", 2000.0)
        self.carry.turn_done("a", "t1")
        self.assertTrue(self.carry.view("a")["stalled"])

    def test_cut_off_again_it_stays_armed_and_waits_for_the_new_reset(self):
        self.carry.stalled("a", "t1", 2000.0)
        self.carry.arm("a", True)
        self.clock.now = 3000.0
        self.timers.run_due()
        self.carry.stalled("a", "t2", 9000.0)
        self.assertTrue(self.carry.view("a")["armed"])
        self.clock.now = 9000.0 + GRACE
        self.timers.run_due()
        self.assertEqual(len(self.asked), 2)

    def test_still_spent_at_the_time_it_waits_again_instead_of_asking(self):
        self.carry.stalled("a", "t1", 2000.0)
        self.carry.arm("a", True)
        self.block = {"resets_at": 4000.0}
        self.clock.now = 2000.0 + GRACE
        self.timers.run_due()
        self.assertEqual(self.asked, [])
        self.block = None
        self.clock.now = 4000.0 + GRACE
        self.timers.run_due()
        self.assertEqual(len(self.asked), 1)

    def test_no_reset_time_known_it_tries_every_retry(self):
        self.carry.stalled("a", "t1", None)
        self.carry.arm("a", True)
        self.clock.now += RETRY
        self.timers.run_due()
        self.assertEqual(len(self.asked), 1)

    def test_refused_when_it_asks_it_tries_again_later(self):
        self.carry.stalled("a", "t1", 2000.0)
        self.carry.arm("a", True)
        self.refuse = ValueError("spent")
        self.clock.now = 2000.0 + GRACE
        self.timers.run_due()
        self.refuse = None
        self.clock.now += RETRY
        self.timers.run_due()
        self.assertEqual(len(self.asked), 1)

    def test_it_gives_up_after_the_limit_and_says_so(self):
        self.carry.stalled("a", "t1", None)
        self.carry.arm("a", True)
        self.block = {"resets_at": None}
        for _ in range(int(GIVE_UP / RETRY) + 2):
            self.clock.now += RETRY
            self.timers.run_due()
        self.assertEqual(self.asked, [])
        self.assertEqual(self.carry.view("a"), {"stalled": False})
        self.assertTrue(any(kind == "error" for kind, _ in self.events))

    def test_their_own_words_drop_it(self):
        self.carry.stalled("a", "t1", 2000.0)
        self.carry.arm("a", True)
        self.carry.user_words("a")
        self.clock.now = 9999.0
        self.assertEqual(self.timers.run_due(), 0)
        self.assertEqual(self.asked, [])

    def test_disarmed_it_does_not_go(self):
        self.carry.stalled("a", "t1", 2000.0)
        self.carry.arm("a", True)
        self.carry.arm("a", False)
        self.clock.now = 9999.0
        self.timers.run_due()
        self.assertEqual(self.asked, [])

    def test_their_words_between_the_timer_and_the_ask_stop_it(self):
        #: _fire let go of the lock, the user wrote, and the carried-on message still went.
        # The hub asks wanted() where it admits the message, under the lock their own words take.
        seen = []
        self.carry.ask = lambda m, t, rid: (self.carry.user_words(m), seen.append(self.carry.wanted(m, rid)))
        self.carry.stalled("a", "t1", 2000.0)
        self.carry.arm("a", True)
        self.clock.now = 2000.0 + GRACE
        self.timers.run_due()
        self.assertEqual(seen, [False])

    def test_the_message_it_sends_is_wanted_until_their_words(self):
        rids = []
        self.carry.ask = lambda m, t, rid: rids.append(rid)
        self.carry.stalled("a", "t1", 2000.0)
        self.carry.arm("a", True)
        self.clock.now = 2000.0 + GRACE
        self.timers.run_due()
        self.assertTrue(self.carry.wanted("a", rids[0]))
        self.assertFalse(self.carry.wanted("a", carry_on.MARK + "0-1"), "only the one it sent")
        self.carry.user_words("a")
        self.assertFalse(self.carry.wanted("a", rids[0]))

    def test_an_old_timer_does_not_wake_a_new_arming(self):
        self.carry.stalled("a", "t1", 2000.0)
        self.carry.arm("a", True)
        old = self.timers.live[-1]
        self.carry.arm("a", False)
        self.carry.arm("a", True)          # armed again: a new timer, a new number
        self.clock.now = 2000.0 + GRACE
        old.fn(*old.args)                  # the old one, already past its cancel()
        self.assertEqual(self.asked, [])
        self.timers.run_due()
        self.assertEqual(len(self.asked), 1)

    def test_arming_with_nothing_stalled_is_refused(self):
        self.assertFalse(self.carry.arm("b", True)["ok"])


class ThroughTheHub(unittest.TestCase):
    """The hub's own turn (test_task_store's isolated Hub): the allowance's words end it -> a stall."""

    from tests import test_task_store as store_tests
    setUp = store_tests.StoreTests.setUp
    make_hub = store_tests.WorkerTests.make_hub
    wait_done = store_tests.WorkerTests.wait_done

    def tearDown(self):
        self.store_tests.StoreTests.tearDown(self)

    def turn_failing_with(self, words):
        from types import SimpleNamespace
        hub = self.make_hub()
        seen = []
        hub.carry = SimpleNamespace(stalled=lambda *a: seen.append(("stalled",) + a),
                                    turn_done=lambda *a: seen.append(("done",) + a),
                                    user_words=lambda *a: seen.append(("their",) + a))
        running = []
        # Open when the turn starts; spent by the time it fails -- the order it happens in
        hub._spent = lambda _m: {"resets_at": 4242.0} if running else None

        def stream(*args, **kwargs):
            running.append(1)
            raise RuntimeError(words)
            yield

        hub.session_for = lambda _: SimpleNamespace(stream=stream, minion=SimpleNamespace(id="a"), session_id="fake")
        task = hub.ask("a", "ابني الصفحة")
        self.wait_done(task["id"])
        return task, seen

    def test_a_turn_the_allowance_ended_is_a_stall_with_its_reset(self):
        task, seen = self.turn_failing_with("You've hit your session limit · resets 3:50am")
        self.assertIn(("stalled", "a", task["id"], 4242.0), seen)
        self.assertEqual(seen[0], ("their", "a"))         # their own message came first
        self.assertEqual(seen[-1], ("done", "a", task["id"]))

    def test_any_other_failure_is_not(self):
        _, seen = self.turn_failing_with("the session ended before it said which tools it had")
        self.assertFalse([s for s in seen if s[0] == "stalled"])

    def test_a_carried_on_message_no_longer_wanted_is_not_admitted(self):
        #: the user wrote after the timer fired and before its message reached the hub.
        from types import SimpleNamespace
        hub = self.make_hub()
        hub.carry = SimpleNamespace(wanted=lambda m, rid: False, user_words=lambda *a: None)
        self.assertIsNone(hub.ask("a", CONTINUE, request_id=carry_on.MARK + "1-1"))
        self.assertEqual(self.store.list("a"), [])


class Words(unittest.TestCase):
    def test_the_engines_words_for_a_spent_allowance(self):
        for text in ("Claude Code returned an error result: You've hit your session limit · resets 3:50am",
                     "You've hit your usage limit", "Codex: usage limit reached, try again at 4pm"):
            with self.subTest(text=text):
                self.assertTrue(carry_on.said_limit(text))

    def test_other_failures_are_not_a_stall(self):
        for text in ("the session ended before it said which tools it had", "Not logged in · Please run /login",
                     "context window exceeded"):
            with self.subTest(text=text):
                self.assertFalse(carry_on.said_limit(text))


if __name__ == "__main__":
    unittest.main()


class Held(Base):
    """the user writes while the allowance is spent. Three messages said so; only this one stays --
    the words are kept and shown, a press sends them when it renews, and the cross takes them back."""

    def test_their_words_are_kept_and_shown_and_wait_for_them(self):
        """: kept and shown, and nothing leaves on its own."""
        view = self.carry.hold("a", "hello", 2000.0)
        self.assertEqual((view["armed"], view["held"]), (False, "hello"))
        self.clock.now = 2000.0 + GRACE
        self.timers.run_due()
        self.assertEqual(self.asked, [])

    def test_pressed_they_go_at_the_reset(self):
        self.carry.hold("a", "hello", 2000.0)
        view = self.carry.arm("a", True)
        self.assertEqual((view["armed"], view["at"]), (True, 2000.0 + GRACE))
        self.clock.now = 2000.0 + GRACE
        self.timers.run_due()
        self.assertEqual([(m, t) for m, t, _ in self.asked], [("a", "hello")])

    def test_pressed_after_it_renewed_they_go_now(self):
        self.carry.hold("a", "hello", 2000.0)
        self.clock.now = 5000.0            # renewed, and nothing is spent any more (self.block is None)
        view = self.carry.arm("a", True)
        self.assertEqual(view["at"], 5000.0)
        self.clock.now += 1
        self.timers.run_due()
        self.assertEqual([t for _, t, _ in self.asked], ["hello"])

    def test_a_second_message_joins_the_first(self):
        self.carry.hold("a", "one", 2000.0)
        self.carry.hold("a", "two", 2000.0)
        self.carry.arm("a", True)
        self.clock.now = 2000.0 + GRACE
        self.timers.run_due()
        self.assertEqual([t for _, t, _ in self.asked], ["one\n\ntwo"])

    def test_a_message_joining_one_already_on_its_way_stays_on_its_way(self):
        self.carry.hold("a", "one", 2000.0)
        self.carry.arm("a", True)
        self.assertTrue(self.carry.hold("a", "two", 2000.0)["armed"])

    def test_their_words_carry_on_a_job_the_allowance_cut_off(self):
        self.carry.stalled("a", "task-1", 2000.0)
        self.carry.hold("a", "and also this", 2000.0)
        self.carry.arm("a", True)
        self.clock.now = 2000.0 + GRACE
        self.timers.run_due()
        self.assertEqual([t for _, t, _ in self.asked], ["and also this"])

    def test_taken_back_they_go_back_to_their_box_and_nothing_is_sent(self):
        self.carry.hold("a", "hello", 2000.0)
        answer = self.carry.arm("a", False)
        self.assertEqual(answer["returned"], "hello")
        self.assertEqual(self.events[-1], ("stalled", {"minion": "a", "stalled": False, "returned": "hello"}))
        self.clock.now = 2000.0 + GRACE
        self.timers.run_due()
        self.assertEqual(self.asked, [])

    def test_writing_again_once_it_renews_hands_the_waiting_words_back_first(self):
        self.carry.hold("a", "hello", 2000.0)
        self.assertEqual(self.carry.user_words("a"), "hello")
        self.assertEqual(self.carry.user_words("a"), "")
