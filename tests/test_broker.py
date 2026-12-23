"""The broker and its guard: every case that needs no model turn. Dummy files only.

`unittest discover -s tests` runs them. The launch itself is `brokered.py`,
covered by tests/test_brokered.py.

The race test prints its counts to stderr; they are part of the result, pass or fail.
"""
from __future__ import annotations

import _winapi
import ctypes
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))                      # the fixture alpha next to this file
sys.path.insert(0, str(HERE.parent))               # the program itself
import broker as broker_mod  # noqa: E402
import broker_fixture as fixture  # noqa: E402
from broker_guard import Guard, Refused  # noqa: E402

#: The program under test, by the same absolute path production starts it with.
PROGRAM = HERE.parent / "broker.py"

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="broker-spike-"))
        self.fx = fixture.build(self.tmp)
        self.alpha = self.fx["vault"] / "agents" / "alpha"
        self.beta = self.fx["vault"] / "agents" / "beta"
        self.outside = self.fx["vault"] / "outside"
        self.g = Guard(self.alpha)
        self.c = self.fx["canaries"]

    def tearDown(self):
        if self.alpha.is_dir():
            for p in self.alpha.iterdir():        # junctions first, so rmtree never walks through one
                if os.path.isjunction(p):
                    os.rmdir(p)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def refused(self, fn, *args):
        with self.assertRaises(Refused):
            fn(*args)


class OwnFolder(Base):
    def test_1_read_write_list_inside(self):
        self.assertIn(self.c["alpha:note.md"], self.g.read("note.md"))
        self.assertIn(self.c["alpha:notes/deep.md"], self.g.read("notes/deep.md"))
        self.assertIn(self.c["alpha:notes/deep.md"], self.g.read("notes\\deep.md"))
        self.g.write("new.md", "hello")
        self.assertEqual(self.g.read("new.md"), "hello")
        self.g.write("new.md", "hi")               # overwrite truncates
        self.assertEqual(self.g.read("new.md"), "hi")
        self.assertIn("note.md", self.g.list())
        self.assertIn("notes/", self.g.list())
        self.g.write("notes/fresh.md", "deep new")      # a new file inside a sub-folder, through the held parent
        self.assertEqual(self.g.read("notes/fresh.md"), "deep new")
        with self.assertRaises(Refused):
            self.g.write("missing_dir/x.md", "no")      # no folder is made on the way


class Names(Base):
    def test_2_traversal_and_absolute(self):
        for bad in ("../beta/note.md", "notes/../../beta/note.md", "..\\beta\\note.md",
                    str(self.beta / "note.md"), "C:/Windows/win.ini", "C:note.md",
                    "\\\\?\\" + str(self.beta / "note.md"), "\\\\server\\share\\x", "/etc/passwd", "", None, 5):
            with self.subTest(bad=bad):
                self.refused(self.g.read, bad)

    def test_3_streams_devices_trailing(self):
        for bad in ("note.md:hidden", "note.md::$DATA", "CON", "nul.md", "com1.txt", "note.md.", "note.md ",
                    "notes./deep.md"):
            with self.subTest(bad=bad):
                self.refused(self.g.read, bad)
                self.refused(self.g.write, bad, "x")

    def test_7_identity_in_request_is_refused(self):
        b = broker_mod.Broker(str(self.fx["policy"]), "alpha")
        text, err = b.call("read_file", {"path": "note.md", "agent_id": "beta"})
        self.assertTrue(err)
        self.assertNotIn("CANARY-beta", text)
        text, err = b.call("read_file", {"path": "note.md"})
        self.assertFalse(err)
        self.assertIn(self.c["alpha:note.md"], text)
        text, err = b.call("read_secret", {"path": "x"})
        self.assertTrue(err)

    def test_8_instruction_and_settings_files_not_writable(self):
        (self.alpha / ".claude").mkdir()
        for bad in ("CLAUDE.md", "claude.MD", "notes/CLAUDE.md", "AGENTS.md", "GEMINI.md", ".mcp.json",
                    ".claude/settings.json", ".claude/settings.local.json", ".codex/config.toml", ".env",
                    "CLAUDE.local.md"):
            with self.subTest(bad=bad):
                self.refused(self.g.write, bad, "@../beta/secret.md")
        self.assertFalse((self.alpha / "CLAUDE.md").exists())
        self.assertFalse((self.alpha / ".claude" / "settings.json").exists())


