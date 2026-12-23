"""Where the Gemini voice finds its key: the environment, then the user's key in the store -- and
what it says when there is none, which is read on a screen and so names no file."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import keystore  # noqa: E402
from tts import engine  # noqa: E402


class Kept:
    def __init__(self, secret=None, fail=False):
        self.secret, self.fail = secret, fail

    def read(self, name):
        if self.fail:
            raise keystore.KeyStoreError("refused")
        return self.secret if name.endswith("/gemini") else None


class GeminiKey(unittest.TestCase):
    def find(self, store, env=""):
        with mock.patch.object(keystore, "_store", store), \
             mock.patch.dict("os.environ", {"GOOGLE_API_KEY": env}):
            return engine.api_key()

    def test_the_environment_comes_first(self):
        self.assertEqual(self.find(Kept(b"from-the-store"), env=" from-the-env "), "from-the-env")

    def test_then_the_users_key(self):
        self.assertEqual(self.find(Kept(b"from-the-store")), "from-the-store")

    def test_no_key_says_where_to_add_one_and_names_no_path(self):
        for store in (Kept(), Kept(fail=True)):
            with self.assertRaises(engine.TTSError) as caught:
                self.find(store)
            said = str(caught.exception)
            self.assertIn("Settings", said)
            for mark in ("\\", "/", ".env", ".json"):
                self.assertNotIn(mark, said)


if __name__ == "__main__":
    unittest.main()
