r"""A minion made tonight appears in the row tonight.

THE PROBLEM THIS SOLVES

A new minion used to mean editing minions.json by hand and restarting the
panel. Nobody should have to do either.

WHERE THE FAMILY IS WRITTEN

`.minions/family.json`, inside the home -- the folder the person chose on first
run (homefolder.py). The panel reads it, merges what it finds, and notices when
it changes. `home` below is that folder, always: nothing here looks for a
particular minion to find out where it is.

Nothing is deleted from it, and the panel adds to it in exactly one place:
when a person presses the button in the creation dialog. That press is the whole
act of making a minion -- see the proposal section at the foot of this file.
Nothing else here writes. minions.json stays the panel's own base and wins on
a clash, so a mistake in the home cannot quietly redefine an existing
minion.

WHAT AN ENTRY HAS TO SAY, AND WHAT IT DOES NOT

Five fields: id, name, emoji, field, cwd. Everything else has a default that
is chosen rather than blank -- a colour and a voice picked from the ones
nobody is using, and all four notebook panels. The point is that a new minion
arrives with a face of its own instead of arriving grey and silent and
waiting for someone to finish it.

Tools and add_dirs are the exception: they start empty and stay empty. A new
minion may read and write nothing until the user grants it, which is rule 3 of
the constitution and not something a JSON file gets to skip.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import i18n
import powers
import rail
import vault
import walls
from powers import QUIET

HERE = Path(__file__).resolve().parent

# The family beyond the registry, relative to the home. A dot-folder, so it is
# never mistaken for a minion's own folder when the home is walked.
VAULT_FILE = ".minions/family.json"

# Voices and colours nobody has yet. Picked by position rather than at random
# so the same minion gets the same face every time the panel starts -- a
# minion whose colour changes on restart is not a minion with a colour.
SPARE_VOICES = [
    "ar-XA-Chirp3-HD-Achernar", "ar-XA-Chirp3-HD-Despina", "ar-XA-Chirp3-HD-Erinome",
    "ar-XA-Chirp3-HD-Gacrux", "ar-XA-Chirp3-HD-Kore", "ar-XA-Chirp3-HD-Laomedeia",
    "ar-XA-Chirp3-HD-Rasalgethi", "ar-XA-Chirp3-HD-Schedar", "ar-XA-Chirp3-HD-Umbriel",
    "ar-XA-Chirp3-HD-Vindemiatrix", "ar-XA-Chirp3-HD-Zubenelgenubi",
]
SPARE_COLORS = [
    "#5cd6c0", "#f07a9c", "#8fd15c", "#d1a05c", "#7c9cff",
    "#e05c5c", "#a0e05c", "#c05cf0", "#5cb8f0", "#f0c85c",
]
SPARE_GEMINI = ["Kore", "Leda", "Aoede", "Zephyr"]

TEMPLATE: dict[str, Any] = {
    "_note": (
        "The minions made on the panel. An entry added here by hand shows up in the row "
        "without a restart. The panel adds to this file only when you press the button "
        "in the creation dialog, and never deletes from it."
    ),
    "_required": (
        "Five fields per minion: id (lowercase Latin, no spaces) · name · emoji · "
        "field (what it does, in a few words) · cwd (its folder, relative to this home "
        "-- for example `Writer`, not the full path)."
    ),
    "_optional": (
        "Everything else has a chosen default: a colour and a voice nobody is using, and "
        "all four notebook panels. Set them if you like: color · google_voice · voice · "
        "style · greeting · note · panels · model · tongue."
    ),
    "_permissions": (
        "allowed_tools and add_dirs written here are ignored. What a minion may do is set "
        "on its settings screen, not by a file it could edit itself."
    ),
    "_example": {
        "id": "example", "name": "Example", "emoji": "🧪",
        "field": "a trial field", "cwd": "Example",
    },
    "minions": [],
}


def vault_file(home: str) -> Path:
    return Path(home) / VAULT_FILE


def _is_the_vault(home: str) -> bool:
    """Is this actually the home, or somewhere the panel ended up pointing?

    `ensure` and `ensure_proposal` create files, and they create them wherever
    they are told. A missing `vault` setting resolves every relative folder
    against the panel's own directory, and the first thing that happens is two
    template files appearing in the source tree -- which is exactly what
    happened, and would be someone's Program Files on another machine.

    So creation is allowed only where these files belong. Reading is not
    guarded: a read of a file that is not there returns nothing, which is
    already the right answer.
    """
    try:
        return Path(home).resolve() == vault.root().resolve()
    except OSError:
        return False


def ensure(home: str) -> Path:
    """The file exists and explains itself, or it is created saying so."""
    path = vault_file(home)
    if path.exists() or not _is_the_vault(home):
        return path
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(TEMPLATE, ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8")
    except OSError as why:
        print(f"[newborn] could not create {path}: {why}")
    return path


def _face(entry: dict, taken_colors: set[str], taken_voices: set[str],
          rank: int) -> dict:
    """A colour and a voice of its own, from what nobody is using."""
    if not entry.get("color"):
        free = [c for c in SPARE_COLORS if c not in taken_colors]
        entry["color"] = free[rank % len(free)] if free else SPARE_COLORS[rank % len(SPARE_COLORS)]
    if not entry.get("google_voice"):
        free = [v for v in SPARE_VOICES if v not in taken_voices]
        entry["google_voice"] = free[rank % len(free)] if free else SPARE_VOICES[rank % len(SPARE_VOICES)]
    if not entry.get("voice"):
        entry["voice"] = SPARE_GEMINI[rank % len(SPARE_GEMINI)]
    if not entry.get("panels"):
        entry["panels"] = ["book", "calendar", "files", "focus"]
    if not entry.get("style"):
        entry["style"] = "Speak naturally, in the language of the sentence, in a clear and calm tone:"
    # Never inherited from the file, whatever it says. A minion designed on the creation
    # page gets what the person pressed a button under; this is a JSON file in the home,
    # where minions work, and a file that can grant itself tools only has to be written once.
    # The proposal arrives able to do nothing and `create` decides what it gets.
    entry["allowed_tools"] = []
    entry["add_dirs"] = []
    return entry


def read(home: str, existing: dict[str, Any]) -> list[dict]:
    """New minions from the home, ready to be turned into Minion objects.

    `existing` is what the panel already has, by id: anything already known
    is skipped rather than merged, so the file cannot redefine a minion of the
    registry by reusing its id."""
    path = vault_file(home)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except (ValueError, OSError) as why:
        # Loud, because a silent parse failure here looks exactly like a family
        # nobody ever made.
        print(f"[newborn] {path.name} unreadable: {why}")
        return []

    entries = data.get("minions") or []
    if not isinstance(entries, list):
        print(f"[newborn] {path.name}: 'minions' should be a list")
        return []

    taken_colors = {str(m.get("color") or "") for m in existing.values()}
    taken_voices = {str(m.get("google_voice") or "") for m in existing.values()}
    out: list[dict] = []
    for rank, raw in enumerate(entries):
        if not isinstance(raw, dict):
            continue
        entry = dict(raw)
        missing = [f for f in ("id", "name", "cwd") if not str(entry.get(f) or "").strip()]
        if missing:
            print(f"[newborn] skipped an entry missing {', '.join(missing)}")
            continue
        if entry["id"] in existing or any(o["id"] == entry["id"] for o in out):
            continue
        # Written relative to the vault, checked absolute. A file from
        # before this change holds a full path and still works -- vault.resolve
        # takes both.
        if not Path(vault.resolve(str(entry["cwd"]))).is_dir():
            print(f"[newborn] {entry['id']}: folder does not exist yet")
            continue
        entry.setdefault("emoji", "🐣")
        entry.setdefault("field", "")
        entry = _face(entry, taken_colors, taken_voices, rank)
        taken_colors.add(entry["color"])
        taken_voices.add(entry["google_voice"])
        out.append(entry)
    return out


def stamp(home: str) -> float:
    """When the vault file last changed, for noticing that it did."""
    try:
        return vault_file(home).stat().st_mtime
    except OSError:
        return 0.0


# ---- a minion being proposed ----------------------------------------------
#
# Making a minion is not a thing a program should do on a sentence. A person asks
# one of their minions for a new one; that minion thinks about what it would be
# and writes it down here; the panel puts it in front of the person with its
# colour and its face; they change whatever they want and press the button. Only
# that press creates anything.
#
# So there are two files and they mean different things. This one is a
# question waiting for an answer. `family.json` is the answer, and it
# is the only thing the panel ever appends to -- once, on a human press.

PROPOSAL_FILE = ".minions/proposal.json"

PROPOSAL_TEMPLATE: dict[str, Any] = {
    "_note": (
        "A minion asked to design a new one writes its proposal here. The panel opens a "
        "dialog with the whole of it -- name, face, colour, character -- for the person to "
        "edit and approve. Only their press of the button makes the minion."
    ),
    "_how": (
        "Fill `proposal` with the fields below and the panel picks it up within seconds. "
        "Once the minion is made (or the person declines) `proposal` goes back to empty -- "
        "so anything in it means a question is open."
    ),
    "_fields": (
        "id · name · emoji · field (what it does) · cwd (its folder) · "
        "style (character and tone) · why (why this minion, in a sentence) · "
        "skills (suggested skills, a list) · build (how it will be built, two lines) · "
        "color (optional)"
    ),
    "proposal": {},
}


def proposal_file(home: str) -> Path:
    return Path(home) / PROPOSAL_FILE


def ensure_proposal(home: str) -> Path:
    path = proposal_file(home)
    if path.exists() or not _is_the_vault(home):
        return path
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(PROPOSAL_TEMPLATE, ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8")
    except OSError as why:
        print(f"[newborn] could not create {path}: {why}")
    return path


def proposal(home: str, existing: dict[str, Any]) -> dict | None:
    """What is being asked for, dressed with the defaults it did not give.

    Comes back with a colour and a voice already chosen so the dialog can show
    a face rather than a form -- the user is approving a minion, not filling in a
    record."""
    try:
        data = json.loads(proposal_file(home).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (ValueError, OSError) as why:
        print(f"[newborn] proposal unreadable: {why}")
        return None
    raw = data.get("proposal")
    if not isinstance(raw, dict) or not raw.get("name"):
        return None
    entry = dict(raw)
    entry.setdefault("id", "")
    entry.setdefault("emoji", "🐣")
    entry.setdefault("field", "")
    taken_colors = {str(m.get("color") or "") for m in existing.values()}
    taken_voices = {str(m.get("google_voice") or "") for m in existing.values()}
    entry = _face(entry, taken_colors, taken_voices, len(existing))
    entry["_palette"] = [c for c in SPARE_COLORS if c not in taken_colors][:8]
    return entry


def clear_proposal(home: str) -> None:
    """The question has been answered. Emptied rather than deleted, so the
    file keeps explaining itself for the next time."""
    path = proposal_file(home)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError, FileNotFoundError):
        data = dict(PROPOSAL_TEMPLATE)
    data["proposal"] = {}
    try:
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8")
    except OSError as why:
        print(f"[newborn] could not clear the proposal: {why}")


def default_model(engine: str, rows: list[dict] | None) -> str:
    """The model a minion born with none gets, from the engine's own list: Claude -> the newest Sonnet, Codex -> its cheapest. "Cheapest" is not guessed: it is
    the family the engine itself describes as fast and affordable (model_cards.FAMILIES, Luna), and
    the newest open one of it. Before this a newborn was written with no model at all and fell to
    whatever the CLI defaults to. No list yet (the engine not asked) -> "" and the old behaviour."""
    import model_cards   # here, not at the top: model_cards reads the catalog, newborn is imported early
    return model_cards.model_for(engine, {"level": "fast"}, rows or []).get("model", "")



#: What a draft keeps of the page (create): the description is cut where the design step cuts it.
WANT_MAX = 700
SKILLS_KEPT = 12
TRACKS_KEPT = 20          # a ready agent's tracks (ui/starters.js); conversations.py holds the real limits


def born_tracks(sent: Any) -> list[dict]:
    """A ready agent's tracks as the page sent them: names and lines, words only, cut short.
    conversations.add_track checks them again when they are planted."""
    out: list[dict] = []
    for item in sent if isinstance(sent, list) else []:
        if not isinstance(item, dict):
            continue
        name = " ".join(str(item.get("name") or "").split())[:40]
        note = " ".join(str(item.get("note") or "").split())[:400]
        if name and all(t["name"].casefold() != name.casefold() for t in out):
            out.append({"name": name, "note": note})
    return out[:TRACKS_KEPT]

def create(home: str, entry: dict, existing: dict[str, Any],
           draft: bool = False) -> dict:
    """Write the minion into the registry, finished or as a draft.

    A draft is a real minion in the row with a mark saying it is not done --
    because being half way through setting one
    up and wanting to stop is the normal case, and the alternative was losing
    the work or finishing it under pressure. Calling the same function again
    with the same id finishes it."""
    wanted = {k: v for k, v in entry.items() if not k.startswith("_")}
    for field in ("id", "name"):
        if not str(wanted.get(field) or "").strip():
            raise ValueError(i18n.t("server.newborn.error.missing", field=field))
    # The id becomes a session name, a query parameter and half a file name
    # before it becomes anything else, so it is held to what those can carry.
    wanted["id"] = str(wanted["id"]).strip().lower()
    if not ID_OK.match(wanted["id"]):
        raise ValueError(i18n.t("server.newborn.error.id"))
    # The name becomes a folder. Windows will refuse most of what could go
    # wrong in it, but `..` and a slash are not refused, they are followed.
    wanted["name"] = FOLDER_BAD.sub("_", str(wanted["name"]).strip()).strip(". ")
    if not wanted["name"]:
        raise ValueError(i18n.t("server.newborn.error.name"))
    # Worked out rather than asked for. No screen in this program shows a path
    # so no screen can ask them to type one either -- a minion
    # lives beside its brothers under the projects folder, named after itself.
    #
    # And a cwd that *is* sent is held to the same place. This is the one
    # endpoint that makes something with a working directory, and a working
    # directory is what the files tab, the calendar and the focus tab then
    # walk -- so a path from the browser here is a path the browser chooses
    # for the panel to read from. It has to live under the projects folder.
    projects = (Path(home) / PROJECTS).resolve()
    sent = str(wanted.get("cwd") or "").strip()
    folder = Path(vault.resolve(sent)).resolve() if sent else projects / wanted["name"]
    try:
        inside = folder.relative_to(projects)
    except ValueError:
        raise ValueError(i18n.t("server.newborn.error.outside-projects"))
    # A folder of its own, never the home itself and never the panel's corner of it.
    if not inside.parts or inside.parts[0].startswith("."):
        raise ValueError(i18n.t("server.newborn.error.folder-unavailable"))
    if walls.denied(EVERYONE, str(folder.relative_to(Path(home).resolve()))):
        raise ValueError(i18n.t("server.newborn.error.folder-unavailable"))
    # Written down relative to the vault, so this registry can be copied to
    # another machine, restored from a backup or carried on a stick. `folder`
    # stays absolute below, because that is what has to be created.
    wanted["cwd"] = vault.store(folder)
    wanted["draft"] = bool(draft)
    # A finished minion cannot be made twice; a draft can be finished. The
    # difference is the whole reason drafts exist, so the guard has to know it.
    was = existing.get(wanted["id"])
    if was is not None and not was.get("draft"):
        raise ValueError(i18n.t("server.newborn.error.same-id"))
    if not folder.is_dir():
        # Made here rather than refused: the user approved a minion, and a minion
        # without a folder is a minion that cannot do anything. The folder is
        # the one thing creating it obviously implies.
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as why:
            import uploads
            raise ValueError(uploads.plain(why, i18n.t("server.newborn.error.folder")))
    # What it may do, and where (rule 3 relaxed only for
    # minions born in the panel).
    #
    # It arrives as switch keys and project NAMES, never as tool names and never as
    # paths. That is the whole safety of it: `wanted_tools` only knows five groups, and
    # `wanted_folders` turns a name into a path only when the name is already on the
    # shelf of real projects -- so `add_dirs: ["C:/"]` from a browser stays what it has
    # always been here, a field nothing reads. No path came
    # in, so no screen had to show one.
    #
    # Nobody said means QUIET, not nothing: reaching its own folder and the web, with
    # writing and running left off. A minion born unable to do anything is what this
    # default exists to stop -- but "unable to
    # do anything" is fixed by a sensible default, not by handing out a shell.
    asked = wanted.pop("powers", None)
    switches = asked if isinstance(asked, dict) else dict(QUIET)
    folders = wanted.pop("folders", None)
    # A draft keeps what the page needs to open it again where the user left it. Words, switch keys and names only -- the same
    # shelves as above decide what any of it may grant when it is finished.
    said = " ".join(str(wanted.pop("want", "") or "").split())[:WANT_MAX]
    picked = [str(s) for s in wanted.pop("skills", None) or [] if isinstance(s, str)][:SKILLS_KEPT]
    # Not the registry's: they become the agent's conversation tracks once it is finished (the route
    # plants them), and until then they wait with the draft.
    tracks = born_tracks(wanted.pop("tracks", None))
    # Its side panel's pages (rail.py): only names the panel knows are stored.
    pages = rail.checked(wanted.pop("rail", None))
    if pages:
        wanted["rail"] = pages
    wanted.pop("resume", None)
    if draft:
        wanted["resume"] = {
            "want": said,
            "powers": {str(k): bool(v) for k, v in switches.items()} if isinstance(asked, dict) else None,
            "folders": [str(f) for f in folders if isinstance(f, str)][:SKILLS_KEPT] if isinstance(folders, list) else None,
            "skills": picked,
            **({"tracks": tracks} if tracks else {}),
        }
    wanted["allowed_tools"] = powers.wanted_tools([], switches)
    wanted["add_dirs"] = powers.wanted_folders([], folders if isinstance(folders, list) else [])
    # Nothing else from the browser gets to name a path or a program.
    for key in ("model", "google_voice", "voice"):
        if key in wanted and not isinstance(wanted[key], str):
            wanted[key] = ""

    # A finished minion leaves a trace of its own: a card in its folder (without
    # one, nothing in the home knows it exists). Before the registry, so a card that cannot be written stops the
    # birth instead of leaving a minion with no card behind it.
    if not draft:
        write_card(folder, wanted, said)
        # The description it was made from lives in that card, and a fixed line of ours tells it to read
        # the card. Until then a finished minion kept nothing of it: a ready agent made from
        # a press knew its name and nothing of its job. Not the words themselves in the note -- the note
        # rides the engine's command line on every turn, and a person's free text does not belong there.
        if said and not str(wanted.get("note") or "").strip():
            wanted["note"] = i18n.t("server.newborn.note.card")

    path = ensure(home)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        data = dict(TEMPLATE)
    entries = data.get("minions")
    if not isinstance(entries, list):
        entries = []
    # Replaced in place when it is already there, so finishing a draft edits
    # the minion rather than making a second one beside it.
    for i, other in enumerate(entries):
        if isinstance(other, dict) and other.get("id") == wanted["id"]:
            entries[i] = wanted
            break
    else:
        entries.append(wanted)
    data["minions"] = entries
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    clear_proposal(home)
    # Handed back beside the entry, never written into it.
    return {**wanted, "tracks": tracks} if tracks and not draft else wanted


def card_in(folder: Path) -> Path | None:
    """The card already in a minion's folder, if there is one."""
    for card in sorted(folder.glob(CARD_GLOB)):
        if CARD.match(card.name):
            return card
    return None


