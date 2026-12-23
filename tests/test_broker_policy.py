"""Step 3: the identity is a lookup, not a word somebody typed.

The hole this closes, stated as a test: before this, a caller that wrote "gamma" in the broker's
command got gamma's folder served to a session, and every check in `brokered.verify` passed -- the
command was well formed, and being well formed was all it was ever asked.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import broker_policy  # noqa: E402
import broker_program  # noqa: E402
import brokered  # noqa: E402

#: A command that is not the broker: a name and a relative script, which is exactly what
#: the promotion refuses. The prepare-side tests take any command, so it still serves them.
SERVER = ["python", "broker.py"]
SESSION = "s0000000000000000000000000000000"


def registry(*minions) -> dict:
    return {"minions": [dict(m) for m in minions]}


class PolicyCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: None)          # folders are the OS's to clean up
        self.vault = self.tmp / "vault"
        (self.vault / "beta").mkdir(parents=True)
        (self.vault / "gamma").mkdir(parents=True)
        self.runs = self.tmp / "runs"
        # `cwd` is stored absolute here, which `vault.resolve` hands back unchanged -- so the test
        # does not depend on where the real vault is on this machine.
        self.beta = {"id": "beta", "cwd": str(self.vault / "beta")}
        self.gamma = {"id": "gamma", "cwd": str(self.vault / "gamma")}


class Identity(PolicyCase):
    def test_the_folder_comes_from_the_registry(self):
        policy = broker_policy.for_minion(registry(self.beta, self.gamma), "beta")
        self.assertEqual(list(policy["agents"]), ["beta"])
        self.assertEqual(Path(policy["agents"]["beta"]["root"]),
                         (self.vault / "beta").resolve())

    def test_a_policy_names_exactly_one_agent(self):
        """The broker has claimed that it 'knows no other'. Now nothing else is written
        down: a sibling's folder never reaches the file at all."""
        policy = broker_policy.for_minion(registry(self.beta, self.gamma), "beta")
        self.assertNotIn("gamma", json.dumps(policy))

    def test_an_identity_the_registry_does_not_list_gets_no_session(self):
        for name in ("ghost", "", "   ", None, 7):
            with self.subTest(name=name):
                with self.assertRaises(brokered.Refused):
                    broker_policy.for_minion(registry(self.beta), name)

    def test_two_rows_with_one_id_get_no_session(self):
        with self.assertRaises(brokered.Refused):
            broker_policy.for_minion(registry(self.beta, dict(self.beta)), "beta")

    def test_a_minion_whose_folder_is_gone_gets_no_session(self):
        missing = {"id": "ghost", "cwd": str(self.vault / "ghost")}
        with self.assertRaises(brokered.Refused):
            broker_policy.for_minion(registry(missing), "ghost")

    def test_the_grants_a_normal_session_gets_are_not_read(self):
        """add_dirs and writable_dirs are the panel's grants for an ordinary session. A brokered
        one is the place where the folder is the whole answer."""
        wide = {**self.beta, "add_dirs": [str(self.vault / "gamma")],
                "writable_dirs": [str(self.vault / "gamma")]}
        policy = broker_policy.for_minion(registry(wide), "beta")
        self.assertNotIn("gamma", json.dumps(policy))

    def test_identity_of_refuses_a_policy_with_two_agents(self):
        both = {"agents": {"beta": {"root": "x"}, "gamma": {"root": "y"}}}
        with self.assertRaises(brokered.Refused):
            broker_policy.identity_of(both)


class Overlap(PolicyCase):
    """`Launch.cwd` used to *say* the session's files were out of the broker's reach."""

    def test_a_run_folder_inside_the_served_folder_is_refused(self):
        policy = broker_policy.for_minion(registry(self.beta), "beta")
        with self.assertRaises(brokered.Refused):
            broker_policy.check_folders(policy, self.vault / "beta" / "run")

    def test_the_served_folder_being_the_run_folder_is_refused(self):
        policy = broker_policy.for_minion(registry(self.beta), "beta")
        with self.assertRaises(brokered.Refused):
            broker_policy.check_folders(policy, self.vault / "beta")

    def test_a_served_folder_inside_the_run_folder_is_refused(self):
        inner = self.runs / "inside"
        inner.mkdir(parents=True)
        policy = broker_policy.for_minion(registry({"id": "m", "cwd": str(inner)}), "m")
        broker_policy.check_folders(policy, self.runs / "other")   # siblings are fine
        with self.assertRaises(brokered.Refused):
            broker_policy.check_folders(policy, self.runs)


