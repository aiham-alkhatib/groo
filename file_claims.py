"""Which open session is editing which file in the turn it is running.

The claim is by FILE, between every seat, of the same minion
or of two different ones. A seat claims a file when its edit of it is
let through, and every claim of a seat goes when its turn ends. So "another session is editing it"
means exactly: another seat changed this file in the turn it is running now. A file it changed in a
turn that has ended is not held -- that is what the siblings line is for.

What the one asking is told about the other is not decided here (hub.conflict_card): of its own minion,
the conversation's topic; of another minion, its name and the file and nothing else, because the wall
between minions keeps privacy.

HONEST LIMITS. Only the edits that pass through the gate are seen: a shell command that writes a file
is not. And only the panel's own sessions take part -- an editor the user has open is not one of them.

Pure: no disk, no panel. The clock and the waiting are the only moving parts.
"""
from __future__ import annotations

import os
import threading
import time
from pathlib import PurePath


#: Claude's tools that change a file, and what each calls it. Measured live through the SDK
#: worker: a PreToolUse hook on Edit sees `file_path` absolute, the
#: engine waits for it 120 s and goes on, and a deny leaves the file untouched and tells the model why.
WRITERS = {"Edit": "file_path", "Write": "file_path", "MultiEdit": "file_path", "NotebookEdit": "notebook_path"}
MATCHER = "|".join(WRITERS)

#: How long a seat is kept waiting on another, from its edit to the answer: under the gate hook's own
#: 590 s, so the panel answers first and says why (action_gate.TTL is the same number for the same reason).
WAIT = 540


def target(tool: str, tool_input) -> str:
    """The file a writing tool is about to change, as the engine spelled it; '' for anything else."""
    field = WRITERS.get(str(tool or ""))
    value = tool_input.get(field) if field and isinstance(tool_input, dict) else None
    return value if isinstance(value, str) else ""


def key(path: str, cwd: str = "") -> str:
    """One spelling per file: made absolute against the session's folder, links followed, and the
    case folded where the file system ignores it -- `Plan.md` and `plan.md` are one file on Windows."""
    raw = str(path or "")
    if cwd and not os.path.isabs(raw):
        raw = os.path.join(cwd, raw)
    return os.path.normcase(os.path.realpath(raw))


def name(path: str) -> str:
    """What a card may say of a file: its name, never where it is."""
    return PurePath(str(path).replace("\\", "/")).name


class Claims:
    def __init__(self, clock=time.monotonic) -> None:
        self.clock = clock
        # The one lock of the claims, and the signal that one was let go. Public: the hub's conflict
        # cards (hub._file_conflict) wait on the same condition, so a release wakes them too.
        self.changed = threading.Condition()
        self._held: dict[str, dict[str, float]] = {}      # seat -> {file key: when it was claimed}

    def holder(self, seat: str, file: str) -> str | None:
        """The other seat holding this file (its key), the first to have claimed it; None if free."""
        with self.changed:
            others = [(files[file], who) for who, files in self._held.items() if who != seat and file in files]
            return min(others)[1] if others else None

    def claim(self, seat: str, file: str) -> str | None:
        """Take the file for this seat's turn -- or, when another seat holds it, leave it and say who.
        One step under one lock, so two seats asking at once cannot both be told it is free."""
        with self.changed:
            other = self.holder(seat, file)
            if other is None:
                self._held.setdefault(seat, {}).setdefault(file, self.clock())
            return other

    def take(self, seat: str, file: str) -> None:
        """Hold it although another seat does: the user said."""
        with self.changed:
            self._held.setdefault(seat, {}).setdefault(file, self.clock())

    def wait_free(self, seat: str, file: str, timeout: float) -> bool:
        """The user said: until no other seat holds the file, then take it -- True. False when the
        time ran out first, and then nothing is taken."""
        end = self.clock() + max(0.0, timeout)
        with self.changed:
            while self.holder(seat, file) is not None:
                left = end - self.clock()
                if left <= 0:
                    return False
                self.changed.wait(min(left, 1.0))
            self._held.setdefault(seat, {}).setdefault(file, self.clock())
            return True

    def release(self, seat: str) -> list[str]:
        """Its turn ended: every file it held is free. Returns what it held."""
        with self.changed:
            gone = list(self._held.pop(seat, {}))
            if gone:
                self.changed.notify_all()
            return gone

    def held(self, seat: str) -> list[str]:
        with self.changed:
            return list(self._held.get(seat, {}))
