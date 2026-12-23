"""The box: a skill's program in an AppContainer, reached through the broker.

Three questions, as for every part of the lock: does it do its job, does it reach nothing outside its
room, and does the trust come from the panel rather than from the minion. Dummy files and a temporary
state folder only; the one AppContainer profile a live test makes is deleted when it ends.

Run with: python -m unittest tests.test_box
"""
from __future__ import annotations

import _winapi
import hashlib
import json
import os
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import box  # noqa: E402
import box_packages  # noqa: E402
import broker as broker_mod  # noqa: E402
import broker_policy  # noqa: E402
import skill_check  # noqa: E402
import skill_runtime  # noqa: E402
import skills  # noqa: E402
from broker_guard import Guard, Refused  # noqa: E402


class ProgramNeedsTest(unittest.TestCase):
    """What a program needs, read with `ast` and never run."""

    def test_network_packages_and_other_languages(self):
        got = skill_check.program_needs({
            "scripts/a.py": "import json, urllib.request\nfrom helper import x\n",
            "scripts/helper.py": "import youtube_transcript_api.formatters\n",
            "scripts/run.sh": "echo hi\n"})
        self.assertTrue(got["net"])
        self.assertEqual(got["packages"], ["youtube_transcript_api"])     # not `helper`: its own file
        self.assertEqual(got["runnable"], ["scripts/a.py", "scripts/helper.py"])
        self.assertEqual(got["other"], ["scripts/run.sh"])

    def test_stdlib_only_needs_nothing(self):
        got = skill_check.program_needs({"x.py": "import json, pathlib, argparse\nfrom . import y\n"})
        self.assertEqual((got["net"], got["packages"]), (False, []))

    def test_the_internet_is_read_program_by_program(self):
        # a skill's card maker does not get the network because its YouTube
        # program needs it -- but a program that imports a helper that does, does.
        got = skill_check.program_needs({
            "scripts/cards.py": "import json\n",
            "scripts/tube.py": "import urllib.request\n",
            "scripts/fetch.py": "from net_helper import get\n",
            "scripts/net_helper.py": "import socket\nimport requests\n"})
        per = got["per_program"]
        self.assertFalse(per["scripts/cards.py"]["net"])
        self.assertTrue(per["scripts/tube.py"]["net"])
        self.assertTrue(per["scripts/fetch.py"]["net"], "through its own helper")
        self.assertEqual(per["scripts/fetch.py"]["packages"], ["requests"])
        self.assertTrue(got["net"], "the skill as a whole still says it")

    def test_a_program_that_does_not_parse_is_not_runnable(self):
        self.assertEqual(skill_check.program_needs({"x.py": "def ("})["other"], ["x.py"])


