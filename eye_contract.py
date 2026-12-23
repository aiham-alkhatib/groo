r"""The eye's two contracts: what a picture is when it reaches a turn, and what an answer is when it
leaves one.

Why first, before any pointing or voice: the eye is meant to talk and listen like the panel's ball,
and later to point at things on the screen, explain a button, translate text and move the mouse.
Every one of those hangs on two questions this file answers once: WHICH picture is the minion talking
about (an observation, with an id, a fingerprint and a short life), and WHAT did it say (an answer in
fields -- words to show, words to speak, marks on the picture -- not a tag hidden in the text).

 * **Observation.** Made on the server from the picture itself: the id and the fingerprint are ours,
   the time is the server's clock (the shell's is not trusted, and on this machine the terminal's
   clock is known to lie). The shell says only the kind of source and the size it took -- and the size
   has to be the picture's own, read from its bytes. No title, no path, no process: a window's name
   belongs to the user, and it stays in the shell.
 * **Answer.** `display_text` and `speech_text` (the same today; speech gets its own when the eye
   speaks), `annotations` (marks inside ONE picture, 0..1 of its width and height,
   never the desktop -- the minion's [[MARKS]] line, cut off its words by eye.split_marks and let
   through only by `marks_to_show`), `needs_new_observation` (the minion asked to look), and the observation the
   marks belong to. A mark with no observation, or outside the picture, is refused -- it is not drawn
   somewhere near.
 * **Not an action.** Nothing in an answer moves the mouse or presses a key. A mark is shown; an
   action is a separate contract through the action gate, with the user's yes and a way back.

⚠️ Not covered here: the display's scale and the window's place on the screen, and where the pointer
was. Said so here so no one reads the fields that are missing as "checked and fine".
"""
from __future__ import annotations

import hashlib
import struct
import time
import uuid

import eye

#: How long a picture may be pointed at. A window that moved or changed since is not the same
#: picture, and this file cannot see that -- so the life is short rather than trusted.
#: ⚠️ A ceiling, not a promise that the picture is still true: what a window shows can change
#: while it stays where it was. For a mark it is a limit with the shell's own checks (the place, the
#: size, the owner -- eye-marks.js); for anything that ACTS on the screen it is never enough alone --
#: an action asks for a new picture of its own.
OBSERVATION_TTL = 120.0

SOURCES = ("window", "screen", "region")   # region: a part of a screen the user dragged
ANNOTATION_TYPES = ("point", "box")
ANSWER_KEYS = frozenset({"display_text", "speech_text", "annotations", "needs_new_observation",
                         "observation_id"})
MAX_TEXT = 16000
MAX_LABEL = 80
MAX_MARKS = 12
LARGEST = 16384


def size_of(data: bytes) -> tuple[int, int] | None:
    """Width and height from the picture's own bytes (PNG header, or a JPEG frame marker)."""
    if data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 24 and data[12:16] == b"IHDR":
        return struct.unpack(">II", data[16:24])
    if data.startswith(b"\xff\xd8"):
        at = 2
        while at + 9 < len(data):
            if data[at] != 0xFF:
                return None
            marker = data[at + 1]
            if marker == 0xFF:                      # fill byte
                at += 1
                continue
            length = struct.unpack(">H", data[at + 2:at + 4])[0]
            if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                height, width = struct.unpack(">HH", data[at + 5:at + 9])
                return width, height
            at += 2 + length
    return None


