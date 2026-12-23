"""A newer engine, installed only on their press (engine_updates.py).

Nothing here installs, and no registry is asked: the version checks are pure, the command is only
built, and the hub's refusals are decided before anything runs. The routes are asked of the real
server with a version that was never offered -- refused before any install.

Run with: python -m unittest tests.test_engine_updates
"""
from __future__ import annotations

import http.client
import json
import sys
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import engine_updates  # noqa: E402
import hub as hub_module  # noqa: E402
from tests.lang_fixture import in_arabic  # noqa: E402

setUpModule = in_arabic


class Versions(unittest.TestCase):
    def test_newer(self):
        self.assertTrue(engine_updates.newer("0.153.4", "0.156.1"))
        self.assertTrue(engine_updates.newer("0.2.158", "0.2.159"))
        self.assertFalse(engine_updates.newer("0.2.158", "0.2.158"))
        self.assertFalse(engine_updates.newer("0.156.1", "0.153.4"))
        self.assertTrue(engine_updates.newer("0.9.9", "0.10.0"), "by number, not by letter")

    def test_nothing_is_newer_than_what_cannot_be_read(self):
        self.assertFalse(engine_updates.newer("", "1.0.0"))
        self.assertFalse(engine_updates.newer("1.0.0", ""))
        self.assertFalse(engine_updates.newer("1.0.0", "2.0.0; echo hi"))


class Command(unittest.TestCase):
    def test_pinned_to_the_exact_version(self):
        cmd = engine_updates.command("claude", "0.2.159")
        self.assertEqual(cmd[-1], "claude-agent-sdk==0.2.159")
        self.assertEqual(cmd[1:4], ["-m", "pip", "install"])
        if engine_updates.shutil.which("npm"):
            self.assertEqual(engine_updates.command("codex", "0.156.1")[-3:],
                             ["install", "-g", "@openai/codex@0.156.1"])

    def test_a_version_that_is_not_a_version_builds_nothing(self):
        for bad in ("", "latest", "1.0 && del", "--index-url=http://x", "0.2.159 extra"):
            self.assertIsNone(engine_updates.command("claude", bad), bad)
            self.assertIsNone(engine_updates.command("codex", bad), bad)

    def test_pip_is_never_allowed_to_build_the_sdk(self):
        # 0.2.160 had no Windows wheel, pip built it from source without the engine inside,
        # and every Claude minion stopped.
        cmd = engine_updates.command("claude", "0.2.159")
        self.assertIn("--only-binary", cmd)
        self.assertEqual(cmd[cmd.index("--only-binary") + 1], ":all:")

    def test_a_release_without_a_wheel_for_this_machine_is_not_offered(self):
        real = engine_updates.sys.platform
        self.addCleanup(lambda: setattr(engine_updates.sys, "platform", real))
        engine_updates.sys.platform = "win32"
        only_mac_linux = [{"filename": "claude_agent_sdk-0.2.160-py3-none-macosx_11_0_arm64.whl"},
                          {"filename": "claude_agent_sdk-0.2.160-py3-none-manylinux_2_17_x86_64.whl"},
                          {"filename": "claude_agent_sdk-0.2.160.tar.gz"}]
        self.assertFalse(engine_updates.has_wheel_here(only_mac_linux))
        self.assertTrue(engine_updates.has_wheel_here(
            only_mac_linux + [{"filename": "claude_agent_sdk-0.2.159-py3-none-win_amd64.whl"}]))

    def test_an_unknown_engine_builds_nothing(self):
        self.assertIsNone(engine_updates.command("antigravity", "1.0.0"))


