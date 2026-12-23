"""The thinking level (the last parity item): chosen per minion and per engine,
and carried to each engine in its own words -- Claude's `--effort`, Codex's `model_reasoning_effort`.

The level lands on a command line, including the locked one, so most of this is about what the two
allow lists let through: a level by name, and nothing else. Nothing here starts an engine.
Run with: python -m unittest tests.test_effort
"""
from __future__ import annotations

import ast
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import brokered                                                 # noqa: E402
import brokered_codex as bc                                     # noqa: E402
import model_choices                                            # noqa: E402
import registry_settings                                        # noqa: E402
from brokered import Refused                                    # noqa: E402
from tests.lang_fixture import in_arabic  # noqa: E402

setUpModule = in_arabic

SESSION = "11111111-2222-3333-4444-555555555555"
BROKER = [r"C:\bin\python.exe", "broker.py", "--identity", "fixture-minion"]
CLAUDE = [r"C:\not-a-real-install\claude.exe"]
CODEX = [r"C:\not-a-real-install\codex.exe"]


class Levels(unittest.TestCase):
    def test_a_level_is_a_word_we_know(self) -> None:
        for level in ("", "low", "high", "max", "ultra"):
            self.assertTrue(model_choices.effort_ok(level), level)
        for level in ("bogus", "HIGH", "high ", "--model", None):
            self.assertFalse(model_choices.effort_ok(level), level)

    def test_each_engine_keeps_its_own(self) -> None:
        stored = {"claude": "high", "codex": "ultra"}
        self.assertEqual(model_choices.effort_for("claude", stored), "high")
        self.assertEqual(model_choices.effort_for("codex", stored), "ultra")
        self.assertEqual(model_choices.effort_for("antigravity", stored), "")

    def test_a_stored_word_that_is_not_a_level_is_never_read_back(self) -> None:
        self.assertEqual(model_choices.effort_for("claude", {"claude": "--dangerously"}), "")


class LockedClaude(unittest.TestCase):
    def setUp(self) -> None:
        self.root = tempfile.TemporaryDirectory()
        self.addCleanup(self.root.cleanup)
        self.launch = brokered.prepare(SESSION, BROKER, root=Path(self.root.name))

    def test_the_level_rides_on_the_locked_command(self) -> None:
        cmd = brokered.build(CLAUDE, self.launch, session_id=SESSION, effort="xhigh")
        self.assertEqual(cmd[cmd.index("--effort") + 1], "xhigh")

    def test_no_level_no_flag(self) -> None:
        self.assertNotIn("--effort", brokered.build(CLAUDE, self.launch, session_id=SESSION))

    def test_a_word_that_is_not_a_level_refuses_the_launch(self) -> None:
        with self.assertRaises(Refused):
            brokered.build(CLAUDE, self.launch, session_id=SESSION, effort="bogus")

    def test_the_flag_cannot_swallow_another(self) -> None:
        with self.assertRaises(Refused):
            brokered.build(CLAUDE, self.launch, session_id=SESSION, effort="--add-dir")


