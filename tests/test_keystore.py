"""The key store: what it keeps, what it refuses, and that a page is told yes or no and nothing else.

The store here is a dictionary: no test writes to this machine's credential store."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import keystore  # noqa: E402
import routes_programmers as routes  # noqa: E402


class Fake:
    def __init__(self):
        self.kept: dict[str, bytes] = {}

    def write(self, name, secret):
        self.kept[name] = secret

    def read(self, name):
        return self.kept.get(name)

    def delete(self, name):
        return self.kept.pop(name, None) is not None


class KeyStore(unittest.TestCase):
    def setUp(self):
        self.fake = Fake()
        before = keystore._store
        keystore._store = self.fake
        self.addCleanup(setattr, keystore, "_store", before)

    def test_a_key_comes_back_as_it_went_in(self):
        keystore.put("gemini", "AIza-example_key.123")
        self.assertEqual(keystore.get("gemini"), "AIza-example_key.123")

    def test_a_paste_loses_its_spaces_and_line_end(self):
        keystore.put("openai", "  sk-example-0123456789\r\n")
        self.assertEqual(keystore.get("openai"), "sk-example-0123456789")

    def test_each_service_has_its_own_entry_under_the_programs_name(self):
        keystore.put("gemini", "gemini-key-1")
        keystore.put("openai", "openai-key-1")
        self.assertEqual(sorted(self.fake.kept), ["groo/gemini", "groo/openai"])

    def test_no_key_is_an_empty_answer(self):
        self.assertEqual(keystore.get("gemini"), "")

    def test_what_is_not_a_key_is_refused_and_nothing_is_written(self):
        for bad in ("", "short", "two words here", "line one\nline two", "مفتاح-عربي-طويل", "x" * 513):
            with self.assertRaises(keystore.KeyStoreError, msg=repr(bad)):
                keystore.put("gemini", bad)
        self.assertEqual(self.fake.kept, {})

    def test_the_refusal_never_repeats_the_key(self):
        with self.assertRaises(keystore.KeyStoreError) as caught:
            keystore.put("gemini", "secret with spaces 12345")
        self.assertNotIn("secret", str(caught.exception))

    def test_an_unknown_service_is_refused_everywhere(self):
        for call in (lambda: keystore.put("elsewhere", "a-good-key-123"),
                     lambda: keystore.get("elsewhere"), lambda: keystore.forget("elsewhere")):
            with self.assertRaises(keystore.KeyStoreError):
                call()

    def test_forget_says_whether_there_was_one(self):
        keystore.put("gemini", "gemini-key-1")
        self.assertTrue(keystore.forget("gemini"))
        self.assertFalse(keystore.forget("gemini"))
        self.assertEqual(keystore.get("gemini"), "")

    def test_held_says_yes_or_no_and_never_the_key(self):
        keystore.put("gemini", "gemini-key-1")
        said = keystore.held()
        self.assertEqual(said, {"gemini": True, "openai": False})
        self.assertNotIn("gemini-key-1", repr(said))


class Routes(KeyStore):
    """The page's two paths: what it sends in, and that nothing of a key comes back."""

    def call(self, handler, **body):
        said = []
        handler(SimpleNamespace(_json=lambda data, code=200: said.append((code, data))),
                SimpleNamespace(body=body))
        return said[0]

    def test_a_key_goes_in_and_only_yes_comes_back(self):
        code, data = self.call(routes._api_keys_set, service="openai", key="sk-example-0123456789")
        self.assertEqual((code, data), (200, {"held": {"gemini": False, "openai": True}}))
        self.assertEqual(keystore.get("openai"), "sk-example-0123456789")
        self.assertNotIn("sk-example", repr(self.call(routes._api_keys)))

    def test_forget_removes_it(self):
        keystore.put("gemini", "gemini-key-1")
        code, data = self.call(routes._api_keys_set, service="gemini", forget=True)
        self.assertEqual((code, data["held"]["gemini"]), (200, False))

    def test_a_bad_key_or_service_is_a_400_that_never_repeats_what_was_sent(self):
        code, data = self.call(routes._api_keys_set, service="gemini", key="two words 12345")
        self.assertEqual(code, 400)
        self.assertNotIn("two words", repr(data))
        self.assertEqual(self.call(routes._api_keys_set, service="elsewhere", key="a-good-key-123")[0], 400)
        self.assertEqual(self.fake.kept, {})

    def test_both_paths_are_in_the_editions_table(self):
        self.assertIs(routes.ROUTES["GET"]["/api/keys"].run, routes._api_keys)
        self.assertIs(routes.ROUTES["POST"]["/api/keys"].run, routes._api_keys_set)


if __name__ == "__main__":
    unittest.main()
