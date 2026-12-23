"""The panel's language: English first, Arabic a switch (started).


One setting, `ui.language` in settings.json, read here and nowhere else. The page gets it as its
<html lang dir> when it is served (server.py), so there is no first frame in the wrong direction;
the page's words come from ui/i18n.js, the server's from `t` below.

THE LANGUAGES ARE THE BOOKS. A
language is a file in ui/lang/ -- `<code>.js`, with its own name and direction in the keys
`language.name` and `language.dir`. Nothing else lists them: the settings menu, the served tag and
the page all ask `available()`. A new language is one file, and a key it lacks shows in English:

    python i18n.py new de "Deutsch" a book with its name and direction only (ltr unless `rtl`)
    python i18n.py missing de the keys it still lacks, with the English to translate
    python i18n.py list every language and how much of English it covers

DEFAULT is English. A sentence the server still writes in Arabic by hand shows in Arabic on the
English page until it moves to a key; tests/test_i18n_ratchet.py counts those down.
"""
from __future__ import annotations

import html
import json
import re
import sys
from pathlib import Path

import settings

ENGLISH = "en"
DEFAULT = "en"
UI_BOOKS = Path(__file__).resolve().parent / "ui" / "lang"
TOKEN = re.compile(r"\{\{([\w.-]+)\}\}")
#: The page's opening tag as the file has it; page() writes the chosen language over it.
HTML_TAG = re.compile(r'<html lang="[^"]*" dir="[^"]*">')
#: What a language's file may be called: a language code, never a path (it goes into a file name).
CODE = re.compile(r"^[a-z]{2,3}(-[a-z0-9]{2,8})?$")
META = ("language.name", "language.dir")



_READ: dict[Path, tuple[tuple[float, int], dict[str, str]]] = {}


def ui_book(lang: str) -> dict[str, str]:
    """The page's words (ui/lang/<lang>.js): a JS module that is one object literal, a key a line.
    Read again only when the file changed: language() asks on every page served."""
    if not CODE.match(str(lang)):
        raise ValueError(f"not a language code: {lang!r}")
    path = UI_BOOKS / f"{lang}.js"
    info = path.stat()
    stamp = (info.st_mtime, info.st_size)
    if path in _READ and _READ[path][0] == stamp:
        return _READ[path][1]
    text = path.read_text(encoding="utf-8")
    body = re.sub(r",\s*}$", "}", text[text.index("{"):text.rindex("}") + 1])
    book = json.loads(body)
    _READ[path] = (stamp, book)
    return book


def available() -> list[dict[str, object]]:
    """Every language there is a book for, English first: its code, its own name, its direction and
    how much of the English book it has (a key it lacks is shown in English)."""
    english = {k for k in ui_book(ENGLISH) if k not in META}
    out = []
    for path in sorted(UI_BOOKS.glob("*.js"), key=lambda p: (p.stem != ENGLISH, p.stem)):
        if not CODE.match(path.stem):
            continue
        try:
            book = ui_book(path.stem)
        except (OSError, ValueError):
            continue                            # a broken book is not offered; `list` says which
        way = book.get("language.dir")
        out.append({"code": path.stem, "name": book.get("language.name") or path.stem,
                     "dir": way if way in ("ltr", "rtl") else "ltr",
                     "covers": round(100 * len(english & set(book)) / max(len(english), 1))})
    return out


def codes() -> list[str]:
    return [lang["code"] for lang in available()]


def language() -> str:
    """The language the panel is set to: one there is a book for, whatever the file says."""
    chosen = str((settings.section("ui") or {}).get("language") or DEFAULT).lower()
    return chosen if chosen in codes() else DEFAULT


def direction(lang: str | None = None) -> str:
    lang = lang or language()
    return next((l["dir"] for l in available() if l["code"] == lang), "ltr")


def choose(lang: str) -> str:
    """Their pick from the settings: kept only when there is a book for it."""
    lang = str(lang or "").lower()
    if lang not in codes():
        raise ValueError("unknown language")
    settings.remember("ui", "language", lang)
    return lang


def t(key: str, lang: str | None = None, **values) -> str:
    """The sentence for `key` in the panel's language; English when that language lacks it, and
    the key itself when both do -- a missing string shows as its name, never as nothing.

    The server's sentences live in the same books as the page's, under `server.*` (stage 4): a language stays one file, and `missing` lists what the server lacks as well."""
    lang = lang or language()
    try:
        text = ui_book(lang).get(key) or ui_book(ENGLISH).get(key) or key
    except (OSError, ValueError):
        text = key
    return text.format(**values) if values else text


def html_tag(lang: str | None = None) -> str:
    """The page's opening tag, as served."""
    lang = lang or language()
    return f'<html lang="{lang}" dir="{direction(lang)}">'


def page(body: bytes, lang: str | None = None) -> bytes:
    """index.html as served: its <html> tag in the panel's language, and every {{key}} in it replaced
    by that key's words from the page's book. Done here, not by a script on load, for
    the same reason as the tag: the first frame is already in the right language. English when this
    language lacks a key, the key itself when both do -- as t() does on the page."""
    lang = lang or language()
    books = (ui_book(lang), ui_book(ENGLISH))

    def words(match: re.Match) -> str:
        key = match[1]
        return html.escape(books[0].get(key) or books[1].get(key) or key, quote=True)

    text = HTML_TAG.sub(html_tag(lang), body.decode("utf-8"), count=1)
    return TOKEN.sub(words, text).encode("utf-8")


# ---------------------------------------------------------------- adding a language


def write_book(lang: str, book: dict[str, str]) -> Path:
    """A book in the shape ui_book reads, the page imports and the merge judges write: one object
    literal, a key a line in key order, each ending in a comma. An existing book keeps its first line."""
    path = UI_BOOKS / f"{lang}.js"
    head = (path.read_text(encoding="utf-8").splitlines()[0] if path.exists() else
            f"/* {book.get('language.name', lang)}. Keys and rules: ../i18n.js · adding a language: i18n.py. */")
    lines = [head, "export default {"]
    lines += [f"  {json.dumps(k, ensure_ascii=False)}: {json.dumps(book[k], ensure_ascii=False)}," for k in sorted(book)]
    path.write_text("\n".join(lines + ["}"]) + "\n", encoding="utf-8")
    return path


def new_book(lang: str, name: str, way: str = "ltr") -> Path:
    if not CODE.match(lang) or (UI_BOOKS / f"{lang}.js").exists():
        raise ValueError(f"{lang}: not a code, or its book is already there")
    if way not in ("ltr", "rtl") or not name.strip():
        raise ValueError("a name, and a direction of ltr or rtl")
    return write_book(lang, {"language.dir": way, "language.name": name.strip()})


def missing(lang: str) -> dict[str, str]:
    """What the book still lacks, with the English it stands in for."""
    have = ui_book(lang)
    return {k: v for k, v in ui_book(ENGLISH).items() if k not in have and k not in META}


def main(argv: list[str]) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    if argv[:1] == ["new"] and len(argv) >= 3:
        print(new_book(argv[1], argv[2], "rtl" if "rtl" in argv[3:] else "ltr"))
        return 0
    if argv[:1] == ["missing"] and len(argv) == 2:
        print(json.dumps(missing(argv[1]), ensure_ascii=False, indent=1))
        return 0
    if argv[:1] == ["list"]:
        for lang in available():
            print(f"{lang['code']:6} {lang['dir']}  {lang['covers']:3}%  {lang['name']}")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
