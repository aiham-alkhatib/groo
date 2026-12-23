r"""Dated lines, read out of the vault, for the calendar tab.

The calendar is not a diary the panel keeps. Everything in it is already
written somewhere in the user's vault, and this only finds it: the language tutor writes a
study plan in their own folder in Markdown, and the calendar is where that plan
becomes visible. Nothing here writes, moves or deletes a file.

WHAT COUNTS AS AN EVENT

A line that *opens* with a date. Not a schema -- asking the language tutor to write
`event:` in front of things would mean the calendar shows only what was
written for the calendar, and the plan the user already writes would stay invisible.
But not merely a line containing a date either, which was the first rule and
was wrong: measured against the coding minion's own folder, 52 lines carry a date and
51 of them are prose about a date rather than something happening on a day
("وُلد <date>" = born, "قرار <date>" = decision). The position of the date is what
separates an appointment from a mention.

The lines the rule leaves out are counted and the count is returned, so the
panel can say "40 dated lines were not shown" rather than quietly showing a
fraction. If the language tutor turns out to write their plan some other way, that number is
what will say so -- and `lines: "dated"` in calendar.json loosens it back.

The dates are the two the vault actually uses -- `dd.mm.yyyy` and
`yyyy-mm-dd`. A bare `dd.mm` is NOT read, even though it appears in the vault,
because there is no way to tell it from a version number or a measurement:
`2.5` and `1.4` are day-two-month-five and day-one-month-four to any pattern
loose enough to catch it. A false event on a calendar is worse than a missing
one -- it is read as true.

WHAT IT IS ALLOWED TO READ

The minion's own folder, and nothing else. The language tutor's calendar shows the language tutor's
dates. The vault's shared deadlines are a second source and it is **off until
the user names it**, because the dashboard holds the legal minion's dates as well and those
are not the language tutor's to show. `calendar.json` is where the user names it.

Configured rather than hard-coded because these paths cannot be guessed. The
panel runs with the user's permissions and reads the folder, and the user checks
what came back.
"""

from __future__ import annotations

import fnmatch
import json
import re
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import i18n
import today as clock
import settings as app_settings
import walls

ROOT = Path(__file__).resolve().parent

# dd.mm.yyyy and yyyy-mm-dd. Both are anchored against neighbouring digits so
# that a longer number cannot be read as a date hiding inside it.
DOTTED = re.compile(r"(?<!\d)(\d{1,2})\.(\d{1,2})\.(\d{4})(?!\d)")
ISO = re.compile(r"(?<!\d)(\d{4})-(\d{1,2})-(\d{1,2})(?!\d)")

# The date opens the line, after the markdown furniture. This is the
# difference between an appointment and a mention: a vault card is full of
# dated prose -- "وُلد ..." (born), "قرار ..." (decision) -- and none of it is
# something that happens on a day. Measured on the coding minion's own folder:
# 52 lines carry a date and exactly 1 opens with one.
LEADING = re.compile(
    r"^[\s>#*\-+•]*(\[[ xX]\])?\s*[*_`\[]*\s*"
    r"(?:\d{1,2}\.\d{1,2}\.\d{4}|\d{4}-\d{1,2}-\d{1,2})")
# A stretch of days rather than one: "المرحلة 1 — الأساس (1.9 → 30.9)" (phase 1, the basics).
# `dd.mm` alone is never read as a date anywhere else here, for the reason in
# the note above -- it cannot be told from a version number. Inside a heading,
# joined to a second one by an arrow, it can: `2.5 → 1.6` is not a pair of
# numbers anybody writes by accident. That is why ranges are read from
# headings only, and why the pair is required.
DAY = r"(?:(\d{1,2})\.(\d{1,2})\.(\d{4})|(\d{1,2})\.(\d{1,2}))"
JOIN = r"\s*(?:→|⟶|->|←|⟵|<-|–|—|-|\.\.|إلى|الى|حتى|لـ|لحد)\s*"
SPAN = re.compile(DAY + JOIN + DAY)

FENCE = re.compile(r"^\s*(```|~~~)")
HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
# Markdown furniture that is punctuation rather than title: list bullets, task
# boxes, heading hashes, quote markers, and the bold/emphasis marks around a
# word. Removing them leaves the sentence the user wrote.
NOISE = re.compile(r"^[\s>#*\-+•]*(\[[ xX]\])?\s*|[*_`]+")
SPACES = re.compile(r"\s+")
EMPTY_BRACKETS = re.compile(r"[(\[{]\s*[)\]}]")
# A wikilink reads as its own text: [[a/b/note|كذا]] -> كذا, [[note]] -> note.
WIKI = re.compile(r"\[\[([^\[\]|]+?)(?:\|([^\[\]]+))?\]\]")
MDLINK = re.compile(r"\[([^\]]+)\]\([^)\n]*\)")

