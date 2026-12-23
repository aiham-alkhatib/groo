"""The eye, server side (eye.py): one picture the user took, to one minion's turn, in memory.

What is pinned:
  * only PNG/JPEG, told by the bytes, under the cap -- anything else is refused, never "tried";
  * the Claude driver puts the picture ahead of the words in the same stdin line, and a turn with no
    picture writes exactly the line it wrote before the eye existed;
  * an engine nobody measured seeing (Codex) is refused -- by the hub before a turn starts, and by
    the bridge again if anything reaches it -- rather than sent the words without the picture;
  * every path that would have to KEEP the picture is refused: a minion mid-turn, a spent allowance.

Pure: no engine is started, no setting is read.

Run with: python -m unittest tests.test_eye
"""
from __future__ import annotations

import base64
import json
import shutil
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import bridge  # noqa: E402
import eye  # noqa: E402
import hub as hub_module  # noqa: E402
import runs  # noqa: E402
from drivers.claude_code import ClaudeCode  # noqa: E402
from drivers.codex import Codex  # noqa: E402
from tests.lang_fixture import in_arabic  # noqa: E402

_TURNS_LOG = None
_REAL_TURNS_LOG = hub_module.EYE_TURNS_LOG
_REAL_EAR_LOG = hub_module.EYE_EAR_LOG


def setUpModule():
    # An eye turn writes where its seconds went (hub._note_stages): into a folder of this run's own,
    # never the machine's log (tests do not write the device's state).
    global _TURNS_LOG
    import tempfile
    in_arabic()
    _TURNS_LOG = tempfile.TemporaryDirectory(prefix="mv-eye-turns-")
    hub_module.EYE_TURNS_LOG = Path(_TURNS_LOG.name) / "eye-turns.jsonl"
    hub_module.EYE_EAR_LOG = Path(_TURNS_LOG.name) / "eye-ear.jsonl"


def tearDownModule():
    hub_module.EYE_TURNS_LOG = _REAL_TURNS_LOG
    hub_module.EYE_EAR_LOG = _REAL_EAR_LOG
    _TURNS_LOG.cleanup()


FIXTURE_ID = "fixture-minion"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 32
# A PNG whose header says its size (4 x 3), and what the shell says it took (eye_contract).
SIZED = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + (4).to_bytes(4, "big") + (3).to_bytes(4, "big") + b"\x08\x02\x00\x00\x00" + b"\x00" * 4
SAID = {"source": "window", "width": 4, "height": 3}


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


