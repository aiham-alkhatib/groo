"""What a public repository must not carry: the private product this one was cut from, the diary of
its making, and anything shaped like a live secret.

test_identity.py keeps people's names out. This keeps out the rest:

  PRIVATE  words of the closed product Groo was cut from. Like test_identity's lists, kept as the
           first sixteen hex digits of the SHA-256 of the lower-cased word, so the guard does not
           name what it guards. A hit fails with the file and the line, never the word.
  DATES    a calendar date inside a comment (Python comments and docstrings, // and /* */ in JS and
           CSS, also inside a shader held in a template literal, <!-- --> in HTML), and a day and
           month alone in brackets, "(dd.mm)". A comment says what the code does and why; when it was decided
           belongs to git. Dates in data (a model card's "checked") are not comments and pass.
  SECRETS  an API key, token or private key anywhere. Tests may hold one only if it is plainly made
           up (a run like ABCDEFGH or 12345678 in it).

.venv/Scripts/python tests/test_public_clean.py --hash WORD   a word's entry for PRIVATE
"""
from __future__ import annotations

import hashlib
import io
import re
import sys
import tempfile
import tokenize
import unittest
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEXT = {".py", ".js", ".mjs", ".cjs", ".html", ".css", ".json", ".md", ".txt", ".toml", ".yml", ".yaml", ".svg"}
SKIP = {".git", "node_modules", ".venv", "__pycache__", "logs"}
WORD = re.compile(r"[^\W_]+")

PRIVATE = frozenset(("18d3ff76e4f58f71",))

DATE = re.compile(r"\b\d{1,2}\.\d{1,2}\.20\d\d\b|\b20\d\d-\d\d-\d\d\b|\([0-3]?\d\.(?:0[1-9]|1[0-2])\)")
SECRET = re.compile(
    r"sk-ant-[A-Za-z0-9_-]{8,}"
    r"|\bsk-[A-Za-z0-9]{20,}"
    r"|AIza[0-9A-Za-z_-]{30,}"
    r"|\bghp_[A-Za-z0-9]{20,}"
    r"|github_pat_[A-Za-z0-9_]{20,}"
    r"|\bAKIA[0-9A-Z]{16}\b"
    r"|\bxox[baprs]-[A-Za-z0-9-]{10,}"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----"
)
MADE_UP = ("ABCDEFGH", "abcdefgh", "12345678", "XXXXXXXX", "xxxxxxxx", "00000000")


@lru_cache(maxsize=None)
def entry(word: str) -> str:
    return hashlib.sha256(word.lower().encode("utf-8")).hexdigest()[:16]


def carried(root: Path = ROOT) -> list[Path]:
    """Every text file in the tree, as test_identity.py reads it."""
    paths = (p for p in root.rglob("*") if not SKIP & set(p.relative_to(root).parts))
    return sorted(p for p in paths if p.is_file() and p.suffix in TEXT)


def py_comments(text: str) -> list[tuple[int, str]]:
    """Comments and docstrings, each with the line it starts on."""
    out: list[tuple[int, str]] = []
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(text).readline))
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return out
    before = None
    for tok in tokens:
        if tok.type == tokenize.COMMENT:
            out.append((tok.start[0], tok.string))
        elif (tok.type == tokenize.STRING and tok.string.lstrip("rbuRBU").startswith(('"""', "'''"))
              and (before is None or before.type in (tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT))):
            out.append((tok.start[0], tok.string))
        if tok.type not in (tokenize.NL, tokenize.COMMENT):
            before = tok
    return out


def c_comments(text: str, html: bool = False) -> list[tuple[int, str]]:
    """// and /* */ comments (JS, CSS), or <!-- --> and the /* */ of inline styles (HTML). Strings and
    template literals are stepped over so a "//" inside a URL is not a comment."""
    out: list[tuple[int, str]] = []
    i, n = 0, len(text)
    while i < n:
        if html and text.startswith("<!--", i):
            j = text.find("-->", i)
            j = n if j < 0 else j + 3
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            j = n if j < 0 else j + 2
        elif not html and text.startswith("//", i):
            j = text.find("\n", i)
            j = n if j < 0 else j
        elif not html and text[i] in "'\"`":
            quote, j = text[i], i + 1
            while j < n and text[j] != quote and not (quote != "`" and text[j] == "\n"):
                j += 2 if text[j] == "\\" else 1
            if quote == "`":
                # A template literal may hold a shader (GLSL) with comments of its own.
                first = text.count("\n", 0, i)
                out += [(first + line, body) for line, body in c_comments(text[i + 1:j])]
            i = j + 1
            continue
        else:
            i += 1
            continue
        out.append((text.count("\n", 0, i) + 1, text[i:j]))
        i = j
    return out