class Steps(unittest.TestCase):
    """The notice's bar: pip's raw lines read as they come; nothing really installs."""

    def run_with(self, lines, code=0, after="0.2.159"):
        class Fake:
            def __init__(self, *a, **k):
                self.stdout, self.returncode = iter(lines), None
            def wait(self):
                self.returncode = code
            def poll(self):
                return self.returncode
        real = (engine_updates.subprocess.Popen, engine_updates.installed)
        engine_updates.subprocess.Popen = Fake
        engine_updates.installed = lambda e: after
        self.addCleanup(lambda: (setattr(engine_updates.subprocess, "Popen", real[0]),
                                 setattr(engine_updates, "installed", real[1])))
        heard = []
        out = engine_updates.install("claude", "0.2.159", lambda *a: heard.append(a))
        return out, heard

    def test_bytes_then_install_are_heard(self):
        out, heard = self.run_with(["Collecting claude-agent-sdk==0.2.159\n", "Progress 0 of 1000\n",
                                    "Progress 500 of 1000\n", "Progress 1000 of 1000\n",
                                    "Installing collected packages: claude-agent-sdk\n", "Successfully installed\n"])
        self.assertTrue(out["ok"])
        self.assertEqual(heard, [("download", 0, 0), ("download", 0, 1000), ("download", 500, 1000),
                                 ("download", 1000, 1000), ("install", 0, 0)])

    def test_a_failure_says_the_last_line_not_a_progress_line(self):
        out, _ = self.run_with(["Progress 10 of 1000\n", "ERROR: no space left\n", "Progress 20 of 1000\n"],
                               code=1, after="0.2.158")
        self.assertFalse(out["ok"])
        self.assertEqual(out["detail"], "ERROR: no space left")

    def test_pip_here_counts_bytes(self):
        # The program's own pip: without the raw lines the bar would never move for Claude.
        self.assertTrue(engine_updates.pip_says_bytes())
        self.assertIn("raw", engine_updates.command("claude", "0.2.159"))


class CodexBytes(unittest.TestCase):
    """An update of Codex: npm
    prints no bytes. They are counted from the file growing in npm's tmp folder; nothing downloads here."""

    def setUp(self):
        import tempfile
        self.tmp = Path(tempfile.mkdtemp())

    def write(self, name, head, size):
        (self.tmp / name).write_bytes(head + b"\0" * (size - len(head)))

    def test_the_package_is_the_gzip_file_not_the_metadata(self):
        self.write("json-1", b"{\"name\"", 900)        # the registry's document: bigger, and not the download
        self.write("pkg-1", engine_updates.GZIP, 300)
        self.assertEqual(300, engine_updates.coming_down(self.tmp))

    def test_bytes_while_it_comes_then_the_install_once_it_is_whole(self):
        heard, stop = [], threading.Event()
        self.write("pkg-1", engine_updates.GZIP, 100)
        grows = iter([600, 600, 1000])

        def step(*a):
            heard.append(a)
            size = next(grows, None)               # npm writes some more before the next look
            if size:
                self.write("pkg-1", engine_updates.GZIP, size)
        engine_updates.npm_watch(stop, step, lambda: 1000, lambda: self.tmp, every=0)
        self.assertEqual([("download", 100, 1000), ("download", 600, 1000), ("download", 600, 1000),
                          ("install", 0, 0)], heard)

    def test_never_backwards_when_the_file_is_filed_away(self):
        heard, stop = [], threading.Event()
        self.write("pkg-1", engine_updates.GZIP, 700)

        def step(*a):
            heard.append(a)
            (self.tmp / "pkg-1").unlink(missing_ok=True)   # cacache moved it out of tmp
            if len(heard) == 2:
                stop.set()
        engine_updates.npm_watch(stop, step, lambda: 1000, lambda: self.tmp, every=0)
        self.assertEqual([("download", 700, 1000), ("download", 700, 1000)], heard)

    def test_gone_near_the_end_is_whole(self):
        # Live the last look saw 161.8 of 162.6 MB, then the file was filed away -- and the bar
        # sat on 99 % "downloading" while npm unpacked.
        heard = []
        self.write("pkg-1", engine_updates.GZIP, 995)

        def step(*a):
            heard.append(a)
            (self.tmp / "pkg-1").unlink(missing_ok=True)
        engine_updates.npm_watch(threading.Event(), step, lambda: 1000, lambda: self.tmp, every=0)
        self.assertEqual([("download", 995, 1000), ("install", 0, 0)], heard)

    def test_no_size_or_no_folder_says_nothing(self):
        heard = []
        engine_updates.npm_watch(threading.Event(), heard.append, lambda: 0, lambda: self.tmp, every=0)
        engine_updates.npm_watch(threading.Event(), heard.append, lambda: 1000, lambda: None, every=0)
        self.assertEqual([], heard)

    def test_codex_install_starts_the_watch_and_stops_it_at_the_end(self):
        started = []
        real = (engine_updates.npm_watch, engine_updates.subprocess.Popen, engine_updates.installed,
                engine_updates.command)
        engine_updates.npm_watch = lambda stop, *a: started.append(stop)

        class Fake:
            def __init__(self, *a, **k):
                self.stdout, self.returncode = iter(["changed 1 package in 30s\n"]), None
            def wait(self):
                self.returncode = 0
        engine_updates.subprocess.Popen = Fake
        engine_updates.installed = lambda e: "0.160.0"
        engine_updates.command = lambda e, v: ["npm", "install", "-g", f"@openai/codex@{v}"]
        self.addCleanup(lambda: (setattr(engine_updates, "npm_watch", real[0]),
                                 setattr(engine_updates.subprocess, "Popen", real[1]),
                                 setattr(engine_updates, "installed", real[2]),
                                 setattr(engine_updates, "command", real[3])))
        heard = []
        out = engine_updates.install("codex", "0.160.0", lambda *a: heard.append(a))
        for worker in threading.enumerate():
            if worker.name == "npm-bytes":
                worker.join(2)
        self.assertTrue(out["ok"])
        self.assertEqual(1, len(started))
        self.assertTrue(started[0].is_set())
        self.assertEqual([("download", 0, 0), ("install", 0, 0)], heard)


