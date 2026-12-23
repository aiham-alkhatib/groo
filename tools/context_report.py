r"""The context inspector's report: per minion, what its turns cost, how much came from the cache, how big its
note is -- and each turn whose cache broke, with the note's layers that changed since the turn before it
(context_manifest.py; the usage log must be on: usage.log in settings.json).

A BROKEN CACHE here is a turn, not the first of its session, that wrote more to the cache than it read.
The changed layers are a lead, not a verdict: the note is one part of a turn's context, and the engine's own
side (its tools, the card, the conversation) can break a cache with the note unchanged -- then it says so.

.venv/Scripts/python tools/context_report.py [--minion ID] [--last N] [--log PATH]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any


def load(path: Path) -> list[dict[str, Any]]:
    out = []
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict):
                out.append(row)
    except OSError:
        pass
    return out


def changed(before: dict[str, Any] | None, now: dict[str, Any] | None) -> list[str]:
    """The layers of `now` that are new, gone or different from `before` -- by name and fingerprint."""
    if not before or not now:
        return []
    old = {n: (c, s) for n, c, s in before.get("layers") or []}
    new = {n: (c, s) for n, c, s in now.get("layers") or []}
    out = [f"{n} {old[n][0]}->{new[n][0]} chars" if n in old else f"+{n} ({new[n][0]} chars)"
           for n in new if old.get(n) != new[n]]
    return out + [f"-{n}" for n in old if n not in new]


def report(rows: list[dict[str, Any]], minion: str | None = None, last: int | None = None) -> dict[str, Any]:
    rows = [r for r in rows if not minion or r.get("minion") == minion]
    if last:
        rows = rows[-last:]
    per: dict[str, dict[str, Any]] = {}
    breaks = []
    prev: dict[str, dict[str, Any]] = {}          # session -> its turn before
    for r in rows:
        m = per.setdefault(str(r.get("minion")), {"turns": 0, "cost": 0.0, "read": 0, "write": 0, "input": 0,
                                                    "output": 0, "note_chars": 0, "with_note": 0})
        m["turns"] += 1
        m["cost"] += float(r.get("cost") or 0)
        for k, f in (("read", "cache_read"), ("write", "cache_write"), ("input", "input"), ("output", "output")):
            m[k] += int(r.get(f) or 0)
        note = r.get("note") if isinstance(r.get("note"), dict) else None
        if note:
            m["note_chars"] += int(note.get("chars") or 0)
            m["with_note"] += 1
        session = str(r.get("session") or "")
        before = prev.get(session)
        if before and int(r.get("cache_write") or 0) > int(r.get("cache_read") or 0):
            moved = changed(before.get("note"), note)
            breaks.append({"at": r.get("at"), "minion": r.get("minion"), "write": r.get("cache_write"),
                           "read": r.get("cache_read"), "cost": r.get("cost"),
                           "note_layers_changed": moved or ("the note did not change" if note and before.get("note")
                                                            else "no note recorded")})
        if session:
            prev[session] = r
    for m in per.values():
        seen = m["read"] + m["write"] + m["input"]
        m["cost"] = round(m["cost"], 4)
        m["cache_read_share"] = round(m["read"] / seen, 3) if seen else None
        m["note_chars_avg"] = round(m["note_chars"] / m["with_note"]) if m["with_note"] else None
        del m["note_chars"], m["with_note"]
    return {"minions": per, "cache_breaks": breaks}


def main(argv: list[str]) -> int:
    args, opts = list(argv), {}
    while args:
        a = args.pop(0)
        if a in ("--minion", "--last", "--log") and args:
            opts[a[2:]] = args.pop(0)
        else:
            sys.stdout.buffer.write(__doc__.encode("utf-8"))
            return 2
    if "log" in opts:
        path = Path(opts["log"])
    else:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        import instance
        path = instance.state_dir() / "logs" / "usage.jsonl"
    out = report(load(path), opts.get("minion"), int(opts["last"]) if opts.get("last") else None)
    sys.stdout.buffer.write((json.dumps(out, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
