r"""The state of the room: who is being talked to, and what they are doing.

Four states, and the UI shows them with motion alone -- no labels, no status
text. The direction of the motion is the meaning: inward while the minion
takes something in, outward while it gives something back.

    idle nobody is saying anything
    listening you have the floor (the input is focused, or the mic is open)
    thinking the minion is working -- this is the slow charge
    speaking the reply is being delivered, aloud or on screen

Several minions work at once. Each one has its own run,
its own lock and its own cancel -- see runs.py. What stays single is the
speaker: two voices in one room is noise, so only the minion on screen is
spoken aloud and the others write their answers down.

And those four words are no longer one state. A minion can be working and
speaking in the same moment, so what is published per minion is a set of
independent facts -- working, speaking, listening, waiting -- with the old
single word alongside them for whatever still reads one word.
"""

from __future__ import annotations

import contextlib
import copy
import dataclasses
import json
import os
import queue
import uuid
import threading
from collections import OrderedDict, deque
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

import ear
import eye
import eye_contract
from eye_talks import EyeTalks
import barge
import today
import tool_views
import fillers
import history
import i18n
import timing
from tts import budget
import action_gate
import code_wall
import file_claims
import bridge
import broker_policy
import brokered
import brokered_codex
import allowance
import plan_usage
import model_list
import engine_updates
import card_cap
import carry_on
import constitution
import charts
import uploads
import guide
import context_manifest
import mcp_runtime
import drivers
import profile_memory
import model_choices
import powers
import registry_settings
import result_cards
import runs
import settings
import skill_runtime
import track_skills
import vault
from task_store import TaskStore
from conversations import SEAT, Conversations, seat_of
from bridge import BridgeError, Minion, MinionSession, load_minions
from tts import engine as tts_engine
from tts.player import player
from tts.text import SENTENCE_END, into_chunks, looks_speakable, to_speech
import instance

HERE = Path(__file__).resolve().parent
#: This machine's state: the program's folder (instance.py).
STATE = instance.state_dir()
REGISTRY = STATE / "minions.json"
STATE_FILE = STATE / "sessions.json"
USAGE_LOG = STATE / "logs" / "usage.jsonl"
CONVERSATIONS = STATE / "conversations"

IDLE, LISTENING, THINKING, SPEAKING = "idle", "listening", "thinking", "speaking"
# Everything the model is told is in English, and the reply is in the user's own language: a model
# follows English instructions more exactly, and the product is for anyone. English notes pull the
# reply to English, or to the standard form of the user's language, so the language is said here,
# on every turn.
LANGUAGE_NOTE = (
    "Reply in the language the user writes to you in, and in their dialect and register: if they write a "
    "dialect (of Arabic, for instance), answer in that dialect, not in the standard form of the language. "
    "These instructions are in English; that is no reason to answer in English."
)
TODAY_LINE = (
    "Today is {day}. When you make or change a plan, build on this date: the days that have passed are "
    "gone, so do not plan a week that is already behind you."
)


# With the voice on, a written-length reply becomes a minute of talking. The
# screen keeps the detail; the voice carries the answer.
# The user hears the answer and reads it at the same time: the voice speaks it and the
# notebook writes it down. So headings, lists and tables are allowed: there is a page to
# put them on.
SPOKEN_BREVITY = (
    "The user hears your answer read aloud **and reads it at the same time**: the voice speaks it, and the "
    "notebook on the screen writes it out in full, with its formatting. So answer briefly (two or three "
    "sentences when spoken), but format what you write: a short heading when needed, bullets for listed "
    "things, a table for comparisons, and full links. Make the first sentence the conclusion, because it "
    "is the first thing they hear."
)
# A reply the user might send next, greyed in the text box for Tab to take (the way
# Claude Code offers one). Written by the minion itself as the last line of its answer -- no second
# call -- and cut out here before the notebook, the conversation file or the voice ever see it.
SUGGEST_OPEN, SUGGEST_CLOSE = "[[suggest:", "]]"
# The Arabic markers the notes used to ask for: an older conversation may still write them,
# so each one is still read. Only the English one is asked for.
OLD_SUGGEST_OPEN = "[[اقتراح:"
# The note says whom the message is for. Without that a minion offered the user advice about
# itself, by name. {name} is filled in per turn.
SUGGEST_NOTE = (
    "At the end of your reply, if there is a clear message the user will send you next, write it on a last "
    "line of its own in exactly this form: " + SUGGEST_OPEN + " text" + SUGGEST_CLOSE + ". "
    "It is a message from them to you ({name}), sent with one press as it stands: an instruction or a "
    "specific answer that carries on what you are working on together (like \"yes, go with the second\", "
    "\"fix the button and try it\" or \"what's the difference between the two?\"), one short sentence in "
    "their own language, dialect and words. Not advice to them: no \"tell …\" or \"ask … to\", and do not "
    "talk about yourself by name. If you are not sure what they will send, leave the line out; that is "
    "better than a weak suggestion. The line is not shown in the notebook or spoken, so do not refer to it."
)
SUGGEST_MAX = 120
# The user's words from a stopped turn that they took back: ahead of their next message, once.
# "Again" said this soon into a sentence means the one before it (the user spoke as this one began).
REPEAT_PREVIOUS_S = 1.5
RETRACTED = ("[The user took back their previous message and stopped the work on it; do not carry it "
             "out: «{words}»]\n\n")
# How long "ask now" waits for the stopped turn to let go before the new one starts.
ASK_NOW_WAIT = 15.0
# Words the user sends while it works reach it mid-turn, and the user expects an answer to them then,
# not only at the end of the job.
# Tracks (conversations.py) are skills (track_skills.py): the instructions
# carry only their index, the same in every conversation, and the track a conversation is in rides with
# the message -- so switching tracks never changes the cached start of the prompt.
REPLY_NOTE = (
    "If a new message from the user reaches you in the middle of the work, answer it first in a sentence or "
    "two, then carry on with the work together with what they asked for in it, unless they asked you to stop."
)
# Say what you are doing while you do it. Without it a minion works in silence and writes one block
# at the end, and the live notebook above has nothing to show. On both engines: a Codex reply arrives
# whole per message, so these short lines are the only way its notebook moves during a turn.
PROGRESS_NOTE = (
    "When the work takes several steps, write the user one short sentence after each important step: what "
    "you found or did, and what comes next. Not after every file you read, and do not repeat them in the "
    "final answer. If the answer is direct, with no steps, write nothing extra."
)
# How often the notebook is handed a reply still being written: often enough to read as typing,
# rarely enough that a long answer is not a thousand events.
WRITING_EVERY = 0.1
# Advice to them rather than words to the minion. Narrow on purpose: a line that merely looks odd is
# still their to take or leave, but these are never a message the user would send as they are.
SUGGEST_ADVICE = ("قول ل", "قل ل", "قلّه ", "قله ", "اطلب من", "tell ")
SUGGEST_ABOUT_SELF = ("ل", "من ", "خلّي ", "خلي ", "to ", "tell ", "ask ", "let ")

# Compaction for a session that cannot do its own (locked, or an engine without it --):
# the minion writes this, and it rides into the fresh session's first message. Model-facing, so English.
SUMMARY_ASK = (
    "Write a summary of this conversation so far. You will continue from it in a new session where "
    "you will not see the earlier messages. Keep: what the user asked for and decided, what you did "
    "(which files you changed and how), what is still open and the next step, and any exact names, "
    "numbers or wording that matter. Plain text in the user's language, no preamble, no tools, and "
    "no suggestion line.")
SUMMARY_CAP = 12_000
# Also what a switch of engine carries: the conversation's lines, from the other tool.
CARRIED = ("[This conversation so far, from before this session (it was compacted, or it ran on "
           "another engine) -- continue from it]\n{summary}\n[End of the conversation so far]\n\n")
# The other sessions of this minion that are open. With their words, not in the note: the note is on the engine's
# command line, so a note that changes throws the warm process away and makes the whole cached
# conversation be written again -- and this line changes whenever a sibling starts or stops.
SIBLINGS = ("[The user has other sessions of you open in the panel at the same time -- each its own "
            "conversation, which you cannot see. What each is on:\n{rows}\n"
            "They may be working on the same files as you. When you commit with git, commit only your "
            "own paths (git commit -- <paths>): the sessions share one index. Mention this only if it "
            "matters to what the user asked.]\n\n")
SIBLING_ROW = "- «{title}» · {state} · last request: «{asked}» · files it edited: {files}"
SIBLINGS_GONE = ("[The other sessions of you that were open in the panel are all closed now: this is the only "
                 "one. What you were told about them earlier no longer holds.]\n\n")
SIBLING_ASKED = 160       # characters of its last request
SIBLING_FILES = 8         # names, newest first
SIBLING_MOST = 5          # sessions described; a sixth is not more help, only more words


def _marker(text: str, opens: tuple[str, ...]) -> tuple[int, str]:
    """(where the first of `opens` is in `text`, which one) -- or (-1, "")."""
    found = [(at, one) for one in opens if (at := text.find(one)) >= 0]
    return min(found) if found else (-1, "")


def split_suggestion(text: str) -> tuple[str, str]:
    """(the reply without the suggestion line, the suggestion or "").

    Everything from the marker on is cut, closed or not: a reply stopped half way through the line
    must not leave half a marker in the notebook, and a marker is never part of an answer."""
    at, marker = _marker(text, (SUGGEST_OPEN, OLD_SUGGEST_OPEN))
    if at < 0:
        return text, ""
    rest = text[at + len(marker):]
    end = rest.find(SUGGEST_CLOSE)
    suggestion = " ".join((rest[:end] if end >= 0 else "").split())
    return text[:at].rstrip(), suggestion[:SUGGEST_MAX]


def fit_suggestion(suggestion: str, name: str) -> str:
    """The suggestion if it is a message the user can send to this minion as it stands, else "".

    Catches one bad shape -- advice about the very minion the user is talking to --
    not whether the line is a good one; that only shows on real turns."""
    plain = suggestion.replace("ـ", "").casefold()    # a name joined with a tatweel is the same name
    if plain.startswith(SUGGEST_ADVICE):
        return ""
    name = " ".join(name.split()).casefold()
    if name and any(lead + name in plain for lead in SUGGEST_ABOUT_SELF):
        return ""
    return suggestion


# A question with choices, drawn as a card over the text box (as the
# cards Claude Code asks with). Same road as the suggestion: the minion writes a marked JSON line, the
# panel cuts it out and draws it; a press sends the chosen label back as their next message.
ASK_OPEN, OLD_ASK_OPEN = "[[ask:", "[[سؤال:"
ASK_NOTE = (
    "When you need the user to decide between specific options, do not list them in the text; write the "
    "question on a line of its own in exactly this form "
    f'(JSON): {ASK_OPEN} {{"q": "the question", "options": [{{"label": "short option", "desc": "one-line '
    f'explanation"}}], "kind": "fact", "multi": false}}{SUGGEST_CLOSE} with 2 to 4 options. '
    'Use kind "fact" for personal facts or preferences: experience level, equipment, age, availability, '
    'dietary restrictions, and what the user owns or likes. NEVER recommend or preselect an answer '
    'to those questions. Use kind "choice" only for a decision you can advise on. Only when you have '
    'a real reason, put your recommendation first, explain why in desc, and end its label with the '
    'exact English tag "(recommended)" whatever the language: the panel removes the tag and marks the '
    'option itself. Never recommend an option that needs something the user has not given you yet '
    '(a file, a CV, a number). Recommendations are optional. '
    'Do not add an Other/Something else option: the panel supplies one. '
    'Write the question, labels and descriptions in the user\'s language. '
    '"multi": true if they may pick more than one. '
    "Up to 4 questions in a reply. The panel draws it as a card that also offers \"something else\" for "
    "them to write their own, and their answer reaches you as their next message. The line is not shown in "
    "the notebook or spoken, so put a short sentence before it saying that you are asking."
)
ASK_MAX = 4


def _one_question(raw: Any) -> dict | None:
    """A question as the card needs it, or None when it is not one."""
    if not isinstance(raw, dict) or not isinstance(raw.get("q"), str) or not raw["q"].strip():
        return None
    options = []
    for opt in raw.get("options") or []:
        if isinstance(opt, dict) and isinstance(opt.get("label"), str) and opt["label"].strip():
            desc = opt.get("desc") if isinstance(opt.get("desc"), str) else ""
            options.append({"label": opt["label"].strip()[:80], "desc": desc.strip()[:240]})
    if not 2 <= len(options) <= 4:
        return None
    question = {"q": raw["q"].strip()[:300], "options": options, "multi": raw.get("multi") is True}
    if raw.get("kind") in ("fact", "choice"):
        question["kind"] = raw["kind"]
    return question


def split_questions(text: str) -> tuple[str, list[dict]]:
    """(the reply without its question lines, the questions that parsed).

    One that does not close or does not parse is cut with everything after it, like the suggestion:
    a broken marker never reaches the notebook, and a question that cannot be drawn is not guessed at."""
    questions: list[dict] = []
    decoder = json.JSONDecoder()
    while (found := _marker(text, (ASK_OPEN, OLD_ASK_OPEN)))[0] >= 0:
        at, marker = found
        rest = text[at + len(marker):]
        lead = len(rest) - len(rest.lstrip())
        try:
            raw, used = decoder.raw_decode(rest, lead)
        except ValueError:
            return text[:at].rstrip(), questions
        close = rest.find(SUGGEST_CLOSE, used)
        if close < 0 or rest[used:close].strip():
            return text[:at].rstrip(), questions
        one = _one_question(raw)
        if one and len(questions) < ASK_MAX:
            questions.append(one)
        text = text[:at].rstrip() + text[at + len(marker) + close + len(SUGGEST_CLOSE):]
    return text, questions


# Ways to reshape what it just wrote, under the reply (an ad written, and under it a few
# one-press changes). The minion makes them for this answer, not a fixed list. Same road as the suggestion: a marked line
# at the end, cut out here, drawn by the notebook; a press sends the option as their next message.
REFINE_OPEN, OLD_REFINE_OPEN = "[[refine:", "[[تعديلات:"
REFINE_NOTE = (
    "When your answer is a text you wrote for the user to use themselves (an email, a message, an ad, a "
    "post, a reply, a summary), add at its end a line of its own in this form: "
    + REFINE_OPEN + " option | option | option" + SUGGEST_CLOSE + " with 2 to 3 short edit requests (2 to "
    "4 words) that fit this particular text, like \"more casual\", \"shorter\" or \"in German\", in the "
    "user's language. Each one is a request from them to you, and reaches you as it stands when they press "
    "it. Do not write it under an ordinary answer, a piece of work or a question. The line is not shown in "
    "the notebook or spoken, so do not refer to it."
)
REFINE_MAX = 3
REFINE_LONGEST = 40


def split_refinements(text: str) -> tuple[str, list[str]]:
    """(the reply without its line of reshaping options, the options).

    Cut before the suggestion is: the suggestion takes everything after its marker, and the two lines
    come in either order. Not closed -> cut to the end, like the others: half a marker never reaches
    the notebook."""
    at, marker = _marker(text, (REFINE_OPEN, OLD_REFINE_OPEN))
    if at < 0:
        return text, []
    rest = text[at + len(marker):]
    end = rest.find(SUGGEST_CLOSE)
    if end < 0:
        return text[:at].rstrip(), []
    options: list[str] = []
    for bit in rest[:end].replace("·", "|").split("|"):
        bit = " ".join(bit.split()).strip("«»\"' ")
        if bit and len(bit) <= REFINE_LONGEST and bit not in options:
            options.append(bit)
    body = (text[:at].rstrip() + "\n" + rest[end + len(SUGGEST_CLOSE):].lstrip("\n")).rstrip()
    return body, options[:REFINE_MAX] if len(options) >= 2 else []


def _before_suggestion(arriving: str) -> str:
    """A reply still arriving, without its marked lines -- even one whose marker is half written,
    so the voice never starts on it."""
    opens = (SUGGEST_OPEN, ASK_OPEN, REFINE_OPEN, OLD_SUGGEST_OPEN, OLD_ASK_OPEN, OLD_REFINE_OPEN,
             charts.CHART_OPEN, *profile_memory.OPENS)
    cuts = [at for at in (arriving.find(o) for o in opens) if at >= 0]
    body = arriving[:min(cuts)] if cuts else arriving
    line = body.rfind("\n") + 1
    tail = body[line:].strip()
    marked = tail and any(o.startswith(tail) for o in opens)
    return body[:line] if marked else body


MAX_QUEUE = 200

# How long a voice stays benched after it fails. Long enough that a broken
# service is not hammered, short enough that one bad minute does not decide
# the rest of the conversation.
RETRY_PRIMARY_AFTER = 60
# The voice of the last replies, kept in memory so "read it again" plays them for nothing
# instead of asking the service on every press. Bounded by the
# audio's own size: float32 at 24 kHz is ~96 KB a second, so 48 MB is about eight minutes of speech,
# the last few dozen replies. Memory only: it is gone when the panel closes, and nothing is written.
SPOKEN_CACHE_BYTES = 48 * 1024 * 1024

# Past this, a minion's next turn opens a new conversation.
# Every turn sends the whole conversation again, and turns half an hour apart
# find the cache gone, so the whole of it is written again at more than the
# price of plain input. Measured that day: the coding minion's conversation from 03-
# had grown to ~209k tokens, and one sentence each way cost 189k of cache
# writes on Opus -- about 9% of the hourly allowance. What a minion must keep
# lives in its card and its notes in the vault, not in the conversation.
#
# Growth over the conversation's own start, not its size: a new one already
# begins at 45-65k (the CLI's instructions and tools, the vault's CLAUDE.md),
# and the first version of this capped the size at 60k -- so the coding minion, starting
# at 64.6k, got a new conversation on every single turn. Caught the same
# evening from its transcripts.
CONTEXT_GROWTH_CAP = 40_000
#: What the usage card offers in its place. Fixed steps rather than any
#: number: each is a price per turn the user can weigh, and a wider cap is dearer on every turn after it.
#: The card writes under each one what every message then sends.
COMPACT_CAPS = (20_000, 40_000, 80_000, 150_000, 250_000, 400_000)
#: How long their message waits for a compaction the panel started after a turn. Measured ten
#: seconds headless; a summary for a session that cannot compact is a whole turn.
COMPACT_WAIT = 180.0


def id_for(held, driver: str) -> str | None:
    """The stored conversation id for one minion under one driver.

    Its own function because it is the whole of what stops the two tools
    getting into each other's conversations, and a rule that matters that much
    should be testable without starting a hub.

      {"claude": "…", "codex": "…"} the form written since drivers existed
      "…" the old single-driver form, which is
                                      Claude's -- every id written before the
                                      second tool arrived came from it
      anything else a conversation this tool has never heard
                                      of, so: none, and it starts a new one

    Returning None is always safe. Returning the wrong id is not: Codex would
    be handed a uuid it never minted, and Claude a thread id that might belong
    to something.
    """
    if isinstance(held, dict):
        got = held.get(driver)
        return got if isinstance(got, str) and got else None
    if isinstance(held, str) and held and driver == drivers.DEFAULT:
        return held
    return None


# ---- seats -- see Hub.known/seat for the rule ----------------------

SEAT_SETTINGS = ("driver", "model", "models", "efforts")


def seat_known(hub, key: str) -> bool:
    """An id the panel may act on: a minion, or a seat of one that is open."""
    minion, bound = seat_of(key)
    return minion in hub.minions and (bound is None or key in getattr(hub, "seats", {}))


def closing_seats(hub) -> set[str]:
    """Seats the user shut while a turn was still going in them (Hub.close_seat). Made on first use, as
    the tests build hubs without __init__."""
    return hub.__dict__.setdefault("_closing_seats", set())


def seat_minion(hub, key: str):
    """The minion a seat works as: the minion itself, or for a seat of its own a fresh copy with
    the minion's own id and folders and only the engine and model of its conversation. None for
    an id that names nothing open."""
    minion, bound = seat_of(key)
    base = hub.minions.get(minion)
    if base is None or bound is None:
        return base
    if key not in getattr(hub, "seats", {}):
        return None
    convo = hub.convos.get(minion, bound) or {}
    wanted = {k: v for k, v in (convo.get("settings") or {}).items() if k in SEAT_SETTINGS}
    return dataclasses.replace(base, **wanted)


def seat_siblings(hub, key: str) -> list[str]:
    """The other open seats of the same minion: its own seat when it is in a conversation that has
    begun, and every seat of it the page opened -- one the user shut counts while its turn still runs."""
    minion, _ = seat_of(key)
    out = []
    active = hub.convos.active(minion)
    if key != minion and active and active.get("notes"):
        out.append(minion)
    shut = closing_seats(hub)
    for other in list(getattr(hub, "seats", {})):
        if other == key or seat_of(other)[0] != minion:
            continue
        if other in shut and not hub._working_on(other):
            continue
        out.append(other)
    return out


def siblings_line(hub, key: str) -> str | None:
    """What this seat is told about its siblings before a turn, or None when it has none. Only what
    the user chose: the topic, whether it is working, its last request, the files it edited
    -- all read from its own notebook, so nothing new is kept to say it."""
    rows = []
    for other in seat_siblings(hub, key)[:SIBLING_MOST]:
        convo = hub.convos.active(other) or {}
        notes = convo.get("notes") or []
        asked = next((str(n.get("text") or "") for n in reversed(notes) if n.get("who") == "you"), "")
        asked = " ".join(asked.split())
        if len(asked) > SIBLING_ASKED:
            asked = asked[:SIBLING_ASKED - 1].rstrip() + "…"
        files = []
        for n in reversed(notes):
            view = n.get("view") if n.get("who") == "tool" else None
            name = view.get("file") if isinstance(view, dict) and view.get("type") in ("diff", "write") else ""
            if name and name not in files:
                files.append(name)
                if len(files) == SIBLING_FILES:
                    break
        rows.append(SIBLING_ROW.format(title=convo.get("title") or "untitled",
                                       state="working now" if hub._working_on(other) else "idle",
                                       asked=asked or "none", files=", ".join(files) or "none"))
    return SIBLINGS.format(rows=chr(10).join(rows)) if rows else None


# ---- the same file, two seats -----------------------------------------------------------------------
# What the stopped seat's model is told, through the hook's reason. English and "the user", never a
# name of theirs. Of a seat of another minion: its name and the file, and nothing else.
CONFLICT_WHO_OWN = 'another session of yours ("{title}")'
CONFLICT_WHO_OTHER = "the minion {name}"
CONFLICT_REASONS = {
    "go": "The user said to go on although {who} is editing {file} in its running turn.",
    "freed": "{Who} finished with {file}.",
    "waited": "You waited until {who} finished with {file}.",
    "still": "You waited for {who} to finish with {file}, but it is still editing it, so this edit was not "
             "made. Try again after it finishes.",
    "unanswered": "{Who} is editing {file} in its running turn, and the user did not answer whether to go "
                  "on, so this edit was not made. Try again after it finishes.",
    "stopped": "This turn was stopped while it waited for {who} to finish with {file}.",
}
STOPPED_EDIT = "This turn was stopped, so this edit was not made."


def file_claims_of(hub) -> file_claims.Claims:
    """Who holds which file in the turn it runs. Made on first use, as the tests build hubs without
    __init__."""
    return hub.__dict__.setdefault("_file_claims", file_claims.Claims())


def file_conflicts(hub) -> dict:
    """The seats stopped on a file, waiting for the user: id -> the card and their answer once given."""
    return hub.__dict__.setdefault("_file_conflicts", {})


def seat_by_session(hub, minion: str, session: str) -> str | None:
    """The open seat whose engine session this is. The hook knows the session (its key was made for
    it), not the seat, and a minion's seats share its id."""
    for key, one in list(getattr(hub, "sessions", {}).items()):
        if seat_of(key)[0] == minion and getattr(one, "session_id", None) == session:
            return key
    return None


#: The user's verdict on an answer (Hub.judge): right · partly · wrong, and at most this much of "what is right".
VERDICTS = ("ok", "part", "bad")
RIGHT_MOST = 2000


def told_about_made(hub, minion_id: str, minion, began: float, last_said: str | None) -> None:
    """What its skill programs made this turn, onto its last line: the result card.

    Kept on the line, so the card is there when the conversation reopens. Silent when nothing was
    made, which is nearly every turn. Never a turn's failure: a card is a courtesy. A function and
    not a method, like release_files: a turn must not depend on the hub it runs in having it."""
    try:
        made = result_cards.made_since(getattr(minion, "cwd", "") if minion else "", began)
        if not made:
            return
        entry = hub.convos.update_note(minion_id, last_said, {"made": made}) if last_said else None
        if entry is None:
            entry = hub.note_down(minion_id, seat_of(minion_id)[0], "", made=made)
        hub.publish("made", minion=minion_id, id=entry["id"], made=made)
    except Exception as why:                      # noqa: BLE001 -- never a turn
        print(f"[made] {minion_id}: {why}", flush=True)


def release_files(hub, key: str) -> None:
    """Its turn is over: every file it held is free, and a seat waiting on one goes on."""
    gone = file_claims_of(hub).release(key)
    if gone:
        print(f"[files] {key}: its turn ended, {len(gone)} file(s) free", flush=True)


EYE_LIVE_EVERY = 0.25


EYE_PICTURE_WAIT = 60.0


EYE_TURNS_LOG = STATE / "logs" / "eye-turns.jsonl"


EYE_MARKS_LOG = STATE / "logs" / "eye-marks.jsonl"


EYE_EAR_LOG = STATE / "logs" / "eye-ear.jsonl"


EYE_WORDS_QUIET = 2.0


EYE_WORDS_QUIET_HANGING = 3.5


# A microphone open this long with no word from the user closes by itself, and says so -- the eye's and
# the panel's (one was once left open for ~40 minutes, sending all of it).
EYE_IDLE_AFTER = 180.0
PANEL_IDLE_AFTER = EYE_IDLE_AFTER


EYE_WORKER_WAIT = 15.0


EYE_LEVELS = {"direct": "low", "medium": "medium", "deep": "high"}


EYE_LEVEL = "direct"


EYE_PAUSE_MOST = 60.0


EYE_VERDICTS_KEPT = 20


EYE_THINKING_HOLD = 0.3


def eye_marks_line(raw) -> dict | None:
    """One line of the eye's marks log, as the shell sent it (Hub.note_marks), kept to what it may hold:
    the picture's kind and size, the window's, which of the two matched, the places given and after
    snapping (0..1), and counts. Every value is a number or one of the words above; a label, a text, a
    key not named here -- dropped. Not a dict: nothing."""
    if not isinstance(raw, dict):
        return None

    def num(v, lo=0.0, hi=1e6):
        return v if isinstance(v, (int, float)) and not isinstance(v, bool) and lo <= v <= hi else None

    def size(v):
        if not isinstance(v, dict):
            return None
        w, h = num(v.get("w"), 0, 1e5), num(v.get("h"), 0, 1e5)
        return {"w": round(w), "h": round(h)} if w is not None and h is not None else None

    def place(v):
        if not isinstance(v, dict):
            return None
        one = {k: round(num(v.get(k), -1, 2), 3) for k in ("x", "y", "w", "h") if num(v.get(k), -1, 2) is not None}
        if "x" not in one or "y" not in one:
            return None
        if v.get("t") in ("point", "box"):
            one["t"] = v["t"]
        return one

    out: dict = {}
    if raw.get("kind") in _MARK_KINDS:
        out["kind"] = raw["kind"]
    for key in ("pic", "win", "client"):
        got = size(raw.get(key))
        if got:
            out[key] = got
    if raw.get("fit") in ("client", "frame"):
        out["fit"] = raw["fit"]
    for key in ("given", "after"):
        items = raw.get(key)
        if isinstance(items, list):
            out[key] = [p for p in (place(v) for v in items[:12]) if p]
    out["ok"] = raw.get("ok") is True
    why = raw.get("why")
    out["why"] = why if why in _MARK_WHY else "other"
    for key in ("drawn", "snapped"):
        n = num(raw.get(key), 0, 12)
        out[key] = int(n) if n is not None else 0
    return out


