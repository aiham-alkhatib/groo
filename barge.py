"""Talking over the eye:.

While the eye's answer is being said in a live conversation, the microphone stays open -- on this
machine only: nothing goes to the recogniser and nothing is kept while the eye speaks. The microphone
hears the eye's own voice from the speakers as well as them, so loudness alone cannot tell them apart.
What can: the panel knows how loud its own voice is at every moment (the player measures each block
it writes), and learns how much of that comes back into the microphone (`Gate.coupling`). Sound well
over what the voice explains is them.

Then the voice pauses and the ear takes what the user says, until the user stops. Only that clip goes to the
recogniser, and what it says decides (`verdict`): nothing, a cough,,, or the eye's own
words heard back -- the voice goes on where it paused., -- it stays paused until the user says
what next: goes on, / says the sentence again, the whole answer --
all done by the voice, with no thinking (`command`). Anything else is a sentence of theirs: the voice
stops and their words go to the minion, as if the user had pressed.

What this is not: echo cancellation. The eye's voice is not taken out of what the microphone hears,
so a sentence said over it starts with a little of the voice in it; the pause takes the rest away.
With headphones the coupling learns itself to nothing, and the gate is the room's.
"""

from __future__ import annotations

import json
import threading
import time
from collections import deque
from pathlib import Path
from typing import Callable

import numpy as np

RATE = 16_000
BLOCK = 320                     # 20 ms at 16 kHz: the gate decides in these

# How loud the eye's voice is at a moment is the loudest block written in the last WINDOW seconds:
# what the microphone hands over lags what the player wrote. Measured on a real
# machine: the voice was still loud in the microphone's blocks 0.45 s after the last
# block was written -- a voice falling off over 0.25 s fired the gate twice in ten seconds of its own
# fillers. A window, not a guess at the lag: the lag is the two devices' buffers, and they differ.
WINDOW = 0.7
# Once the coupling is known, a block is learnt from only up to GROW times it: louder speakers still
# raise it, a little at a time, and their voice between the voice and the bar does not (barge_probe
# numbers: the voice alone went to 0.86 of coupling x level, so 1.15 takes all of it).
GROW = 1.15
LEARN = 60                      # blocks of the voice (1.2 s) before what comes back of it is trusted
AUDIBLE = 0.02                  # a voice peak under this is not heard back enough to learn from


def _flat(text: str) -> list[str]:
    """Their words, flattened the way the ear compares them (ear.normalise), in lower case."""
    import ear
    return ear.normalise(text or "").lower().split()


# The words, in a data file of their own (barge-words.json): language, not code -- another language is
# a list added there. Backchannels are said over a voice to show the user is listening, not to take the turn;
# short on purpose, since every word there is one that cannot interrupt on its own. Stop words stop
# the voice until the user says what next (hub._eye_barge).
_WORDS = json.loads((Path(__file__).resolve().parent / "barge-words.json").read_text(encoding="utf-8"))
BACKCHANNEL = set(_WORDS["backchannel"])
BACKCHANNEL_PHRASES = set(_WORDS["backchannel_phrases"])
STOP = set(_WORDS["stop"])
POLITE = set(_WORDS["polite"])
HANGING = set(_WORDS["hanging"])

# The commands. A command is
# done by the voice itself -- nothing goes to the minion, nothing is thought about.
COMMANDS = ("stop", "continue", "repeat", "repeat_all")
_COMMAND_WORDS = {w: kind for kind in COMMANDS for w in _WORDS.get(kind, ())}
_COMMAND_PHRASES = {tuple(p.split()): kind for kind in COMMANDS for p in _WORDS.get(f"{kind}_phrases", ())}
_LONGEST = max((len(p) for p in _COMMAND_PHRASES), default=1)
#: More words than this is a sentence of theirs, whatever is in it.
COMMAND_MOST = 7


# Examples, in is repeat, not · is continue ·
# goes on.
def command(words: list[str]) -> str | None:
    """The command in a few flattened words, or None. Phrases first, longest first ("did not get it"
    is not "got it"); around them only listening words and politeness. Any other word makes it a
    sentence of theirs. More than one command: the last one said wins."""
    if not words or len(words) > COMMAND_MOST:
        return None
    found: list[str] = []
    i = 0
    while i < len(words):
        for n in range(min(_LONGEST, len(words) - i), 1, -1):
            kind = _COMMAND_PHRASES.get(tuple(words[i:i + n]))
            if kind:
                found.append(kind)
                i += n
                break
        else:
            word = words[i]
            if word in _COMMAND_WORDS:
                found.append(_COMMAND_WORDS[word])
            elif word not in BACKCHANNEL and word not in POLITE:
                return None
            i += 1
    return found[-1] if found else None


