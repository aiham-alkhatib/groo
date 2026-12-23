r"""Using the skills a minion holds -- the core half of skills.py.

Step 2 of the two-installers plan: a session's `/name` (hub), the list a locked Codex session is told
about (bridge) and the box part of a locked session's policy (broker_policy) are the core's, in both
editions. Browsing shelves, bringing a skill from the internet and handing it out stay in skills.py,
which ships with the programmers' edition only and re-exports these names.

ONE LIST, FOUR PLACES. A skill reaches a session by four roads that must agree on what
a skill is: `given_to`/`invocation` here, the broker's `use_skill` (broker.py, which imports nothing of
the panel's on purpose, so it keeps its own copy of the folder and the name rule), the tool list the
lock allows (brokered.TOOL_NAMES), and the box part of the policy (broker_policy.box_section).
tests/test_skill_runtime.py holds them to the same folder, name rule and size.

Nothing here goes to the network.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import settings as app_settings
import vault
import instance

SECTION = "skills"                     # settings.json: {skill id: [minion ids]}
ROOT = Path(__file__).resolve().parent
# Downloaded skills live in the program's folder, never in their vault: the vault is their writing.
STORE = instance.state_dir() / "skills-store"
# The box's package wheels, downloaded when a skill that needs them is brought, checked against pins.
WHEELS = STORE / ".wheels"
# Skills we wrote and tested, shipped in the program: given by id `builtin:<name>`, never downloaded.
BUILTIN = ROOT / "catalog" / "skills"
# Where a minion reads its own skills from: the tool looks inside the folder it runs in.
GIVEN_FOLDER = Path(".claude") / "skills"


def assignments() -> dict[str, list[str]]:
    """Which minions were given which skill. Unknown shapes in the file are ignored, not trusted."""
    out: dict[str, list[str]] = {}
    for key, held in app_settings.section(SECTION).items():
        if isinstance(held, list):
            out[str(key)] = [str(m) for m in held]
    return out


# ---------------------------------------------------------------- reading a SKILL.md


def _front_matter(text: str) -> dict[str, str]:
    """name/description out of a SKILL.md header, without a YAML parser for three keys.

    A description is often folded over several lines (`description: >`), and dropping it left cards
    with nothing to say, so the indented lines under a key are joined onto it.
    """
    if not text.startswith("---"):
        return {}
    end = text.find(chr(10) + "---", 3)
    if end == -1:
        return {}
    out: dict[str, str] = {}
    key = ""
    for line in text[3:end].splitlines():
        if line.startswith((" ", "\t")) and key:
            out[key] = (out[key] + " " + line.strip()).strip()
            continue
        if ":" in line and not line.startswith("#"):
            key, _, held = line.partition(":")
            key = key.strip().lower()
            held = held.strip().strip('"').strip("'")
            out[key] = "" if held in (">", "|", ">-", "|-") else held
    return out


def _plain(said: str) -> str:
    """A line of a rulebook, without the marks that only mean something to an editor.

    Their vault skills are written in Markdown, so the first line of prose arrives carrying `**`, a
    `[[link|label]]` and backticks. On a card that is noise.
    """
    text = str(said or "")
    text = re.sub(r"\[\[([^\]|]*\|)?([^\]]*)\]\]", r"\2", text)     # [[path|label]] -> label
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)             # [label](target) -> label
    text = text.replace("**", "").replace("__", "").replace("`", "")
    return " ".join(text.split())


def _from_markdown(text: str) -> tuple[str, str]:
    """A vault rulebook: its title line, and the first line of prose under it."""
    title, desc = "", ""
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if not title and line.startswith("#"):
            title = _plain(line.lstrip("#").strip())
            continue
        if title and not line.startswith(("#", ">", "|", "---")):
            desc = _plain(line)
            break
    return title, desc


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _meta_of(folder: Path) -> dict[str, Any]:
    try:
        held = json.loads((folder / "source.json").read_text(encoding="utf-8"))
        return held if isinstance(held, dict) else {}
    except (OSError, ValueError):
        return {}


# The panel is Arabic, so the line on the card and the summary in the window are Arabic too, while the
# skill's own text stays in the language its author wrote. Written by hand in
# skills-ar.json rather than by a service: Cloud Translation is off on their project, and a skill nobody
# has translated yet is better shown in English than in a guess.
# Only on the Arabic page: the English panel showed these Arabic lines on every card,
# because this ran whatever the panel's language was. On any other page the skill's own line stands.
SAID_AR = ROOT / "skills-ar.json"
_said_cache: tuple[float, dict[str, str]] | None = None


def arabic(skill: str) -> str:
    global _said_cache
    import i18n  # here, not at the top: a module the tests import without settings on disk
    if i18n.language() != "ar":
        return ""
    try:
        stamp = SAID_AR.stat().st_mtime
    except OSError:
        return ""
    if not _said_cache or _said_cache[0] != stamp:
        try:
            held = json.loads(SAID_AR.read_text(encoding="utf-8"))
            rows = {str(k): str(v) for k, v in held.items() if not str(k).startswith("_")}
        except (OSError, ValueError):
            rows = {}
        _said_cache = (stamp, rows)
    rows = _said_cache[1]
    if skill in rows:
        return rows[skill]
    # A downloaded skill changes id (official:pdf -> store:pdf) but not its meaning, so it keeps the
    # line written for the shelf it came from (otherwise downloaded ones fall back to English).
    kind, _, name = skill.partition(":")
    if kind == "store":
        return rows.get(f"official:{name}", "")
    return ""


def short(said: str, sentences: int = 2) -> str:
    """The first couple of sentences of a description -- what it is and what it is for.

    A skill's own description is written for a model deciding whether to open it, so it runs long and
    lists every trigger. The card wants the top of it. A full stop only ends a sentence
    when a space follows it, or and would each be the end of one.
    """
    text = " ".join(str(said or "").split())
    if not text:
        return ""
    out, held = [], ""
    for piece in re.split(r"(?<=[.!\u061f])\s+", text):
        held = (held + " " + piece).strip() if held else piece
        # A break after a single letter or a known short word is an abbreviation, not an ending.
        if re.search(r"(?:^|\s)(?:[A-Za-z]|e\.g|i\.e|vs|etc)\.$", held):
            continue
        out.append(held)
        held = ""
        if len(out) >= sentences:
            break
    if held and len(out) < sentences:
        out.append(held)
    made = " ".join(out).strip()
    if made and made[-1] not in ".!\u061f":
        made += "."
    return made[:320]


# ---------------------------------------------------------------- a minion's own shelf, and /name
#
# WHY (parity item "slash commands and skills in the lock"). In Claude Code a
# skill is also a command: `/pdf make this a pdf`. The panel's menu knew ten commands of its own and no
# skill, and a locked session could not run one at all (`--disable-slash-commands`). So the panel runs
# them itself, the same way on every engine: the typed line stays what the user wrote, and the engine gets
# the skill's text with their words under it. What a skill CAN do is still what the session can do --
# this hands over instructions, never a tool.

#: A skill's name as typed after the slash: a folder's name, nothing a path could be made of.
SLASH_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
#: A skill is instructions, not a book, and the whole of it rides in one message.
SKILL_TEXT = 200_000


def _shelf(cwd: str) -> Path:
    return Path(vault.resolve(cwd)) / GIVEN_FOLDER


def _own_skill(shelf: Path, name: str) -> Path | None:
    """SKILL.md of one skill on this shelf, or None. A link anywhere on the way is not followed: a
    locked session's broker refuses one, and the menu must not offer what the session cannot read."""
    if not SLASH_NAME.match(name or ""):
        return None
    folder = shelf / name
    try:
        for step in (shelf.parent, shelf, folder):
            if step.is_symlink() or step.is_junction():
                return None
        head = folder / "SKILL.md"
        return head if head.is_file() and not head.is_symlink() else None
    except OSError:
        return None