class Session(PolicyCase):
    def build(self, minion_id="beta"):
        return broker_policy.session_for(
            registry(self.beta, self.gamma), minion_id, SESSION, SERVER, root=self.runs)

    def test_the_identity_in_the_command_is_the_one_from_the_registry(self):
        launch = broker_policy.session_for(
            registry(self.beta, self.gamma), "beta", SESSION, SERVER, root=self.runs)
        self.assertIn("--identity", launch.server)
        self.assertEqual(launch.server[launch.server.index("--identity") + 1], "beta")

    def test_the_command_points_at_this_sessions_own_policy_file(self):
        launch = self.build()
        self.assertEqual(Path(launch.server[launch.server.index("--policy") + 1]), launch.policy)
        self.assertEqual(launch.policy.parent, launch.folder)

    def test_a_prepared_session_verifies(self):
        launch = self.build()
        cmd = brokered.build(["claude"], launch, session_id=SESSION)
        brokered.verify(cmd, launch, ["claude"])        # must not raise

    def test_swapping_the_policy_for_a_siblings_folder_stops_the_launch(self):
        """The attack step 3 exists for, now that the identity itself cannot be mistyped."""
        launch = self.build()
        cmd = brokered.build(["claude"], launch, session_id=SESSION)
        swapped = {"agents": {"beta": {"root": str(self.vault / "gamma")}}}
        launch.policy.write_text(json.dumps(swapped), encoding="utf-8")
        with self.assertRaises(brokered.Refused):
            brokered.verify(cmd, launch, ["claude"])

    def test_an_emptied_policy_stops_the_launch(self):
        launch = self.build()
        cmd = brokered.build(["claude"], launch, session_id=SESSION)
        launch.policy.write_text("", encoding="utf-8")
        with self.assertRaises(brokered.Refused):
            brokered.verify(cmd, launch, ["claude"])

    def test_an_unknown_minion_gets_no_session_at_all(self):
        with self.assertRaises(brokered.Refused):
            self.build("ghost")

    def test_the_run_folder_holds_nothing_that_is_not_ours(self):
        """What matters is that nothing FOREIGN is in there.

        It used to assert the folder held exactly `OUR_FILES`, which was the same thing while
        `prepare` wrote every one of them. `thread.txt` is written later and only
        for Codex, so equality would fail for a folder that is perfectly correct. The rule the
        folder actually has to keep -- and the one `prepare` enforces on a folder it finds again --
        is that everything in it is ours.
        """
        launch = self.build()
        found = sorted(p.name for p in launch.folder.iterdir())
        self.assertEqual([], [name for name in found if name not in brokered.OUR_FILES])
        for written_by_prepare in ("mcp.json", "settings.json", "policy.json"):
            self.assertIn(written_by_prepare, found)


class Switch(PolicyCase):
    """Step 8 wired this in. Wiring it in is not switching their panel over to it."""

    def test_off_for_everyone_when_nothing_is_configured(self):
        for config in ({}, {"minions": []}, None):
            with self.subTest(config=config):
                self.assertIsNone(broker_policy.server_for("beta", config or {}))

    def test_off_for_a_minion_not_on_the_list(self):
        config = {"minions": ["gamma"], "server": SERVER}
        self.assertIsNone(broker_policy.server_for("beta", config))

    def test_on_for_a_listed_minion(self):
        """With nothing named in the setting, the program is this build's own broker."""
        config = {"minions": ["beta"]}
        self.assertEqual(broker_policy.server_for("beta", config), broker_program.program())

    def test_a_star_turns_it_on_for_everyone(self):
        self.assertEqual(broker_policy.server_for("anyone", {"minions": ["*"]}),
                         broker_program.program())

    def test_a_named_program_is_put_through_the_same_version_check(self):
        """The setting may point at another install of the same unit -- not at another program."""
        config = {"minions": ["beta"], "server": broker_program.program()}
        self.assertEqual(broker_policy.server_for("beta", config), broker_program.program())

    def test_listed_with_a_broker_that_is_not_ours_refuses_rather_than_falling_back(self):
        """The one outcome worse than on or off: the settings say the lock is on and it is not."""
        for server in ([], "python broker.py", ["", "x"], [1], SERVER,
                       [SERVER[0], str(Path(__file__))]):
            with self.subTest(server=server):
                with self.assertRaises(brokered.Refused):
                    broker_policy.server_for("beta", {"minions": ["beta"], "server": server})

    def test_a_broken_list_refuses(self):
        with self.assertRaises(brokered.Refused):
            broker_policy.server_for("beta", {"minions": "beta", "server": SERVER})


class Wiring(unittest.TestCase):
    """The three launch sites in the bridge take their command, folder and environment from one
    place each, so a brokered session cannot be started half-brokered."""

    def setUp(self):
        self.src = (Path(__file__).resolve().parents[1] / "bridge.py").read_text(encoding="utf-8")

    def test_every_launch_uses_the_single_source(self):
        launches = self.src.count("subprocess.Popen(")
        self.assertGreaterEqual(launches, 3)
        for spelling in ("cwd=self._cwd()", "env=self._env()"):
            self.assertEqual(self.src.count(spelling), launches, spelling)

    def test_no_launch_still_names_the_minions_folder_directly(self):
        """`cwd=self.minion.cwd` at a launch is a brokered session started in the folder the
        broker is supposed to be the only way into."""
        self.assertNotIn("cwd=self.minion.cwd", self.src)

    def test_the_first_event_is_checked(self):
        self.assertIn("brokered.check_init", self.src)


