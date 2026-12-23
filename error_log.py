"""Where the panel's errors go when nobody is watching a console.

Launched with pythonw there is no console, and run.py used to send stderr to os.devnull. Every
traceback on a friend's machine was therefore thrown away at the moment it happened, and arrived with nothing behind it. Now stderr goes to a file here, capped, on this machine.

Two halves, kept apart on purpose:

- `open_stream` writes the raw log. It stays local and is never sent anywhere by this module.
- `report` is what a person may choose to pass on: the last lines, with the things that are
  theirs taken out -- the Windows user folder, the panel's token, API keys. What carries the
  report out (a button, a mail, a server) is a separate decision and is not made here.
"""
from __future__ import annotations

import os
import re
import time
import io
from pathlib import Path
from typing import TextIO
import instance

ROOT = Path(__file__).resolve().parent
PATH = instance.state_dir() / "logs" / "errors.log"
CAP = 512 * 1024          # one old file is kept beside it, so the log never passes twice this
LINES = 200               # a report carries the end of the log, where the failure is

# Each pattern is something that is the person's, not the program's.
_SCRUB = [
    # C:\Users\<name>\ and /c/Users/<name>/ -- the name is often their real one, and Windows
    # lets it hold a space (), so it runs to the next separator, not the next space.
    (re.compile(r"(?i)([a-z]:[\\/]+users[\\/]+|/[a-z]/users/|/home/)[^\\/\"'\r\n]+"), r"\1…"),
    # The panel's own address carries a token that opens it.
    (re.compile(r"(?i)(token=)[^&\s\"']+"), r"\1…"),
    (re.compile(r"(?i)(https?://(?:127\.0\.0\.1|localhost)(?::\d+)?/[^\s\"']*#)[^&\s\"']+"),
     r"\1…"),
    # OAuth responses and copied diagnostics commonly spell credentials as JSON or key=value.
    # In JSON (and a printed dict) a quote closes the name before the colon.
    (re.compile(r"(?i)((?:refresh|access|id)_token[\"']?\s*[=:]\s*[\"']?)[^\s,;&\"'}]+"), r"\1…"),
    (re.compile(r"(?i)(bearer\s+)[a-z0-9._~+/=-]+"), r"\1…"),
    # Anthropic / OpenAI style keys, Google API keys, Google service-account private keys.
    (re.compile(r"sk-[A-Za-z0-9_-]{16,}"), "sk-…"),
    (re.compile(r"AIza[0-9A-Za-z_-]{30,}"), "AIza…"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S),
     "[private key]"),
    # A support report does not need the person's address. Keep the domain shape useful for diagnosis.
    (re.compile(r"(?i)\b[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@([a-z0-9-]+(?:\.[a-z0-9-]+)+)\b"),
     r"…@\1"),
]


def scrub(text: str) -> str:
    for pattern, replacement in _SCRUB:
        text = pattern.sub(replacement, text)
    return text


class _CappedStream(io.TextIOBase):
    """A line-buffered text stream that keeps the current and previous file within `cap`."""

    def __init__(self, path: Path, cap: int) -> None:
        self.path = path
        self.cap = max(1, int(cap))
        self._stream = open(path, "a", encoding="utf-8", errors="replace", buffering=1)

    def writable(self) -> bool:
        return True

    def fileno(self) -> int:
        return self._stream.fileno()

    def flush(self) -> None:
        self._stream.flush()

    def close(self) -> None:
        if not self.closed:
            try:
                super().close()       # TextIOBase flushes before it marks this wrapper closed
            finally:
                self._stream.close()

    def write(self, text: str) -> int:
        if self.closed:
            raise ValueError("I/O operation on closed file")
        original = len(text)
        raw = text.encode("utf-8", errors="replace")
        if len(raw) > self.cap:
            raw = raw[-self.cap:]
            text = raw.decode("utf-8", errors="ignore")
            raw = text.encode("utf-8")
        self._stream.flush()
        try:
            size = self.path.stat().st_size
        except FileNotFoundError:
            size = 0
        if size and size + len(raw) > self.cap:
            self._stream.close()
            os.replace(self.path, self.path.with_suffix(self.path.suffix + ".1"))
            self._stream = open(self.path, "a", encoding="utf-8", errors="replace", buffering=1)
        self._stream.write(text)
        return original


def open_stream(path: Path = PATH, cap: int = CAP) -> TextIO:
    """The file stderr becomes. Rolled over once it passes `cap`, so it cannot fill a disk."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        if path.stat().st_size > cap:
            os.replace(path, path.with_suffix(path.suffix + ".1"))
    except FileNotFoundError:
        pass
    stream = _CappedStream(path, cap)
    stream.write(f"--- started {time.strftime('%Y-%m-%d %H:%M:%S')} ---\n")
    return stream


def report(path: Path = PATH, lines: int = LINES) -> str:
    """The end of the log, scrubbed. Empty when nothing has gone wrong yet."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return ""
    return scrub("\n".join(text.splitlines()[-lines:]))
