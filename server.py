r"""Local server for the panel. Standard library only.

One user, on loopback, a handful of endpoints. A
framework would add dependencies and an upgrade path for nothing. Server-sent
events carry state one way, which is all the panel needs -- the minion's audio
never travels over this connection, it plays in the Python process.

Security from the first line: loopback only, and an Origin check on every
request that changes anything.

HOW A TAB PROVES WHO IT IS

A token is minted per run and handed to the page in the URL fragment, because
a fragment is never sent to a server and never lands in a log. That token then
has exactly one job: the page posts it once to /api/session and gets a seat --
a second random value, kept in an HttpOnly cookie.

Everything after that is the cookie, and the token is gone from the address
bar. It has to work this way, because two things the panel does cannot carry a
header: EventSource, which opens the live stream, and a file opened in a new
tab. Both used to carry `?t=<token>` instead, which put the token in browser
history, in a screenshot of the address bar, and one careless copy-paste away
from a chat window.

The cookie holds a seat rather than the token itself. Cookies on 127.0.0.1
ignore the port, so any other local server the browser visits receives it --
that is a property of localhost, not something this program can switch off.
A seat leaked that way can be revoked by restarting, is useless against the
Origin check for anything that writes, and never reveals the token that could
be replayed against a later run.
"""

from __future__ import annotations

import base64
import hmac
import json
import mimetypes
import queue
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, NamedTuple
from urllib.parse import urlparse, parse_qs

import accounts as accounts_mod
import awake
import calendar_source
import drivers
import extract
import file_claims
import history
import i18n
import instance
from conversations import seat_of
import powers
import recording
import sorter
import focus
import preferences
import rail
import skill_runtime
import uploads
import notefile
from hub import hub, COMPACT_CAPS, REGISTRY

#: The Accounts page: each engine's login state, and its official login started on a press.
# A login or logout drops what still holds the old account: the meter's numbers, the engines that stay up.
ACCOUNTS = accounts_mod.Accounts(on_change=hub.account_changed)
# Warmed by the panel's start (launch.main), not here: warming runs each engine's own programs, and
# importing this module -- every test that builds a handler -- ran the real ones.
import timing
from timing import boot

ROOT = Path(__file__).resolve().parent
UI = ROOT / "ui"
DEFAULT_PORT = instance.PROGRAMMERS.panel_port    # an entry passes its own (instance.py)
#: What the page may show inside a frame: pages on this computer, for the browser on Work
# (ui/browser.js). The policy also holds a link inside that page, so a site outside never opens in the
# frame; ui/browser.js asks first and opens it in their own browser. The panel denies being framed itself.
FRAME_SRC = ("frame-src 'self' http://localhost:* https://localhost:* http://127.0.0.1:* "
             "https://127.0.0.1:* http://*.localhost:* https://*.localhost:*")
# One inbox sort at a time: a second press while the first is deciding would move the same files twice.
# Sorts for different minions run side by side, so a press on one minion is not silently dropped
# while another sorts. One per minion -- the job registry holds that -- and a
# few at once overall, since each one is a Claude process.
SORT_AT_ONCE = 3
_sorting = threading.BoundedSemaphore(SORT_AT_ONCE)
# What a refusal reads and drops of a body it never wanted, so its close is not a reset (_refuse).
DRAIN_BYTES = 1024 * 1024
DRAIN_SECONDS = 1.0
# Every job that outlives the page that started it. Without this a user who reloads sees the
# files unsorted, presses again and is told it is still sorting, with nothing on screen
# saying so. The jobs: the inbox sort, text extraction per file, the shape drawing, and the last file operation per minion (a sort or a removal) with its undo tokens. Keyed by (kind, key); `last` is
# the outcome a reloaded page shows. In memory: a restart of the panel is a clean slate.
_jobs_lock = threading.Lock()
_jobs: dict = {}


def _job_begin(kind: str, key, **meta) -> bool:
    with _jobs_lock:
        held = _jobs.get((kind, key))
        if held and held.get("running"):
            return False
        _jobs[(kind, key)] = {"running": True, "since": int(time.time() * 1000), **meta,
                              "last": (held or {}).get("last"), "done": (held or {}).get("done")}
        return True


def _job_end(kind: str, key, outcome) -> int:
    with _jobs_lock:
        held = _jobs.get((kind, key)) or {}
        done = int(time.time() * 1000)
        _jobs[(kind, key)] = {**held, "running": False, "done": done, "last": outcome}
        return done


def _job_update(kind: str, key, change) -> None:
    """Change a running job in place (its per-file progress), under the same lock the readers take."""
    with _jobs_lock:
        held = _jobs.get((kind, key))
        if held is not None:
            change(held)


def _job_view(kind: str, key) -> dict:
    with _jobs_lock:
        held = dict(_jobs.get((kind, key)) or {"running": False})
    return held


def _forget_token(token: str) -> None:
    """An undone move leaves the remembered result, so a reload does not offer it again."""
    with _jobs_lock:
        for key, held in _jobs.items():
            last = held.get("last")
            if key[0] == "files" and isinstance(last, dict) and isinstance(last.get("moved"), list):
                last["moved"] = [m for m in last["moved"] if m.get("token") != token]


class _Server(ThreadingHTTPServer):
    # On Windows SO_REUSEADDR lets a second process bind a port that is already
    # listening; the panel would then open against a server that never minted
    # its token. Refusing reuse makes the second instance move to the next port.
    allow_reuse_address = False
    daemon_threads = True


