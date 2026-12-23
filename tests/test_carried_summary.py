"""The summary a compaction leaves rides into the fresh session's first message, once (hub._turn).

Measured live the same day: a locked session answered "/compact isn't available in this environment",
so a session that cannot compact writes its own summary (hub.compact). This pins the other half -- the
turn that hands it over -- through the hub's real turn path, with a fake engine.
"""
from __future__ import annotations

import threading
import unittest
from types import SimpleNamespace

import hub as hub_module
from tests import test_task_store as store_tests


class Carried(unittest.TestCase):
    setUp = store_tests.StoreTests.setUp
    tearDown = store_tests.StoreTests.tearDown
    make_hub = store_tests.WorkerTests.make_hub
    wait_done = store_tests.WorkerTests.wait_done

    def turn(self, hub, text, started):
        sent = []

        def stream(prompt, *args, **kwargs):
            sent.append(prompt)
            yield {"kind": "text", "text": "ok"}
        hub.session_for = lambda _: SimpleNamespace(stream=stream, minion=SimpleNamespace(id="a"),
                                                    session_id="fake", started=started)
        task = hub.ask("a", text, request_id=text)
        self.wait_done(task["id"])
        return sent

    def test_a_fresh_session_gets_the_summary_ahead_of_their_words_once(self):
        hub = self.make_hub()
        hub.convos.new("a", "claude", session="old")
        hub.convos.compacted("a", None, carried="SUMMARY-CANARY")
        first = self.turn(hub, "what did we decide?", started=False)
        self.assertEqual(first, [hub_module.CARRIED.format(summary="SUMMARY-CANARY") + "what did we decide?"])
        # What the user sees in the notebook is what the user typed, never the summary.
        notes = hub.convos.active("a")["notes"]
        self.assertEqual([n["text"] for n in notes if n["who"] == "you"], ["what did we decide?"])
        self.assertEqual(self.turn(hub, "and then?", started=False), ["and then?"])

    def test_the_other_engine_gets_the_conversation_in_its_first_message(self):
        # the switch keeps the conversation; the new engine starts fresh and is told it.
        hub = self.make_hub()
        hub.convos.add_note("a", {"id": "1", "who": "you", "text": "CANARY-ASKED", "at": 0}, "claude")
        hub.convos.set_session("a", "claude", "claude-thread")
        hub.convos.set_driver("a", "codex")
        first = self.turn(hub, "carry on", started=False)
        self.assertEqual(first, [hub_module.CARRIED.format(summary="User: CANARY-ASKED") + "carry on"])

    def test_a_session_that_has_started_is_not_handed_it(self):
        hub = self.make_hub()
        hub.convos.new("a", "claude", session="old")
        hub.convos.compacted("a", None, carried="SUMMARY-CANARY")
        self.assertEqual(self.turn(hub, "hi", started=True), ["hi"])
        self.assertEqual(hub.convos.take_carried("a"), "SUMMARY-CANARY")


if __name__ == "__main__":
    unittest.main()
