r"""Where a session came from -- so a resume cannot lie about it.

WHY (finding 1). `brokered.build` refuses to resume a session that
was not opened brokered, and asks the caller which ones those are. The bridge answered with
`{self.session_id}` -- the very id it was about to resume. The guard was shaped correctly and
checked nothing: the panel restores a session id from the conversation store with `started=True`,
and the bridge cannot tell that id apart from one this mode opened a minute ago.

Resuming the wrong one is not a cosmetic mistake. A session that ran with the built-in tools already
holds what those tools read; replaying it inside a brokered turn pulls that content back into a
session the policy was supposed to bound. The other direction fails differently -- a brokered id
resumed in an ordinary session starts in a working directory that no longer exists.

WHAT THIS IS
  A small ledger, one line per session: which minion, which engine, which mode, and a fingerprint of
  the policy it ran under. It is written when a session opens and read before one resumes.

WHAT THIS IS NOT
  Not a security boundary. It sits in a file this account can write, so it stops a wrong *decision*,
  not an attacker with the user's hands. And it never deletes: a mode change mints a NEW id and the
  old row stays, because the old conversation is the user's and losing it is not a lock's business.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
import threading
import time
from pathlib import Path

import brokered
from brokered import Refused

#: One writer at a time. `note` reads the whole ledger, adds a row and writes it back;
#: two minions opening at once -- the split view sends to several together -- each wrote back what
#: it had read, and the row the other added was gone. Its next turn then found its own id unknown.
_WRITING = threading.Lock()
#: Seconds between tries when Windows refuses the move over the ledger; None: the last try, then the error.
REPLACE_WAITS = (0.05, 0.1, 0.2, 0.4, 0.8, None)

#: The ledger lives beside the run folders -- outside the vault, outside every minion folder.
LEDGER = "sessions.json"

#: The two modes a session can have been opened in. A row with anything else is not ours.
#: "watched" joined the two when Codex was put under the broker. It is a
#: THIRD name and not a flavour of "brokered": Codex keeps its built-in tools (no `--tools ""`
#: equivalent exists -- see `brokered_codex`), so a session opened one way must never be resumed
#: the other. `may_resume` compares this field, so the separate name is what enforces that.
MODES = ("ordinary", "brokered", "watched")

#: Rows kept. Old enough rows fall off the end: this file is a guard against a wrong resume, and a
#: session nobody has touched in a thousand turns is not going to be resumed.
KEEP = 1000


def fingerprint(policy: dict | None) -> str:
    """A short, stable name for one policy. Empty for an ordinary session.

    The policy is what decides which folder the session reaches, so a resume under a *different*
    policy is a different session even when the minion and the mode match -- that is exactly the
    case where the user moved a minion's folder and the old turn would come back to the old one.
    """
    if not policy:
        return ""
    text = json.dumps(policy, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:32]


def path(root: Path | None = None) -> Path:
    return Path(root or brokered.state_root()) / LEDGER


def _read(root: Path | None = None) -> dict:
    try:
        rows = json.loads(path(root).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return rows if isinstance(rows, dict) else {}


def _write(rows: dict, root: Path | None = None) -> None:
    """Replace the ledger in one step.

    Written to a temporary file in the same folder and moved over the old one: a half-written
    ledger reads as broken JSON, and broken JSON here means every resume is refused. Failing that
    way is loud and recoverable; a truncated file that happens to parse is neither.
    """
    file = path(root)
    file.parent.mkdir(parents=True, exist_ok=True)
    if len(rows) > KEEP:
        rows = dict(list(rows.items())[-KEEP:])
    handle, temp = tempfile.mkstemp(dir=str(file.parent), suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            json.dump(rows, out, ensure_ascii=False)
        # Windows refuses the move while another thread has the ledger open to read it (five
        # factory tasks started together, and one failed at once on). The
        # reader lets go within moments, so the move is tried again a few times before it is an error.
        for wait in REPLACE_WAITS:
            try:
                os.replace(temp, file)
                break
            except PermissionError:
                if wait is None:
                    raise
                time.sleep(wait)
    except BaseException:
        Path(temp).unlink(missing_ok=True)
        raise


def row(session_id: str, root: Path | None = None) -> dict | None:
    """What we know about this session, or None if we have never seen it."""
    found = _read(root).get(str(session_id))
    return found if isinstance(found, dict) else None


def brokered_ids(root: Path | None = None, *, mode: str = "brokered") -> set[str]:
    """Every session opened in ONE mode. What `brokered.build` should have been asked all along.

    Takes the mode rather than assuming it: with Codex running "watched" beside
    Claude's "brokered", a single set of ids would let a resume cross between them -- which is the
    exact crossing this ledger was built to refuse. Keyword-only, and after `root`, so that every
    existing positional call still means what it meant.
    """
    if mode not in MODES:
        raise Refused("unknown session mode")
    return {name for name, item in _read(root).items()
            if isinstance(item, dict) and item.get("mode") == mode}


def note(session_id: str, *, minion: str, driver: str, mode: str,
         policy: dict | None = None, root: Path | None = None) -> None:
    """Record a session as it opens. A second, different record for the same id is refused.

    Not "overwrite what was there": an id whose row says another minion, another engine or another
    mode is an id being reused for something it is not, and the answer to that is no session -- not
    a corrected row.
    """
    if mode not in MODES:
        raise Refused("a session is ordinary, brokered or watched")
    made = {"minion": str(minion), "driver": str(driver), "mode": mode,
            "policy": fingerprint(policy)}
    with _WRITING:
        rows = _read(root)
        found = rows.get(str(session_id))
        if isinstance(found, dict):
            if found != made:
                raise Refused("this session id was opened for something else")
            return
        rows[str(session_id)] = made
        _write(rows, root)


def may_resume(session_id: str, *, minion: str, driver: str, mode: str,
               policy: dict | None = None, root: Path | None = None) -> bool:
    """Is resuming this id the same session it was, in every way that matters?

    False for an id we have never seen. A session opened before this ledger existed is not proof of
    anything, and the caller's answer to False is to start a new id -- which costs a fresh context,
    not a conversation.
    """
    found = row(session_id, root)
    if not found:
        return False
    return found == {"minion": str(minion), "driver": str(driver), "mode": mode,
                     "policy": fingerprint(policy)}
