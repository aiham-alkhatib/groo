"""The program's guide for its own agents.


Two uses, one text. When the user asks "how do I...?", the agent answers from the page's guide instead
of guessing a button. And before it touches a page's data, the same page's guide says which file holds
it, what the agent may change, and what only the user does.

WHERE IT LIVES

guide/en/*.md in the program: basics.md for the whole panel and one file per side-panel page (the names
in rail.PAGES). Written in English like every instruction; the agent answers in the user's own
language. A button is never written by hand: the text says {{layout.menu.today}} and `render` puts the
panel's own words there, in the panel's language. So the guide names what the user sees, in their language,
and a renamed button changes the guide with it. tests/test_guide.py fails on a key the books do not have,
a page with no guide, or a guide that has grown past its size.

HOW IT REACHES THE AGENT

Not on every turn: that would be thousands of words paid for each time. `place` writes the guide for
the agent's own pages into GUIDE_DIR in its folder, only when the text changed, and removes the pages it
no longer has; the turn's note (`note`) names the files and says when to read them. The folder starts
with a dot: the files page and the study panel do not list it, the move-to list and the agent's notes
(focus.py) skip it by name. The agent never writes it; the next turn writes it over.
"""
from __future__ import annotations

import re
from pathlib import Path

import i18n
import rail

ROOT = Path(__file__).resolve().parent / "guide" / "en"
GUIDE_DIR = ".groo-guide"
BASICS = "basics"
#: Each file at most this many characters before rendering: the agent reads one when it needs it, and a
#: page that needs more than this is a page whose guide is explaining instead of guiding.
MAX_CHARS = 6000
KEY = re.compile(r"\{\{([\w.-]+)\}\}")
SLOT = re.compile(r"\{\w+\}")

#: The line on every turn. English, as every instruction.
NOTE = (
    "How this program works is written for you in " + GUIDE_DIR + "/ in your working folder: basics.md (the "
    "whole panel) and one file per page of your side panel: {files}. When the user asks how to do something "
    "in the program, read the right file first and answer from it, naming buttons and places exactly as "
    "written there, in their language; if it is not written there, say you do not know rather than guess a "
    "button. Before you add, change or read a page's data, read that page's file: it says which file holds "
    "the data, what you may change, and what only the user does. Never write in " + GUIDE_DIR + "/: the "
    "program writes it."
)


def pages(minion, *, developer: bool | None = None) -> list[str]:
    """The agent's side-panel pages, as ui/rail.js railPages draws them (tests/test_guide.py holds the
    two together). `profile` stays: it is drawn in the settings, and the user asks about it all the same."""
    own = [p for p in (getattr(minion, "rail", None) or []) if p in rail.PAGES]
    out = list(dict.fromkeys(own or ["profile"]))
    if rail.developer() if developer is None else developer:
        for p in ("plugins", "connectors", "skills"):
            if p not in out:
                out.append(p)
    code = any(p in own for p in ("plugins", "connectors", "skills"))
    if code and "files" not in out:
        out.append("files")
    if not code and "files" in out:
        out.remove("files")
    if "work" in out:
        out.remove("work")
    if code:
        out.insert(out.index("files") if "files" in out else len(out), "work")
    if "profile" in out:
        out.remove("profile")
        out.append("profile")
    return out


def source(name: str) -> str:
    return (ROOT / f"{name}.md").read_text(encoding="utf-8")


def render(text: str, lang: str | None = None) -> str:
    """{{key}} -> the panel's own words in quotes, in its language (English where that book lacks the key).
    A {slot} inside a label (a name, a number) reads as "…": the guide speaks of every company, not one."""
    lang = lang or i18n.language()
    try:
        book, english = i18n.ui_book(lang), i18n.ui_book(i18n.ENGLISH)
    except (OSError, ValueError):
        book, english = {}, i18n.ui_book(i18n.ENGLISH)

    def word(match: re.Match) -> str:
        label = book.get(match.group(1)) or english.get(match.group(1)) or match.group(1)
        return "“" + SLOT.sub("…", label).strip() + "”"
    return KEY.sub(word, text)


def place(cwd: str, names: list[str], lang: str | None = None) -> list[str]:
    """Write basics and the named pages' guides into the agent's folder; drop the pages it no longer has.
    Returns the file names written there. Nothing at all when the folder is not there."""
    base = Path(cwd) if cwd else None
    if not base or not base.is_dir():
        return []
    folder = base / GUIDE_DIR
    folder.mkdir(exist_ok=True)
    wanted = [BASICS] + [n for n in names if (ROOT / f"{n}.md").is_file()]
    files = [f"{n}.md" for n in wanted]
    for name, file in zip(wanted, files):
        original = source(name)
        if name == "work" and any(p in names for p in ("posts", "schedule", "overview")):
            # Content exposes only the sandbox; do not tell it to open absent shell/browser tabs.
            original = "# {{layout.menu.sandbox}}\n\n" + original.split("## {{work.view.board}}", 1)[-1]
        text = render(original, lang)
        target = folder / file
        try:
            same = target.read_text(encoding="utf-8") == text
        except OSError:
            same = False
        if not same:
            target.write_text(text, encoding="utf-8")
    for old in folder.glob("*.md"):
        if old.name not in files:
            old.unlink()
    return files


def note(cwd: str, names: list[str], lang: str | None = None) -> str | None:
    files = place(cwd, names, lang)
    return NOTE.format(files=", ".join(files[1:]) or "none") if files else None
