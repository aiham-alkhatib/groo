r"""Readers for every format the program can read.

extract.py owns the road -- the sidecar beside the original, the stamp, OCR. This file owns the formats
it did not know: technical and office formats. Each reader returns (text, pages)
or raises extract.Cannot, exactly like the readers in extract.py.

THE RULES EVERY READER HERE KEEPS
  * Standard library only. Office, ODF, KMZ are zips of XML; IFC, XER, STAAD are text. A library per
    format is a dependency carried forever, and each one is a download to check first.
  * The summary starts with what was NOT read -- "NOT READ:..." / "PARTLY READ:..." lines, the same
    road signs, so whoever reads the summary, the minion included, sees them.
  * Numbers are the file's own. Nothing is recalculated, converted or rounded here; a unit is named
    only when the file names it.
  * A closed format (Revit, Project.mpp, Civil 3D objects) is not guessed at: the refusal says what
    to export, which is a next step and not a dead end.
  * XML goes through the standard parser; its bundled expat (2.7.3, measured) refuses entity blow-ups
    and never fetches external entities.
"""
from __future__ import annotations

import email
import json
import math
import re
import shutil
import tempfile
import zipfile
from collections import Counter, defaultdict
from email import policy
from pathlib import Path
from typing import Callable
import xml.etree.ElementTree as ET

import i18n

#: Rows or items written into one copy; past this the rest is counted and named, never silently dropped.
MOST = 20000


def _cannot(key: str, **kw):
    import extract
    return extract.Cannot(i18n.t(key, **kw))


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _xml(data: bytes) -> ET.Element:
    try:
        return ET.fromstring(data)
    except ET.ParseError as why:
        raise _cannot("server.extract.error.open", kind=f"XML {why.position}")


def _zip(path: Path) -> zipfile.ZipFile:
    try:
        return zipfile.ZipFile(path)
    except (OSError, zipfile.BadZipFile) as why:
        raise _cannot("server.extract.error.open", kind=type(why).__name__)


def _cut(lines: list[str], total: int, what: str) -> list[str]:
    if total > len(lines):
        lines.append(f"... {total - len(lines)} more {what} not written")
    return lines


def _num(text: str | None) -> float | None:
    try:
        v = float(text)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _span(values: list[float]) -> str:
    return f"{min(values):g} .. {max(values):g}" if values else "-"


# ─── LandXML: survey points, surfaces, alignments, profiles, sections ───────────────────────────────────

