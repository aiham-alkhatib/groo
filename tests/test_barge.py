"""Talking over the eye (barge.py): the voice pauses when the user talks over it, goes on
after a cough or, and stops for a sentence of their -- which then goes to the minion.

What is pinned:
  * the verdict: nothing · backchannel (Arabic spelled any way, English) · stop · the voice's own words
    heard back · a sentence;
  * the gate: the eye's voice coming back through the speakers never fires it, however long it talks;
    them over it does, within a fraction of a second; with headphones a quiet voice of their is enough;
    before it has learnt the room it does not fire over the voice;
  * the listener: what fired the gate is in the clip (the ring), a knock ends with an empty clip, and
    nothing is taken again until it is told to go on;
  * the player: a held voice writes silence and goes on from the same block; a stop lets go of it;
  * the hub: the voice goes on or stops, and a sentence is published BEFORE the voice is hushed.

Pure: no microphone, no speaker, no recogniser, no setting read.

Run with: python -m unittest tests.test_barge
"""
from __future__ import annotations

import sys
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import barge  # noqa: E402

FIXTURE_ID = "fixture-minion"
RATE = barge.RATE
BLOCK = barge.BLOCK


def noise(rms: float, seed: int = 0) -> np.ndarray:
    """One 20 ms block of noise at this loudness."""
    rng = np.random.default_rng(seed)
    block = rng.standard_normal(BLOCK).astype(np.float32)
    return block * (rms / float(np.sqrt(np.mean(np.square(block)))))


class Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def run(gate: Gate, clock: Clock, seconds: float, voice: float, mic: float, seed: int = 0) -> int:
    """Blocks of the voice at `voice` peak and the microphone at `mic` rms. How many times it fired."""
    fired = 0
    for i in range(int(seconds * RATE / BLOCK)):
        clock.now += BLOCK / RATE
        if voice:
            gate.voice(voice * (0.6 + 0.4 * ((i * 7) % 5) / 4))     # a voice's peaks come and go
        fired += gate.feed(noise(mic, seed + i))
    return fired


Gate = barge.Gate


class Verdict(unittest.TestCase):
    def test_nothing_written_is_noise(self):
        self.assertEqual(barge.verdict(""), "noise")
        self.assertEqual(barge.verdict("  ، . "), "noise")

    def test_backchannels_let_the_voice_go_on(self):
        for said in ("ايوا", "أيوه", "آه", "تمام", "تمام تمام", "اي طيب", "إيه", "Yeah", "ok", "got it", "mhm"):
            self.assertEqual(barge.verdict(said), "backchannel", said)

    def test_stop_words_stop_it(self):
        for said in ("وقف", "خلص خلص", "بس", "stop", "اسكت", "ايوا خلص"):
            self.assertEqual(barge.verdict(said), "stop", said)

    def test_its_own_words_heard_back_are_not_theirs(self):
        self.assertEqual(barge.verdict("الملف جاهز", saying="هلق الملف جاهز للتحميل"), "echo")

    def test_a_sentence_is_theirs(self):
        for said in ("لا بدي شي تاني", "طيب شو بالنسبة للمخطط التاني", "wait what about the second plan", "لا"):
            self.assertEqual(barge.verdict(said, saying="هلق الملف جاهز"), "speech", said)

    def test_commands_are_done_by_the_voice(self):
        
        cases = {
            "continue": ("كمل", "كمّل", "يلا كمل لو سمحت", "كفي", "تابع", "go on", "keep going", "ايوا كمل",
                         "كمل من محل ما وقفت"),
            "repeat": ("عيد", "عيدها", "ما فهمت", "ما فهمت عليك عيد", "شو قلت", "مرة تانية", "شو", "say again",
                       "sorry what", "pardon"),
            "repeat_all": ("عيد من الأول", "من البداية", "from the start", "ارجع للأول"),
            "stop": ("وقف", "خلص خلص", "بس", "stop", "اسكت", "ايوا خلص", "لحظة شوي", "hang on"),
        }
        for kind, said in cases.items():
            for one in said:
                self.assertEqual(barge.verdict(one), kind, one)

    def test_the_last_command_said_wins(self):
        self.assertEqual(barge.verdict("وقف لا كمل"), "continue")
        self.assertEqual(barge.verdict("بس كمل"), "continue")
        self.assertEqual(barge.verdict("كمل لا لحظة"), "stop")

    def test_understood_is_not_not_understood(self):
        self.assertEqual(barge.verdict("فهمت"), "backchannel")
        self.assertEqual(barge.verdict("ما فهمت"), "repeat")

    def test_a_sentence_with_a_command_word_in_it_is_theirs(self):
        for said in ("كمل الشغل على المخطط التاني", "عيد حساب الكميات بالطابق التالت", "شو رأيك بالمخطط"):
            self.assertEqual(barge.verdict(said), "speech", said)

    def test_a_long_run_of_its_own_words_is_still_theirs(self):
        # Four words at most can be the speakers; a whole sentence that happens to match is not waved off.
        self.assertEqual(barge.verdict("الملف جاهز هلق للتحميل كمان", saying="هلق الملف جاهز للتحميل كمان"),
                         "speech")


