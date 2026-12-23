r"""Designing a minion from a sentence.

WHAT WAS ASKED FOR

Asking five questions -- a name, an id, a face, what it does in two words, and
how it talks -- is wrong: the id is the program's problem and not the user's;
"what it does in two words" is not a question anyone can answer; and the
character is the one thing a minion chooses for itself, so a box that types one
for it breaks that.

So there is one question. The user writes what they need, and the panel
comes back with a whole minion -- a name, a face, a character, and the skills
that fit it -- which the user then edits or throws away.

SO THIS IS A SERVICE CALL

One question, one answer. Through `engine_call`, which means no tools, no
session, no memory and no folder: the model is handed the description and the
shelf of skills that exist on this machine, and it hands back a record. It
reads nothing of the user's and writes nothing anywhere.

It costs one call, made when the user presses the button -- never while the user types.

AND WHAT COMES BACK IS NEVER TRUSTED

It is text from a language model, so every field is checked before it is
anything else. The id has to match what the registry accepts and must not be
one that exists; the face has to be one glyph rather than a sentence; and the
skills are intersected with what was offered -- a skill this program does not
have cannot be named into existence by a model that invented it. Whatever
fails is dropped or replaced, and the page still gets a minion.

AND IT ALSO PROPOSES WHAT THE MINION MAY DO

A user often does not know what to choose, and a minion born holding nothing at
all cannot do anything, so the design proposes tools and folders too.

So the record now carries `powers` (the switches a screen offers, by their keys --
tools running commands are not among them and are not designed for: powers.PAID) and
`folders` (projects, by name). Both are checked like the skills are: a switch
this program does not have is dropped, and a folder name that is not on the
shelf handed in never becomes a path. This applies only to minions born in the panel.

WHAT IT STILL DOES NOT DO

It does not create anything. What comes back is a suggestion on a screen;
`newborn.create` is the only thing that writes, and it runs because a person
pressed the button under the suggestion.
"""

from __future__ import annotations

import json
import re
import subprocess
from typing import Any

import engine_call
import i18n
from bridge import find_claude

TIMEOUT = 150
# Named rather than defaulted: this is a short reasoning task with a strict
# output shape, and the default is not the strongest model on the machine.
#
# Sonnet, measured on this exact path (engine_call flags, so no
# CLAUDE.md and no auto-memory), two passes each with an equally warm cache:
# Sonnet 4.4s/$0.0043 · Opus 7.3s/$0.0062 · Haiku 8.9s/$0.0077, all three
# returning the shape asked for. Sonnet is both the fastest and the cheapest,
# and Haiku is neither -- it read nothing from cache in either pass while
# Sonnet read 4,720. Cheaper per token is not cheaper per answer.
MODEL = "claude-sonnet-5"

# What a name, a face and a line under a face can be. Generous enough not to
# argue with a good answer, tight enough that a paragraph cannot arrive where
# a word belongs.
NAME_MAX, FIELD_MAX, STYLE_MAX, WHY_MAX = 40, 40, 300, 240
SKILLS_MAX = 6
# A minion that needs every project in the vault has not been designed, it has
# been given up on. Six is more than any brother here holds.
FOLDERS_MAX = 6
ID_OK = re.compile(r"^[a-z][a-z0-9-]{0,31}$")
WANT_MAX = 700

# In English like every instruction to a model. What the user reads -- the name,
# the line under it, the style it speaks in -- is asked for in the language and dialect of the description:
# a prompt that always asked for "an Arabic name" and "natural Syrian Levantine" would force one
# person's condition on every user.
ASK = """The user is making a new minion (an assistant that works in their panel). This is their description, in their own words:

«{want}»

Design the minion. Return **JSON only**, in exactly this shape:

{{"name":"…","id":"…","emoji":"…","field":"…","style":"…","skills":["…"],"powers":{{…}},"folders":["…"],"why":"…"}}

Rules for each field:
- **name**: a short name (one or two words) it will be called by, like «Max» or «Nora», fitting the language the description is written in. A name, not a job title.
- **id**: lowercase English letters, digits and hyphens, starting with a letter, under 32 characters. ⛔ **It must not be one of these:** {taken}
- **emoji**: **one** emoji that says what it does, with no text around it.
- **field**: its job in four words or fewer, in the language of the description. It is the small line under its name.
- **style**: how it talks, in one or two sentences, **as an instruction to it** ("Speak…", "Be…"), written in the language and dialect of the description. Fit the manner to the job: one in law is not one in marketing.
- **skills**: from the list below **only**. Take the ones directly related to its work, from zero to {skills_max}. ⛔ Do not invent a skill name that is not on the list.
- **powers**: what it may do. An object with exactly these keys, each value `true` or `false`:
{groups}
  Give it **what its work really needs**, no more and no less. One that every minion needs: `notes`.
- **folders**: the projects it needs to reach, **by their names from the list below only**, from zero to {folders_max}. Its own folder is given to it anyway, so do not name it. ⛔ Do not invent a project name.
- **why**: one sentence on why this design fits what they asked for, written in {panel} -- the language of the panel the user reads it in, whatever language the description is in.

Skills available on this machine:
{shelf}

Existing projects:
{projects}

⛔ Return JSON only. No explanation before or after it, and no ```."""


