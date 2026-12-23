"""Speech synthesis backends: Google's, and nothing else.

Google Cloud TTS speaks (Chirp 3 HD). Gemini is Google's too and stays in the
menu, speaking only when the user picks it. Microsoft's Amany, the standby
through edge-tts, went with the local ear: its MP3 decoder came
with that model.

Gemini is a plain HTTPS POST that returns raw 16-bit PCM, so the standard
library covers the whole path.
"""

from __future__ import annotations

import base64
import copy
import json
import re
import threading
import time
import urllib.error
import urllib.request
from datetime import date
from collections import deque
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import budget
from . import config
from .config import ROOT, settings
import instance

DEFAULTS = {
    # google, not gemini: Gemini free tier allows ten requests
    # a *day* and one answer costs two or three, so it ran dry after three to
    # five replies and stopped mid-sentence. It stays in the menu -- it speaks
    # only when the user picks it themselves, never as the default and never as a
    # standby anyone falls into.
    "backend": "google",
    "model": "gemini-3.1-flash-tts-preview",
    "voice": "Kore",
    "style": ("Say this sentence naturally, in its own language and dialect, in a warm "
              "and calm tone, as if talking to a friend:"),
    "max_chars": 600,
    "timeout_seconds": 60,
}

ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

# The free tier allows ten requests a minute for this model. Splitting a reply
# into sentences means one answer costs several of them, so the ceiling is
# reachable in normal use -- and a 429 costs a round trip to discover. We count
# our own requests and stop before the wall instead of walking into it.
FREE_TIER_RPM = 10
_recent: deque[float] = deque()
_recent_lock = threading.Lock()


def _take_slot(limit: int) -> None:
    """Claim one request against the per-minute allowance."""
    now = time.monotonic()
    with _recent_lock:
        while _recent and now - _recent[0] > 60:
            _recent.popleft()
        if len(_recent) >= limit:
            raise QuotaReached("وصلنا سقف الطلبات بالدقيقة",
                               retry_after=60 - (now - _recent[0]))
        _recent.append(now)


def _retry_after(detail: str) -> float:
    """Google puts the wait in the message text: "Please retry in 43.4s"."""
    match = re.search(r"retry in ([0-9.]+)s", detail)
    return float(match.group(1)) if match else 0.0
RETRY_CODES = {500, 502, 503, 504}   # transient; anything else is our mistake
QUOTA_CODE = 429                     # a wall, not a hiccup -- never retried


class QuotaReached(RuntimeError):
    """The service will take more requests, just not yet. Kept apart from a
    real failure because the answer is different: wait a moment or hand this
    piece to the standby -- never tell the user the voice is broken."""

    def __init__(self, message: str, retry_after: float = 0.0) -> None:
        super().__init__(message)
        self.retry_after = retry_after


# One credential for the whole program, not one per backend object.
#
# get_backend() builds a fresh instance every call, and hub calls it once a
# turn -- so a per-instance credential meant signing a JWT and making a round
# trip to Google's token endpoint before every single reply. It was invisible
# in every probe, because a probe holds one backend and warms it; it was most
# of the two seconds before the user heard a first word. The token is good for an
# hour and belongs to the file it was read from, not to whoever happens to be
# holding a backend at the time.
_credentials = None
_minting = threading.Lock()


class _Unauthenticated(RuntimeError):
    """A 401 from Google, which is retryable exactly once. Private: outside
    this module every failure is a TTSError."""


class TTSError(RuntimeError):
    """Synthesis failed. The caller stays silent rather than crashing the app --
    a dictation tool that dies because a voice service hiccuped is worse than
    one that simply does not speak."""


@dataclass
class Speech:
    pcm: np.ndarray          # mono float32 in [-1, 1]
    rate: int
    backend: str
    voice: str
    request_seconds: float   # how long the service took

    @property
    def seconds(self) -> float:
        return len(self.pcm) / self.rate if self.rate else 0.0


def options() -> dict:
    """TTS settings with the documented defaults filled in."""
    return {**DEFAULTS, **(settings() or {})}


