r"""Reading the checked skills index: model_cards looks a skill up here (load, by_id).

Offline, one file, read as it is.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
CATALOG = ROOT / "catalog"
INDEX = CATALOG / "skills-index.json"


def load(path: Path = INDEX) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def by_id(index: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {entry["id"]: entry for entry in index.get("skills", [])}
