r"""How long each part of a turn actually takes.

Phase zero of the performance plan, and it exists because of what this project
kept learning the hard way: a change that looks obviously right is often
measurably nothing. Point size looked like a detail and was erasing the whole
depth gradient; the crest light cost 67% of the frame and changed no pixel; the
thinking swirl looked alive and moved less than the idle breath. Guessing at
performance is the same mistake with a larger bill.

So nothing here optimises anything. It records one line per turn — where the
time went, from the moment you press to the moment the last word is out — and
tools/turns.py reads the distribution back.

⚠️ It is deliberately unable to cost anything. Measuring a claude turn means
running one, and running one spends the user's allowance, so this measures the
conversations the user was going to have anyway. Nothing here starts work of its own.

The marks, in the order they happen:

    press you tapped the ball (always 0)
    mic_open the microphone is actually recording
    speech_end you tapped again — this is your own time, not the app's
    transcribe the words are out of the audio
    spawn the claude process was launched
    ready it answered its first system line -- process start and
                    session resume are done, and only now does it start
                    thinking. THIS is the number the plan is chasing.
    first_text the first words of the reply exist
    first_audio the first sound reaches the speakers
    end the turn is over

Everything is milliseconds from the press. Subtracting two neighbours gives a
stage; that is why they are stored as offsets and not as durations.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any
import instance

ROOT = Path(__file__).resolve().parent
LOG = instance.state_dir() / "logs" / "turns.jsonl"
BOOT_LOG = instance.state_dir() / "logs" / "boot.jsonl"

# Whether any of this is written down.
#
# Everything here exists to answer questions about the program, and none of
# them are questions the person using it has. The lines it writes are a record
# of when the user spoke and for how long -- their own conversations, in a file, for
# nobody's benefit but the build's. So it is off unless someone building it
# turns it on, and off means the file is never created rather than created and
# left empty.
#
# The marks are still taken either way: they cost a dictionary write, they are
# what a crash report would want, and a flag that changes what the program
# *does* rather than what it *records* is a second program to debug.
DEV = os.environ.get("MINION_DEV", "").strip().lower() not in ("", "0", "no", "false")

ORDER = ["press", "mic_open", "speech_end", "transcribe", "spawn",
         "ready", "first_text", "first_audio", "end"]

# The other wait, and the one nobody has ever put a number on: from
# double-clicking the shortcut to a panel that is actually there.
#
# start the process is alive, before it imports anything heavy
# imports numpy, sounddevice, the tts stack -- all of it loaded
# serving the panel's own server is listening
# opened the browser was told to open the address
# page the browser asked for the page (it has finished starting)
# first_frame the scene has been composited once -- the user can see it
#
# Milliseconds from `start`, same as a turn. It crosses two processes, so it
# is wall clock and not perf_counter: the browser can only report the time of
# day, and both sides are reading the same one.
BOOT_ORDER = ["start", "imports", "serving", "opened", "page", "first_frame"]


class Turn:
    """One conversation turn, from the press to the last word."""

    def __init__(self, minion_id: str) -> None:
        self.minion = minion_id
        self._t0 = time.perf_counter()
        self.marks: dict[str, int] = {"press": 0}
        self.facts: dict[str, Any] = {}

    def mark(self, name: str) -> None:
        """Stamp a stage. The first stamp of a name wins: `first_text` means
        the first one, and a reply is many text events."""
        if name not in self.marks:
            self.marks[name] = round((time.perf_counter() - self._t0) * 1000)

    def note(self, **facts: Any) -> None:
        """Anything that explains a number: how long the audio was, how many
        characters were spoken, whether the model had to load in this turn."""
        self.facts.update(facts)

    # ---- reading it back -------------------------------------------------

    def stages(self) -> dict[str, int]:
        """Durations rather than offsets — what a human actually wants to see."""
        out: dict[str, int] = {}
        previous = None
        for name in ORDER:
            if name not in self.marks:
                continue
            if previous is not None:
                out[f"{previous}->{name}"] = self.marks[name] - self.marks[previous]
            previous = name
        return out

    def close(self) -> dict[str, Any]:
        self.mark("end")
        record = {
            "at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "minion": self.minion,
            "marks": self.marks,
            "stages": self.stages(),
            **self.facts,
        }
        if not DEV:
            return record
        try:
            LOG.parent.mkdir(exist_ok=True)
            with LOG.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        except OSError:
            # A turn must never fail because its stopwatch could not write.
            pass
        return record


class Boot:
    """One launch of the panel, from the process starting to the first frame.

    A single object for the whole run, unlike a Turn: there is only ever one
    startup. It writes its line when the page reports back, and if the page
    never does -- the browser did not open, the user closed it first -- nothing is
    written at all. A launch that was never seen is not a launch worth timing.
    """

    def __init__(self) -> None:
        self._t0 = time.time()
        self.marks: dict[str, int] = {"start": 0}
        self.facts: dict[str, Any] = {}
        self._closed = False

    def begin(self, t0: float) -> None:
        """Move the zero back to when the process really started.

        This object is built when `timing` is first imported, and by then a
        good part of the import cost being measured has already been paid --
        so the launcher takes the time on its very first line and hands it
        here. Without this the largest stage measures itself as nearly free.
        """
        self._t0 = t0

    def mark(self, name: str, at: float | None = None) -> None:
        """Stamp a stage. `at` is a wall-clock time for a stamp that happened
        somewhere else -- in the browser, which has no access to this clock."""
        if name not in self.marks:
            self.marks[name] = round(((at or time.time()) - self._t0) * 1000)

    def note(self, **facts: Any) -> None:
        self.facts.update(facts)

    def stages(self) -> dict[str, int]:
        out: dict[str, int] = {}
        previous = None
        for name in BOOT_ORDER:
            if name not in self.marks:
                continue
            if previous is not None:
                out[f"{previous}->{name}"] = self.marks[name] - self.marks[previous]
            previous = name
        return out

    def close(self) -> None:
        # Once. The page reloads whenever the user refreshes it, and the second
        # frame of the day is not a startup.
        if self._closed or "first_frame" not in self.marks or not DEV:
            return
        self._closed = True
        record = {
            "at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "marks": self.marks,
            "stages": self.stages(),
            "total_ms": self.marks["first_frame"],
            **self.facts,
        }
        try:
            BOOT_LOG.parent.mkdir(exist_ok=True)
            with BOOT_LOG.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        except OSError:
            pass


boot = Boot()