TITLE_MAX = 120
DEFAULTS: dict[str, Any] = {
    # "leading" -- the date opens the line, and the line is an appointment.
    # "dated" -- any line carrying a date anywhere in it.
    #
    # Which is right depends on what is being read, so this takes an object
    # keyed by minion as well as a bare string. "leading" is the safe default
    # for a whole folder, where most dated lines are a card's log. Once
    # `only_files` has narrowed the read to a plan, "dated" is the honest
    # setting: every date in a plan is about the plan. One plan writes
    # its exam's date mid-line, in bold, and the strict rule found nothing.
    "lines": {"*": "leading"},
    # Which files hold the plan. fnmatch patterns against the file name, and
    # empty means every Markdown file in the minion's folder. It exists
    # because the first run over the language tutor's folder came back with their own card:
    # a minion's card logs what it did on a day, in exactly the shape an
    # appointment has, and a log is not a plan.
    #
    # A list applies to everyone; an object narrows it per minion, with "*" as
    # the fallback -- what counts as a plan is a fact about a minion, and the
    # next one to get a calendar will not keep its plan where the language tutor does.
    "only_files": {},
    "scan_depth": 2,
    "skip_dirs": ["06 Archive", "أرشيف", ".obsidian", ".git", "node_modules"],
    "max_files": 60,
    "max_file_kb": 400,
    "max_events": 500,
    # A minion's card and diary log what it did on a day, in the same shape as an appointment. They
    # are not shown by default; settings.json can turn them on.
    "show_logs": False,
}

# Where a line is a minion's log rather than a plan: its card or diary, or a log section anywhere.
LOG_FILE = re.compile(r"مينيون|— يوميات")
LOG_HEADING = re.compile(r"سجل|سجلّ|آخر ظهور|تطوّر|يوميات")


def settings() -> dict[str, Any]:
    """The calendar section over the defaults. A broken settings file is not
    allowed to take the tab down with it -- settings.py prints the reason and
    keeps the last good copy. Silent fallback is what made a Windows path
    inside JSON read as empty settings."""
    return app_settings.section(
        "calendar", {**DEFAULTS, "deadlines": {"file": "", "section": ""}})


def _iso(year: int, month: int, day: int) -> str | None:
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def _first_date(line: str) -> tuple[str, str] | None:
    """The first real date in the line, and the text of it, or None."""
    hit = ISO.search(line)
    if hit:
        stamp = _iso(int(hit[1]), int(hit[2]), int(hit[3]))
        if stamp:
            return stamp, hit[0]
    hit = DOTTED.search(line)
    if hit:
        stamp = _iso(int(hit[3]), int(hit[2]), int(hit[1]))
        if stamp:
            return stamp, hit[0]
    return None


def _all_dates(line: str) -> list[tuple[str, str]]:
    """Every real date in the line, in the order written.

    A plan line carries more than one: it says when the exam is and when the
    course ends in the same breath, and taking only the
    first would put the exam on the calendar and lose the deadline before it.
    Only used where a file has already been narrowed to a plan -- in a card,
    the second date in a sentence is prose about the first."""
    found: list[tuple[str, str]] = []
    seen: set[str] = set()
    for pattern, order in ((ISO, (1, 2, 3)), (DOTTED, (3, 2, 1))):
        for hit in pattern.finditer(line):
            y, m, d = (int(hit[i]) for i in order)
            stamp = _iso(y, m, d)
            if stamp and stamp not in seen:
                seen.add(stamp)
                found.append((stamp, hit[0]))
    return found


def _one(groups: tuple, year: int) -> tuple[str, int] | None:
    """One end of a range, and the year it settled on."""
    day, month, full, bare_day, bare_month = groups
    if full:
        stamp = _iso(int(full), int(month), int(day))
        return (stamp, int(full)) if stamp else None
    stamp = _iso(year, int(bare_month), int(bare_day))
    return (stamp, year) if stamp else None


def _range(text: str, year: int) -> tuple[str, str, str] | None:
    """The first `from → to` in a heading, as two dates.

    A range that ends before it starts has crossed a new year -- a plan
    written in November that runs to February says `→ ` and means
    next February, not one nine months gone."""
    hit = SPAN.search(text)
    if not hit:
        return None
    first = _one(hit.group(1, 2, 3, 4, 5), year)
    second = _one(hit.group(6, 7, 8, 9, 10), year)
    if not (first and second):
        return None
    start, start_year = first
    end, _ = second
    if end < start:
        rolled = _one(hit.group(6, 7, 8, 9, 10), start_year + 1)
        if not rolled:
            return None
        end = rolled[0]
    return start, end, hit[0]


