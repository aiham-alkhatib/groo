r"""Folders a panel does not go into, whoever is asking.

WHY THIS EXISTS THE MOMENT THE TABS GO TO EVERYONE

The four tabs read a minion's own folder, and for most minions that is one
project folder. A minion that coordinates the others may have the whole vault
as its folder -- so the same file tab that lists one project's sheets would
list the user's most private files, in a browsable gallery, one tap from a
sphere.

That is not a permission question: such a minion may be allowed all of it. It
is a least-necessary question: sensitive material is worked on through
summaries, and the originals are opened only when they actually have to be. A
panel that puts them behind a folder icon makes opening them the easy accident
rather than the deliberate act.

So there is one wall and three doors through it -- the calendar, the files
tab and the focus tab all ask here before they read. It is one file because
three copies of a rule this important is two chances to update only two of
them.

The wall is per minion, because a folder that is off-limits to one is the
whole job of another, and that one must see it.
Nothing here narrows what a minion may do in its own project.
"""

from __future__ import annotations

from typing import Any

import settings as app_settings

DEFAULTS: dict[str, Any] = {
    # Paths relative to that minion's own cwd. "*" applies to everyone.
    "deny": {
        # A folder named here is kept out of that minion's tabs. Empty by default: which corners
        # of a vault are sensitive is its owner's call, written in settings.json.
        "*": [],
    },
}


def settings() -> dict[str, Any]:
    # The built-in wall is the floor. settings.py already refuses to replace a
    # good copy with an unreadable one and says so -- a wall that falls open
    # quietly because a file had a typo is worse than no wall, because nobody
    # would know.
    return app_settings.section("walls", DEFAULTS)


def _rules(who: str) -> list[str]:
    deny = settings().get("deny") or {}
    if not isinstance(deny, dict):
        return [str(rule) for rule in deny]
    return [str(rule) for rule in [*(deny.get("*") or []), *(deny.get(who) or [])]]


def _norm(text: str) -> str:
    return str(text or "").replace("\\", "/").strip("/").casefold()


def denied(who: str, relative: str) -> bool:
    """Is this path, relative to the minion's own folder, behind the wall?

    A rule matches the folder itself and everything under it, and matching is
    done on segments so that a rule for `06 Archive` cannot be dodged by, nor
    accidentally catch, `06 Archives`."""
    parts = [p for p in _norm(relative).split("/") if p]
    for rule in _rules(who):
        marks = [p for p in _norm(rule).split("/") if p]
        if marks and parts[:len(marks)] == marks:
            return True
    return False


def allowed(who: str, base: Path, target: Path) -> bool:
    """The same question asked with absolute paths."""
    try:
        return not denied(who, str(target.resolve().relative_to(base.resolve())))
    except (ValueError, OSError):
        return False
