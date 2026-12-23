"""The usage card's controls, asked of the real server the way the page asks.

The card over the ring lets them pick where a conversation compacts. The page reads the choices from
GET /api/context and sends one back with POST /api/compact {cap}. Both are asked here of the real
`server.Panel` (Alpha's lesson of a fixture answers every path, the server is the contract).

Nothing here writes: the one POST carries a cap that is not offered, which is refused before anything
is saved -- a test that picked a real cap would change the user's settings.
"""
from __future__ import annotations

import http.client
import json
import unittest

import hub as hub_module
import server
from hub import hub


class CompactRoutes(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        import test_server
        test_server.fixture_family(cls)
        cls.panel = server.Panel(port=8941)
        cls.panel.start()
        cls.port = cls.panel.port
        cls.who = next(iter(hub.minions), "")

    @classmethod
    def tearDownClass(cls) -> None:
        cls.panel.stop()

    def call(self, method, path, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        head = {"Host": f"127.0.0.1:{self.port}", "Content-Type": "application/json",
                "X-Minion-Token": self.panel.token, "Origin": self.panel.origin}
        conn.request(method, path, body=None if body is None else json.dumps(body), headers=head)
        res = conn.getresponse()
        out = res.status, res.read()
        conn.close()
        return out

    def test_the_context_offers_the_caps(self):
        if not self.who:
            self.skipTest("no minions on this machine")
        status, raw = self.call("GET", f"/api/context?minion={self.who}")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw)["caps"], list(hub_module.COMPACT_CAPS))

    def test_a_cap_not_offered_is_refused_and_nothing_is_saved(self):
        if not self.who:
            self.skipTest("no minions on this machine")
        before = hub.compact_cap()
        status, raw = self.call("POST", "/api/compact", {"minion": self.who, "cap": 12_345})
        self.assertEqual(status, 400)
        self.assertFalse(json.loads(raw)["ok"])
        self.assertEqual(hub.compact_cap(), before)


if __name__ == "__main__":
    unittest.main()
