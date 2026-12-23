r"""When Claude's allowance is spent, the panel stops too -- and says so.

The panel already read the engine's rate-limit events and drew a meter; what it did
not do was act on one. A spent allowance let them speak, started a turn, and handed them the engine's
failure afterwards -- their words gone into a turn that could not run.

WHAT THE ENGINE SAYS (read out of claude-agent-sdk 0.2.158, types.RateLimitInfo):
`status` is allowed / allowed_warning / rejected; `resetsAt` a Unix time; `rateLimitType` the window
(five_hour, seven_day,...); `utilization` 0..1; and `overageStatus` for pay-as-you-go. It is sent
when the state CHANGES, not on every turn -- so a window that said "rejected" stays rejected here
until its reset time passes or the engine says otherwise.

EXTRA USAGE. A window can be rejected while overage is allowed: the account pays on and Claude
keeps answering. That is not a stop.

CLAUDE ONLY. Codex does not report its allowance in `exec --json`; nothing here guesses at it.

Pure: the clock is handed in.
"""
from __future__ import annotations

import time

import i18n

OPEN = ("allowed", "allowed_warning")
#: Keys into the books (i18n.py), read when said: the language is theirs, and can change while it runs.
WINDOW_WORDS = {"five_hour": "server.allowance.window.five-hour", "seven_day": "server.allowance.window.week",
                "seven_day_opus": "server.allowance.window.week-opus",
                "seven_day_sonnet": "server.allowance.window.week-sonnet",
                "overage": "server.allowance.window.overage"}


class Exhausted(ValueError):
    """A turn refused because Claude's allowance is spent. A ValueError, so the page keeps their text."""


def _resets(event: dict) -> float | None:
    value = event.get("resets_at")
    if value is None:
        value = (event.get("info") or {}).get("resetsAt")
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return None
    # Seconds, as the engine documents it; milliseconds read as seconds would be a date in 50,000 AD.
    return float(value) / 1000 if value > 1e12 else float(value)


def blocked(limits: dict, now: float) -> dict | None:
    """The window that stops Claude right now, as {window, resets_at}, or None.

    The one that frees last, when several are spent: that is when the user can talk again."""
    worst = None
    for window, event in (limits or {}).items():
        if not isinstance(event, dict) or event.get("status") != "rejected":
            continue
        if (event.get("info") or {}).get("overageStatus") in OPEN:
            continue                            # paying on: Claude still answers
        resets = _resets(event)
        if resets is not None and resets <= now:
            continue                            # its window has turned over
        if worst is None or (resets or float("inf")) > (worst["resets_at"] or 0):
            worst = {"window": window, "resets_at": resets}
    return worst


def clock(resets_at: float | None, now: float) -> str:
    """When, the way the user would say it: a time today, or a day and a time."""
    if resets_at is None:
        return ""
    try:
        at, today = time.localtime(resets_at), time.localtime(now)
    except (OverflowError, OSError, ValueError):
        return ""                               # a time this machine cannot place is no time to say
    hour = time.strftime("%H:%M", at)
    if at.tm_yday == today.tm_yday and at.tm_year == today.tm_year:
        return i18n.t("server.allowance.clock.today", hour=hour)
    return i18n.t("server.allowance.clock.day", day=time.strftime('%d.%m', at), hour=hour)


ENGINE_WORDS = {"claude": "server.engine.claude", "codex": "server.engine.codex"}


def notice(block: dict, now: float, engine: str = "claude") -> str:
    """The sentence the user sees when the user tries to talk to a minion whose engine is spent."""
    name = i18n.t(ENGINE_WORDS[engine]) if engine in ENGINE_WORDS else engine
    what = i18n.t(WINDOW_WORDS.get(block.get("window") or "", "server.allowance.window.any"))
    when = clock(block.get("resets_at"), now)
    if when:
        return i18n.t("server.allowance.spent.back-at", what=what, name=name, when=when)
    return i18n.t("server.allowance.spent.back-renewed", what=what, name=name)
