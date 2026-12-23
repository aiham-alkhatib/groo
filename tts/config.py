"""Voice settings for the hub.

One section of settings.json, so retuning a voice is the same edit in the same
file as changing anything else. This module stays as the name the rest of the
tts package already imports."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

# The project root: where settings.json lives, and where the rest of the tts
# package still reaches for the files that are not settings (the Google key,
# the ledgers). This module is the one in the package that has to look out.
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import settings as app_settings                              # noqa: E402


def settings() -> dict[str, Any]:
    return app_settings.section("voice")


def remember(key: str, value: Any) -> None:
    """One voice setting written back, with everything else left alone."""
    app_settings.remember("voice", key, value)
