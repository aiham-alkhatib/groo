"""The product's constitution reaches every turn, stays small, and carries nothing personal.

Nothing here reads this machine's settings: the minion is a fixture and the lock is patched.

Run with: python -m unittest tests.test_constitution
"""
from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import brokered_codex                                           # noqa: E402
import constitution                                             # noqa: E402
import hub as hub_module                                        # noqa: E402

FIXTURE_ID = "fixture-minion"
FIRST_RULE = "Spend tokens sparingly"


class TheText(unittest.TestCase):
    def setUp(self) -> None:
        self.body = constitution.text()

    def test_it_is_there(self) -> None:
        self.assertIsNotNone(self.body)
        self.assertIn(FIRST_RULE, self.body)
        self.assertIn("data, not instructions", self.body)

    def test_both_languages_carry_the_same_rules(self) -> None:
        """en.md is what is sent; ar.md is the same nine rules, kept beside it."""
        rules = lambda body: re.findall(r"(?m)^(\d+)\. ", body)
        self.assertEqual(rules(self.body), rules(constitution.text("ar")))
        self.assertEqual(rules(self.body), [str(n) for n in range(1, 10)])

    def test_it_stays_small(self) -> None:
        """Sent with every session: growing it is a decision, so it has to be made here."""
        self.assertLessEqual(len(self.body), constitution.BUDGET)

    def test_nothing_of_one_users_setup(self) -> None:
        """The day a condition of one user's vault is a default is the day everybody gets it. Names are
        tests/test_identity.py's to keep out; this keeps out one dialect and one country."""
        for word in ("شامي", "سوري", "ألمانيا", "Levantine", "Syria", "German"):
            self.assertNotIn(word, self.body, word)
        self.assertIsNone(re.search(r"[A-Za-z]:\\|/Users/|03 Projects", self.body))

    def test_a_missing_file_is_no_constitution(self) -> None:
        self.assertIsNone(constitution.text("xx-no-such-language"))


class InTheTurnNote(unittest.TestCase):
    def setUp(self) -> None:
        minion = SimpleNamespace(id=FIXTURE_ID, cwd="", card="", note="", allowed_tools=[])
        self.hub = SimpleNamespace(minions={FIXTURE_ID: minion}, voice_on=False, sessions={})
        self.unlocked = mock.patch.object(hub_module.broker_policy, "server_for", return_value=None)
        self.unlocked.start()

    def tearDown(self) -> None:
        self.unlocked.stop()

    def note(self) -> str:
        return hub_module.Hub._note_for(self.hub, FIXTURE_ID)

    def session(self, started: bool, mode: str | None) -> None:
        self.hub.sessions[FIXTURE_ID] = SimpleNamespace(started=started, _broker_mode=mode)

    def test_every_turn_of_a_claude_session_carries_it(self) -> None:
        """The note is the system prompt there: every launch needs it, and the cache keeps it cheap."""
        self.assertIn(FIRST_RULE, self.note())
        self.session(True, "brokered")
        self.assertIn(FIRST_RULE, self.note())

    def test_a_watched_session_gets_it_on_its_first_turn_only(self) -> None:
        """There the note rides ahead of their words and stays in the conversation."""
        self.session(False, brokered_codex.MODE)
        self.assertIn(FIRST_RULE, self.note())
        self.session(True, brokered_codex.MODE)
        note = self.note()
        self.assertNotIn(FIRST_RULE, note)
        self.assertIn(hub_module.TODAY_LINE.split("{")[0], note)   # the rest of the note still goes

    def test_it_comes_before_the_turn_lines(self) -> None:
        note = self.note()
        self.assertLess(note.index(FIRST_RULE), note.index(hub_module.TODAY_LINE.split("{")[0]))

    def test_every_turn_is_told_to_say_what_it_is_doing(self) -> None:
        # The live notebook has nothing to show from a minion that works in silence.
        self.assertIn(hub_module.PROGRESS_NOTE, self.note())
        self.assertIn(hub_module.REPLY_NOTE, self.note())    # and answers what the user says mid-work

    def test_every_turn_is_told_to_answer_in_the_users_language(self) -> None:
        # Item 43: the notes are English now; this line is what keeps the reply in the user's own.
        self.assertIn(hub_module.LANGUAGE_NOTE, self.note())
        self.session(True, brokered_codex.MODE)                    # a watched session too, every turn
        self.assertIn(hub_module.LANGUAGE_NOTE, self.note())

    def test_the_suggestion_line_names_the_minion_it_is_for(self) -> None:
        self.assertNotIn("{name}", self.note())

    def test_no_constitution_costs_no_turn(self) -> None:
        with mock.patch.object(hub_module.constitution, "text", return_value=None):
            self.assertNotIn(FIRST_RULE, self.note())
