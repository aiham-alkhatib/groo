"""A minion born with no model named gets the engine's everyday one."""
import unittest

import newborn

CLAUDE = [{"value": "claude-opus-5-5", "label": "Opus 5.5"}, {"value": "claude-fable-5-1", "label": "Fable 5.1", "locked": True},
          {"value": "sonnet", "label": "Sonnet 5"}, {"value": "claude-haiku-4-5", "label": "Haiku 4.5"}]
CODEX = [{"value": "gpt-6-astra", "label": "GPT-6 Astra"}, {"value": "gpt-6-sol", "label": "GPT-6 Sol"},
         {"value": "gpt-6-luna", "label": "GPT-6 Luna"}, {"value": "gpt-5.6-luna", "label": "GPT-5.6 Luna"}]


class DefaultModel(unittest.TestCase):
    def test_claude_gets_sonnet_not_opus_nor_haiku(self):
        self.assertEqual(newborn.default_model("claude", CLAUDE), "sonnet")

    def test_codex_gets_its_cheapest_family_at_its_newest(self):
        self.assertEqual(newborn.default_model("codex", CODEX), "gpt-6-luna")

    def test_a_locked_one_is_not_given(self):
        rows = [dict(r, locked=True) if "luna" in r["value"] else r for r in CODEX]
        self.assertEqual(newborn.default_model("codex", rows), "")

    def test_no_list_yet_means_no_model_as_before(self):
        self.assertEqual(newborn.default_model("claude", None), "")
        self.assertEqual(newborn.default_model("antigravity", CLAUDE), "")


if __name__ == "__main__":
    unittest.main()
