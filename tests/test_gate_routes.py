"""The action gate as the panel serves it: the hook's routes, the user's route, the hub's rules.

The hub's gate is swapped for one on a temporary file, so no test ever writes to the real record.
"""
from __future__ import annotations

import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import action_gate
import server
from hub import hub
from tests.test_action_gate import classify


class GateRoutes(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        cls.dir = tempfile.TemporaryDirectory()
        cls.real = hub.gate
        hub.gate = action_gate.Gate(Path(cls.dir.name) / "a.sqlite", classify=classify)
        cls.panel = server.Panel(port=8930)
        cls.panel.start()
        cls.port = cls.panel.port

    @classmethod
    def tearDownClass(cls) -> None:
        cls.panel.stop()
        hub.gate._db.close()
        hub.gate = cls.real
        cls.dir.cleanup()

    def call(self, path, body, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        head = {"Host": f"127.0.0.1:{self.port}", "Content-Type": "application/json"}
        head.update(headers or {})
        conn.request("POST", path, body=json.dumps(body), headers=head)
        res = conn.getresponse()
        out = res.status, json.loads(res.read() or b"{}")
        conn.close()
        return out

    def hook(self, tool, tool_input, **extra):
        body = {"minion": "alpha", "session": "s1", "key": hub.gate.key("alpha", "s1"),
                "tool_name": tool, "tool_input": tool_input, "tool_use_id": "t1"}
        body.update(extra)
        return body

    def user(self):
        return {"X-Minion-Token": self.panel.token, "Origin": self.panel.origin}

    def test_the_port_is_given_to_the_gate(self):
        self.assertEqual(hub.gate.port, self.port)

    def test_a_read_through_the_hook_route(self):
        self.assertEqual(self.call("/gate/check", self.hook("mcp__fake__list_inbox", {})),
                         (200, {"decision": "allow", "reason": "read"}))

    def test_a_wrong_key_or_another_minion_is_refused(self):
        self.assertEqual(self.call("/gate/check", self.hook("mcp__fake__list_inbox", {}, key="x"))[0], 401)
        self.assertEqual(self.call("/gate/check", self.hook("mcp__fake__list_inbox", {}, minion="gamma"))[0], 401)

    def test_a_browser_cannot_reach_the_hook_route(self):
        status, _ = self.call("/gate/check", self.hook("mcp__fake__list_inbox", {}),
                              {"Origin": self.panel.origin})
        self.assertEqual(status, 401)

    def test_an_approval_from_another_origin_or_with_none_is_refused(self):
        """Company case A03: the one approval route is a panel write -- our Origin, or nothing moves.
        (The CSRF guard here is the Origin check plus the seat; there is no separate CSRF token.)"""
        started = hub.gate.check("alpha", "s1", "mcp__fake__send_message", {"to": "demo@example.test"},
                                 wait=False)
        card = hub.gate.card(started["action"])
        body = {"id": card["id"], "fingerprint": card["fingerprint"], "approve": True}
        self.assertEqual(self.call("/api/actions", body, {"X-Minion-Token": self.panel.token,
                                                          "Origin": "http://evil.example"})[0], 401)
        self.assertEqual(self.call("/api/actions", body, {"X-Minion-Token": self.panel.token})[0], 401)
        self.assertEqual(hub.gate.card(card["id"])["state"], "pending")
        hub.gate.decide(card["id"], card["fingerprint"], False)

    def test_the_user_approves_and_the_waiting_hook_gets_allow(self):
        answer = {}
        waiting = threading.Thread(target=lambda: answer.update(
            self.call("/gate/check", self.hook("mcp__fake__send_message", {"to": "demo@example.test", "text": "hi"}))[1]))
        waiting.start()
        for _ in range(100):
            cards = hub.gate.waiting()
            if cards:
                break
            threading.Event().wait(0.05)
        card = cards[0]
        # Without the panel's own credentials: refused.
        self.assertEqual(self.call("/api/actions", {"id": card["id"], "fingerprint": card["fingerprint"],
                                                    "approve": True})[0], 401)
        status, out = self.call("/api/actions", {"id": card["id"], "fingerprint": card["fingerprint"],
                                                 "approve": True}, self.user())
        self.assertEqual((status, out["ok"]), (200, True))
        waiting.join(10)
        self.assertEqual(answer["decision"], "allow")
        self.assertEqual(self.call("/gate/done", self.hook("", None, ok=True))[1], {"ok": True})
        self.assertEqual(hub.gate.card(card["id"])["state"], "succeeded")

    def test_an_edit_goes_to_the_file_claims_not_to_an_approval(self):
        # Item 37 phase 4: the same hook, the same key -- but an edit asks whether another session
        # holds the file, and never becomes an action waiting for a yes.
        with patch.object(hub, "file_gate", return_value={"decision": "allow", "reason": "free"}) as gate:
            status, out = self.call("/gate/check", self.hook("Edit", {"file_path": "plan.md"}, cwd="C:/x"))
        # Free is not granted: "pass", so the hook says nothing and the engine's permission check runs.
        self.assertEqual((200, "pass"), (status, out["decision"]))
        gate.assert_called_once_with("alpha", "s1", "Edit", {"file_path": "plan.md"}, "C:/x")
        self.assertEqual([], hub.gate.waiting())

    def test_an_edit_with_a_key_that_is_not_its_own_is_refused(self):
        body = self.hook("Write", {"file_path": "plan.md"})
        body["key"] = hub.gate.key("alpha", "another-session")
        with patch.object(hub, "file_gate") as gate:
            status, _ = self.call("/gate/check", body)
        self.assertEqual(401, status)
        gate.assert_not_called()

    def test_their_answer_on_the_card_needs_the_panels_credentials(self):
        with patch.object(hub, "answer_conflict", return_value={"ok": True}) as answer:
            self.assertEqual(401, self.call("/api/conflict", {"id": "c1", "choice": "go"})[0])
            answer.assert_not_called()
            self.assertEqual((200, {"ok": True}), self.call("/api/conflict", {"id": "c1", "choice": "go"}, self.user()))
        answer.assert_called_once_with("c1", "go")


class HubRules(unittest.TestCase):

    def test_a_connector_tool_is_never_granted_by_name(self):
        for decision in ("once", "always"):
            hub.pending = {"minion": "alpha", "tool": "mcp__fake__send_message", "message": "", "text": ""}
            with patch.object(hub, "_remember_grant") as remember, patch.object(hub, "ask") as ask:
                out = hub.decide(decision)
            self.assertFalse(out["ok"])
            remember.assert_not_called()
            ask.assert_not_called()
            self.assertNotIn("mcp__fake__send_message", hub._grants.get("alpha", []))

    def test_codex_gets_no_connectors_without_a_gate(self):
        with patch("mcp_runtime.codex_overrides",return_value=["-c", "mcp_servers.x.url=\"https://x\""]):
            self.assertEqual(hub.connector_flags("alpha", "codex"), [])


if __name__ == "__main__":
    unittest.main()