def write_card(folder: Path, minion: dict, want: str = "") -> Path | None:
    """The first card of a minion born on the panel, written from what the design gave it.

    Never over a card that is there: a folder that came with a card keeps it. The file name is
    the pattern `discover` reads (CARD, name then field), so the card is found the way
    every card is found; the words inside follow the panel's language."""
    if card_in(folder) is not None:
        return None
    import datetime
    name = str(minion.get("name") or "").strip()
    field = " ".join(str(minion.get("field") or "").split())
    safe_field = FOLDER_BAD.sub("_", field).strip(". ")[:60] or name
    tools = [str(t) for t in minion.get("allowed_tools") or [] if str(t).strip()]
    body = i18n.t("server.newborn.card.body",
                  emoji=str(minion.get("emoji") or "🐣"), name=name, id=minion["id"],
                  field=field or "—", date=datetime.date.today().isoformat(),
                  style=" ".join(str(minion.get("style") or "").split()) or "—",
                  why=" ".join(str(minion.get("why") or "").split()) or "—",
                  tools=" · ".join(f"`{t}`" for t in tools) if tools
                  else i18n.t("server.newborn.card.no-tools"))
    said = " ".join(str(want or "").split())
    if said:
        body = body.rstrip("\n") + "\n\n" + i18n.t("server.newborn.card.want") + "\n\n" + said + "\n"
    card = folder / CARD_NAME.format(name=name, field=safe_field)
    card.write_text(body, encoding="utf-8")
    return card


