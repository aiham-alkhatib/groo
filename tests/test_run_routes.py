"""The three routes a run travels on: what is running, an answer, and a stop with a name.

. The hub's side is pinned in test_runs.py; this is the door itself -- that the
ids are carried, that an answer is not routed like a new message, and that a stop names one minion.
Nothing here starts a provider: the hub's methods are replaced with recorders.
"""
import json
import unittest
from unittest.mock import patch

import server
from tests import test_server as server_tests


class RunRoutes(unittest.TestCase):
    # Only the panel's plumbing, not its whole suite: inheriting PanelTest would run every one of
    # its tests again under this name.
    setUpClass = classmethod(server_tests.PanelTest.setUpClass.__func__)
    tearDownClass = classmethod(server_tests.PanelTest.tearDownClass.__func__)
    call = server_tests.PanelTest.call
    sit = server_tests.PanelTest.sit
    seated = server_tests.PanelTest.seated
    writing = server_tests.PanelTest.writing

    def test_runs_says_what_is_running(self):
        rows = [{"run_id": "r1", "minion": "fixture-a", "run_state": "running", "working": True,
                 "speaking": False, "listening": False, "waiting": False, "detail": "عم يقرأ"}]
        with patch.object(server.hub, "runs_now", return_value=rows):
            status, _, body = self.call("GET", "/api/runs", headers=self.seated())
        self.assertEqual(200, status)
        self.assertEqual(rows, json.loads(body)["runs"])

    def test_runs_needs_the_seat(self):
        self.assertEqual(401, self.call("GET", "/api/runs")[0])

    def test_an_answer_carries_its_run_and_question(self):
        seen = {}

        def answer(minion, question_id, answers, reply, run_id=None):
            seen.update(minion=minion, question=question_id, answers=answers, reply=reply, run=run_id)
            return {"ok": True, "id": question_id, "run_id": run_id, "task": {"id": "t1"}}

        payload = json.dumps({"minion": "fixture-a", "id": "q1", "answers": [["الأول"]],
                              "reply": "الأول", "run_id": "r1"})
        with patch.object(server.hub, "answer", side_effect=answer) as call:
            status, _, body = self.call("POST", "/api/answer", body=payload, headers=self.writing())
        self.assertEqual(200, status)
        self.assertTrue(json.loads(body)["ok"])
        call.assert_called_once()
        self.assertEqual({"minion": "fixture-a", "question": "q1", "answers": [["الأول"]],
                          "reply": "الأول", "run": "r1"}, seen)

    def test_an_answer_is_not_sent_through_the_new_message_door(self):
        payload = json.dumps({"minion": "fixture-a", "id": "q1", "answers": [["الأول"]], "reply": "الأول"})
        with patch.object(server.hub, "answer", return_value={"ok": True, "id": "q1"}), \
                patch.object(server.hub, "ask") as ask:
            self.call("POST", "/api/answer", body=payload, headers=self.writing())
        ask.assert_not_called()

    def test_a_refused_answer_comes_back_as_a_refusal(self):
        with patch.object(server.hub, "answer", return_value={"ok": False, "error": "هالجواب مش لهالمينيون"}):
            status, _, body = self.call("POST", "/api/answer", headers=self.writing(),
                                        body=json.dumps({"minion": "fixture-a", "id": "q1",
                                                         "answers": [["x"]], "reply": "x",
                                                         "run_id": "someone-else"}))
        self.assertEqual(400, status)
        self.assertFalse(json.loads(body)["ok"])

    def test_stop_names_one_minion(self):
        with patch.object(server.hub, "stop_turn") as stop:
            status, _, _ = self.call("POST", "/api/stop", headers=self.writing(),
                                     body=json.dumps({"minion": "fixture-a"}))
        self.assertEqual(200, status)
        stop.assert_called_once_with("fixture-a")

    def test_stop_with_a_name_nobody_has_stops_nothing_in_particular(self):
        # An unknown name must not become "stop everything for that one minion" by accident: it
        # falls back to the nameless form, which is the panel's own stop.
        with patch.object(server.hub, "stop_turn") as stop:
            self.call("POST", "/api/stop", headers=self.writing(),
                      body=json.dumps({"minion": "not-a-minion"}))
        stop.assert_called_once_with(None)


if __name__ == "__main__":
    unittest.main()
