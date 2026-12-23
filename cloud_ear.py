r"""The ear's words: Google's recogniser. ear.py holds the microphone; this is what hears.

It is the only ear. The user's voice leaves the machine for every turn.

Why it was brought in at all. Measured on twenty-three real clips, a local
model takes exactly one language per recording, so a German word inside an
Arabic sentence comes back spelled out in Arabic letters -- "Umwelt"
(environment) was heard as "أموال" (money). Chirp 3 asked for Arabic kept the
German word in its own script, in three clips of twenty-three.

It reuses the service account the voices already use -- same file, same
project, one extra role. The region is Europe.
"""

from __future__ import annotations

import base64
import io
import queue
import json
import sys
import threading
import wave
from pathlib import Path

import i18n
import instance
import voice_gate

ROOT = Path(__file__).resolve().parent
KEY = instance.state_dir() / "google-tts.json"
SCOPE = "https://www.googleapis.com/auth/cloud-platform"

_credentials = None
_minting = threading.Lock()


# One ledger for every instance on this machine: Google prices the minutes "per 1 month / account",
# so separate ledgers, each under its ceiling, can add up past the free hour. Older per-instance
# files are read once into this one (OLD_LEDGERS) and left where they are.
LEDGER = instance.shared_dir() / "usage-speech.json"
OLD_LEDGERS = tuple(instance.state(i) / "usage-speech.json" for i in (*instance.ALL, *instance.TRIALS))
# On Google's pricing page the "0 to 60 minutes free" row belongs to the
# Speech-to-Text **V1** API only. The **V2** Standard recognition table starts at
# $0.016 a minute from the first second and has no free row at all.
#
# So the free allowance is a fact about the API version, and it is read per call
# rather than assumed once.
# https://cloud.google.com/speech-to-text/pricing
#
# V1 without data logging is the dearer of the two V1 rows after the free
# hour ($0.024 against $0.016), and it is the one we want: the cheaper row
# is cheaper because Google keeps the audio to improve its products, and
# what goes through this ear is the user's own voice.
FREE_MINUTES = {"v1": 60, "v2": 0}
USD_PER_MINUTE = {"v1": 0.024, "v2": 0.016}
BUDGET_MINUTES = 50          # paid minutes a month, on top of anything free
_ledger_lock = threading.Lock()


def _month() -> str:
    import datetime
    return datetime.date.today().strftime("%Y-%m")


def _ceiling(api: str) -> float:
    """Minutes this month before the ear refuses: the free hour, if the API
    version has one, plus the paid minutes the user is willing to buy."""
    return FREE_MINUTES.get(api, 0) + BUDGET_MINUTES


