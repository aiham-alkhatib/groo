"""Crossing between an ordinary session and a brokered one, and the ledger that makes it safe.

Every case here comes from. The four they measured:

  1. an ordinary session id restored with `started=True` was resumed as if this mode had opened it,
  2. a minion set to run brokered whose engine was not Claude took the ordinary path in silence,
  3. one run folder could be rebound from one identity to another by preparing it twice,
  4. the engine's first event was read once per session object, not once per process.

Nothing here spawns an engine or spends a token: the ledger is a file, the decision is a branch.
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import bridge                                                   # noqa: E402
import broker_policy                                            # noqa: E402
import brokered                                                 # noqa: E402
import brokered_codex                                           # noqa: E402
import session_origin                                           # noqa: E402

SERVER = ["python", "broker.py"]


class Ledger(unittest.TestCase):
    """The row is the whole session: minion, engine, mode and the policy it ran under."""

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp())

    def note(self, session="s1", **over) -> dict:
        made = dict(minion="beta", driver="claude", mode="brokered", policy={"a": 1})
        made.update(over)
        session_origin.note(session, root=self.root, **made)
        return made

    def test_a_refused_move_over_the_ledger_is_tried_again(self) -> None:
        """five tasks started together; Windows refused the move while one read the ledger,
        and a task failed at once on."""
        real, calls = os.replace, []

        def refuse_twice(src, dst):
            calls.append(dst)
            if len(calls) <= 2:
                raise PermissionError(5, "Access is denied")
            return real(src, dst)
        with unittest.mock.patch.object(session_origin.os, "replace", refuse_twice), \
                unittest.mock.patch.object(session_origin, "REPLACE_WAITS", (0, 0, 0, None)):
            made = self.note()
        self.assertEqual(len(calls), 3)
        self.assertTrue(session_origin.may_resume("s1", root=self.root, **made))
        self.assertEqual(list(self.root.glob("*.tmp")), [])

        def refuse(src, dst):
            raise PermissionError(5, "Access is denied")
        with unittest.mock.patch.object(session_origin.os, "replace", refuse), \
                unittest.mock.patch.object(session_origin, "REPLACE_WAITS", (0, None)), \
                self.assertRaises(PermissionError):
            self.note("s2")
        self.assertEqual(list(self.root.glob("*.tmp")), [])              # never a stray temp file

    def test_a_session_may_resume_itself(self) -> None:
        made = self.note()
        self.assertTrue(session_origin.may_resume("s1", root=self.root, **made))

    def test_an_id_we_have_never_seen_may_not_be_resumed(self) -> None:
        """The case that was live: the panel restores an id from a conversation the ledger has no
        row for, and 'no row' is not 'it was fine'."""
        self.assertFalse(session_origin.may_resume(
            "never-seen", minion="beta", driver="claude", mode="brokered", policy={"a": 1},
            root=self.root))

    def test_every_part_of_the_row_has_to_match(self) -> None:
        self.note()
        for change in ({"minion": "gamma"}, {"driver": "codex"}, {"mode": "ordinary"},
                       {"policy": {"a": 2}}):
            with self.subTest(**change):
                asked = dict(minion="beta", driver="claude", mode="brokered", policy={"a": 1})
                asked.update(change)
                self.assertFalse(session_origin.may_resume("s1", root=self.root, **asked))

    def test_a_moved_folder_is_a_different_session(self) -> None:
        """The fingerprint is of the policy, so a minion whose folder the user changed does not come
        back to the old one on a resume -- it starts a new id instead."""
        self.assertNotEqual(session_origin.fingerprint({"root": "a"}),
                            session_origin.fingerprint({"root": "b"}))
        self.assertEqual(session_origin.fingerprint(None), "")

    def test_an_id_is_never_quietly_reused_for_something_else(self) -> None:
        self.note()
        with self.assertRaises(brokered.Refused):
            self.note(minion="gamma")
        #...and noting the same session twice is not an error, because the panel does.
        self.note()

    def test_the_ledger_names_the_brokered_sessions(self) -> None:
        self.note("s1")
        self.note("s2", mode="ordinary", policy=None)
        self.assertEqual(session_origin.brokered_ids(self.root), {"s1"})

    def test_a_broken_ledger_refuses_every_resume_rather_than_allowing_one(self) -> None:
        session_origin.path(self.root).parent.mkdir(parents=True, exist_ok=True)
        session_origin.path(self.root).write_text("{ not json", encoding="utf-8")
        self.assertFalse(session_origin.may_resume(
            "s1", minion="beta", driver="claude", mode="brokered", root=self.root))

    def test_minions_opening_together_all_keep_their_row(self) -> None:
        """the split view sends to several minions at once. Each `note` wrote back the
        ledger it had read, so a row another thread had just added was gone -- and that minion's
        next turn found its id unknown and was re-minted."""
        import threading
        names = [f"s{i}" for i in range(24)]
        start = threading.Barrier(len(names))

        def open_one(name: str) -> None:
            start.wait()
            self.note(name, mode="ordinary", policy=None)

        threads = [threading.Thread(target=open_one, args=(n,)) for n in names]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        for name in names:
            self.assertTrue(session_origin.may_resume(
                name, minion="beta", driver="claude", mode="ordinary", root=self.root), name)


class Crossing(unittest.TestCase):
    """What the bridge does when the mode of a restored session is not what it was."""

    def setUp(self) -> None:
        self.state = Path(tempfile.mkdtemp())
        self.vault = self.state / "vault"
        (self.vault / "beta").mkdir(parents=True)
        # Put back what was there, not nothing: the run's own state folder (tests/__init__.py) is
        # this variable too, and popping it sent every later test in this process to the real one.
        state = unittest.mock.patch.dict(os.environ, {"GROO_STATE": str(self.state)})
        state.start()
        self.addCleanup(state.stop)
        self.registry = {"minions": [{"id": "beta", "cwd": str(self.vault / "beta")}]}
        self.brokered_for: set[str] = set()
        self._server_for = broker_policy.server_for
        self._registry = broker_policy.registry
        broker_policy.server_for = lambda mid, config=None: (
            list(SERVER) if mid in self.brokered_for else None)
        broker_policy.registry = lambda: self.registry
        self.addCleanup(self._restore)

    def _restore(self) -> None:
        broker_policy.server_for = self._server_for
        broker_policy.registry = self._registry

    def session(self, session_id=None, *, started=False, driver="claude"):
        minion = bridge.Minion(id="beta", name="بيتا", emoji="🎯", field="اللغة",
                               cwd=str(self.vault / "beta"), voice="Kore", driver=driver)
        made = bridge.MinionSession(minion, session_id=session_id)
        made.started = started
        return made

    def test_an_ordinary_id_is_not_resumed_inside_the_lock(self) -> None:
        """Finding 1, as a test: the bridge used to hand `brokered.build` its own id as proof."""
        ordinary = self.session("old-ordinary-session")
        ordinary._launch()                       # the mode is off: a row is written, nothing else
        self.brokered_for.add("beta")
        locked = self.session("old-ordinary-session", started=True)
        self.assertIsNotNone(locked._launch())
        self.assertNotEqual(locked.session_id, "old-ordinary-session")
        self.assertFalse(locked.started, "a new id has nothing to resume")

    def test_a_brokered_session_resumes_its_own_id(self) -> None:
        self.brokered_for.add("beta")
        first = self.session()
        first._launch()
        again = self.session(first.session_id, started=True)
        again._launch()
        self.assertEqual(again.session_id, first.session_id)
        self.assertTrue(again.started)

    def test_a_brokered_id_is_not_resumed_by_an_ordinary_session(self) -> None:
        """The crossing back: its run folder is private and its working directory is gone."""
        self.brokered_for.add("beta")
        locked = self.session()
        locked._launch()
        self.brokered_for.clear()
        after = self.session(locked.session_id, started=True)
        self.assertIsNone(after._launch())
        self.assertNotEqual(after.session_id, locked.session_id)
        self.assertFalse(after.started)

    def test_the_old_conversation_is_kept(self) -> None:
        """A mode change mints a new id; it never rewrites or drops the row that was there."""
        self.session("old-ordinary-session")._launch()
        self.brokered_for.add("beta")
        self.session("old-ordinary-session", started=True)._launch()
        self.assertEqual(session_origin.row("old-ordinary-session")["mode"], "ordinary")

    def test_codex_opens_watched_and_never_crosses_with_a_brokered_id(self) -> None:
        """Two brokers, two names. Codex keeps its built-in tools, so a session it
        opened must not be resumable as a Claude-brokered one, or the other way round."""
        self.brokered_for.add("beta")
        codex_session = self.session(driver="codex")
        self.assertIsNotNone(codex_session._launch())
        self.assertEqual(codex_session._broker_mode, "watched")
        row = session_origin.row(codex_session.session_id)
        self.assertEqual(row["mode"], "watched")
        self.assertEqual(row["driver"], "codex")
        # The two sets of ids are separate, which is what stops a resume crossing modes.
        self.assertIn(codex_session.session_id, session_origin.brokered_ids(mode="watched"))
        self.assertNotIn(codex_session.session_id, session_origin.brokered_ids())
        # And resuming that same id under Claude mints a new one rather than replaying it.
        crossed = self.session(codex_session.session_id, started=True, driver="claude")
        self.assertIsNotNone(crossed._launch())
        self.assertNotEqual(crossed.session_id, codex_session.session_id)
        self.assertFalse(crossed.started)

    def test_a_watched_session_is_built_by_the_codex_broker_not_claudes(self) -> None:
        """The command, the environment and the working directory all follow the mode.

        The bridge used to have one broker; picking the wrong alpha now would produce a Claude
        command line handed to Codex -- which would fail loudly, or worse, be quietly accepted.
        """
        from unittest import mock
        import brokered_codex
        from drivers import codex
        self.brokered_for.add("beta")
        made = self.session(driver="codex")
        with mock.patch.object(codex, "find", return_value=["C:/not-real/codex.exe"]):
            cmd = made._command("هلا")
        self.assertEqual("exec", cmd[1])
        self.assertEqual("-", cmd[-1])
        self.assertIn("--ignore-user-config", cmd)
        self.assertNotIn("--tools", cmd, "that is Claude's flag")
        self.assertEqual(str(made._launch().cwd), made._cwd())
        # Claude's imposed switches mean nothing to Codex and must not be invented for it.
        self.assertNotIn("CLAUDE_CODE_DISABLE_AUTO_MEMORY", made._env())
        self.assertEqual(brokered_codex.MODE, made._broker_mode)

    def test_a_watched_turn_speaks_on_stdin_whatever_the_driver_prefers(self) -> None:
        """The bug that cost the first live run, as a test.

        Codex normally takes the prompt as the last argument, so its driver says
        `prompt_on_stdin = False`. The brokered command ends in `-` -- read the prompt from stdin.
        The bridge believed the driver, opened the process with stdin on DEVNULL, and Codex read
        nothing, said nothing and exited 0. No error anywhere: nobody had spoken.
        """
        import subprocess
        from unittest import mock
        from drivers import codex
        self.brokered_for.add("beta")
        made = self.session(driver="codex")
        self.assertFalse(getattr(codex.DRIVER, "prompt_on_stdin", False),
                         "the premise of this test: Codex does not ask for stdin")
        seen = {}

        opening = '{"type":"thread.started","thread_id":"01a082a8-2160-7341-9f3f-a201af36de93"}'

        class FakeProcess:
            stderr = None
            returncode = 0

            def __init__(self, *a, **kw):
                seen.update(kw)
                self.stdin = mock.MagicMock()
                # One real opening event, so the turn ends the way a turn ends and the assertion
                # below is about stdin rather than about an empty pipe.
                self.stdout = iter([opening])

            def wait(self, timeout=None):
                return 0

        with mock.patch.object(codex, "find", return_value=["C:/not-real/codex.exe"]),              mock.patch.object(subprocess, "Popen", FakeProcess):
            list(made.stream("هلا"))
        self.assertEqual(subprocess.PIPE, seen.get("stdin"),
                         "a watched turn must be able to speak")

    def test_the_role_rules_ride_with_the_words_in_a_watched_turn(self) -> None:
        """Codex has no --append-system-prompt, so the note goes on stdin ahead of the prompt --
        never on the command line, where `verify` would refuse it anyway."""
        self.brokered_for.add("beta")
        made = self.session(driver="codex")
        made._launch()
        note = "اليوم الجمعة" + chr(10) + "جاوب باختصار"
        text = made._stdin_text("هلا", note)
        self.assertTrue(text.endswith("هلا" + chr(10)))
        self.assertIn("اليوم الجمعة جاوب باختصار", text)
        made.started = True
        self.assertEqual("هلا" + chr(10), made._stdin_text("هلا", None))

    def test_a_watched_session_is_told_its_hands_on_the_first_turn_only(self) -> None:
        """Codex reads its read-only sandbox as "I cannot write" and refused a change it had every
        leave to make (probe_parity.py). The broker's tools are told once, first."""
        self.brokered_for.add("beta")
        made = self.session(driver="codex")
        made._launch()
        first = made._stdin_text("هلا", None)
        self.assertTrue(first.startswith(brokered_codex.HANDS))
        self.assertIn("edit_file", first)
        made.started = True
        self.assertNotIn(brokered_codex.HANDS, made._stdin_text("هلا", None))

    def test_a_claude_session_is_not_told_the_codex_hands(self) -> None:
        self.brokered_for.add("beta")
        made = self.session()
        made._launch()
        self.assertNotIn(brokered_codex.HANDS, made._stdin_text("هلا", "note") or "")

    def test_the_mode_is_decided_once_for_the_whole_session(self) -> None:
        """Finding 2, second half: the command, the folder and the environment asked separately,
        so a setting changed in between made a half-brokered turn."""
        made = self.session()
        self.assertIsNone(made._launch())
        self.brokered_for.add("beta")
        self.assertIsNone(made._launch(), "the answer is frozen for this session")
        self.assertEqual(made._cwd(), made.minion.cwd)
        # The instruction files switch is the brokered environment's own (brokered.IMPOSED). Not the
        # auto-memory one: every Claude session has that off (profile_memory).
        self.assertIsNone((made._env() or {}).get("CLAUDE_CODE_DISABLE_CLAUDE_MDS"))

    def test_a_brokered_session_runs_in_its_own_folder_and_allow_listed_environment(self) -> None:
        self.brokered_for.add("beta")
        made = self.session()
        launch = made._launch()
        self.assertEqual(made._cwd(), str(launch.cwd))
        brokered.check_env(made._env())


