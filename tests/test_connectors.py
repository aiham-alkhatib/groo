"""Connectors (phase 1): registry entries read safely, given per minion, never to a locked one."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import bridge
import connectors
import mcp_runtime
from tests.lang_fixture import in_arabic

setUpModule = in_arabic


def entry(name="com.example/mail", remotes=None, packages=None, **server):
    return {"server": {"name": name, "description": "Mail for agents", "version": "1.0.0",
                       "remotes": remotes if remotes is not None else [{"type": "streamable-http", "url": "https://mcp.example.com/mcp"}],
                       "packages": packages or [], **server},
            "_meta": {"io.modelcontextprotocol.registry/official": {"updatedAt": "2026-09-01T10:00:00Z"}}}


class CardTest(unittest.TestCase):
    def test_a_remote_entry_is_offered(self) -> None:
        one = connectors.card(entry())
        self.assertEqual((one["kind"], one["transport"], one["url"]), ("remote", "http", "https://mcp.example.com/mcp"))
        self.assertEqual(one["publisher"], {"who": "example.com", "how": "نطاق"})
        self.assertEqual(one["updated"], "2026-09-01")

    def test_a_github_namespace_names_the_account(self) -> None:
        self.assertEqual(connectors.publisher("io.github.sam/tool"), {"who": "sam", "how": "حساب GitHub"})

    def test_local_packages_wait_for_phase_two(self) -> None:
        one = connectors.card(entry(remotes=[], packages=[{"registryType": "npm", "identifier": "x"}]))
        self.assertEqual(one["kind"], "local")

    def test_a_required_header_means_a_key_typed_in(self) -> None:
        remote = [{"type": "streamable-http", "url": "https://a.example/mcp",
                   "headers": [{"name": "Authorization", "isRequired": True, "isSecret": True}]}]
        self.assertEqual(connectors.card(entry(remotes=remote))["kind"], "needs-key")

    def test_a_url_with_a_blank_to_fill_is_not_offered(self) -> None:
        remote = [{"type": "streamable-http", "url": "https://{tenant}.example/mcp"}]
        self.assertEqual(connectors.card(entry(remotes=remote))["kind"], "needs-key")

    def test_plain_http_is_never_offered(self) -> None:
        remote = [{"type": "streamable-http", "url": "http://a.example/mcp"}]
        self.assertEqual(connectors.card(entry(remotes=remote))["kind"], "none")

    def test_nonsense_is_dropped(self) -> None:
        self.assertIsNone(connectors.card({"server": {"description": "no name"}}))
        self.assertIsNone(connectors.card("x"))

    def test_only_the_registry_host_is_read(self) -> None:
        with self.assertRaises(connectors.RegistryError):
            connectors._get("https://evil.example/v0/servers")


class IconTest(unittest.TestCase):
    def test_candidates_best_first_and_never_svg(self) -> None:
        server = {"name": "io.github.someone/tool",
                  "icons": [{"src": "https://a.example/logo.svg", "mimeType": "image/svg+xml"},
                            {"src": "https://a.example/logo.png", "mimeType": "image/png"},
                            {"src": "http://a.example/plain.png"}]}
        self.assertEqual(connectors.icon_candidates(server, "https://mcp.a.example/mcp", ""),
                         ["https://a.example/logo.png", "https://mcp.a.example/favicon.ico",
                          "https://github.com/someone.png?size=64"])

    def test_a_host_on_this_machine_or_network_is_refused(self) -> None:
        for host in ("127.0.0.1", "localhost", "192.168.1.1", "10.0.0.5", "169.254.169.254", None):
            with self.subTest(host=host):
                self.assertFalse(connectors._public(host))
        self.assertIsNone(connectors._picture("https://127.0.0.1:8760/api/minions"))
        self.assertIsNone(connectors._picture("http://example.com/x.png"))

    def test_only_picture_bytes_are_kept(self) -> None:
        class Answer:
            def __init__(self, data): self.data = data
            def read(self, n): return self.data
            def __enter__(self): return self
            def __exit__(self, *a): return False
        for data, kind in ((b"\x89PNG\r\n\x1a\nrest", "image/png"), (b"<svg onload=x>", None),
                           (b"<html>", None), (b"RIFF\0\0\0\0WEBPVP8", "image/webp")):
            with self.subTest(kind=kind), \
                 mock.patch.object(connectors, "_public", lambda host: True), \
                 mock.patch.object(connectors.urllib.request.OpenerDirector, "open", lambda *a, **k: Answer(data)):
                got = connectors._picture("https://a.example/i")
                self.assertEqual(got[1] if got else None, kind)


class GiveTest(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp())
        self.saved: dict = {}
        self.patches = [
            # The files are read and written by the core half (mcp_runtime.py): a patch on the
            # re-exported name alone would leave them on the real store.
            mock.patch.object(connectors, "STORE", self.dir),
            mock.patch.object(mcp_runtime, "STORE", self.dir),
            mock.patch.object(connectors.app_settings, "section", lambda name: dict(self.saved)),
            mock.patch.object(connectors.app_settings, "remember",
                              lambda name, key, value: self.saved.__setitem__(key, value)),
            mock.patch.object(connectors, "detail", lambda name: connectors.card(entry(name))),
        ]
        for p in self.patches:
            p.start()
        self.family = {m: SimpleNamespace(id=m, name=m.upper()) for m in ("beta", "cyber", "gamma")}

    def tearDown(self) -> None:
        for p in self.patches:
            p.stop()
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_given_to_one_minion_only(self) -> None:
        out = connectors.give("com.example/mail", ["beta"], self.family)
        self.assertTrue(out["ok"])
        self.assertEqual(self.saved, {"beta": ["com.example/mail"]})
        self.assertEqual(connectors.servers_for("cyber"), [])
        self.assertEqual(connectors.servers_for("beta"),
                         [{"key": "com_example_mail", "type": "http", "url": "https://mcp.example.com/mcp"}])

    def test_taking_it_back_is_the_same_save(self) -> None:
        connectors.give("com.example/mail", ["beta", "cyber"], self.family)
        connectors.give("com.example/mail", ["cyber"], self.family)
        self.assertEqual(self.saved["beta"], [])
        self.assertEqual(self.saved["cyber"], ["com.example/mail"])

    def test_an_entry_that_is_not_remote_is_refused(self) -> None:
        with mock.patch.object(connectors, "detail",
                               lambda name: connectors.card(entry(name, remotes=[], packages=[{"x": 1}]))):
            self.assertIn("error", connectors.give("com.example/local", ["beta"], self.family))

    def test_the_files_each_tool_is_given(self) -> None:
        connectors.give("com.example/mail", ["beta"], self.family)
        path = connectors.config_file("beta")
        self.assertEqual(json.loads(path.read_text(encoding="utf-8")),
                         {"mcpServers": {"com_example_mail": {"type": "http", "url": "https://mcp.example.com/mcp"}}})
        self.assertIsNone(connectors.config_file("cyber"))
        self.assertEqual(connectors.codex_overrides("beta"),
                         ["-c", 'mcp_servers.com_example_mail.url="https://mcp.example.com/mcp"'])


class DriverTest(unittest.TestCase):
    def tearDown(self) -> None:
        bridge.MinionSession.connectors = None

    def minion(self):
        # An id no settings file names, for the reason spelled out at `a_minion` in test_bridge.py:
        # this class is about the connector flags, and a real id drags this machine's settings in.
        return bridge.Minion(id="fixture-minion", name="بيتا", emoji="🎯", field="اللغة", cwd=".", voice="Kore")

    def test_no_hook_no_flags(self) -> None:
        cmd = bridge.MinionSession(self.minion(), session_id="x")._command(None)
        self.assertNotIn("--mcp-config", cmd)

    def test_the_hook_reaches_the_command(self) -> None:
        asked = []
        bridge.MinionSession.connectors = lambda minion, tool: asked.append((minion, tool)) or ["--mcp-config", "f.json"]
        cmd = bridge.MinionSession(self.minion(), session_id="x")._command(None)
        self.assertEqual(cmd[cmd.index("--mcp-config") + 1], "f.json")
        self.assertEqual(asked, [("fixture-minion", "claude")])


if __name__ == "__main__":
    unittest.main()