def _landxml(root: ET.Element) -> tuple[str, int]:
    out = ["# LandXML"]
    units = next((u for u in root.iter() if _local(u.tag) in ("Metric", "Imperial")), None)
    if units is not None:
        out.append(f"Units ({_local(units.tag)}): " + ", ".join(f"{k}={v}" for k, v in units.attrib.items()))
    else:
        out.append("Units: the file does not name them -- ask before any quantity.")
    app = next((a for a in root.iter() if _local(a.tag) == "Application"), None)
    if app is not None:
        out.append("Written by: " + " ".join(v for k, v in app.attrib.items() if k in ("name", "version", "manufacturer")))
    out.append("Coordinates are as LandXML writes them: northing easting elevation.")
    out.append("")

    points = [p for p in root.iter() if _local(p.tag) == "CgPoint"]
    if points:
        n, e, z, rows = [], [], [], []
        for p in points:
            xyz = (p.text or "").split()
            vals = [_num(t) for t in xyz]
            if len(vals) >= 2 and None not in vals[:2]:
                n.append(vals[0]); e.append(vals[1])
                if len(vals) > 2 and vals[2] is not None:
                    z.append(vals[2])
            if len(rows) < MOST:
                name = p.get("name") or p.get("oID") or "?"
                code = p.get("code") or p.get("desc") or ""
                rows.append(f"{name}: {' '.join(xyz)}" + (f"   [{code}]" if code else ""))
        codes = Counter((p.get("code") or p.get("desc") or "(no code)") for p in points)
        out += [f"## Survey points: {len(points)}",
                f"Northing {_span(n)} · Easting {_span(e)} · Elevation {_span(z)}",
                "Codes: " + ", ".join(f"{c} ×{k}" for c, k in codes.most_common(30)), ""]
        out += _cut(rows, len(points), "points") + [""]

    for s in (x for x in root.iter() if _local(x.tag) == "Surface"):
        pts = [p for p in s.iter() if _local(p.tag) == "P"]
        faces = sum(1 for f in s.iter() if _local(f.tag) == "F")
        zs = [v for v in (_num(((p.text or "").split() or [None, None, None])[-1]) for p in pts) if v is not None]
        kind = next((d.get("surfType") for d in s.iter() if _local(d.tag) == "Definition"), None)
        out += [f"## Surface: {s.get('name', '?')}" + (f" ({kind})" if kind else ""),
                f"{len(pts)} points · {faces} triangles · elevation {_span(zs)}", ""]

    for a in (x for x in root.iter() if _local(x.tag) == "Alignment"):
        geom = Counter(_local(g.tag) for c in a if _local(c.tag) == "CoordGeom" for g in c)
        out += [f"## Alignment: {a.get('name', '?')}",
                f"Length {a.get('length', '?')} · start station {a.get('staStart', '?')} · "
                + (", ".join(f"{k} ×{v}" for k, v in geom.items()) or "no geometry elements")]
        for prof in (p for p in a.iter() if _local(p.tag) == "ProfAlign"):
            pvis = [(_local(v.tag), (v.text or "").split(), v.get("length")) for v in prof
                    if _local(v.tag) in ("PVI", "ParaCurve", "CircCurve")]
            out.append(f"Profile {prof.get('name', '?')}: {len(pvis)} vertical points (station elevation)")
            out += [f"  {k}: {' '.join(v)}" + (f" · curve {L}" if L else "") for k, v, L in pvis[:500]]
        secs = [c for c in a.iter() if _local(c.tag) == "CrossSect"]
        if secs:
            stas = [v for v in (_num(c.get("sta")) for c in secs) if v is not None]
            out.append(f"Cross sections: {len(secs)} · stations {_span(stas)}")
        out.append("")

    others = Counter(_local(x.tag) for x in root.iter()
                     if _local(x.tag) in ("Parcel", "PlanFeature", "PipeNetwork", "Pipe", "Struct", "Roadway"))
    if others:
        out.append("Also in the file (counted, not opened): " + ", ".join(f"{k} ×{v}" for k, v in others.items()))
    if len(out) < 6:
        out.insert(1, "NOT READ: no points, surfaces or alignments were found in this LandXML.")
    return "\n".join(out), 0


# ─── Microsoft Project XML ──────────────────────────────────────────────────────────────────────────────

_ISO_DUR = re.compile(r"PT(\d+)H(\d+)M(\d+(?:\.\d+)?)S")


def _hours(d: str | None) -> str:
    m = _ISO_DUR.fullmatch(d or "")
    if not m:
        return d or "?"
    h = int(m[1]) + int(m[2]) / 60 + float(m[3]) / 3600
    return f"{h:g}h"


def _msproject(root: ET.Element) -> tuple[str, int]:
    def val(el, name):
        c = next((x for x in el if _local(x.tag) == name), None)
        return c.text if c is not None else None

    tasks = [t for t in root.iter() if _local(t.tag) == "Task"]
    names = {val(t, "UID"): val(t, "Name") or "" for t in tasks}
    out = ["# Microsoft Project schedule (XML)",
           f"Project: {val(root, 'Name') or val(root, 'Title') or '?'} · start {val(root, 'StartDate') or '?'} · "
           f"finish {val(root, 'FinishDate') or '?'}",
           "Durations are the file's working hours (PTxHyM); days depend on the calendar, which is not applied here.",
           f"## Tasks: {len(tasks)}", ""]
    rows = []
    for t in tasks[:MOST]:
        preds = [f"{names.get(val(p, 'PredecessorUID'), val(p, 'PredecessorUID'))}"
                 f"({ {'0': 'FF', '1': 'FS', '2': 'SF', '3': 'SS'}.get(val(p, 'Type') or '1', 'FS') })"
                 for p in t if _local(p.tag) == "PredecessorLink"]
        flags = [f for f, on in (("summary", val(t, "Summary") == "1"), ("critical", val(t, "Critical") == "1"),
                                 ("milestone", val(t, "Milestone") == "1")) if on]
        rows.append(f"{val(t, 'ID') or '?'} | {'  ' * max(int(val(t, 'OutlineLevel') or 1) - 1, 0)}{val(t, 'Name') or ''}"
                    f" | {val(t, 'Start') or '?'} → {val(t, 'Finish') or '?'} | {_hours(val(t, 'Duration'))}"
                    f" | {val(t, 'PercentComplete') or '0'}%" + (f" | {', '.join(flags)}" if flags else "")
                    + (f" | after: {', '.join(preds)}" if preds else ""))
    out += _cut(rows, len(tasks), "tasks")
    res = [r for r in root.iter() if _local(r.tag) == "Resource" and val(r, "Name")]
    if res:
        out += ["", f"## Resources: {len(res)}", ", ".join(val(r, "Name") for r in res[:200])]
    return "\n".join(out), 0