def proposal_stamp(home: str) -> float:
    try:
        return proposal_file(home).stat().st_mtime
    except OSError:
        return 0.0


# ---- noticing a minion made by hand ----------------------------------------
#
# The proposal file above asks whoever makes a minion to learn a ritual, and on
# that failed exactly the way it deserved to: a minion was made the plain
# way -- a folder and a card in it -- and nothing was written to either panel
# file, because nobody had said they exist. The panel sat waiting for a message
# in a language only it spoke, and said nothing while it waited.
#
# So the panel reads the plain way instead. A folder in the home holding a card
# called `<name> — minion <field>.md` is a minion somebody made. That pattern is
# the registration.
#
# A folder found this way is a proposal, never a minion. It opens the same
# dialog and waits for the same button.

# Where minions' folders sit inside the home: at its top, one folder each.
PROJECTS = ""
# Whose walls apply to the home itself: the rules written for everyone (walls.py).
EVERYONE = "*"
# What an id may be: it ends up in a URL, a session name and a file name.
ID_OK = re.compile(r"^[a-z][a-z0-9-]{0,31}$")
# What a folder name may not contain, over and above what Windows refuses.
FOLDER_BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f]|\.\.')
# The card a birth writes, and every card that is read as one: the word may be
# English or Arabic, so a folder made in either language is found.
CARD_NAME = "{name} — minion {field}.md"
CARD_GLOB = "* — *.md"
CARD = re.compile(r"^(?P<name>.+?)\s+—\s+(?:minion|مينيون)\s+(?P<field>.+?)\.md$", re.IGNORECASE)
# The mark at the head of a card: the emoji before its name.
FIRST_EMOJI = re.compile(
    "[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F000-\U0001F0FF]"
)
# "الاسم (Name)", the name in Arabic then in Latin -- a card may carry the Latin name in brackets, and a Latin id
# is what the rest of the program wants: it becomes a session id and a query
# parameter before it becomes anything else.
LATIN = re.compile(r"\(([A-Za-z][A-Za-z0-9 _-]{1,24})\)")


