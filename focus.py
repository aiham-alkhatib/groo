r"""What the minion has learned about them, read back out of its own notes.

THE ONE DECISION THAT SHAPES THIS

The sections are not in this file. The language tutor finds new patterns in the user's
German as the user goes and writes them down themselves; the day the user adds a section
called "listening sentences" it has to appear here without anyone editing a program.
So the structure is read out of the headings the minion actually wrote --
`##` is a section, `###` under it is an item, and a list under a section with
no `###` is its items -- and the panel draws whatever it finds. Hard-coding
"weak points, vocabulary, sentences" would mean the first new section costs a
release.

WHICH FILES

The `.md` in the minion's own folder, which is exactly the set the files tab
hides: that tab is the material the user brought in, this one is what the minion
made of it. Its own card is skipped, so are CLAUDE.md and COMMANDS.md -- they
configure the minion rather than record anything about them -- and so are the
`<name>.pdf.md` sidecars, which are extracted material and belong to the
other tab.

Reading only. This never writes to the minion's folder: what is in there is
the minion's writing, and a panel that edits it behind the minion's back
would make the two disagree about what was said.
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
from pathlib import Path
from typing import Any

import settings as app_settings
import walls

ROOT = Path(__file__).resolve().parent

HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*$")
BULLET = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(.*?)\s*$")
FENCE = re.compile(r"^\s*(```|~~~)")
# A row of a table, which several of these notes use instead of a list.
ROW = re.compile(r"^\s*\|(?!\s*[-: |]+\|\s*$)(.+)\|\s*$")
MARKS = re.compile(r"[*_`]+")

DEFAULTS: dict[str, Any] = {
    # Files that configure the minion or belong to another tab. Globs against
    # the file name, so a new sidecar type is one line rather than a release.
    "skip": [
        "CLAUDE.md", "COMMANDS.md", "فهرس*.md", "* — مينيون *.md", "* — minion *.md",
        "*.pdf.md", "*.docx.md", "*.txt.md", "*.csv.md",
        "خطة التحضير*.md",
    ],
    "skip_dirs": ["Archive", ".obsidian", ".git", ".minions", "Inbox"],
    "max_files": 30,
    "max_items": 40,
    "item_max": 160,
}


def settings() -> dict[str, Any]:
    return app_settings.section("focus", DEFAULTS)


def _clean(text: str, cap: int) -> str:
    return MARKS.sub("", text).strip(" |·-—–").strip()[:cap]


def _read(path: Path, conf: dict[str, Any]) -> dict[str, Any] | None:
    """One file as a title and its sections."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None

    title = ""
    sections: list[dict] = []
    current: dict | None = None
    fenced = False
    frontmatter = text.startswith("---")
    cap = int(conf["item_max"])

    for number, line in enumerate(text.splitlines(), start=1):
        if frontmatter:
            if number > 1 and line.strip() == "---":
                frontmatter = False
            continue
        if FENCE.match(line):
            fenced = not fenced
            continue
        if fenced:
            continue

        head = HEADING.match(line)
        if head:
            depth, said = len(head[1]), _clean(head[2], cap)
            if not said:
                continue
            if depth == 1 and not title:
                title = said
                continue
            if depth <= 2:
                current = {"title": said, "items": [], "line": number}
                sections.append(current)
                continue
            # Deeper than a section: one of the things in it. This is where
            # The language tutor's own patterns live -- "### 🔴 Adjektivendungen" is an
            # item, and nothing here needed to know that in advance.
            if current is not None:
                current["items"].append({"said": said, "line": number, "kind": "head"})
            continue

        if current is None:
            continue
        # A section that keeps its things as a list or a table rather than as
        # sub-headings. Only counted when the section has no sub-headings, or
        # a section of five patterns each with three bullets would report 20.
        if any(item.get("kind") == "head" for item in current["items"]):
            continue
        bullet = BULLET.match(line)
        if bullet:
            said = _clean(bullet[1], cap)
            if said:
                current["items"].append({"said": said, "line": number})
            continue
        row = ROW.match(line)
        if row:
            # The whole row, not its first cell. A counter table's first
            # column is "🔄 قيد الحفظ" ("still memorising") and its second is the number, and one
            # without the other is not the thing the row says.
            cells = [_clean(cell, cap) for cell in row[1].split("|")]
            said = " · ".join(cell for cell in cells if cell)
            if said:
                current["items"].append({"said": said[:cap], "line": number})

    for section in sections:
        section["count"] = len(section["items"])
        del section["items"][int(conf["max_items"]):]
    sections = [s for s in sections if s["count"]]
    if not sections:
        return None
    return {"file": path.name, "title": title or path.stem, "sections": sections}


def browser_profile(names: list[str]) -> bool:
    """A Chromium profile keeps `Local State` at its top. Thousands of files,
    never a note: walking 18 of them, left in a folder by a browser experiment,
    was most of the 2.2 s the notebook took to open."""
    return "Local State" in names


def _markdown(base: Path, skip_dirs: set[str], who: str) -> list[Path]:
    """Every.md under `base`, in the order `sorted(base.rglob("*.md"))`
    gives -- but without walking into folders whose notes would be thrown
    away anyway: skipped names, the wall (a rule covers everything under its
    folder) and browser profiles. The per-file checks in read() still run;
    this only stops the walk from paying for what they would reject."""
    found: list[Path] = []
    for root, dirs, files in os.walk(base):
        if browser_profile(files):
            dirs[:] = []
            continue
        here = Path(root)
        dirs[:] = [d for d in dirs
                   if d.casefold() not in skip_dirs
                   and not walls.denied(who, str((here / d).relative_to(base)))]
        found += [here / name for name in files if name.lower().endswith(".md")]
    return sorted(found)


def read(cwd: str, who: str = "", *, first: bool = False) -> dict[str, Any]:
    """Everything the minion has written about them, as sections.

    `first` stops at the first section found: the tab list only asks whether
    there is anything, and asks every time a minion is opened."""
    conf = settings()
    base = Path(cwd)
    if not base.is_dir():
        return {"groups": [], "files": []}

    skip = [str(pattern) for pattern in conf["skip"]]
    skip_dirs = {str(name).casefold() for name in conf["skip_dirs"]}
    # Agent configuration and skill sources are not personal observations.
    skip_dirs.update({'.agents', '.claude', '.codex', '.groo-guide', '05 skills',
                      '00 السكيلات والقواعد'})
    groups: list[dict] = []
    read_files: list[str] = []

    for path in _markdown(base, skip_dirs, who):
        if len(read_files) >= int(conf["max_files"]):
            break
        relative = path.relative_to(base)
        if any(part.casefold() in skip_dirs for part in relative.parts[:-1]):
            continue
        # The wall. This walks the whole tree, so without it a minion with the whole
        # vault would read every note in it, the sensitive folders included.
        if walls.denied(who, str(relative.parent)):
            continue
        if any(fnmatch.fnmatch(path.name, pattern) for pattern in skip):
            continue
        group = _read(path, conf)
        read_files.append(path.name)
        if group:
            group["where"] = str(path.parent.relative_to(base)).replace("\\", "/").strip(".")
            groups.append(group)
            if first:
                break

    return {"groups": groups, "files": read_files}
