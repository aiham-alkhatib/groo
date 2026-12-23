"""An engine that stays up between turns.

What is held here: one process serves many turns; a turn ends at the engine's `result`, not at the
end of its output; a turn that wants different flags gets a new process; and the idle clock
put it down; a process that dies mid-turn is an error, not a hang. Nothing here starts an engine --
the process is a fake that answers each message it is written.

Run with: python -m unittest tests.test_live_engine
"""
from __future__ import annotations

import io
import json
import queue
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import bridge                                                   # noqa: E402
from drivers import claude_code                                 # noqa: E402
from tests.test_bridge import a_minion, isolate_state           # noqa: E402

#: The worker's prefix, as `_persistent` recognises it -- the real path of the worker file, a fake
#: interpreter in front of it. Nothing runs it.
WORKER = [r"C:\not-a-real-venv\python.exe", "-I", str(claude_code.WORKER)]


class FakeEngine:
    """A process that stays up: every message written to it is answered with init, text, result."""

    started: list["FakeEngine"] = []

    def __init__(self, cmd, **_):
        self.cmd = list(cmd)
        self.pid = 40000 + len(FakeEngine.started)
        self.returncode = None
        self.heard: list[str] = []
        self.lines: queue.Queue = queue.Queue()
        self.stdin = self
        self.stdout = self
        self.stderr = io.StringIO("")
        self.dies_on_hearing = False
        #: How words written mid-turn are taken: None answers every message at once;
        #: "slips_in" holds the first turn's result until more words come and answers them inside it
        #: (a tool step was left); "own_turn" ends the first turn and answers them as a turn of its own.
        self.steer_mode: str | None = None
        FakeEngine.started.append(self)

    # stdin
    def write(self, text: str) -> None:
        said = json.loads(text)["message"]["content"][0]["text"]
        self.heard.append(said)
        if self.dies_on_hearing:
            self.die()
            return
        said_line = lambda words: {"type": "assistant", "message": {"content": [{"type": "text", "text": f"سمعت: {words}"}]}}
        result = {"type": "result", "subtype": "success", "is_error": False, "usage": {}}
        if self.steer_mode and len(self.heard) == 1:
            for event in ({"type": "system", "subtype": "init", "model": "fake"}, said_line(said)):
                self.lines.put(json.dumps(event, ensure_ascii=False) + "\n")
            return
        if self.steer_mode == "slips_in" and len(self.heard) == 2:
            for event in (said_line(said), result):
                self.lines.put(json.dumps(event, ensure_ascii=False) + "\n")
            return
        if self.steer_mode == "own_turn" and len(self.heard) == 2:
            self.lines.put(json.dumps(result) + "\n")         # the first turn ends first
        for event in ({"type": "system", "subtype": "init", "model": "fake"},
                      {"type": "assistant", "message": {"content": [{"type": "text", "text": f"سمعت: {said}"}]}},
                      {"type": "result", "subtype": "success", "is_error": False, "usage": {}}):
            self.lines.put(json.dumps(event, ensure_ascii=False) + "\n")

    def flush(self) -> None:
        pass

    def close(self) -> None:
        pass

    # stdout
    def __iter__(self):
        return self

    def __next__(self) -> str:
        line = self.lines.get(timeout=5)
        if line is None:
            raise StopIteration
        return line

    # the process
    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        return self.returncode

    def die(self) -> None:
        if self.returncode is None:
            self.returncode = 1
            self.lines.put(None)


