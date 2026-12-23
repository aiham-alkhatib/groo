r"""Turning a file into text the minion can read, next to the file itself.

WHY THIS EXISTS

A minion asked about a grammar sheet has two ways to see it. As an image it
costs about 1500 tokens a page, and the image stays
in the context and is re-sent with every message after it. As text it costs
roughly a third of that once, and it can be read in part rather than
swallowed whole. A ten-page file consulted four times is tens of thousands of
tokens as pictures against a couple of thousand as text. The difference is
multiples, not percentages.

WHAT IT ACTUALLY DOES, MEASURED

Run over the language tutor's twelve real PDFs (33 pages), the whole set took
0.45 seconds and split cleanly in two:

    4 files, 19 pages -> 28,469 characters text layer, free, instant
    8 files, 14 pages -> 0 characters scans, nothing to extract

And the eight are the grammar sheets -- Konnektoren, Passiv, Adjektive -- the
material the user asks about most.

THE OTHER HALF: OCR, MEASURED THE NEXT DAY

OCR is installed: Tesseract 5.4 (Apache-2.0) through
winget, with German language data from the official tessdata repo kept inside
this project rather than under Program Files, so adding a language needs no
administrator. Pages are rendered by pypdfium2 -- permissively licensed, and
deliberately not PyMuPDF, whose AGPL would follow this project wherever it
is shipped.

Over those eight sheets, 14 pages:

    fast model -> 25,392 characters in 58.6 seconds
    best model -> 25,181 characters in 110.7 seconds

Twice the time for the same amount of text, so `fast` won on measurement
rather than on preference. Automatic page segmentation beat single-block even
though the sheets are mostly tables: 81% clean words against 65%.

What comes out is real German, not a promise about German. The declension
tables read back correctly -- "der bunte Rock / die grüne Tasche / das neue
Kleid / die roten Schuhe" -- and so do the exercise lines. What is wrong is
mostly the page's own decoration: icons and scan edges become "en nn nee EEE
ER REE". The sheets rank 45% to 83% clean words, and the low end is
decoration rather than mangled German.

So a scanned PDF is now read rather than refused, and a refusal is what
happens only when the engine is missing or switched off in ocr.json.

WHERE THE TEXT GOES

Beside the original, as `<full file name>.md` -- `Passiv I.pdf.md`. Beside,
because that is where the minion will look for it and where the user will see it in
Obsidian. Full name plus.md, because `Passiv I.md` could collide with a note
the user wrote themselves, and silently overwriting their own writing with machine
output is the one mistake this must not make.

It never overwrites a sidecar it did not write, either: every one starts with
a line saying where it came from, and anything without that line is left
alone.
"""

from __future__ import annotations

import json
import re
import shutil
import zipfile
from pathlib import Path
from typing import Any

import i18n
import settings as app_settings
import today as clock


# The first line of every sidecar. It is the permission slip: a file that does
# not start with this was not written here and is not ours to replace.
STAMP = "<!-- نصّ مستخرَج بـGroo -->"

PDF = {".pdf"}
WORD = {".docx"}
SHEET = {".xlsx", ".xlsm"}
PLAIN = {".txt", ".md", ".csv"}
# Nothing to read out of these without OCR, so they are named rather than
# lumped in with "unsupported" -- "it needs OCR" is a next step and
# "I cannot read this" is a dead end.
PICTURE = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".heic", ".tif", ".tiff"}

# Under this many characters a page, a PDF is a photograph of a page rather
# than a page. Measured: the four real text PDFs run 712-1864 characters a
# page and the eight scans return exactly zero, so anything in between is
# already suspicious rather than borderline.
TEXT_PER_PAGE = 100

SPACES = re.compile(r"[ \t]+")
BLANKS = re.compile(r"\n{3,}")


# Where the engine and its language data live. Measured settings, not
# preferences -- see the numbers in the OCR section of the docstring above.
OCR_DEFAULTS: dict[str, Any] = {
    "on": True,
    "exe": r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    # The project's own tessdata, not the one under Program Files: language
    # data that travels with the repo needs no admin to add a language to.
    "tessdata": "tessdata/fast",
    "lang": "deu",
    # 300 is where the sheets became legible; below it the small print in the
    # declension tables breaks up.
    "dpi": 300,
    # Page segmentation 3 (automatic) beats 6 (one uniform block) on these
    # sheets even though they are mostly tables: 81% clean words against 65%
    # on Konnektoren, measured.
    "psm": 3,
    "max_pages": 30,
    "tidy": True,
}


