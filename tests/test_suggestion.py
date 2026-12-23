"""The next reply a minion suggests is cut out of its answer before anything sees it."""
import unittest

import hub


class SplitTest(unittest.TestCase):
    def test_the_line_is_cut_and_returned(self) -> None:
        body, said = hub.split_suggestion("صلّحتها.\n\nبدك صلّح التانية؟\n[[اقتراح: اي صلّحها]]")
        self.assertEqual(body, "صلّحتها.\n\nبدك صلّح التانية؟")
        self.assertEqual(said, "اي صلّحها")

    def test_no_marker_leaves_the_reply_alone(self) -> None:
        self.assertEqual(hub.split_suggestion("جواب [[رابط]] عادي"), ("جواب [[رابط]] عادي", ""))

    def test_an_unclosed_marker_is_still_cut(self) -> None:
        # A reply stopped half way through the line leaves no half marker in the notebook.
        self.assertEqual(hub.split_suggestion("خلصت.\n[[اقتراح: اي كم"), ("خلصت.", ""))

    def test_a_long_suggestion_is_capped(self) -> None:
        _, said = hub.split_suggestion(f"ok\n[[اقتراح: {'كلمة ' * 60}]]")
        self.assertLessEqual(len(said), hub.SUGGEST_MAX)

    def test_the_block_can_be_the_line_alone(self) -> None:
        self.assertEqual(hub.split_suggestion("[[اقتراح: كمّل]]"), ("", "كمّل"))


class ArrivingTest(unittest.TestCase):
    def test_a_half_written_marker_never_reaches_the_voice(self) -> None:
        for tail in ("[", "[[", "[[اق", "[[اقتراح:", "[[اقتراح: اي"):
            with self.subTest(tail=tail):
                self.assertEqual(hub._before_suggestion(f"جملة أولى.\n{tail}"), "جملة أولى.\n")

    def test_ordinary_text_is_untouched(self) -> None:
        self.assertEqual(hub._before_suggestion("جملة أولى.\nجملة تان"), "جملة أولى.\nجملة تان")


Q = '[[سؤال: {"q": "بأيّهن بلّش؟", "options": [{"label": "الأول (الأنسب)", "desc": "أرخص"}, {"label": "التاني"}], "multi": false}]]'


class QuestionTest(unittest.TestCase):
    def test_a_question_is_cut_and_parsed(self) -> None:
        body, asked = hub.split_questions(f"عندي سؤال:\n{Q}\nوبس.")
        self.assertEqual(body, "عندي سؤال:\nوبس.")
        self.assertEqual(asked, [{"q": "بأيّهن بلّش؟", "multi": False, "options": [
            {"label": "الأول (الأنسب)", "desc": "أرخص"}, {"label": "التاني", "desc": ""}]}])

    def test_several_questions_in_one_reply(self) -> None:
        body, asked = hub.split_questions(f"سؤالين:\n{Q}\n{Q}")
        self.assertEqual((body, len(asked)), ("سؤالين:", 2))

    def test_brackets_inside_the_json_do_not_close_it(self) -> None:
        raw = '[[سؤال: {"q": "a]]b", "options": [{"label": "x]]"}, {"label": "y"}]}]]'
        _, asked = hub.split_questions(raw)
        self.assertEqual(asked[0]["options"][0]["label"], "x]]")

    def test_broken_json_is_cut_not_shown(self) -> None:
        self.assertEqual(hub.split_questions('قبل\n[[سؤال: {"q": "ناقص'), ("قبل", []))

    def test_one_option_is_not_a_question(self) -> None:
        body, asked = hub.split_questions('x\n[[سؤال: {"q": "?", "options": [{"label": "وحيد"}]}]]')
        self.assertEqual((body, asked), ("x", []))

    def test_the_voice_never_starts_on_a_question(self) -> None:
        self.assertEqual(hub._before_suggestion('جملة.\n[[سؤال: {"q": "بأ'), "جملة.\n")
        self.assertEqual(hub._before_suggestion("جملة.\n[[سؤ"), "جملة.\n")


class NoteTest(unittest.TestCase):
    def test_the_minion_is_told_the_exact_marker(self) -> None:
        self.assertIn(hub.SUGGEST_OPEN, hub.SUGGEST_NOTE)
        self.assertIn(hub.SUGGEST_CLOSE, hub.SUGGEST_NOTE)

    def test_the_minion_is_told_the_message_is_for_it_by_name(self) -> None:
        # Without its name the minion wrote about itself:.
        self.assertIn("(بانانا)", hub.SUGGEST_NOTE.format(name="بانانا"))

    def test_the_notes_are_english_and_name_nobody(self) -> None:
        # The model is told in English, and the notes name no one.
        for note in (hub.LANGUAGE_NOTE, hub.TODAY_LINE, hub.SPOKEN_BREVITY, hub.SUGGEST_NOTE, hub.ASK_NOTE,
                     hub.REFINE_NOTE, hub.PROGRESS_NOTE, hub.REPLY_NOTE, hub.RETRACTED):
            self.assertNotRegex(note, "[؀-ۿ]", note[:40])