class Hanging(unittest.TestCase):
    def test_a_last_word_that_says_more_is_coming(self):
        for said in ("بدي اسألك عن المخطط و", "المشكلة انو", "بدي يعني", "اااا", "امممم", "the plan and", "so um"):
            self.assertTrue(barge.hangs(said), said)

    def test_a_finished_sentence_does_not_hang(self):
        for said in ("", "شو شايف على الشاشة", "خلص", "what is on the screen"):
            self.assertFalse(barge.hangs(said), said)


class EndpointTest(unittest.TestCase):
    """ear.Endpoint (): a longer quiet, and longer still
    when their words so far end on one that says more is coming."""

    def quiet_until_end(self, endpoint, hanging: bool) -> float:
        for i in range(int(0.5 * RATE / BLOCK)):
            endpoint.feed(noise(0.0005, 500 + i))                 # the room, before the user speaks
        for i in range(int(1.0 * RATE / BLOCK)):
            endpoint.feed(noise(0.1, i))                          # a second of speech
        if hanging:
            endpoint.heard("بدي اسألك عن المخطط و")
        for i in range(int(6 * RATE / BLOCK)):
            if endpoint.feed(noise(0.0005, 900 + i)):
                return (i + 1) * BLOCK / RATE
        return float("inf")

    def test_a_pause_inside_a_sentence_does_not_end_it(self):
        import ear
        took = self.quiet_until_end(ear.Endpoint(RATE, 0.005), hanging=False)
        self.assertGreater(took, 1.0)                             # 0.9 before: shorter than their pauses
        self.assertLess(took, 1.6)

    def test_a_hanging_word_waits_longer(self):
        import ear
        took = self.quiet_until_end(ear.Endpoint(RATE, 0.005), hanging=True)
        self.assertGreater(took, 2.2)
        self.assertLess(took, 3.0)

    def test_the_ear_hands_its_live_words_to_the_endpoint(self):
        import ear
        one = ear.Ear()
        one._endpoint = ear.Endpoint(RATE, 0.005)
        heard = []
        one.on_partial = heard.append
        one._partial("المشكلة انو")
        self.assertTrue(one._endpoint.hanging)
        self.assertEqual(heard, ["المشكلة انو"])


