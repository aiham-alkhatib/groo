"""Stop the bleeding (English first, Arabic a switch; the vault rule). Every build session added Arabic sentences into the code -- 1178, 1739 -- and each one is a string to move later.

A ratchet, per file: no file may hold more Arabic string literals than tests/i18n-baseline.json says
(comments do not count). A new sentence goes through t() (ui/i18n.js, i18n.py) instead. And when
strings move out, the baseline comes down with them, so the number can only go one way:

.venv/Scripts/python.exe tests/test_i18n_ratchet.py --write

The Arabic book itself (ui/lang/ar.js) and the server's (i18n.py) are where Arabic belongs.
"""
from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE = Path(__file__).with_name("i18n-baseline.json")
HOMES = {"i18n.py", "ui/lang/ar.js"}

LITERAL = re.compile(r"""'[^'\n]*[\u0600-\u06FF][^'\n]*'|"[^"\n]*[\u0600-\u06FF][^"\n]*"|`[^`]*?[\u0600-\u06FF][^`]*?`""")


def _without_comments(text: str, python: bool) -> str:
    if python:
        text = re.sub(r'"""[\s\S]*?"""', "", text)
        text = re.sub(r"'''[\s\S]*?'''", "", text)
        return re.sub(r"(?m)#.*$", "", text)
    text = re.sub(r"/\*[\s\S]*?\*/", "", text)
    return re.sub(r"(?m)(^|[^:'\"\\])//.*$", r"\1", text)


def files() -> list[Path]:
    found = [*ROOT.glob("*.py"), *ROOT.glob("tts/*.py"), *ROOT.glob("drivers/*.py"),
             *ROOT.glob("ui/*.js"), *ROOT.glob("ui/looks/*.js"), *ROOT.glob("ui/lang/*.js"),
             ROOT / "ui" / "index.html", *ROOT.glob("desktop/*.js"), *ROOT.glob("desktop/*.html")]
    return sorted(p for p in found if p.is_file())


def count() -> dict[str, int]:
    out = {}
    for path in files():
        rel = path.relative_to(ROOT).as_posix()
        if rel in HOMES:
            continue
        text = _without_comments(path.read_text(encoding="utf-8", errors="ignore"), path.suffix == ".py")
        n = len(LITERAL.findall(text))
        if n:
            out[rel] = n
    return out


class Ratchet(unittest.TestCase):
    def test_no_file_gains_an_arabic_sentence(self):
        allowed = json.loads(BASELINE.read_text(encoding="utf-8"))
        grew = {f: (allowed.get(f, 0), n) for f, n in count().items() if n > allowed.get(f, 0)}
        self.assertFalse(grew, "Arabic written into code (file: allowed -> now). Put it through t() "
                               f"in ui/lang/*.js or i18n.py instead: {grew}")

    def test_the_baseline_comes_down_with_the_strings(self):
        allowed = json.loads(BASELINE.read_text(encoding="utf-8"))
        now = count()
        slack = {f: (n, now.get(f, 0)) for f, n in allowed.items() if now.get(f, 0) < n}
        self.assertFalse(slack, "Strings moved out -- lower the baseline so they cannot come back "
                                f"(tests/test_i18n_ratchet.py --write): {slack}")


if __name__ == "__main__":
    if "--write" in sys.argv:
        numbers = count()
        BASELINE.write_text(json.dumps(numbers, ensure_ascii=False, indent=1, sort_keys=True) + "\n",
                            encoding="utf-8")
        print(f"{sum(numbers.values())} Arabic literals in {len(numbers)} files")
    else:
        unittest.main()
