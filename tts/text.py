"""Markdown -> speakable text.

A minion's reply is written for the eye: headings, bullets, code fences,
tables, emoji, file paths. Read aloud, all of that is noise at best and
unbearable at worst ("hash hash bold star star"). This module strips the
formatting and keeps the sentences.

Three judgement calls worth knowing about:

* A dropped code block or table leaves a short spoken marker instead of
  silence. Dropping it outright turns "run this command:" into a sentence
  that ends in nothing, and the listener waits for something that never comes.
* Inline `code` keeps its content. Most of it is a short name (a file, a
  flag, a library) that carries the meaning of the sentence.
* A wrapped paragraph is rejoined before it is punctuated. Treating every
  source line as a sentence puts a full stop in the middle of one -- and the
  voice pauses where no pause belongs.
"""

from __future__ import annotations

import re

SPOKEN_CODE = "في كتلة كود على الشاشة."
SPOKEN_TABLE = "في جدول على الشاشة."
SPOKEN_LINK = "رابط"

# Sentence-ending punctuation, Arabic and Latin. Used both to end each unit
# and to truncate on a clean boundary.
SENTENCE_END = ".!?…؟"
CLAUSE_END = ":،؛,;"

# How far into the opening sentence to look for a breath. Ninety characters is
# where the search stops paying: cutting there still saves about a second over
# shipping a long sentence whole, and past it the piece is long enough that the
# listener has been waiting either way.
CLAUSE_WINDOW = 90

_FENCE = re.compile(r"^[ \t]*(?:```|~~~).*?^[ \t]*(?:```|~~~)[ \t]*$",
                    re.DOTALL | re.MULTILINE)
_UNCLOSED_FENCE = re.compile(r"^[ \t]*(?:```|~~~).*\Z", re.DOTALL | re.MULTILINE)
_HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_HTML_TAG = re.compile(r"</?[A-Za-z][^>]*>")
_TABLE_BLOCK = re.compile(r"(?:^[ \t]*\|.*$\n?)+", re.MULTILINE)

_RULE = re.compile(r"^[ \t]*([-*_])(?:[ \t]*\1){2,}[ \t]*$")
_HEADING = re.compile(r"^[ \t]*#{1,6}[ \t]*")
_QUOTE = re.compile(r"^[ \t]*>+[ \t]?")
_BULLET = re.compile(r"^[ \t]*(?:[-*+]|\d+[.)])[ \t]+")
_CHECKBOX = re.compile(r"^\[[ xX]\][ \t]*")

_IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_WIKILINK = re.compile(r"\[\[(?:[^\]|]*\|)?([^\]]+)\]\]")
_LINK = re.compile(r"\[([^\]]+)\]\([^)]*\)")
_BARE_URL = re.compile(r"<?\b(?:https?://|www\.)\S+>?")
_INLINE_CODE = re.compile(r"`+([^`]*)`+")

# Emphasis is only stripped when the markers actually wrap something. A bare
# underscore is far more likely to be part of a name (test_tts.py) than italics.
_BOLD = re.compile(r"\*\*(.+?)\*\*|__(.+?)__", re.DOTALL)
_STRIKE = re.compile(r"~~(.+?)~~", re.DOTALL)
_ITALIC_STAR = re.compile(r"(?<![\w*])\*([^*\n]+)\*(?![\w*])")
_ITALIC_UNDER = re.compile(r"(?<![\w_])_([^_\n]+)_(?![\w_])")

# Emoji and pictographic symbols. Arabic sits far below these ranges, so this
# never touches the words themselves.
_SYMBOLS = re.compile(
    "["
    "←-⇿"          # arrows
    "⌀-⏿"          # misc technical
    "①-➿"          # enclosed alphanumerics, dingbats
    "⬀-⯿"
    "☀-⛿"          # misc symbols
    "️‍⃣"     # variation selector, ZWJ, combining keycap
    "\U0001F000-\U0001FAFF"  # pictographs
    "]"
)
_SPACES = re.compile(r"[ \t]+")

_MARKERS = (SPOKEN_CODE, SPOKEN_TABLE)


