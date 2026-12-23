r"""A turn the allowance cut off, carried on by itself when it renews.

WITHOUT THIS: the allowance runs out in the middle of a job, the engine ends the turn with
"You've hit your session limit · resets 3:50am", the panel says it has run out and when it comes back
(allowance.notice) -- and that is all. The job stays half done until the user comes back and asks again.

WHAT THIS DOES: a turn that ends on the allowance is a STALL, and the page shows it with the button.
Pressed, the stall is ARMED: at the reset time (plus a little) this sends the minion one message --
CONTINUE -- through the same door their own words take, into the same conversation, so the engine picks
the job up from its own session. Nothing is guessed about what was left: the minion has its record.

    * Still spent at that time (the reset moved, or was never known) -> it waits again, RETRY at a time,
      and gives up after GIVE_UP, saying so.
    * The turn it starts is cut off again -> still armed, it waits again.
    * The turn it starts ends properly -> done.
    * The user writes to that minion themselves before then -> the stall is theirs, and it is dropped: their words
      decide what happens next, not a timer the user set an hour ago.

In memory only: a panel closed before the reset forgets it (said in the guide, not hidden).
Pure of the hub: the ask, the check and the timer are handed in, so a test drives the clock.
"""
from __future__ import annotations

import itertools
import re
import threading
import time
from typing import Any, Callable

import i18n

def continue_text() -> str:
    """The message sent as theirs, so it is in their page's language and in the notebook as their words: the
    reply follows the language it is written to (hub.LANGUAGE_NOTE)."""
    return i18n.t("server.carry.continue")
#: After the reset time, before trying: the engine's clock and ours are not the same clock.
GRACE = 90.0
#: When nothing says when it comes back, or it did not: try again this often.
RETRY = 600.0
#: The longest it keeps trying after the stall -- a five-hour window and some.
GIVE_UP = 6 * 3600.0
#: The request id a carried-on turn goes with, so the hub can tell it from their own words.
MARK = "carry-on-"

#: What the engines say when the allowance ends a turn (Claude: "You've hit your session limit · resets
#: 3:50am"; Codex: "usage limit").
SAID = re.compile(r"hit your \w*\s*limit|usage limit|limit\s*·\s*resets|rate limit reached", re.I)


def said_limit(text: Any) -> bool:
    return bool(SAID.search(str(text or "")))


