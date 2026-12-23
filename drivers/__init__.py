"""Which program actually answers as a minion.

The panel is a layer over an agent that runs on this machine -- it has always
been Claude Code, and now it can be OpenAI's Codex as well. What differs
between them is not "the model": it is the command line, the shape of the
events that come back, how a conversation is resumed, and how a minion is kept
inside its own folder. All four of those live in a driver.

WHAT A DRIVER PROMISES

    name what settings and minions.json call it
    label what the panel shows
    find() the executable, as a command list
    installed() is it on this machine at all
    assigns_session is the session id ours to choose, or does the tool tell us
    can_warm can the process be started before the words exist
    command the full command line for one turn
    translate one line of its output, as the panel's own events

The panel's events are the contract, and they did not change to make room for a
second driver: `ready`, `text`, `tool`, `activity`, `permission`, `limit`,
`usage`. A driver's whole job is to turn whatever its tool says into those.

THE THREE WAYS THIS COULD GO WRONG, AND WHAT STOPS THEM

The requirement was no conflicts and no breakage, so they are named here
rather than discovered later:

  * TWO ID NAMESPACES. Claude takes a session id we invent; Codex invents its
    own thread id and tells us. Storing one id per minion would mean a minion
    that changes driver resumes a conversation that does not exist -- or worse,
    is handed an id the other tool happens to recognise. The ids are stored per
    driver, and `assigns_session` is what says which kind it is.

  * PERMISSIONS THAT DO NOT TRANSLATE. `--allowedTools Read` is a Claude idea.
    Codex has a sandbox with three settings and a list of writable directories.
    A driver may never widen what a minion is allowed to do while translating,
    and codex.py says out loud how it maps.

  * A WARM PROCESS THAT IS NOT WARM. Claude can be started before the sentence
    is finished, because it takes the prompt on stdin. Not every tool can, so
    `can_warm` is asked rather than assumed, and warming is an optimisation
    that is allowed to be unavailable.

The default is Claude and stays Claude. A minion with no driver named is a
minion that runs exactly as it did before this package existed.
"""
from __future__ import annotations

from . import claude_code, codex

DEFAULT = "claude"

_ALL = {
    claude_code.DRIVER.name: claude_code.DRIVER,
    codex.DRIVER.name: codex.DRIVER,
}


def name_of(name: str | None) -> str:
    """The engine a stored value means: a missing legacy value is Claude, as in get()."""
    return str(name or "").strip().lower() or DEFAULT


def get(name: str | None):
    """Only a missing legacy value uses Claude; a typo must not switch providers."""
    key = name_of(name)
    if key not in _ALL:
        raise ValueError(f"Unknown driver: {key}")
    return _ALL[key]


def known() -> list:
    """Every driver, whether or not it is installed here."""
    return list(_ALL.values())


def available() -> list:
    """The ones actually on this machine -- what the panel may offer."""
    return [d for d in _ALL.values() if d.installed()]


def listed() -> list:
    """What the settings' accounts page shows."""
    return list(_ALL.values())