def api_key() -> str:
    """The user's Google AI Studio key.

    Never a literal in the code and never in a file: the environment first (a developer's
    override), then the key the user gave the program, kept in Windows' store (keystore). What is
    said when there is none names no file and no folder -- it is read on a screen.
    """
    import os

    import keystore

    key = (os.environ.get("GOOGLE_API_KEY") or "").strip()
    if key:
        return key
    try:
        key = keystore.get("gemini")
    except keystore.KeyStoreError:
        key = ""
    if key:
        return key
    raise TTSError("No Gemini key yet. Add your key in Settings to use this voice.")


class GeminiBackend:
    """Primary voice. Returns PCM ready to play -- no decoder needed."""

    name = "gemini"

    def __init__(self, opts: dict | None = None) -> None:
        self.opts = opts or options()
        self.voice = self.opts["voice"]
        self.model = self.opts["model"]

    def synthesize(self, text: str) -> Speech:
        prompt = f"{self.opts['style']}\n{text}" if self.opts.get("style") else text
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {
                    "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": self.voice}}
                },
            },
        }
        _take_slot(int(self.opts.get("requests_per_minute", FREE_TIER_RPM)))
        url = f"{ENDPOINT.format(model=self.model)}?key={api_key()}"
        started = time.perf_counter()
        data = self._post(url, payload)
        took = time.perf_counter() - started

        try:
            part = data["candidates"][0]["content"]["parts"][0]["inlineData"]
            raw = base64.b64decode(part["data"])
        except (KeyError, IndexError, ValueError) as exc:
            raise TTSError(f"Unexpected response shape from Gemini: {exc}") from exc

        pcm = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
        return Speech(pcm=pcm, rate=_rate_from_mime(part.get("mimeType", "")),
                      backend=self.name, voice=self.voice, request_seconds=took)

    def _post(self, url: str, payload: dict) -> dict:
        body = json.dumps(payload).encode("utf-8")
        timeout = self.opts["timeout_seconds"]
        last: Exception | None = None

        for attempt in range(2):   # one retry: the failures worth retrying are brief
            request = urllib.request.Request(
                url, data=body, headers={"Content-Type": "application/json"},
                method="POST")
            try:
                with urllib.request.urlopen(request, timeout=timeout) as response:
                    return json.load(response)
            except urllib.error.HTTPError as exc:
                # Long enough to keep the quota id and retry hint: truncating at 300
                # cut off exactly the field that says when it can be used again.
                detail = exc.read().decode("utf-8", "replace")[:900]
                if exc.code == QUOTA_CODE:
                    # Not a failure: the allowance refills. Say when.
                    raise QuotaReached("سقف الطلبات", _retry_after(detail)) from exc
                last = TTSError(f"Gemini returned {exc.code}: {detail}")
                if exc.code not in RETRY_CODES:
                    raise last from exc
            except urllib.error.URLError as exc:
                last = TTSError(f"Could not reach Gemini: {exc.reason}")
            except TimeoutError as exc:
                last = TTSError(f"Gemini timed out after {timeout}s")
            if attempt == 0:
                time.sleep(2)

        raise last if last else TTSError("Synthesis failed for an unknown reason")


# A run of Latin letters long enough to be a word, with the quotes and the
# punctuation that belong to it. Three letters is the bar on purpose: "B2" and
# "ok" are read acceptably by the Arabic voice and are not worth changing
# speaker for, while "Akkusativ" is not.
_GERMAN_RUN = re.compile(
    r"[\"“”«‘’']?"
    r"[A-Za-zÄÖÜäöüß]{3,}"
    r"(?:[\s\-’'][A-Za-zÄÖÜäöüß]+)*"
    r"[\"“”»‘’'!?.,]?")


# Anything a voice can actually pronounce. A piece without one of these is
# punctuation and nothing else.
_SPEAKABLE = re.compile(r"[0-9A-Za-zÀ-ɏ؀-ۿ]")


def _trim_silence(pcm: "np.ndarray", floor: float = 0.004) -> "np.ndarray":
    """The same clip without the silence at either end.

    A low bar on purpose: this is cutting quiet, not deciding where speech
    starts. Being wrong here clips a breath off a word."""
    loud = np.where(np.abs(pcm) > floor)[0]
    if not len(loud):
        return pcm[:0]
    return pcm[loud[0]:loud[-1] + 1]