class ThePicture(unittest.TestCase):
    def test_png_and_jpeg_are_told_by_their_bytes(self):
        self.assertEqual(eye.from_base64(b64(PNG)), eye.Picture("image/png", PNG))
        self.assertEqual(eye.from_base64(b64(JPEG)).media_type, "image/jpeg")

    def test_anything_else_is_refused(self):
        for bad in (None, "", 42, b64(b"GIF89a" + b"\x00" * 8), b64(b"<svg/>"), "not base64 at all!!",
                    "data:image/png;base64," + b64(PNG)):
            with self.subTest(bad=str(bad)[:20]), self.assertRaises(eye.Refused):
                eye.from_base64(bad)

    def test_a_picture_over_the_cap_is_refused_before_it_is_decoded(self):
        huge = "A" * ((eye.MAX_BYTES * 4) // 3 + 8)
        with self.assertRaises(eye.Refused) as caught:
            eye.from_base64(huge)
        self.assertEqual(str(caught.exception), "server.eye.error.too-big")

    def test_only_claude_was_measured_seeing(self):
        self.assertTrue(eye.sees("claude"))
        for engine in ("codex", "antigravity", "", None):
            self.assertFalse(eye.sees(engine))


class TheDriverLine(unittest.TestCase):
    def test_the_picture_goes_ahead_of_the_words_in_one_line(self):
        line = ClaudeCode().feed("شو هاد؟", (eye.Picture("image/png", PNG),))
        self.assertTrue(line.endswith("\n"))
        self.assertEqual(line.count("\n"), 1)
        content = json.loads(line)["message"]["content"]
        self.assertEqual([c["type"] for c in content], ["image", "text"])
        self.assertEqual(content[0]["source"], {"type": "base64", "media_type": "image/png", "data": b64(PNG)})
        self.assertEqual(content[1]["text"], "شو هاد؟")

    def test_a_turn_without_a_picture_writes_the_same_line_as_before(self):
        before = json.dumps({"type": "user", "message": {"role": "user",
                             "content": [{"type": "text", "text": "هلا"}]}}, ensure_ascii=False) + "\n"
        self.assertEqual(ClaudeCode().feed("هلا"), before)
        self.assertEqual(ClaudeCode().stdin("هلا", "note"), before)

    def test_a_cold_turn_carries_the_picture_too(self):
        line = ClaudeCode().stdin("هلا", "note", (eye.Picture("image/jpeg", JPEG),))
        self.assertEqual(json.loads(line)["message"]["content"][0]["source"]["media_type"], "image/jpeg")


def session(driver):
    made = object.__new__(bridge.MinionSession)
    made.driver = driver
    made.minion = SimpleNamespace(name="sample11c17d", id=FIXTURE_ID)
    made._broker_mode = None
    return made


class TheBridge(unittest.TestCase):
    def test_codex_is_refused_before_anything_starts(self):
        s = session(Codex())
        s._stream = lambda *a, **k: self.fail("a turn started for an engine that cannot see")
        with self.assertRaises(bridge.BridgeError):
            next(s.stream("شو هاد؟", pictures=(eye.Picture("image/png", PNG),)))

    def test_the_turn_line_has_the_picture_and_it_is_gone_after(self):
        s = session(ClaudeCode())
        seen = []

        def turn(prompt, note=None, extra_tools=None, *, cancel=None):
            seen.append(s._feed(prompt))
            seen.append(s._stdin_text(prompt, note))
            yield {"kind": "text", "text": "هاد مخطط"}

        s._stream = turn
        events = list(s.stream("شو هاد؟", pictures=(eye.Picture("image/png", PNG),)))
        self.assertEqual(events, [{"kind": "text", "text": "هاد مخطط"}])
        for line in seen:
            self.assertEqual(json.loads(line)["message"]["content"][0]["type"], "image")
        self.assertEqual(s._pictures, (), "the picture outlived its turn")
        self.assertNotIn("image", s._feed("وهلق؟"), "a later line (steered words) carried the picture")

    def test_a_turn_without_pictures_on_codex_is_untouched(self):
        s = session(Codex())
        s._stream = lambda *a, **k: iter([{"kind": "text", "text": "ok"}])
        self.assertEqual(list(s.stream("هلا")), [{"kind": "text", "text": "ok"}])


class TheHub(unittest.TestCase):
    def hub(self, driver="claude", run_state=None, spent=None):
        started = []
        stub = SimpleNamespace(minions={FIXTURE_ID: SimpleNamespace(name="sample11c17d")},
                               _driver_of=lambda _id: driver, _spent=lambda _id: spent,
                               publish=lambda *a, **k: None)
        stub.runs = SimpleNamespace(of=lambda _id: SimpleNamespace(state=run_state, id="r") if run_state else None,
                                    finish=lambda *a: None)
        # The new task is told its conversation (its words go when that one ends); any
        # other change to a task here is a run being touched.
        stub.tasks = SimpleNamespace(create=lambda mid, text, rid: ({"id": "t", "minion": mid}, True),
                                     update=lambda tid, **k: None if (tid, set(k)) == ("t", {"talk"})
                                     else self.fail("a run was touched"))
        stub._eye_turn = lambda *a: started.append(a)
        stub.eye_talks = SimpleNamespace(open_or_start=lambda minion, driver, talk: {"id": talk or "e1"})
        stub._tracked_turn = lambda *a: self.fail("the eye went through the chat's turn")
        return stub, started

    def look(self, stub):
        was = hub_module.threading.Thread
        hub_module.threading.Thread = lambda target, args, **k: SimpleNamespace(start=lambda: target(*args))
        try:
            return hub_module.Hub.look(stub, FIXTURE_ID, "شو هاد؟", eye.Picture("image/png", PNG))
        finally:
            hub_module.threading.Thread = was

    def test_the_eyes_own_turn_starts_with_the_picture(self):
        stub, started = self.hub()
        task, talk = self.look(stub)
        self.assertEqual((task["id"], talk), ("t", "e1"))
        (task, text, picture, talk_id, observation, level), = started
        self.assertEqual(talk_id, "e1")
        self.assertIsNone(observation, "no word from the shell, no observation")
        self.assertEqual(text, "شو هاد؟")
        self.assertEqual(picture, eye.Picture("image/png", PNG))

    def test_new_from_the_shell_ends_the_open_one_and_starts_afresh(self):
        stub, started = self.hub()
        ended = []
        stub.eye_talks = SimpleNamespace(start=lambda minion, driver: ({"id": "e2"}, [{"id": "e1"}]),
                                         open_or_start=lambda *a: self.fail("the open one was continued"))
        stub._eye_end = lambda closed: ended.append([c["id"] for c in closed])
        was = hub_module.threading.Thread
        hub_module.threading.Thread = lambda target, args, **k: SimpleNamespace(start=lambda: target(*args))
        try:
            _, talk = hub_module.Hub.look(stub, FIXTURE_ID, "مرحبا", None, talk="new")
        finally:
            hub_module.threading.Thread = was
        self.assertEqual((talk, ended), ("e2", [["e1"]]))

    def test_a_run_waiting_on_them_is_left_waiting(self):
        stub, started = self.hub(run_state=runs.WAITING_FOR_USER)
        self.look(stub)
        self.assertEqual(len(started), 1)

    def test_refused_where_the_picture_would_have_to_be_kept_or_dropped(self):
        for case in (dict(driver="codex"), dict(run_state=runs.RUNNING),
                     dict(spent={"window": "five_hour", "resets_at": 1})):
            with self.subTest(**{k: str(v) for k, v in case.items()}):
                stub, started = self.hub(**case)
                with self.assertRaises(ValueError):
                    self.look(stub)
                self.assertEqual(started, [], "a turn started anyway")


SID = "0f2d6c1e-9a4b-4c3d-8e7f-112233445566"
NEIGHBOUR = "0f2d6c1e-9a4b-4c3d-8e7f-112233445567"


class WhatTheEngineKept(unittest.TestCase):
    """forget: the eye session's three copies go, by its exact id, and nothing of any other session."""

    def lay_out(self, root: Path, sid: str) -> list[Path]:
        made = [root / "home" / "projects" / "C--proj" / f"{sid}.jsonl",
                root / "home" / "session-env" / sid / "env",
                root / "temp" / "C--proj" / sid / "images" / "1.png"]
        for path in made:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(PNG)
        return made

    def test_the_three_copies_go_and_the_neighbour_stays(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mine, theirs = self.lay_out(root, SID), self.lay_out(root, NEIGHBOUR)
            gone = eye.forget(SID, home=root / "home", temp=root / "temp")
            self.assertEqual(len(gone), 3)
            for path in mine:
                self.assertFalse(path.exists(), path)
            self.assertFalse((root / "temp" / "C--proj" / SID).exists())
            for path in theirs:
                self.assertTrue(path.exists(), f"another session lost {path}")

    def test_a_copy_that_would_not_go_is_tried_again_and_said(self):
        # A removal nobody checked is not a promise. The first try fails (the engine
        # still held the file); the second takes it. One that never goes comes back as what is left.
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.lay_out(root, SID)
            real, tries, naps = eye.forget, [], []

            def stubborn(sid, **where):
                tries.append(sid)
                return [] if len(tries) == 1 else real(sid, **where)
            eye.forget = stubborn
            try:
                left = eye.forget_checked(SID, home=root / "home", temp=root / "temp", sleep=naps.append)
            finally:
                eye.forget = real
            self.assertEqual((left, len(tries), len(naps)), ([], 2, 1))
            self.lay_out(root, SID)
            eye.forget = lambda sid, **where: []
            try:
                left = eye.forget_checked(SID, home=root / "home", temp=root / "temp", sleep=naps.append)
            finally:
                eye.forget = real
            self.assertEqual(len(left), 3, "what would not go was not said")

    def test_nothing_is_touched_for_an_id_that_is_not_one(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            kept = self.lay_out(root, SID)
            for bad in ("", "*", "..", SID[:8], SID + "/..", None):
                self.assertEqual(eye.forget(bad, home=root / "home", temp=root / "temp"), [])
            self.assertTrue(all(p.exists() for p in kept))


class TheEyeSession(unittest.TestCase):
    def test_a_new_conversation_gets_a_new_session_that_is_not_the_minions(self):
        stub = SimpleNamespace(sessions={})
        minion = bridge.Minion(id=FIXTURE_ID, name="sample11c17d", emoji="", field="", cwd="", voice="")
        made = hub_module.Hub._eye_session(stub, minion, {})
        self.assertFalse(made.started)
        self.assertEqual(stub.sessions, {}, "the eye's session was kept as the minion's")
        self.assertNotEqual(hub_module.Hub._eye_session(stub, minion, {}).session_id, made.session_id)

    def test_the_next_question_resumes_the_conversations_session(self):
        minion = bridge.Minion(id=FIXTURE_ID, name="sample11c17d", emoji="", field="", cwd="", voice="")
        made = hub_module.Hub._eye_session(SimpleNamespace(), minion, {"session": SID, "started": True})
        self.assertEqual(made.session_id, SID)
        self.assertTrue(made.started)

    def test_the_note_asks_for_short_and_none_of_the_chats_lines(self):
        stub = SimpleNamespace(minions={FIXTURE_ID: SimpleNamespace(note="")})
        note = hub_module.Hub._eye_note(stub, FIXTURE_ID)
        self.assertIn(eye.EYE_NOTE, note)
        self.assertIn(eye.LOOK_NOTE, note)
        self.assertIn(hub_module.LANGUAGE_NOTE, note)
        for chat_only in (hub_module.ASK_NOTE, hub_module.REFINE_NOTE, hub_module.REPLY_NOTE,
                          hub_module.PROGRESS_NOTE):
            self.assertNotIn(chat_only, note)
        self.assertNotIn(hub_module.SUGGEST_NOTE.split("{")[0], note)

    def test_an_answered_turn_keeps_its_engine_and_the_pictures_until_the_end(self):
        import threading
        stopped, forgotten = [], []
        was = eye.forget
        eye.forget = lambda sid: forgotten.append(sid)
        stub = SimpleNamespace(_eye_sessions={}, _eye_lock=threading.Lock())
        session = SimpleNamespace(session_id=SID, stop=lambda: stopped.append(True))
        try:
            hub_module.Hub._eye_done(stub, session, "e1", True)
            self.assertEqual((stopped, forgotten, stub._eye_sessions), ([], [], {"e1": session}))
            hub_module.Hub._eye_done(stub, session, "e2", False)
            self.assertEqual(stopped, [True], "a turn that did not end well kept its engine")
        finally:
            eye.forget = was

    def test_ending_a_conversation_stops_its_engine_before_its_pictures_go(self):
        import threading
        order = []
        was_forget, was_section = eye.forget, hub_module.settings.section
        eye.forget = lambda sid: order.append(("forget", sid))
        hub_module.settings.section = lambda name, default=None: {}
        stub = SimpleNamespace(_eye_sessions={"e1": SimpleNamespace(stop=lambda: order.append(("stop", "e1")))},
                               _eye_lock=threading.Lock())
        stub._eye_forget = lambda closed, also=(), held=(): hub_module.Hub._eye_forget(stub, closed, also, held)
        try:
            hub_module.Hub._eye_end(stub, [{"id": "e1", "session": SID}])
        finally:
            eye.forget, hub_module.settings.section = was_forget, was_section
        self.assertEqual(order, [("stop", "e1"), ("forget", SID)])
        self.assertEqual(stub._eye_sessions, {})

    def warm_stub(self):
        """A hub with one minion, its eye conversations in a folder, and engines that only say they were
        started."""
        import tempfile
        import threading
        from eye_talks import EyeTalks
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.warmed, self.stopped = [], []
        test = self

        class Engine:
            def __init__(self, convo):
                self.convo, self.minion = convo, None

            def warm(self, note, extra):
                test.warmed.append((self, note, tuple(extra)))

            def stop(self):
                test.stopped.append(self)

        patch = mock.patch.object(hub_module.Hub, "_eye_minion", lambda hub, m, level="": (m, level or "direct"))
        patch.start()
        self.addCleanup(patch.stop)
        minion = SimpleNamespace(id=FIXTURE_ID, name="sample11c17d", note="")
        stub_installs = set()
        return SimpleNamespace(
            _engine_held=lambda engine: __import__("contextlib").nullcontext(engine not in stub_installs),
            minions={FIXTURE_ID: minion}, eye_talks=EyeTalks(Path(tmp.name) / "eye"),
            _driver_of=lambda _id: "claude", _spent=lambda _id: False, _setup_refusal=lambda _id: None,
            _eye_session=lambda m, c: Engine(c), _eye_note=lambda _id: "note", _engine_use=threading.Condition(),
            _installing=stub_installs, _eye_lock=threading.Lock(), _eye_spares={}, _eye_sessions={},
            _eye_end=lambda closed: None, publish=lambda kind, **k: None), minion

    def test_the_bubble_opening_starts_one_engine_with_the_eyes_note(self):
        stub, _ = self.warm_stub()
        self.assertTrue(hub_module.Hub.eye_warm(stub, FIXTURE_ID, "medium"))
        self.assertTrue(hub_module.Hub.eye_warm(stub, FIXTURE_ID))
        spare = stub._eye_spares[FIXTURE_ID]
        self.assertEqual(self.warmed, [(spare, "note", ()), (spare, "note", ())], "a second engine for one bubble")
        self.assertEqual(spare.convo, {}, "the spare carried a conversation's session")

    def test_nothing_is_warmed_for_a_minion_that_may_not_run_or_while_its_engine_installs(self):
        stub, _ = self.warm_stub()
        stub._setup_refusal = lambda _id: "server.hub.setup-needed"
        self.assertFalse(hub_module.Hub.eye_warm(stub, FIXTURE_ID))
        stub._setup_refusal = lambda _id: None
        stub._installing.add("claude")
        self.assertFalse(hub_module.Hub.eye_warm(stub, FIXTURE_ID))
        self.assertEqual(self.warmed, [])

    def test_closing_the_bubble_puts_its_warm_engine_down(self):
        stub, _ = self.warm_stub()
        hub_module.Hub.eye_warm(stub, FIXTURE_ID)
        spare = stub._eye_spares[FIXTURE_ID]
        hub_module.Hub.eye_close(stub, FIXTURE_ID)
        self.assertEqual((self.stopped, stub._eye_spares), ([spare], {}))

    def test_a_stopped_turns_conversation_gets_its_engine_started_again(self):
        # 3.3 s to ready after every turn the user talked over.
        stub, minion = self.warm_stub()
        talk = stub.eye_talks.open_or_start(FIXTURE_ID, "claude")
        stub.eye_talks.set_session(FIXTURE_ID, talk["id"], SID)
        stopped_one = SimpleNamespace(minion=minion, stop=lambda: None)
        hub_module.Hub._eye_done(stub, stopped_one, talk["id"], False)
        fresh = stub._eye_sessions[talk["id"]]
        self.assertEqual(fresh.convo.get("session"), SID, "it did not resume the conversation")
        self.assertEqual(self.warmed, [(fresh, "note", ())])

    def test_a_stopped_first_question_warms_the_spare_and_an_ended_conversation_nothing(self):
        stub, minion = self.warm_stub()
        talk = stub.eye_talks.open_or_start(FIXTURE_ID, "claude")
        stopped_one = SimpleNamespace(minion=minion, stop=lambda: None)
        hub_module.Hub._eye_done(stub, stopped_one, talk["id"], False)
        self.assertEqual(stub._eye_sessions, {})
        self.assertEqual(self.warmed, [(stub._eye_spares[FIXTURE_ID], "note", ())])
        self.warmed.clear()
        stub.eye_talks.set_session(FIXTURE_ID, talk["id"], SID)
        stub.eye_talks.close(FIXTURE_ID, talk["id"])
        hub_module.Hub._eye_done(stub, stopped_one, talk["id"], False)
        self.assertEqual((self.warmed, stub._eye_sessions), ([], {}))

    def forget_on_close(self, keep):
        forgotten = []
        was_forget, was_section = eye.forget, hub_module.settings.section
        eye.forget = lambda sid: forgotten.append(sid)
        hub_module.settings.section = lambda name, default=None: {"keep_pictures": keep} if name == "eye" else {}
        try:
            hub_module.Hub._eye_forget(SimpleNamespace(), [{"session": SID}, {"session": None}])
        finally:
            eye.forget, hub_module.settings.section = was_forget, was_section
        return forgotten

    def test_closing_the_conversation_removes_what_the_engine_kept(self):
        # A conversation with no session yet names nothing to forget ("" is not asked).
        self.assertEqual(self.forget_on_close(None), [SID])
        self.assertEqual(self.forget_on_close(False), [SID])

    def test_their_setting_keeps_them_and_only_true_keeps_them(self):
        self.assertEqual(self.forget_on_close(True), [])
        self.assertEqual(self.forget_on_close("yes"), [SID])

    def ending_with(self, stop):
        """_eye_end on one kept engine whose stop answers `stop` (or raises it), in a folder of its own."""
        import tempfile
        import threading
        root = Path(tempfile.mkdtemp(prefix="eye-pending-"))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        forgotten = []
        was, was_section = eye.forget_checked, hub_module.settings.section
        eye.forget_checked = lambda sid, **k: forgotten.append(sid) or []
        hub_module.settings.section = lambda name, default=None: {}

        def stopping():
            if isinstance(stop, Exception):
                raise stop
            return stop
        stub = SimpleNamespace(_eye_sessions={"e1": SimpleNamespace(stop=stopping, session_id=SID)},
                               _eye_lock=threading.Lock(), _eye_unforgotten=set(),
                               eye_talks=SimpleNamespace(root=root))
        stub._eye_forget = lambda closed, also=(), held=(): hub_module.Hub._eye_forget(stub, closed, also, held)
        try:
            hub_module.Hub._eye_end(stub, [{"id": "e1", "session": SID}])
        finally:
            eye.forget_checked, hub_module.settings.section = was, was_section
        return stub, forgotten, root

    def test_an_engine_not_seen_to_stop_keeps_its_files_until_it_is(self):
        """A stop that failed must not be swallowed and the files removed while the
        engine can still write them back: nothing of it is removed, and it waits -- on disk, so
        a restart tries it too -- for an ending where the engine is gone."""
        for stop in (False, OSError("access denied")):
            with self.subTest(stop=stop):
                stub, forgotten, root = self.ending_with(stop)
                self.assertEqual(forgotten, [], "removed while the engine may still be writing")
                self.assertEqual(stub._eye_unforgotten, {SID})
                self.assertEqual(json.loads((root / hub_module.Hub.EYE_PENDING).read_text(encoding="utf-8")), [SID])
                self.assertEqual(hub_module.Hub._eye_pending_load(stub), {SID}, "a restart would not try it")
        stub, forgotten, root = self.ending_with(True)
        self.assertEqual(forgotten, [SID])
        self.assertFalse((root / hub_module.Hub.EYE_PENDING).exists())

    def test_an_ending_scrubs_the_journals_copy_of_its_words(self):
        import threading
        scrubbed = []
        stub = SimpleNamespace(_eye_sessions={}, _eye_lock=threading.Lock(),
                               tasks=SimpleNamespace(scrub_talks=lambda ids: scrubbed.append(set(ids))),
                               _eye_forget=lambda *a, **k: None)
        hub_module.Hub._eye_end(stub, [{"id": "e1", "session": None}, {"id": "e2", "session": None}])
        self.assertEqual(scrubbed, [{"e1", "e2"}])

    def test_a_pending_session_is_forgotten_at_the_next_ending_once_it_can_be(self):
        stub, _, root = self.ending_with(False)
        was, was_section = eye.forget_checked, hub_module.settings.section
        forgotten = []
        eye.forget_checked = lambda sid, **k: forgotten.append(sid) or []
        hub_module.settings.section = lambda name, default=None: {}
        try:
            hub_module.Hub._eye_forget(stub, [])
        finally:
            eye.forget_checked, hub_module.settings.section = was, was_section
        self.assertEqual(forgotten, [SID])
        self.assertEqual(stub._eye_unforgotten, set())
        self.assertFalse((root / hub_module.Hub.EYE_PENDING).exists())


class TheLook(unittest.TestCase):
    """The minion decides when a new picture is needed, with LOOK and nothing else."""

    def test_only_a_whole_look_is_a_look(self):
        for said in (eye.LOOK, f"  {eye.LOOK}\n", f"{eye.LOOK}."):
            self.assertTrue(eye.asks_to_look(said), said)
        for said in ("", "شايف لوحة", f"{eye.LOOK} وكمان شي", "LOOK"):
            self.assertFalse(eye.asks_to_look(said), said)

    def test_words_that_could_still_become_look_are_held_back(self):
        for said in ("[", "[[LO", eye.LOOK, " [[LOOK"):
            self.assertTrue(eye.maybe_look(said), said)
        for said in ("", "شايف", "[x", "L"):
            self.assertFalse(eye.maybe_look(said), said)


class TheEyeTalks(unittest.TestCase):
    """eye_talks.py: one open conversation per minion; closing ends it, the next question starts afresh."""

    def setUp(self):
        import tempfile
        from eye_talks import EyeTalks
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.talks = EyeTalks(Path(tmp.name))

    def test_the_open_one_comes_back_until_it_is_closed(self):
        first = self.talks.open_or_start(FIXTURE_ID, "claude")
        self.assertEqual(self.talks.open_or_start(FIXTURE_ID, "claude")["id"], first["id"])
        self.assertEqual(self.talks.open_or_start(FIXTURE_ID, "claude", first["id"])["id"], first["id"])
        self.assertEqual([t["id"] for t in self.talks.close(FIXTURE_ID, first["id"])], [first["id"]])
        again = self.talks.open_or_start(FIXTURE_ID, "claude", first["id"])
        self.assertNotEqual(again["id"], first["id"], "a closed conversation was reopened")

    def test_new_closes_the_open_one_and_says_which(self):
        first = self.talks.open_or_start(FIXTURE_ID, "claude")
        self.talks.set_session(FIXTURE_ID, first["id"], SID)
        made, closed = self.talks.start(FIXTURE_ID, "claude")
        self.assertEqual([c["session"] for c in closed], [SID])
        self.assertEqual(self.talks.open_one(FIXTURE_ID)["id"], made["id"])

    def test_the_words_are_kept_and_listed_never_the_session(self):
        talk = self.talks.open_or_start(FIXTURE_ID, "claude")
        self.talks.set_session(FIXTURE_ID, talk["id"], SID)
        self.talks.add(FIXTURE_ID, talk["id"], [{"id": "1", "who": "you", "text": "شو هاد الرقم؟", "looked": True},
                                                 {"id": "2", "who": FIXTURE_ID, "text": "١٢"}])
        listed = self.talks.listing(FIXTURE_ID)
        self.assertEqual(listed[0]["title"], "شو هاد الرقم؟")
        view = self.talks.view(self.talks.get(FIXTURE_ID, talk["id"]))
        self.assertNotIn(SID, json.dumps([listed, view]))
        self.assertTrue(view["notes"][0]["looked"])

    def test_an_id_that_is_not_ours_names_no_file(self):
        for bad in ("..", "../x", "*", "", "ABCDEF012345"):
            self.assertIsNone(self.talks.get(FIXTURE_ID, bad))
        with self.assertRaises(ValueError):
            self.talks.open_one("../other")


class TheEyeTurn(unittest.TestCase):
    """_eye_turn: the words reach the task while they are written; the answer is whole text (no card);
    the eye conversation gets it after; the minion's chat is not touched; LOOK brings one picture."""

    def run_turn(self, events, *, fail=None, picture=True, second=None, deliver=True, during=None, wait=None,
                 app=None, spare=None):
        import tempfile
        import threading
        from conversations import Conversations
        from eye_talks import EyeTalks
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        convos = Conversations(Path(tmp.name) / "c")
        mine = convos.new(FIXTURE_ID, "claude", title="شغلنا")       # the conversation the user is in
        talks = EyeTalks(Path(tmp.name) / "eye")
        talk = talks.open_or_start(FIXTURE_ID, "claude")
        updates, published, done, streams = [], [], [], []
        passes = [events] + ([second] if second is not None else [])

        stops = []

        class Session:
            session_id = SID

            def stream(self, prompt, note, extra, *, cancel=None, pictures=()):
                streams.append({"prompt": prompt, "note": note, "pictures": len(pictures)})
                for i, event in enumerate(passes[len(streams) - 1]):
                    if during and i == 1:
                        during(stub)
                    yield event
                if fail:
                    raise fail

            def stop(self):
                stops.append(True)

        lock = threading.Lock()
        tasks = SimpleNamespace(update=lambda tid, **k: updates.append(k), get=lambda tid: {"id": tid})
        stub = SimpleNamespace(
            minions={FIXTURE_ID: SimpleNamespace(name="sample11c17d", note="")}, convos=convos, eye_talks=talks,
            tasks=tasks, runs=SimpleNamespace(worker=lambda _id: lock), _setup_refusal=lambda _id: None,
            _use_engine=lambda _id: None, _driver_of=lambda _id: "claude",
            _eye_session=lambda m, c: Session(), _eye_note=lambda _id: "note",
            _eye_done=lambda s, tid=None, keep=False: done.append((s, keep)),
            spend=lambda *a: None, limits={}, publish=lambda kind, **k: published.append(kind),
            _eye_waiting={}, _eye_live={}, _eye_sessions={}, _eye_lock=threading.Lock(),
            _eye_spares={} if spare is None else {FIXTURE_ID: spare})
        self.stub = stub
        for name in ("_eye_write_down", "_eye_stream", "_eye_wait_for_picture", "eye_picture", "_stop_eye"):
            setattr(stub, name, getattr(hub_module.Hub, name).__get__(stub))
        self.handed = None
        if second is not None and deliver:
            def hand_over():
                for _ in range(200):
                    self.handed = stub.eye_picture(FIXTURE_ID, "t", eye.Picture("image/png", SIZED), SAID, app=app)
                    if self.handed:
                        return
                    threading.Event().wait(0.01)
            threading.Thread(target=hand_over, daemon=True).start()
        was = hub_module.EYE_PICTURE_WAIT
        hub_module.EYE_PICTURE_WAIT = wait or (2.0 if deliver else 0.05)
        try:
            hub_module.Hub._eye_turn(stub, {"id": "t", "minion": FIXTURE_ID}, "شو شايف",
                                     eye.Picture("image/png", PNG) if picture else None, talk["id"])
        finally:
            hub_module.EYE_PICTURE_WAIT = was
        self.assertFalse(lock.locked(), "the minion was left held")
        self.assertEqual(len(done), 1, "the turn was not finished with its engine")
        self.kept = done[0][1]
        self.assertEqual(stub._eye_live, {}, "the turn stayed known after it ended")
        self.streams, self.stops = streams, stops
        return updates, published, convos, mine, talks, talk["id"]

    def test_a_new_conversations_first_question_takes_the_engine_warmed_for_it(self):
        # The engine started when the bubble opened answers its first question.
        used = []

        class Spare:
            session_id = SID
            minion = None

            def stream(self, prompt, note, extra, *, cancel=None, pictures=()):
                used.append(note)
                yield {"kind": "text", "text": "شايف لوحة المنتج."}

            def stop(self):
                pass

        log = hub_module.EYE_TURNS_LOG
        log.unlink(missing_ok=True)
        self.run_turn([{"kind": "text", "text": "مش هاد"}], spare=Spare())
        self.assertEqual(used, ["note"], "the question did not go to the warmed engine")
        self.assertEqual(self.stub._eye_spares, {}, "the spare was left for another conversation")
        line = json.loads(log.read_text(encoding="utf-8").splitlines()[-1])
        self.assertTrue(line["spare"])
        self.assertTrue(line["warm"])

    def test_where_the_seconds_went_is_written_as_numbers_only(self):
        # A long wait before the engine had their words must say which
        # step it was. Each step is written; their words and the answer never are.
        log = hub_module.EYE_TURNS_LOG
        log.unlink(missing_ok=True)
        self.run_turn([{"kind": "ready"}, {"kind": "partial", "text": "شايف "},
                       {"kind": "text", "text": "شايف لوحة المنتج."}])
        line = json.loads(log.read_text(encoding="utf-8").splitlines()[-1])
        for step in ("worker", "engine", "sent", "ready", "first_text", "answered", "end"):
            self.assertIn(step, line)
        self.assertLessEqual(line["worker"], line["sent"])
        self.assertLessEqual(line["sent"], line["end"])
        written = log.read_text(encoding="utf-8")
        self.assertNotIn("شايف", written)
        self.assertNotIn("شو شايف", written)

    def test_the_bubble_reads_the_words_before_the_answer_is_whole(self):
        was = hub_module.EYE_LIVE_EVERY
        hub_module.EYE_LIVE_EVERY = 0
        try:
            updates, *_ = self.run_turn([{"kind": "partial", "text": "شايف "},
                                         {"kind": "partial", "text": "لوحة"},
                                         {"kind": "text", "text": "شايف لوحة المنتج."}])
        finally:
            hub_module.EYE_LIVE_EVERY = was
        results = [u["result"] for u in updates if "result" in u]
        self.assertEqual(results[:2], ["شايف", "شايف لوحة"])
        self.assertEqual({k: updates[-1][k] for k in ("state", "result")},
                         {"state": "completed", "result": "شايف لوحة المنتج."})
        self.assertEqual(updates[-1]["envelope"]["display_text"], "شايف لوحة المنتج.")
        self.assertEqual(self.streams[0]["pictures"], 1)
        self.assertTrue(self.kept, "an answered turn did not keep its engine for the next question")

    def test_marks_travel_in_the_envelope_and_never_in_the_words_or_the_voice(self):
        """The minion's [[MARKS]] line is cut off what is shown, said and written down,
        and the marks it names reach the envelope -- bound to this turn's picture."""
        was = hub_module.EYE_LIVE_EVERY
        hub_module.EYE_LIVE_EVERY = 0
        line = ('\n[[MARKS]] [{"type": "point", "x": 0.4, "y": 0.2, "label": "Layers", "confidence": 0.9},'
                ' {"type": "point", "x": 0.5, "y": 0.5, "confidence": 0.2}]')
        try:
            updates, *_, talks, tid = self.run_turn(
                [{"kind": "text", "text": eye.LOOK}], picture=False,
                second=[{"kind": "partial", "text": "من هون [[MA"}, {"kind": "partial", "text": "RKS]] [{"},
                        {"kind": "text", "text": "من هون" + line}])
        finally:
            hub_module.EYE_LIVE_EVERY = was
        self.assertFalse(any("MARKS" in str(u.get("result", "")) or "[[" in str(u.get("result", "")) for u in updates),
                         "the marks' line reached the bubble")
        self.assertEqual(updates[-1]["result"], "من هون")
        env = updates[-1]["envelope"]
        self.assertEqual(env["display_text"], "من هون")
        self.assertEqual(env["observation_id"], self.handed)
        self.assertEqual(env["annotations"], [{"type": "point", "x": 0.4, "y": 0.2, "label": "Layers", "confidence": 0.9}],
                         "the unsure mark was drawn, or the sure one was not")
        self.assertEqual(talks.get(FIXTURE_ID, tid)["notes"][1]["text"], "من هون")
        # the stub's note is a stand-in: the real one is read from the hub's own source
        import inspect
        self.assertIn("eye.MARK_NOTE", inspect.getsource(hub_module.Hub._eye_note), "the minion was never told how to mark")
        self.assertIn(eye.MARKS, eye.MARK_NOTE)

    def test_a_canary_from_the_screen_never_reaches_the_logs_or_their_chat(self):
        """Clicky study, tests not to drop: a canary leaks into no log, and no other conversation. The
        screen's words come back in the answer and in a mark's label; the speed log keeps numbers only,
        and the minion's own chat is not where the eye writes."""
        canary = "QX-CANARY-5521"
        log = hub_module.EYE_TURNS_LOG
        log.unlink(missing_ok=True)
        was = hub_module.EYE_LIVE_EVERY
        hub_module.EYE_LIVE_EVERY = 0
        line = f'\n[[MARKS]] [{{"type": "point", "x": 0.4, "y": 0.2, "label": "{canary}", "confidence": 0.9}}]'
        try:
            updates, _, convos, mine, talks, tid = self.run_turn(
                [{"kind": "text", "text": eye.LOOK}], picture=False,
                second=[{"kind": "text", "text": f"مكتوب {canary}" + line}])
        finally:
            hub_module.EYE_LIVE_EVERY = was
        self.assertIn(canary, updates[-1]["result"], "the stand-in answer did not carry the canary")
        self.assertNotIn(canary, log.read_text(encoding="utf-8"), "the canary reached the speed log")
        own = convos.get(FIXTURE_ID, mine["id"])
        self.assertIsNotNone(own)
        self.assertNotIn(canary, json.dumps(own, ensure_ascii=False), "the canary reached their own chat")
        self.assertIn(canary, json.dumps(talks.get(FIXTURE_ID, tid), ensure_ascii=False),
                      "the eye conversation lost the answer -- the check above would say nothing")

    def test_a_dropped_connection_after_the_picture_is_not_asked_again(self):
        """The network gone after the picture was sent does not resend
        it on its own -- a second pass would pay for the picture twice."""
        updates, *_ = self.run_turn([{"kind": "partial", "text": "شا"}],
                                    fail=bridge.BridgeError("connection reset"))
        self.assertEqual(len(self.streams), 1, "the turn was sent again on its own")
        self.assertEqual(self.streams[0]["pictures"], 1)
        self.assertEqual(updates[-1]["state"], "failed")

    def test_marks_without_a_picture_in_this_turn_are_not_drawn(self):
        updates, *_ = self.run_turn([{"kind": "text", "text": 'هون [[MARKS]] [{"type": "point", "x": 0.4, "y": 0.2}]'}],
                                    picture=False)
        self.assertEqual(updates[-1]["state"], "completed")
        self.assertEqual(updates[-1]["result"], "هون")
        self.assertEqual(updates[-1]["envelope"]["annotations"], [])

    def test_a_card_shaped_answer_is_still_the_answer_and_nothing_waits(self):
        card = '[[ask]]{"q": "شو بدك؟"}[[/ask]]'
        updates, published, *_ = self.run_turn([{"kind": "text", "text": card}])
        self.assertEqual(updates[-1]["state"], "completed")
        self.assertEqual(updates[-1]["result"], card)
        self.assertNotIn("said", published)
        self.assertFalse(any(u.get("state") == "waiting_user" for u in updates))

    def test_it_is_written_in_the_eye_conversation_and_not_in_their_chat(self):
        _, published, convos, mine, talks, tid = self.run_turn([{"kind": "text", "text": "شايف مخطط"}])
        self.assertEqual(convos.get(FIXTURE_ID, mine["id"])["notes"], [], "their own conversation got the eye")
        self.assertEqual(convos.active(FIXTURE_ID)["id"], mine["id"], "the eye took their place")
        self.assertEqual(len(convos.listing(FIXTURE_ID)), 1, "a conversation was made in their chat")
        talk = talks.get(FIXTURE_ID, tid)
        self.assertEqual([(n["who"], n["text"]) for n in talk["notes"]], [("you", "شو شايف"), (FIXTURE_ID, "شايف مخطط")])
        self.assertTrue(talk["notes"][0]["looked"])
        self.assertEqual(talk["session"], SID, "the next question would not resume this session")
        self.assertNotIn("picture", json.dumps(talk["notes"]))
        self.assertIn("eye-talk", published)

    def test_a_question_without_a_picture_may_be_answered_without_one(self):
        updates, *_, talks, tid = self.run_turn([{"kind": "text", "text": "هي معادلة الحمولة"}], picture=False)
        self.assertEqual(self.streams[0]["pictures"], 0)
        self.assertEqual(updates[-1]["state"], "completed")
        self.assertNotIn("looked", talks.get(FIXTURE_ID, tid)["notes"][0])

    def test_look_brings_one_picture_into_the_same_turn_and_is_never_shown(self):
        was = hub_module.EYE_LIVE_EVERY
        hub_module.EYE_LIVE_EVERY = 0
        try:
            updates, *_, talks, tid = self.run_turn(
                [{"kind": "partial", "text": "[[LO"}, {"kind": "partial", "text": "OK]]"}, {"kind": "text", "text": eye.LOOK}],
                picture=False, second=[{"kind": "text", "text": "الرقم ١٢"}])
        finally:
            hub_module.EYE_LIVE_EVERY = was
        self.assertEqual([s["pictures"] for s in self.streams], [0, 1])
        self.assertEqual(self.streams[1]["prompt"], eye.LOOKED)
        self.assertEqual(self.streams[0]["note"], self.streams[1]["note"],
                         "the picture's pass had other words -- a different engine process")
        self.assertTrue(any(u.get("look") is True for u in updates), "the shell was never told to look")
        self.assertFalse(any("LOOK" in str(u.get("result", "")) for u in updates), "LOOK reached the bubble")
        self.assertEqual({k: updates[-1][k] for k in ("state", "result")}, {"state": "completed", "result": "الرقم ١٢"})
        # The answer in its fields, bound to the picture it was given (the id eye_picture returned)
        self.assertEqual(updates[-1]["envelope"], {"display_text": "الرقم ١٢", "speech_text": "الرقم ١٢",
                                                   "annotations": [], "needs_new_observation": False,
                                                   "observation_id": self.handed})
        self.assertRegex(self.handed or "", r"^[0-9a-f]{32}$")
        notes = talks.get(FIXTURE_ID, tid)["notes"]
        self.assertTrue(notes[0]["looked"])
        self.assertEqual(notes[1]["text"], "الرقم ١٢")

    def test_the_program_of_the_window_goes_with_its_picture(self):
        """The window's program, its own name and version, with the picture --
        handed over by the panel (winapp.label), never the window's title."""
        was = hub_module.EYE_LIVE_EVERY
        hub_module.EYE_LIVE_EVERY = 0
        try:
            self.run_turn([{"kind": "text", "text": eye.LOOK}], picture=False,
                          second=[{"kind": "text", "text": "ok"}], app={"name": "AutoCAD", "version": "2025"})
        finally:
            hub_module.EYE_LIVE_EVERY = was
        self.assertEqual(self.streams[1]["prompt"], eye.looked({"name": "AutoCAD", "version": "2025"}))
        self.assertIn("AutoCAD 2025", self.streams[1]["prompt"])

    def test_a_picture_that_is_not_the_size_said_is_refused_and_the_turn_still_waits(self):
        import threading
        stub = SimpleNamespace(_eye_waiting={"t": {"minion": FIXTURE_ID, "picture": None, "ready": threading.Event()}},
                               _eye_live={"t": {"minion": FIXTURE_ID}}, _eye_lock=threading.Lock())
        for said in (None, {**SAID, "width": 5}, {**SAID, "source": "desktop"}, {**SAID, "title": "their window"}):
            with self.assertRaises(eye.Refused):
                hub_module.Hub.eye_picture(stub, FIXTURE_ID, "t", eye.Picture("image/png", SIZED), said)
        self.assertIsNone(stub._eye_waiting["t"]["picture"])
        self.assertFalse(stub._eye_waiting["t"]["ready"].is_set())
        seen = hub_module.Hub.eye_picture(stub, FIXTURE_ID, "t", eye.Picture("image/png", SIZED), SAID)
        self.assertEqual(stub._eye_live["t"]["seen"]["id"], seen)
        self.assertEqual(stub._eye_live["t"]["pictures"], 1)
        self.assertIsNone(hub_module.Hub.eye_picture(stub, FIXTURE_ID, "t", eye.Picture("image/png", SIZED), SAID),
                          "a second picture into the same wait")

    def test_no_picture_in_time_ends_the_turn_and_writes_nothing(self):
        updates, *_, talks, tid = self.run_turn([{"kind": "text", "text": eye.LOOK}], picture=False,
                                                 second=[], deliver=False)
        self.assertEqual(updates[-1]["state"], "failed")
        self.assertEqual(talks.get(FIXTURE_ID, tid)["notes"], [])

    def test_stop_stops_the_eye_and_nothing_is_written(self):
        """Stop reaches the eye's turn, by the minion's name."""
        updates, *_, talks, tid = self.run_turn(
            [{"kind": "partial", "text": "شا"}, {"kind": "text", "text": "ما لازم ينكتب"}],
            during=lambda stub: hub_module.Hub._stop_eye(stub, FIXTURE_ID))
        self.assertIn("cancelled", [u.get("state") for u in updates])
        self.assertNotIn("completed", [u.get("state") for u in updates])
        self.assertEqual(self.stops, [True], "the engine was not stopped")
        self.assertFalse(self.kept, "a stopped turn kept its engine")
        self.assertEqual(talks.get(FIXTURE_ID, tid)["notes"], [])

    def test_stop_ends_the_wait_for_a_picture_at_once(self):
        import threading
        import time

        def stopper(stub):
            def go():
                for _ in range(300):
                    if stub._eye_waiting.get("t"):
                        hub_module.Hub._stop_eye(stub, None)       # nameless: the panel going down
                        return
                    time.sleep(0.01)
            threading.Thread(target=go, daemon=True).start()

        started = time.monotonic()
        updates, *_, talks, tid = self.run_turn([{"kind": "partial", "text": "["}, {"kind": "text", "text": eye.LOOK}],
                                                 picture=False, second=[], deliver=False, during=stopper, wait=10.0)
        self.assertLess(time.monotonic() - started, 5, "the stop did not end the wait")
        self.assertIn("cancelled", [u.get("state") for u in updates])
        self.assertEqual(talks.get(FIXTURE_ID, tid)["notes"], [])

    def test_ending_the_conversation_mid_turn_stops_it_before_forgetting_its_session(self):
        """Forgetting must not run beside a turn still writing to the same session -- and on a
        first question the conversation does not name its session yet, so nothing was forgotten."""
        order = []
        was, was_section = eye.forget_checked, hub_module.settings.section
        eye.forget_checked = lambda sid, **k: order.append(("forget", sid)) or []
        hub_module.settings.section = lambda name, default=None: {}

        def end(stub):
            stub._eye_forget = lambda closed, also=(), held=(): hub_module.Hub._eye_forget(stub, closed, also, held)
            hub_module.Hub._eye_end(stub, stub.eye_talks.close(FIXTURE_ID))
        try:
            updates, *_, talks, tid = self.run_turn(
                [{"kind": "partial", "text": "شا"}, {"kind": "text", "text": "ما لازم ينكتب"}], during=end)
        finally:
            eye.forget_checked, hub_module.settings.section = was, was_section
        self.assertIn("cancelled", [u.get("state") for u in updates])
        self.assertEqual(self.stops, [True], "the running engine was not stopped")
        self.assertIn(("forget", SID), order, "the running turn's session was not forgotten")
        self.assertFalse(self.kept)
        self.assertEqual(talks.get(FIXTURE_ID, tid)["notes"], [])

    def test_a_question_on_an_ended_conversation_does_not_start(self):
        import tempfile
        import threading
        from eye_talks import EyeTalks
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        talks = EyeTalks(Path(tmp.name) / "eye")
        talk = talks.open_or_start(FIXTURE_ID, "claude")
        talks.close(FIXTURE_ID, talk["id"])
        updates, made = [], []
        lock = threading.Lock()
        stub = SimpleNamespace(
            minions={FIXTURE_ID: SimpleNamespace(name="sample11c17d", note="")}, eye_talks=talks,
            tasks=SimpleNamespace(update=lambda tid, **k: updates.append(k), get=lambda tid: {"id": tid}),
            runs=SimpleNamespace(worker=lambda _id: lock), _setup_refusal=lambda _id: None,
            _use_engine=lambda _id: None, _eye_session=lambda m, c: made.append(True),
            publish=lambda kind, **k: None, _eye_waiting={}, _eye_live={}, _eye_sessions={},
            _eye_lock=threading.Lock())
        hub_module.Hub._eye_turn(stub, {"id": "t", "minion": FIXTURE_ID}, "شو شايف", None, talk["id"])
        self.assertEqual(made, [], "an engine session was made for an ended conversation")
        self.assertEqual(updates[-1]["state"], "cancelled")
        self.assertFalse(lock.locked())
        self.assertEqual(stub._eye_live, {})

    def test_stop_for_another_minion_leaves_this_one(self):
        updates, *_ = self.run_turn([{"kind": "partial", "text": "شا"}, {"kind": "text", "text": "شايف"}],
                                    during=lambda stub: hub_module.Hub._stop_eye(stub, "other-minion"))
        self.assertEqual({k: updates[-1][k] for k in ("state", "result")}, {"state": "completed", "result": "شايف"})

    def test_the_bubble_cancelling_its_turn_stops_it_here(self):
        """A turn cancelled on the screen must not go on in the panel: eye_cancel stops it."""
        said = []
        updates, *_, talks, tid = self.run_turn(
            [{"kind": "partial", "text": "شا"}, {"kind": "text", "text": "ما لازم ينكتب"}],
            during=lambda stub: said.append(hub_module.Hub.eye_cancel(stub, FIXTURE_ID, "t")))
        self.assertEqual(said, [True])
        self.assertIn("cancelled", [u.get("state") for u in updates])
        self.assertNotIn("completed", [u.get("state") for u in updates])
        self.assertEqual(self.stops, [True], "the engine was not stopped")
        self.assertEqual(talks.get(FIXTURE_ID, tid)["notes"], [])

    def test_cancelling_another_minions_turn_leaves_this_one(self):
        said = []
        updates, *_ = self.run_turn([{"kind": "partial", "text": "شا"}, {"kind": "text", "text": "شايف"}],
                                    during=lambda stub: said.append(hub_module.Hub.eye_cancel(stub, "other-minion", "t")))
        self.assertEqual(said, [False])
        self.assertEqual({k: updates[-1][k] for k in ("state", "result")}, {"state": "completed", "result": "شايف"})

    def test_a_turn_cancelled_while_it_waited_never_starts(self):
        """Cancelled before the minion's worker was free: marked here, and the turn does not start."""
        import tempfile
        import threading
        from eye_talks import EyeTalks
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        talks = EyeTalks(Path(tmp.name) / "eye")
        talk = talks.open_or_start(FIXTURE_ID, "claude")
        rows = {"t": {"id": "t", "minion": FIXTURE_ID, "state": "queued"}}
        made = []
        lock = threading.Lock()
        tasks = SimpleNamespace(get=lambda tid: rows.get(tid),
                                update=lambda tid, **k: rows[tid].update(k) or rows[tid])
        stub = SimpleNamespace(
            minions={FIXTURE_ID: SimpleNamespace(name="sample11c17d", note="")}, eye_talks=talks, tasks=tasks,
            runs=SimpleNamespace(worker=lambda _id: lock), _setup_refusal=lambda _id: None,
            _use_engine=lambda _id: None, _eye_session=lambda m, c: made.append(True),
            publish=lambda kind, **k: None, _eye_waiting={}, _eye_live={}, _eye_sessions={},
            _eye_lock=threading.Lock())
        self.assertFalse(hub_module.Hub.eye_cancel(stub, "other-minion", "t"), "another minion's queued turn")
        self.assertFalse(hub_module.Hub.eye_cancel(stub, FIXTURE_ID, "no-such-task"))
        self.assertTrue(hub_module.Hub.eye_cancel(stub, FIXTURE_ID, "t"))
        self.assertEqual(rows["t"]["state"], "cancelled")
        hub_module.Hub._eye_turn(stub, {"id": "t", "minion": FIXTURE_ID}, "شو شايف", None, talk["id"])
        self.assertEqual(made, [], "an engine session was made for a cancelled turn")
        self.assertEqual(rows["t"]["state"], "cancelled")
        self.assertFalse(lock.locked())
        self.assertEqual(stub._eye_live, {})
        self.assertFalse(hub_module.Hub.eye_cancel(stub, FIXTURE_ID, "t"), "a turn already over")

    def test_an_engine_that_breaks_ends_the_task_failed_and_writes_nothing(self):
        updates, *_, talks, tid = self.run_turn([{"kind": "partial", "text": "شا"}],
                                                 fail=bridge.BridgeError("boom"))
        self.assertEqual(updates[-1]["state"], "failed")
        self.assertFalse(self.kept, "a broken engine was kept for the next question")
        self.assertEqual(talks.get(FIXTURE_ID, tid)["notes"], [])


class UserFinishedSpeaking(unittest.TestCase):
    """The live conversation: ear.Endpoint says once when the user has said something and gone quiet --
    not on a cough, not never in a room with a fan in it."""

    RATE = 16_000

    def blocks(self, endpoint, loudness, seconds):
        import numpy as np
        step = 0.02                                   # 20 ms blocks, near what the sound card hands over
        block = np.full(int(self.RATE * step), loudness, dtype="float32")
        return [endpoint.feed(block) for _ in range(round(seconds / step))]

    def endpoint(self):
        return hub_module.ear.Endpoint(self.RATE, gate=0.005, quiet=0.9, least=0.3)

    def test_speech_then_quiet_ends_it_once_and_it_is_ready_for_the_next(self):
        e = self.endpoint()
        self.assertFalse(any(self.blocks(e, 0.0001, 0.5)), "quiet before the user spoke ended something")
        self.assertFalse(any(self.blocks(e, 0.08, 1.0)))
        quiet = self.blocks(e, 0.0001, 2.0)
        self.assertEqual(quiet.count(True), 1)
        self.assertAlmostEqual((quiet.index(True) + 1) * 0.02, 0.9, places=2)
        self.blocks(e, 0.08, 0.6)
        self.assertEqual(self.blocks(e, 0.0001, 1.0).count(True), 1, "the second thing the user said never ended")

    def test_a_cough_is_not_a_question(self):
        e = self.endpoint()
        self.blocks(e, 0.0001, 0.3)
        self.blocks(e, 0.2, 0.1)
        self.assertFalse(any(self.blocks(e, 0.0001, 2.0)))

    def test_a_fan_over_the_gate_does_not_hold_the_turn_open(self):
        e = self.endpoint()
        self.blocks(e, 0.012, 0.5)                    # the room itself is over the silence gate
        self.blocks(e, 0.08, 1.0)
        self.assertEqual(self.blocks(e, 0.012, 1.5).count(True), 1)


class TheEyeVoice(unittest.TestCase):
    """The eye listens with the
    panel's own ear and hands the words back as text -- never into the minion's chat -- and says its
    answer sentence by sentence, with nothing said twice, LOOK never said, and silence on ending."""

    def ear(self, heard="شو هاد الزر", fails=None):
        from unittest import mock
        calls = []
        start = mock.patch.object(hub_module.ear, "start_listening",
                                  side_effect=fails or (lambda: calls.append("start")))
        stop = mock.patch.object(hub_module.ear, "stop_listening", side_effect=lambda: calls.append("stop") or heard)
        for p in (start, stop):
            p.start()
            self.addCleanup(p.stop)
        return calls

    def stub(self, **more):
        return SimpleNamespace(**{"minions": {FIXTURE_ID: SimpleNamespace(name="sample11c17d")}, "hearing": None,
                                  "_eye_hearing": None, "_mic": lambda v: None, "_tongue": lambda _id: {}, **more})

    def test_the_eye_hears_and_hands_the_words_back_not_to_the_chat(self):
        calls = self.ear()
        stub = self.stub(set_flags=lambda *a, **k: None)
        hub_module.Hub.eye_listen(stub, FIXTURE_ID)
        self.assertEqual((stub.hearing, stub._eye_hearing), (FIXTURE_ID, FIXTURE_ID))
        hub_module.Hub.heard(stub)                  # the panel's does not take the eye's words
        hub_module.Hub.drop(stub)                   # nor throw them away
        self.assertEqual(stub.hearing, FIXTURE_ID)
        self.assertEqual(hub_module.Hub.eye_listened(stub, FIXTURE_ID), "شو هاد الزر")
        self.assertEqual((stub.hearing, stub._eye_hearing, calls), (None, None, ["start", "stop"]))
        self.assertEqual(hub_module.Hub.eye_listened(stub, FIXTURE_ID), "", "closed twice")

    def test_dropped_words_are_read_and_not_kept(self):
        calls = self.ear()
        stub = self.stub()
        hub_module.Hub.eye_listen(stub, FIXTURE_ID)
        self.assertEqual(hub_module.Hub.eye_listened(stub, FIXTURE_ID, keep=False), "")
        self.assertEqual(calls, ["start", "stop"], "the recording was left for the next one to open on")

    def test_one_microphone(self):
        calls = self.ear()
        busy = self.stub(hearing="other")
        with self.assertRaises(ValueError):
            hub_module.Hub.eye_listen(busy, FIXTURE_ID)
        self.assertEqual((busy.hearing, calls), ("other", []))
        from ear import EarUnavailable
        self.ear(fails=EarUnavailable("ما في مايك"))
        broken = self.stub()
        with self.assertRaisesRegex(ValueError, "ما في مايك"):
            hub_module.Hub.eye_listen(broken, FIXTURE_ID)
        self.assertIsNone(broken.hearing, "a microphone that did not open is held")

    def test_while_the_user_speaks_the_eye_hears_their_loudness_and_words_and_the_panel_does_not(self):
        # Events of the eye's own:
        # `mic` and `saying` would move the panel's ball and fill the panel's box instead.
        self.ear()
        sent = []
        stub = self.stub(publish=lambda kind, **data: sent.append((kind, data)))
        hub_module.Hub.eye_listen(stub, FIXTURE_ID)
        hub_module.ear.EAR.on_level(0.41234)
        hub_module.ear.EAR.on_partial("شو هاد")
        owner = hub_module.seat_of(FIXTURE_ID)[0]
        self.assertEqual(sent, [("eye-mic", {"minion": owner, "value": 0.412}),
                                ("eye-saying", {"minion": owner, "text": "شو هاد"})])

    def test_the_eyes_voice_says_when_it_speaks_and_the_panels_does_not(self):
        sent, flags = [], []
        hub = SimpleNamespace(publish=lambda kind, **data: sent.append((kind, data)),
                              set_flags=lambda _id, **f: flags.append(f))
        for anywhere in (True, False):
            voice = hub_module.Hub._Voice.__new__(hub_module.Hub._Voice)
            voice.hub, voice.minion_id, voice.anywhere = hub, FIXTURE_ID, anywhere
            voice.talk, voice.task = "fictional-talk", "fictional-task"
            voice._speaking(True)
            voice._speaking(False)
        owner = hub_module.seat_of(FIXTURE_ID)[0]
        self.assertEqual(sent, [("eye-voice", {"minion": owner, "talk": "fictional-talk", "task": "fictional-task", "speaking": True}),
                                ("eye-voice", {"minion": owner, "talk": "fictional-talk", "task": "fictional-task", "speaking": False})])
        self.assertEqual(flags, [{"speaking": True}, {"speaking": False}] * 2, "the flag is the panel's as before")

    def speak(self, events, *, voice_on=True, stopped_at_end=False, stamp=None):
        import threading
        from unittest import mock
        cancel = threading.Event()

        class Voice:
            backend = None

            def __init__(self):
                self.said, self.ended = [], False

            def add(self, piece):
                self.said.append(piece)
                self.thread = "running"             # a real voice starts its thread on the first piece

            def end(self):
                self.ended = True

        voice = Voice()
        voice.updates = []
        made = []
        patch = mock.patch.object(hub_module.Hub, "_eye_voice",
                                  lambda hub, m, t, task=None: made.append(t) or setattr(voice, "task", task) or voice)
        patch.start()
        self.addCleanup(patch.stop)

        def pieces(text, backend, complete):     # sentences; the last one held until the block is whole
            cut = [s.strip() + "." for s in text.split(".") if s.strip()]
            return cut if complete else cut[:-1]

        class Session:
            session_id = "s"

            def stream(self, *a, **k):
                yield from events
                if stopped_at_end:
                    cancel.set()                    # stopped once it had begun to be said

        self.Voice = Voice
        stub = SimpleNamespace(voice_on=voice_on, tasks=SimpleNamespace(update=lambda _t, **k: voice.updates.append(k)),
                               _speakable_pieces=pieces, spend=lambda *a: None, limits={}, publish=lambda *a, **k: None,
                               _eye_lock=threading.Lock())
        was = hub_module.EYE_LIVE_EVERY
        hub_module.EYE_LIVE_EVERY = 0
        try:
            hub_module.Hub._eye_stream(stub, Session(), "t", FIXTURE_ID, "q", "n", (), cancel, talk_id="e1", stamp=stamp)
        finally:
            hub_module.EYE_LIVE_EVERY = was
        self.stub = stub
        return voice, made

    def test_a_switched_source_is_told_with_the_old_pictures_age(self):
        # The user chose another window since the last picture -- the minion is told the old
        # picture is of something else; with no picture yet there is nothing to tell
        said = eye.with_last_look("وهلق؟", 100.0, 220.0, switched=True)
        self.assertIn(eye.SWITCHED, said)
        self.assertTrue(said.startswith("وهلق؟"))
        self.assertNotIn(eye.SWITCHED, eye.with_last_look("وهلق؟", 100.0, 220.0))
        self.assertEqual(eye.with_last_look("وهلق؟", None, 220.0, switched=True), "وهلق؟")

    def test_the_eyes_rules_take_nothing_from_the_turn(self):
        # The eye's note is made from the minion alone -- their words, the screen's picture and its text
        # reach the engine as the message, never as its rules, and the tools are the minion's own.
        import inspect
        self.assertEqual(list(inspect.signature(hub_module.Hub._eye_note).parameters), ["self", "minion_id"])
        stream = inspect.getsource(hub_module.Hub._eye_stream)
        self.assertIn("session.stream(prompt, note, [], cancel=cancel, pictures=pictures)", stream,
                      "the picture or their words found another way into the turn")

    def test_the_marks_line_is_never_said_and_the_first_sentence_is_timed(self):
        # The voice says the words, not the marks after them; and when the first
        # sentence went to the voice is one more step in the turn's numbers
        steps = []
        voice, _ = self.speak([{"kind": "partial", "text": "من هون. [[MA"},
                               {"kind": "text", "text": 'من هون. وبعدين هون. [[MARKS]] [{"type": "point", "x": 0.5, "y": 0.5}]'}],
                              stamp=steps.append)
        self.assertEqual(voice.said, ["من هون.", "وبعدين هون."])
        self.assertIn("first_sentence", steps)
        self.assertEqual(self.stub._eye_said["e1"][1], "من هون. وبعدين هون.", "«عيد» would say the marks")

    def test_an_older_answer_finishing_late_is_not_the_one_said_again(self):
        """The lock kept whole, but not NEWEST -- a pass that began first and
        ended last wrote over the newer answer. Each pass has its place in line; and a conversation that
        ends takes its entry with it."""
        import threading
        from unittest import mock

        class Voice:
            backend, thread = None, None

            def add(self, piece):
                self.thread = "running"

            def end(self):
                pass

        class Session:
            session_id = "s"

            def __init__(self, text, gate=None):
                self.text, self.gate = text, gate

            def stream(self, *a, **k):
                if self.gate is not None:
                    self.gate.wait(5)
                yield {"kind": "text", "text": self.text}

        stub = SimpleNamespace(voice_on=True, tasks=SimpleNamespace(update=lambda *a, **k: None),
                               _speakable_pieces=lambda text, backend, complete: [text], spend=lambda *a: None,
                               limits={}, publish=lambda *a, **k: None, _eye_lock=threading.Lock())
        gate = threading.Event()
        with mock.patch.object(hub_module.Hub, "_eye_voice", lambda hub, m, t, task=None: Voice()):
            older = threading.Thread(target=hub_module.Hub._eye_stream, args=(
                stub, Session("القديم.", gate), "t1", FIXTURE_ID, "q", "n", (), threading.Event()), kwargs={"talk_id": "e1"})
            older.start()
            for _ in range(100):                    # the older pass has taken its place in line
                if getattr(stub, "_eye_generation", 0) >= 1:
                    break
                threading.Event().wait(0.01)
            hub_module.Hub._eye_stream(stub, Session("الجديد."), "t2", FIXTURE_ID, "q", "n", (), threading.Event(),
                                       talk_id="e1")
            gate.set()
            older.join(5)
        self.assertEqual(stub._eye_said["e1"][1], "الجديد.", "the older answer, finishing late, took the newer one's place")
        stub.__dict__.update(_eye_live={}, _eye_sessions={}, _eye_forget=lambda *a, **k: None)
        hub_module.Hub._eye_end(stub, [{"id": "e1", "session": None}])
        self.assertNotIn("e1", stub._eye_said)

    def test_said_again_on_repeat_once_it_is_over_with_nothing_thought(self):
        # after the answer: the last answer of this conversation, said again by the
        # voice -- the whole of it, live (the user may talk over it), and a task of its own to wait on.
        from unittest import mock
        self.speak([{"kind": "text", "text": "أول جملة. تاني جملة."}])
        stub = self.stub
        self.assertEqual(stub._eye_said["e1"][1], "أول جملة. تاني جملة.")
        again = self.Voice()
        with mock.patch.object(hub_module.Hub, "_eye_voice", lambda hub, m, t, task=None: setattr(again, "task", task) or again):
            task = hub_module.Hub.eye_again(stub, FIXTURE_ID, "e1", "عيد")
        self.assertTrue(task and task.startswith("again-"))
        self.assertEqual((again.said, again.task, again.live, again.ended), (["أول جملة.", "تاني جملة."], task, True, True))
        # Anything but the command goes to the minion as before; so does in another conversation,
        # or with the voice off.
        self.assertIsNone(hub_module.Hub.eye_again(stub, FIXTURE_ID, "e1", "شو يعني هاد الرقم"))
        self.assertIsNone(hub_module.Hub.eye_again(stub, FIXTURE_ID, "e2", "عيد"))
        stub.voice_on = False
        self.assertIsNone(hub_module.Hub.eye_again(stub, FIXTURE_ID, "e1", "عيد"))

    def test_slow_to_choose_the_minion_says_so(self):
        # Slow to choose: one fixed line, by the voice, live, with a
        # task of its own -- nothing to the minion. Voice off or no conversation: nothing said.
        from unittest import mock
        import i18n
        self.speak([{"kind": "text", "text": "تمام."}])
        stub = self.stub
        said = self.Voice()
        with mock.patch.object(hub_module.Hub, "_eye_voice", lambda hub, m, t, task=None: setattr(said, "task", task) or said):
            task = hub_module.Hub.eye_remind(stub, FIXTURE_ID, "e1")
        self.assertTrue(task and task.startswith("remind-"))
        self.assertEqual(" ".join(said.said), i18n.t("eye.remind-choose"))
        self.assertEqual((said.live, said.ended), (True, True))
        self.assertIsNone(hub_module.Hub.eye_remind(stub, FIXTURE_ID, ""))
        stub.voice_on = False
        self.assertIsNone(hub_module.Hub.eye_remind(stub, FIXTURE_ID, "e1"))

    def test_a_stopped_answer_is_not_kept_to_be_said_again(self):
        voice, _ = self.speak([{"kind": "text", "text": "جواب."}], stopped_at_end=True)
        self.assertEqual(voice.said, ["جواب."])
        self.assertNotIn("e1", getattr(self.stub, "_eye_said", {}))

    def test_the_answer_is_said_as_it_is_written_once(self):
        voice, made = self.speak([{"kind": "partial", "text": "أول جملة. تا"}, {"kind": "partial", "text": "ني جملة. تالت"},
                                  {"kind": "text", "text": "أول جملة. تاني جملة. تالت جملة."}])
        self.assertEqual(voice.said, ["أول جملة.", "تاني جملة.", "تالت جملة."])
        self.assertTrue(voice.ended)
        self.assertEqual(made, ["e1"])

    def test_look_is_never_said_and_a_silent_panel_says_nothing(self):
        voice, made = self.speak([{"kind": "partial", "text": "[[LO"}, {"kind": "text", "text": eye.LOOK}])
        self.assertEqual((voice.said, made), ([], []))
        voice, made = self.speak([{"kind": "text", "text": "جواب."}], voice_on=False)
        self.assertEqual((voice.said, made), ([], []))

    def test_the_task_says_a_voice_is_saying_it_once_and_only_when_one_is(self):
        # The live conversation: the shell waits for the voice before the microphone opens again,
        # so it must know there is one -- before the answer is whole, and only for a voice that runs.
        voice, _ = self.speak([{"kind": "partial", "text": "أول جملة. تا"}, {"kind": "text", "text": "أول جملة. تاني."}])
        self.assertEqual([u for u in voice.updates if "voice" in u], [{"voice": True}])
        self.assertEqual(voice.task, "t")
        voice, _ = self.speak([{"kind": "text", "text": "جواب."}], voice_on=False)
        self.assertEqual([u for u in voice.updates if "voice" in u], [])

    def test_the_eyes_voice_says_when_it_is_over_and_the_panels_does_not(self):
        sent = []
        hub = SimpleNamespace(publish=lambda kind, **data: sent.append((kind, data)), set_flags=lambda *a, **k: None,
                              _silence=lambda: None, _voice_for=None)
        for anywhere in (True, False):
            voice = hub_module.Hub._Voice(hub, None, FIXTURE_ID)
            voice.anywhere, voice.task = anywhere, "t9"
            voice.pieces.put(None)
            voice._run()
        owner = hub_module.seat_of(FIXTURE_ID)[0]
        self.assertEqual([s for s in sent if s[0] == "eye-voice-over"],
                         [("eye-voice-over", {"minion": owner, "task": "t9"})])

    def test_the_user_stops_talking_and_the_eye_is_told_only_when_words_came_of_it(self):
        self.ear()
        sent = []
        stub = self.stub(publish=lambda kind, **data: sent.append((kind, data)))
        hub_module.Hub.eye_listen(stub, FIXTURE_ID)
        quiet = hub_module.ear.EAR.on_quiet
        quiet()                                     # a cough, then quiet: nothing was said
        hub_module.ear.EAR.on_partial("شو هاد")
        quiet()
        owner = hub_module.seat_of(FIXTURE_ID)[0]
        self.assertEqual([s for s in sent if s[0] == "eye-quiet"], [("eye-quiet", {"minion": owner})])
        hub_module.Hub.eye_listened(stub, FIXTURE_ID)
        self.assertIsNone(hub_module.ear.EAR.on_quiet, "the panel's own microphone would send on a quiet")
        quiet()
        self.assertEqual(len([s for s in sent if s[0] == "eye-quiet"]), 1, "a closed microphone still told")

    def test_the_eyes_own_microphone_left_open_is_closed_and_opened_again(self):
        # The user typed while it listened, then pressed the microphone and was told it was
        # on -- open on the panel, listening for nobody. The panel's own microphone still refuses.
        calls = self.ear()
        stub = self.stub(hearing=FIXTURE_ID, _eye_hearing=FIXTURE_ID)
        hub_module.Hub.eye_listen(stub, FIXTURE_ID)
        self.assertEqual(calls, ["stop", "start"])
        self.assertEqual((stub.hearing, stub._eye_hearing), (FIXTURE_ID, FIXTURE_ID))
        hub_module.Hub.eye_listened(stub, FIXTURE_ID, keep=False)

    def test_words_that_stop_coming_end_what_the_user_said_once(self):
        # The loudness never hears the room quiet.
        import threading
        from unittest import mock
        self.ear()
        quiet = threading.Event()
        sent = []

        def publish(kind, **data):
            sent.append(kind)
            if kind == "eye-quiet":
                quiet.set()
        stub = self.stub(publish=publish)
        with mock.patch.object(hub_module, "EYE_WORDS_QUIET", 0.05), \
                mock.patch.object(hub_module, "EYE_WORDS_QUIET_HANGING", 0.05):
            hub_module.Hub.eye_listen(stub, FIXTURE_ID)
            hub_module.ear.EAR.on_partial("شو")
            hub_module.ear.EAR.on_partial("شو الاخبار")
            self.assertTrue(quiet.wait(2), "no new word, and nothing sent it")
            hub_module.ear.EAR.on_quiet()           # the loudness, late: not a second send
            time.sleep(0.15)
        self.assertEqual(sent.count("eye-quiet"), 1)
        hub_module.Hub.eye_listened(stub, FIXTURE_ID)
        line = json.loads(hub_module.EYE_EAR_LOG.read_text(encoding="utf-8").splitlines()[-1])
        self.assertEqual((line["ended"], line["words"]), ("words", True))
        self.assertNotIn("شو", json.dumps(line, ensure_ascii=False), "their words are not kept")

    def test_cancelled_word_callback_cannot_end_newer_words(self):
        from unittest import mock
        timers = []

        class Timer:
            def __init__(self, wait, fn, args=()):
                self.fn, self.args = fn, args
                timers.append(self)

            def start(self):
                pass

            def cancel(self):
                pass  # Callback already dispatched: cancel deliberately does not prevent it.

        self.ear()
        sent = []
        stub = self.stub(publish=lambda kind, **data: sent.append(kind))
        with mock.patch.object(hub_module.threading, "Timer", Timer):
            hub_module.Hub.eye_listen(stub, FIXTURE_ID)
            hub_module.ear.EAR.on_partial("شو")
            hub_module.ear.EAR.on_partial("شو الاخبار")
            timers[0].fn(*timers[0].args)
            self.assertNotIn("eye-quiet", sent)
            timers[1].fn(*timers[1].args)
            hub_module.ear.EAR.on_quiet()
            self.assertEqual(sent.count("eye-quiet"), 1)
            hub_module.Hub.eye_listened(stub, FIXTURE_ID)

    def test_a_closed_microphone_stops_waiting_for_words(self):
        from unittest import mock
        self.ear()
        sent = []
        stub = self.stub(publish=lambda kind, **data: sent.append(kind))
        with mock.patch.object(hub_module, "EYE_WORDS_QUIET", 0.05):
            hub_module.Hub.eye_listen(stub, FIXTURE_ID)
            hub_module.ear.EAR.on_partial("شو الاخبار")
            hub_module.Hub.eye_listened(stub, FIXTURE_ID, keep=False)
            time.sleep(0.15)
        self.assertNotIn("eye-quiet", sent)

    def test_the_user_talks_over_the_eye_and_its_voice_stops(self):
        import threading
        from unittest import mock
        self.ear()
        mine = SimpleNamespace(stopped=False, minion_id=FIXTURE_ID)
        other = SimpleNamespace(stopped=False, minion_id="someone-else")
        stub = self.stub(_eye_voices={"e1": mine, "e2": other}, _eye_lock=threading.Lock(), _voice_for=FIXTURE_ID,
                         _voice_now=mine)
        with mock.patch.object(hub_module.player, "stop") as stop:
            hub_module.Hub.eye_listen(stub, FIXTURE_ID)
        self.assertEqual((mine.stopped, other.stopped), (True, False))
        stop.assert_called_once()
        hub_module.Hub.eye_listened(stub, FIXTURE_ID)

    def test_the_eye_thinks_at_their_level_and_the_minion_keeps_its_own(self):
        # Direct unless the user chose; medium; deep -- on both engines, on the
        # command line, and the minion's own level untouched.
        from unittest import mock
        import model_choices
        stub = SimpleNamespace(_levels=lambda driver, model: list(model_choices.EFFORTS))
        for driver, flag in (("claude", "--effort"), ("codex", "model_reasoning_effort")):
            for asked, word, effort in (("", "direct", "low"), ("medium", "medium", "medium"),
                                        ("deep", "deep", "high"), ("nonsense", "direct", "low")):
                minion = bridge.Minion(id=FIXTURE_ID, name="sample11c17d", emoji="", field="", cwd="", voice="",
                                       driver=driver if driver != "claude" else "", efforts={driver: "xhigh"})
                eye_one, used = hub_module.Hub._eye_minion(stub, minion, asked)
                self.assertEqual((used, eye_one.effort), (word, effort))
                self.assertEqual(minion.effort, "xhigh", "the minion's own level was changed")
                session = hub_module.Hub._eye_session(stub, eye_one)
                cmd = " ".join(session.driver.command(session, "q", "n", []))
                self.assertIn(flag, cmd)
                self.assertIn(effort, cmd)

    def test_the_eye_refuses_effort_not_offered_by_the_model(self):
        minion = bridge.Minion(id=FIXTURE_ID, name="fixture", emoji="", field="", cwd="", voice="",
                               efforts={"claude": "medium"})
        stub = SimpleNamespace(_levels=lambda driver, model: ["low", "medium"])
        eye_one, used = hub_module.Hub._eye_minion(stub, minion, "deep")
        self.assertIs(eye_one, minion)
        self.assertEqual(used, "own")
        self.assertEqual(minion.effort, "medium")

    def test_ending_the_conversation_silences_it(self):
        import threading
        from unittest import mock
        voice = SimpleNamespace(stopped=False, minion_id=FIXTURE_ID, task="t1")
        stub = SimpleNamespace(_eye_voices={"e1": voice, "e2": SimpleNamespace(stopped=False, minion_id="x", task="t9")},
                               _eye_lock=threading.Lock(), _voice_for=FIXTURE_ID, _voice_now=voice)
        with mock.patch.object(hub_module.player, "stop") as stop:
            hub_module.Hub._eye_hush(stub, ["e1"])
        self.assertTrue(voice.stopped)
        stop.assert_called_once()
        self.assertEqual(list(stub._eye_voices), ["e2"], "another conversation's voice was touched")

    def test_a_late_cancel_does_not_silence_the_newer_answer(self):
        """Cancel A takes the turn under the lock, then hushes --
        maybe by then the voice of B, a newer question in the same conversation. A cancel now names its turn;
        and the speaker is cut only when the voice being hushed is the one playing."""
        import threading
        from unittest import mock
        newer = SimpleNamespace(stopped=False, minion_id=FIXTURE_ID, task="t2")
        stub = SimpleNamespace(_eye_voices={"e1": newer}, _eye_lock=threading.Lock(),
                               _voice_for=FIXTURE_ID, _voice_now=newer)
        with mock.patch.object(hub_module.player, "stop") as stop:
            hub_module.Hub._eye_hush(stub, ["e1"], {"t1"})
        self.assertFalse(newer.stopped, "the old cancel silenced the newer answer")
        stop.assert_not_called()
        self.assertIs(stub._eye_voices["e1"], newer)
        with mock.patch.object(hub_module.player, "stop") as stop:
            hub_module.Hub._eye_hush(stub, ["e1"], {"t2"})
        self.assertTrue(newer.stopped)
        stop.assert_called_once()

    def test_a_voice_hushed_before_it_plays_does_not_cut_what_is_playing(self):
        import threading
        from unittest import mock
        waiting = SimpleNamespace(stopped=False, minion_id=FIXTURE_ID, task="t1")
        playing = SimpleNamespace(stopped=False, minion_id=FIXTURE_ID, task="t7")
        stub = SimpleNamespace(_eye_voices={"e1": waiting}, _eye_lock=threading.Lock(),
                               _voice_for=FIXTURE_ID, _voice_now=playing)
        with mock.patch.object(hub_module.player, "stop") as stop:
            hub_module.Hub._eye_hush(stub, ["e1"])
        self.assertTrue(waiting.stopped)
        stop.assert_not_called()

    def test_eye_cancel_hushes_only_its_own_turn(self):
        import threading
        from unittest import mock
        hushed = []
        session = SimpleNamespace(stop=lambda: True, session_id=SID)
        one = {"minion": FIXTURE_ID, "talk": "e1", "cancel": threading.Event(), "session": session}
        stub = SimpleNamespace(_eye_live={"t1": one}, _eye_waiting={}, _eye_lock=threading.Lock(),
                               tasks=SimpleNamespace(update=lambda *a, **k: None, get=lambda t: None))
        with mock.patch.object(hub_module.Hub, "_eye_hush", lambda hub, talks, tasks=None: hushed.append((talks, tasks))):
            self.assertTrue(hub_module.Hub.eye_cancel(stub, FIXTURE_ID, "t1"))
        self.assertEqual(hushed, [(["e1"], {"t1"})])
        self.assertTrue(one["cancel"].is_set())

    def test_a_cancel_twice_or_after_the_end_does_nothing_more(self):
        """A cancel is idempotent and bound to its task. The bubble sends one on every end it
        sees -- its own wait running out included (eye.js follow → failed → dropTurn) -- so a second, or
        one for a turn already over, must be a no: nothing restarted, nothing of another task touched."""
        import threading
        from unittest import mock
        stops, updates = [], []
        session = SimpleNamespace(stop=lambda: stops.append(1) or True, session_id=SID)
        one = {"minion": FIXTURE_ID, "talk": "e1", "cancel": threading.Event(), "session": session}
        rows = {"t1": {"id": "t1", "minion": FIXTURE_ID, "state": "running"},
                "t9": {"id": "t9", "minion": FIXTURE_ID, "state": "completed"}}
        stub = SimpleNamespace(_eye_live={"t1": one}, _eye_waiting={}, _eye_lock=threading.Lock(),
                               tasks=SimpleNamespace(update=lambda tid, **k: updates.append(tid), get=rows.get))
        with mock.patch.object(hub_module.Hub, "_eye_hush", lambda *a, **k: None):
            self.assertTrue(hub_module.Hub.eye_cancel(stub, FIXTURE_ID, "t1"))
            stub._eye_live.pop("t1")                # the turn's own end takes it out of the live list
            self.assertFalse(hub_module.Hub.eye_cancel(stub, FIXTURE_ID, "t1"), "a second cancel did something")
            self.assertFalse(hub_module.Hub.eye_cancel(stub, FIXTURE_ID, "t9"), "an answered turn was cancelled")
            self.assertFalse(hub_module.Hub.eye_cancel(stub, "someone-else", "t1"))
            self.assertFalse(hub_module.Hub.eye_cancel(stub, FIXTURE_ID, ""))
        self.assertEqual((len(stops), updates), (1, ["t1"]))


class ScreenChanges(unittest.TestCase):
    """A user who opens another program after the first picture must not be answered from the old
    one. The minion is told the screen changes, and how old its picture is."""

    def test_the_note_says_an_old_picture_is_the_screen_as_it_was(self):
        self.assertIn("changes while you talk", eye.LOOK_NOTE)
        self.assertIn("now", eye.LOOK_NOTE)

    def test_their_words_carry_the_age_of_the_last_picture(self):
        said = eye.with_last_look("شو فاتح هلق؟", 1000.0, 1000.0 + 185)
        self.assertTrue(said.startswith("شو فاتح هلق؟"))
        self.assertIn("3 min old", said)

    def test_no_picture_yet_leaves_their_words_alone(self):
        self.assertEqual(eye.with_last_look("مرحبا", None, 5.0), "مرحبا")


if __name__ == "__main__":
    unittest.main()
