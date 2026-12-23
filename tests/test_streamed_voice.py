"""The voice starting on a reply that is still being written.

The promise is narrow and this pins it: the pieces said while the reply
arrives, plus the ones said when it is finished, are exactly the pieces the
whole reply would have been cut into. Nothing said twice, nothing left out,
nothing cut differently -- only earlier.

Nothing here synthesizes, plays, or starts a CLI.

Run with: python -m unittest tests.test_streamed_voice
"""
from __future__ import annotations

import random
import sys
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import hub as hub_module                                        # noqa: E402
from drivers import claude_code                                 # noqa: E402
from tts import engine as tts_engine                            # noqa: E402
from tts.text import into_chunks, to_speech                     # noqa: E402

Hub = hub_module.Hub

REPLIES = [
    "تمام. الأوسبيلدونغ تدريب مهني بيجمع بين الشغل بالشركة والمدرسة المهنية، "
    "ومدته عادة سنتين لتلات سنين. أما الجامعة فهي دراسة أكاديمية نظرية أكتر. "
    "والفرق الأهم إنو بالأوسبيلدونغ بتقبض راتب من أول شهر؟ أيوه، راتب تدريب.",
    "## الخلاصة\n\n- أول شي: الطلب بيروح للشركة مباشرة.\n- تاني شي: بدك سي‑ڤي ونشرايبن.\n"
    "- تالت شي: المقابلة، وأحياناً يوم تجربة.\n\nوبعدها العقد.",
    "شغّل هالأمر:\n\n```bash\npython -m unittest discover\n```\n\nإذا طلع OK، كلشي تمام. "
    "وإذا لا، ابعتلي الناتج.",
    "| البند | القيمة |\n|---|---|\n| السعر | 10 |\n\nهاد الجدول فيه الأسعار. شوفه وقلّي رأيك.",
    "جواب قصير.",
    "أول جملة طويلة شوي، فيها فاصلة، وفيها كلام كتير لحتى تتجاوز حد القطعة الأولى بكتير. "
    "تاني جملة. تالت جملة أطول من اللي قبلها بشوي، ومعها فاصلة كمان. رابع جملة! "
    "خامس جملة؟ سادس جملة وآخر وحدة.",
    ("جملة عادية بطول معقول. " * 60).strip(),   # past to_speech's cap
]


def pieces_while_arriving(hub, raw: str, backend, rng: random.Random) -> list[str]:
    """What the turn hands the voice, fed `raw` in random-sized deltas."""
    said: list[str] = []
    arriving, handed = "", 0
    at = 0
    while at < len(raw):
        step = rng.randint(1, 12)
        arriving += raw[at:at + step]
        at += step
        ready = hub._speakable_pieces(arriving, backend, complete=False)
        said += ready[handed:]
        handed = max(handed, len(ready))
    said += hub._speakable_pieces(raw, backend, complete=True)[handed:]
    return said


class SameCutTest(unittest.TestCase):

    def test_streamed_pieces_are_the_whole_replys_pieces(self) -> None:
        cap = tts_engine.options()["max_chars"]
        for name in ("google", "gemini", "other"):
            backend = SimpleNamespace(name=name)
            for reply in REPLIES:
                whole = into_chunks(to_speech(reply, max_chars=cap),
                                    **tts_engine.chunking_for(backend))
                for seed in range(25):
                    with self.subTest(backend=name, reply=reply[:20], seed=seed):
                        got = pieces_while_arriving(Hub, reply, backend, random.Random(seed))
                        self.assertEqual(got, whole)

    def test_half_a_sentence_is_never_handed_out(self) -> None:
        backend = SimpleNamespace(name="google")
        self.assertEqual(Hub._speakable_pieces("أول جملة لسا ما خلصت", backend,
                                               complete=False), [])


class DriverPartialTest(unittest.TestCase):

    def test_text_deltas_become_partials_and_nothing_else_does(self) -> None:
        session = SimpleNamespace(started=True)
        def out(event):
            return list(claude_code.DRIVER.translate(event, session))
        delta = {"type": "stream_event",
                 "event": {"type": "content_block_delta",
                           "delta": {"type": "text_delta", "text": "مرحبا"}}}
        self.assertEqual(out(delta), [{"kind": "partial", "text": "مرحبا"}])
        thinking = {"type": "stream_event",
                    "event": {"delta": {"type": "thinking_delta", "thinking": "x"}}}
        self.assertEqual(out(thinking), [])
        sub = {**delta, "parent_tool_use_id": "toolu_1"}
        self.assertEqual(out(sub), [])


class VoiceOrderTest(unittest.TestCase):
    """_Voice says every piece once, in order, and stays stopped once stopped."""

    def make(self):
        hub = SimpleNamespace(voice_on=True, turn=None, _reading=None, _voice_for=None,
                              _cancel=threading.Event(), _read_cancel=threading.Event(),
                              states=[], watching=None, published=[])
        hub._on_screen = lambda m: True
        hub.turn_of = lambda _m: None
        hub._synthesize = lambda backend, piece, minion_id="": SimpleNamespace(
            pcm=b"", rate=24000, seconds=0.0, backend="fake", voice="v", text=piece)
        hub.set_state = lambda state, *a, **k: hub.states.append(state)
        # What the voice changes now is one fact, not the minion's whole state.
        hub.set_flags = lambda _m, **facts: hub.states.append(
            "speaking" if facts.get("speaking") else "quiet")
        hub.publish = lambda kind, **k: hub.published.append(k.get("text")) if kind == "caption" else None
        hub._silence = lambda: None
        hub._level = lambda *a: None
        return hub

    def test_every_piece_once_in_order(self) -> None:
        hub = self.make()
        with mock.patch.object(hub_module.player, "play", return_value=0.0):
            voice = Hub._Voice(hub, SimpleNamespace(name="google"), "m")
            for piece in ["واحد.", "اتنين.", "تلاتة."]:
                voice.add(piece)
            voice.finish()
        self.assertEqual(hub.published, ["واحد.", "اتنين.", "تلاتة."])
        self.assertIsNone(hub._voice_for)

    def test_a_stop_drops_the_rest(self) -> None:
        hub = self.make()
        hub._cancel.set()
        with mock.patch.object(hub_module.player, "play", return_value=0.0):
            voice = Hub._Voice(hub, SimpleNamespace(name="google"), "m")
            voice.add("واحد.")
            voice.finish()
            voice.add("اتنين.")          # after the stop: ignored, and no hang
            voice.finish()
        self.assertEqual(hub.published, [])


    def test_the_voice_puts_down_only_its_own_flag(self) -> None:
        """/the voice says it is speaking and then that it stopped -- and never
        says anything about whether the minion is still working. That is the run's to say."""
        hub = self.make()
        said = threading.Event()
        def play(*a, **k):
            said.set()
            return 0.0
        with mock.patch.object(hub_module.player, "play", side_effect=play):
            voice = Hub._Voice(hub, SimpleNamespace(name="google"), "m")
            voice.add("واحد.")
            self.assertTrue(said.wait(5))
            for _ in range(200):                 # the thread sets it right after play()
                if hub.states[-1:] == ["quiet"]:
                    break
                threading.Event().wait(0.01)
            self.assertEqual(hub.states, ["speaking", "quiet"])
            voice.finish()
        self.assertEqual(hub.states, ["speaking", "quiet", "quiet"])


if __name__ == "__main__":
    unittest.main()
