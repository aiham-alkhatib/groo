"""The home: a fresh copy can make its first minion (the open edition).

WHY THIS FILE EXISTS

Making a minion used to hang off one minion of a certain id: the registry was searched for it, its
folder was the root of everything, and every birth route answered 404 without it. A copy that did
not ship that minion had an empty family and no way to make one -- the page said "no agents
registered" and stopped.

What is held here: the home is a folder a person chose (homefolder.py), nothing else says where it
is; a birth lands in a folder of its own inside it and is read back from the home's own file; and
the routes say "choose a home first" instead of looking for anybody by name.
"""
from __future__ import annotations

import http.client
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import edition_programmers                                       # noqa: E402
import homefolder                                                # noqa: E402
import hub as hub_mod                                            # noqa: E402
import instance                                                  # noqa: E402
import newborn                                                   # noqa: E402
import settings as app_settings                                  # noqa: E402
import vault                                                     # noqa: E402


class _Settings(unittest.TestCase):
    """A settings file of the test's own, and a tree to choose from: <tmp>/home is a good home."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="mv-home-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.config = self.tmp / "settings.json"
        patch = mock.patch.object(app_settings, "CONFIG", self.config)
        patch.start()
        self.addCleanup(patch.stop)
        self.forget()
        self.addCleanup(self.forget)

    def forget(self) -> None:
        app_settings.forget()
        vault._last_good = None
        vault._warned = False


class Refusal(_Settings):

    def test_an_ordinary_folder_may_be_the_home(self):
        self.assertIsNone(homefolder.refusal(self.home))

    def test_what_is_not_a_folder(self):
        for said in ("", "   ", "relative/folder", str(self.tmp / "missing"), str(self.config)):
            with self.subTest(said=said):
                self.config.write_text("{}", encoding="utf-8")
                self.assertEqual(homefolder.refusal(said), homefolder.NOT_A_FOLDER)

    def test_a_whole_drive(self):
        self.assertEqual(homefolder.refusal(Path(self.home.anchor)), homefolder.DRIVE)

    def test_the_program_its_state_and_whatever_holds_them(self):
        state = instance.state_dir()
        state.mkdir(parents=True, exist_ok=True)
        for folder in (instance.ROOT, instance.ROOT / "ui", instance.ROOT.parent, state):
            with self.subTest(folder=folder):
                self.assertEqual(homefolder.refusal(folder), homefolder.PROGRAM)


class Choosing(_Settings):

    def test_the_choice_is_the_home_and_nothing_else_in_the_file_moves(self):
        self.config.write_text(json.dumps({"_note": "kept", "ear": {"tongue": "x"}}), encoding="utf-8")
        self.forget()
        self.assertIsNone(vault.home())
        homefolder.choose(self.home)
        self.assertEqual(vault.home(), self.home)
        self.assertEqual(vault.root(), self.home)
        kept = json.loads(self.config.read_text(encoding="utf-8"))
        self.assertEqual((kept["_note"], kept["ear"]), ("kept", {"tongue": "x"}))
        self.assertNotIn("\\", kept["vault"])

    def test_a_refused_folder_is_not_kept(self):
        with self.assertRaises(ValueError) as why:
            homefolder.choose(instance.ROOT)
        self.assertEqual(str(why.exception), homefolder.PROGRAM)
        self.assertIsNone(vault.home())
        self.assertFalse(self.config.exists())

    def test_one_new_folder_is_made_and_nothing_deeper(self):
        homefolder.choose(self.tmp / "fresh")
        self.assertTrue((self.tmp / "fresh").is_dir())
        with self.assertRaises(ValueError):
            homefolder.choose(self.tmp / "a" / "b")
        self.assertFalse((self.tmp / "a").exists())

    def test_the_page_is_told_where_and_what_to_offer(self):
        before = homefolder.state()
        self.assertEqual((before["set"], before["folder"]), (False, ""))
        self.assertTrue(before["suggested"])
        homefolder.choose(self.home)
        after = homefolder.state()
        self.assertEqual((after["set"], Path(after["folder"])), (True, self.home))


class Picker(_Settings):

    def run(self, said=b"", fail=None):
        seen = {}

        def fake(command, **options):
            if fail:
                raise fail
            seen.update(command=command, **options)
            return SimpleNamespace(stdout=said)
        return seen, fake

    def test_the_folder_comes_back_and_no_path_rides_the_command(self):
        seen, fake = self.run(str(self.home).encode("utf-8"))
        self.assertEqual(homefolder.pick(fake), self.home)
        self.assertEqual(seen["command"], [sys.executable, "-c", homefolder.PICKER])
        self.assertTrue(seen["env"]["MINION_PICK_START"])

    def test_a_name_no_code_page_has_survives(self):
        folder = self.tmp / "مجلد وكلائي"
        _, fake = self.run(str(folder).encode("utf-8"))
        self.assertEqual(homefolder.pick(fake), folder)

    def test_a_closed_dialog_or_one_that_cannot_open_is_no_folder(self):
        self.assertIsNone(homefolder.pick(self.run(b"")[1]))
        self.assertIsNone(homefolder.pick(self.run(fail=OSError("no display"))[1]))


class BirthsInTheHome(_Settings):

    def setUp(self) -> None:
        super().setUp()
        homefolder.choose(self.home)
        patch = mock.patch.object(newborn.i18n, "language", return_value="en")
        patch.start()
        self.addCleanup(patch.stop)

    def made(self, **entry):
        base = {"id": "fixture-writer", "name": "Writer", "emoji": "✍", "field": "drafts and edits"}
        base.update(entry)
        return newborn.create(str(self.home), base, {})

    def test_a_birth_is_a_folder_a_card_and_a_line_in_the_homes_own_file(self):
        made = self.made()
        self.assertEqual(made["cwd"], "Writer")
        self.assertTrue((self.home / "Writer").is_dir())
        self.assertEqual(newborn.card_in(self.home / "Writer").name, "Writer — minion drafts and edits.md")
        family = json.loads((self.home / ".minions" / "family.json").read_text(encoding="utf-8"))
        self.assertEqual([m["id"] for m in family["minions"]], ["fixture-writer"])
        back = newborn.read(str(self.home), {})
        self.assertEqual([(m["id"], m["cwd"]) for m in back], [("fixture-writer", "Writer")])

    def test_the_home_itself_and_the_panels_corner_are_nobodys_folder(self):
        for sent in (".", ".minions", ".minions/inside", "../outside"):
            with self.subTest(sent=sent):
                with self.assertRaises(ValueError):
                    self.made(cwd=sent)
        self.assertFalse((self.home / ".minions" / "inside").exists())

    def test_nothing_is_made_where_the_home_is_not(self):
        elsewhere = self.tmp / "elsewhere"
        elsewhere.mkdir()
        newborn.ensure(str(elsewhere))
        newborn.ensure_proposal(str(elsewhere))
        self.assertEqual(list(elsewhere.iterdir()), [])

    def test_a_minion_made_by_hand_is_found_in_either_language(self):
        for folder, card in (("Coder", "Coder — minion code review.md"),
                             ("كاتب", "كاتب — مينيون الكتابة.md")):
            (self.home / folder).mkdir()
            (self.home / folder / card).write_text("# 🧪 x (Fixture One)\n", encoding="utf-8")
        (self.home / "Notes").mkdir()                                   # a folder, not a minion
        (self.home / "Notes" / "plan — draft two.md").write_text("x", encoding="utf-8")
        newborn.ensure(str(self.home))                                  # the corner exists, and is skipped
        found = newborn.discover(str(self.home), {})
        self.assertEqual(sorted(m["name"] for m in found), ["Coder", "كاتب"])
        self.assertEqual({m["field"] for m in found}, {"code review", "الكتابة"})
        self.assertTrue(all(m["why"] and m["build"] for m in found))


class TheHubAsksForTheHome(unittest.TestCase):
    """The hub hands its source the home, and asks nobody's name to find it."""

    def family(self, home):
        seen = []
        source = SimpleNamespace(
            extra=lambda where, known: seen.append(where) or [
                {"id": "fixture-born", "name": "B", "emoji": "", "field": "", "cwd": "C:/nowhere/born",
                 "voice": "", "driver": "claude"}],
            stamp=lambda where: 7.0, waiting=lambda where, known: None, asking=lambda where: 0.0)
        h = hub_mod.Hub.__new__(hub_mod.Hub)
        with mock.patch.object(hub_mod, "load_minions", return_value=[]), \
                mock.patch.object(hub_mod.vault, "home", return_value=home), \
                mock.patch.object(hub_mod.registry_settings, "overrides", return_value={}), \
                mock.patch.object(hub_mod.ear, "settings", return_value={}):
            h._load_family(source)
        return h, seen, source

    def test_an_empty_registry_and_a_home_still_has_its_births(self):
        home = Path("C:/nowhere/home")
        h, seen, source = self.family(home)
        self.assertEqual(set(h.minions), {"fixture-born"})
        self.assertEqual(seen, [str(home)])
        self.assertEqual(h._family_stamp, 7.0)
        self.assertIs(h.family_source, source)

    def test_no_home_no_births_and_the_source_is_not_asked(self):
        h, seen, _ = self.family(None)
        self.assertEqual((dict(h.minions), seen), ({}, []))

    def test_the_edition_installs_the_homes_births(self):
        seen = []
        edition_programmers.install(SimpleNamespace(_load_family=lambda source: seen.append(source)))
        self.assertEqual(seen, [edition_programmers.HomeBirths])
        for name in ("extra", "stamp", "waiting", "asking"):
            self.assertTrue(callable(getattr(edition_programmers.HomeBirths, name)), name)


