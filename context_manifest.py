r"""What went into a minion's turn, layer by layer -- the context inspector.

WHY. The usage log (hub._log_usage) says what a turn cost and how much of it was written to the
cache again -- a turn whose cache broke. It could not say WHY: the turn's note is a dozen layers (the product's
constitution, the program's rules, the date, the minion's own note, its repeated mistakes...) and nothing
said which one grew or changed. Hermes names each layer of its prompt with a size and a hash; this is that.

WHAT IS KEPT. Per layer: its name, its length in characters and the first 10 hex of its sha256 -- never
its words (the note carries the minion's card note and its mistakes). Two fingerprints for the whole:
`all` and `stable` -- the second leaves out the layers that change by design (the date, the mistakes
reminder), so a `stable` that moved between two turns of one session is a rule or a card that changed.

.venv/Scripts/python tools/context_report.py [--minion ID] [--last N]
"""
from __future__ import annotations

import hashlib
from typing import Any

#: Layers that change by design: a new day, a mistake counted. Left out of the `stable` fingerprint.
VOLATILE = frozenset({"today", "mistakes"})


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:10]


class Layers(list):
    """The note's lines as before -- a list of strings joined by the caller -- that also remembers each
    line's layer name."""

    def __init__(self) -> None:
        super().__init__()
        self.names: list[str] = []

    def add(self, name: str, text: str) -> None:
        self.append(text)
        self.names.append(name)

    def manifest(self) -> dict[str, Any]:
        layers = [[n, len(t), _sha(t)] for n, t in zip(self.names, self)]
        stable = "\n".join(t for n, t in zip(self.names, self) if n not in VOLATILE)
        return {"chars": sum(len(t) for t in self) + max(0, len(self) - 1), "layers": layers,
                "all": _sha("\n".join(self)), "stable": _sha(stable)}