# The words that hang (barge-words.json "hanging").
def hangs(text: str) -> bool:
    """Does what the user has said so far end on a word that says more is coming ("and", "I mean", a long
    filler sound)? Then a pause is them thinking, not the end of what the user says (ear.Endpoint)."""
    words = _flat(text)
    if not words:
        return False
    last = words[-1]
    if last in HANGING:
        return True
    # A drawn-out sound: a long alef or mim, "eee", "umm". (Alef and mim by number: letters, not a sentence.)
    drawn = chr(0x0627) + chr(0x0645)
    return (len(last) >= 2 and len(set(last)) == 1 and last[0] in drawn + "e") or (
        len(last) >= 3 and (set(last) <= set(drawn) or set(last) <= set("um")))


def verdict(text: str, saying: str = "") -> str:
    """What the user said over the voice: 'noise' (nothing the recogniser could write), 'backchannel',
    a command ('stop' · 'continue' · 'repeat' · 'repeat_all'), 'echo' (the eye's own words, heard
    back), or 'speech' -- a sentence of theirs."""
    words = _flat(text)
    if not words:
        return "noise"
    said = command(words)
    if said:
        return said
    phrase = " ".join(words)
    if len(words) <= 3 and (phrase in BACKCHANNEL_PHRASES or all(w in BACKCHANNEL for w in words)):
        return "backchannel"
    # A few words that are all in what the voice was saying: the speakers, not them.
    spoken = set(_flat(saying))
    if spoken and len(words) <= 4 and all(w in spoken for w in words):
        return "echo"
    return "speech"


class Gate:
    """Is this block them, or the eye's voice coming back? `voice(peak)` from the player, as each block
    goes out; `feed(block)` from the microphone. True, once, when the user is talking over it.

    `coupling`: how loud the microphone is for each unit of the voice's peak, while the user says nothing --
    the loud end of what was seen lately (a high percentile), so a word of the voice that carries more
    than most is still the voice. Learnt while the voice speaks; kept across answers by the caller.
    Until enough is seen, and there is no coupling from before, the gate does not fire while the voice
    is audible: better a first second the user cannot cut into than a voice that stops for itself."""

    # margin: measured on laptop speakers: the voice alone stayed over
    # coupling x level for 0.18 s at most 0.86 of the way -- single blocks went to 3.8, which `hold`
    # absorbs. 1.6 keeps it clear of that, and their own voice (median 0.02-0.07 rms in their kept clips)
    # two to three times over a loud answer's bar. 2.5 had them barely over it.
    def __init__(self, *, rate: int = RATE, floor: float = 0.006, margin: float = 1.6, hold: float = 0.18,
                 coupling: float | None = None, clock: Callable[[], float] = time.monotonic) -> None:
        self.rate, self.floor, self.margin, self.hold = rate, floor, margin, hold
        self.clock = clock
        self.coupling = coupling
        self.began, self.fired = coupling, 0     # for the ear log: what it started from, how often it fired
        self.room: float | None = None          # the quietest the microphone has been (rms)
        self._ratios: deque[float] = deque(maxlen=200)   # ~4 s of 20 ms blocks
        self._peaks: deque[tuple[float, float]] = deque()  # (when, peak) of the voice, the last WINDOW
        self._over = 0.0
        self._lock = threading.Lock()

    def voice(self, peak: float) -> None:
        """The peak of a block of the voice, as it goes out to the speakers."""
        with self._lock:
            self._peaks.append((self.clock(), float(peak)))

    def level(self) -> float:
        """The voice's loudness as the microphone may be hearing it now: the loudest of the last WINDOW."""
        with self._lock:
            since = self.clock() - WINDOW
            while self._peaks and self._peaks[0][0] < since:
                self._peaks.popleft()
            return max((p for _, p in self._peaks), default=0.0)

    def threshold(self, env: float) -> float | None:
        """How loud the microphone must be now to be them -- None while it cannot know yet."""
        base = max(self.floor, (self.room or 0.0) * 4)
        if env < AUDIBLE:
            return base
        if self.coupling is None:
            return None
        return max(base, self.coupling * env * self.margin)

    def feed(self, block: "np.ndarray") -> bool:
        seconds = len(block) / self.rate
        if not seconds:
            return False
        rms = float(np.sqrt(np.mean(np.square(block))))
        self.room = rms if self.room is None else min(self.room, rms)
        env = self.level()
        bar = self.threshold(env)
        loud = bar is not None and rms > bar
        ratio = rms / env if env else 0.0
        # Over what is known of the voice by more than GROW is them, under the bar or not: learnt, theirs
        # softer syllables raised the coupling past them and it never fired again.
        known = self.coupling is None or ratio <= self.coupling * GROW
        if not loud and env >= AUDIBLE and known:
            # The voice alone, as far as anyone can tell: what comes back of it.
            self._ratios.append(ratio)
            # 1.2 s of the voice before the first coupling: the first half second of it is not in the
            # microphone yet (the lag above), and a coupling learnt from that is too low -- it fired.
            if len(self._ratios) >= LEARN:
                self.coupling = float(np.percentile(self._ratios, 90))
        self._over = self._over + seconds if loud else max(0.0, self._over - seconds)
        if self._over >= self.hold:
            self._over = 0.0
            self.fired += 1
            return True
        return False

    def reset(self) -> None:
        """After a pause: what built up towards firing starts again from nothing."""
        self._over = 0.0