#: The pauses a spoken piece keeps: shortened, not removed.
#: Measured on Chirp 3: 0.49 s at a full stop, 0.16-0.25 s at a comma, 0.55 s before the
#: first word. A PAUSE is quiet longer than MIN_PAUSE_S; shorter quiet is inside the words (the hold
#: before a ت "t" or a ك "k") and taking it out garbles them, so it stays.
#: With nothing left of the pauses the speech sounded wrong, so a pause keeps PAUSE_SHARE of its length, never more than
#: PAUSE_MAX_S -- a full stop 0.49 -> 0.25 s, a comma 0.16-0.25 -> 0.08-0.13 s, so the two still sound
#: different -- and a piece ends on TAIL_S of quiet: pieces are cut at sentence ends, and the device
#: now plays them back to back, so this is the stop between two sentences. Nothing before the first word.
LEAD_S = 0.0
TAIL_S = 0.22
PAUSE_SHARE = 0.5
PAUSE_MAX_S = 0.25
MIN_PAUSE_S = 0.10
QUIET = 0.01        # below this a sample is heard as a pause (the same bar the measurement used)


def tighten(pcm: "np.ndarray", rate: int, *, lead: float = LEAD_S, tail: float = TAIL_S,
            share: float = PAUSE_SHARE, most: float = PAUSE_MAX_S,
            floor: float = QUIET, min_pause: float = MIN_PAUSE_S) -> "np.ndarray":
    """The same clip with its pauses shortened: `lead` seconds of quiet before the first sound, exactly
    `tail` after the last, and any quiet run inside longer than `min_pause` cut to `share` of itself
    but no more than `most`. Only quiet is removed, so no sound is cut, and the joins are between two
    near-silent samples."""
    if not rate or not len(pcm):
        return pcm
    loud = np.abs(pcm) > floor
    idx = np.where(loud)[0]
    if not len(idx):
        return pcm          # nothing heard: not ours to decide it is nothing
    offset = max(0, idx[0] - int(rate * lead))
    body = pcm[offset:idx[-1] + 1]
    ending = np.zeros(int(rate * tail), dtype=pcm.dtype)
    gaps = np.where(np.diff(idx) > int(rate * min_pause) + 1)[0]
    parts, at = [], 0
    for g in gaps:
        start, end = idx[g] + 1 - offset, idx[g + 1] - offset      # the quiet run [start, end)
        keep = min(int((end - start) * share), int(rate * most))
        half = keep // 2
        parts.append(body[at:start + half])
        at = end - (keep - half)
    parts.append(body[at:])
    parts.append(ending)
    return np.concatenate(parts)


def tightened(speech: "Speech") -> "Speech":
    """A Speech with its pauses shortened (tighten). The same object back when nothing changes."""
    raw, rate = getattr(speech, "pcm", None), getattr(speech, "rate", 0)
    if not isinstance(raw, np.ndarray) or not rate:
        return speech
    pcm = tighten(raw, rate)
    if len(pcm) == len(raw):
        return speech
    out = copy.copy(speech)
    out.pcm = pcm
    return out


def _voice_spans(text: str) -> list[tuple[str, bool]]:
    """Cut a line into runs, each marked True where German should be spoken.

    A German phrase inside an Arabic sentence -- usually
    in quotes, because the user is being taught the word -- is read by the Arabic
    voice with Arabic sounds. It is the one thing a language tutor cannot get
    wrong: the word the user is learning is the word the user mishears.

    An Arabic voice reading Latin letters is not a bug in the voice, it is
    what it was asked to do. So the line is split and each part goes to the
    voice that can say it.
    """
    spans: list[tuple[str, bool]] = []
    at = 0
    for run in _GERMAN_RUN.finditer(text):
        if run.start() > at:
            spans.append((text[at:run.start()], False))
        spans.append((run.group(), True))
        at = run.end()
    if at < len(text):
        spans.append((text[at:], False))
    # A piece with nothing but punctuation in it is not a piece: sent on its
    # own it is read as the name of the mark, and an answer said
    # "full stop" out loud. It belongs to the words beside it -- a full stop
    # after a German word is that word's full stop -- so it is folded into the
    # neighbour rather than dropped, which would take the pause with it.
    kept: list[list] = []
    for part, german in spans:
        if not part.strip():
            continue
        if not _SPEAKABLE.search(part) and kept:
            kept[-1][0] += part
            continue
        kept.append([part, german])
    # A leading orphan has no previous neighbour, so it joins the next one.
    if len(kept) > 1 and not _SPEAKABLE.search(kept[0][0]):
        kept[1][0] = kept[0][0] + kept[1][0]
        kept.pop(0)
    # Stripped, because the space between two pieces is now made of audio and
     # not of text: a leading space made the voice take a run-up before the
     # first word, measured at 0.63s of silence in front of one Arabic piece.
    return [(part.strip(), german) for part, german in kept if part.strip()]         or [(text, False)]


