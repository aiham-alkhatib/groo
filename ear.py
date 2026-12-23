r"""The panel's own ear: the microphone here, the words from Google (cloud_ear.py).

Google only. There was a model on this machine as well --
faster-whisper, first the answer and later the fallback when the service failed
or the month's minutes ran out. It cost about three gigabytes of weights and two
of environment, which made the program five gigabytes before its first word:
the ten-minute first run could not happen with it. It is gone, and what that
costs is written down rather than hidden: with no connection, or with the
month's minutes spent (cloud_ear.BUDGET_MINUTES), the ear says so and does not
listen. It never quietly falls back to anything.

What stays here, because it is true of any recogniser:

  * the level of your voice while you talk, which is what makes the sphere
    answer you rather than sit still until you stop;
  * the gates -- too quiet or too short is not sent, so a knock is not paid for
    and does not come back as a sentence;
  * a missing microphone is a missing microphone, said as such.
"""

from __future__ import annotations

import json
import math
import threading
import time
import wave
from pathlib import Path
from typing import Callable

import numpy as np
import i18n
import settings as app_settings
from audio_lib import sd   # loaded after the panel is up
import instance

ROOT = Path(__file__).resolve().parent
TARGET_SR = 16_000              # what the recogniser is sent; resampling is not our job
MAX_SECONDS = 120.0             # a spoken turn, with room to spare
# The recognition can go deaf with the microphone still open (the eye's ear log showed it: twice
# closed by the user with no word heard, once working six seconds after they opened it again).
# Two ways that were silent: an
# open microphone stops feeding the service at MAX_SECONDS (the live conversation waits with it open),
# and a stream whose connection dropped ends with nobody told. So, while no word has come back, the ear
# opens a new recognition by itself -- what the user's own off-and-on did -- without closing the microphone:
REFRESH_AFTER = 100.0           # seconds open with no word: before MAX_SECONDS, and Google's stream limit
UNHEARD_GRACE = 2.0             # seconds after the user stopped talking with no word back: that stream was deaf
LOST_SPEECH = 1.0               # seconds of speech in it: words were lost, and the user is told to say them again
RETRY_AFTER = 5.0               # a new recognition that would not open (no network) is tried again after this
TRACE_STEP = 0.1                # seconds per loudness step in an Endpoint's trace
TRACE_MOST = 900                # steps kept: a minute and a half, then it stops writing

KEPT = instance.state_dir() / "logs" / "audio"
KEEP_MOST = 40                  # a few days of talking, a few dozen megabytes


class EarUnavailable(RuntimeError):
    """No microphone, no connection, or no minutes left. The panel shows this text as-is."""


def cloud_options() -> dict:
    """How to listen on this turn: the panel's Google mode (ear.tongue.modes.cloud), with the
    minion's own mode laid over it. A minion's mode only says what differs -- a language."""
    shared = ((settings().get("tongue") or {}).get("modes") or {}).get("cloud") or {}
    return {"source": "google", "stream": True, **settings(), **shared, **TONGUE}


# What the ear was told to listen for on this turn, laid over ear.json. The
# hub fills it from the minion being spoken to and the next turn overwrites
# it. A module-level name rather than an argument because the transcription
# happens on a thread that has already let go of the minion id, and threading
# a parameter through four call sites to reach one dictionary lookup would be
# worse than one name that says what it holds.
TONGUE: dict = {}


def settings() -> dict:
    # Loudly, if it is broken -- settings.py prints and keeps the last good
    # copy. The first version of this config had a Windows path in it and \d
    # is not a JSON escape, so it parsed as nothing and every setting here
    # quietly fell back to its default; a config that is ignored without
    # saying so is worse than one that is missing.
    return app_settings.section("ear")


def voiced_seconds(audio: "np.ndarray", floor: float) -> float:
    """How much of the clip was actually above the floor, in seconds.

    The old gate averaged loudness across the whole recording, which a short
    knock or a chair can carry over the line while containing no speech at all.
    Whisper is then handed two seconds of room and, rather than return nothing,
    invents the most likely thing a two-second Arabic clip says on the internet
    -- and the minion answers a sentence the user never spoke. Measuring how long
    the sound lasted instead of how loud the file was is the honest question.
    """
    frame = TARGET_SR // 50
    if audio.size < frame:
        return 0.0
    frames = audio[: audio.size - audio.size % frame].reshape(-1, frame)
    loud = np.sqrt(np.mean(np.square(frames), axis=1)) > floor
    return float(loud.sum()) * frame / TARGET_SR


