"""A track is a skill, and the agent's instructions stay the same in every track.

WHY. Anthropic's commerce-agents reference (docs: "three layers") keeps the system prompt fixed from
request to request: a rule for one tool goes in that tool's description, a rule for most conversations
in the fixed instructions, and a procedure for a few requests in a skill that loads when it is needed.
A prompt that changes per request breaks the prompt cache and makes every turn cost more. Until today a
conversation's track joined the agent's instructions (hub._note_for), so every switch to another track
changed the start of the prompt -- on the user's own subscription, a lost cache is a limit reached
sooner.

So now:
  * the fixed instructions carry the INDEX of the tracks only (`index`), the same in all of them;
  * each track is a skill in the agent's folder, `.claude/skills/track-<id>/SKILL.md` (`sync`), named
    by the track's id so a rename rewrites one file and moves nothing;
  * which track a conversation is in rides with the message (`turn_line`), after the cached part.

The skills are ours: each folder carries source.json with `by: tracks`, and only such a folder is ever
rewritten or removed. They are not offered as `/name` commands (skill_runtime.given_to skips them):
they are a track's way of working, not something to run.
"""
from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path
from typing import Any

import vault
from skill_runtime import GIVEN_FOLDER

BY = "tracks"
PREFIX = "track-"


def name_of(track: dict[str, Any]) -> str:
    """The skill's folder and name: `track-<id>`. The id is 8 hex characters (conversations.add_track)."""
    return PREFIX + "".join(ch for ch in str(track.get("id") or "") if ch.isalnum()).lower()[:16]


def _shelf(cwd: str) -> Path:
    return Path(vault.resolve(cwd)) / GIVEN_FOLDER


def version_of(track: dict[str, Any]) -> str:
    """Eight hex characters that change whenever the track's name or way of working does.

    WHY (live check, tools/eval_tracks.py): a skill the agent has read stays in the
    conversation, and an engine that stays up never reads it again. After a track's way of working was
    edited mid-session the agent kept signing with the old one. So the version rides in the skill AND in
    every message's track line: a mismatch is the agent's sign to read the skill again."""
    name = str(track.get("name") or "").strip()
    note = str(track.get("note") or "").strip()
    return hashlib.sha1(f"{name}\n{note}".encode("utf-8")).hexdigest()[:8]


def text_of(track: dict[str, Any]) -> str:
    """SKILL.md for one track. The description is JSON-quoted, which is valid YAML for any name."""
    name = str(track.get("name") or "").strip()
    note = str(track.get("note") or "").strip()
    description = (f'How this agent works in its "{name}" track. Use it whenever a message says the '
                   f'conversation is in the "{name}" track.')
    body = note or "No extra way of working was written for this track: do this kind of work as you always do."
    return (f"---\nname: {name_of(track)}\ndescription: {json.dumps(description, ensure_ascii=False)}\n---\n\n"
            f"# Track: {name}\n\nVersion {version_of(track)} of this track's way of working.\n\n{body}\n\n"
            "This is one of your tracks, not a separate agent: everything you know and remember from your "
            "other tracks still applies here.\n")


def _ours(folder: Path) -> bool:
    try:
        held = json.loads((folder / "source.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(held, dict) and held.get("by") == BY


def is_track_skill(folder: Path) -> bool:
    return folder.name.startswith(PREFIX) and _ours(folder)


def sync(cwd: str, tracks: list[dict[str, Any]]) -> list[str]:
    """Make the agent's folder hold exactly one skill per track. Writes only what differs, so calling it
    every turn costs a few small reads. A folder by that name that is not ours is never touched.
    Returns the names written or removed."""
    if not cwd:
        return []
    shelf = _shelf(cwd)
    wanted = {name_of(t): t for t in tracks if t.get("id")}
    changed = []
    for name, track in wanted.items():
        folder = shelf / name
        if folder.exists() and not _ours(folder):
            continue
        text = text_of(track)
        head = folder / "SKILL.md"
        try:
            if head.is_file() and head.read_text(encoding="utf-8") == text:
                continue
            folder.mkdir(parents=True, exist_ok=True)
            head.write_text(text, encoding="utf-8")
            (folder / "source.json").write_text(json.dumps({"by": BY, "track": track["id"]}), encoding="utf-8")
            changed.append(name)
        except OSError:
            continue
    try:
        here = [p for p in shelf.iterdir() if p.is_dir() and p.name.startswith(PREFIX)]
    except OSError:
        here = []
    for folder in here:
        if folder.name not in wanted and _ours(folder):
            shutil.rmtree(folder, ignore_errors=True)
            changed.append(folder.name)
    return changed


def index(tracks: list[dict[str, Any]]) -> str | None:
    """The line in the fixed instructions: the tracks there are, and where each one's way of working is.
    The same in every conversation of the agent; it changes only when the user adds, renames or removes one."""
    named = [t for t in tracks if t.get("id") and t.get("name")]
    if not named:
        return None
    listed = ", ".join(f'"{t["name"]}" ({name_of(t)})' for t in named)
    return (f"Your conversations are grouped in tracks: {listed}. Each track's way of working is the skill "
            f"of that name in {GIVEN_FOLDER.as_posix()}/ in your folder. When a message says which track "
            "its conversation is in, follow that track's skill; a message with no track line is in none. "
            "You are one agent with one memory in all of them.")


def turn_line(track: dict[str, Any] | None) -> str:
    """Ahead of the user's words: which track this conversation is in. Empty when it is in none."""
    if not track or not track.get("id"):
        return ""
    return (f'[This conversation is in your "{track.get("name", "")}" track -- skill {name_of(track)}, '
            f"{GIVEN_FOLDER.as_posix()}/{name_of(track)}/SKILL.md, version {version_of(track)}. "
            "If the version of it you last read is not this one, its way of working has changed: "
            "read the skill again before you answer, and follow the new one.]\n\n")