class RoomHousekeepingTest(unittest.TestCase):
    """The panel-side handling of a room -- the part that runs as the user, so must never follow a link."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.outside = self.base / "outside"
        self.outside.mkdir()
        (self.outside / "keep.txt").write_text("USER", encoding="utf-8")

    def test_clearing_never_follows_a_junction(self):
        room = self.base / "room" / box.SCRIPTS
        (room / "deep").mkdir(parents=True)
        _winapi.CreateJunction(str(self.outside), str(room / "deep" / "trap"))
        box._clear(room)
        self.assertFalse(room.exists())
        self.assertEqual((self.outside / "keep.txt").read_text(encoding="utf-8"), "USER")

    def test_clearing_a_path_that_is_itself_a_junction(self):
        link = self.base / "in"
        _winapi.CreateJunction(str(self.outside), str(link))
        box._clear(link)
        self.assertFalse(link.exists())
        self.assertTrue((self.outside / "keep.txt").is_file())

    def test_the_snapshot_does_not_enter_links(self):
        room = self.base / "room"
        room.mkdir()
        (room / "made.csv").write_text("x", encoding="utf-8")
        _winapi.CreateJunction(str(self.outside), str(room / "trap"))
        self.assertEqual(set(box._snapshot(room)), {"made.csv"})

    def test_what_comes_back(self):
        before = {"skill/a.py": (1, 1), "old.txt": (1, 1)}
        after = {**before, "skill/b.py": (1, 2), "in/x.pdf": (1, 2), ".hermes/cards.json": (1, 2),
                 "old.txt": (2, 2), "out/new.csv": (1, 2)}
        self.assertEqual(box._made(before, after), ["old.txt", "out/new.csv"])

    def test_no_path_of_this_machine_in_what_a_program_printed(self):
        room, runtime = Path(r"C:\x\rooms\abc"), Path(r"C:\x\runtime\py314")
        said = ("Failed to find real location of C:\\x\\runtime\\py314\\python.exe\n"
                'saved to C:\\x\\rooms\\abc\\out.csv and {"path": "C:\\\\x\\\\rooms\\\\abc\\\\o.csv"}\n')
        clean = box._no_paths(said, room, runtime)
        self.assertNotIn("C:", clean)
        self.assertIn("out.csv", clean)

    def test_profiles_stay_in_the_namespace(self):
        name = box.profile_name("gamma", "store:x")
        self.assertTrue(name.startswith(box.NAMESPACE))
        self.assertNotEqual(name, box.profile_name("beta", "store:x"))
        with self.assertRaises(ValueError):
            box.delete_profile("Microsoft.Something")


@unittest.skipUnless(sys.platform == "win32", "the box is Windows-only")
class LiveBoxTest(unittest.TestCase):
    """One real run in a real AppContainer: the job, and the four walls."""

    PROGRAM = r'''import json, socket, sys
from pathlib import Path
r = {}
Path("made.txt").write_text("مرحبا", encoding="utf-8")
try: r["read_outside"] = Path(sys.argv[1]).read_text()
except OSError: r["read_outside"] = "denied"
try: (Path(sys.argv[1]).parent / "planted.txt").write_text("x"); r["write_outside"] = "WROTE"
except OSError: r["write_outside"] = "denied"
s = socket.socket(); s.settimeout(3)
try: s.connect(("127.0.0.1", int(sys.argv[2]))); r["panel"] = "CONNECTED"
except OSError: r["panel"] = "denied"
print(json.dumps(r, ensure_ascii=False))
'''

    def test_a_program_runs_and_meets_the_walls(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            skill = base / "skill"
            (skill / "scripts").mkdir(parents=True)
            (skill / "scripts" / "p.py").write_text(self.PROGRAM, encoding="utf-8")
            secret = base / "outside" / "secret.txt"
            secret.parent.mkdir()
            secret.write_text("USER-FILE", encoding="utf-8")
            listener = socket.socket()
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            try:
                got = box.run(base / "state", "fixture-minion", "store:fixture", skill, "scripts/p.py",
                              [str(secret), str(listener.getsockname()[1])], timeout=30)
            finally:
                listener.close()
                box.delete_profile(box.profile_name("fixture-minion", "store:fixture"))
            self.assertEqual(got["returncode"], 0, got["stderr"])
            walls = json.loads(got["stdout"])
            self.assertEqual(walls, {"read_outside": "denied", "write_outside": "denied", "panel": "denied"})
            self.assertEqual(got["made"], ["made.txt"])
            self.assertEqual(sorted(p.name for p in secret.parent.iterdir()), ["secret.txt"])
            self.assertNotIn(str(base), got["stdout"] + got["stderr"])

    def test_a_package_folder_that_inherits_nothing_is_still_read(self):
        """pip moved pypdfium2/ in with an ACL of its own, the grant on the packages folder
        never reached it, and `import pypdfium2` in the box was an empty namespace. Built here the same
        way: a package whose folder inherits nothing, then imported from inside the box."""
        import subprocess
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)

            me = os.environ["USERNAME"]

            def fill(folder: Path) -> None:
                (folder / "pkg").mkdir()
                (folder / "pkg" / "__init__.py").write_text("X = 42\n", encoding="utf-8")
                (folder / "pkg" / "own.py").write_text("Y = 7\n", encoding="utf-8")
                # The folder inherits nothing from where it now sits (pip's move); __init__ inherits
                # from that folder; own.py has an ACL of its own as well.
                subprocess.run(["icacls", str(folder / "pkg"), "/inheritance:r", "/grant:r", f"{me}:(OI)(CI)F", "/Q"],
                               check=True, capture_output=True)
                subprocess.run(["icacls", str(folder / "pkg" / "own.py"), "/inheritance:r", "/grant:r", f"{me}:F", "/Q"],
                               check=True, capture_output=True)

            site = box._build_once(base / "state" / "packages" / "p", {"layout": "test"}, fill)
            skill = base / "skill"
            skill.mkdir()
            (skill / "p.py").write_text("import pkg, pkg.own\nprint(pkg.X * pkg.own.Y)\n", encoding="utf-8")
            try:
                got = box.run(base / "state", "fixture-minion", "store:fixture-pkg", skill, "p.py", [],
                              site=site, timeout=30)
            finally:
                box.delete_profile(box.profile_name("fixture-minion", "store:fixture-pkg"))
            self.assertEqual((got["returncode"], got["stdout"].strip()), (0, "294"), got["stderr"])


class BrokerToolTest(unittest.TestCase):
    """run_skill_program: names in, the policy decides everything else, files come back through guards."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.home = base / "agent"
        (self.home / "docs").mkdir(parents=True)
        (self.home / "docs" / "words.csv").write_bytes(b"a,b\n")
        self.store = base / "store" / "cards"
        (self.store / "scripts").mkdir(parents=True)
        (self.store / "scripts" / "cards.py").write_text("print('x')\n", encoding="utf-8")
        self.room = base / "state" / "rooms" / "r1"
        self.room.mkdir(parents=True)
        self.policy = base / "policy.json"
        self.write_policy({"cards": {"id": "store:cards", "store": str(self.store),
                                     "runnable": ["scripts/cards.py"], "other": ["scripts/x.sh"],
                                     "net": False, "pip": [], "open": False}})

    def write_policy(self, boxed):
        agent = {"root": str(self.home)}
        if boxed is not None:
            agent["box"] = {"state": str(self.room.parent.parent), "wheels": "", "skills": boxed}
        self.policy.write_text(json.dumps({"agents": {"alpha": agent}}), encoding="utf-8")
        self.broker = broker_mod.Broker(str(self.policy), "alpha")

    def fake_run(self, made=(), code=0, out="done", err=""):
        def run(state, agent, skill, folder, program, args, **kw):
            self.called = {"agent": agent, "skill": skill, "folder": folder, "program": program, "args": args, **kw}
            return {"returncode": code, "stdout": out, "stderr": err, "timed_out": False, "made": list(made),
                    "room": self.room}
        return run

    def test_no_box_in_the_policy_means_no_tool(self):
        self.write_policy(None)
        self.assertNotIn("run_skill_program", {t["name"] for t in self.broker.tools})
        text, err = self.broker.call("run_skill_program", {"skill": "cards", "program": "scripts/cards.py"})
        self.assertTrue(err)

    def test_it_runs_the_panels_copy_for_this_identity(self):
        with patch.object(box, "run", self.fake_run()):
            text, err = self.broker.call("run_skill_program", {"skill": "cards", "program": "scripts/cards.py",
                                                               "args": ["due"], "files": ["docs/words.csv"]})
        self.assertFalse(err, text)
        self.assertEqual(self.called["agent"], "alpha")
        self.assertEqual(Path(self.called["folder"]), self.store)             # never the agent's copy
        self.assertEqual(self.called["inbox"], {"words.csv": b"a,b\n"})
        self.assertFalse(self.called["net"])

    def test_the_internet_goes_to_the_program_that_needs_it_only(self):
        self.write_policy({"cards": {"id": "store:cards", "store": str(self.store),
                                     "runnable": ["scripts/cards.py", "scripts/tube.py"], "other": [],
                                     "net": True, "net_programs": ["scripts/tube.py"], "pip": [], "open": False}})
        (self.store / "scripts" / "tube.py").write_text("print('y')\n", encoding="utf-8")
        for program, net in (("scripts/cards.py", False), ("scripts/tube.py", True)):
            with patch.object(box, "run", self.fake_run()):
                text, err = self.broker.call("run_skill_program", {"skill": "cards", "program": program})
            self.assertFalse(err, text)
            self.assertEqual(self.called["net"], net, program)

    def test_a_skill_brought_before_keeps_its_one_answer(self):
        self.write_policy({"cards": {"id": "store:cards", "store": str(self.store), "runnable": ["scripts/cards.py"],
                                     "other": [], "net": True, "net_programs": None, "pip": [], "open": False}})
        with patch.object(box, "run", self.fake_run()):
            self.broker.call("run_skill_program", {"skill": "cards", "program": "scripts/cards.py"})
        self.assertTrue(self.called["net"])

    def test_names_it_was_not_given_are_refused(self):
        with patch.object(box, "run", side_effect=AssertionError("must not run")):
            for args in ({"skill": "other", "program": "scripts/cards.py"},
                         {"skill": "cards", "program": "../../evil.py"},
                         {"skill": "cards", "program": "scripts/x.sh"},
                         {"skill": "cards", "program": "scripts/cards.py", "args": ["a\nb"]},
                         {"skill": "cards", "program": "scripts/cards.py", "files": ["../outside.txt"]},
                         {"skill": "cards", "program": "scripts/cards.py", "store": "C:/elsewhere"}):
                text, err = self.broker.call("run_skill_program", args)
                self.assertTrue(err, args)

    def test_what_it_made_comes_back_to_outputs(self):
        (self.room / "out.csv").write_bytes(b"\x00binary\xff")
        with patch.object(box, "run", self.fake_run(made=["out.csv"])):
            text, err = self.broker.call("run_skill_program", {"skill": "cards", "program": "scripts/cards.py"})
        self.assertFalse(err, text)
        self.assertEqual((self.home / "outputs" / "cards" / "out.csv").read_bytes(), b"\x00binary\xff")
        self.assertIn("outputs/cards/out.csv", text)

    def test_a_link_left_in_the_room_is_not_followed_back(self):
        outside = Path(self.tmp.name) / "outside"
        outside.mkdir()
        (outside / "secret.txt").write_text("USER-SECRET", encoding="utf-8")
        _winapi.CreateJunction(str(outside), str(self.room / "trap"))
        with patch.object(box, "run", self.fake_run(made=["trap/secret.txt"])):
            text, _ = self.broker.call("run_skill_program", {"skill": "cards", "program": "scripts/cards.py"})
        self.assertFalse((self.home / "outputs" / "cards" / "trap").exists())
        self.assertNotIn("USER-SECRET", text)

    def test_a_failure_says_why_and_offers_the_open_way(self):
        with patch.object(box, "run", self.fake_run(code=1, out="ConnectionError: Max retries exceeded")):
            text, err = self.broker.call("run_skill_program", {"skill": "cards", "program": "scripts/cards.py"})
        self.assertTrue(err)
        self.assertIn("needs the internet", text)
        self.assertIn("open", text)

    def test_consent_in_the_policy_runs_it_open(self):
        self.write_policy({"cards": {"id": "store:cards", "store": str(self.store), "runnable": ["scripts/cards.py"],
                                     "net": False, "pip": [], "open": True}})
        with patch.object(box, "run", side_effect=AssertionError("boxed")), \
                patch.object(box, "run_open", self.fake_run()):
            text, err = self.broker.call("run_skill_program", {"skill": "cards", "program": "scripts/cards.py"})
        self.assertFalse(err, text)