# How a reply is cut into pieces, per service. The rule is the same for all
# of them -- the first piece has to play for at least as long as the second
# one takes to make, or there is silence between them -- and the numbers
# differ because the services do. Measured.
CHUNKING = {
    # 0.63 s fixed plus 0.008 a character: ten characters already pay for the
    # next piece, so the floor is low and the first word stays early.
    "google": {"first_min": 16, "first_max": 28, "max_chars": 110},
    # 2.2 s before it has said anything plus 0.034 a character, against audio
    # that runs at about ten characters a second. A piece under thirty-three
    # characters is slower to make than to play, hence the floor on the first
    # one -- and it worked: 54 characters instead of 5, with the first word no
    # later than before, measured on real turns.
    #
    # max_chars matters as much. At 140 the second piece takes 6.9 s
    # to make while the first plays for 5.4, and the difference is the gap the user
    # could still hear after everything else was fixed. Eighty keeps every
    # piece able to pay for the next one.
    "gemini": {"first_min": 45, "first_max": 70, "max_chars": 80},
}
DEFAULT_CHUNKING = {"first_min": 0, "first_max": 28, "max_chars": 110}


def chunking_for(backend) -> dict:
    return CHUNKING.get(getattr(backend, "name", ""), DEFAULT_CHUNKING)


