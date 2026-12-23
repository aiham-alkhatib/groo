r"""A minion's card stays under 20,000 characters, and the minion trims its own.

WHY THIS IS THE PRODUCT'S RULE, NOT ONLY ONE VAULT'S

The card is read at the start of every session, so every character in it is paid for on every
session. A coding minion's card reached 53k in a vault whose owner watched it; most cards have
nobody watching at all. A rule that makes minions work better belongs in the product, not only in
one user's constitution.

THE SHAPE

Nothing here edits a card. The panel measures, and when the card is over the cap one more line
goes into the turn's note (`hub._note_for`) telling the minion to trim it itself -- the same road
the date and the spoken-brevity lines already take. The minion knows what in its card is history
and what is a rule; the panel does not, and a panel that cut a card behind the minion's back would
make the two disagree about what the minion knows (the same reason focus.py never writes).

Trimming is MOVING, not deleting: the old part goes word for word into a memory file in the
minion's own folder, and the card keeps one line and a link. What never moves: the permissions in
force, the red lines, the standing rules, who it is and what it is for.

ONLY TO A MINION THAT CAN WRITE

A note asking for something the minion cannot do is worse than none -- it would ask for a
permission on every turn. A locked minion always writes in its own folder (broker_policy gives
HOME `write: True`); an unlocked one needs Write and Edit. Anything else hears nothing, and that
is written down here rather than hidden: its card cannot grow either, because it cannot write it.

WHAT IT COSTS

The note is part of what a warm process and the prompt cache are keyed on, so the line appearing
starts one fresh process and one cache write, and so does it going away after the trim. Twice per
overflow, against a card read on every session -- and the line is only there while it is needed.

CHARACTERS, NOT BYTES: an Arabic letter is two bytes in UTF-8, so a byte count reads nearly double.
"""

from __future__ import annotations

import fnmatch
from pathlib import Path
from typing import Any

CAP = 20_000
TARGET = 17_000  # trim to here, not to 19,999, so the next session does not trip it again

# A card is named after its minion, in Arabic or English.
# `— المينيون` ("the minion") covers the names written with the article. The English pattern is
# for a template vault whose names are not settled yet -- it is a guess at the
# shape, and a minion whose card matches nothing can say where its card is with `card`.
PATTERNS = ("* — مينيون *.md", "* — المينيون *.md", "* — minion*.md", "* — Minion*.md")

# English like every instruction to a model; the one sentence to the user at the end follows
# the turn's LANGUAGE_NOTE into the user's own language.
NOTE = (
    "Your card «{name}» has grown to {size:,} characters, over the limit ({cap:,}). When you have finished "
    "answering this message, trim it yourself to about {target:,} without asking: move the oldest and "
    "historical parts (session logs, old follow-ups, the details and reasons of grants) as they are to a "
    "memory file in your folder, and leave a line and a link in their place. Delete nothing. "
    "Never move: the permissions in force (in summary), the red lines, the standing rules, the identity "
    "and the mission. Then tell the user in one simple sentence that you tidied your memory, with no file "
    "names or paths."
)


def find(folder: str | Path, stated: str | Path | None = None) -> Path | None:
    """The minion's card: the one it names, or the one card-shaped file at the top of its folder.

    Two card-shaped files is not a guess this function makes -- it answers None, and the minion
    says which with `card`. Only the top level: a card in a sub-folder is a memory file."""
    if stated:
        path = Path(stated)
        return path if path.is_file() else None
    base = Path(folder)
    if not base.is_dir():
        return None
    found = {p for p in base.iterdir() if p.is_file() and any(fnmatch.fnmatch(p.name, pat) for pat in PATTERNS)}
    return found.pop() if len(found) == 1 else None


def can_write(allowed_tools: list[str] | tuple[str, ...], locked: bool) -> bool:
    return locked or {"Write", "Edit"} <= set(allowed_tools or ())


def size(card: Path) -> int:
    return len(card.read_text(encoding="utf-8", errors="replace"))


def note(card: Path | None, *, allowed_tools: Any = (), locked: bool = False) -> str | None:
    """The line for this turn, or None: no card, under the cap, or a minion that cannot write."""
    if card is None or not can_write(allowed_tools, locked):
        return None
    try:
        n = size(card)
    except OSError:
        return None
    if n <= CAP:
        return None
    return NOTE.format(name=card.name, size=n, cap=CAP, target=TARGET)