def _title(line: str, stamp_text: str) -> str:
    # `"".replace("", " ")` puts a space between every character in the line,
    # which turned "المرحلة 1" into "ا ل م ر ح ل ة". An empty stamp means
    # there is nothing to take out, not that everything should be replaced.
    text = line.replace(stamp_text, " ") if stamp_text else line
    text = WIKI.sub(lambda m: m[2] or m[1].split("/")[-1], text)
    text = MDLINK.sub(lambda m: m[1], text)
    text = NOISE.sub("", text)
    # Brackets left holding nothing once their date came out. "" is not
    # punctuation any more, it is a hole where a date used to be.
    text = EMPTY_BRACKETS.sub(" ", text)
    text = SPACES.sub(" ", text).strip(" -–—:·|")
    return text[:TITLE_MAX].strip()


def _per_minion(value: Any, who: str, fallback: Any) -> Any:
    """A setting that may be one value for everyone or an object keyed by
    minion with "*" as the default."""
    if isinstance(value, dict):
        got = value.get(who)
        return fallback if got is None else got
    return fallback if value is None else value


def _patterns(conf: dict[str, Any], who: str) -> list:
    """The plan-file patterns for one minion."""
    only = conf.get("only_files") or []
    if isinstance(only, dict):
        return only.get(who) or only.get("*") or []
    return list(only)


def _files(base: Path, conf: dict[str, Any], who: str) -> list[Path]:
    """Markdown under `base`, breadth first, so the files nearest the top --
    the ones a plan is actually written in -- are the ones that survive the
    cap. A depth-first walk would spend the whole budget inside the first
    subfolder it opened."""
    skip = {str(s).casefold() for s in conf["skip_dirs"]}
    only = [str(x) for x in _patterns(conf, who)]
    limit = int(conf["max_files"])
    depth_max = int(conf["scan_depth"])
    found: list[Path] = []
    level = [base]
    for depth in range(depth_max + 1):
        if not level or len(found) >= limit:
            break
        below: list[Path] = []
        for folder in level:
            try:
                entries = sorted(folder.iterdir())
            except OSError:
                continue
            for entry in entries:
                if entry.is_dir():
                    # The wall, before the walk goes any deeper.
                    behind = walls.denied(who, str(entry.relative_to(base)))
                    if (entry.name.casefold() not in skip and depth < depth_max
                            and not behind):
                        below.append(entry)
                elif entry.suffix.lower() == ".md" and len(found) < limit:
                    if only and not any(fnmatch.fnmatch(entry.name, pat) for pat in only):
                        continue
                    found.append(entry)
        level = below
    return found


