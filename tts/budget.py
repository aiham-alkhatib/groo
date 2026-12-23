r"""The free-tier guard.

There is one condition for using Google Cloud TTS: stay
inside the free limits, always. A promise cannot do that — a counter can.

Every character is counted before it is sent, per calendar month and per voice
family, against an allowance written down with its source. When the next
request would cross the line, it is not sent at all: the voice falls back to
one that costs nothing. Nothing here ever spends money by accident, and the
only way past the line is editing the numbers by hand.

Two deliberate details:

* The check is on the request *before* it goes out, not on a total after. A
  counter that notices afterwards is a receipt, not a guard.
* The stop is at 95% of the allowance. Google counts what it counts; if their
  accounting differs from ours by a few characters, the margin absorbs it
  instead of the bill.
"""

from __future__ import annotations

import json
import threading
from datetime import date
from pathlib import Path
import instance

ROOT = Path(__file__).resolve().parent.parent
LEDGER = instance.state_dir() / "usage-google.json"

# Free characters per month, per voice family.
# standard / wavenet: stated on Google's own pricing page.
# chirp3: 1,000,000 is reported consistently by several secondary sources;
# Google's own page could not be read in full to confirm it. The
# margin below and the hard stop are what actually protect the bill,
# not this number's provenance.
FREE_PER_MONTH = {
    "standard": 4_000_000,
    "wavenet": 1_000_000,
    "neural2": 1_000_000,
    "chirp3": 1_000_000,
}

SAFETY = 0.95        # stop at 95% of the allowance

_lock = threading.Lock()


class BudgetExhausted(RuntimeError):
    """This month's free characters are spent. Not an error — a boundary."""

    def __init__(self, family: str, used: int, allowed: int) -> None:
        super().__init__(f"حصة {family} الشهرية خلصت ({used:,}/{allowed:,} محرف)")
        self.family = family
        self.used = used
        self.allowed = allowed


def family_of(voice: str) -> str:
    """Which allowance a voice draws from, read from its own name."""
    name = voice.lower()
    for family in ("chirp3", "neural2", "wavenet", "standard"):
        if family in name.replace("-", ""):
            return family
    return "chirp3"      # unknown voices are charged against the strictest budget


def _read() -> dict:
    if not LEDGER.exists():
        return {}
    try:
        return json.loads(LEDGER.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {}


def _write(data: dict) -> None:
    tmp = LEDGER.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(LEDGER)          # atomic: a crash must not lose the count


def month_key() -> str:
    today = date.today()
    return f"{today.year}-{today.month:02d}"


def usage(family: str | None = None) -> dict:
    """What is spent this month, and what is left."""
    month = _read().get(month_key(), {})
    families = [family] if family else list(FREE_PER_MONTH)
    out = {}
    for name in families:
        allowed = int(FREE_PER_MONTH.get(name, 0) * SAFETY)
        used = int(month.get(name, 0))
        out[name] = {
            "used": used,
            "allowed": allowed,
            "left": max(0, allowed - used),
            "percent": round(used / allowed * 100) if allowed else 100,
        }
    return out[family] if family else out


def reserve(voice: str, characters: int) -> None:
    """Count these characters before they are sent, or refuse them.

    Raises BudgetExhausted when the request would cross the line — the caller
    is expected to use a free voice instead, never to send anyway.
    """
    family = family_of(voice)
    allowed = int(FREE_PER_MONTH.get(family, 0) * SAFETY)
    with _lock:
        data = _read()
        month = data.setdefault(month_key(), {})
        used = int(month.get(family, 0))
        if used + characters > allowed:
            raise BudgetExhausted(family, used, allowed)
        month[family] = used + characters
        # Months roll off on their own: only the current one and the one
        # before it are kept, so the file stays a ledger and not a history.
        for key in [k for k in data if k < month_key()][:-1]:
            data.pop(key, None)
        _write(data)


def refund(voice: str, characters: int) -> None:
    """Give characters back when a request failed and nothing was synthesized.
    Counting what was never spoken would slowly starve a real allowance."""
    family = family_of(voice)
    with _lock:
        data = _read()
        month = data.setdefault(month_key(), {})
        month[family] = max(0, int(month.get(family, 0)) - characters)
        _write(data)