class GoogleBackend:
    """Google Cloud Text-to-Speech — Chirp 3: HD, thirty Arabic voices.

    A different product from the Gemini API, with its own project, its own
    credentials and its own free allowance. Two things about it are not
    negotiable and are enforced here:

    1. **It refuses API keys.** Cloud TTS wants a service account, so the app
       reads a JSON key file that the user creates and drops in place. The file is
       never opened for anything else and never leaves the machine.
    2. **It never spends money.** Every request is counted against the monthly
       free allowance *before* it is sent (see budget.py). When the allowance
       is gone the request is refused here, and the caller falls back to a
       voice that costs nothing.

    ar-XA is Modern Standard Arabic, not Syrian — it reads the dialect as
    written, which is clearer than the standby but less native than Gemini.
    """

    name = "google"
    ENDPOINT = "https://texttospeech.googleapis.com/v1/text:synthesize"
    SCOPE = "https://www.googleapis.com/auth/cloud-platform"
    DEFAULT_VOICE = "ar-XA-Chirp3-HD-Achernar"

    def __init__(self, opts: dict | None = None) -> None:
        self.opts = opts or options()
        google = self.opts.get("google") or {}
        self.voice = google.get("voice") or self.DEFAULT_VOICE
        # A second voice for the German inside an Arabic answer. Empty for
        # everyone but the language tutor, and empty means the old behaviour exactly: one
        # request, one voice, no splitting.
        self.german_voice = google.get("german_voice") or ""
        self.rate = float(google.get("speaking_rate", 1.0))
        # And a slower one for it, for the reason the German voice exists at
        # all: the German in an answer is the part the user is being taught, so it
        # is the part that has to be heard clearly rather than in passing.
        # Zero means "same as the rest".
        self.german_rate = float(google.get("german_rate", 0.0))
        # The credential is module-level; see _credentials above.

    # ---- credentials ----------------------------------------------------

    def _token(self) -> str:
        import os

        path = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS") or str(instance.state_dir() / "google-tts.json")
        # Windows hides known extensions, so renaming a downloaded key to
        # "google-tts.json" quietly produces "google-tts.json.json". Accept it
        # rather than let a hidden character cost an evening.
        if not Path(path).exists() and Path(str(path) + ".json").exists():
            path = str(path) + ".json"
        if not Path(path).exists():
            raise TTSError(
                "ملف حساب غوغل مش موجود. حطّه بـ google-tts.json بمجلد البرنامج.")
        try:
            from google.auth.transport.requests import Request
            from google.oauth2 import service_account
        except ImportError as exc:
            # Say which module, not which package: google-auth pulls its
            # transport from `requests`, and a message naming the wrong one
            # sends you to reinstall something that is already installed.
            missing = getattr(exc, "name", "") or str(exc)
            raise TTSError(f"خلفية غوغل بدها حزمة ناقصة: {missing}") from exc

        global _credentials
        # Still locked: two pieces are synthesized at once, and refreshing is
        # not thread safe -- google-auth clears the token, goes to the network,
        # and fills it back in, so the other thread can read the gap and send
        # "Bearer None". That came back as a 401 and looked like a
        # permissions problem.
        with _minting:
            if _credentials is None:
                _credentials = service_account.Credentials.from_service_account_file(
                    path, scopes=[self.SCOPE])
            if not _credentials.valid:
                _credentials.refresh(Request())
            token = _credentials.token

        if not token:
            raise TTSError("غوغل ما أعطى توكن — الحساب أو الصلاحية مش مضبوطة")
        return token

    # ---- speech ---------------------------------------------------------

    def synthesize(self, text: str) -> Speech:
        # Split first, because the free allowance is per voice family: charging
        # a German span to the Arabic voice would spend an allowance that was
        # never touched and leave the other one looking untouched when it was.
        spans = _voice_spans(text) if self.german_voice else [(text, False)]
        # Counted before it is sent. If this raises, nothing was requested and
        # nothing can be charged.
        for part, german in spans:
            budget.reserve(self.german_voice if german else self.voice, len(part))
        try:
            return self._request(spans)
        except _Unauthenticated:
            global _credentials
            # One retry, and only for 401: a token can go stale for reasons
            # that have nothing to do with the account -- a refresh that raced,
            # or a clock that drifted (this machine has done that before). The
            # credential is thrown away so the retry mints a new one rather
            # than resending the one that was just refused. Twice and it is a
            # real authentication problem, which is worth saying out loud.
            with _minting:
                _credentials = None
            try:
                return self._request(spans)
            except _Unauthenticated as exc:
                raise TTSError(f"غوغل رفض التوكن مرتين: {exc}") from exc

    def _request(self, spans: list[tuple[str, bool]]) -> Speech:
        if len(spans) > 1:
            # Same person, other language: Chirp 3 carries the same voice names
            # across locales, so Leda reading German is still Leda. The pieces
            # are joined back into one answer, so the switch is heard as them
            # quoting a German word and not as a second speaker arriving.
            pieces = [self._say(part, german) for part, german in spans]
            rate = pieces[0].rate
            # Each request comes back with its own run-up and run-out, and
            # stacked end to end those become a pause in the middle of a
            # sentence -- heard as a long wait after a colon, and
            # measured as 0.83s of silence inside one line. Trimmed off and
            # replaced with one short gap, the length of a breath rather than
            # the length of two recordings meeting.
            gap = np.zeros(int(rate * 0.07), dtype=np.float32)
            joined = []
            for index, piece in enumerate(pieces):
                if index:
                    joined.append(gap)
                joined.append(_trim_silence(piece.pcm))
            return Speech(pcm=np.concatenate(joined),
                          rate=rate, backend=self.name,
                          voice=self.voice,
                          request_seconds=sum(p.request_seconds for p in pieces))
        return self._say(spans[0][0], spans[0][1])

    def _say(self, text: str, german: bool = False) -> Speech:
        voice = self.german_voice if german else self.voice
        payload = {
            "input": {"text": text},
            "voice": {"languageCode": voice.split("-Chirp")[0], "name": voice},
            # LINEAR16 comes back as PCM we can play directly -- no decoder,
            # and no quality lost to a second compression.
            "audioConfig": {
                "audioEncoding": "LINEAR16", "sampleRateHertz": 24000,
                "speakingRate": (self.german_rate if german and self.german_rate
                                 else self.rate)},
        }
        request = urllib.request.Request(
            self.ENDPOINT,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json",
                     "Authorization": f"Bearer {self._token()}"},
            method="POST")

        started = time.perf_counter()
        try:
            with urllib.request.urlopen(request, timeout=self.opts["timeout_seconds"]) as response:
                data = json.load(response)
        except urllib.error.HTTPError as exc:
            budget.refund(voice, len(text))          # nothing was synthesized
            detail = exc.read().decode("utf-8", "replace")[:400]
            if exc.code == 401:
                raise _Unauthenticated(detail) from exc
            raise TTSError(f"غوغل رجّع {exc.code}: {detail}") from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            budget.refund(voice, len(text))
            raise TTSError(f"ما قدرت أوصل لغوغل: {exc}") from exc
        took = time.perf_counter() - started

        raw = base64.b64decode(data.get("audioContent", ""))
        if not raw:
            budget.refund(voice, len(text))
            raise TTSError("غوغل رجّع صوت فاضي")
        # LINEAR16 arrives as a WAV: skip the header rather than trust its size.
        if raw[:4] == b"RIFF":
            index = raw.find(b"data")
            raw = raw[index + 8:] if index > 0 else raw[44:]

        pcm = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
        return Speech(pcm=pcm, rate=24_000, backend=self.name,
                      voice=voice, request_seconds=took)


