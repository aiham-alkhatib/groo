"""What a tool gave back reaches the step it belongs to (the Work page).

Before this the driver read the engine's tool call and threw its result away, so the page could show
"Ran npm test" but never what npm test said. Pinned here: the call carries the engine's id, the result
comes out as its own event under that id, a subagent's results are not ours, and a long output keeps
its start and its end.
"""
import threading
import unittest
from types import SimpleNamespace

from drivers.claude_code import RESULT_HEAD, RESULT_TAIL, ClaudeCode, result_text
from tests import test_task_store as store_tests
from tests.test_runs import a_session, quiet_down

SESSION = SimpleNamespace(permission_inputs={})


def events(*raw):
    out = []
    for e in raw:
        out.extend(ClaudeCode().translate(e, SESSION))
    return out


CALL = {"type": "assistant", "message": {"content": [
    {"type": "tool_use", "id": "toolu_1", "name": "Bash", "input": {"command": "npm test"}}]}}
RESULT = {"type": "user", "message": {"role": "user", "content": [
    {"type": "tool_result", "tool_use_id": "toolu_1", "content": "\x1b[32m✓ 12 passed\x1b[0m"}]}}


class DriverReadsResults(unittest.TestCase):
    def test_the_call_carries_its_id_and_the_result_comes_back_under_it(self):
        step, done = events(CALL, RESULT)
        self.assertEqual(("tool", "toolu_1"), (step["kind"], step["use"]))
        self.assertEqual({"kind": "tool_result", "use": "toolu_1", "ok": True, "out": "✓ 12 passed"}, done)

    def test_a_failed_tool_says_so(self):
        failed = {"type": "user", "message": {"content": [
            {"type": "tool_result", "tool_use_id": "t", "is_error": True, "content": "exit 1"}]}}
        self.assertFalse(events(failed)[0]["ok"])

    def test_a_subagents_steps_are_not_ours(self):
        inner = dict(CALL, parent_tool_use_id="toolu_0")
        self.assertNotIn("use", events(inner)[0])
        self.assertEqual([], events(dict(RESULT, parent_tool_use_id="toolu_0")))

    def test_text_blocks_are_joined_and_pictures_left_out(self):
        content = [{"type": "text", "text": "one"}, {"type": "image", "source": {}}, {"type": "text", "text": "two"}]
        self.assertEqual("one\ntwo", result_text(content))

    def test_a_long_output_keeps_its_start_and_its_end(self):
        long = "S" * 5000 + "E" * 5000
        out = result_text(long)
        self.assertTrue(out.startswith("S" * RESULT_HEAD) and out.endswith("E" * RESULT_TAIL))
        self.assertIn(str(10000 - RESULT_HEAD - RESULT_TAIL), out)


class CodexToo(unittest.TestCase):
    def test_a_finished_command_brings_its_output(self):
        from drivers.codex import Codex
        item = {"id": "item_3", "type": "command_execution", "command": "npm test",
                "aggregated_output": "1 failed", "exit_code": 1, "status": "failed"}
        step, done = list(Codex().translate({"type": "item.completed", "item": item}, SESSION))
        self.assertEqual("item_3", step["use"])
        self.assertEqual({"kind": "tool_result", "use": "item_3", "ok": False, "out": "1 failed"}, done)


class HubKeepsResults(unittest.TestCase):
    setUp = store_tests.StoreTests.setUp
    make_hub = store_tests.WorkerTests.make_hub
    wait_done = store_tests.WorkerTests.wait_done

    def tearDown(self):
        quiet_down()
        store_tests.StoreTests.tearDown(self)

    def test_the_result_lands_on_its_steps_line_and_is_published(self):
        hub = self.make_hub()
        hub.voice_on = False                 # a tool step asks whether to say what it is doing
        seen, lock = [], threading.Lock()

        def publish(kind, **data):
            with lock:
                seen.append((kind, data))
        hub.publish = publish
        hub.session_for = lambda who: a_session(lambda *a, **k: iter([
            {"kind": "tool", "tool": "Bash", "detail": "npm test", "use": "toolu_1"},
            {"kind": "tool_result", "use": "toolu_1", "ok": True, "out": "12 passed"},
            {"kind": "tool_result", "use": "toolu_nobody", "ok": True, "out": "lost"},
            {"kind": "tool", "tool": "Read", "detail": "letter.txt", "use": "toolu_2"},
            {"kind": "tool_result", "use": "toolu_2", "ok": True, "out": "Dear landlord, my account is"},
            {"kind": "text", "text": "done"}]), who)
        task = hub.ask("a", "go")
        self.wait_done(task["id"])
        step, read = [n for n in hub.convos.active("a")["notes"] if n.get("who") == "tool"]
        self.assertEqual(("12 passed", True), (step.get("out"), step.get("ok")))
        # A read file's words are their file: done, and not copied into the conversation.
        self.assertEqual(("", True), (read.get("out"), read.get("ok")))
        results = [d for k, d in seen if k == "tool-result"]
        self.assertEqual([step["id"], read["id"]], [d["id"] for d in results])
        self.assertNotIn("landlord", str(results))
        self.assertEqual("a", results[0]["minion"])
        self.assertEqual([], [d for k, d in seen if k == "error"])


if __name__ == "__main__":
    unittest.main()
