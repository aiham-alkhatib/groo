r"""Charts on the agent's board: the agent picks what to draw, the program computes every number.

The user can ask any agent for any chart, from its data or from a file the user gives it; and the page is
the agent's sandbox. One rule over every chart: a number never comes out of the model. So the agent writes only a request --
which file, which columns, which kind, how to group -- and this module reads the file and does the arithmetic.

WHERE IT LIVES

`charts.json` in the agent's own folder, written by the agent:

    {"charts": [{"id": "sales-month", "title": "Revenue by month", "file": "data/sales.xlsx", "sheet": "2025",
                 "kind": "bar" | "line" | "pie" | "table" | "number",
                 "x": "Date", "by": "day" | "week" | "month" | "year" (only for a date column),
                 "y": ["Revenue", "Cost"] (empty: count the rows), "agg": "sum" | "mean" | "count" | "min" |
                 "max" | "last", "where": [{"column": "Region", "is": ["North", "South"]}],
                 "sort": "x" | "value", "top": 12, "decimal": "." | ",", "date_order": "dmy" | "mdy"}]}

The file is one in its folder (CSV, TSV,.xlsx/.xlsm, or JSON rows); a path out of the folder is refused.
`read` gives the page every chart with its series and sums; `numbers_for_agent` writes the same numbers
into `charts-numbers.json` beside it before each of the agent's turns, for it to quote.

EXACT, OR SAID SO

- Sums are Decimal arithmetic on the cells as written, not floats (0.1 + 0.2 is 0.3 here).
- "1,234" is 1234 in one country and 1.234 in another. A column's own cells decide it (a "12,5" or a
  "1.234,5" settles it); when nothing in the column does, the chart says the format is unclear and asks for
  `decimal` -- never a guess. The same for a "03/04/2026" date with nothing over 12: `date_order` is asked.
- A cell that is not a number (a "n/a", an empty one) is skipped and counted, and the first few are named
  with their row, so the agent can say what was left out.
- An Excel date is the number Excel saved; the value is the one Excel saved last, nothing is recalculated.
"""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import io
import json
import os
import re
import zipfile
from decimal import Decimal, InvalidOperation, localcontext
from pathlib import Path
from typing import Any

FILE = "charts.json"
NUMBERS = "charts-numbers.json"
KINDS = ("bar", "line", "pie", "table", "number")
AGGS = ("sum", "mean", "count", "min", "max", "last")
BUCKETS = ("day", "week", "month", "year")
READS = (".csv", ".tsv", ".txt", ".xlsx", ".xlsm", ".json")

MAX_CHARTS = 24
MAX_FILE = 25 * 1024 * 1024        # bytes on disk
MAX_UNZIPPED = 120 * 1024 * 1024   # one workbook part, unpacked (a zip can pack a gigabyte in a kilobyte)
MAX_ROWS = 200_000
MAX_COLUMNS = 500                  # a stray cell at column XFD would make every row 16,384 cells wide
MAX_POINTS = 400                   # labels on one chart; more and the chart asks for a coarser grouping
MAX_TOP = 50
SKIP_SHOWN = 5
PIE_SLICES = 8

NOTE_ALWAYS = (
    "When the user asks for a chart, a graph or a table of numbers, never write the numbers yourself: add a "
    "request to charts.json in your working folder (the format is in " + ".groo-guide/work.md, section "
    "Board) naming a file in your folder and its columns. The program reads the file, computes every number, "
    "draws the chart on the Board view of the Work page, and writes the numbers into charts-numbers.json."
)
NOTE_CANNOT = (
    "You cannot draw charts here: the program draws them from a request file, and you cannot write files. "
    "When the user asks for a chart, say so in a line; never present numbers you worked out as a chart."
)
NOTE = (
    "charts.json is in your working folder; the program computed its charts into charts-numbers.json beside "
    "it. When you speak of a chart, quote those numbers exactly and name the file they came from; never add, "
    "average or round them yourself. A chart with an error was not drawn: read its error and fix the request. "
    "When rows were skipped, say how many and why. Never write charts-numbers.json."
)


