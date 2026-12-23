"""Designing a minion from a sentence -- the checking half (conceive.py).

The call either answers or times out, and there is nothing to test in that. What is worth testing is
everything that happens to the answer afterwards, because this is text from a language model being
turned into a minion:

  - a skill it names that this machine does not have is dropped, not installed. That is the whole
    reason the skills library was designed the way it was, and a design call is a second door onto
    the same room;
  - an id that is malformed, or already worn, is replaced rather than refused -- the user pressed a button
    and should get a minion, and the id is not a field the user was ever asked about;
  - a face is one glyph. A model asked for an emoji sometimes answers "🎯 (هدف)";
  - a paragraph where a name belongs is cut, because `create` turns a name into a folder;
  - and the design also proposes permissions, so the same suspicion applies twice over:
    a switch the program does not have is dropped, a missing switch is a no rather than a guess, and
    a folder name that is not on the shelf handed in never becomes a path. A design that grants is
    exactly why the checking here has to be tighter, not looser.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import conceive                                                  # noqa: E402

OFFERED = {"store:docx", "vault:legal-advisor", "tool:brandkit"}
TAKEN = {"banana", "alpha", "gamma"}
# The five switch keys and a shelf of projects, handed in the way the server hands in the real
# ones -- this test knows nothing about the vault and needs nothing from it.
KEYS = ["read", "write", "run", "web", "notes"]
PROJECTS = {"الضرائب", "تعلّم اللغة", "الدراسة"}


def judged(**raw):
    base = {"name": "سيغما", "id": "sigma", "emoji": "📈", "field": "إطلاق المنتج",
            "style": "احكي بلهجة شامية.", "skills": [], "why": "لأنه كذا"}
    base.update(raw)
    return conceive.judge(base, OFFERED, TAKEN, KEYS, PROJECTS)


class PromptTest(unittest.TestCase):
    def test_the_prompt_asks_for_the_users_language_not_one_dialect(self):
        # A prompt asking for "an Arabic name" and "natural Syrian Levantine" would force that on
        # every user. It asks for the language and dialect of the description.
        self.assertNotRegex(conceive.ASK, "[؀-ۿ]")
        for word in ("Syrian", "Levantine", "Arabic"):
            self.assertNotIn(word, conceive.ASK)
        self.assertIn("language and dialect of the description", conceive.ASK)
        conceive.ASK.format(want="w", taken="t", skills_max=1, folders_max=1, groups="g", projects="p", shelf="s",
                            panel="English")

    def test_the_why_line_is_in_the_panels_language(self):
        # an English panel showed the "why" in Arabic. It is the one line the page shows
        # as the user's own reading, so it follows the panel, and one in the wrong script is dropped.
        self.assertIn("written in {panel}", conceive.ASK)
        self.assertEqual(conceive.why_fits("لأنه كذا", "en"), "")
        self.assertEqual(conceive.why_fits("Because it asks first.", "en"), "Because it asks first.")
        self.assertEqual(conceive.why_fits("لأنه كذا", "ar"),
                         "لأنه كذا")


class JudgeTest(unittest.TestCase):
    def test_a_clean_answer_passes_through(self):
        out = judged(skills=["store:docx"])
        self.assertEqual(out["name"], "سيغما")
        self.assertEqual(out["id"], "sigma")
        self.assertEqual(out["emoji"], "📈")
        self.assertEqual(out["skills"], ["store:docx"])

    def test_an_invented_skill_is_dropped(self):
        out = judged(skills=["store:docx", "store:does-not-exist", "vault:legal-advisor"])
        self.assertEqual(out["skills"], ["store:docx", "vault:legal-advisor"])

    def test_the_same_skill_twice_is_once(self):
        self.assertEqual(judged(skills=["store:docx", "store:docx"])["skills"], ["store:docx"])

    def test_too_many_skills_are_cut(self):
        out = judged(skills=list(OFFERED) * 4)
        self.assertLessEqual(len(out["skills"]), conceive.SKILLS_MAX)

    def test_a_taken_id_is_replaced(self):
        out = judged(id="alpha")
        self.assertNotIn(out["id"], TAKEN)
        self.assertTrue(conceive.ID_OK.match(out["id"]))

    def test_a_malformed_id_is_replaced(self):
        for bad in ("Sigma", "3marco", "mar co", "مـاركو", "", "-sigma"):
            out = judged(id=bad)
            self.assertTrue(conceive.ID_OK.match(out["id"]), bad)
            self.assertNotIn(out["id"], TAKEN)

    def test_a_face_is_one_glyph(self):
        self.assertEqual(judged(emoji="📈 (نمو)")["emoji"], "📈")
        self.assertEqual(judged(emoji="   🦊  ")["emoji"], "🦊")
        self.assertEqual(judged(emoji="")["emoji"], "")

    def test_long_fields_are_cut_not_refused(self):
        out = judged(name="ا" * 200, field="ب" * 200, style="ج" * 900, why="د" * 900)
        self.assertLessEqual(len(out["name"]), conceive.NAME_MAX)
        self.assertLessEqual(len(out["field"]), conceive.FIELD_MAX)
        self.assertLessEqual(len(out["style"]), conceive.STYLE_MAX)
        self.assertLessEqual(len(out["why"]), conceive.WHY_MAX)

    def test_no_name_is_the_one_refusal(self):
        with self.assertRaises(conceive.Cannot):
            judged(name="   ")

    def test_raw_tool_names_are_still_not_a_way_in(self):
        # The design proposes by switch key now, never by tool name or by path. A model that
        # writes the old field names is writing into a field nothing reads.
        out = conceive.judge({"name": "سيغما", "id": "sigma",
                              "allowed_tools": ["Bash"], "add_dirs": ["C:/"]},
                             OFFERED, TAKEN, KEYS, PROJECTS)
        self.assertNotIn("allowed_tools", out)
        self.assertNotIn("add_dirs", out)
        self.assertEqual(out["powers"], {k: False for k in KEYS})

    def test_the_switches_it_sets_come_back_as_booleans(self):
        out = judged(powers={"read": True, "run": True, "web": False})
        self.assertTrue(out["powers"]["read"])
        self.assertTrue(out["powers"]["run"])
        self.assertFalse(out["powers"]["web"])

    def test_a_switch_this_program_does_not_have_is_dropped(self):
        out = judged(powers={"read": True, "sudo": True, "everything": True})
        self.assertEqual(sorted(out["powers"]), sorted(KEYS))

    def test_a_missing_switch_is_a_no_not_a_guess(self):
        # Silence must not grant. The whole reason for asking is that an unanswered
        # switch is the case where nobody decided -- and nobody deciding is "no".
        out = judged(powers={"read": True})
        self.assertTrue(out["powers"]["read"])
        self.assertFalse(out["powers"]["run"])
        self.assertFalse(out["powers"]["write"])

    def test_powers_that_are_not_an_object_grant_nothing(self):
        for junk in ("كل شي", ["read", "run"], None, 7):
            self.assertEqual(judged(powers=junk)["powers"], {k: False for k in KEYS})

    def test_an_invented_folder_never_becomes_a_path(self):
        # The sharpest one here. A skill name off the shelf is a dead string; a folder name
        # off the shelf is a place somebody reads files out of.
        out = judged(folders=["الضرائب", "C:/Users", "..", "مشروع ما بيوجد"])
        self.assertEqual(out["folders"], ["الضرائب"])

    def test_the_same_folder_twice_is_once_and_too_many_are_cut(self):
        out = judged(folders=["الضرائب", "الضرائب"])
        self.assertEqual(out["folders"], ["الضرائب"])
        out = judged(folders=list(PROJECTS) * 4)
        self.assertLessEqual(len(out["folders"]), conceive.FOLDERS_MAX)

    def test_a_design_asked_without_a_shelf_grants_nothing(self):
        # The old two-argument call, which the panel no longer makes. It must not start
        # granting by default if something somewhere still uses it.
        out = conceive.judge({"name": "سيغما", "powers": {"run": True},
                              "folders": ["الضرائب"]}, OFFERED, TAKEN)
        self.assertEqual(out["powers"], {})
        self.assertEqual(out["folders"], [])


class ReadingTest(unittest.TestCase):
    def test_json_is_found_inside_whatever_wraps_it(self):
        for wrapped in ('{"name":"x"}',
                        'هاد التصميم:\n```json\n{"name":"x"}\n```',
                        'كلام قبل {"name":"x"} وكلام بعد'):
            self.assertEqual(conceive._json_of(wrapped)["name"], "x")

    def test_an_answer_with_no_object_is_refused(self):
        for bad in ("", "ما قدرت", "[1,2,3]"):
            with self.assertRaises(conceive.Cannot):
                conceive._json_of(bad)

    def test_a_shelf_lists_ids_a_model_can_pick(self):
        said = conceive._shelf([{"id": "store:docx", "description": "بتعمل ملفات وورد"},
                                {"id": "", "description": "بلا معرّف"}])
        self.assertIn("store:docx", said)
        self.assertEqual(len(said.strip().split("\n")), 1)

    def test_an_empty_description_is_refused_before_any_call(self):
        # Never reaches the engine: a press on an empty box must not cost anything.
        with self.assertRaises(conceive.Cannot):
            conceive.design("  ", [], [])


if __name__ == "__main__":
    unittest.main()