# ─── any other XML: an outline, then its words ─────────────────────────────────────────────────────────

def _xml_any(root: ET.Element) -> tuple[str, int]:
    tags = Counter(_local(x.tag) for x in root.iter())
    words = [t.strip() for t in root.itertext() if t and t.strip()]
    out = [f"# XML: <{_local(root.tag)}>",
           "PARTLY READ: a general XML file -- its structure and its text, not a meaning. Ask what it is from "
           "if the answer depends on it.",
           "Elements: " + ", ".join(f"{k} ×{v}" for k, v in tags.most_common(25)), ""]
    out += _cut(words[:MOST], len(words), "text pieces")
    return "\n".join(out), 0


def from_xml(path: Path) -> tuple[str, int]:
    root = _xml(path.read_bytes())
    name, ns = _local(root.tag), root.tag.split("}")[0].lstrip("{") if "}" in root.tag else ""
    if name == "LandXML":
        return _landxml(root)
    if name == "Project" and "schemas.microsoft.com/project" in ns:
        return _msproject(root)
    return _xml_any(root)


# ─── IFC (BIM, STEP text) ──────────────────────────────────────────────────────────────────────────────

_X2 = re.compile(r"\\X2\\((?:[0-9A-F]{4})+)\\X0\\", re.I)
_X4 = re.compile(r"\\X4\\((?:[0-9A-F]{8})+)\\X0\\", re.I)
_XS = re.compile(r"\\X\\([0-9A-F]{2})", re.I)
_SS = re.compile(r"\\S\\(.)")


def ifc_text(s: str) -> str:
    """An IFC string in plain Unicode: \\X2\\0645...\\X0\\ is how Arabic names travel in a STEP file."""
    s = _X2.sub(lambda m: bytes.fromhex(m[1]).decode("utf-16-be", "replace"), s)
    s = _X4.sub(lambda m: bytes.fromhex(m[1]).decode("utf-32-be", "replace"), s)
    s = _XS.sub(lambda m: bytes([int(m[1], 16)]).decode("latin-1"), s)
    s = _SS.sub(lambda m: chr(ord(m[1]) + 128), s)
    return s.replace("''", "'")


def _step_records(data: str):
    """(id, TYPE, args-text) for each #n=TYPE; in the DATA section; strings may hold; and."""
    start = data.find("DATA;")
    i, n = (start + 5 if start >= 0 else 0), len(data)
    buf, quoted = [], False
    while i < n:
        ch = data[i]
        if quoted:
            buf.append(ch)
            if ch == "'":
                if i + 1 < n and data[i + 1] == "'":
                    buf.append("'"); i += 1
                else:
                    quoted = False
        elif ch == "'":
            quoted = True; buf.append(ch)
        elif ch == ";":
            rec = "".join(buf).strip(); buf = []
            if rec.startswith("ENDSEC"):
                return
            m = re.match(r"#(\d+)\s*=\s*([A-Z0-9_]+)\s*\((.*)\)\s*$", rec, re.S)
            if m:
                yield int(m[1]), m[2], m[3]
        else:
            buf.append(ch)
        i += 1


def _args(text: str) -> list[str]:
    out, depth, cur, quoted, i = [], 0, [], False, 0
    while i < len(text):
        ch = text[i]
        if quoted:
            cur.append(ch)
            if ch == "'":
                if i + 1 < len(text) and text[i + 1] == "'":
                    cur.append("'"); i += 1
                else:
                    quoted = False
        elif ch == "'":
            quoted = True; cur.append(ch)
        elif ch == "(":
            depth += 1; cur.append(ch)
        elif ch == ")":
            depth -= 1; cur.append(ch)
        elif ch == "," and depth == 0:
            out.append("".join(cur).strip()); cur = []
        else:
            cur.append(ch)
        i += 1
    out.append("".join(cur).strip())
    return out