class Hub:
    # The family gate (see __init__), here too for a hub built without __init__ (the tests' Hub.__new__).
    family_gate = threading.RLock()
    # What is added to a Claude session's launch line for one minion. The entry point sets it to
    # the plugin store's flags (edition_programmers.py). A hub nobody wired has none: forgetting
    # it takes a capability away, never gives one.
    plugin_flags: Callable[[str], list[str]] = staticmethod(lambda minion_id: [])
    # Where minions beyond the registry come from, and the questions about new ones. The entry point
    # hands over the home's births (edition_programmers.HomeBirths). None: the registry alone,
    # nothing watched.
    family_source: Any = None

    def __init__(self) -> None:
        self.minions: dict[str, Any] = {}
        # Seats of their own, open now: `<minion>@<conversation>` -> when it was opened.
        # Kept in memory: the page opens its seats again after a restart (open_seat).
        self.seats: dict[str, float] = {}
        self._family_stamp = 0.0
        self._proposal_stamp = 0.0
        # One change of the family at a time: a birth (card, births file, load, grant)
        # and a tick of the watcher (load, "is anyone waiting?"). Without it a watcher load that
        # began before the grant finished after it, put back an agent with no tools -- the fit
        # agent's plan was refused three times -- and a tick between the card and the load showed
        # the agent just made as one found in the home. Re-entrant: a birth loads the family inside.
        self.family_gate = threading.RLock()
        self._load_family()
        # What each minion has said, and what the user said to it. Kept because
        # the spoken answer is the only copy today and it is the fragile one:
        # a voice that fails takes the rest of the reply with it, and the user asked
        # where half an answer went. Text does not fail. It also survives the
        # page being reloaded, which the screen line never did.
        # each minion has several conversations, each with its own
        # notebook on disk (conversations.py) -- the notebook used to be memory
        # only and every restart emptied it.
        self.convos = Conversations(CONVERSATIONS)
        self.eye_talks = EyeTalks(STATE / "eye")
        self._eye_waiting, self._eye_live = {}, {}
        self._eye_sessions, self._eye_spares, self._eye_voices = {}, {}, {}
        self._eye_voice_talks = set()
        self.eye_voice_on = settings.section("eye", {}).get("voice") is not False
        self._eye_hearing = None
        self._eye_lock = threading.Lock()
        self._eye_unforgotten = self._eye_pending_load()
        self._adopt_old_sessions()
        # A question card just answered, per minion: (its line, the reply that carries the answers).
        self._answering: dict[str, tuple[str, str]] = {}
        # Every session asks here for its minion's connectors, at every start.
        MinionSession.connectors = self.connector_flags
        # A tool server the program runs itself is told the agent's folder (the mail broker reads its
        # companies board for who a draft may go to).
        mcp_runtime.FOLDER_OF = lambda who: getattr(seat_minion(self, who), "cwd", "") or ""
        # And every connector call goes through the action gate: the user approves the call
        # itself -- recipient, content, connector -- not the tool. The server gives it a port.
        self.gate = action_gate.Gate(STATE / "actions.local.sqlite", classify=mcp_runtime.tool_kind,
                                     publish=self._gate_event, daily_cap=mcp_runtime.daily_cap,
                                     facts=mcp_runtime.facts)
        MinionSession.gate = self.gate.flags
        # A minion without an ear of its own gets the panel's. Written onto the
        # minion rather than looked up per turn so the page can draw the switch
        # for everyone from the one place it already reads.
        self.sessions: dict[str, MinionSession] = {}
        self.state: dict[str, Any] = {"state": IDLE, "minion": None, "at": time.time()}
        self.voice_on = True
        # The minion on screen. Only that one is spoken aloud: a
        # turn the user walked away from keeps working and is written in its notebook,
        # and the user has it read to them when the user comes back. None until the page says.
        self.watching: str | None = None
        self._voice_for: str | None = None      # whose turn is on the speaker now
        self._voice_now = None                  # and which of its voices is playing (an eye hush cuts only it)
        self._reading = False                    # a reply being read back on request
        self._read_cancel = threading.Event()
        self._read_lock = threading.Lock()
        self._spoken: "OrderedDict[tuple, Any]" = OrderedDict()   # (voice, text) -> Speech, oldest first
        self._spoken_bytes = 0
        self._spoken_lock = threading.Lock()
        # One worker per minion. There was a single lock here, so a second
        # minion asked while the first was still going was refused outright ("someone is
        # speaking") and one stop stopped everybody. runs.py holds a run per minion, each with its own
        # lock and its own cancel, and it is the source of truth for who is working: not the page,
        # and not whichever component happens to be mounted.
        self.runs = runs.Runs()
        # A job the allowance cut off, carried on when it renews once the user presses.
        self.carry = carry_on.CarryOn(lambda who, text, rid: self.ask(who, text, request_id=rid),
                                      self._spent, self.publish)
        self._admitting = threading.RLock()
        # What each minion is doing, as independent facts rather than one word. Modelling these as
        # one state is why the ball stopped thinking the moment it began to speak.
        self.flags: dict[str, dict] = {}
        self._cancel = threading.Event()      # the voice's own stop, never a task's
        self.tasks = TaskStore(STATE / "tasks.local.sqlite")
        self._task_context = threading.local()
        self._task_control = threading.RLock()
        self._subscribers: list[queue.Queue] = []
        self._lock = threading.Lock()
        self._seq = 0
        self.hearing: str | None = None      # the minion whose ear is open
        # The stopwatch the microphone starts, before any run exists. A turn takes it over when
        # it begins (_take_turn) and owns it from then on -- one panel-wide stopwatch cannot time
        # two minions at once.
        self.turn: timing.Turn | None = None
        self._waiting_since = 0.0            # when their silence started
        self._greeted: set[str] = set()      # who has said hello this run

        # The voice's token is minted while the window is still opening rather than in front of the
        # first thing the user says -- by the panel's start (launch.main), not here: this runs on import,
        # and every test that imports the hub asked Google for a token.
        self._level_tick = 0
        self.pending: dict | None = None     # a permission waiting on the user
        # A "once" permission, per minion, consumed by that minion's next turn and never seen by any
        # other minion (a grant used to be one shared list that leaked to every
        # minion and never cleared, so one "once" opened a tool for the whole family until restart).
        self._grants: dict[str, list[str]] = {}
        self._voice_backend: str | None = None   # None = whatever config says
        self._auto_switched = False              # the program switched, not the user
        self._switched_at = 0.0                  # when, so we can try again
        self.account: dict = {}                  # the most recent limit event
        # One entry per window. The CLI reports a five-hour allowance and a
        # weekly one, and they arrive as separate events -- keeping a single
        # `account` meant the second one erased the first, so the panel could
        # only ever show whichever had spoken last.
        self.limits: dict = {}
        # Each subscription's usage, read from the engine itself (plan_usage.py):
        # engine -> the view plan_usage keeps. Empty until the first read.
        self.plan: dict = {}
        self._plan_read: dict = {}
        self._plan_failed: dict = {}               # engine -> reads in a row that got no answer
        # Each engine's models, from the engine itself (model_list.py): engine -> rows.
        self.model_lists: dict = {}
        self._models_lock = threading.Lock()
        # A newer engine offered and not yet installed (engine_updates.py): engine -> offer.
        self.updates: dict = {}
        # One lock per engine, not one for both (two notices, both pressed, the
        # second refused). pip and npm write different files, so the two install side by side; only
        # the same engine twice is refused. What follows an install (the model and plan reads) is
        # done one engine at a time, under _settling.
        #
        # And an engine is not changed under a turn that uses it (the "no minion works"
        # check ran before the install, and a turn could start after it). Each turn holds a lease on
        # its engine; an install is let in only when no lease is held, and new leases wait for it.
        self._engine_use = threading.Condition()
        self._engine_users = {engine: 0 for engine in self.PLAN_ENGINES}
        self._installing: set[str] = set()
        self._settling = threading.Lock()
        self._plan_lock = threading.Lock()
        # What this run of the panel has cost, added up across every turn and
        # every minion. Per run, not per session: the question it answers is
        # "how much have I used today", and the sessions resume across runs
        # while the number in the corner should start where the window did.
        # `cache` is kept as the sum for the page that reads it; the two halves
        # are what matter, because writing the cache costs about ten times
        # reading it and one number cannot tell a warm turn from a cold one.
        self.spent: dict = {"turns": 0, "input": 0, "output": 0, "cache": 0,
                            "cache_read": 0, "cache_write": 0, "cost": 0.0}
        # What the CLI picks when we do not pass --model. Learned from the
        # first session that opens, because nothing in settings.json says.
        self.cli_model: str = ""

    # ---- events ----------------------------------------------------------

    def subscribe(self) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=MAX_QUEUE)
        with self._lock:
            self._subscribers.append(q)
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        with self._lock:
            if q in self._subscribers:
                self._subscribers.remove(q)

    NOTE_LIMIT = 400          # per minion, oldest dropped
    # The steps whose result the work page shows and the conversation keeps: commands and
    # the web. Codex names a command by its item type.
    WORK_OUTPUT = frozenset({"Bash", "PowerShell", "WebFetch", "WebSearch", "command_execution"})

    def note_down(self, minion_id: str, who: str, text: str, **extra: Any) -> dict:
        """Write one line into a minion's notebook and hand it back.

        `who` is "you", the minion's id, or "tool" -- the three kinds of thing
        that happen in a conversation. Each carries its own clock so the
        notebook can be read later without guessing the order."""
        entry = {"id": uuid.uuid4().hex, "who": who, "text": text, "at": time.time(), **extra}
        # Into the conversation the user is in with this minion, kept on disk.
        self.convos.add_note(minion_id, entry, self._driver_of(minion_id))
        return entry

    def _keep_profile(self, minion_id: str, asks: list[dict]) -> None:
        """A reply's remember/forget lines (profile_memory): kept only when the words are their own, from
        this conversation -- and each one, kept or refused, a line in the notebook so nothing is kept or
        dropped behind their back. Never a turn lost to it."""
        try:
            convo = (self.convos.active(minion_id) or {}) if getattr(self, "convos", None) else {}
            said = [n.get("text", "") for n in convo.get("notes", []) if n.get("who") == "you"]
            results = profile_memory.apply(minion_id, asks, said, now=said[-1:])
        except Exception as why:                 # noqa: BLE001 -- never a turn
            import traceback
            traceback.print_exc()
            print(f"[profile] {minion_id}: {why}", flush=True)
            return
        tool = i18n.t("server.hub.tool.profile")
        for got in results:
            label = got.get("key") or got.get("line", "")
            if got.get("ok"):
                key = "server.hub.profile.kept" if got["do"] == "remember" else "server.hub.profile.dropped"
                words = i18n.t(key, label=label, words=got.get("words", ""))
            else:
                why = profile_memory.WHY_KEYS.get(got.get("why", ""), profile_memory.WHY_KEYS["malformed"])
                words = i18n.t("server.hub.profile.refused", label=label, why=i18n.t(why))
            entry = self.note_down(minion_id, "tool", words, tool=tool)
            self.publish("activity", tool=tool, detail=words, id=entry["id"], minion=minion_id)
        if any(g.get("ok") for g in results):
            self.publish("profile", minion=minion_id)

    def judge(self, minion_id: str, note_id: str, verdict: Any, right: Any) -> dict:
        """The user's verdict on an answer: right, partly, wrong, and what
        right looks like. Kept on the answer's own line. Only a line in the minion's own
        words takes one -- not their message, a tool step or a question card."""
        if verdict not in VERDICTS:
            return {"ok": False, "error": i18n.t("server.error.unknown-request")}
        right = right.strip()[:RIGHT_MOST] if isinstance(right, str) else ""
        convo = self.convos.active(minion_id) or {}
        line = next((n for n in convo.get("notes", []) if n.get("id") == note_id), None)
        if not line or line.get("who") != seat_of(minion_id)[0]:
            return {"ok": False, "error": i18n.t("server.error.unknown-request")}
        judged = {"verdict": verdict, "right": right, "at": time.time()}
        self.convos.update_note(minion_id, note_id, {"judged": judged})
        self.publish("judged", minion=minion_id, id=note_id, judged=judged)
        return {"ok": True, "judged": judged}

    def answer_questions(self, minion_id: str, note_id: str, answers: Any, reply: str) -> dict:
        """Their answers to a question card: kept on the card's own line, so the notebook shows
        the question and what the user chose -- and the message that carries them to the minion, which comes
        next through ask(), is marked so the notebook does not show the same words twice."""
        if not (isinstance(answers, list) and answers and all(
                isinstance(a, list) and a and all(isinstance(x, str) and x.strip() for x in a) for a in answers)):
            return {"ok": False, "error": i18n.t("server.hub.error.answers-unreadable")}
        if not isinstance(reply, str) or not reply.strip():
            return {"ok": False, "error": i18n.t("server.hub.error.no-answer")}
        answers = [[x.strip()[:300] for x in a][:4] for a in answers][:ASK_MAX]
        entry = self.convos.update_note(minion_id, str(note_id or ""), {"answers": answers})
        if not entry or entry.get("who") != "ask":
            return {"ok": False, "error": i18n.t("server.hub.error.question-not-found")}
        self._answering[minion_id] = (entry["id"], reply.strip())
        self.publish("answered", minion=minion_id, id=entry["id"], answers=answers)
        return {"ok": True, "id": entry["id"]}

    def page(self, minion_id: str) -> list[dict]:
        """The notebook of the conversation the user is in with this minion."""
        convo = self.convos.active(minion_id)
        return list(convo["notes"]) if convo else []

    def _driver_of(self, minion_id: str) -> str:
        minion = seat_minion(self, minion_id)
        return drivers.get(minion.driver).name if minion else drivers.DEFAULT

    # ---- seats -----------------------------------
    #
    # A seat is a minion in one of its conversations, so that two of them can work at once. The
    # minion's own name is the seat it always had; any other is `<minion>@<conversation id>`.
    #
    # THE RULE THAT KEEPS THE WALL: a seat's name is for WORK -- its run, its lock, its engine
    # process, its notebook, its events. Who the minion IS -- its folders, powers, grants, tongue,
    # connectors, the Claude-only lock -- is the minion's own, always. Several checks outside this
    # file compare ids as text (mcp_runtime.blocked, engines.allowed), so a seat's name never reaches
    # them: the object a seat works as is a fresh copy of the minion every time it is asked for,
    # with the minion's own id and folders, and only its engine and model from the conversation. A
    # power taken from the minion is taken from every seat of it at once.

    def known(self, key: str) -> bool:
        """An id the panel may act on: a minion, or a seat of one that is open."""
        return seat_known(self, key)

    def seat(self, key: str):
        """The minion a seat works as (see above), or None."""
        return seat_minion(self, key)

    def open_seat(self, minion_id: str, cid: str | None = None) -> dict:
        """A seat of its own for this minion: in conversation `cid`, or in a new one. Opening one that
        is open already is fine -- that is the page coming back after a restart."""
        minion = seat_minion(self, minion_id)
        if minion is None or seat_of(minion_id)[1]:
            return {"ok": False, "error": i18n.t("server.hub.error.no-minion")}
        if cid:
            convo = self.convos.get(minion_id, cid)
            if convo is None:
                return {"ok": False, "error": i18n.t("server.conversations.error.no-such")}
            # One conversation, one engine session: the minion's own seat is in it already.
            active = self.convos.active(minion_id)
            if active and active["id"] == cid:
                return {"ok": False, "error": i18n.t("server.hub.error.seat-taken")}
        else:
            convo = self.convos.new(minion_id, self._driver_of(minion_id), activate=False)
        if not convo.get("settings"):
            convo["settings"] = {k: getattr(minion, k) for k in SEAT_SETTINGS}
            self.convos._save(convo)
        key = f"{minion_id}@{convo['id']}"
        self.seats.setdefault(key, time.time())
        closing_seats(self).discard(key)       # shut while it worked, and opened again before it ended
        own = seat_minion(self, key)
        return {"ok": True, "seat": key, "minion": minion_id, "id": convo["id"],
                "title": convo.get("title") or "", "notes": list(convo["notes"]),
                # What the page draws its pickers from, the way /api/minions describes a minion.
                "driver": own.driver, "model": own.model, "effort": own.effort}

    def close_seat(self, key: str) -> dict:
        """The page shut it. Its conversation stays in the list; a turn still going is not cut: the
        seat goes when that turn ends (_close_if_asked), so the conversation is free again then."""
        if key not in self.seats:
            return {"ok": True, "seat": key}
        closing_seats(self).add(key)
        return {"ok": True, "seat": key, "later": not self._close_if_asked(key)}

    def _close_if_asked(self, key: str) -> bool:
        """A seat the user shut, gone once nothing runs in it. True when it is gone (or was never shut)."""
        if key not in closing_seats(self):
            return key not in self.seats
        if self._working_on(key) or key in self.__dict__.get("_compacting", ()):
            return False
        closing_seats(self).discard(key)
        self._drop_session(key)
        self.seats.pop(key, None)
        return True

    # ---- the same file, two seats ------------------------------------------------------------------

    def file_gate(self, minion: str, session: str, tool: str, tool_input: Any, cwd: str = "") -> dict:
        """One edit, before it runs (the gate hook; server /gate/check). Free, or held by this seat
        already -> it goes. Held by another seat's running turn -> this one stops and the user is asked.
        A session the panel does not seat -- a service, the company --
        takes no part: the claims order the panel's own conversations, they are not a lock on the disk."""
        seat, path = seat_by_session(self, minion, session), file_claims.target(tool, tool_input)
        if seat is None or not path:
            return {"decision": "allow", "reason": "free"}
        run = self.runs.of(seat)
        if run is None or not run.working or run.cancel.is_set():
            # A turn that was stopped or has ended edits nothing, and takes no file: its files were let
            # go when it ended, and one taken now would be held until its next turn.
            return {"decision": "deny", "reason": STOPPED_EDIT}
        file = file_claims.key(path, cwd)
        other = file_claims_of(self).claim(seat, file)
        if other is None:
            return {"decision": "allow", "reason": "free"}
        return self._file_conflict(seat, other, file, file_claims.name(path))

    def _file_conflict(self, seat: str, other: str, file: str, shown: str, wait: float = file_claims.WAIT) -> dict:
        """Stopped on a file another seat holds: the card, then their answer, the other seat letting go,
        the turn being stopped or the time running out -- whichever comes first."""
        claims, cards = file_claims_of(self), file_conflicts(self)
        mine, theirs = seat_of(seat)[0], seat_of(other)[0]
        if mine == theirs:
            title = str((self.convos.active(other) or {}).get("title") or "").strip() or "untitled"
            who = CONFLICT_WHO_OWN.format(title=title)
            about = {"other_title": title}
        else:
            name = getattr(self.minions.get(theirs), "name", theirs)
            who = CONFLICT_WHO_OTHER.format(name=name)
            about = {"other_name": name}

        def said(why: str) -> str:
            return CONFLICT_REASONS[why].format(who=who, Who=who[:1].upper() + who[1:], file=shown)

        card = {"id": uuid.uuid4().hex, "seat": seat, "minion": mine, "other": other, "file": shown,
                "expires": time.time() + wait, **about}
        with claims.changed:
            cards[card["id"]] = {"card": card, "answer": None}
        self.publish("conflict", **card)
        # is the same wait as no answer yet -- only what the time running out means differs.
        end, outcome = time.monotonic() + wait, None
        try:
            with claims.changed:
                while outcome is None:
                    answer = cards[card["id"]]["answer"]
                    run = self.runs.of(seat)
                    # A stop is asked first: the other letting go, or theirs, in the same second
                    # as the stop must not hand the file to a turn that is over.
                    # And a turn gone altogether ends the card now, not when the time runs out.
                    if run is None or not run.working or run.cancel.is_set():
                        outcome = "deny", "stopped"
                    elif claims.holder(seat, file) is None:
                        claims.take(seat, file)
                        outcome = "allow", "waited" if answer == "wait" else "freed"
                    elif answer == "go":
                        claims.take(seat, file)
                        outcome = "allow", "go"
                    elif time.monotonic() >= end:
                        outcome = "deny", "still" if answer == "wait" else "unanswered"
                    else:
                        claims.changed.wait(min(1.0, max(0.0, end - time.monotonic())))
        finally:
            with claims.changed:
                cards.pop(card["id"], None)
            self.publish("conflict-done", id=card["id"], seat=seat, outcome=(outcome or ("deny", ""))[1])
        decision, why = outcome
        print(f"[files] {seat}: {shown} held by {other}: {why}", flush=True)
        return {"decision": decision, "reason": said(why)}

    def answer_conflict(self, conflict_id: str, choice: str) -> dict:
        """Their answer on the card: (go) or (wait). Once, while it still waits."""
        if choice not in ("go", "wait"):
            return {"ok": False, "error": i18n.t("server.error.unknown-request")}
        claims, cards = file_claims_of(self), file_conflicts(self)
        with claims.changed:
            held = cards.get(str(conflict_id or ""))
            if held is None or held["answer"] is not None:
                return {"ok": False, "error": i18n.t("server.conflict.gone")}
            held["answer"] = choice
            claims.changed.notify_all()
            card = dict(held["card"], answer=choice)
        self.publish("conflict", **card)        # every page open shows what the user chose
        return {"ok": True}

    def conflicts_waiting(self) -> list[dict]:
        """The cards still waiting -- too, which still waits -- for a page that has just opened."""
        claims, cards = file_claims_of(self), file_conflicts(self)
        with claims.changed:
            return [dict(held["card"], answer=held["answer"]) for held in cards.values()]

    def _siblings_for(self, key: str, session) -> str | None:
        """siblings_line, but not the same line twice into one engine session: what it was told on
        the turn before is still in the conversation it resumes."""
        told = self.__dict__.setdefault("_told_siblings", {})
        try:
            line = siblings_line(self, key)
        except Exception as why:                  # noqa: BLE001 -- never a turn
            print(f"[seat] {key}: telling it about its siblings: {why}", flush=True)
            return None
        if line is None:
            before = told.pop(key, None)
            # Told of siblings earlier in this same engine session, and none is open now: that line is
            # still in what it resumes, so it hears once that it is alone.
            # A fresh engine session was told nothing, and hears nothing.
            if (before and before[0] is not None and getattr(session, "started", False)
                    and before[0] == getattr(session, "session_id", None)):
                return SIBLINGS_GONE
            return None
        mark = (getattr(session, "session_id", None), line)
        if getattr(session, "started", False) and told.get(key) == mark:
            return None
        told[key] = mark
        return line

    def _in_a_seat(self, minion_id: str, cid: str) -> bool:
        key = f"{seat_of(minion_id)[0]}@{cid}"
        if key not in getattr(self, "seats", {}):
            return False
        # One the user shut whose turn has ended since is not holding the conversation any more.
        return not (key in closing_seats(self) and self._close_if_asked(key))

    # ---- the family ------------------------------------------------------

    def _load_family(self, source: Any = None) -> None:
        """The registry's minions, plus whatever the edition's family source adds from the home.

        Called at start and again whenever the family file changes, so a minion
        made tonight is in the row tonight rather than after the next
        restart. No home chosen yet (vault.home) means the registry alone.

        `source` is how an edition hands one over (edition_programmers.install): it is kept only
        once the family it made is in place, so the watcher never sees a new source with an old
        stamp and announces the whole family as newborn."""
        with self.family_gate:
            self._load_family_now(source)

    def _load_family_now(self, source: Any = None) -> None:
        source = source or self.family_source
        base = {m.id: m for m in load_minions(REGISTRY)}
        home = vault.home()
        if home and source:
            known = {i: vars(m) for i, m in base.items()}
            for entry in source.extra(str(home), known):
                entry.update(registry_settings.overrides(REGISTRY, entry['id']))
                fields = Minion.__dataclass_fields__.keys()
                base[entry["id"]] = Minion(**{k: v for k, v in entry.items()
                                              if k in fields})
            self._family_stamp = source.stamp(str(home))
        # A minion without an ear of its own gets the panel's. Written onto the
        # minion rather than looked up per turn so the page can draw the switch
        # for everyone from the one place it already reads.
        shared = ear.settings().get("tongue") or {}
        for minion in base.values():
            if not minion.tongue.get("modes") and shared.get("modes"):
                minion.tongue = {**shared, **minion.tongue,
                                 "modes": dict(shared["modes"])}
        # Replaced in one assignment rather than mutated in place: a half-built
        # family is worse than a stale one, and a turn may be reading this.
        self.minions = base
        self.family_source = source

    def go_live(self) -> None:
        """What a panel that holds its lock starts, and an import does not.

        Both were done on import until today: every test that imported the hub wrote deny rules into
        the machine's Antigravity settings when the tool was installed, and left a thread polling the
        family. launch.main calls this before the panel serves, so the rules are in place before any
        session can start -- the one entry both editions run, which is what the old comment feared an
        entry point would forget."""
        self._live = True
        self.watch_family()

    def watch_family(self, every: float = 3.0) -> None:
        """Notice the vault file changing, and say so.

        Polling rather than a filesystem watcher: one stat call every three
        seconds costs nothing measurable and needs no dependency, and the thing
        being watched changes a few times a year."""
        def loop() -> None:
            while True:
                time.sleep(every)
                try:
                    self._family_tick()
                except Exception as why:      # never take the panel down
                    print(f"[hub] family watch: {type(why).__name__}: {why}")
        threading.Thread(target=loop, name="family-watch", daemon=True).start()

    def _family_tick(self) -> None:
        """One look of the watcher, whole, under the family gate (a birth cannot land half way)."""
        home = vault.home()
        source = self.family_source
        if not home or not source:
            return
        home = str(home)
        with self.family_gate:
            # The family first, so "is anyone waiting?" is asked of the family as it is now.
            now = source.stamp(home)
            if now != self._family_stamp:
                before = set(self.minions)
                self._load_family()
                added = sorted(set(self.minions) - before)
                if added:
                    self.publish("family", added=added)
            # A new minion being asked for, which is a question for the
            # person rather than a change to anything.
            # Two ways a question can arrive: a proposal written on
            # purpose, or a minion made by hand -- a folder and a card
            # left behind. The second is the one that actually
            # happened, so the home's folders are watched too.
            asking = source.asking(home)
            if asking != self._proposal_stamp:
                self._proposal_stamp = asking
                known = {i: vars(m) for i, m in self.minions.items()}
                if source.waiting(home, known):
                    self.publish("proposal")

    def publish(self, kind: str, **data: Any) -> None:
        task_id = getattr(self._task_context, "id", None)
        if task_id:
            data.setdefault("task_id", task_id)
            task = self.tasks.get(task_id)
            data.setdefault("minion", task["minion"])
            if kind == "error":
                self.tasks.update(task_id, state="failed", detail=data.get("message", ""))
            elif kind == "permission":
                self.tasks.update(task_id, state="waiting_permission", detail=data.get("message", ""))
            elif kind == "activity":
                self.tasks.update(task_id, detail=str(data.get("detail", ""))[:2000])
            elif kind == "said" and data.get("who") != "you":
                self.tasks.update(task_id, result=(task["result"] + "\n" + data.get("text", ""))[-16000:])
            elif kind == "wrote":
                self.tasks.update(task_id, files=data.get("files", []), point=data.get("point", ""))
        with self._lock:
            self._seq += 1
            event = {"seq": self._seq, "type": kind, "at": time.time(), **data}
            dead = []
            for q in self._subscribers:
                try:
                    q.put_nowait(event)
                except queue.Full:
                    dead.append(q)     # a tab that went away without closing
            for q in dead:
                self._subscribers.remove(q)

    # What each of the four words means in facts. `speaking` deliberately leaves `working` alone:
    # a minion goes on using tools while its last sentence is still playing, and the page should be
    # able to show both at once. A word clears only the fact it owns: the
    # microphone closing is what ends `listening` (`hear`), never an answer starting to play.
    AS_FACTS = {
        IDLE: {"working": False, "speaking": False, "listening": False, "waiting": False},
        LISTENING: {"listening": True},
        THINKING: {"working": True, "speaking": False},
        SPEAKING: {"speaking": True},
    }
    NO_FACTS = {"working": False, "speaking": False, "listening": False, "waiting": False}

    def flags_of(self, minion_id: str) -> dict:
        return dict(self.flags.get(minion_id) or self.NO_FACTS)

    @staticmethod
    def one_word(facts: dict) -> str:
        """The old single state, for whatever still reads one word."""
        if facts.get("listening"):
            return LISTENING
        if facts.get("speaking"):
            return SPEAKING
        if facts.get("working") or facts.get("waiting"):
            return THINKING
        return IDLE

    def set_state(self, state: str, minion_id: str | None = None) -> None:
        """One of the four words, for one minion. Kept because most callers think in words."""
        self.set_flags(minion_id, **self.AS_FACTS.get(state, {}))

    def set_flags(self, minion_id: str | None, **changes: Any) -> None:
        """Change part of what a minion is doing, leave the rest alone, and say so.

        A state with nobody's name on it is ignored: it used to mean "everyone back to idle", which
        with several minions running is somebody else's turn being erased off the page.
        """
        if not minion_id:
            return
        facts = self.flags_of(minion_id)
        facts.update({key: bool(value) for key, value in changes.items()})
        self.flags[minion_id] = facts
        run = self.runs.of(minion_id)
        word = self.one_word(facts)
        self.state = {"state": word, "minion": minion_id, "at": time.time()}
        self.publish("state", state=word, minion=minion_id, at=self.state["at"], **facts,
                     run_id=run.id if run else None,
                     run_state=run.state if run else None,
                     question_id=run.question if run else None)

    def _take_turn(self, minion_id: str):
        """The microphone's stopwatch, if it was started for this minion. It becomes the run's."""
        turn, self.turn = self.turn, None
        if turn is not None and getattr(turn, "minion", minion_id) != minion_id:
            self.turn = turn            # somebody else's; leave it where it was
            return None
        return turn

    def turn_of(self, minion_id: str):
        """The stopwatch of whatever this minion is doing now, or None."""
        run = self.runs.of(minion_id)
        return getattr(run, "turn", None) if run else None

    def _end_run(self, run, minion_id: str) -> None:
        """How a run ends -- the only place that decides it.

        CANCELLED is set here for one reason only: the run's own cancel event, which nothing sets
        but an explicit stop. A minion that asked a question does not end at all; it goes to
        WAITING_FOR_USER, because it is not finished, it is waiting on them.
        """
        if run.cancel.is_set():
            if self.pending and self.pending.get("task_id") == run.id:
                self.pending = None
            self.runs.finish(minion_id, run.id, runs.CANCELLED)
            self.tasks.update(run.id, state="cancelled", detail=i18n.t("server.hub.task.stopped-by-you"))
        elif run.question:
            self.runs.set_state(run.id, runs.WAITING_FOR_USER, question=run.question)
            self.tasks.update(run.id, state="waiting_user", detail=i18n.t("server.hub.task.waiting-answer"))
            self.set_flags(minion_id, working=False, speaking=False, waiting=True)
            return
        else:
            self.runs.finish(minion_id, run.id, runs.COMPLETED)
        self._settle(minion_id)

    @staticmethod
    def _for_screen(minion_id: str, text: str) -> str:
        """What of a reply the notebook, the conversation file and the voice may carry: all of it. The
        program is for programmers, who work in paths; nothing of theirs is hidden from them."""
        return text

    def _settle(self, minion_id: str) -> None:
        """Back to whatever the run actually says -- idle only if nothing of its own is running."""
        run = self.runs.of(minion_id)
        self.set_flags(minion_id, speaking=False, listening=False,
                       working=self.runs.working(minion_id),
                       waiting=bool(run and run.state == runs.WAITING_FOR_USER and run.question))

    def runs_now(self) -> list[dict]:
        """Every run that is still somebody's work, for a page that has just opened or reconnected.

        The page cannot rebuild this from events it was not there for, and asking the backend is the
        only honest answer to "what is happening right now".
        """
        out = []
        for run in self.runs.active():
            task = self.tasks.get(run.id) or {}
            out.append({**run.as_event(), **self.flags_of(run.minion),
                        "detail": task.get("detail", ""), "prompt": task.get("prompt", "")[:200]})
        return out

    # ---- sessions --------------------------------------------------------

    def _remembered(self) -> dict:
        if not STATE_FILE.exists():
            return {}
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except ValueError:
            return {}

    def _remember(self, minion_id: str, session_id: str) -> None:
        """Where a minion's conversation is kept -- one id PER DRIVER.

        Claude takes an id we invent; Codex mints its own. They are different
        namespaces, and one slot per minion would mean that moving a minion to
        the other tool resumes a conversation that does not exist -- or, worse,
        hands an id to a tool that recognises something by it.

        So the file grew a level: {minion: {driver: id}}. The old flat form is
        still read (see below) and is treated as Claude's, which is what every
        id written before this change was.
        """
        driver = self.sessions[minion_id].driver.name if minion_id in self.sessions \
            else drivers.DEFAULT
        if seat_of(minion_id)[1]:
            # A seat of its own: its conversation holds the id, and sessions.json stays the minion's.
            self.convos.set_session(minion_id, driver, session_id)
            return
        state = self._remembered()
        held = state.get(minion_id)
        if not isinstance(held, dict):
            held = {drivers.DEFAULT: held} if isinstance(held, str) and held else {}
        held[driver] = session_id
        state[minion_id] = held
        STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n",
                              encoding="utf-8")
        # And in the conversation it belongs to -- the one the turn's lines were just
        # written into, whatever engine it was marked with. A conversation still gets its own row
        # when the user switches engines (set_driver below does that, before the turn). Splitting HERE,
        # after the turn, was a bug: a conversation still said
        # "antigravity" (the engine retired through settings.json, not the switch), so the
        # end of the turn opened an empty conversation on top -- the lines and the question the user
        # was asking stayed behind in one that could not be opened.
        self.convos.set_session(minion_id, driver, session_id)

    def _adopt_old_sessions(self) -> None:
        """The one conversation each minion had, as its first row."""
        for minion_id, held in self._remembered().items():
            if not seat_known(self, minion_id):
                continue
            driver = self._driver_of(minion_id)
            session_id = id_for(held, driver)
            if session_id:
                self.convos.adopt(minion_id, driver, session_id)

    def connector_flags(self, minion_id: str, tool: str) -> list[str]:
        """The flags that load this minion's connectors, for one tool. The lock is asked again at
        every start, so a minion that came behind it later loses its connectors at once. Never a
        reason for a turn to fail: a connector that cannot be read is a turn without it."""
        try:
            if minion_id in mcp_runtime.blocked(self.minions.values()):
                return []
            if tool == "claude":
                path = mcp_runtime.config_file(minion_id)
                # And its text-only plugins, from the edition (plugin_flags above).
                return (["--mcp-config", str(path)] if path else []) + self.plugin_flags(minion_id)
            if tool == "codex":
                # Not yet: Codex has no hook the gate can stand in, and the contract says a
                # missing gate means no connector -- not a connector without one.
                return []
        except Exception as why:                  # noqa: BLE001 -- never a turn
            print(f"[connectors] {minion_id}: {why}", flush=True)
        return []

    def session_for(self, minion_id: str) -> MinionSession:
        """One live session per minion, reopened where it left off.

        A session is only created when there is something to say -- clicking a
        minion costs nothing, because an empty session would still be a real
        one on the account.
        """
        if minion_id not in self.sessions:
            minion = seat_minion(self, minion_id)
            # The id for THIS minion under THIS driver. A string is the old
            # single-driver form and belongs to Claude; anything else is a
            # conversation this tool has never heard of, and starting a new one
            # is the only safe answer.
            # From the conversation the user is in, and only if it was opened
            # under this engine: a session means nothing to the other one.
            convo = self.convos.active(minion_id)
            previous = convo.get("session") if convo and \
                convo.get("driver") == drivers.get(minion.driver).name else None
            session = MinionSession(minion, session_id=previous)
            session.started = bool(previous)
            self.sessions[minion_id] = session
        return self.sessions[minion_id]

    # ---- keeping a conversation small ------------------------------

    def auto_compact(self) -> bool:
        """Their setting: compact on its own at the cap (default), or leave it to them."""
        return bool(settings.section("conversation", {"auto_compact": True}).get("auto_compact", True))

    def set_auto_compact(self, on: bool) -> dict:
        # A panel-wide setting, like /api/preferences.
        settings.remember("conversation", "auto_compact", bool(on))
        return {"ok": True, "auto_compact": bool(on)}

    def compact_cap(self) -> int:
        """How far a conversation may grow past its start before it compacts. Their, from the usage
        card; CONTEXT_GROWTH_CAP until the user picks, and only one of COMPACT_CAPS."""
        got = settings.section("conversation").get("growth_cap")
        return got if got in COMPACT_CAPS else CONTEXT_GROWTH_CAP

    def set_compact_cap(self, cap) -> dict:
        if cap not in COMPACT_CAPS:
            return {"ok": False, "error": i18n.t("server.hub.error.cap-not-offered")}
        settings.remember("conversation", "growth_cap", cap)
        return {"ok": True, "cap": cap}

    def _fit(self, minion_id: str, session: MinionSession) -> MinionSession:
        """Before a turn, never before warming: compacting takes seconds and
        must not sit in front of them while the user is still talking. Automatic mode
        only -- manual leaves it to them and the meter."""
        if session.started and self.auto_compact() and self._too_big(session):
            return self.compact(minion_id, session)
        return session

    def compact(self, minion_id: str, session: MinionSession | None = None,
                cid: str | None = None) -> MinionSession:
        """Same conversation, same notebook, a smaller context.

        Claude compacts its own session (/compact, measured headless:
        24.5k -> 0.5k of messages in ten seconds, and it still knew the word).
        An engine that cannot starts a fresh session inside the same
        conversation -- nothing in their notebook is lost either way.

        IN THE LOCK (measured probe_skills.py): a locked Claude session runs with
        `--disable-slash-commands`, and "/compact" came back as "/compact isn't available in this
        environment" -- while this said "compacted" anyway, because it counted no answer as
        success. So a native compaction counts only when the engine reports one, and a session that
        cannot compact -- locked, or an engine without it -- writes its own summary, which rides
        into the fresh session's first message (take_carried). Before that, Codex's fresh session
        started with no memory of the conversation at all.

        `cid`: the conversation it began on, taken with its session -- what it ends
        with is written there, not to whichever is active by then. _compact_behind takes it under the same
        hold as a move (_moves); without it, the active one now."""
        if cid is None:
            cid = (self.convos.active(minion_id) or {}).get("id")
        session = session or self.session_for(minion_id)
        still = lambda: (self.convos.active(minion_id) or {}).get("id") == cid   # noqa: E731
        session.cool()
        locked = bool(getattr(session, "_broker_mode", None))
        if session.started and not locked and getattr(session.driver, "can_compact", False):
            try:
                sizes = [e for e in session.stream("/compact") if e["kind"] == "compacted"]
                if sizes:
                    self.convos.compacted(minion_id, session.session_id, cid=cid)
                    words = i18n.t("server.hub.compacted")
                    if sizes[-1]["pre"]:
                        words = i18n.t("server.hub.compacted-sizes", pre=round(sizes[-1]['pre'] / 1000),
                                       post=max(1, round(sizes[-1]['post'] / 1000)))
                    if still():                         # its line in its own notebook, never another's
                        self._tell(minion_id, words)
                    return session
                print(f"[compact] {minion_id}: the engine reported no compaction", flush=True)
            except BridgeError as why:
                print(f"[compact] {minion_id}: {why}", flush=True)
        summary = self._summarize(minion_id, session) if session.started else ""
        fresh = MinionSession(session.minion)
        self.convos.compacted(minion_id, None, carried=summary or None, cid=cid)
        if not still():
            return fresh                              # the session of the one the user is in now stays theirs
        self.sessions[minion_id] = fresh
        self._tell(minion_id, i18n.t("server.hub.compacted-summary") if summary
                   else i18n.t("server.hub.compacted-fresh"))
        return fresh

    def _summarize(self, minion_id: str, session: MinionSession) -> str:
        """The minion's own summary of the conversation, for a session that cannot compact. Not a
        line of the notebook: it is for the next session, and the user sees the line that says it happened."""
        said = []
        try:
            for event in session.stream(SUMMARY_ASK, self._note_for(minion_id)):
                if event.get("kind") == "text":
                    said.append(event.get("text", ""))
        except BridgeError as why:
            print(f"[compact] {minion_id}: no summary: {why}", flush=True)
            return ""
        finally:
            session.cool()
        body, _ = split_suggestion(charts.split_charts(split_refinements(profile_memory.split("\n".join(said))[0])[0])[0])
        return body.strip()[:SUMMARY_CAP]

    def compact_now(self, minion_id: str) -> dict:
        """/compact from the notebook: now, on the conversation the user is in."""
        if not seat_known(self, minion_id):
            return {"ok": False, "error": i18n.t("server.hub.error.no-minion")}
        with self._moves(minion_id):                 # the one it checked is the one it compacts
            convo = self.convos.active(minion_id)
            if not convo or not convo.get("session"):
                return {"ok": False, "error": i18n.t("server.hub.error.nothing-to-compact")}
            refused = self._setup_refusal(minion_id)  # compacting runs the engine like a turn does
            if refused:
                return {"ok": False, "card": True, "error": i18n.t(refused)}
            worker = self.runs.worker(minion_id)
            if not worker.acquire(blocking=False):
                return {"ok": False, "error": i18n.t("server.hub.error.minion-working-wait")}
            self._compact_behind(minion_id, worker)
        return {"ok": True, "minion": minion_id}

    def _moves(self, minion_id: str) -> threading.RLock:
        """One hold for a compaction's start and a move between conversations.
        Checking _compacting and then moving left a moment between the two: a compaction starting there
        ended on the conversation the user had moved to. Now the check and the move are one step against the
        compaction taking its conversation, and neither can land between the other's two."""
        holds = self.__dict__.setdefault("_move_holds", {})
        return holds.setdefault(minion_id, threading.RLock())

    def _compact_behind(self, minion_id: str, worker) -> None:
        """Compact on a thread of its own, holding the worker it was handed. A message the user sends
        meanwhile waits for it (_turn) instead of being refused as busy."""
        compacting = self.__dict__.setdefault("_compacting", set())
        with self._moves(minion_id):
            cid = (self.convos.active(minion_id) or {}).get("id")
            compacting.add(minion_id)

        def run() -> None:
            engine = None
            try:
                # Compacting runs the engine like a turn does, so it holds it like one: it waits
                # for an install, and no install starts under it.
                engine = self._use_engine(minion_id)
                if engine is False:
                    return
                self.set_state(THINKING, minion_id)
                self.compact(minion_id, cid=cid)
            except Exception as why:            # noqa: BLE001 -- said, not raised
                self.publish("error", message=i18n.t("server.hub.error.compact", why=why), minion=minion_id)
            finally:
                if engine:
                    self._done_with_engine(engine)
                compacting.discard(minion_id)
                worker.release()
                self._close_if_asked(minion_id)      # a seat the user shut while it compacted
                self._settle(minion_id)
                self.publish("context", minion=minion_id, **self.context_size(minion_id))

        threading.Thread(target=run, name=f"compact-{minion_id}", daemon=True).start()

    def _fit_after(self, minion_id: str, run) -> None:
        """Right after the turn that crossed the cap, not before their next message (a meter was once seen at 107k, past its cap).
        A long turn can cross it on its own -- the coding minion went 63k -> 107k in one -- and the
        card then sat past its own limit until the user wrote again. _fit stays as the net for the rest."""
        if run is None or run.question or not self.auto_compact():
            return
        session = self.sessions.get(minion_id)
        if session is None or not session.started or not self._too_big(session):
            return
        with self._moves(minion_id):
            if self.sessions.get(minion_id) is not session:
                return                          # the user moved while it was measured: that one is not their now
            worker = self.runs.worker(minion_id)
            if worker.acquire(blocking=False):  # taken already: that turn's _fit will do it
                self._compact_behind(minion_id, worker)

    def _tell(self, minion_id: str, words: str) -> None:
        """A line in the notebook of what the panel did to the conversation."""
        entry = self.note_down(minion_id, "tool", words, tool=i18n.t("server.hub.tool.conversation"))
        self.publish("activity", tool=i18n.t("server.hub.tool.conversation"), detail=words, id=entry["id"], minion=minion_id)

    def context_size(self, minion_id: str) -> dict:
        """For the meter: how big the conversation the user is in has grown."""
        session = self.sessions.get(minion_id)
        if session is None:
            convo = self.convos.active(minion_id)
            minion = seat_minion(self, minion_id)
            if not convo or not convo.get("session") or not minion:
                return {"tokens": 0, "limit": 0}
            session = MinionSession(minion, session_id=convo["session"])
            session.started = True
        measure = getattr(session.driver, "context_tokens", None)
        try:
            sizes = measure(session.session_id) if measure else None
        except Exception:                      # noqa: BLE001
            sizes = None
        if not sizes:
            return {"tokens": 0, "limit": 0}
        first, last = sizes
        cap = self.compact_cap()
        # `base` is what every new conversation starts at (instructions, tools, the card): the
        # card's bar draws it apart from what the talk itself added.
        return {"tokens": last, "limit": first + cap, "base": first, "cap": cap}

    def _too_big(self, session: MinionSession) -> bool:
        measure = getattr(session.driver, "context_tokens", None)
        if measure is None:
            return False
        try:
            sizes = measure(session.session_id)
        except Exception as why:                  # noqa: BLE001 -- never a turn
            print(f"[sessions] could not size {session.minion.id}: {why}", flush=True)
            return False
        if not sizes:
            return False
        first, last = sizes
        return last - first > self.compact_cap()

    # ---- conversations ---------------------------------------------

    def _working_on(self, minion_id: str) -> bool:
        # A minion waiting on their answer is not working: leaving its conversation is their choice,
        # and it used to be refused as "working". _leave_question ends that wait.
        run = self.runs.of(minion_id)
        busy = bool(run and run.working and run.state != runs.WAITING_FOR_USER)
        return busy or bool(self.pending and self.pending.get("minion") == minion_id)

    def _held_by_compaction(self, minion_id: str) -> dict | None:
        """The conversation the user is in is being compacted (_compact_behind): no run, but work all the
        same -- it writes to whichever conversation is active when it ends. Moving away meanwhile
        put that on the one the user moved to, and left the ball thinking there (T2)."""
        if minion_id in self.__dict__.get("_compacting", ()):
            return {"ok": False, "error": i18n.t("server.hub.error.compacting")}
        return None

    def _leave_question(self, minion_id: str) -> None:
        """The user left the conversation a question was asked in: the run stops waiting on it.

        The card stays in its notebook, unanswered; answering it later is a new message, as any
        late answer already is (answer() above). Without this the minion went on "waiting" in a
        conversation that no longer had the question in it."""
        run = self.runs.of(minion_id)
        if run is None or run.state != runs.WAITING_FOR_USER:
            return
        self.runs.finish(minion_id, run.id, runs.COMPLETED)
        self.tasks.update(run.id, state="completed", detail=i18n.t("server.hub.task.left-conversation"))
        self.set_flags(minion_id, working=False, waiting=False)

    def _drop_session(self, minion_id: str) -> None:
        session = self.sessions.pop(minion_id, None)
        if session:
            session.stop()

    def conversations(self, minion_id: str) -> dict:
        if not seat_known(self, minion_id):
            return {"ok": False, "error": i18n.t("server.hub.error.no-minion")}
        return {"ok": True, "minion": minion_id, "conversations": self.convos.listing(minion_id),
                "tracks": self.convos.tracks(minion_id)}

    def track_act(self, minion_id: str, act: str, body: dict) -> dict:
        """Their tracks, from the list: add · edit · remove one, or move a conversation under one.
        None of it touches a running turn -- the line is read at the next turn's start."""
        if not seat_known(self, minion_id):
            return {"ok": False, "error": i18n.t("server.hub.error.no-minion")}
        tid = str(body.get("track") or "") or None
        try:
            if act == "track-add":
                got = self.convos.add_track(minion_id, body.get("name"), body.get("note"))
            elif act == "track-edit":
                got = self.convos.edit_track(minion_id, tid or "", body.get("name"), body.get("note"))
            elif act == "track-remove":
                self.convos.remove_track(minion_id, tid or "")
                got = {"id": tid}
            elif act == "move":
                got = self.convos.set_track(minion_id, str(body.get("id") or ""), tid)
                got = {"id": got["id"], "track": got.get("track")}
            else:
                return {"ok": False, "error": i18n.t("server.error.unknown-request")}
        except ValueError as why:
            return {"ok": False, "error": str(why)}
        return {"ok": True, "minion": minion_id, "track": got, "tracks": self.convos.tracks(minion_id)}

    def new_conversation(self, minion_id: str, track: str | None = None) -> dict:
        if not seat_known(self, minion_id):
            return {"ok": False, "error": i18n.t("server.hub.error.no-minion")}
        with self._moves(minion_id):                 # no compaction starts between the check and the move
            return self._new_conversation(minion_id, track)

    def _new_conversation(self, minion_id: str, track: str | None) -> dict:
        if self._working_on(minion_id):
            return {"ok": False, "error": i18n.t("server.hub.error.minion-working-stop")}
        if held := self._held_by_compaction(minion_id):
            return held
        if seat_of(minion_id)[1]:
            return {"ok": False, "error": i18n.t("server.hub.error.seat-not-yet")}
        if track and not self.convos.track(minion_id, track):
            return {"ok": False, "error": i18n.t("server.conversations.error.no-track")}
        self._leave_question(minion_id)
        convo = self.convos.active(minion_id)
        if convo is None or convo["notes"] or convo.get("session"):
            self._drop_session(minion_id)
            convo = self.convos.new(minion_id, self._driver_of(minion_id), track=track)
        elif convo.get("track") != track:
            # The empty one the user is in is taken for the new one -- under the track the user pressed + on.
            convo = self.convos.set_track(minion_id, convo["id"], track)
        return {"ok": True, "minion": minion_id, "id": convo["id"], "track": convo.get("track")}

    def open_conversation(self, minion_id: str, cid: str) -> dict:
        if not seat_known(self, minion_id):
            return {"ok": False, "error": i18n.t("server.hub.error.no-minion")}
        with self._moves(minion_id):                 # no compaction starts between the check and the move
            return self._open_conversation(minion_id, cid)

    def _open_conversation(self, minion_id: str, cid: str) -> dict:
        if self._working_on(minion_id):
            return {"ok": False, "error": i18n.t("server.hub.error.minion-working-stop")}
        if held := self._held_by_compaction(minion_id):
            return held
        if seat_of(minion_id)[1]:
            return {"ok": False, "error": i18n.t("server.hub.error.seat-not-yet")}
        if self._in_a_seat(minion_id, cid):
            return {"ok": False, "error": i18n.t("server.hub.error.seat-taken")}
        before = self.convos.active(minion_id)
        try:
            convo = self.convos.open(minion_id, cid)
        except ValueError as why:
            return {"ok": False, "error": str(why)}
        # The conversation keeps its engine: moving to it moves the minion -- unless that engine is
        # no longer this minion's to use (Antigravity, retired). Then the lines open on
        # the engine the user is on now, with a fresh session (_session() only resumes a session of the
        # same engine), rather than a conversation that refuses to open.
        driver = convo.get("driver")
        if driver and driver != self._driver_of(minion_id) and driver in {d.name for d in drivers.known()}:
            self._drop_session(minion_id)
            moved = self.set_driver(minion_id, driver)
            if not moved.get("ok"):
                if before:
                    self.convos.open(minion_id, before["id"])
                return moved
        self._drop_session(minion_id)
        if before is None or before["id"] != cid:
            self._leave_question(minion_id)
        return {"ok": True, "minion": minion_id, "id": convo["id"],
                "driver": self._driver_of(minion_id), "model": getattr(seat_minion(self, minion_id), "model", ""),
                "notes": list(convo["notes"])}

    def delete_conversation(self, minion_id: str, cid: str) -> dict:
        if not seat_known(self, minion_id):
            return {"ok": False, "error": i18n.t("server.hub.error.no-minion")}
        if seat_of(minion_id)[1]:
            return {"ok": False, "error": i18n.t("server.hub.error.seat-not-yet")}
        if self._in_a_seat(minion_id, cid):
            return {"ok": False, "error": i18n.t("server.hub.error.seat-taken")}
        with self._moves(minion_id):                 # no compaction starts between the check and the delete
            return self._delete_conversation(minion_id, cid)

    def _delete_conversation(self, minion_id: str, cid: str) -> dict:
        active = self.convos.active(minion_id)
        if active and active["id"] == cid:
            if self._working_on(minion_id):
                return {"ok": False, "error": i18n.t("server.hub.error.minion-working-stop")}
            if held := self._held_by_compaction(minion_id):
                return held
            self._leave_question(minion_id)
            self._drop_session(minion_id)
        try:
            self.convos.delete(minion_id, cid)
        except ValueError as why:
            return {"ok": False, "error": str(why)}
        return {"ok": True, "minion": minion_id, "id": cid}


    # ---- the ear ---------------------------------------------------------

    def hear(self, minion_id: str) -> None:
        """Open the microphone for a minion.

        The panel holds its own microphone (ear.py) and hears through Google
        (cloud_ear.py) — the sister program does not have to be running for any of this.

        It does not matter whether a minion is working: listening is not a turn, and refusing to
        open the microphone while one runs is how "say something else while it works" became
        impossible. One microphone, so one listener at a time, and that is all
        this guard is."""
        if self.hearing:
            return
        if not seat_known(self, minion_id):
            return self.publish("error", message=i18n.t("server.hub.error.no-minion-named", id=minion_id))
        said = {"any": False}                       # a word of their came back while it was open

        def partial(text: str) -> None:
            if text.strip():
                said["any"] = True
            self._partial(text)

        try:
            ear.EAR.on_level = self._mic
            ear.EAR.on_partial = partial
            ear.EAR.on_quiet = None                 # the eye's live conversation's, not the panel's
            # Open minutes with no word: closed (PANEL_IDLE_AFTER).
            ear.EAR.on_refresh = lambda why, lost: Hub._panel_refreshed(self, minion_id, why, said["any"])
            ear.EAR.idle_after = PANEL_IDLE_AFTER
            # Which language this minion listens in. Set here, on the way in,
            # because by the time the words are transcribed the work is on a
            # thread that no longer knows who was being spoken to.
            ear.TONGUE = self._tongue(minion_id)
            self.turn = timing.Turn(minion_id)
            ear.start_listening()
            self.turn.mark("mic_open")
            # The process starts now, not when the words are ready. Measured at
            # 2.40 s of pure startup inside their wait; the user speaks for 7.3 s, so
            # there is room for it there and none of it needs to be theirs.
            #
            # Not while this minion is mid-turn, though: warming opens a second process on the
            # same session id, and two processes resuming one conversation is how a transcript
            # gets written twice. Listening is still allowed -- what the user says will join the run
            # that is going (ask) -- it just starts cold.
            if not self.runs.working(minion_id):
                self.session_for(minion_id).warm(self._note_for(minion_id), self._grants.get(minion_id, []))
        except ear.EarUnavailable as exc:
            self.turn = None
            ear.EAR.on_refresh = None
            ear.EAR.idle_after = None
            return self.publish("error", message=str(exc))
        self.hearing = minion_id
        self.set_state(LISTENING, minion_id)

    def _panel_refreshed(self, minion_id: str, why: str, said: bool) -> None:
        """The panel's ear stopped by itself (ear.py, on a thread of its own)."""
        if why == "idle" and self.hearing == minion_id and not getattr(self, "_eye_hearing", None):
            # Minutes open with no word: nothing more goes to Google. What the user did say goes, as their own tap
            # would send it; with nothing said, it closes the way their drop does, and says why.
            if said:
                self.heard()
            else:
                self.drop(said=i18n.t("server.ear.idle", minutes=f"{PANEL_IDLE_AFTER / 60:.0f}"))

    def drop(self, said: str = "") -> None:
        """Close the microphone and throw away what was said.

        There was no way to do this. Tapping while listening meant "finish and
        send", so a press by accident became a question, and stopping the
        microphone was what started the minion thinking, with nothing that would
        call it back.

        The recording is read and discarded rather than left in the buffer: the
        next turn must not open on the tail of one the user abandoned."""
        if getattr(self, "_eye_hearing", None):
            return
        minion_id, self.hearing = self.hearing, None
        if not minion_id:
            return
        try:
            ear.stop_listening()
        except ear.EarUnavailable:
            pass
        if self.turn:
            self.turn.close()
            self.turn = None
        self.session_for(minion_id).cool()
        self.publish("note", message=said or i18n.t("server.hub.recording-dropped"), minion=minion_id)
        # Only the microphone closed. A turn of this minion's that is still running stays running.
        self._settle(minion_id)

    def heard(self) -> None:
        """Close the microphone and send whatever was said to the minion.

        Transcription blocks for a second or two, so the whole thing runs off
        the request: the panel gets its answer immediately and watches the
        state instead.
        """
        if getattr(self, "_eye_hearing", None):
            return
        minion_id, self.hearing = self.hearing, None
        if not minion_id:
            return
        self.set_flags(minion_id, listening=False)
        threading.Thread(target=self._collect, args=(minion_id,),
                         name="ear", daemon=True).start()

    def _collect(self, minion_id: str) -> None:
        self.set_state(THINKING, minion_id)

        # When their wait starts: the instant the user stops talking, not when the
        # turn reaches the model. Narration is measured from here because this
        # is the silence the user is actually sitting in.
        self._waiting_since = time.time()
        if self.voice_on:
            # The greeting is gone. It existed to cover
            # a wait: the first sound used to arrive seconds after the user stopped
            # talking, and a minion saying their name filled that. The wait is
            # not there any more -- the ear answers in under a second and the
            # first clause follows it -- so the greeting stopped being cover
            # and became a delay of its own, in a recorded voice that was not
            # even the one about to speak.
            #
            # The clips are still on disk and fillers.greet() still works.
            # Nothing calls it.
            fillers.speak(minion_id)      # the generic phrases, currently off
        if self.turn:
            self.turn.mark("speech_end")
        try:
            text = ear.stop_listening()
        except ear.EarUnavailable as exc:
            self.session_for(minion_id).cool()
            self.publish("error", message=str(exc), minion=minion_id)
            self._settle(minion_id)
            return
        if self.turn:
            self.turn.mark("transcribe")
            self.turn.note(heard_chars=len(text), ear_mode=ear.EAR.mode, guess=ear.EAR.guess)
        if not text:
            # Silence is not an error: you tapped and said nothing. The process
            # that was warming for those words has nothing to say them to.
            self.session_for(minion_id).cool()
            if self.turn:
                self.turn.close()
                self.turn = None
            self._settle(minion_id)
            return
        # Not written down here. Spoken input passes through twice -- once when
        # the ear finishes and once when the turn is sent -- which put
        # every sentence the user said in the notebook twice. The second is the
        # canonical one: it is what the minion was actually given, and typed
        # input only goes through that path.
        self.publish("heard", text=text, minion=minion_id)
        try:
            self.ask(minion_id, text)
        except allowance.Exhausted as why:
            # Spoken words have no box to wait in: they go into the notebook, so nothing the user said
            # is lost, and the reason goes on screen.
            entry = self.note_down(minion_id, "you", text)
            self.publish("said", minion=minion_id, **entry)
            self.publish("error", message=str(why))
            # And back to rest, as silence does above: the ear set it thinking when the user stopped
            # talking, and a refused turn never reaches the end that would set it back.
            self.session_for(minion_id).cool()
            if self.turn:
                self.turn.close()
                self.turn = None
            self._settle(minion_id)


    # ---- the action gate ----------------------------------------

    def gate_task(self, minion: str, session: str) -> str | None:
        """The running task a gate call belongs to: the turn of the seat whose engine session the
        hook's key was made for -- never a seat or a task the call itself names."""
        seat = seat_by_session(self, minion, session)
        run = self.runs.of(seat) if seat else None
        return run.id if run and run.working else None

    def _gate_event(self, kind: str, **card: Any) -> None:
        """An action changed: the panel hears it, and the running task says it is waiting on them.

        Whose task is the one the action was recorded under (gate_task, from its session).
        It was read from the card's minion, which is the minion's own id for every seat of
        it, so a seat's action waited on the first seat's task; and before that it was
        whatever the panel called the active task, which with two minions running is a coin toss."""
        task_id = card.get("task_id")
        task = self.tasks.get(task_id) if task_id else None
        run = self.runs.of(task["minion"]) if task else None
        if not (run and run.working and run.id == task_id):
            task = None                             # a turn that has ended is not woken by its action
        if task and card.get("state") == "pending":
            self.tasks.update(task_id, state="waiting_permission", detail=i18n.t("server.hub.task.waiting-permission", tool=card.get('tool')))
        elif task and card.get("state") in ("executing", "denied", "expired"):
            if task["state"] == "waiting_permission":
                self.tasks.update(task_id, state="running", detail="")
        self.publish(kind, **card)

    # ---- permissions -----------------------------------------------------

    def decide(self, decision: str) -> dict:
        """Answer the permission the panel is showing.

        `once` grants the tool for the retry only. `always` writes it into the
        minion's own entry in minions.json, so the grant is visible, editable
        and per-minion — never a global switch.
        """
        if decision not in {"once", "always", "deny"}:
            return {"ok": False, "error": i18n.t("server.hub.error.unknown-permission-decision")}
        with self._task_control:
            pending = self.pending
            self.pending = None
            if not pending:
                return {"ok": False, "error": i18n.t("server.hub.error.no-permission-request")}
            # The code wall, when up (code_wall.on): no click grants a shell to anyone but a keeper,
            # or anything that names the walled code -- checked here too, not only when it was asked.
            if decision != "deny" and not code_wall.grant_allowed(
                    seat_of(pending.get("minion", ""))[0], pending.get("tool", ""), pending.get("message", "")):
                self.publish("note", message=i18n.t("server.wall.refused"))
                return {"ok": False, "error": i18n.t("server.wall.refused")}

            task_id = pending.get("task_id")
            if task_id:
                self.tasks.update(task_id, state="cancelled" if decision == "deny" else "continued",
                                  detail=i18n.t("server.hub.task.permission-denied") if decision == "deny" else i18n.t("server.hub.task.permission-granted"))
            tool = pending["tool"]
            minion_id = pending["minion"]
            if decision != "deny" and str(tool).startswith("mcp__"):
                self.publish("note", message=i18n.t("server.hub.connector-tools-by-name-note"))
                return {"ok": False, "error": i18n.t("server.hub.error.connector-tools-by-name")}
            if decision == "deny":
                self.publish("note", message=i18n.t("server.hub.permission.not-given", tool=tool))
                return {"ok": True, "granted": False}

            if decision == "always":
                self._remember_grant(minion_id, tool)
            else:
                self._grants.setdefault(minion_id, []).append(tool)

            self.publish("note", message=i18n.t("server.hub.permission.given", tool=tool))
            # The session is still open, so the retry is a follow-up, not a repeat:
            # the minion already knows what it was trying to do.
            #
            # And it queues rather than refusing. The turn that asked for the
            # permission is usually still holding the lock when the user answers --
            # playback runs inside it, so a minion that spoke before it got stuck
            # is still speaking while the question is on screen. Refusing there
            # told them "someone is speaking" for granting a permission the user had
            # just been asked for, which is true and useless: it is the same
            # minion, and the answer is to wait for it rather than to drop theirs
            # decision on the floor.
            # In the page's language: it goes in as their words, and the reply follows them.
            self.ask(minion_id, i18n.t("server.hub.permission.carry-on"), wait=45)
            return {"ok": True, "granted": True, "tool": tool}

    def _edit_registry(self, minion_id: str, change) -> None:
        """Change one minion's entry on disk, atomically.

        Written through a temp file and a rename: a crash halfway through a
        write must not shred the roster, because the roster is the only record
        of who exists.
        """
        # A seat of its own keeps its engine and model in its conversation instead: only
        # those, so nothing about who the minion is can be changed through a seat.
        minion, bound = seat_of(minion_id)
        if bound:
            convo = self.convos.get(minion, bound)
            if convo is None:
                raise ValueError(i18n.t("server.conversations.error.no-such"))
            entry = dict(convo.get("settings") or {})
            change(entry)
            convo["settings"] = {k: v for k, v in entry.items() if k in SEAT_SETTINGS}
            self.convos._save(convo)
            return
        registry_settings.edit(REGISTRY, minion_id, change, self.minions[minion_id])

    def _remember_grant(self, minion_id: str, tool: str) -> None:
        minion_id = seat_of(minion_id)[0]        # who the minion is: its own, from any seat
        def add(entry: dict) -> None:
            tools = entry.setdefault("allowed_tools", [])
            if tool not in tools:
                tools.append(tool)

        self._edit_registry(minion_id, add)
        minion = seat_minion(self, minion_id)
        if minion and tool not in minion.allowed_tools:
            minion.allowed_tools.append(tool)

    def keep_birth_grant(self, minion_id: str, tools: list, dirs: list) -> None:
        """What a minion was designed with at birth, kept where every grant is kept.

        The births file sits in the home, where minions work, so nothing it says about tools is
        read back (newborn._face) -- a file that could grant itself tools only has to be written
        once. That left the birth's own grant with nowhere to live: `create` worked it out, wrote it
        to that file, and the next load dropped it, so a minion designed to read and search arrived
        holding nothing (measured on the first run of a fresh copy). The press that makes the
        minion is a panel action like a save on its settings screen, and is written to the same
        panel-owned registry."""
        with self.family_gate:
            self._keep_birth_grant(minion_id, tools, dirs)

    def _keep_birth_grant(self, minion_id: str, tools: list, dirs: list) -> None:
        minion = self.minions.get(minion_id)
        if minion is None:
            return

        def change(entry: dict) -> None:
            entry["allowed_tools"] = list(tools)
            entry["add_dirs"] = list(dirs)

        self._edit_registry(minion_id, change)
        minion.allowed_tools = list(tools)
        minion.add_dirs = list(dirs)

    def set_powers(self, minion_id: str, switches: dict, folders: list | None = None,
                   style: str | None = None, face: dict | None = None) -> dict:
        """Change a minion: what it may do, where it may look, and who it is.

        Until today the only way to do any of this was to edit the registry by hand, which is
        why every minion but two held almost nothing: there was no door. The
        groups and the folder names are worked out in powers.py; what happens here is the two
        things that make a change real -- written to disk so it survives a restart, and set on
        the live object so it lands on the next turn rather than the next launch.

        The face -- name, glyph, colour -- is edited here too, so there is somewhere to change
        a minion's colour. A rename does NOT move the minion's folder:
        it keeps the home it was born in, because moving a working directory out from under a
        running session is a different and much larger thing than relabelling a face.

        What is not managed by the screen survives untouched, which is `powers.wanted_*`'s
        job and the reason the coding minion does not lose `Task` the first time this is saved."""
        # Under the family gate, like a birth: a watcher load across a save hands back the old object.
        with self.family_gate:
            return self._set_powers(minion_id, switches, folders, style, face)

    def _set_powers(self, minion_id, switches, folders, style, face) -> dict:
        minion_id = seat_of(minion_id)[0]        # who the minion is: its own, from any seat
        minion = seat_minion(self, minion_id)
        if minion is None:
            return {"error": i18n.t("server.hub.error.no-minion")}
        held_dirs = list(getattr(minion, "add_dirs", None) or [])
        tools = powers.wanted_tools(list(getattr(minion, "allowed_tools", None) or []), switches)
        # `None` is "the caller is not deciding folders" -- which is every
        # caller, because the screen stopped asking. `wanted_folders` with an empty list
        # means "the user unticked them all", and the two must not read as the same thing.
        dirs = held_dirs if folders is None else powers.wanted_folders(held_dirs, folders)
        # Trimmed, not refused: a character is prose, and the only thing worth guarding
        # against is a whole document arriving where a sentence belongs.
        said = None if style is None else " ".join(str(style).split())[:600]
        worn = powers.wanted_face(face) if face is not None else {}

        def change(entry: dict) -> None:
            entry["allowed_tools"] = list(tools)
            entry["add_dirs"] = list(dirs)
            if said is not None:
                entry["style"] = said
            entry.update(worn)

        self._edit_registry(minion_id, change)
        minion.allowed_tools = list(tools)
        minion.add_dirs = list(dirs)
        if said is not None:
            minion.style = said
        for key, value in worn.items():
            setattr(minion, key, value)
        # The row draws the name, the glyph and the colour, so a change to any of them is
        # not visible until the row is told. Nothing was added or removed -- the family is
        # the same family -- so this is the same event a restart would send.
        if worn:
            self.publish("family")
        return {"ok": True, **powers.held(minion)}

    def _tongue(self, minion_id: str) -> dict:
        minion_id = seat_of(minion_id)[0]        # who the minion is: its own, from any seat
        """The ear settings for the minion being spoken to, or nothing.

        Nothing is the answer for six of the seven, and it means ear.json is
        left alone -- Arabic, exactly as it was before any of this."""
        tongue = (self.minions[minion_id].tongue or {}) if minion_id in self.minions else {}
        modes = tongue.get("modes") or {}
        return dict(modes.get(tongue.get("use")) or {})

    def set_tongue(self, minion_id: str, mode: str) -> dict:
        """Switch which language a minion is listened to in.

        A button rather than detection, and that is the whole finding: measured
        on one accented voice, whisper never once recognised the German.
        It called it Yiddish, Swedish, Dutch and Norwegian, and the most
        confident wrong answer was 0.68. Forced to German it recovered every
        word the guessing had lost -- Umwelt, Umfeld, umschreiben -- so the
        model does not need to be more accurate, it needs to be told, and the user
        knows which language the user is about to speak before the user speaks it.
        """
        minion_id = seat_of(minion_id)[0]        # who the minion is: its own, from any seat
        minion = seat_minion(self, minion_id)
        if not minion:
            return {"ok": False, "error": i18n.t("server.hub.error.no-minion")}
        if mode not in (minion.tongue.get("modes") or {}):
            return {"ok": False, "error": i18n.t("server.hub.error.no-ear-mode")}
        minion.tongue["use"] = mode
        self._edit_registry(minion_id,
                            lambda entry: entry.setdefault("tongue", {}).__setitem__("use", mode))
        return {"ok": True, "minion": minion_id, "use": mode}

    def set_model(self, minion_id: str, model: str) -> dict:
        """Point one minion at a model. Empty means the CLI's own default.

        It takes effect on the next turn, not this one: a turn already running
        was launched with the old value, and the session it resumes was opened
        under it. Whether resuming a session under a different model is even
        allowed is the CLI's business and not documented here -- so the change
        is written down and applied the ordinary way, by the next launch.
        """
        minion = seat_minion(self, minion_id)
        if not minion:
            return {"ok": False, "error": i18n.t("server.hub.error.no-minion")}
        driver = drivers.get(minion.driver).name
        if not model_choices.compatible(driver, model):
            return {"ok": False, "error": i18n.t("server.hub.error.model-engine-mismatch")}
        # The picker shows the lock; this is what holds it. A request from an old
        # page or a typed /model is refused the same way.
        if self._locked_model(driver, model):
            return {"ok": False, "locked": True,
                    "error": i18n.t("server.hub.error.model-needs-credits")}
        models = dict(minion.models)
        models[driver] = model
        # A level the new model does not take goes back to the engine's default rather than
        # riding along to a first turn that fails on it (Haiku takes none at all).
        efforts = dict(getattr(minion, "efforts", {}) or {})
        if efforts.get(driver) and efforts[driver] not in self._levels(driver, model):
            efforts[driver] = ""
        self._edit_registry(minion_id,
                            lambda entry: entry.update(model=model, models=models, efforts=efforts))
        minion.model, minion.models, minion.efforts = model, models, efforts
        return {"ok": True, "minion": minion_id, "model": minion.model,
                "effort": model_choices.effort_for(driver, efforts)}

    def _levels(self, driver: str, model: str) -> list[str]:
        """The thinking levels `model` takes, as its engine listed them (model_list.py). A model the
        engine has not listed -- no answer yet, or a hand-typed id -- is not second-guessed: every
        level we know by name is let through and the engine is the one to say no."""
        for row in self.models_view().get(driver) or []:
            if model and (model in (row["value"], row.get("resolved")) or model.startswith(row["value"] + "[")):
                return list(row.get("efforts") or [])
        return list(model_choices.EFFORTS)

    def set_effort(self, minion_id: str, level: str) -> dict:
        """How hard one minion thinks, per engine like the model. Empty is the engine's default.

        Takes effect on the next turn, the same way the model does -- and a live Claude process is
        restarted for it, because its key is the command line (bridge._live_for)."""
        minion = seat_minion(self, minion_id)
        if not minion:
            return {"ok": False, "error": i18n.t("server.hub.error.no-minion")}
        driver = drivers.get(minion.driver).name
        if not model_choices.effort_ok(level) or (level and level not in self._levels(driver, minion.model)):
            return {"ok": False, "error": i18n.t("server.hub.error.effort-not-offered")}
        efforts = dict(getattr(minion, "efforts", {}) or {})
        efforts[driver] = level
        self._edit_registry(minion_id, lambda entry: entry.update(efforts=efforts))
        minion.efforts = efforts
        return {"ok": True, "minion": minion_id, "effort": model_choices.effort_for(driver, efforts)}

    def set_driver(self, minion_id: str, name: str) -> dict:
        """Point one minion at a program: Claude Code, or Codex.

        Per minion and not per panel, for the same reason the model and the ear
        are: it is part of who a minion is, and it means one can be moved while
        the others carry on untouched.

        THE LIVE SESSION IS DROPPED, AND THAT IS THE POINT. A session id only
        means anything to the tool that made it; keeping the session object would
        resume a Codex thread inside Claude at the next turn. The conversation is
        not dropped: it carries on, and its lines ride into the new
        engine's first message (conversations.set_driver).
        """
        minion = seat_minion(self, minion_id)
        if not minion:
            return {"ok": False, "error": i18n.t("server.hub.error.no-minion")}
        if name not in {d.name for d in drivers.known()}:
            return {"ok": False, "error": i18n.t("server.hub.error.unknown-engine")}
        if seat_of(minion_id)[1] and name != drivers.get(minion.driver).name:
            convo = self.convos.active(minion_id) or {}
            if convo.get("notes") or convo.get("session"):
                return {"ok": False, "error": i18n.t("server.conversations.error.seat-engine")}
        wanted = name
        old = drivers.get(minion.driver).name
        models = dict(minion.models)
        models[old] = minion.model
        chosen = model_choices.selected(wanted, '', models)
        with self._moves(minion_id):     # another engine is another conversation: a move, held like one
            if wanted != old and (held := self._held_by_compaction(minion_id)):
                return held
            self._edit_registry(minion_id,
                                lambda entry: entry.update(driver=wanted, model=chosen, models=models))
            if wanted != old:
                session = self.sessions.pop(minion_id, None)
                if session:
                    session.stop()
            minion.driver, minion.model, minion.models = wanted, chosen, models
            # The conversation goes with the engine, its lines carried; said in it, so
            # the line is there when the user scrolls back to where the other engine took over.
            before = dict(self.convos.active(minion_id) or {})    # a copy: the store edits its own in place
            started = bool(before.get("notes") or before.get("session"))
            after = self.convos.set_driver(minion_id, drivers.get(wanted).name) or {}
            # The CONVERSATION's engine changed, not just the minion's: opening a conversation moves
            # the minion to that one's engine (open_conversation), and nothing was carried there --
            # measured live the line was written for that too.
            if started and after.get("id") == before.get("id") \
                    and after.get("driver") != before.get("driver"):
                self._tell(minion_id, i18n.t("server.hub.engine-carried"))
        # The broker's promise travels with the engine, so it is answered HERE rather than left at
        # whatever the page last heard. Claude brokered, Codex watched, an engine with
        # no broker refused -- and a page holding the old word would say "locked" about a
        # session that is only watched. That is the exact lie this mode exists to avoid.
        return {"ok": True, "minion": minion_id, "driver": wanted, "model": chosen,
                "broker_mode": self.broker_mode(minion)}

    def broker_mode(self, minion) -> str | None:
        """Which broker this minion's next session runs under: brokered, watched, refused or None.

        None means it runs the ordinary way. The other three are not interchangeable -- see
        `bridge.BROKER_MODES` and `brokered_codex` for why the words are separate.
        """
        try:
            if not broker_policy.server_for(minion.id):
                return None
        except brokered.Refused:
            return "refused"
        return bridge.BROKER_MODES.get(drivers.get(minion.driver).name, "refused")

    def stop_turn(self, minion_id: str | None = None) -> None:
        """An explicit stop. Named, it stops that minion; nameless, it stops everything.

        Named is the normal case: the ball and the Esc key belong to the minion on
        screen, and stopping it used to end every other minion's run as well. The nameless form is
        left for the one caller that means it -- the panel going down.

        Nothing else in the program calls this. Switching minion, re-rendering, reconnecting the
        event stream and closing a tab are not stops, and a run does not learn about them.
        """
        self._read_cancel.set()
        Hub._stop_eye(self, minion_id)
        if minion_id:
            # The gate knows the minion by its own id, every seat's too (seat_minion keeps it for the
            # permissions): this seat's actions are the minion's, less its open siblings' sessions.
            # The seat's name matched nothing, and the minion's stopped its siblings'.
            base = seat_of(minion_id)[0]
            siblings = [getattr(one, "session_id", None) for key, one in list(self.sessions.items())
                        if key != minion_id and seat_of(key)[0] == base]
            self.gate.cancel(minion=base, spare=siblings)
            active_run = self.runs.of(minion_id)
            if active_run:
                self._give_back(minion_id, self.tasks.cancel_guidance(active_run.id))
                self.tasks.update(active_run.id, state="cancelled", detail=i18n.t("server.hub.task.stopped-by-user"))
            self.runs.cancel(minion_id)
            if self._voice_for == minion_id or self.watching == minion_id:
                self._cancel.set()          # the speaker is one, so only its owner may stop it
                player.stop()
            session = self.sessions.get(minion_id)
            if session:
                session.stop()
            return
        self.gate.cancel()
        self._cancel.set()
        player.stop()
        for run in self.runs.active():
            self._give_back(run.minion, self.tasks.cancel_guidance(run.id))
            self.tasks.update(run.id, state="cancelled", detail=i18n.t("server.hub.task.stopped-by-user"))
            run.cancel.set()
        for session in self.sessions.values():
            session.stop()

    def cancel_guidance(self, minion_id: str, guidance_id: str | None = None) -> dict:
        """Cancel pending guidance for this minion's active run."""
        run = self.runs.of(minion_id)
        if not run:
            return {"ok": False, "error": i18n.t("server.hub.error.no-running-task")}
        cancelled = self.tasks.cancel_guidance(run.id, guide_id=guidance_id)
        self._give_back(minion_id, cancelled)      # none left means it already went
        self.publish("queued", minion=minion_id, run_id=run.id, guidance_id=guidance_id,
                     count=sum(g["state"] == "pending" for g in (self.tasks.get(run.id) or {}).get("guidance", [])))
        return {"ok": True, "cancelled": len(cancelled)}

    def _give_back(self, minion_id: str, cancelled: list[dict]) -> None:
        """Waiting words that will not be sent go back to them: out of the
        conversation -- they never reached the minion -- and into the box, to change or to drop.
        Whether the user took them back or the run they waited for was stopped: either way they were
        never said, and a line that looks sent but was not is the one thing this must not leave."""
        for guide in cancelled:
            note = self._queued_note(minion_id, guide["id"])
            if note:
                self.convos.remove_note(minion_id, note["id"])
                self.publish("unsaid", minion=minion_id, id=note["id"], text=guide["text"])

    def _queued_note(self, minion_id: str, guidance_id: str) -> dict | None:
        convo = self.convos.active(minion_id) or {}
        return next((n for n in convo.get("notes", []) if n.get("guidance_id") == guidance_id), None)

    def _sent_guidance(self, minion_id: str, guides: list[dict]) -> None:
        """Waiting words that went to the minion: no longer their to take back."""
        for guide in guides:
            note = self._queued_note(minion_id, guide["id"])
            if note:
                self.convos.update_note(minion_id, note["id"], {"queued": False})
                self.publish("sent", minion=minion_id, id=note["id"])

    def take_back(self, minion_id: str, note_id: str) -> dict:
        """Their message that the running turn already has, taken back.

        It cannot be unsent -- the engine read it, and a stopped session still remembers it -- so
        taking it back is: stop the turn, take the line out of the conversation, hand the words back
        to the box, and tell the minion with their next message that they are not to be acted on."""
        run = self.runs.of(minion_id)
        convo = self.convos.active(minion_id) or {}
        note = next((n for n in convo.get("notes", []) if n.get("id") == note_id), None)
        if note is None or note.get("who") != "you":
            return {"ok": False, "error": i18n.t("server.hub.error.message-not-found")}
        if run is None or run.state != runs.RUNNING or note.get("run_id") != run.id:
            return {"ok": False, "error": i18n.t("server.hub.error.message-done")}
        self.stop_turn(minion_id)
        self.convos.remove_note(minion_id, note_id)
        if not hasattr(self, "_retracted"):
            self._retracted = {}
        self._retracted.setdefault(minion_id, []).append(note.get("text", ""))
        self.publish("unsaid", minion=minion_id, id=note_id, text=note.get("text", ""))
        return {"ok": True}

    def ask_now(self, minion_id: str, text: str, request_id=None):
        """Stop what it is doing and take these words instead -- for when it is
        going the wrong way altogether, not only missing something. It keeps what it was doing in
        mind (the stopped session remembers), so the words land as a correction, not a fresh start."""
        run = self.runs.of(minion_id)
        if run is not None and run.state == runs.RUNNING:
            self.stop_turn(minion_id)
            end = time.monotonic() + ASK_NOW_WAIT
            while time.monotonic() < end:
                now = self.runs.of(minion_id)
                if now is None or now.state != runs.RUNNING:
                    break
                time.sleep(0.05)
        return self.ask(minion_id, text, wait=ASK_NOW_WAIT, request_id=request_id)

    def cancel_task(self, minion_id, task_id):
        """Cancel this role's task; never stop whichever worker happens to run."""
        if not isinstance(task_id, str):
            raise ValueError(i18n.t("server.tasks.error.bad-id"))
        with self._task_control:
            task = self.tasks.get(task_id)
            if not task or task["minion"] != minion_id:
                raise ValueError(i18n.t("server.tasks.error.not-found"))
            if task["state"] == "queued":
                task = self.tasks.update(task_id, state="cancelled", detail=i18n.t("server.hub.task.cancelled-before-start"))
            elif task["state"] in {"completed", "failed", "cancelled", "interrupted", "continued"}:
                return task
            elif (run := self.runs.by_id(task_id)) is not None and run.working:
                if self.pending and self.pending.get("task_id") == task_id:
                    self.pending = None
                self.stop_turn(minion_id)
                if run.state == runs.WAITING_FOR_USER:
                    # Nothing is running to come out of: a run waiting on an answer ends here.
                    self.runs.finish(minion_id, run.id, runs.CANCELLED)
                    self._settle(minion_id)
                    task = self.tasks.update(task_id, state="cancelled", detail=i18n.t("server.hub.task.cancelled-question"))
                else:
                    task = self.tasks.update(task_id, detail=i18n.t("server.hub.task.stopping"))
            elif task["state"] == "waiting_permission":
                if self.pending and self.pending.get("task_id") == task_id:
                    self.pending = None
                task = self.tasks.update(task_id, state="cancelled", detail=i18n.t("server.hub.task.cancelled-waiting-permission"))
        self.publish("task", task=task, minion=minion_id)
        return task

    # ---- the turn --------------------------------------------------------

    def ask(self, minion_id: str, text: str, wait: float = 0.0, request_id=None):
        """Something the user typed or said. A new turn -- unless this minion is mid-turn already.

        While it is: "also make sure it works on mobile" sent while the coding minion is
        building must not cancel the build and must not open a second conversation with the same
        session. So the words are added to the run that is going, and it takes them at its own
        boundary -- the earliest point where handing a model more words is safe. Nothing is lost
        and nothing is interrupted.

        A run that is only WAITING_FOR_USER has no process to hand anything to, so a message then
        starts the next turn, which is exactly what it was waiting for.
        """
        if not seat_known(self, minion_id):
            self.publish("error", message=i18n.t("server.hub.error.no-minion-named", id=minion_id))
            return None
        if not isinstance(text, str) or not text.strip() or len(text) > 16000:
            raise ValueError(i18n.t("server.hub.error.message-length"))
        # The allowance spent: no turn that cannot run (allowance.py). Their words
        # are kept and go by themselves when it renews (carry_on.hold) -- one card that says
        # so, not a refusal beside it. Raised only where there is nothing to keep them.
        block = self._spent(minion_id)
        carry = getattr(self, "carry", None)
        if block:
            if carry is None or str(request_id or "").startswith(carry_on.MARK):
                raise allowance.Exhausted(allowance.notice(block, time.time(), self._driver_of(minion_id)))
            return carry.hold(minion_id, text, block.get("resets_at"))
        # The user's own words to a minion whose job stopped on the allowance: what happens next is theirs
        # now, not a timer they set earlier. The carried-on message itself goes with its own mark.
        #
        # Their words and a carried-on message are admitted one at a time: the carried-on
        # one goes only if it is still wanted HERE, so words the user wrote a moment before always win.
        with getattr(self, "_admitting", None) or contextlib.nullcontext():
            if carry and str(request_id or "").startswith(carry_on.MARK):
                if not carry.wanted(minion_id, request_id):
                    return None
            elif carry:
                # What was waiting for the allowance goes first, with what the user adds now.
                held = carry.user_words(minion_id)
                if held:
                    text = f"{held}\n\n{text}"
            return self._admit(minion_id, text, wait, request_id)

    def look(self, minion_id: str, text: str, picture=None, request_id=None, talk: str | None = None,
             observation: dict | None = None, level: str = "", live: bool = False, switched: bool = False):
        """The user's words from the eye, into its conversation (eye.py, eye_talks.py).

        Returns (task, the eye conversation's id). `picture` is the one the user took with the first
        question; after that the minion asks for one when it needs it, and it arrives through
        `eye_picture` into the same turn.

        Narrower than `ask`, on purpose. A picture lives in memory for its turn, so every path that
        would have to KEEP it is refused instead of taken: a minion mid-turn (guidance is written
        down, and steered words are text), and an allowance that is spent (carry_on holds words on
        disk). And an engine nobody measured seeing is refused before anything starts.
        """
        if not seat_known(self, minion_id):
            self.publish("error", message=i18n.t("server.hub.error.no-minion-named", id=minion_id))
            return None, None
        if not isinstance(text, str) or not text.strip() or len(text) > 16000:
            raise ValueError(i18n.t("server.hub.error.message-length"))
        name = seat_minion(self, minion_id).name
        driver = self._driver_of(minion_id)
        if not eye.sees(driver):
            raise ValueError(i18n.t("server.eye.error.cant-see", name=name))
        if self._spent(minion_id):
            raise ValueError(i18n.t("server.eye.error.spent"))
        with getattr(self, "_admitting", None) or contextlib.nullcontext():
            run = self.runs.of(minion_id)
            if run is not None and run.state == runs.RUNNING:
                raise ValueError(i18n.t("server.eye.error.busy", name=name))
            # A run waiting on them is left waiting: the eye is not that conversation.
            if talk == "new":
                # The first question after the program starts: the open one ends here, and what the engine kept of it goes.
                convo, closed = self.eye_talks.start(seat_of(minion_id)[0], driver)
                self._eye_end(closed)
            else:
                convo = self.eye_talks.open_or_start(seat_of(minion_id)[0], driver, talk)
            task, created = self.tasks.create(minion_id, text, request_id)
            if created:
                # Which conversation it carries words for: when that one ends, the journal's copy goes.
                task = self.tasks.update(task["id"], talk=convo["id"]) or task
                threading.Thread(target=self._eye_turn, args=(task, text, picture, convo["id"], observation, level),
                                 kwargs={"live": live, "switched": switched}, name=f"eye-{minion_id}",
                                 daemon=True).start()
            return task, convo["id"]


    def eye_picture(self, minion_id: str, task_id: str, picture, said=None, app=None,
                    window=None) -> str | None:
        """The picture the minion asked for (LOOK), into the turn that is waiting for it. Returns the
        observation's id (eye_contract, C0), or None when nothing waits. A picture whose size is not
        what the shell said raises eye.Refused before anything is handed over. `app`: the program the
        window belongs to (winapp.label, 135), told with the picture."""
        with self._eye_lock:
            waiting = self._eye_waiting.get(task_id)
            if not waiting or waiting["minion"] != minion_id or waiting["picture"] is not None:
                return None
            live = self._eye_live.get(task_id)
            seq = (live.get("pictures", 0) if live else 0) + 1
            seen = eye_contract.observe(picture, said, minion=minion_id, task=task_id, seq=seq)
            if live is not None:
                live["pictures"], live["seen"] = seq, seen
            waiting["picture"] = picture
            waiting["app"] = app if isinstance(app, dict) else None
            # The window the user chose to show: the only one may work in another program.
            if isinstance(window, int) and not isinstance(window, bool) and 0 < window < 2 ** 48:
                self.__dict__.setdefault("_eye_window", {})[minion_id] = {"hwnd": window, "at": time.time()}
            waiting["ready"].set()
            return seen["id"]


    def eye_listen(self, minion_id: str) -> None:
        """The eye's microphone.

        The panel's own ear, opened for words that go to the EYE conversation: not a turn, not the
        minion's chat. What is heard comes back as text (`eye_listened`), and the shell sends it the
        way it sends typed words -- one road for both. One microphone: open on the panel, it is
        refused here; open here, the panel's own does not take these words (`heard`)."""
        if not seat_known(self, minion_id):
            raise ValueError(i18n.t("server.hub.error.no-minion-named", id=minion_id))
        # The eye's own microphone, left open by a shell that lost track of it (a press was answered
        # "it is on" while it was open here, listening for nobody): closed,
        # nothing kept, and opened again. Only the eye's own; the panel's microphone still refuses.
        if self.hearing and self.hearing == getattr(self, "_eye_hearing", None):
            Hub.eye_listened(self, self._eye_hearing, keep=False)
        if self.hearing:
            raise ValueError(i18n.t("server.eye.error.mic-busy"))
        # The user's loudness and words while they speak, for the eye only (without them the ball
        # did not move and nothing was written while the user spoke to it). Events of their own, not `mic`
        # and `saying`: those move the panel's ball and fill the panel's box, which are not listening.
        owner = seat_of(minion_id)[0]
        heard = {"text": "", "told": None}
        words_timer = {"t": None}
        heard["lock"] = threading.RLock()
        heard["generation"] = 0
        heard["closed"] = False

        def told(why: str, generation=None) -> None:
            # Cancel cannot recall a callback already running. The generation refuses an old
            # word timeout; the same lock claims the one notification against loudness and close.
            with heard["lock"]:
                if (heard["closed"] or (generation is not None and generation != heard["generation"])
                        or not heard["text"].strip() or heard["told"] is not None
                        or getattr(self, "_eye_hearing", None) != minion_id or self._eye_ear is not heard):
                    return
                heard["told"] = why
                stop = words_timer["t"]
                if stop is not None:
                    stop.cancel()
                self.publish("eye-quiet", minion=owner)

        def saying(text: str) -> None:
            with heard["lock"]:
                if heard["closed"] or heard["told"] is not None:
                    return
                changed = text != heard["text"]
                heard["text"] = text
                self.publish("eye-saying", minion=owner, text=text)
                if not changed or not text.strip():
                    return
                import barge
                stop = words_timer["t"]
                if stop is not None:
                    stop.cancel()
                heard["generation"] += 1
                wait = EYE_WORDS_QUIET_HANGING if barge.hangs(text) else EYE_WORDS_QUIET
                timer = threading.Timer(wait, told, args=("words", heard["generation"]))
                timer.daemon = True
                words_timer["t"] = timer
                timer.start()

        heard["timer"] = words_timer
        heard["opened"] = time.monotonic()
        self._eye_ear = heard

        def refreshed(why: str, lost: bool) -> None:
            # The ear opened a new recognition by itself: in the ear log, and when words of theirs
            # were lost in the deaf one, the user is told to say them again.
            if self._eye_ear is not heard:
                return
            Hub._note_ear(self, {"refreshed": why, "lost": lost,
                                 "open": round(time.monotonic() - heard["opened"], 1)})
            # "failed": the connection fell on an error -- the user is told it could not connect and that the
            # problem reached us (ear._problem wrote it), not left talking to a ball that writes nothing.
            if why == "idle":                       # the bubble drops it: nothing was said to send
                self.publish("eye-idle", minion=owner,
                             said=i18n.t("server.ear.idle", minutes=f"{EYE_IDLE_AFTER / 60:.0f}"))
            elif lost or why == "failed":
                self.publish("eye-unheard", minion=owner, failed=why == "failed")

        ear.EAR.on_level = lambda value: self.publish("eye-mic", minion=owner, value=round(value, 3))
        ear.EAR.on_partial = saying
        ear.EAR.on_quiet = lambda: told("loudness")
        ear.EAR.on_refresh = refreshed
        ear.TONGUE = self._tongue(minion_id)
        ear.EAR.idle_after = EYE_IDLE_AFTER
        # The user talks over the eye's answer: it stops -- and the ear does not
        # hear the eye's own voice as their words.
        Hub._eye_hush(self, [t for t, v in list(getattr(self, "_eye_voices", {}).items())
                             if seat_of(v.minion_id)[0] == owner])
        try:
            ear.start_listening()
        except ear.EarUnavailable as exc:           # in their words, and nothing is held open
            ear.EAR.on_quiet = None
            ear.EAR.on_refresh = None
            ear.EAR.idle_after = None
            self._eye_ear = None
            raise ValueError(str(exc)) from None
        self.hearing = self._eye_hearing = minion_id


    def eye_listened(self, minion_id: str, keep: bool = True) -> str:
        """Close the eye's microphone. What was said -- or "" when the user dropped it, or said nothing.
        The recording is read either way: the next one must not open on the tail of this one."""
        if not minion_id or getattr(self, "_eye_hearing", None) != minion_id:
            return ""
        self.hearing = self._eye_hearing = None
        ear.EAR.on_quiet = None
        ear.EAR.on_refresh = None
        ear.EAR.idle_after = None
        was, self._eye_ear = getattr(self, "_eye_ear", None), None
        if was is not None:
            with was["lock"]:
                was["closed"] = True
                if was["timer"]["t"] is not None:
                    was["timer"]["t"].cancel()
        endpoint = getattr(ear.EAR, "_endpoint", None)
        cloud = getattr(ear.EAR, "_cloud", None)
        try:
            text = ear.stop_listening()
        except ear.EarUnavailable as exc:
            raise ValueError(str(exc)) from None
        if was is not None:
            # Why this one ended: the loudness, the words stopping, or them (a press, a typed message,
            # a hide) -- and the room as the loudness measured it, to see a room it never heard quiet.
            room = getattr(endpoint, "room", None)
            gate = getattr(endpoint, "gate", None)
            Hub._note_ear(self, {"ended": was["told"] or ("kept" if keep else "dropped"),
                                 "words": bool(was["text"].strip()),
                                 # how long it was open: a deaf one closed by their hand says how long the user waited
                                 **({"open": round(time.monotonic() - was["opened"], 1)} if "opened" in was else {}),
                                 "room": round(room, 4) if isinstance(room, float) else None,
                                 "bar": round(max(gate, room * 3), 4) if isinstance(room, float)
                                 and isinstance(gate, float) else None,
                                 # Where a sentence was cut: the
                                 # microphone, the service's connections, and the loudness/words trace.
                                 "device": getattr(ear.EAR, "device_name", "") or None,
                                 "connections": getattr(cloud, "connections", None),
                                 **({"trace": endpoint.trace()} if hasattr(endpoint, "trace") else {})})
        return (text or "").strip() if keep else ""


    def _note_ear(self, line: dict) -> None:
        """One line per thing said to the eye's microphone (EYE_EAR_LOG): what ended it, numbers only."""
        try:
            path = EYE_EAR_LOG
            path.parent.mkdir(parents=True, exist_ok=True)
            lines = path.read_text(encoding="utf-8").splitlines()[-199:] if path.exists() else []
            path.write_text("\n".join([*lines, json.dumps({"at": round(time.time()), **line})]) + "\n",
                            encoding="utf-8")
        except Exception:                           # noqa: BLE001 -- a measurement never breaks the ear
            import traceback
            traceback.print_exc()


    def _eye_turn(self, task: dict, text: str, picture, talk_id: str, observation: dict | None = None,
                  level: str = "", live: bool = False, switched: bool = False) -> None:
        """The eye's own kind of turn.

        Unlike `_turn`: the eye conversation's own engine session, resumed question after
        question; the words go to the task while they are being written, which is what the
        bubble reads; no question cards, suggestions or reshaping; the panel's voice says it,
        when the voice is on (_eye_stream); and only when the answer is whole do the user's
        words and the answer go into the eye conversation (eye_talks.py).

        A question without a picture may be answered with LOOK: the task says `look`, the shell
        takes one picture and hands it to `eye_picture`, and the same session goes on with it."""
        minion_id, task_id = task["minion"], task["id"]
        owner = seat_of(minion_id)[0]
        # Where the seconds go, step by step (_note_stages): from the task's birth, the first time each
        # step is reached.
        born = float(task.get("created") or time.time())
        stages: dict = {}

        def stamp(step: str) -> None:
            stages.setdefault(step, round(time.time() - born, 2))

        worker = self.runs.worker(minion_id)
        # The turn before may still be putting its engine away when the user asks the next question
        # (measured: the next question came 0.4 s after an answer and found it busy), so wait a little.
        if not worker.acquire(timeout=EYE_WORKER_WAIT):
            name = seat_minion(self, minion_id).name
            self.tasks.update(task_id, state="failed", detail=i18n.t("server.eye.error.busy", name=name))
            stamp("worker_refused")
            Hub._note_stages(self, {**stages, "state": "failed"})
            return
        stamp("worker")
        engine, session, looked, kept = None, None, picture is not None, False
        cancel = threading.Event()
        try:
            engine = self._use_engine(minion_id)
            if engine is False:
                self.tasks.update(task_id, state="failed", detail=i18n.t("server.hub.engine-still-updating"))
                return
            stamp("engine")
            # The conversation's engine, still up from the question before when there was one:
            # measured: a question that starts the engine again pays for it every time.
            # Taken and made known to stop_turn and to the conversation's end in ONE step:
            # a session held in neither place for a moment was one an ending could miss -- its engine
            # would go on writing pictures after they were forgotten. And a conversation that ended
            # while this question waited for the worker is not started again.
            with self._eye_lock:
                convo = self.eye_talks.get(owner, talk_id) or {}
                # Cancelled from the bubble while it waited for the worker (eye_cancel): not started.
                gone = (self.tasks.get(task_id) or {}).get("state") == "cancelled"
                if not convo.get("closed") and not gone:
                    session = self._eye_sessions.pop(talk_id, None)
                    # A conversation with no engine session yet: the one warmed when the bubble opened
                    # (eye_warm), started for exactly that.
                    if session is None and not convo.get("session"):
                        session = self.__dict__.setdefault("_eye_spares", {}).pop(minion_id, None)
                        stages["spare"] = session is not None
                    stages["warm"] = session is not None
                    session = session or self._eye_session(seat_minion(self, minion_id), convo)
                    # How hard it thinks on THIS question -- the user's choice in the bubble, asked of
                    # the card's ceiling; a live engine on another level is started again for it.
                    session.minion, used = Hub._eye_minion(self, seat_minion(self, minion_id), level)
                    stages.update(level=used, model=getattr(session.minion, "model", "") or "")
                    self.tasks.update(task_id, level=used)
                    self._eye_live[task_id] = {"minion": minion_id, "talk": talk_id, "cancel": cancel,
                                               "session": session}
                    if observation:                 # the first question's picture (eye_contract)
                        self._eye_live[task_id].update(pictures=1, seen={**observation, "task": task_id})
            if session is None:
                self.tasks.update(task_id, state="cancelled", detail=i18n.t("server.hub.task.stopped-by-user"))
                return
            self.tasks.update(task_id, state="running")
            if live:
                Hub._eye_thinking_on(self, task_id, minion_id)
            note = self._eye_note(minion_id)
            # When the conversation last saw the screen (an answer once came from a picture taken
            # before the user opened another window). Told with their words; what is written down is their
            # words alone.
            looks = self.__dict__.setdefault("_eye_looked_at", {})
            if looked:
                looks[talk_id] = time.time()
            prompt = eye.with_last_look(text, None if looked else looks.get(talk_id), time.time(), switched=switched)
            stamp("sent")
            answer = self._eye_stream(session, task_id, minion_id, prompt, note, (picture,) if looked else (), cancel,
                                      talk_id=talk_id, live=live, stamp=stamp)
            stamp("answered")
            if not looked and eye.asks_to_look(answer) and not cancel.is_set():
                stamp("look_asked")
                shot = self._eye_wait_for_picture(task_id, minion_id)
                if shot is None:
                    self.tasks.update(task_id, state="failed", detail=i18n.t("server.eye.error.no-look"))
                    return
                stamp("picture")
                looked, answer = True, ""
                looks[talk_id] = time.time()
                self.tasks.update(task_id, look=False, result="")
                with self._eye_lock:                # which program the window is, when it said
                    app = (self._eye_waiting.get(task_id) or {}).get("app")
                answer = self._eye_stream(session, task_id, minion_id, eye.looked(app), note, (shot,), cancel,
                                          talk_id=talk_id, live=live,
                                          stamp=lambda step: stamp(f"{step}_after_picture"))
            self.eye_talks.set_session(owner, talk_id, session.session_id)
            # Listening while it thought ends BEFORE the answer is theirs: a guard that fired first has
            # cancelled the turn (under the same lock), one that fires after finds nothing to cut.
            Hub._eye_thinking_off(self, task_id)
            if cancel.is_set():
                return                              # stopped: the task says so already, nothing is written
            # The marks' line off the words: the words are what is shown, said and written down.
            words, marks = eye.split_marks(answer)
            if not words.strip() or eye.asks_to_look(words):
                self.tasks.update(task_id, state="failed", detail=i18n.t("server.eye.error.no-answer"))
                return
            # The answer in its fields too (eye_contract): what the shell will show, speak and mark.
            with self._eye_lock:
                seen = (self._eye_live.get(task_id) or {}).get("seen")
            shown = eye_contract.marks_to_show(marks, seen)
            envelope = eye_contract.check_answer(eye_contract.from_reply(words[-16000:], seen and seen["id"], shown))
            self.tasks.update(task_id, state="completed", result=words[-16000:], envelope=envelope)
            stages.update(marks=len(shown), marks_offered=len(marks) if isinstance(marks, list) else -1)
            kept = True
            # The panel after the eye, not before it.
            self._eye_write_down(minion_id, talk_id, text, words, looked)
        except BridgeError as exc:
            self.tasks.update(task_id, state="failed", detail=str(exc))
        except Exception as exc:                    # noqa: BLE001 -- the bubble must hear an end
            # To the error log (stderr), not stdout: the hidden panel's stdout goes nowhere, and an eye
            # that fails in 0.4 s with nothing written is a guess.
            import traceback
            traceback.print_exc()
            self.tasks.update(task_id, state="failed", detail=i18n.t("server.eye.error.no-answer"))
        finally:
            Hub._eye_thinking_off(self, task_id)
            with self._eye_lock:
                self._eye_waiting.pop(task_id, None)
                self._eye_live.pop(task_id, None)
            try:
                if session is not None:
                    self._eye_done(session, talk_id, kept and not cancel.is_set())
            finally:
                if engine:
                    self._done_with_engine(engine)
                worker.release()
                self.publish("task", task=self.tasks.get(task_id))
                stamp("end")
                Hub._note_stages(self, {**stages, "looked": looked, "live": live,
                                        "state": (self.tasks.get(task_id) or {}).get("state", "")})


    def _eye_stream(self, session, task_id: str, minion_id: str, prompt: str, note: str, pictures,
                    cancel: threading.Event | None = None, talk_id: str | None = None, live: bool = False,
                    stamp=None) -> str:
        """One pass of the engine; the words reach the task as they are written -- except while they
        could still be LOOK, which is a request to the shell, not words for them.

        And they are said as they are written, sentence by sentence, when the panel's voice is on
        -- the same cut as
        the panel's turn: each block's pieces, the last one held back until the block is whole."""
        cancel = cancel or threading.Event()
        answer, arriving, shown_at = "", "", 0.0
        voice, handed, flagged = None, 0, False
        with self._eye_lock:                        # this pass's place in line, for "again" (below)
            generation = self.__dict__["_eye_generation"] = self.__dict__.get("_eye_generation", 0) + 1
            if live and talk_id:
                self.__dict__.setdefault("_eye_voice_talks", set()).add(talk_id)

        def say(text: str, complete: bool) -> None:
            nonlocal voice, handed, flagged
            if not Hub._eye_may_speak(self, talk_id) or cancel.is_set():
                return
            if voice is None:
                voice = Hub._eye_voice(self, minion_id, talk_id, task_id)
                if voice is None:
                    return
                voice.live = live                   # the user may talk over it (barge.py)
            ready = self._speakable_pieces(text, voice.backend, complete=complete)
            if ready[handed:] and stamp is not None:
                stamp("first_sentence")              # the study's C3: when the first sentence went to the voice
            for piece in ready[handed:]:
                voice.add(piece)
            handed = max(handed, len(ready))
            if getattr(voice, "thread", None) is not None and not flagged:
                # Said on the task before the answer is whole -- and only once the voice runs, since
                # only a running voice says it is over -- so the shell waits for it to finish before it
                # opens the microphone again (the live conversation, 123).
                flagged = True
                self.tasks.update(task_id, voice=True)

        try:
            for event in session.stream(prompt, note, [], cancel=cancel, pictures=pictures):
                kind = event["kind"]
                if stamp is not None and kind in ("ready", "partial", "text"):
                    stamp("ready" if kind == "ready" else "first_text")
                if kind == "partial":
                    arriving += event["text"]
                    held = not answer and eye.maybe_look(arriving)
                    now = time.monotonic()
                    if now - shown_at >= EYE_LIVE_EVERY and not held:
                        shown_at = now
                        # The marks' line (C1) is not words: never shown, never said.
                        self.tasks.update(task_id, result=eye.shown((answer + arriving).strip())[-16000:])
                    if not held:
                        say(eye.shown(arriving), complete=False)
                elif kind == "text":
                    answer = (answer + "\n\n" + event["text"]).strip() if answer else event["text"].strip()
                    arriving = ""
                    if not eye.asks_to_look(answer):
                        self.tasks.update(task_id, result=eye.shown(answer)[-16000:])
                        say(eye.shown(event["text"]), complete=True)
                    handed = 0                      # the next block is cut on its own
                elif kind == "tool":
                    # What it does now, for the eye's ball. The tool's name and the task
                    # alone: no detail, nothing written down; the eye conversation keeps its own record.
                    self.publish("eye-tool", minion=minion_id, task=task_id, tool=str(event.get("tool") or ""))
                elif kind == "limit":
                    self.account = {k: v for k, v in event.items() if k != "kind"}
                    self.limits[event.get("window") or "session"] = self.account
                    self.publish("limit", **self.account)
                elif kind == "usage":
                    self.spend(event, minion_id, session.session_id)
        finally:
            if voice is not None:
                voice.end()
                if answer and not cancel.is_set():
                    # What was said, for once it is over (eye_again) -- only by a pass newer than
                    # the one that wrote it last: an older answer finishing late is not
                    # kept. A conversation that ends takes its entry with it (_eye_end).
                    with self._eye_lock:
                        said = self.__dict__.setdefault("_eye_said", {})
                        if talk_id and (talk_id not in said or said[talk_id][2] < generation):
                            said[talk_id] = (seat_of(minion_id)[0], eye.split_marks(answer)[0], generation)
        return answer


    def eye_again(self, minion_id: str, talk_id: str, text: str) -> str | None:
        """"Again" after the answer has been said: the live conversation's words, when they are
        only a command to repeat (barge.command), say
        the last answer of this eye conversation again -- by the voice, with nothing sent to the
        minion and nothing thought about. The task the shell waits on (eye-voice-over), or None: not
        a command, nothing said yet in this conversation, or the voice is off -- the words go on as a
        message, as before. The whole answer either way: once it is over there is no sentence to go
        back to."""
        if barge.verdict(text) not in ("repeat", "repeat_all") or not Hub._eye_may_speak(self, talk_id):
            return None
        with self._eye_lock:
            said = getattr(self, "_eye_said", {}).get(talk_id)
        if not said or said[0] != seat_of(minion_id)[0]:
            return None
        voice = Hub._eye_voice(self, minion_id, talk_id, f"again-{uuid.uuid4().hex[:12]}")
        if voice is None:
            return None
        voice.live = True                          # the user may talk over this one too (barge.py)
        for piece in self._speakable_pieces(said[1], voice.backend, complete=True):
            voice.add(piece)
        voice.end()
        return voice.task


    def eye_remind(self, minion_id: str, talk_id: str) -> str | None:
        """The minion asked for a look and the user has not chosen what to show yet: one fixed line, said by this minion's voice --
        nothing sent to the minion, nothing thought about. The task the shell may wait on, or None when
        the voice is off (the bubble shows the line either way)."""
        if not Hub._eye_may_speak(self, talk_id):
            return None
        voice = Hub._eye_voice(self, minion_id, talk_id, f"remind-{uuid.uuid4().hex[:12]}")
        if voice is None:
            return None
        voice.live = True                          # the user may talk over it, as over any answer
        for piece in self._speakable_pieces(i18n.t("eye.remind-choose"), voice.backend, complete=True):
            voice.add(piece)
        voice.end()
        return voice.task


    def eye_say(self, minion_id: str, talk_id: str, text: str) -> str | None:
        """Words that end a piece of work, said by this minion's voice -- the end is written into the
        conversation by the panel, not by an answer, so nothing said it before. The task the shell may wait on, or None when the voice is off."""
        if not text.strip() or not Hub._eye_may_speak(self, talk_id):
            return None
        voice = Hub._eye_voice(self, minion_id, talk_id, f"work-{uuid.uuid4().hex[:12]}")
        if voice is None:
            return None
        voice.live = True
        for piece in self._speakable_pieces(text, voice.backend, complete=True):
            voice.add(piece)
        voice.end()
        return voice.task


    def _eye_may_speak(self, talk_id: str | None) -> bool:
        """May the eye say something in this conversation now? A conversation the user has spoken in (a live
        turn) follows the eye's own switch;
        one the user only typed in follows the page's switch, as before. Asked before every sentence too."""
        if not talk_id:
            return False
        if talk_id in self.__dict__.get("_eye_voice_talks", ()):
            return bool(getattr(self, "eye_voice_on", True))
        return bool(getattr(self, "voice_on", False))


    def set_eye_voice(self, on: bool) -> bool:
        """The eye's own voice switch. Off stops what it is saying now in a spoken conversation -- not a
        typed one, which the page's switch speaks for."""
        self.eye_voice_on = bool(on)
        if not self.eye_voice_on:
            with self._eye_lock:
                spoken = set(self.__dict__.get("_eye_voice_talks", ()))
            Hub._eye_hush(self, spoken)
        self.publish("eye-voice-switch", on=self.eye_voice_on)
        return self.eye_voice_on


    def _eye_voice(self, minion_id: str, talk_id: str, task: str | None = None):
        """The panel's own voice, for one eye answer -- speaking wherever the user is looking (`anywhere`),
        and known by its conversation, so ending that conversation or stopping silences it -- and by
        its turn, named BEFORE anyone can find it, so cancelling that turn silences this voice and
        no newer one."""
        minion = seat_minion(self, minion_id)
        if minion is None:
            return None
        if not getattr(self, "_voice_for", None):
            self._cancel.clear()                    # an old interrupt must not silence the eye
        voice = self._Voice(self, self._backend(minion), minion_id)
        voice.anywhere = True
        voice.talk = talk_id
        voice.task = task
        with self._eye_lock:
            old = self._eye_voices.get(talk_id)
            self._eye_voices[talk_id] = voice
        if old is not None:
            old.stopped = True                      # one voice per conversation: the newer answer wins
        return voice


    def _eye_hush(self, talk_ids, tasks=None) -> None:
        """Stop what the eye is saying in these conversations -- cut mid-sentence, the rest dropped.

        With `tasks`, only a voice saying one of those turns: a cancel that arrives late must not
        silence the newer answer that took the conversation's voice meanwhile. The
        speaker is cut only when it is THIS voice playing -- not whatever the minion says now."""
        voices = getattr(self, "_eye_voices", None)
        if voices is None:
            return
        with self._eye_lock:
            gone = []
            for t in talk_ids:
                voice = voices.get(t)
                if voice is not None and (tasks is None or voice.task in tasks):
                    gone.append(voices.pop(t))
        for voice in gone:
            voice.stopped = True
            if getattr(self, "_voice_now", None) is voice:
                player.stop(owner=voice)


    def _eye_guard_on(self, voice) -> None:
        """The live conversation's microphone while the eye speaks (barge.py). On this machine only: blocks go through the gate and a short
        ring, nothing is sent or kept until the user talks over the voice. Once per answer; a microphone that
        will not open leaves the voice as it was -- the user can still press."""
        if voice.guard is not None or getattr(self, "hearing", None):
            return
        # The voice has begun: listening while it thought is over, and this one listens over it. One
        # microphone at a time -- and what cuts a turn is not what pauses a voice.
        if voice.task:
            Hub._eye_thinking_off(self, voice.task)
        # Measured against everything the speakers play (speakers.py: without it a song playing was taken for the user);
        # the voice's own peaks only when Windows will not hand that over.
        from speakers import SPEAKERS
        heard_all = SPEAKERS.hold(wait=0.3)
        gate = barge.Gate(floor=float(ear.settings().get("silence_rms", 0.005)) * 1.2,
                          learnt=barge.learnt(), reference=SPEAKERS.level if heard_all else None)

        def start() -> None:                        # the user is talking over it: the voice pauses
            if not voice.stopped:
                player.hold(True, voice)

        listener = barge.Listener(gate, start, lambda clip: Hub._eye_barge(self, voice, listener, clip))
        try:
            from audio_lib import sd
            stream = sd.InputStream(samplerate=barge.RATE, channels=1, dtype="float32", blocksize=barge.BLOCK,
                                    callback=lambda indata, frames, when, status: listener.feed(indata[:, 0].copy()))
            stream.start()
        except Exception:                           # noqa: BLE001 -- no microphone: no barge-in, nothing else
            import traceback
            traceback.print_exc()
            SPEAKERS.let_go()
            voice.guard = False
            return
        player.tap, player.tap_owner = gate.voice, voice
        voice.guard = (stream, gate, listener)


    def _eye_guard_off(self, voice) -> None:
        """The voice is over: the microphone closes, and what it learnt of the room stays for the next."""
        guard, voice.guard = voice.guard, None
        if not guard:
            return
        stream, gate, _ = guard
        if player.tap == gate.voice:
            player.tap, player.tap_owner = None, None
        # Logged because talking over the voice had become slow and nothing said why. Per answer: the
        # coupling it began and ended with, and how often the user got through. Numbers only.
        Hub._note_ear(self, {"guard": [None if gate.began is None else round(gate.began, 3),
                                       None if gate.coupling is None else round(gate.coupling, 3)],
                             "fired": gate.fired,
                             "verdicts": getattr(voice, "verdicts", []),    # [kind, words, seconds] each
                             # every 100 ms [microphone, speakers, bar] in thousandths (barge.Gate.trace)
                             "trace": list(getattr(gate, "trace", ()))})
        voice.verdicts = []
        player.hold(False, voice)
        try:
            stream.stop()
            stream.close()
        except Exception:                           # noqa: BLE001 -- closing never raises
            pass
        from speakers import SPEAKERS
        SPEAKERS.let_go()


    def _eye_thinking_on(self, task_id: str, minion_id: str) -> None:
        """Listen while the eye thinks, in a live conversation.

        The ear sent what the user said at a quiet, and the user was not done. On this machine only, like barge.py:
        blocks go through a gate and a short ring, nothing is sent or kept until the user talks. When the user does,
        the turn stops (`eye-more-start` first, so the shell knows the stop is theirs), what the user adds is
        taken until the user goes quiet, and only that clip goes to the recogniser -- the shell sends their first
        words and these as one message (`eye-more`; empty when it was a cough, and the first words go
        again alone). Ends when the voice begins (_eye_guard_on) or the turn does."""
        if getattr(self, "hearing", None):
            return
        guards = self.__dict__.setdefault("_eye_thinking", {})
        if task_id in guards:
            return
        owner = seat_of(minion_id)[0]
        opts = ear.cloud_options()
        # A song while it thinks is not them going on: measured against the speakers.
        from speakers import SPEAKERS
        heard_all = SPEAKERS.hold(wait=0.3)
        gate = barge.Gate(floor=float(opts.get("silence_rms", 0.005)) * 1.2, hold=EYE_THINKING_HOLD,
                          learnt=barge.learnt(), reference=SPEAKERS.level if heard_all else None)
        one = {"cut": False, "stream": None}

        def start() -> None:                        # the user is talking again: the turn stops
            with self._eye_lock:
                live = self._eye_live.get(task_id)
                if live is None or live["cancel"].is_set() or task_id not in guards:
                    return
                one["cut"] = True
                live["cancel"].set()                # now, so the turn cannot finish between here and the halt
            self.publish("eye-more-start", minion=owner)
            Hub._halt_eye(self, [(task_id, live)])

        def end(clip) -> None:                      # the user went quiet: what the user added goes, as text
            Hub._eye_thinking_off(self, task_id, cut_too=True)
            if one["cut"]:
                self.publish("eye-more", minion=owner, text=Hub._eye_recognise(self, clip))

        listener = barge.Listener(gate, start, end, quiet=float(opts.get("quiet_seconds", 1.3)), most=60.0)

        def heard_block(indata, frames, when, status) -> None:
            block = indata[:, 0].copy()
            listener.feed(block)
            # Once the turn is stopped and the user is being heard, their loudness goes to the ball -- the same
            # numbers the ear sends. eye.js takes them
            # only between eye-more-start and eye-more. Numbers, never sound.
            one["blocks"] = one.get("blocks", 0) + 1
            if one["cut"] and task_id in guards and one["blocks"] % 3 == 0:     # 60 ms, not every 20
                import math
                import numpy as np
                rms = float(np.sqrt(np.mean(np.square(block)))) if block.size else 0.0
                self.publish("eye-more-mic", minion=owner, value=round(min(1.0, math.sqrt(rms) * 2.6), 3))

        try:
            from audio_lib import sd
            stream = sd.InputStream(samplerate=barge.RATE, channels=1, dtype="float32", blocksize=barge.BLOCK,
                                    callback=heard_block)
            stream.start()
        except Exception:                           # noqa: BLE001 -- no microphone: the turn goes on as before
            import traceback
            traceback.print_exc()
            SPEAKERS.let_go()
            return
        one["stream"] = stream
        with self._eye_lock:
            guards[task_id] = one


    def _eye_thinking_off(self, task_id: str, cut_too: bool = False) -> None:
        """Stop listening while it thinks. A guard that cut the turn is still taking what the user adds, so
        the turn's own end leaves it alone (`cut_too` is the guard ending itself)."""
        guards = self.__dict__.get("_eye_thinking")
        if not guards:
            return
        with self._eye_lock:
            one = guards.get(task_id)
            if one is None or (one["cut"] and not cut_too):
                return
            guards.pop(task_id, None)
        try:
            one["stream"].stop()
            one["stream"].close()
        except Exception:                           # noqa: BLE001 -- closing never raises
            pass
        from speakers import SPEAKERS
        SPEAKERS.let_go()


    def _eye_recognise(self, clip) -> str:
        """One clip of theirs, to the recogniser -- only when it carries speech, the way the ear sends a
        turn. "" for nothing it could write, or when it could not be heard."""
        if not clip.size:
            return ""
        try:
            opts = ear.cloud_options()
            floor = float(opts.get("silence_rms", 0.005)) * 0.6
            if ear.voiced_seconds(clip, floor) < float(opts.get("min_speech_seconds", 0.25)):
                return ""
            import cloud_ear
            text, _ = cloud_ear.hear(ear.trim(clip, floor), opts, barge.RATE)
            return "" if ear.invented(text, opts.get("ignore_phrases")) else text
        except Exception:                           # noqa: BLE001 -- not understood
            import traceback
            traceback.print_exc()
            return ""


    def _eye_barge(self, voice, listener, clip) -> None:
        """What the user said over the voice, and what it does (barge.verdict): the voice goes on (nothing, a
        cough, its own words heard back) · pauses ("stop") · goes on ("continue") · says it again
        ("repeat") · or stops and their sentence goes to the minion -- the shell sends it
        (eye-barged), and an answer still being written stops too.
        Only this clip is sent to the recogniser, the way the ear sends a turn."""
        text = "" if voice.stopped else Hub._eye_recognise(self, clip)
        kind = barge.verdict(text, " ".join(voice.lately))
        paused = getattr(voice, "paused", False)
        if paused and kind == "echo":
            kind = "speech"                         # nothing is playing to be heard back: their words
        owner = seat_of(voice.minion_id)[0]
        self.publish("eye-barge", minion=owner, verdict=kind)  # the kind only, never their words
        if voice.stopped:
            return
        # Every pause, for the guard's line in the ear log (_eye_guard_off): without it, an eye
        # that answered its own voice left nothing saying which pause did it. The
        # verdict, how many words, how long the clip: numbers only, never their words.
        voice.verdicts = [*getattr(voice, "verdicts", ()),
                          [kind, len(text.split()), round(len(clip) / barge.RATE, 1)]][-EYE_VERDICTS_KEPT:]
        if kind in ("noise", "backchannel", "echo"):
            listener.resume()
            if not paused:                          # a cough after is not
                player.hold(False, voice)
            return
        if kind == "stop":
            #: "stop" is a pause, not an end -- "continue" goes on from here, "repeat" says it
            # again, a sentence of theirs goes to the minion. Nothing for EYE_PAUSE_MOST: it ends.
            voice.paused = True
            voice._speaking(False)
            Hub._eye_pause_timer(self, voice, EYE_PAUSE_MOST)
            listener.resume()
            return
        if kind in ("continue", "repeat", "repeat_all"):
            # Done by the voice itself: nothing goes to the minion, nothing is thought about.
            Hub._eye_pause_timer(self, voice, None)
            if kind != "continue":
                player.back("all" if kind == "repeat_all" else "piece", owner=voice)
            voice.paused = False
            voice._speaking(True)
            listener.resume()
            player.hold(False, voice)
            return
        # A sentence of theirs. Before the voice stops: its end opens the microphone again unless the
        # shell knows their words are on their way.
        self.publish("eye-barged", minion=owner, text=text)
        Hub._stop_eye(self, voice.minion_id)
        Hub._eye_hush(self, [voice.talk])
        player.hold(False, voice)


    def _eye_pause_timer(self, voice, seconds: float | None) -> None:
        """The pause's clock: started (seconds), or put away (None) -- when the user said what next, or the voice
        ended. Run out, the paused answer ends as a stop would have (Hub._eye_hush)."""
        old, voice.pause_timer = getattr(voice, "pause_timer", None), None
        if old is not None:
            old.cancel()
        if seconds is None:
            return

        def run_out() -> None:
            if getattr(voice, "paused", False) and not voice.stopped:
                Hub._eye_hush(self, [voice.talk])

        voice.pause_timer = threading.Timer(seconds, run_out)
        voice.pause_timer.daemon = True
        voice.pause_timer.start()


    def _note_stages(self, stages: dict) -> None:
        """Where one eye answer's seconds went. Without this a slow try left only the task's two times and the
        engine's transcript: 21 of 24 s went before the engine had the words, and nothing said which step held
        them. Seconds from the
        task's creation, per step -- numbers and the model's name only, never the words. The last 200."""
        try:
            path = EYE_TURNS_LOG
            path.parent.mkdir(parents=True, exist_ok=True)
            line = json.dumps({"at": round(time.time()), **stages})
            lines = path.read_text(encoding="utf-8").splitlines()[-199:] if path.exists() else []
            path.write_text("\n".join([*lines, line]) + "\n", encoding="utf-8")
        except Exception:                           # noqa: BLE001 -- a measurement never breaks a turn
            import traceback
            traceback.print_exc()


    @staticmethod
    def _piece_sound(piece: str, speech, late: float | None) -> dict:
        """One said piece in numbers: its length against its letters
        (a clip that loops runs long), how much it repeats itself (tts.engine.repeat_score), and how late
        it was handed to the speaker (tts.player.last_late; below zero is normal, the device's buffer).
        So the next time it is heard, the line says whether Google's clip held it or the playing did."""
        seconds = float(getattr(speech, "seconds", 0) or 0)
        chars = len(piece)
        try:
            repeat = tts_engine.repeat_score(speech.pcm, speech.rate)
        except Exception:                           # noqa: BLE001 -- a measurement never breaks a voice
            repeat = None
        return {"chars": chars, "s": round(seconds, 2), "s_per_char": round(seconds / chars, 3) if chars else None,
                "repeat": repeat, "late": late}


    def _note_gaps(self, gaps, sound=()) -> None:
        """The quiet before each sentence of one eye answer, and how much of it was the voice being
        made (Voice._run) -- numbers only, never the words. One line per answer, the last 200 kept.
        With `sound`, each piece's numbers too (_piece_sound)."""
        try:
            path = STATE / "logs" / "eye-voice.jsonl"
            path.parent.mkdir(parents=True, exist_ok=True)
            row = {"at": round(time.time()), "gaps": [list(g) for g in gaps]}
            if sound:
                row["pieces"] = list(sound)
            line = json.dumps(row)
            lines = path.read_text(encoding="utf-8").splitlines()[-199:] if path.exists() else []
            path.write_text("\n".join([*lines, line]) + "\n", encoding="utf-8")
        except Exception:                           # noqa: BLE001 -- a measurement never breaks a voice
            import traceback
            traceback.print_exc()


    def note_marks(self, raw) -> bool:
        """What one answer's marks did, from the shell (eye-marks.js `summary`) -- user a
        small window marked as if it filled the screen, and nothing kept said which picture it was or
        where the marks came from. Only the known numbers and words below are kept (eye_marks_line);
        anything else in the line is dropped, so no label or text can arrive here. The last 200."""
        line = eye_marks_line(raw)
        if line is None:
            return False
        try:
            path = EYE_MARKS_LOG
            path.parent.mkdir(parents=True, exist_ok=True)
            out = json.dumps({"at": round(time.time()), **line})
            lines = path.read_text(encoding="utf-8").splitlines()[-199:] if path.exists() else []
            path.write_text("\n".join([*lines, out]) + "\n", encoding="utf-8")
        except Exception:                           # noqa: BLE001 -- a measurement never breaks the marks
            import traceback
            traceback.print_exc()
            return False
        return True


    def _eye_wait_for_picture(self, task_id: str, minion_id: str):
        """Tell the shell the minion wants a look, and wait for the one picture it takes."""
        waiting = {"minion": minion_id, "picture": None, "ready": threading.Event()}
        with self._eye_lock:
            self._eye_waiting[task_id] = waiting
        self.tasks.update(task_id, look=True, result="")
        waiting["ready"].wait(EYE_PICTURE_WAIT)
        return waiting["picture"]


    def _stop_eye(self, minion_id: str | None = None) -> None:
        """Stop the eye's turns: this minion's (every seat of it), or all of them. The task says it was
        stopped, a wait for a picture ends, and the engine goes."""
        base = seat_of(minion_id)[0] if minion_id else None
        if not hasattr(self, "_eye_live"):
            return
        with self._eye_lock:
            live = [(tid, one) for tid, one in self._eye_live.items()
                    if base is None or seat_of(one["minion"])[0] == base]
        Hub._halt_eye(self, live)


    def eye_cancel(self, minion_id: str, task_id: str) -> bool:
        """The bubble cancelled this turn. Without this a turn cancelled on the screen went on here,
        its engine writing an answer nobody would read. Only THIS turn stops, not
        the minion's other work the way /api/stop does. A turn still waiting for the minion's worker is
        marked cancelled under the lock `_eye_turn` checks before it starts, so it never does. Another
        minion's turn, or one already over, is left alone (False)."""
        if not isinstance(task_id, str) or not task_id:
            return False
        base = seat_of(minion_id)[0]
        with self._eye_lock:
            one = getattr(self, "_eye_live", {}).get(task_id)
            if one is not None and seat_of(one["minion"])[0] != base:
                return False
            if one is None:
                task = self.tasks.get(task_id)
                if not task or seat_of(task.get("minion") or "")[0] != base or task.get("state") != "queued":
                    return False
                self.tasks.update(task_id, state="cancelled", detail=i18n.t("server.hub.task.stopped-by-user"))
                return True
        Hub._halt_eye(self, [(task_id, one)], whole_talk=False)
        return True


    def _halt_eye(self, live: list, whole_talk: bool = True) -> set[str]:
        """Halt these live eye turns: cancelled, a wait for a picture ended, the engine put down.

        `whole_talk` silences everything the conversation is saying (a stop, an ending); without it
        only these turns' own voices (a cancel: an old cancel must not cut a newer answer).
        Returns the session ids whose engine was NOT seen to stop: their files are not forgotten
        while it may still be writing them."""
        with self._eye_lock:
            waiting = [getattr(self, "_eye_waiting", {}).get(tid) for tid, _ in live]
        Hub._eye_hush(self, [one.get("talk") for _, one in live],
                      None if whole_talk else {tid for tid, _ in live})
        unstopped: set[str] = set()
        for (task_id, one), wait in zip(live, waiting):
            one["cancel"].set()
            self.tasks.update(task_id, state="cancelled", look=False,
                              detail=i18n.t("server.hub.task.stopped-by-user"))
            if wait:
                wait["ready"].set()
            if not Hub._eye_stop_session(one["session"]):
                unstopped.add(str(getattr(one["session"], "session_id", "") or ""))
        unstopped.discard("")
        return unstopped


    @staticmethod
    def _eye_stop_session(session) -> bool:
        """Put an eye engine down; True only when it is seen gone. A stop that raises is not a stop.
        A process warmed for words not yet said goes too: stop() leaves it."""
        try:
            cool = getattr(session, "cool", None)
            if callable(cool):
                cool()
            return session.stop() is not False      # an engine with no answer to give (a test's) counts
        except Exception:                           # noqa: BLE001 -- said on the error log, never raised
            import traceback
            traceback.print_exc()
            return False


    def _eye_write_down(self, minion_id: str, talk_id: str, text: str, answer: str, looked: bool) -> None:
        """Their words and the answer, into the eye conversation (eye_talks.py) -- never into the
        minion's chat. The picture is not written: the line says a picture went, nothing more."""
        try:
            owner = seat_of(minion_id)[0]
            now = time.time()
            entries = [{"id": uuid.uuid4().hex, "who": "you", "text": text, "at": now,
                        **({"looked": True} if looked else {})},
                       {"id": uuid.uuid4().hex, "who": owner, "text": answer, "at": now}]
            self.eye_talks.add(owner, talk_id, entries)
            self.publish("eye-talk", minion=owner, talk=talk_id)
        except Exception as why:                    # noqa: BLE001 -- the answer is already theirs
            print(f"[eye] {minion_id}: writing it down: {why}", flush=True)


    def _eye_session(self, minion, convo: dict | None = None) -> MinionSession:
        """The eye conversation's engine session: resumed when it has one, new otherwise -- never the
        minion's own, so a question to the eye does not carry the minion's whole chat."""
        convo = convo or {}
        session = MinionSession(minion, session_id=convo.get("session") or None)
        session.started = bool(convo.get("session") and convo.get("started"))
        return session


    def _eye_minion(self, minion, level: str = ""):
        """A conversation's own effort choice; never changes its owner's panel conversation."""
        word = level if level in EYE_LEVELS else EYE_LEVEL
        driver = drivers.get(getattr(minion, "driver", "")).name
        effort = EYE_LEVELS[word]
        offered = getattr(self, "_levels", None)
        if offered is not None and effort not in offered(driver, getattr(minion, "model", "")):
            return minion, "own"
        one = copy.copy(minion)
        one.efforts = {**(getattr(minion, "efforts", None) or {}), driver: effort}
        return one, word


    def _eye_note(self, minion_id: str) -> str:
        """The eye's own note: the rules, the language and the date -- and none of the chat's lines
        (suggestions, question cards, reshaping, progress, replies): the eye has nowhere to show them.
        The same on every turn of a conversation, LOOK's words included, so its engine stays one process."""
        lines = [constitution.text(), LANGUAGE_NOTE, TODAY_LINE.format(day=today.spoken()), eye.EYE_NOTE,
                 eye.EAR_NOTE, eye.LOOK_NOTE, eye.MARK_NOTE]
        minion = seat_minion(self, minion_id)
        if minion and minion.note:
            lines.append(minion.note)
        return "\n".join(line for line in lines if line)


    def _eye_done(self, session, talk_id: str | None = None, keep: bool = False) -> None:
        """The turn is over. An answered one keeps its engine up for the conversation's next question
        (the bridge ends it after IDLE_SECONDS on its own); a stopped or broken one's engine goes.
        What the engine kept of the pictures stays until the conversation ends (`_eye_end`)."""
        if keep and talk_id:
            with self._eye_lock:
                self._eye_sessions[talk_id] = session
            return
        try:
            session.stop()
        except Exception:                           # noqa: BLE001 -- never a turn
            import traceback
            traceback.print_exc()
        if talk_id:
            Hub._eye_rewarm(self, session, talk_id)


    def eye_warm(self, minion_id: str, level: str = "") -> bool:
        """The bubble is open: the engine for its next new conversation starts now, while the user says their question.
        Measured (eye-turns.jsonl): a cold first question had its engine ready at 4.1 s and
        its first words at 5.7; a warm one at 0.2 and 0.7-1.7. One spare per minion, at the level the
        bubble shows; the first question of a conversation with no engine session takes it (_eye_turn).
        Only the process starts -- nothing reaches the model until the user asks -- and an unused one ends on
        the bridge's idle clock. False when nothing was started."""
        try:
            minion = seat_minion(self, minion_id)
            if (minion is None or not eye.sees(self._driver_of(minion_id)) or self._spent(minion_id)
                    or self._setup_refusal(minion_id)):
                return False
            eye_one, _ = Hub._eye_minion(self, minion, level)
            with self._eye_lock:
                spares = self.__dict__.setdefault("_eye_spares", {})
                spare = spares.get(minion_id)
                if spare is None:
                    spare = spares[minion_id] = self._eye_session(minion, {})
                spare.minion = eye_one              # another level: the bridge starts it again for it
            return Hub._eye_start_engine(self, spare, minion_id)
        except Exception:                           # noqa: BLE001 -- warming is never a turn
            import traceback
            traceback.print_exc()
            return False


    def _eye_rewarm(self, session, talk_id: str) -> None:
        """A turn that was stopped took its engine with it, and the next question was cold again
        (3.3 s to ready after each one the user talked over). Its conversation's engine starts
        again now, for that question -- not for a conversation that has ended."""
        try:
            minion = getattr(session, "minion", None)
            minion_id = str(getattr(minion, "id", "") or "")
            if not minion_id:
                return
            # One look under the lock: the spare used to be taken under a second one, and
            # a conversation closed between the two got a spare nobody would ask for.
            with self._eye_lock:
                convo = self.eye_talks.get(seat_of(minion_id)[0], talk_id) or {}
                if not convo or convo.get("closed") or talk_id in self._eye_sessions:
                    return
                if convo.get("session"):
                    fresh = self._eye_sessions[talk_id] = self._eye_session(minion, convo)
                else:                               # no engine session yet: the spare is its engine
                    spares = self.__dict__.setdefault("_eye_spares", {})
                    fresh = spares.get(minion_id) or spares.setdefault(minion_id, self._eye_session(minion, {}))
            Hub._eye_start_engine(self, fresh, minion_id)
        except Exception:                           # noqa: BLE001 -- warming is never a turn
            import traceback
            traceback.print_exc()


    def _eye_drop_spares(self, engine: str) -> None:
        """An install lets go of the engines the eye warmed on it: one started before
        would answer the next question on the old version. The bubble warms again when it opens."""
        try:
            with self._eye_lock:
                spares = self.__dict__.setdefault("_eye_spares", {})
                going = []
                for minion_id, spare in list(spares.items()):
                    try:
                        on_it = self._driver_of(minion_id) == engine
                    except ValueError:              # an unknown driver: nothing of this engine
                        on_it = False
                    if on_it:
                        spare.eye_gone = True
                        going.append(spares.pop(minion_id))
            for spare in going:
                Hub._eye_stop_session(spare)
        except Exception:                           # noqa: BLE001 -- the install goes on
            import traceback
            traceback.print_exc()


    def _eye_start_engine(self, session, minion_id: str) -> bool:
        """Start the engine of an eye session, the way its first question will run it (the eye's note,
        no extra tools) -- not while that engine installs.

        The start runs outside the eye lock, so what happens meanwhile is looked at after it:
        an install waits for it (the lease is held through the start, not only checked
        before), and an engine let go while it started -- the bubble closed, its conversation ended
        -- is put down here, since the stop that let it go ran before there was a process to stop."""
        engine = self._driver_of(minion_id)
        with self._engine_held(engine) as held:
            if not held:
                return False
            with self._eye_lock:
                if getattr(session, "eye_gone", False):
                    return False
            session.warm(self._eye_note(minion_id), [])
        with self._eye_lock:
            gone = getattr(session, "eye_gone", False)
        if gone:
            Hub._eye_stop_session(session)
            return False
        return True


    def eye_open(self, minion_id: str) -> dict | None:
        """The eye conversation the bubble comes back to, or None."""
        convo = self.eye_talks.open_one(seat_of(minion_id)[0])
        return self.eye_talks.view(convo) if convo else None


    def eye_new(self, minion_id: str) -> dict:
        """A new eye conversation (the bubble's icon). The
        open one is closed, and what the engine kept of it goes."""
        convo, closed = self.eye_talks.start(seat_of(minion_id)[0], self._driver_of(minion_id))
        self._eye_end(closed)
        self.publish("eye-talk", minion=seat_of(minion_id)[0], talk=convo["id"])
        return self.eye_talks.view(convo)


    def eye_close(self, minion_id: str, talk: str | None = None) -> None:
        """The user closed the bubble: the conversation ends, the next question starts a new one."""
        closed = self.eye_talks.close(seat_of(minion_id)[0], talk)
        self._eye_end(closed)
        with self._eye_lock:                        # the bubble is gone: so is the engine warmed for it
            spare = self.__dict__.setdefault("_eye_spares", {}).pop(minion_id, None)
            if spare is not None:
                spare.eye_gone = True               # a start still on its way puts it down (_eye_start_engine)
        if spare is not None:
            Hub._eye_stop_session(spare)
        if closed:
            self.publish("eye-talk", minion=seat_of(minion_id)[0], talk=closed[0]["id"])


    def _eye_end(self, closed: list[dict]) -> None:
        """Conversations that ended: a question still being answered in one is stopped, the engines
        go, and only then what the engines kept (never beside a turn still writing to the same
        session). Every session id is forgotten -- the conversation's, and
        a running turn's, which the conversation does not name yet on its first question."""
        ids = {convo.get("id") for convo in closed}
        with self._eye_lock:
            live = [(tid, one) for tid, one in getattr(self, "_eye_live", {}).items() if one.get("talk") in ids]
            kept = [self._eye_sessions.pop(convo.get("id"), None) for convo in closed]
            for session in kept:                    # a rewarm still starting it puts it down (_eye_start_engine)
                if session is not None:
                    session.eye_gone = True
            for talk in ids:                        # has nothing to say again in an ended one
                getattr(self, "_eye_said", {}).pop(talk, None)
                self.__dict__.get("_eye_voice_talks", set()).discard(talk)
        held = Hub._halt_eye(self, live)
        Hub._eye_hush(self, ids)                    # an answer already whole may still be being said
        for session in kept:
            if session is not None and not Hub._eye_stop_session(session):
                held.add(str(getattr(session, "session_id", "") or ""))
        held.discard("")
        also = [getattr(one["session"], "session_id", "") for _, one in live]
        also += [getattr(session, "session_id", "") for session in kept if session is not None]
        self._eye_forget(closed, also, held)
        scrub = getattr(getattr(self, "tasks", None), "scrub_talks", None)
        if scrub is not None:                       # the journal's copy of the words
            try:
                scrub(ids)
            except Exception:                       # noqa: BLE001 -- an ending never raises
                import traceback
                traceback.print_exc()


    def _eye_forget(self, closed: list[dict], also: list[str] | tuple = (), held=()) -> None:
        """Remove what the engines kept, and look again (eye.forget_checked). What would not go is
        said on the error log -- a count, never a path -- and tried again at the next ending.

        `held`: sessions whose engine was not seen to stop. Nothing of theirs is removed now -- a
        live engine could write it back after the look said -- they wait in the pending
        list, which is on disk, for the next ending or the next start."""
        if settings.section("eye", {}).get("keep_pictures") is True:
            return
        pending = getattr(self, "_eye_unforgotten", None)
        held = {str(h) for h in held if h}
        ids = [str(convo.get("session") or "") for convo in closed] + [str(i) for i in also if i]
        ids += sorted(pending or ())
        for sid in dict.fromkeys(i for i in ids if i):
            if sid in held:
                if pending is not None:
                    pending.add(sid)
                print("[eye] an engine was not seen to stop; its copies wait for the next ending",
                      file=sys.stderr, flush=True)
                continue
            left = eye.forget_checked(sid)
            if pending is not None:
                (pending.add if left else pending.discard)(sid)
            if left:
                print(f"[eye] {len(left)} of a closed conversation's engine copies would not go; "
                      "tried again at the next ending", file=sys.stderr, flush=True)
        if pending is not None:
            Hub._eye_pending_save(self, pending)


    def _eye_pending_load(self) -> set[str]:
        """The sessions still to forget from before a restart: ids only, nothing they said."""
        try:
            raw = json.loads((self.eye_talks.root / Hub.EYE_PENDING).read_text(encoding="utf-8"))
            return {str(i) for i in raw if isinstance(i, str) and i}
        except (OSError, ValueError, TypeError, AttributeError):
            return set()


    def _eye_pending_save(self, pending: set[str]) -> None:
        try:
            path = self.eye_talks.root / Hub.EYE_PENDING
            if not pending:
                path.unlink(missing_ok=True)
                return
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(sorted(pending)), encoding="utf-8")
            os.replace(tmp, path)
        except (OSError, AttributeError):           # the list stays in memory; the next ending tries again
            import traceback
            traceback.print_exc()


    EYE_PENDING = "unforgotten.json"

    def _admit(self, minion_id: str, text: str, wait: float, request_id):
        """The words, into the run that is going or as the next turn."""
        # The same request again (the page sending once more after a dropped line) is the task it
        # already made -- while that task runs too. It used to go on as guidance for its own run, so
        # the minion did the same words twice (a test that counted the engine's calls saw 2
        # whenever the second turn started before it looked; under load, half the time).
        made = self.tasks.by_request(minion_id, request_id) if request_id else None
        if made is not None:
            if made.get("prompt") != text:
                raise ValueError("Request id already belongs to another message")
            return made
        run = self.runs.of(minion_id)
        if run is not None and run.state == runs.RUNNING:
            return self.add_guidance(minion_id, run, text, request_id)
        if run is not None and run.state == runs.WAITING_FOR_USER:
            self.runs.finish(minion_id, run.id, runs.COMPLETED)
            self.tasks.update(run.id, state="continued", detail=i18n.t("server.hub.task.continued-with-answer"))
        task, created = self.tasks.create(minion_id, text, request_id)
        if created:
            threading.Thread(target=self._tracked_turn, args=(task, text, wait),
                             name=f"turn-{minion_id}", daemon=True).start()
        return task

    def _spent(self, minion_id: str) -> dict | None:
        """The window that stops this minion's engine now, as {window, resets_at}, or None."""
        engine = self._driver_of(minion_id)
        block = allowance.blocked(self.limits, time.time()) if engine == "claude" else None
        # What the engine itself answered when asked (plan_usage), for Codex the only source.
        return block or plan_usage.spent(getattr(self, "plan", {}).get(engine), time.time())

    def add_guidance(self, minion_id: str, run, text: str, request_id=None) -> dict:
        """Extra words for a run that is already going: into the turn itself when the engine has a
        line open to it, otherwise written down and queued for after it. Never interrupting."""
        # Straight in (measured: it is heard mid-work):
        # the minion takes them at its next step, or answers them right after its last one, in the
        # same run. Nothing waits, so there is nothing to take back -- the line is not queued.
        session = getattr(self, "sessions", {}).get(minion_id)
        steer = getattr(session, "steer", None)
        if callable(steer) and steer(text):
            entry = self.note_down(minion_id, "you", text, steered=True, run_id=run.id)
            self.publish("said", minion=minion_id, **entry)      # the entry carries the run
            return self.tasks.get(run.id)
        # The run is still winding down, but its task is already over -- a permission answered while
        # the turn that asked for it was ending (decide() marks the task "continued",
        # then asks). Guidance for a finished task is refused, and nothing started after it, so the
        # panel sat on "thinking" forever. The words start the next turn instead, which waits for
        # this one to let go of the minion.
        held = self.tasks.get(run.id) or {}
        if held.get("state") not in {"queued", "running", "waiting_user"}:
            task, created = self.tasks.create(minion_id, text, request_id)
            if created:
                threading.Thread(target=self._tracked_turn, args=(task, text, 45),
                                 name=f"turn-{minion_id}", daemon=True).start()
            return task
        guide = self.tasks.guide(run.id, minion_id, text, request_id or uuid.uuid4().hex)
        # Which guidance the line is, so the user can take it back while it waits.
        entry = self.note_down(minion_id, "you", text, queued=True, guidance_id=guide["id"])
        self.publish("said", minion=minion_id, run_id=run.id, **entry)
        self.publish("queued", minion=minion_id, run_id=run.id, guidance_id=guide["id"],
                     count=sum(g["state"] == "pending" for g in (self.tasks.get(run.id) or {}).get("guidance", [])))
        return self.tasks.get(run.id)

    def answer(self, minion_id: str, question_id: str, answers: Any, reply: str,
               run_id: str | None = None) -> dict:
        """The user's answer to a question card. NOT a new task, and never refused because it is busy.

        THE BUG THIS FIXES: the panel routed an answer through the same door as
        a new message, so a minion that was still marked as working answered its own question with
        "someone is speaking" and the answer was dropped. An answer belongs to the run that asked;
        it is addressed by minion, run and question, so it cannot land anywhere else.
        """
        if not seat_known(self, minion_id):
            return {"ok": False, "error": i18n.t("server.hub.error.no-minion")}
        if not isinstance(reply, str) or not reply.strip():
            return {"ok": False, "error": i18n.t("server.hub.error.no-answer")}
        run = self.runs.by_id(run_id) if run_id else self.runs.of(minion_id)
        if run_id and (run is None or run.minion != minion_id):
            # The id named a run that is not this minion's. Refused rather than delivered to
            # whoever happens to be running -- that is the whole point of carrying ids.
            return {"ok": False, "error": i18n.t("server.hub.error.answer-not-this-minion")}
        recorded = self.answer_questions(minion_id, question_id, answers, reply)
        if not recorded.get("ok"):
            return recorded
        if run is not None and run.question and run.question != recorded["id"]:
            # An older card, answered late. It still belongs to this minion, so it is delivered as
            # their words -- but it does not unblock a run that is waiting on a different question.
            run = None
        text = reply.strip()
        if run is not None:
            waiting = [g["text"] for g in (self.tasks.get(run.id) or {}).get("guidance", [])
                       if g["state"] == "pending"]
            if waiting:
                # Anything the user sent while it was asking rides along with the answer, in order.
                text = text + "\n\n" + "\n\n".join(waiting)
                self._sent_guidance(minion_id, self.tasks.claim_guidance(
                    run.id, states={"waiting_user", "running", "completed"}))
            # The card is answered, so the run is no longer waiting on it. Left to ask() to move:
            # a run still marked RUNNING would take these words as guidance for a turn that has
            # already ended, and the answer would sit in a queue nobody drains.
            run.question = None
        task = self.ask(minion_id, text, request_id="answer-" + str(question_id)[:80])
        if run is not None and task and task["id"] != run.id:
            self.tasks.link_guidance(run.id, task["id"])
        return {"ok": True, "id": recorded["id"], "run_id": run.id if run else None,
                "task": task, "question_id": question_id}

    def _tracked_turn(self, task, text, wait):
        self._task_context.id = task["id"]
        try:
            self._turn(task["minion"], text, wait)
        except Exception as exc:
            self.publish("error", message=str(exc), minion=task["minion"])
        finally:
            held = self.tasks.get(task["id"])
            if held and held["state"] in {"queued", "running"}:
                self.tasks.update(task["id"], state="completed")
            self.publish("task", task=self.tasks.get(task["id"]))
            self._task_context.id = None
            # A turn just spent some of the allowance: read it again, at most once a minute.
            self.refresh_plan(self._driver_of(task["minion"]))
            carry = getattr(self, "carry", None)
            if carry:
                carry.turn_done(task["minion"], task["id"])
            held_now = self.tasks.get(task["id"])
            if held_now and held_now["state"] in {"cancelled", "failed", "interrupted"}:
                # A run that ended badly does not start another one by itself; the words that
                # were waiting for it are closed off instead of waiting for a turn that is gone.
                self._give_back(task["minion"], self.tasks.cancel_guidance(task["id"]))
            elif held_now:
                guides = self.tasks.claim_guidance(task["id"])
                self._sent_guidance(task["minion"], guides)
                if guides:
                    text = (i18n.t("server.hub.guidance.after-turn") + "\n"
                            + "\n\n".join(g["text"] for g in guides))
                    # Same minion and existing session, at the safe turn boundary.
                    # No concurrent writer or independently spawned model.
                    try:
                        child = self.ask(task["minion"], text, wait=45,
                                         request_id="guidance-" + task["id"])
                        self.tasks.link_guidance(task["id"], child["id"])
                    except Exception:
                        self.publish("note", message=i18n.t("server.hub.guidance-not-sent"), minion=task["minion"])

    def _turn(self, minion_id: str, text: str, wait: float = 0.0) -> None:
        worker = self.runs.worker(minion_id)
        if minion_id in self.__dict__.get("_compacting", ()):
            wait = max(wait, COMPACT_WAIT)     # the panel's own compaction, not the minion at work
        got =worker.acquire(timeout=wait) if wait > 0 else worker.acquire(blocking=False)
        if not got:
            # This minion, not the panel: everybody else goes on working.
            self.publish("error", message=i18n.t("server.hub.still-working", name=seat_minion(self, minion_id).name),
                         minion=minion_id)
            return
        voice = None                     # this turn's voice, once it has something to say
        run = None                       # this minion's run, once the journal allows it to start
        engine = None                    # the engine this turn holds, once it holds one
        began = time.time()              # what its skill programs made is newer than this
        last_said = None                 # the last line in the minion's words, for the result card
        minion = None
        try:
            refused = self._setup_refusal(minion_id)
            if refused:                      # the error marks the task failed (publish)
                self.publish("error", message=i18n.t(refused), minion=minion_id)
                return
            engine = self._use_engine(minion_id)
            if engine is False:
                return
            with self._task_control:
                task_id = getattr(self._task_context, "id", None)
                if task_id and self.tasks.get(task_id)["state"] == "cancelled":
                    return
                # The run's id IS the task's id, so the journal, the events and the registry all
                # say the same number and nothing has to be correlated afterwards.
                run = self.runs.start(minion_id, task_id or uuid.uuid4().hex)
                run.turn = self._take_turn(minion_id)
                if task_id:
                    self.tasks.update(task_id, state="running")
            minion = seat_minion(self, minion_id)
            session = self._fit(minion_id, self.session_for(minion_id))
            if seat_of(minion_id)[1]:
                # A seat's session keeps the copy it was opened with; this turn gets today's, so a
                # power taken from the minion since is gone here too.
                session.minion = minion
            # The reply to a question card is already on the card (answer_questions), so its line is
            # marked and the notebook leaves it out. It is still their message to the minion.
            pending = getattr(self, "_answering", {}).pop(minion_id, None)
            echo = {"answer_to": pending[0]} if pending and pending[1] == text.strip() else {}
            # Which run the line started, so while that run is going the user can take it back.
            entry = self.note_down(minion_id, "you", text, run_id=run.id, **echo)
            self.publish("said", minion=minion_id, **entry)
            # A new turn is not waiting on them: a question it asks sets `waiting` again. Without
            # this nothing cleared it after their answer, and the page sat on "waiting on you" for good.
            self.set_flags(minion_id, working=True, speaking=False, waiting=False)

            # The vault as it stands, before this minion is let near it -- after their line is on the
            # page and the panel says it is working (when a commit that hung for 20 s came first,
            # their answer showed nothing, no state and no ball, and then the turn died of it).
            #
            # A turn is the unit because a turn is the unit of work -- and
            # because individual writes are not visible from here at all: the
            # minion writes through its own tools in its own process. If
            # nothing has changed since the last turn this returns None and
            # the point from before that one is still the right one, which is
            # why the id is only replaced when there is a new one.
            try:
                made = history.mark(f"before {minion.name}")
                if made:
                    self._point = made
            except Exception as why:                    # noqa: BLE001 -- never a turn
                # No point for this turn rather than the last one: taking back to an older point
                # would take back more than this turn did. The turn itself goes on.
                self._point = ""
                print(f"[history] no restore point before {minion_id}: {why}", file=sys.stderr, flush=True)

            self._cancel.clear()
            self.pending = None
            said_doing = False           # one comment a turn, never twelve
            steps: dict[str, str] = {}   # the engine's id for a tool call -> its notebook line
            # The reply as it is being written, for the voice to start on
            # before the block is finished. Reset at every finished block.
            arriving, handed = "", 0
            wrote_at = 0.0               # when the notebook last got the words still arriving
            if run.turn:
                run.turn.mark("spawn")
            # `/name words` for one of this minion's skills: the user sees what the user typed, the engine gets
            # the skill's text with their words under it -- on every engine, locked or not.
            home = getattr(minion, "cwd", "")
            prompt = (skill_runtime.invocation(home, text) if home else None) or text
            # The track this conversation is in, with the message and not in the instructions
            # (track_skills.py); its skill file is made right first, so the line never names a missing one.
            convos = getattr(self, "convos", None)
            if convos is not None:
                try:
                    track_skills.sync(home, convos.tracks(minion_id))
                except Exception as why:          # noqa: BLE001 -- never a turn
                    print(f"[tracks] {minion_id}: {why}", flush=True)
                prompt = track_skills.turn_line(convos.track_of(minion_id)) + prompt
            # Its other open sessions, when it has any -- never in the notebook,
            # which keeps `text`.
            siblings = self._siblings_for(minion_id, session)
            if siblings:
                prompt = siblings + prompt
            # Words the user took back from a turn the user then stopped: the session still holds them (measured),
            # so the minion is told, once, not to act on them.
            taken = getattr(self, "_retracted", {}).pop(minion_id, None)
            if taken:
                prompt = RETRACTED.format(words="» · «".join(taken)) + prompt
            # The summary a compaction left for this conversation, once, into the first message of
            # the fresh session -- a message, so it stays in the session's own transcript (compact).
            if not getattr(session, "started", True):
                carried = self.convos.take_carried(minion_id)
                if carried:
                    prompt = CARRIED.format(summary=carried) + prompt
            try:
                for event in session.stream(
                        # Taken, not read: a "once" grant belongs to this turn and to no later one.
                        prompt, self._note_for(minion_id), self._grants.pop(minion_id, []),
                        cancel=run.cancel):
                    if run.cancel.is_set():
                        break
                    kind = event["kind"]
                    if kind == "ready":
                        # Process start and session resume are done here. The
                        # gap from spawn to this is the cost the plan suspects.
                        if run.turn:
                            run.turn.mark("ready")
                        # Only from a session that was not given a model: one
                        # that was is reporting our choice back to us, which
                        # says nothing about what the default is.
                        if event.get("model") and not minion.model:
                            self.cli_model = event["model"]
                        continue
                    if kind == "partial":
                        # Words while the minion is still writing them: the voice, and the
                        # notebook as one row written in place, instead of
                        # gathering everything and writing it at once.
                        # The finished block below replaces that row, so nothing is kept twice.
                        if run.turn and not arriving:
                            run.turn.mark("first_token")
                        arriving += event["text"]
                        now = time.monotonic()
                        if now - wrote_at >= WRITING_EVERY:
                            wrote_at = now
                            shown = self._for_screen(minion_id, _before_suggestion(arriving)).strip()
                            if shown:
                                self.publish("writing", minion=minion_id, run_id=run.id, text=shown)
                        if not (self.voice_on and self._on_screen(minion_id)):
                            continue
                        if voice is None:
                            voice = self._Voice(self, self._backend(minion), minion_id)
                        ready = self._speakable_pieces(self._for_screen(minion_id, _before_suggestion(arriving)),
                                                       voice.backend, complete=False)
                        for piece in ready[handed:]:
                            voice.add(piece)
                        handed = max(handed, len(ready))
                        continue
                    if kind == "text":
                        if run.turn:
                            run.turn.mark("first_text")
                        # Its remember/forget lines first: anywhere in the block, and never shown.
                        body, kept = profile_memory.split(event["text"])
                        if kept:
                            self._keep_profile(minion_id, kept)
                        body, questions = split_questions(body)
                        body, refine = split_refinements(body)
                        body, drawn = charts.split_charts(body)
                        body, suggestion = split_suggestion(body)
                        body = self._for_screen(minion_id, body)
                        suggestion = fit_suggestion(suggestion, minion.name) if suggestion else ""
                        if suggestion:
                            self.publish("suggest", minion=minion_id, text=suggestion)
                        if not body.strip() and not drawn:
                            # The block was the suggestion line (or the question) alone.
                            if questions:
                                self._note_question(minion_id, run, questions)
                            arriving, handed = "", 0
                            continue
                        # Its reshaping options ride on its own line, so they are there when the
                        # conversation reopens.
                        # Signed with the minion's own id, from any seat: the line names
                        # who said it, and it stays readable after the seat is shut.
                        # The charts it drew for this answer (charts.split_charts) ride on it the same way.
                        entry = self.note_down(minion_id, seat_of(minion_id)[0], body,
                                               **({"refine": refine} if refine else {}),
                                               **({"charts": drawn} if drawn else {}))
                        # For the result card only -- never a reason for the turn to fail.
                        last_said = entry.get("id") if isinstance(entry, dict) else None
                        self.publish("said", minion=minion_id, **entry)
                        # The question comes after the words that lead to it, next to the box the user
                        # answers in.
                        if questions:
                            self._note_question(minion_id, run, questions)
                        # Written down before it is spoken, on purpose: the
                        # voice is the part that can fail, and when it did the user
                        # lost the second half of an answer with no record of
                        # what it had been.
                        if voice is not None:
                            # Already being said, or about to be: the rest of
                            # this block, cut from the whole text, so nothing
                            # is said twice and nothing is left out.
                            whole = self._speakable_pieces(body, voice.backend, complete=True)
                            for piece in whole[handed:]:
                                voice.add(piece)
                        else:
                            self._deliver(body, minion, minion_id)
                        arriving, handed = "", 0
                    elif kind == "tool":
                        # What to draw with the step (a diff, a written file, a task list), kept
                        # with it so the notebook shows the same thing when the conversation reopens.
                        shown = {"view": event["view"]} if event.get("view") else {}
                        entry = self.note_down(minion_id, "tool", event["detail"] or "",
                                               tool=event["tool"], **shown)
                        if event.get("use"):
                            # Its result arrives as its own event; this is how it finds its line.
                            steps[event["use"]] = (entry["id"], event["tool"])
                        self.publish("activity", tool=event["tool"],
                                     detail=event["detail"], id=entry["id"], minion=minion_id, **shown)
                        # Say what it is doing -- but only once, and only if the user
                        # has actually been waiting. Measured over 74 turns:
                        # 84% used no tool at all, and one used twelve. Rare
                        # enough that saying it means something; frequent
                        # enough, when it happens, that saying it every time
                        # would be a minion talking over its own answer.
                        # Never over the answer itself, which can be playing
                        # now while the minion goes on to use a tool.
                        speaking = voice is not None and voice.thread is not None and not voice.stopped
                        if (self.voice_on and not said_doing and not speaking
                                and self._on_screen(minion_id)
                                and time.time() - self._waiting_since > fillers.NARRATE_AFTER):
                            said_doing = fillers.narrate(minion_id, event["tool"])
                    elif kind == "tool_result":
                        # What the step gave back, on the step's own line. Kept with it, so the page shows the
                        # same thing when the conversation reopens; a result with no step of ours is dropped.
                        note, tool = steps.pop(event.get("use"), (None, ""))
                        if note:
                            # A command's output and a page's text are the work; a read file's text is
                            # their file, already on disk -- no second copy of it in the conversation.
                            out = event.get("out") or "" if tool in self.WORK_OUTPUT else ""
                            done = {"out": out, "ok": bool(event.get("ok", True))}
                            self.convos.update_note(minion_id, note, done)
                            self.publish("tool-result", id=note, minion=minion_id, **done)
                    elif kind == "activity":
                        self.publish("activity", detail=event["detail"], minion=minion_id)
                    elif kind == "permission":
                        # No interactive prompt exists in headless mode, so the
                        # refusal is caught here and turned into a question the
                        # panel can actually ask. Not for what the code wall refuses: a card there
                        # would offer a click that cannot, and must not, open it.
                        if not code_wall.grant_allowed(seat_of(minion_id)[0], event["tool"], event.get("message", "")):
                            self.publish("note", message=i18n.t("server.wall.refused"), minion=minion_id)
                        else:
                            self.pending = {"minion": minion_id, "tool": event["tool"],
                                            "message": event["message"], "detail": event.get("detail", ""), "text": text,
                                            "run_id": run.id, "task_id": run.id}
                            self.publish("permission", **self.pending)
                    elif kind == "limit":
                        # Claude's own allowance, straight from the session --
                        # the panel shows it beside the voice's, because they
                        # are the two things that can stop a conversation.
                        self.account = {k: v for k, v in event.items() if k != "kind"}
                        window = event.get("window") or "session"
                        was = (self.limits.get(window) or {}).get("status")
                        if window not in self.limits:
                            print(f"claude limit fields ({window}): "
                                  f"{event.get('fields')}", flush=True)
                        self.limits[window] = self.account
                        self.publish("limit", **self.account)
                        # Running out is not said here any more: the usage ring turns red, and a
                        # message the user sends is kept for later. `was` stays read
                        # for the fields print above.
                    elif kind == "usage":
                        self.spend(event, minion_id, session.session_id)
            except BridgeError as exc:
                # Killing a CLI can raise its ordinary process error. The
                # explicit stop remains cancellation, not a terminal failure.
                if not run.cancel.is_set():
                    # Cut off by the allowance, not broken: the page offers to carry it on,
                    # and that card is all it shows -- not the engine's "You've hit your session
                    # limit" above it as well.
                    carry = getattr(self, "carry", None)
                    if carry and carry_on.said_limit(exc):
                        carry.stalled(minion_id, run.id, (self._spent(minion_id) or {}).get("resets_at"))
                    else:
                        self.publish("error", message=str(exc), minion=minion_id)
            else:
                self._remember(minion_id, session.session_id)
        finally:
            # Optional bookkeeping must never hold this minion's worker.
            try:
                # The model has finished generating and thinking. If voice is still playing,
                # the minion is now only speaking, not working.
                if run is None or not run.question:
                    self.set_flags(minion_id, working=False)
                try:
                    # The turn is over when its voice is: the rest of the
                    # answer may still be playing after the minion finished.
                    if voice is not None:
                        voice.finish()
                    if run is not None and run.turn:
                        run.turn.note(voice=self.voice_on,
                                      backend=self._voice_backend or tts_engine.options()["backend"])
                        run.turn.close()
                finally:
                    if run is not None:
                        run.turn = None
                        try:
                            self._told_about_writes(minion_id)
                            told_about_made(self, minion_id, minion, began, last_said)
                        finally:
                            self._end_run(run, minion_id)
                            # The meter: how big this conversation is after the turn.
                            try:
                                self.publish("context", minion=minion_id,
                                             **self.context_size(minion_id))
                            except Exception:          # noqa: BLE001 -- a number, never a turn
                                pass
            finally:
                if engine:
                    self._done_with_engine(engine)
                worker.release()
                # The files it held in this turn: another seat stopped on one goes on now.
                release_files(self, minion_id)
                try:
                    self._fit_after(minion_id, run)
                except Exception as why:                # noqa: BLE001 -- never a turn
                    print(f"[compact] {minion_id}: after the turn: {why}", flush=True)
                try:
                    self._close_if_asked(minion_id)     # a seat the user shut while this turn ran
                except Exception as why:                # noqa: BLE001 -- never a turn
                    print(f"[seat] {minion_id}: shutting it after the turn: {why}", flush=True)

    def _told_about_writes(self, minion_id: str) -> None:
        """Say what this turn wrote, so the panel can offer to take it back.

        Silent when nothing changed, which is most turns: a question answered
        out loud touches no file, and a chip that appears every time is a chip
        nobody reads."""
        point = getattr(self, "_point", "")
        if not point:
            return
        try:
            changed = history.changed_since(point)
        except Exception as why:                  # noqa: BLE001 -- never a turn
            print(f"[history] could not read the changes: {why}", flush=True)
            return
        if not changed:
            return
        self.publish("wrote", point=point, minion=minion_id,
                     files=[row["path"] for row in changed[:40]],
                     count=len(changed))

    def _silence(self) -> None:
        """A meter left at the last peak looks like a voice that never stopped."""
        self.publish("level", value=0.0)

    def _deliver(self, text: str, minion, minion_id: str) -> None:
        """Say one block out loud, starting as early as possible.

        Sending the whole reply to be synthesized meant waiting for all of it:
        194 characters measured 12.3 seconds before the first word came out.
        So the reply is cut into pieces and the next one is synthesized while
        the current one plays. Only the first wait is real (~2.5-3 s), and
        because synthesis runs faster than speech, nothing after it has to wait.

        A voice that fails costs nothing -- the words are already on screen.
        """
        if not self._on_screen(minion_id):
            # The user is with another minion. The words are in the notebook already;
            # no voice, and no pause held on the worker for reading time.
            return
        if not self.voice_on:
            # Without audio the reply still needs a moment to be read, and the
            # speaking state is what tells you the minion is mid-answer.
            self.set_state(SPEAKING, minion_id)
            time.sleep(min(4.0, 0.4 + len(text) / 45))
            # The turn may go on after this block; the end of it sets idle.
            self.set_state(THINKING, minion_id)
            return

        spoken = to_speech(text, max_chars=tts_engine.options()["max_chars"])
        if not looks_speakable(spoken):
            return
        backend = self._backend(minion)
        # How the reply is cut belongs to the voice that has to say it: the
        # first piece must play for at least as long as the second takes to
        # make, and "as long as the second takes" is a different number for
        # every service.
        pieces = into_chunks(spoken, **tts_engine.chunking_for(backend))
        if not pieces:
            return
        voice = self._Voice(self, backend, minion_id)
        for piece in pieces:
            voice.add(piece)
        voice.finish()

    @staticmethod
    def _speakable_pieces(raw: str, backend, *, complete: bool) -> list[str]:
        """The pieces _deliver would cut from `raw`, for a reply still arriving.

        Only what can no longer change comes back. `raw` is cut at its last
        sentence end or line break -- a half sentence is not something to say
        yet -- and the last piece of what is left is held back too, because
        the next sentence may still be joined onto it. So a piece handed out
        here is the same piece the whole reply would have produced; the voice
        just gets it earlier (measured 3-4 s earlier on Sonnet, 8-9 s
        on Opus, for a four-sentence answer)."""
        if not complete:
            cut = max(raw.rfind("\n"), *(raw.rfind(f"{end} ") for end in SENTENCE_END))
            if cut <= 0:
                return []
            raw = raw[:cut + 1]
        spoken = to_speech(raw, max_chars=tts_engine.options()["max_chars"])
        if not looks_speakable(spoken):
            return []
        pieces = into_chunks(spoken, **tts_engine.chunking_for(backend))
        return pieces if complete else pieces[:-1]

    class _Voice:
        """One reply's voice: pieces go in as they are known, and come out
        spoken in order, two synthesized ahead of the one playing.

        Two in flight, not one: a piece longer than the one currently playing
        is not ready when its turn comes, and the voice stops mid-thought
        (measured: a 3.3 s hole after the opening sentence). Two covers that,
        because generation runs faster than speech -- it only ever fell behind
        on the jump in length, not on the average.

        Its own thread, so the turn can keep reading the reply while the start
        of it is being said. Once stopped -- interrupted, or the user moved to
        another minion -- it stays stopped for the rest of the turn, which is
        what the one-block-at-a-time voice did too."""

        def __init__(self, hub: "Hub", backend, minion_id: str) -> None:
            self.hub, self.backend, self.minion_id = hub, backend, minion_id
            self.pieces: "queue.Queue[str | None]" = queue.Queue()
            self.given = 0                  # pieces handed in, for the turn log
            self.chars = 0
            self.first_chars = 0
            self.stopped = False
            # The eye's voice speaks wherever the user is looking: the eye is over their other programs, not on
            # the page, so is not a reason for it to stop.
            self.anywhere = False
            self.task: str | None = None    # the eye's answer this voice says (eye-voice-over)
            self.talk: str | None = None    # its eye conversation
            # A live conversation's answer: the user may talk over it (barge.py). The pieces said
            # lately, to tell their words from the voice's own coming back through the microphone.
            self.live = False
            self.lately: list[str] = []
            self.guard = None
            # Paused by: held until the user says what next (Hub._eye_barge), or EYE_PAUSE_MOST.
            self.paused = False
            self.pause_timer: threading.Timer | None = None
            self.thread: threading.Thread | None = None

        def _speaking(self, on: bool) -> None:
            """The minion's `speaking` flag -- and for the eye's voice, a word to the eye as well: its
            ball moves with the voice only while it is its own voice speaking. The loudness itself is the panel's `level`, which the eye reads meanwhile."""
            self.hub.set_flags(self.minion_id, speaking=on)
            if self.anywhere:
                self.hub.publish("eye-voice", minion=seat_of(self.minion_id)[0],
                                 talk=self.talk, task=self.task, speaking=on)

        def allowed(self) -> bool:
            """The switch this voice answers to: the eye's own for an eye conversation the user spoke in
            (Hub._eye_may_speak), the page's for everything else."""
            if self.anywhere:
                return Hub._eye_may_speak(self.hub, self.talk)
            return bool(self.hub.voice_on)

        def add(self, piece: str) -> None:
            if self.stopped or not self.allowed():
                return
            if self.thread is None:
                # A turn's own answer wins over a reply being read back.
                if self.hub._reading:
                    self.hub._read_cancel.set()
                    player.stop()
                self.hub._voice_for = self.minion_id
                self.started = time.perf_counter()
                self.thread = threading.Thread(target=self._run, name=f"voice-{self.minion_id}",
                                               daemon=True)
                self.thread.start()
            self.given += 1
            self.chars += len(piece)
            self.first_chars = self.first_chars or len(piece)
            self.pieces.put(piece)

        def end(self) -> None:
            """No more pieces -- and do not wait for them to be said (the eye's answer is already on
            screen; the turn does not hold the minion while the voice finishes)."""
            if self.thread is not None:
                self.pieces.put(None)

        def finish(self) -> None:
            """No more pieces. Returns when the last one has been said."""
            if self.thread is None:
                return
            self.pieces.put(None)
            self.thread.join()
            hub = self.hub
            turn = hub.turn_of(self.minion_id)
            if turn:
                # How many characters the voice was asked for, so a month of
                # ordinary use is arithmetic rather than a guess.
                turn.note(first_chunk_chars=self.first_chars, pieces=self.given,
                          spoken_chars=self.chars)

        def _run(self) -> None:
            hub = self.hub
            inflight: list[tuple[str, Any]] = []
            ended = False
            # What this answer has said, for "say it again": the pieces as they were heard,
            # and which of them to say again, in order, before anything new.
            said: list[tuple[str, Any]] = []
            again: deque[int] = deque()
            # Where the time between two sentences goes:
            # per piece, the quiet before it and how much of that was waiting for the voice to be made.
            # Numbers only, for the eye's voice; written when it ends (_note_gaps).
            gaps: list[tuple[float, float]] = []
            sound: list[dict] = []          # per piece said: is the clip or the playing odd?
            last_end: float | None = None
            with ThreadPoolExecutor(max_workers=2, thread_name_prefix="tts") as pool:
                try:
                    while True:
                        while not ended and len(inflight) < 2:
                            try:
                                piece = self.pieces.get(block=not inflight and not again)
                            except queue.Empty:
                                break
                            if piece is None:
                                ended = True
                            else:
                                inflight.append((piece, pool.submit(hub._synthesize, self.backend,
                                                                     piece, self.minion_id)))
                        if not inflight and not again:
                            break
                        # The switch is asked before every sentence, not only when the turn began: turned off
                        # while the minion was still writing, the sentences already on their way played.
                        if hub._cancel.is_set() or self.stopped or not self.allowed() \
                                or not (self.anywhere or hub._on_screen(self.minion_id)):
                            break
                        made = 0.0
                        if again:
                            at = again.popleft()
                            piece, speech = said[at]
                        else:
                            piece, future = inflight.pop(0)
                            waiting = time.perf_counter()
                            speech = future.result()
                            made = time.perf_counter() - waiting
                            if speech is None:
                                break
                            said.append((piece, speech))
                            at = len(said) - 1
                        turn = hub.turn_of(self.minion_id)
                        if turn and "first_synth_ms" not in turn.facts:
                            # Which voice and which model actually said it: when the voice
                            # changes mid-conversation, the log has to show whether the
                            # model changed or the panel fell back.
                            turn.note(
                                first_synth_ms=round(
                                    (time.perf_counter() - self.started) * 1000),
                                spoke_with=speech.backend,
                                voice_model=getattr(
                                    tts_engine.get_backend(speech.backend), "model", ""),
                                voice_name=speech.voice)
                        # The charge keeps running until sound actually starts: a
                        # ring that says "speaking" over silence is a lie.
                        # `speaking` is added to what the minion is doing, not put in place of it:
                        # it goes on working while this sentence plays.
                        self._speaking(True)
                        self.lately = [*self.lately[-1:], piece]
                        if self.anywhere and self.live:
                            Hub._eye_guard_on(hub, self)
                        # Marked before play() rather than after: the number that
                        # matters is when the silence ends, not when the sentence
                        # does. play() blocks for the length of the audio.
                        if turn:
                            turn.mark("first_audio")
                        # And the panel puts this sentence, and only this one, on
                        # its line, so a long answer does not arrive all at
                        # once and fill the window while the voice is still on
                        # its first sentence. Published here rather than around
                        # play() because play() blocks: after it returns, the
                        # words are already said.
                        hub.publish("caption", text=piece)
                        now = time.perf_counter()
                        if self.anywhere and last_end is not None:
                            gaps.append((round(now - last_end, 3), round(made, 3)))
                        # Which voice is on the speaker, so a hush cuts only its own. Named
                        # before `stopped` is looked at again: a hush between the two sees one or the other.
                        hub._voice_now = self
                        if self.stopped:
                            break
                        played = player.play(speech.pcm, speech.rate, on_level=hub._level, owner=self)
                        last_end = time.perf_counter()
                        if self.anywhere:
                            sound.append(Hub._piece_sound(piece, speech, player.last_late))
                        back = player.took_back()
                        if back:
                            #: "again" is this sentence again -- or the one before with it, when the user spoke as
                            # this one had only begun -- or, on "all", everything said so far.
                            first = 0 if back == "all" else (
                                at - 1 if at > 0 and played < REPEAT_PREVIOUS_S else at)
                            again.clear()
                            again.extend(range(first, len(said)))
                            continue
                        if played + 0.05 < speech.seconds:   # interrupted mid-sentence
                            hub._cancel.set()
                            break
                        # Said everything it had: the speaking part stops, and
                        # whether the minion is still working is the run's business, not the
                        # voice's -- so only `speaking` is put down here.
                        if not inflight and not ended and self.pieces.empty():
                            self._speaking(False)
                finally:
                    self.stopped = True
                    if getattr(hub, "_voice_now", None) is self:
                        hub._voice_now = None
                    Hub._eye_pause_timer(hub, self, None)
                    Hub._eye_guard_off(hub, self)
                    if gaps or sound:
                        Hub._note_gaps(hub, gaps, sound)
                    hub._voice_for = None
                    hub._silence()
                    # The voice is done, cut short or not. The turn goes on if it goes on.
                    self._speaking(False)
                    if self.anywhere:           # the eye's microphone may open again
                        hub.publish("eye-voice-over", minion=seat_of(self.minion_id)[0], task=self.task)
                    for _, future in inflight:
                        future.cancel()
                    # Whatever was queued behind a stop is dropped, not said.
                    while not ended:
                        try:
                            ended = self.pieces.get_nowait() is None
                        except queue.Empty:
                            break

    def _on_screen(self, minion_id: str) -> bool:
        return self.watching is None or self.watching == minion_id

    def watch(self, minion_id: str) -> dict:
        """The page moved to this minion. A voice belonging to another one stops."""
        if not seat_known(self, minion_id):
            raise ValueError(i18n.t("server.hub.error.no-minion"))
        self.watching = minion_id
        if self._voice_for and self._voice_for != minion_id:
            player.stop()          # the loop in _deliver sees it is off screen and ends
        if self._reading and self._reading != minion_id:
            self._read_cancel.set()
            player.stop()
        return {"ok": True, "minion": minion_id}

    def read_aloud(self, minion_id: str, entry_id: str) -> dict:
        """Say one reply from the notebook, on request: the one the user was away for."""
        if not seat_known(self, minion_id):
            raise ValueError(i18n.t("server.hub.error.no-minion"))
        entry = next((e for e in self.page(minion_id)
                      if e.get("id") == entry_id and e.get("who") == seat_of(minion_id)[0]), None)
        if entry is None:
            raise ValueError(i18n.t("server.hub.error.reply-not-found"))
        if self._voice_for:
            raise ValueError(i18n.t("server.hub.error.someone-speaking"))
        # Asking to hear this one is choosing it. The page says so too (/api/watch), but
        # on a request of its own that can land after this one -- and _read stops off screen.
        self.watching = minion_id
        if self._reading:
            self._read_cancel.set()
            player.stop()
        threading.Thread(target=self._read, args=(entry["text"], minion_id, entry_id),
                         name=f"read-{minion_id}", daemon=True).start()
        return {"ok": True}

    def _read(self, text: str, minion_id: str, entry_id: str = "") -> None:
        # One reader at a time: the one it replaces was told to stop above.
        with self._read_lock:
            self._read_cancel.clear()
            if not self._voice_for:
                self._cancel.clear()        # an old interrupt must not silence a new request
            minion = seat_minion(self, minion_id)
            self._reading = minion_id
            self.publish("reading", minion=minion_id, id=entry_id, on=True)
            try:
                spoken = to_speech(text, max_chars=tts_engine.options()["max_chars"])
                if not minion or not looks_speakable(spoken):
                    return
                backend = self._backend(minion)
                for piece in into_chunks(spoken, **tts_engine.chunking_for(backend)):
                    if self._read_cancel.is_set() or self._voice_for or not self._on_screen(minion_id):
                        break
                    speech = self._synthesize(backend, piece, minion_id)
                    if speech is None or self._read_cancel.is_set() or self._voice_for:
                        break
                    self.publish("caption", text=piece, minion=minion_id)
                    played = player.play(speech.pcm, speech.rate, on_level=self._level)
                    if played + 0.05 < speech.seconds:
                        break
            finally:
                self._reading = False
                self._silence()
                self.publish("reading", minion=minion_id, id=entry_id, on=False)

    def _note_for(self, minion_id: str) -> str | None:
        """What to tell the minion about this turn before it answers.

        The panel's own line about being heard rather than read, plus whatever
        the minion carries of its own. Both are about the shape of the answer,
        never about what the minion knows -- that lives in its card."""
        # The date, first. A minion asked to build a plan was writing weeks
        # that had already gone, because nothing in a turn ever said what day
        # it is -- the CLI gets a prompt and this note and neither carried
        # one. It is checked against an outside server once per run, because
        # this machine's clock has been wrong twice and both times the wrong
        # dates ended up written down.
        lines = context_manifest.Layers()
        # The product's constitution (constitution.py) ahead of all of it: the
        # general rules, the same on every turn. Not again into a WATCHED Codex session that has
        # started -- there the note rides ahead of their words and stays in the conversation, so a
        # second copy would be paid for on every turn after it.
        session = getattr(self, "sessions", {}).get(minion_id)
        watched = session is not None and session.started and \
            getattr(session, "_broker_mode", None) == brokered_codex.MODE
        rules = None if watched else constitution.text()
        if rules:
            lines.add("constitution", rules)
        lines.add("language", LANGUAGE_NOTE)
        lines.add("today", TODAY_LINE.format(day=today.spoken()))
        if self.voice_on:
            lines.add("spoken", SPOKEN_BREVITY)
        minion = seat_minion(self, minion_id)
        lines.add("suggest", SUGGEST_NOTE.format(name=getattr(minion, "name", "") or minion_id))
        lines.add("ask", ASK_NOTE)
        lines.add("refine", REFINE_NOTE)
        lines.add("progress", PROGRESS_NOTE)
        lines.add("reply", REPLY_NOTE)
        if minion and minion.note:
            lines.add("minion_note", minion.note)
        # Charts on its board (charts.py): how to ask the program for one, to an agent that can write
        # the request; and the program's numbers fresh beside the request before the turn, for it to quote.
        if minion:
            # A picture or file the user pasted with a message (uploads.NOTE_ATTACHED).
            lines.add("attached", uploads.NOTE_ATTACHED)
            writes = bool({"Write", "Edit"} & set(getattr(minion, "allowed_tools", None) or []))
            lines.add("charts", charts.NOTE_ALWAYS + " " + charts.NOTE_CHAT if writes else charts.NOTE_CANNOT)
            try:
                if charts.numbers_for_agent(getattr(minion, "cwd", "") or ""):
                    lines.add("chart-numbers", charts.NOTE)
            except OSError:
                import traceback
                traceback.print_exc()
        # The program's guide for its own pages (guide.py): written into its folder, named here,
        # read when the user asks how to do something or before it touches a page's data. Never a turn lost to it.
        if minion:
            try:
                where = getattr(minion, "cwd", "") or ""
                told = guide.note(where, guide.pages(minion))
            except Exception as why:              # noqa: BLE001 -- never a turn
                print(f"[guide] {minion_id}: {why}", flush=True)
                told = None
            if told:
                lines.add("guide", told)
        # What it keeps of the user (profile_memory): how to keep it, and what is kept --
        # the same in every track, and only changed when the profile is.
        lines.add("profile", profile_memory.note(minion_id))
        tracks = track_skills.index(self.convos.tracks(minion_id)) if getattr(self, "convos", None) else None
        if tracks:
            lines.add("tracks", tracks)
        # Its card over the cap: a line asking it to trim its own (card_cap). Never
        # a turn lost to it -- anything going wrong here is the same as a card under the cap.
        if minion:
            try:
                trim = card_cap.note(card_cap.find(minion.cwd, minion.card or None),
                                     allowed_tools=minion.allowed_tools,
                                     locked=bool(broker_policy.server_for(minion.id)))
            except Exception as why:              # noqa: BLE001 -- never a turn
                print(f"[card-cap] {minion_id}: {why}", flush=True)
                trim = None
            if trim:
                lines.add("card_cap", trim)
        # What went into this turn, layer by layer (the context inspector): sizes
        # and fingerprints only, never the words -- written beside the turn's tokens by _log_usage.
        self._note_layers = {**getattr(self, "_note_layers", {}), minion_id: lines.manifest()}
        return chr(10).join(lines) or None

    def _partial(self, text: str) -> None:
        """Words while the user is still saying them.

        Only ever called for a minion listened to by a streaming service. Our
        own model has nothing to say until the clip is finished, which is the
        whole difference the user was asking about."""
        self.publish("saying", text=text)

    def _mic(self, value: float) -> None:
        """How loud *the user* is, while the user is talking.

        Deliberately a separate channel from `level`, which is how loud the
        minion is. They are two different voices and two different things on
        screen: their voice moves the sphere, the minion's moves the range.
        Sharing one number was the first attempt and it meant the sphere
        answered its own voice."""
        self.publish("mic", value=round(value, 3))

    def _level(self, value: float) -> None:
        """Push the loudness of the voice to the panel.

        Every second block, which is about twenty updates a second: enough for
        motion that reads as sound, few enough that the event stream stays a
        trickle. The mountains move on this number.
        """
        self._level_tick += 1
        if self._level_tick % 2:
            return
        self.publish("level", value=round(value, 3))

    @property
    def voice_backend(self) -> str:
        return self._voice_backend or tts_engine.options()["backend"]

    def set_backend(self, name: str, *, remember: bool = False) -> bool:
        """Switch voices. `remember` writes the choice to voice.json, so a
        choice you made stays made -- while an automatic switch away from a
        dead service does not quietly become your setting."""
        if name not in tts_engine.BACKENDS:
            return False
        self._voice_backend = name
        if remember:
            # A choice the user made is not something to undo behind their back.
            self._auto_switched = False
            tts_engine.remember_backend(name)
        self.publish("backend", name=name)
        return True

    def spend(self, event: dict, minion_id: str = "", session_id: str = "") -> None:
        """Add one turn's tokens to the running total.

        The CLI's field names are its own and they move between versions, so
        each one is looked for under the names it has used rather than assumed:
        a total that silently reads zero is worse than no total, because it
        looks like an answer.
        """
        usage = event.get("usage") or {}

        def count(*names: str) -> int:
            for name in names:
                value = usage.get(name)
                if isinstance(value, (int, float)):
                    return int(value)
            return 0

        read = count("cache_read_input_tokens", "cacheReadInputTokens")
        write = count("cache_creation_input_tokens", "cacheCreationInputTokens")
        turn = {"input": count("input_tokens", "inputTokens"),
                "output": count("output_tokens", "outputTokens"),
                "cache_read": read, "cache_write": write}
        self.spent["turns"] += 1
        for key, amount in turn.items():
            self.spent[key] += amount
        self.spent["cache"] += read + write
        cost = event.get("cost")
        if isinstance(cost, (int, float)):
            self.spent["cost"] += float(cost)
        # Written down once per run so a change in the CLI's shape is visible
        # in the log instead of showing up as a number that stopped moving.
        if self.spent["turns"] == 1:
            print(f"claude usage fields: {event.get('fields')}", flush=True)
        self._log_usage(minion_id, session_id, turn, cost)

    def _log_usage(self, minion_id: str, session_id: str, turn: dict, cost: Any) -> None:
        """One line per turn in logs/usage.jsonl -- numbers only, never words.

        Asked for the user felt the panel spent too much and the running
        total could not say where. A turn that writes most of its context to
        the cache again is a turn whose cache broke, and only a line per turn
        shows which one it was. Off by default (the product records nothing it
        does not need); on in their own settings.json under usage.log."""
        if not settings.section("usage", {"log": False}).get("log"):
            return
        line = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "minion": minion_id,
                "session": session_id, **turn,
                "cost": round(cost, 4) if isinstance(cost, (int, float)) else None,
                # The turn's note, layer by layer (context_manifest): which layer grew or changed when a
                # turn wrote its cache again. Sizes and fingerprints, no words.
                "note": getattr(self, "_note_layers", {}).get(minion_id)}
        try:
            USAGE_LOG.parent.mkdir(exist_ok=True)
            with USAGE_LOG.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(line, ensure_ascii=False) + "\n")
        except OSError as exc:
            print(f"usage log: {exc}", flush=True)

    def quota(self) -> dict:
        from tts import budget
        return {"backend": self.voice_backend, "voice": self.voice_on,
                "account": self.account, "spent": self.spent,
                "cli_model": self.cli_model, "limits": self.limits, "plan": self.plan,
                "google": budget.usage(),
                # Whether this voice is the one the user chose or the one the panel
                # fell back to, and why. A picker that quietly points at a
                # voice nobody chose is worse than one that says so.
                "auto_switched": self._auto_switched,
                "switch_reason": getattr(self, "_switch_reason", ""),
                **tts_engine.usage()}

    def _backend(self, minion):
        """The voice for this piece — and the way back to the good one.

        The fallback used to be one-way: a few seconds over the per-minute cap
        condemned the rest of the conversation to the standby, until the user
        noticed and switched back by hand. An allowance
        that refills every minute should be re-checked every minute, so a
        switch the program made for itself is undone by the program.
        """
        # Was the switch ours, and has it been long enough to try the good
        # voice again? The old check asked whether the *standby* had room,
        # which answers the wrong question entirely: a fallback should end when
        # the primary might be healthy, not when the substitute is comfortable.
        # A cool-down works for any reason a backend failed -- a spent minute,
        # an outage, a package that was missing and has since been installed.
        if self._auto_switched and time.time() - self._switched_at > RETRY_PRIMARY_AFTER:
            self._auto_switched = False
            self._voice_backend = None       # back to whatever the config says
            primary = tts_engine.options()["backend"]
            self.publish("note", message=i18n.t("server.hub.voice.retry-main"))
            self.publish("backend", name=primary)

        backend = tts_engine.get_backend(self._voice_backend)
        # Every minion sounds like itself: its own voice on either backend, and
        # its own tone instruction, which is what separates two minions that
        # happen to share a voice name.
        if backend.name == "gemini":
            backend.voice = minion.voice
            if minion.style:
                backend.opts = {**backend.opts, "style": minion.style}
        elif backend.name == "google" and minion.google_voice:
            backend.voice = minion.google_voice
            backend.german_voice = minion.german_voice
            backend.german_rate = minion.german_rate
        return backend

    @staticmethod
    def _speech_key(backend, piece: str) -> tuple:
        """Everything that shapes the sound: the service, the voice, the model, the delivery note."""
        opts = getattr(backend, "opts", None) or {}
        return (getattr(backend, "name", type(backend).__name__), getattr(backend, "voice", None),
                getattr(backend, "model", None), opts.get("style") if isinstance(opts, dict) else None, piece)

    def _spoken_get(self, key: tuple):
        with self._spoken_lock:
            speech = self._spoken.get(key)
            if speech is not None:
                self._spoken.move_to_end(key)
            return speech

    def _spoken_put(self, key: tuple, speech) -> None:
        size = int(getattr(getattr(speech, "pcm", None), "nbytes", 0) or 0)
        if not size or size > SPOKEN_CACHE_BYTES:
            return
        with self._spoken_lock:
            old = self._spoken.pop(key, None)
            if old is not None:
                self._spoken_bytes -= int(old.pcm.nbytes)
            self._spoken[key] = speech
            self._spoken_bytes += size
            while self._spoken_bytes > SPOKEN_CACHE_BYTES and self._spoken:
                _, dropped = self._spoken.popitem(last=False)
                self._spoken_bytes -= int(dropped.pcm.nbytes)

    def _synthesize(self, backend, piece: str, minion_id: str = ""):
        """One piece's audio. Both roads to the speaker come through here -- a reply's voice and
         a read-back -- and every clip is made with its pauses shortened (tts.engine.tightened)
        before it is kept, so a replay is the same clip."""
        if self._cancel.is_set():
            return None
        key = self._speech_key(backend, piece)
        kept = self._spoken_get(key)
        if kept is not None:
            return kept                   # heard before, in this voice: no request, nothing spent
        try:
            speech = tts_engine.tightened(backend.synthesize(piece))
            self._spoken_put(key, speech)
            self.publish("quota", **self.quota())
            return speech
        except budget.BudgetExhausted as spent:
            # The free allowance for the month is gone. Not a failure: switch
            # to a voice that costs nothing and say so once.
            return self._standby(backend, piece, str(spent), minion_id)
        except tts_engine.QuotaReached as wall:
            # A short wait is worth taking in place: a two second pause inside
            # a spoken answer is a breath, and it keeps the good voice.
            if wall.retry_after and wall.retry_after <= 6:
                time.sleep(wall.retry_after + 0.2)
                try:
                    speech = tts_engine.tightened(backend.synthesize(piece))
                    self._spoken_put(key, speech)
                    return speech
                except tts_engine.TTSError:
                    pass
                except tts_engine.QuotaReached:
                    pass
            return self._standby(backend, piece,
                                 i18n.t("server.hub.voice.rate-limit", seconds=f"{wall.retry_after:.0f}"),
                                 minion_id)
        except tts_engine.TTSError as exc:
            return self._standby(backend, piece, str(exc), minion_id)

    def _standby(self, backend, piece: str, why: str = "", minion_id: str = ""):
        """Hand this piece to the other voice and stay there for the session.
        Switching once beats failing every remaining sentence the same way."""
        standby = tts_engine.standby_for(backend)
        if not standby or self._voice_backend == standby:
            self.publish("note", message=i18n.t("server.hub.voice.failed", why=why))
            return None
        self.set_backend(standby)
        self._auto_switched = True
        self._switched_at = time.time()
        self._switch_reason = why
        # On the turn as well as on screen. The note is one line that the
        # reply overwrites a second later, which is why the user missed it and
        # spent an evening wondering which model the user was hearing.
        turn = self.turn_of(minion_id) if minion_id else None
        if turn:
            turn.note(fell_back_from=getattr(backend, "name", ""),
                      fell_back_why=str(why)[:200])
        self.publish("note", message=i18n.t("server.hub.voice.fell-back", why=why))
        try:
            return tts_engine.tightened(tts_engine.get_backend(standby).synthesize(piece))
        except (tts_engine.TTSError, tts_engine.QuotaReached) as second:
            self.publish("note", message=i18n.t("server.hub.voice.failed", why=second))
            return None

    # ---- each subscription's usage (plan_usage.py) ----------

    #: A read is a process started; after a turn, no more often than this.
    PLAN_EVERY_TURN = 60
    #: And on its own, this often, so the meter is right when the user looks at it between turns.
    PLAN_EVERY = 300
    #: A read that got no answer is tried again this soon, this many times in a row -- the first
    #: Codex read after boot failed and the meter said "—" for five minutes.
    PLAN_RETRY = 30
    PLAN_RETRIES = 3

    def _plan_reader(self, engine: str):
        """The read for an engine, or None when it is not on this machine."""
        try:
            if engine == "claude":
                from drivers import claude_code
                worker = claude_code._worker()
                # A device setting, off in the product (plan_usage.USAGE_BLIND says why).
                saved = bool(settings.section("plan_usage").get("meter_on_saved_login"))
                return lambda: plan_usage.read_claude(worker, without_key=saved)
            if engine == "codex":
                from drivers import codex
                found = codex.find()
                return (lambda: plan_usage.read_codex(found)) if found else None
        except Exception:                          # noqa: BLE001 -- not installed is not an error
            return None
        return None

    #: Both, always -- not only the engines a minion runs on today. With every minion on Claude, Codex's allowance went unread, and switching a
    #: minion to it meant switching blind. An engine not on this machine is skipped by _plan_reader.
    PLAN_ENGINES = ("claude", "codex")

    def refresh_plan(self, engine: str | None = None, every: float | None = None) -> None:
        """Read the usage of `engine` (or of both engines) in the background."""
        engines = [engine] if engine else list(self.PLAN_ENGINES)
        wait = self.PLAN_EVERY_TURN if every is None else every
        for name in engines:
            if name not in ("claude", "codex"):
                continue
            with self._plan_lock:
                if time.time() - self._plan_read.get(name, 0) < wait:
                    continue
                self._plan_read[name] = time.time()
            threading.Thread(target=self._read_plan, args=(name,), name=f"plan-{name}", daemon=True).start()

    def _note_question(self, minion_id: str, run, questions) -> None:
        # A line of the conversation, so it is there when the user comes back to it.
        asked = self.note_down(minion_id, "ask", "", questions=questions)
        # The run waits on THIS card. The id rides with the event, and an answer
        # that comes back carrying it cannot land on another run.
        run.question = asked["id"]
        self.publish("said", minion=minion_id, run_id=run.id, question_id=asked["id"], **asked)
        self.set_flags(minion_id, waiting=True)

    def account_changed(self, engine: str) -> None:
        """A login or logout on the Accounts page (accounts.Accounts, on_change). Two things held the
        old account until the panel closed: the meter kept its last good read -- a read
        that fails after a logout never replaced it, and the next one was up to five minutes away --
        and each minion's engine that stays up kept the login it started with. Now: the old numbers go
        at once, the new ones are read at once, and every session on that engine starts a new one."""
        with self._plan_lock:
            self.plan.pop(engine, None)
            self._plan_read.pop(engine, None)
            self._plan_failed.pop(engine, None)
        self.publish("plan", plan=self.plan)
        self.refresh_plan(engine, every=0)
        for session in list(self.sessions.values()):
            if getattr(session.driver, "name", "") == engine:
                try:
                    session.account_changed()
                except Exception as why:           # noqa: BLE001 -- one session never stops the others
                    print(f"[accounts] {engine}: {type(why).__name__}", flush=True)

    def _read_plan(self, engine: str) -> None:
        reader = self._plan_reader(engine)
        if reader is None:
            return
        try:
            with self._engine_held(engine) as held:
                if not held:
                    return
                view = reader()
        except Exception as why:                   # noqa: BLE001 -- a meter never takes a turn down
            print(f"[plan] {engine}: {type(why).__name__}", flush=True)
            view = None
        if not view:
            self._retry_plan(engine)
            return
        self._plan_failed.pop(engine, None)
        was = plan_usage.spent(self.plan.get(engine), time.time())
        locks = self.models_view()
        self.plan[engine] = view
        self.publish("plan", plan=self.plan)
        # Usage credits switched on (or off) opens (or shuts) Fable in the picker without a reload.
        if self.models_view() != locks:
            self.publish("models", models=self.models_view())
        # Running out is shown by the usage ring, not said -- see ask().

    def _retry_plan(self, engine: str) -> None:
        """No answer: ask again in PLAN_RETRY seconds, up to PLAN_RETRIES times in a row, then the
        usual five minutes -- an engine that stays down is not started every half minute."""
        with self._plan_lock:
            failed = self._plan_failed.get(engine, 0) + 1
            self._plan_failed[engine] = failed
        if failed > self.PLAN_RETRIES:
            return
        timer = threading.Timer(self.PLAN_RETRY, self.refresh_plan, args=(engine,),
                                kwargs={"every": self.PLAN_RETRY - 1})
        timer.daemon = True
        timer.start()

    def watch_plan(self) -> None:
        """Every few minutes, both engines. Started by run.py -- never on import, so a test that
        imports the hub starts no engine."""
        def loop():
            while True:
                self.refresh_plan(every=self.PLAN_EVERY - 5)
                time.sleep(self.PLAN_EVERY)
        threading.Thread(target=loop, name="plan-watch", daemon=True).start()

    # ---- each engine's models (model_list.py) -----------------

    #: A list changes when an engine ships a model, not by the minute.
    MODELS_EVERY = 6 * 3600
    #: Every model ever seen, with its retirement if it had one -- the program's note, not a setting.
    #: Kept after the engine drops a retired model from its list, which is exactly when the minions
    #: still on it have to be moved.
    #: None means the file beside hub.py; resolved when used, so the class body names nothing of the
    #: module (tests build the class on its own).
    MODELS_SEEN = None

    def _models_seen_path(self):
        return self.MODELS_SEEN or STATE / "models-seen.json"

    #: The last list each engine gave, whole -- so a restart opens on it instead of on the lists
    #: written by hand in ui/app.js. The engines take seconds to answer after boot; the page does
    #: not wait for them. Replaced by every fresh read. None means the file beside hub.py.
    MODELS_LAST = None

    def _models_last_path(self):
        return self.MODELS_LAST or STATE / "models-last.json"

    def _load_models_last(self) -> None:
        """The lists of the last run, for the seconds before the engines answer. An engine already
        read this run is not overwritten; a file that is missing or not ours gives nothing."""
        try:
            got = json.loads(self._models_last_path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(got, dict):
            return
        with self._models_lock:
            for engine, rows in got.items():
                if engine in self.PLAN_ENGINES and isinstance(rows, list) and engine not in self.model_lists:
                    self.model_lists[engine] = [r for r in rows if isinstance(r, dict) and isinstance(r.get("value"), str)]

    def _models_seen(self) -> dict:
        try:
            got = json.loads(self._models_seen_path().read_text(encoding="utf-8"))
            return got if isinstance(got, dict) else {}
        except (OSError, ValueError):
            return {}

    def refresh_models(self) -> None:
        """Ask both engines for their models, in the background."""
        for engine in self.PLAN_ENGINES:
            threading.Thread(target=self._read_models, args=(engine,), name=f"models-{engine}",
                             daemon=True).start()

    def _models_reader(self, engine: str):
        try:
            if engine == "claude":
                from drivers import claude_code
                worker = claude_code._worker()
                return lambda: model_list.read_claude(worker)
            if engine == "codex":
                from drivers import codex
                found = codex.find()
                return (lambda: model_list.read_codex(found)) if found else None
        except Exception:                          # noqa: BLE001 -- not installed is not an error
            return None
        return None

    def _read_models(self, engine: str) -> None:
        reader = self._models_reader(engine)
        if reader is None:
            return
        try:
            with self._engine_held(engine) as held:
                if not held:
                    return
                rows = reader()
        except Exception as why:                   # noqa: BLE001 -- a list never takes a turn down
            print(f"[models] {engine}: {type(why).__name__}", flush=True)
            return
        if not rows:
            return
        with self._models_lock:
            seen = self._models_seen()
            fresh = model_list.new_ones(seen, {engine: rows}).get(engine) or []
            known = dict(seen.get(engine) or {})
            for row in rows:
                known[row["value"]] = {k: row.get(k) for k in ("label", "upgrade", "retires_at")}
            seen[engine] = known
            try:
                self._models_seen_path().write_text(json.dumps(seen, ensure_ascii=False, indent=2),
                                                    encoding="utf-8")
            except OSError as why:
                print(f"[models] could not remember {engine}: {why}", flush=True)
            self.model_lists[engine] = rows
            try:
                self._models_last_path().write_text(json.dumps(self.model_lists, ensure_ascii=False, indent=2),
                                                    encoding="utf-8")
            except OSError as why:
                print(f"[models] could not keep the list of {engine}: {why}", flush=True)
        self.publish("models", models=self.models_view())
        name = i18n.t(f"server.engine.{engine}") if engine in ("claude", "codex") else engine
        for label in fresh:
            self.publish("note", message=i18n.t("server.hub.models.new", engine=name, model=label))
        self._retire(engine, [{"value": v, **r} for v, r in known.items()])

    def models_view(self) -> dict:
        """The lists as the picker gets them: each row with whether it is locked (model_list.locked)."""
        return model_list.with_locks(self.model_lists, getattr(self, "plan", {}))

    def _locked_model(self, driver: str, model: str) -> bool:
        for row in self.models_view().get(driver) or []:
            if model in (row["value"], row.get("resolved")) or model.startswith(row["value"] + "["):
                return bool(row.get("locked"))
        return False

    def _retire(self, engine: str, remembered: list[dict]) -> None:
        """Move every minion off a model the engine has retired, to the replacement it names, and say so once per minion."""
        for minion_id, minion in list(self.minions.items()):
            if self._driver_of(minion_id) != engine or not minion.model:
                continue
            upgrade = model_list.due(remembered, minion.model)
            if not upgrade or not model_choices.compatible(engine, upgrade):
                continue
            old = next((r.get("label") for r in remembered if r["value"] == minion.model), minion.model)
            new = next((r.get("label") for r in remembered if r["value"] == upgrade), upgrade)
            moved = self.set_model(minion_id, upgrade)
            if moved.get("ok"):
                self.publish("note", message=i18n.t("server.hub.models.moved", old=old, name=minion.name, new=new),
                             minion=minion_id)
            elif moved.get("card"):
                # The replacement was not tested for its card, so the minion stays -- said once per model.
                said = self.__dict__.setdefault("_card_retest_said", set())
                if (minion_id, minion.model) not in said:
                    said.add((minion_id, minion.model))
                    self.publish("note", message=i18n.t("server.card.retest", name=minion.name, old=old),
                                 minion=minion_id)

    # ---- a newer engine, on their press (engine_updates.py) -----
    # ---- or on its own, once the user said yes ------------------------

    #: A registry is asked every few hours; a release is not news by the minute.
    UPDATES_EVERY = 6 * 3600
    #: How often an offer that has waited long enough is looked at, when updates install on their own.
    AUTO_EVERY = 30 * 60
    #: When each offered version was first seen, kept across restarts so a restart does not restart the wait.
    UPDATES_SEEN = None

    def _updates_seen_path(self):
        return self.UPDATES_SEEN or STATE / "updates-seen.json"

    def _mark_seen(self, engine: str, version: str) -> float:
        """When this program first saw `version` of `engine` -- now, if it never had."""
        path = self._updates_seen_path()
        with self._settling:
            try:
                seen = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                seen = {}
            if not isinstance(seen, dict):
                seen = {}
            row = seen.get(engine)
            if isinstance(row, dict) and row.get("version") == version and isinstance(row.get("at"), (int, float)):
                return float(row["at"])
            seen[engine] = {"version": version, "at": time.time()}
            try:
                tmp = path.with_suffix(".tmp")
                tmp.write_text(json.dumps(seen), encoding="utf-8")
                tmp.replace(path)
            except OSError:
                pass                                # the wait restarts after a restart -- later, never sooner
            return seen[engine]["at"]

    def auto_updates(self) -> bool | None:
        """Their one answer: True installs on its own, False never, None not asked yet."""
        got = (settings.section("updates") or {}).get("auto")
        return got if isinstance(got, bool) else None

    def set_auto_updates(self, on: bool) -> dict:
        settings.remember("updates", "auto", bool(on))
        for offer in list(self.updates.values()):
            self.publish("update", **self.offer_view(offer))
        return {"ok": True, "auto": bool(on)}

    def offer_view(self, offer: dict) -> dict:
        """An offer as the page shows it: with their answer, and when it installs on its own."""
        return {**offer, "auto": self.auto_updates(),
                "due": offer.get("seen", time.time()) + engine_updates.AUTO_AFTER}

    def check_updates(self) -> None:
        """Ask the registries in the background; each newer version is offered once, as a notice."""
        def run(engine: str) -> None:
            found = engine_updates.offer(engine)
            if not found:
                return
            if (self.updates.get(engine) or {}).get("latest") == found["latest"]:
                return
            found["seen"] = self._mark_seen(engine, found["latest"])
            self.updates[engine] = found
            self.publish("update", **self.offer_view(found))
        for engine in self.PLAN_ENGINES:
            threading.Thread(target=run, args=(engine,), name=f"update-{engine}", daemon=True).start()

    def apply_update(self, engine: str, version: str) -> dict:
        """Install the version the user pressed for. Their press is the permission, and it
        covers that version only: one that is not the one offered is refused."""
        offered = self.updates.get(engine) or {}
        if not offered or offered.get("latest") != version:
            return {"ok": False, "error": i18n.t("server.hub.error.update-not-offered")}
        if self.runs.active():
            return {"ok": False, "error": i18n.t("server.hub.error.update-busy")}
        return self._start_install(engine, version, "press")

    def _start_install(self, engine: str, version: str, by: str) -> dict:
        """One engine's install, in the background: side by side with the other engine's, never twice
        at once for the same one. An engine that does not run after it is put back (install_or_back),
        and that version is not tried again on its own."""
        with self._engine_use:
            if engine in self._installing:
                return {"ok": False, "error": i18n.t("server.hub.error.update-downloading")}
            if self._engine_users.get(engine):
                return {"ok": False, "error": i18n.t("server.hub.error.update-busy")}
            self._installing.add(engine)      # from here no turn on this engine starts until it is over
        before = (self.updates.get(engine) or {}).get("installed", "")

        def step(stage: str, done: int = 0, total: int = 0) -> None:
            # The notice's bar: how much of the download is left, and what comes after.
            self.publish("update-progress", engine=engine, version=version, stage=stage, done=done, total=total)

        def run() -> None:
            try:
                out = engine_updates.install_or_back(engine, version, before, on_step=step)
            finally:
                with self._engine_use:
                    self._installing.discard(engine)
                    self._engine_use.notify_all()
            if out.get("ok"):
                self.updates.pop(engine, None)
            elif (self.updates.get(engine) or {}).get("latest") == version:
                self.updates[engine]["held"] = True
            # Read again whatever the outcome: a read skipped while it installed (_engine_held) is
            # made up here, and an engine put back may differ from the one read before.
            with self._settling:
                self.refresh_models()
                self.refresh_plan(engine, every=0)
            self.publish("update-done", engine=engine, version=version, by=by,
                         **{k: v for k, v in out.items() if k in ("ok", "error", "back", "stayed")})
        threading.Thread(target=run, name=f"install-{engine}", daemon=True).start()
        return {"ok": True, "engine": engine, "version": version}

    def _setup_refusal(self, minion_id: str) -> str | None:
        """The card's ceiling where the engine runs (step 3b, second half --): the setters
        hold every change made through the panel, and this holds what a turn actually starts with --
        a registry written by hand, an old setting, the Claude-only lock moving the engine on load.
        None to go on; otherwise the key that says why this minion does not start. Nothing is moved
        back on its own: a setup is their to choose among the tested ones, not the panel's to rewrite."""
        return None

    def _use_engine(self, minion_id: str):
        """A turn's lease on its engine: the engine's name, None for one that is never updated here,
        False when it could not be had. While the engine installs the turn waits -- said once, so theirs
        words are not lost and not refused -- for as long as an install may take."""
        try:
            engine = self._driver_of(minion_id)
        except ValueError:                    # an unknown driver: the turn itself says so
            return None
        if engine not in self.PLAN_ENGINES:
            return None
        with self._engine_use:
            if engine in self._installing:
                self.publish("note", message=i18n.t("server.hub.engine-updating",
                                                    name=seat_minion(self, minion_id).name), minion=minion_id)
                if not self._engine_use.wait_for(lambda: engine not in self._installing,
                                                 timeout=engine_updates.INSTALL_TIMEOUT * 2 + 60):
                    self.publish("error", message=i18n.t("server.hub.engine-still-updating"), minion=minion_id)
                    return False
            self._engine_users[engine] += 1
        return engine

    def _done_with_engine(self, engine: str) -> None:
        with self._engine_use:
            self._engine_users[engine] -= 1
            self._engine_use.notify_all()

    @contextlib.contextmanager
    def _engine_held(self, engine: str):
        """The same lease for a read in the background (plan, models): held if the engine is not being
        installed, skipped -- yields False -- if it is. Not waited for: the install reads both again
        when it is over (_start_install), so a skipped read loses nothing."""
        if engine not in self.PLAN_ENGINES:
            yield True
            return
        with self._engine_use:
            held = engine not in self._installing
            if held:
                self._engine_users[engine] += 1
        try:
            yield held
        finally:
            if held:
                self._done_with_engine(engine)

    def auto_step(self, now: float | None = None) -> list[str]:
        """The offers that have waited AUTO_AFTER, installed now -- only once the user said yes, and only when
        no minion is working. A version that was put back once waits for their press."""
        if self.auto_updates() is not True or self.runs.active():
            return []
        now = time.time() if now is None else now
        started = []
        for engine, offer in list(self.updates.items()):
            if offer.get("held") or now < offer.get("seen", now) + engine_updates.AUTO_AFTER:
                continue
            if self._start_install(engine, offer["latest"], "auto").get("ok"):
                started.append(engine)
        return started

    def watch_updates(self) -> None:
        """The registries every UPDATES_EVERY, the waiting offers every AUTO_EVERY. Started by run.py."""
        def loop():
            asked = 0.0
            while True:
                if time.time() - asked >= self.UPDATES_EVERY:
                    asked = time.time()
                    self.check_updates()
                self.auto_step()
                time.sleep(self.AUTO_EVERY)
        threading.Thread(target=loop, name="updates-watch", daemon=True).start()

    def watch_models(self) -> None:
        """At start and every few hours. Started by run.py, like watch_plan. Before the first read,
        the lists of the last run -- read here and not on import, so a test starts on nothing."""
        self._load_models_last()

        def loop():
            while True:
                self.refresh_models()
                time.sleep(self.MODELS_EVERY)
        threading.Thread(target=loop, name="models-watch", daemon=True).start()

    def interrupt(self) -> None:
        """Stop the voice now. Measured at 41-79 ms from here to silence."""
        self._cancel.set()
        self._read_cancel.set()
        player.stop()


hub = Hub()
# The family watch and Antigravity's deny rules start with the panel (go_live, from launch.main).