class UserPress(unittest.TestCase):
    """The press covers the version shown, and waits for quiet."""

    def stub(self, offered=None, busy=False, auto=None, results=None):
        installed = []
        stub = SimpleNamespace(updates={k: dict(v) for k, v in (offered or {}).items()},
                               _settling=threading.Lock(),
                               _engine_use=threading.Condition(), _installing=set(),
                               _engine_users={e: 0 for e in hub_module.Hub.PLAN_ENGINES},
                               PLAN_ENGINES=hub_module.Hub.PLAN_ENGINES,
                               minions={"m": SimpleNamespace(name="M")}, _driver_of=lambda m: "codex",
                               runs=SimpleNamespace(active=lambda: ["run"] if busy else []),
                               publish=lambda *a, **k: stub.published.append((a, k)),
                               published=[], refresh_models=lambda: None,
                               refresh_plan=lambda *a, **k: None, auto_updates=lambda: auto)
        stub._start_install = lambda e, v, by: hub_module.Hub._start_install(stub, e, v, by)
        real = engine_updates.install_or_back

        def fake(engine, version, before, **_):
            installed.append((engine, version))
            return (results or {}).get(engine, {"ok": True})
        engine_updates.install_or_back = fake
        self.addCleanup(lambda: setattr(engine_updates, "install_or_back", real))
        return stub, installed

    def settle(self):
        for thread in threading.enumerate():
            if thread.name.startswith("install-"):
                thread.join(5)

    def test_a_version_not_offered_is_refused(self):
        stub, installed = self.stub({"codex": {"latest": "0.156.1"}})
        self.assertFalse(hub_module.Hub.apply_update(stub, "codex", "0.157.0")["ok"])
        self.assertFalse(hub_module.Hub.apply_update(stub, "claude", "0.156.1")["ok"])
        self.assertEqual(installed, [])

    def test_nothing_installs_while_a_minion_works(self):
        stub, installed = self.stub({"codex": {"latest": "0.156.1"}}, busy=True)
        out = hub_module.Hub.apply_update(stub, "codex", "0.156.1")
        self.assertFalse(out["ok"])
        self.assertIn("يعمل وكيل", out["error"])
        self.assertEqual(installed, [])

    def test_the_offered_version_installs(self):
        stub, installed = self.stub({"codex": {"latest": "0.156.1"}})
        self.assertTrue(hub_module.Hub.apply_update(stub, "codex", "0.156.1")["ok"])
        self.settle()
        self.assertEqual(installed, [("codex", "0.156.1")])
        self.assertNotIn("codex", stub.updates)

    def test_both_engines_install_side_by_side(self):
        # two update notices, both pressed -- the second was refused.
        gate = threading.Event()
        stub, installed = self.stub({"codex": {"latest": "0.156.1"}, "claude": {"latest": "0.2.0"}})
        engine_updates.install_or_back = lambda e, v, b, **_: (gate.wait(5), installed.append(e), {"ok": True})[2]
        self.assertTrue(hub_module.Hub.apply_update(stub, "codex", "0.156.1")["ok"])
        self.assertTrue(hub_module.Hub.apply_update(stub, "claude", "0.2.0")["ok"])
        twice = hub_module.Hub.apply_update(stub, "codex", "0.156.1")
        self.assertFalse(twice["ok"], "the same engine pressed again while it installs")
        gate.set()
        self.settle()
        self.assertEqual(sorted(installed), ["claude", "codex"])
        self.assertEqual(stub.updates, {})

    def test_a_turn_waits_while_its_engine_installs(self):
        #: "no minion works" was asked before the install, and a turn could start after it.
        gate, leased = threading.Event(), []
        stub, installed = self.stub({"codex": {"latest": "0.156.1"}})
        engine_updates.install_or_back = lambda e, v, b, **_: (gate.wait(5), installed.append(e), {"ok": True})[2]
        self.assertTrue(hub_module.Hub.apply_update(stub, "codex", "0.156.1")["ok"])
        turn = threading.Thread(target=lambda: leased.append(hub_module.Hub._use_engine(stub, "m")))
        turn.start()
        turn.join(0.3)
        self.assertEqual(leased, [], "the turn started on an engine being replaced")
        self.assertIn(("note",), [a for a, k in stub.published])
        gate.set()
        turn.join(5)
        self.assertEqual((leased, installed), (["codex"], ["codex"]))

    def test_no_install_while_a_turn_holds_the_engine(self):
        stub, installed = self.stub({"codex": {"latest": "0.156.1"}})
        self.assertEqual(hub_module.Hub._use_engine(stub, "m"), "codex")
        self.assertFalse(hub_module.Hub._start_install(stub, "codex", "0.156.1", "auto")["ok"])
        hub_module.Hub._done_with_engine(stub, "codex")
        self.assertTrue(hub_module.Hub._start_install(stub, "codex", "0.156.1", "auto")["ok"])
        self.settle()
        self.assertEqual(installed, [("codex", "0.156.1")])

    # ---- work in the background holds the engine too ---------------------------------------

    def background(self, stub):
        stub._engine_held = lambda e: hub_module.Hub._engine_held(stub, e)
        stub._use_engine = lambda m: hub_module.Hub._use_engine(stub, m)
        stub._done_with_engine = lambda e: hub_module.Hub._done_with_engine(stub, e)
        return stub

    def test_a_background_read_is_skipped_while_its_engine_installs(self):
        gate, read = threading.Event(), []
        stub, _ = self.stub({"codex": {"latest": "0.156.1"}})
        self.background(stub)
        stub._models_reader = lambda e: (lambda: read.append(e) or [])
        stub._plan_reader = lambda e: (lambda: read.append(e) or None)
        engine_updates.install_or_back = lambda e, v, b, **_: (gate.wait(5), {"ok": True})[1]
        hub_module.Hub.apply_update(stub, "codex", "0.156.1")
        hub_module.Hub._read_models(stub, "codex")
        hub_module.Hub._read_plan(stub, "codex")
        self.assertEqual(read, [], "an engine being replaced was started for a read")
        gate.set()
        self.settle()

    def test_the_install_reads_again_even_when_it_went_back(self):
        # What a skipped read did not see is made up after the install, whatever its outcome.
        again = []
        back = {"ok": False, "back": "0.150.0", "stayed": True}
        stub, _ = self.stub({"codex": {"latest": "0.156.1"}}, results={"codex": back})
        stub.refresh_models = lambda: again.append("models")
        stub.refresh_plan = lambda *a, **k: again.append("plan")
        hub_module.Hub.apply_update(stub, "codex", "0.156.1")
        self.settle()
        self.assertEqual(again, ["models", "plan"])

    def test_no_install_while_a_background_read_holds_the_engine(self):
        stub, installed = self.stub({"codex": {"latest": "0.156.1"}})
        self.background(stub)
        with hub_module.Hub._engine_held(stub, "codex") as held:
            self.assertTrue(held)
            self.assertFalse(hub_module.Hub._start_install(stub, "codex", "0.156.1", "auto")["ok"])
        self.assertTrue(hub_module.Hub._start_install(stub, "codex", "0.156.1", "auto")["ok"])
        self.settle()
        self.assertEqual(installed, [("codex", "0.156.1")])

    def test_compacting_waits_while_its_engine_installs(self):
        gate, compacted = threading.Event(), []
        stub, _ = self.stub({"codex": {"latest": "0.156.1"}})
        self.background(stub)
        released = threading.Event()
        stub.set_state = lambda *a: None
        stub.compact = lambda m, cid=None: compacted.append(dict(stub._engine_users))
        stub._moves = lambda m: threading.RLock()       # held with a move while it takes its conversation
        stub.convos = SimpleNamespace(active=lambda m: None)
        stub._settle = lambda m: None
        stub.context_size = lambda m: {}
        engine_updates.install_or_back = lambda e, v, b, **_: (gate.wait(5), {"ok": True})[1]
        hub_module.Hub.apply_update(stub, "codex", "0.156.1")
        hub_module.Hub._compact_behind(stub, "m", SimpleNamespace(release=released.set))
        released.wait(0.3)
        self.assertEqual(compacted, [], "compacted on an engine being replaced")
        gate.set()
        self.assertTrue(released.wait(5))
        self.assertEqual(compacted, [{"claude": 0, "codex": 1}], "and it held the engine while it ran")
        self.assertEqual(stub._engine_users["codex"], 0)

    def test_a_version_put_back_is_held_and_said(self):
        back = {"ok": False, "back": "0.150.0", "stayed": True}
        stub, _ = self.stub({"codex": {"latest": "0.156.1", "installed": "0.150.0"}}, results={"codex": back})
        hub_module.Hub.apply_update(stub, "codex", "0.156.1")
        self.settle()
        self.assertTrue(stub.updates["codex"]["held"])
        done = [k for a, k in stub.published if a == ("update-done",)][0]
        self.assertEqual((done["back"], done["stayed"], done["by"]), ("0.150.0", True, "press"))


