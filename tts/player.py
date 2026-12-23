"""Audio playback with an instant stop.

Written around interruption from the start. v0.3 only needs "stop talking now"
(you pressed the hotkey, or you closed the app mid-sentence), but barge-in in
a later version needs exactly the same thing: cut the voice in well under
200 ms. That is why the audio is written to the device in small blocks and the
stop flag is checked between them, instead of handing the whole clip to
`sd.play` and hoping.
"""

from __future__ import annotations

import threading
from collections.abc import Callable

import numpy as np

from audio_lib import sd   # loaded after the panel is up

BLOCK = 1024          # frames per write -- ~43 ms at 24 kHz, so stop feels instant
STOP_LATENCY_MS = 60  # measured: stop() to silence, with abort()
#: How long the device stays open after a clip, waiting for the next one. A reply is
#: said piece by piece, and opening and closing the device for each cost 0.38-0.46 s of silence
#: between every two pieces (measured: 0.05 s of audio took 0.43, 0.51 and 0.50 s to play) -- the
#: long stop heard at every full stop. Open once, kept while pieces follow, closed when they end.
HOLD_S = 1.0


class Player:
    def __init__(self) -> None:
        self._stop = threading.Event()
        self._lock = threading.Lock()      # one clip at a time; a second call waits
        self._playing = False
        self._thread: threading.Thread | None = None
        self._stream = None                # the device, kept open between the pieces of one reply
        self._stream_for = None            # (rate, device) it was opened with
        self._closer: threading.Timer | None = None
        # A pause, not a stop (barge.py): while it is held, silence goes out in place of the
        # voice, and the voice goes on from the same block when it is let go.
        self._held = threading.Event()
        # Whoever wants each block's peak as it goes out, besides the caller's own meter -- the eye's
        # barge-in gate, which must know how loud the voice is to tell it from them.
        self.tap: Callable[[float], None] | None = None
        # Whose voice the tap listens for: a gate calibrated on another conversation's
        # peaks hears the wrong voice. None: every clip, as before.
        self.tap_owner = None
        # Whose clip is playing now, and who paused it: a pause, a or a stop that names an owner
        # acts on that owner's clip only -- never on a newer voice that took the speaker meanwhile.
        self._owner = None
        self._held_by = None
        #: the clip being played ends where it is, and the caller -- who knows
        # what was said before it -- says it again (`took_back`). None, "piece" or "all".
        self._back: str | None = None
        self._taken_back: str | None = None

    def _theirs(self, owner) -> bool:
        """An order with no owner is for whatever plays (as before); one with an owner, for its clip only."""
        return owner is None or self._owner is None or owner is self._owner

    def hold(self, on: bool, owner=None) -> None:
        """Pause the voice (True) or let it go on (False). A stop lets go of it too. With an owner, a
        pause holds that owner's clip only, and only its owner (or an order with none) lets it go."""
        if on:
            if self._theirs(owner):
                self._held_by = owner
                self._held.set()
        elif owner is None or self._held_by is None or self._held_by is owner:
            self._held_by = None
            self._held.clear()

    def back(self, how: str = "piece", owner=None) -> None:
        """Go back: the clip being played ends now, and `took_back()` after it says how far -- "piece"
        (this sentence again) or "all" (the answer from its start). The device stays open."""
        if self._theirs(owner):
            self._back = "all" if how == "all" else "piece"

    def took_back(self) -> str | None:
        """How far the last clip was sent back (`back`), once; None when it was not."""
        how, self._taken_back = self._taken_back, None
        return how

    @property
    def held(self) -> bool:
        return self._held.is_set()

    def _open(self, rate: int, device):
        """The open device for this rate and device, reusing the one kept from the last clip."""
        if self._closer is not None:
            self._closer.cancel()
            self._closer = None
        if self._stream is not None and self._stream_for == (rate, device):
            return self._stream
        self._close(abort=False)
        stream = sd.OutputStream(samplerate=rate, channels=1, dtype="float32",
                                 blocksize=BLOCK, device=device, latency="low")
        stream.start()
        self._stream, self._stream_for = stream, (rate, device)
        return stream

    def _close(self, *, abort: bool) -> None:
        stream, self._stream, self._stream_for = self._stream, None, None
        if stream is None:
            return
        try:
            # abort() drops what the device has already buffered; a normal close drains it first,
            # which measured ~285 ms of voice after a stop.
            stream.abort() if abort else stream.stop()
        finally:
            stream.close()

    def _close_idle(self) -> None:
        with self._lock:
            self._closer = None
            if not self._playing:
                self._close(abort=False)

    @property
    def is_playing(self) -> bool:
        return self._playing

    def play(self, pcm: np.ndarray, rate: int, *, device=None,
             on_level: Callable[[float], None] | None = None, owner=None) -> float:
        """Play mono float32 audio, blocking. Returns the seconds actually played,
        which is less than the clip length when it was interrupted.

        `on_level` receives the loudness of each block as it goes out, so a UI
        can move with the voice. It is measured here because this is the only
        place that knows what is actually being heard: the audio never reaches
        the browser, so the browser cannot listen to it.
        """
        audio = np.asarray(pcm, dtype=np.float32).reshape(-1, 1)
        played = 0
        self._stop.clear()

        with self._lock:
            self._playing = True
            self._owner = owner
            if self._held_by is not None and self._held_by is not owner:
                self._held_by = None                # another voice's pause does not silence this one
                self._held.clear()
            stopped = False
            try:
                stream = self._open(rate, device)
                hush = np.zeros((BLOCK, 1), dtype=np.float32)
                self._taken_back = None
                for start in range(0, len(audio), BLOCK):
                    # Held: silence at the voice's own pace, so the device neither starves nor
                    # races, and the stop is heard between these blocks as between any others.
                    while self._held.is_set() and not self._stop.is_set() and self._back is None:
                        stream.write(hush)
                        if on_level is not None:
                            on_level(0.0)
                    if self._stop.is_set():
                        stopped = True
                        break
                    if self._back is not None:
                        self._taken_back, self._back = self._back, None
                        break
                    block = audio[start:start + BLOCK]
                    stream.write(block)
                    played += len(block)
                    # Peak, not RMS: speech is spiky, and a meter that
                    # follows the peaks moves the way a voice sounds.
                    peak = float(np.abs(block).max()) if len(block) else 0.0
                    if on_level is not None:
                        on_level(peak)
                    tap = self.tap
                    if tap is not None and (self.tap_owner is None or self.tap_owner is owner):
                        tap(peak)
            except Exception:
                self._close(abort=True)
                raise
            finally:
                self._playing = False
                self._owner = None
            if stopped:
                self._close(abort=True)          # the stop is instant: what is buffered is dropped
            else:
                # Kept open for the next piece; closed if none comes.
                self._closer = threading.Timer(HOLD_S, self._close_idle)
                self._closer.daemon = True
                self._closer.start()

        return played / rate if rate else 0.0

    def play_async(self, pcm: np.ndarray, rate: int, *, device=None) -> threading.Thread:
        """Play without blocking the caller. The dictation loop must never wait
        on a voice: the hotkey has to stay responsive while the minion talks."""
        thread = threading.Thread(target=self.play, args=(pcm, rate),
                                  kwargs={"device": device},
                                  name="tts-player", daemon=True)
        self._thread = thread
        thread.start()
        return thread

    def stop(self, owner=None) -> None:
        """Stop what plays. With an owner: only when that owner's clip is the one playing."""
        if owner is not None and self._owner is not owner:
            return
        self._stop.set()
        self._held.clear()
        self._held_by = None
        self._back = None

    def wait(self, timeout: float | None = None) -> None:
        if self._thread is not None:
            self._thread.join(timeout)


player = Player()   # one output at a time, app-wide
