"""Every colour, corner and blur in the stylesheets goes through a token.

Stage 0 of the looks: a look -- ui/looks/<id>.css -- changes the
whole panel by overriding custom properties, and it can only reach what goes
through one. The two stylesheets had ~260 colours and ~250 corners written in
place; each one was a spot no look could touch. They were moved to tokens
holding the same values, and this keeps new ones from being written in place
again, which is how the ~260 got there: one rule at a time.

Allowed where they are: token definitions themselves (`--x: #abc`), var()
fallbacks, `transparent`, masks (alpha, not colour) and the few listed below.
Read-only, no browser.
"""
import re
import unittest
from pathlib import Path

UI = Path(__file__).resolve().parent.parent / "ui"
SHEETS = ("style.css", "layout.css", "split.css")

# Kept literal on purpose, each for a reason that is not "nobody moved it".
ALLOWED = {
    "#f4f4f2",               # the paper under a connector's logo: logos need it
    "rgb(0 0 0 / .6)",       # space syntax; --pitch is a comma triplet
}

COMMENT = re.compile(r"/\*.*?\*/", re.S)
DECL = re.compile(r"(?<![\w-])(--[\w-]+|[a-z-]+)\s*:\s*([^;{}]*)")
COLOUR = re.compile(r"#[0-9a-fA-F]{3,8}\b|rgba?\([^()]*\)|(?<![\w-])(?:white|black)(?![\w-])")
FALLBACK = re.compile(r"var\(\s*--[\w-]+\s*,[^()]*\)")


def declarations():
    for name in SHEETS:
        src = COMMENT.sub("", (UI / name).read_text(encoding="utf-8"))
        for m in DECL.finditer(src):
            yield name, m.group(1), m.group(2).strip()


class ThemeTokens(unittest.TestCase):
    def test_colours_go_through_tokens(self):
        found = []
        for sheet, prop, value in declarations():
            if prop.startswith("--") or "mask" in prop:
                continue  # a token's definition is where a literal belongs
            bare = FALLBACK.sub("", value)
            for c in COLOUR.findall(bare):
                if c.startswith("rgba(var(") or c.startswith("rgb(var("):
                    continue
                if c not in ALLOWED and " ".join(c.split()) not in ALLOWED:
                    found.append(f"{sheet}: {prop}: {c}")
        self.assertEqual(found, [], "colours written in place -- give them a token")

    def test_corners_go_through_round(self):
        found = []
        for sheet, prop, value in declarations():
            if not (prop.endswith("radius") or prop.startswith("--radius-")):
                continue
            bare = re.sub(r"calc\([^()]*var\(--round\)\)", "", FALLBACK.sub("", value))
            for size in re.findall(r"(?<![\w.-])\d*\.?\d+(?:px|rem|%)", bare):
                if float(re.match(r"[\d.]+", size).group()) != 0:
                    found.append(f"{sheet}: {prop}: {value}")
        self.assertEqual(found, [], "corners written in place -- calc(N * var(--round)), --pill or --circle")

    def test_round_is_a_multiplier_never_a_length(self):
        # --round is the number 1, no unit: var(--round, 8px) on its own is a radius of "1", which the
        # browser throws away -- 16 square corners were measured at 0px while the guard
        # above, which strips fallbacks first, saw nothing.
        found = []
        for sheet, prop, value in declarations():
            if prop.startswith("--"):
                continue
            for m in re.finditer(r"var\(--round(?:\s*,[^)]*)?\)", value):
                if not (value[:m.start()].rstrip().endswith("*") or value[m.end():].lstrip().startswith("*")):
                    found.append(f"{sheet}: {prop}: {value}")
        self.assertEqual(found, [], "var(--round) alone is not a length -- calc(N * var(--round))")

    def test_glass_goes_through_frost(self):
        found = [f"{s}: {p}: {v}" for s, p, v in declarations()
                 if "backdrop-filter" in p and re.search(r"blur\(\s*\d", v)]
        self.assertEqual(found, [], "backdrop blur written in place -- blur(calc(N * var(--frost)))")

    def test_the_guard_sees_a_literal(self):
        # The scan above passing proves nothing if it cannot see one.
        m = DECL.search(".x { color: #123456; }")
        self.assertEqual(COLOUR.findall(m.group(2)), ["#123456"])
