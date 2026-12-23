"""Two seats of one minion, one action gate --.

The gate knows every seat of a minion by the minion's own id (seat_minion keeps it: the connectors it
was given are the minion's). So which seat asked is its engine session, and which task is that seat's
turn -- found by the panel from the session the hook's key was made for, never from the call. What has
to hold: stopping one seat cancels its own actions and none of its sibling's; each action waits on its
own seat's task; stopping everything cancels everything.
"""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import action_gate
from tests import test_task_store as store_tests
from tests.lang_fixture import in_arabic  # noqa: E402
from tests.test_runs import quiet_down

setUpModule = in_arabic

SEND = "mcp__fake__send_message"


def classify(minion, tool):
    return ("fake", "send_message", "action") if minion == "a" and tool == SEND else None


class SeatGate(unittest.TestCase):
    setUp = store_tests.StoreTests.setUp
    make_hub = store_tests.WorkerTests.make_hub

    def tearDown(self):
        quiet_down()
        self.gate._db.close()
        store_tests.StoreTests.tearDown(self)

    def a_hub(self):
        hub = self.make_hub()
        hub.minions = {"a": SimpleNamespace(name="A")}
        hub.convos.new("a", "claude")
        other = hub.convos.new("a", "claude", activate=False)
        self.seat = f"a@{other['id']}"
        hub.seats = {self.seat: 0.0}
        hub.sessions = {"a": SimpleNamespace(session_id="s-a", stop=lambda: None),
                        self.seat: SimpleNamespace(session_id="s-seat", stop=lambda: None)}
        hub.publish = lambda kind, **data: None
        self.gate = action_gate.Gate(Path(tempfile.mkdtemp()) / "a.sqlite", classify=classify,
                                     publish=hub._gate_event)
        hub.gate = self.gate
        self.tasks = {}
        for key in ("a", self.seat):
            task, _ = hub.tasks.create(key, "send it")
            hub.runs.start(key, task["id"])
            self.tasks[key] = task["id"]
        return hub

    def ask(self, hub, session):
        """What server /gate/check does with a verified key: the task from the session."""
        return self.gate.check("a", session, SEND, {"to": "someone@example.test"},
                               task=hub.gate_task("a", session), wait=False)["action"]

    def state(self, action):
        return self.gate.card(action)["state"]

    def test_each_action_waits_on_its_own_seats_task(self):
        hub = self.a_hub()
        mine = self.ask(hub, "s-seat")
        self.assertEqual(self.tasks[self.seat], self.gate.card(mine)["task_id"])
        self.assertEqual("waiting_permission", self.store.get(self.tasks[self.seat])["state"])
        self.assertNotEqual("waiting_permission", self.store.get(self.tasks["a"])["state"],
                            "the first seat is not the one waiting")
        first = self.ask(hub, "s-a")
        self.assertEqual(self.tasks["a"], self.gate.card(first)["task_id"])

    def test_stopping_a_seat_cancels_its_action_and_not_its_siblings(self):
        hub = self.a_hub()
        mine, first = self.ask(hub, "s-seat"), self.ask(hub, "s-a")
        hub.stop_turn(self.seat)
        self.assertEqual(("cancelled", "pending"), (self.state(mine), self.state(first)))

    def test_stopping_the_minion_leaves_its_seats_action(self):
        hub = self.a_hub()
        mine, first = self.ask(hub, "s-seat"), self.ask(hub, "s-a")
        hub.stop_turn("a")
        self.assertEqual(("pending", "cancelled"), (self.state(mine), self.state(first)))

    def test_stopping_everything_cancels_everything(self):
        hub = self.a_hub()
        mine, first = self.ask(hub, "s-seat"), self.ask(hub, "s-a")
        hub.stop_turn()
        self.assertEqual(("cancelled", "cancelled"), (self.state(mine), self.state(first)))

    def test_a_session_the_panel_does_not_seat_is_no_ones_task(self):
        hub = self.a_hub()
        self.assertIsNone(hub.gate_task("a", "s-company"))
        self.assertIsNone(hub.gate_task("b", "s-a"), "the key names the minion too")

    def test_a_turn_that_has_ended_is_not_woken_by_its_action(self):
        hub = self.a_hub()
        task = self.tasks[self.seat]
        hub.runs.finish(self.seat, task)
        hub.tasks.update(task, state="completed")
        hub._gate_event("action", task_id=task, state="pending", tool="send_message")
        self.assertEqual("completed", self.store.get(task)["state"])


if __name__ == "__main__":
    unittest.main()