class Cannot(Exception):
    """Why no design came back, in words the user can act on."""


def _shelf(skills: list[dict[str, Any]]) -> str:
    """The skills on this machine, as a list a model can pick from by id.

    Trimmed hard: a shelf of thirty-six full descriptions is most of the prompt
    and the first sentence of each is what decides the pick anyway."""
    lines = []
    for skill in skills:
        sid = str(skill.get("id") or "").strip()
        if not sid:
            continue
        said = " ".join(str(skill.get("description") or "").split())[:140]
        lines.append(f"- {sid} — {said}" if said else f"- {sid}")
    return "\n".join(lines) or "(no skills on this machine)"


def _groups(groups: list[dict[str, Any]]) -> str:
    """The five switches as a model can weigh them: the key it must write, the
    words the user reads on the screen, and what saying yes actually costs."""
    lines = []
    for group in groups or []:
        key = str(group.get("key") or "").strip()
        if not key:
            continue
        said = " ".join(str(group.get("said") or "").split())
        note = " ".join(str(group.get("note") or "").split())
        lines.append(f"  - `{key}` — {said}" + (f" ({note})" if note else ""))
    return "\n".join(lines) or "  (none)"


def _json_of(text: str) -> dict:
    """The record out of whatever the model wrapped it in.

    Models put a JSON answer inside a fence, or under a sentence, or both. The
    braces are found rather than the wrapper stripped: there is one object in
    the answer, and it starts at the first `{` and ends at the last `}`."""
    said = (text or "").strip()
    start, end = said.find("{"), said.rfind("}")
    if start < 0 or end <= start:
        raise Cannot(i18n.t("server.conceive.error.no-design"))
    try:
        out = json.loads(said[start:end + 1])
    except ValueError:
        raise Cannot(i18n.t("server.conceive.error.unreadable"))
    if not isinstance(out, dict):
        raise Cannot(i18n.t("server.conceive.error.unreadable"))
    return out


def _one_glyph(said: str) -> str:
    """One emoji, or nothing.

    A model asked for an emoji sometimes returns "🎯 (هدف)". The first
    character that is not ASCII and not a space is the face; anything else is
    commentary, and commentary on a face is not a face."""
    for ch in str(said or ""):
        if ch.isspace() or ord(ch) < 0x2000:
            continue
        return ch
    return ""


def _fallback_id(name: str, taken: set[str]) -> str:
    """An id when the model's was unusable or already worn.

    Never derived from an Arabic name, because it cannot be: the registry
    wants Latin letters and a transliteration guessed here would be a second
    thing that can be wrong. A plain numbered id is honest, and the page lets
    them change it."""
    for n in range(2, 99):
        candidate = f"minion-{n}"
        if candidate not in taken:
            return candidate
    return "minion-99"


