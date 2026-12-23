"""A conversation that has grown past CONTEXT_GROWTH_CAP is not sent again.

Alpha's had reached ~209k tokens; every turn wrote all of it back into the
cache, and one sentence cost about 9% of the hourly allowance. The size is
read off the CLI's transcript on disk, so asking it costs nothing.

Run with: python -m unittest tests.test_context_cap
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import hub as hub_module                                        # noqa: E402
from bridge import Minion                                       # noqa: E402
from drivers import claude_code                                 # noqa: E402
from tests.lang_fixture import in_arabic  # noqa: E402

setUpModule = in_arabic


def transcript(folder: Path, session_id: str, sizes: list[int]) -> None:
    lines = [json.dumps({"type": "user", "message": {"content": "هلا"}})]
    for size in sizes:
        lines.append(json.dumps({"type": "assistant", "message": {"usage": {
            "input_tokens": 2, "cache_creation_input_tokens": size - 1002,
            "cache_read_input_tokens": 1000, "output_tokens": 30}}}))
    # A failed call is logged with zeros; it says nothing about the size.
    lines.append(json.dumps({"type": "assistant", "message": {"model": "<synthetic>",
                                                              "usage": {"input_tokens": 0}}}))
    (folder / "some-project").mkdir(parents=True, exist_ok=True)
    (folder / "some-project" / f"{session_id}.jsonl").write_text("\n".join(lines), encoding="utf-8")


class ContextTokensTest(unittest.TestCase):

    def test_the_last_real_call_is_the_size(self) -> None:
        root = Path(tempfile.mkdtemp())
        transcript(root, "abc", [30_000, 209_131])
        with mock.patch.object(claude_code, "TRANSCRIPTS", root):
            self.assertEqual(claude_code.context_tokens("abc"), (30_000, 209_131))
            self.assertIsNone(claude_code.context_tokens("missing"))


class CompactTest(unittest.TestCase):
    """At the cap the conversation is compacted, not replaced:
    same conversation, same notebook, and manual mode leaves it to them."""

    def make_hub(self, size, auto=True):
        hub = hub_module.Hub.__new__(hub_module.Hub)
        hub.sessions = {}
        hub.minions = {"alpha": Minion(id="alpha", name="ألفا", emoji="x",
                                         field="x", cwd=".", voice="Kore")}
        hub.published = []
        hub.publish = lambda kind, **k: hub.published.append((kind, k))
        hub.convos = __import__('conversations').Conversations(__import__('pathlib').Path(__import__('tempfile').mkdtemp()))
        hub.convos.new("alpha", "claude", session="old-id")
        hub.auto_compact = lambda: auto
        # Their cap lives in settings.json; a test never reads the machine's.
        hub.compact_cap = lambda: hub_module.CONTEXT_GROWTH_CAP
        # Compacting holds its engine like a turn (the engine limit): the lease state __init__ would make.
        hub._engine_use, hub._installing = __import__('threading').Condition(), set()
        hub._engine_users = {e: 0 for e in hub_module.Hub.PLAN_ENGINES}
        # The turn's note reads the date from outside and the constitution from disk; not a test's business.
        hub._note_for = lambda minion_id: None
        self.sent = []
        def stream(session, prompt, *a, **k):
            self.sent.append(prompt)
            yield {"kind": "compacted", "pre": 150_000, "post": 3_000}
        for target, value in ((claude_code, ("context_tokens", size)),
                              (hub_module.MinionSession, ("stream", stream))):
            patcher = mock.patch.object(target, value[0], return_value=value[1])                 if value[0] == "context_tokens" else mock.patch.object(target, value[0], value[1])
            patcher.start()
            self.addCleanup(patcher.stop)
        return hub

    def fit(self, hub):
        return hub._fit("alpha", hub.session_for("alpha"))

    def test_a_big_conversation_is_compacted_in_place(self) -> None:
        hub = self.make_hub((20_000, 209_131))
        session = self.fit(hub)
        self.assertEqual(self.sent, ["/compact"])
        self.assertEqual(session.session_id, "old-id")
        convo = hub.convos.active("alpha")
        self.assertEqual(convo["compactions"], 1)
        self.assertEqual(convo["session"], "old-id")
        self.assertIn("تقلّصت", convo["notes"][-1]["text"])

    def after_turn(self, hub, question=None):
        """_fit_after as the end of a turn calls it, waited out: it compacts on a thread of its own."""
        import threading
        import types
        locks = {}
        hub.runs = types.SimpleNamespace(worker=lambda m: locks.setdefault(m, threading.Lock()))
        hub.set_state = lambda *a, **k: None
        hub._settle = lambda *a, **k: None
        hub.session_for("alpha").started = True
        hub._fit_after("alpha", types.SimpleNamespace(question=question))
        for thread in threading.enumerate():
            if thread.name == "compact-alpha":
                thread.join(5)
        self.assertNotIn("alpha", hub.__dict__.get("_compacting", ()))
        return locks

    def test_the_turn_that_crosses_the_cap_compacts_right_after_it(self) -> None:
        """107k on the card must not wait for their next message to be compacted."""
        hub = self.make_hub((55_000, 107_000))
        locks = self.after_turn(hub)
        self.assertEqual(self.sent, ["/compact"])
        self.assertEqual(hub.convos.active("alpha")["compactions"], 1)
        self.assertFalse(locks["alpha"].locked(), "the worker is given back")

    def test_under_the_cap_or_asking_them_nothing_happens_after_the_turn(self) -> None:
        self.after_turn(self.make_hub((55_000, 90_000)))
        self.after_turn(self.make_hub((55_000, 107_000)), question={"id": "q"})
        self.after_turn(self.make_hub((55_000, 107_000), auto=False))
        self.assertEqual(self.sent, [])

    def test_manual_mode_leaves_it(self) -> None:
        hub = self.make_hub((20_000, 209_131), auto=False)
        self.assertEqual(self.fit(hub).session_id, "old-id")
        self.assertEqual(self.sent, [])

    def test_an_engine_that_cannot_compact_gets_a_fresh_session_in_the_same_conversation(self) -> None:
        hub = self.make_hub((20_000, 209_131))
        with mock.patch.object(claude_code.DRIVER, "can_compact", False):
            session = self.fit(hub)
        self.assertNotEqual(session.session_id, "old-id")
        self.assertEqual(self.sent, [hub_module.SUMMARY_ASK])       # its own summary, never /compact
        self.assertEqual(len(hub.convos.listing("alpha")), 1)

    def test_a_compaction_ends_on_the_conversation_it_began_on(self) -> None:
        # The end of a compaction must not take whichever conversation is active then. The user
        # moved to a new one while it ran (here: in the middle of the engine's answer), in both ways it ends.
        for native in (True, False):
            with self.subTest(native=native):
                hub = self.make_hub((20_000, 209_131))
                first = hub.convos.active("alpha")["id"]
                moved = []

                def stream(session, prompt, *a, **k):
                    self.sent.append(prompt)
                    moved.append(hub.convos.new("alpha", "claude", session="their-new")["id"])
                    yield ({"kind": "compacted", "pre": 150_000, "post": 3_000} if native
                           else {"kind": "text", "text": "SUMMARY-CANARY " * 20})

                with mock.patch.object(hub_module.MinionSession, "stream", stream), \
                        mock.patch.object(claude_code.DRIVER, "can_compact", native):
                    hub.compact("alpha", hub.session_for("alpha"))
                began, now = hub.convos.get("alpha", first), hub.convos.active("alpha")
                self.assertEqual(now["id"], moved[0])
                self.assertEqual(began["compactions"], 1)
                self.assertEqual(now.get("compactions", 0), 0)
                self.assertEqual(now["session"], "their-new", "their new conversation keeps its own session")
                self.assertNotIn("carried", now)
                self.assertEqual(now["notes"], [], "no line of the compaction in a notebook it never ran in")
                if not native:
                    self.assertIn("SUMMARY-CANARY", began["carried"])

    def test_a_compaction_cannot_start_between_a_moves_check_and_the_move(self) -> None:
        # _held_by_compaction alone leaves a moment between the check and the move. A compaction
        # starting there took the conversation the user was leaving, and the move went on under it. Here one starts
        # exactly then: it waits for the move and takes the conversation the user moved to.
        import threading
        import time
        import types
        hub = self.make_hub((20_000, 209_131))
        first = hub.convos.active("alpha")["id"]
        hub.pending = None
        hub.runs = types.SimpleNamespace(worker=lambda m: threading.Lock(), of=lambda m: None)
        for name in ("set_state", "_settle", "_close_if_asked"):
            setattr(hub, name, lambda *a, **k: None)
        hub._use_engine = lambda m: None
        hub.context_size = lambda m: {}
        took = []
        hub.compact = lambda m, session=None, cid=None: took.append(
            cid or (hub.convos.active(m) or {}).get("id"))
        racer = []
        check = hub._held_by_compaction

        def checked(minion_id):
            held = check(minion_id)
            worker = threading.Lock()
            worker.acquire()
            racer.append(threading.Thread(target=hub._compact_behind, args=(minion_id, worker)))
            racer[0].start()
            time.sleep(0.2)                   # room for it to land between this check and the move
            return held

        hub._held_by_compaction = checked
        got = hub.new_conversation("alpha")
        racer[0].join(5)
        for thread in threading.enumerate():
            if thread.name == "compact-alpha":
                thread.join(5)
        self.assertTrue(got["ok"])
        self.assertNotEqual(got["id"], first)
        self.assertEqual(took, [got["id"]], "it took the conversation the user moved to, after the move")

    def test_moving_is_refused_while_it_compacts(self) -> None:
        import types
        hub = self.make_hub((20_000, 209_131))
        hub.pending = None
        hub.runs = types.SimpleNamespace(of=lambda m: None)
        hub._compacting = {"alpha"}
        for move in (lambda: hub.new_conversation("alpha"),
                     lambda: hub.set_driver("alpha", "codex")):
            got = move()
            self.assertFalse(got["ok"])
            self.assertIn("تُضغط", got["error"])
        self.assertEqual(len(hub.convos.listing("alpha")), 1)

    def summarizing(self, hub, summary="SUMMARY-CANARY"):
        """The fake engine: answers the summary request with text, reports no compaction to /compact."""
        def stream(session, prompt, *a, **k):
            self.sent.append(prompt)
            if prompt == hub_module.SUMMARY_ASK:
                yield {"kind": "text", "text": f"{summary}\n\n[[اقتراح: كمّل]]"}
        patcher = mock.patch.object(hub_module.MinionSession, "stream", stream)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_no_reported_compaction_is_not_called_one(self) -> None:
        """Measured in the lock: "/compact isn't available", and the notebook must not call that compacted."""
        hub = self.make_hub((20_000, 209_131))
        self.summarizing(hub)
        session = self.fit(hub)
        self.assertEqual(self.sent, ["/compact", hub_module.SUMMARY_ASK])
        self.assertNotEqual(session.session_id, "old-id")
        convo = hub.convos.active("alpha")
        self.assertEqual(convo["carried"], "SUMMARY-CANARY")        # suggestion line cut
        self.assertIn("ملخص", convo["notes"][-1]["text"])

    def test_a_locked_session_does_not_try_compact_at_all(self) -> None:
        hub = self.make_hub((20_000, 209_131))
        self.summarizing(hub)
        session = hub.session_for("alpha")
        session._broker_mode = "brokered"
        hub._fit("alpha", session)
        self.assertEqual(self.sent, [hub_module.SUMMARY_ASK])

    def test_the_summary_is_handed_over_once(self) -> None:
        hub = self.make_hub((20_000, 209_131))
        self.summarizing(hub)
        self.fit(hub)
        self.assertEqual(hub.convos.take_carried("alpha"), "SUMMARY-CANARY")
        self.assertIsNone(hub.convos.take_carried("alpha"))

    def test_no_summary_is_said_plainly(self) -> None:
        hub = self.make_hub((20_000, 209_131))
        self.summarizing(hub, summary="")
        self.fit(hub)
        convo = hub.convos.active("alpha")
        self.assertNotIn("carried", convo)
        self.assertIn("فلن يتذكر", convo["notes"][-1]["text"])

    def test_a_small_one_is_kept(self) -> None:
        hub = self.make_hub((45_000, 80_000))
        self.assertEqual(self.fit(hub).session_id, "old-id")
        self.assertEqual(self.sent, [])

    def test_a_new_conversation_is_not_compacted_for_its_own_floor(self) -> None:
        """The first version capped size at 60k, and Alpha starts at 64.6k:
        a new conversation on every turn, and no memory at all."""
        hub = self.make_hub((64_587, 64_587))
        self.assertEqual(self.fit(hub).session_id, "old-id")
        self.assertEqual(self.sent, [])

    def test_an_unknown_size_is_kept(self) -> None:
        hub = self.make_hub(None)
        self.assertEqual(self.fit(hub).session_id, "old-id")

    def test_the_compact_boundary_is_read(self) -> None:
        from types import SimpleNamespace
        event = {"type": "system", "subtype": "compact_boundary",
                 "compact_metadata": {"trigger": "manual", "pre_tokens": 24537, "post_tokens": 542}}
        self.assertEqual(list(claude_code.DRIVER.translate(event, SimpleNamespace(started=True))),
                         [{"kind": "compacted", "pre": 24537, "post": 542}])

    def test_claude_ai_connectors_stay_out_of_panel_sessions(self) -> None:
        """Connectors come back per minion with the Connectors page, not by default."""
        self.assertEqual(claude_code.DRIVER.env().get("ENABLE_CLAUDEAI_MCP_SERVERS"), "false")
        src = (Path(__file__).resolve().parents[1] / "bridge.py").read_text(encoding="utf-8")
        # The three launches used to spell the environment out one by one, and this counted the
        # spellings. Now there is one `_env()` -- which also chooses between the ordinary
        # environment and a brokered session's allow list -- so what is worth asserting is that no
        # launch skips it. Stronger than the old count: it covers the third launch, which the
        # count never did.
        self.assertEqual(src.count("env=self._env()"), src.count("subprocess.Popen("),
                         "every launch takes its environment from one place")

    def test_the_meter_reads_size_and_limit(self) -> None:
        hub = self.make_hub((50_000, 70_000))
        self.assertEqual(hub.context_size("alpha"),
                         {"tokens": 70_000, "limit": 50_000 + hub_module.CONTEXT_GROWTH_CAP,
                          "base": 50_000, "cap": hub_module.CONTEXT_GROWTH_CAP})


class UserCap(unittest.TestCase):
    """The usage card lets them pick where a conversation compacts."""

    def cap_with(self, stored):
        section = {} if stored is None else {"growth_cap": stored}
        with mock.patch.object(hub_module.settings, "section", return_value=section):
            return hub_module.Hub.compact_cap(object())

    def test_the_default_until_the_user_picks(self) -> None:
        self.assertEqual(self.cap_with(None), hub_module.CONTEXT_GROWTH_CAP)

    def test_their_pick_is_used(self) -> None:
        self.assertEqual(self.cap_with(80_000), 80_000)

    def test_a_number_not_offered_falls_back(self) -> None:
        self.assertEqual(self.cap_with(5), hub_module.CONTEXT_GROWTH_CAP)
        self.assertEqual(self.cap_with("80000"), hub_module.CONTEXT_GROWTH_CAP)

    def test_only_an_offered_cap_is_saved(self) -> None:
        with mock.patch.object(hub_module.settings, "remember") as saved:
            self.assertFalse(hub_module.Hub.set_compact_cap(object(), 12_345)["ok"])
            saved.assert_not_called()
            self.assertTrue(hub_module.Hub.set_compact_cap(object(), 150_000)["ok"])
            saved.assert_called_once_with("conversation", "growth_cap", 150_000)


if __name__ == "__main__":
    unittest.main()