def _str(a: str | None) -> str:
    if not a or a in ("$", "*"):
        return ""
    return ifc_text(a[1:-1]) if a.startswith("'") and a.endswith("'") else a


def from_ifc(path: Path) -> tuple[str, int]:
    raw = path.read_bytes()
    data = raw.decode("utf-8", "replace") if raw[:3] == b"\xef\xbb\xbf" else raw.decode("latin-1")
    if "ISO-10303-21" not in data[:200]:
        raise _cannot("server.extract.error.open", kind="IFC")
    schema = re.search(r"FILE_SCHEMA\s*\(\s*\(\s*'([^']+)'", data)
    kinds: Counter = Counter()
    rooted: Counter = Counter()
    project, storeys, spaces = "", [], []
    qty: dict[tuple[str, str], list[float]] = defaultdict(list)
    props: Counter = Counter()
    for _id, kind, arg in _step_records(data):
        kinds[kind] += 1
        a = _args(arg) if kind.startswith(("IFCPROJECT", "IFCBUILDINGSTOREY", "IFCSPACE", "IFCQUANTITY",
                                            "IFCPROPERTYSINGLEVALUE")) or arg[:1] == "'" else None
        if a and len(a[0]) == 24 and a[0].startswith("'"):      # an IfcRoot: GlobalId first
            rooted[kind] += 1
        if kind == "IFCPROJECT" and a:
            project = _str(a[2]) or _str(a[4] if len(a) > 4 else "")
        elif kind == "IFCBUILDINGSTOREY" and a:
            storeys.append((_str(a[2]), _num(a[-1])))
        elif kind == "IFCSPACE" and a:
            spaces.append(_str(a[2]) + (f" ({_str(a[7])})" if len(a) > 7 and _str(a[7]) else ""))
        elif kind.startswith("IFCQUANTITY") and a and len(a) > 3:
            v = _num(a[3])
            if v is not None:
                qty[(kind[11:].lower(), _str(a[0]))].append(v)
        elif kind == "IFCPROPERTYSINGLEVALUE" and a:
            props[_str(a[0])] += 1
    if not kinds:
        raise _cannot("server.extract.error.no-text")
    skip = {"IFCOWNERHISTORY", "IFCRELAGGREGATES", "IFCRELCONTAINEDINSPATIALSTRUCTURE", "IFCRELDEFINESBYPROPERTIES",
            "IFCRELDEFINESBYTYPE", "IFCRELASSOCIATESMATERIAL", "IFCPROPERTYSET", "IFCELEMENTQUANTITY",
            "IFCRELVOIDSELEMENT", "IFCRELFILLSELEMENT", "IFCRELSPACEBOUNDARY", "IFCRELCONNECTSPATHELEMENTS"}
    elems = [(k, v) for k, v in rooted.most_common() if k not in skip]
    out = ["# IFC building model",
           "NOT READ: the geometry (shapes and positions). Lengths, areas and volumes below are only the quantities "
           "the file itself carries; which element each belongs to is not traced here.",
           f"Schema: {schema[1] if schema else '?'} · project: {project or '?'} · {sum(kinds.values())} records", ""]
    if storeys:
        out += [f"## Storeys: {len(storeys)}"] + [f"{n or '?'} · elevation {e if e is not None else '?'}"
                                                  for n, e in sorted(storeys, key=lambda s: (s[1] is None, s[1] or 0))] + [""]
    out += ["## Elements by type"] + [f"{k} ×{v}" for k, v in elems[:60]] + [""]
    if spaces:
        out += [f"## Spaces: {len(spaces)}"] + _cut(spaces[:2000], len(spaces), "spaces") + [""]
    if qty:
        out.append("## Quantities in the file (count · sum, in the file's units)")
        out += [f"{name or '?'} ({k}): {len(v)} · sum {sum(v):g}" for (k, name), v in sorted(qty.items())[:300]]
        out.append("")
    else:
        out.append("NOT READ: the file carries no quantity sets -- quantities would have to be measured from "
                   "geometry, which is not read here.")
    if props:
        out += ["## Properties most set", ", ".join(f"{k} ×{v}" for k, v in props.most_common(40))]
    return "\n".join(out), 0


