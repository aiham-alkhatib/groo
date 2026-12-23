r"""The server, answered by a real server.

Boots a panel on a spare port and asks it the questions a reviewer would ask
by hand, plus the ones the seat (the HttpOnly cookie) added on top. Nothing has
to be running first and nothing is left behind.

It brings its own family (FAMILY): two fixture minions with folders of their
own, so it never reads this machine's registry -- and every path it touches it
got from the server itself.
"""

from __future__ import annotations

import http.client
import json
import pathlib
import sys
import time
import unittest
from urllib.parse import quote

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import routes_programmers                                       # noqa: E402
import server                                                   # noqa: E402
from bridge import Minion                                       # noqa: E402

#: The panel's family for these tests, by id. Fixture names only -- no one's real minions.
FAMILY = ("fixture-a", "fixture-b")


def fixture_family(cls) -> None:
    """Put FAMILY in the hub for the life of a test class, each with a folder of its own -- and in the
    first one's, a file to list and serve. Undone by the class's own cleanup."""
    import tempfile
    from unittest import mock
    family = {mid: Minion(id=mid, name=mid.upper(), emoji="", field="", voice="",
                          cwd=tempfile.mkdtemp(prefix=f"{mid}-"), driver="claude", model="opus",
                          models={"claude": "opus"})
              for mid in FAMILY}
    docs = pathlib.Path(family[FAMILY[0]].cwd) / "Docs"
    docs.mkdir()
    (docs / "b.pdf").write_bytes(b"%PDF-1.4\n%%EOF\n")
    patcher = mock.patch.dict(server.hub.minions, family, clear=True)
    patcher.start()
    cls.addClassCleanup(patcher.stop)

PORT = 8791


class PanelTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        # The panel as run.py starts it: the core's routes and the entry point's own.
        fixture_family(cls)
        cls.panel = server.Panel(port=PORT, routes=routes_programmers.ROUTES)
        cls.panel.start()
        cls.port = cls.panel.port
        cls.token = cls.panel.token
        cls.origin = cls.panel.origin

    @classmethod
    def tearDownClass(cls) -> None:
        cls.panel.stop()

    # ---- plumbing -------------------------------------------------------

    def call(self, method: str, path: str, *, body=None, headers=None,
             host: str | None = None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        head = {"Host": host or f"127.0.0.1:{self.port}"}
        head.update(headers or {})
        conn.request(method, path, body=body, headers=head)
        res = conn.getresponse()
        out = (res.status, dict(res.getheaders()), res.read())
        conn.close()
        return out

    def sit(self) -> str:
        """Do the handshake the page does, and return the Cookie header."""
        status, head, _ = self.call(
            "POST", "/api/session",
            body=json.dumps({"token": self.token}),
            headers={"Content-Type": "application/json", "Origin": self.origin})
        self.assertEqual(status, 200)
        cookie = head["Set-Cookie"]
        for flag in ("HttpOnly", "SameSite=Strict", "Path=/"):
            self.assertIn(flag, cookie)
        return cookie.split(";")[0]

    def writing(self) -> dict:
        head = self.seated()
        head["Content-Type"] = "application/json"
        head["Origin"] = self.origin
        return head

    def seated(self):
        return {"Cookie": self.sit()}

    def test_preferences_require_auth_and_return_selected_role_only(self):
        from unittest.mock import patch
        self.assertEqual(401, self.call("GET", "/api/preferences?minion=fixture-a")[0])
        with patch.object(server.preferences, "snapshot", return_value={"revision": "fixture"}):
            status, _, body = self.call("GET", "/api/preferences?minion=fixture-a", headers=self.seated())
        self.assertEqual(200, status)
        data = json.loads(body)
        self.assertEqual("fixture-a", data["minion"]["id"])
        self.assertNotIn("cwd", data["minion"])
        self.assertTrue(all(row["authentication"] == "unknown" for row in data["providers"]))
        # The accounts page lists what can be logged into here, nothing else.
        self.assertTrue({row["id"] for row in data["providers"]} <= set(server.accounts_mod.ENGINES))

    def test_preferences_write_requires_origin_and_preserves_conflict(self):
        from unittest.mock import patch
        payload = json.dumps({"minion": "fixture-a", "revision": "old", "changes": {"appearance": {"theme": "first"}}})
        with patch.object(server.preferences, "save") as save:
            status, _, _ = self.call("POST", "/api/preferences", body=payload, headers=self.seated())
            self.assertEqual(401, status)
            save.assert_not_called()
        with patch.object(server.preferences, "save", side_effect=server.preferences.PreferenceError("حدّث الإعدادات", 409)):
            status, _, body = self.call("POST", "/api/preferences", body=payload, headers=self.writing())
        self.assertEqual(409, status)
        self.assertEqual("حدّث الإعدادات", json.loads(body)["error"])

    def test_file_sort_needs_origin_answers_in_words_and_runs_once_at_a_time(self):
        from unittest.mock import patch
        payload = json.dumps({"minion": "fixture-a"})
        with patch.object(server.sorter, "sort_inbox") as sort:
            self.assertEqual(401, self.call("POST", "/api/file-sort", body=payload, headers=self.seated())[0])
            sort.assert_not_called()
        with patch.object(server.sorter, "sort_inbox", return_value={"moved": [], "kept": [], "left": 0}) as sort:
            status, _, body = self.call("POST", "/api/file-sort", body=payload, headers=self.writing())
        self.assertEqual(200, status)
        answer = json.loads(body)
        self.assertEqual(({"moved": [], "kept": [], "left": 0, "kind": "sort"}, True),
                         ({k: v for k, v in answer.items() if k != "done"}, isinstance(answer.get("done"), int)))
        self.assertEqual("fixture-a", sort.call_args.args[1])
        self.assertTrue(callable(sort.call_args.kwargs["progress"]) and callable(sort.call_args.kwargs["stop"]))
        with patch.object(server.sorter, "sort_inbox", side_effect=server.sorter.Cannot("ما في ملفات بالوارد")):
            status, _, body = self.call("POST", "/api/file-sort", body=payload, headers=self.writing())
        self.assertEqual((422, "ما في ملفات بالوارد"), (status, json.loads(body)["error"]))
        # a reloaded page asks: nothing running now, and the last outcome is kept for it
        status, _, body = self.call("GET", "/api/file-sort?minion=fixture-a", headers=self.seated())
        state = json.loads(body)
        self.assertEqual((200, False), (status, state["running"]))
        self.assertEqual("ما في ملفات بالوارد", state["last"]["error"])
        self.assertTrue(server._job_begin("files", "fixture-a", names=["a.pdf"], name="A"))
        try:
            state = json.loads(self.call("GET", "/api/file-sort?minion=fixture-a", headers=self.seated())[2])
            self.assertEqual((True, ["a.pdf"]), (state["running"], state["names"]))
            self.assertFalse(server._job_begin("files", "fixture-a"))
        finally:
            server._job_end("files", "fixture-a", None)
        self.assertEqual(401, self.call("GET", "/api/file-sort?minion=fixture-a")[0])
        # the same minion twice: refused, and the page is told it is running
        self.assertTrue(server._job_begin("files", "fixture-a", names=["a.pdf"]))
        try:
            with patch.object(server.sorter, "sort_inbox") as sort:
                status, _, body = self.call("POST", "/api/file-sort", body=payload, headers=self.writing())
                sort.assert_not_called()
            self.assertEqual((429, True), (status, json.loads(body).get("running")))
        finally:
            server._job_end("files", "fixture-a", None)
        # every slot taken: refused in words, not as "running"
        for _ in range(server.SORT_AT_ONCE):
            self.assertTrue(server._sorting.acquire(blocking=False))
        try:
            with patch.object(server.sorter, "sort_inbox") as sort:
                status, _, body = self.call("POST", "/api/file-sort", body=payload, headers=self.writing())
                sort.assert_not_called()
            answer = json.loads(body)
            self.assertEqual((429, True, None), (status, answer.get("busy"), answer.get("running")))
        finally:
            for _ in range(server.SORT_AT_ONCE):
                server._sorting.release()

    def test_two_minions_sort_at_the_same_time(self):
        import threading
        from unittest.mock import patch
        started, release = threading.Event(), threading.Event()

        def slow(*args, **kwargs):
            started.set()
            release.wait(5)
            return {"moved": [], "kept": [], "left": 0}
        with patch.object(server.sorter, "sort_inbox", side_effect=slow):
            worker = threading.Thread(target=lambda: self.call("POST", "/api/file-sort", headers=self.writing(),
                                                               body=json.dumps({"minion": "fixture-a"})))
            worker.start()
            try:
                self.assertTrue(started.wait(5))
                with patch.object(server.sorter, "sort_inbox", return_value={"moved": [], "kept": [], "left": 0}):
                    status, _, _ = self.call("POST", "/api/file-sort", headers=self.writing(),
                                             body=json.dumps({"minion": "fixture-b"}))
                self.assertEqual(200, status)
            finally:
                release.set()
                worker.join(5)

    def test_sort_progress_is_per_file_and_stop_reaches_the_sorter(self):
        import threading
        from unittest.mock import patch
        started, release, seen = threading.Event(), threading.Event(), {}

        def slow(minion, who, progress=None, stop=None):
            progress("working", ["a.pdf", "b.pdf"])
            progress("moved", {"from": "a.pdf", "where": "Docs", "why": "x", "token": "t"})
            started.set()
            release.wait(5)
            seen["stop"] = stop()
            return {"moved": [], "kept": [], "left": 0, "stopped": seen["stop"]}

        published = []
        with patch.object(server.uploads, "listing", return_value={"waiting": [{"name": "a.pdf"}, {"name": "b.pdf"}]}), \
             patch.object(server.sorter, "sort_inbox", side_effect=slow), \
             patch.object(server.hub, "publish", side_effect=lambda kind, **data: published.append((kind, data))):
            head = self.writing()
            worker = threading.Thread(target=lambda: self.call("POST", "/api/file-sort", headers=head,
                                                               body=json.dumps({"minion": "fixture-a"})))
            worker.start()
            self.assertTrue(started.wait(5))
            state = json.loads(self.call("GET", "/api/file-sort?minion=fixture-a", headers=self.seated())[2])
            rows = {r["name"]: r for r in state["items"]}
            self.assertEqual(("moved", "Docs", "working"), (rows["a.pdf"]["state"], rows["a.pdf"]["where"], rows["b.pdf"]["state"]))
            status, _, _ = self.call("POST", "/api/file-sort-stop", headers=self.writing(), body=json.dumps({"minion": "fixture-a"}))
            self.assertEqual(202, status)
            self.assertTrue(json.loads(self.call("GET", "/api/file-sort?minion=fixture-a", headers=self.seated())[2])["stopping"])
            release.set()
            worker.join(5)
        self.assertTrue(seen["stop"])
        self.assertFalse(json.loads(self.call("GET", "/api/file-sort?minion=fixture-a", headers=self.seated())[2])["running"])
        # the notices at the top are fed from the event stream: a running and a finished job event were published
        jobs = [e for e in published if e[0] == "job"]
        self.assertTrue(any(e[1].get("running") and e[1].get("total") == 2 for e in jobs))
        self.assertTrue(any(not e[1].get("running") for e in jobs))
        server._job_end("files", "fixture-a", None)

    def test_long_jobs_are_readable_after_a_reload(self):
        from unittest.mock import patch
        # extraction: a second request for the same file while it runs is refused, and the status says so
        key = ("fixture-a", "Docs", "a.pdf")
        self.assertTrue(server._job_begin("extract", key))
        try:
            state = json.loads(self.call("GET", "/api/extract?minion=fixture-a&folder=Docs&name=a.pdf", headers=self.seated())[2])
            self.assertTrue(state["running"])
            with patch.object(server.uploads, "locate", return_value=pathlib.Path("a.pdf")), \
                 patch.object(server.extract, "extract") as run:
                status, _, _ = self.call("POST", "/api/extract", headers=self.writing(),
                                         body=json.dumps({"minion": "fixture-a", "folder": "Docs", "name": "a.pdf"}))
                run.assert_not_called()
            self.assertEqual(429, status)
        finally:
            server._job_end("extract", key, {"chars": 3})
        state = json.loads(self.call("GET", "/api/extract?minion=fixture-a&folder=Docs&name=a.pdf", headers=self.seated())[2])
        self.assertEqual((False, {"chars": 3}), (state["running"], state["last"]))

    def test_an_upload_is_not_held_up_by_a_sort_running_anywhere(self):
        from unittest.mock import patch
        server._job_begin("files", "fixture-b", names=["a.pdf"])
        try:
            head = self.seated()
            head["Origin"] = self.origin
            with patch.object(server.uploads, "save", return_value={"name": "x.pdf", "size": 3, "at": 0, "where": "_Inbox"}) as save:
                for who in ("fixture-a", "fixture-b"):
                    status, _, _ = self.call("POST", f"/api/upload?minion={who}&name=x.pdf", body=b"abc", headers=head)
                    self.assertEqual(200, status)
            self.assertEqual(2, save.call_count)
        finally:
            server._job_end("files", "fixture-b", None)

    def test_an_upload_cut_short_saves_nothing(self):
        import socket
        from unittest.mock import patch
        head = self.writing()
        with patch.object(server.uploads, "save") as save:
            sock = socket.create_connection(("127.0.0.1", self.port), timeout=5)
            request = (f"POST /api/upload?minion=fixture-a&name=a.pdf HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\n"
                       f"Cookie: {head['Cookie']}\r\nOrigin: {self.origin}\r\nContent-Length: 5000\r\n\r\n").encode()
            sock.sendall(request + b"x" * 100)
            sock.shutdown(socket.SHUT_WR)
            answer = sock.recv(4096)
            sock.close()
            save.assert_not_called()
        self.assertIn(b" 400 ", answer.split(b"\r\n")[0] + b" ")

    def test_an_undone_move_is_not_offered_again_after_a_reload(self):
        server._job_begin("files", "fixture-a")
        server._job_end("files", "fixture-a", {"kind": "discard", "moved": [{"token": "gone", "name": "a"}, {"token": "kept", "name": "b"}]})
        self.call("POST", "/api/file-undo", headers=self.writing(), body=json.dumps({"token": "gone"}))
        state = json.loads(self.call("GET", "/api/file-sort?minion=fixture-a", headers=self.seated())[2])
        self.assertEqual(["kept"], [m["token"] for m in state["last"]["moved"]])
        server._job_end("files", "fixture-a", None)

    def test_file_discard_needs_origin_and_reports_each_name(self):
        from unittest.mock import patch
        payload = json.dumps({"minion": "fixture-a", "names": ["a.txt", "b.txt"]})
        with patch.object(server.uploads, "discard") as discard:
            self.assertEqual(401, self.call("POST", "/api/file-discard", body=payload, headers=self.seated())[0])
            discard.assert_not_called()
        def one(cwd, name):
            if name == "b.txt":
                raise server.uploads.Refused("الملف مش بالوارد")
            return {"token": "t", "name": name, "size": 1, "where": ".removed"}
        with patch.object(server.uploads, "discard", side_effect=one):
            status, _, body = self.call("POST", "/api/file-discard", body=payload, headers=self.writing())
        self.assertEqual(200, status)
        data = json.loads(body)
        self.assertEqual(["a.txt"], [r["name"] for r in data["removed"]])
        self.assertEqual([{"name": "b.txt", "why": "الملف مش بالوارد"}], data["failed"])
        status, _, _ = self.call("POST", "/api/file-discard", body=json.dumps({"minion": "fixture-a", "names": []}), headers=self.writing())
        self.assertEqual(400, status)

    # ---- the handshake --------------------------------------------------

    def test_a_seat_is_given_for_the_token_and_nothing_else(self) -> None:
        self.sit()          # asserts the flags

    def test_a_wrong_token_gets_no_seat(self) -> None:
        status, head, _ = self.call(
            "POST", "/api/session", body=json.dumps({"token": "no"}),
            headers={"Content-Type": "application/json", "Origin": self.origin})
        self.assertEqual(status, 401)
        self.assertNotIn("Set-Cookie", head)

    def test_the_seat_is_not_the_token(self) -> None:
        """A seat that leaked -- and on 127.0.0.1 a cookie can leak to any
        other local server -- must not be replayable as the token."""
        seat = self.sit().split("=", 1)[1]
        self.assertNotEqual(seat, self.token)

    def test_a_reload_keeps_the_seat_it_already_has(self) -> None:
        """The page spends its token on the first load and takes it out of the
        address bar, so a reload arrives with no token. F5 must not log them
        out."""
        cookie = self.sit()
        status, head, body = self.call(
            "POST", "/api/session", body=json.dumps({}),
            headers={"Content-Type": "application/json", "Origin": self.origin,
                     "Cookie": cookie})
        self.assertEqual(status, 200)
        self.assertNotIn("Set-Cookie", head, "it handed out a second seat")
        self.assertTrue(json.loads(body)["ok"])
        # And the seat still works afterwards.
        self.assertEqual(self.call("GET", "/api/minions",
                                   headers={"Cookie": cookie})[0], 200)

    def test_neither_a_token_nor_a_seat_is_still_refused(self) -> None:
        status, _, _ = self.call(
            "POST", "/api/session", body=json.dumps({}),
            headers={"Content-Type": "application/json", "Origin": self.origin})
        self.assertEqual(status, 401)

    def test_a_seat_opens_the_api(self) -> None:
        status, _, body = self.call("GET", "/api/minions", headers=self.seated())
        self.assertEqual(status, 200)
        self.assertIn("minions", json.loads(body))

    def test_no_seat_no_api(self) -> None:
        status, _, _ = self.call("GET", "/api/minions")
        self.assertEqual(status, 401)

    def test_the_token_in_the_query_string_is_no_longer_a_key(self) -> None:
        """It used to be, on /api/events and /api/file -- which put it in
        browser history. The handshake replaced it; the door is closed."""
        status, _, _ = self.call("GET", f"/api/minions?t={self.token}")
        self.assertEqual(status, 401)

    def test_seats_die_with_the_panel(self) -> None:
        other = server.Panel(port=PORT + 1)
        other.start()
        try:
            seat = other.sit()
            self.assertTrue(other.seated(seat))
        finally:
            other.stop()
        self.assertFalse(other.seated(seat))

    def test_two_panels_do_not_share_a_cookie_name(self) -> None:
        """Cookies ignore the port, so the names have to carry it."""
        other = server.Panel(port=PORT + 1)
        self.assertNotEqual(self.panel.cookie, other.cookie)

    # ---- who is allowed to ask ------------------------------------------

    def test_a_foreign_host_header_is_refused(self) -> None:
        status, _, _ = self.call("GET", "/api/minions", headers=self.seated(),
                                 host="evil.example:%d" % self.port)
        self.assertEqual(status, 401)

    def test_the_page_and_its_scripts_open_without_a_seat(self) -> None:
        """The first open has no seat yet; asking for it must not break it."""
        for path in ("/", "/index.html", "/app.js"):
            status, _, _ = self.call("GET", path)
            self.assertEqual(status, 200, path)

    def test_a_foreign_host_header_does_not_get_the_page_or_its_scripts(self) -> None:
        """Another name that resolves to this machine is someone else's page reading ours."""
        for path in ("/", "/index.html", "/app.js"):
            status, _, body = self.call("GET", path, host="evil.example:%d" % self.port)
            self.assertEqual(status, 404, path)
            self.assertEqual(body, b"not found", path)

    def test_a_foreign_origin_does_not_get_the_scripts(self) -> None:
        status, _, _ = self.call("GET", "/app.js", headers={"Origin": "http://evil.example"})
        self.assertEqual(status, 404)

    def test_a_foreign_origin_is_refused(self) -> None:
        head = self.seated()
        head["Origin"] = "http://evil.example"
        status, _, _ = self.call("GET", "/api/minions", headers=head)
        self.assertEqual(status, 401)

    def test_a_write_without_an_origin_is_refused(self) -> None:
        """The cookie rides along on its own, so a POST has to prove where it
        came from. Browsers always say; only a forgery stays quiet."""
        head = self.seated()
        head["Content-Type"] = "application/json"
        status, _, _ = self.call("POST", "/api/voice", body=json.dumps({"on": False}),
                                 headers=head)
        self.assertEqual(status, 401)

    def test_a_write_with_our_origin_is_allowed(self) -> None:
        head = self.seated()
        head["Content-Type"] = "application/json"
        head["Origin"] = self.origin
        status, _, _ = self.call("POST", "/api/voice", body=json.dumps({"on": False}),
                                 headers=head)
        self.assertEqual(status, 200)

    def test_an_unauthorised_post_is_refused_before_its_body_is_read(self) -> None:
        """It used to be read in full first -- fifty megabytes of memory for
        anyone on the machine without the token."""
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.putrequest("POST", "/api/ask")
        conn.putheader("Host", f"127.0.0.1:{self.port}")
        conn.putheader("Content-Type", "application/json")
        conn.putheader("Content-Length", "40000000")
        conn.endheaders()
        conn.send(b"{")                 # one byte of a forty-megabyte body
        started = time.time()
        res = conn.getresponse()
        took = time.time() - started
        res.read()
        conn.close()
        self.assertEqual(res.status, 401)
        self.assertLess(took, 2.0)

    def test_a_refusal_arrives_as_a_refusal_not_a_reset(self) -> None:
        """closing with the body unread makes Windows reset the connection, and the caller
        saw "connection aborted" instead of 401 -- a browser would show a network error. The rest of a
        body of any ordinary size is read and dropped, so the close is a close."""
        body = b"x" * (512 * 1024)
        for _ in range(3):
            status, _, _ = self.call("POST", "/api/ask", body=body,
                                     headers={"Content-Type": "application/json"})
            self.assertEqual(401, status)

    # ---- headers on every answer ----------------------------------------

    def test_the_page_carries_a_policy(self) -> None:
        status, head, _ = self.call("GET", "/")
        self.assertEqual(status, 200)
        policy = head.get("Content-Security-Policy", "")
        for rule in ("default-src 'self'", "object-src 'none'",
                     "base-uri 'none'", "frame-ancestors 'none'"):
            self.assertIn(rule, policy)
        self.assertEqual(head.get("X-Frame-Options"), "DENY")
        self.assertEqual(head.get("Referrer-Policy"), "no-referrer")
        # The browser on Work: frames show this computer only, never any host.
        frames = next(p.strip() for p in policy.split(";") if p.strip().startswith("frame-src"))
        for source in frames.split()[1:]:
            self.assertRegex(source, r"^('self'|https?://(localhost|127\.0\.0\.1|\*\.localhost):\*)$")
        self.assertEqual(head.get("X-Content-Type-Options"), "nosniff")

    # ---- what may be served ---------------------------------------------

    def test_the_static_folder_cannot_be_climbed_out_of(self) -> None:
        for path in ("/../server.py", "/..%2fserver.py", "/ui/../../server.py"):
            with self.subTest(path=path):
                status, _, _ = self.call("GET", path)
                self.assertEqual(status, 404)

    def test_dotfiles_are_not_served(self) -> None:
        status, _, _ = self.call("GET", "/.hidden")
        self.assertEqual(status, 404)

    def test_dev_pages_are_not_served_to_a_shipped_copy(self) -> None:
        """The contact sheet is a tool for whoever is building this.

        The dev-only ROUTES have been behind MINION_DEV since the hardening
        pass, so no shipped copy has an endpoint that writes a PNG to disk --
        but ui/dev-sheet.html is a static FILE, and static files were served to
        anyone who asked for one. Without this, the tool goes out with the
        installer. The check is the `dev-` prefix, so a second dev page is
        covered by the rule rather than by remembering.
        """
        self.assertFalse(server.timing.DEV, "these tests run without the flag")
        for path in ("/dev-sheet.html", "/dev-sheet.js"):
            with self.subTest(path=path):
                # A copy without the dev pages at all: then the rule is asked of
                # the name alone, which is what it reads.
                status, _, _ = self.call("GET", path)
                self.assertEqual(status, 404)

    def test_a_listed_file_comes_back_sandboxed(self) -> None:
        head = self.seated()
        minions = json.loads(self.call("GET", "/api/minions", headers=head)[2])["minions"]
        for minion in minions:
            tree = json.loads(self.call(
                "GET", f"/api/tree?minion={quote(minion['id'])}", headers=head)[2])
            folder = next((f["name"] for f in tree.get("folders", []) if f["files"]), None)
            if not folder:
                continue
            items = json.loads(self.call(
                "GET", f"/api/browse?minion={quote(minion['id'])}"
                       f"&folder={quote(folder)}", headers=head)[2])["items"]
            listed = next((i for i in items if i["kind"] == "file"), None)
            if not listed:
                continue
            status, headers, body = self.call(
                "GET", f"/api/file?minion={quote(minion['id'])}"
                       f"&folder={quote(folder)}&name={quote(listed['name'])}",
                headers=head)
            self.assertEqual(status, 200)
            self.assertEqual(headers.get("Content-Security-Policy"), "sandbox")
            self.assertEqual(headers.get("Content-Disposition"), "inline")
            self.assertTrue(body)
            # And the sidecar the minion wrote is not on the same route: the
            # listing filter is the serving filter.
            status, _, _ = self.call(
                "GET", f"/api/file?minion={quote(minion['id'])}"
                       f"&folder={quote(folder)}&name={quote(listed['name'] + '.md')}",
                headers=head)
            self.assertEqual(status, 404)
            return
        self.skipTest("no minion on this machine has a listed file to serve")

    # ---- refusals that are answers --------------------------------------

    def test_an_unknown_minion_is_a_404_not_a_crash(self) -> None:
        status, _, _ = self.call("GET", "/api/files?minion=nobody", headers=self.seated())
        self.assertEqual(status, 404)

    def test_bad_json_is_a_400(self) -> None:
        head = self.seated()
        head["Content-Type"] = "application/json"
        head["Origin"] = self.origin
        status, _, _ = self.call("POST", "/api/ask", body="{not json", headers=head)
        self.assertEqual(status, 400)

    # ---- the route table ------------------------------------------------

    def test_a_path_that_is_not_a_route_is_a_404(self) -> None:
        """It used to fall through the whole chain, having read the body
        first. Now it never reaches one."""
        status, _, body = self.call("POST", "/api/nothing", body=json.dumps({}),
                                    headers=self.writing())
        self.assertEqual(status, 404)
        self.assertIn("error", json.loads(body))

    def test_a_route_that_needs_a_minion_says_so_before_it_runs(self) -> None:
        for path in ("/api/tree", "/api/browse", "/api/files",
                     "/api/calendar", "/api/focus", "/api/panels"):
            with self.subTest(path=path):
                status, _, _ = self.call("GET", f"{path}?minion=nobody",
                                         headers=self.seated())
                self.assertEqual(status, 404)

    def test_a_route_that_answers_for_itself_is_not_a_404(self) -> None:
        """`ask` and friends hand the id to the hub, which says "there is no minion by that
        name" in words. That is a better answer than a bare 404, so those
        routes are deliberately not marked as needing one."""
        status, _, _ = self.call("POST", "/api/ask",
                                 body=json.dumps({"minion": "nobody", "text": "مرحبا"}),
                                 headers=self.writing())
        self.assertEqual(status, 202)

    def test_every_route_needs_a_seat(self) -> None:
        """The check that used to be copied into each handler."""
        for path in ("/api/notes", "/api/minions", "/api/quota", "/api/proposal",
                     "/api/tree", "/api/files", "/api/calendar", "/api/focus"):
            with self.subTest(path=path):
                self.assertEqual(self.call("GET", path)[0], 401)

    # ---- what a shipped copy does not have -------------------------------

    def test_the_developers_own_endpoints_are_not_registered(self) -> None:
        """`booted` is a stopwatch and `snapshot` writes a PNG to disk. Neither
        is for the person using the panel, so neither exists without
        MINION_DEV -- and the tests run without it."""
        import timing
        self.assertFalse(timing.DEV, "these tests must run with MINION_DEV unset")
        for path in ("/api/booted", "/api/snapshot"):
            with self.subTest(path=path):
                status, _, _ = self.call("POST", path, body=json.dumps({}),
                                         headers=self.writing())
                self.assertEqual(status, 404)

    def test_the_handshake_tells_the_page_which_it_is(self) -> None:
        import timing
        _, _, body = self.call(
            "POST", "/api/session", body=json.dumps({"token": self.token}),
            headers={"Content-Type": "application/json", "Origin": self.origin})
        self.assertEqual(json.loads(body).get("dev"), timing.DEV)

    def test_a_turn_writes_no_log_unless_someone_is_building(self) -> None:
        import timing
        turn = timing.Turn("fixture-b")
        turn.mark("spawn")
        before = timing.LOG.exists() and timing.LOG.stat().st_size
        record = turn.close()
        self.assertIn("stages", record, "the marks are still taken")
        after = timing.LOG.exists() and timing.LOG.stat().st_size
        self.assertEqual(before, after, "a turn was written to the log")


if __name__ == "__main__":
    unittest.main()