def _scan(path: Path, kind: str, conf: dict[str, Any],
          section: str = "", who: str = "", rel: str = "") -> tuple[list[dict], int]:
    """Every dated line in one file.

    Comes back with the number of dated lines the rule left out, so the panel
    can say so instead of the reader wondering.

    `section` narrows it to the lines under one heading, which is how the
    shared deadlines can be shown without showing the rest of the dashboard
    with them."""
    try:
        if path.stat().st_size > int(conf["max_file_kb"]) * 1024:
            return [], [], 0
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return [], [], 0

    out: list[dict] = []
    spans: list[dict] = []
    skipped = 0
    # Bare `` has no year in it. The year comes from the last full date
    # the file gave, and before that from today -- a plan is written for the
    # year it is written in, and the file usually says so in its first lines.
    year = clock.today().year
    rule = conf.get("lines", "leading")
    default = rule.get("*", "leading") if isinstance(rule, dict) else rule
    strict = str(_per_minion(rule, who, default)) == "leading"
    fenced = False
    frontmatter = text.startswith("---")
    wanted = section.strip().casefold()
    inside = not wanted
    log_file = bool(LOG_FILE.search(path.name))
    log_section = False
    show_logs = bool(conf.get("show_logs", False))

    for number, line in enumerate(text.splitlines(), start=1):
        if frontmatter:
            # The block is metadata about the file, and its `updated:` stamp is
            # not something that happens on a day.
            if number > 1 and line.strip() == "---":
                frontmatter = False
            continue
        if FENCE.match(line):
            fenced = not fenced
            continue
        if fenced or not line.strip():
            continue

        stamped = ISO.search(line) or DOTTED.search(line)
        if stamped:
            year = int(stamped[1]) if ISO.search(line) else int(stamped[3])

        heading = HEADING.match(line)
        if heading:
            log_section = bool(LOG_HEADING.search(heading[2]))
        if heading and wanted:
            inside = wanted in heading[2].casefold()
            continue
        if not inside:
            continue
        if heading:
            # A phase, not a day. It paints its whole stretch on the month and
            # never becomes an entry, so a heading cannot be both.
            found_range = _range(heading[2], year)
            if found_range:
                start, end, written = found_range
                spans.append({
                    "from": start, "to": end,
                    "title": _title(heading[2], written).strip(" ()[]·-—–"),
                    "kind": kind, "file": path.name, "line": number,
                })
                continue

        found = _first_date(line)
        if not found:
            continue
        is_log = log_file or log_section
        if is_log and not show_logs:
            continue                 # what a minion did, not a plan -- their setting decides
        if strict and not LEADING.match(line):
            # Counted rather than dropped in silence. A calendar that quietly
            # shows a third of what it read teaches nothing about the other
            # two thirds, and this is the one number that says the rule is
            # too tight -- or that the plan is written some other way.
            skipped += 1
            continue
        # Strict reads the date that opens the line and nothing after it; the
        # rest of that sentence is prose. Loose has already been narrowed to a
        # plan file, so every date in the line is about the plan.
        for stamp, stamp_text in ([found] if strict else _all_dates(line)):
            # Its own date comes out of the title and the others stay in --
            # "the exam, and the course ends <date>" is what that day is
            # about, and stripping every date leaves a sentence with holes.
            title = _title(line, stamp_text)
            if not title:
                continue
            out.append({
                "date": stamp,
                "title": title,
                "kind": kind,
                "file": path.name,
                # The path relative to the minion's folder, and the line as
                # written. Two files can share a name, and a line number on
                # its own is a promise that the file has not moved since --
                # which is exactly the promise that breaks. The raw line is
                # the anchor: nothing is edited or deleted unless what is
                # there now is still what was read.
                "path": rel,
                "raw": line[:400],
                "line": number,
                "log": is_log,
            })
    return out, spans, skipped


def any_events(cwd: str, who: str = "") -> bool:
    """Would events() show anything? The same files in the same order, but it
    stops at the first date instead of reading all sixty -- the tab list only
    asks whether to draw the tab, and it asks every time a minion is opened."""
    conf = settings()
    if int(conf["max_events"]) <= 0:
        return bool(events(cwd, who)["spans"])
    base = Path(cwd) if cwd else None
    if base and base.is_dir():
        for path in _files(base, conf, who):
            hits, spans, _ = _scan(path, "plan", conf, who=who,
                                   rel=str(path.relative_to(base)).replace("\\", "/"))
            if hits or spans:
                return True
    shared = conf.get("deadlines") or {}
    where = str(shared.get("file") or "").strip()
    if where and Path(where).is_file():
        hits, spans, _ = _scan(Path(where), "deadline", conf,
                               str(shared.get("section") or ""), who, rel=Path(where).name)
        return bool(hits or spans)
    return False


def events(cwd: str, who: str = "") -> dict[str, Any]:
    """What one minion's calendar shows, plus what was read to build it.

    The file list comes back with the events on purpose: whoever checks the result may not open the
    folder, so the panel has to be able to say which files
    it read, and the user can check the answer."""
    conf = settings()
    base = Path(cwd) if cwd else None
    found: list[dict] = []
    read: list[str] = []

    skipped = 0
    stretches: list[dict] = []
    if base and base.is_dir():
        for path in _files(base, conf, who):
            hits, spans, missed = _scan(path, "plan", conf, who=who,
                                        rel=str(path.relative_to(base)).replace("\\", "/"))
            found.extend(hits)
            stretches.extend(spans)
            skipped += missed
            read.append(path.name)

    shared = conf.get("deadlines") or {}
    where = str(shared.get("file") or "").strip()
    if where:
        path = Path(where)
        if path.is_file():
            hits, spans, missed = _scan(path, "deadline", conf,
                                        str(shared.get("section") or ""), who,
                                        rel=path.name)
            found.extend(hits)
            stretches.extend(spans)
            skipped += missed
            read.append(path.name)
        else:
            print(f"[calendar] deadlines file named in calendar.json is not there: {where}")

    # The same line reached twice -- a plan quoted in two files -- is one event.
    seen: set[tuple[str, str]] = set()
    unique: list[dict] = []
    for item in sorted(found, key=lambda e: (e["date"], e["title"])):
        key = (item["date"], item["title"])
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)

    return {
        "events": unique[: int(conf["max_events"])],
        "files": read,
        # Sorted by where they start, because that is the order they will be
        # laid out in and the order a legend reads in.
        "spans": sorted(stretches, key=lambda s: (s["from"], s["to"])),
        "skipped": skipped,
        "rule": "leading" if _per_minion(
            conf.get("lines", "leading"), who,
            conf.get("lines", {}).get("*", "leading")
            if isinstance(conf.get("lines"), dict) else conf.get("lines", "leading"),
        ) == "leading" else "dated",
        # Not date.today(): a machine's clock can be wrong. See
        # today.py -- it is checked against an outside server once per run.
        "today": clock.today().isoformat(),
    }