def comments(path: Path, text: str) -> list[tuple[int, str]]:
    if path.suffix == ".py":
        return py_comments(text)
    if path.suffix in {".js", ".mjs", ".cjs", ".css"}:
        return c_comments(text)
    if path.suffix == ".html":
        return c_comments(text, html=True)
    return []


def read(root: Path = ROOT) -> dict[str, list[str]]:
    """Where each kind of trace stands, as file:line."""
    found: dict[str, list[str]] = {"private": [], "dates": [], "secrets": []}
    for path in carried(root):
        rel = path.relative_to(root).as_posix()
        text = path.read_text(encoding="utf-8", errors="ignore").replace("\r\n", "\n")
        in_tests = rel.startswith("tests/")
        for number, line in enumerate(text.split("\n"), start=1):
            if any(entry(word) in PRIVATE for word in WORD.findall(line)):
                found["private"].append(f"{rel}:{number}")
            for match in SECRET.finditer(line):
                fake = in_tests and (match.group().startswith("-----BEGIN")
                                     or any(run in match.group() for run in MADE_UP))
                if not fake:
                    found["secrets"].append(f"{rel}:{number}")
        for start, body in comments(path, text):
            for match in DATE.finditer(body):
                found["dates"].append(f"{rel}:{start + body.count(chr(10), 0, match.start())}")
    return found


class PublicClean(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.found = read()

    def test_the_private_product_is_named_nowhere(self) -> None:
        self.assertFalse(self.found["private"], "a word of the closed product stands at: "
                                                + ", ".join(self.found["private"][:20]))

    def test_comments_carry_no_dates(self) -> None:
        self.assertFalse(self.found["dates"], "a date in a comment (say why, not when): "
                                              + ", ".join(self.found["dates"][:20]))

    def test_no_secret_is_carried(self) -> None:
        self.assertFalse(self.found["secrets"], "something shaped like a live key stands at: "
                                                + ", ".join(self.found["secrets"][:20]))

    def test_the_list_holds_no_word(self) -> None:
        for found in PRIVATE:
            self.assertRegex(found, r"^[0-9a-f]{16}$")

    def test_it_bites(self) -> None:
        """Planted traces in a scratch tree: each is found, at its line, and nothing else is."""
        word = "zzqproduct"
        key = "sk-ant-" + "api03-" + "Qw7Rt9Yp2Lk5Mn8Bv"
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "tests").mkdir()
            (root / "logs").mkdir()
            (root / "a.py").write_text(f'"""Made for {word}."""\nx = "2026-01-02"\n# decided 03.04.2026\n',
                                       encoding="utf-8")
            (root / "b.js").write_text("const u = 'https://x.y/2026-01-02' // fine\n/* moved 2026-05-06 */\n"
                                       "const fs = `#version 300 es\nfloat k = 0.25; // set (19.09)\n`\n",
                                       encoding="utf-8")
            (root / "c.html").write_text("<p>2026-01-02</p>\n<!-- since 07.08.2026 -->\n", encoding="utf-8")
            (root / "d.json").write_text('{"checked": "2026-01-02", "key": "%s"}\n' % key, encoding="utf-8")
            (root / "tests" / "e.py").write_text('k = "sk-ant-api03-ABCDEFGHIJKLMNOP"\nj = "%s"\n' % key,
                                                 encoding="utf-8")
            (root / "logs" / "f.txt").write_text(f"{word} {key}\n", encoding="utf-8")
            planted = PRIVATE | {entry(word)}
            this = sys.modules[__name__]
            original, this.PRIVATE = this.PRIVATE, frozenset(planted)
            try:
                found = read(root)
            finally:
                this.PRIVATE = original
        self.assertEqual(found["private"], ["a.py:1"])
        self.assertEqual(found["dates"], ["a.py:3", "b.js:2", "b.js:4", "c.html:2"])
        self.assertEqual(found["secrets"], ["d.json:1", "tests/e.py:2"])


if __name__ == "__main__":
    if "--hash" in sys.argv:
        print(entry(sys.argv[sys.argv.index("--hash") + 1]))
    else:
        unittest.main()
