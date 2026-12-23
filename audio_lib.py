"""The sound library (sounddevice), loaded after the panel is up rather than before.

Measured of the server's 1.2 s start, 0.6 s was this one import, and nothing on the first
page needs it -- the mic and the speaker are used seconds later, when the user talks or a reply is read.
So `warm()` loads it on a side thread once the panel is serving, and whoever needs it first before
that simply waits for the same import (one lock, loaded once).

`sd` is the library, looked up on first use: `sd.InputStream` works as it did with the module,
and a test can still patch `ear.sd.InputStream`.
"""
from __future__ import annotations

import threading
from typing import Any

_lock = threading.Lock()
_module: Any = None


def load() -> Any:
    global _module
    if _module is None:
        with _lock:
            if _module is None:
                import sounddevice
                _module = sounddevice
    return _module


def loaded() -> bool:
    return _module is not None


def warm() -> None:
    """Load it now, on a side thread. Started by run.py once the panel serves."""
    threading.Thread(target=load, name="audio-warm", daemon=True).start()


class _Lazy:
    def __getattr__(self, name: str) -> Any:
        return getattr(load(), name)


sd = _Lazy()