# ─── Primavera P6 XER ──────────────────────────────────────────────────────────────────────────────────

def from_xer(path: Path) -> tuple[str, int]:
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", "replace")
    tables: dict[str, list[dict[str, str]]] = {}
    fields: list[str] = []
    cur = None
    for line in text.splitlines():
        parts = line.split("\t")
        if parts[0] == "%T":
            cur = parts[1].strip(); tables[cur] = []
        elif parts[0] == "%F":
            fields = parts[1:]
        elif parts[0] == "%R" and cur:
            tables[cur].append(dict(zip(fields, parts[1:])))
    if not tables:
        raise _cannot("server.extract.error.open", kind="XER")
    out = ["# Primavera P6 schedule (XER)",
           "Durations and float are in hours, as P6 stores them; days depend on each task's calendar, "
           "which is not applied here.",
           "Tables: " + ", ".join(f"{k} ×{len(v)}" for k, v in tables.items()), ""]
    for p in tables.get("PROJECT", []):
        out.append(f"Project: {p.get('proj_short_name', '?')} · data date {p.get('last_recalc_date', '?')} · "
                   f"planned start {p.get('plan_start_date', '?')}")
    wbs = {w.get("wbs_id"): w.get("wbs_name", "") for w in tables.get("PROJWBS", [])}
    tasks = tables.get("TASK", [])
    code = {t.get("task_id"): t.get("task_code", "?") for t in tasks}
    preds = defaultdict(list)
    for r in tables.get("TASKPRED", []):
        lag = r.get("lag_hr_cnt", "0")
        preds[r.get("task_id")].append(f"{code.get(r.get('pred_task_id'), '?')}({r.get('pred_type', '')[3:]}"
                                       + (f" {lag}h" if lag not in ("", "0") else "") + ")")
    out += ["", f"## Activities: {len(tasks)}",
            "code | name | WBS | status | duration h | start → finish | total float h | predecessors"]
    rows = []
    for t in tasks[:MOST]:
        start = t.get("act_start_date") or t.get("early_start_date") or t.get("target_start_date") or "?"
        end = t.get("act_end_date") or t.get("early_end_date") or t.get("target_end_date") or "?"
        rows.append(" | ".join([t.get("task_code", "?"), t.get("task_name", ""), wbs.get(t.get("wbs_id"), ""),
                                t.get("status_code", "")[3:], t.get("target_drtn_hr_cnt", ""), f"{start} → {end}",
                                t.get("total_float_hr_cnt", ""), ", ".join(preds.get(t.get("task_id"), []))]))
    out += _cut(rows, len(tasks), "rows")
    return "\n".join(out), 0


# ─── PowerPoint, OpenDocument ─────────────────────────────────────────────────────────────────────────

def _paragraphs(root: ET.Element, para: str, run: str) -> list[str]:
    out = []
    for p in root.iter():
        if _local(p.tag) == para:
            line = "".join(t.text or "" for t in p.iter() if _local(t.tag) == run).strip()
            if line:
                out.append(line)
    return out


def from_pptx(path: Path) -> tuple[str, int]:
    with _zip(path) as z:
        names = z.namelist()
        order = lambda n: int(re.search(r"(\d+)\.xml$", n)[1])
        slides = sorted((n for n in names if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)), key=order)
        notes = {order(n): n for n in names if re.fullmatch(r"ppt/notesSlides/notesSlide\d+\.xml", n)}
        out = []
        for i, n in enumerate(slides, 1):
            body = _paragraphs(_xml(z.read(n)), "p", "t")
            out += [f"## Slide {i}"] + (body or ["(no text -- pictures only)"])
            if order(n) in notes:
                said = [l for l in _paragraphs(_xml(z.read(notes[order(n)])), "p", "t") if not l.isdigit()]
                if said:
                    out += ["Notes: " + " ".join(said)]
            out.append("")
    if not slides:
        raise _cannot("server.extract.error.no-text")
    return "\n".join(out), len(slides)


