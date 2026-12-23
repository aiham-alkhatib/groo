"""The wall around the program's code (code_wall.py).

Only the keeper reads, lists, searches or writes the program. The spellings below are the ones the
engine's own deny rules were measured to let through, and
the ones that were measured to hold -- so a regression in either direction shows here.
"""
import io
import json
import os
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import code_wall as cw

REPO = str(cw.ROOT)
HUB = os.path.join(REPO, "hub.py")
MINE = r"C:\Users\someone\vault\03 Projects\law"

# The keepers are this machine's setting, and a test never reads the machine's settings:
# the cases below are a machine with the wall up, said here -- "code_wall": {"keepers": ["keeper"]}.
_KEEPERS = patch.object(cw, "keepers", lambda: frozenset({"keeper"}))
# And "constitution_writers": ["writer"].
_HIS_WRITER = patch.object(cw, "constitution_writers", lambda: frozenset({"writer"}))
# And the wall up -- "on": true; off is every other machine's (WallOffTests).
_HIS_WALL = patch.object(cw, "on", lambda: True)


def setUpModule():
    _KEEPERS.start()
    _HIS_WRITER.start()
    _HIS_WALL.start()


def tearDownModule():
    _HIS_WALL.stop()
    _HIS_WRITER.stop()
    _KEEPERS.stop()


class WallOffTests(unittest.TestCase):
    """A machine that did not turn the wall on: nothing taken, nothing carried."""

    def setUp(self):
        _HIS_WALL.stop()
        self.addCleanup(_HIS_WALL.start)

    def said(self, section):
        return patch("settings.section", lambda name, defaults=None: {**(defaults or {}), **section}
                     if name == cw.SECTION else dict(defaults or {}))

    def test_off_unless_said_true(self):
        for section in ({}, {"on": "yes"}, {"on": 1}, {"on": False}):
            with self.subTest(section=section), self.said(section):
                self.assertFalse(cw.on())
        with self.said({"on": True}):
            self.assertTrue(cw.on())
        with patch("settings.section", side_effect=RuntimeError("unreadable")):
            self.assertFalse(cw.on())

    def test_off_takes_nothing_and_carries_nothing(self):
        with self.said({"keepers": ["keeper"]}):
            self.assertEqual(cw.settings("other"), {})
            self.assertEqual(cw.tools("other", ["Read", "Bash", "PowerShell"]), ["Read", "Bash", "PowerShell"])
            self.assertTrue(cw.engine_allowed("other", "codex"))
            self.assertTrue(cw.grant_allowed("other", "Bash"))


class KeepersAreTheMachinesTests(unittest.TestCase):
    """Nobody is a keeper unless this machine's settings say so."""

    def setUp(self):
        _KEEPERS.stop()
        self.addCleanup(_KEEPERS.start)
        self.addCleanup(setattr, cw, "_closed", False)

    def said(self, section):
        return patch("settings.section", lambda name, defaults=None: dict(section) if name == cw.SECTION else {})

    def test_a_product_machine_has_no_keeper_even_for_a_minion_called_keeper(self):
        with self.said({}):
            self.assertFalse(cw.keeper("keeper"))
            self.assertEqual(cw.tools("keeper", ["Read", "Bash", "PowerShell"]), ["Read"])
            self.assertTrue(cw.refuses("keeper", "Read", {"file_path": HUB}, MINE))
            self.assertFalse(cw.engine_allowed("keeper", "codex"))

    def test_the_machines_setting_makes_its_keeper(self):
        with self.said({"keepers": ["keeper"]}):
            self.assertTrue(cw.keeper("keeper"))
            self.assertFalse(cw.keeper("other"))

    def test_the_engineers_edition_closes_it_whatever_the_setting_says(self):
        with self.said({"keepers": ["keeper"]}):
            cw.close_keepers()
            self.assertFalse(cw.keeper("keeper"))
            self.assertEqual(cw.settings("keeper")["hooks"]["PreToolUse"][0]["matcher"],
                             "|".join(cw.FILE_TOOLS))

    def test_a_setting_that_cannot_be_read_is_nobody(self):
        def broken(name, defaults=None):
            raise OSError("unreadable")
        with patch("settings.section", broken):
            self.assertFalse(cw.keeper("keeper"))
        for odd in ({"keepers": "keeper"}, {"keepers": [None, 3, ""]}):
            with self.subTest(odd=odd), self.said(odd):
                self.assertFalse(cw.keeper("keeper"))

    def test_an_empty_id_is_never_a_keeper(self):
        with self.said({"keepers": [""]}):
            self.assertFalse(cw.keeper(""))

    def test_the_constitutions_writer_is_the_machines_setting_too(self):
        _HIS_WRITER.stop()
        self.addCleanup(_HIS_WRITER.start)
        with self.said({}):
            self.assertFalse(cw.constitution_writer("writer"))
        with self.said({"keepers": ["keeper"], "constitution_writers": ["writer"]}):
            self.assertTrue(cw.constitution_writer("writer"))
            self.assertFalse(cw.constitution_writer("keeper"))
            cw.close_keepers()
            self.assertFalse(cw.constitution_writer("writer"))