# ElevenLabs was here. It was the best Levantine voice of the
# four and it is gone for one reason: it is the only one a person has to buy a
# key for before the panel will speak at all. Google has a free tier, Gemini
# has a free tier. A backend nobody can use without a card is a support
# question, not a feature. (Amany, keyless and uncapped, went.)
BACKENDS = {"google": GoogleBackend, "gemini": GeminiBackend}


def get_backend(name: str | None = None):
    opts = options()
    chosen = (name or opts["backend"]).lower()
    if chosen not in BACKENDS:
        raise TTSError(f"Unknown TTS backend '{chosen}'. Known: {', '.join(BACKENDS)}")
    return BACKENDS[chosen](opts)


# Which voice takes over when one stops working. Every step in this chain
# costs nothing. A paid voice is never reached by accident -- only by the user choosing it.
# No automatic switch away from Google Cloud: silent switching meant the user could not tell
# which voice was talking, and a voice you cannot identify is worse than a
# voice that stops. If it fails or its free allowance runs out, the panel says so and
# stays quiet. The one entry below is for Gemini when the user picked it.
STANDBY: dict[str, str] = {"gemini": "google"}


def warm_credentials() -> None:
    """Mint the token before it is needed, at startup, off the hot path.

    Sharing one credential took 1.3 s off every turn but the first, which still
    pays the full 2.0 s to sign a JWT and ask Google for a token. Doing it
    while the panel is opening costs nobody anything -- the token is good for
    an hour, and the first thing the user says will not be in the first second.

    Silent on failure: a missing key is a problem for the first reply to
    report, not for startup to crash on.
    """
    def mint() -> None:
        try:
            get_backend("google")._token()
        except Exception:  # noqa: BLE001 -- warming is best effort, always
            pass

    threading.Thread(target=mint, name="tts-warm", daemon=True).start()


def standby_for(backend) -> str | None:
    """Which backend takes over when this one fails or runs out."""
    return STANDBY.get(getattr(backend, "name", ""))


def remember_backend(name: str) -> None:
    """Persist the chosen voice, leaving every other setting and every comment
    in the file untouched."""
    config.remember("backend", name)


def usage(limit: int | None = None) -> dict:
    """How much of the per-minute allowance is gone, and when it frees up.

    Counted from our own requests, not from anything the service tells us --
    the service only speaks up once it is already refusing.
    """
    if limit is None:
        limit = int(options().get("requests_per_minute", FREE_TIER_RPM))
    now = time.monotonic()
    with _recent_lock:
        while _recent and now - _recent[0] > 60:
            _recent.popleft()
        used = len(_recent)
        oldest = _recent[0] if _recent else None
    return {
        "used": used,
        "limit": limit,
        "percent": round(used / limit * 100) if limit else 0,
        "frees_in": round(60 - (now - oldest), 1) if oldest is not None else 0,
    }


def _rate_from_mime(mime: str) -> int:
    """Gemini reports its sample rate in the mime type (audio/L16;rate=24000).
    Read it rather than assume it -- a model change that moves to 16 kHz would
    otherwise play back at the wrong speed and sound like a different person."""
    for chunk in mime.split(";"):
        chunk = chunk.strip()
        if chunk.startswith("rate="):
            try:
                return int(chunk.split("=", 1)[1])
            except ValueError:
                break
    return 24_000