def given_to(cwd: str) -> list[dict[str, str]]:
    """The skills in this minion's folder: what its sessions load and what `/name` runs.

    The folder is the truth, not the settings: it is what the engine -- or the broker -- reads. A skill
    the user put there by hand counts, exactly as it does in Claude Code.
    """
    shelf = _shelf(cwd)
    try:
        folders = sorted(p.name for p in shelf.iterdir() if p.is_dir())
    except OSError:
        return []
    out = []
    for name in folders:
        head = _own_skill(shelf, name)
        if not head:
            continue
        # A track's skill (track_skills.py) is the track's way of working, not a command.
        if _meta_of(head.parent).get("by") == "tracks":
            continue
        text = _read(head)
        front = _front_matter(text)
        title, prose = _from_markdown(text)
        known = _meta_of(head.parent).get("skill") or f"tool:{name}"
        out.append({"name": name, "title": front.get("name") or title or name,
                    "says": arabic(known) or short(front.get("description") or prose)})
    return out


def invocation(cwd: str, text: str) -> str | None:
    """What the engine is sent for `/name words`, or None when the line is not one of this minion's
    skills -- then it goes as the user typed it, and nothing about it changes."""
    if not isinstance(text, str) or not text.startswith("/"):
        return None
    typed = re.split(r"\s", text[1:], maxsplit=1)[0]
    words = text[1 + len(typed):].strip()
    name = {s["name"].lower(): s["name"] for s in given_to(cwd)}.get(typed.lower())
    head = _own_skill(_shelf(cwd), name) if name else None
    if not head:
        return None
    body = _read(head)[:SKILL_TEXT]
    asked = words or "(nothing more -- do what the skill is for)"
    return (f"The user ran the skill /{name}. Follow its instructions below for this request. "
            f"Files it mentions are in {GIVEN_FOLDER.as_posix()}/{name}/ in your folder.\n\n"
            f'<skill name="{name}">\n{body}\n</skill>\n\nThe request: {asked}')