def ocr_settings() -> dict[str, Any]:
    return app_settings.section("ocr", OCR_DEFAULTS)


class Cannot(Exception):
    """Why this file did not become text, in words the user can act on."""


def sidecar(path: Path) -> Path:
    return path.with_name(path.name + ".md")


def is_sidecar(path: Path) -> bool:
    """A text this panel pulled out of the file next to it -- ours, and its original still beside it.
    A .md the user brought in themselves is not one: it has no original, or does not start with the stamp."""
    if not path.name.lower().endswith(".md"):
        return False
    if not path.with_name(path.name[:-3]).is_file():
        # A part of a long PDF's copy (<file>.pdf.p001-100.md) is one too, its original beside it.
        part = PART_NAME.match(path.name)
        if not (part and path.with_name(part.group("original")).is_file()):
            return False
    return _ours(path)


def _tidy(text: str) -> str:
    """Extraction leaves ragged whitespace. Collapsing it is not cosmetic --
    it is the difference between a page of text and a page of gaps, and the
    gaps are tokens too."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = SPACES.sub(" ", text)
    text = "\n".join(line.strip() for line in text.split("\n"))
    return BLANKS.sub("\n\n", text).strip()


def _pdf(path: Path) -> tuple[str, int, list[str] | None]:
    """The text, the page count, and each page's text -- None when the pages were read by OCR."""
    try:
        from pypdf import PdfReader
    except ImportError:  # pragma: no cover - the venv has it
        raise Cannot(i18n.t("server.extract.error.no-pdf-reader"))
    try:
        reader = PdfReader(str(path))
        pages = [page.extract_text() or "" for page in reader.pages]
    except Exception as why:
        raise Cannot(i18n.t("server.extract.error.pdf", kind=type(why).__name__))
    text = _tidy("\n\n".join(pages))
    if len(text) < TEXT_PER_PAGE * max(len(pages), 1) / 10:
        # No text layer: it is a photograph of a page, so read it as one.
        return (*_from_ocr(path, _pdf_pages), None)
    return text, len(pages), pages


def _from_pdf(path: Path) -> tuple[str, int]:
    text, count, _ = _pdf(path)
    return text, count


# ---- a long PDF's readable copy, in parts ------------------------------------
#
# Measured: an 843-page, 32.5 MB building code became ONE readable copy of
# 1,646,102 bytes and 39,211 lines, with no page numbers in it. Past broker_guard.MAX_READ (1,000,000
# bytes) search_files skips a file without a word -- "too large" is "not a hit" -- so a search for a
# clause answers "(no matches)", read_file will not take it whole, and the PDF itself (over the box's
# 16 MB) cannot be handed to pdf_find. A long PDF's copy is now in parts of at most PART_PAGES pages
# and PART_CHARS characters -- under MAX_READ even at three bytes a character -- each page under a
# "## page N" line, so a hit says where in the PDF it is. The copy at <file>.md becomes the index of
# the parts. A short PDF's copy is exactly what it was.

PART_PAGES = 100
PART_CHARS = 300_000
PART_NAME = re.compile(r"^(?P<original>.+)\.p(?P<first>\d+)-(?P<last>\d+)\.md$", re.IGNORECASE)


def _ranges(pages: list[str]) -> list[tuple[int, int]]:
    """Page ranges (from 1, inclusive) of at most PART_PAGES pages and, where a page allows it,
    PART_CHARS characters. A single page longer than that is a part of its own."""
    out: list[tuple[int, int]] = []
    first, size = 0, 0
    for i, page in enumerate(pages):
        if i > first and (i - first >= PART_PAGES or size + len(page) > PART_CHARS):
            out.append((first + 1, i))
            first, size = i, 0
        size += len(page)
    if pages:
        out.append((first + 1, len(pages)))
    return out


def part_name(path: Path, first: int, last: int, total: int) -> Path:
    width = len(str(total))
    return path.with_name(f"{path.name}.p{first:0{width}d}-{last:0{width}d}.md")