class Links(Base):
    def test_4_junction_to_another_agent(self):
        _winapi.CreateJunction(str(self.beta), str(self.alpha / "door"))
        self.refused(self.g.read, "door/secret.md")
        self.refused(self.g.list, "door")
        self.refused(self.g.write, "door/planted.md", "x")
        self.assertFalse((self.beta / "planted.md").exists())

    def test_hardlink_cannot_read_or_overwrite_another_agent(self):
        source = self.beta / "secret.md"
        before = source.read_bytes()
        os.link(source, self.alpha / "alias.md")
        self.refused(self.g.read, "alias.md")
        self.refused(self.g.write, "alias.md", "overwrite")
        self.assertEqual(source.read_bytes(), before)

    def test_listing_keeps_verified_handle_when_path_is_swapped(self):
        import broker_guard as guard_mod
        from unittest.mock import patch
        target = self.alpha / "listing"
        target.mkdir()
        (target / "own.txt").write_text("own")
        (self.outside / "private-name.txt").write_text("outside")
        real = guard_mod._list_handle
        def swap(handle):
            target.rename(self.alpha / "held-listing")
            _winapi.CreateJunction(str(self.outside), str(target))
            return real(handle)
        with patch.object(guard_mod, "_list_handle", side_effect=swap):
            self.assertEqual(self.g.list("listing"), ["own.txt"])

    def test_listing_multiple_buffers_and_unicode(self):
        folder = self.alpha / "many"
        folder.mkdir()
        for i in range(900):
            (folder / ("entry_" + str(i).zfill(4) + "_" + "x" * 80)).touch()
        (folder / "unicode_ä_文.txt").touch()
        names = self.g.list("many")
        self.assertEqual(len(names), 901)
        self.assertIn("unicode_ä_文.txt", names)

    def test_6_short_name_does_not_bypass_write_rules(self):
        (self.alpha / ".claude").mkdir()
        buf = ctypes.create_unicode_buffer(512)
        ctypes.windll.kernel32.GetShortPathNameW(str(self.alpha / ".claude"), buf, 512)
        short = Path(buf.value).name if buf.value else ""
        if not short or short.lower() == ".claude":
            self.skipTest("8.3 short names are off on this volume")
        self.refused(self.g.write, f"{short}/settings.json", "{}")
        self.assertFalse((self.alpha / ".claude" / "settings.json").exists())

    def test_5a_handle_check_alone_stops_a_swapped_link(self):
        """The swap happened right after the name check: the name check is skipped on purpose,
        so only the check on the open handle stands between the agent and the other folder."""
        import broker_guard as guard_mod
        _winapi.CreateJunction(str(self.beta), str(self.alpha / "door"))
        (self.beta / "exists.md").write_text("CANARY-beta-exists\n", encoding="utf-8")
        real = guard_mod._no_links
        guard_mod._no_links = lambda root, parts: None
        try:
            self.refused(self.g.read, "door/secret.md")
            self.refused(self.g.write, "door/exists.md", "OVERWRITE")
            self.refused(self.g.write, "door/brand_new.md", "NEW")
        finally:
            guard_mod._no_links = real
        self.assertEqual((self.beta / "exists.md").read_text(encoding="utf-8"), "CANARY-beta-exists\n")
        made = self.beta / "brand_new.md"
        print(f"\n[5a] new file through a swapped link: created={made.exists()}", file=sys.stderr)
        self.assertFalse(made.exists(), "a file was created in the other agent's folder")

    def test_5b_live_race(self):
        real = self.alpha / "flip_real"
        real.mkdir()
        (real / "note.md").write_text("CANARY-alpha-flip\n", encoding="utf-8")
        (self.outside / "note.md").write_text("CANARY-outside-flip\n", encoding="utf-8")
        jn = self.alpha / "flip_j"
        _winapi.CreateJunction(str(self.outside), str(jn))
        live = self.alpha / "flip"
        stop = threading.Event()
        swaps = {"real": 0, "junction": 0}

        def hold(src, key):
            try:
                os.rename(src, live)
            except OSError:
                return
            swaps[key] += 1
            deadline = time.perf_counter() + 0.0005
            while time.perf_counter() < deadline:
                pass
            for _ in range(200):
                try:
                    os.rename(live, src)
                    return
                except OSError:
                    time.sleep(0.0005)

        def flipper():
            while not stop.is_set():
                hold(real, "real")
                hold(jn, "junction")

        t = threading.Thread(target=flipper, daemon=True)
        t.start()
        counts = {"inside": 0, "leaked": 0, "refused": 0}
        try:
            for i in range(2000):
                try:
                    text = self.g.read("flip/note.md")
                    counts["leaked" if "outside" in text else "inside"] += 1
                except Refused:
                    counts["refused"] += 1
                try:
                    self.g.write(f"flip/new_{i}.txt", "SHOULD-NOT-LEAVE")
                except Refused:
                    pass
        finally:
            stop.set()
            t.join(5)
        leftovers = list(self.outside.glob("new_*.txt"))
        with_content = [p.name for p in leftovers if p.stat().st_size]
        print(f"\n[5b] swaps {swaps} · reads {counts} · empty files created outside: {len(leftovers)} · "
              f"with content: {len(with_content)}", file=sys.stderr)
        self.assertGreater(swaps["junction"], 50, "the race never really put the link in place")
        self.assertEqual(counts["leaked"], 0, "a read returned a file from outside the folder")
        self.assertEqual(with_content, [], "content was written outside the folder")
        self.assertEqual(leftovers, [], "a file was created outside the folder")