class WatchedCodex(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="watched-effort-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.root, ignore_errors=True))
        self.launch = brokered.prepare("alpha", [sys.executable, "broker.py"], root=self.root,
                                       policy={"agent": "alef", "folder": str(self.root / "vault")})

    def test_the_level_is_codexs_config_word(self) -> None:
        cmd = bc.build(list(CODEX), self.launch, session_id="alpha", effort="ultra")
        self.assertIn("model_reasoning_effort='ultra'", cmd)

    def test_a_word_that_is_not_a_level_is_refused(self) -> None:
        cmd = bc.build(list(CODEX), self.launch, session_id="alpha", effort="high")
        bad = [a.replace("'high'", "'bogus'") for a in cmd]
        with self.assertRaises(Refused):
            bc.verify(bad, self.launch, list(CODEX), "alpha")

    def test_it_opens_no_door_for_other_overrides(self) -> None:
        cmd = bc.build(list(CODEX), self.launch, session_id="alpha", effort="high")
        at = cmd.index("model_reasoning_effort='high'")
        widened = [*cmd[:at + 1], "-c", "sandbox_mode='danger-full-access'", *cmd[at + 1:]]
        with self.assertRaises(Refused):
            bc.verify(widened, self.launch, list(CODEX), "alpha")


class OpenSessions(unittest.TestCase):
    def test_claude_and_codex_carry_it_in_their_own_words(self) -> None:
        from drivers import claude_code, codex
        from tests.test_bridge import a_minion
        minion = a_minion()
        minion.efforts = {"claude": "max", "codex": "low"}
        session = SimpleNamespace(minion=minion, session_id=SESSION, started=False)
        with mock.patch.object(claude_code, "find", return_value=CLAUDE):
            cmd = claude_code.DRIVER.command(session, None)
        self.assertEqual(cmd[cmd.index("--effort") + 1], "max")
        minion.driver = "codex"
        with mock.patch.object(codex, "find", return_value=CODEX):
            cmd = codex.DRIVER.command(session, None)
        self.assertIn("model_reasoning_effort='low'", cmd)


class TheSdkPath(unittest.TestCase):
    """The worker hands the level to the SDK, and the SDK must build exactly `--effort <level>`."""

    def test_the_sdk_builds_the_same_flag(self) -> None:
        import sdk_worker
        from tests.test_sdk_worker import WORKER, sdk_command
        with tempfile.TemporaryDirectory() as root:
            launch = brokered.prepare(SESSION, BROKER, root=Path(root))
            cmd = brokered.build(WORKER, launch, session_id=SESSION, effort="high")
            built = sdk_command(cmd)
        self.assertIn("--effort", built)
        self.assertEqual(built[built.index("--effort") + 1], "high")
        self.assertIn("--effort", sdk_worker.FLAGS)


class Hub(unittest.TestCase):
    """set_effort and set_model, compiled out of hub.py the way test_registry_models does it."""

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "minions.json"
        self.path.write_text(json.dumps({"minions": [{"id": "bogus"}]}))
        source = ast.parse((Path(__file__).parents[1] / "hub.py").read_text(encoding="utf-8"))
        cls = next(n for n in source.body if isinstance(n, ast.ClassDef) and n.name == "Hub")
        methods = [n for n in cls.body if isinstance(n, ast.FunctionDef) and
                   n.name in {"set_model", "set_effort", "_levels", "_edit_registry",
                              "models_view", "_locked_model"}]
        isolated = ast.Module(body=[ast.ClassDef(name="Hub", bases=[], keywords=[], body=methods,
                                                 decorator_list=[])], type_ignores=[])
        import drivers
        import model_list
        import i18n
        env = dict(i18n=i18n, model_list=model_list, drivers=drivers, model_choices=model_choices,
                   registry_settings=registry_settings, REGISTRY=self.path)
        # The seat helpers: module functions the methods call, as hub.py has them.
        env['seat_of'] = __import__('conversations').seat_of
        for helper in ('seat_known', 'seat_minion'):
            env[helper] = getattr(__import__('hub'), helper)
        exec(compile(ast.fix_missing_locations(isolated), "hub-methods", "exec"), env)
        self.hub = env["Hub"]()
        self.minion = SimpleNamespace(id="omega", driver="claude", model="opus", models={}, efforts={})
        self.hub.minions = {"omega": self.minion}
        self.hub.plan = {}
        self.hub.model_lists = {"claude": [
            {"value": "opus", "label": "Opus 5.5", "efforts": ["low", "high", "max"], "resolved": "claude-opus-5-5"},
            {"value": "haiku", "label": "Haiku 4.5", "efforts": [], "resolved": "claude-haiku-4-5"},
        ]}

    def test_a_level_the_model_takes_is_kept(self) -> None:
        got = self.hub.set_effort("omega", "max")
        self.assertEqual(got, {"ok": True, "minion": "omega", "effort": "max"})
        self.assertEqual(registry_settings.overrides(self.path, "omega")["efforts"], {"claude": "max"})

    def test_a_level_the_model_does_not_take_is_refused(self) -> None:
        self.assertFalse(self.hub.set_effort("omega", "ultra")["ok"])
        self.assertFalse(self.hub.set_effort("omega", "bogus")["ok"])
        self.assertEqual(self.minion.efforts, {})

    def test_moving_to_a_model_without_levels_drops_it(self) -> None:
        self.hub.set_effort("omega", "high")
        got = self.hub.set_model("omega", "haiku")
        self.assertTrue(got["ok"])
        self.assertEqual(got["effort"], "")

    def test_moving_to_a_model_that_takes_it_keeps_it(self) -> None:
        self.minion.model = "haiku"
        self.hub.model_lists["claude"].append(
            {"value": "sonnet", "label": "Sonnet 5", "efforts": ["high"], "resolved": "claude-sonnet-5"})
        self.minion.efforts = {"claude": "high"}
        self.assertEqual(self.hub.set_model("omega", "sonnet")["effort"], "high")

    def test_a_model_the_engine_never_listed_is_not_second_guessed(self) -> None:
        self.minion.model = "claude-typed-by-hand"
        self.assertTrue(self.hub.set_effort("omega", "xhigh")["ok"])


if __name__ == "__main__":
    unittest.main()
