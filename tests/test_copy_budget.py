"""Fewer words on the screen ().

Build sessions kept adding a sentence under every control: where a number came from, what a
button will not do, why a page looks the way it does. Nobody read them. The sources agree on the
cause and the cure: people scan, they do not read (79% scanned in the NN/g study), and concise text
tested 58% better than the same content written long. So a line of explanation is the last resort,
not the default, and the habit is held by a ratchet rather than by memory:

  LONG a string in a language book longer than LIMIT words. Each one is named in
          tests/copy-baseline.json; a new key over the limit fails with its key and its words.
  DASH a string with an em dash, the generated-copy tell. Same: named, and no new ones.

When a string is cut, the baseline comes down with it, so the lists only get shorter:

.venv/Scripts/python.exe tests/test_copy_budget.py --write

  HELP the help.* keys are the one place a full explanation lives: the window a opens (). They are out of LONG, held to HELP_LIMIT words instead, and each one
          must be opened by something in ui/, so a long text cannot be parked there for the screen.
"""
from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE = Path(__file__).with_name("copy-baseline.json")
BOOKS = {"en": ROOT / "ui" / "lang" / "en.js", "ar": ROOT / "ui" / "lang" / "ar.js"}
LIMIT = 12
HELP = "help."
HELP_LIMIT = 100

PAIR = re.compile(r'^\s*"([^"]+)":\s*"((?:[^"\\]|\\.)*)"', re.M)
PLACEHOLDER = re.compile(r"\{[^}]+\}")
WORD = re.compile(r"[^\W_]+")
# Arabic marks (shadda, damma, fatha…) are not letters to \w, so counted as two words and
# copy lost the marks that tell (change) from (other) just to pass. They do not split words.
MARKS = re.compile(r"[ً-ٰٟ]")


def strings(book: Path) -> dict[str, str]:
    return dict(PAIR.findall(book.read_text(encoding="utf-8")))


def words(text: str) -> int:
    return len(WORD.findall(MARKS.sub("", PLACEHOLDER.sub(" x ", text.replace("\\n", " ")))))


def measure() -> dict[str, dict[str, list[str]]]:
    out = {}
    for lang, book in BOOKS.items():
        found = strings(book)
        out[lang] = {
            "long": sorted(k for k, v in found.items() if words(v) > LIMIT and not k.startswith(HELP)),
            "dash": sorted(k for k, v in found.items() if "—" in v),
        }
    return out


class CopyBudget(unittest.TestCase):
    def setUp(self):
        self.base = json.loads(BASELINE.read_text(encoding="utf-8"))
        self.now = measure()

    def _check(self, kind: str, why: str):
        for lang, book in BOOKS.items():
            found = strings(book)
            new = sorted(set(self.now[lang][kind]) - set(self.base[lang][kind]))
            self.assertEqual(new, [], f"{book.name}: {why}\n" + "\n".join(
                f"  {k} ({words(found[k])} words): {found[k][:120]}" for k in new))

    def test_no_new_long_string(self):
        self._check("long", f"new strings over {LIMIT} words. Say it with the control's name, an icon "
                            "or the layout; if a line is truly needed, keep it short.")

    def test_no_new_em_dash(self):
        self._check("dash", "new strings with an em dash. Use a full stop or a comma.")

    def test_help_is_full_but_bounded(self):
        for lang, book in BOOKS.items():
            over = {k: words(v) for k, v in strings(book).items() if k.startswith(HELP) and words(v) > HELP_LIMIT}
            self.assertEqual(over, {}, f"{book.name}: help over {HELP_LIMIT} words. Split it, or say less.")

    def test_every_help_is_opened_from_a_question_mark(self):
        code = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "ui").rglob("*.js")
                         if "lang" not in p.parts and "vendor" not in p.parts)
        for key in strings(BOOKS["en"]):
            if not key.startswith(HELP):
                continue
            # `help.connectors.${b.id}` opens a family of keys from one line
            family = key.rsplit(".", 1)[0] + ".${"
            self.assertTrue(key in code or family in code, f"{key} is in the book, and nothing opens it")

    def test_baseline_only_comes_down(self):
        # A key cut short or renamed leaves a stale entry; --write clears it so the list keeps shrinking.
        for lang in BOOKS:
            for kind in ("long", "dash"):
                stale = sorted(set(self.base[lang][kind]) - set(self.now[lang][kind]))
                self.assertEqual(stale, [], f"{lang} {kind}: fixed, run --write to lower the baseline: {stale}")


class WriteOnlyLowers(unittest.TestCase):
    def test_a_new_long_string_is_not_let_in(self):
        global measure
        real = measure
        base = json.loads(BASELINE.read_text(encoding="utf-8"))
        fixed = base["en"]["long"][0]
        fake = {lang: {kind: list(keys) for kind, keys in v.items()} for lang, v in base.items()}
        fake["en"]["long"].remove(fixed)            # one was cut...
        fake["ar"]["long"].append("zz.new.long")    #... and one became long
        measure = lambda: fake  # noqa: E731
        try:
            out, refused = lowered()
        finally:
            measure = real
        self.assertNotIn(fixed, out["en"]["long"])
        self.assertNotIn("zz.new.long", out["ar"]["long"])
        self.assertEqual(refused, ["ar long: zz.new.long"])


def lowered() -> tuple[dict, list[str]]:
    """The baseline with what was fixed taken out -- and nothing added. A string that became long,
    or got a dash, stays a failure: --write is how the list comes down, never how it goes up
    (a rewrite made one string 13 words, and --write had quietly let it in)."""
    base = json.loads(BASELINE.read_text(encoding="utf-8"))
    now = measure()
    out, refused = {}, []
    for lang in BOOKS:
        out[lang] = {}
        for kind in ("long", "dash"):
            out[lang][kind] = sorted(set(base[lang][kind]) & set(now[lang][kind]))
            refused += [f"{lang} {kind}: {k}" for k in sorted(set(now[lang][kind]) - set(base[lang][kind]))]
    return out, refused


if __name__ == "__main__":
    if "--write" in sys.argv:
        out, refused = lowered()
        BASELINE.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print("written:", {lang: {kind: len(keys) for kind, keys in v.items()} for lang, v in out.items()})
        if refused:
            print("not let in (cut them, then run again):\n  " + "\n  ".join(refused))
            raise SystemExit(1)
    else:
        unittest.main()
