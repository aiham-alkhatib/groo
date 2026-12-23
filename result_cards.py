"""What a turn made: the result card under an answer.

A skill program's files come back to outputs/<skill>/ in the minion's folder (broker._bring_back).
After a turn, the files there that the turn wrote are its results. A program that has numbers about
its file writes them beside it as "<file>.result.json"; the card is drawn from those,
never from the model's words about the file -- the model can say "32 marks" about a file with 30.

Names only, relative to the minion's folder: nothing of where it is on the machine reaches the page.
Opening a file goes through /api/file, the panel's reader, not a way of its own.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

OUTPUTS = "outputs"
RESULT_SUFFIX = ".result.json"
#: A card is a few files, not a folder listing.
MOST_FILES = 12
#: A result file is a handful of numbers; anything bigger is not one of ours.
MOST_RESULT_BYTES = 64_000
#: Clock slack: the box writes on the same machine, but a file system rounds its times.
SLACK = 2.0


def made_since(home: str | os.PathLike, since: float) -> list[dict]:
    """The files under <home>/outputs written at or after `since`, newest first, each with its
    numbers when it has a result file. [] when there is no such folder."""
    if not home:
        return []
    root = Path(home) / OUTPUTS
    if not root.is_dir():
        return []
    found = []
    for top, dirs, files in os.walk(root, followlinks=False):
        # Never into a link or a junction: what is behind one is not what the turn made.
        dirs[:] = [d for d in dirs if not (os.path.islink(os.path.join(top, d))
                                           or os.path.isjunction(os.path.join(top, d)))]
        for name in files:
            path = Path(top) / name
            if name.endswith(RESULT_SUFFIX) or path.is_symlink():
                continue
            try:
                when = path.stat().st_mtime
            except OSError:
                continue
            if when + SLACK >= since:
                found.append((when, path))
    found.sort(key=lambda row: row[0], reverse=True)
    return [_card(root, path) for _, path in found[:MOST_FILES]]


def _card(root: Path, path: Path) -> dict:
    # `folder` and `name` are what /api/file takes: the page opens the file through the panel's own
    # reader (uploads.locate), which keeps it inside the minion's folder and to the types it shows.
    card = {"name": path.name, "folder": path.parent.relative_to(root.parent).as_posix(),
            "kind": path.suffix.lower().lstrip(".")}
    numbers = _numbers(path.with_name(path.name + RESULT_SUFFIX))
    if numbers:
        card["numbers"] = numbers
    return card


def _numbers(path: Path) -> dict | None:
    """The three the card shows, and the names behind the middle one. None when absent or unreadable."""
    try:
        if not path.is_file() or path.stat().st_size > MOST_RESULT_BYTES:
            return None
        got = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(got, dict):
        return None
    marks = got.get("marks")
    missing = [str(x)[:120] for x in (got.get("not_found") or []) if isinstance(x, (str, int, float))][:50]
    scanned = [int(p) for p in (got.get("pages_without_text") or []) if isinstance(p, int)][:200]
    out = {"marks": marks if isinstance(marks, int) and marks >= 0 else None,
           "not_found": missing, "scanned": scanned}
    if isinstance(got.get("source"), str):
        out["source"] = got["source"][:200]
    return out


