r"""Who is working right now, one entry per minion.

WHY THIS FILE EXISTS: the panel had one worker. `Hub.busy` was a single lock,
`_cancel` a single event and `_active_task` a single id, so a second minion asked while the first was
still going was answered with "في مينيون عم يحكي هلق" ("a minion is talking right now") -- and a stop
meant "stop everything". Every
one of those is the same mistake in a different place: one global for something that was never one.

WHAT A RUN IS
  One minion answering one thing. Its id IS the task's id, so nothing new has to be correlated
  later: the journal, the events and the run all say the same number.

WHAT IS STILL SHARED, AND WHY
  The speaker. There is one sound card and one person in front of it, so the voice stays global and
  only the minion on screen is spoken aloud -- that rule predates this file and is not a
  concurrency limit. And one minion still answers one thing at a time: a session is a conversation
  with a process, and two turns into the same conversation at once is not concurrency, it is two
  people talking over each other. So the lock moved from the panel to the minion; it did not vanish.

LIFECYCLE
  RUNNING -> COMPLETED | FAILED | CANCELLED, with WAITING_FOR_USER in the middle whenever the minion
  has asked something and cannot go on until it is answered. CANCELLED is only ever set by an
  explicit stop or a fatal condition. Nothing about the screen -- switching minion, reloading the
  page, the event stream dropping and coming back -- reaches this file at all.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field

RUNNING = "running"
WAITING_FOR_USER = "waiting_user"
WAITING_PERMISSION = "waiting_permission"
COMPLETED = "completed"
FAILED = "failed"
CANCELLED = "cancelled"

#: A run in one of these is over. Everything else is still somebody's work.
DONE = frozenset({COMPLETED, FAILED, CANCELLED})


@dataclass
class Run:
    """One minion answering one thing."""

    id: str
    minion: str
    cancel: threading.Event = field(default_factory=threading.Event)
    state: str = RUNNING
    question: str | None = None      # the note id of the card it is waiting on
    detail: str = ""
    turn: object = None              # the stopwatch, per run and not per panel
    started: float = field(default_factory=time.time)

    @property
    def working(self) -> bool:
        return self.state not in DONE

    def as_event(self) -> dict:
        return {"run_id": self.id, "minion": self.minion, "run_state": self.state,
                "question_id": self.question, "since": self.started}


class Runs:
    """The registry. Every method is safe to call from any thread, which is the point of it."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._runs: dict[str, Run] = {}          # minion -> its current run
        self._workers: dict[str, threading.Lock] = {}

    # ---- the per-minion worker ------------------------------------------

    def worker(self, minion: str) -> threading.Lock:
        """This minion's lock. Two minions hold two different locks, which is the whole change."""
        with self._lock:
            return self._workers.setdefault(minion, threading.Lock())

    # ---- starting and ending --------------------------------------------

    def start(self, minion: str, run_id: str) -> Run:
        run = Run(id=run_id, minion=minion)
        with self._lock:
            self._runs[minion] = run
        return run

    def of(self, minion: str) -> Run | None:
        """What this minion is doing now, or None."""
        with self._lock:
            return self._runs.get(minion)

    def by_id(self, run_id: str) -> Run | None:
        with self._lock:
            for run in self._runs.values():
                if run.id == run_id:
                    return run
        return None

    def working(self, minion: str) -> bool:
        run = self.of(minion)
        return bool(run and run.working)

    def active(self) -> list[Run]:
        with self._lock:
            return [run for run in self._runs.values() if run.working]

    def finish(self, minion: str, run_id: str, state: str = COMPLETED) -> Run | None:
        """End this run -- but only if it is still the minion's current one.

        The guard matters: a late finish from a run that was already replaced would otherwise mark
        the NEW run as over while it is still working. Same reason events carry ids.
        """
        with self._lock:
            run = self._runs.get(minion)
            if run is None or run.id != run_id:
                return None
            run.state = state
            return run

    def set_state(self, run_id: str, state: str, *, question: str | None = None) -> Run | None:
        with self._lock:
            run = self.by_id(run_id)
            if run is None:
                return None
            run.state = state
            if question is not None or state != WAITING_FOR_USER:
                run.question = question
            return run

    def cancel(self, minion: str) -> Run | None:
        """An explicit stop for ONE minion. Never touches anybody else's run."""
        run = self.of(minion)
        if run is not None and run.working:
            run.cancel.set()
        return run

    def drop(self, minion: str) -> None:
        with self._lock:
            self._runs.pop(minion, None)
