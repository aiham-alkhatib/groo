"""model_choices: a model stays in its engine's namespace -- with the engine's own bracketed variant.

Opus 5.5 could not be chosen. Claude Code lists it as `opus[1m]` ("with 1M
context"); the picker offered that value and `compatible` knew `opus` alone, so hub.set_model refused
it as not Claude's -- and the page gave no reason. Sonnet (`sonnet`)
and Fable (`claude-fable-5-1[1m]`, which starts with `claude-`) passed, so only Opus was hit.
Run with: python -m unittest tests.test_model_choices
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import model_choices  # noqa: E402


class ClaudeModels(unittest.TestCase):
    def test_the_engines_listed_values_pass(self):
        # models-last.json, the values Claude Code's own list gives.
        for model in ("opus[1m]", "claude-fable-5-1[1m]", "sonnet", "haiku", "opus", "claude-opus-5-5",
                      "claude-opus-5-5[1m]", "claude-sonnet-5", ""):
            with self.subTest(model=model):
                self.assertTrue(model_choices.compatible("claude", model))

    def test_another_engines_model_does_not(self):
        for model in ("gpt-6-astra", "gpt-5.6-sol", "gemini-3.1-pro-high", "opus[1m][1m]", "[1m]", "opus 1m",
                      "opus[1m]; rm", None, 3):
            with self.subTest(model=model):
                self.assertFalse(model_choices.compatible("claude", model))

    def test_the_variant_is_read_off_the_id(self):
        self.assertEqual(model_choices.bare("opus[1m]"), "opus")
        self.assertEqual(model_choices.bare("claude-fable-5-1[1m]"), "claude-fable-5-1")
        self.assertEqual(model_choices.bare("sonnet"), "sonnet")
        self.assertEqual(model_choices.bare(""), "")
        self.assertIsNone(model_choices.bare(None))

    def test_selected_keeps_a_variant_in_its_namespace(self):
        models = {"claude": "opus[1m]", "codex": "gpt-6-astra"}
        self.assertEqual(model_choices.selected("claude", "", models), "opus[1m]")
        self.assertEqual(model_choices.selected("codex", "", models), "gpt-6-astra")
        self.assertEqual(model_choices.selected("codex", "", {"codex": "opus[1m]"}), "")


if __name__ == "__main__":
    unittest.main()