def _card_face(card: Path) -> tuple[str, str]:
    """The emoji and the Latin id out of a card's first lines."""
    emoji, latin = "", ""
    try:
        with card.open(encoding="utf-8", errors="replace") as handle:
            for _ in range(40):
                line = handle.readline()
                if not line:
                    break
                if not emoji and line.startswith("#"):
                    found = FIRST_EMOJI.search(line)
                    if found:
                        emoji = found[0]
                if not latin:
                    found = LATIN.search(line)
                    if found:
                        latin = found[1].strip().lower().replace(" ", "-")
                if emoji and latin:
                    break
    except OSError:
        pass
    return emoji, latin


def discover(home: str, existing: dict[str, Any]) -> list[dict]:
    """Minions made by hand that the panel has never heard of.

    Matched by folder rather than by name: the folder is what a minion works
    in, and it is the one thing that cannot be two minions at once."""
    root = Path(home) / PROJECTS
    if not root.is_dir():
        return []
    known = {str(Path(str(m.get("cwd") or "")).resolve()).casefold()
             for m in existing.values() if m.get("cwd")}
    out: list[dict] = []
    for folder in sorted(root.iterdir()):
        if not folder.is_dir() or folder.name.startswith("."):
            continue
        if str(folder.resolve()).casefold() in known:
            continue
        if walls.denied(EVERYONE, f"{PROJECTS}/{folder.name}"):
            continue
        for card in sorted(folder.glob(CARD_GLOB)):
            hit = CARD.match(card.name)
            if not hit:
                continue
            emoji, latin = _card_face(card)
            out.append({
                "id": latin or folder.name,
                "name": hit["name"].strip(),
                "emoji": emoji or "🐣",
                "field": hit["field"].strip(),
                "cwd": vault.store(folder),
                "why": i18n.t("server.newborn.found.why"),
                "build": i18n.t("server.newborn.found.build"),
                "found": True,
            })
            break
    return out


