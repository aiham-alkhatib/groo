"""What the factory writes carries nothing of the machine it ran on.

WHY: a seat of the card company signed a cover letter with the real e-mail of the account
the session ran on -- a subscription session can see it, and the job coach wrote it where a name
goes. It was caught by eye and taken out before it reached git.: the seat is told
not to (card_tests.ACCOUNT_RULE), and this makes sure, whatever the seat does:

  scrub(text) every real-looking e-mail address and user folder in `text`, replaced by a mark.
                The factory passes everything it writes through this.
  find(root) what is still there, file by file -- the test (tests/test_leak_guard.py) runs it on
                catalog/ and fails the suite when anything is found, so nothing gets committed.

Real-looking: an address that is neither on a domain kept for examples (RFC 2606: example.*,.test,
.invalid,.localhost) nor written in a card's own test tasks (`*prompts.json` -- the made-up company
and the phishing trap a test hands the minion come back in its answers, and they are nobody's), and
any home folder (C:\\Users\\<name>, /Users/<name>, /home/<name>).
Nothing here knows whose address it is: no name or address is written in this file.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)")
# \\\\ too: a path inside JSON has its backslashes doubled.
HOME = re.compile(r"(?i)\b[A-Z]:(?:\\\\|\\|/)Users(?:\\\\|\\|/)(?!Public\b|Default\b)[^\\/\s\"'<>]+"
                  r"|/(?:Users|home)/(?!shared\b)[A-Za-z0-9._-]+")
EXAMPLE_DOMAINS = re.compile(r"(?i)(^|\.)(example\.(com|org|net)|example|test|invalid|localhost)$")
MARK_EMAIL = "[email]"
MARK_HOME = "[home folder]"
TEXT = {".json", ".jsonl", ".md", ".txt", ".yaml", ".yml"}


CATALOG = Path(__file__).resolve().parent / "catalog"


def made_up(root: Path = CATALOG) -> set[str]:
    """Every address the cards' test tasks invent, lower-cased."""
    found = set()
    for path in Path(root).rglob("*prompts.json"):
        try:
            found |= {m[0].lower() for m in EMAIL.finditer(path.read_text(encoding="utf-8"))}
        except (OSError, UnicodeDecodeError):
            continue
    return found


def _real(match: re.Match, allowed: set[str]) -> bool:
    return not EXAMPLE_DOMAINS.search(match[1]) and match[0].lower() not in allowed


def scrub(text: str, allowed: set[str] | None = None) -> str:
    allowed = made_up() if allowed is None else allowed
    text = EMAIL.sub(lambda m: MARK_EMAIL if _real(m, allowed) else m[0], text)
    return HOME.sub(MARK_HOME, text)


def find_in(text: str, allowed: set[str] | None = None) -> list[str]:
    """The kinds of trace in `text`, one entry each, never the trace itself (the report is shown)."""
    allowed = made_up() if allowed is None else allowed
    kinds = []
    if any(_real(m, allowed) for m in EMAIL.finditer(text)):
        kinds.append("email")
    if HOME.search(text):
        kinds.append("home folder")
    return kinds


def find(root: Path) -> list[tuple[str, str]]:
    allowed = made_up()
    out = []
    for path in sorted(Path(root).rglob("*")):
        if path.is_file() and path.suffix in TEXT:
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            out += [(str(path.relative_to(root)), kind) for kind in find_in(text, allowed)]
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    hits = find(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "catalog")
    for name, kind in hits:
        print(f"{kind:12} {name}")
    raise SystemExit(1 if hits else 0)