def _col(n: int) -> str:
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def from_odf(path: Path) -> tuple[str, int]:
    with _zip(path) as z:
        try:
            root = _xml(z.read("content.xml"))
        except KeyError:
            raise _cannot("server.extract.error.open", kind="content.xml")
    sheets = [t for t in root.iter() if _local(t.tag) == "table"]
    if path.suffix.lower() == ".ods":
        out = []
        for t in sheets:
            name = next((v for k, v in t.attrib.items() if _local(k) == "name"), "?")
            lines, count, r = [], 0, 0
            for row in (x for x in t.iter() if _local(x.tag) == "table-row"):
                reps = int(next((v for k, v in row.attrib.items() if _local(k) == "number-rows-repeated"), 1))
                r += 1
                c = 0
                for cell in row:
                    if _local(cell.tag) not in ("table-cell", "covered-table-cell"):
                        continue
                    at = {_local(k): v for k, v in cell.attrib.items()}
                    span = int(at.get("number-columns-repeated", 1))
                    c += 1
                    words = "\n".join("".join(cell_p.itertext()) for cell_p in cell if _local(cell_p.tag) == "p")
                    value = at.get("value") or at.get("date-value") or at.get("boolean-value") or words
                    formula = at.get("formula", "")
                    if value or formula:
                        for k in range(min(span, 50)):
                            count += 1
                            if count <= MOST:
                                lines.append(f"{_col(c + k)}{r}: {value}" + (f"   [{formula}]" if formula else ""))
                    c += span - 1
                r += reps - 1
            if count > MOST:
                lines.append(f"... {count - MOST} more cells not written")
            out.append(f"## {name}\n\n" + ("\n".join(lines) or "(empty)"))
        return "\n\n".join(out) or "(empty)", len(out)
    lines = [t for t in ("".join(p.itertext()).strip() for p in root.iter() if _local(p.tag) in ("h", "p")) if t]
    if not lines:
        raise _cannot("server.extract.error.no-text")
    return "\n".join(lines), 0


# ─── RTF ───────────────────────────────────────────────────────────────────────────────────────────────

def from_rtf(path: Path) -> tuple[str, int]:
    """Plain text out of RTF: control words dropped, \\par a newline, \\'hh and \\uN decoded; the
    destinations that are not text (font table, pictures, \\* groups) skipped whole."""
    s = path.read_bytes().decode("latin-1")
    out, stack, skip, i, uc = [], [], False, 0, 1
    ignorable = {"fonttbl", "colortbl", "stylesheet", "info", "pict", "object", "themedata", "datastore",
                 "latentstyles", "listtable", "listoverridetable", "rsidtbl", "generator", "xmlnstbl"}
    word = re.compile(r"\\([a-z]{1,32})(-?\d{1,10})? ?|\\'([0-9a-f]{2})|\\([^a-z])|([{}])|[\r\n]+|(.)", re.I | re.S)
    pending_skip = 0
    for m in word.finditer(s):
        name, arg, hexed, sym, brace, ch = m.groups()
        if brace == "{":
            stack.append((skip, uc))
        elif brace == "}":
            skip, uc = stack.pop() if stack else (False, 1)
        elif sym:
            if sym == "*":
                skip = True
            elif sym in "\\{}" and not skip:
                out.append(sym)
            elif sym == "~" and not skip:
                out.append(" ")
        elif name:
            if name in ignorable:
                skip = True
            elif name == "uc":
                uc = int(arg or 1)
            elif skip:
                pass
            elif name in ("par", "line", "sect", "page"):
                out.append("\n")
            elif name == "tab" or name == "cell":
                out.append("\t")
            elif name == "row":
                out.append("\n")
            elif name == "u":
                n = int(arg or 0)
                out.append(chr(n + 65536 if n < 0 else n))
                pending_skip = uc
        elif hexed:
            if pending_skip:
                pending_skip -= 1
            elif not skip:
                out.append(bytes([int(hexed, 16)]).decode("cp1252", "replace"))
        elif ch is not None:
            if pending_skip:
                pending_skip -= 1
            elif not skip:
                out.append(ch)
    text = "".join(out).strip()
    if not text:
        raise _cannot("server.extract.error.no-text")
    return text, 0


# ─── e-mail (.eml) ─────────────────────────────────────────────────────────────────────────────────────

