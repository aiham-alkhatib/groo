r"""A voice recording, heard: the words beside the file, for the minion to read the task out of.

WHY: tasks come as voice notes, and the program has to take one and understand
the task in it.

HOW, AND WHY THIS WAY

The engine reads text, not sound. So a recording goes the road a scanned page goes (extract.py): its
words are written beside it, stamped as ours, and the message names both. The minion reads the task
out of the words, with one rule: nothing is guessed, what is unclear is asked about.

  * Decoded in the page, not here. The window is Chromium, which already opens MP3, M4A/AAC, OGG/Opus,
    WAV and WebM; here there is no decoder at all (the environment has none, and ffmpeg is on
    a developer's machine, not necessarily the user's). So the page hands over 16 kHz mono samples, and nothing is
    downloaded or installed for this.
  * Heard by Google, in pieces under a minute: one request takes a minute at most (Google's own page
    for Chirp 3), and
    long audio otherwise needs a storage bucket. Each piece ends at the quietest moment near the
    limit, so a word is not cut in two.
  * Which Google ear is a setting (`ear.recordings`), laid over the panel's own. Arabic and English in
    one recording is what V1 is measured to lose (the German inside Arabic) and what Chirp 3
    takes a list of languages for -- but V1 is the free hour and Chirp 3 is paid from the first
    second. So the free one is the default.
  * Counted against the same month as the microphone (cloud_ear._charge): a recording is refused
    before it is sent when the minutes are gone, not after.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

import cloud_ear
import extract
import i18n
import today as clock

RATE = 16_000                   # what the page sends and what Google is sent
PIECE = 55.0                    # seconds: under Google's minute, with room for the search below
LOOK_BACK = 15.0                # how far back from the limit a quiet moment is looked for
FRAME = 0.3                     # seconds: the size of the quietest moment
MOST_MINUTES = 20               # a longer recording is refused: the month's minutes are few

AUDIO = {".mp3", ".m4a", ".wav", ".ogg", ".opus", ".aac", ".webm"}

# Recordings are Arabic, English, or both at once. Only what differs from the panel's ear.
DEFAULTS: dict[str, Any] = {"api": "v1", "languages": ["ar-XA", "en-US"], "cloud_model": "chirp_3"}


class Cannot(Exception):
    """Why this recording did not become words, in words the user can act on."""


def options() -> dict:
    """The panel's Google ear, with the recordings' own choices over it (ear.recordings)."""
    import ear
    mine = {**DEFAULTS, **((ear.settings().get("recordings") or {}))}
    return {**ear.cloud_options(), **{k: v for k, v in mine.items() if not k.startswith("_")}}


def samples(raw: bytes) -> np.ndarray:
    """The page's samples: 16-bit little-endian, one channel, 16 kHz."""
    if not raw or len(raw) % 2:
        raise Cannot(i18n.t("server.recording.error.empty"))
    audio = np.frombuffer(raw, dtype="<i2").astype("float32") / 32768.0
    if len(audio) > MOST_MINUTES * 60 * RATE:
        raise Cannot(i18n.t("server.recording.error.long", minutes=MOST_MINUTES))
    return audio


def cut(audio: np.ndarray, rate: int = RATE, piece: float = PIECE) -> list[tuple[int, int]]:
    """Where to cut: pieces no longer than `piece` seconds, each ending at the quietest FRAME in the
    last LOOK_BACK seconds before its limit -- so a word is not split between two requests."""
    most, frame = int(piece * rate), max(1, int(FRAME * rate))
    back = int(min(LOOK_BACK, piece / 2) * rate)
    spans, start = [], 0
    while len(audio) - start > most:
        window = audio[start + most - back:start + most]
        usable = len(window) // frame * frame
        loud = np.sqrt(np.mean(np.square(window[:usable].reshape(-1, frame)), axis=1))
        end = start + most - back + int(np.argmin(loud)) * frame + frame // 2
        spans.append((start, end))
        start = end
    if len(audio) > start:
        spans.append((start, len(audio)))
    return spans


def hear(target: Path, raw: bytes, force: bool = False) -> dict[str, Any]:
    """Hear the recording and write its words beside it (extract.sidecar, stamped as ours)."""
    if target.suffix.lower() not in AUDIO:
        raise Cannot(i18n.t("server.recording.error.not-audio"))
    beside = extract.sidecar(target)
    if beside.is_file():
        head = beside.read_text(encoding="utf-8", errors="replace")[:len(extract.STAMP)]
        if head != extract.STAMP:
            raise Cannot(i18n.t("server.extract.error.name-taken"))
        if not force:
            return {"already": True, "name": beside.name}
    audio = samples(raw)
    opts = options()
    words, silent = [], 0
    for start, end in cut(audio):
        piece = audio[start:end]
        # The same gate as the microphone's: near-silence is not sent, so it is neither paid for nor
        # made into a sentence nobody said.
        if float(np.sqrt(np.mean(np.square(piece)))) < opts.get("silence_rms", 0.005):
            silent += 1
            continue
        try:
            text, _ = cloud_ear.hear(piece, opts, RATE)
        except cloud_ear.MonthSpent as why:
            raise Cannot(str(why)) from None
        except cloud_ear.CloudEarError as why:
            print(f"recording: google failed: {why}", flush=True)
            raise Cannot(i18n.t("server.recording.error.google")) from None
        if text.strip():
            words.append(text.strip())
    if not words:
        raise Cannot(i18n.t("server.recording.error.nothing"))
    seconds = round(len(audio) / RATE)
    langs = opts.get("languages") if opts.get("api") == "v2" else [opts.get("language_v1") or "ar-SA"]
    # The header says what this is, for the minion as much as for them: an ear's hearing, which can be
    # wrong -- a word that does not fit is asked about, not guessed at.
    body = (f"{extract.STAMP}\n"
            f"<!-- source: {target.name} · {clock.today():%d.%m.%Y} · {seconds // 60}:{seconds % 60:02d}"
            f" · {'+'.join(langs or [])} -->\n\n"
            f"# {target.stem}\n\n"
            f"> Transcript of a voice recording, made by speech recognition. A word may be misheard: "
            f"if something does not make sense, ask about it -- do not guess.\n\n"
            + "\n\n".join(words) + "\n")
    beside.write_text(body, encoding="utf-8")
    return {"name": beside.name, "chars": sum(len(w) for w in words), "seconds": seconds,
            "pieces": len(words), "silent": silent}