def _count(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= LARGEST else None


def observe(picture: eye.Picture, said: object, *, minion: str, task: str, seq: int,
            now=time.time) -> dict:
    """The picture as a turn knows it. `said` is the shell's {source, width, height}. Raises
    eye.Refused (an i18n key) when it is missing, or does not match the picture."""
    if not isinstance(said, dict) or set(said) - {"source", "width", "height"}:
        raise eye.Refused("server.eye.error.no-picture")
    width, height = _count(said.get("width")), _count(said.get("height"))
    if said.get("source") not in SOURCES or width is None or height is None:
        raise eye.Refused("server.eye.error.no-picture")
    if size_of(picture.data) != (width, height):
        raise eye.Refused("server.eye.error.no-picture")
    taken = float(now())
    return {"id": uuid.uuid4().hex, "sha256": hashlib.sha256(picture.data).hexdigest(),
            "source": said["source"], "width": width, "height": height,
            "taken_at": taken, "expires_at": taken + OBSERVATION_TTL,
            "minion": str(minion), "task": str(task), "seq": int(seq)}


def fresh(observation: dict | None, now=time.time) -> bool:
    """May this picture still be pointed at?"""
    return bool(observation) and float(now()) < float(observation.get("expires_at", 0))


def from_reply(text: str, observation_id: str | None = None, marks: list | tuple = ()) -> dict:
    """The answer -- plain words, or LOOK -- in the answer's fields, with the marks that may be shown
    (`marks_to_show`)."""
    look = eye.asks_to_look(text)
    words = "" if look else str(text or "")
    return {"display_text": words, "speech_text": words, "annotations": [] if look else list(marks),
            "needs_new_observation": look, "observation_id": observation_id}


#: A mark the minion is less sure of than this is not drawn.
#: ⚠️ Said plainly: `confidence` is the model's own word, not a calibrated probability --
#: nobody has measured that a 0.9 is right nine times in ten. And a mark that says nothing is taken
#: as 1.0 (marks_to_show), because the note asks for it on every mark (eye.MARK_NOTE) and dropping a
#: whole answer's steps for one missing word would hide what was right. So this floor drops what the
#: minion itself doubts; it is not an accuracy, and no screen or text may sell it as one.
MIN_CONFIDENCE = 0.5


def marks_to_show(marks: object, observation: dict | None, now=time.time) -> list:
    """The minion's marks as they may be drawn: all of them or none. None at all when the line was
    malformed, when ONE mark is not a mark (a list with a click in it is not trusted for the rest),
    when there is no picture from this turn or it is too old to point at. The ones it is unsure of
    are left out; the rest keep their order -- the order of the steps."""
    if not isinstance(marks, list) or not marks or len(marks) > MAX_MARKS or not all(_mark(m) for m in marks):
        return []
    if not fresh(observation, now):
        return []
    return [dict(m) for m in marks if float(m.get("confidence", 1.0)) >= MIN_CONFIDENCE]


def _unit(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and 0.0 <= value <= 1.0


def _mark(mark: object) -> bool:
    if not isinstance(mark, dict) or mark.get("type") not in ANNOTATION_TYPES:
        return False
    allowed = {"type", "x", "y", "label", "confidence"} | ({"w", "h"} if mark["type"] == "box" else set())
    if set(mark) - allowed or not (_unit(mark.get("x")) and _unit(mark.get("y"))):
        return False
    if mark["type"] == "box":
        w, h = mark.get("w"), mark.get("h")
        if not (_unit(w) and _unit(h) and w > 0 and h > 0 and mark["x"] + w <= 1.0 and mark["y"] + h <= 1.0):
            return False
    label = mark.get("label", "")
    if not isinstance(label, str) or len(label) > MAX_LABEL:
        return False
    return "confidence" not in mark or _unit(mark["confidence"])


def check_answer(answer: object) -> dict:
    """The answer, as it may leave a turn -- or eye.Refused. Every field, every time."""
    if not isinstance(answer, dict) or set(answer) != ANSWER_KEYS:
        raise eye.Refused("server.eye.error.no-answer")
    shown, spoken, marks = answer["display_text"], answer["speech_text"], answer["annotations"]
    seen, look = answer["observation_id"], answer["needs_new_observation"]
    if not (isinstance(shown, str) and isinstance(spoken, str) and len(shown) <= MAX_TEXT
            and len(spoken) <= MAX_TEXT and isinstance(look, bool)):
        raise eye.Refused("server.eye.error.no-answer")
    if seen is not None and not (isinstance(seen, str) and len(seen) == 32
                                 and all(c in "0123456789abcdef" for c in seen)):
        raise eye.Refused("server.eye.error.no-answer")
    if not isinstance(marks, list) or len(marks) > MAX_MARKS or not all(_mark(m) for m in marks):
        raise eye.Refused("server.eye.error.no-answer")
    if marks and seen is None:                      # a mark on no picture is drawn nowhere
        raise eye.Refused("server.eye.error.no-answer")
    if look == bool(shown.strip()):                 # asking to look XOR answering
        raise eye.Refused("server.eye.error.no-answer")
    return answer