class Refused(Exception):
    """A chart that cannot be drawn: `code` for the page's words, `detail` for the name it is about."""
    def __init__(self, code: str, detail: str = ""):
        super().__init__(code)
        self.code, self.detail = code, detail


# ---- the agent's request -------------------------------------------------------------------------------

def path_in(cwd: str) -> Path | None:
    base = Path(cwd) if cwd else None
    return base / FILE if base and base.is_dir() else None


def has_file(cwd: str) -> bool:
    path = path_in(cwd)
    return bool(path and path.is_file())


def _text(value: Any, size: int) -> str:
    return " ".join(str(value).split())[:size] if isinstance(value, (str, int, float)) and not isinstance(value, bool) else ""


def _names(value: Any) -> list[str]:
    items = value if isinstance(value, list) else [value] if value not in (None, "") else []
    return [t for t in (_text(v, 80) for v in items) if t][:8]


def clean_request(entry: Any, n: int) -> dict:
    """One chart as the agent asked for it, its fields checked; unknown fields dropped."""
    if not isinstance(entry, dict):
        return {"id": f"chart-{n + 1}", "title": "", "error": "bad-request", "pinned": True}
    raw_id = re.sub(r"[^a-z0-9-]+", "-", _text(entry.get("id"), 40).lower()).strip("-")
    kind = entry.get("kind") if entry.get("kind") in KINDS else "bar"
    agg = entry.get("agg") if entry.get("agg") in AGGS else ("sum" if _names(entry.get("y")) else "count")
    where = []
    for w in entry.get("where") if isinstance(entry.get("where"), list) else []:
        if isinstance(w, dict) and _text(w.get("column"), 80):
            where.append({"column": _text(w.get("column"), 80), "is": _names(w.get("is"))})
    top = entry.get("top")
    return {
        "id": raw_id or f"chart-{n + 1}",
        "title": _text(entry.get("title"), 80),
        "kind": kind,
        "file": _text(entry.get("file"), 260),
        "sheet": _text(entry.get("sheet"), 80),
        "x": _text(entry.get("x"), 80),
        "by": entry.get("by") if entry.get("by") in BUCKETS else "",
        "y": _names(entry.get("y")),
        "agg": agg,
        "where": where[:4],
        "sort": entry.get("sort") if entry.get("sort") in ("x", "value") else "",
        "top": max(1, min(MAX_TOP, top)) if isinstance(top, int) and not isinstance(top, bool) else 0,
        "decimal": entry.get("decimal") if entry.get("decimal") in (".", ",") else "",
        "date_order": entry.get("date_order") if entry.get("date_order") in ("dmy", "mdy") else "",
        # On the board unless said otherwise: a chart made for one answer in the chat is `false` until the user pins it.
        "pinned": entry.get("pinned") is not False,
    }


def _parse(path: Path) -> tuple[Any, list, str]:
    """(the file as written, its list of charts, its hash)."""
    try:
        raw = path.read_bytes()
    except OSError:
        raise Refused("unreadable")
    if len(raw) > 512 * 1024:
        raise Refused("too-big")
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError):
        raise Refused("not-json")
    items = data.get("charts") if isinstance(data, dict) else data if isinstance(data, list) else None
    if not isinstance(items, list):
        raise Refused("not-json")
    return data, items, hashlib.sha256(raw).hexdigest()[:16]


def _cleaned(items: list) -> list[dict]:
    seen, out = set(), []
    for n, entry in enumerate(items[:MAX_CHARTS]):
        chart = clean_request(entry, n)
        while chart["id"] in seen:
            chart["id"] += "-2"
        seen.add(chart["id"])
        out.append(chart)
    return out


def _load_requests(path: Path) -> tuple[list[dict], str]:
    _, items, seen = _parse(path)
    return _cleaned(items), seen