class JudgementTests(unittest.TestCase):
    def refused(self, tool, given, who="other", cwd=MINE):
        return cw.refuses(who, tool, given, cwd) is not None

    def test_every_spelling_of_the_code_is_refused(self):
        for path in (HUB,
                     HUB.upper(),
                     HUB.replace("\\", "/"),
                     os.path.join(REPO, "ui", "..", "hub.py"),
                     os.path.join(REPO, ".", "hub.py"),
                     "\\\\?\\" + HUB,                                   # measured to pass the rules
                     "\\?\\" + HUB,
                     "\\\\localhost\\c$" + os.path.splitdrive(HUB)[1],  # measured to pass the rules
                     "\\\\127.0.0.1\\c$" + os.path.splitdrive(HUB)[1],
                     "/c" + os.path.splitdrive(HUB)[1].replace("\\", "/")):
            with self.subTest(path=path):
                self.assertTrue(self.refused("Read", {"file_path": path}))
                self.assertTrue(self.refused("Edit", {"file_path": path}))

    def test_a_relative_path_is_the_sessions_not_the_hooks(self):
        up = os.path.relpath(HUB, MINE) if os.path.splitdrive(HUB)[0] == os.path.splitdrive(MINE)[0] \
            else HUB
        self.assertTrue(self.refused("Read", {"file_path": up}))

    def test_a_search_that_starts_above_the_code_is_refused(self):
        above = os.path.dirname(REPO)
        self.assertTrue(self.refused("Grep", {"pattern": "token", "path": above}))
        self.assertTrue(self.refused("Glob", {"pattern": "**/*.py", "path": above}))
        self.assertTrue(self.refused("Glob", {"pattern": REPO.replace("\\", "/") + "/**"}))
        self.assertTrue(self.refused("Glob", {"pattern": "**/hub.py"}, cwd=above))

    def test_the_engines_homes_and_state_are_behind_the_wall(self):
        self.assertTrue(self.refused("Read", {"file_path": str(Path.home() / ".claude" / "x.json")}))
        self.assertTrue(self.refused("Read", {"file_path": str(Path.home() / ".codex" / "auth.json")}))

    def test_the_engines_settings_in_the_vault_cannot_be_written(self):
        # A hook planted in the vault's.claude/settings.json would run in the keeper's next session.
        with patch("vault.root", return_value=r"C:\Users\someone\vault"):
            for where in (r"C:\Users\someone\vault\.claude\settings.json",
                          r"C:\Users\someone\vault\.codex\hooks.json",
                          r"C:\Users\someone\vault\.git\config"):
                with self.subTest(where=where):
                    self.assertTrue(self.refused("Write", {"file_path": where}, who="writer"))
                    self.assertTrue(self.refused("Edit", {"file_path": where}, who="writer"))

    def test_a_minions_own_folder_is_not_touched(self):
        self.assertFalse(self.refused("Read", {"file_path": os.path.join(MINE, "note.md")}))
        self.assertFalse(self.refused("Glob", {"pattern": "**/*.md"}))
        self.assertFalse(self.refused("Grep", {"pattern": "Frist", "path": MINE}))

    def test_the_writer_is_refused_like_everyone_else(self):
        self.assertTrue(self.refused("Read", {"file_path": HUB}, who="writer"))

    def test_the_keeper_is_never_refused(self):
        self.assertIsNone(cw.refuses("keeper", "Read", {"file_path": HUB}, MINE))
        self.assertIsNone(cw.refuses("keeper", "Bash", {"command": "type hub.py"}, MINE))

    def test_a_shell_is_refused_to_anyone_else_even_if_it_got_through(self):
        self.assertTrue(self.refused("Bash", {"command": "echo hi"}))
        self.assertTrue(self.refused("PowerShell", {"command": "Get-Date"}))


