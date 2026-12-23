r"""What day it is, and why that is a question here.

A minion asked to build a study plan has to know where "today" is, or it
writes weeks that have already gone. Nothing told it: the CLI is handed a
prompt and a system note, and neither carried a date.

Which would be one line, except that this machine's clock has lied twice, and
both times it cost real work. the shell's `date` was fourteen days
out and the wrong dates were written into the vault. PowerShell's
`Get-Date` returned three different dates inside a single session -- then then -- and eighteen days of imaginary deadline were built
on top of it. The rule the vault settled on is in CLAUDE.md: never trust a
terminal clock on its own; when it matters, check an outside server.

So the local date is checked once per run against the Date header of a
request to a public server, and if the two disagree by more than a day the
server wins and says so. One request, at most two seconds, on the first call
only. If there is no network, the local date stands -- a plan built on a
possibly-wrong date is still better than a minion that cannot say what month
it is, and the check is a guard against silent drift, not a dependency.
"""

from __future__ import annotations

import threading
import urllib.request
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime

CHECK_URL = "https://www.google.com"
TIMEOUT = 2.0

_lock = threading.Lock()
_settled: date | None = None
_source = "local"

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _from_server() -> date | None:
    try:
        request = urllib.request.Request(CHECK_URL, method="HEAD")
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            stamp = response.headers.get("Date")
        if not stamp:
            return None
        return parsedate_to_datetime(stamp).astimezone().date()
    except Exception:
        # Every failure is the same failure here: no answer from outside. It
        # is not worth six except clauses to say so six ways.
        return None


def today(recheck: bool = False) -> date:
    """The date, settled once per run."""
    global _settled, _source
    with _lock:
        if _settled is not None and not recheck:
            return _settled
        local = datetime.now(timezone.utc).astimezone().date()
        outside = _from_server()
        if outside and abs((outside - local).days) > 1:
            print(f"[today] clock disagrees: local {local}, server {outside} "
                  f"-- using the server's")
            _settled, _source = outside, "server"
        else:
            _settled, _source = local, "server-agreed" if outside else "local"
        return _settled


def source() -> str:
    """Where the settled date came from, for anything that wants to say so."""
    return _source


def spoken(when: date | None = None) -> str:
    """The date for the model's turn note: Friday. English like the rest of the note,
    and year-first because reads as the fourth of September here and as April 9th to a model
    that thinks in American dates."""
    when = when or today()
    return f"{DAYS[when.weekday()]} {when:%Y-%m-%d}"