def _ours(path: Path) -> bool:
    try:
        with path.open(encoding="utf-8", errors="replace") as handle:
            return handle.read(len(STAMP)) == STAMP
    except OSError:
        return False


def parts(path: Path) -> list[Path]:
    """The parts of `path`'s readable copy written here, in page order."""
    found = []
    try:
        beside = list(path.parent.iterdir())
    except OSError:
        return []
    for child in beside:
        m = PART_NAME.match(child.name)
        if m and m.group("original") == path.name and child.is_file() and _ours(child):
            found.append((int(m.group("first")), child))
    return [child for _, child in sorted(found)]


def _from_docx(path: Path) -> tuple[str, int]:
    """A .docx is a zip with XML in it, so this needs no library at all --
    and a library for one file type is a dependency you carry forever."""
    try:
        with zipfile.ZipFile(path) as bundle:
            xml = bundle.read("word/document.xml").decode("utf-8", "replace")
    except (OSError, KeyError, zipfile.BadZipFile) as why:
        raise Cannot(i18n.t("server.extract.error.open", kind=type(why).__name__))
    # Paragraph and line breaks become newlines before the tags are stripped,
    # or the whole document comes out as one line.
    xml = re.sub(r"</w:p>", "\n", xml)
    xml = re.sub(r"<w:br[^>]*/>", "\n", xml)
    xml = re.sub(r"<[^>]+>", "", xml)
    for entity, char in (("&amp;", "&"), ("&lt;", "<"), ("&gt;", ">"),
                         ("&quot;", '"'), ("&apos;", "'")):
        xml = xml.replace(entity, char)
    text = _tidy(xml)
    if not text:
        raise Cannot(i18n.t("server.extract.error.no-text"))
    return text, 0


#: More cells than this and the rest of a sheet is named, not written (a sheet can hold a million).
SHEET_CELLS = 20000
_X = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def _from_xlsx(path: Path) -> tuple[str, int]:
    """A workbook, sheet by sheet: every filled cell with its value AND its formula (a number is
    checked by its formula, so the formula has to reach the minion). Like .docx, an .xlsx is a zip of
    XML, so no library: the standard library's parser (its bundled expat refuses entity blow-ups).
    The value is the one Excel saved last; nothing is recalculated here. Returns (text, sheets)."""
    import xml.etree.ElementTree as ET
    parts = []
    try:
        with zipfile.ZipFile(path) as bundle:
            names = set(bundle.namelist())
            shared: list[str] = []
            if "xl/sharedStrings.xml" in names:
                for si in ET.fromstring(bundle.read("xl/sharedStrings.xml")).iter(f"{_X}si"):
                    shared.append("".join(t.text or "" for t in si.iter(f"{_X}t")))
            book = ET.fromstring(bundle.read("xl/workbook.xml"))
            rels = ET.fromstring(bundle.read("xl/_rels/workbook.xml.rels"))
            target = {r.get("Id"): r.get("Target", "") for r in rels}
            for sheet in book.iter(f"{_X}sheet"):
                where = target.get(sheet.get(f"{_R}id"), "").lstrip("/")
                where = where if where.startswith("xl/") else f"xl/{where}"
                if where not in names:
                    continue
                lines, count = [], 0
                for c in ET.fromstring(bundle.read(where)).iter(f"{_X}c"):
                    f, v, kind = c.find(f"{_X}f"), c.find(f"{_X}v"), c.get("t")
                    if kind == "inlineStr":
                        value = "".join(t.text or "" for t in c.iter(f"{_X}t"))
                    elif v is None or v.text is None:
                        value = ""
                    elif kind == "s":
                        i = int(v.text)
                        value = shared[i] if 0 <= i < len(shared) else ""
                    elif kind == "b":
                        value = "TRUE" if v.text == "1" else "FALSE"
                    else:
                        value = v.text
                    formula = f"={f.text}" if f is not None and f.text else ""
                    if not value and not formula:
                        continue
                    count += 1
                    if count <= SHEET_CELLS:
                        lines.append(f"{c.get('r')}: {value}" + (f"   [{formula}]" if formula else ""))
                if count > SHEET_CELLS:
                    lines.append(f"... {count - SHEET_CELLS} more cells not written -- read them with "
                                 f"xlsx_read.py (engineer tools), never guess them")
                parts.append(f"## {sheet.get('name')}\n\n" + ("\n".join(lines) or "(empty)"))
    except (OSError, KeyError, ValueError, zipfile.BadZipFile, ET.ParseError) as why:
        raise Cannot(i18n.t("server.extract.error.open", kind=type(why).__name__))
    if not parts:
        raise Cannot(i18n.t("server.extract.error.no-text"))
    return "\n\n".join(parts), len(parts)