def set_pinned(cwd: str, chart_id: str, on: bool, seen: str) -> dict:
    """The user's pin (or unpin) of one chart, written into the agent's request -- only its `pinned`, the rest as
    the agent wrote it -- and only when the file is still the one the page read. Returns the board after."""
    path = path_in(cwd)
    if path is None or not path.is_file():
        raise Refused("none")
    data, items, now = _parse(path)
    if seen != now:
        raise Refused("changed")
    at = next((n for n, c in enumerate(_cleaned(items)) if c["id"] == chart_id), -1)
    if at < 0 or not isinstance(items[at], dict):
        raise Refused("gone", chart_id)
    items[at]["pinned"] = bool(on)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return read(cwd)


# A chart under one answer in the chat: the agent ends its reply with this line, the hub cuts it out
# and the notebook draws the charts it names under that reply, each with a button to pin it to the board.
CHART_OPEN, CHART_CLOSE = "[[chart:", "]]"
CHAT_MAX = 4
NOTE_CHAT = (
    "To show a chart in the chat under your answer, add its request to charts.json with \"pinned\": false and "
    "end your answer with a line of its own: " + CHART_OPEN + " id" + CHART_CLOSE + " (up to " + str(CHAT_MAX)
    + " ids, separated by |). The user pins it to the board from there; never change a \"pinned\" you did not "
    "set. The line is not shown or spoken, so do not refer to it."
)


def split_charts(text: str) -> tuple[str, list[str]]:
    """(the reply without its chart lines, the ids they name). Not closed -> cut to the end."""
    ids: list[str] = []
    while (at := text.find(CHART_OPEN)) >= 0:
        rest = text[at + len(CHART_OPEN):]
        end = rest.find(CHART_CLOSE)
        if end < 0:
            text = text[:at].rstrip()
            break
        for bit in rest[:end].split("|"):
            cid = re.sub(r"[^a-z0-9-]+", "-", bit.strip().lower()).strip("-")[:40]
            if cid and cid not in ids and len(ids) < CHAT_MAX:
                ids.append(cid)
        text = (text[:at].rstrip() + "\n" + rest[end + len(CHART_CLOSE):].lstrip("\n")).rstrip()
    return text, ids


# ---- the data file -------------------------------------------------------------------------------------

def data_path(cwd: str, name: str) -> Path:
    """The file a chart names, inside the agent's folder only."""
    if not name:
        raise Refused("no-file")
    base = Path(cwd).resolve()
    path = (base / name).resolve()
    if base != path and base not in path.parents:
        raise Refused("outside", name)
    if path.suffix.lower() not in READS:
        raise Refused("file-kind", path.suffix.lower() or name)
    if not path.is_file():
        raise Refused("no-such-file", name)
    if path.stat().st_size > MAX_FILE:
        raise Refused("file-big", name)
    return path


_CACHE: dict[tuple, tuple[list[str], list[tuple[int, list[Any]]]]] = {}


def table(path: Path, sheet: str = "") -> tuple[list[str], list[tuple[int, list[Any]]]]:
    """(header, rows) of a file: the first filled row is the header, and each row comes with its number in
    the file (the line, the sheet's row, the item), so a skipped cell is named where the user can find it. A cell
    is a str, or a Decimal when the file itself says it is a number (an Excel number cell, a JSON number)."""
    st = path.stat()
    key = (str(path), st.st_mtime_ns, st.st_size, sheet)
    if key in _CACHE:
        return _CACHE[key]
    suffix = path.suffix.lower()
    if suffix in (".xlsx", ".xlsm"):
        grid = _xlsx(path, sheet)
    elif suffix == ".json":
        grid = _json_rows(path)
    else:
        grid = _csv(path, "\t" if suffix == ".tsv" else "")
    grid = [(n, r) for n, r in grid if any(str(c).strip() for c in r)]
    if not grid:
        raise Refused("empty", path.name)
    header = [" ".join(str(c).split()) for c in grid[0][1]]
    rows = grid[1:]
    if len(rows) > MAX_ROWS:
        raise Refused("rows-many", path.name)
    if len(_CACHE) > 32:
        _CACHE.clear()
    _CACHE[key] = (header, rows)
    return header, rows