# ---- changing a line ------------------------------------------------------
#
# An entry can be edited and deleted from the day it sits on. That means
# the panel writing into a minion's own file, which is a line this has not
# crossed until now -- focus.py says in as many words that a panel editing a
# minion's notes behind its back leaves the two disagreeing about what was
# said.
#
# So it is done the narrowest way there is. One line, found by number and
# confirmed by its exact text before anything is written. If the file has
# moved on -- the minion rewrote it, the user edited it in Obsidian -- the line at
# that number is no longer what was read, and the change is refused rather
# than applied to whatever happens to be there now. Every change keeps the
# line it replaced, so it can be put back.

_history: list[dict] = []
HISTORY_MAX = 30


class Refused(Exception):
    """Why a line was not changed, in words the user can act on."""


def _target(cwd: str, who: str, relative: str) -> Path:
    base = Path(cwd)
    path = (base / str(relative).replace("\\", "/")).resolve()
    try:
        path.relative_to(base.resolve())
    except ValueError:
        raise Refused(i18n.t("server.uploads.error.outside"))
    # The wall, on the resolved path -- not on the text, which `..` walks
    # around. Same hole as uploads._resolve, closed the same day.
    if not walls.allowed(who, base, path):
        raise Refused(i18n.t("server.uploads.error.no-file"))
    if not path.is_file():
        raise Refused(i18n.t("server.uploads.error.no-file"))
    return path


def _lines(path: Path) -> tuple[list[str], str]:
    text = path.read_text(encoding="utf-8")
    ending = "\r\n" if "\r\n" in text else "\n"
    return text.split(ending), ending


def _write(path: Path, lines: list[str], ending: str) -> None:
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(ending.join(lines))


def _at(path: Path, number: int, was: str) -> tuple[list[str], str]:
    lines, ending = _lines(path)
    if not 1 <= number <= len(lines):
        raise Refused(i18n.t("server.calendar.error.line-gone"))
    if lines[number - 1].strip() != str(was).strip():
        raise Refused(i18n.t("server.calendar.error.line-changed"))
    return lines, ending


def change(cwd: str, who: str, relative: str, number: int, was: str,
           text: str | None) -> dict:
    """Replace the line, or drop it when `text` is None. Returns a token that
    puts it back."""
    path = _target(cwd, who, relative)
    lines, ending = _at(path, number, was)
    before = lines[number - 1]
    if text is None:
        del lines[number - 1]
    else:
        replacement = str(text).replace("\r", " ").replace("\n", " ").strip()
        if not replacement:
            raise Refused(i18n.t("server.calendar.error.empty-line"))
        # The date has to survive the edit, or the entry quietly leaves the
        # calendar and the user is left looking for something the user thinks the user kept.
        if not _first_date(replacement):
            raise Refused(i18n.t("server.calendar.error.no-date"))
        lines[number - 1] = replacement
    _write(path, lines, ending)
    token = f"{int(time.time() * 1000)}-{number}"
    _history.append({"token": token, "path": str(path), "line": number,
                     "was": before, "removed": text is None})
    del _history[: max(0, len(_history) - HISTORY_MAX)]
    return {"token": token, "removed": text is None}


def undo(token: str) -> dict:
    for i, record in enumerate(_history):
        if record["token"] != token:
            continue
        path = Path(record["path"])
        if not path.is_file():
            raise Refused(i18n.t("server.calendar.error.file-gone"))
        lines, ending = _lines(path)
        number = int(record["line"])
        if record["removed"]:
            lines.insert(min(number - 1, len(lines)), record["was"])
        else:
            if not 1 <= number <= len(lines):
                raise Refused(i18n.t("server.calendar.error.line-missing"))
            lines[number - 1] = record["was"]
        _write(path, lines, ending)
        _history.pop(i)
        return {"restored": True}
    raise Refused(i18n.t("server.uploads.error.nothing-to-undo"))