def to_speech(markdown: str, *, max_chars: int = 600) -> str:
    """Return `markdown` as a plain sentence stream ready to be spoken.

    `max_chars` is a guard, not a style: a long reply read in full leaves you
    listening to a paragraph you can already see. It cuts on a sentence end.
    """
    text = (markdown or "").replace("\r\n", "\n").replace("\r", "\n")

    text = _FENCE.sub(f"\n{SPOKEN_CODE}\n", text)
    text = _UNCLOSED_FENCE.sub(f"\n{SPOKEN_CODE}\n", text)  # reply cut mid-block
    text = _HTML_COMMENT.sub(" ", text)
    text = _TABLE_BLOCK.sub(f"\n{SPOKEN_TABLE}\n", text)

    units: list[str] = []
    paragraph: list[str] = []

    def flush() -> None:
        if paragraph:
            units.append(" ".join(paragraph))
            paragraph.clear()

    for raw in text.split("\n"):
        if not raw.strip() or _RULE.match(raw):
            flush()
            continue

        # A heading, a bullet or a quote is its own thought: it ends where the
        # line ends, and the voice should pause there.
        standalone = bool(_HEADING.match(raw) or _BULLET.match(raw)
                          or _QUOTE.match(raw) or raw.strip() in _MARKERS)

        line = _HEADING.sub("", raw)
        line = _QUOTE.sub("", line)
        line = _BULLET.sub("", line)
        line = _CHECKBOX.sub("", line)
        line = _clean_inline(line)
        if not line:
            continue

        if standalone:
            flush()
            units.append(line)
        else:
            paragraph.append(line)
    flush()

    speech = " ".join(_punctuate(u) for u in units if u).strip()
    speech = _SPACES.sub(" ", speech)
    return _truncate(speech, max_chars)


# The pair characters only. Apostrophes inside a word are left alone: they
# change how a word is read, not whether it is quoted.
_QUOTE_MARKS = re.compile(r"[\"“”„‟«»‹›]")


def _clean_inline(line: str) -> str:
    line = _IMAGE.sub(" ", line)
    line = _WIKILINK.sub(r"\1", line)
    line = _LINK.sub(r"\1", line)
    line = _BARE_URL.sub(SPOKEN_LINK, line)
    line = _INLINE_CODE.sub(r"\1", line)
    line = _HTML_TAG.sub(" ", line)
    line = _BOLD.sub(lambda m: m.group(1) or m.group(2), line)
    line = _STRIKE.sub(r"\1", line)
    line = _ITALIC_STAR.sub(r"\1", line)
    line = _ITALIC_UNDER.sub(r"\1", line)
    line = _SYMBOLS.sub(" ", line)
    # Quotation marks are a writing convention and nothing else: nobody says
    # them out loud. Handed a short quoted phrase on its own, the voice reads
    # the marks by name: an answer ends with "double quote, full stop" spoken
    # aloud. Dropped rather than kept, because when the quoted phrase is
    # German the panel already says it is a quotation the way a person does,
    # by saying it in another voice.
    line = _QUOTE_MARKS.sub("", line)
    return _SPACES.sub(" ", line).strip()


def _punctuate(unit: str) -> str:
    if unit[-1] in SENTENCE_END + CLAUSE_END:
        return unit
    return unit + "."


def _clause_cut(head: str, window: int) -> int:
    """Index of the first place `head` breathes, or -1 if it does not.

    The *first* mark, not the last one before some limit: the earliest breath
    is the shortest first piece, and the shortest first piece is the whole
    point. Measured on ten real turns, the old rule (last comma inside 44
    characters) missed five of them -- including a 177-character sentence
    whose comma sat at 60, which cost 2.66 s of silence before the first word.

    The mark has to be followed by a space, so a decimal comma in "1,234"
    cannot turn into a breath.
    """
    for index, char in enumerate(head[:window]):
        if index < 4 or char not in CLAUSE_END:
            continue
        if index + 1 < len(head) and head[index + 1] != " ":
            continue
        if head[index + 1:].strip():        # never cut off an empty tail
            return index
    return -1


def _truncate(text: str, max_chars: int) -> str:
    if max_chars <= 0 or len(text) <= max_chars:
        return text
    window = text[:max_chars]
    cut = max(window.rfind(ch) for ch in SENTENCE_END)
    if cut < max_chars // 3:      # no sentence break worth using -- cut on a word
        cut = window.rfind(" ")
    return (window[:cut + 1] if cut > 0 else window).strip()