class OnItsOwn(UserPress):
    """Once the user said yes: a day after it was first seen, when no minion works."""

    DAY = engine_updates.AUTO_AFTER

    def test_nothing_on_its_own_until_the_user_said_yes(self):
        for answer in (None, False):
            stub, installed = self.stub({"codex": {"latest": "1.0.0", "seen": 0}}, auto=answer)
            self.assertEqual(hub_module.Hub.auto_step(stub, now=10 * self.DAY), [])
            self.assertEqual(installed, [])

    def test_a_version_waits_a_day_from_when_it_was_seen(self):
        stub, installed = self.stub({"codex": {"latest": "1.0.0", "seen": 1000}}, auto=True)
        self.assertEqual(hub_module.Hub.auto_step(stub, now=1000 + self.DAY - 1), [])
        self.assertEqual(hub_module.Hub.auto_step(stub, now=1000 + self.DAY), ["codex"])
        self.settle()
        self.assertEqual(installed, [("codex", "1.0.0")])

    def test_not_while_a_minion_works_and_not_a_version_put_back(self):
        stub, installed = self.stub({"codex": {"latest": "1.0.0", "seen": 0}}, auto=True, busy=True)
        self.assertEqual(hub_module.Hub.auto_step(stub, now=2 * self.DAY), [])
        stub, installed = self.stub({"codex": {"latest": "1.0.0", "seen": 0, "held": True}}, auto=True)
        self.assertEqual(hub_module.Hub.auto_step(stub, now=2 * self.DAY), [])
        self.assertEqual(installed, [])