def from_eml(path: Path) -> tuple[str, int]:
    with path.open("rb") as f:
        msg = email.message_from_binary_file(f, policy=policy.default)
    out = [f"{h}: {msg[h]}" for h in ("From", "To", "Cc", "Date", "Subject") if msg[h]]
    body = msg.get_body(preferencelist=("plain", "html"))
    text = ""
    if body is not None:
        text = body.get_content()
        if body.get_content_type() == "text/html":
            text = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", text, flags=re.S | re.I)
            text = re.sub(r"<br\s*/?>|</p>|</div>|</tr>", "\n", text, flags=re.I)
            text = re.sub(r"<[^>]+>", "", text)
    files = [f"{p.get_filename()} ({len(p.get_payload(decode=True) or b'')} bytes)"
             for p in msg.iter_attachments() if p.get_filename()]
    out += ["", text.strip() or "(no text body)"]
    if files:
        out += ["", "NOT READ: the attachments' contents -- ask for them as files if the answer depends on them.",
                "Attachments: " + ", ".join(files)]
    return "\n".join(out), 0


# ─── maps: KML / KMZ / GeoJSON ─────────────────────────────────────────────────────────────────────────

def _kml(root: ET.Element) -> tuple[str, int]:
    marks = [p for p in root.iter() if _local(p.tag) == "Placemark"]
    out = ["# KML map", "Coordinates as KML writes them: longitude,latitude[,altitude].",
           f"## Placemarks: {len(marks)}"]
    rows = []
    for p in marks[:MOST]:
        name = next(("".join(x.itertext()).strip() for x in p if _local(x.tag) == "name"), "?")
        geom = next((_local(g.tag) for g in p.iter() if _local(g.tag) in
                     ("Point", "LineString", "Polygon", "LinearRing", "MultiGeometry")), "-")
        coords = " ".join("".join(c.itertext()) for c in p.iter() if _local(c.tag) == "coordinates").split()
        rows.append(f"{name} · {geom} · {len(coords)} vertices" + (f" · first {coords[0]}" if coords else ""))
    out += _cut(rows, len(marks), "placemarks")
    return "\n".join(out), 0


def from_kml(path: Path) -> tuple[str, int]:
    return _kml(_xml(path.read_bytes()))


def from_kmz(path: Path) -> tuple[str, int]:
    with _zip(path) as z:
        doc = next((n for n in z.namelist() if n.lower().endswith(".kml")), None)
        if not doc:
            raise _cannot("server.extract.error.no-text")
        return _kml(_xml(z.read(doc)))


def from_json(path: Path) -> tuple[str, int]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (ValueError, UnicodeDecodeError) as why:
        raise _cannot("server.extract.error.open", kind=type(why).__name__)
    if isinstance(data, dict) and data.get("type") in ("FeatureCollection", "Feature"):
        feats = data.get("features") or [data]
        kinds = Counter((f.get("geometry") or {}).get("type", "none") for f in feats)
        keys = Counter(k for f in feats for k in (f.get("properties") or {}))
        xs, ys = [], []

        def walk(c):
            if isinstance(c, (list, tuple)) and c and isinstance(c[0], (int, float)):
                xs.append(c[0]); ys.append(c[1])
            elif isinstance(c, (list, tuple)):
                for x in c:
                    walk(x)
        for f in feats:
            walk((f.get("geometry") or {}).get("coordinates"))
        out = ["# GeoJSON", f"Features: {len(feats)} · " + ", ".join(f"{k} ×{v}" for k, v in kinds.items()),
               f"X (longitude) {_span(xs)} · Y (latitude) {_span(ys)}",
               "Properties: " + ", ".join(f"{k} ×{v}" for k, v in keys.most_common(40)), ""]
        rows = [json.dumps(f.get("properties") or {}, ensure_ascii=False) for f in feats[:MOST]]
        return "\n".join(out + _cut(rows, len(feats), "features")), 0
    text = json.dumps(data, ensure_ascii=False, indent=1)
    if len(text) > 2_000_000:
        text = text[:2_000_000] + "\n... the rest (over 2 MB) not written"
    return text, 0


# ─── archives ──────────────────────────────────────────────────────────────────────────────────────────

ZIP_FILES, ZIP_BYTES, ZIP_ONE = 300, 300 * 2**20, 100 * 2**20


