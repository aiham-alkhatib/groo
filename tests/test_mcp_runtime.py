"""The connectors' runtime is core (mcp_runtime.py).

What this guards: the runtime must not reach back into the store (connectors.py); and callers keep
using connectors.*, so the re-exports must be the very same objects -- not copies that a later edit
lets drift apart."""
import ast
import unittest
from pathlib import Path

import connectors
import mcp_runtime

ROOT = Path(__file__).resolve().parent.parent
STORE_MODULES = {"connectors", "plugin_store", "local_check", "skills", "skill_leads", "skill_orders",
                 "newborn", "conceive"}


class SplitTest(unittest.TestCase):
    def test_the_runtime_imports_nothing_from_the_store(self):
        tree = ast.parse((ROOT / "mcp_runtime.py").read_text(encoding="utf-8"))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported |= {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        self.assertFalse(imported & STORE_MODULES, imported & STORE_MODULES)

    def test_connectors_re_exports_the_same_objects(self):
        for name in ("STORE", "SECTION", "KINDS_SECTION", "key", "assignments", "blocked",
                     "servers_for", "config_file", "codex_overrides", "tool_kind"):
            self.assertIs(getattr(connectors, name), getattr(mcp_runtime, name), name)

    def test_the_hub_reaches_the_runtime_not_the_store(self):
        tree = ast.parse((ROOT / "hub.py").read_text(encoding="utf-8"))
        names = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        self.assertIn("mcp_runtime", names)
        self.assertNotIn("connectors", names)


if __name__ == "__main__":
    unittest.main()