def normalise(text: str) -> str:
    """Arabic, flattened enough that one spelling matches another.

    Alef and its hamzas, ya and alef maqsura, ta marbuta and ha, tatweel,
    harakat, punctuation: none of them change what a sentence is, and all of
    them change whether a string equals another one.
    """
    drop = "\u064b\u064c\u064d\u064e\u064f\u0650\u0651\u0652\u0640"
    swap = {"\u0623": "\u0627", "\u0625": "\u0627", "\u0622": "\u0627",
            "\u0649": "\u064a", "\u0629": "\u0647"}
    out = []
    for ch in text:
        if ch in drop:
            continue
        ch = swap.get(ch, ch)
        out.append(ch if ch.isalnum() or ch.isspace() else " ")
    return " ".join("".join(out).split())


# Seeded with what actually came out of a microphone -- "اشتركوا في القناة" ("subscribe to
# the channel") reached a minion and was answered -- plus the video sign-offs that
# belong to the same family. It is short on purpose: every phrase here is one
# the user can no longer say to a minion, so the list earns each entry by having
# been seen, and lives in ear.json where the user can add the next one themselves.
HALLUCINATIONS = [
    "اشتركوا في القناة",
    "اشتركوا بالقناة",
    "اشترك في القناة",
    "لا تنسوا الاشتراك في القناة",
    "شكرا على المشاهدة",
    "شكرا لكم على المشاهدة",
    "ترجمة نانسي قنقر",
]


def invented(text: str, extra: list[str] | None = None) -> bool:
    """Whether the whole transcript is a known invention.

    Whole, never a substring: a phrase that appears inside a real sentence was
    said, and silently deleting words out of the middle of what the user actually
    told a minion would be a far worse bug than the one this prevents.
    """
    clean = normalise(text)
    return any(clean == normalise(phrase) for phrase in HALLUCINATIONS + list(extra or []))


def trim(audio: "np.ndarray", floor: float) -> "np.ndarray":
    """Cut the silence off both ends before the model ever sees it.

    Whisper is charged by the second of audio, not by the second of speech, and
    the ends are reliably silent: the microphone opens before the first word
    and stays open while the hand travels back to the ball. Measured on real
    turns, transcription was the second largest stage of the wait.

    Frame-wise rather than sample-wise, because a single quiet sample in the
    middle of a word means nothing. A margin is kept on both sides -- a
    consonant that starts softly is exactly the kind of thing an aggressive
    trim eats, and a lost first word costs far more than the tenth of a second
    it saves.
    """
    frame = TARGET_SR // 50                     # 20 ms
    if audio.size < frame * 3:
        return audio
    frames = audio[: audio.size - audio.size % frame].reshape(-1, frame)
    loud = np.sqrt(np.mean(np.square(frames), axis=1)) > floor
    if not loud.any():
        return audio
    speech = np.flatnonzero(loud)
    margin = 8                                  # 160 ms, kept on purpose
    first = max(0, speech[0] - margin) * frame
    last = min(len(frames), speech[-1] + 1 + margin) * frame
    return audio[first:last]