class PolicyTest(unittest.TestCase):
    """The box part of a policy comes from the panel's store and settings, for the minion it was given to."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Path(self.tmp.name) / "store"
        folder = self.store / "cards"
        folder.mkdir(parents=True)
        (folder / "source.json").write_text(json.dumps({"boxed": True, "box": {
            "runnable": ["scripts/c.py"], "other": [], "net": True, "pip": ["x==1"]}}), encoding="utf-8")
        text_only = self.store / "words"
        text_only.mkdir()
        (text_only / "source.json").write_text("{}", encoding="utf-8")

    def section(self, given, consent=None):
        with patch.object(skill_runtime, "STORE", self.store):
            return broker_policy.box_section("gamma", given, consent or {})

    def test_only_boxed_skills_given_to_this_minion(self):
        got = self.section({"store:cards": ["gamma"], "store:words": ["gamma"], "vault:x": ["gamma"]})
        self.assertEqual(set(got["skills"]), {"cards"})
        one = got["skills"]["cards"]
        self.assertEqual((one["net"], one["pip"], one["open"]), (True, ["x==1"], False))
        self.assertIsNone(self.section({"store:cards": ["beta"]}))

    def test_open_only_with_recorded_consent(self):
        got = self.section({"store:cards": ["gamma"]}, {"store:cards": {"at": "2026-09-24"}})
        self.assertTrue(got["skills"]["cards"]["open"])

    def test_builtin_wheels_are_fetched_by_their_pins_only(self):
        with patch("box_packages.fetch") as fetch:
            self.assertTrue(broker_policy._builtin_wheels(["pypdf==6.1.1", "pypdfium2==5.13.0"]))
        self.assertEqual(sorted(fetch.call_args.args[0]),
                         ["pypdf-6.1.1-py3-none-any.whl", "pypdfium2-5.13.0-py3-none-win_amd64.whl"])
        with patch("box_packages.fetch") as fetch:
            self.assertFalse(broker_policy._builtin_wheels(["pypdf==9.9.9"]))       # not pinned: not fetched
        fetch.assert_not_called()
        with patch("box_packages.fetch", side_effect=OSError("offline")):
            self.assertFalse(broker_policy._builtin_wheels(["pypdf==6.1.1"]))

    def test_the_broker_tells_the_session_a_builtins_words(self):
        tool = broker_mod.run_program_tool({"sums": {"runnable": ["calc.py"], "about": "Use calc.py."},
                                        "cards": {"runnable": ["c.py"]}})
        self.assertIn("## sums\nUse calc.py.", tool["description"])
        self.assertNotIn("## cards", tool["description"])

    def test_a_box_inside_a_served_folder_is_refused(self):
        home = Path(self.tmp.name) / "vault" / "gamma"
        home.mkdir(parents=True)
        policy = {"agents": {"gamma": {"root": str(home), "box": {"state": str(home / "rooms")}}}}
        with self.assertRaises(broker_policy.Refused):
            broker_policy.check_folders(policy, Path(self.tmp.name) / "run")


class BringAndPinsTest(unittest.TestCase):
    """A skill from a source nobody vetted comes boxed, or not at all; wheels come only as pinned."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.files = {"SKILL.md": b"---\nname: cards\ndescription: Cards.\n---\nRun scripts/c.py\n",
                      "scripts/c.py": b"import json\n"}

    def bring(self, check):
        entry = {"id": "hermes:cards", "source": {"repo": "NousResearch/hermes-agent", "commit": "b" * 40,
                                                  "path": "skills/cards"},
                 "blobs": {p: [skills._blob_id(d), len(d)] for p, d in self.files.items()}, "check": check}
        index = self.root / "index.json"
        index.write_text(json.dumps({"sources": [{"repo": "NousResearch/hermes-agent", "trusted": False,
                                                  "label": "Hermes"}], "skills": [entry]}), encoding="utf-8")
        served = lambda url, host, most=0: self.files[url.rsplit("/skills/cards/", 1)[1]]  # noqa: E731
        with patch.object(skills, "STORE", self.root / "store"), patch.object(skills, "CHECKED_INDEX", index), \
                patch.object(skills, "WHEELS", self.root / "wheels"), patch.object(skills, "_get", served):
            return skills.bring("hermes:cards")

    def test_after_box_comes_boxed(self):
        out = self.bring({"status": "after_box", "flags": [], "programs": []})
        self.assertTrue(out.get("ok"), out)
        meta = json.loads((self.root / "store" / "cards" / "source.json").read_text(encoding="utf-8"))
        self.assertTrue(meta["boxed"])
        self.assertEqual(meta["box"]["runnable"], ["scripts/c.py"])
        self.assertEqual(meta["index_id"], "hermes:cards")

    def test_anything_flagged_waits_for_review(self):
        for check in ({"status": "after_box", "flags": ["a hidden comment"]}, {"status": "review", "flags": []}):
            self.assertIn("error", self.bring(check))
        self.assertFalse((self.root / "store" / "cards").exists())

    def test_a_wheel_that_does_not_match_its_pin_is_refused(self):
        data = b"a wheel"
        catalog = {"imports": {}, "wheels": {"x-1-py3-none-any.whl": {
            "url": "https://files.pythonhosted.org/x.whl", "sha256": hashlib.sha256(b"another").hexdigest()}}}
        with patch.object(box_packages, "_get", return_value=data), self.assertRaises(ValueError):
            box_packages.fetch(["x-1-py3-none-any.whl"], self.root / "w", catalog)
        self.assertFalse((self.root / "w" / "x-1-py3-none-any.whl").exists())
        with self.assertRaises(ValueError):
            box_packages.fetch(["not-pinned.whl"], self.root / "w", catalog)

    def test_an_import_nobody_pinned_is_missing(self):
        got = box_packages.needs(["nobody_pinned_this"], {"imports": {}, "wheels": {}})
        self.assertEqual(got["missing"], ["nobody_pinned_this"])