def _csv(path: Path, delimiter: str) -> list[list[Any]]:
    raw = path.read_bytes()
    for codec in ("utf-8-sig", "cp1256", "cp1252"):
        try:
            text = raw.decode(codec)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise Refused("unreadable-file", path.name)
    if not delimiter:
        try:
            delimiter = csv.Sniffer().sniff(text[:8192], delimiters=",;\t|").delimiter
        except csv.Error:
            delimiter = ","
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    return [(reader.line_num, row) for row in reader]


def _json_rows(path: Path) -> list[list[Any]]:
    try:
        data = json.loads(path.read_bytes().decode("utf-8-sig"), parse_float=Decimal, parse_int=Decimal)
    except (UnicodeDecodeError, ValueError):
        raise Refused("unreadable-file", path.name)
    rows = data.get("rows") if isinstance(data, dict) else data
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        raise Refused("json-shape", path.name)
    header: list[str] = []
    for r in rows:
        header += [k for k in r if k not in header]
    def cell(v: Any) -> Any:
        if isinstance(v, bool) or v is None:
            return "" if v is None else str(v).lower()
        return v if isinstance(v, Decimal) else str(v) if not isinstance(v, (dict, list)) else ""
    return [(0, header)] + [(n, [cell(r.get(k)) for k in header]) for n, r in enumerate(rows, start=1)]


_X = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def _col_index(ref: str) -> int:
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group(0):
        n = n * 26 + ord(ch) - 64
    return n - 1


def _part(bundle: zipfile.ZipFile, name: str) -> bytes:
    if bundle.getinfo(name).file_size > MAX_UNZIPPED:
        raise Refused("file-big", name)
    return bundle.read(name)


def _xlsx(path: Path, sheet: str) -> list[list[Any]]:
    """One sheet as rows. No library: the standard library's parser, as extract.py reads a workbook."""
    import xml.etree.ElementTree as ET
    try:
        with zipfile.ZipFile(path) as bundle:
            names = set(bundle.namelist())
            shared: list[str] = []
            if "xl/sharedStrings.xml" in names:
                for si in ET.fromstring(_part(bundle, "xl/sharedStrings.xml")).iter(f"{_X}si"):
                    shared.append("".join(t.text or "" for t in si.iter(f"{_X}t")))
            book = ET.fromstring(_part(bundle, "xl/workbook.xml"))
            rels = ET.fromstring(_part(bundle, "xl/_rels/workbook.xml.rels"))
            target = {r.get("Id"): r.get("Target", "") for r in rels}
            sheets = [(s.get("name") or "", target.get(s.get(f"{_R}id"), "").lstrip("/")) for s in book.iter(f"{_X}sheet")]
            if not sheets:
                raise Refused("empty", path.name)
            chosen = next((s for s in sheets if s[0].strip().lower() == sheet.strip().lower()), None) if sheet else sheets[0]
            if chosen is None:
                raise Refused("no-sheet", sheet)
            where = chosen[1] if chosen[1].startswith("xl/") else f"xl/{chosen[1]}"
            if where not in names:
                raise Refused("no-sheet", chosen[0])
            grid: dict[int, dict[int, Any]] = {}
            for row in ET.fromstring(_part(bundle, where)).iter(f"{_X}row"):
                for c in row.iter(f"{_X}c"):
                    ref, kind, v = c.get("r") or "", c.get("t"), c.find(f"{_X}v")
                    if not re.match(r"[A-Z]+\d+$", ref):
                        continue
                    if kind == "inlineStr":
                        value: Any = "".join(t.text or "" for t in c.iter(f"{_X}t"))
                    elif v is None or v.text is None:
                        continue
                    elif kind == "s":
                        i = int(v.text)
                        value = shared[i] if 0 <= i < len(shared) else ""
                    elif kind in ("str", "e"):
                        value = v.text
                    elif kind == "b":
                        value = "true" if v.text == "1" else "false"
                    else:
                        try:
                            value = Decimal(v.text)
                        except InvalidOperation:
                            value = v.text
                    r = int(re.search(r"\d+", ref).group(0))
                    grid.setdefault(r, {})[_col_index(ref)] = value
                    if len(grid) > MAX_ROWS + 1:
                        raise Refused("rows-many", path.name)
    except (OSError, KeyError, ValueError, zipfile.BadZipFile, ET.ParseError):
        raise Refused("unreadable-file", path.name)
    if not grid:
        return []
    width = min(MAX_COLUMNS, max(max(cols) for cols in grid.values()) + 1)
    return [(r, [grid[r].get(c, "") for c in range(width)]) for r in sorted(grid)]