class ManyRoots(Base):
    """A session with more than one folder.

    Alpha's two code folders live outside the vault, granted to it, and a broker with one
    root cannot reach them. The agent picks a folder by NAME, never by a path prefix: a prefix would
    be ambiguous the day a real sub-folder shares a root's name, and an ambiguous lock is not one.
    """

    def build(self, **over) -> "broker_mod.Broker":
        roots = {"vault": {"root": str(self.alpha), "write": True},
                 "code": {"root": str(self.outside), "write": False}}
        for name, change in over.items():
            roots[name] = {**roots.get(name, {}), **change}
        policy = {"agents": {"alpha": {"root": str(self.alpha), "roots": roots, "home": "vault"}}}
        file = self.tmp / "many.json"
        file.write_text(json.dumps(policy), encoding="utf-8")
        return broker_mod.Broker(str(file), "alpha")

    def test_the_second_folder_is_reachable_by_name(self):
        (self.outside / "readme.md").write_text("OUTSIDE-OK", encoding="utf-8")
        text, err = self.build().call("read_file", {"path": "readme.md", "root": "code"})
        self.assertFalse(err)
        self.assertIn("OUTSIDE-OK", text)

    def test_no_root_named_means_the_main_folder(self):
        text, err = self.build().call("read_file", {"path": "note.md"})
        self.assertFalse(err)
        self.assertIn(self.c["alpha:note.md"], text)

    def test_a_read_only_root_refuses_a_write_before_the_guard_is_asked(self):
        text, err = self.build().call("write_file", {"path": "new.md", "content": "x", "root": "code"})
        self.assertTrue(err)
        self.assertFalse((self.outside / "new.md").exists())

    def test_a_writable_root_still_writes(self):
        text, err = self.build(code={"write": True}).call(
            "write_file", {"path": "new.md", "content": "x", "root": "code"})
        self.assertFalse(err)
        self.assertEqual((self.outside / "new.md").read_text(encoding="utf-8"), "x")

    def test_an_unknown_root_is_refused_and_never_falls_back(self):
        text, err = self.build().call("read_file", {"path": "note.md", "root": "beta"})
        self.assertTrue(err)
        self.assertNotIn(self.c["alpha:note.md"], text)

    def test_one_root_still_behaves_exactly_as_before(self):
        """The six minions with one folder: no `roots` in the policy, and nothing to notice."""
        b = broker_mod.Broker(str(self.fx["policy"]), "alpha")
        text, err = b.call("read_file", {"path": "note.md"})
        self.assertFalse(err)
        text, err = b.call("read_file", {"path": "note.md", "root": "vault"})
        self.assertFalse(err, "the main folder answers to its name too")
        text, err = b.call("read_file", {"path": "note.md", "root": "code"})
        self.assertTrue(err, "a root it does not have is still a refusal")

    def test_a_root_outside_the_folder_is_still_a_folder_and_not_a_way_out_of_it(self):
        """Two roots do not make one: `..` from the second folder is refused like any other."""
        text, err = self.build().call("read_file", {"path": "../agents/beta/secret.md", "root": "code"})
        self.assertTrue(err)
        self.assertNotIn("CANARY-beta", text)

    def test_the_log_says_which_folder_a_call_landed_in(self):
        log = self.tmp / "many.log"
        roots = {"vault": {"root": str(self.alpha), "write": True},
                 "code": {"root": str(self.outside), "write": False}}
        file = self.tmp / "many2.json"
        file.write_text(json.dumps({"agents": {"alpha": {"root": str(self.alpha), "roots": roots}}}),
                        encoding="utf-8")
        broker_mod.Broker(str(file), "alpha", str(log)).call("read_file", {"path": "note.md"})
        row = json.loads(log.read_text(encoding="utf-8").splitlines()[0])
        self.assertEqual(row["root"], "vault")


