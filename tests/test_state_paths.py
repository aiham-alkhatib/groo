"""Machine state stays in the state folder, not in the program's folder.

A core module that builds a path from the program's folder is building a path into the install.
That is right for what ships with the program (the page, the catalog, the hooks) and wrong for this
machine's state (sessions, conversations, logs, settings, the stores, the keys): those come from
instance.state_dir(). A new segment in neither list fails here until someone decides.
"""
import os
import unittest
from pathlib import Path
from unittest import mock

import instance
from tools import state_paths

#: Ships with the program.
PROGRAM = frozenset({
    "tools", "desktop", "catalog", "broker.py", "sdk_worker.py", "run.py", "constitution", "fillers",
    "ui", "lang", "guide", "en", "skills-ar.json", "barge-words.json", "assets", ".venv",
    # Words a profile entry may not hold (profile_memory.py).
    "profile-guard-words.json",
})

#: This machine's: never built from the program's folder.
STATE = frozenset({
    "settings.json", "minions.json", "sessions.json", "conversations", "logs", "agy-lookup.jsonl",
    "actions.local.sqlite", "tasks.local.sqlite", "models-seen.json", "models-last.json",
    "updates-seen.json", "usage-speech.json", "usage-google.json", "snapshots",
    "skills-store", "plugins-store", "connectors-store", "google-tts.json", ".env",
})


class EveryPathIsDecided(unittest.TestCase):
    def test_no_state_is_built_from_the_program_folder(self):
        found = [f"{m}:{line} {seg}" for m, line, seg in state_paths.scan() if seg in STATE]
        self.assertEqual(found, [], "use instance.state_dir()")

    def test_every_segment_is_program_or_state(self):
        unknown = [f"{m}:{line} {seg}" for m, line, seg in state_paths.scan() if seg not in PROGRAM | STATE]
        self.assertEqual(unknown, [], "decide: PROGRAM or STATE in tests/test_state_paths.py")

    def test_the_lists_do_not_overlap(self):
        self.assertEqual(PROGRAM & STATE, set())

    def test_the_scan_sees_a_join(self):
        # A scan that finds nothing passes the two tests above for the wrong reason.
        self.assertGreater(len(state_paths.scan()), 20)


class ChosenOnce(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.multiple(instance, _chosen=None, _asked=False)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_nobody_chose_is_the_programmers(self):
        self.assertIs(instance.current(), instance.PROGRAMMERS)
        self.assertEqual(instance.state_dir(), instance.private(instance.PROGRAMMERS))

    def test_the_same_choice_again_is_fine(self):
        instance.current()
        instance.use(instance.PROGRAMMERS)

    def test_only_a_known_instance(self):
        with self.assertRaises(ValueError):
            instance.use(instance.Instance("x", 1, 2, "x", False))


class StateInItsFolder(unittest.TestCase):
    """What the panel reads and writes: its state folder's, never the program's."""

    def test_the_hub_and_settings_paths_are_in_the_state_folder(self):
        import hub, settings, timing, error_log
        root = instance.state_dir()
        self.assertNotEqual(root, instance.ROOT)
        self.assertEqual(hub.REGISTRY, root / "minions.json")
        self.assertEqual(hub.STATE_FILE, root / "sessions.json")
        self.assertEqual(hub.CONVERSATIONS, root / "conversations")
        self.assertEqual(settings.CONFIG, root / "settings.json")
        self.assertEqual(timing.LOG, root / "logs" / "turns.jsonl")
        self.assertEqual(error_log.PATH, root / "logs" / "errors.log")


if __name__ == "__main__":
    unittest.main()
