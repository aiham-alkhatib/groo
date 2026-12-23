"""The skills' runtime is core (skill_runtime.py): two-installers plan, step 2.

ONE LIST: the panel's `/name` and menu (skill_runtime.given_to) and the locked session's
`use_skill` (broker.py, which keeps its own copy of the rule on purpose) must see the same skills in
the same folder. Moving one half of it is the moment they drift apart without a test saying so.
Dummy files only.
"""
from __future__ import annotations

import ast
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT))
import broker as broker_mod  # noqa: E402
import broker_fixture as fixture  # noqa: E402
import brokered  # noqa: E402
import skill_runtime  # noqa: E402
import skills  # noqa: E402

STORE_MODULES = {"skills", "skill_index", "skill_leads", "skill_orders", "connectors", "plugin_store",
                 "local_check", "newborn", "conceive", "box_packages", "skill_check"}


def imports_of(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            out.add(node.module.split(".")[0])
    return out


class SplitTest(unittest.TestCase):
    def test_the_runtime_imports_nothing_from_the_store(self):
        found = imports_of(ROOT / "skill_runtime.py") & STORE_MODULES
        self.assertFalse(found, found)

    def test_skills_re_exports_the_same_objects(self):
        for name in ("STORE", "WHEELS", "SECTION", "GIVEN_FOLDER", "assignments", "given_to", "invocation",
                     "arabic", "short", "_front_matter", "_read", "_meta_of", "_shelf", "_own_skill"):
            self.assertIs(getattr(skills, name), getattr(skill_runtime, name), name)

    def test_core_callers_reach_the_runtime_not_the_store(self):
        for module in ("hub.py", "bridge.py", "broker_policy.py"):
            found = imports_of(ROOT / module)
            self.assertIn("skill_runtime", found, module)
            self.assertNotIn("skills", found, module)


class TheRulesAgree(unittest.TestCase):
    """The same folder, the same name rule, the same size, on both sides of the lock."""

    def test_the_folder(self):
        self.assertEqual(broker_mod.SKILLS_DIR, skill_runtime.GIVEN_FOLDER.as_posix())

    def test_the_name_rule(self):
        self.assertEqual(broker_mod.SKILL_NAME.pattern, skill_runtime.SLASH_NAME.pattern)

    def test_the_size(self):
        self.assertEqual(broker_mod.SKILL_TEXT, skill_runtime.SKILL_TEXT)

    def test_the_lock_serves_use_skill(self):
        self.assertIn(broker_mod.USE_SKILL["name"], brokered.TOOL_NAMES)


class TheListsAgree(unittest.TestCase):
    """One folder, read by both: the names must be the same set."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="skill-runtime-"))
        self.fx = fixture.build(self.tmp)
        self.alpha = self.fx["vault"] / "agents" / "alpha"
        skill_runtime._said_cache = None

    def tearDown(self):
        for p in self.alpha.rglob("*"):
            if os.path.isjunction(p):
                os.rmdir(p)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def put(self, name: str, text: str | None = "---\nname: x\ndescription: Does x.\n---\n\nBody\n") -> None:
        home = self.alpha / ".claude" / "skills" / name
        home.mkdir(parents=True, exist_ok=True)
        if text is not None:
            (home / "SKILL.md").write_text(text, encoding="utf-8")

    def test_the_same_names_from_the_same_folder(self):
        self.put("letters")
        self.put("pdf.v2")
        self.put("no-skill-file", None)          # a folder with no SKILL.md is not a skill, for either
        self.put("-starts-with-a-dash")          # the name rule refuses it, for either
        with mock.patch.object(skill_runtime.vault, "resolve", lambda cwd: cwd):
            panel = {s["name"] for s in skill_runtime.given_to(str(self.alpha))}
        tool = next(t for t in broker_mod.Broker(str(self.fx["policy"]), "alpha")
                    .handle({"id": 1, "method": "tools/list"})["result"]["tools"] if t["name"] == "use_skill")
        locked = set(re.findall(r"^- ([^:]+):", tool["description"], flags=re.M))
        self.assertEqual(panel, {"letters", "pdf.v2"})
        self.assertEqual(locked, panel)


if __name__ == "__main__":
    unittest.main()