class LiveEngineTest(unittest.TestCase):
    def setUp(self) -> None:
        isolate_state(self)
        FakeEngine.started = []
        for patch in (mock.patch.object(claude_code, "find", return_value=list(WORKER)),
                      mock.patch.object(bridge.subprocess, "Popen", side_effect=FakeEngine),
                      mock.patch.object(bridge.proctree, "end", side_effect=lambda p: p.die())):
            patch.start()
            self.addCleanup(patch.stop)
        self.session = bridge.MinionSession(a_minion())
        self.addCleanup(self.session.stop)

    def turn(self, words: str, note: str | None = None) -> list[dict]:
        return list(self.session.stream(words, note))

    def test_one_process_serves_every_turn(self) -> None:
        first = self.turn("مرحبا")
        second = self.turn("كيفك")
        self.assertEqual(len(FakeEngine.started), 1)
        engine = FakeEngine.started[0]
        self.assertEqual(engine.heard, ["مرحبا", "كيفك"])
        self.assertIsNone(engine.returncode, "the engine must still be up after the turn")
        for events in (first, second):
            self.assertEqual([e["kind"] for e in events][:1], ["ready"])
            self.assertIn("text", [e["kind"] for e in events])

    def test_the_first_process_opens_the_session_and_a_later_one_resumes_it(self) -> None:
        self.turn("مرحبا")
        self.assertIn("--session-id", FakeEngine.started[0].cmd)
        self.session.stop()
        self.turn("رجعت")
        self.assertEqual(len(FakeEngine.started), 2)
        self.assertIn("--resume", FakeEngine.started[1].cmd)
        self.assertEqual(FakeEngine.started[0].returncode, 1, "«وقّف» put the first one down")

    def test_different_flags_are_a_different_process(self) -> None:
        self.turn("مرحبا", note="بالصوت")
        self.turn("مرحبا", note="بالكتابة")
        self.assertEqual(len(FakeEngine.started), 2)
        self.assertEqual(FakeEngine.started[0].returncode, 1)

    def test_warming_starts_the_engine_the_turn_then_uses(self) -> None:
        self.session.warm("ملاحظة")
        self.assertEqual(len(FakeEngine.started), 1)
        self.turn("مرحبا", note="ملاحظة")
        self.assertEqual(len(FakeEngine.started), 1)
        self.assertEqual(FakeEngine.started[0].heard, ["مرحبا"])

    def test_the_idle_clock_puts_it_down_but_never_mid_turn(self) -> None:
        self.turn("مرحبا")
        engine = FakeEngine.started[0]
        self.session._process = engine          # as if a turn were running
        self.session._idle_end(engine)
        self.assertIsNone(engine.returncode, "a running turn is not idle")
        self.session._process = None
        self.session._idle_end(engine)
        self.assertEqual(engine.returncode, 1)
        self.assertIsNone(self.session._live)

    def test_a_login_that_changed_puts_an_idle_engine_down_and_the_next_turn_starts_a_new_one(self) -> None:
        # Without this the engine kept the old account.
        self.turn("مرحبا")
        old = FakeEngine.started[0]
        self.session.account_changed()
        self.assertEqual(old.returncode, 1, "an idle engine on the old login goes at once")
        self.turn("كيفك")
        self.assertEqual(len(FakeEngine.started), 2)
        self.assertEqual(FakeEngine.started[1].heard, ["كيفك"])

    def test_a_login_that_changed_mid_answer_lets_the_answer_finish_then_puts_it_down(self) -> None:
        self.turn("مرحبا")
        engine = FakeEngine.started[0]
        self.session._process = engine          # as if a turn were running
        self.session.account_changed()
        self.assertIsNone(engine.returncode, "never mid-answer")
        self.session._process = None
        self.turn("كيفك")                       # the next turn does not reuse it
        self.assertEqual(engine.returncode, 1)
        self.assertEqual(len(FakeEngine.started), 2)

    def test_an_engine_that_dies_mid_turn_is_an_error_and_is_not_kept(self) -> None:
        self.turn("مرحبا")
        FakeEngine.started[0].dies_on_hearing = True
        with self.assertRaises(bridge.BridgeError):
            self.turn("وبعدين؟")
        self.assertIsNone(self.session._live)
        self.assertEqual(len(FakeEngine.started), 1, "a failed turn is not retried behind their back")

    def test_an_engine_found_dead_before_the_turn_is_replaced(self) -> None:
        """It went down while nobody was talking (a crash, the machine) -- the turn starts a new one."""
        self.turn("مرحبا")
        FakeEngine.started[0].die()
        events = self.turn("رجعت")
        self.assertEqual(len(FakeEngine.started), 2)
        self.assertIn("--resume", FakeEngine.started[1].cmd)
        self.assertIn("text", [e["kind"] for e in events])

    # ---- words written into a turn that is running ------------------------

    def steered_turn(self, mode: str) -> tuple[list[dict], bool]:
        self.turn("مرحبا")                                  # the engine is up
        FakeEngine.started[0].steer_mode = mode
        FakeEngine.started[0].heard = []
        took, events = None, []
        with mock.patch.object(bridge, "STEER_GRACE", 0.2):
            for event in self.session.stream("اقرا الملفات"):
                events.append(event)
                if event["kind"] == "text" and took is None:
                    took = self.session.steer("والملف التاني كمان")
        return events, took

    def test_words_that_slip_into_the_turn_are_answered_in_it(self) -> None:
        events, took = self.steered_turn("slips_in")
        self.assertTrue(took)
        said = [e["text"] for e in events if e["kind"] == "text"]
        self.assertEqual(["سمعت: اقرا الملفات", "سمعت: والملف التاني كمان"], said)
        self.assertEqual(["سمعت: كيفك"], [e["text"] for e in self.turn("كيفك") if e["kind"] == "text"])

    def test_words_answered_as_a_turn_of_their_own_are_still_this_turn(self) -> None:
        # Measured too late for a tool step, the engine ends the turn and starts another one on
        # them. Left unread, that second turn would be the next turn's first words.
        events, took = self.steered_turn("own_turn")
        self.assertTrue(took)
        said = [e["text"] for e in events if e["kind"] == "text"]
        self.assertEqual(["سمعت: اقرا الملفات", "سمعت: والملف التاني كمان"], said)
        self.assertEqual(["سمعت: كيفك"], [e["text"] for e in self.turn("كيفك") if e["kind"] == "text"])

    def test_no_turn_open_no_words_taken(self) -> None:
        self.assertFalse(self.session.steer("مين هون؟"))            # nothing up yet
        self.turn("مرحبا")
        self.assertFalse(self.session.steer("وبعدين؟"))             # up, but between turns
        self.assertEqual(["مرحبا"], FakeEngine.started[0].heard)

    def test_a_command_that_is_not_the_worker_does_not_stay_up(self) -> None:
        with mock.patch.object(claude_code, "find", return_value=[r"C:\not-a-real-install\claude.exe"]):
            self.assertIsNone(self.session._live_for(None, None))
        self.assertEqual(FakeEngine.started, [])


if __name__ == "__main__":
    unittest.main()
