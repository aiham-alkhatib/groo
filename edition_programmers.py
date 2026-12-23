r"""The programmers' edition: what its entry wires into the core.

The core never imports a store; an edition hands it the parts it has. Everything installed here is
what the core used to reach for by itself.

A hub nobody wired has none of these -- forgetting a line here takes a capability away, it never
gives one. tests/test_editions.py holds run.py to calling install().
"""
from __future__ import annotations

from typing import Any

import newborn
import plugin_store
# The stores' and making a minion's routes, for Panel(routes=...) in run.py.
from routes_programmers import ROUTES  # noqa: F401


class HomeBirths:
    """The family beyond the registry: the births file and the proposals in the home, and a minion's
    folder made there by hand (newborn.py). The hub asks these four things and no more, and hands
    each the home the person chose."""

    @staticmethod
    def extra(home: str, known: dict[str, Any]) -> list[dict[str, Any]]:
        newborn.ensure(home)
        newborn.ensure_proposal(home)
        return newborn.read(home, known)

    stamp = staticmethod(newborn.stamp)
    waiting = staticmethod(newborn.waiting)

    @staticmethod
    def asking(home: str) -> float:
        # Two ways a question can arrive: a proposal written on purpose, or a folder left behind.
        return newborn.proposal_stamp(home) + newborn.projects_stamp(home)


def install(hub) -> None:
    """Hand the core its programmers' parts. Called once, by run.py, before anything starts."""
    # The text-only plugins a minion was given, on a Claude session's launch line (plugin_store.py).
    hub.plugin_flags = plugin_store.flags_for
    # The hub loaded the registry alone when it was imported; now the family the home holds. The
    # source is kept by the load itself, once the family is in place (hub._load_family).
    hub._load_family(HomeBirths)
