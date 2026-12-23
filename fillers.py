r"""The half-second where nobody is talking.

The problem and the fix: the minion should start speaking the moment the user
stops -- "one minute", "okay, let me look" -- so there is no gap of silence at
all. The same thing ChatGPT's voice mode
does, and the reason a conversation with it feels like a conversation.

Measured, the gap it fills is about ten seconds: a second and a half to
transcribe, four to think, two and a half before the first synthesized
sound. Phase 1 already took two and a half seconds out of it by starting
the process while the user speaks. What is left is real work, and no amount of
engineering makes a thinking model instant -- so the remaining answer is
not to make them wait in silence.

Two decisions carry this whole file:

  * The audio is generated once and read from disk. Synthesizing "one moment"
    when it is needed would take the same two and a half seconds the
    phrase exists to cover, which is the entire joke.
  * It plays the instant the state turns to thinking -- before the words
    have even been transcribed, because nothing about it depends on what
    the user said. That is the earliest moment a voice can answer them, and any
    later is the silence the user asked to remove.

Generate them with tools/make_fillers.py. Without the files this module
does nothing at all, quietly: a missing pleasantry is not a failure.
"""

from __future__ import annotations

import random
import threading
import json
import wave
from pathlib import Path

import numpy as np

from tts.player import player   # the instance, not the module: the module has no play_async

ROOT = Path(__file__).resolve().parent
STORE = ROOT / "fillers"


def made_by(minion_id: str) -> str:
    """Which voice generated the clips sitting in that minion's folder.

    They are pre-recorded, and tools/make_fillers.py asks for Google by name,
    so they stay Google however the panel is set. Without this a greeting could play in
    one voice and the answer in another, from a clip recorded earlier.
    """
    try:
        return json.loads(
            (STORE / minion_id / "made.json").read_text(encoding="utf-8")
        ).get("backend", "")
    except (OSError, ValueError):
        return ""


def matches(minion_id: str, backend: str) -> bool:
    """False when playing a clip would change voice mid-turn."""
    made = made_by(minion_id)
    return not made or not backend or made == backend

# Short, and none of them promise anything. "One moment" is true whatever happens
# next; "I will answer that question" would be a sentence the minion has to live up to
# before it has read the question. Several that carry the same weight, so the same
# one does not come back every turn.
PHRASES = [
    "لحظة",
    "ثانية",
    "تمام، خليني أشوف",
    "أوكي، لحظة",
    "انتظر شوي",
    "تمام، يلا رح شوف",
]

# Off. It was tried and turned down for two reasons worth keeping
# written down, because they are about this idea and not about the code:
#
# * it answered too fast -- the phrase landed before the user had finished being
# finished, which reads as interrupting rather than as answering;
# * the phrases are generic, and a generic sentence in a specific
# conversation sounds like a machine covering for itself.
#
# The clips and the plumbing stay: flipping this back on is one word, and the
# better version of the idea needs everything here except the
# choice of what to say and when.
ENABLED = False

# The other half of the idea:
# say what it is *doing*. "One moment" is filler and sounds like one; "reading the file"
# is information, and information does not sound synthetic because it is true.
#
# First person, unlike the activity line on screen, which is written about the
# minion ("is reading") while this is spoken by it.
TOOL_PHRASES = {
    "Read": "عم اقرا الملف",
    "Write": "عم اكتب",
    "Edit": "عم عدّل",
    "Glob": "عم دوّر عالملفات",
    "Grep": "عم فتّش جوّا الملفات",
    "Bash": "عم نفّذ أمر",
    "WebFetch": "عم جيب من النت",
    "WebSearch": "عم ابحث بالنت",
    "Task": "عم شغّل مهمة",
    "TodoWrite": "عم رتّب مهامي",
    "": "لحظة، عم اشتغل",       # anything else: still true, still short
}

# The first thing the user hears from a minion in a run.
#
# This one is not filling a wait -- it is the moment someone turns to face you,
# and it only works because it happens once. A greeting on every turn would be
# the generic phrases again, and the user already turned those down.
#
# No name in them: the program does not know who is there.
GREETINGS = [
    "أهلا",
    "مرحبا",
    "هلا، تفضّل",
    "أهلين، شو في؟",
]