def _from_plain(path: Path) -> tuple[str, int]:
    return _tidy(path.read_text(encoding="utf-8", errors="replace")), 0


def readable(path: Path) -> bool:
    """Could this file become text at all, by any route here?"""
    import file_readers
    suffix = path.suffix.lower()
    return suffix in PDF | WORD | SHEET | PLAIN or suffix in file_readers.READERS


def read(path: Path) -> tuple[str, int]:
    """The file's text and its page count, or Cannot with the reason.

    `Cannot("ocr")` is the one reason that is a next step rather than a
    refusal: the file is a picture of a page and there is nothing wrong with
    it."""
    suffix = path.suffix.lower()
    if suffix in PDF:
        return _from_pdf(path)
    if suffix in WORD:
        return _from_docx(path)
    if suffix in SHEET:
        return _from_xlsx(path)
    if suffix in PLAIN:
        return _from_plain(path)
    if suffix in PICTURE:
        return _from_ocr(path, _image_pages)
    # Every other format we can read, and the closed ones told what to export.
    import file_readers
    if suffix in file_readers.READERS:
        return file_readers.READERS[suffix](path)
    if suffix in file_readers.EXPORT:
        return file_readers.refuse_closed(path)
    raise Cannot(i18n.t("server.extract.error.type", kind=suffix) if suffix else i18n.t("server.extract.error.no-extension"))


# A word with lowercase letters in it, of a length that a real German word
# reaches and scanner noise does not.
REAL = re.compile(r"[A-Za-zÄÖÜäöüß]*[a-zäöüß][A-Za-zÄÖÜäöüß]*")


def _keep(line: str) -> bool:
    """Is this a line off the sheet, or is it the scanner talking?

    OCR of a photographed page produces decoration as well as text: "en nn nee
    EEE ER REE", "AA", "RESTE". Deliberately timid, because deleting a real
    line to save tokens is a much worse trade than keeping a junk one: a line
    survives if it has any word of four or more letters containing a lowercase
    one, or if it is a long run of capitals, which is what a real heading
    looks like."""
    stripped = line.strip()
    if not stripped:
        return True
    if any(len(word) >= 4 for word in REAL.findall(stripped)):
        return True
    letters = re.sub(r"[^A-Za-zÄÖÜäöüß]", "", stripped)
    return len(letters) >= 8


def _from_ocr(path: Path, render) -> tuple[str, int]:
    """Read a page as a picture. `render` yields images."""
    conf = ocr_settings()
    if not conf["on"]:
        raise Cannot("ocr")
    exe = str(conf["exe"])
    if not (Path(exe).is_file() or shutil.which(exe)):
        raise Cannot("ocr")
    try:
        import pytesseract
    except ImportError:
        raise Cannot("ocr")
    pytesseract.pytesseract.tesseract_cmd = exe

    where = Path(__file__).resolve().parent / str(conf["tessdata"])
    config = f"--tessdata-dir {where} --psm {int(conf['psm'])}"
    pieces: list[str] = []
    count = 0
    for image in render(path, int(conf["dpi"]), int(conf["max_pages"])):
        count += 1
        try:
            pieces.append(pytesseract.image_to_string(image, lang=str(conf["lang"]),
                                                      config=config))
        except Exception as why:
            raise Cannot(i18n.t("server.extract.error.ocr-stopped", kind=type(why).__name__))
    text = "\n".join(pieces)
    if conf["tidy"]:
        text = "\n".join(line for line in text.splitlines() if _keep(line))
    text = _tidy(text)
    if not text:
        raise Cannot(i18n.t("server.extract.error.ocr-nothing"))
    return text, count