class Panel:
    def __init__(self, port: int = DEFAULT_PORT, routes: dict[str, dict[str, Any]] | None = None) -> None:
        self.token = secrets.token_urlsafe(24)
        self.port = port
        # The entry point's own routes, {"GET": {...}, "POST": {...}}: it hands
        # routes_programmers.ROUTES. None: the core's routes alone.
        self.routes = routes or {}
        self._httpd: _Server | None = None
        # Seats handed out at the handshake. In memory, so shutting the panel
        # ends every session it ever opened.
        self._seats: set[str] = set()
        self._seats_lock = threading.Lock()

    @property
    def origin(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    @property
    def origins(self) -> tuple[str, ...]:
        # Both spellings of the same machine. run.py opens the numeric one, but
        # a person who types `localhost` should not find a panel that loads and
        # then refuses every button on it.
        return (f"http://127.0.0.1:{self.port}", f"http://localhost:{self.port}")

    @property
    def cookie(self) -> str:
        # Named for the port on purpose: a cookie is scoped to the host and
        # ignores the port, so two panels at 8760 and 8761 would otherwise
        # take turns overwriting each other's seat.
        return f"mv{self.port}"

    def sit(self) -> str:
        """A seat for a tab that proved it has the token."""
        seat = secrets.token_urlsafe(24)
        with self._seats_lock:
            self._seats.add(seat)
        return seat

    def seated(self, seat: str | None) -> bool:
        if not seat:
            return False
        with self._seats_lock:
            return seat in self._seats

    @property
    def url(self) -> str:
        return f"{self.origin}/#t={self.token}"

    def check(self, supplied: str | None) -> bool:
        return bool(supplied) and hmac.compare_digest(supplied, self.token)

    def start(self) -> str:
        last: OSError | None = None
        for port in range(self.port, self.port + instance.SPAN):
            try:
                self._httpd = _Server(("127.0.0.1", port), _handler(self))
            except OSError as exc:
                last = exc
                continue
            self.port = port
            hub.gate.port = port        # the gate's hook calls back here; before this, no connectors
            threading.Thread(target=self._httpd.serve_forever,
                             name="panel-server", daemon=True).start()
            awake.apply()               # the user's "keep awake" switch, held while the program runs
            return self.url
        raise RuntimeError(f"no free port near {self.port}: {last}")

    def stop(self) -> None:
        awake.release()
        with self._seats_lock:
            self._seats.clear()
        if self._httpd:
            self._httpd.shutdown()
            self._httpd.server_close()


class Ask(NamedTuple):
    """One request, after the two questions every route used to ask itself.

    `minion` is filled in when the route needs one and the id named a real
    one; `raw` is the body as bytes, for the single route whose body is a file
    rather than JSON."""

    query: dict[str, list[str]]
    body: dict[str, Any]
    raw: bytes
    who: str
    minion: Any
    # The seat the request is for: `who` itself, or `<who>@<conversation>` for a second
    # session of it. WORK goes by the seat -- writing, the notebook, stopping, the model. Everything
    # that is the minion's own -- its files, folders, powers -- goes by `who`, which is always the
    # minion's own id.
    seat: str = ""

    def at(self, name: str) -> str:
        """One value out of the query string."""
        return (self.query.get(name) or [""])[0]


class Route(NamedTuple):
    run: Any
    minion: bool = False        # the id has to name a real minion
    raw: bool = False           # the body is a file, not JSON


def _with_edition(core: dict[str, Route], extra: dict[str, Route] | None) -> dict[str, Route]:
    """Extra routes add paths; they never take one of the core's over.
    A clash is a mistake, and a panel that silently answered it with the other code
    is the worse outcome -- so it stops the panel from starting."""
    extra = dict(extra or {})
    taken = sorted(set(core) & set(extra))
    if taken:
        raise ValueError(f"an edition may not replace core routes: {taken}")
    return {**core, **extra}


def _handler(panel: Panel):
    class Handler(BaseHTTPRequestHandler):
        server_version = "groo"
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt: str, *args: Any) -> None:
            pass          # the console belongs to the app, not to access logs

        # ---- helpers -----------------------------------------------------

        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            # The UI is read off disk on every request, so a cached copy is
            # always the wrong one: an edit that does not show up is a bug
            # hunt for a bug that was already fixed.
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            # A file opened from the files tab carries the token in its URL,
            # and a PDF has links in it. Without this, clicking one sends that
            # URL to whoever the link points at.
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Frame-Options", "DENY")
            for name, value in getattr(self, "_extra", []):
                self.send_header(name, value)
            if ctype.startswith("text/html"):
                # The page: only its own files, no inline script, nothing
                # embedded from anywhere. This is what turns "a minion's text
                # got into innerHTML unescaped" from a takeover into a broken
                # line of formatting.
                self.send_header("Content-Security-Policy",
                                 "default-src 'self'; img-src 'self' data: blob:; "
                                 "media-src 'self' blob:; style-src 'self' 'unsafe-inline'; "
                                 "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; "
                                 "form-action 'self'; " + FRAME_SRC)
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionAbortedError):
                pass

        def _json(self, data: Any, code: int = 200) -> None:
            self._send(code, json.dumps(data, ensure_ascii=False).encode("utf-8"),
                       "application/json; charset=utf-8")

        def _refuse(self, data: Any, code: int, length: int) -> None:
            """Answer, then close -- with the body that was never read read and dropped first.

            Closing a socket with bytes still unread in it makes Windows reset the connection, and a
            reset can reach the caller before the answer does: it saw "connection aborted" instead of
            401 (every time with a body of half a megabyte, idle machine or not). So the
            rest is read and thrown away -- never kept -- up to DRAIN_BYTES and DRAIN_SECONDS. Past
            either the close is as before: refusing before reading is the point (a refused 40 MB
            upload is not read into memory), and that caller has the answer by then anyway."""
            self.close_connection = True
            self._json(data, code)
            left = min(length, DRAIN_BYTES)
            deadline = time.monotonic() + DRAIN_SECONDS
            try:
                while left > 0:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        break
                    self.connection.settimeout(remaining)
                    chunk = self.rfile.read1(min(left, 65536))
                    if not chunk:
                        break
                    left -= len(chunk)
            except OSError:
                pass                          # gone or slow: the close below is all that is left

        def _seat(self) -> str:
            """The seat out of the Cookie header, or empty.

            Parsed by hand rather than with http.cookies: that module raises on
            input it does not like, and input from outside is exactly what this
            is."""
            for part in (self.headers.get("Cookie") or "").split(";"):
                name, _, value = part.strip().partition("=")
                if name == panel.cookie:
                    return value.strip()
            return ""

        def _addressed_here(self, writing: bool) -> bool:
            """Is this request meant for this panel, from this panel?

            A cookie rides along automatically, which is the whole convenience
            and the whole danger: some other page can make the browser send a
            request here and the seat goes with it. So anything that writes
            must carry an Origin, and it must be ours. Browsers put Origin on
            every POST, so requiring it costs nothing and closes the hole that
            "check it only if it happens to be there" leaves open.
            """
            host = (self.headers.get("Host") or "").strip()
            if host not in (f"127.0.0.1:{panel.port}", f"localhost:{panel.port}"):
                return False
            origin = self.headers.get("Origin")
            if writing:
                return origin in panel.origins
            return not origin or origin in panel.origins

        def _allowed(self, writing: bool = False) -> bool:
            if not self._addressed_here(writing):
                return False
            if panel.seated(self._seat()):
                return True
            # The header is still taken, for anything that is not a browser --
            # the test suite, curl. A custom header cannot be set cross-origin
            # without a preflight this server never answers, so it carries no
            # risk that the cookie does not already carry.
            return panel.check(self.headers.get("X-Minion-Token"))

        # ---- the two methods, each wrapped once ---------------------------

        def do_GET(self) -> None:
            try:
                self._get()
            except Exception as why:              # noqa: BLE001 -- the last line
                print(f"[server] GET {self.path.split('?')[0]}: {type(why).__name__}: {why}")
                self.close_connection = True
                self._json({"error": i18n.t("server.error.internal")}, 500)

        def do_POST(self) -> None:
            try:
                self._post()
            except Exception as why:              # noqa: BLE001
                print(f"[server] POST {self.path.split('?')[0]}: {type(why).__name__}: {why}")
                self.close_connection = True
                self._json({"error": i18n.t("server.error.internal")}, 500)

        # ---- routes ------------------------------------------------------
        #
        # A table, not a chain of `if parsed.path ==`. The chain worked and it
        # had one property worth removing: every route carried its own copy of
        # "is this allowed" and "does this minion exist", so the cost of
        # forgetting one was a hole rather than a bug. Both questions are asked
        # once here, before any handler runs, and a route that is not in the
        # table is a 404 that never reaches a body.
        #
        # `minion=True` means the route works on one minion's folder and the
        # id has to name a real one. `raw=True` means the body is a file and
        # not JSON -- there is exactly one of those.

        def _api_notes(self, ask: Ask) -> None:
            # One minion's notebook. Asked for when the page opens or when the user
            # switches minions, so the panel is not the only copy and a reload
            # does not erase the conversation.
            convo = hub.convos.active(ask.seat)
            return self._json({"minion": ask.seat, "notes": hub.page(ask.seat),
                               "conversation": convo["id"] if convo else None,
                               # Beside the name in the split view, where one minion can be twice.
                               "title": (convo.get("title") or "") if convo else "",
                               # A job the allowance cut off, so the page offers again after a reload.
                               "stalled": hub.carry.view(ask.seat)})

        def _api_conversations(self, ask: Ask) -> None:
            return self._json(hub.conversations(ask.seat))

        def _api_conversation(self, ask: Ask) -> None:
            # One route for the three things the user does to a conversation from the list.
            act = str(ask.body.get("act") or "")
            cid = str(ask.body.get("id") or "")
            if act == "new":
                out = hub.new_conversation(ask.seat, str(ask.body.get("track") or "") or None)
            elif act in ("track-add", "track-edit", "track-remove", "move"):
                out = hub.track_act(ask.seat, act, ask.body)
            elif act == "open":
                out = hub.open_conversation(ask.seat, cid)
            elif act == "delete":
                out = hub.delete_conversation(ask.seat, cid)
            else:
                out = {"ok": False, "error": i18n.t("server.error.unknown-request")}
            return self._json(out, 200 if out.get("ok") else 409)

        def _api_seat(self, ask: Ask) -> None:
            """A second session of a minion, opened or shut. `open` names the minion and,
            if the user picked one, the conversation; `close` names the seat."""
            act = str(ask.body.get("act") or "")
            if act == "open":
                out = hub.open_seat(ask.seat, str(ask.body.get("id") or "") or None)
                if out.get("ok"):
                    out["broker_mode"] = hub.broker_mode(hub.seat(out["seat"]))   # as /api/minions says it
            elif act == "close":
                out = hub.close_seat(ask.seat)
            else:
                out = {"ok": False, "error": i18n.t("server.error.unknown-request")}
            return self._json(out, 200 if out.get("ok") else 409)

        def _api_answer(self, ask: Ask) -> None:
            """A question card answered. One call now, and it carries the run and the question.

            It used to be two: the answers were written on the card here and the reply went out
            through /api/ask like any new message -- which is why an answer to a minion that was
            still marked busy came back "someone is speaking" and was lost.
            An answer is not a new task; it belongs to the run that asked, and the ids say which."""
            out = hub.answer(ask.seat, str(ask.body.get("id") or ""), ask.body.get("answers"),
                             ask.body.get("reply"), ask.body.get("run_id"))
            return self._json(out, 200 if out.get("ok") else 400)


        def _api_context(self, ask: Ask) -> None:
            # The meter: the conversation's size, and whether it compacts on its own.
            return self._json({"minion": ask.seat, **hub.context_size(ask.seat),
                               "auto_compact": hub.auto_compact(), "caps": list(COMPACT_CAPS)})

        def _api_compact(self, ask: Ask) -> None:
            if "cap" in ask.body:
                out = hub.set_compact_cap(ask.body.get("cap"))
                return self._json(out, 200 if out.get("ok") else 400)
            if "auto" in ask.body:
                return self._json(hub.set_auto_compact(bool(ask.body.get("auto"))))
            out = hub.compact_now(ask.seat)
            return self._json(out, 200 if out.get("ok") else 409)

        def _api_task_cancel(self, ask: Ask) -> None:
            try:
                task = hub.cancel_task(ask.seat, ask.body.get("task_id"))
            except ValueError as exc:
                return self._json({"error": str(exc)}, 409)
            return self._json({"ok": True, "task": task}, 202)

        def _api_task_guidance(self, ask: Ask) -> None:
            try:
                guide = hub.tasks.guide(ask.body.get("task_id"), ask.seat,
                                       ask.body.get("text"), ask.body.get("request_id"))
            except ValueError as exc:
                return self._json({"error": str(exc)}, 409)
            return self._json({"ok": True, "guidance": guide}, 202)

        def _api_cancel_guidance(self, ask: Ask) -> None:
            return self._json(hub.cancel_guidance(ask.seat, ask.body.get("guidance_id") or ask.body.get("id")))

        def _api_preferences(self, ask: Ask) -> None:
            try:
                data = preferences.snapshot()
            except preferences.PreferenceError as exc:
                return self._json({"error": str(exc)}, exc.status)
            data["minion"] = {"id": ask.seat, "name": ask.minion.name,
                              "driver": ask.minion.driver, "model": ask.minion.model}
            data["providers"] = [{"id": driver.name, "label": driver.label,
                                  "installed": driver.installed(), "authentication": "unknown"}
                                 for driver in drivers.listed() if driver.name in accounts_mod.ENGINES]
            data["quota"] = hub.quota()
            return self._json(data)

        def _api_save_preferences(self, ask: Ask) -> None:
            try:
                data = preferences.save(ask.body.get("changes"), ask.body.get("revision"))
            except preferences.PreferenceError as exc:
                return self._json({"error": str(exc)}, exc.status)
            hub.publish("preferences", revision=data["revision"])
            return self._json({"ok": True, **data})

        def _api_task_status(self, ask: Ask) -> None:
            try:
                status = hub.tasks.status(ask.at("task_id"), ask.seat)
            except ValueError as exc:
                return self._json({"error": str(exc)}, 404)
            return self._json({"task": status})

        def _api_tasks(self, ask: Ask) -> None:
            return self._json({"minion": ask.seat, "tasks": hub.tasks.list(ask.seat)})

        def _api_minions(self, ask: Ask) -> None:
            # Looked up once: each lookup searches the machine for every tool (~0.15s), and doing it per
            # minion held the panel's first paint back by most of a second (measured).
            installed = drivers.available()
            everyone = list(hub.minions.values())

            def described(m) -> dict:
                # Which broker this minion's next session runs under, asked of the one place that
                # answers it (`hub.broker_mode`). Three answers and none of them interchangeable:
                # "brokered" is Claude with its tools removed before the process starts, "watched"
                # is Codex which has no such switch, "refused" is a locked minion on an engine with
                # no broker at all. The page keeps them apart.
                row = {**vars(m), "effort": m.effort, "driver_locked": False,
                       "broker_mode": hub.broker_mode(m),
                       "drivers_allowed": [d.name for d in installed]}
                return row

            return self._json({
                "minions": [described(m) for m in everyone],
                "state": hub.state,
                "voice": hub.voice_on,
                "quota": hub.quota(),
                "pending": hub.pending,
                # Sessions stopped on a file another one holds, waiting for their answer.
                "conflicts": hub.conflicts_waiting(),
                # Which programs can answer as a minion HERE. Installed only:
                # offering a tool that is not on the machine is offering a
                # turn that will fail, and the panel would be the last place
                # to find out.
                "drivers": [{"value": d.name, "label": d.label}
                            for d in installed],
            })

        # Everything the user already has, as opposed to what just arrived. Reading
        # only: these three list folders, list one folder, and hand back one
        # file. None of them writes.

        def _api_my_skills(self, ask: Ask) -> None:
            # The skills in this minion's folder, for the / menu: a name and a line, never a path.
            return self._json({"skills": skill_runtime.given_to(ask.minion.cwd)})

        def _api_tree(self, ask: Ask) -> None:
            try:
                return self._json(uploads.tree(ask.minion.cwd, ask.who))
            except uploads.Refused as why:
                return self._json({"error": str(why)}, 404)
            except OSError as why:
                return self._json({"error": uploads.plain(why, i18n.t("server.files.error.read"))}, 500)

        def _api_browse(self, ask: Ask) -> None:
            try:
                return self._json(uploads.browse(ask.minion.cwd, ask.at("folder"), ask.who))
            except uploads.Refused as why:
                return self._json({"error": str(why)}, 404)
            except OSError as why:
                return self._json({"error": uploads.plain(why, i18n.t("server.files.error.read"))}, 500)

        def _api_note_file(self, ask: Ask) -> None:
            # A file a minion named in a reply, for the notebook's own reader. JSON, not the file
            # itself: the page gets the name and the text and never learns where either sits
            # (notefile.py says why, and what it will not open).
            try:
                return self._json(notefile.read(ask.minion.cwd, ask.at("path"), ask.who))
            except notefile.Refused as why:
                return self._json({"error": str(why)}, 404)

        def _api_file(self, ask: Ask) -> None:
            try:
                target = uploads.locate(ask.minion.cwd, ask.at("folder"),
                                        ask.at("name"), ask.who)
            except uploads.Refused as why:
                return self._json({"error": str(why)}, 404)
            except OSError as why:
                return self._json({"error": uploads.plain(why, i18n.t("server.files.error.read"))}, 500)
            # Inline so a PDF or an image opens in a tab instead of
            # downloading. nosniff is already on every response here, so the
            # declared type is the only type it can be treated as.
            ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
            if ctype.startswith("text/"):
                ctype += "; charset=utf-8"
            try:
                data = target.read_bytes()
            except OSError as why:
                return self._json({"error": uploads.plain(why, i18n.t("server.files.error.read-file"))}, 500)
            # In a sandbox, on its own: whatever this file is, it renders as a
            # document and never as a page of this origin.
            self._extra = [("Content-Security-Policy", "sandbox"),
                           ("Content-Disposition", "inline")]
            try:
                return self._send(200, data, ctype)
            finally:
                self._extra = []

        def _api_panels(self, ask: Ask) -> None:
            # Which of a minion's declared tabs actually have something in
            # them. A tab that
            # opens onto nothing teaches nothing. Declaring all four for
            # everyone was the right call; drawing all four for everyone was
            # not. So the declaration is the ceiling and this is the floor --
            # the tab appears when it has content and leaves when the content
            # does.
            offered = list(ask.minion.panels) or ["book"]
            live = []
            for name in offered:
                try:
                    if name == "book":
                        live.append(name)
                    elif name == "calendar":
                        # Yes or no, not the calendar: stops at the first date.
                        if calendar_source.any_events(ask.minion.cwd, ask.who):
                            live.append(name)
                    elif name == "files":
                        tree = uploads.tree(ask.minion.cwd, ask.who)
                        waiting = uploads.listing(ask.minion.cwd, ask.who)["waiting"]
                        if waiting or any(f["files"] for f in tree["folders"]):
                            live.append(name)
                    elif name == "focus":
                        if focus.read(ask.minion.cwd, ask.who, first=True)["groups"]:
                            live.append(name)
                except Exception as why:
                    # A tab that cannot be checked is left out rather than
                    # drawn: a tab that errors when opened is worse than a tab
                    # that is not there.
                    print(f"[panels] {ask.who}/{name}: {type(why).__name__}: {why}")
            return self._json({"minion": ask.who, "panels": live, "offered": offered})

        def _api_focus(self, ask: Ask) -> None:
            # What the minion has written about them, as its own headings. Read
            # on every request like the rest: it edits these files during a
            # turn, and that is exactly when the user wants to look.
            return self._json(focus.read(ask.minion.cwd, ask.who))

        def _api_files(self, ask: Ask) -> None:
            # What is waiting in the inbox and where it could go. Read off disk
            # each time, like the calendar: the user may have moved a file by hand in
            # Explorer between one look and the next.
            return self._json(uploads.listing(ask.minion.cwd, ask.who))

        def _api_calendar(self, ask: Ask) -> None:
            # Read off disk on every request rather than cached at start.
            # The language tutor writes the plan into their own folder during a turn, so a
            # calendar built from what the folder held when the panel booted
            # would be wrong exactly when it matters -- in the minute after the user
            # wrote it.
            return self._json({"minion": ask.who,
                               **calendar_source.events(ask.minion.cwd, ask.who)})

        def _api_quota(self, ask: Ask) -> None:
            return self._json(hub.quota())

        def _api_accounts(self, ask: Ask) -> None:
            # Logged in or not, how, and the account's email (accounts.py).
            return self._json(ACCOUNTS.view())

        def _api_account_login(self, ask: Ask) -> None:
            # Their press on "log in": the engine's own login opens the provider's page in their browser.
            # "login-private": the same, and the page in a private window too -- another account.
            # "private": the running login's page, in a private window now.
            engine = str(ask.body.get("engine") or "")
            if engine not in accounts_mod.ENGINES:
                return self._json({"error": "unknown engine"}, 400)
            action = ask.body.get("action")
            out = (ACCOUNTS.cancel(engine) if action == "cancel" else
                   ACCOUNTS.logout(engine) if action == "logout" else
                   ACCOUNTS.open_private(engine) if action == "private" else
                   ACCOUNTS.start(engine, private=action == "login-private"))
            return self._json(out, 400 if out.get("error") else 200)

        def _api_models(self, ask: Ask) -> None:
            # Each engine's models, from the engine itself (model_list.py). Empty until the first read.
            return self._json({"models": hub.models_view(),
                               "updates": [hub.offer_view(o) for o in list(hub.updates.values())]})

        def _api_update(self, ask: Ask) -> None:
            # Their press on the update notice: that is the permission, for that version only.
            out = hub.apply_update(str(ask.body.get("engine") or ""), str(ask.body.get("version") or ""))
            return self._json(out, 202 if out.get("ok") else 409)

        def _api_error_report(self, ask: Ask) -> None:
            # the end of the error log, scrubbed of the user's
            # folder, the panel's token and keys (error_log.scrub). Read only on their press, and it goes
            # nowhere from here: the page puts it on their clipboard.
            import error_log
            return self._json({"text": error_log.report()})

        def _api_updates(self, ask: Ask) -> None:
            # Their one answer on updates installing on their own: True, False, or None.
            return self._json({"auto": hub.auto_updates()})

        def _api_save_updates(self, ask: Ask) -> None:
            on = ask.body.get("auto")
            if not isinstance(on, bool):
                return self._json({"error": "auto is true or false"}, 400)
            return self._json(hub.set_auto_updates(on))

        def _api_developer(self, ask: Ask) -> None:
            # The developer mode (rail.py): plugins, connectors and skills for every agent.
            return self._json({"on": rail.developer()})

        def _api_save_developer(self, ask: Ask) -> None:
            on = ask.body.get("on")
            if not isinstance(on, bool):
                return self._json({"error": "on is true or false"}, 400)
            return self._json({"on": rail.set_developer(on)})

        def _api_awake(self, ask: Ask) -> None:
            # Keep the computer awake while the program runs, for the phone (awake.py).
            return self._json(awake.status())

        def _api_save_awake(self, ask: Ask) -> None:
            on = ask.body.get("on")
            if not isinstance(on, bool):
                return self._json({"error": "on is true or false"}, 400)
            return self._json(awake.choose(on))

        def _api_events(self, ask: Ask) -> None:
            return self._events()

        # ---- POST --------------------------------------------------------

        def _api_upload(self, ask: Ask) -> None:
            # The body is the file itself and the name rides in the query, so
            # there is no multipart parser here to get wrong. The name is the
            # untrusted part and uploads.clean_name is what makes it a name
            # rather than a path.
            try:
                saved = uploads.save(ask.minion.cwd, ask.at("name"), ask.raw)
            except uploads.Refused as why:
                return self._json({"error": str(why)}, 400)
            except OSError as why:
                return self._json({"error": uploads.plain(why, i18n.t("server.files.error.write-file"))}, 500)
            return self._json(saved)

        def _api_extract(self, ask: Ask) -> None:
            # Pull the text out of one file and write it beside the file. One
            # at a time and on demand: a folder of scans would spend minutes on
            # OCR nobody asked for, and the reason a file could not be read is
            # worth more than a silent empty result.
            try:
                target = uploads.locate(ask.minion.cwd, str(ask.body.get("folder") or ""),
                                        str(ask.body.get("name") or ""), ask.who)
            except uploads.Refused as why:
                return self._json({"error": str(why)}, 404)
            key = (ask.who, str(ask.body.get("folder") or ""), str(ask.body.get("name") or ""))
            if not _job_begin("extract", key):
                return self._json({"error": i18n.t("server.extract.running"), "running": True}, 429)
            outcome = {"error": i18n.t("server.extract.error")}
            hub.publish("job", job="extract", minion=ask.who, key=key[2], running=True, detail=key[2])
            try:
                outcome = extract.extract(target, bool(ask.body.get("force")))
                return self._json(outcome)
            except extract.Cannot as why:
                outcome = {"error": str(why)}
                # "ocr" is not a failure, it is the next step: the file is a
                # photograph of a page and there is nothing wrong with it.
                if str(why) == "ocr":
                    outcome = {"error": i18n.t("server.extract.needs-ocr"), "needs": "ocr"}
                    return self._json(outcome, 422)
                return self._json({"error": str(why)}, 400)
            except OSError as why:
                outcome = {"error": uploads.plain(why, i18n.t("server.extract.error-write"))}
                return self._json(outcome, 500)
            finally:
                _job_end("extract", key, outcome)
                failed = isinstance(outcome, dict) and outcome.get("error")
                hub.publish("job", job="extract", minion=ask.who, key=key[2], running=False,
                            error=failed or "", detail=key[2])

        def _api_hear_recording(self, ask: Ask) -> None:
            # A voice recording's words, beside it (recording.py; the minions take a
            # recording and understand the task in it). The body is the page's samples -- the page
            # decodes, since this side has no decoder -- and the file is named in the query, found the
            # way the extract finds one: inside the minion's folder, and only what the tab lists.
            folder, name = ask.at("folder") or "", ask.at("name") or ""
            try:
                target = uploads.locate(ask.minion.cwd, folder, name, ask.who)
            except uploads.Refused as why:
                return self._json({"error": str(why)}, 404)
            key = (ask.who, folder, name)
            if not _job_begin("recording", key):
                return self._json({"error": i18n.t("server.extract.running"), "running": True}, 429)
            outcome = {"error": i18n.t("server.recording.error.google")}
            hub.publish("job", job="recording", minion=ask.who, key=name, running=True, detail=name)
            try:
                outcome = recording.hear(target, ask.raw, ask.at("force") == "1")
                return self._json(outcome)
            except recording.Cannot as why:
                outcome = {"error": str(why)}
                return self._json(outcome, 400)
            except OSError as why:
                outcome = {"error": uploads.plain(why, i18n.t("server.extract.error-write"))}
                return self._json(outcome, 500)
            finally:
                _job_end("recording", key, outcome)
                failed = isinstance(outcome, dict) and outcome.get("error")
                hub.publish("job", job="recording", minion=ask.who, key=name, running=False,
                            error=failed or "", detail=name)

        def _api_extract_status(self, ask: Ask) -> None:
            key = (ask.who, ask.at("folder") or "", ask.at("name") or "")
            state = _job_view("extract", key)
            return self._json({"running": bool(state.get("running")), "since": state.get("since"),
                               "last": state.get("last")})

        def _api_powers(self, ask: Ask) -> None:
            # What this minion can do, as switches and project names. Reads the registry the
            # panel already holds.
            return self._json(powers.held(ask.minion))

        def _api_set_powers(self, ask: Ask) -> None:
            # And the save. The only way in this program to grant a tool or a folder, or to
            # rename or recolour a minion, without opening a file by hand -- which until
            # today was the only way there was.
            tools = ask.body.get("tools")
            # Folders are no longer on the screen (the system works out
            # what a minion may see). A request that does not carry them means "leave
            # them", not "it may see nothing" -- a save that silently emptied a
            # minion's folders because a screen stopped asking is the worst kind of
            # quiet. Old panels that still send a list are still obeyed.
            folders = ask.body.get("folders")
            folders = folders if isinstance(folders, list) else None
            if not isinstance(tools, dict):
                return self._json({"error": i18n.t("server.error.no-data")}, 400)
            worn = ask.body.get("face")
            said = ask.body.get("style")
            out = hub.set_powers(ask.minion.id, tools, folders,
                                 said if isinstance(said, str) else None,
                                 worn if isinstance(worn, dict) else None)
            return self._json(out, 200 if not out.get("error") else 400)

        def _api_entry(self, ask: Ask) -> None:
            # One line of one file, changed or dropped, anchored to the text
            # that was read. This is the panel writing into a minion's own
            # notes, so it is the narrowest write in the program: it refuses
            # unless what is at that line is still exactly what the calendar
            # showed, and it keeps the old line so it can go back.
            act = str(ask.body.get("act") or "")
            try:
                if act == "undo":
                    return self._json(calendar_source.undo(str(ask.body.get("token") or "")))
                if act not in ("edit", "delete"):
                    return self._json({"error": i18n.t("server.error.what-exactly")}, 400)
                return self._json(calendar_source.change(
                    ask.minion.cwd, ask.who,
                    str(ask.body.get("path") or ""), int(ask.body.get("line") or 0),
                    str(ask.body.get("was") or ""),
                    str(ask.body.get("text") or "") if act == "edit" else None))
            except calendar_source.Refused as why:
                return self._json({"error": str(why)}, 409)
            except (OSError, ValueError) as why:
                return self._json({"error": uploads.plain(why, i18n.t("server.files.error.edit")) if isinstance(why, OSError)
                                   else i18n.t("server.files.error.edit-why", why=why)}, 500)

        def _api_file_move(self, ask: Ask) -> None:
            # Nothing moves until something decides. `to` is a folder name that
            # has to match one that already exists in the minion's own
            # directory -- never a path from the browser.
            try:
                return self._json(uploads.move(ask.minion.cwd,
                                               str(ask.body.get("name") or ""),
                                               str(ask.body.get("to") or ""),
                                               ask.who))
            except uploads.Refused as why:
                return self._json({"error": str(why)}, 400)
            except OSError as why:
                return self._json({"error": uploads.plain(why)}, 500)

        def _api_file_discard(self, ask: Ask) -> None:
            # Take files back out of the inbox: one name, or all of them. Moved into the inbox's
            # hidden.removed folder, never deleted, each with an undo token.
            names = ask.body.get("names")
            if not isinstance(names, list) or not names or len(names) > 500:
                return self._json({"error": i18n.t("server.files.error.none-chosen")}, 400)
            removed, failed = [], []
            for name in names:
                try:
                    removed.append(uploads.discard(ask.minion.cwd, str(name)))
                except (uploads.Refused, OSError) as why:
                    failed.append({"name": str(name), "why": uploads.plain(why)})
            # Not while a sort runs for them: ending that job here would mark their sort finished.
            if removed and _job_begin("files", ask.who):
                _job_end("files", ask.who, {"kind": "discard", "moved": [{**r, "from": r["name"]} for r in removed],
                                            "kept": failed, "left": 0})
            return self._json({"removed": removed, "failed": failed})

        def _api_file_sort(self, ask: Ask) -> None:
            # The one-press sort (sorter.py): the minion decides a folder for every waiting
            # file, and the moves go through uploads.move with their undo tokens. It is the user's
            # allowance, spent on their press.
            if not _sorting.acquire(blocking=False):
                return self._json({"error": i18n.t("server.sort.error.busy", n=SORT_AT_ONCE),
                                   "busy": True}, 429)
            try:
                names = [w["name"] for w in uploads.listing(ask.minion.cwd, ask.who)["waiting"]][:sorter.MAX_FILES]
            except OSError:
                names = []
            # Per file, as it goes: waiting, being decided now, moved (where, why, token) or kept (why).
            items = [{"name": n, "state": "waiting"} for n in names]
            if not _job_begin("files", ask.who, names=names, name=ask.minion.name, items=items, stop=False):
                _sorting.release()
                return self._json({"error": i18n.t("server.sort.running"), "running": True}, 429)

            def progress(event, payload):
                def change(job):
                    rows = {row["name"]: row for row in job.get("items", [])}
                    if event == "working":
                        for name in payload:
                            if name in rows:
                                rows[name]["state"] = "working"
                    elif event == "moved" and payload.get("from") in rows:
                        rows[payload["from"]].update(state="moved", where=payload.get("where"),
                                                     why=payload.get("why"), token=payload.get("token"))
                    elif event == "kept" and payload.get("name") in rows:
                        rows[payload["name"]].update(state="kept", why=payload.get("why"))
                _job_update("files", ask.who, change)
                rows = _job_view("files", ask.who).get("items") or []
                finished = sum(1 for r in rows if r.get("state") in ("moved", "kept"))
                working = [r["name"] for r in rows if r.get("state") == "working"]
                hub.publish("job", job="sort", minion=ask.who, running=True, total=len(rows), finished=finished,
                            detail=i18n.t("server.sort.deciding", names=i18n.t("server.list.sep").join(working[:2])
                                          + ("…" if len(working) > 2 else "")) if working else "")

            def stopping():
                return bool(_job_view("files", ask.who).get("stop"))

            outcome, code = None, 200
            hub.publish("job", job="sort", minion=ask.who, running=True, total=len(names), finished=0, detail="")
            try:
                outcome = sorter.sort_inbox(ask.minion, ask.who, progress=progress, stop=stopping)
            except sorter.Cannot as why:
                outcome, code = {"error": str(why)}, 422
            except (OSError, uploads.Refused) as why:
                outcome, code = {"error": uploads.plain(why, i18n.t("server.sort.error"))}, 500
            finally:
                done = _job_end("files", ask.who, {"kind": "sort", **outcome} if isinstance(outcome, dict) else outcome)
                _sorting.release()
                result = outcome if isinstance(outcome, dict) else {}
                hub.publish("job", job="sort", minion=ask.who, running=False, error=result.get("error", ""),
                            stopped=bool(result.get("stopped")),
                            detail="" if result.get("error") else
                            i18n.t("server.sort.done", moved=len(result.get('moved') or []), kept=len(result.get('kept') or [])))
            if isinstance(outcome, dict):
                outcome = {"kind": "sort", **outcome, "done": done}
            return self._json(outcome, code)

        def _api_file_sort_stop(self, ask: Ask) -> None:
            #: the batch being decided is ended now, and files not reached stay in the inbox.
            state = _job_view("files", ask.who)
            if not state.get("running"):
                return self._json({"running": False})
            _job_update("files", ask.who, lambda job: job.update(stop=True))
            return self._json({"running": True, "stopping": True}, 202)

        def _api_file_sort_status(self, ask: Ask) -> None:
            # Is this minion's inbox being sorted right now, and what came of the last sort. Read by
            # the files tab on every load, so a reload mid-decision puts the waiting screen back.
            state = _job_view("files", ask.who)
            return self._json({"running": bool(state.get("running")), "since": state.get("since"),
                               "names": state.get("names") or [], "name": state.get("name") or ask.minion.name,
                               "items": state.get("items") or [], "stopping": bool(state.get("stop")),
                               "done": state.get("done"), "last": state.get("last")})

        def _api_file_undo(self, ask: Ask) -> None:
            token = str(ask.body.get("token") or "")
            try:
                back = uploads.undo(token)
                _forget_token(token)
                return self._json(back)
            except uploads.Refused as why:
                _forget_token(token)
                return self._json({"error": str(why)}, 400)
            except OSError as why:
                return self._json({"error": uploads.plain(why, i18n.t("server.files.error.put-back"))}, 500)

        def _api_ask(self, ask: Ask) -> None:
            text = (ask.body.get("text") or "").strip()
            if not text:
                return self._json({"error": "empty"}, 400)
            try:
                task = hub.ask(ask.seat, text, request_id=ask.body.get("request_id"))
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
            return self._json({"ok": True, "task": task}, 202)

        def _api_ask_now(self, ask: Ask) -> None:
            """Stop the minion and send these words instead."""
            text = (ask.body.get("text") or "").strip()
            if not text:
                return self._json({"error": "empty"}, 400)
            try:
                task = hub.ask_now(ask.seat, text, request_id=ask.body.get("request_id"))
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
            return self._json({"ok": True, "task": task}, 202)

        def _api_take_back(self, ask: Ask) -> None:
            """A message the running turn already has, taken back: the turn stops."""
            return self._json(hub.take_back(ask.seat, str(ask.body.get("id") or "")))

        def _api_carry_on(self, ask: Ask) -> None:
            """Waiting words: sent now, or taken back."""
            return self._json(hub.carry.arm(ask.seat, ask.body.get("on") is True))

        def _api_listening(self, ask: Ask) -> None:
            # You tapped the face: the microphone opens, and the second tap
            # closes it and sends what you said. No typing, no Enter key.
            if ask.body.get("on"):
                hub.hear(ask.seat)
            elif ask.body.get("drop"):
                # Abandon it. A second tap sends; this throws away.
                hub.drop()
            else:
                hub.heard()
            return self._json({"ok": True, "hearing": bool(hub.hearing)})

        def _api_backend(self, ask: Ask) -> None:
            name = (ask.body.get("name") or "").lower()
            if not hub.set_backend(name, remember=True):
                return self._json({"error": "unknown backend"}, 400)
            return self._json(hub.quota())

        def _api_tongue(self, ask: Ask) -> None:
            return self._json(hub.set_tongue(ask.seat, (ask.body.get("mode") or "").strip()))

        def _api_model(self, ask: Ask) -> None:
            return self._json(hub.set_model(ask.seat, (ask.body.get("model") or "").strip()))

        def _api_effort(self, ask: Ask) -> None:
            return self._json(hub.set_effort(ask.seat, str(ask.body.get("effort") or "").strip()))

        def _api_driver(self, ask: Ask) -> None:
            return self._json(hub.set_driver(ask.seat,
                                             (ask.body.get("driver") or "").strip()))

        def _api_permission(self, ask: Ask) -> None:
            return self._json(hub.decide((ask.body.get("decision") or "").lower()))

        def _api_layout(self, ask: Ask) -> None:
            # Where the menu and the notebook sit: settings.json, not the browser.
            return self._json(preferences.layout_get())

        def _api_save_layout(self, ask: Ask) -> None:
            try:
                return self._json({"ok": True, **preferences.layout_save(ask.body.get("layout"))})
            except preferences.PreferenceError as exc:
                return self._json({"error": str(exc)}, exc.status)

        def _api_languages(self, ask: Ask) -> None:
            # Every language there is a book for (i18n.available) and the one set now.
            return self._json({"current": i18n.language(), "languages": i18n.available()})

        def _api_save_language(self, ask: Ask) -> None:
            # Kept in settings.json; the page reloads to take it, since its words are fixed at load.
            try:
                return self._json({"ok": True, "current": i18n.choose(ask.body.get("language"))})
            except ValueError:
                return self._json({"error": "unknown language"}, 400)

        def _api_actions(self, ask: Ask) -> None:
            # The connector calls waiting for the user (action_gate.py).
            return self._json({"waiting": hub.gate.waiting()})

        def _api_conflict(self, ask: Ask) -> None:
            # Their answer on, a session stopped on a file another one holds.
            out = hub.answer_conflict(str(ask.body.get("id") or ""), str(ask.body.get("choice") or ""))
            return self._json(out, 200 if out.get("ok") else 409)

        def _api_decide_action(self, ask: Ask) -> None:
            # Their answer to one call, for the fingerprint the user was shown -- nothing looser.
            return self._json(hub.gate.decide(str(ask.body.get("id") or ""),
                                              str(ask.body.get("fingerprint") or ""),
                                              ask.body.get("approve") is True))

        def _api_stop(self, ask: Ask) -> None:
            """Stop one minion. Without a name it stops everything, which only the panel means."""
            who = ask.body.get("minion")
            hub.stop_turn(who if isinstance(who, str) and hub.known(who) else None)
            return self._json({"ok": True, "minion": who})

        def _api_runs(self, ask: Ask) -> None:
            """What is running right now, straight from the backend.

            A page that has just opened, or an event stream that dropped and came back, cannot
            rebuild this from events it was not there for -- and a run does not belong to whatever
            component happens to be mounted."""
            return self._json({"runs": hub.runs_now()})

        def _api_voice(self, ask: Ask) -> None:
            hub.voice_on = bool(ask.body.get("on"))
            return self._json({"ok": True, "voice": hub.voice_on})

        def _api_watch(self, ask: Ask) -> None:
            return self._json(hub.watch(ask.seat))

        def _api_read_aloud(self, ask: Ask) -> None:
            try:
                return self._json(hub.read_aloud(ask.seat, str(ask.body.get("id") or "")))
            except ValueError as why:
                return self._json({"ok": False, "error": str(why)}, 409)

        def _api_interrupt(self, ask: Ask) -> None:
            hub.interrupt()
            return self._json({"ok": True})

        # ---- and two that only exist while building it --------------------
        #
        # Neither is for the person using the panel. `booted` is the launch
        # stopwatch closing, and `snapshot` is how the developer sees a window it
        # cannot screenshot. They are registered only under MINION_DEV, so a
        # shipped copy has no endpoint that writes a PNG to disk and no
        # endpoint that exists to be measured.

        def _api_booted(self, ask: Ask) -> None:
            # The page says it has drawn itself once. Its own clock, because
            # the round trip back here is part of nothing the user waited for.
            at = ask.body.get("at")
            boot.mark("first_frame", at / 1000 if isinstance(at, (int, float)) else None)
            boot.note(**{k: v for k, v in ask.body.items()
                         if k in ("webgl", "page_ms", "view") and len(str(v)) < 400})
            boot.close()
            return self._json({"ok": True})

        def _api_history(self, ask: Ask) -> None:
            """The restore points, and what has changed since one of them."""
            since = str((ask.query.get("since") or [""])[0])
            points = history.points(12)
            if not since and points:
                since = points[0]["id"]
            return self._json({"points": points, "since": since,
                               "changed": history.changed_since(since) if since else []})

        def _api_undo(self, ask: Ask) -> None:
            """Put back the files a turn changed.

            The caller sends the paths, having been shown them. Not the whole
            vault: while a minion was writing, the user may have been typing in
            Obsidian, and rolling everything back would take their work with it
            without saying so.
            """
            point = str(ask.body.get("point") or "")
            paths = ask.body.get("paths")
            if not point or not isinstance(paths, list) or not paths:
                return self._json({"error": i18n.t("server.history.error.point-and-files")}, 400)
            # A browser sent these. Everything about them is checked again in
            # history.undo, which is where the vault boundary is enforced.
            out = history.undo(point, [str(p) for p in paths][:200])
            return self._json(out, 200 if out.get("ok") else 400)

        def _api_snapshot(self, ask: Ask) -> None:
            # The panel hands back a picture of itself.
            #
            # The coding minion cannot see this window: the browser it drives is not
            # composited, so screenshots time out and every judgement about how
            # the scene *looks* has to come from the user. This endpoint closes
            # that gap -- the page renders a frame, posts it here, and it lands
            # on disk where the developer can open it.
            #
            # Local, seat-checked, and it only ever writes one file into one
            # folder: the page cannot choose a path.
            image = ask.body.get("image") or ""
            prefix = "data:image/png;base64,"
            if not image.startswith(prefix):
                return self._json({"error": "expected a png data url"}, 400)
            folder = instance.state_dir() / "snapshots"
            folder.mkdir(exist_ok=True)
            target = folder / "latest.png"
            try:
                target.write_bytes(base64.b64decode(image[len(prefix):], validate=True))
            except (ValueError, OSError) as exc:
                return self._json({"error": uploads.plain(exc, i18n.t("server.files.error.save-image"))
                                   if isinstance(exc, OSError) else str(exc)}, 400)
            return self._json({"ok": True, "path": str(target),
                               "bytes": target.stat().st_size})

        # ---- the tables --------------------------------------------------

        GET: dict[str, Route] = {
            "/api/notes": Route(_api_notes),
            "/api/conversations": Route(_api_conversations, minion=True),
            "/api/context": Route(_api_context, minion=True),
            "/api/models": Route(_api_models),
            "/api/tasks": Route(_api_tasks, minion=True),
            "/api/runs": Route(_api_runs),
            "/api/task-status": Route(_api_task_status, minion=True),
            "/api/preferences": Route(_api_preferences, minion=True),
            "/api/minions": Route(_api_minions),
            "/api/tree": Route(_api_tree, minion=True),
            "/api/my-skills": Route(_api_my_skills, minion=True),
            "/api/browse": Route(_api_browse, minion=True),
            "/api/file": Route(_api_file, minion=True),
            "/api/note-file": Route(_api_note_file, minion=True),
            "/api/powers": Route(_api_powers, minion=True),
            "/api/history": Route(_api_history),
            "/api/panels": Route(_api_panels, minion=True),
            "/api/focus": Route(_api_focus, minion=True),
            "/api/files": Route(_api_files, minion=True),
            "/api/file-sort": Route(_api_file_sort_status, minion=True),
            "/api/extract": Route(_api_extract_status, minion=True),
            "/api/calendar": Route(_api_calendar, minion=True),
            "/api/quota": Route(_api_quota),
            "/api/accounts": Route(_api_accounts),
            "/api/events": Route(_api_events),
            "/api/actions": Route(_api_actions),
            "/api/layout": Route(_api_layout),
            "/api/languages": Route(_api_languages),
            "/api/updates": Route(_api_updates),
            "/api/developer": Route(_api_developer),
            "/api/awake": Route(_api_awake),
            "/api/error-report": Route(_api_error_report),
        }

        POST: dict[str, Route] = {
            "/api/undo": Route(_api_undo),
            "/api/accounts": Route(_api_account_login),
            "/api/upload": Route(_api_upload, minion=True, raw=True),
            "/api/hear-recording": Route(_api_hear_recording, minion=True, raw=True),
            "/api/extract": Route(_api_extract, minion=True),
            "/api/powers": Route(_api_set_powers, minion=True),
            "/api/entry": Route(_api_entry, minion=True),
            "/api/file-move": Route(_api_file_move, minion=True),
            "/api/file-sort": Route(_api_file_sort, minion=True),
            "/api/file-sort-stop": Route(_api_file_sort_stop, minion=True),
            "/api/file-discard": Route(_api_file_discard, minion=True),
            "/api/file-undo": Route(_api_file_undo),
            # These four take a minion id and hand it to the hub, which answers
            # for an unknown one in words. Not `minion=True`: "there is no minion by that
            # name" in the panel is a better answer than a bare 404.
            "/api/ask": Route(_api_ask),
            "/api/ask-now": Route(_api_ask_now),
            "/api/take-back": Route(_api_take_back, minion=True),
            "/api/carry-on": Route(_api_carry_on, minion=True),
            "/api/task-guidance": Route(_api_task_guidance, minion=True),
            "/api/task-cancel": Route(_api_task_cancel, minion=True),
            "/api/guidance-cancel": Route(_api_cancel_guidance, minion=True),
            "/api/preferences": Route(_api_save_preferences, minion=True),
            "/api/listening": Route(_api_listening),
            "/api/tongue": Route(_api_tongue),
            "/api/model": Route(_api_model),
            "/api/effort": Route(_api_effort),
            "/api/driver": Route(_api_driver, minion=True),
            "/api/backend": Route(_api_backend),
            "/api/permission": Route(_api_permission),
            "/api/actions": Route(_api_decide_action),
            "/api/conflict": Route(_api_conflict),
            "/api/layout": Route(_api_save_layout),
            "/api/language": Route(_api_save_language),
            "/api/stop": Route(_api_stop),
            "/api/voice": Route(_api_voice),
            "/api/interrupt": Route(_api_interrupt),
            "/api/watch": Route(_api_watch, minion=True),
            "/api/read-aloud": Route(_api_read_aloud, minion=True),
            "/api/conversation": Route(_api_conversation, minion=True),
            "/api/compact": Route(_api_compact, minion=True),
            "/api/update": Route(_api_update),
            "/api/updates": Route(_api_save_updates),
            "/api/developer": Route(_api_save_developer),
            "/api/awake": Route(_api_save_awake),
            "/api/answer": Route(_api_answer, minion=True),
            "/api/seat": Route(_api_seat, minion=True),
        }

        if timing.DEV:
            POST["/api/booted"] = Route(_api_booted)
            POST["/api/snapshot"] = Route(_api_snapshot)

        # The entry's own routes (Panel.routes): added after the core's, never over them.
        GET = _with_edition(GET, panel.routes.get("GET"))
        POST = _with_edition(POST, panel.routes.get("POST"))

        # ---- dispatch ----------------------------------------------------

        def _ask(self, query: dict, body: dict, raw: bytes = b"") -> Ask:
            # The minion, from wherever this kind of request carries it: in the
            # body for JSON, in the query for the one route whose body is a
            # file. Asked in that order because only the upload uses the query.
            key = str(body.get("minion") or (query.get("minion") or [""])[0] or "")
            return Ask(query=query, body=body, raw=raw,
                       who=seat_of(key)[0], minion=hub.seat(key), seat=key)

        def _get(self) -> None:
            parsed = urlparse(self.path)
            route = self.GET.get(parsed.path)
            if route is None:
                # The page and its scripts need no seat (the first open has none yet), but they are
                # still ours only when asked for by our name: a page under another host name that
                # resolves here must not read them.
                if not self._addressed_here(writing=False):
                    return self._send(404, b"not found", "text/plain; charset=utf-8")
                # The browser has finished starting and is asking for the page.
                if parsed.path in ("/", "/index.html"):
                    boot.mark("page")
                return self._static(parsed.path)
            if not self._allowed():
                return self._json({"error": "unauthorised"}, 401)
            ask = self._ask(parse_qs(parsed.query), {})
            if route.minion and ask.minion is None:
                return self._json({"error": "unknown minion"}, 404)
            return route.run(self, ask)

        def _post(self) -> None:
            parsed = urlparse(self.path)
            query = parse_qs(parsed.query)
            # The length is read before anything else, because this connection
            # is keep-alive (HTTP/1.1): a body left unread stays in the socket
            # and the next request line is parsed from the middle of it. Every
            # refusal below that skips the body closes the connection for that
            # reason -- the rest of it is still coming and nothing is going to
            # read it.
            #
            # Not a testing-only case: the token is minted per run, so a tab
            # still open from before a restart posts with a dead seat, and
            # restarting is how every change is picked up.
            try:
                length = max(0, int(self.headers.get("Content-Length") or 0))
            except ValueError:
                self.close_connection = True
                return self._json({"error": "bad length"}, 400)

            # The one POST that arrives without a seat, because it is how you
            # get one. Its body is a token and nothing else, so it is capped at
            # a size a token fits in and read before anything is decided.
            #
            # It also answers "am I still seated?", and that is not a
            # convenience. The page spends its token on the first load and
            # takes it out of the address bar, so a plain reload arrives with
            # no token at all -- and F5 is the most-pressed key in this
            # project. A seat that is already good is confirmed rather than
            # refused, and only a tab with neither is turned away.
            if parsed.path == "/api/session":
                if length > 4096 or not self._addressed_here(writing=True):
                    return self._refuse({"error": "unauthorised"}, 401, length)
                try:
                    handshake = json.loads(self.rfile.read(length) or b"{}")
                except ValueError:
                    return self._json({"error": "bad json"}, 400)
                held = panel.seated(self._seat())
                if not held and not panel.check(str(handshake.get("token") or "")):
                    return self._json({"error": "unauthorised"}, 401)
                # No Max-Age: the seat dies with the browser session, and the
                # seats themselves die with the process. A tab that already has
                # one keeps it rather than collecting a second.
                self._extra = [] if held else [
                    ("Set-Cookie", f"{panel.cookie}={panel.sit()}"
                                   "; Path=/; HttpOnly; SameSite=Strict")]
                try:
                    # `dev` is how the page knows whether to bother reporting
                    # its first frame. One flag on a handshake it already makes,
                    # rather than a request that exists to ask a question.
                    return self._json({"ok": True, "dev": timing.DEV})
                finally:
                    self._extra = []

            # The action gate's hook (tools/gate_hook.py). Not a browser and never one: a
            # request with an Origin is refused, and who it is comes from the key the gate derived
            # for that minion's session -- not from anything the tool call says.
            if parsed.path in ("/gate/check", "/gate/done"):
                if (length > 256 * 1024 or self.headers.get("Origin")
                        or not self._addressed_here(writing=False)):
                    return self._refuse({"error": "unauthorised"}, 401, length)
                try:
                    hook = json.loads(self.rfile.read(length) or b"{}")
                except ValueError:
                    return self._json({"error": "bad json"}, 400)
                if not isinstance(hook, dict):
                    return self._json({"error": "bad json"}, 400)
                minion, session = str(hook.get("minion") or ""), str(hook.get("session") or "")
                if not hub.gate.verify(minion, session, str(hook.get("key") or "")):
                    return self._json({"error": "unauthorised"}, 401)
                if parsed.path == "/gate/done":
                    return self._json({"ok": hub.gate.finish(minion, session, str(hook.get("tool_use_id") or ""),
                                                             bool(hook.get("ok")), str(hook.get("said") or "")[:300])})
                tool = str(hook.get("tool_name") or "")
                if tool in file_claims.WRITERS:
                    # An edit of a file: not an action to approve, a file another session may hold
                    # The same key says who is asking.
                    said = hub.file_gate(minion, session, tool, hook.get("tool_input"), str(hook.get("cwd") or ""))
                    # "allow" from the file gate is not permission to edit: that is still the
                    # engine's own permission check, and the card. A hook's "allow" skipped it, so every
                    # free edit went through unasked, anywhere. "pass" = say nothing.
                    if said.get("decision") == "allow":
                        said = {**said, "decision": "pass"}
                    return self._json(said)
                # Its task from the session the key was made for, so the card and a stop find the seat
                # that asked, not the minion's first seat.
                return self._json(hub.gate.check(minion, session, tool,
                                                 hook.get("tool_input"), str(hook.get("tool_use_id") or ""),
                                                 task=hub.gate_task(minion, session)))

            if not self._allowed(writing=True):
                return self._refuse({"error": "unauthorised"}, 401, length)

            route = self.POST.get(parsed.path)
            if route is None:
                return self._refuse({"error": "not found"}, 404, length)

            # An upload is the one body here that is neither JSON nor small. An
            # impossible size is refused *before* it is read: a cap that only
            # applies once the bytes are in memory is not a cap.
            if length > (int(uploads.settings()["max_mb"]) + 1) * 1024 * 1024:
                return self._refuse({"error": i18n.t("server.upload.error.too-big")}, 413, length)
            raw = self.rfile.read(length)
            # A reload (or a dropped connection) mid-upload ends the body early. What arrived is part
            # of a file, and saving it would put a broken copy in the inbox that looks complete.
            if len(raw) < length:
                self.close_connection = True
                return self._json({"error": i18n.t("server.upload.error.cut")}, 400)

            body: dict = {}
            if not route.raw:
                try:
                    parsed_body = json.loads(raw or b"{}")
                except ValueError:
                    return self._json({"error": "bad json"}, 400)
                if isinstance(parsed_body, dict):
                    body = parsed_body

            ask = self._ask(query, body, raw)
            if route.minion and ask.minion is None:
                return self._json({"error": "unknown minion"}, 404)
            return route.run(self, ask)

        # ---- streams and files -------------------------------------------

        def _events(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            q = hub.subscribe()
            try:
                self._push({"type": "state", **hub.state})
                while True:
                    try:
                        event = q.get(timeout=20)
                    except queue.Empty:
                        self.wfile.write(b": keepalive\n\n")   # stop a quiet
                        self.wfile.flush()                     # stream from dying
                        continue
                    self._push(event)
            except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
                pass
            finally:
                hub.unsubscribe(q)

        def _push(self, event: dict) -> None:
            payload = json.dumps(event, ensure_ascii=False)
            self.wfile.write(f"data: {payload}\n\n".encode("utf-8"))
            self.wfile.flush()

        def _static(self, path: str) -> None:
            name = "index.html" if path in ("/", "") else path.lstrip("/")
            target = (UI / name).resolve()
            try:
                target.relative_to(UI.resolve())
            except ValueError:
                return self._send(404, b"not found", "text/plain; charset=utf-8")
            # A page for whoever is building this, not for whoever is using it.
            #
            # The dev-only ROUTES are registered behind MINION_DEV further up,
            # so a shipped copy has no endpoint that writes a PNG to disk. The
            # contact sheet is a static FILE, and static files were served to
            # anybody who asked -- so the same flag has to reach here or the
            # tool goes out with the installer. The rule is the prefix rather
            # than a list of names: a second dev page should not need this
            # function edited again, and a name says what it is.
            if target.name.startswith("dev-") and not timing.DEV:
                return self._send(404, b"not found", "text/plain; charset=utf-8")
            if not target.is_file() or target.name.startswith("."):
                return self._send(404, b"not found", "text/plain; charset=utf-8")
            ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype.endswith("javascript"):
                ctype += "; charset=utf-8"
            body = target.read_bytes()
            if target.name == "index.html":
                # The panel's language, in the tag itself and in the page's {{key}} words: the first
                # frame is already the right way round and in the right words (i18n.py).
                body = i18n.page(body)
            self._send(200, body, ctype)

    return Handler