def from_zip(path: Path, depth: int = 0) -> tuple[str, int]:
    """What is inside, each readable file read by its own reader. Nothing is written beside the archive
    and nothing inside is ever run: members go to a throwaway folder under a made-up name, with the
    counts and sizes capped before a byte is unpacked (a zip bomb is refused, not survived)."""
    import extract
    with _zip(path) as z:
        members = [m for m in z.infolist() if not m.is_dir()]
        if len(members) > ZIP_FILES or sum(m.file_size for m in members) > ZIP_BYTES:
            raise _cannot("server.extract.error.archive-big", files=len(members),
                          mb=round(sum(m.file_size for m in members) / 2**20))
        out = [f"# Archive: {len(members)} files", ""]
        skipped = []
        room = Path(tempfile.mkdtemp(prefix="mv-zip-"))
        try:
            for i, m in enumerate(members):
                name = m.filename.replace("\\", "/")
                suffix = Path(name).suffix.lower()
                if m.file_size > ZIP_ONE or m.flag_bits & 0x1:
                    skipped.append(f"{name} ({'encrypted' if m.flag_bits & 0x1 else 'too big'})"); continue
                if suffix == ".zip" and depth >= 1:
                    skipped.append(f"{name} (an archive inside an archive inside an archive)"); continue
                if not (extract.readable(Path(name)) or suffix in extract.PICTURE):
                    skipped.append(name); continue
                copy = room / f"{i}{suffix}"
                with z.open(m) as src, copy.open("wb") as dst:
                    shutil.copyfileobj(src, dst, 1 << 20)
                try:
                    text, _ = from_zip(copy, depth + 1) if suffix == ".zip" else extract.read(copy)
                except extract.Cannot as why:
                    skipped.append(f"{name} ({why})"); continue
                out += [f"## {name}", text, ""]
        finally:
            shutil.rmtree(room, ignore_errors=True)
    if skipped:
        out.insert(1, f"NOT READ: {len(skipped)} files inside -- " + "; ".join(skipped[:40]))
    return "\n".join(out), 0


# ─── structural analysis inputs, which are text ───────────────────────────────────────────────────────

def from_structural(path: Path) -> tuple[str, int]:
    """STAAD (.std), ETABS/SAP2000 (.e2k,.$2k,.s2k) and SAFE (.f2k) inputs are text the analysis
    program wrote. Read whole, with a head that names the sections, so a minion can find the joints,
    members, sections and loads without guessing what the file is."""
    import extract
    text = extract._from_plain(path)[0]
    if path.suffix.lower() == ".std":
        heads = [l for l in text.splitlines() if re.match(r"^(JOINT COORDINATES|MEMBER INCIDENCES|MEMBER PROPERTY|"
                                                          r"DEFINE MATERIAL|SUPPORTS|LOAD \d+|LOAD COMB|UNIT)", l, re.I)]
        kind = "STAAD.Pro input"
    else:
        heads = [l for l in text.splitlines() if l.startswith("$ ")]
        kind = "ETABS / SAP2000 / SAFE text export"
    head = [f"# {kind}", "Sections: " + (" · ".join(h.strip() for h in heads[:60]) or "none recognised"), ""]
    return "\n".join(head) + text, 0


# ─── closed formats: say what to export ────────────────────────────────────────────────────────────────

EXPORT = {
    ".rvt": "Revit ← IFC", ".rfa": "Revit ← IFC", ".mpp": "Microsoft Project ← XML",
    ".xls": "Excel 97 ← .xlsx", ".doc": "Word 97 ← .docx", ".msg": "Outlook ← .eml",
    ".edb": "ETABS ← .e2k", ".sdb": "SAP2000 ← .$2k", ".fdb": "SAFE ← .f2k", ".skp": "SketchUp ← IFC",
    ".pln": "Archicad ← IFC", ".dgn": "MicroStation ← DXF", ".nwd": "Navisworks ← IFC", ".nwc": "Navisworks ← IFC",
    ".shp": "Shapefile ← GeoJSON or KML",
}


def refuse_closed(path: Path) -> tuple[str, int]:
    raise _cannot("server.extract.error.export", how=EXPORT[path.suffix.lower()])


READERS: dict[str, Callable[[Path], tuple[str, int]]] = {
    ".xml": from_xml, ".landxml": from_xml, ".ifc": from_ifc, ".xer": from_xer,
    ".pptx": from_pptx, ".odt": from_odf, ".ods": from_odf, ".odp": from_odf, ".rtf": from_rtf,
    ".eml": from_eml, ".kml": from_kml, ".kmz": from_kmz, ".json": from_json, ".geojson": from_json,
    ".zip": from_zip, ".std": from_structural, ".e2k": from_structural, ".$2k": from_structural,
    ".s2k": from_structural, ".f2k": from_structural,
}
