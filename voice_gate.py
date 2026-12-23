"""Which blocks of the open microphone are their voice -- the only ones that go to Google.

; after a sitting of ~40 minutes with the
microphone open:. Loudness alone let everything through while the user typed: measured
on ten minutes of synthetic typing, 600 of 600 seconds would have gone, and 600 of a room a
little louder than the usual one (rms 0.008). Three checks now:

1. Long enough: SUSTAIN frames of FRAME in a row above the bar. A key or a click is one or two; a
   syllable is more.
2. Above the room: the bar rises to FLOOR_TIMES the quietest frames of the last FLOOR_SECONDS.
3. Speech: webrtcvad (MIT, from WebRTC; 2.0.14.post1, its sha256 matched PyPI's, read first) says the
   chunk's frames are a voice: what is counted is capped by its yeses. Without it, the first two only.

All three, through cloud_ear.Stream, measured on 45 real clips (357 s): every voiced stretch kept, ten
minutes of typing 0 s, of fast typing 15.5 s, either room 0 s, forty minutes of silence 0 s.
"""
from __future__ import annotations

from collections import deque

import numpy as np

FRAME = 0.02            # seconds: the unit the checks count in (webrtcvad takes 10, 20 or 30 ms)
CHUNK = 5               # frames decided together (0.1 s): the same answer for blocks of any size
SUSTAIN = 6             # frames in a row above the bar before they count as a voice: 120 ms
FLOOR_SECONDS = 10.0    # the room is measured over this much of the latest audio
FLOOR_PCT = 5           #... as its quietest frames
FLOOR_TIMES = 3.0       # and a voice is this much above them
FLOOR_LEAST = 25        # frames before the room is trusted at all (half a second)
VAD_MODE = 1            # webrtcvad's 0-3: 1 measured best of the four with the checks above


def _vad(rate: int):
    if VAD_MODE is None or rate not in (8000, 16000, 32000, 48000):
        return None
    try:
        import webrtcvad
        return webrtcvad.Vad(VAD_MODE)
    except Exception:                        # noqa: BLE001 -- missing: loudness and length still hold
        return None


class VoiceGate:
    """Fed every block in order, on the audio thread: cheap, no network, no waiting."""

    def __init__(self, rate: int, bar: float) -> None:
        self.rate = rate
        self.bar = bar
        self.frame = max(1, int(rate * FRAME))
        self.chunk = self.frame * CHUNK
        self._rest = np.zeros(0, dtype="float32")
        self._levels: deque = deque(maxlen=int(FLOOR_SECONDS / FRAME))
        self._run = 0
        self._vad = _vad(rate)

    @property
    def checks_speech(self) -> bool:
        return self._vad is not None

    def speech(self, block, over: float = 0.0) -> float:
        """Seconds of their voice that this block completed (0.0: none). Decided a CHUNK at a time, whatever
        size the microphone hands over -- a small block may complete none, and its chunk counts with the
        block that does. `over`: a bar the voice must also be above."""
        audio = np.asarray(block, dtype="float32")
        if len(self._rest):
            audio = np.concatenate([self._rest, audio])
        chunks = len(audio) // self.chunk
        self._rest = audio[chunks * self.chunk:].copy()
        return sum(self._decide(audio[i * self.chunk:(i + 1) * self.chunk], over) for i in range(chunks))

    def _decide(self, chunk, over: float) -> float:
        frames = chunk.reshape(-1, self.frame)
        levels = np.sqrt(np.mean(np.square(frames), axis=1))
        floor = float(np.percentile(self._levels, FLOOR_PCT)) if len(self._levels) >= FLOOR_LEAST else 0.0
        self._levels.extend(levels.tolist())
        bar = max(self.bar, FLOOR_TIMES * floor, over)
        counted = 0
        for level in levels:
            if level >= bar:
                self._run += 1
                if self._run >= SUSTAIN:
                    counted += SUSTAIN if self._run == SUSTAIN else 1
            else:
                self._run = 0
        if not counted or self._vad is None:
            return counted * FRAME
        # Capped by webrtcvad's yeses over the chunk's frames. Asked only for a chunk that counted: fed every
        # frame, or frame by frame on the run, fast typing went from 15 to 70 seconds in ten minutes.
        pcm = (np.clip(frames, -1.0, 1.0) * 32767).astype("<i2")
        said = sum(self._is_speech(pcm[i]) for i in range(len(pcm)))
        return min(counted, said) * FRAME

    def _is_speech(self, frame) -> bool:
        try:
            return bool(self._vad.is_speech(frame.tobytes(), self.rate))
        except Exception:                    # noqa: BLE001 -- a frame it will not take is not a voice
            return False