def looks_speakable(text: str) -> bool:
    """False for a reply that is nothing but formatting, so we stay silent
    instead of announcing 'there is a code block on screen' and no more."""
    stripped = text
    for marker in _MARKERS:
        stripped = stripped.replace(marker, "")
    return len(stripped.strip()) >= 2


def into_chunks(text: str, *, first_min: int = 0, first_max: int = 28,
                max_chars: int = 110) -> list[str]:
    """Split speech into pieces that can be synthesized while the previous one
    plays.

    Measured against Gemini: a request costs roughly 0.75x the length
    of the audio it returns, so once the first piece is playing every later one
    is ready before it is needed. Only the first wait is real -- which is why
    the first piece is deliberately the shortest one. 11 chars came back in
    2.4s, 194 chars took 12.3s; the whole reply in one request is the slow way
    to hear the first word.

    Pieces stay above a floor because a two-word request costs the same round
    trip as a sentence, and chopping too fine makes the voice sound clipped.

    Re-measured against Google Cloud, which is a different service
    with a different shape: 4 characters took 0.66 s, 22 took 0.75, 47 took
    0.96 and 105 took 1.47. So roughly 0.63 s of fixed cost plus 0.008 s a
    character -- the fixed part dominates, but the slope is real. first_max
    came down from 60 to 28 on those numbers: about a quarter of a second off
    the first word, while still leaving four or five words, which is enough
    that the voice does not sound cut off.

    A kept-open connection was measured too and left alone: 0.14 s a request,
    which does not pay for reconnect handling and a socket shared between two
    synthesis threads.
    """
    if not text:
        return []

    sentences: list[str] = []
    current = ""
    for char in text:
        current += char
        if char in SENTENCE_END:
            sentences.append(current.strip())
            current = ""
    if current.strip():
        sentences.append(current.strip())

    # The opening sentence, if it is long, is cut where it already breathes.
    #
    # Measured on real turns after the credential fix, when synthesis finally
    # matched its model: first pieces were coming out at 40, 53 and 68
    # characters despite a limit of 28, because a sentence longer than the
    # limit shipped whole -- the splitter only ever cut *between* sentences.
    # At 0.008 s a character that is a third of a second of silence before the
    # first word, bought back by breathing where the sentence already breathes.
    #
    # A clause mark only. Cutting at an arbitrary word is how a voice starts
    # sounding like it was interrupted, and the whole point of a short first
    # piece is that nobody can tell it was cut.
    if sentences and len(sentences[0]) > first_max:
        head = sentences[0]
        cut = _clause_cut(head, CLAUSE_WINDOW)
        # `first_min` is why that reasoning needed a floor. It said a short
        # opening piece leaves no hole because a one-word piece is ready in 0.67 s and
        # plays for half a second while the rest arrives at 1.3 -- true of the
        # service it was measured against, and false of every one since.
        #
        # The condition is audio(first) >= synthesis(second), and both sides
        # belong to the backend. Measured Gemini costs about 2.3 s
        # before it has said anything, so a piece has to be past forty
        # characters to pay for the next one; Google's fixed cost is 0.63 and
        # ten characters do it. The difference is heard as five seconds of
        # silence after a comma, and it showed in the log: eighty
        # of a hundred and twelve turns opened on a piece under forty
        # characters, and the commonest length was five.
        if cut >= 4 and cut + 1 >= first_min:
            sentences = [head[:cut + 1].strip(), head[cut + 1:].strip(), *sentences[1:]]

    # Joining forward is the other half of the same floor: a first sentence
    # that is short on its own ("OK.") leaves the same hole as a comma cut,
    # and nothing above would have touched it.
    while first_min and len(sentences) > 1 and len(sentences[0]) < first_min:
        sentences = [f"{sentences[0]} {sentences[1]}".strip(), *sentences[2:]]

    chunks: list[str] = []
    buffer = ""
    limit = first_max
    for sentence in sentences:
        candidate = f"{buffer} {sentence}".strip()
        if buffer and len(candidate) > limit:
            chunks.append(buffer)
            buffer = sentence
            limit = max_chars          # only the opening piece is kept short
        else:
            buffer = candidate
        # A sentence longer than the limit on its own still ships alone: better
        # one long piece than a cut in the middle of a clause.
        if len(buffer) >= limit:
            chunks.append(buffer)
            buffer = ""
            limit = max_chars
    if buffer:
        chunks.append(buffer)
    return chunks