class FirstSeen(unittest.TestCase):
    """The wait counts from the first sight, and a restart does not start it again."""

    def test_the_same_version_keeps_its_time_a_new_one_starts_again(self):
        import tempfile
        folder = Path(tempfile.mkdtemp())
        stub = SimpleNamespace(UPDATES_SEEN=folder / "seen.json", _settling=threading.Lock())
        stub._updates_seen_path = lambda: hub_module.Hub._updates_seen_path(stub)
        first = hub_module.Hub._mark_seen(stub, "codex", "1.0.0")
        again = hub_module.Hub._mark_seen(stub, "codex", "1.0.0")
        self.assertEqual(first, again)
        (folder / "seen.json").write_text(json.dumps({"codex": {"version": "1.0.0", "at": 5.0}}))
        self.assertEqual(hub_module.Hub._mark_seen(stub, "codex", "1.0.0"), 5.0)
        self.assertNotEqual(hub_module.Hub._mark_seen(stub, "codex", "1.1.0"), 5.0)


class Back(unittest.TestCase):
    """An engine that does not run after its install is put back to what was there."""

    def calls(self, runs, fails=()):
        """`runs`: the versions that run once installed. `fails`: the versions whose install fails."""
        done = []
        real = (engine_updates.install, engine_updates.healthy)
        engine_updates.install = lambda e, v, *_: (done.append(v), {"ok": v not in fails, "version": v,
                                                                **({"error": "stopped"} if v in fails else {})})[1]
        engine_updates.healthy = lambda e, v: v in runs
        self.addCleanup(lambda: (setattr(engine_updates, "install", real[0]),
                                 setattr(engine_updates, "healthy", real[1])))
        return done

    def test_a_healthy_engine_stays(self):
        done = self.calls({"2.0.0"})
        self.assertTrue(engine_updates.install_or_back("codex", "2.0.0", "1.0.0")["ok"])
        self.assertEqual(done, ["2.0.0"])

    def test_an_engine_that_does_not_run_goes_back(self):
        done = self.calls({"1.0.0"})
        out = engine_updates.install_or_back("codex", "2.0.0", "1.0.0")
        self.assertEqual(done, ["2.0.0", "1.0.0"])
        self.assertEqual((out["ok"], out["back"], out["stayed"]), (False, "1.0.0", True))

    def test_nothing_to_go_back_to_is_said(self):
        done = self.calls(set())
        out = engine_updates.install_or_back("codex", "2.0.0", "")
        self.assertEqual(done, ["2.0.0"])
        self.assertEqual((out["ok"], out["stayed"]), (False, False))

    def test_a_failed_install_that_broke_the_engine_goes_back(self):
        #: pip or npm can stop half way, with files already changed.
        done = self.calls(set(), fails={"2.0.0"})
        engine_updates.healthy = lambda e, v: v == "1.0.0" and len(done) > 1   # runs again once put back
        out = engine_updates.install_or_back("codex", "2.0.0", "1.0.0")
        self.assertEqual(done, ["2.0.0", "1.0.0"])
        self.assertEqual((out["ok"], out["back"], out["stayed"], out["error"]), (False, "1.0.0", True, "stopped"))

    def test_a_failed_install_that_touched_nothing_is_left_alone(self):
        done = self.calls({"1.0.0"}, fails={"2.0.0"})
        out = engine_updates.install_or_back("codex", "2.0.0", "1.0.0")
        self.assertEqual(done, ["2.0.0"])
        self.assertEqual((out["ok"], out["error"]), (False, "stopped"))
        self.assertNotIn("back", out)

    def test_going_back_counts_only_when_what_came_back_runs(self):
        done = self.calls(set())
        out = engine_updates.install_or_back("codex", "2.0.0", "1.0.0")
        self.assertEqual(done, ["2.0.0", "1.0.0"])
        self.assertEqual((out["ok"], out["back"], out["stayed"]), (False, "1.0.0", False))