class CarryOn:
    def __init__(self, ask: Callable[[str, str, str], Any], spent: Callable[[str], dict | None],
                 publish: Callable[..., None], *, timer: Callable[..., Any] = threading.Timer,
                 clock: Callable[[], float] = time.time):
        self.ask, self.spent, self.publish, self.timer, self.clock = ask, spent, publish, timer, clock
        self.stalls: dict[str, dict] = {}
        self._lock = threading.Lock()
        # Every time a stall is put on the clock it gets a new number, and only the timer holding the
        # current one may fire (a callback already past cancel() could wake a new arming).
        self._gens = itertools.count(1)

    def wanted(self, minion: str, request_id: str) -> bool:
        """Whether the message `request_id` is still the one this minion's stall is waiting to send.
        Asked by the hub where it admits the message, under the same lock as their own words -- so
        words the user wrote first always win, even after _fire let go of this lock."""
        with self._lock:
            stall = self.stalls.get(minion)
            return bool(stall and stall.get("armed") and stall.get("sent") == request_id)

    # ------------------------------------------------------------------ what the hub tells it

    def stalled(self, minion: str, task: str | None, resets_at: float | None) -> None:
        """A turn of this minion ended on the allowance."""
        with self._lock:
            old = self.stalls.get(minion)
            armed = bool(old and old.get("armed"))
            stall = {"task": task, "resets_at": resets_at, "armed": armed,
                     "since": old["since"] if armed else self.clock(), "timer": None}
            if old and old.get("timer"):
                old["timer"].cancel()
            self.stalls[minion] = stall
            if armed:
                self._schedule(minion, stall)
        self.publish("stalled", minion=minion, **self.view(minion))

    def hold(self, minion: str, text: str, resets_at: float | None) -> dict:
        """The user wrote while the allowance is spent. Their words are kept, shown, and wait for them: the
        card has their message, a button to send it when the allowance renews, and one to take it back
        (rather than each message only answering that the allowance is spent). A second message joins the first; one already on
        its way stays on its way. A job the allowance cut off is carried on by their words instead of
        by CONTINUE, since they go into the same conversation."""
        with self._lock:
            old = self.stalls.get(minion)
            if old and old.get("timer"):
                old["timer"].cancel()
            held = "\n\n".join(x for x in ((old or {}).get("text") or "", text) if x)
            armed = bool(old and old.get("armed"))
            since = old["since"] if armed else self.clock()
            stall = {"task": (old or {}).get("task"), "resets_at": resets_at, "armed": armed,
                     "since": since, "timer": None, "text": held}
            self.stalls[minion] = stall
            if armed:
                self._schedule(minion, stall)
        view = self.view(minion)
        self.publish("stalled", minion=minion, **view)
        return view

    def turn_done(self, minion: str, task: str | None) -> None:
        """A turn ended without the allowance stopping it. The one this started -> the job goes on
        by itself now, and the stall is over."""
        with self._lock:
            stall = self.stalls.get(minion)
            if not stall or stall.get("task") == task or not stall.get("fired"):
                return
            self.stalls.pop(minion, None)
        self.publish("stalled", minion=minion, stalled=False, done=True)

    def user_words(self, minion: str) -> str:
        """The user wrote to this minion themselves: whatever was waiting is their to decide now. Words of theirs
        that were waiting for the allowance are handed back, to go first with the new ones."""
        with self._lock:
            stall = self.stalls.pop(minion, None)
            if stall and stall.get("timer"):
                stall["timer"].cancel()
        if stall:
            self.publish("stalled", minion=minion, stalled=False)
        return str((stall or {}).get("text") or "") if stall and not stall.get("fired") else ""

    # ------------------------------------------------------------------ what the page asks

    def arm(self, minion: str, on: bool) -> dict:
        with self._lock:
            stall = self.stalls.get(minion)
            if not stall:
                return {"ok": False, "error": i18n.t("server.carry.error.nothing-stopped")}
            if stall.get("timer"):
                stall["timer"].cancel()
                stall["timer"] = None
            stall["armed"] = bool(on)
            if on:
                self._schedule(minion, stall)
            elif stall.get("text"):
                # Words of theirs, taken back: nothing waits any more, and they go back into their box.
                self.stalls.pop(minion, None)
                returned = stall["text"]
        if not on and stall.get("text"):
            self.publish("stalled", minion=minion, stalled=False, returned=returned)
            return {"ok": True, "stalled": False, "returned": returned}
        view = self.view(minion)
        self.publish("stalled", minion=minion, **view)
        return {"ok": True, **view}

    def view(self, minion: str) -> dict:
        stall = self.stalls.get(minion)
        if not stall or stall.get("fired"):       # carried on: the job is going again
            return {"stalled": False}
        view = {"stalled": True, "armed": stall["armed"], "resets_at": stall.get("resets_at"),
                "at": stall.get("at") if stall["armed"] else None}
        if stall.get("text"):
            view["held"] = stall["text"]           # their own words, waiting (hold)
        return view

    # ------------------------------------------------------------------ the clock

    def _schedule(self, minion: str, stall: dict) -> None:
        now = self.clock()
        at = stall.get("resets_at")
        if isinstance(at, (int, float)) and at + GRACE > now:
            at = at + GRACE
        elif stall.get("text") and not self.spent(minion):
            at = now          # pressed after it renewed: their words go now, not in ten minutes
        else:
            at = now + RETRY
        stall["at"] = at
        stall["gen"] = gen = next(self._gens)
        t = self.timer(max(1.0, at - now), self._fire, args=(minion, gen))
        t.daemon = True
        stall["timer"] = t
        t.start()

    def _fire(self, minion: str, gen: int | None = None) -> None:
        with self._lock:
            stall = self.stalls.get(minion)
            if not stall or not stall.get("armed") or (gen is not None and stall.get("gen") != gen):
                return
            stall["timer"] = None
            if self.clock() - stall["since"] > GIVE_UP:
                self.stalls.pop(minion, None)
                gave_up = True
            else:
                gave_up = False
                block = self.spent(minion)
                if block:
                    stall["resets_at"] = block.get("resets_at")
                    self._schedule(minion, stall)
                else:
                    # Marked before it goes: a short turn can end before ask() has even returned.
                    # `sent` is what the hub checks with wanted() when it admits the message.
                    stall["fired"] = True
                    stall["sent"] = sent = f"{MARK}{stall.get('gen', 0)}-{int(self.clock())}"
                    words = stall.get("text") or continue_text()
        if gave_up:
            self.publish("stalled", minion=minion, stalled=False)
            self.publish("error", minion=minion, message=i18n.t("server.carry.error.not-back"))
            return
        if block:
            self.publish("stalled", minion=minion, **self.view(minion))
            return
        try:
            self.ask(minion, words, sent)
        except Exception as why:              # noqa: BLE001 -- refused now; the clock tries again
            with self._lock:
                stall = self.stalls.get(minion)
                if stall and stall.get("armed"):
                    stall["fired"] = False
                    stall["resets_at"] = None
                    self._schedule(minion, stall)
            print(f"[carry-on] {minion}: {type(why).__name__}: {why}", flush=True)
        self.publish("stalled", minion=minion, **self.view(minion))