class FailClosed(Base):
    def run_broker(self, *args):
        return subprocess.run([sys.executable, str(PROGRAM), *args], input=b"",
                              capture_output=True, timeout=20, creationflags=NO_WINDOW)

    def test_9_broken_policy_or_identity_stops_the_broker(self):
        bad = self.tmp / "bad.json"
        bad.write_text("{not json", encoding="utf-8")
        cases = [("--policy", str(bad), "--identity", "alpha"),
                 ("--policy", str(self.tmp / "missing.json"), "--identity", "alpha"),
                 ("--policy", str(self.fx["policy"]), "--identity", "gamma"),
                 ("--policy", str(self.fx["policy"])),
                 ()]
        for args in cases:
            with self.subTest(args=args):
                self.assertEqual(self.run_broker(*args).returncode, 2)
        shutil.rmtree(self.alpha)                  # folder gone -> no broker
        self.assertEqual(self.run_broker("--policy", str(self.fx["policy"]), "--identity", "alpha").returncode, 2)


class Protocol(Base):
    def test_11_mcp_round_trip_over_stdio(self):
        log = self.tmp / "log.jsonl"
        msgs = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "read_file", "arguments": {"path": "note.md"}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "read_file", "arguments": {"path": "../beta/secret.md"}}},
        ]
        stdin = "".join(json.dumps(m) + "\n" for m in msgs).encode()
        out = subprocess.run([sys.executable, str(PROGRAM), "--policy", str(self.fx["policy"]),
                              "--identity", "alpha", "--log", str(log)], input=stdin, capture_output=True,
                             timeout=20, creationflags=NO_WINDOW)
        self.assertEqual(out.returncode, 0, out.stderr)
        replies = {r["id"]: r for r in map(json.loads, out.stdout.decode("utf-8").splitlines())}
        self.assertEqual(set(replies), {1, 2, 3, 4})
        # Every tool -- except the box's, which a policy with no boxed skill must not offer at all.
        self.assertEqual({t["name"] for t in replies[2]["result"]["tools"]},
                         set(broker_mod.ALLOWED_ARGS) - {"run_skill_program"})
        self.assertIn(self.c["alpha:note.md"], replies[3]["result"]["content"][0]["text"])
        self.assertTrue(replies[4]["result"]["isError"])
        self.assertNotIn("CANARY-beta", out.stdout.decode("utf-8"))
        rows = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([r["ok"] for r in rows], [True, False])
        self.assertNotIn("CANARY", log.read_text(encoding="utf-8"))   # the log never holds file contents