def sheets_of(path: Path) -> list[str]:
    import xml.etree.ElementTree as ET
    try:
        with zipfile.ZipFile(path) as bundle:
            return [s.get("name") or "" for s in ET.fromstring(_part(bundle, "xl/workbook.xml")).iter(f"{_X}sheet")]
    except (OSError, KeyError, zipfile.BadZipFile, ET.ParseError, Refused):
        return []


def column(header: list[str], name: str) -> int:
    """A column by its header (any case), or by its letter (B, AA) when no header is called that."""
    want = name.strip().lower()
    for i, h in enumerate(header):
        if h.strip().lower() == want:
            return i
    if re.fullmatch(r"[A-Za-z]{1,3}", name.strip()):
        i = _col_index(name.strip().upper())
        if i < len(header):
            return i
    raise Refused("no-column", name)


# ---- numbers, as the column writes them ----------------------------------------------------------------

# Arabic-Indic and Persian digits, the Arabic decimal and thousands marks, and the minus sign, as plain ones.
_DIGITS = str.maketrans({**{chr(0x660 + i): str(i) for i in range(10)}, **{chr(0x6F0 + i): str(i) for i in range(10)},
                         chr(0x66B): ".", chr(0x66C): ",", chr(0x2212): "-"})
_MONEY = re.compile(r"^(?:[A-Z]{3}\s*)?[$€£¥₹₺﷼]?\s*|\s*[$€£¥₹₺﷼]?\s*(?:[A-Z]{3})?$")


def _shape(cell: str) -> tuple[str, bool] | None:
    """A text cell reduced to sign, digits and separators, and whether it was a percent; None if not a number."""
    s = cell.strip().translate(_DIGITS).replace(" ", "").replace(" ", "").replace(" ", "").replace("'", "").replace("’", "")
    if not s:
        return None
    neg = s.startswith("(") and s.endswith(")")
    if neg:
        s = s[1:-1]
    pct = s.endswith("%")
    s = _MONEY.sub("", s.rstrip("%"))
    if s.startswith("+"):
        s = s[1:]
    elif s.startswith("-"):
        neg, s = not neg, s[1:]
    if not re.fullmatch(r"\d[\d.,]*|[.,]\d+", s) or re.search(r"[.,]{2}", s):
        return None
    return ("-" if neg else "") + s, pct


def _evidence(body: str) -> str:
    """What one number's separators say: '.', ',' (the decimal mark), '?' (could be either) or ''."""
    body = body.lstrip("-")
    dots, commas = body.count("."), body.count(",")
    if dots and commas:
        return "." if body.rfind(".") > body.rfind(",") else ","
    sep = "." if dots else "," if commas else ""
    if not sep:
        return ""
    if body.count(sep) > 1:
        return "," if sep == "." else "."     # repeated: it groups thousands, so the other one is the mark
    after = body.split(sep)[1]
    head = body.split(sep)[0]
    if len(after) == 3 and 1 <= len(head) <= 3 and head != "0":
        return "?"
    return sep


