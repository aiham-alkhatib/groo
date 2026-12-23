r"""The eye's conversations: kept apart from a minion's chat.

An eye conversation is not one of the minion's conversations (conversations.py, the notebook): it
lives here, in the program's own state.

ONE OPEN AT A TIME PER MINION. The bubble asks for "the open one": hiding the bubble and pressing the
ball brings the same conversation back; closing the bubble closes the conversation, and the next
question starts a new one. A closed conversation is still kept and still listed -- closing ends it,
it does not delete it.

ONE ENGINE SESSION PER CONVERSATION. Each question resumes the same session, so the minion still
sees the pictures it was shown earlier in the conversation.
What the engine kept of those pictures is removed when the conversation closes (hub._eye_close),
unless the settings keep them.

On disk: <state>/eye/<minion>/<id>.json. Words and marks only -- a picture is never written here.

A COPY IN A NOTES VAULT. The state folder is the program's, and nothing there is read back into the
user's own notes. With `mirror` set (settings, eye.vault_copy -- off by default), every save also writes the
conversation as a page there: <mirror>/<minion>/<date> <id>.md, the words only, rewritten whole. A
copy that will not write is said on the error stream and never stops the eye.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any

TITLE_CHARS = 60
NOTE_LIMIT = 400
#: Ids this store makes (uuid4 hex, 12). Anything else names no file.
_ID = re.compile(r"^[0-9a-f]{12}$")
#: A minion id as the registry writes it; the folder name comes from it, so nothing else is taken.
_MINION = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class EyeTalks:
    def __init__(self, root: Path, mirror: Path | None = None, name_of=None) -> None:
        self.root = Path(root)
        self.mirror = Path(mirror) if mirror else None
        self._name_of = name_of or (lambda minion: minion)
        self._lock = threading.RLock()

    def copy_all(self) -> int:
        """Every kept conversation into the mirror (the ones from before it was set). How many."""
        if self.mirror is None or not self.root.is_dir():
            return 0
        done = 0
        with self._lock:
            for folder in self.root.iterdir():
                if folder.is_dir() and _MINION.match(folder.name):
                    for talk in self._all(folder.name):
                        done += self._copy(talk)
        return done

    def _copy(self, talk: dict) -> int:
        if self.mirror is None or not talk.get("notes"):
            return 0
        try:
            page = self.mirror / talk["minion"] / f"{time.strftime('%Y-%m-%d', time.localtime(talk.get('created') or 0))} {talk['id']}.md"
            page.parent.mkdir(parents=True, exist_ok=True)
            part = page.with_suffix(".md.part")
            part.write_text(self.page(talk), encoding="utf-8")
            os.replace(part, page)
            return 1
        except OSError as exc:
            import sys
            print(f"eye: the vault copy did not write: {exc}", file=sys.stderr, flush=True)
            return 0

    def page(self, talk: dict) -> str:
        """The conversation as a notes vault reads it: who said what, nothing of the engine."""
        import i18n
        name = self._name_of(talk["minion"])
        stamp = lambda at: time.strftime("%Y-%m-%d %H:%M", time.localtime(float(at or 0)))  # noqa: E731
        lines = ["---", f"minion: {talk['minion']}", f"id: {talk['id']}",
                 f"started: {stamp(talk.get('created'))}", f"updated: {stamp(talk.get('updated'))}",
                 f"closed: {'true' if talk.get('closed') else 'false'}", "---", "",
                 f"# {talk.get('title') or i18n.t('server.eye.vault.untitled')}", ""]
        for note in talk.get("notes") or []:
            who = i18n.t("server.eye.vault.you") if note.get("who") == "you" else name
            looked = f" {i18n.t('server.eye.vault.looked')}" if note.get("looked") else ""
            text = str(note.get("text") or "").strip()
            lines += [f"**{who}**{looked} · {stamp(note.get('at'))}", "", text, ""]
        return "\n".join(lines)

    # ---- files ------------------------------------------------------------------------------

    def _folder(self, minion: str) -> Path:
        if not isinstance(minion, str) or not _MINION.match(minion):
            raise ValueError("bad minion id")
        return self.root / minion

    def _path(self, minion: str, tid: str) -> Path | None:
        if not isinstance(tid, str) or not _ID.match(tid):
            return None
        return self._folder(minion) / f"{tid}.json"

    def _save(self, talk: dict) -> None:
        path = self._path(talk["minion"], talk["id"])
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(".json.part")
        part.write_text(json.dumps(talk, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(part, path)
        self._copy(talk)

    def get(self, minion: str, tid: str) -> dict | None:
        with self._lock:
            path = self._path(minion, tid)
            if path is None or not path.is_file():
                return None
            try:
                talk = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return None
            return talk if isinstance(talk, dict) and talk.get("minion") == minion else None

    def _all(self, minion: str) -> list[dict]:
        folder = self._folder(minion)
        talks = [self.get(minion, p.stem) for p in folder.glob("*.json")] if folder.is_dir() else []
        return sorted((t for t in talks if t), key=lambda t: t.get("updated", 0), reverse=True)

    # ---- what the hub asks ------------------------------------------------------------------

    def open_one(self, minion: str) -> dict | None:
        """The conversation the bubble comes back to, or None when the last one was closed."""
        with self._lock:
            return next((t for t in self._all(minion) if not t.get("closed")), None)

    def start(self, minion: str, driver: str) -> tuple[dict, list[dict]]:
        """A new conversation, and the ones it closed (the open one, if there was one) -- the hub
        removes what the engine kept of those."""
        with self._lock:
            closed = self._close_open(minion)
            now = time.time()
            talk = {"id": uuid.uuid4().hex[:12], "minion": minion, "driver": driver, "session": None,
                    "started": False, "title": "", "created": now, "updated": now, "closed": False,
                    "notes": []}
            self._save(talk)
            return talk, closed

    def open_or_start(self, minion: str, driver: str, tid: str | None = None) -> dict:
        """The one the bubble names if it is still open, else the open one, else a new one. A named
        one that was closed is not reopened: closing means the next question starts afresh."""
        with self._lock:
            if tid:
                named = self.get(minion, tid)
                if named and not named.get("closed"):
                    return named
            return self.open_one(minion) or self.start(minion, driver)[0]

    def close(self, minion: str, tid: str | None = None) -> list[dict]:
        """Close `tid`, or the open one. Returns what it closed (nothing when none was open)."""
        with self._lock:
            if tid:
                talk = self.get(minion, tid)
                if not talk or talk.get("closed"):
                    return []
                talk["closed"] = True
                talk["updated"] = time.time()
                self._save(talk)
                return [talk]
            return self._close_open(minion)

    def _close_open(self, minion: str) -> list[dict]:
        closed = []
        for talk in self._all(minion):
            if not talk.get("closed"):
                talk["closed"] = True
                self._save(talk)
                closed.append(talk)
        return closed

    def set_session(self, minion: str, tid: str, session_id: str) -> None:
        with self._lock:
            talk = self.get(minion, tid)
            if talk:
                talk["session"], talk["started"] = session_id, True
                self._save(talk)

    def add(self, minion: str, tid: str, entries: list[dict]) -> dict | None:
        with self._lock:
            talk = self.get(minion, tid)
            if not talk:
                return None
            talk["notes"] = (talk.get("notes") or []) + entries
            talk["notes"] = talk["notes"][-NOTE_LIMIT:]
            if not talk.get("title"):
                first = next((e.get("text") or "" for e in talk["notes"] if e.get("who") == "you"), "")
                talk["title"] = " ".join(first.split())[:TITLE_CHARS]
            talk["updated"] = time.time()
            self._save(talk)
            return talk

    def listing(self, minion: str) -> list[dict[str, Any]]:
        """What a list of conversations shows: no notes, no session."""
        with self._lock:
            return [{"id": t["id"], "title": t.get("title") or "", "updated": t.get("updated", 0),
                     "closed": bool(t.get("closed")), "count": len(t.get("notes") or [])}
                    for t in self._all(minion) if t.get("notes")]      # an empty one is not a conversation yet

    @staticmethod
    def view(talk: dict) -> dict[str, Any]:
        """One conversation as a viewer and the bubble see it: the words, never the session."""
        return {"id": talk["id"], "title": talk.get("title") or "", "closed": bool(talk.get("closed")),
                "notes": [{k: v for k, v in n.items() if k in ("id", "who", "text", "at", "looked")}
                          for n in talk.get("notes") or []]}
