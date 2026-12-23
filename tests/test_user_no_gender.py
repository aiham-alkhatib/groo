"""The user has no gender in what the program tells its agents.

The agent reads these lines on every turn, and an Arabic reply follows their gender, so a
woman could be spoken to as a man. Every sentence the server modules send says "the user", "they", "their".

What is held: no string in a server module (not a docstring, not a one-word code such as the language
code) carries a gendered pronoun. Comments and docstrings are not checked.

Run with: python -m unittest tests.test_user_no_gender
"""
from __future__ import annotations

import io
import re
import tokenize
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
#: Modules left out of the check.
LEFT: set[str] = set()
WORD = re.compile(r"\b(?:he|his|him|himself)\b", re.I)
TEXT = {tokenize.STRING, getattr(tokenize, "FSTRING_MIDDLE", -1), getattr(tokenize, "TSTRING_MIDDLE", -1)}


def sentences(path: Path):
    """The string pieces of a module that are not docstrings and not one bare word."""
    tokens = list(tokenize.generate_tokens(io.StringIO(path.read_text(encoding="utf-8")).readline))
    prev = None
    for tok in tokens:
        bare = prev is None or (prev.type in (tokenize.INDENT, tokenize.NEWLINE, tokenize.DEDENT))
        if tok.type in TEXT and not (tok.type == tokenize.STRING and bare):
            body = tok.string.strip("rbfuRBFU").strip("\"'")
            if not re.fullmatch(r"[\w.-]+", body):
                yield tok.start[0], tok.string
        if tok.type not in (tokenize.COMMENT, tokenize.NL):
            prev = tok


class NoGender(unittest.TestCase):
    def test_no_server_sentence_says_the_user(self):
        found = []
        for path in sorted(ROOT.glob("*.py")):
            if path.name in LEFT:
                continue
            for row, text in sentences(path):
                if WORD.search(text):
                    found.append(f"{path.name}:{row} {text.strip()[:90]}")
        self.assertEqual(found, [], "say the user / they / their")


if __name__ == "__main__":
    unittest.main()
