r"""The product's own small constitution: the general rules every minion works by.

WHY IT EXISTS

A user's own vault may carry a constitution; without this file a new minion would have no rules at
all. Rules about one user stay in that user's vault; the rules that make any minion work better
belong to the product, and only those are here.

WHY NOT A FILE IN THE MINION'S FOLDER

That was the first proposal, and it does not reach anybody: every minion runs brokered, and a
brokered session refuses to launch under a CLAUDE.md rather than load one (brokered.instructions_
above). The text instead rides the channel the date line already rides -- the turn's note:

  Claude the note is `--append-system-prompt`: the system prompt, fixed text, cached like any
          constitution would be. Every turn, because every launch needs it.
  Codex ordinary: `developer_instructions`, the same. WATCHED: there is no such flag, so the note
          is written ahead of their words on stdin (bridge._stdin_text) and stays in the conversation.
          Sent every turn it would pay its whole size again each time and fill the context, so a
          watched session gets it on its first turn only (hub._note_for decides).

WHAT MAY GO IN IT

Nothing personal: no name, no minion of one family, no path, no language rule of one vault. A
test holds that line, because the day a condition of one vault becomes a product default is the
day every user gets it. And it stays small -- it is sent with every session -- so a test holds the
size too.

It never costs a turn: a missing or unreadable file is the same as no constitution.
"""

from __future__ import annotations

from pathlib import Path

FOLDER = Path(__file__).resolve().parent / "constitution"
#: English whatever the page's language (instructions in English, the reply in
#: the user's own language -- hub.LANGUAGE_NOTE). ar.md stays beside it: the Arabic of the same rules.
LANGUAGE = "en"
BUDGET = 2_500   # characters. Sent with every session, so growing it is a decision, not a drift.

_cache: dict[str, tuple[float, str]] = {}


def text(language: str = LANGUAGE) -> str | None:
    path = FOLDER / f"{language}.md"
    try:
        stamp = path.stat().st_mtime
        cached = _cache.get(language)
        if cached and cached[0] == stamp:
            return cached[1] or None
        body = path.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    _cache[language] = (stamp, body)
    return body or None