class RunFolder(unittest.TestCase):
    """Finding 4: one folder, one identity -- for as long as the folder is there."""

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp())

    def test_a_prepared_folder_is_not_rebound_to_another_identity(self) -> None:
        brokered.prepare("s1", SERVER, root=self.root, policy={"agents": {"a": {"root": "x"}}})
        with self.assertRaises(brokered.Refused):
            brokered.prepare("s1", SERVER, root=self.root, policy={"agents": {"b": {"root": "y"}}})

    def test_the_same_identity_may_prepare_the_same_folder_again(self) -> None:
        """The panel does this on every restart of a session it is resuming."""
        policy = {"agents": {"a": {"root": "x"}}}
        brokered.prepare("s1", SERVER, root=self.root, policy=policy)
        brokered.prepare("s1", SERVER, root=self.root, policy=dict(policy))

    def test_a_brokered_folder_is_not_taken_over_by_a_session_without_a_policy(self) -> None:
        brokered.prepare("s1", SERVER, root=self.root, policy={"agents": {"a": {"root": "x"}}})
        with self.assertRaises(brokered.Refused):
            brokered.prepare("s1", SERVER, root=self.root)

    def test_a_policy_that_cannot_be_read_refuses_rather_than_being_replaced(self) -> None:
        launch = brokered.prepare("s1", SERVER, root=self.root,
                                  policy={"agents": {"a": {"root": "x"}}})
        launch.policy.write_text("{ not json", encoding="utf-8")
        with self.assertRaises(brokered.Refused):
            brokered.prepare("s1", SERVER, root=self.root, policy={"agents": {"a": {"root": "x"}}})


class InitCheck(unittest.TestCase):
    """Finding 5: the first event is read once per PROCESS."""

    def source(self) -> str:
        return (Path(__file__).resolve().parents[1] / "bridge.py").read_text(encoding="utf-8")

    def test_the_check_is_armed_again_for_every_process(self) -> None:
        after = self.source().split("self._process = process", 1)[1]
        self.assertIn("self._brokered_checked = False", after.split("\n\n", 1)[0],
                      "every process arms the init check again")

    def test_a_refused_init_ends_the_tree_and_not_just_the_parent(self) -> None:
        block = self.source().split("brokered.check_init(event)", 1)[1].split("break", 1)[0]
        self.assertIn("proctree.end(process)", block)
        self.assertNotIn("process.kill()", block)

    def test_silence_is_not_a_pass(self) -> None:
        self.assertIn("not self._brokered_checked and not failure", self.source(),
                      "a brokered process that never reported its tools is a failure")


if __name__ == "__main__":
    unittest.main()