class ConsentTest(unittest.TestCase):
    """The notice's answer is kept in the panel's settings, per skill, with its date -- in memory here."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Path(self.tmp.name)
        (self.store / "cards").mkdir()
        (self.store / "cards" / "source.json").write_text(json.dumps({"boxed": True, "box": {
            "runnable": ["a.py"], "other": ["b.sh"], "net": False, "missing": []}}), encoding="utf-8")
        self.saved: dict = {}

    def run_with_settings(self, fn):
        section = lambda name, default=None: dict(self.saved.get(name, default or {}))  # noqa: E731
        remember = lambda name, key, value: self.saved.setdefault(name, {}).__setitem__(key, value)  # noqa: E731
        with patch.object(skills, "STORE", self.store), patch.object(skills.app_settings, "section", section), \
                patch.object(skills.app_settings, "remember", remember):
            return fn()

    def test_open_then_back_into_the_box(self):
        out = self.run_with_settings(lambda: skills.set_open("store:cards", True))
        self.assertTrue(out["box"]["open"])
        self.assertIn("store:cards", self.saved["box"]["open"])
        self.assertEqual((out["box"]["programs"], out["box"]["boxable"]), (2, 1))
        out = self.run_with_settings(lambda: skills.set_open("store:cards", False))
        self.assertFalse(out["box"]["open"])
        self.assertEqual(self.saved["box"]["open"], {})

    def test_only_a_boxed_download_takes_consent(self):
        for skill in ("store:nothing", "official:pdf", "vault:x", None):
            self.assertIn("error", self.run_with_settings(lambda: skills.set_open(skill, True)))
        self.assertEqual(self.saved, {})


class GuardBytesTest(unittest.TestCase):
    def test_bytes_and_folders_keep_the_guards_rules(self):
        with tempfile.TemporaryDirectory() as tmp:
            guard = Guard(tmp)
            guard.make_folders("outputs/cards")
            guard.write_bytes("outputs/cards/a.bin", b"\x00\xff")
            self.assertEqual(guard.read_bytes("outputs/cards/a.bin"), b"\x00\xff")
            for bad in (".claude/skills", "outputs/.hidden", "../up"):
                with self.assertRaises(Refused):
                    guard.make_folders(bad)
            self.assertFalse(os.path.exists(os.path.join(tmp, ".claude")))


if __name__ == "__main__":
    unittest.main()