# A beat before the hello. Landing the instant the user stopped
# was too quick -- an answer that fast is not attentive, it is a machine that
# was waiting for them to stop rather than listening to them. A second is the
# pause a person takes before they answer.
GREET_DELAY = 1.0

# Three seconds. Under that the silence is not a wait, it is a pause, and
# talking into it is an interruption.
NARRATE_AFTER = 3.0

_last: dict[str, str] = {}          # minion -> the file it heard last
_lock = threading.Lock()


def _clips(minion_id: str) -> list[Path]:
    folder = STORE / minion_id
    # Numbered only. The tool clips live in the same folder under tool-*.wav,
    # and a glob of everything would let the generic phrases -- if they are
    # ever switched back on -- reach into the set that belongs to narration.
    return sorted(folder.glob("[0-9]*.wav")) if folder.is_dir() else []


def _read(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as handle:
        rate = handle.getframerate()
        raw = handle.readframes(handle.getnframes())
    # Saved as 16-bit because that is what a wav is; the player wants floats.
    return np.frombuffer(raw, dtype="<i2").astype("float32") / 32768.0, rate


def speak(minion_id: str) -> bool:
    """Say something short, now, in this minion's own voice.

    Returns whether anything was played, so the caller can tell the difference
    between "filled" and "there were no clips" without catching anything.
    """
    if not ENABLED:
        return False
    clips = _clips(minion_id)
    if not clips:
        return False

    with _lock:
        # Never the same one twice running. Repetition is what turns a natural
        # pause into an obvious recording, and it is the first thing anyone
        # notices about a system that does this badly.
        previous = _last.get(minion_id)
        choices = [c for c in clips if c.name != previous] or clips
        clip = random.choice(choices)
        _last[minion_id] = clip.name

    try:
        pcm, rate = _read(clip)
    except (OSError, wave.Error):
        return False

    # Asynchronous on purpose: transcription and the minion's own turn have to
    # start now, not after the pleasantry finishes.
    player.play_async(pcm, rate)
    return True


def _tool_clip(minion_id: str, tool: str) -> Path | None:
    folder = STORE / minion_id
    for name in (tool, ""):
        if name in TOOL_PHRASES:
            path = folder / f"tool-{name or 'other'}.wav"
            if path.exists():
                return path
    return None


def narrate(minion_id: str, tool: str) -> bool:
    """Say what it is doing, once, in this minion's own voice.

    The caller decides *whether* -- how long the wait has run, and that it has
    not already spoken this turn. Measured over 74 real turns, 84% used no tool
    at all and one used twelve, which is the shape that makes this work and
    also the shape that would ruin it: rare enough that speaking means
    something, and occasionally frequent enough that speaking every time would
    be twelve sentences of a minion narrating itself over its own answer.
    """
    clip = _tool_clip(minion_id, tool)
    if clip is None:
        return False
    try:
        pcm, rate = _read(clip)
    except (OSError, wave.Error):
        return False
    player.play_async(pcm, rate)
    return True


def greet(minion_id: str) -> bool:
    """⛔ Nothing calls this and the clips are gone.

    Kept as the record of why it existed and why it stopped: it covered the
    seconds between them finishing a sentence and the first sound arriving,
    and that wait no longer happens. Bringing it back means regenerating the
    clips -- and regenerating them in whichever voice is actually speaking,
    which was the other half of the problem.
    """
    """Say hello, once, the first time the user talks to this minion in a run."""
    folder = STORE / minion_id
    clips = sorted(folder.glob("hello-*.wav")) if folder.is_dir() else []
    if not clips:
        return False
    with _lock:
        previous = _last.get(f"hello:{minion_id}")
        choices = [c for c in clips if c.name != previous] or clips
        clip = random.choice(choices)
        _last[f"hello:{minion_id}"] = clip.name
    try:
        pcm, rate = _read(clip)
    except (OSError, wave.Error):
        return False

    # Read now, played in a moment: loading the file inside the delay would
    # make the pause however long the disk felt like being.
    threading.Timer(GREET_DELAY, player.play_async, args=(pcm, rate)).start()
    return True
