r"""What a minion is allowed to do, in words rather than in a file.

THE GAP THIS CLOSES

The creation page said, correctly, that a new minion arrives able to do
nothing. The user read that and asked the obvious next question: then how does it
get anything? And the honest answer was that there was no way to give it
anything from the panel at all -- `allowed_tools` and `add_dirs` were read by
the drivers and written by nobody, so every grant since the first minion was
made by opening a JSON file by hand. A minion born in the panel was therefore
a minion that could not work until the user left the panel.

WHAT THIS IS

Five switches and a list of projects. The switches are groups, not tool names:
the user is deciding whether something may read their files or run commands on theirs
machine, and "Bash, PowerShell" is the implementation of that decision rather
than the decision itself.

    read                 Read · Glob · Grep
    write                Write · Edit
    run commands         Bash · PowerShell
    internet             WebFetch · WebSearch
    organise its work    TodoWrite

WHAT IS DELIBERATELY NOT A SWITCH

`Task`. It starts assistants of its own, and how many and with what is not a
thing one checkbox can honestly describe -- so it is neither offered nor taken
away. Whatever a minion already holds outside these groups is kept exactly as
it was: this screen adds and removes what it names, and nothing else. The coding minion
has `Task` because the user gave it, and a save from here must not quietly
un-give it.

FOLDERS BY NAME, NEVER BY PATH

No screen in this program shows a path. So the folders offered are
the projects, by their own names, and the path is worked out here. Folders
granted from outside the vault -- the coding minion has two, on another drive -- cannot
be turned back into a path from a name this screen could offer, so they are
never touched: they are listed by their own last part, locked, and left alone.

And the minion's own folder is listed too, ticked and locked. It was left out
at first because it needs no granting, which was true and still read wrong:
with two other projects ticked and its own not, the screen looked as if the
minion could not build anything. A folder a minion always has is a folder the
screen has to show.

WHAT A GRANT IS NOT

It is not a sandbox. These flags say what the engine is handed; the process is
still the user's, with the user's own reach. And a warm session keeps the
flags it started with, so a grant lands on the next conversation rather than
in the middle of this one.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import i18n
import vault

#: The groups, in the order they are shown. The words are what the user reads; the
#: tools are what the engine is handed.
GROUPS: dict[str, dict[str, Any]] = {
    "read":  {"said": "server.powers.read.said",     "tools": ["Read", "Glob", "Grep"],
              "note": "server.powers.read.note"},
    "write": {"said": "server.powers.write.said",       "tools": ["Write", "Edit"],
              "note": "server.powers.write.note"},
    "run":   {"said": "server.powers.run.said",       "tools": ["Bash", "PowerShell"],
              "note": "server.powers.run.note"},
    "web":   {"said": "server.powers.web.said",    "tools": ["WebFetch", "WebSearch"],
              "note": "server.powers.web.note"},
    "notes": {"said": "server.powers.notes.said",        "tools": ["TodoWrite"],
              "note": "server.powers.notes.note"},
}

#: Running commands is not a switch on anyone's screen: what is offered is read,
#: web and write. The full key -- a program running commands on the user's own
#: machine -- is not a checkbox they are asked to understand.

#: Locked is not removed. The group stays defined, because the coding minion holds Bash and
#: a minion that holds a thing must keep holding it; it is simply not drawn, not
#: proposed by the design call, and not managed by a save. This set is the one
#: place that opens it.
PAID = {"run"}

#: What every agent can do whatever its switches say, because the engine hands it over.
#: Claude Code is given Bash and PowerShell on every turn (PANEL_TOOLS in
#: drivers/claude_code.py), and a command that only reads runs without asking -- measured that
#: day with no settings at all: `cat` and `ls` ran, `mkdir` was refused for want of approval.
#: Codex always has its shell too, inside its read-only or folder-write sandbox. A screen
#: must not say an agent cannot run commands while it does, so it is listed on every
#: "what it can do", ticked and locked like its own folder -- not a switch, since nothing here
#: turns it off, and still not a grant: `wanted_tools` never adds it to `allowed_tools`.
#: tests/test_powers.py ties this list to PANEL_TOOLS, so the words follow the engine.
ALWAYS = ["run"]

#: The groups a screen may draw, in order.
OFFERED = [key for key in GROUPS if key not in PAID]

#: Every tool an OFFERED group names. Anything outside this set -- `Task`, and now
#: `Bash`/`PowerShell` -- is none of this screen's business and survives a save
#: untouched. This is what keeps the coding minion's shell across the first save made after
#: `run` came off the screen.
MANAGED = {tool for key in OFFERED for tool in GROUPS[key]["tools"]}

#: Where minions' folders sit inside the home: at its top (newborn.PROJECTS).
PROJECTS = ""

#: What a minion gets when nobody said. The design call proposes a set from the
#: description, but the
#: other door into this page -- filling it in by hand -- has no description to design
#: from, and the draft path has no design behind it either. So: it can look at
#: its own folder and search the web, and it cannot write or run anything.
#: Writing and running are the two that need a reason, and "nobody said" is not
#: one. Changed from the minion's settings like everything else here.
QUIET = {"read": True, "web": True, "notes": True}

#: The colours a minion can be, offered on the settings screen. The same ten
#: `newborn.py` hands out at birth, so the shelf the user picks from afterwards is the
#: shelf it was dressed from -- and a colour typed by hand is accepted too.
SPARE_COLORS = [
    "#5cd6c0", "#f07a9c", "#8fd15c", "#d1a05c", "#7c9cff",
    "#e05c5c", "#a0e05c", "#c05cf0", "#5cb8f0", "#f0c85c",
]

#: A colour is a colour. Anything else is a string going into a stylesheet.
COLOR_OK = re.compile(r"^#[0-9a-fA-F]{6}$")

#: A name becomes a folder at birth and a label for ever after. Renaming does not
#: move the folder -- the minion keeps the home it was made in -- so this only has
#: to stop a paragraph arriving where a name belongs.
NAME_MAX = 40


def groups() -> list[dict[str, Any]]:
    """The switches as anything outside this module should see them: a key, the
    words on the screen, and what saying yes costs. `held` draws them and the
    design call weighs them; neither is handed the tool names, because neither
    is deciding which tools a group stands for."""
    return [{"key": key, "said": i18n.t(GROUPS[key]["said"]), "note": i18n.t(GROUPS[key]["note"])}
            for key in OFFERED]


def always() -> list[dict[str, Any]]:
    """What every agent can do, in the same shape as `groups()`: shown, never switched."""
    return [{"key": key, "said": i18n.t(GROUPS[key]["said"]), "note": i18n.t(f"server.powers.{key}.always")}
            for key in ALWAYS]


def _projects_root() -> Path | None:
    try:
        return (vault.root() / PROJECTS).resolve()
    except OSError:
        return None


def projects() -> list[str]:
    """Every project folder, by name. The whole menu of places to grant."""
    root = _projects_root()
    if root is None or not root.is_dir():
        return []
    try:
        return sorted(p.name for p in root.iterdir()
                      if p.is_dir() and not p.name.startswith("."))
    except OSError:
        return []


def _named(folder: str) -> str:
    """The project name a granted folder stands for, or "" if it is not one.

    Compared as resolved paths rather than as strings: the registry holds some
    of these with a backslash and some without, and two spellings of one folder
    must not read as two folders."""
    root = _projects_root()
    if root is None or not folder:
        return ""
    try:
        here = Path(folder).resolve()
        rel = here.relative_to(root)
    except (OSError, ValueError):
        return ""
    return rel.parts[0] if len(rel.parts) == 1 else ""


def held(minion: Any) -> dict[str, Any]:
    """What this minion can do now, ready to be drawn as switches and ticks."""
    tools = set(getattr(minion, "allowed_tools", None) or [])
    folders = list(getattr(minion, "add_dirs", None) or [])
    names, outside = [], []
    for folder in folders:
        name = _named(folder)
        if name:
            if name not in names:
                names.append(name)
        else:
            # Named by its own last part rather than counted: a number would not tell the user
            # that the folders a minion works in are there.
            # A folder's name is not a path: the tree at
            # C:\dev\app shows as `app` and the drive is nobody's business.
            here = Path(folder).name or str(folder)
            if here not in outside:
                outside.append(here)
    home = getattr(minion, "cwd", "") or ""
    return {
        "minion": getattr(minion, "id", ""),
        "name": getattr(minion, "name", ""),
        # Its face, in the three parts a person recognises it by. Here because this
        # is the screen the user opens to change a minion, its colour included.
        # The shelf of faces is in ui/shapes.js and the
        # colours below; both are offered, and neither is enforced -- a colour the user
        # types themselves is their colour.
        "emoji": getattr(minion, "emoji", "") or "",
        "color": getattr(minion, "color", "") or "",
        "colors": SPARE_COLORS,
        # Its character, which it chose for itself at birth and may have rewritten
        # since. Shown here because this is the screen the user opens to change a minion,
        # and it belongs here: not a box at birth, a box after.
        "style": getattr(minion, "style", "") or "",
        # A group is on when every tool in it is held. Half a group is the
        # result of a hand-edited file, and it reads as off rather than as on:
        # saying "it can write" when it holds Write and not Edit is the kind of
        # half-true this screen exists to stop.
        "tools": {key: all(t in tools for t in GROUPS[key]["tools"]) for key in OFFERED},
        "groups": groups(),
        "always": always(),
        "folders": names,
        # Granted from outside the vault, by name. Kept in the answer because the
        # screen no longer offers folders at all: what a minion can see is
        # worked out from its design rather than ticked by hand. Left here so a
        # caller can still say what it holds without asking for a path.
        "outside": outside,
        # Its own folder. Never needs granting and never comes off -- a minion
        # that cannot reach its own project is not a minion -- but it is shown,
        # ticked and locked, because a screen that silently leaves out the one
        # folder a minion actually works in reads as a minion that cannot work.
        "home": _named(vault.resolve(home)) or "",
        # A minion at the top works in the home itself, which is not a project and has no
        # name in that list. Said in words rather than left as an empty line.
        "home_all": not str(home).strip(),
    }


def wanted_face(said: Any) -> dict[str, str]:
    """The parts of a face a save is allowed to change, checked one by one.

    Only what is actually there: a screen that sends `{"color": "..."}` must not
    blank the name, so a missing key is "leave it" and an empty string is too.
    Nothing here can fail the save -- a colour that is not a colour is dropped
    and the rest goes through, because losing a rename over a bad swatch is a
    worse answer than ignoring the swatch."""
    said = said if isinstance(said, dict) else {}
    out: dict[str, str] = {}

    name = " ".join(str(said.get("name") or "").split())[:NAME_MAX]
    if name:
        out["name"] = name

    # One glyph, the way conceive.py holds the design to one: a model or a paste
    # can carry "📈 (نمو)" ("growth"), and a sentence is not a face.
    for ch in str(said.get("emoji") or ""):
        if ch.isspace() or ord(ch) < 0x2000:
            continue
        out["emoji"] = ch
        break

    color = str(said.get("color") or "").strip()
    if COLOR_OK.match(color):
        out["color"] = color.lower()
    return out


def wanted_tools(current: list[str], switches: dict[str, Any]) -> list[str]:
    """The tool list after a save: the groups the user set, plus whatever the user holds
    that this screen does not manage."""
    keep = [t for t in (current or []) if t not in MANAGED]
    out = list(keep)
    # OFFERED, not GROUPS: a `run: true` arriving in a request body -- from a
    # browser, from a design call, from a hand-written file -- is not a grant.
    # A locked group is given somewhere else or not at all.
    for key in OFFERED:
        if switches.get(key):
            for tool in GROUPS[key]["tools"]:
                if tool not in out:
                    out.append(tool)
    return out


def wanted_folders(current: list[str], names: list[Any]) -> list[str]:
    """The folder list after a save: the projects the user ticked, as paths, plus
    every granted folder this screen cannot name and therefore must not drop."""
    root = _projects_root()
    keep = [f for f in (current or []) if not _named(f)]
    out = list(keep)
    if root is None:
        return out
    allowed = set(projects())
    for name in names or []:
        name = str(name).strip()
        # Only a real project, by name. A name from the browser never becomes
        # a path by being joined to one: it has to already be on the shelf.
        if name not in allowed:
            continue
        path = str(root / name)
        if path not in out:
            out.append(path)
    return out