class Listener:
    """The microphone's blocks while the eye speaks: kept only in a short ring until the gate fires;
    then the voice pauses (`on_start`) and their words are taken until the user stops, and `on_end(clip)` gets
    them, on a thread of its own. Nothing is taken again until `resume()`.

    `quiet`: seconds of no speech that end what the user said -- shorter than the ear's turn (0.9), because a
     should let the voice go on quickly. A start with less than `least` seconds of speech after
    what fired the gate (a knock, a cough) ends with an empty clip."""

    def __init__(self, gate: Gate, on_start: Callable[[], None], on_end: Callable[["np.ndarray"], None], *,
                 rate: int = RATE, preroll: float = 0.4, quiet: float = 0.7, least: float = 0.15,
                 most: float = 20.0) -> None:
        self.gate, self.on_start, self.on_end = gate, on_start, on_end
        self.rate, self.quiet, self.least, self.most = rate, quiet, least, most
        self._ring: deque = deque(maxlen=max(1, int(preroll * rate / BLOCK) + 1))
        self._clip: list = []
        self._state = "watching"                # watching · taking · deciding
        self._spoken = self._still = self._took = 0.0
        self._lock = threading.Lock()

    @property
    def state(self) -> str:
        return self._state

    def feed(self, block: "np.ndarray") -> None:
        """One block from the microphone (the audio thread): measured and left."""
        block = np.asarray(block, dtype=np.float32)
        begin = end = None
        with self._lock:
            if self._state == "watching":
                self._ring.append(block)
                if self.gate.feed(block):
                    self._state = "taking"
                    self._clip = list(self._ring)
                    self._ring.clear()
                    self._spoken = self.gate.hold      # what fired the gate was speech
                    self._still = self._took = 0.0
                    begin = True
            elif self._state == "taking":
                self._clip.append(block)
                seconds = len(block) / self.rate
                self._took += seconds
                rms = float(np.sqrt(np.mean(np.square(block)))) if len(block) else 0.0
                if rms >= max(self.gate.floor, (self.gate.room or 0.0) * 3):
                    self._spoken += seconds
                    self._still = 0.0
                else:
                    self._still += seconds
                # Ended: the user went quiet, or talked for too long. Speech that did not go on past what
                # fired the gate -- a cough, a knock, a short -- is nothing to send: the voice
                # goes on, and no minute is paid for it.
                done = self._still >= self.quiet or self._took >= self.most
                nothing = done and self._spoken - self.gate.hold < self.least
                if done:
                    self._state = "deciding"
                    clip = np.concatenate(self._clip) if self._clip and not nothing else np.zeros(0, np.float32)
                    self._clip = []
                    end = clip
        if begin:
            threading.Thread(target=self.on_start, name="barge-start", daemon=True).start()
        if end is not None:
            threading.Thread(target=self.on_end, args=(end,), name="barge-end", daemon=True).start()

    def resume(self) -> None:
        """Back to watching, after the voice went on."""
        with self._lock:
            self._state = "watching"
            self._ring.clear()
            self.gate.reset()
