"""No endless animation repaints the panel every frame.

. Measured on the live
panel (app.getAppMetrics, one Electron window per variant, suspects removed one at a time): the breath
of the current face (`kin-alive`, a box-shadow) held the GPU at 12-17% and the page at ~5% while
nothing happened. Their screen runs at 300 Hz, so an endless animation is redrawn 300 times a second, and
the panel is full of frosted glass -- anything that changes over a backdrop-filter re-blurs it, even a
transform. Thinking (`kin-breathe`) and listening (`mic-live`) cost the same. In steps, 20-30 a second,
the three came down to ~1.5% with nothing visible lost.

So: every `infinite` animation either runs in steps(), or is on the list below -- ones measured cheap
in their state. A new one goes on the list only after it is measured.
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

UI = Path(__file__).resolve().parent.parent / "ui"

#: Measured cheap (idle / thinking / speaking / listening, GPU <= ~2.3%).
MEASURED_CHEAP = {"breathe", "gather", "charge", "emit", "dust-drift", "kin-pulse", "fade-pulse",
                  "status-spin"}

DECLARATION = re.compile(r"animation\s*:\s*([^;{}]+);")


def endless() -> list[tuple[str, str, str]]:
    """(file, animation name, the declaration) for every infinite animation in the page's styles."""
    found = []
    for sheet in sorted(UI.glob("*.css")):
        text = re.sub(r"/\*.*?\*/", "", sheet.read_text(encoding="utf-8"), flags=re.S)
        for match in DECLARATION.finditer(text):
            for part in match.group(1).split(","):
                if "infinite" not in part:
                    continue
                words = [w for w in re.split(r"\s+", part.strip()) if w]
                name = next((w for w in words if re.fullmatch(r"[a-z][a-z0-9-]*", w)
                             and w not in {"infinite", "linear", "ease", "ease-in", "ease-out",
                                           "ease-in-out", "alternate", "backwards", "forwards", "both"}),
                            "")
                found.append((sheet.name, name, part.strip()))
    return found


class EndlessAnimations(unittest.TestCase):
    def test_the_list_finds_the_known_ones(self):
        names = {name for _, name, _ in endless()}
        self.assertTrue({"kin-alive", "kin-breathe", "mic-live", "notice-ring"} <= names, names)

    def test_every_endless_animation_is_stepped_or_measured(self):
        loose = [f"{sheet}: {decl}" for sheet, name, decl in endless()
                 if "steps(" not in decl and name not in MEASURED_CHEAP]
        self.assertEqual([], loose, "an endless animation redraws every frame (300 a second on their "
                                    "screen): run it in steps(), or measure it and add it to MEASURED_CHEAP")


if __name__ == "__main__":
    unittest.main()