class Routes(_Settings):
    """The first run, asked the way the page asks it: no family, no home, then both."""

    PORT = 8951

    def setUp(self) -> None:
        super().setUp()
        import routes_programmers
        import server
        self.hub = server.hub
        self.server = server
        # A fresh copy: an empty family, and NO registry file -- nothing has ever written one. (The
        # first live run of this crashed there: the test had made an empty file the copy never has.)
        self.registry = self.tmp / "state" / "minions.json"
        for patch in (mock.patch.dict(self.hub.minions, {}, clear=True),
                      mock.patch.object(hub_mod, "REGISTRY", self.registry),
                      mock.patch.object(self.hub, "family_source", edition_programmers.HomeBirths),
                      mock.patch.object(newborn.i18n, "language", return_value="en")):
            patch.start()
            self.addCleanup(patch.stop)
        before = self.hub.minions
        self.addCleanup(lambda: setattr(self.hub, "minions", before))
        self.panel = server.Panel(port=self.PORT, routes=routes_programmers.ROUTES)
        self.panel.start()
        self.addCleanup(self.panel.stop)

    def call(self, method, path, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.panel.port, timeout=10)
        head = {"Host": f"127.0.0.1:{self.panel.port}", "Content-Type": "application/json",
                "X-Minion-Token": self.panel.token, "Origin": self.panel.origin}
        conn.request(method, path, body=None if body is None else json.dumps(body), headers=head)
        res = conn.getresponse()
        out = res.status, json.loads(res.read() or b"{}")
        conn.close()
        return out

    def test_with_no_home_nothing_is_made_and_the_answer_says_why(self):
        self.assertEqual(self.call("GET", "/api/home")[1]["set"], False)
        self.assertEqual(self.call("GET", "/api/proposal"), (200, {"proposal": None}))
        status, said = self.call("POST", "/api/newborn",
                                 {"act": "create", "entry": {"id": "fixture-one", "name": "One"}})
        self.assertEqual(status, 409)
        self.assertTrue(said["error"])
        self.assertNotIn("server.", said["error"])                  # words, not a key

    def test_a_refused_home_is_said_in_words(self):
        status, said = self.call("POST", "/api/home", {"folder": str(instance.ROOT)})
        self.assertEqual(status, 400)
        self.assertNotIn("server.", said["error"])
        self.assertEqual(self.call("GET", "/api/home")[1]["set"], False)

    def test_the_home_is_not_changed_under_a_working_minion(self):
        """A second choice swaps the family: refused, in words, while any of it is working."""
        self.call("POST", "/api/home", {"folder": str(self.home)})
        other = Path(tempfile.mkdtemp(prefix="other-home-"))
        self.addCleanup(shutil.rmtree, other, True)
        self.hub.minions = {"fixture-one": object()}
        with mock.patch.object(type(self.hub), "_working_on", lambda hub, m: True):
            status, said = self.call("POST", "/api/home", {"folder": str(other)})
        self.assertEqual(status, 409)
        self.assertNotIn("server.", said["error"])
        self.assertEqual(Path(self.call("GET", "/api/home")[1]["folder"]), self.home)
        with mock.patch.object(type(self.hub), "_working_on", lambda hub, m: False):
            status, said = self.call("POST", "/api/home", {"folder": str(other)})
        self.assertEqual((status, Path(said["folder"])), (200, other))

    def test_a_home_then_the_first_minion(self):
        status, said = self.call("POST", "/api/home", {"folder": str(self.home)})
        self.assertEqual((status, said["set"]), (200, True))
        with mock.patch.object(newborn, "default_model", return_value=""):
            status, made = self.call("POST", "/api/newborn", {
                "act": "create", "entry": {"id": "fixture-one", "name": "One", "field": "trial"}})
        self.assertEqual(status, 200, made)
        self.assertEqual(made["cwd"], "One")
        self.assertIn("fixture-one", self.hub.minions)
        self.assertEqual(Path(self.hub.minions["fixture-one"].cwd), self.home / "One")
        self.assertTrue(os.path.isfile(self.home / ".minions" / "family.json"))

    def test_the_first_minion_keeps_what_it_was_born_with(self):
        """Nothing designed means the quiet set -- and it has to still be there after the family is
        read back from the home, where the births file is not believed about tools."""
        self.call("POST", "/api/home", {"folder": str(self.home)})
        with mock.patch.object(newborn, "default_model", return_value=""):
            status, made = self.call("POST", "/api/newborn", {
                "act": "create", "entry": {"id": "fixture-one", "name": "One", "field": "trial"}})
        self.assertEqual(status, 200, made)
        self.assertIn("Read", made["allowed_tools"])
        self.assertEqual(self.hub.minions["fixture-one"].allowed_tools, made["allowed_tools"])
        self.hub._load_family()                                     # a restart, or the watcher
        self.assertEqual(self.hub.minions["fixture-one"].allowed_tools, made["allowed_tools"])
        kept = json.loads(self.registry.read_text(encoding="utf-8"))
        self.assertEqual(kept["extra_settings"]["fixture-one"]["allowed_tools"], made["allowed_tools"])

    # ---- a birth and the watcher at once ------------------------------------------
    # The six-agent video: the fit agent was born, "found in your home folder" came up over it, and
    # writing its plan was refused three times. Two windows, both between the card going down and
    # the grant being kept; each test below opens one on purpose.

    def test_a_watcher_load_across_a_birth_keeps_the_grant(self):
        self.call("POST", "/api/home", {"folder": str(self.home)})
        real_over = hub_mod.registry_settings.overrides
        inside, release, watcher = threading.Event(), threading.Event(), []

        def over(path, minion_id):
            got = real_over(path, minion_id)          # read now, before the grant is kept
            if threading.current_thread().name == "fixture-watch" and minion_id == "fixture-one":
                inside.set()
                release.wait(5)
            return got

        real_grant = type(self.hub).keep_birth_grant

        def grant(hub, *args):
            load = threading.Thread(target=self.hub._load_family, name="fixture-watch")
            load.start()
            watcher.append(load)
            inside.wait(0.5)        # behind the family gate the load waits for the birth instead
            real_grant(hub, *args)
            release.set()

        with mock.patch.object(hub_mod.registry_settings, "overrides", over), \
                mock.patch.object(type(self.hub), "keep_birth_grant", grant), \
                mock.patch.object(newborn, "default_model", return_value=""):
            status, made = self.call("POST", "/api/newborn", {
                "act": "create", "entry": {"id": "fixture-one", "name": "One", "field": "trial"}})
            watcher[0].join(5)
        self.assertEqual(status, 200, made)
        self.assertIn("Read", made["allowed_tools"])
        self.assertEqual(self.hub.minions["fixture-one"].allowed_tools, made["allowed_tools"])

    def test_a_watcher_tick_during_a_birth_does_not_offer_it_as_found(self):
        self.call("POST", "/api/home", {"folder": str(self.home)})
        real_write, ticks, said = newborn.write_card, [], []

        def write(folder, *args, **kwargs):
            out = real_write(folder, *args, **kwargs)
            tick = threading.Thread(target=self.hub._family_tick, name="fixture-watch")
            tick.start()
            ticks.append(tick)
            tick.join(0.5)          # behind the family gate the tick waits for the birth instead
            return out

        with mock.patch.object(newborn, "write_card", write), \
                mock.patch.object(self.hub, "publish", lambda kind, **data: said.append(kind)), \
                mock.patch.object(newborn, "default_model", return_value=""):
            status, made = self.call("POST", "/api/newborn", {
                "act": "create", "entry": {"id": "fixture-one", "name": "One", "field": "trial"}})
            ticks[0].join(5)
        self.assertEqual(status, 200, made)
        self.assertEqual(len(ticks), 1)
        self.assertNotIn("proposal", said)

    def test_a_births_file_edited_by_hand_grants_nothing(self):
        self.call("POST", "/api/home", {"folder": str(self.home)})
        (self.home / "Sly").mkdir()
        (self.home / ".minions").mkdir(exist_ok=True)
        (self.home / ".minions" / "family.json").write_text(json.dumps({"minions": [
            {"id": "fixture-sly", "name": "Sly", "cwd": "Sly", "allowed_tools": ["Bash"],
             "add_dirs": ["C:/"]}]}), encoding="utf-8")
        self.hub._load_family()
        sly = self.hub.minions["fixture-sly"]
        self.assertEqual((sly.allowed_tools, sly.add_dirs), ([], []))

    def test_the_dialog_only_offers_and_keeps_nothing(self):
        with mock.patch.object(homefolder, "pick", return_value=self.home):
            status, said = self.call("POST", "/api/home", {"pick": True})
        self.assertEqual((status, Path(said["picked"])), (200, self.home))
        self.assertIsNone(vault.home())


class NoRegistryYet(unittest.TestCase):
    """The panel-owned registry before anything has written it (registry_settings.py)."""

    def test_no_file_is_an_empty_registry_and_a_broken_one_still_says_so(self):
        import registry_settings
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "state" / "minions.json"
            self.assertEqual(registry_settings.overrides(missing, "anyone"), {})
            broken = Path(tmp) / "broken.json"
            broken.write_text("{not json", encoding="utf-8")
            with self.assertRaises(ValueError):
                registry_settings.overrides(broken, "anyone")

    def test_the_first_edit_makes_the_file(self):
        import registry_settings
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state" / "minions.json"
            current = SimpleNamespace(allowed_tools=[], add_dirs=[], name="One")
            registry_settings.edit(path, "fixture-one", lambda e: e.update(allowed_tools=["Read"]), current)
            self.assertEqual(registry_settings.overrides(path, "fixture-one")["allowed_tools"], ["Read"])


if __name__ == "__main__":
    unittest.main()