def keep(audio: "np.ndarray", text: str) -> None:
    """Save the clip and what was heard from it, for comparing models.

    A faster model is only worth having if it still understands the user, and
    the only honest way to know that is to run both over *their* voice saying
    the things the user actually says. Ten scripted sentences would measure how the user
    reads, not how the user talks.

    So the panel keeps its own audio while the user uses it normally. It stays on
    this machine, next to the log it already writes, and the newest forty
    clips are all that survive -- long enough to compare, short of becoming
    a recording of them.

    Failure here is silent on purpose: a disk that will not take a wav file
    is not a reason to lose the sentence the user just said.
    """
    if not settings().get("keep_audio", True):
        return
    try:
        KEPT.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        path = KEPT / f"{stamp}.wav"
        clipped = np.clip(audio, -1.0, 1.0)
        with wave.open(str(path), "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(TARGET_SR)
            handle.writeframes((clipped * 32767).astype("<i2").tobytes())

        line = json.dumps({"wav": path.name, "at": stamp, "heard": text},
                          ensure_ascii=False)
        with (KEPT / "heard.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")

        for old in sorted(KEPT.glob("*.wav"))[:-KEEP_MOST]:
            old.unlink(missing_ok=True)
    except OSError:
        pass


class Endpoint:
    """When the user has finished saying something: speech, then `quiet` seconds of no speech (the eye's live
    conversation). Decided here, on the
    loudness, not by the service: V1 has no endpointing control, and V2's closes segments, not turns.

    Speech is a block over the silence gate and over three times the quietest the room has been --
    so a fan that never drops under the gate does not hold the turn open for ever. Short speech (a
    knock, a cough) does not count: `least` seconds of it before a quiet can end anything. It says
    so once per thing said, and is ready for the next one after.

    How long a quiet ends it: 0.9 s was shorter than the pauses inside what the user
    says. Pauses inside a turn and gaps between turns overlap -- a 500 ms timer ends 56-60 % of the
    pauses inside turns (Deepgram's turn-detection write-up) -- so no one number is right, and the
    words tell the two apart better than the quiet does: `hanging` is set from the words heard so far
    (barge.hangs: the last one says more is coming), and then the quiet must be
    `longer`. And an end that came too soon is not lost: in the live conversation the eye listens
    while it thinks, and what the user adds goes with what the user said (hub._eye_thinking_guard)."""

    def __init__(self, rate: int, gate: float, quiet: float = 1.3, least: float = 0.3,
                 longer: float = 2.6) -> None:
        self.rate, self.gate, self.quiet, self.least, self.longer = rate, gate, quiet, least, max(quiet, longer)
        self.room = None            # the quietest the room has been (rms), while this listens
        self.spoken = 0.0           # seconds of speech since the last end
        self.still = 0.0            # seconds of no speech since the last speech
        self.hanging = False        # the words so far end on one that says more is coming
        self.last_spoken = 0.0      # seconds of speech in the thing said that ended last
        # The trace: their loudness through the open microphone, the loudest of every TRACE_STEP, the moments
        # words came back and how many, and when an end was decided -- numbers only, never their words,
        # so the eye's ear log can say where a sentence was cut.
        self.elapsed = 0.0
        self.levels: list[int] = []     # per TRACE_STEP: the loudest block, rms x 10000
        self.words: list[list] = []     # [ms, how many words]
        self.ends: list[int] = []       # ms of every end decided here
        self._bin_at = 0.0

    def feed(self, block: "np.ndarray") -> bool:
        """One block of samples. True once, when what the user said has ended."""
        seconds = len(block) / self.rate
        if not seconds:
            return False
        rms = float(np.sqrt(np.mean(np.square(block))))
        self._trace(rms, seconds)
        self.room = rms if self.room is None else min(self.room, rms)
        if rms >= max(self.gate, self.room * 3):
            self.spoken += seconds
            self.still = 0.0
            return False
        self.still += seconds
        if self.spoken >= self.least and self.still >= (self.longer if self.hanging else self.quiet):
            self.last_spoken = self.spoken
            self.spoken = self.still = 0.0
            self.hanging = False
            if len(self.ends) < TRACE_MOST:
                self.ends.append(round(self.elapsed * 1000))
            return True
        return False

    def _trace(self, rms: float, seconds: float) -> None:
        if len(self.levels) < TRACE_MOST:
            if not self.levels or self.elapsed >= self._bin_at + TRACE_STEP:
                self._bin_at = self.elapsed - (self.elapsed % TRACE_STEP)
                self.levels.append(0)
            self.levels[-1] = max(self.levels[-1], round(rms * 10000))
        self.elapsed += seconds

    def heard(self, text: str) -> None:
        """The words so far (the recogniser's live text): do they end on a word that says more is coming?"""
        import barge
        self.hanging = barge.hangs(text)
        count = len(text.split())
        if len(self.words) < TRACE_MOST and (not self.words or self.words[-1][1] != count):
            self.words.append([round(self.elapsed * 1000), count])

    def trace(self) -> dict:
        """The trace as one line of the ear log: numbers only."""
        return {"step_ms": round(TRACE_STEP * 1000), "levels": self.levels, "words": self.words,
                "ends": self.ends}


class Ear:
    """Holds the microphone for the life of the process, and one recognition per spoken turn."""

    def __init__(self) -> None:
        self._stream: sd.InputStream | None = None
        self._chunks: list[np.ndarray] = []
        self._samples = 0
        self._recording = False
        self._lock = threading.Lock()
        self.mode = "google"    # what the turn log calls the ear; one kind
        self.device_name = ""
        self.on_level: Callable[[float], None] | None = None
        # Words as they arrive, from the streaming service.
        self.on_partial: Callable[[str], None] | None = None
        # The user has finished saying something (Endpoint) -- the eye's live conversation sends on it.
        # Called on a thread of its own, never on the audio one. None: nobody is waiting for it.
        self.on_quiet: Callable[[], None] | None = None
        # The recognition was started again by itself (REFRESH_AFTER): why ("limit" · "dead" · "deaf"),
        # and whether words of the user's were lost in it. On a thread of its own. None: nobody is told.
        self.on_refresh: Callable[[str, bool], None] | None = None
        # Seconds open with no word from the user before the ear stops by itself, "idle" to on_refresh
        # (a microphone was once left open for ~40 minutes). None: never. The panel
        # and the eye set it while they listen.
        self.idle_after: float | None = None
        self._idle = 0               # samples since the last word, across the recognitions it replaced
        self._idle_told = False      # it stopped for that, and said so
        self._endpoint: Endpoint | None = None
        self._endpoint_args: tuple = ()
        self._words = False         # a word has come back from this recognition
        self._generation = 0        # which recognition is the live one: an old one's words are dropped
        self._refreshing = False
        self._next_try = 0.0        # monotonic: no new recognition before this (one that would not open)
        # Two streams, because one cannot do both jobs. Measured on the
        # same clip: chirp_3 understands the German but only revises itself
        # every 4.3 seconds, while `long` writes a word every 0.28 -- and
        # drops the German entirely. So the fast one writes on screen while the user
        # talks and the accurate one is what the minion is actually told.
        self._cloud = None      # the answer
        self._fast = None       # the words on screen
        self._tick = 0
        # What the last clip was taken to be, and whether that was overruled.
        # Empty until a turn has run.
        self.guess = ""

    # ---- the microphone --------------------------------------------------

    def _partial(self, text: str, generation: int | None = None) -> None:
        """The recogniser's live words: to the end of the turn first (Endpoint.heard), then on.
        A recognition the ear has already replaced (`generation`) says nothing any more."""
        if generation is not None and generation != self._generation:
            return
        if text.strip():
            self._words = True
            self._idle = 0
        endpoint = self._endpoint
        if endpoint is not None:
            endpoint.heard(text)
        report = self.on_partial
        if report is not None:
            report(text)

    def _callback(self, indata, frames, time_info, status) -> None:  # noqa: ANN001
        # Audio thread: copy, measure, leave. Anything slow here is a dropout.
        block = indata[:, 0].copy()
        with self._lock:
            if not self._recording:
                return
            if self._samples < MAX_SECONDS * TARGET_SR:
                self._chunks.append(block)
                self._samples += frames
                # Kept as well as streamed: the gates below measure the whole
                # clip, and a kept clip (keep_audio) is the whole of it.
                for stream in (self._cloud, self._fast):
                    if stream is not None and not self._idle_told:
                        stream.feed(block)
                ended = self._endpoint is not None and self._endpoint.feed(block)
            else:
                ended = False
            self._idle += frames
            refresh = self._deafness(ended)
            generation = self._generation

        quiet = self.on_quiet
        if ended and quiet is not None:
            threading.Thread(target=quiet, name="ear-quiet", daemon=True).start()
        if refresh:
            threading.Thread(target=self._refresh, args=(*refresh, generation),
                             name="ear-refresh", daemon=True).start()

        report = self.on_level
        if report is None:
            return
        self._tick += 1
        if self._tick % 2:          # ~20 reports a second, same as the voice meter
            return
        # Root mean square, then a square root to open up the quiet end: the
        # ear hears loudness closer to a curve than to a straight line, and a
        # linear meter leaves normal speech looking like silence.
        rms = float(np.sqrt(np.mean(np.square(block))))
        report(min(1.0, math.sqrt(rms) * 2.6))

    def _deafness(self, ended: bool) -> tuple[str, bool] | None:
        """Under the lock, on the audio thread: is the recognition deaf while the user may be talking to it?
        Only while no word has come back -- a recognition that heard them is left alone. Says why, and
        whether words of the user's were in it, once; `_refresh` does the rest on a thread of its own."""
        if not self._recording or self._refreshing or self._endpoint is None:
            return None
        # Open this long with no word: it stops listening and says so; nothing more goes to Google.
        if self.idle_after and not self._idle_told and self._idle >= self.idle_after * TARGET_SR:
            self._idle_told = self._refreshing = True
            return ("idle", False)
        if self._words or self._idle_told:
            return None
        if time.monotonic() < self._next_try:      # the last try could not open one: not every block
            return None
        found = None
        if ended:                                   # the user spoke and stopped, and nothing came back
            found = ("deaf", self._endpoint.last_spoken >= LOST_SPEECH)
        elif any(s is not None and not getattr(s, "alive", True) and not getattr(s, "spent", False)
                 for s in (self._cloud, self._fast)):
            found = ("dead", False)                 # its connection ended under the open microphone
        elif self._samples >= REFRESH_AFTER * TARGET_SR and self._endpoint.still >= 0.6:
            found = ("limit", False)                # never in the middle of something the user says
        if found:
            self._refreshing = True
        return found

    def _refresh(self, why: str, lost: bool, generation: int) -> None:
        """A new recognition under the same open microphone (REFRESH_AFTER) -- what the user's own off-and-on
        did. The old one is closed unread; what it held was nothing (no word had come back)."""
        try:
            if why == "idle":                       # a state, not a fault: told, and nothing opened again
                report = self.on_refresh
                if report is not None:
                    report(why, False)
                return
            if why == "deaf":                       # its words may still be on their way
                time.sleep(UNHEARD_GRACE)
            with self._lock:
                if not self._recording or generation != self._generation or self._words:
                    return
                self._generation += 1
                fresh = self._generation
            try:
                cloud, fast = self._open_recognition(cloud_options(), fresh)
            except Exception as exc:                # noqa: BLE001 -- no network, minutes gone: said, not raised
                import sys
                print(f"ear: could not open the recognition again ({why}): {exc}", file=sys.stderr, flush=True)
                self._next_try = time.monotonic() + RETRY_AFTER
                return
            with self._lock:
                if not self._recording or fresh != self._generation:
                    old = (cloud, fast)             # closed meanwhile: the new one is not wanted
                else:
                    old = (self._cloud, self._fast)
                    self._cloud, self._fast = cloud, fast
                    self._chunks, self._samples, self._words = [], 0, False
                    self._endpoint = Endpoint(*self._endpoint_args[:3], longer=self._endpoint_args[3])
            for stream in old:
                if stream is not None:
                    stream.finish(timeout=0.5)
            if old == (cloud, fast):
                return
            report = self.on_refresh
            if report is not None:
                report(why, lost)
        finally:
            self._refreshing = False

    def _open_recognition(self, opts: dict, generation: int):
        """The service's recognition (and the fast one, when there is one): (answer, words on screen)."""
        import cloud_ear
        if cloud_ear.usage(opts.get("api", "v1"))["left"] <= 0:
            raise cloud_ear.MonthSpent(cloud_ear.spent_message(opts.get("api", "v1")))
        def partial(text: str) -> None:
            self._partial(text, generation)
        cloud = cloud_ear.Stream(opts, TARGET_SR)
        fast = None
        live = opts.get("live")
        if live:
            fast = cloud_ear.Stream({**opts, **live}, TARGET_SR, partial)
        else:
            cloud.on_partial = partial
        return cloud, fast

    def start(self) -> None:
        if self._recording:
            return
        try:
            stream = sd.InputStream(samplerate=TARGET_SR, channels=1,
                                    dtype="float32", device=None,
                                    callback=self._callback)
            stream.start()
        except Exception as exc:  # noqa: BLE001 -- no mic, in use, driver asleep
            raise EarUnavailable(i18n.t("server.ear.error.mic", why=exc)) from exc

        try:
            self.device_name = str(sd.query_devices(stream.device)["name"])
        except Exception:  # noqa: BLE001 -- a name is a nicety
            self.device_name = "default"

        # Opened before recording starts so the first syllable is not lost
        # to a connection being set up. There is nothing behind it: a stream
        # that does not open closes the microphone and says why.
        self._cloud = self._fast = None
        opts = cloud_options()
        with self._lock:
            self._generation += 1
            generation = self._generation
        try:
            self._cloud, self._fast = self._open_recognition(opts, generation)
        except Exception as exc:  # noqa: BLE001 -- no key, no network, no minutes left
            stream.stop()
            stream.close()
            raise EarUnavailable(_unheard(exc)) from exc

        self._endpoint_args = (TARGET_SR, opts.get("silence_rms", 0.005), opts.get("quiet_seconds", 1.3),
                               opts.get("quiet_hanging_seconds", 2.6))
        endpoint = Endpoint(*self._endpoint_args[:3], longer=self._endpoint_args[3])
        with self._lock:
            self._chunks = []
            self._samples = 0
            self._words = False
            self._idle, self._idle_told = 0, False
            self._endpoint = endpoint
            self._recording = True
        self._stream = stream

    def stop(self) -> str:
        """Close the microphone and return what was said. '' means silence."""
        with self._lock:
            self._recording = False
            chunks, self._chunks = self._chunks, []
            self._samples = 0

        stream, self._stream = self._stream, None
        if stream is not None:
            stream.stop()
            stream.close()
        if self.on_level:
            self.on_level(0.0)

        if not chunks:
            for name in ("_cloud", "_fast"):
                stream = getattr(self, name)
                if stream is not None:
                    stream.finish(timeout=0.5)
                    setattr(self, name, None)
            return ""
        audio = np.concatenate(chunks).astype("float32")

        opts = cloud_options()
        live, self._cloud = self._cloud, None
        fast, self._fast = self._fast, None

        def close_unread() -> None:
            for stream in (live, fast):
                if stream is not None:
                    stream.finish(timeout=0.5)

        # The silence gate, kept from the sister program because the reason is still true:
        # a recogniser makes a confident ready-made sentence out of near
        # silence, and a minion answering something nobody said is worse than
        # a minion that heard nothing. Measured before any normalisation --
        # normalising first turns room noise into something shaped like speech.
        gate = opts.get("silence_rms", 0.005)
        rms = float(np.sqrt(np.mean(np.square(audio)))) if audio.size else 0.0
        if rms < gate:
            close_unread()
            return ""

        # Loud enough is not the same as long enough. A knock carries the
        # average over the line while carrying no speech, and that is exactly
        # the input a recogniser invents from.
        floor = gate * 0.6
        speech = voiced_seconds(audio, floor)
        if speech < opts.get("min_speech_seconds", 0.25):
            close_unread()
            return ""

        # Trimmed at a lower bar than the gate: the gate decides whether there
        # is speech at all, this only decides where it starts and stops, and
        # being wrong here removes words.
        audio = trim(audio, floor)

        # The service's answer is the answer -- it has been writing it on screen
        # for the last few seconds.
        if fast is not None:
            # Its job was the screen and the screen is already up to date.
            # Closed rather than read, unless the accurate one came back with
            # nothing -- then the fast one's words are better than silence.
            fast.finish(timeout=1.0)
        if live is None:
            raise EarUnavailable(i18n.t("server.ear.error.failed"))
        heard = live.finish() or (fast.text if fast else "")
        if not heard:
            if live.error:
                # To the error log: the hidden panel's stdout goes nowhere.
                import sys
                print(f"cloud ear failed: {live.error}", file=sys.stderr, flush=True)
                raise EarUnavailable(live.error if getattr(live, "spent", False) else _unheard(live.error))
            return ""
        self.guess = f"google {'+'.join(live.opts.get('languages') or [live.opts.get('language', 'ar-XA')])}"
        keep(audio, heard)
        if invented(heard, opts.get("ignore_phrases")):
            print(f"ignored a known invention: {heard!r}", flush=True)
            return ""
        return heard


def _unheard(why) -> str:
    """What the user is told when the ear could not listen. The service's own words are for the log;
    the screen gets the reason in their terms -- no connection, no minutes left, or it failed."""
    said = str(why)
    import cloud_ear                            # imported where used, as start() does
    if isinstance(why, cloud_ear.MonthSpent):    # its own sentence, already their terms
        return said
    lowered = said.lower()
    if any(word in lowered for word in ("connect", "resolve", "timed out", "timeout",
                                          "unavailable", "network", "getaddrinfo")):
        return i18n.t("server.ear.error.offline")
    return i18n.t("server.ear.error.missed")


EAR = Ear()


def start_listening() -> None:
    EAR.start()


def stop_listening() -> str:
    return EAR.stop()