class TheEngineFile(unittest.TestCase):
    """What healthy() takes for Claude's engine: a file that starts, not a name."""

    def test_a_folder_named_like_the_engine_is_not_the_engine(self):
        import tempfile
        folder = Path(tempfile.mkdtemp())
        (folder / "claude.exe").mkdir()
        self.assertIsNone(engine_updates.bundled_engine(folder))
        (folder / "claude").write_bytes(b"")
        self.assertIsNone(engine_updates.bundled_engine(folder), "an empty file is not an engine")

    def test_a_file_that_does_not_start_is_not_healthy(self):
        import tempfile
        bad = Path(tempfile.mkdtemp()) / "claude.exe"
        bad.write_bytes(b"not a program")
        self.assertEqual(engine_updates.bundled_engine(bad.parent), bad)
        self.assertFalse(engine_updates.starts(bad))


class Routes(unittest.TestCase):
    """Asked of the real server the way the page asks."""

    @classmethod
    def setUpClass(cls) -> None:
        import server
        cls.panel = server.Panel(port=8951)
        cls.panel.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.panel.stop()

    def call(self, method, path, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.panel.port, timeout=10)
        head = {"Host": f"127.0.0.1:{self.panel.port}", "Content-Type": "application/json",
                "X-Minion-Token": self.panel.token, "Origin": self.panel.origin}
        conn.request(method, path, body=None if body is None else json.dumps(body), headers=head)
        res = conn.getresponse()
        out = res.status, res.read()
        conn.close()
        return out

    def test_the_models_answer_a_GET(self):
        status, raw = self.call("GET", "/api/models")
        self.assertEqual(status, 200)
        self.assertEqual(sorted(json.loads(raw)), ["models", "updates"])

    def test_an_update_never_offered_is_refused_before_anything_runs(self):
        status, raw = self.call("POST", "/api/update", {"engine": "codex", "version": "999.0.0"})
        self.assertEqual(status, 409)
        self.assertFalse(json.loads(raw)["ok"])

    def test_the_error_report_is_served_scrubbed(self):
        # the settings' copy button reads this; error_log.scrub cleans it.
        import error_log
        real = error_log.report
        error_log.report = lambda *a, **k: error_log.scrub(r"File C:\Users\somebody\x.py, line 3")
        self.addCleanup(lambda: setattr(error_log, "report", real))
        status, raw = self.call("GET", "/api/error-report")
        self.assertEqual(status, 200)
        self.assertNotIn("somebody", json.loads(raw)["text"])

    def test_their_answer_is_read_and_only_a_yes_or_no_is_kept(self):
        status, raw = self.call("GET", "/api/updates")
        self.assertEqual(status, 200)
        self.assertIn(json.loads(raw)["auto"], (True, False, None))
        for bad in ("yes", 1, None):
            status, _ = self.call("POST", "/api/updates", {"auto": bad})
            self.assertEqual(status, 400, bad)


if __name__ == "__main__":
    unittest.main()
