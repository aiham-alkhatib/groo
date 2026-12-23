"""model_cards: four conditions, held by the suite.

The last test runs over the real cards: a card that names an unchecked skill, a model instead of a
level, or no sources fails the whole suite -- condition 4 is a test, not a promise.
"""
import copy
import unittest

import model_cards as mc

INDEX = {
    "official:good": {"id": "official:good", "check": {"status": "ok", "reasons": [], "flags": []}},
    "official:script": {"id": "official:script", "check": {"status": "after_box", "reasons": ["x"], "flags": []}},
    "official:odd": {"id": "official:odd", "check": {"status": "review", "reasons": [], "flags": ["x"]}},
    "official:tools": {"id": "official:tools", "check": {"status": "ok", "reasons": [], "flags": [], "programs": ["a.py"]}},
}

CARD = {
    "id": "notes", "status": "draft",
    "name": {"en": "Notes", "ar": "ملاحظات"}, "purpose": {"en": "Keeps notes.", "ar": "بيرتّب الملاحظات."},
    "skills": ["official:good"],
    "skills_later": [{"id": "official:script", "why": "after_box"}],
    "engines": {"claude": {"level": "balanced", "effort": "medium", "plugins": []},
                "codex": {"level": "fast", "effort": "low", "plugins": []}},
    "connectors": [],
    "tests": [{"task": f"t{n}", "pass_if": "p"} for n in range(3)],
    "sources": [{"claim": "c", "url": "https://example.org", "checked": "2026-09-24"}],
}


def broken(change):
    card = copy.deepcopy(CARD)
    change(card)
    return mc.problems(card, INDEX, card.get("id", ""))


class Rules(unittest.TestCase):
    def test_a_good_card_passes(self):
        self.assertEqual(mc.problems(CARD, INDEX, "notes"), [])

    def test_instructions_and_setup_have_a_shape(self):
        self.assertEqual(broken(lambda c: c.update(instructions="Teach.", setup=[
            {"id": "target_language", "en": "The language being learned", "ar": "اللغة الهدف"}])), [])
        self.assertTrue(broken(lambda c: c.update(instructions="  ")))
        self.assertTrue(broken(lambda c: c.update(setup=[{"id": "Target Language", "en": "x", "ar": "y"}])))
        self.assertTrue(broken(lambda c: c.update(setup=[{"id": "target_language", "en": "x"}])))

    def test_skills_must_be_checked(self):
        self.assertTrue(broken(lambda c: c["skills"].append("official:script")))
        self.assertTrue(broken(lambda c: c["skills"].append("official:odd")))
        self.assertTrue(broken(lambda c: c["skills"].append("official:missing")))

    def test_later_must_carry_the_index_verdict(self):
        self.assertTrue(broken(lambda c: c["skills_later"].append({"id": "official:good", "why": "after_box"})))
        self.assertTrue(broken(lambda c: c["skills_later"].__setitem__(0, {"id": "official:script", "why": "review"})))

    def test_a_level_not_a_model(self):
        self.assertTrue(broken(lambda c: c["engines"]["claude"].__setitem__("level", "claude-opus-5")))

    def test_both_engines_and_a_named_effort(self):
        self.assertTrue(broken(lambda c: c["engines"].pop("codex")))
        self.assertTrue(broken(lambda c: c["engines"]["codex"].__setitem__("effort", "")))
        self.assertTrue(broken(lambda c: c["engines"]["codex"].__setitem__("effort", "huge")))

    def test_no_codex_plugins_yet(self):
        self.assertTrue(broken(lambda c: c["engines"]["codex"]["plugins"].append("x")))

    def test_three_to_five_tests(self):
        self.assertTrue(broken(lambda c: c.__setitem__("tests", c["tests"][:2])))
        self.assertTrue(broken(lambda c: c.__setitem__("tests", c["tests"] * 2)))

    def test_sources_with_a_date(self):
        self.assertTrue(broken(lambda c: c.__setitem__("sources", [])))
        self.assertTrue(broken(lambda c: c["sources"][0].__setitem__("checked", "yesterday")))

    def test_a_card_that_names_nothing_outside_needs_no_source(self):
        def plain(c):
            c.update(skills=[], skills_later=[], sources=[])
        self.assertFalse(broken(plain))
        self.assertTrue(broken(lambda c: (plain(c), c.__setitem__("skills", ["official:good"]))))
        self.assertTrue(broken(lambda c: (plain(c), c["engines"]["claude"].__setitem__("plugins", ["p"]))))
        self.assertTrue(broken(lambda c: (plain(c), c.__setitem__("connectors", [{"name": "n", "why": "w"}]))))

    def test_tested_needs_the_run(self):
        self.assertTrue(broken(lambda c: c.__setitem__("status", "tested")))

    def test_programs_must_be_declared(self):
        self.assertTrue(broken(lambda c: c["skills"].append("official:tools")))
        def declared(c):
            c["skills"].append("official:tools")
            c["needs"] = ["commands"]
        self.assertFalse(broken(declared))
        self.assertTrue(broken(lambda c: c.__setitem__("needs", ["wings"])))

    def test_answer_keys_must_exist(self):
        self.assertTrue(broken(lambda c: c.__setitem__("answer_keys", "catalog/card-tests/nowhere.md")))
        self.assertTrue(broken(lambda c: c.__setitem__("answer_keys", "the keys are somewhere")))

    def test_both_languages(self):
        self.assertTrue(broken(lambda c: c["name"].pop("ar")))


