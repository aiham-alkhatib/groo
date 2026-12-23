"""A test's language is its own, never the machine's (project rule tests do not read
settings.json). The server's sentences come from the books by the panel's language since stage 4
, and this machine is set to English -- so a test that checks the Arabic words says so:

    from tests.lang_fixture import in_arabic
    setUpModule = in_arabic
"""
from __future__ import annotations

import unittest
from unittest import mock

import i18n


def in_language(code: str) -> None:
    pin = mock.patch.object(i18n, "language", return_value=code)
    pin.start()
    unittest.addModuleCleanup(pin.stop)


def in_arabic() -> None:
    in_language("ar")


def in_english() -> None:
    in_language("en")