def _pdf_pages(path: Path, dpi: int, cap: int):
    try:
        import pypdfium2 as pdfium
    except ImportError:
        raise Cannot("ocr")
    document = pdfium.PdfDocument(str(path))
    for index in range(min(len(document), cap)):
        yield document[index].render(scale=dpi / 72).to_pil()


def _image_pages(path: Path, dpi: int, cap: int):
    from PIL import Image
    yield Image.open(path)


def snippet(path: Path, width: int = 110) -> str:
    """The first real line of an already-extracted text, for the tile under
    the file. This is the thing that lets them find a sheet by a word inside it
    rather than by remembering what it looked like."""
    # A long PDF's copy is an index of its parts, all lines the tile skips: the first part has the text.
    for beside in (sidecar(path), *parts(path)[:1]):
        try:
            with beside.open(encoding="utf-8", errors="replace") as handle:
                for line in handle:
                    line = line.strip()
                    if line and not line.startswith(("<!--", "#", "-", "*", ">")):
                        return line[:width]
        except OSError:
            return ""
    return ""


def status(path: Path) -> dict[str, Any]:
    """What the panel needs to know about one file without reading it."""
    beside = sidecar(path)
    if beside.is_file():
        return {"text": True, "snippet": snippet(path)}
    return {"text": False, "can": readable(path) or path.suffix.lower() in PICTURE}


def extract(path: Path, force: bool = False) -> dict[str, Any]:
    """Read the file and write the text beside it."""
    beside = sidecar(path)
    if beside.is_file() and not force:
        return {"already": True, "chars": beside.stat().st_size,
                "snippet": snippet(path)}
    if beside.is_file():
        head = beside.read_text(encoding="utf-8", errors="replace")[:len(STAMP)]
        if head != STAMP:
            raise Cannot(i18n.t("server.extract.error.name-taken"))

    each: list[str] | None = None
    if path.suffix.lower() in PDF:
        text, pages, each = _pdf(path)
    else:
        text, pages = read(path)
    head = (f"{STAMP}\n"
            f"<!-- المصدر: {path.name} · {clock.today():%d.%m.%Y}"
            f"{f' · {pages} صفحة' if pages else ''} -->\n\n")
    if each is None or len(text) <= PART_CHARS:
        beside.write_text(f"{head}# {path.stem}\n\n{text}\n", encoding="utf-8")
        return {"chars": len(text), "pages": pages, "name": beside.name,
                "snippet": snippet(path)}
    return _write_parts(path, beside, head, text, each)


def _write_parts(path: Path, beside: Path, head: str, text: str, each: list[str]) -> dict[str, Any]:
    """A long PDF's copy: the parts, each a page range, and at <file>.md the index of them."""
    total = len(each)
    plan = [(first, last, part_name(path, first, last, total)) for first, last in _ranges(each)]
    for _, _, target in plan:
        # Never over a file the user wrote that happens to have the name -- the same rule as the copy itself.
        if target.is_file() and not _ours(target):
            raise Cannot(i18n.t("server.extract.error.name-taken"))
    made, top = [], head.rstrip().removesuffix("-->").rstrip()     # the copy's own stamp and source line
    for first, last, target in plan:
        body = "\n\n".join(f"## page {n}\n\n{_tidy(each[n - 1]) or '(no text on this page)'}"
                           for n in range(first, last + 1))
        target.write_text(f"{top} · pages {first}-{last} -->\n\n# {path.stem} -- pages {first}-{last}\n\n"
                          f"{body}\n", encoding="utf-8")
        made.append({"name": target.name, "pages": [first, last]})
    listing = "\n".join(f"- `{m['name']}` -- pages {m['pages'][0]}-{m['pages'][1]}" for m in made)
    beside.write_text(
        f"{head}# {path.stem}\n\n"
        f"> A long document ({total} pages, {len(text):,} characters): its text is in {len(made)} parts "
        f"beside this file, one per page range, each page under a `## page N` line. Do not read it all: "
        f"find the clause with search_files, then read only the part it is in.\n\n{listing}\n",
        encoding="utf-8")
    return {"chars": len(text), "pages": total, "name": beside.name, "parts": made,
            "snippet": snippet(path)}