class LayerTests(unittest.TestCase):
    def test_no_shell_is_offered_to_anyone_but_the_keeper(self):
        offered = ["Bash", "PowerShell", "Read", "Bash(git:*)", "WebSearch"]
        self.assertEqual(["Read", "WebSearch"], cw.tools("someone", offered))
        self.assertEqual(offered, cw.tools("keeper", offered))

    def test_the_deny_rules_never_use_the_spelling_that_fails_open(self):
        rules = cw.deny_rules()
        self.assertTrue(rules)
        self.assertFalse([r for r in rules if "//C:" in r or "(//c:" in r.lower()])
        drive = os.path.splitdrive(REPO)[0].rstrip(":").lower()
        rest = os.path.splitdrive(REPO)[1].replace("\\", "/").strip("/")
        self.assertIn(f"Read(//{drive}/{rest}/**)", rules)

    def test_the_keeper_gets_no_code_wall_and_everyone_else_does(self):
        wall = cw.settings("other")
        self.assertTrue(wall["permissions"]["deny"])
        self.assertEqual(cw.HOOK.name, Path(wall["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
                                            .split('"')[3]).name)
        # The keeper's session carries the constitution's wall alone: write tools, no code rule.
        keeper_settings = cw.settings("keeper")
        entry = keeper_settings["hooks"]["PreToolUse"][0]
        self.assertEqual("|".join(cw.WRITE_TOOLS), entry["matcher"])
        self.assertTrue(entry["hooks"][0]["command"].endswith(cw.ONLY_CONSTITUTION))
        self.assertEqual(sorted(keeper_settings["permissions"]["deny"]), sorted(cw.constitution_deny_rules()))

    def test_only_a_keeper_who_writes_the_constitution_carries_nothing(self):
        with patch.object(cw, "constitution_writers", lambda: frozenset({"keeper"})):
            self.assertEqual({}, cw.settings("keeper"))

    def test_merging_keeps_both_sides(self):
        gate = {"hooks": {"PreToolUse": [{"matcher": "mcp__.*", "hooks": []}]}}
        merged = cw.merge(cw.settings("other"), gate)
        matchers = [h["matcher"] for h in merged["hooks"]["PreToolUse"]]
        self.assertIn("mcp__.*", matchers)
        self.assertIn("|".join(cw.FILE_TOOLS), matchers)
        self.assertTrue(merged["permissions"]["deny"])

    def test_no_engine_without_the_wall_runs_anyone_but_the_keeper(self):
        self.assertTrue(cw.engine_allowed("other", "claude"))
        self.assertFalse(cw.engine_allowed("other", "codex"))
        self.assertFalse(cw.engine_allowed("writer", "antigravity"))
        self.assertTrue(cw.engine_allowed("keeper", "codex"))

    def test_no_card_grants_a_shell_or_a_walled_place(self):
        self.assertFalse(cw.grant_allowed("other", "Bash"))
        self.assertFalse(cw.grant_allowed("other", "Read", f"requested permissions to read from {HUB}"))
        self.assertFalse(cw.grant_allowed("other", "Read", cw.REASON))
        self.assertTrue(cw.grant_allowed("other", "WebFetch", "requested permissions for WebFetch"))
        self.assertTrue(cw.grant_allowed("keeper", "Bash"))


class HookTests(unittest.TestCase):
    def run_hook(self, event, who="other"):
        import tools.wall_hook as hook
        out = io.StringIO()
        raw = json.dumps(event).encode("utf-8")
        # patch.object puts the flag back: main() closes the keepers for its own process, and here that
        # process is the test run.
        with patch("sys.argv", ["wall_hook.py", who]), \
                patch("sys.stdin", io.TextIOWrapper(io.BytesIO(raw), encoding="utf-8")), \
                patch.object(cw, "_closed", False), redirect_stdout(out):
            hook.main()
        return json.loads(out.getvalue() or "{}")

    def test_the_hook_exempts_nobody(self):
        """It runs as its own process and cannot tell who started it, so it never asks the
        settings who the keeper is: a keeper's session is never given the hook at all."""
        # a machine with the wall up as keepers() really reads it: keeper, unless this process closed them.
        with patch.object(cw, "keepers", lambda: frozenset() if cw._closed else frozenset({"keeper"})):
            answer = self.run_hook({"hook_event_name": "PreToolUse", "tool_name": "Read",
                                    "tool_input": {"file_path": HUB}, "cwd": MINE}, who="keeper")
        self.assertEqual("deny", answer["hookSpecificOutput"]["permissionDecision"])

    def test_the_hook_refuses_the_code(self):
        answer = self.run_hook({"hook_event_name": "PreToolUse", "tool_name": "Read",
                                "tool_input": {"file_path": HUB}, "cwd": MINE})
        self.assertEqual("deny", answer["hookSpecificOutput"]["permissionDecision"])
        self.assertIn(cw.MARK, answer["hookSpecificOutput"]["permissionDecisionReason"])

    def test_the_hook_fails_closed(self):
        with patch.object(cw, "refuses", side_effect=RuntimeError("surprise")):
            answer = self.run_hook({"hook_event_name": "PreToolUse", "tool_name": "Read",
                                    "tool_input": {"file_path": os.path.join(MINE, "a.md")}})
        self.assertEqual("deny", answer["hookSpecificOutput"]["permissionDecision"])

    def test_the_hook_lets_a_minions_own_file_through(self):
        answer = self.run_hook({"hook_event_name": "PreToolUse", "tool_name": "Read",
                                "tool_input": {"file_path": os.path.join(MINE, "a.md")}, "cwd": MINE})
        self.assertNotEqual("deny", answer.get("hookSpecificOutput", {}).get("permissionDecision"))

    def test_the_hook_never_grants(self):
        """The wall only refuses. "allow" from a PreToolUse hook is a grant of its own --
        it answered it for every path it did not refuse, a write to the vault's constitution included,
        where the permission card should have been asked. Letting through = saying nothing."""
        for tool, path in (("Read", os.path.join(MINE, "a.md")), ("Write", r"C:\somewhere\CLAUDE.md"),
                           ("Edit", os.path.join(MINE, "..", "CLAUDE.md"))):
            answer = self.run_hook({"hook_event_name": "PreToolUse", "tool_name": tool,
                                    "tool_input": {"file_path": path}, "cwd": MINE})
            self.assertNotEqual("allow", answer.get("hookSpecificOutput", {}).get("permissionDecision"))

    def test_an_unreadable_event_is_refused(self):
        """Refusing was once not true for stdin it could not parse: that answered nothing."""
        import tools.wall_hook as hook
        out = io.StringIO()
        with patch("sys.argv", ["wall_hook.py", "other"]), \
                patch("sys.stdin", io.TextIOWrapper(io.BytesIO(b"not json"), encoding="utf-8")), \
                patch.object(cw, "_closed", False), redirect_stdout(out):
            hook.main()
        self.assertEqual("deny", json.loads(out.getvalue())["hookSpecificOutput"]["permissionDecision"])


def _short_name(path: str) -> str | None:
    """The 8.3 name Windows gives a file, if this volume makes them."""
    try:
        import ctypes
        buf = ctypes.create_unicode_buffer(1024)
        n = ctypes.windll.kernel32.GetShortPathNameW(path, buf, 1024)
        return buf.value if n and buf.value.lower() != path.lower() else None
    except Exception:
        return None


class ConstitutionTests(unittest.TestCase):
    """The vault's CLAUDE.md and AGENTS.md are written by nobody but
    the writer -- the keeper included -- and read by anyone. A real folder, so resolution is really tried."""

    def setUp(self):
        import tempfile
        self.top = tempfile.mkdtemp(prefix="wall-constitution-")
        self.addCleanup(__import__("shutil").rmtree, self.top, True)
        for name in cw.CONSTITUTION:
            Path(self.top, name).write_text("# rules\n", encoding="utf-8")
        self.project = os.path.join(self.top, "03 Projects", "law")
        os.makedirs(self.project)
        root = patch("vault.root", return_value=self.top)
        root.start()
        self.addCleanup(root.stop)
        self.claude = os.path.join(self.top, "CLAUDE.md")

    def refused(self, tool, path, who="other", cwd=None):
        return cw.refuses(who, tool, {"file_path": path}, cwd or self.project) is not None

    def test_every_spelling_of_a_write_is_refused(self):
        spellings = [self.claude, self.claude.upper(), self.claude.lower(),
                     self.claude.replace("\\", "/"),
                     os.path.join(self.project, "..", "..", "CLAUDE.md"),
                     self.claude + ".", self.claude + " ", self.claude + " . ",
                     self.claude + "::$DATA", self.claude + ":hidden",
                     "\\\\?\\" + self.claude, "\\?\\" + self.claude,
                     os.path.join(self.top, "AGENTS.md"), os.path.join(self.top, "agents.MD")]
        short = _short_name(self.claude)
        if short:
            spellings.append(short)
        for path in spellings:
            for tool in cw.WRITE_TOOLS:
                with self.subTest(path=path, tool=tool):
                    self.assertTrue(self.refused(tool, path))

    def test_a_relative_write_from_the_top_is_refused(self):
        self.assertTrue(self.refused("Write", "CLAUDE.md", cwd=self.top))
        self.assertTrue(self.refused("Edit", ".\\AGENTS.md", cwd=self.top))

    def test_the_keeper_is_refused_it_too(self):
        self.assertTrue(self.refused("Edit", self.claude, who="keeper"))
        self.assertIsNone(cw.refuses("keeper", "Edit", {"file_path": HUB}, self.project))

    def test_the_writer_writes_it(self):
        for tool in cw.WRITE_TOOLS:
            self.assertFalse(self.refused(tool, self.claude, who="writer"))

    def test_reading_stays_open(self):
        for tool, given in (("Read", {"file_path": self.claude}),
                            ("Grep", {"pattern": "rules", "path": self.claude}),
                            ("Glob", {"pattern": "*.md", "path": self.top})):
            self.assertIsNone(cw.refuses("other", tool, given, self.project))

    def test_only_the_two_files_at_the_top(self):
        for path in (os.path.join(self.project, "CLAUDE.md"),
                     os.path.join(self.top, "CLAUDE.md.bak"),
                     os.path.join(self.top, "notes", "AGENTS.md"),
                     os.path.join(self.project, "note.md")):
            with self.subTest(path=path):
                self.assertFalse(self.refused("Write", path))

    def test_when_the_vault_cannot_be_found_any_file_of_that_name_is_refused(self):
        with patch("vault.root", side_effect=RuntimeError("no vault")):
            self.assertTrue(self.refused("Write", os.path.join(self.project, "CLAUDE.md")))
            self.assertFalse(self.refused("Write", os.path.join(self.project, "note.md")))

    def test_no_card_can_grant_it(self):
        self.assertFalse(cw.grant_allowed("other", "Edit", cw.CONSTITUTION_REASON))

    def test_the_deny_rules_name_the_files_for_everyone_but_the_writer(self):
        rules = cw.constitution_deny_rules()
        drive = os.path.splitdrive(self.claude)[0].rstrip(":").lower()
        rest = os.path.splitdrive(self.claude)[1].replace("\\", "/").strip("/")
        self.assertIn(f"Edit(//{drive}/{rest})", rules)
        self.assertFalse([r for r in rules if r.startswith("Read(")])
        self.assertIn(f"Edit(//{drive}/{rest})", cw.settings("other")["permissions"]["deny"])
        self.assertNotIn(f"Edit(//{drive}/{rest})", cw.settings("writer")["permissions"]["deny"])

    def run_hook(self, event, who, *flags):
        import tools.wall_hook as hook
        out = io.StringIO()
        raw = json.dumps(event).encode("utf-8")
        # The machine as the hook really reads it: closed in there, so nobody is a keeper or a writer
        # and only the flags speak. (With the module's fixed patches the keeper stayed a keeper inside
        # the hook, and a hook that ignored --constitution-only passed -- caught by sabotage.)
        with patch("sys.argv", ["wall_hook.py", who, *flags]), \
                patch("sys.stdin", io.TextIOWrapper(io.BytesIO(raw), encoding="utf-8")), \
                patch.object(cw, "keepers", lambda: frozenset() if cw._closed else frozenset({"keeper"})), \
                patch.object(cw, "constitution_writers",
                             lambda: frozenset() if cw._closed else frozenset({"writer"})), \
                patch.object(cw, "_closed", False), redirect_stdout(out):
            hook.main()
        return json.loads(out.getvalue() or "{}").get("hookSpecificOutput", {}).get("permissionDecision")

    def write(self, path=None):
        return {"hook_event_name": "PreToolUse", "tool_name": "Write",
                "tool_input": {"file_path": path or self.claude, "content": "x"}, "cwd": self.project}

    def test_the_hook_as_the_panel_starts_it(self):
        read_code = {"hook_event_name": "PreToolUse", "tool_name": "Read",
                     "tool_input": {"file_path": HUB}, "cwd": self.project}
        # The keeper's session: the constitution refused, the code not.
        self.assertEqual("deny", self.run_hook(self.write(), "keeper", cw.ONLY_CONSTITUTION))
        self.assertIsNone(self.run_hook(read_code, "keeper", cw.ONLY_CONSTITUTION))
        # The writer's: the constitution let through, the code refused.
        self.assertIsNone(self.run_hook(self.write(), "writer", cw.WRITES_CONSTITUTION))
        self.assertEqual("deny", self.run_hook(read_code, "writer", cw.WRITES_CONSTITUTION))

    def test_the_hook_with_no_flag_refuses_both(self):
        """It never asks the settings: no flag is the closed answer, for the writer too."""
        self.assertEqual("deny", self.run_hook(self.write(), "writer"))
        self.assertEqual("deny", self.run_hook(self.write(), "writer", "--whatever"))

    def test_both_flags_is_the_constitution_refused(self):
        self.assertEqual("deny", self.run_hook(self.write(), "writer",
                                               cw.WRITES_CONSTITUTION, cw.ONLY_CONSTITUTION))


class AlsoWalledTests(unittest.TestCase):
    """The machine names more code to wall: minions run here beside a closed
    program, and its code stays the keeper's alone. Nothing named = nothing more than the program's own."""

    OTHER = r"C:\elsewhere\closed-program"

    def said(self, section):
        return patch("settings.section", lambda name, defaults=None: {**(defaults or {}), **section}
                     if name == cw.SECTION else dict(defaults or {}))

    def test_nothing_named_walls_nothing_more(self):
        with self.said({}):
            self.assertEqual(cw.also(), [])
            self.assertIsNone(cw.refuses("other", "Read", {"file_path": self.OTHER + r"\hub.py"}, MINE))

    def test_a_named_place_is_refused_in_every_spelling_and_by_every_tool(self):
        with self.said({"also": [self.OTHER]}):
            for path in (self.OTHER + r"\hub.py", (self.OTHER + r"\hub.py").upper(),
                         self.OTHER.replace("\\", "/") + "/ui/app.js", "\\\\?\\" + self.OTHER + r"\a.py"):
                with self.subTest(path=path):
                    self.assertIsNotNone(cw.refuses("writer", "Read", {"file_path": path}, MINE))
                    self.assertIsNotNone(cw.refuses("other", "Write", {"file_path": path}, MINE))
            self.assertIsNotNone(cw.refuses("other", "Grep", {"pattern": "x", "path": r"C:\elsewhere"}, MINE))
            self.assertTrue(any("closed-program" in rule for rule in cw.deny_rules()))
            self.assertIsNone(cw.refuses("keeper", "Read", {"file_path": self.OTHER + r"\hub.py"}, MINE))

    def test_the_hook_walls_it_too(self):
        """The hook closes the keepers for its own process; the places named stay walled in it."""
        import tools.wall_hook as hook
        raw = json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Read",
                          "tool_input": {"file_path": self.OTHER + r"\hub.py"}, "cwd": MINE}).encode("utf-8")
        out = io.StringIO()
        with self.said({"also": [self.OTHER]}), patch("sys.argv", ["wall_hook.py", "writer"]), \
                patch("sys.stdin", io.TextIOWrapper(io.BytesIO(raw), encoding="utf-8")), \
                patch.object(cw, "_closed", False), redirect_stdout(out):
            hook.main()
        self.assertEqual("deny", json.loads(out.getvalue())["hookSpecificOutput"]["permissionDecision"])

    def test_only_absolute_paths_count(self):
        with self.said({"also": ["relative\\code", "", 5, " ", self.OTHER]}):
            self.assertEqual(cw.also(), [Path(self.OTHER)])
        with self.said({"also": self.OTHER}):
            self.assertEqual(cw.also(), [])


if __name__ == "__main__":
    unittest.main()