class Index(unittest.TestCase):
    """The open program has no plans: the generated index names the cards and nothing about buying."""

    def test_the_index_says_nothing_about_plans(self):
        index = mc.build_index({"notes": CARD})
        self.assertEqual(set(index), {"cards"})
        self.assertNotIn("plans", index["cards"][0])


class Plans(unittest.TestCase):
    """a card that leaves the lock is for the programmer's plan alone."""

    def test_a_card_inside_the_lock_is_on_every_plan(self):
        self.assertEqual(mc.plans_for(CARD), mc.PLANS)

    def test_a_card_that_runs_commands_is_the_programmers_alone(self):
        card = dict(CARD, needs=["commands"])
        self.assertEqual(mc.plans_for(card), ("developer",))
        cards = {"notes": CARD, "tools": dict(card, id="tools")}
        for plan in ("free", "plan10", "plan20", "plan50"):
            self.assertEqual(mc.offered(cards, plan), ["notes"], plan)
        self.assertEqual(mc.offered(cards, "developer"), ["notes", "tools"])

    def test_an_unknown_plan_gets_nothing(self):
        self.assertEqual(mc.offered({"notes": CARD}, ""), [])
        self.assertEqual(mc.offered({"notes": CARD}, "gold"), [])

    def test_the_real_cards_that_run_commands_are_locked(self):
        for card in mc.load_cards().values():
            with self.subTest(card=card["id"]):
                if "commands" in (card.get("needs") or []):
                    self.assertNotIn("free", mc.plans_for(card))
                    self.assertNotIn("plan50", mc.plans_for(card))


# The engines' lists as they read (models-last.json), trimmed.
CLAUDE = [
    {"value": "opus[1m]", "label": "Opus 5.5 with 1M context", "efforts": ["low", "medium", "high"], "newest": True},
    {"value": "claude-fable-5-1[1m]", "label": "Fable 5.1", "efforts": ["high"], "newest": True},
    {"value": "sonnet", "label": "Sonnet 5", "efforts": ["low", "medium", "high"], "newest": True},
    {"value": "haiku", "label": "Haiku 4.5", "efforts": [], "newest": True},
]
CODEX = [
    {"value": "gpt-6-astra", "label": "GPT-6 Astra", "efforts": ["medium", "high"], "newest": True},
    {"value": "gpt-6-sol", "label": "GPT-6 Sol", "efforts": ["medium", "high"], "newest": True},
    {"value": "gpt-6-luna", "label": "GPT-6 Luna", "efforts": ["medium"], "newest": True},
    {"value": "gpt-5.6-sol", "label": "GPT-5.6 Sol", "efforts": ["medium"], "newest": False},
    {"value": "gpt-5.5", "label": "GPT-5.5", "efforts": ["medium"], "upgrade": "gpt-5.6-sol", "newest": False},
]


class Levels(unittest.TestCase):
    def test_each_level_is_a_family(self):
        pick = lambda engine, level, rows: mc.model_for(engine, {"level": level, "effort": "medium"}, rows)["model"]
        self.assertEqual([pick("claude", l, CLAUDE) for l in mc.LEVELS], ["opus[1m]", "sonnet", "sonnet"])
        self.assertEqual([pick("codex", l, CODEX) for l in mc.LEVELS], ["gpt-6-astra", "gpt-6-sol", "gpt-6-luna"])

    def test_strong_is_never_fable(self):
        # Fable runs on usage credits on most plans; a card must not walk a user into a bill.
        rows = [r for r in CLAUDE if r["value"] != "opus[1m]"]
        got = mc.model_for("claude", {"level": "strong", "effort": "high"}, rows)
        self.assertEqual((got["model"], got["level"]), ("sonnet", "balanced"))

    def test_a_locked_or_old_model_is_skipped_downwards(self):
        rows = [dict(r, locked=True) if r["value"] == "gpt-6-sol" else r for r in CODEX]
        got = mc.model_for("codex", {"level": "balanced", "effort": "medium"}, rows)
        self.assertEqual((got["model"], got["level"]), ("gpt-6-luna", "fast"))

    def test_claude_is_opus_or_sonnet_never_haiku(self):
        
        for level in mc.LEVELS:
            self.assertNotEqual(mc.model_for("claude", {"level": level}, CLAUDE).get("model"), "haiku")
        only_haiku = [r for r in CLAUDE if r["value"] == "haiku"]
        self.assertEqual(mc.model_for("claude", {"level": "fast"}, only_haiku), {})   # said, not Haiku

    def test_the_newest_version_of_the_family(self):
        rows = [{"value": "claude-sonnet-4-5", "label": "Sonnet 4.5", "efforts": ["medium"], "newest": True}, *CLAUDE]
        self.assertEqual(mc.model_for("claude", {"level": "balanced"}, rows)["model"], "sonnet")

    def test_an_effort_the_model_lacks_falls_to_the_default(self):
        self.assertEqual(mc.model_for("codex", {"level": "fast", "effort": "low"}, CODEX)["effort"], "")
        self.assertEqual(mc.model_for("claude", {"level": "strong", "effort": "high"}, CLAUDE)["effort"], "high")

    def test_nothing_fits_is_said_not_guessed(self):
        self.assertEqual(mc.model_for("codex", {"level": "fast", "effort": "low"}, []), {})


if __name__ == "__main__":
    unittest.main()