class GateTest(unittest.TestCase):
    def test_its_own_voice_through_speakers_never_fires(self):
        clock = Clock()
        gate = Gate(clock=clock)
        # Loud speakers: the microphone hears the voice at a fifth of its peak, for twenty seconds.
        fired = 0
        for i in range(int(20 * RATE / BLOCK)):
            clock.now += BLOCK / RATE
            peak = 0.5 * (0.6 + 0.4 * ((i * 7) % 5) / 4)
            gate.voice(peak)
            fired += gate.feed(noise(peak * 0.2, i))
        self.assertEqual(fired, 0)
        self.assertIsNotNone(gate.coupling)

    def test_the_voice_heard_late_is_still_the_voice(self):
        # Measured on their machine: the microphone's blocks carried the voice 0.45 s after the
        # player wrote its last block. A level that fell off over 0.25 s fired the gate on it.
        clock = Clock()
        gate = Gate(clock=clock)
        lag = int(0.45 * RATE / BLOCK)
        written = []
        fired = 0
        for i in range(int(6 * RATE / BLOCK)):
            clock.now += BLOCK / RATE
            speaking = (i // 50) % 2 == 0                    # a sentence, a pause, a sentence...
            peak = 0.5 if speaking else 0.0
            if peak:
                gate.voice(peak)
            written.append(peak)
            heard = written[-lag] if len(written) > lag else 0.0
            fired += gate.feed(noise(max(heard * 0.05, 0.00002), i))
        self.assertEqual(fired, 0)

    def test_them_over_it_fires_quickly(self):
        clock = Clock()
        gate = Gate(clock=clock)
        run(gate, clock, 2.0, voice=0.5, mic=0.08)                  # learning the room: the voice alone
        took = None
        for i in range(50):
            clock.now += BLOCK / RATE
            gate.voice(0.5)
            if gate.feed(noise(0.08 + 0.4, 1000 + i)):              # the user talks, loud, over it
                took = (i + 1) * BLOCK / RATE
                break
        self.assertIsNotNone(took, "it never heard them")
        self.assertLessEqual(took, 0.3)

    def test_their_softer_voice_is_not_learnt_as_the_voice(self):
        #. Their syllables between the
        # voice's echo and the bar were learnt as more of the voice: the coupling climbed past them, the
        # gate never fired, and the climbed coupling was kept for every answer after.
        clock = Clock()
        gate = Gate(clock=clock)
        run(gate, clock, 1.0, voice=0.0, mic=0.001)                 # the room, before the answer
        run(gate, clock, 3.0, voice=0.3, mic=0.06)                  # the voice alone: learnt
        learnt = gate.coupling
        took = None
        for i in range(150):                                        # the user begins softly, then is clear of it
            clock.now += BLOCK / RATE
            gate.voice(0.3)
            voice_level = 0.04 if i < 75 else 0.09                          # 1.5 s under the bar, then over it
            if gate.feed(noise((0.06 ** 2 + voice_level ** 2) ** 0.5, 2000 + i)):
                took = (i + 1) * BLOCK / RATE
                break
        self.assertIsNotNone(took, f"it never heard them (coupling {learnt:.3f} -> {gate.coupling:.3f})")
        self.assertLessEqual(took, 1.5 + 0.3)
        self.assertLessEqual(gate.coupling, learnt * 1.2)

    def test_the_voice_getting_louder_is_still_learnt(self):
        # The user turns the speakers up a little mid-answer: the coupling climbs with it.
        clock = Clock()
        gate = Gate(clock=clock)
        run(gate, clock, 3.0, voice=0.3, mic=0.06)
        learnt = gate.coupling
        run(gate, clock, 6.0, voice=0.3, mic=0.065, seed=3000)
        self.assertGreater(gate.coupling, learnt * 1.05)

    def test_with_headphones_a_quiet_voice_of_theirs_is_enough(self):
        clock = Clock()
        gate = Gate(clock=clock)
        run(gate, clock, 2.0, voice=0.5, mic=0.001)                 # the microphone hears none of it
        self.assertGreater(run(gate, clock, 0.4, voice=0.5, mic=0.04, seed=500), 0)

    def test_before_it_has_learnt_the_room_it_does_not_fire_over_the_voice(self):
        clock = Clock()
        gate = Gate(clock=clock)
        self.assertEqual(run(gate, clock, 0.3, voice=0.5, mic=0.3), 0)

    def test_between_sentences_the_room_decides(self):
        clock = Clock()
        gate = Gate(clock=clock)
        run(gate, clock, 1.0, voice=0.0, mic=0.001)
        self.assertGreater(run(gate, clock, 0.4, voice=0.0, mic=0.05, seed=77), 0)

    def test_a_click_is_too_short(self):
        clock = Clock()
        gate = Gate(clock=clock)
        run(gate, clock, 1.0, voice=0.0, mic=0.001)
        fired = sum(gate.feed(noise(0.3, 9)) for _ in range(3))    # 60 ms
        self.assertEqual(fired, 0)


class ListenerTest(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.gate = Gate(clock=self.clock)
        run(self.gate, self.clock, 1.0, voice=0.0, mic=0.001)        # a quiet room, no voice
        self.started = threading.Event()
        self.ended = threading.Event()
        self.clip = None

        def end(clip):
            self.clip = clip
            self.ended.set()

        self.listener = barge.Listener(self.gate, self.started.set, end)

    def feed(self, seconds: float, rms: float, seed: int = 0) -> None:
        for i in range(int(seconds * RATE / BLOCK)):
            self.clock.now += BLOCK / RATE
            self.listener.feed(noise(rms, seed + i))

    def test_a_sentence_is_taken_whole_with_what_fired_the_gate(self):
        self.feed(0.2, 0.001)
        self.feed(1.5, 0.1, seed=10)                                 # the user talks
        self.assertTrue(self.started.wait(1))
        self.assertEqual(self.listener.state, "taking")
        self.feed(0.8, 0.001, seed=99)                               # and stops
        self.assertTrue(self.ended.wait(1))
        self.assertGreaterEqual(len(self.clip) / RATE, 1.5 + 0.2)    # the ring kept the start
        self.assertEqual(self.listener.state, "deciding")

    def test_a_knock_ends_with_nothing(self):
        self.feed(0.24, 0.3, seed=3)                                 # enough to fire, then silence
        self.assertTrue(self.started.wait(1))
        self.feed(0.8, 0.001, seed=40)
        self.assertTrue(self.ended.wait(1))
        self.assertEqual(self.clip.size, 0)

    def test_nothing_is_taken_until_it_goes_on(self):
        self.feed(0.24, 0.3, seed=3)
        self.feed(0.8, 0.001, seed=40)
        self.assertTrue(self.ended.wait(1))
        self.started.clear()
        self.feed(0.5, 0.3, seed=60)
        self.assertFalse(self.started.wait(0.2), "it fired again while deciding")
        self.listener.resume()
        self.assertEqual(self.listener.state, "watching")
        self.feed(0.5, 0.3, seed=80)
        self.assertTrue(self.started.wait(1))


class PlayerHold(unittest.TestCase):
    def test_held_writes_silence_and_goes_on_from_the_same_block(self):
        from tts import player as player_module
        written = []
        p = player_module.Player()
        stream = SimpleNamespace(write=None, start=lambda: None, stop=lambda: None, abort=lambda: None,
                                 close=lambda: None)

        def write(block):
            written.append(float(np.abs(block).max()))
            if len(written) == 2:
                p.hold(True)                                    # held after the second block
            elif len(written) == 6:
                p.hold(False)                                   # let go after three of silence

        stream.write = write
        with mock.patch.object(player_module.sd, "OutputStream", return_value=stream):
            pcm = np.full(player_module.BLOCK * 4, 0.5, dtype=np.float32)
            played = p.play(pcm, 24000)
        self.assertEqual(written, [0.5, 0.5, 0.0, 0.0, 0.0, 0.0, 0.5, 0.5])
        self.assertAlmostEqual(played, len(pcm) / 24000)

    def test_back_ends_the_clip_where_it_is_and_says_how_far(self):
        #: the clip ends now, held or not, and the caller says it again.
        from tts import player as player_module
        written = []
        p = player_module.Player()
        stream = SimpleNamespace(write=None, start=lambda: None, stop=lambda: None, abort=lambda: None,
                                 close=lambda: None)

        def write(block):
            written.append(float(np.abs(block).max()))
            if len(written) == 2:
                p.hold(True)
            elif len(written) == 4:
                p.back("all")                                   # said while it is held

        stream.write = write
        with mock.patch.object(player_module.sd, "OutputStream", return_value=stream):
            played = p.play(np.full(player_module.BLOCK * 6, 0.5, dtype=np.float32), 24000)
        self.assertEqual(written, [0.5, 0.5, 0.0, 0.0])
        self.assertAlmostEqual(played, 2 * player_module.BLOCK / 24000)
        self.assertEqual(p.took_back(), "all")
        self.assertIsNone(p.took_back(), "said once")

    def test_a_stop_lets_go_of_a_hold(self):
        from tts import player as player_module
        p = player_module.Player()
        p.hold(True)
        p.stop()
        self.assertFalse(p.held)

    def test_the_tap_hears_each_block(self):
        from tts import player as player_module
        heard = []
        p = player_module.Player()
        p.tap = heard.append
        stream = SimpleNamespace(write=lambda b: None, start=lambda: None, stop=lambda: None,
                                 abort=lambda: None, close=lambda: None)
        with mock.patch.object(player_module.sd, "OutputStream", return_value=stream):
            p.play(np.full(player_module.BLOCK * 3, 0.25, dtype=np.float32), 24000)
        self.assertEqual(heard, [0.25, 0.25, 0.25])

    def owned(self, during, *, owner, blocks=4):
        """One clip of `owner`'s, with `during(p, n)` called after each block written; what went out."""
        from tts import player as player_module
        written = []
        p = player_module.Player()
        stream = SimpleNamespace(write=None, start=lambda: None, stop=lambda: None, abort=lambda: None,
                                 close=lambda: None)

        def write(block):
            written.append(float(np.abs(block).max()))
            during(p, len(written))
        stream.write = write
        with mock.patch.object(player_module.sd, "OutputStream", return_value=stream):
            played = p.play(np.full(player_module.BLOCK * blocks, 0.5, dtype=np.float32), 24000, owner=owner)
        return p, written, played

    def test_another_voices_pause_back_or_stop_does_not_touch_this_clip(self):
        """: hold/back/stop were the whole app's -- an order meant for one conversation's voice
        acted on whichever was playing. With an owner, an order acts on that owner's clip only."""
        mine, other = object(), object()

        def orders(p, n):
            if n == 1:
                p.hold(True, other)
                p.back("all", owner=other)
                p.stop(owner=other)
        p, written, played = self.owned(orders, owner=mine)
        self.assertEqual(written, [0.5] * 4, "another voice's order touched this clip")
        self.assertIsNone(p.took_back())

        def own(p, n):
            if n == 1:
                p.stop(owner=mine)
        _, written, _ = self.owned(own, owner=mine)
        self.assertEqual(written, [0.5], "its own stop did not stop it")

    def test_a_pause_held_for_another_voice_does_not_silence_a_new_clip(self):
        from tts import player as player_module
        p = player_module.Player()
        p.hold(True, "old voice")
        stream = SimpleNamespace(write=lambda b: None, start=lambda: None, stop=lambda: None,
                                 abort=lambda: None, close=lambda: None)
        with mock.patch.object(player_module.sd, "OutputStream", return_value=stream):
            played = p.play(np.full(player_module.BLOCK * 2, 0.5, dtype=np.float32), 24000, owner="new voice")
        self.assertAlmostEqual(played, 2 * player_module.BLOCK / 24000)
        self.assertFalse(p.held)
        p.hold(True, "mine")
        p.hold(False, "someone else")
        self.assertTrue(p.held, "a let-go from another voice released this one's pause")
        p.hold(False, "mine")
        self.assertFalse(p.held)

    def test_the_tap_hears_only_its_owners_voice(self):
        """The barge-in gate learns how loud ITS voice is; peaks of another conversation's voice would
        teach it the wrong level."""
        heard = []

        def nothing(p, n):
            pass
        from tts import player as player_module
        p = player_module.Player()
        p.tap, p.tap_owner = heard.append, "eye voice"
        stream = SimpleNamespace(write=lambda b: None, start=lambda: None, stop=lambda: None,
                                 abort=lambda: None, close=lambda: None)
        with mock.patch.object(player_module.sd, "OutputStream", return_value=stream):
            p.play(np.full(player_module.BLOCK * 2, 0.25, dtype=np.float32), 24000, owner="panel voice")
            self.assertEqual(heard, [])
            p.play(np.full(player_module.BLOCK * 2, 0.25, dtype=np.float32), 24000, owner="eye voice")
        self.assertEqual(heard, [0.25, 0.25])


class VoiceAgain(unittest.TestCase):
    """Hub._Voice._run with a stand-in player: says what was said again, then goes on."""

    def say(self, pieces, backs, played_for):
        import hub as hub_module
        heard = []
        speeches = {p: SimpleNamespace(pcm=np.full(8, i, dtype=np.float32), rate=24000, seconds=2.0,
                                       backend="x", voice="v") for i, p in enumerate(pieces)}
        by_pcm = {id(s.pcm): p for p, s in speeches.items()}
        hub = SimpleNamespace(voice_on=True, _synthesize=lambda backend, piece, mid: speeches[piece], _cancel=threading.Event(),
                              _on_screen=lambda m: True, turn_of=lambda m: None, publish=lambda *a, **k: None,
                              _level=None, _reading=None, _read_cancel=threading.Event(), _voice_for=None,
                              _silence=lambda: None, set_flags=lambda *a, **k: None)
        backs = iter(backs)
        last = {}

        def play(pcm, rate, on_level=None, owner=None):
            piece = by_pcm[id(pcm)]
            heard.append(piece)
            last["back"] = next(backs, None)
            return played_for.get(len(heard), 2.0)

        fake = SimpleNamespace(play=play, took_back=lambda: last.pop("back", None), stop=lambda owner=None: None,
                               tap=None, hold=lambda on, owner=None: None)
        with mock.patch.object(hub_module, "player", fake):
            voice = hub_module.Hub._Voice(hub, "backend", FIXTURE_ID)
            for piece in pieces:
                voice.add(piece)
            voice.finish()
        return heard

    def test_repeat_says_this_sentence_again_and_goes_on(self):
        self.assertEqual(self.say(["a", "b", "c"], [None, "piece"], {}), ["a", "b", "b", "c"])

    def test_repeat_as_a_sentence_begins_means_the_one_before(self):
        # The user spoke as had only begun: 0.3 s of it was heard.
        self.assertEqual(self.say(["a", "b", "c"], [None, "piece"], {2: 0.3}), ["a", "b", "a", "b", "c"])

    def test_from_the_start_says_everything_said_so_far(self):
        self.assertEqual(self.say(["a", "b", "c"], [None, None, "all"], {}), ["a", "b", "c", "a", "b", "c"])


if __name__ == "__main__":
    unittest.main()