def decimal_mark(cells: list[Any], given: str = "") -> str:
    """The column's decimal mark from its own cells; Refused('number-format') when they leave it open."""
    if given:
        return given
    found, unclear = set(), False
    for cell in cells:
        if isinstance(cell, Decimal) or not isinstance(cell, str):
            continue
        shaped = _shape(cell)
        if not shaped:
            continue
        e = _evidence(shaped[0])
        if e == "?":
            unclear = True
        elif e:
            found.add(e)
    if len(found) > 1:
        raise Refused("number-mixed")
    if found:
        return found.pop()
    if unclear:
        raise Refused("number-format")
    return "."


def to_number(cell: Any, mark: str) -> Decimal | None:
    if isinstance(cell, Decimal):
        return cell if cell.is_finite() else None
    if not isinstance(cell, str):
        return None
    shaped = _shape(cell)
    if not shaped:
        return None
    body, pct = shaped
    group = "," if mark == "." else "."
    if body.count(mark) > 1:
        return None
    parts = body.lstrip("-").split(mark)
    if group in parts[-1] and len(parts) == 2:
        return None
    whole = parts[0]
    if group in whole and not re.fullmatch(r"\d{1,3}(?:" + re.escape(group) + r"\d{3})+", whole):
        return None
    text = whole.replace(group, "") + ("." + parts[1] if len(parts) == 2 else "")
    try:
        n = Decimal(("-" if body.startswith("-") else "") + (text if not text.startswith(".") else "0" + text))
    except InvalidOperation:
        return None
    return n / 100 if pct else n


# ---- dates --------------------------------------------------------------------------------------------

_EXCEL_ZERO = dt.date(1899, 12, 30)


def date_order(cells: list[Any], given: str = "") -> str:
    """'dmy' or 'mdy' for slashed dates, from the column itself; Refused('date-format') when it is open."""
    if given:
        return given
    order = ""
    for cell in cells:
        m = re.fullmatch(r"\s*(\d{1,2})/(\d{1,2})/(\d{4})\b.*", cell) if isinstance(cell, str) else None
        if not m:
            continue
        a, b = int(m.group(1)), int(m.group(2))
        now = "dmy" if a > 12 else "mdy" if b > 12 else ""
        if now and order and now != order:
            raise Refused("date-mixed")
        order = now or order
    if not order and any(isinstance(c, str) and re.fullmatch(r"\s*\d{1,2}/\d{1,2}/\d{4}\b.*", c) for c in cells):
        raise Refused("date-format")
    return order or "dmy"


def to_date(cell: Any, order: str, excel: bool) -> dt.date | None:
    if isinstance(cell, Decimal):
        if excel and 1 <= cell < 2958466:
            return _EXCEL_ZERO + dt.timedelta(days=int(cell))
        return None
    if not isinstance(cell, str):
        return None
    s = cell.strip().translate(_DIGITS)
    try:
        if m := re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?:[T ].*)?", s):
            return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if m := re.fullmatch(r"(\d{4})-(\d{1,2})", s):
            return dt.date(int(m.group(1)), int(m.group(2)), 1)
        if m := re.fullmatch(r"(\d{1,2})\.(\d{1,2})\.(\d{4})(?: .*)?", s):
            return dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        if m := re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})(?: .*)?", s):
            a, b = int(m.group(1)), int(m.group(2))
            day, month = (a, b) if order == "dmy" else (b, a)
            return dt.date(int(m.group(3)), month, day)
    except ValueError:
        return None
    return None


def bucket(day: dt.date, by: str) -> dt.date:
    if by == "week":
        return day - dt.timedelta(days=day.weekday())
    if by == "month":
        return day.replace(day=1)
    if by == "year":
        return day.replace(month=1, day=1)
    return day


