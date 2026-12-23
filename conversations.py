"""A minion's conversations (phase 3 of the new layout).

One minion, one folder and one memory -- but more than one conversation, the
way a person opens a second Claude Code session on another subject. Each
conversation has its own engine (switching it carries the conversation's lines
into a fresh session there, since a session means nothing to the other tool --
), its own session id, a title, and its notebook -- which until now lived in memory only and was gone with every
restart.

Nothing here is ever deleted except by them, from the list. The size cap
compacts a conversation in place; it does not end it.

On disk: conversations/<minion>/<id>.json, and conversations/active.json for
which one each minion is in. Outside git.

TRACKS.. One agent, one memory -- and its conversations gathered under tracks (front end · back end ·
bug hunting), each with a line of its own that joins the agent's instructions while a conversation
in it is the one being talked to. A track is a heading and a line, never a wall: the memory stays
one, which was the whole point. conversations/tracks.json holds each minion's list; a conversation
names its track by id. Taking a track away leaves its conversations, without a track.
"""
from __future__ import annotations

import json
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Any

import i18n

TITLE_CHARS = 60
TRACK_NAME_CHARS = 40
TRACK_NOTE_CHARS = 400    # rides every turn of the track's conversations (hub._note_for)
TRACKS_LIMIT = 20
NOTE_LIMIT = 400          # per conversation, oldest dropped -- as the notebook always did
# What of a conversation's notebook rides to the other engine when the user switches. The
# newest lines, by characters: enough for the thread of it, small enough to stay one first message.
CARRY_CHARS = 12_000

# A seat: a minion and one of its conversations, so that two of them can
# work at once. The minion's own name is the seat of the conversation it is in (active.json) -- what
# there always was. Any other seat is `<minion>@<conversation id>`, bound to that one conversation
# for as long as it is open. Everything below takes either; files and the active list are always
# the minion's own.
SEAT = "@"


def seat_of(key: str) -> tuple[str, str | None]:
    """`alpha` -> ("alpha", None) · `alpha@3f2a...` -> ("alpha", "3f2a...")."""
    minion, _, cid = str(key or "").partition(SEAT)
    return minion, (cid or None)


def _lines_for_carrying(notes: list[dict], minion: str) -> str:
    """Their words and the minion's, newest kept, for another engine to carry on from. The panel's own
    lines (tools, notices, questions) stay behind: they are what happened around the talk, and the
    new engine did not do them."""
    said = []
    for entry in notes:
        text = str(entry.get("text") or "").strip()
        who = entry.get("who")
        if not text or who not in {"you", minion}:
            continue
        said.append(("User: " if who == "you" else "You: ") + text)
    out, size = [], 0
    for line in reversed(said):
        if size + len(line) > CARRY_CHARS:
            if not out:                                   # one line longer than the whole budget
                out.append("…" + line[-(CARRY_CHARS - 1):])
            out.append("[… earlier lines left out]")
            break
        out.append(line)
        size += len(line) + 2
    return "\n\n".join(reversed(out))


def _title(text: str) -> str:
    """Their first sentence, cut short (decision free, no model call)."""
    line = " ".join(str(text or "").split())
    return line if len(line) <= TITLE_CHARS else line[:TITLE_CHARS - 1].rstrip() + "…"