def judge(raw: dict, offered: set[str], taken: set[str],
          keys: list[str] | None = None, projects: set[str] | None = None) -> dict:
    """The model's answer, reduced to what this program will accept.

    Separate from the call so it can be tested without one, which is most of
    what is worth testing here: the call either works or times out, but the
    checking is where a wrong answer becomes a wrong minion."""
    name = " ".join(str(raw.get("name") or "").split())[:NAME_MAX]
    if not name:
        raise Cannot(i18n.t("server.conceive.error.no-name"))

    wanted = str(raw.get("id") or "").strip().lower()
    if not ID_OK.match(wanted) or wanted in taken:
        wanted = _fallback_id(name, taken)

    # Only what was offered. A model that names a skill this machine does not
    # have has invented one, and installing by name on its say-so is exactly
    # the hole the skills library was designed around.
    picked, seen = [], set()
    for sid in raw.get("skills") or []:
        sid = str(sid).strip()
        if sid in offered and sid not in seen:
            seen.add(sid)
            picked.append(sid)
        if len(picked) >= SKILLS_MAX:
            break

    # Exactly the switches this program has, as real booleans. A key it invented
    # is not a permission, and a missing key is a no rather than a guess: the
    # whole point of asking is that silence must not grant anything.
    said = raw.get("powers")
    said = said if isinstance(said, dict) else {}
    granted = {key: bool(said.get(key)) for key in (keys or [])}

    # Same rule as the skills, and for a sharper reason: a skill name that is not
    # on the shelf is a dead string, but a FOLDER name becomes a path somebody
    # reads files out of. It has to already be on the shelf handed in.
    shelf = projects or set()
    folders, seen_folders = [], set()
    for name_of in raw.get("folders") or []:
        name_of = str(name_of).strip()
        if name_of in shelf and name_of not in seen_folders:
            seen_folders.add(name_of)
            folders.append(name_of)
        if len(folders) >= FOLDERS_MAX:
            break

    return {
        "name": name,
        "id": wanted,
        "powers": granted,
        "folders": folders,
        "emoji": _one_glyph(raw.get("emoji")),
        "field": " ".join(str(raw.get("field") or "").split())[:FIELD_MAX],
        "style": " ".join(str(raw.get("style") or "").split())[:STYLE_MAX],
        "skills": picked,
        "why": " ".join(str(raw.get("why") or "").split())[:WHY_MAX],
    }


def _panel() -> str:
    """The panel's language by its own name ("English"), for the one line the page shows as is."""
    code = i18n.language()
    return next((str(l["name"]) for l in i18n.available() if l["code"] == code), code)


#: Arabic letters. An English panel showing an Arabic "why" was measured: the rule said
#: "the language of the description", and the engine answered in its user's own language anyway.
OTHER_SCRIPT = {"en": re.compile("[\N{ARABIC NUMBER SIGN}-\N{ARABIC LETTER HEH WITH INVERTED V}]")}


def why_fits(why: str, code: str) -> str:
    """The "why" line, or nothing when it is in a script the panel's language does not use: a line
    the user cannot read is worse than no line, and the page hides an empty one."""
    wrong = OTHER_SCRIPT.get(code)
    return "" if wrong and wrong.search(why or "") else why


def design(want: str, skills: list[dict[str, Any]], taken: list[str],
           groups: list[dict[str, Any]] | None = None,
           projects: list[str] | None = None) -> dict[str, Any]:
    """One minion for one description, or Cannot.

    `groups` and `projects` are handed in rather than imported so this module
    keeps knowing nothing about how permissions are stored -- and so `judge`
    can be tested against a shelf without a vault behind it."""
    want = " ".join(str(want or "").split())
    if len(want) < 4:
        raise Cannot(i18n.t("server.newborn.error.no-description"))
    taken_ids = {str(t).strip().lower() for t in taken or []}
    offered = {str(s.get("id") or "").strip() for s in skills or [] if s.get("id")}
    keys = [str(g.get("key") or "").strip() for g in (groups or []) if g.get("key")]
    shelf = [str(p).strip() for p in (projects or []) if str(p).strip()]

    ask = ASK.format(want=want[:WANT_MAX],
                     taken=", ".join(sorted(taken_ids)) or "(none)",
                     skills_max=SKILLS_MAX,
                     folders_max=FOLDERS_MAX,
                     groups=_groups(groups or []),
                     projects="\n".join(f"- {p}" for p in shelf) or "(no projects)",
                     shelf=_shelf(skills or []),
                     panel=_panel())
    command = engine_call.command(find_claude(), "--model", MODEL, "-p", ask)
    try:
        done = subprocess.run(command, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=TIMEOUT,
                              **engine_call.spawn())
    except FileNotFoundError:
        raise Cannot(i18n.t("server.sorter.error.no-claude"))
    except subprocess.TimeoutExpired:
        raise Cannot(i18n.t("server.conceive.error.too-slow"))
    if done.returncode != 0:
        raise Cannot(i18n.t("server.conceive.error.failed"))

    out = judge(_json_of(done.stdout or ""), offered, taken_ids, keys, set(shelf))
    out["why"] = why_fits(out.get("why", ""), i18n.language())
    out["want"] = want
    return out