class ExtraRoots(PolicyCase):
    """A session with more than one folder.

    Alpha's code lives in two folders outside the vault (both granted by the user), and `for_minion`
    read `cwd` and nothing else, so a brokered Alpha session could not reach the repository it
    exists to work in. The roots are named in a setting, one by one, and never copied from the
    `add_dirs` of an ordinary session -- widening a normal session must not widen a locked one.
    """

    def setUp(self):
        super().setUp()
        self.code = self.tmp / "code"
        (self.code / "app").mkdir(parents=True)
        (self.code / "panel").mkdir(parents=True)
        self.alpha = {"id": "alpha", "cwd": str(self.vault / "alpha")}
        (self.vault / "alpha").mkdir()

    def config(self, **roots) -> dict:
        return {"roots": {"alpha": dict(roots)}}

    def test_a_minion_with_no_extra_roots_gets_exactly_the_policy_it_got_before(self):
        plain = broker_policy.for_minion(registry(self.beta), "beta", {})
        self.assertEqual(plain, {"agents": {"beta": {"root": str((self.vault / "beta").resolve())}}})

    def test_a_named_root_is_served_beside_the_minions_own_folder(self):
        policy = broker_policy.for_minion(
            registry(self.alpha), "alpha",
            self.config(app={"path": str(self.code / "app"), "write": True}))
        agent = policy["agents"]["alpha"]
        self.assertEqual(agent["root"], str((self.vault / "alpha").resolve()))
        self.assertEqual(sorted(agent["roots"]), ["app", "vault"])
        self.assertTrue(agent["roots"]["vault"]["write"])
        self.assertEqual(agent["home"], "vault")

    def test_a_root_is_read_only_unless_it_says_otherwise(self):
        policy = broker_policy.for_minion(registry(self.alpha), "alpha",
                                          self.config(app={"path": str(self.code / "app")}))
        self.assertFalse(policy["agents"]["alpha"]["roots"]["app"]["write"])

    def test_a_root_name_is_a_plain_word(self):
        for name in ("../x", "App", "a b", "", "c:", "x" * 40):
            with self.subTest(name=name):
                with self.assertRaises(brokered.Refused):
                    broker_policy.for_minion(registry(self.alpha), "alpha",
                                             {"roots": {"alpha": {name: str(self.code / "app")}}})

    def test_the_main_folders_name_is_not_free(self):
        with self.assertRaises(brokered.Refused):
            broker_policy.for_minion(registry(self.alpha), "alpha",
                                     self.config(vault={"path": str(self.code / "app")}))

    def test_a_folder_that_is_not_there_is_refused(self):
        with self.assertRaises(brokered.Refused):
            broker_policy.for_minion(registry(self.alpha), "alpha",
                                     self.config(app={"path": str(self.code / "ghost")}))

    def test_a_drive_is_not_a_root(self):
        with self.assertRaises(brokered.Refused):
            broker_policy.for_minion(registry(self.alpha), "alpha",
                                     self.config(disk={"path": "C:\\"}))

    def test_a_root_may_not_overlap_the_minions_own_folder(self):
        for where in (self.vault / "alpha", self.vault / "alpha" / "sub", self.vault):
            where.mkdir(parents=True, exist_ok=True)
            with self.subTest(where=where.name):
                with self.assertRaises(brokered.Refused):
                    broker_policy.for_minion(registry(self.alpha), "alpha",
                                             self.config(x={"path": str(where)}))

    def test_a_root_may_not_reach_another_minions_folder(self):
        """Checkable rather than trusted: the whole family's folders are in the registry."""
        with self.assertRaises(brokered.Refused):
            broker_policy.for_minion(registry(self.alpha, self.gamma), "alpha",
                                     self.config(theirs={"path": str(self.vault / "gamma")}))

    def test_two_roots_of_one_session_may_not_contain_each_other(self):
        with self.assertRaises(brokered.Refused):
            broker_policy.for_minion(
                registry(self.alpha), "alpha",
                self.config(a={"path": str(self.code)}, b={"path": str(self.code / "app")}))

    def test_every_root_is_compared_with_the_run_folder_not_only_the_first(self):
        policy = broker_policy.for_minion(registry(self.alpha), "alpha",
                                          self.config(app={"path": str(self.code / "app")}))
        self.assertEqual(len(broker_policy.served_folders(policy)), 2)
        with self.assertRaises(brokered.Refused):
            broker_policy.check_folders(policy, self.code / "app" / "run")

    def test_the_setting_is_the_only_source(self):
        """`add_dirs` in the registry is the grant an ORDINARY session gets. It is not read here."""
        entry = dict(self.alpha, add_dirs=[str(self.code / "app")],
                     writable_dirs=[str(self.code / "app")])
        policy = broker_policy.for_minion(registry(entry), "alpha", {})
        self.assertNotIn("roots", policy["agents"]["alpha"])


if __name__ == "__main__":
    unittest.main()