class Conversations:
    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self._lock = threading.RLock()
        self._cache: dict[tuple[str, str], dict] = {}

    # ---- files -------------------------------------------------------------

    def _path(self, minion: str, cid: str) -> Path:
        if not cid or any(c in cid for c in "/\\.") or not minion or any(c in minion for c in "/\\"):
            raise ValueError(i18n.t("server.conversations.error.no-such"))
        return self.root / minion / f"{cid}.json"

    def _write(self, path: Path, data: Any) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        os.replace(tmp, path)

    def _read(self, path: Path) -> Any:
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def _actives(self) -> dict:
        got = self._read(self.root / "active.json")
        return got if isinstance(got, dict) else {}

    def _set_active(self, minion: str, cid: str | None) -> None:
        held = self._actives()
        if cid:
            held[minion] = cid
        else:
            held.pop(minion, None)
        self._write(self.root / "active.json", held)

    def _all_tracks(self) -> dict:
        got = self._read(self.root / "tracks.json")
        return got if isinstance(got, dict) else {}

    def _save(self, convo: dict) -> None:
        convo["updated"] = time.time()
        self._write(self._path(convo["minion"], convo["id"]), convo)

    # ---- reading -----------------------------------------------------------

    def get(self, minion: str, cid: str) -> dict | None:
        with self._lock:
            key = (minion, cid)
            if key not in self._cache:
                got = self._read(self._path(minion, cid))
                if not isinstance(got, dict):
                    return None
                got.setdefault("notes", [])
                self._cache[key] = got
            return self._cache[key]

    def active(self, minion: str) -> dict | None:
        """The conversation this seat is in: the minion's current one, or the one a seat is bound to."""
        with self._lock:
            minion, bound = seat_of(minion)
            cid = bound or self._actives().get(minion)
            return self.get(minion, cid) if cid else None

    def _for_writing(self, key: str, driver: str) -> dict:
        """The seat's conversation, or a new one for the minion's own seat. A seat's conversation
        that is gone is not quietly replaced: its lines would land in one nobody opened."""
        convo = self.active(key)
        if convo is not None:
            return convo
        minion, bound = seat_of(key)
        if bound:
            raise ValueError(i18n.t("server.conversations.error.no-such"))
        return self.new(minion, driver)

    def listing(self, minion: str) -> list[dict]:
        """Newest first. Without the notes: the list only needs the headline."""
        with self._lock:
            minion = seat_of(minion)[0]
            folder = self.root / minion
            out = []
            active = self._actives().get(minion)
            for path in folder.glob("*.json") if folder.is_dir() else []:
                convo = self.get(minion, path.stem)
                if not convo:
                    continue
                # An empty one is only worth a row while the user is in it.
                if not convo["notes"] and not convo.get("session") and convo["id"] != active:
                    continue
                out.append({k: convo.get(k) for k in
                            ("id", "title", "driver", "created", "updated", "compactions", "kind",
                             "track")}
                           | {"active": convo["id"] == active, "lines": len(convo["notes"])})
            return sorted(out, key=lambda c: c.get("updated") or 0, reverse=True)

    # ---- tracks ------------------------------------------------------------

    def tracks(self, minion: str) -> list[dict]:
        """The minion's tracks, in the order the user made them."""
        with self._lock:
            got = self._all_tracks().get(seat_of(minion)[0])
            return [dict(t) for t in got if isinstance(t, dict) and t.get("id")] \
                if isinstance(got, list) else []

    def track(self, minion: str, tid: str | None) -> dict | None:
        return next((t for t in self.tracks(minion) if t["id"] == tid), None) if tid else None

    def _clean_track(self, name: Any, note: Any) -> tuple[str, str]:
        name = " ".join(str(name or "").split())
        note = " ".join(str(note or "").split())
        if not name:
            raise ValueError(i18n.t("server.conversations.error.track-name"))
        if len(name) > TRACK_NAME_CHARS or len(note) > TRACK_NOTE_CHARS:
            raise ValueError(i18n.t("server.conversations.error.track-long"))
        return name, note

    def _put_tracks(self, minion: str, tracks: list[dict]) -> None:
        held = self._all_tracks()
        if tracks:
            held[minion] = tracks
        else:
            held.pop(minion, None)
        self._write(self.root / "tracks.json", held)

    def add_track(self, minion: str, name: str, note: str = "") -> dict:
        with self._lock:
            minion = seat_of(minion)[0]
            name, note = self._clean_track(name, note)
            tracks = self.tracks(minion)
            if any(t.get("name", "").casefold() == name.casefold() for t in tracks):
                raise ValueError(i18n.t("server.conversations.error.track-twice"))
            if len(tracks) >= TRACKS_LIMIT:
                raise ValueError(i18n.t("server.conversations.error.track-many"))
            made = {"id": uuid.uuid4().hex[:8], "name": name, "note": note}
            self._put_tracks(minion, tracks + [made])
            return made

    def edit_track(self, minion: str, tid: str, name: str, note: str = "") -> dict:
        with self._lock:
            minion = seat_of(minion)[0]
            name, note = self._clean_track(name, note)
            tracks = self.tracks(minion)
            if any(t["id"] != tid and t.get("name", "").casefold() == name.casefold() for t in tracks):
                raise ValueError(i18n.t("server.conversations.error.track-twice"))
            for t in tracks:
                if t["id"] == tid:
                    t.update(name=name, note=note)
                    self._put_tracks(minion, tracks)
                    return t
            raise ValueError(i18n.t("server.conversations.error.no-track"))

    def remove_track(self, minion: str, tid: str) -> None:
        """The heading goes; its conversations stay, without a track -- never deleted with it."""
        with self._lock:
            minion = seat_of(minion)[0]
            tracks = self.tracks(minion)
            if not any(t["id"] == tid for t in tracks):
                raise ValueError(i18n.t("server.conversations.error.no-track"))
            self._put_tracks(minion, [t for t in tracks if t["id"] != tid])
            folder = self.root / minion
            for path in folder.glob("*.json") if folder.is_dir() else []:
                convo = self.get(minion, path.stem)
                if convo and convo.get("track") == tid:
                    convo.pop("track", None)
                    self._save(convo)

    def replace_tracks(self, minion, old_names, replacements):
        """Replace named headings together, keeping their conversations and custom tracks.

        Prepare the complete list before writing. Detach conversations before dropping
        the old headings, so an interrupted write can retry while the old heading exists.
        """
        with self._lock:
            minion = seat_of(minion)[0]
            current = self.tracks(minion)
            old = {t['id'] for t in current if t.get('name') in old_names}
            if not old:
                return False
            kept = [t for t in current if t['id'] not in old]
            names = {t.get('name', '').casefold() for t in kept}
            added = []
            for item in replacements:
                name, note = self._clean_track(item.get('name'), item.get('note'))
                aliases = {name.casefold()} | {s.casefold() for s in item.get('aliases', []) if isinstance(s, str)}
                if names & aliases:
                    continue
                names.update(aliases)
                added.append({'id': uuid.uuid4().hex[:8], 'name': name, 'note': note})
            if len(kept) + len(added) > TRACKS_LIMIT:
                raise ValueError(i18n.t('server.conversations.error.track-many'))
            first = next(i for i, t in enumerate(current) if t['id'] in old)
            insertion = sum(t['id'] not in old for t in current[:first])
            result = kept[:insertion] + added + kept[insertion:]
            folder = self.root / minion
            for path in folder.glob('*.json') if folder.is_dir() else []:
                convo = self.get(minion, path.stem)
                if convo and convo.get('track') in old:
                    convo.pop('track', None)
                    self._save(convo)
            self._put_tracks(minion, result)
            return True

    def set_track(self, minion: str, cid: str, tid: str | None) -> dict:
        """A conversation moved under another track, or out of every one (`tid` None)."""
        with self._lock:
            minion = seat_of(minion)[0]
            convo = self.get(minion, cid)
            if not convo:
                raise ValueError(i18n.t("server.conversations.error.no-such"))
            if tid and not self.track(minion, tid):
                raise ValueError(i18n.t("server.conversations.error.no-track"))
            if tid:
                convo["track"] = tid
            else:
                convo.pop("track", None)
            self._save(convo)
            return convo

    def track_of(self, key: str) -> dict | None:
        """The track of the conversation this seat is in, if it has one that still exists."""
        with self._lock:
            convo = self.active(key)
            return self.track(seat_of(key)[0], (convo or {}).get("track"))

    # ---- changing ----------------------------------------------------------

    def new(self, minion: str, driver: str, *, session: str | None = None,
            title: str = "", activate: bool = True, track: str | None = None) -> dict:
        """A fresh conversation. `activate=False` is one for a seat of its own: the minion's own
        seat stays in the one it was in. `track` puts it under one of the minion's tracks."""
        with self._lock:
            minion = seat_of(minion)[0]
            if track and not self.track(minion, track):
                raise ValueError(i18n.t("server.conversations.error.no-track"))
            now = time.time()
            convo = {"id": uuid.uuid4().hex[:12], "minion": minion, "driver": driver,
                     "session": session, "title": title, "created": now, "updated": now,
                     "compactions": 0, "notes": []}
            if track:
                convo["track"] = track
            self._cache[(minion, convo["id"])] = convo
            self._save(convo)
            if activate:
                self._set_active(minion, convo["id"])
            return convo

    def open(self, minion: str, cid: str) -> dict:
        with self._lock:
            minion = seat_of(minion)[0]
            convo = self.get(minion, cid)
            if not convo:
                raise ValueError(i18n.t("server.conversations.error.no-such"))
            self._set_active(minion, cid)
            return convo

    def add_note(self, minion: str, entry: dict, driver: str) -> dict:
        """One notebook line into the conversation the user is in, starting one if none."""
        with self._lock:
            convo = self._for_writing(minion, driver)
            convo["notes"].append(entry)
            if len(convo["notes"]) > NOTE_LIMIT:
                del convo["notes"][:-NOTE_LIMIT]
            if not convo.get("title") and entry.get("who") == "you":
                convo["title"] = _title(entry.get("text"))
            self._save(convo)
            return convo

    def update_note(self, minion: str, note_id: str, fields: dict) -> dict | None:
        """Change one line of the conversation the user is in (a question's answers). None if absent."""
        with self._lock:
            convo = self.active(minion)
            for entry in (convo or {}).get("notes", []):
                if entry.get("id") == note_id:
                    entry.update(fields)
                    self._save(convo)
                    return entry
            return None

    def remove_note(self, minion: str, note_id: str) -> dict | None:
        """Take one line out of the conversation the user is in -- a message the user took back before it was
        sent. The removed line, or None if it is not there."""
        with self._lock:
            convo = self.active(minion)
            notes = (convo or {}).get("notes", [])
            for at, entry in enumerate(notes):
                if entry.get("id") == note_id:
                    del notes[at]
                    self._save(convo)
                    return entry
            return None

    def set_session(self, minion: str, driver: str, session: str) -> None:
        with self._lock:
            convo = self._for_writing(minion, driver)
            if convo.get("session") == session and convo.get("driver") == driver:
                return
            convo["driver"], convo["session"] = driver, session
            self._save(convo)

    def set_driver(self, minion: str, driver: str) -> dict | None:
        """The engine changed. An empty conversation just takes it. One that has started goes with
        it too (): same row, same notebook, and a
        fresh session on the new engine -- a session id means nothing to the other tool -- whose
        first message carries the conversation's lines (`carried`, as a compaction does). Until
        then a started one stayed on its engine and the switch opened a new, empty one."""
        with self._lock:
            convo = self.active(minion)
            if convo is None or convo.get("driver") == driver:
                return convo
            if not convo["notes"] and not convo.get("session"):
                convo["driver"] = driver
                self._save(convo)
                return convo
            if seat_of(minion)[1]:
                # A seat is bound to its conversation, and a started one belongs to its engine: the
                # other engine is a new seat, not this one moved.
                raise ValueError(i18n.t("server.conversations.error.seat-engine"))
            lines = _lines_for_carrying(convo["notes"], seat_of(minion)[0])
            # A compaction's summary not yet handed on is the part of the talk older than its lines.
            # What an earlier switch left (no turn since) is these same lines again, so it is
            # replaced, keeping only the summary under it -- measured live Claude to
            # Codex and back carried every line twice.
            summary = convo.get("carried_summary") if convo.get("carried_switch") else convo.get("carried")
            carried = "\n\n".join(part for part in (summary, lines) if part)
            convo["driver"], convo["session"] = driver, None
            convo.pop("carried_summary", None)
            if summary:
                convo["carried_summary"] = summary
            if carried:
                convo["carried"], convo["carried_switch"] = carried, True
            self._save(convo)
            return convo

    def compacted(self, minion: str, session: str | None, carried: str | None = None,
                  cid: str | None = None) -> None:
        """Same conversation, a fresh engine session carrying its summary.

        `carried` is the summary a session that could not compact itself wrote (hub.compact),
        kept here -- not in memory -- so a restart between the compaction and the next turn keeps it.
        `cid`: the conversation the compaction began on, which stays its one if the user has moved since; without it, the active one."""
        with self._lock:
            convo = self.get(seat_of(minion)[0], cid) if cid else self.active(minion)
            if convo is None:
                return
            convo["session"] = session
            convo["compactions"] = int(convo.get("compactions") or 0) + 1
            convo.pop("carried_switch", None)
            convo.pop("carried_summary", None)
            if carried:
                convo["carried"] = carried
            else:
                convo.pop("carried", None)
            self._save(convo)

    def take_carried(self, minion: str) -> str | None:
        """The waiting summary, once: taken out as it is handed to the fresh session."""
        with self._lock:
            convo = self.active(minion)
            carried = (convo or {}).pop("carried", None)
            if convo is not None:
                convo.pop("carried_switch", None)
                convo.pop("carried_summary", None)
            if carried:
                self._save(convo)
            return carried if isinstance(carried, str) else None

    def delete(self, minion: str, cid: str) -> None:
        """Their choice, from the list -- never the program's."""
        with self._lock:
            minion = seat_of(minion)[0]
            path = self._path(minion, cid)
            if not path.exists():
                raise ValueError(i18n.t("server.conversations.error.no-such"))
            path.unlink()
            self._cache.pop((minion, cid), None)
            if self._actives().get(minion) == cid:
                self._set_active(minion, None)

    def adopt(self, minion: str, driver: str, session: str) -> None:
        """A conversation from before this store: its session, no lines (the
        notebook was never kept). Only when the minion has nothing yet."""
        with self._lock:
            minion = seat_of(minion)[0]
            folder = self.root / minion
            if folder.is_dir() and any(folder.glob("*.json")):
                return
            self.new(minion, driver, session=session, title=i18n.t("server.conversations.earlier"))