class EnglishMarkersTest(unittest.TestCase):
    """Item 43: the notes ask for English markers; a conversation begun before still writes Arabic ones."""

    def test_the_english_suggestion(self) -> None:
        self.assertEqual(hub.split_suggestion("Done.\n[[suggest: go on]]"), ("Done.", "go on"))

    def test_the_english_question_and_the_old_one_in_one_reply(self) -> None:
        new = '[[ask: {"q": "Which?", "options": [{"label": "A"}, {"label": "B"}]}]]'
        body, asked = hub.split_questions(f"first\n{new}\nthen\n{Q}\nend")
        self.assertEqual((body, [a["q"] for a in asked]), ("first\nthen\nend", ["Which?", "بأيّهن بلّش؟"]))

    def test_the_english_refinements(self) -> None:
        self.assertEqual(hub.split_refinements("Text.\n[[refine: shorter | warmer]]"),
                         ("Text.", ["shorter", "warmer"]))

    def test_the_voice_never_starts_on_either(self) -> None:
        for tail in ("[[sug", "[[ask:", "[[refine: sh", "[[اقتراح:"):
            with self.subTest(tail=tail):
                self.assertEqual(hub._before_suggestion(f"Line.\n{tail}"), "Line.\n")

    def test_english_advice_is_not_a_suggestion(self) -> None:
        self.assertEqual(hub.fit_suggestion("tell Banana to do it", "Banana"), "")
        self.assertEqual(hub.fit_suggestion("ask Banana for the list", "Banana"), "")
        self.assertEqual(hub.fit_suggestion("fix the button and try it", "Banana"), "fix the button and try it")


class FitTest(unittest.TestCase):
    """A suggestion is a message the user sends to THIS minion as it stands, not advice to them."""

    def test_the_complaint_itself_is_dropped(self) -> None:
        self.assertEqual(hub.fit_suggestion("قول لبانانا تعمل هيك", "بانانا"), "")

    def test_advice_to_them_is_dropped_whoever_it_names(self) -> None:
        for line in ("قول لغاما يراجع العقد", "قل لألفا يصلّحها", "اطلب من بيتا تمرين", "قلّه يكمّل"):
            with self.subTest(line=line):
                self.assertEqual(hub.fit_suggestion(line, "بانانا"), "")

    def test_the_minion_talking_about_itself_is_dropped(self) -> None:
        for line in ("خلّي بانانا ترتّب الملفات", "بدي من بانانا خطة", "ابعت لـبانانا الملف"):
            with self.subTest(line=line):
                self.assertEqual(hub.fit_suggestion(line, "بانانا"), "")

    def test_a_latin_name_is_matched_whatever_the_case(self) -> None:
        self.assertEqual(hub.fit_suggestion("خلّي sigma يكمّل", "Sigma"), "")

    def test_a_message_to_the_minion_is_kept(self) -> None:
        for line in ("اي كمّل بالتانية", "صلّح الزر وجرّبه", "شو الفرق بين الاتنين؟",
                     "اي بانانا ابدا", "اسأل غاما عن العقد"):   # naming another minion is their to send
            with self.subTest(line=line):
                self.assertEqual(hub.fit_suggestion(line, "بانانا"), line)


class RefineTest(unittest.TestCase):
    """Reshaping options under a text it wrote."""

    def test_the_line_is_cut_and_its_options_returned(self) -> None:
        body, options = hub.split_refinements("هاد الإعلان:\n\nنص الإعلان.\n[[تعديلات: عفوي أكتر | تفاصيل أكتر | أطول]]")
        self.assertEqual(body, "هاد الإعلان:\n\nنص الإعلان.")
        self.assertEqual(options, ["عفوي أكتر", "تفاصيل أكتر", "أطول"])

    def test_before_or_after_the_suggestion_both_lines_go(self) -> None:
        for text in ("نص.\n[[تعديلات: أقصر | أطول]]\n[[اقتراح: اي]]", "نص.\n[[اقتراح: اي]]\n[[تعديلات: أقصر | أطول]]"):
            with self.subTest(text=text):
                body, options = hub.split_refinements(text)
                body, said = hub.split_suggestion(body)
                self.assertEqual((body, said, options), ("نص.", "اي", ["أقصر", "أطول"]))

    def test_one_option_or_too_long_ones_are_no_options(self) -> None:
        self.assertEqual(hub.split_refinements("x\n[[تعديلات: وحيد]]"), ("x", []))
        self.assertEqual(hub.split_refinements(f"x\n[[تعديلات: {'ك' * 60} | أقصر]]"), ("x", []))

    def test_at_most_three_quotes_stripped_and_no_repeats(self) -> None:
        _, options = hub.split_refinements("x\n[[تعديلات: «أ» | ب · ب | ج | د]]")
        self.assertEqual(options, ["أ", "ب", "ج"])

    def test_an_unclosed_marker_is_cut(self) -> None:
        self.assertEqual(hub.split_refinements("نص.\n[[تعديلات: أقص"), ("نص.", []))

    def test_the_voice_never_starts_on_it(self) -> None:
        for tail in ("[[ت", "[[تعديلات:", "[[تعديلات: أقصر |"):
            with self.subTest(tail=tail):
                self.assertEqual(hub._before_suggestion(f"جملة.\n{tail}"), "جملة.\n")

    def test_the_minion_is_told_the_exact_marker(self) -> None:
        self.assertIn(hub.REFINE_OPEN, hub.REFINE_NOTE)
        self.assertIn(hub.SUGGEST_CLOSE, hub.REFINE_NOTE)


if __name__ == "__main__":
    unittest.main()
