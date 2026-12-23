import unittest
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from drivers import codex


class ClaudePermissionDetails(unittest.TestCase):
    def test_permission_display_hides_credentials_and_is_bounded(self):
        import tool_views
        shown = tool_views.permission_detail({"token": "secret-value", "command": "echo ok"})
        self.assertNotIn("secret-value", shown)
        self.assertIn("echo ok", shown)
        shown = tool_views.permission_detail({"command": "x" * 10000})
        self.assertLess(len(shown), 6100)
        self.assertTrue(shown.endswith("[…]"))

    def test_details_match_only_the_denied_call(self):
        from drivers import claude_code
        session = SimpleNamespace()
        list(claude_code.DRIVER.translate({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "id": "a", "name": "Bash", "input": {"command": "python check.py"}}]}}, session))
        event = {"type": "system", "subtype": "permission_denied", "tool_name": "Bash", "message": "Approval needed"}
        unknown = list(claude_code.DRIVER.translate(event, session))[0]
        self.assertEqual(unknown["detail"], "")
        matched = list(claude_code.DRIVER.translate({**event, "tool_use_id": "a"}, session))[0]
        self.assertIn("python check.py", matched["detail"])
        other = list(claude_code.DRIVER.translate({**event, "tool_use_id": "other"}, session))[0]
        self.assertEqual(other["detail"], "")


class PermissionTranslationTest(unittest.TestCase):
    def test_extra_write_roots_require_both_grants_and_write_tool(self):
        with tempfile.TemporaryDirectory() as root:
            read = Path(root, 'read'); read.mkdir()
            write = Path(root, 'write'); write.mkdir()
            ungranted = Path(root, 'ungranted'); ungranted.mkdir()
            minion = SimpleNamespace(model='', cwd=root, allowed_tools=['Write'],
                add_dirs=[str(read), str(write)], writable_dirs=[str(write), str(ungranted)])
            session = SimpleNamespace(started=False, session_id=None, minion=minion)
            with patch.object(codex, 'find', return_value=['codex']):
                cmd = codex.DRIVER.command(session, 'test')
                roots = [cmd[i+1] for i, value in enumerate(cmd) if value == '--add-dir']
                self.assertEqual(roots, [str(write)])
                minion.allowed_tools = ['Read']
                self.assertNotIn('--add-dir', codex.DRIVER.command(session, 'test'))
                minion.allowed_tools = ['Write']
                del minion.writable_dirs
                self.assertNotIn('--add-dir', codex.DRIVER.command(session, 'test'))

    def command(self, tools, extra=None):
        session = SimpleNamespace(started=False, session_id=None,
            minion=SimpleNamespace(model='', cwd='.', add_dirs=[], allowed_tools=tools))
        with patch.object(codex, 'find', return_value=['codex']):
            cmd = codex.DRIVER.command(session, 'test', extra_tools=extra)
        return cmd[cmd.index('--sandbox') + 1]

    def test_read_search_and_unknown_grants_do_not_enable_writes(self):
        for tool in ('Read', 'Grep', 'Glob', 'WebSearch', 'WebFetch',
                     'TodoWrite', 'Task', 'Bash', 'PowerShell', 'unknown'):
            with self.subTest(tool=tool):
                self.assertEqual(self.command([tool]), 'read-only')
                self.assertEqual(self.command([], [tool]), 'read-only')

    def test_explicit_file_write_grants_enable_workspace_writes(self):
        for tool in ('Write', 'Edit', 'MultiEdit'):
            self.assertEqual(self.command([tool]), 'workspace-write')
            self.assertEqual(self.command(['WebSearch'], [tool]), 'workspace-write')