def _book() -> dict:
    """The ledger, under _ledger_lock. The first time there is none, the per-instance old ledgers are
    added up into it, month by month -- the minutes they counted were spent on the same account."""
    try:
        return json.loads(LEDGER.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    book: dict = {}
    for old in OLD_LEDGERS:
        try:
            months = json.loads(old.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for month, seconds in months.items():
            if not month.startswith("_"):
                book[month] = float(book.get(month, 0.0)) + float(seconds)
    if book:
        book["_note"] = "added up from each edition's own ledger on first use (02.10.2026); those files are left as they were"
        _write(book)
    return book


def _write(book: dict) -> None:
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    tmp = LEDGER.with_suffix(".tmp")
    tmp.write_text(json.dumps(book, indent=1), encoding="utf-8")
    tmp.replace(LEDGER)


def usage(api: str = "v1") -> dict:
    """Minutes spent this month, what they cost, and what is left.

    Without a counter nothing stops the ear and nothing says how much has
    gone; the cost could only be assembled from log files afterwards.

    The month's minutes are one number, but the price of them is not: the
    ledger does not record which API version each clip went through, so this
    prices the whole month at today's setting. Right after a switch that is
    an approximation, and it says so here rather than pretending otherwise.
    """
    with _ledger_lock:
        book = _book()
    spent = float(book.get(_month(), 0.0)) / 60.0
    free = FREE_MINUTES.get(api, 0)
    paid = max(0.0, spent - free)
    ceiling = _ceiling(api)
    return {"minutes": round(spent, 2), "api": api,
            "free": free, "paid": round(paid, 2),
            "usd": round(paid * USD_PER_MINUTE.get(api, 0.0), 2),
            "left": round(max(0.0, ceiling - spent), 2),
            "percent": min(100, int(spent / ceiling * 100))}


def spent_message(api: str = "v1", spent: float | None = None) -> str:
    """The sentence for a month whose minutes are gone. There is no other ear behind this one,
    so it says the ear is off until the month turns, and that writing still works."""
    if spent is None:
        spent = usage(api)["minutes"] * 60
    ceiling = _ceiling(api)
    return i18n.t("server.ear.month-spent", used=f"{spent / 60:.0f}", ceiling=f"{ceiling:.0f}",
                  free=FREE_MINUTES.get(api, 0), paid=BUDGET_MINUTES)


class _Locked:
    """The ledger held by this thread *and* this process. Several instances can run at once
    and share the one file, so a thread lock alone let two of them read the same number and each
    write its own sum over the other's. The lock is a byte of a file next to the ledger,
    taken with the system's own call; a process that dies drops it with its handle."""

    def __enter__(self):
        _ledger_lock.acquire()
        try:
            LEDGER.parent.mkdir(parents=True, exist_ok=True)
            self._file = open(LEDGER.with_suffix(".lock"), "a+b")
            if sys.platform == "win32":
                import msvcrt
                self._file.seek(0)
                for _ in range(100):                  # LK_LOCK gives up after ten seconds on its own
                    try:
                        msvcrt.locking(self._file.fileno(), msvcrt.LK_LOCK, 1)
                        break
                    except OSError:
                        continue
                else:
                    raise CloudEarError("speech ledger stayed locked")
            else:
                import fcntl
                fcntl.flock(self._file.fileno(), fcntl.LOCK_EX)
        except BaseException:
            if getattr(self, "_file", None):
                self._file.close()
            _ledger_lock.release()
            raise
        return self

    def __exit__(self, *exc):
        try:
            if sys.platform == "win32":
                import msvcrt
                self._file.seek(0)
                msvcrt.locking(self._file.fileno(), msvcrt.LK_UNLCK, 1)
            self._file.close()
        finally:
            _ledger_lock.release()


def _charge(seconds: float, api: str = "v1", sent: bool = False) -> None:
    """Count a clip before it is sent, and refuse when the month is spent. `sent`: it has gone
    already (the end of a live connection) -- counted whatever the month says, never refused.
    A negative `sent` charge gives back what was reserved and not used."""
    with _Locked():
        book = _book()
        month = _month()
        spent = float(book.get(month, 0.0))
        ceiling = _ceiling(api)
        if not sent and spent + seconds > ceiling * 60:
            raise MonthSpent(spent_message(api, spent))
        book[month] = max(0.0, spent + seconds)
        _write(book)


def _reserve(seconds: float, api: str = "v1") -> int:
    """Take up to `seconds` whole seconds from the month before they are sent, and say how many were
    taken -- fewer than asked when that is all that is left. Refused (MonthSpent) when not one is."""
    with _Locked():
        book = _book()
        month = _month()
        spent = float(book.get(month, 0.0))
        left = int(_ceiling(api) * 60 - spent)
        if left < 1:
            raise MonthSpent(spent_message(api, spent))
        taken = min(int(seconds), left)
        book[month] = spent + taken
        _write(book)
        return taken


class CloudEarError(RuntimeError):
    """Anything that stopped Google from answering. Always recoverable: the
    model on this machine is still loaded and still works."""


class MonthSpent(CloudEarError):
    """The month's minutes are gone. Its own kind, so the ear knows it without reading the words --
    they are in their language now, and it used to look for in them."""


def _token() -> str:
    from google.auth.transport.requests import Request
    from google.oauth2 import service_account

    if not KEY.exists():
        raise CloudEarError(i18n.t("server.ear.error.no-key-file"))

    global _credentials
    # Locked for the same reason the voices lock it: refreshing clears the
    # token, goes to the network and puts it back, and a second thread reading
    # that gap sends "Bearer None" -- which comes back as a 401 and looks like
    # a permissions problem.
    with _minting:
        if _credentials is None:
            _credentials = service_account.Credentials.from_service_account_file(
                str(KEY), scopes=[SCOPE])
        if not _credentials.valid:
            _credentials.refresh(Request())
        token = _credentials.token
    if not token:
        raise CloudEarError(i18n.t("server.ear.error.no-token"))
    return token


def _wav(audio, rate: int) -> bytes:
    """The float samples we recorded, as a wav file in memory.

    Sent as a real wav rather than raw samples so the service reads the rate
    and the width from the header. Getting that wrong is silent: the audio is
    accepted and transcribed as something spoken at the wrong speed.
    """
    import numpy as np

    buf = io.BytesIO()
    with wave.open(buf, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes((np.clip(audio, -1.0, 1.0) * 32767).astype("<i2").tobytes())
    return buf.getvalue()


def _post(url: str, body: dict, seconds: float):
    """One request, with the two failures that are worth naming named."""
    import requests

    try:
        reply = requests.post(url, json=body, timeout=max(20.0, seconds * 2),
                              headers={"Authorization": f"Bearer {_token()}"})
    except Exception as exc:                      # noqa: BLE001 - any network fault
        raise CloudEarError(str(exc)) from exc
    if reply.status_code != 200:
        raise CloudEarError(f"{reply.status_code}: {reply.text[:160]}")
    return reply.json()


def _v1_language(opts: dict) -> str:
    """The language code to ask V1 for.

    V2 takes a list and understands `ar-XA`, the pan-Arabic code. V1 takes
    exactly one code and does not know `ar-XA` at all -- it answers 400. A
    minion configured before the switch still carries the V2 code, so it is
    translated here rather than left to fail at the first sentence.

    `ar-SA` and not `ar-SY`, for a Syrian speaker too: measured on one voice,
    `ar-SY` mangled a long clip badly and is not offered the better
    models at all -- asking for `latest_long` with it comes back refused.
    """
    named = opts.get("language_v1")
    if named:
        return named
    first = (opts.get("languages") or ["ar-SA"])[0]
    return "ar-SA" if first.lower() in ("ar-xa", "ar") else first


def _transcript(payload: dict) -> str:
    """The words out of a reply, in the shape both versions happen to share."""
    parts = []
    for result in payload.get("results", []):
        best = (result.get("alternatives") or [{}])[0]
        if best.get("transcript"):
            parts.append(best["transcript"].strip())
    return " ".join(parts).strip()


def _hear_v1(audio, opts: dict, rate: int) -> tuple[str, str]:
    """One clip through the V1 recogniser.

    V1 is here for one reason: it is the only version with a free hour a
    month. It is not the better ear, and that was measured on their own voice
    before the switch rather than discovered afterwards (four clips):
    chirp_3 caught a German word inside an Arabic sentence and V1 wrote a
    different Arabic word in its place. What V1 does is cost nothing.

    Two things V1 needs that V2 did not. It takes one language, not a list --
    a list of alternatives exists but is a different field and changes the
    result. And the model has to suit the length: latest_long keeps a long
    sentence whole, latest_short drops everything after the first clause on
    anything longer than a few seconds. Measured, both of them.
    """
    import numpy as np

    lang = _v1_language(opts)
    model = opts.get("cloud_model_v1", "latest_long")
    host = opts.get("host_v1", "speech.googleapis.com")
    seconds = len(audio) / rate
    _charge(seconds, "v1")
    raw = (np.clip(audio, -1.0, 1.0) * 32767).astype("<i2").tobytes()
    payload = _post(
        f"https://{host}/v1/speech:recognize",
        {"config": {"encoding": "LINEAR16", "sampleRateHertz": rate,
                    "languageCode": lang, "audioChannelCount": 1,
                    "enableAutomaticPunctuation": True,
                    **({"model": model} if model else {})},
         "audio": {"content": base64.b64encode(raw).decode("ascii")}},
        seconds)
    return _transcript(payload), f"google v1 {model} {lang}"


def hear(audio, opts: dict, rate: int) -> tuple[str, str]:
    """Transcribe one clip. Returns the text and a line for the turn record."""
    import requests

    if opts.get("api", "v1") == "v1":
        return _hear_v1(audio, opts, rate)

    project = json.loads(KEY.read_text(encoding="utf-8"))["project_id"]
    where = opts.get("location", "eu")
    langs = opts.get("languages") or [opts.get("language", "ar-XA")]
    model = opts.get("cloud_model", "chirp_3")

    import numpy as np
    _charge(len(audio) / rate, "v2")
    url = (f"https://{where}-speech.googleapis.com/v2/projects/{project}"
           f"/locations/{where}/recognizers/_:recognize")
    body = {
        "config": {"model": model, "languageCodes": langs, "autoDecodingConfig": {}},
        "content": base64.b64encode(_wav(audio, rate)).decode("ascii"),
    }
    try:
        reply = requests.post(url, json=body, timeout=20,
                              headers={"Authorization": f"Bearer {_token()}"})
    except Exception as exc:                      # noqa: BLE001 - any network fault
        raise CloudEarError(str(exc)) from exc
    if reply.status_code != 200:
        raise CloudEarError(f"{reply.status_code}: {reply.text[:160]}")

    parts = []
    for result in reply.json().get("results", []):
        best = (result.get("alternatives") or [{}])[0]
        if best.get("transcript"):
            parts.append(best["transcript"].strip())
    return " ".join(parts).strip(), f"google {model} {'+'.join(langs)}"


PRE_ROLL = 0.5         # seconds of quiet kept back and sent ahead of the voice: the first syllable
HANG_ON = 0.8          # seconds still sent after the last loud block: the tail of the last word
CLOSE_AFTER = 2.0      # seconds with nothing to send before the connection is closed
CHARGE_STEP = 10       # seconds counted at a time while a connection runs
ONSET = 0.12           # seconds of their voice (voice_gate) in the lead-in before a connection opens
# How long their voice takes to be known as one (voice_gate.SUSTAIN, then ONSET): the lead-in is held that much
# longer, so PRE_ROLL of quiet still goes ahead of their first syllable.
DECIDE = voice_gate.SUSTAIN * voice_gate.FRAME + ONSET


class Stream:
    """A live recognition, fed while the user is still talking.

    This is the part the user asked for from the start: words on screen as they are
    said, not a wait after the user stops. It is also the part that cannot be done
    with the model on this machine -- whisper reads a whole clip and decides,
    which is why cutting one into pieces (measured three lengths) never
    once gave back the same words. A streaming recogniser is a different shape
    of model, built to answer before the sentence is over and to revise itself
    as more arrives.

    Audio goes in from the microphone thread and must never block it, so it
    lands on a queue and a worker does the talking. Partial text comes back
    the other way through `on_partial`, which is the panel's own event stream.
    """

    def __init__(self, opts: dict, rate: int, on_partial=None) -> None:
        self.opts = opts
        self.rate = rate
        self.on_partial = on_partial
        self._audio: "queue.Queue" = queue.Queue()
        self._done = threading.Event()
        self._settled: list[str] = []      # what the service called final
        self._draft = ""                   # what it is still thinking about
        self.error: str = ""
        self.spent = False                      # the error is the month's minutes being gone
        # Only the voice goes over. Every second sent is paid, silence too, so
        # a block below the silence bar is held back (the last PRE_ROLL seconds of
        # them, so the first syllable is not cut), the voice goes with HANG_ON seconds after it for
        # the tail of the last word, and a connection with nothing to send for CLOSE_AFTER is closed.
        # The next sound opens another; what the earlier ones heard is kept (_settled).
        # Loud is not a voice (typing with it open sent every second): voice_gate.py decides.
        self.bar = float(opts.get("silence_rms", 0.005))
        self._gate = voice_gate.VoiceGate(rate, self.bar)
        self._held: list = []           # (block, seconds of voice in it) not sent, newest last: the lead-in
        self._held_samples = 0
        self._fed = 0                   # samples seen from the microphone
        self._open_until = -1           # through this sample, blocks go over even if quiet
        self._closing = False           # the microphone side is finished (None was queued)
        self._client = None             # one client for every connection of this stream
        self.connections = 0            # how many were opened: for the measure, and the tests
        self._worker = threading.Thread(target=self._run, name="cloud-ear", daemon=True)
        self._worker.start()

    # ---- from the microphone thread -------------------------------------

    def feed(self, block) -> None:
        """Hand over one block of float samples. Called on the audio thread:
        it measures, queues and returns, and does no conversion or network work."""
        if self._done.is_set():
            return
        self._fed += len(block)
        voice = self._gate.speech(block) if len(block) else 0.0
        if self._fed <= self._open_until:                  # going: the tail of their last words
            self._audio.put(block)
            if voice:
                self._open_until = self._fed + int(HANG_ON * self.rate)
            return
        self._held.append((block, voice))
        self._held_samples += len(block)
        while self._held and self._held_samples - len(self._held[0][0]) >= (PRE_ROLL + DECIDE) * self.rate:
            self._held_samples -= len(self._held.pop(0)[0])
        if voice and self._recent_voice() >= ONSET - 1e-9:   # the user started: the lead-in goes first
            for held, _ in self._held:
                self._audio.put(held)
            self._held, self._held_samples = [], 0
            self._open_until = self._fed + int(HANG_ON * self.rate)

    def _recent_voice(self) -> float:
        """Seconds of voice in the last PRE_ROLL of the lead-in -- not all of it: over the longer lead-in,
        scattered key presses added up to a start (fast typing, 17 s sent in ten minutes became 70)."""
        voice = samples = 0.0
        for block, was in reversed(self._held):
            if samples >= PRE_ROLL * self.rate:
                break
            voice += was
            samples += len(block)
        return voice

    def finish(self, timeout: float = 6.0) -> str:
        """Close the microphone side and wait for the last words."""
        self._done.set()
        self._audio.put(None)
        self._worker.join(timeout)
        return self.text

    @property
    def alive(self) -> bool:
        """Still listening: not closed, and its connection has not ended (with or without an error)."""
        return not self._done.is_set()

    @property
    def text(self) -> str:
        parts = [*self._settled, self._draft]
        return " ".join(p for p in parts if p).strip()

    # ---- the worker ------------------------------------------------------

    def _blocks(self, first):
        """One connection's audio, as 16-bit bytes: `first`, then the queue, until the microphone is
        finished (None) or nothing has come for CLOSE_AFTER seconds. Paid for before it goes: up to
        CHARGE_STEP seconds are reserved ahead of the first block and again whenever what is sent
        would pass what is reserved -- refused when the month is spent, so nothing goes unpaid. When
        the connection ends, what was sent is settled to the second and the unused part of the last
        reservation given back -- the pricing page (read): "Each request is rounded up to
        the nearest increment of 1 seconds". Paying up front matters: otherwise the first seconds of
        every connection go before the month is looked at, and a spent month still lets short
        sentences through."""
        import math
        import numpy as np
        api = self.opts.get("api", "v1")
        sent = charged = 0
        block = first
        try:
            while True:
                if sent + len(block) > charged:
                    try:
                        charged += _reserve(CHARGE_STEP, api) * self.rate
                    except MonthSpent as exc:
                        self.error, self.spent = str(exc), True
                        return
                    if sent + len(block) > charged:       # the last seconds of the month: not enough
                        self.error, self.spent = spent_message(api), True
                        return
                sent += len(block)
                yield (np.clip(block, -1.0, 1.0) * 32767).astype("<i2").tobytes()
                try:
                    block = self._audio.get(timeout=CLOSE_AFTER)
                except queue.Empty:
                    return
                if block is None:
                    self._closing = True
                    return
        finally:
            back = charged // self.rate - math.ceil(sent / self.rate)
            if back:
                _charge(-back, api, sent=True)

    def _requests(self, recognizer: str, config, first):
        from google.cloud.speech_v2.types import cloud_speech as cs

        yield cs.StreamingRecognizeRequest(recognizer=recognizer, streaming_config=config)
        for audio in self._blocks(first):
            yield cs.StreamingRecognizeRequest(audio=audio)

    def _requests_v1(self, first):
        """Audio only. V1's helper takes the config as its own argument and
        puts the opening request together itself -- unlike V2, where the
        config is the first message on the same stream."""
        from google.cloud.speech_v1.types import cloud_speech as c1

        for audio in self._blocks(first):
            yield c1.StreamingRecognizeRequest(audio_content=audio)

    def _absorb(self, replies) -> None:
        """Read the service's stream of guesses.

        Both versions send the same two kinds of thing -- a piece it has
        settled on, and a draft it may still revise -- so this is written
        once and handed whichever stream is open.
        """
        last = ""
        for reply in replies:
            for result in reply.results:
                best = (result.alternatives[0].transcript
                        if result.alternatives else "")
                if not best:
                    continue
                if result.is_final:
                    self._settled.append(best.strip())
                    self._draft = ""
                else:
                    self._draft = best.strip()
            # Only when there is something new to show. The service opens
            # with an empty result, and an empty line arriving on screen
            # reads as the panel having lost what the user just said.
            now = self.text
            if self.on_partial and now and now != last:
                last = now
                self.on_partial(now)

    def _run(self) -> None:
        """A connection for each stretch of their voice, until the microphone side is finished."""
        try:
            while not self._closing:
                first = self._audio.get()           # nothing is sent, or paid, while the user is quiet
                if first is None:
                    return
                if self.spent:
                    return
                self.connections += 1
                if self.opts.get("api", "v1") == "v1":
                    self._run_v1(first)
                else:
                    self._run_v2(first)
                if self._draft:                     # a connection closed on a word still in draft
                    self._settled.append(self._draft)
                    self._draft = ""
                if self.spent:
                    return
        except Exception as exc:                  # noqa: BLE001 -- any fault
            # Never fatal. The clip is still in memory and the model on this
            # machine is still loaded, so the caller falls back to it.
            self.error = str(exc)
        finally:
            self._done.set()

    def _run_v1(self, first) -> None:
        """Live recognition on V1 -- the version with the free hour.

        V1 has no regional endpoint of its own here and no endpointing
        control; what it does have is `single_utterance`, left off, because
        a turn of their is often two sentences with a breath between them and
        V1 would close the stream on the breath.
        """
        from google.cloud.speech_v1 import SpeechClient
        from google.cloud.speech_v1.types import cloud_speech as c1
        from google.oauth2 import service_account

        lang = _v1_language(self.opts)
        model = self.opts.get("cloud_model_v1", "latest_long")

        if self._client is None:
            self._client = SpeechClient(
                credentials=service_account.Credentials.from_service_account_file(
                    str(KEY), scopes=[SCOPE]))
        client = self._client
        config = c1.StreamingRecognitionConfig(
            config=c1.RecognitionConfig(
                # Explicit for the same reason as V2: the samples go over raw
                # with no wav header, and a wrong rate is transcribed rather
                # than refused.
                encoding=c1.RecognitionConfig.AudioEncoding.LINEAR16,
                sample_rate_hertz=self.rate,
                audio_channel_count=1,
                language_code=lang,
                enable_automatic_punctuation=True,
                **({"model": model} if model else {})),
            interim_results=True)
        self._absorb(client.streaming_recognize(config, self._requests_v1(first)))

    def _run_v2(self, first) -> None:
        from google.api_core.client_options import ClientOptions
        from google.cloud.speech_v2 import SpeechClient
        from google.cloud.speech_v2.types import cloud_speech as cs
        from google.oauth2 import service_account

        where = self.opts.get("location", "eu")
        langs = self.opts.get("languages") or [self.opts.get("language", "ar-XA")]
        model = self.opts.get("cloud_model", "chirp_3")
        project = json.loads(KEY.read_text(encoding="utf-8"))["project_id"]

        if self._client is None:
            self._client = SpeechClient(
                credentials=service_account.Credentials.from_service_account_file(
                    str(KEY), scopes=[SCOPE]),
                client_options=ClientOptions(
                    api_endpoint=f"{where}-speech.googleapis.com"))
        client = self._client

        config = cs.StreamingRecognitionConfig(
            config=cs.RecognitionConfig(
                # Explicit rather than auto-detected: the samples go over
                # raw, with no wav header to read the rate from, and a
                # wrong rate is silent -- the audio is accepted and
                # transcribed as speech at the wrong speed.
                explicit_decoding_config=cs.ExplicitDecodingConfig(
                    encoding=cs.ExplicitDecodingConfig.AudioEncoding.LINEAR16,
                    sample_rate_hertz=self.rate,
                    audio_channel_count=1),
                language_codes=langs,
                model=model),
            streaming_features=cs.StreamingRecognitionFeatures(
                interim_results=True,
                # How eagerly the service decides a sentence has ended.
                # Not a timer on how often it writes -- that belongs to
                # the model, measured at 4.3 seconds for chirp_3
                # against 0.28 for `long` on the same audio -- but a
                # shorter setting closes segments sooner, and a closed
                # segment is written down.
                endpointing_sensitivity=getattr(
                    cs.StreamingRecognitionFeatures.EndpointingSensitivity,
                    self.opts.get("endpointing")
                    or "ENDPOINTING_SENSITIVITY_UNSPECIFIED")))

        recognizer = f"projects/{project}/locations/{where}/recognizers/_"
        self._absorb(client.streaming_recognize(
            requests=self._requests(recognizer, config, first)))