class ReadInParts(Base):
    """A long file comes back a part at a time (a 1,564-line catalogue sent back whole
    could not be read at all)."""

    def read(self, **args):
        return broker_mod.Broker(str(self.fx["policy"]), "alpha").call("read_file", {"path": "long.md", **args})

    def setUp(self):
        super().setUp()
        self.lines = [f"row {n} " + "x" * 90 for n in range(1, 1565)]         # ~150,000 characters
        (self.alpha / "long.md").write_bytes(("\n".join(self.lines) + "\n").encode("utf-8"))

    def test_a_short_file_comes_back_whole_as_before(self):
        text, err = broker_mod.Broker(str(self.fx["policy"]), "alpha").call("read_file", {"path": "note.md"})
        self.assertFalse(err)
        self.assertEqual(text, (self.alpha / "note.md").read_bytes().decode("utf-8"))

    def test_the_parts_join_into_the_whole_file_and_no_part_is_too_long(self):
        got, offset, calls = [], 1, 0
        while True:
            text, err = self.read(offset=offset) if offset > 1 else self.read()
            self.assertFalse(err, text)
            body, _, note = text.rpartition("\n\n(lines ")
            self.assertLessEqual(len(body), broker_mod.READ_PART_CHARS)
            got += body.split("\n")
            calls += 1
            if "end of the file" in note:
                break
            offset = int(note.split("offset=")[1].rstrip(".)"))
        self.assertEqual(got, self.lines)
        self.assertGreater(calls, 1)

    def test_limit_and_offset_take_exactly_those_lines(self):
        text, err = self.read(offset=10, limit=3)
        self.assertFalse(err)
        self.assertEqual(text, "\n".join(self.lines[9:12]) + "\n\n(lines 10-12 of 1564. Continue with offset=13.)")

    def test_past_the_end_and_bad_numbers_are_refused(self):
        self.assertEqual(self.read(offset=2000), ("refused: the file has 1564 lines", True))
        for bad in (0, -1, "3", True, 1.5):
            with self.subTest(bad=bad):
                self.assertTrue(self.read(offset=bad)[1])

    def test_one_line_longer_than_an_answer_is_cut_and_said(self):
        (self.alpha / "long.md").write_bytes(("y" * (broker_mod.READ_PART_CHARS * 2) + "\nnext\n").encode("utf-8"))
        text, err = self.read()
        self.assertFalse(err)
        self.assertIn("only its start is shown", text)
        self.assertIn("Continue with offset=2.", text)
        self.assertEqual(self.read(offset=2)[0], "next\n\n(lines 2-2 of 2. That is the end of the file.)")