def waiting(home: str, existing: dict[str, Any]) -> dict | None:
    """The one question the panel should be asking, if there is one.

    What is written in the proposal file comes first, because that is somebody
    saying something on purpose. A minion found on disk comes second."""
    asked = proposal(home, existing)
    if asked:
        return asked
    found = discover(home, existing)
    if not found:
        return None
    entry = found[0]
    taken_colors = {str(m.get("color") or "") for m in existing.values()}
    taken_voices = {str(m.get("google_voice") or "") for m in existing.values()}
    entry = _face(entry, taken_colors, taken_voices, len(existing))
    entry["_palette"] = [c for c in SPARE_COLORS if c not in taken_colors][:8]
    return entry


def blank(existing: dict[str, Any]) -> dict:
    """An empty minion, dressed the way a proposal is dressed.

    The panel's own button -- in the menu, under the notebook -- starts here
    rather than at a blank form. A colour and a voice nobody is using are
    already chosen, so what is left to fill in is the part only the user can
    decide: the name, and what it does. A form that opens grey teaches them
    that a minion is a record; a face that opens with a colour teaches them it
    is a minion.

    Nothing is written here. This is a suggestion on screen until the button
    at the foot of the page is pressed -- the same rule the proposal path
    follows, and the reason `create` is the only thing that writes.

    `_taken` is the ids already in use, so the page can say "in use" while the user
    types instead of after the user presses. Ids, not names: an id is already half a
    session name and half a file name, and it is the only field `create`
    refuses twice."""
    taken_colors = {str(m.get("color") or "") for m in existing.values()}
    taken_voices = {str(m.get("google_voice") or "") for m in existing.values()}
    entry = _face({"id": "", "name": "", "emoji": "🐣", "field": ""},
                  taken_colors, taken_voices, len(existing))
    entry["_palette"] = [c for c in SPARE_COLORS if c not in taken_colors][:8]
    entry["_taken"] = sorted(str(i) for i in existing)
    return entry


def projects_stamp(home: str) -> float:
    """When a folder was last added to or removed from the home. A
    directory's own mtime moves when its children change, which is exactly the
    event worth noticing and costs one stat call."""
    try:
        return (Path(home) / PROJECTS).stat().st_mtime
    except OSError:
        return 0.0