def _step(day: dt.date, by: str) -> dt.date:
    if by == "day":
        return day + dt.timedelta(days=1)
    if by == "week":
        return day + dt.timedelta(days=7)
    if by == "month":
        return (day.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    return day.replace(year=day.year + 1)


def label_of(day: dt.date, by: str) -> str:
    return {"year": f"{day.year}", "month": f"{day.year}-{day.month:02d}"}.get(by, day.isoformat())


# ---- one chart -----------------------------------------------------------------------------------------

def _agg(values: list[Decimal], how: str) -> Decimal | None:
    if how == "count":
        return Decimal(len(values))
    if not values:
        return None
    if how == "sum":
        return sum(values, Decimal(0))
    if how == "mean":
        with localcontext() as ctx:
            ctx.prec = 28
            return sum(values, Decimal(0)) / len(values)
    if how == "min":
        return min(values)
    if how == "max":
        return max(values)
    return values[-1]


def _plain(n: Decimal | None) -> float | int | None:
    """For JSON: an int when whole, else the shortest float that reads back as the Decimal's value."""
    if n is None:
        return None
    if n == n.to_integral_value() and abs(n) < 2 ** 53:
        return int(n)
    return float(n.normalize()) if abs(n) < Decimal("1e15") else float(n)


def compute(cwd: str, req: dict) -> dict:
    """The chart's series and sums from its file. Every number here is arithmetic on the file's cells."""
    #.get: an entry that was not an object carries only its id and its error, and is still drawn as one
    out = {k: req.get(k) for k in ("id", "title", "kind", "file", "sheet", "x", "by", "y", "agg", "pinned")}
    try:
        if req.get("error"):
            raise Refused(req["error"])
        path = data_path(cwd, req["file"])
        header, rows = table(path, req["sheet"])
        out["columns"] = header[:60]
        if path.suffix.lower() in (".xlsx", ".xlsm"):
            out["sheets"] = sheets_of(path)
        for w in req["where"]:
            i = column(header, w["column"])
            want = {v.strip().lower() for v in w["is"]}
            rows = [(n, r) for n, r in rows if (" ".join(str(r[i]).split()).lower() if i < len(r) else "") in want]
        cells = lambda i: [r[i] for _, r in rows if i < len(r)]
        ys = [column(header, y) for y in req["y"]]
        xi = column(header, req["x"]) if req["x"] else None
        if req["by"] and xi is None:
            raise Refused("by-without-x")
        if req["kind"] == "pie" and len(ys) > 1:
            raise Refused("pie-one")
        marks = [decimal_mark(cells(i), req["decimal"]) for i in ys]
        excel = path.suffix.lower() in (".xlsx", ".xlsm")
        order = date_order(cells(xi), req["date_order"]) if req["by"] else ""

        groups: dict[Any, list[list[Decimal]]] = {}
        skipped, used = [], 0
        taken: list[list[Decimal]] = [[] for _ in ys]     # every value the chart took, for its sums
        for n, r in rows:
            if xi is None:
                key: Any = ""
            elif req["by"]:
                day = to_date(r[xi] if xi < len(r) else "", order, excel)
                if day is None:
                    skipped.append({"row": n, "column": header[xi], "value": _text(r[xi] if xi < len(r) else "", 40)})
                    continue
                key = bucket(day, req["by"])
            else:
                key = " ".join(str(r[xi]).split()) if xi < len(r) else ""
                if not key:
                    skipped.append({"row": n, "column": header[xi], "value": ""})
                    continue
            vals, bad = [], False
            for i, mark in zip(ys, marks):
                v = to_number(r[i] if i < len(r) else "", mark)
                if v is None:
                    skipped.append({"row": n, "column": header[i], "value": _text(r[i] if i < len(r) else "", 40)})
                    bad = True
                    break
                vals.append(v)
            if bad:
                continue
            used += 1
            for kept, v in zip(taken, vals):
                kept.append(v)
            slot = groups.setdefault(key, [[] for _ in ys] if ys else [[]])
            if ys:
                for s, v in zip(slot, vals):
                    s.append(v)
            else:
                slot[0].append(Decimal(1))

        keys = list(groups)
        if req["by"] and keys:
            first, last, filled = min(keys), max(keys), []
            day = first
            while day <= last:
                filled.append(day)
                if len(filled) > MAX_POINTS:
                    raise Refused("points-many")
                day = _step(day, req["by"])
            keys = filled
        names = req["y"] or [""]
        how = req["agg"] if ys else "count"
        empty = how in ("sum", "count")
        sets = [[(_agg(groups[k][j], how) if k in groups else (Decimal(0) if empty else None)) for k in keys]
                for j in range(len(names))]
        labels = [label_of(k, req["by"]) if req["by"] else str(k) for k in keys]

        if req["sort"] == "value" or (req["kind"] == "pie" and not req["sort"]):
            order_ix = sorted(range(len(keys)), key=lambda i: -(sets[0][i] if sets[0][i] is not None else Decimal("-Infinity")))
            labels, sets = [labels[i] for i in order_ix], [[s[i] for i in order_ix] for s in sets]
        elif req["sort"] == "x" and not req["by"]:
            order_ix = sorted(range(len(keys)), key=lambda i: labels[i].lower())
            labels, sets = [labels[i] for i in order_ix], [[s[i] for i in order_ix] for s in sets]
        cut = req["top"] or (PIE_SLICES if req["kind"] == "pie" else 0)
        rest = None
        if cut and len(labels) > cut and not req["by"]:
            if req["kind"] == "pie" and how in ("sum", "count"):
                rest = {"count": len(labels) - cut, "value": _plain(sum((v for v in sets[0][cut:] if v is not None), Decimal(0)))}
            out["cut"] = len(labels) - cut
            labels, sets = labels[:cut], [s[:cut] for s in sets]
        if len(labels) > MAX_POINTS:
            raise Refused("points-many")
        if req["kind"] == "pie" and any(v is not None and v < 0 for v in sets[0]):
            raise Refused("pie-negative")

        out.update({
            "labels": labels,
            "sets": [{"name": nm, "values": [_plain(v) for v in s]} for nm, s in zip(names, sets)],
            "rest": rest,
            "sums": [_sums(vals, nm) for vals, nm in zip(taken, req["y"])],
            "rows": len(rows), "used": used,
            "skipped": len(skipped), "skipped_rows": skipped[:SKIP_SHOWN],
            "error": None,
        })
    except Refused as why:
        out.update({"error": why.code, "detail": why.detail})
    except OSError:
        out.update({"error": "unreadable-file", "detail": req.get("file", "")})
    return out


def _sums(vals: list[Decimal], name: str) -> dict:
    """A column's sums over the rows the chart took -- the same rows, so they add up to what is drawn."""
    return {"name": name, "count": len(vals), "total": _plain(_agg(vals, "sum")), "mean": _plain(_agg(vals, "mean")),
            "min": _plain(_agg(vals, "min")), "max": _plain(_agg(vals, "max"))}


# ---- for the page and for the agent --------------------------------------------------------------------

def read(cwd: str) -> dict:
    """Every chart the agent asked for, computed. `on` False when there is no charts.json."""
    path = path_in(cwd)
    if path is None or not path.is_file():
        return {"on": False, "charts": []}
    try:
        requests, seen = _load_requests(path)
    except Refused as why:
        return {"on": True, "error": why.code, "charts": []}
    return {"on": True, "seen": seen, "charts": [compute(cwd, r) for r in requests]}


def numbers_for_agent(cwd: str) -> bool:
    """charts-numbers.json beside the request, fresh, for the agent to quote (NOTE). True when there is one."""
    path = path_in(cwd)
    if path is None or not path.is_file():
        return False
    view = read(cwd)
    keep = ("id", "title", "file", "sheet", "kind", "x", "by", "y", "agg", "pinned", "labels", "sets", "rest", "sums",
            "rows", "used", "skipped", "skipped_rows", "cut", "error", "detail")
    out = {
        "note": ("Computed by the program from the files named; every value is exact arithmetic on the cells "
                 "as written. Sums with agg 'sum' and 'count' are 0 for a period with no rows; other aggregates "
                 "leave it null."),
        "error": view.get("error"),
        "charts": [{k: c[k] for k in keep if k in c} for c in view["charts"]],
    }
    target = path.with_name(NUMBERS)
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, target)
    return True