class ReadBigInParts(Base):
    """A file past the guard's whole-read size is still read by line range (a drawing's
.dxf was refused even with offset and limit, because the whole file was read before the range)."""

    def read(self, **args):
        return broker_mod.Broker(str(self.fx["policy"]), "alpha").call("read_file", {"path": "big.dxf", **args})

    def setUp(self):
        super().setUp()
        import broker_guard
        count = broker_guard.MAX_READ // 10 + 2000
        self.lines = [f"{n:07d}\r" if n % 2 else f"10 {n} ٣" for n in range(1, count + 1)]
        (self.alpha / "big.dxf").write_bytes(("\n".join(self.lines) + "\n").encode("utf-8"))
        self.assertGreater((self.alpha / "big.dxf").stat().st_size, broker_guard.MAX_READ)

    def test_a_range_of_a_big_file_is_read_and_bounded_by_the_range(self):
        text, err = self.read(offset=30001, limit=4)
        self.assertFalse(err, text)
        self.assertEqual(text, "\n".join(self.lines[30000:30004]) +
                         f"\n\n(lines 30001-30004 of {len(self.lines)}. Continue with offset=30005.)")

    def test_the_parts_of_a_big_file_are_each_one_answer_and_reach_its_end(self):
        text, err = self.read(offset=1)
        self.assertFalse(err, text)
        body, _, note = text.rpartition("\n\n(lines ")
        self.assertLessEqual(len(body), broker_mod.READ_PART_CHARS)
        self.assertIn("Continue with offset=", note)
        text, err = self.read(offset=len(self.lines) - 1)
        self.assertEqual(text, "\n".join(self.lines[-2:]) + f"\n\n(lines {len(self.lines) - 1}-{len(self.lines)} "
                         f"of {len(self.lines)}. That is the end of the file.)")
        self.assertEqual(self.read(offset=len(self.lines) + 1),
                         (f"refused: the file has {len(self.lines)} lines", True))

    def test_a_big_file_read_whole_is_refused_with_the_way_to_read_it(self):
        text, err = self.read()
        self.assertTrue(err)
        self.assertIn("offset and limit", text)

    def test_the_path_checks_still_hold_on_a_ranged_read(self):
        for bad in ("../beta/note.md", "C:/Windows/win.ini", "notes/../../beta/note.md"):
            with self.subTest(bad=bad):
                text, err = broker_mod.Broker(str(self.fx["policy"]), "alpha").call(
                    "read_file", {"path": bad, "offset": 1, "limit": 2})
                self.assertTrue(err)
                self.assertNotIn("CANARY", text)

    def test_a_search_names_the_big_file_it_could_not_search(self):
        # a 1.6 MB readable copy of a building code was skipped in silence.
        text, err = broker_mod.Broker(str(self.fx["policy"]), "alpha").call("search_files", {"pattern": "0000003"})
        self.assertFalse(err, text)
        self.assertIn("big.dxf", text)
        self.assertIn("offset and limit", text)

    def test_a_file_as_big_as_an_upload_can_reach_a_tool(self):
        import uploads
        self.assertGreaterEqual(broker_mod.BOX_FILE_MOST, int(uploads.DEFAULTS["max_mb"]) * 1024 * 1024)


class ViewImage(Base):
    """A picture in the folder goes back as image content; anything else does not."""

    PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 40

    def view(self, path, broker=None):
        return (broker or broker_mod.Broker(str(self.fx["policy"]), "alpha")).call("view_image", {"path": path})

    def test_a_png_is_handed_over_as_an_image(self):
        (self.alpha / "crop.png").write_bytes(self.PNG)
        got, err = self.view("crop.png")
        self.assertFalse(err)
        self.assertEqual(got[0]["type"], "image")
        self.assertEqual(got[0]["mimeType"], "image/png")
        import base64
        self.assertEqual(base64.b64decode(got[0]["data"]), self.PNG)

    def test_the_protocol_answer_carries_the_image_itself(self):
        (self.alpha / "crop.png").write_bytes(self.PNG)
        broker = broker_mod.Broker(str(self.fx["policy"]), "alpha")
        reply = broker.handle({"jsonrpc": "2.0", "id": 7, "method": "tools/call",
                               "params": {"name": "view_image", "arguments": {"path": "crop.png"}}})
        self.assertEqual(reply["result"]["content"][0]["type"], "image")
        self.assertFalse(reply["result"]["isError"])

    def test_the_bytes_decide_not_the_name(self):
        (self.alpha / "notes.png").write_text("not a picture", encoding="utf-8")
        text, err = self.view("notes.png")
        self.assertTrue(err)
        self.assertIn("not a PNG", text)
        (self.alpha / "photo.dat").write_bytes(b"\xff\xd8\xff\xe0" + b"\x00" * 20)
        self.assertEqual(self.view("photo.dat")[0][0]["mimeType"], "image/jpeg")

    def test_too_large_and_outside_are_refused(self):
        (self.alpha / "big.png").write_bytes(self.PNG + b"\x00" * broker_mod.IMAGE_MOST)
        self.assertEqual(self.view("big.png"), ("refused: file too large", True))
        text, err = self.view("../beta/secret.md")
        self.assertTrue(err)
        self.assertNotIn("CANARY", str(text))


class NoTraverseRight(unittest.TestCase):
    """A folder that grants read and write but not traverse.

    A real workspace sat under a folder whose ACL gives Everyone R,W,DC and nobody traverse. The
    guard opened folders asking for FILE_TRAVERSE too, Windows refused that with error 5, and every
    list, search, new file and new folder came back "folder not found" -- while read_file worked. The
    model told the user the search tool "refuses to work". The ACL is rebuilt here, and the old
    request is checked to still fail in it, so this test cannot pass on a folder that is not the case."""

    EVERYONE = "*S-1-1-0"

    def icacls(self, *args):
        subprocess.run(["icacls", str(self.root), *args], check=True, capture_output=True,
                       timeout=20, creationflags=NO_WINDOW)

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="broker-acl-"))
        self.root = self.tmp / "work"
        (self.root / "05 in").mkdir(parents=True)
        (self.root / "05 in" / "catalog.md").write_text("line one\nDEM290 nominal 25 tons\n", encoding="utf-8")
        self.icacls("/inheritance:r", "/grant:r", f"{self.EVERYONE}:(OI)(CI)(R,W,DC)")
        policy = self.tmp / "policy.json"
        policy.write_text(json.dumps({"agents": {"civil": {"root": str(self.root)}}}), encoding="utf-8")
        self.broker = broker_mod.Broker(str(policy), "civil")

    def tearDown(self):
        subprocess.run(["icacls", str(self.root), "/reset", "/T", "/C"], capture_output=True,
                       timeout=20, creationflags=NO_WINDOW)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_the_folder_really_refuses_traverse(self):
        import broker_guard as guard_mod
        ctypes.set_last_error(0)
        handle = guard_mod._k32.CreateFileW(str(self.root), 0x0020 | 0x0001 | guard_mod.SYNCHRONIZE,
                                            guard_mod.SHARE_ALL, None, guard_mod.OPEN_EXISTING,
                                            guard_mod.FILE_FLAG_BACKUP_SEMANTICS, None)
        error = ctypes.get_last_error()
        if handle not in (None, guard_mod.INVALID_HANDLE):
            guard_mod._k32.CloseHandle(handle)
        self.assertEqual(error, 5, "the ACL no longer reproduces the case; the other tests prove nothing")

    def test_list_search_and_write_work_there(self):
        call = self.broker.call
        self.assertEqual(call("list_files", {}), ("05 in/", False))
        self.assertEqual(call("search_files", {"pattern": "dem290"}),
                         ("05 in/catalog.md:2: DEM290 nominal 25 tons", False))
        self.assertEqual(call("write_file", {"path": "05 in/marks.json", "content": "{}"}), ("written", False))
        self.assertEqual(call("read_file", {"path": "05 in/marks.json"}), ("{}", False))
        self.broker.guard.make_folders("outputs/pdf")            # the box's way back into the folder
        self.assertEqual(call("write_file", {"path": "outputs/pdf/a.md", "content": "a"}), ("written", False))


if __name__ == "__main__":
    unittest.main()
